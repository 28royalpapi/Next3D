"""Per-storey electrical, mechanical and plumbing drawing packages.

This composes the existing single-floor MEP proposal engine without merging
floor-local coordinates. Every storey receives its own labelled discipline
sheets, native-host handoff remains approval-gated, and cross-storey risers or
engineering calculations are explicitly not certified by this module.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from floorplan_contract import FloorPlanError, validate_floor_plan
from mep_auto_layout import MEPAutoLayoutError, generate_mep_auto_layout
from mep_drawing_generator import render_mep_svg
from mep_riser_contract import MEPRiserError, validate_mep_riser_routes
from mep_native_route_bridge import (
    MEPNativeRouteBridgeError,
    compile_host_mep_riser_geometry_actions,
    compile_revit_mep_junction_actions,
    compile_revit_mep_riser_actions,
)
from mep_network_coordination import (
    MEPNetworkCoordinationError,
    validate_mep_cross_discipline_clearances,
    validate_mep_network_topology,
)


class MultiStoreyMEPError(ValueError):
    """A multi-storey MEP proposal is incomplete or internally inconsistent."""


SUPPORTED_SERVICES = ("electrical", "mechanical", "plumbing")


def _require_exact_keys(mapping: Mapping[str, Any], expected: set[str], label: str) -> None:
    actual = {str(key) for key in mapping}
    missing = sorted(expected - actual)
    extra = sorted(actual - expected)
    if missing or extra:
        parts = []
        if missing:
            parts.append("missing " + ", ".join(missing))
        if extra:
            parts.append("unexpected " + ", ".join(extra))
        raise MultiStoreyMEPError(
            label + " must have exactly one entry per building level ("
            + "; ".join(parts) + ")."
        )


def generate_multistorey_mep_auto_layout(
    building_stack: Mapping[str, Any],
    *,
    architectural_plans_by_level: Mapping[str, Mapping[str, Any]],
    architectural_approvals_by_level: Mapping[str, bool],
    requested_services: Sequence[str],
    briefs_by_level: Mapping[str, Mapping[str, Any]],
    riser_routes: Sequence[Mapping[str, Any]] | None = None,
    revit_native_context: Mapping[str, Any] | None = None,
    network_topology: Mapping[str, Any] | None = None,
    cross_discipline_clearance: Mapping[str, Any] | None = None,
    native_host_contexts_by_host: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Generate separate proposed MEP sheets for every approved building level.

    Each architectural plan uses a floor-local coordinate system with its
    envelope exactly matching that level's floor-plate width and depth.
    The level's site offset and Z datum are retained as metadata; route points
    are not silently translated into another floor's coordinate system.

    architectural_approvals_by_level must explicitly approve every level.
    Each selected discipline is generated independently on each floor, giving
    one sheet per (level, discipline). This does not calculate loads, cable,
    duct or pipe sizes, drainage gradients, fire design, code compliance,
    inter-storey risers, or ceiling/structure clash coordination.
    """
    if not isinstance(building_stack, Mapping):
        raise MultiStoreyMEPError("A validated building-level stack is required.")
    if building_stack.get("schema_version") != "1.0.0":
        raise MultiStoreyMEPError("building_stack.schema_version must be 1.0.0.")
    levels = building_stack.get("levels")
    if not isinstance(levels, list) or not levels:
        raise MultiStoreyMEPError("The building stack must contain at least one level.")
    if building_stack.get("approval_required") is not True:
        raise MultiStoreyMEPError("The building stack must preserve its approval gate.")

    level_ids: list[str] = []
    for index, level in enumerate(levels):
        if not isinstance(level, Mapping):
            raise MultiStoreyMEPError(f"building_stack.levels[{index}] must be an object.")
        level_id = str(level.get("level_id", "")).strip()
        if not level_id or level_id in level_ids:
            raise MultiStoreyMEPError("Every building level must have a unique, non-empty level_id.")
        level_ids.append(level_id)

    expected = set(level_ids)
    for label, value in (
        ("architectural_plans_by_level", architectural_plans_by_level),
        ("architectural_approvals_by_level", architectural_approvals_by_level),
        ("briefs_by_level", briefs_by_level),
    ):
        if not isinstance(value, Mapping):
            raise MultiStoreyMEPError(label + " must be a mapping keyed by level_id.")
        _require_exact_keys(value, expected, label)

    for level_id in level_ids:
        if architectural_approvals_by_level[level_id] is not True:
            raise MultiStoreyMEPError(
                f"Architectural plan for level '{level_id}' must be explicitly approved before MEP generation."
            )

    services = sorted({str(item).strip().casefold() for item in requested_services})
    if not services or not set(services).issubset(SUPPORTED_SERVICES):
        raise MultiStoreyMEPError("Choose one or more of electrical, mechanical or plumbing.")
    if not isinstance(building_stack.get("plot"), Mapping):
        raise MultiStoreyMEPError("The building stack is missing its plot dimensions.")

    try:
        riser_coordination = (
            validate_mep_riser_routes(building_stack, riser_routes)
            if riser_routes is not None
            else {
                "schema_version": "1.0.0",
                "status": "no_risers_submitted",
                "route_count": 0,
                "routes": [],
                "engineering_design_performed": False,
                "clash_detection_performed": False,
                "native_host_execution_performed": False,
                "construction_approved": False,
            }
        )
    except MEPRiserError as exc:
        raise MultiStoreyMEPError(f"Inter-storey MEP riser proposal is invalid: {exc}") from exc

    if revit_native_context is None:
        revit_native_route_plan = {
            "schema_version": "1.0.0",
            "status": "not_prepared_live_revit_context_required",
            "native_tool": "revit.create_mep_route",
            "actions": [],
            "native_execution_performed": False,
            "explicit_user_approval_required": True,
        }
    else:
        if riser_routes is None:
            raise MultiStoreyMEPError(
                "A live Revit native context cannot be compiled without submitted riser_routes."
            )
        try:
            revit_native_route_plan = compile_revit_mep_riser_actions(
                building_stack,
                riser_routes,
                revit_mep_catalogue=revit_native_context["revit_mep_catalogue"],
                level_element_ids_by_building_level_id=revit_native_context[
                    "level_element_ids_by_building_level_id"
                ],
                route_bindings_by_route_id=revit_native_context["route_bindings_by_route_id"],
                coordinate_transform_matrix_mm=revit_native_context[
                    "coordinate_transform_matrix_mm"
                ],
                opening_inventory=revit_native_context["opening_inventory"],
                route_clearance_scan=revit_native_context["route_clearance_scan"],
                additional_clearance_mm=revit_native_context.get("additional_clearance_mm", 0.0),
            )
        except (MEPNativeRouteBridgeError, KeyError, TypeError) as exc:
            raise MultiStoreyMEPError(
                f"Revit native riser route preflight failed closed: {exc}"
            ) from exc

    native_host_route_plans: dict[str, Any] = {}
    if native_host_contexts_by_host is not None:
        if not isinstance(native_host_contexts_by_host, Mapping):
            raise MultiStoreyMEPError("native_host_contexts_by_host must be a host-keyed object.")
        unsupported_hosts = set(native_host_contexts_by_host) - {"freecad", "autocad", "bimcraft"}
        if unsupported_hosts:
            raise MultiStoreyMEPError(
                "Geometry-only native riser compilation supports FreeCAD, AutoCAD and BIMCraft; unsupported: "
                + ", ".join(sorted(str(host) for host in unsupported_hosts))
            )
        if riser_routes is None:
            raise MultiStoreyMEPError(
                "Native host geometry compilation requires the same validated riser_routes as the Revit path."
            )
        for host_id, host_context in native_host_contexts_by_host.items():
            try:
                native_host_route_plans[str(host_id)] = compile_host_mep_riser_geometry_actions(
                    building_stack, riser_routes, host_id=str(host_id), host_context=host_context
                )
            except (MEPNativeRouteBridgeError, KeyError, TypeError) as exc:
                raise MultiStoreyMEPError(
                    f"{host_id} native MEP riser preflight failed closed: {exc}"
                ) from exc

    if network_topology is None:
        network_topology_result = {
            "status": "not_submitted",
            "native_fitting_creation_performed": False,
            "native_network_readback_performed": False,
        }
    else:
        try:
            network_topology_result = validate_mep_network_topology(
                network_topology["routes"], network_topology["junctions"]
            )
        except (MEPNetworkCoordinationError, KeyError, TypeError) as exc:
            raise MultiStoreyMEPError(f"MEP branch/fitting topology preflight failed: {exc}") from exc

    revit_native_fitting_plan: dict[str, Any] = {
        "status": "not_submitted",
        "actions": [],
        "native_execution_performed": False,
        "network_connectivity_verified": False,
    }
    native_network_audit_requirements: dict[str, Any] = {
        "status": "awaiting_native_creation_receipts_and_fresh_post_create_catalogue",
        "native_readback_performed": False,
        "required_tool_id": "revit.inspect_mep_network",
        "expected_component_ids_must_come_from_native_action_receipts": True,
        "post_creation_catalogue_must_be_refreshed_after_routes_and_fittings": True,
        "audit_arguments_builder": "build_revit_mep_network_inspection_arguments",
    }
    if network_topology is not None:
        non_terminal_junctions = [
            item for item in network_topology["junctions"]
            if str(item.get("fitting_type", "")).casefold() != "terminal"
        ]
        if non_terminal_junctions:
            post_route_context = (
                revit_native_context.get("post_route_creation_context")
                if isinstance(revit_native_context, Mapping) else None
            )
            if not isinstance(post_route_context, Mapping):
                revit_native_fitting_plan = {
                    "status": "awaiting_verified_native_route_receipts_and_fresh_connector_catalogue",
                    "actions": [],
                    "native_execution_performed": False,
                    "network_connectivity_verified": False,
                    "required_next_inputs": [
                        "verified revit.create_mep_route receipts from this active document",
                        "fresh revit.inspect_mep_types connector catalogue after route creation",
                        "exact connector bindings for each reviewed tee junction",
                    ],
                }
            else:
                try:
                    revit_native_fitting_plan = compile_revit_mep_junction_actions(
                        network_topology,
                        revit_mep_catalogue=post_route_context["revit_mep_catalogue"],
                        route_creation_receipts=post_route_context["route_creation_receipts"],
                        fitting_bindings_by_junction_id=post_route_context[
                            "fitting_bindings_by_junction_id"
                        ],
                    )
                except (MEPNativeRouteBridgeError, KeyError, TypeError) as exc:
                    raise MultiStoreyMEPError(
                        f"Revit native branch/fitting preflight failed closed: {exc}"
                    ) from exc
        else:
            revit_native_fitting_plan = {
                "status": "no_fittings_required",
                "actions": [],
                "native_execution_performed": False,
                "network_connectivity_verified": False,
            }

    if cross_discipline_clearance is None:
        cross_discipline_clearance_result = {
            "status": "not_submitted",
            "whole_building_clash_detection_performed": False,
            "native_host_clash_detection_performed": False,
        }
    else:
        try:
            cross_discipline_clearance_result = validate_mep_cross_discipline_clearances(
                cross_discipline_clearance["routes"],
                cross_discipline_clearance["clearance_rules"],
            )
        except (MEPNetworkCoordinationError, KeyError, TypeError) as exc:
            raise MultiStoreyMEPError(f"Cross-discipline MEP clearance preflight failed: {exc}") from exc

    sheets: list[dict[str, Any]] = []
    drawings_by_level: list[dict[str, Any]] = []
    sheet_ids: set[str] = set()

    for level in levels:
        level_id = str(level["level_id"])
        level_name = str(level.get("level_name") or level_id)
        plate = level.get("floor_plate")
        if not isinstance(plate, Mapping):
            raise MultiStoreyMEPError(f"Level '{level_id}' has no floor_plate.")
        plate_width = float(plate.get("width_mm", 0))
        plate_depth = float(plate.get("depth_mm", 0))
        plate_x = float(plate.get("x_mm", 0))
        plate_y = float(plate.get("y_mm", 0))
        z_datum = float(level.get("finished_floor_elevation_mm", 0))

        source_plan = architectural_plans_by_level[level_id]
        if not isinstance(source_plan, Mapping):
            raise MultiStoreyMEPError(f"Architectural plan for level '{level_id}' must be an object.")
        try:
            validate_floor_plan(source_plan)
        except FloorPlanError as exc:
            raise MultiStoreyMEPError(
                f"Architectural plan for '{level_name}' is invalid: {exc}"
            ) from exc

        width = float(source_plan["envelope"]["width_mm"])
        depth = float(source_plan["envelope"]["depth_mm"])
        if abs(width - plate_width) > 1.0 or abs(depth - plate_depth) > 1.0:
            raise MultiStoreyMEPError(
                f"Architectural plan '{level_name}' must use a floor-local envelope "
                f"matching its own plate ({plate_width:g} x {plate_depth:g} mm); "
                f"received {width:g} x {depth:g} mm."
            )

        floor_plan = dict(source_plan)
        floor_plan["storey_name"] = level_name
        floor_plan["envelope"] = {"width_mm": plate_width, "depth_mm": plate_depth}

        level_brief = briefs_by_level[level_id]
        if not isinstance(level_brief, Mapping):
            raise MultiStoreyMEPError(f"MEP brief for level '{level_id}' must be an object.")
        standard_map = level_brief.get("standards")
        if not isinstance(standard_map, Mapping):
            raise MultiStoreyMEPError(f"MEP standards for level '{level_name}' must be an object.")

        level_drawings: list[dict[str, Any]] = []
        for service in services:
            if not str(standard_map.get(service, "")).strip():
                raise MultiStoreyMEPError(
                    f"Level '{level_name}' requires an explicit design basis for {service}."
                )
            service_brief = {
                "jurisdiction": level_brief.get("jurisdiction"),
                "standards": {service: str(standard_map[service]).strip()},
                service: level_brief.get(service, {}),
            }
            try:
                drawing = generate_mep_auto_layout(
                    floor_plan,
                    architectural_plan_approved=True,
                    requested_services=[service],
                    brief=service_brief,
                )
            except MEPAutoLayoutError as exc:
                raise MultiStoreyMEPError(
                    f"Could not prepare {service} on '{level_name}': {exc}"
                ) from exc

            sheet_id = f"{level_id}-{service}"
            if sheet_id in sheet_ids:
                raise MultiStoreyMEPError(f"Duplicate multi-storey MEP sheet ID: {sheet_id}.")
            sheet_ids.add(sheet_id)
            sheets.append({
                "sheet_id": sheet_id,
                "title": f"{level_name} — {service.title()}",
                "level_id": level_id,
                "level_name": level_name,
                "discipline": service,
                "units": "mm",
                "coordinate_space": "floor_local",
                "floor_plate": {
                    "x_mm": plate_x,
                    "y_mm": plate_y,
                    "width_mm": plate_width,
                    "depth_mm": plate_depth,
                },
                "finished_floor_elevation_mm": z_datum,
                "floor_to_floor_height_mm": float(level.get("floor_to_floor_height_mm", 0)),
                "clear_ceiling_height_mm": float(level.get("clear_ceiling_height_mm", floor_plan.get("wall_height_mm", 0))),
                "slab_thickness_mm": float(level.get("slab_thickness_mm", 0)),
                "ceiling_service_zone_mm": float(level.get("ceiling_service_zone_mm", 0)),
                "architectural_plan": floor_plan,
                "drawing": drawing,
                "preview_svg": render_mep_svg(floor_plan, drawing),
            })
            level_drawings.append({
                "discipline": service,
                "sheet_id": sheet_id,
                "device_count": len(drawing["elements"]),
                "route_count": len(drawing["routes"]),
                "engineering_validation": drawing["engineering_validation"],
            })

        drawings_by_level.append({
            "level_id": level_id,
            "level_name": level_name,
            "finished_floor_elevation_mm": z_datum,
            "floor_plate": {
                "x_mm": plate_x,
                "y_mm": plate_y,
                "width_mm": plate_width,
                "depth_mm": plate_depth,
            },
            "sheets": level_drawings,
        })

    return {
        "schema_version": "1.0.0",
        "drawing_type": "multi_storey_mep_sheet_package",
        "units": "mm",
        "building_name": "NextAI Multi-Storey MEP Proposal",
        "requested_services": services,
        "level_count": len(levels),
        "sheet_count": len(sheets),
        "drawings_by_level": drawings_by_level,
        "sheets": sheets,
        "approval_required_before_native_host_write": True,
        "construction_approved": False,
        "engineering_compliance_certified": False,
        "engineering_validation": "not_performed",
        "riser_coordination": riser_coordination,
        "revit_native_route_plan": revit_native_route_plan,
        "revit_native_fitting_plan": revit_native_fitting_plan,
        "native_network_audit_requirements": native_network_audit_requirements,
        "native_host_route_plans": native_host_route_plans,
        "network_topology": network_topology_result,
        "cross_discipline_clearance": cross_discipline_clearance_result,
        "coordination_limits": [
            "Each drawing is a floor-local schematic and is labelled with its own level and discipline.",
            "Floor plate offsets and finished-floor elevations are retained as metadata; drawings are not silently overlaid.",
            "Inter-storey riser connections, pipe sizing, duct sizing, electrical demand, protection sizing, gradients and code compliance are not calculated.",
            "Ceiling, structural, fire-compartment and other-services clash coordination has not been performed.",
            "A Revit native route plan is emitted only when active-project type, level, connector, shaft-opening, slab-opening and obstruction-inspection evidence is supplied; mutation remains local-approval gated.",
            "A native host must create and verify its own editable objects before any sheet is reported as created.",
        ],
    }
