#!/usr/bin/env python3
"""Render source-hash-pinned, discipline-separated buildingSMART Duplex IFC views.

This is a review-image extraction tool only. It does not create source-authored
2D sheets, prove a connected MEP network, or create training labels.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from collections import Counter, defaultdict

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from audit_buildingsmart_duplex_multimodel import SOURCES, download_verified
from extract_ifc_candidate_plan_views import (
    ARCHITECTURE_TYPES,
    _deduplicate_segments,
    _entity_segments,
    _geometry_for_storey,
    _render_view,
    _segments_xy_bounds_m,
    _segment_endpoint_bounds_containment,
    _storey_assignments,
)

CANDIDATE_ID = "buildingsmart-duplex-original-four-model-source-set"
SOURCE_COMMIT = "7ddf57a201f88a0c213d5322b02ed15e94a60a40"

# These are IFC element-type entities, not guesses based on graphic appearance.
DISCIPLINE_TYPE_ALLOWLIST = {
    "plumbing": {
        "IfcPipeSegmentType", "IfcPipeFittingType",
        "IfcSanitaryTerminalType", "IfcValveType",
    },
    "electrical": {
        "IfcCableSegmentType", "IfcOutletType", "IfcLightFixtureType",
        "IfcElectricApplianceType", "IfcProtectiveDeviceType",
        "IfcControllerType",
    },
    "heating": {
        "IfcPipeSegmentType", "IfcPipeFittingType", "IfcSpaceHeaterType",
        "IfcBoilerType", "IfcHeatExchangerType", "IfcPumpType", "IfcValveType",
    },
    "ventilation": {
        "IfcDuctSegmentType", "IfcDuctFittingType", "IfcFanType",
    },
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_type_index(model) -> dict[int, dict]:
    result = {}
    for relation in model.by_type("IfcRelDefinesByType"):
        type_obj = getattr(relation, "RelatingType", None)
        if type_obj is None:
            continue
        descriptor = {
            "ifc_class": type_obj.is_a(),
            "name": getattr(type_obj, "Name", None),
            "element_type": getattr(type_obj, "ElementType", None),
            "predefined_type": getattr(type_obj, "PredefinedType", None),
        }
        for item in getattr(relation, "RelatedObjects", ()) or ():
            result[item.id()] = descriptor
    return result


def select_products_by_type(products, type_index, allowed_types):
    selected = []
    counts = Counter()
    for product in products:
        descriptor = type_index.get(product.id()) or {}
        type_name = descriptor.get("ifc_class")
        if type_name in allowed_types:
            selected.append(product)
            counts[type_name] += 1
    return selected, dict(sorted(counts.items()))


def render_product_footprints(ifcopenshell, model, products):
    settings = ifcopenshell.geom.settings()
    settings.set(settings.USE_WORLD_COORDS, True)
    settings.set(settings.CONVERT_BACK_UNITS, False)
    segments = []
    succeeded = 0
    skipped = []
    for product in products:
        try:
            shape = ifcopenshell.geom.create_shape(settings, product)
            vertices_raw = list(shape.geometry.verts)
            faces = list(shape.geometry.faces)
            if len(vertices_raw) < 9 or len(faces) < 3:
                skipped.append({"step_id": product.id(), "reason": "empty_tessellation"})
                continue
            vertices = [
                (float(vertices_raw[i]), float(vertices_raw[i + 1]), float(vertices_raw[i + 2]))
                for i in range(0, len(vertices_raw), 3)
            ]
            item_segments = _entity_segments(vertices, faces, "footprint", None)
            if item_segments:
                segments.extend(item_segments)
                succeeded += 1
            else:
                skipped.append({"step_id": product.id(), "reason": "no_xy_footprint"})
        except Exception as exc:
            skipped.append({
                "step_id": product.id(),
                "reason": f"{type(exc).__name__}:{str(exc)[:180]}",
            })
    return _deduplicate_segments(segments), succeeded, skipped


def include_space_contained_products(model, storeys, assignments):
    """Inherit IFC2X3 elements contained by IfcSpace into their parent storey."""
    space_to_storey = {}
    for storey_id, products in assignments.items():
        for product in products:
            try:
                if product.is_a("IfcSpace"):
                    space_to_storey[product.id()] = storey_id
            except Exception:
                continue
    nested_count = Counter()
    for relation in model.by_type("IfcRelContainedInSpatialStructure"):
        structure = getattr(relation, "RelatingStructure", None)
        if structure is None:
            continue
        try:
            if not structure.is_a("IfcSpace"):
                continue
        except Exception:
            continue
        storey_id = space_to_storey.get(structure.id())
        if storey_id is None:
            continue
        assignments[storey_id].extend(list(getattr(relation, "RelatedElements", None) or []))
        nested_count[storey_id] += len(getattr(relation, "RelatedElements", None) or [])
    for storey_id in list(assignments):
        assignments[storey_id] = list({
            item.id(): item for item in assignments[storey_id]
        }.values())
    return dict(nested_count)


def get_level_records(model, selected_names=("Level 1", "Level 2")):
    storeys, assignments = _storey_assignments(model, set(selected_names))
    include_space_contained_products(model, storeys, assignments)
    by_name = {}
    for storey_id, storey in storeys.items():
        by_name[storey.Name] = {
            "storey": storey,
            "products": assignments.get(storey_id, []),
        }
    return by_name


def audit_systems(model):
    def safe_count(entity_name):
        try:
            return len(model.by_type(entity_name))
        except (RuntimeError, ValueError):
            return 0
    return {
        "ifc_system_count": safe_count("IfcSystem"),
        "ifc_zone_count": safe_count("IfcZone"),
        "ifc_distribution_port_count": safe_count("IfcDistributionPort"),
        "ifc_rel_connects_ports_count": safe_count("IfcRelConnectsPorts"),
        "ifc_rel_connects_port_to_element_count": safe_count("IfcRelConnectsPortToElement"),
    }


def extract(output_dir: Path) -> dict:
    try:
        import ifcopenshell
        import ifcopenshell.geom
        from ifcopenshell.util.unit import calculate_unit_scale
    except ImportError as exc:
        raise RuntimeError("Install ifcopenshell==0.9.0.post1 and shapely==2.x") from exc

    output_dir.mkdir(parents=True, exist_ok=True)
    source_dir = output_dir / "source"
    models = {}
    materialized = {}
    for discipline, spec in SOURCES.items():
        path = source_dir / spec["file"]
        materialized[discipline] = download_verified(discipline, spec, path)
        models[discipline] = ifcopenshell.open(str(path))

    # Establish that the exact same storey identifiers and elevations exist in
    # all four IFC exports before combining any discipline views.
    levels = {}
    for discipline, model in models.items():
        mapping = get_level_records(model)
        levels[discipline] = {}
        for name, item in mapping.items():
            storey = item["storey"]
            levels[discipline][name] = {
                "global_id": getattr(storey, "GlobalId", None),
                "elevation_m": float(storey.Elevation or 0.0) * float(calculate_unit_scale(model)),
                "directly_assigned_product_count": len(item["products"]),
            }

    common_level_facts = {}
    for level_name in ("Level 1", "Level 2"):
        records = [levels[name].get(level_name) for name in SOURCES]
        gids = {x["global_id"] for x in records if x}
        elevations = [x["elevation_m"] for x in records if x]
        elevation_spread = max(elevations) - min(elevations) if elevations else None
        common_level_facts[level_name] = {
            "present_in_all_four_models": all(records),
            "storey_global_ids_by_model": {
                model_name: levels[model_name][level_name]["global_id"]
                for model_name in SOURCES if level_name in levels[model_name]
            },
            "unique_storey_global_ids": len(gids),
            "storey_global_ids_identical_across_exports": len(gids) == 1,
            "elevations_m": elevations,
            "elevation_spread_m": elevation_spread,
            "alignment_pass": bool(all(records) and elevation_spread is not None and
                                   elevation_spread <= 0.001),
            "alignment_basis": "exact storey name plus elevation within 1 mm; IFC GlobalIds are export-local and differ between architecture and MEP files",
        }
        if not common_level_facts[level_name]["alignment_pass"]:
            raise RuntimeError(
                f"Cross-model storey name/elevation alignment failed for {level_name}: "
                + json.dumps(common_level_facts[level_name], sort_keys=True)
            )

    architecture = models["architecture"]
    architecture_levels = get_level_records(architecture)
    arch_unit_scale = float(calculate_unit_scale(architecture))
    architecture_sha = materialized["architecture"]["sha256"]

    architecture_segments = {}
    architecture_summary = {}
    # Create readable 1 m horizontal section views, the same plane rule used
    # by the established IFC-Bench architecture review renderer.
    for level_name in ("Level 1", "Level 2"):
        entry = architecture_levels.get(level_name)
        if not entry:
            architecture_summary[level_name] = {"status": "NO_STOREY"}
            continue
        detail = _geometry_for_storey(
            ifcopenshell, architecture, entry["products"], entry["storey"],
            "architecture", arch_unit_scale, view_mode_override="section",
        )
        segments = detail["segments"]
        architecture_segments[level_name] = segments
        png = output_dir / f"architecture-{level_name.lower().replace(' ', '-')}.png"
        svg = output_dir / f"architecture-{level_name.lower().replace(' ', '-')}.svg"
        if segments:
            _render_view(
                png, svg,
                title="buildingSMART Duplex Apartment — source model projection",
                discipline="architecture",
                storey_name=level_name,
                elevation_m=common_level_facts[level_name]["elevations_m"][0],
                source_sha256=architecture_sha,
                segments=segments,
                labels=detail["space_labels"],
            )
        architecture_summary[level_name] = {
            "status": "RENDERED_REVIEW_CANDIDATE" if segments else "NO_RENDERABLE_GEOMETRY",
            "segment_count": len(segments),
            "geometry_success_count": detail["geometry_success_count"],
            "assigned_product_count": detail["assigned_product_count"],
            "accepted_entity_counts": detail["accepted_product_type_counts"],
            "png": png.name if segments else None,
            "svg": svg.name if segments else None,
        }

    discipline_sources = {
        "plumbing": [("combined_mep", "combined_mep")],
        # Electrical devices come from the separate electrical re-export and
        # cable-segment types from the combined MEP export (18 total source type
        # assignments); both are retained as separate source citations.
        "electrical": [("electrical", "electrical"), ("combined_mep", "combined_mep")],
        "heating": [("rooms_and_heating", "rooms_and_heating")],
        "ventilation": [("combined_mep", "combined_mep"), ("rooms_and_heating", "rooms_and_heating")],
    }
    views = []
    source_summaries = {}
    for discipline, source_keys in discipline_sources.items():
        for source_key, file_role in source_keys:
            model = models[source_key]
            unit_scale = float(calculate_unit_scale(model))
            type_index = build_type_index(model)
            model_levels = get_level_records(model)
            source_sha = materialized[source_key]["sha256"]
            source_summaries[source_key] = {
                "file": materialized[source_key]["file"],
                "sha256": source_sha,
                "bytes": materialized[source_key]["source_bytes"],
                "system_relationships": audit_systems(model),
                "declared_units_to_metre": unit_scale,
            }
            for level_name in ("Level 1", "Level 2"):
                entry = model_levels.get(level_name)
                if not entry:
                    views.append({
                        "discipline": discipline, "source_model": source_key,
                        "storey": level_name, "status": "STOREY_MISSING",
                    })
                    continue
                products, counts = select_products_by_type(
                    entry["products"], type_index,
                    DISCIPLINE_TYPE_ALLOWLIST[discipline],
                )
                segments, succeeded, skipped = render_product_footprints(
                    ifcopenshell, model, products,
                )
                base_stem = f"{discipline}-{source_key}-{level_name.lower().replace(' ', '-')}"
                png = output_dir / f"{base_stem}.png"
                svg = output_dir / f"{base_stem}.svg"
                background = architecture_segments.get(level_name)
                background_sha = architecture_sha if background else None
                context_endpoint_containment = None
                context_bounds = _segments_xy_bounds_m(background) if background else None
                service_bounds = _segments_xy_bounds_m(segments)
                if segments and background:
                    context_endpoint_containment = _segment_endpoint_bounds_containment(
                        segments, context_bounds, tolerance_m=0.5
                    )
                if segments:
                    _render_view(
                        png, svg,
                        title=f"buildingSMART Duplex Apartment — {discipline} discipline candidate",
                        discipline=discipline,
                        storey_name=level_name,
                        elevation_m=common_level_facts[level_name]["elevations_m"][0],
                        source_sha256=source_sha,
                        segments=segments,
                        labels=[],
                        background_segments=background,
                        background_sha256=background_sha,
                    )
                    status = "RENDERED_MODEL_DERIVED_REVIEW_CANDIDATE"
                else:
                    status = "NO_RENDERABLE_GEOMETRY"
                views.append({
                    "discipline": discipline,
                    "source_model": source_key,
                    "source_file": materialized[source_key]["file"],
                    "source_sha256": source_sha,
                    "storey": level_name,
                    "storey_global_id": levels[source_key][level_name]["global_id"],
                    "storey_elevation_m": levels[source_key][level_name]["elevation_m"],
                    "coordinate_frame": "IFC_WORLD_COORDINATES_SI_METRES",
                    "declared_units_to_metre": unit_scale,
                    "entity_type_allowlist": sorted(DISCIPLINE_TYPE_ALLOWLIST[discipline]),
                    "selected_entity_type_counts": counts,
                    "assigned_selected_product_count": len(products),
                    "geometry_success_count": succeeded,
                    "geometry_skipped_count": len(skipped),
                    "geometry_skipped_sample": skipped[:30],
                    "segment_count": len(segments),
                    "xy_bounds_m": service_bounds,
                    "architecture_xy_bounds_m": context_bounds,
                    "architecture_context_endpoint_containment_fraction_with_0_5m_tolerance": context_endpoint_containment,
                    "spatial_context_status": (
                        "MOST_SERVICE_ENDPOINTS_INSIDE_ARCHITECTURE_BOUNDS_DIAGNOSTIC_ONLY"
                        if context_endpoint_containment is not None and context_endpoint_containment >= 0.95
                        else "PARTIAL_OR_UNPROVEN_SPATIAL_OVERLAY"
                        if context_endpoint_containment is not None
                        else "NOT_COMPUTABLE"
                    ),
                    "storey_global_id_matches_architecture": (
                        levels[source_key][level_name]["global_id"] ==
                        levels["architecture"][level_name]["global_id"]
                    ),
                    "context_architecture_sha256": background_sha,
                    "png": png.name if segments else None,
                    "svg": svg.name if segments else None,
                    "status": status,
                    "positive_training_eligible": False,
                    "review_status": "PENDING_HUMAN_VISUAL_REVIEW",
                })

    limitations = [
        "Original source exports are IFC model data, not author-authored 2D drawing sheets.",
        "All four files contain zero IfcSystem, zero IfcDistributionPort and zero IfcRelConnectsPorts/IfcRelConnectsPortToElement relations.",
        "The electrical re-export contains devices but no IfcCableSegmentType; only the combined MEP model has 18 cable-segment type assignments across two levels.",
        "The plumbing candidate is filtered by IfcPipeSegmentType, IfcPipeFittingType, IfcSanitaryTerminalType and IfcValveType; it is not a verified complete connected sanitary network.",
        "Heating is rendered as a distinct service candidate from the rooms-and-heating export; it is not equivalent to a full ventilation/HVAC system.",
        "The ventilation candidate has only two duct-segment type assignments and two duct-fitting type assignments across the combined MEP and rooms/heating exports, plus fan type assignments; view quality and floor coverage must be judged from the produced images.",
        "No sizing, flow direction, balancing, circuit continuity, clash testing or engineering correctness is proved by these images.",
        "Architecture and services share storey GlobalIds/elevations in all four source models, but spatial co-registration and exact wall/room clearance still require review.",
        "All outputs are model-derived diagnostic candidates; no positive training admission, human approval or native host execution is claimed.",
    ]
    result = {
        "schema_version": "nextai.phase3.buildingsmart-duplex-discipline-views.v1",
        "candidate_id": CANDIDATE_ID,
        "source_repository": "https://github.com/buildingsmart-community/Community-Sample-Test-Files",
        "source_revision": SOURCE_COMMIT,
        "license": "CC BY 4.0",
        "attribution": "BSI (2020) Duplex Apartment Test Files, buildingSMART International. (C) original authors, CC BY 4.0.",
        "status": "MODEL_DERIVED_DISCIPLINE_VIEWS_RENDERED_HUMAN_REVIEW_REQUIRED",
        "common_level_alignment": common_level_facts,
        "architecture_views": architecture_summary,
        "source_models": source_summaries,
        "views": views,
        "limitations": limitations,
        "positive_training_eligible": False,
        "native_execution_claimed": False,
    }
    report_path = output_dir / "discipline-view-review.json"
    report_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    result = extract(args.output_dir)
    print(json.dumps({
        "candidate_id": result["candidate_id"],
        "status": result["status"],
        "common_level_alignment": result["common_level_alignment"],
        "architecture_views": result["architecture_views"],
        "views": [{
            "discipline": view.get("discipline"),
            "source_model": view.get("source_model"),
            "storey": view.get("storey"),
            "status": view.get("status"),
            "selected_entity_type_counts": view.get("selected_entity_type_counts"),
            "geometry_success_count": view.get("geometry_success_count"),
            "segment_count": view.get("segment_count"),
            "png": view.get("png"),
        } for view in result["views"]],
        "positive_training_eligible": False,
        "report": str(args.output_dir / "discipline-view-review.json"),
    }, indent=2))


if __name__ == "__main__":
    main()
