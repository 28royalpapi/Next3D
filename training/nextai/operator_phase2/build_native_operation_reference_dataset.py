#!/usr/bin/env python3
"""Build the source-linked, reference-derived NextAI native-operation learning corpus.

These records teach host-specific operation selection and procedure. They are
not claims that the operation was executed in a desktop host, and they never
count as native execution traces.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

HOSTS = ("autocad", "revit", "freecad", "bimcraft")
ALLOCATION = {"autocad": 2660, "revit": 2660, "freecad": 1140, "bimcraft": 1140}
SPLIT_RATIOS = {"train": 1.0, "validation": 0.1, "test": 0.1}
SHAPES = (
    "rectangular", "l_shaped", "c_shaped", "u_shaped", "t_shaped",
    "stepped", "irregular_polygon", "asymmetric", "cut_through",
)
STAGES = (
    "workspace_and_native_tool_fluency",
    "2d_drafting_sketching_and_selection",
    "architectural_reasoning_and_native_building",
    "coordinated_mep",
    "mechanical_geometry_and_assemblies",
    "image_to_native_reconstruction_and_recovery",
    "integrated_operator_and_persistence",
)
STAGE_ENDS = (9, 23, 49, 67, 82, 94, 100)

# These are operator-learning scenarios, not invented source drawings. They
# provide task context for documented native operations and deliberately span
# the design cases NextAI must generalise across.
SCENARIOS = {
    STAGES[0]: [
        ("workspace_inspection", "workflow", "Inspect the active drawing/model, identify its units, coordinate system, active level or workbench, view, and current selection before editing."),
        ("tool_discovery", "workflow", "Find the live callable command/API catalogue for this host and match the requested operation to its exact input schema."),
        ("design_intake", "architecture", "A client asks for a residential apartment. Establish the brief, bedroom and bathroom counts, plot/building envelope, levels, units, and missing constraints before drawing."),
        ("workspace_inspection", "workflow", "Resume an interrupted project safely: identify the active document and selected objects, then distinguish observed state from assumptions."),
    ],
    STAGES[1]: [
        ("native_line_operation", "architecture", "Draft a measured wall baseline using a native line operation, with explicit start/end coordinates and confirmed units."),
        ("native_arc_operation", "architecture", "Construct a curved wall or door-swing arc using a supported native arc method; collect the method-specific points and direction."),
        ("interactive_region_selection", "workflow", "Select only the highlighted room/region and verify the actual selected object identifiers before modifying it."),
        ("drawing_symbol_terminology_to_native", "architecture", "Interpret a door swing, window symbol, dimension line, centre line, hidden line, and section marker before choosing native geometry."),
        ("native_line_operation", "mechanical", "Create a dimensioned centreline or profile segment from a mechanical drawing, preserving the stated datum and units."),
        ("native_arc_operation", "mechanical", "Create an arc for a shaft shoulder, fillet profile, or circular feature using the drawing's stated radius or centre."),
    ],
    STAGES[2]: [
        ("floor_plan_create", "architecture", "Prepare a one-bedroom apartment layout with a living area, kitchen, bathroom, bedroom, entrance, and circulation."),
        ("floor_plan_create", "architecture", "Prepare a two-bedroom apartment with separate public and private zones and logical bathroom access."),
        ("floor_plan_create", "architecture", "Prepare a three-bedroom apartment with one ensuite and shared family bathroom; preserve room access and exterior windows."),
        ("four_bedroom_apartment_design", "architecture", "Plan a four-bedroom family apartment with a primary ensuite, shared bathrooms, living/dining, kitchen, storage, and circulation."),
        ("floor_plan_create", "architecture", "Plan a five-bedroom apartment and check that the room programme, circulation, and usable floor area fit the supplied envelope."),
        ("floor_plan_create", "architecture", "Plan a six-bedroom apartment; keep the public, private, service, and circulation zones coherent."),
        ("floor_plan_create", "architecture", "Plan an eight-bedroom apartment with a clear corridor strategy and independently accessible rooms."),
        ("floor_plan_create", "architecture", "Generalise the room-programme and circulation method to a ten-bedroom apartment without assuming that a small-apartment layout can simply be duplicated."),
        ("two_bedroom_variable_plot", "architecture", "Fit a two-bedroom apartment to a narrow/deep plot while keeping daylight, entrance access, and room adjacency legible."),
        ("stairs_doors_windows", "architecture", "Place a dog-leg stair with two runs and an intermediate landing; reserve the stairwell opening on the upper floor."),
        ("paired_three_bedroom_dogleg_identical_upper", "architecture", "Coordinate a three-bedroom ground and first-floor arrangement with a dog-leg stair, aligned structural grid, and verified upper-floor access."),
        ("distinct_ground_first_floor", "architecture", "Create distinct ground- and first-floor layouts for a duplex; do not blindly copy the ground floor when the upper-floor brief differs."),
        ("distinct_ground_first_floor", "architecture", "Interpret paired lower- and upper-storey reference sheets from one building, preserve level identities, and compare their different floor plates."),
        ("floor_plan_modify", "architecture", "Move a bedroom partition while preserving the entrance, window, door swing, room area, and adjacent wet-area locations."),
        ("floor_area_budget_optimization", "architecture", "Reconcile room target areas with the stated building envelope and report any unallocated or over-budget area."),
        ("footprint_shape_generalization", "architecture", "Develop a residential layout using a non-rectangular footprint shape and preserve its actual boundary."),
        ("footprint_shape_generalization", "architecture", "Develop a residential layout around an internal cut-through/void without filling the opening with arbitrary rooms."),
        ("elevation_generation", "architecture", "Derive front, rear, left, and right elevations from the same coordinated building model."),
        ("section_generation", "architecture", "Create a building section through the stair and double-height/void area, preserving level heights and slab openings."),
        ("stairs_doors_windows", "architecture", "Place hosted doors and windows on their intended walls and verify width, height, sill, head, handing, and swing."),
        ("architectural_plan_interpretation", "architecture", "Read an apartment floorplate: identify bedroom counts per apartment, bathrooms, living spaces, kitchen, corridors, balconies, and common stairs."),
        ("architectural_plan_interpretation", "architecture", "Compare several apartment typologies in one building floorplate; do not mistake the whole floor for one apartment."),
        ("architectural_plan_interpretation", "architecture", "Interpret a multi-storey apartment building and distinguish private apartment rooms from public corridor, lift, and staircase areas."),
    ],
    STAGES[3]: [
        ("architecture_linked_mep_generation", "mep", "Lay out building services on the same architectural level and reference rooms, shafts, openings, and building coordinates."),
        ("hvac_plan_to_native_dwg", "mep", "Interpret an HVAC floor plan with plant, supply and return ducts, terminals, dampers, and equipment tags."),
        ("hvac_coordination", "mep", "Route supply/return ducts between an air-handling unit and terminal devices; inspect connector direction and clearance from structure."),
        ("electrical_plan_to_native_dwg", "mep", "Interpret lighting, switching, socket outlets, distribution board, circuit references, and the drawing legend."),
        ("plumbing_plan_to_native_dwg", "mep", "Lay out hot/cold water, soil/waste/vent, fixtures, pipe sizes, slopes, and vertical risers."),
        ("mep_coordination", "mep", "Coordinate electrical, plumbing, and HVAC routes through the same shaft and floor opening; identify clashes rather than hiding them."),
        ("architecture_linked_mep_generation", "mep", "Keep the mechanical plant room, service risers, and floor terminals linked to the correct building levels."),
    ],
    STAGES[4]: [
        ("mechanical_detail_to_native_cad", "mechanical", "Interpret a dimensioned plate drawing with orthographic views, holes, slots, datum references, and a section detail."),
        ("mechanical_detail_to_native_cad", "mechanical", "Interpret a stepped shaft drawing with diameters, shoulders, keyways, threads, chamfers, and centreline references."),
        ("mechanical_detail_to_native_cad", "mechanical", "Interpret a flanged coupling drawing and separate the hub, bolt circle, bore, spacer, and fastener features."),
        ("mechanical_detail_to_native_cad", "mechanical", "Interpret a pillow-block bearing housing drawing with split cap, bore axis, mounting base, and component relationships."),
        ("mechanical_detail_to_native_cad", "mechanical", "Interpret a clevis bracket and pin with aligned holes, fork spacing, pin diameter, and datum scheme."),
        ("mechanical_detail_to_native_cad", "mechanical", "Interpret a hydraulic manifold drawing with ports, thread callouts, datum references, and surface finish notes."),
        ("mechanical_detail_to_native_cad", "mechanical", "Interpret a linear guide carriage drawing with rail, sliding block, end stops, and repeated hole patterns."),
        ("mechanical_assembly_to_native_cad", "mechanical", "Reconstruct an assembly from an exploded drawing and BOM; keep component identity and mating relationships explicit."),
        ("mechanical_detail_to_native_cad", "mechanical", "Read a first-angle orthographic drawing and distinguish front, top, side, section, and isometric views."),
        ("mechanical_detail_to_native_cad", "mechanical", "Read a third-angle drawing and do not transpose the side and top views."),
        ("mechanical_detail_to_native_cad", "mechanical", "Interpret a geometric-dimensioning-and-tolerancing feature control frame and datum reference frame without inventing missing tolerances."),
        ("mechanical_detail_to_native_cad", "mechanical", "Interpret a hole table, coordinate locations, slot size, thread note, and through/blind depth callouts."),
        ("mechanical_assembly_to_native_cad", "mechanical", "Build a feature sequence for a bracket: sketch, constrain, pad/extrude, pocket, fillet/chamfer, and inspect the resulting solid."),
        ("mechanical_assembly_to_native_cad", "mechanical", "Compare a STEP assembly with its drawing sheets and preserve component count, placements, and coordinate datums."),
    ],
    STAGES[5]: [
        ("drawing_to_native_reconstruction", "reconstruction", "Reconstruct a native editable drawing from a scanned plan while preserving dimensions, symbols, line types, room labels, and orientation."),
        ("drawing_to_native_reconstruction", "reconstruction", "Reconstruct a mechanical component from multiple orthographic views and a section, using only dimensions visible on the source sheet."),
        ("error_recovery", "workflow", "A preview reveals an open profile or invalid solid. Inspect the failing geometry, correct only the defective feature, recompute, and re-check."),
        ("error_recovery", "workflow", "A selected window/door is hosted on the wrong wall. Inspect the host relationship and correct it without shifting unrelated objects."),
        ("drawing_to_native_reconstruction", "reconstruction", "Compare the original and reconstructed floor plan using room topology, dimensions, opening locations, and circulation."),
        ("drawing_to_native_reconstruction", "reconstruction", "Extract a mechanical drawing's title block, views, dimensions, notes, BOM, and GD&T before generating geometry."),
    ],
    STAGES[6]: [
        ("native_save_close_reopen", "workflow", "Complete an approved native edit, inspect the result, save the project, and explain what must be checked after reopening."),
        ("native_save_close_reopen", "workflow", "Finish a multi-storey apartment model with separate floor plates, stairwell voids, hosted openings, and coordinated views; define the save/reopen verification."),
        ("native_save_close_reopen", "workflow", "Finish a mechanical assembly model and its drawing sheets; define geometry, feature-tree, and persistence checks."),
    ],
}

HOST_GUIDANCE = {
    "autocad": "AutoCAD is a drawing database and command/API host. Treat lines, arcs, polylines, blocks, dimensions and solids as AutoCAD entities; do not call them Revit Rooms or hosted BIM components.",
    "revit": "Revit is a semantic BIM host. Preserve categories, types, levels, hosts, room-bounding boundaries, family instances, stair edit scopes and MEP connector/system relationships.",
    "freecad": "FreeCAD is a parametric CAD/BIM host. Distinguish Draft geometry, Sketcher constraints, Part/PartDesign features, Arch/BIM objects and TechDraw views; recompute and inspect the feature tree.",
    "bimcraft": "BIMCraft operations are resolved from the connected project's live MCP tool list and list_commands result. Static command names are discovery hints only; use the exact live inputSchema.",
}
VERIFY = {
    "autocad": ["confirm database units and UCS", "inspect new ObjectIds/entities and geometry extents", "check closed boundaries/solid validity where applicable", "inspect dimensions and layers"],
    "revit": ["confirm active document and level IDs", "validate category, type, host and level references", "check room boundaries, stair run/landing and MEP connectors", "review transaction failures and warnings"],
    "freecad": ["confirm active document/workbench and units", "recompute the document", "check sketch constraints/remaining degrees of freedom", "inspect feature links, shape validity, solid count and bounding box"],
    "bimcraft": ["refresh live command list and exact schemas", "inspect model before and after the operation", "review dry-run and atomic batch receipts where available", "verify native element identifiers, categories, and relationships"],
}

def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()

def _stage_for_index(index: int, count: int) -> str:
    position = (index * 100) // max(count, 1)
    for stage, end in zip(STAGES, STAGE_ENDS):
        if position < end:
            return stage
    return STAGES[-1]

def _scenario_for(stage: str, index: int) -> tuple[str, str, str]:
    options = SCENARIOS[stage]
    return options[index % len(options)]

def _operation_for(host: str, stage: str, operations: list[dict[str, Any]], index: int) -> dict[str, Any]:
    host_ops = [item for item in operations if item.get("host") == host]
    if not host_ops:
        raise ValueError(f"No operations defined for {host}.")
    preferred = {
        "autocad": {
            STAGES[0]: {"acad.selection", "acad.transaction"},
            STAGES[1]: {"acad.line", "acad.polyline", "acad.arc", "acad.rectangle", "acad.circle", "acad.offset", "acad.trim", "acad.extend", "acad.move", "acad.copy", "acad.rotate", "acad.mirror", "acad.selection"},
            STAGES[2]: {"acad.line", "acad.polyline", "acad.arc", "acad.rectangle", "acad.circle", "acad.hatch", "acad.block_insert", "acad.offset", "acad.trim", "acad.extend", "acad.move", "acad.copy", "acad.rotate", "acad.mirror", "acad.dimension", "acad.aligned_dimension", "acad.layer", "acad.mtext"},
            STAGES[3]: {"acad.line", "acad.polyline", "acad.circle", "acad.block_insert", "acad.offset", "acad.trim", "acad.dimension", "acad.aligned_dimension", "acad.layer"},
            STAGES[4]: {"acad.line", "acad.arc", "acad.polyline", "acad.circle", "acad.extrude", "acad.revolve", "acad.sweep", "acad.union", "acad.subtract", "acad.intersect", "acad.fillet", "acad.chamfer", "acad.join", "acad.dimension", "acad.transaction"},
            STAGES[5]: {"acad.line", "acad.polyline", "acad.arc", "acad.circle", "acad.hatch", "acad.block_insert", "acad.dimension", "acad.aligned_dimension", "acad.mtext", "acad.selection"},
            STAGES[6]: {"acad.transaction", "acad.selection", "acad.dimension", "acad.layer", "acad.block_insert"},
        },
        "revit": {
            STAGES[0]: {"revit.wall", "revit.room", "revit.hosted"},
            STAGES[1]: {"revit.wall", "revit.hosted", "revit.floor", "revit.grid", "revit.dimension"},
            STAGES[2]: {"revit.wall", "revit.floor", "revit.room", "revit.hosted", "revit.door", "revit.window", "revit.level", "revit.grid", "revit.plan_view", "revit.ceiling", "revit.structural_column", "revit.beam", "revit.foundation", "revit.stairs", "revit.stair_run", "revit.roof", "revit.dimension", "revit.section"},
            STAGES[3]: {"revit.pipe", "revit.duct", "revit.conduit", "revit.cabletray", "revit.mep_fixture", "revit.hosted"},
            STAGES[4]: {"revit.wall", "revit.floor", "revit.hosted", "revit.stair_run"},
            STAGES[5]: {"revit.wall", "revit.floor", "revit.stairs", "revit.stair_run", "revit.duct", "revit.pipe", "revit.conduit", "revit.cabletray"},
            STAGES[6]: {"revit.floor", "revit.stairs", "revit.stair_run", "revit.roof", "revit.room", "revit.plan_view", "revit.section", "revit.dimension", "revit.sheet", "revit.viewport", "revit.load_family"},
        },
        "freecad": {
            STAGES[0]: {"freecad.line", "freecad.sketch"},
            STAGES[1]: {"freecad.line", "freecad.sketch", "freecad.sketch_geometry", "freecad.sketch_constraint", "freecad.body"},
            STAGES[2]: {"freecad.wall", "freecad.window", "freecad.sketch", "freecad.line", "freecad.draft_wire", "freecad.draft_rectangle", "freecad.draft_ortho_array", "freecad.draft_clone"},
            STAGES[3]: {"freecad.line", "freecad.sketch", "freecad.techdraw", "freecad.draft_wire"},
            STAGES[4]: {"freecad.partdesign", "freecad.sketch", "freecad.sketch_geometry", "freecad.sketch_constraint", "freecad.body", "freecad.pad", "freecad.pocket", "freecad.revolution", "freecad.fillet", "freecad.chamfer", "freecad.part_box", "freecad.additive_pipe", "freecad.hole", "freecad.subtractive_loft", "freecad.draft_ortho_array"},
            STAGES[5]: {"freecad.techdraw", "freecad.sketch", "freecad.partdesign", "freecad.pad", "freecad.pocket", "freecad.revolution", "freecad.techdraw_view", "freecad.techdraw_page", "freecad.techdraw_section", "freecad.techdraw_dimension", "freecad.step_export"},
            STAGES[6]: {"freecad.techdraw", "freecad.partdesign", "freecad.wall", "freecad.techdraw_view", "freecad.techdraw_page", "freecad.techdraw_section", "freecad.techdraw_dimension", "freecad.step_export", "freecad.draft_clone"},
        },
        "bimcraft": {
            STAGES[0]: {"bimcraft.inspect", "bimcraft.catalogue"},
            STAGES[1]: {"bimcraft.catalogue", "bimcraft.execute"},
            STAGES[2]: {"bimcraft.new", "bimcraft.level", "bimcraft.grid", "bimcraft.wall", "bimcraft.openings", "bimcraft.room", "bimcraft.column", "bimcraft.ceiling", "bimcraft.floor_roof", "bimcraft.stair", "bimcraft.ramp", "bimcraft.railing", "bimcraft.shaft", "bimcraft.dormer", "bimcraft.views"},
            STAGES[3]: {"bimcraft.catalogue", "bimcraft.inspect", "bimcraft.execute", "bimcraft.pipe", "bimcraft.conduit"},
            STAGES[4]: {"bimcraft.catalogue", "bimcraft.inspect", "bimcraft.execute", "bimcraft.beam", "bimcraft.footing", "bimcraft.column"},
            STAGES[5]: {"bimcraft.inspect", "bimcraft.catalogue", "bimcraft.views", "bimcraft.section", "bimcraft.elevation", "bimcraft.render"},
            STAGES[6]: {"bimcraft.execute", "bimcraft.inspect", "bimcraft.views", "bimcraft.sheet", "bimcraft.place_view", "bimcraft.export", "bimcraft.undo"},
        },
    }[host][stage]
    candidates = [item for item in host_ops if item.get("id") in preferred]
    if not candidates:
        candidates = host_ops
    return candidates[index % len(candidates)]

def _source_index(catalog: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result = {item["id"]: item for item in catalog.get("sources", [])}
    if not result:
        raise ValueError("Operation-reference catalog has no source links.")
    for item in result.values():
        if not str(item.get("url", "")).startswith("https://"):
            raise ValueError(f"Invalid source URL for {item.get('id')}.")
    return result

def _record(host: str, stage: str, index: int, operation: dict[str, Any],
            sources: dict[str, dict[str, Any]], shape_index: int) -> dict[str, Any]:
    family, domain, scenario = _scenario_for(stage, index)
    shape = SHAPES[shape_index % len(SHAPES)]
    source_ids = operation.get("source_ids") or []
    source_refs = []
    for source_id in source_ids:
        if source_id not in sources:
            raise ValueError(f"Operation {operation.get('id')} references missing source {source_id}.")
        src = sources[source_id]
        source_refs.append({
            "id": src["id"], "title": src.get("title"), "publisher": src.get("publisher"),
            "url": src["url"], "source_kind": src.get("source_kind"),
        })
    native_identifier = str(operation.get("native_identifier") or "").strip()
    if not native_identifier:
        raise ValueError(f"Operation {operation.get('id')} has no native identifier.")
    parameters = operation.get("parameters") or []
    ui = operation.get("ui_surface") or None
    detail = {
        "record_type": "reference_derived_native_operation_procedure",
        "host": host,
        "operation_id": operation["id"],
        "operation_label": operation.get("label", ""),
        "documented_native_identifier": native_identifier,
        "ui_or_command_surface": ui,
        "required_parameter_contract": parameters,
        "documented_sources": source_refs,
        "host_semantics": HOST_GUIDANCE[host],
        "procedure": [
            "Inspect the active host, product version, document, units, coordinate system, level/workbench/view and selection.",
            "Discover the live adapter operation and its complete argument schema. Match the documented native identifier to that live schema; never assume a toolbar label or static command name is callable.",
            "Confirm missing design inputs with the user. Do not invent dimensions, object IDs, types, family symbols, levels, hosts, connector IDs or system types.",
            "Prepare the smallest coherent operation using the required parameters and the host's native object semantics.",
            "For architectural floor plans, treat room rectangles as non-overlapping space regions, not separately closed wall boxes. Create the four-sided external perimeter once, then create each interior/shared partition once from the deduplicated room-boundary graph. Never draw nested room rectangles inside the building envelope.",
            "Present the proposed change and obtain the required approval before mutation.",
            "Execute only through the operation exposed by the live host adapter, then inspect the returned native objects and measured result.",
        ],
        "verification_checks": VERIFY[host],
        "execution_status": "REFERENCE_PROCEDURE_NOT_EXECUTED",
        "native_execution_evidence": False,
        "counts_toward_native_trace_quota": False,
    }
    user = (
        f"I'm working in {host}. {scenario} The current training case is a {shape.replace('_', ' ')} "
        f"footprint where relevant. Explain the correct host-native operation for this step, its required "
        "inputs, and how NextAI should verify it before moving to the next operation."
    )
    assistant = json.dumps(detail, ensure_ascii=False, sort_keys=True)
    return {
        "record_id": f"opref-{host}-{index:05d}",
        "record_type": "reference_derived_native_operation_procedure",
        "phase": "operator_phase2",
        "application": host,
        "host_scope": [host],
        "domain": domain,
        "scenario_family": family,
        "curriculum_stage": stage,
        "operation_id": operation["id"],
        "source_ids": source_ids,
        "source_urls": [item["url"] for item in source_refs],
        "split_group": f"opref:{host}:{index:05d}",
        "reference_derived_operation_training_record": True,
        "native_execution_evidence": False,
        "counts_toward_native_trace_quota": False,
        "footprint_shape": shape if stage == STAGES[2] else None,
        "messages": [
            {"role": "system", "content": f"You are NextAI, a careful {host} engineering CAD/BIM operator. Learn documented procedures, use live schemas, and never report an unexecuted procedure as a completed action. Architectural rule: room rectangles are space regions, not individual closed wall boxes. Create one external perimeter and each internal/shared partition once from the deduplicated room-boundary network; never create nested room rectangles inside the outer envelope."},
            {"role": "user", "content": user},
            {"role": "assistant", "content": assistant},
        ],
        "images": [],
    }

def build_dataset(catalog_path: Path, plan_pack: Path, output_dir: Path,
                  train_allocation: dict[str, int] = ALLOCATION) -> dict[str, Any]:
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    if catalog.get("schema_version") != "nextai.native-operation-reference-catalog.v1":
        raise ValueError("Unsupported native operation reference catalogue.")
    sources = _source_index(catalog)
    operations = catalog.get("operations") or []
    plan_manifest_path = plan_pack / "manifest.json"
    if not plan_manifest_path.is_file():
        raise FileNotFoundError("The 200-plan architectural pack must be built before operation SFT.")
    plan_manifest = json.loads(plan_manifest_path.read_text(encoding="utf-8"))
    if plan_manifest.get("status") != "PASS" or plan_manifest.get("license") != "CC-BY-4.0":
        raise ValueError("Architectural plan pack must have a verified PASS / CC-BY-4.0 manifest.")
    plan_count = int(plan_manifest.get("selected_training_plan_count", 0))
    if plan_count < 200:
        raise ValueError(f"At least 200 training plans are required; found {plan_count}.")
    # A plan corpus may declare additional residential diversity checks. Require
    # these when the enhanced apartment-aware builder is used.
    typology_count = int(plan_manifest.get("distinct_apartment_typology_count", 0))
    paired_count = int(plan_manifest.get("paired_storey_group_count", 0))
    bedroom_coverage = set(int(value) for value in plan_manifest.get("apartment_bedroom_count_coverage", []))
    stair_count = int(plan_manifest.get("staircase_reference_records", 0))
    # The architectural pack records apartment counts, source room-programme
    # typologies and bedroom coverage for each of its 200 complete building plans.
    # Do not confuse those embedded source summaries with separately rendered
    # apartment-unit crop images, which are an optional second-stage enhancement.
    embedded_apartment_count = sum(
        int(
            record.get(
                "apartment_count",
                len(record.get("apartment_typologies") or []),
            ) or 0
        )
        for record in plan_manifest.get("records", [])
        if record.get("split") == "train"
    )
    embedded_unit_signatures = {
        signature
        for record in plan_manifest.get("records", [])
        if record.get("split") == "train"
        for signature in record.get("apartment_typology_signatures", [])
    }
    embedded_bedroom_coverage = {
        int(apartment.get("bedrooms", 0))
        for record in plan_manifest.get("records", [])
        if record.get("split") == "train"
        for apartment in record.get("apartment_typologies", [])
        if int(apartment.get("bedrooms", 0)) >= 1
    }
    if typology_count < 30:
        raise ValueError(f"Need at least 30 distinct apartment typologies; found {typology_count}.")
    if paired_count < 30:
        raise ValueError(f"Need at least 30 paired-storey building references; found {paired_count}.")
    if not {1, 2, 3}.issubset(bedroom_coverage):
        raise ValueError(f"Reference pack must include at least 1BR, 2BR and 3BR apartments; found {sorted(bedroom_coverage)}.")
    if stair_count < 30:
        raise ValueError(f"Reference pack must include at least 30 stair-containing floorplans; found {stair_count}.")
    if plan_manifest.get("paired_storeys_are_same_duplex_unit") is not False:
        raise ValueError("Paired storey references must not be mislabelled as a verified duplex apartment.")
    if embedded_apartment_count < 200:
        raise ValueError(
            f"The selected building plans must represent at least 200 residential apartment instances; "
            f"source graph summaries contain {embedded_apartment_count}."
        )
    if len(embedded_unit_signatures) < 30:
        raise ValueError(
            f"The selected building plans must include at least 30 observed apartment typologies; "
            f"found {len(embedded_unit_signatures)}."
        )
    if not {1, 2, 3}.issubset(embedded_bedroom_coverage):
        raise ValueError(
            f"The source room graphs must cover 1BR, 2BR and 3BR apartments; "
            f"found {sorted(embedded_bedroom_coverage)}."
        )
    # The main 200-plan architectural pack contains source room graphs and
    # apartment-unit typology summaries. Individually cropped/rendered apartment
    # images are an optional enhancement and must not block the 7,600 operation
    # curriculum. When that optional pack is present, validate it rigorously.
    unit_manifest_path = plan_pack / "apartment_units" / "manifest.json"
    unit_pack_status = "NOT_MATERIALIZED_OPTIONAL"
    unit_manifest: dict[str, Any] = {}
    if unit_manifest_path.is_file():
        try:
            from build_apartment_unit_plan_corpus import validate_apartment_unit_pack
            unit_validation = validate_apartment_unit_pack(plan_pack)
        except Exception as exc:
            raise ValueError(f"Optional individual apartment unit pack failed asset/hash/split validation: {exc}") from exc
        unit_manifest = json.loads(unit_manifest_path.read_text(encoding="utf-8"))
        if unit_manifest.get("status") != "PASS" or int(unit_manifest.get("training_apartment_unit_count", 0)) < 200:
            raise ValueError("Optional individual apartment unit pack did not pass its 200-plan gate.")
        if unit_manifest.get("manifest_sha256") != plan_manifest.get("apartment_unit_reference_manifest_sha256"):
            raise ValueError("Main architectural pack does not pin the exact apartment-unit manifest SHA-256.")
        if unit_validation.get("status") != "PASS":
            raise ValueError("Optional apartment-unit geometry/image validation did not PASS.")
        unit_pack_status = "PASS"

    output_dir.mkdir(parents=True, exist_ok=True)
    splits: dict[str, dict[str, list[dict[str, Any]]]] = {}
    totals: dict[str, dict[str, int]] = {}
    all_shape_coverage: dict[str, set[str]] = {host: set() for host in HOSTS}
    for split, ratio in SPLIT_RATIOS.items():
        host_counts = {
            host: int(train_allocation[host] if split == "train" else round(train_allocation[host] * ratio))
            for host in HOSTS
        }
        totals[split] = host_counts
        splits[split] = {host: [] for host in HOSTS}
        for host in HOSTS:
            for index in range(host_counts[host]):
                stage = _stage_for_index(index, host_counts[host])
                operation = _operation_for(host, stage, operations, index)
                record = _record(host, stage, index, operation, sources, index % len(SHAPES))
                record["record_id"] = f"opref-{host}-{split}-{index:05d}"
                record["split_group"] = f"opref:{host}:{split}:{index:05d}"
                record["split"] = split
                if stage == STAGES[2]:
                    all_shape_coverage[host].add(record["footprint_shape"])
                splits[split][host].append(record)

    missing = {host: sorted(set(SHAPES) - shapes) for host, shapes in all_shape_coverage.items()}
    if any(missing.values()):
        raise ValueError("Every host must cover all nine footprint shapes in architectural learning scenarios: " + json.dumps(missing))

    split_counts: dict[str, int] = {}
    for split in ("train", "validation", "test"):
        path = output_dir / f"{split}.jsonl"
        rows = [row for host in HOSTS for row in splits[split][host]]
        # Deterministic interleave prevents long runs of one host in the file.
        rows.sort(key=lambda item: (STAGES.index(item["curriculum_stage"]), item["application"], item["record_id"]))
        with path.open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
        split_counts[split] = len(rows)

    catalog_hash = sha256(catalog_path)
    expected_train_count = sum(train_allocation.values())
    manifest = {
        "schema_version": "nextai.operator-phase2-dataset.v1",
        "status": "PASS",
        "phase": "operator_phase2",
        "training_is_operator_only": True,
        "training_evidence_class": "reference_derived_native_operation_procedure",
        "training_record_count": expected_train_count,
        "validation_record_count": split_counts["validation"],
        "test_record_count": split_counts["test"],
        "training_allocation_actual": dict(train_allocation),
        "training_allocation_target": dict(train_allocation),
        "split_allocation_counts": totals,
        "native_trace_training_records": 0,
        "reference_derived_operation_training_records": expected_train_count,
        "operation_reference_records_are_native_traces": False,
        "native_trace_evidence_required": False,
        "native_execution_evidence": False,
        "native_execution_trace_count": 0,
        "execution_receipts_present": False,
        "native_host_acceptance_status": "DEFERRED_POST_TRAINING",
        "native_host_acceptance_actual_desktop": False,
        "native_host_acceptance_required_before_gpu_submission": False,
        "training_requires_post_training_desktop_release_gate": True,
        "architectural_reference_pack_status": "PASS",
        "architectural_reference_license": "CC-BY-4.0",
        "distinct_architectural_reference_plan_count": plan_count,
        "distinct_apartment_typology_count": typology_count,
        "apartment_bedroom_count_coverage": sorted(bedroom_coverage),
        "embedded_residential_apartment_instance_count": embedded_apartment_count,
        "embedded_apartment_typology_count": len(embedded_unit_signatures),
        "embedded_apartment_bedroom_count_coverage": sorted(embedded_bedroom_coverage),
        "selected_apartment_unit_count": int(unit_manifest.get("training_apartment_unit_count", 0)),
        "distinct_apartment_unit_typology_count": int(unit_manifest.get("distinct_training_typology_count", 0)),
        "apartment_unit_bedroom_count_coverage": unit_manifest.get("training_bedroom_count_coverage", []),
        "apartment_unit_reference_pack_status": unit_pack_status,
        "apartment_unit_reference_manifest_sha256": unit_manifest.get("manifest_sha256"),
        "paired_storey_group_count": paired_count,
        "staircase_reference_records": stair_count,
        "paired_storeys_are_same_duplex_unit": False,
        "footprint_shape_coverage": list(SHAPES),
        "required_footprint_shapes": list(SHAPES),
        "host_footprint_shape_coverage": {host: sorted(values) for host, values in all_shape_coverage.items()},
        "operation_reference_catalog_sha256": catalog_hash,
        "operation_reference_source_count": len(sources),
        "source_register": [
            {
                "id": item["id"], "title": item.get("title"),
                "publisher": item.get("publisher"), "url": item["url"],
                "source_kind": item.get("source_kind"),
                "license_note": item.get("license_note"),
            }
            for item in catalog.get("sources", [])
        ],
        "cross_host_mep_allocation_confirmed": False,
        "phase_two_optimizer_steps_target": 10000,
        "model_initialization": "verified phase-one 6000-step adapter weights only; phase-two optimizer/scheduler start fresh",
        "operator_dialogue_examples_are_separate": True,
        "architectural_reference_examples_are_separate": True,
        "mechanical_drawing_references_are_separate": True,
        "native_host_acceptance_status_note": "Actual desktop acceptance is a post-training release gate; no live desktop execution is claimed by this corpus.",
        "artifacts": {
            split: {"sft_path": f"{split}.jsonl", "records": split_counts[split], "sha256": sha256(output_dir / f"{split}.jsonl")}
            for split in ("train", "validation", "test")
        },
    }
    manifest_path = output_dir / "dataset_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (output_dir / "operation_reference_source_register.json").write_text(
        json.dumps(manifest["source_register"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return manifest

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--architectural-reference-pack", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    manifest = build_dataset(args.catalog, args.architectural_reference_pack, args.output_dir)
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
