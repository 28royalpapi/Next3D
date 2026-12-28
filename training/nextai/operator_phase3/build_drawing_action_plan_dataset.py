#!/usr/bin/env python3
"""Build Phase 3 drawing-to-native-action-plan supervision.

This dataset teaches drawing interpretation, host-specific capability selection and
safe ordered native action planning. It deliberately does NOT claim that a CAD/BIM
application executed any proposed action. Verified desktop traces remain a separate
evidence class and release gate.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

HOSTS = ("autocad", "revit", "freecad", "bimcraft")
SPLITS = ("train", "validation", "test")
CATALOGUE_PATH = Path("training/nextai/operator_phase2/native_operation_reference_catalog.v1.json")
REFERENCE_INVENTORY_PATH = Path("training/nextai/operator_phase3/phase3_reference_asset_inventory.v1.json")
PRINCIPLES_PATH = Path("training/nextai/operator_phase3/phase3_architectural_principles_and_interactive_editing.md")
ACTION_PLAN_SCHEMA = "nextai.phase3.drawing-action-plan-dataset.v1"

APPROVED_SHEETS = (
    {
        "sheet_id": "A-201",
        "path": "training/nextai/operator_phase3/reference_images/approved_innerscene_ground_floor_A-201.png",
        "source_group": "innerscene-17x9m-house",
        "split": "train",
        "discipline": "architecture",
        "level": "ground",
        "title": "Ground floor plan",
        "license": "CC0-1.0",
        "observations": {
            "building_family": "same 17 x 9 m two-storey house as A-202 and E-101",
            "scale": "1:100",
            "units": "mm",
            "visible_spaces": ["family", "powder", "kitchen", "living", "foyer", "dining", "garage", "pantry", "mud/laundry", "porch"],
            "visible_features": ["external perimeter", "internal partitions", "door swings", "window openings", "grid references", "dimensions", "central dog-leg / half-turn stair"],
            "coordination": ["preserve the stair position for upper-floor alignment", "preserve room adjacency and circulation", "do not create a wall through a door or window opening"],
        },
        "source_reading_targets": {
            "dimension_status": "visually_read_from_existing_dimension_strings; verify again against raster and source requirements before native mutation",
            "dimension_schedule": [
                {"id": "A-201-overall-width", "value": 17000, "unit": "mm", "direction": "x", "status": "visually_measured", "evidence": "overall dimension string along the lower edge of the plan"},
                {"id": "A-201-overall-depth", "value": 9000, "unit": "mm", "direction": "y", "status": "visually_measured", "evidence": "overall vertical dimension string at the right side of the plan"},
            ],
            "grid_axes": {"x": ["1", "2", "3", "4", "5"], "y": ["A", "B", "C", "D", "E"]},
            "room_labels": ["FAMILY", "POWDER", "KITCHEN", "PANTRY", "MUD/LAUNDRY", "LIVING", "FOYER", "DINING", "GARAGE", "PORCH"],
            "observed_relationships": ["garage is attached to the right side of the ground floor", "central dog-leg/half-turn stair is between the main room zones", "door swing arcs and window wall interruptions are visible"],
            "unknowns_not_to_invent": ["wall thickness unless dimensioned separately", "individual room dimensions where text is not legible", "wall/door/window heights", "stair riser and tread dimensions"],
        },
    },
    {
        "sheet_id": "A-202",
        "path": "training/nextai/operator_phase3/reference_images/approved_innerscene_first_floor_A-202.png",
        "source_group": "innerscene-17x9m-house",
        "split": "train",
        "discipline": "architecture",
        "level": "upper",
        "title": "Upper / first floor plan",
        "license": "CC0-1.0",
        "observations": {
            "building_family": "same 17 x 9 m two-storey house as A-201 and E-101",
            "scale": "1:100",
            "units": "mm",
            "visible_spaces": ["primary bedroom", "ensuite", "walk-in closet", "study", "hall bathroom", "bedroom 2", "bedroom 3", "landing"],
            "visible_features": ["stair and landing", "room partitions", "door swings", "window openings", "grid references", "dimensions", "garage roof below"],
            "coordination": ["align stair and stairwell with A-201", "keep the upper floor distinct from the ground floor", "preserve room adjacency, circulation and openings"],
        },
        "source_reading_targets": {
            "dimension_status": "visually_read_from_existing_dimension_strings; validate exact readings against the source raster before mutation",
            "dimension_schedule": [
                {"id": "A-202-upper-plate-width", "value": 10000, "unit": "mm", "direction": "x", "status": "visually_measured", "evidence": "overall dimension string along the lower edge of the upper-floor plan"},
                {"id": "A-202-upper-plate-depth", "value": 9000, "unit": "mm", "direction": "y", "status": "visually_measured", "evidence": "overall vertical dimension string at the right side of the upper-floor plan"},
            ],
            "grid_axes": {"x": ["1", "2", "3", "4"], "y": ["A", "B", "C", "D"]},
            "room_labels": ["PRIMARY BED", "ENSUITE", "WIC", "STUDY", "HALL BATH", "BED 2", "BED 3", "LANDING"],
            "observed_relationships": ["upper-floor footprint is distinct from the 17 m ground-floor overall envelope", "garage roof is shown below to the right and is not an upper-floor room", "stair/landing aligns vertically with A-201"],
            "unknowns_not_to_invent": ["individual room sizes not legible from the preview", "floor-to-floor height", "slab thickness", "clear ceiling height", "stair riser/tread geometry"],
        },
    },
    {
        "sheet_id": "E-101",
        "path": "training/nextai/operator_phase3/reference_images/approved_innerscene_electrical_E-101.png",
        "source_group": "innerscene-17x9m-house",
        "split": "train",
        "discipline": "electrical",
        "level": "ground",
        "title": "Electrical and lighting plan",
        "license": "CC0-1.0",
        "observations": {
            "building_family": "same 17 x 9 m two-storey house as A-201 and A-202",
            "scale": "1:100",
            "units": "mm",
            "visible_features": ["lighting symbols", "switch symbols", "receptacle / outlet symbols", "room layout", "electrical legend"],
            "coordination": ["relate devices to the architectural rooms", "preserve symbol types from the legend", "do not invent voltage, load, circuit capacity or cable sizing"],
        },
        "source_reading_targets": {
            "dimension_status": "visually_read_from_the_existing_sheet_dimension_strings",
            "dimension_schedule": [
                {"id": "E-101-plan-width", "value": 10000, "unit": "mm", "direction": "x", "status": "visually_measured", "evidence": "overall dimension string below the electrical floor plan"},
                {"id": "E-101-plan-depth", "value": 8000, "unit": "mm", "direction": "y", "status": "visually_measured", "evidence": "overall vertical dimension string at the left of the electrical floor plan"},
            ],
            "visible_rooms": ["FAMILY", "POWDER", "KITCHEN", "LIVING", "STAIR", "FOYER", "PANTRY", "MUD/LAUNDRY", "DINING"],
            "visible_symbols": ["ceiling-light symbol", "outlet/receptacle symbol", "switch symbol", "legend table"],
            "legend_policy": "Read the actual legend rows and map each drawn symbol by its source label; do not infer an unreadable legend row from icon appearance alone.",
            "unknowns_not_to_invent": ["voltage", "connected load", "circuit rating", "wire gauge", "breaker size", "unshown conduit routes"],
        },
    },
    {
        "sheet_id": "PL-DETAIL",
        "path": "training/nextai/operator_phase3/reference_images/approved_innerscene_plumbing_detail_generic.png",
        "source_group": "innerscene-generic-plumbing-detail",
        "split": "validation",
        "discipline": "plumbing",
        "level": "enlarged-detail",
        "title": "Generic kitchen and bathroom plumbing detail",
        "license": "CC0-1.0",
        "observations": {
            "building_family": "separate generic kitchen/bathroom detail; NOT the 17 x 9 m house",
            "scale": "1:25",
            "units": "mm",
            "visible_features": ["kitchen fixture layout", "bathroom fixtures", "hot/cold water routes", "waste/drain routes", "fixture connections", "detail dimensions"],
            "coordination": ["keep kitchen and bathroom as separate details", "preserve only dimensions and labels legible on the source", "do not invent pipe diameter, pressure, fall, code compliance or unseen riser routing"],
        },
        "source_reading_targets": {
            "dimension_status": "visually_read_from_the_existing_detail_dimension_strings",
            "dimension_schedule": [
                {"id": "PL-DETAIL-kitchen-width", "value": 3000, "unit": "mm", "direction": "x", "status": "visually_measured", "evidence": "dimension string below the kitchen enlarged plan"},
                {"id": "PL-DETAIL-kitchen-depth", "value": 3500, "unit": "mm", "direction": "y", "status": "visually_measured", "evidence": "vertical dimension string at the right side of the kitchen plan"},
                {"id": "PL-DETAIL-bathroom-width", "value": 2500, "unit": "mm", "direction": "x", "status": "visually_measured", "evidence": "dimension string below the bathroom enlarged plan"},
                {"id": "PL-DETAIL-bathroom-depth", "value": 2000, "unit": "mm", "direction": "y", "status": "visually_measured", "evidence": "vertical dimension string at the right side of the bathroom plan"},
            ],
            "separate_detail_views": ["KITCHEN / COCINA 1:25", "BATHROOM / BAÑO 1:25"],
            "visible_route_families": ["hot/cold supply linework", "waste/drain linework", "fixture connection linework", "direction arrows"],
            "legend_policy": "Use only the actual line labels/notes visible on the sheet to classify supply and waste routes; do not infer route size or pressure from colour.",
            "unknowns_not_to_invent": ["pipe diameter unless explicitly legible in a leader", "pressure", "fixture flow rate", "waste gradient unless explicitly labelled", "vent/soil stack connection outside the detail", "code compliance"],
        },
    },
)

RUNTIME_TOOLS = {
    "autocad": [
        {"tool_id": "autocad.inspect_drawing", "purpose": "Read active DWG entity count and drawing units.", "read_only": True, "status": "source_implemented_not_desktop_accepted", "arguments": {}},
        {"tool_id": "autocad.create_line", "purpose": "Create one native DWG LINE with measured endpoints.", "read_only": False, "status": "source_implemented_not_desktop_accepted", "arguments": {"start": "3D point", "end": "3D point", "units": ["mm", "cm", "m", "in", "ft"], "coordinate_system": "world"}},
        {"tool_id": "autocad.create_polyline", "purpose": "Create a connected native polyline.", "read_only": False, "status": "source_implemented_not_desktop_accepted", "arguments": {"vertices": "ordered points", "closed": "boolean", "elevation": "number", "units": ["mm", "cm", "m", "in", "ft"], "coordinate_system": "world", "layer": "optional layer name"}},
        {"tool_id": "autocad.create_circle", "purpose": "Create a native circle.", "read_only": False, "status": "source_implemented_not_desktop_accepted", "arguments": {"center": "3D point", "radius": "positive number", "units": ["mm", "cm", "m", "in", "ft"], "coordinate_system": "world"}},
        {"tool_id": "autocad.create_arc", "purpose": "Create a native circular arc from center/radius/angles.", "read_only": False, "status": "source_implemented_not_desktop_accepted", "arguments": {"center": "3D point", "radius": "positive number", "start_angle_degrees": "number", "end_angle_degrees": "number", "units": ["mm", "cm", "m", "in", "ft"], "coordinate_system": "world"}},
        {"tool_id": "autocad.modify_line", "purpose": "Modify endpoints of one existing LINE by native object handle; this is not a general OFFSET/TRIM/EXTEND adapter.", "read_only": False, "status": "limited_source_implementation_not_desktop_accepted", "arguments": {"object_handle": "native handle", "start": "3D point", "end": "3D point", "units": ["mm", "cm", "m", "in", "ft"], "coordinate_system": "world"}},
        {"tool_id": "autocad.create_floor_plan", "purpose": "Invoke the AutoCAD native floor-plan builder through a floor_plan_json string.", "read_only": False, "status": "composite_builder_source_implemented_not_desktop_accepted", "arguments": {"floor_plan_json": "validated JSON encoded as a string"}},
        {"tool_id": "autocad.create_mep_schematic", "purpose": "Create an editable 2D MEP schematic from mep_drawing_json; not engineering sizing or code approval.", "read_only": False, "status": "schematic_builder_source_implemented_not_desktop_accepted", "arguments": {"mep_drawing_json": "validated JSON encoded as a string"}},
        {"tool_id": "autocad.undo_native_action", "purpose": "Reverse a previous verified NextAI operation in the active DWG.", "read_only": False, "status": "source_implemented_not_desktop_accepted", "arguments": {"target_request_id": "prior successful request ID"}},
    ],
    "revit": [
        {"tool_id": "revit.inspect_project", "purpose": "Inspect the active Revit project.", "read_only": True, "status": "source_implemented_not_desktop_accepted", "arguments": {}},
        {"tool_id": "revit.create_model_curve", "purpose": "Create a native model curve in project internal coordinates.", "read_only": False, "status": "source_implemented_not_desktop_accepted", "arguments": {"start": "3D point", "end": "3D point", "units": "mm", "coordinate_system": "project_internal_origin"}},
        {"tool_id": "revit.create_detail_curve", "purpose": "Create a view-specific detail curve, not a model wall.", "read_only": False, "status": "source_implemented_not_desktop_accepted", "arguments": {"start": "3D point", "end": "3D point", "units": "mm", "coordinate_system": "active_view_plane"}},
        {"tool_id": "revit.modify_model_curve", "purpose": "Modify endpoints of an existing model curve by ElementId.", "read_only": False, "status": "limited_source_implementation_not_desktop_accepted", "arguments": {"element_id": "numeric ElementId string", "start": "3D point", "end": "3D point", "units": "mm", "coordinate_system": "project_internal_origin"}},
        {"tool_id": "revit.create_floor_plan", "purpose": "Invoke native Revit floor-plan builder; it creates real Revit walls/rooms/openings subject to its supported contract, levels and loaded families.", "read_only": False, "status": "composite_builder_source_implemented_not_desktop_accepted", "arguments": {"floor_plan_json": "validated JSON encoded as a string"}},
        {"tool_id": "revit.create_mep_schematic", "purpose": "Creates native DetailCurve/TextNote schematic annotation only; NOT connected Pipe/Duct/CableTray/Conduit systems.", "read_only": False, "status": "schematic_only_source_implemented_not_desktop_accepted", "arguments": {"mep_drawing_json": "validated JSON encoded as a string"}},
        {"tool_id": "revit.undo_native_action", "purpose": "Reverse a previous verified NextAI operation in the active Revit document.", "read_only": False, "status": "source_implemented_not_desktop_accepted", "arguments": {"target_request_id": "prior successful request ID"}},
    ],
    "freecad": [
        {"tool_id": "freecad.inspect_document", "purpose": "Inspect active FreeCAD document objects.", "read_only": True, "status": "source_implemented_not_desktop_accepted", "arguments": {}},
        {"tool_id": "freecad.create_draft_line", "purpose": "Create one native Draft line.", "read_only": False, "status": "source_implemented_not_desktop_accepted", "arguments": {"start": "3D point in mm", "end": "3D point in mm", "units": "mm", "coordinate_system": "document_world"}},
        {"tool_id": "freecad.create_draft_wire", "purpose": "Create a native Draft wire/polyline.", "read_only": False, "status": "source_implemented_not_desktop_accepted", "arguments": {"points": "ordered 3D points in mm", "closed": "boolean", "units": "mm", "coordinate_system": "document_world"}},
        {"tool_id": "freecad.create_draft_circle", "purpose": "Create a native Draft circle.", "read_only": False, "status": "source_implemented_not_desktop_accepted", "arguments": {"center": "3D point in mm", "radius": "positive number", "units": "mm", "coordinate_system": "document_world"}},
        {"tool_id": "freecad.create_draft_dimension", "purpose": "Create a native Draft dimension using the exact live schema.", "read_only": False, "status": "source_implemented_not_desktop_accepted", "arguments": "discover from the host live schema; do not infer or invent missing fields"},
        {"tool_id": "freecad.modify_draft_line", "purpose": "Modify one native Draft line using its verified object identity.", "read_only": False, "status": "limited_source_implementation_not_desktop_accepted", "arguments": "discover from the host live schema"},
        {"tool_id": "freecad.create_floor_plan", "purpose": "Invoke the native FreeCAD Draft/Arch/Part floor-plan builder.", "read_only": False, "status": "composite_builder_source_implemented_not_desktop_accepted", "arguments": {"floor_plan_json": "validated JSON encoded as a string"}},
        {"tool_id": "freecad.create_mep_schematic", "purpose": "Create an editable native MEP schematic; engineering validation is not performed.", "read_only": False, "status": "schematic_builder_source_implemented_not_desktop_accepted", "arguments": {"architectural_plan_json": "JSON string", "mep_drawing_json": "JSON string"}},
        {"tool_id": "freecad.undo_native_action", "purpose": "Reverse a previous verified NextAI operation in the active document.", "read_only": False, "status": "source_implemented_not_desktop_accepted", "arguments": {"target_request_id": "prior successful request ID"}},
    ],
    "bimcraft": [
        {"tool_id": "bimcraft.desktop_context", "purpose": "Read live BIMCraft application/project context if advertised.", "read_only": True, "status": "live_mcp_discovery_required", "arguments": "exact current MCP inputSchema"},
        {"tool_id": "bimcraft.inspect_model", "purpose": "Inspect native BIMCraft model state if advertised.", "read_only": True, "status": "live_mcp_discovery_required", "arguments": "exact current MCP inputSchema"},
        {"tool_id": "bimcraft.list_commands", "purpose": "Discover actual native command identifiers and parameters.", "read_only": True, "status": "live_mcp_discovery_required", "arguments": "exact current MCP inputSchema"},
        {"tool_id": "bimcraft.query_elements", "purpose": "Query native project elements if advertised.", "read_only": True, "status": "live_mcp_discovery_required", "arguments": "exact current MCP inputSchema"},
        {"tool_id": "bimcraft.execute", "purpose": "Execute one atomic command batch only after checking live list_commands, exact parameters, dry-run and approval.", "read_only": False, "status": "live_mcp_schema_and_command_required", "arguments": {"command": "live command ID", "params": "live command parameter object"}},
        {"tool_id": "bimcraft.create_floor_plan", "purpose": "Optional composite floor-plan builder exposed only when current BIMCraft command surface passes capability checks.", "read_only": False, "status": "conditional_live_tool", "arguments": "exact live schema; may be absent"},
        {"tool_id": "bimcraft.undo_native_action", "purpose": "Undo only when the live BIMCraft MCP/command surface exposes the validated undo capability.", "read_only": False, "status": "conditional_live_tool", "arguments": "exact live schema; may be absent"},
    ],
}

FLOOR_PLAN_CONTRACT_REFERENCE = {
    "schema_version": "1.0.0",
    "units": "mm",
    "required_fields": {
        "envelope": {"width_mm": "measured building width", "depth_mm": "measured building depth"},
        "wall_height_mm": "confirmed or explicitly approved proposed wall height",
        "wall_thickness_mm": "confirmed or explicitly approved proposed wall thickness",
        "rooms": {
            "id": "unique stable room ID",
            "name": "room label",
            "rect": {
                "x_mm": "room origin measured from floor-plan origin",
                "y_mm": "room origin measured from floor-plan origin",
                "width_mm": "room internal rectangle width",
                "depth_mm": "room internal rectangle depth",
            },
            "space_type": "optional room category",
            "adjacent_to": "optional list of connected room names/IDs; validated against shared boundary",
            "target_area_m2": "optional target area checked against rectangle",
            "min_area_m2": "optional lower area limit",
            "max_area_m2": "optional upper area limit",
            "ensuite_for_room_id": "optional reference to the bedroom served by an ensuite",
            "dimension_status": "confirmed or proposed",
            "grid_ref": "optional x_start/x_end/y_start/y_end reference to a defined grid",
        },
        "openings": {
            "id": "unique opening ID",
            "kind": "door or window",
            "preset": {
                "door": ["Simple door", "Glass door", "Sliding door"],
                "window": ["Fixed", "Open 1-pane", "Open 2-pane", "Sash 2-pane", "Sliding 2-pane", "Sliding 4-pane", "Awning", "Opening only"],
            },
            "room_id": "room whose named wall contains the opening",
            "wall": ["north", "south", "east", "west"],
            "offset_mm": "distance along the selected room wall from its start corner",
            "width_mm": "opening width",
            "height_mm": "opening height",
            "sill_height_mm": "required for window; zero for door",
            "dimension_status": "confirmed or proposed",
        },
        "roof": {
            "type": ["flat", "gable", "hip", "shed", "mansard"],
            "pitch_degrees": "optional; source or user confirmed",
            "thickness_mm": "optional; source or user confirmed",
            "overhang_mm": "optional; source or user confirmed",
            "ridge_direction": ["x", "y"],
        },
        "plot": {"width_mm": "optional measured site width", "depth_mm": "optional measured site depth"},
        "floor_plate": {"x_mm": "optional offset from plot origin", "y_mm": "optional offset from plot origin", "width_mm": "must match envelope", "depth_mm": "must match envelope"},
        "grid": {"x_axes": "axis IDs and coordinate_mm", "y_axes": "axis IDs and coordinate_mm"},
    },
    "validator_rules": [
        "schema_version must be 1.0.0 and units must be explicitly mm",
        "1 to 500 uniquely identified rooms; each is a rectangle or a valid grid_ref",
        "rooms must remain within envelope, not overlap, and adjacency references must share a non-zero boundary",
        "an exterior perimeter is generated once; overlapping/contiguous partition intervals are merged to avoid duplicate walls",
        "openings must refer to an existing room and a named room-wall side; sizes and offset must fit the wall",
        "openings on the same wall interval may not overlap",
        "window sill plus height may not exceed wall height; door sill must be zero",
        "an ensuite must reference an existing bedroom",
        "optional roof geometry is constrained by declared type, pitch, thickness and overhang ranges",
        "no source dimension absent from the drawing may be promoted to confirmed; mark approved assumptions as proposed",
    ],
    "geometry_limitations": [
        "Current shared floor-plan contract represents room footprints as orthogonal rectangles/grid rectangles, not arbitrary room polygons or curved boundaries.",
        "Wall segments are generated from the building perimeter and room rectangle boundaries; this is not a full general-purpose wall-topology editor.",
        "Opening schema expresses room, wall side, offset, width, height and sill; leaf count, handing, hinge-side and swing direction are not yet fields in this shared contract.",
        "The model must not use overlapping room boxes as a shortcut for wall and room topology.",
    ],
}
MULTISTOREY_CONTRACT_REFERENCE = {
    "schema_version": "1.0.0",
    "units": "mm",
    "top_level_fields": {
        "plot": {"width_mm": "measured plot width", "depth_mm": "measured plot depth"},
        "levels": [{
            "level_id": "unique level ID",
            "level_name": "unique readable storey name",
            "floor_plate": {"x_mm": "plate origin on plot", "y_mm": "plate origin on plot", "width_mm": "plate width", "depth_mm": "plate depth"},
            "floor_to_floor_height_mm": "confirmed or explicitly approved height to next level",
            "clear_ceiling_height_mm": "clear ceiling height",
            "slab_thickness_mm": "slab thickness",
            "ceiling_service_zone_mm": "optional services zone",
            "floor_plan": "independent single-storey floor-plan contract",
        }],
        "voids": [{
            "id": "unique void ID",
            "source_level_id": "lower level ID",
            "upper_level_id": "upper level ID",
            "rect": {"x_mm": "measured void origin", "y_mm": "measured void origin", "width_mm": "void width", "depth_mm": "void depth"},
        }],
        "staircases": [{
            "source_level_id": "lower level ID",
            "upper_level_id": "adjacent upper level ID",
            "type": ["straight", "dog_leg", "half_turn"],
            "clear_width_mm": "confirmed stair clear width",
            "tread_depth_mm": "confirmed tread depth",
            "landing_depth_mm": "confirmed landing depth",
            "stairwell_rect": {"x_mm": "measured stairwell origin", "y_mm": "measured stairwell origin", "width_mm": "stairwell width", "depth_mm": "stairwell depth"},
        }],
    },
    "validation": [
        "every level has its own independent floor plate and floor-plan geometry",
        "floor plates must fit inside the measured plot",
        "clear height + slab + service zone must not exceed floor-to-floor height",
        "voids open from a lower level to an existing upper level and fit within the upper plate",
        "each adjacent level transition requires one compatible stair and a confirmed stairwell rectangle",
    ],
    "do_not_invent": [
        "plot/setback measurements",
        "floor-to-floor and clear ceiling heights",
        "slab and service-zone thickness",
        "stairwell dimensions and riser/tread/landing requirements",
        "opening dimensions or void size",
    ],
}
HOST_BUILDER_CAPABILITIES = {
    "autocad": {
        "floor_plan": "autocad.create_floor_plan accepts floor_plan_json and uses native DWG database transactions. The composite builder creates editable 2D perimeter/partition walls, opening symbols, room labels/dimensions and wall breaks. For a multi-storey levels[] contract, it creates separate 2D storey plans arranged side-by-side in one DWG and 2D straight/dog_leg/half_turn stair details.",
        "not_provided": ["semantic BIM Room elements", "3D coordinated building", "3D stair objects", "floor slabs", "3D roof", "combined elevations"],
        "multi_storey": "Supported as a coordinated 2D plan set only; each storey has an independent floor_plan and floor_plate.",
    },
    "revit": {
        "floor_plan": "revit.create_floor_plan accepts floor_plan_json and uses native Revit transactions. It creates real Revit Walls, bounded Room elements, optional Room Tags, and wall-hosted Door/Window FamilyInstances if compatible family types are already loaded.",
        "not_provided": ["3D Revit Stair elements", "floor slabs", "native roof", "elevation sheets", "connected Pipe/Duct/CableTray/Conduit systems"],
        "multi_storey": "Creates native Revit levels, separate storey walls and Rooms, hosted openings and 2D stair detail curves on connected floor plans; stairs are NOT 3D Revit stair elements.",
        "preconditions": ["active project has a basic wall type", "compatible door/window family symbols are loaded for each requested opening kind", "a valid floor-plan view can be resolved for each level"],
    },
    "freecad": {
        "floor_plan": "freecad.create_floor_plan accepts a JSON floor-plan contract and creates Arch Wall, Arch Space, BuildingPart, Draft room labels/dimensions, hosted Arch door/window objects, and optional validated Part roof solids.",
        "multi_storey": "The adapter detects multiple levels and calls build_multistorey_building: independent storeys, native floor slabs with stairwell/void openings, coordinated floor elevations and native solid straight/dog_leg/half_turn stair flights and landing. Native roof/elevation generation is supported where explicitly requested and valid.",
        "preconditions": ["must run in FreeCAD's embedded GUI Python", "Draft and Arch workbenches/modules and Part must load", "valid native shapes are recomputed and checked"],
    },
    "bimcraft": {
        "floor_plan": "Do not assume a generic composite builder exists. Inspect live MCP tools/list and list_commands, then bind each visible command to its exact current inputSchema and parameters.",
        "multi_storey": "Only supported if live commands and schemas can represent independent levels, plates, wall/room/opening relationships and vertical connections.",
        "preconditions": ["live BIMCraft instance connected", "exact current MCP command and schema verified", "command permitted by desktop approval/dry-run policy"],
    },
}
MEP_CONTRACT_REFERENCE = {
    "schema_version": "1.0.0",
    "units": "mm",
    "top_level": ["drawing_type", "envelope", "jurisdiction", "standards", "room_reference", "services", "layers", "elements", "routes", "engineering_validation"],
    "device": ["id", "discipline", "element_type=device", "kind", "room_id", "x_mm", "y_mm", "label"],
    "route": ["id", "discipline", "element_type=route", "kind", "points[{x_mm,y_mm}]", "from_device_id", "to_device_id", "label"],
    "device_kinds": {
        "electrical": ["lighting_point", "socket_outlet", "switch", "distribution_board", "special_load"],
        "mechanical": ["supply_grille", "return_grille", "extract_grille", "fan_coil", "split_unit", "outdoor_unit", "mechanical_fan", "air_terminal"],
        "plumbing": ["wc", "wash_basin", "shower", "bath", "kitchen_sink", "floor_drain", "water_heater", "cold_water_point", "hot_water_point", "soil_stack", "waste_stack", "vent_stack", "cleanout", "water_tank", "pump"],
    },
    "route_kinds": {
        "electrical": ["lighting_circuit", "power_circuit", "containment"],
        "mechanical": ["supply_duct", "return_duct", "extract_duct", "refrigerant_pair"],
        "plumbing": ["cold_water", "hot_water", "soil", "waste", "vent", "rainwater"],
    },
    "validation_rules": [
        "every device must have explicit coordinates, a valid room_id and a supported discipline-specific kind",
        "every route needs at least two explicit mm points; optional endpoint IDs must identify devices of the same discipline and coincide with route endpoints",
        "each requested discipline requires jurisdiction and its explicit standard/design basis",
        "the drawing remains a schematic proposal pending independent engineering checks; no cable, breaker, load, duct, equipment, pipe, gradient or code sizing is performed",
    ],
}

OPERATION_BINDINGS = {
    "autocad": {
        "acad.line": ("autocad.create_line", "direct_limited"),
        "acad.polyline": ("autocad.create_polyline", "direct_limited"),
        "acad.arc": ("autocad.create_arc", "direct_limited"),
        "acad.circle": ("autocad.create_circle", "direct_limited"),
    },
    "revit": {},
    "freecad": {
        "freecad.draft_wire": ("freecad.create_draft_wire", "direct_limited"),
    },
    "bimcraft": {},
}

PROHIBITED_RECEIPT_KEYS = {
    "native_object_ids", "execution_receipt", "native_action_receipt",
    "transaction_id", "native_result", "save_close_reopen_receipt",
}


class ActionPlanDatasetError(ValueError):
    """Raised when the planning corpus contains unsupported or misleading evidence."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_sha(value: Any) -> str:
    return sha256_bytes(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _jsonl_write(path: Path, rows: list[dict[str, Any]]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
    return sha256_file(path)


def _host_system_prompt(host: str, principles: str) -> str:
    host_label = {"autocad": "AutoCAD", "revit": "Revit", "freecad": "FreeCAD", "bimcraft": "BIMCraft"}[host]
    # The exact native tools and typed argument references are carried in the
    # user message. Keep this system prompt concise for the 4,096-token window.
    principle_core = (
        "Architectural reasoning: read sheet orientation, title, scale, units, dimensions, grids, room names and annotations "
        "before proposing geometry. Distinguish room-space regions from enclosing wall geometry. Create one continuous "
        "external perimeter and each shared partition once. Preserve wall thickness, corners, T-junctions, room boundaries "
        "and non-overlap. Check adjacency, access, entrances, circulation, privacy and clearances. Doors and windows must "
        "interrupt the correct host wall. Preserve room, wall side, offset, width, height and sill relationships. The current "
        "shared opening contract does not encode leaf count, hinge side or swing direction; retain those as additional "
        "interpretation requirements and do not claim the tool schema already supports them. Stairs, landings, upper-floor "
        "alignment and voids are coordinated across levels, not isolated symbols. Preserve distinct storey plates, elevations, "
        "clear heights, slab thickness and service zones.\n"
        "For MEP, identify the legend, room/level, devices, routes and endpoints; never invent unseen devices, paths, pipe/"
        "cable/duct sizes, voltage, loads or standards.\n"
        "Before mutation inspect the active application/version/document, refresh exact live tool IDs and input schemas, "
        "validate arguments and preconditions, present the proposal, obtain approval, execute natively and verify the actual "
        "result. A proposed action plan is never an execution receipt."
    )
    host_rule = {
        "autocad": "AutoCAD output is an editable DWG; it is 2D CAD, not semantic BIM. Its multi-storey builder makes a coordinated 2D plan set with 2D stair details, not a 3D building.",
        "revit": "Revit output should use native Walls, Rooms and hosted door/window families when available. Its current multi-storey stair output is 2D detail curves, not a 3D Revit Stair element.",
        "freecad": "FreeCAD output should use native Arch/Draft/Part objects. Its multi-storey builder supports slabs, voids, solid stairs and optional roofs/elevations when valid source dimensions and workbenches are available.",
        "bimcraft": "BIMCraft capability is dynamic: refresh the live MCP tool list, list_commands and exact current schemas; never guess command IDs or parameters.",
    }[host]
    return (
        "You are NextAI preparing a PROPOSED drawing-to-native-action plan, not executing a command. Return structured "
        "drawing interpretation, capability decisions, ordered host-native actions and verification checks. Separate visible "
        "facts, source-confirmed facts, inferred relationships, proposed values and unresolved information. Never invent "
        "coordinates, metric dimensions, units, room areas, wall thicknesses, opening dimensions, levels, loaded families, "
        "MEP calculations or unsupported native functions. A documented operation list is not a live executable schema. "
        "Never claim that this plan has created or saved a native project.\n\n"
        "Target host: " + host_label + ". " + host_rule + "\n\n" + principle_core
    )


def _image_message_context(sheet: dict[str, Any], host: str, operations: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "task": "interpret_drawing_and_prepare_native_action_plan",
        "drawing": {key: sheet[key] for key in ("sheet_id", "discipline", "level", "title", "license", "observations", "source_reading_targets")},
        "target_application": host,
        "runtime_adapter_tools": RUNTIME_TOOLS[host],
        "drawing_interpretation_output_contract": DRAWING_INTERPRETATION_OUTPUT_CONTRACT,
        "documented_operation_references": operations,
        "runtime_policy": {
            "refresh_live_host_version_and_tool_schemas_before_mutation": True,
            "documentation_reference_is_not_live_schema": True,
            "plan_only_no_native_action_executed": True,
            "unknown_units_or_geometry_require_confirmation": True,
            "do_not_claim_another_host_output_as_this_hosts_reconstruction": True,
        },
    }


def _sheet_target(sheet: dict[str, Any], host: str, source_kind: str) -> dict[str, Any]:
    host_tools = {item["tool_id"]: item for item in RUNTIME_TOOLS[host]}
    if sheet["discipline"] in ("architecture",):
        primary = {
            "autocad": "autocad.create_floor_plan",
            "revit": "revit.create_floor_plan",
            "freecad": "freecad.create_floor_plan",
            "bimcraft": "bimcraft.create_floor_plan",
        }[host]
        scope = {
            "autocad": "editable native DWG walls/partitions/openings/dimensions supported by the composite floor-plan builder; not semantic Revit Rooms",
            "revit": "native Revit walls, rooms/tags and hosted openings where valid levels, types and loaded families exist",
            "freecad": "native FreeCAD Draft/Arch/Part building objects supported by the installed builder/workbench",
            "bimcraft": "conditional native BIMCraft builder; otherwise use live command schemas discovered from list_commands",
        }[host]
        stage_steps = [
            {"order": 1, "intent": "inspect active host, version, document, units, coordinate system, view, levels and selection", "tool_id": "autocad.inspect_drawing" if host == "autocad" else "revit.inspect_project" if host == "revit" else "freecad.inspect_document" if host == "freecad" else "bimcraft.desktop_context", "mutation": False},
            {"order": 2, "intent": "derive the floor-plate perimeter, shared wall topology, room adjacency, openings, stairs and dimensions from the image; mark uncertain geometry", "tool_id": None, "mutation": False},
            {"order": 3, "intent": "resolve the current live host schema and preconditions for the composite floor-plan builder; check loaded wall, door and window types where applicable", "tool_id": primary, "mutation": False},
            {"order": 4, "intent": "present the semantic layout and unresolved measurements for approval; do not execute during planning", "tool_id": None, "mutation": False},
            {"order": 5, "intent": "after approval, serialize a valid host-specific floor_plan_json and execute in a native transaction; preserve wall/opening topology", "tool_id": primary, "mutation": True},
            {"order": 6, "intent": "inspect native objects, room boundaries, opening hosts, dimensions, stair/landing relationships and unintended overlaps; correct failures through supported native tools", "tool_id": primary, "mutation": False},
        ]
        if sheet["sheet_id"] == "A-202":
            stage_steps.insert(2, {"order": 3, "intent": "align the upper-floor stair, landing and stairwell opening to the A-201 ground-floor stair position; preserve separate storey elevations", "tool_id": primary, "mutation": False})
        readiness = "GEOMETRY_MUST_BE_DERIVED_FROM_RASTER_AND_DIMENSIONS_BEFORE_MUTATION"
    else:
        primary = {
            "autocad": "autocad.create_mep_schematic",
            "revit": "revit.create_mep_schematic",
            "freecad": "freecad.create_mep_schematic",
            "bimcraft": "bimcraft.execute",
        }[host]
        scope = {
            "autocad": "editable 2D DWG schematic geometry and labels; no electrical calculation or pipe sizing is implied",
            "revit": "view-specific DetailCurve/TextNote overlay only; this current tool does not create connected Revit Pipe/Duct/CableTray/Conduit systems",
            "freecad": "editable native schematic objects; engineering connectivity, sizing and code validation are not implied",
            "bimcraft": "only live MCP commands and parameter schemas actually advertised by the connected BIMCraft session may be used",
        }[host]
        stage_steps = [
            {"order": 1, "intent": "inspect host and active view/project; load the exact drawing legend and distinguish every visible symbol/fixture/route", "tool_id": "autocad.inspect_drawing" if host == "autocad" else "revit.inspect_project" if host == "revit" else "freecad.inspect_document" if host == "freecad" else "bimcraft.inspect_model", "mutation": False},
            {"order": 2, "intent": "map visible devices, switches, fixtures and route segments to the correct rooms and sheet level; retain only dimensions and labels actually shown", "tool_id": None, "mutation": False},
            {"order": 3, "intent": "resolve live host tools and exact schemas; for BIMCraft refresh list_commands and verify each command and parameter before planning a batch", "tool_id": "bimcraft.list_commands" if host == "bimcraft" else primary, "mutation": False},
            {"order": 4, "intent": "prepare a separate editable discipline drawing/schematic, obtain approval and execute only supported native operations", "tool_id": primary, "mutation": True},
            {"order": 5, "intent": "inspect object identities, route continuity, symbol placement and consistency with the reference; report engineering calculations and code compliance as not performed unless independently implemented", "tool_id": primary, "mutation": False},
        ]
        readiness = "SHEET_INTERPRETATION_READY_NATIVE_ARGUMENTS_REQUIRE_IMAGE_DERIVATION"
    unresolved = []
    if source_kind == "msd_structural_mask":
        unresolved = [
            "source coordinate units are not established; do not convert coordinates or areas to mm/m²",
            "the source mask/graph does not prove complete wall thickness, door/window dimensions or construction details",
            "request a dimensioned original drawing or confirmed scale/units before metric native geometry is created",
        ]
        readiness = "INTERPRETATION_AND_PLAN_READY_PRECISE_NATIVE_GEOMETRY_BLOCKED_PENDING_UNITS_AND_DETAIL"
    if sheet["discipline"] == "plumbing":
        unresolved.extend(["do not infer unseen pipe diameters or pressure", "do not claim hydraulic sizing or code compliance"])
    if sheet["discipline"] == "electrical":
        unresolved.extend(["do not infer voltage, loads, breaker ratings, cable sizes or unlabelled circuit identities"])
    return {
        "plan_type": "proposed_native_action_plan",
        "target_host": host,
        "target_native_scope": scope,
        "source_discipline": sheet["discipline"],
        "source_sheet_id": sheet["sheet_id"],
        "visible_or_source_confirmed_facts": sheet.get("observations", {}),
        "source_reading_targets": sheet.get("source_reading_targets", {}),
        "interpretation": (
            "Extract the actual rooms, wall boundaries, doors/windows/stair or discipline symbols/routes that are visibly "
            "present. Preserve source labels, scale and dimensions only where legible or source-confirmed."
        ),
        "drawing_interpretation_output_contract": DRAWING_INTERPRETATION_OUTPUT_CONTRACT,
        "interpretation_contract_is_schema_not_preextracted_measurements": True,
        "ordered_steps": stage_steps,
        "native_builder_contract_reference": FLOOR_PLAN_CONTRACT_REFERENCE if sheet["discipline"] == "architecture" else MEP_CONTRACT_REFERENCE,
        "multi_storey_contract_reference": MULTISTOREY_CONTRACT_REFERENCE if sheet["discipline"] == "architecture" else None,
        "host_builder_capabilities_and_limits": HOST_BUILDER_CAPABILITIES[host],
        "primary_candidate_tool_id": primary,
        "candidate_tool_status": host_tools.get(primary, {}).get("status", "conditional_live_discovery_required"),
        "arguments_policy": "derive typed arguments from the supplied drawing and the live schema at runtime; no invented coordinates or placeholder values may be executed",
        "preconditions": [
            "active native host/version/document verified",
            "host units and coordinate system verified",
            "exact live input schema retrieved and hash-pinned for this session",
            "required families/types/workbenches/commands available",
            "all missing dimensions and assumptions resolved or explicitly accepted as schematic",
            "user approval obtained before first mutation",
        ],
        "verification_targets": [
            "native object types and IDs belong to the requested host",
            "source dimensions and relative placement are preserved within declared tolerance",
            "room topology, access and openings are valid for architectural plans",
            "native undo and persistence are tested later by the connector acceptance suite",
        ],
        "unresolved_or_prohibited_assumptions": unresolved,
        "execution_status": "NOT_EXECUTED_PLAN_ONLY",
        "native_execution_evidence": False,
        "counts_toward_native_trace_quota": False,
        "training_evidence_class": "proposed_native_action_plan",
        "not_a_receipt": True,
    }


def _append_message_row(
    record_id: str,
    split: str,
    split_group: str,
    source_group_sha256: str,
    host: str,
    domain: str,
    stage: str,
    system: str,
    user_text: str,
    assistant_target: dict[str, Any],
    images: list[str] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    row = {
        "record_id": record_id,
        "split": split,
        "split_group": split_group,
        "source_group_sha256": source_group_sha256,
        "application": host,
        "host_scope": [host],
        "domain": domain,
        "curriculum_stage": stage,
        "phase": "operator_phase3",
        "record_type": "drawing_to_native_action_plan" if images else "native_tool_capability_lesson",
        "training_evidence_class": "proposed_native_action_plan" if images else "documented_capability_reference",
        "native_execution_evidence": False,
        "native_trace_record": False,
        "counts_toward_native_trace_quota": False,
        "execution_status": "NOT_EXECUTED_PLAN_ONLY",
        "images": images or [],
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": ([{"type": "image"}] if images else []) + [{"type": "text", "text": user_text}]},
            {"role": "assistant", "content": json.dumps(assistant_target, ensure_ascii=False, sort_keys=True)},
        ],
    }
    if extra:
        row.update(extra)
    return row


def _approved_sheet_rows(repo_root: Path, output_dir: Path, principles: str, operations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for sheet in APPROVED_SHEETS:
        source = repo_root / sheet["path"]
        if not source.is_file():
            raise FileNotFoundError("Approved user reference image is missing: " + sheet["path"])
        digest = sha256_file(source)
        relative = Path("images") / "approved" / source.name
        destination = output_dir / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
        if sha256_file(destination) != digest:
            raise ActionPlanDatasetError("Approved drawing changed while materialising: " + sheet["sheet_id"])
        source_group_hash = canonical_sha({"source_group": sheet["source_group"], "license": sheet["license"]})
        relevant_ops = [item for item in operations if item.get("host") == ""]
        for host in HOSTS:
            host_ops = [
                {key: item.get(key) for key in ("id", "label", "native_identifier", "parameters", "source_ids")}
                for item in operations if item.get("host") == host
                and (
                    sheet["discipline"] == "architecture"
                    or any(token in str(item.get("id", "")).lower() for token in ("pipe", "duct", "mep", "conduit", "cable", "wire", "wall", "room", "door", "window"))
                )
            ][:18]
            context = _image_message_context(sheet, host, host_ops)
            target = _sheet_target(sheet, host, "approved_source_preview")
            target["source_image_sha256"] = digest
            target["source_image_permission"] = sheet["license"]
            user_text = (
                "Prepare the interpretation and proposed native action plan for this exact drawing sheet. "
                "Do not execute anything. The source image is supplied as the image input.\n"
                + json.dumps(context, ensure_ascii=False, sort_keys=True)
            )
            rows.append(_append_message_row(
                record_id=f"approved-{sheet['sheet_id'].lower()}-{host}",
                split=sheet["split"],
                split_group="approved-reference-group:" + sheet["source_group"],
                source_group_sha256=source_group_hash,
                host=host,
                domain=sheet["discipline"],
                stage="cad_bim_fluency" if sheet["discipline"] == "architecture" else "cad_bim_fluency",
                system=_host_system_prompt(host, principles),
                user_text=user_text,
                assistant_target=target,
                images=[relative.as_posix()],
                extra={
                    "source_sheet_id": sheet["sheet_id"],
                    "source_image_sha256": digest,
                    "user_approved_reference": True,
                    "source_license": sheet["license"],
                    "same_building_group": sheet["source_group"] == "innerscene-17x9m-house",
                },
            ))
    return rows


def _msd_rows(msd_pack_dir: Path, output_dir: Path, principles: str, operations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    manifest_path = msd_pack_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("Pinned architectural reference pack manifest missing: " + str(manifest_path))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (
        manifest.get("schema_version") != "nextai.architectural-reference-pack.v1"
        or manifest.get("status") != "PASS"
        or manifest.get("dataset_id") != "philippds/modified-swiss-dwellings-enriched"
        or manifest.get("dataset_revision") != "fcf10091b7f8133a984cd5eb7778d48579f87673"
        or manifest.get("license") != "CC-BY-4.0"
    ):
        raise ActionPlanDatasetError("Supplemental architectural pack is not the pinned, licence-reviewed MSD reference pack.")
    rows: list[dict[str, Any]] = []
    for item in manifest.get("records", []):
        split = item.get("split")
        if split not in SPLITS:
            raise ActionPlanDatasetError("MSD reference record has invalid split.")
        relative_source = Path(str(item.get("full_plan_image_path") or ""))
        source = (msd_pack_dir / relative_source).resolve()
        try:
            source.relative_to(msd_pack_dir.resolve())
        except ValueError as exc:
            raise ActionPlanDatasetError("MSD image path escapes its pack root.") from exc
        if not source.is_file() or sha256_file(source) != item.get("full_plan_image_sha256"):
            raise ActionPlanDatasetError("MSD full-plan image is missing or hash-mismatched: " + str(relative_source))
        image_relative = Path("images") / "msd" / split / source.name
        destination = output_dir / image_relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
        digest = sha256_file(destination)
        source_id = str(item.get("sheet_id") or item.get("dataset_row_id"))
        building_id = f"{item.get('site_id')}:{item.get('building_id')}"
        source_group_hash = canonical_sha({"dataset": manifest["dataset_id"], "revision": manifest["dataset_revision"], "building": building_id})
        interpretation = item.get("interpretation_target") or {}
        for host in HOSTS:
            host_ops = [
                {key: operation.get(key) for key in ("id", "label", "native_identifier", "parameters", "source_ids")}
                for operation in operations if operation.get("host") == host
                and any(token in str(operation.get("id", "")).lower() for token in ("wall", "room", "door", "window", "stair", "level", "grid", "line", "draft", "dimension"))
            ][:18]
            runtime = RUNTIME_TOOLS[host]
            target = {
                "plan_type": "proposed_native_action_plan",
                "target_host": host,
                "source_dataset": manifest["dataset_id"],
                "source_revision": manifest["dataset_revision"],
                "source_record_id": source_id,
                "source_license": "CC-BY-4.0",
                "attribution": item.get("attribution", []),
                "interpretation": interpretation,
                "observed_plan_scope": "multi-apartment building-complex structural-mask floor plan; not a construction-ready detached-house or duplex drawing",
                "native_builder_contract_reference": FLOOR_PLAN_CONTRACT_REFERENCE,
                "multi_storey_contract_reference": MULTISTOREY_CONTRACT_REFERENCE,
                "host_builder_capabilities_and_limits": HOST_BUILDER_CAPABILITIES[host],
                "host_native_strategy": {
                    "host_runtime_tools": runtime,
                    "primary_candidate": {
                        "autocad": "autocad.create_floor_plan",
                        "revit": "revit.create_floor_plan",
                        "freecad": "freecad.create_floor_plan",
                        "bimcraft": "bimcraft.create_floor_plan",
                    }[host],
                    "source_native_scope": {
                        "autocad": "editable 2D DWG wall and plan geometry; not semantic BIM rooms",
                        "revit": "native Revit walls/rooms/openings only if builder contract, levels, types and loaded families permit",
                        "freecad": "native Draft/Arch building objects only within installed workbench and builder support",
                        "bimcraft": "live MCP/native command sequence after current tool and command discovery",
                    }[host],
                },
                "ordered_steps": [
                    {"order": 1, "intent": "read room type counts, room samples, access edges, staircase and level/elevation metadata", "mutation": False},
                    {"order": 2, "intent": "identify which room and circulation relationships are supported by the source graph and which geometry details are absent", "mutation": False},
                    {"order": 3, "intent": "inspect target host units and discover exact callable tool schemas; do not assume source coordinates are mm or metres", "mutation": False},
                    {"order": 4, "intent": "request dimensioned source geometry or explicit coordinate-unit/scale confirmation before creating metric native geometry", "mutation": False},
                    {"order": 5, "intent": "after confirmation and approval, prepare host-specific floor-plan contract and execute through the current native adapter", "mutation": True},
                    {"order": 6, "intent": "verify room adjacency/access, wall topology, openings and stair placement against the source reference; report details that the mask cannot establish", "mutation": False},
                ],
                "arguments_policy": "No coordinates, millimetre values, wall thicknesses, door/window sizes or room areas may be fabricated from an unscaled structural mask.",
                "unresolved_or_prohibited_assumptions": [
                    "source coordinate units are not established by the dataset card; no conversion to mm or m²",
                    "the structural mask does not provide every construction detail, wall thickness, door/window dimension or family type",
                    "paired storey references are not proof of one duplex apartment",
                ],
                "execution_status": "NOT_EXECUTED_PLAN_ONLY",
                "native_execution_evidence": False,
                "counts_toward_native_trace_quota": False,
                "training_evidence_class": "proposed_native_action_plan",
                "not_a_receipt": True,
            }
            user_context = {
                "task": "interpret_structural_mask_and_prepare_safe_host_action_plan",
                "target_application": host,
                "source_record": {
                    "sheet_id": source_id,
                    "split": split,
                    "site_id": item.get("site_id"),
                    "building_id": item.get("building_id"),
                    "plan_id": item.get("plan_id"),
                    "source_coordinate_units": item.get("source_coordinate_units"),
                    "license": "CC-BY-4.0",
                },
                "reference_operation_catalogue": host_ops,
                "host_runtime_tools": runtime,
                "instruction": "Use the image to interpret visible layout, but treat graph-derived room/connection metadata as the source truth where supplied. Do not invent metric geometry.",
            }
            rows.append(_append_message_row(
                record_id=f"msd-{source_id}-{host}",
                split=split,
                split_group=f"msd-building:{building_id}",
                source_group_sha256=source_group_hash,
                host=host,
                domain="architecture",
                stage="cad_bim_fluency",
                system=_host_system_prompt(host, principles),
                user_text="Prepare a proposed action plan only.\n" + json.dumps(user_context, ensure_ascii=False, sort_keys=True),
                assistant_target=target,
                images=[image_relative.as_posix()],
                extra={
                    "source_sheet_id": source_id,
                    "source_image_sha256": digest,
                    "user_approved_reference": False,
                    "source_license": "CC-BY-4.0",
                    "source_dataset": manifest["dataset_id"],
                    "source_revision": manifest["dataset_revision"],
                    "source_group_id": building_id,
                },
            ))
    counts = Counter(row["split"] for row in rows)
    for split in SPLITS:
        if counts[split] == 0:
            raise ActionPlanDatasetError("Supplemental architectural pack is missing split " + split)
    return rows


def _mechanical_rows(pack_dir: Path, output_dir: Path, principles: str, operations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Expand MIT mechanical drawing references into AutoCAD/FreeCAD plans only."""
    manifest_path = pack_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("Mechanical reference pack manifest missing.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected = {"train": 1342, "validation": 335, "test": 212}
    counts = Counter(item.get("split") for item in manifest.get("records", []))
    if (
        manifest.get("schema_version") != "nextai.mechanical-reference-pack.v1"
        or manifest.get("status") != "PASS"
        or manifest.get("dataset_id") != "Rokala/as9100d-asme-y145-vlm-dataset"
        or manifest.get("dataset_revision") != "aae6781d732c4d53383ed7e56213f61a5184e288"
        or manifest.get("license") != "MIT"
        or manifest.get("native_execution_evidence") is not False
        or any(counts[split] != n for split, n in expected.items())
    ):
        raise ActionPlanDatasetError("Mechanical reference pack is not the pinned 1,889-record MIT interpretation-only corpus.")
    family_splits: dict[str, str] = {}
    rows: list[dict[str, Any]] = []
    for item in manifest["records"]:
        split = str(item.get("split") or "")
        family = str(item.get("base_assembly_id") or "")
        record_id = str(item.get("record_id") or "")
        if split not in SPLITS or not family or not record_id:
            raise ActionPlanDatasetError("Mechanical reference is missing a split, assembly family or record ID.")
        if family_splits.setdefault(family, split) != split:
            raise ActionPlanDatasetError("Mechanical assembly family leaked across data splits.")
        source = (pack_dir / str(item.get("image_path") or "")).resolve()
        try:
            source.relative_to(pack_dir.resolve())
        except ValueError as exc:
            raise ActionPlanDatasetError("Mechanical image path escapes pack root.") from exc
        if not source.is_file() or sha256_file(source) != str(item.get("image_sha256") or "").lower():
            raise ActionPlanDatasetError("Mechanical source drawing is missing or hash-mismatched.")
        relative = Path("images") / "mechanical" / split / f"{record_id}.png"
        target_path = output_dir / relative
        target_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target_path)
        digest = sha256_file(target_path)
        family_hash = canonical_sha({"dataset": manifest["dataset_id"], "revision": manifest["dataset_revision"], "family": family})
        for host in ("autocad", "freecad"):
            tool_refs = [
                {key: op.get(key) for key in ("id", "label", "native_identifier", "parameters", "source_ids")}
                for op in operations if op.get("host") == host and any(
                    token in str(op.get("id", "")).lower()
                    for token in ("extrude", "revolve", "sweep", "union", "subtract", "intersect", "sketch", "pad", "pocket", "hole", "fillet", "chamfer", "partdesign")
                )
            ]
            limitations = (
                "Current NextAI AutoCAD dispatcher exposes 2D line/polyline/arc/circle creation and limited line modification; documented 3D solid operations are not yet directly callable through this adapter."
                if host == "autocad" else
                "Current NextAI FreeCAD dispatcher exposes Draft primitives and limited editing; documented Sketcher/Part/PartDesign feature operations are not yet directly callable through this adapter."
            )
            target = {
                "plan_type": "proposed_native_action_plan",
                "target_host": host,
                "discipline": "mechanical_component_or_assembly",
                "source_dataset": manifest["dataset_id"],
                "source_revision": manifest["dataset_revision"],
                "source_record_id": record_id,
                "base_assembly_family": family,
                "variant_id": item.get("variant_id"),
                "source_license": "MIT",
                "source_attribution": item.get("attribution"),
                "generated_parametric_reference": True,
                "task_family": item.get("task"),
                "unit_system": item.get("unit_system"),
                "drawing_template": item.get("template"),
                "documented_native_operation_references": tool_refs,
                "available_nextai_tools": RUNTIME_TOOLS[host],
                "host_adapter_limitation": limitations,
                "ordered_steps": [
                    {"order": 1, "intent": "inspect active host, version, document units, workbench and selection", "mutation": False},
                    {"order": 2, "intent": "interpret all source views and read dimensions, holes, slots, radii, datums and tolerances only where visible", "mutation": False},
                    {"order": 3, "intent": "build a dependency-ordered sketch/profile, feature and assembly plan using host-native operations", "mutation": False},
                    {"order": 4, "intent": "check whether each needed feature has an exact callable live NextAI tool; identify missing adapter bindings rather than pretending the operation can run", "mutation": False},
                    {"order": 5, "intent": "after exact tool schemas and connector support exist, request approval and execute only supported operations in the native host", "mutation": True},
                    {"order": 6, "intent": "verify dimensions, feature dependencies, valid solid/shape and drawing views; report unsupported checks", "mutation": False},
                ],
                "arguments_policy": "Never invent dimensions, tolerances, units or feature arguments. A static catalogue is not a live JSON schema.",
                "execution_status": "NOT_EXECUTED_PLAN_ONLY",
                "native_execution_evidence": False,
                "counts_toward_native_trace_quota": False,
                "training_evidence_class": "proposed_native_action_plan",
                "not_a_receipt": True,
            }
            user_context = {
                "task": "interpret_mechanical_drawing_and_prepare_host_native_action_plan",
                "target_application": host,
                "source_record": {
                    "record_id": record_id, "base_assembly_id": family,
                    "variant_id": item.get("variant_id"), "task": item.get("task"),
                    "unit_system": item.get("unit_system"), "template": item.get("template"),
                    "source_license": "MIT", "generated_parametric_reference": True,
                },
                "documented_operation_references": tool_refs,
                "available_nextai_tools": RUNTIME_TOOLS[host],
                "instruction": "Use AutoCAD or FreeCAD only. Distinguish documented application operations from actually callable NextAI adapter tools. Do not claim a part was created.",
            }
            rows.append(_append_message_row(
                record_id=f"mechanical-{record_id}-{host}",
                split=split,
                split_group=f"mechanical-assembly-family:{family}",
                source_group_sha256=family_hash,
                host=host,
                domain="mechanical_drawing_action_plan",
                stage="cad_bim_fluency",
                system=_host_system_prompt(host, principles),
                user_text="Prepare a proposed plan only; do not claim native execution.\n" + json.dumps(user_context, ensure_ascii=False, sort_keys=True),
                assistant_target=target,
                images=[relative.as_posix()],
                extra={
                    "source_sheet_id": record_id,
                    "source_image_sha256": digest,
                    "source_dataset": manifest["dataset_id"],
                    "source_revision": manifest["dataset_revision"],
                    "source_license": "MIT",
                    "generated_parametric_reference": True,
                    "base_assembly_id": family,
                },
            ))
    return rows


def _operation_lesson_rows(operations: list[dict[str, Any]], principles: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for host in HOSTS:
        host_ops = sorted((operation for operation in operations if operation.get("host") == host), key=lambda value: value["id"])
        for index, operation in enumerate(host_ops):
            bucket = index % 10
            split = "test" if bucket == 0 else "validation" if bucket == 1 else "train"
            binding = OPERATION_BINDINGS.get(host, {}).get(operation["id"])
            if host == "bimcraft":
                binding_status = "live_schema_and_command_required"
                tool_id = "bimcraft.execute"
            elif binding:
                tool_id, binding_status = binding
            else:
                tool_id, binding_status = None, "reference_only_adapter_gap_or_composite_operation"
            target = {
                "lesson_type": "native_operation_capability_reference",
                "host": host,
                "operation_id": operation["id"],
                "what_it_does": operation.get("label"),
                "native_identifier_reference": operation.get("native_identifier"),
                "documented_parameter_meanings": operation.get("parameters", []),
                "runtime_binding": {
                    "tool_id": tool_id,
                    "binding_status": binding_status,
                    "static_reference_is_not_live_schema": True,
                    "discover_exact_installed_version_schema_before_execution": True,
                },
                "safe_use": {
                    "check_preconditions_and_active_document": True,
                    "use_only_measured_or_confirmed_parameters": True,
                    "preserve_units_and_coordinate_system": True,
                    "verify_native_result_after_operation": True,
                },
                "training_evidence_class": "documented_capability_reference",
                "execution_status": "NOT_EXECUTED_PLAN_ONLY",
                "native_execution_evidence": False,
                "counts_toward_native_trace_quota": False,
            }
            user_context = {
                "task": "explain_capability_and_runtime_availability",
                "host": host,
                "operation_definition": operation,
                "current_source_implemented_tools": RUNTIME_TOOLS[host],
                "instruction": "State the operation purpose, parameter meaning, preconditions, limitations and whether a current NextAI adapter binding is exact, limited, conditional or absent. Never convert a documentation parameter list into an invented JSON Schema.",
            }
            source_group_hash = canonical_sha({"catalogue_operation": operation["id"], "host": host})
            rows.append(_append_message_row(
                record_id=f"capability-{operation['id']}",
                split=split,
                split_group=f"operation-capability:{operation['id']}",
                source_group_sha256=source_group_hash,
                host=host,
                domain="native_tool_capability",
                stage="operator_methods",
                system=_host_system_prompt(host, principles),
                user_text=json.dumps(user_context, ensure_ascii=False, sort_keys=True),
                assistant_target=target,
                images=None,
                extra={"operation_id": operation["id"], "source_ids": operation.get("source_ids", [])},
            ))
    return rows


DRAWING_INTERPRETATION_OUTPUT_CONTRACT = {
    "status_values": ["source_confirmed", "visually_measured", "user_confirmed", "proposed", "unknown", "not_applicable"],
    "source_evidence": {
        "sheet_id": "exact input sheet identity",
        "page_or_view": "plan/detail/section/elevation or named view",
        "bbox_normalized": {"x": "0..1 left", "y": "0..1 top", "width": "0..1", "height": "0..1"},
        "dimension_text": "verbatim readable source dimension or annotation when present",
        "confidence": "0..1 confidence for this extracted fact",
    },
    "drawing_identity": {
        "discipline": "architecture/electrical/mechanical-services/plumbing/mechanical-part",
        "level": "explicit source level or unknown",
        "scale": "verbatim scale or unknown",
        "units": "explicit source units or unknown",
        "orientation": "north or drawing orientation only when indicated",
        "title_block": "drawing number/title/revision if readable",
    },
    "dimension_schedule": [
        {"id": "stable dimension ID", "value": "number or unknown", "unit": "source unit or unknown", "direction": "x/y/vertical/diameter/radius/angle/other", "status": "source_confirmed/visually_measured/unknown", "source_evidence": "evidence object"}
    ],
    "floor_plate": {
        "width": "value or unknown", "depth": "value or unknown", "unit": "source unit or unknown",
        "origin_reference": "dimension/grid/corner/unknown", "status": "source_confirmed/visually_measured/unknown",
    },
    "rooms": [
        {"id": "stable room ID", "name": "visible label", "space_type": "classified type or unknown",
         "rect_or_polygon": "measured source geometry only; unknown when not recoverable",
         "area": "read or derived from confirmed dimensions only", "adjacent_room_ids": ["IDs"],
         "access_opening_ids": ["IDs"], "level": "source level", "status": "source_confirmed/visually_measured/unknown",
         "source_evidence": "evidence object"}
    ],
    "wall_topology": [
        {"id": "stable wall segment ID", "start": "measured coordinate or unknown", "end": "measured coordinate or unknown",
         "thickness": "source value or unknown", "role": "external/internal/partition/retaining/other/unknown",
         "separates_room_ids": ["IDs"], "continuity_refs": ["connected segment IDs"],
         "status": "source_confirmed/visually_measured/proposed/unknown", "source_evidence": "evidence object"}
    ],
    "openings": [
        {"id": "stable opening ID", "kind": "door/window/other", "host_wall_id": "wall ID or unknown",
         "room_side_a": "room ID or unknown", "room_side_b": "room ID or exterior",
         "offset_along_wall": "measured or unknown", "width": "measured or unknown", "height": "measured or unknown",
         "sill_height": "measured or unknown", "leaf_count": "read or unknown",
         "hinge_side": "read or unknown", "swing_direction": "read or unknown",
         "status": "source_confirmed/visually_measured/unknown", "source_evidence": "evidence object"}
    ],
    "circulation_and_stairs": [
        {"id": "stable stair ID", "type": "straight/dog_leg/half_turn/other/unknown",
         "lower_level": "level ID", "upper_level": "level ID", "flights": "visible/measured summary",
         "landing": "visible/measured summary", "stairwell_or_void": "measured geometry or unknown",
         "travel_direction": "source indication or unknown", "status": "source_confirmed/visually_measured/unknown",
         "source_evidence": "evidence object"}
    ],
    "mep_schedule": [
        {"id": "stable device/route ID", "discipline": "electrical/mechanical-services/plumbing",
         "symbol_or_kind": "legend-matched symbol or unknown", "room_or_level": "room/level or unknown",
         "position": "visually measured source coordinate or unknown",
         "route_points": "only where visible", "connected_to": ["device IDs"],
         "annotation": "verbatim readable note", "status": "source_confirmed/visually_measured/unknown",
         "source_evidence": "evidence object"}
    ],
    "uncertainties": [
        {"field": "unknown field", "reason": "not dimensioned/not legible/no scale/not in source/needs user decision",
         "question_before_native_mutation": "specific missing information, or null when no question needed"}
    ],
    "native_planning_rule": "Create floor_plan_json or mep_drawing_json arguments only after mapping the measured values to the exact shared/host schema. Do not fill unknowns with guessed coordinates or default dimensions.",
    "critical_distinction": "This is the required output shape for the model to derive from the provided image, not pre-extracted geometry values or a claim that the builder has executed.",
}
ARCHITECTURAL_PRINCIPLE_LESSONS = (
    {
        "id": "wall-topology-once",
        "split": "train",
        "principle": "The building has one continuous external perimeter and every shared internal partition is created once. Room spaces are not independent boxes with duplicate walls.",
        "must_check": ["closed exterior boundary", "shared partitions not duplicated", "wall thickness retained", "corners and T-junctions connected", "no room overlaps"],
        "failure_modes": ["double walls on shared boundaries", "gaps in external perimeter", "rooms drawn as isolated nested rectangles", "walls crossing actual openings"],
    },
    {
        "id": "space-adjacency-circulation",
        "split": "train",
        "principle": "Rooms form a connected spatial plan. Adjacency declarations must correspond to real shared boundaries or valid door connections; entrances, corridors and stairs must provide usable access.",
        "must_check": ["room identity and area", "bedroom/bathroom adjacency", "entrance and corridor access", "privacy and circulation", "no trapped rooms"],
        "failure_modes": ["label-only adjacency", "inaccessible room", "door connects the wrong spaces", "circulation blocked by a door swing or stair"],
    },
    {
        "id": "door-host-and-swing",
        "split": "train",
        "principle": "A door is an opening in a real host wall, with a position, clear width, leaf arrangement, jamb/hinge side, handing and swing direction connected to the spaces on both sides.",
        "must_check": ["correct host wall", "wall breaks at opening", "opening width and height", "connected spaces", "leaf count and hinge/swing where visible"],
        "failure_modes": ["door symbol over continuous wall", "opening on an unshared internal boundary", "wrong swing side", "double door treated as two unrelated openings"],
    },
    {
        "id": "window-host-and-opening",
        "split": "validation",
        "principle": "A window is a hosted wall opening, not a rectangle drawn on top of an unbroken wall. Its width, position, height, sill and nearby corners/pier constraints must be retained.",
        "must_check": ["external/internal wall identity", "wall opening actually exists", "width and position", "sill/head heights where supplied", "corner and pier clearance"],
        "failure_modes": ["window floats outside wall", "wall remains solid through window", "resizing symbol without resizing wall opening", "invented sill/head dimensions"],
    },
    {
        "id": "stair-and-void-coordination",
        "split": "train",
        "principle": "A stair is a connected route between levels. Flights, risers, treads, landings, stairwell opening, direction and upper/lower floor alignment must agree.",
        "must_check": ["source and destination levels", "stairwell footprint fits both plates", "flight/riser/tread and landing geometry", "upper slab opening or void", "dog-leg/half-turn orientation and headroom inputs"],
        "failure_modes": ["stair that terminates at a wall", "misaligned upper landing", "missing slab opening", "stair symbol mistaken for a constructed 3D stair"],
    },
    {
        "id": "multi-storey-building-stack",
        "split": "test",
        "principle": "Each storey has its own floor plate and floor-plan geometry. Floor-to-floor height, clear ceiling height, slab, service zone, vertical voids and level elevations must be consistent.",
        "must_check": ["plot extent", "independent floor plate per level", "cumulative finished-floor elevations", "clear height plus slab plus service zone does not exceed floor-to-floor", "open-to-below void connects lower and upper levels"],
        "failure_modes": ["copying the same storey without checking changes", "upper plate outside plot", "inconsistent elevations", "void crossing an upper room"],
    },
    {
        "id": "interactive-revision-preserve",
        "split": "validation",
        "principle": "A conversational edit must target a selected or unambiguous existing native object and change only requested properties while preserving its identity and unrelated constraints.",
        "must_check": ["stable object identity", "active level and host", "changed property", "preserved properties and dependent objects", "user approval", "real undo and state comparison"],
        "failure_modes": ["editing the wrong floor's similarly named object", "moving an opening when only swing was requested", "changing unrelated walls", "claiming undo without the host operation"],
    },
    {
        "id": "mep-legend-devices-routes",
        "split": "train",
        "principle": "Read the discipline legend and identify devices, room assignments, explicit coordinates, routes and endpoints. A route connects to the intended devices; a schematic is not an engineered calculation package.",
        "must_check": ["discipline and symbol legend", "room/level assignment", "device identity and kind", "route points and endpoint linkage", "unresolved design standards and calculations"],
        "failure_modes": ["misreading symbol legend", "route endpoint does not coincide with device", "mixing upper/ground floor systems", "inventing cable/duct/pipe sizes or declaring code compliance"],
    },
    {
        "id": "source-facts-and-uncertainty",
        "split": "test",
        "principle": "Every plan separates visible/source-confirmed values, inferred relationships, approved proposals and unknowns. Do not turn a guess into a confirmed metric dimension.",
        "must_check": ["source sheet and revision", "drawing units and scale", "dimension legibility", "confidence/uncertainty", "questions required before native mutation"],
        "failure_modes": ["assuming unknown raster scale", "inventing wall thickness", "assuming unlabelled room dimension", "misrepresenting a generic MEP reference as same-building coordination"],
    },
)

def _architectural_principle_lesson_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for principle in ARCHITECTURAL_PRINCIPLE_LESSONS:
        for host in HOSTS:
            target = {
                "lesson_type": "architectural_and_mep_operator_principle",
                "host": host,
                "principle_id": principle["id"],
                "principle": principle["principle"],
                "must_check": principle["must_check"],
                "failure_modes": principle["failure_modes"],
                "host_capability_limits": HOST_BUILDER_CAPABILITIES[host],
                "execution_status": "NOT_EXECUTED_PLAN_ONLY",
                "native_execution_evidence": False,
                "counts_toward_native_trace_quota": False,
                "lesson_status": "reference_supervision_not_execution_evidence",
            }
            user_context = {
                "task": "apply_architectural_or_mep_principle_when_interpreting_a_drawing",
                "host": host,
                "principle_id": principle["id"],
                "host_tool_references": RUNTIME_TOOLS[host],
                "instruction": "Explain how the principle changes the proposed host-native operation plan, which native objects and relationships must be checked, which capabilities are absent/limited, and which missing source values must be requested. Do not claim execution.",
            }
            source_hash = canonical_sha({"principle_id": principle["id"], "host": host})
            rows.append(_append_message_row(
                record_id=f"principle-{principle['id']}-{host}",
                split=principle["split"],
                split_group=f"phase3-principle:{principle['id']}",
                source_group_sha256=source_hash,
                host=host,
                domain="architectural_floor_plan_principle",
                stage="cad_bim_fluency",
                system=_host_system_prompt(host, ""),
                user_text=json.dumps(user_context, ensure_ascii=False, sort_keys=True),
                assistant_target=target,
                images=None,
                extra={"principle_id": principle["id"], "record_type": "architectural_principle_lesson"},
            ))
    return rows


MEP_TEXT_CATALOG_PATH = Path("training/nextai/operator_phase2/mep_drawing_sources.v1.json")

def _mep_text_reference_rows(repo_root: Path, principles: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Create honest source-description-only MEP planning lessons.

    The nine CC0 source pages are catalogued, but their DXF bytes and rendered
    images have not been materialized. These rows use the published text
    descriptions only and are not image-conditioned drawing examples.
    """
    catalog_path = repo_root / MEP_TEXT_CATALOG_PATH
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    if (
        catalog.get("schema_version") != "nextai.mep-drawing-source-catalog.v1"
        or catalog.get("license") != "CC0-1.0"
    ):
        raise ActionPlanDatasetError("MEP text reference catalogue is not the expected CC0 source catalog.")
    sources = catalog.get("sources") or []
    if len(sources) != 9:
        raise ActionPlanDatasetError("MEP text reference lessons require the nine-sheet CC0 source catalog.")
    split_discipline = {
        split: {discipline: 0 for discipline in ("hvac", "electrical", "plumbing")}
        for split in SPLITS
    }
    rows: list[dict[str, Any]] = []
    primary_tool = {
        "autocad": "autocad.create_mep_schematic",
        "revit": "revit.create_mep_schematic",
        "freecad": "freecad.create_mep_schematic",
        "bimcraft": "bimcraft.execute",
    }
    for source in sources:
        source_id = str(source.get("id") or "")
        split = str(source.get("split") or "")
        discipline = str(source.get("discipline") or "")
        if not source_id or split not in SPLITS or discipline not in split_discipline[split]:
            raise ActionPlanDatasetError("MEP source description is missing its ID, split or discipline.")
        if source.get("license") not in (None, "CC0-1.0"):
            raise ActionPlanDatasetError("MEP source description has an unapproved licence.")
        description = str(source.get("description") or "").strip()
        if not description:
            raise ActionPlanDatasetError("MEP source description is empty: " + source_id)
        split_discipline[split][discipline] += 1
        source_hash = canonical_sha({
            "source_id": source_id,
            "source_page_url": source.get("source_page_url"),
            "description": description,
            "license": "CC0-1.0",
        })
        for host in HOSTS:
            tool_id = primary_tool[host]
            tool = next((item for item in RUNTIME_TOOLS[host] if item["tool_id"] == tool_id), None)
            tool_status = tool["status"] if tool else (
                "live_mcp_command_discovery_required" if host == "bimcraft" else "no_direct_typed_tool_binding"
            )
            host_limit = (
                "Current Revit MEP tool creates DetailCurve/TextNote schematic annotation only; it does not create connected Pipe, Duct, CableTray or Conduit systems."
                if host == "revit" else
                "Current AutoCAD MEP tool creates editable 2D schematic geometry/labels; it does not perform electrical, HVAC or hydraulic sizing."
                if host == "autocad" else
                "Current FreeCAD MEP tool creates editable native schematic objects; engineering connectivity/sizing and code compliance are not implied."
                if host == "freecad" else
                "Refresh live BIMCraft MCP tools/list and list_commands; use only command IDs and inputSchema exposed by the current connected project."
            )
            target = {
                "plan_type": "proposed_native_action_plan_from_source_description",
                "target_host": host,
                "discipline": discipline,
                "source_record_id": source_id,
                "source_title": source.get("title"),
                "source_description": description,
                "source_page_url": source.get("source_page_url"),
                "source_license": "CC0-1.0",
                "source_declared_units": "millimetres, as stated by source catalog",
                "source_image_materialized": False,
                "source_dxf_materialized": False,
                "image_conditioned": False,
                "candidate_tool_id": tool_id,
                "discovery_tool_id": "bimcraft.list_commands" if host == "bimcraft" else None,
                "candidate_tool_status": tool_status,
                "host_capability_limit": host_limit,
                "planning_steps": [
                    "Treat the published source description as a textual reference only; do not claim to have visually inspected an unavailable image.",
                    "Identify only devices, symbols, routes, schedules, dimensions and notes explicitly listed in the source description.",
                    "Discover the selected host's current live tool IDs and exact input schemas before proposing arguments.",
                    "Separate drawing representation from engineering design: do not invent or calculate unprovided loads, cable ratings, duct sizes, airflows, pipe diameters, pressure, gradients or code compliance.",
                    "Prepare a proposed ordered native schematic/object plan within the selected host's current adapter capability.",
                    "Report missing image/source bytes and any native connector function gap before mutation.",
                ],
                "arguments_policy": "No coordinates or geometry can be recovered from the text description alone. An actual rendered source sheet and exact live host schemas are required before dimensioned native arguments are proposed.",
                "execution_status": "NOT_EXECUTED_PLAN_ONLY",
                "native_execution_evidence": False,
                "counts_toward_native_trace_quota": False,
                "training_evidence_class": "proposed_native_action_plan_from_source_description",
                "not_a_receipt": True,
            }
            user_context = {
                "task": "prepare_a_proposed_host_specific_mep_action_plan_from_source_description",
                "target_application": host,
                "source_reference": {
                    "id": source_id,
                    "title": source.get("title"),
                    "discipline": discipline,
                    "description": description,
                    "source_page_url": source.get("source_page_url"),
                    "source_license": "CC0-1.0",
                    "declared_drawing_units": "millimetres",
                },
                "available_runtime_tools": RUNTIME_TOOLS[host],
                "instruction": (
                    "This reference's original DXF and rendered image are not present in this action-plan pack. "
                    "Use only the written description. Do not fabricate a drawing view, coordinate, dimension or native receipt. "
                    "Return a host-specific proposed plan and explicitly state which visual/source information remains unavailable."
                ),
            }
            rows.append(_append_message_row(
                record_id=f"mep-text-{source_id}-{host}",
                split=split,
                split_group=f"mep-source-description:{source_id}",
                source_group_sha256=source_hash,
                host=host,
                domain="mep_text_reference_action_plan",
                stage="cad_bim_fluency",
                system=_host_system_prompt(host, principles),
                user_text=json.dumps(user_context, ensure_ascii=False, sort_keys=True),
                assistant_target=target,
                images=None,
                extra={
                    "source_sheet_id": source_id,
                    "source_discipline": discipline,
                    "source_license": "CC0-1.0",
                    "source_image_materialized": False,
                    "source_dxf_materialized": False,
                    "record_type": "mep_text_reference_action_plan",
                    "training_evidence_class": "proposed_native_action_plan_from_source_description",
                },
            ))
    if any(split_discipline[split] != {"hvac": 1, "electrical": 1, "plumbing": 1} for split in SPLITS):
        raise ActionPlanDatasetError("Each MEP text-reference split must include one HVAC, electrical and plumbing source.")
    return rows, {
        "catalog_path": MEP_TEXT_CATALOG_PATH.as_posix(),
        "catalog_sha256": sha256_file(catalog_path),
        "publisher": catalog.get("publisher"),
        "license": "CC0-1.0",
        "source_record_count": len(sources),
        "source_splits": split_discipline,
        "host_plan_counts": {split: {host: 3 for host in HOSTS} for split in SPLITS},
        "source_images_materialized": False,
        "source_dxfs_materialized": False,
        "native_execution_records": 0,
        "native_trace_quota_contribution": 0,
        "limitation": "These nine CC0 records are text-description-only MEP planning lessons. They are not image-conditioned examples, not a coordinated same-building package, and not native execution traces.",
    }


def _runtime_tool_lesson_rows(principles: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for host in HOSTS:
        tools = RUNTIME_TOOLS[host]
        for index, tool in enumerate(tools):
            split = "test" if index % 10 == 0 else "validation" if index % 10 == 1 else "train"
            target = {
                "lesson_type": "source_implemented_native_adapter_tool_capability",
                "host": host,
                "tool_id": tool["tool_id"],
                "purpose": tool["purpose"],
                "read_only": tool["read_only"],
                "argument_contract_reference": tool["arguments"],
                "implementation_evidence_status": tool["status"],
                "execution_status": "NOT_EXECUTED_PLAN_ONLY",
                "native_execution_evidence": False,
                "limitations": [
                    "source implementation does not prove the connector has passed installed desktop acceptance",
                    "the live tool/schema may differ by installed host version and must be rediscovered before execution",
                ],
            }
            if tool["tool_id"] == "revit.create_mep_schematic":
                target["limitations"].append("produces DetailCurve/TextNote schematic overlay only, not connected Revit MEP systems")
            if tool["tool_id"] == "autocad.modify_line":
                target["limitations"].append("modifies LINE endpoints only; do not claim generic OFFSET/TRIM/EXTEND support")
            user_context = {
                "task": "learn_native_adapter_tool_capability",
                "host": host,
                "tool_reference": tool,
                "instruction": "Explain exact intended use and argument shape; identify what this adapter does not support; require live version/schema discovery before real action.",
            }
            split_group = "runtime-tool:" + tool["tool_id"]
            rows.append(_append_message_row(
                record_id="runtime-tool-" + tool["tool_id"],
                split=split,
                split_group=split_group,
                source_group_sha256=canonical_sha({"runtime_tool": tool["tool_id"], "host": host}),
                host=host,
                domain="native_tool_capability",
                stage="operator_methods",
                system=_host_system_prompt(host, principles),
                user_text=json.dumps(user_context, ensure_ascii=False, sort_keys=True),
                assistant_target=target,
                images=None,
                extra={"tool_id": tool["tool_id"]},
            ))
    return rows


def validate_action_plan_records(rows_by_split: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    seen_ids: set[str] = set()
    group_splits: dict[str, str] = {}
    host_counts: dict[str, dict[str, int]] = {split: {host: 0 for host in HOSTS} for split in SPLITS}
    plan_counts: dict[str, dict[str, int]] = {split: {host: 0 for host in HOSTS} for split in SPLITS}
    image_records = 0
    operation_records = 0
    for split, rows in rows_by_split.items():
        for row in rows:
            record_id = str(row.get("record_id") or "")
            if not record_id or record_id in seen_ids:
                raise ActionPlanDatasetError("Missing or duplicate record_id: " + record_id)
            seen_ids.add(record_id)
            if row.get("split") != split or row.get("application") not in HOSTS or row.get("host_scope") != [row.get("application")]:
                raise ActionPlanDatasetError("Action-plan record has incorrect host or split scope: " + record_id)
            if row.get("native_execution_evidence") is not False or row.get("native_trace_record") is not False or row.get("counts_toward_native_trace_quota") is not False:
                raise ActionPlanDatasetError("A planning example was incorrectly labelled as native execution evidence: " + record_id)
            if row.get("execution_status") != "NOT_EXECUTED_PLAN_ONLY":
                raise ActionPlanDatasetError("Planning row has an invalid execution status: " + record_id)
            if any(key in row for key in PROHIBITED_RECEIPT_KEYS):
                raise ActionPlanDatasetError("Planning row contains native execution receipt fields: " + record_id)
            for key in ("split_group", "source_group_sha256"):
                value = str(row.get(key) or "")
                if value:
                    identity = key + ":" + value
                    previous = group_splits.setdefault(identity, split)
                    if previous != split:
                        raise ActionPlanDatasetError("Source group leaked across splits: " + identity)
            host = row["application"]
            host_counts[split][host] += 1
            if row.get("record_type") == "drawing_to_native_action_plan":
                plan_counts[split][host] += 1
                if not row.get("images"):
                    raise ActionPlanDatasetError("Drawing action-plan record has no multimodal image input.")
            messages = row.get("messages")
            if not isinstance(messages, list) or not any(m.get("role") == "user" for m in messages) or not any(m.get("role") == "assistant" for m in messages):
                raise ActionPlanDatasetError("Action-plan row has incomplete messages: " + record_id)
            if row.get("images"):
                image_records += 1
            if row.get("record_type") == "native_tool_capability_lesson":
                operation_records += 1
    return {
        "status": "PASS",
        "record_count": len(seen_ids),
        "host_counts": host_counts,
        "drawing_plan_counts": plan_counts,
        "image_conditioned_records": image_records,
        "capability_lesson_records": operation_records,
        "native_execution_records": 0,
        "native_trace_quota_contribution": 0,
        "cross_split_group_leakage": False,
    }


def build_action_plan_dataset(repo_root: Path, output_dir: Path, msd_pack_dir: Path | None = None, mechanical_pack_dir: Path | None = None) -> dict[str, Any]:
    repo_root = repo_root.resolve()
    output_dir = output_dir.resolve()
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    catalogue_path = repo_root / CATALOGUE_PATH
    principles_path = repo_root / PRINCIPLES_PATH
    inventory_path = repo_root / REFERENCE_INVENTORY_PATH
    for required in (catalogue_path, principles_path, inventory_path):
        if not required.is_file():
            raise FileNotFoundError("Required Phase 3 reference input missing: " + str(required))
    catalogue = json.loads(catalogue_path.read_text(encoding="utf-8"))
    if catalogue.get("schema_version") != "nextai.native-operation-reference-catalog.v1":
        raise ActionPlanDatasetError("Unsupported native operation reference catalogue.")
    operations = catalogue.get("operations")
    if not isinstance(operations, list) or len(operations) < 100:
        raise ActionPlanDatasetError("Expected the reviewed host-specific native operation catalogue.")
    principles = principles_path.read_text(encoding="utf-8")
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    inventory_refs = {item.get("path"): item for item in inventory.get("approved_visual_reference_previews", [])}
    for sheet in APPROVED_SHEETS:
        item = inventory_refs.get(sheet["path"])
        if not item or item.get("user_approved") is not True:
            raise ActionPlanDatasetError("An approved preview is absent from the Phase 3 approval inventory: " + sheet["sheet_id"])
    rows_by_split: dict[str, list[dict[str, Any]]] = {split: [] for split in SPLITS}
    approved_rows = _approved_sheet_rows(repo_root, output_dir, principles, operations)
    for row in approved_rows:
        rows_by_split[row["split"]].append(row)
    if msd_pack_dir is not None:
        msd_rows = _msd_rows(msd_pack_dir.resolve(), output_dir, principles, operations)
        for row in msd_rows:
            rows_by_split[row["split"]].append(row)
    if mechanical_pack_dir is not None:
        for row in _mechanical_rows(mechanical_pack_dir.resolve(), output_dir, principles, operations):
            rows_by_split[row["split"]].append(row)
    for row in _operation_lesson_rows(operations, principles):
        rows_by_split[row["split"]].append(row)
    for row in _architectural_principle_lesson_rows():
        rows_by_split[row["split"]].append(row)
    mep_text_rows, mep_text_summary = _mep_text_reference_rows(repo_root, principles)
    for row in mep_text_rows:
        rows_by_split[row["split"]].append(row)
    for row in _runtime_tool_lesson_rows(principles):
        rows_by_split[row["split"]].append(row)

    if mechanical_pack_dir is None:
        raise ActionPlanDatasetError("Full Phase 3 action-plan training requires the pinned MIT mechanical reference pack for AutoCAD and FreeCAD.")
    mechanical_manifest_path = mechanical_pack_dir.resolve() / "manifest.json"
    mechanical_manifest = json.loads(mechanical_manifest_path.read_text(encoding="utf-8"))
    mechanical_plan_counts = {
        split: {host: sum(1 for row in rows_by_split[split] if row.get("generated_parametric_reference") is True and row.get("application") == host) for host in HOSTS}
        for split in SPLITS
    }
    required_mechanical = {"train": 1342, "validation": 335, "test": 212}
    for split, count in required_mechanical.items():
        for host in ("autocad", "freecad"):
            if mechanical_plan_counts[split][host] < count:
                raise ActionPlanDatasetError(f"Mechanical {split} {host} plans are below the pinned source count.")
        for host in ("revit", "bimcraft"):
            if mechanical_plan_counts[split][host] != 0:
                raise ActionPlanDatasetError("Mechanical component reconstruction must not be allocated to Revit or BIMCraft.")
    quality = validate_action_plan_records(rows_by_split)
    if msd_pack_dir is None:
        raise ActionPlanDatasetError("A full Phase 3 action-plan run requires the pinned 200/40/50 MSD architectural reference pack. The approved four-sheet seed alone is not broad enough for 6,000 steps.")
    expected_msd = {"train": 200, "validation": 40, "test": 50}
    msd_manifest = json.loads((msd_pack_dir.resolve() / "manifest.json").read_text(encoding="utf-8"))
    actual_msd = Counter(item.get("split") for item in msd_manifest.get("records", []))
    if any(actual_msd[split] < count for split, count in expected_msd.items()):
        raise ActionPlanDatasetError("Supplemental MSD pack does not meet 200/40/50 unique plan references.")
    required_host_counts = {"train": 200, "validation": 40, "test": 50}
    for split in SPLITS:
        for host in HOSTS:
            if quality["drawing_plan_counts"][split][host] < required_host_counts[split]:
                raise ActionPlanDatasetError(f"{split} {host} drawing-plan records below required count: {quality['drawing_plan_counts'][split][host]}")

    manifest_artifacts = {}
    split_counts = {}
    host_counts = {}
    source_groups = {}
    for split in SPLITS:
        rows = rows_by_split[split]
        relative = f"{split}.jsonl"
        digest = _jsonl_write(output_dir / relative, rows)
        split_counts[split] = len(rows)
        host_counts[split] = dict(Counter(row["application"] for row in rows))
        source_groups[split] = len({row["source_group_sha256"] for row in rows})
        manifest_artifacts[split] = {
            "sft_path": relative,
            "sft_sha256": digest,
            "records": len(rows),
            "image_conditioned_records": sum(bool(row.get("images")) for row in rows),
        }
    all_image_assets = []
    for path in sorted((output_dir / "images").rglob("*")):
        if path.is_file():
            all_image_assets.append({
                "path": path.relative_to(output_dir).as_posix(),
                "sha256": sha256_file(path),
                "bytes": path.stat().st_size,
            })
    manifest = {
        "schema_version": ACTION_PLAN_SCHEMA,
        "status": "PASS",
        "phase": "operator_phase3",
        "phase3_training_mode": "action_plan",
        "optimizer_steps_target": 6000,
        "training_evidence_class": "proposed_native_action_plan_and_documented_capability_supervision",
        "native_execution_evidence": False,
        "native_execution_records": 0,
        "native_trace_records": 0,
        "native_trace_quota_contribution": 0,
        "four_host_action_plan_coverage_status": "PASS",
        "required_hosts": list(HOSTS),
        "all_hosts_receive_independent_host_specific_plans": True,
        "all_hosts_receive_same_approved_reference_image_bytes_for_each_reference_sheet": True,
        "all_plans_are_proposals_not_execution_receipts": True,
        "desktop_acceptance_required_before_training": False,
        "desktop_acceptance_required_before_native_operator_release": True,
        "phase2_dataset_modified": False,
        "phase2_source_fingerprint": "unchanged-and-not-imported",
        "approved_user_reference_sheet_ids": [sheet["sheet_id"] for sheet in APPROVED_SHEETS],
        "approved_user_reference_count": len(APPROVED_SHEETS),
        "approved_drawing_reading_targets": {sheet["sheet_id"]: sheet.get("source_reading_targets", {}) for sheet in APPROVED_SHEETS},
        "approved_reference_image_hashes": {
            sheet["sheet_id"]: sha256_file(output_dir / "images" / "approved" / Path(sheet["path"]).name)
            for sheet in APPROVED_SHEETS
        },
        "mechanical_plan_counts": {split: dict(mechanical_plan_counts[split]) for split in SPLITS},
        "supplemental_mechanical_source": {
            "dataset_id": mechanical_manifest["dataset_id"],
            "revision": mechanical_manifest["dataset_revision"],
            "license": mechanical_manifest["license"],
            "source_pack_manifest_sha256": sha256_file(mechanical_manifest_path),
            "source_record_split_counts": mechanical_manifest.get("split_counts"),
            "source_assembly_family_count": mechanical_manifest.get("source_assembly_family_count"),
            "source_description": mechanical_manifest.get("source_description"),
            "limitations": [
                "programmatically generated/parametric drawing variants from 17 base STEP assembly families",
                "interpretation and proposed action-plan supervision only, not production-certified manufacturing data",
                "current adapter tool registries do not directly expose every documented 3D/PartDesign feature operation",
                "mechanical-part tasks are allocated to AutoCAD and FreeCAD only",
            ],
        },
        "supplemental_architecture_source": {
            "dataset_id": msd_manifest["dataset_id"],
            "revision": msd_manifest["dataset_revision"],
            "license": msd_manifest["license"],
            "source_pack_manifest_sha256": sha256_file(msd_pack_dir.resolve() / "manifest.json"),
            "split_counts": dict(actual_msd),
            "scope_limitations": [
                "multi-apartment building-complex structural-mask references, not construction-ready detached-house plans",
                "source coordinate units are not established and no metric conversion is applied",
                "room/access topology supervision does not replace detailed door/window/wall construction sheets",
            ],
        },
        "supplemental_mep_text_references": mep_text_summary,
        "capability_sources": {
            "operation_catalogue_path": CATALOGUE_PATH.as_posix(),
            "operation_catalogue_sha256": sha256_file(catalogue_path),
            "operation_count": len(operations),
            "runtime_tool_registry_host_count": len(RUNTIME_TOOLS),
            "principles_note_path": PRINCIPLES_PATH.as_posix(),
            "principles_note_sha256": sha256_file(principles_path),
            "floor_plan_contract_path": "adapters/universal-host/floorplan_contract.py",
            "floor_plan_contract_sha256": sha256_file(repo_root / "adapters/universal-host" / "floorplan_contract.py"),
            "building_level_stack_path": "adapters/universal-host/building_level_stack.py",
            "building_level_stack_sha256": sha256_file(repo_root / "adapters/universal-host" / "building_level_stack.py"),
            "mep_drawing_generator_path": "adapters/universal-host/mep_drawing_generator.py",
            "mep_drawing_generator_sha256": sha256_file(repo_root / "adapters/universal-host" / "mep_drawing_generator.py"),
            "reference_inventory_sha256": sha256_file(inventory_path),
        },
        "split_counts": split_counts,
        "host_counts": host_counts,
        "source_group_counts": source_groups,
        "quality_validation": quality,
        "image_assets": all_image_assets,
        "artifacts": manifest_artifacts,
        "data_fingerprint": canonical_sha({split: manifest_artifacts[split]["sft_sha256"] for split in SPLITS}),
        "limitations": [
            "A proposed action plan is supervision for planning only; no native app mutation is claimed.",
            "Static operation catalogues are human-readable capability references, not current installed application schemas.",
            "BIMCraft schemas and command IDs must be rediscovered from the connected live instance before each action batch.",
            "Revit MEP schematic adapter is currently 2D DetailCurve/TextNote overlay only, not connected Pipe/Duct/CableTray/Conduit systems.",
            "No complete same-building eight-sheet MEP package is admitted; E-101 and PL-DETAIL remain separate task references as recorded.",
            "Mechanical interpretation references are generated/parametric examples, not production-certified manufacturing data or native execution traces.",
        ],
    }
    manifest_path = output_dir / "dataset_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    validation = validate_action_plan_manifest(manifest, output_dir, max_steps=6000)
    (output_dir / "action_plan_dataset_validation.json").write_text(json.dumps(validation, indent=2) + "\n", encoding="utf-8")
    return {**validation, "dataset_manifest_path": str(manifest_path), "data_fingerprint": manifest["data_fingerprint"]}


def validate_action_plan_manifest(manifest: dict[str, Any], data_dir: Path, *, max_steps: int) -> dict[str, Any]:
    if max_steps != 6000:
        raise ActionPlanDatasetError("Phase 3 action-plan training requires exactly 6,000 additional optimizer steps.")
    required = {
        "schema_version": ACTION_PLAN_SCHEMA,
        "status": "PASS",
        "phase3_training_mode": "action_plan",
        "optimizer_steps_target": 6000,
        "native_execution_evidence": False,
        "native_execution_records": 0,
        "native_trace_records": 0,
        "native_trace_quota_contribution": 0,
        "four_host_action_plan_coverage_status": "PASS",
        "all_hosts_receive_independent_host_specific_plans": True,
        "all_plans_are_proposals_not_execution_receipts": True,
        "desktop_acceptance_required_before_training": False,
        "desktop_acceptance_required_before_native_operator_release": True,
    }
    mismatches = {key: {"expected": value, "actual": manifest.get(key)} for key, value in required.items() if manifest.get(key) != value}
    if mismatches:
        raise ActionPlanDatasetError("Phase 3 action-plan manifest contract failed: " + json.dumps(mismatches, sort_keys=True))
    if set(manifest.get("required_hosts", [])) != set(HOSTS):
        raise ActionPlanDatasetError("Action-plan dataset must contain exactly the four supported hosts.")
    artifacts = manifest.get("artifacts")
    split_counts = manifest.get("split_counts") or {}
    for split in SPLITS:
        item = (artifacts or {}).get(split)
        if not isinstance(item, dict):
            raise ActionPlanDatasetError("Missing action-plan split artifact: " + split)
        path = Path(str(item.get("sft_path") or ""))
        if not path.parts or path.is_absolute() or ".." in path.parts:
            raise ActionPlanDatasetError("Unsafe action-plan split path: " + split)
        full_path = (data_dir / path).resolve()
        try:
            full_path.relative_to(data_dir.resolve())
        except ValueError as exc:
            raise ActionPlanDatasetError("Action-plan split file escapes data directory.") from exc
        if not full_path.is_file() or sha256_file(full_path) != item.get("sft_sha256"):
            raise ActionPlanDatasetError("Action-plan split SHA mismatch: " + split)
        records = [json.loads(line) for line in full_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if len(records) != int(split_counts.get(split, -1)) or len(records) != int(item.get("records", -2)):
            raise ActionPlanDatasetError("Action-plan split row count mismatch: " + split)
        for row in records:
            if row.get("split") != split or row.get("native_execution_evidence") is not False or row.get("execution_status") != "NOT_EXECUTED_PLAN_ONLY":
                raise ActionPlanDatasetError("Plan row incorrectly claims execution or has wrong split.")
            if any(key in row for key in PROHIBITED_RECEIPT_KEYS):
                raise ActionPlanDatasetError("Plan row contains a native receipt field.")
            for image in row.get("images") or []:
                image_path = Path(str(image))
                if image_path.is_absolute() or ".." in image_path.parts:
                    raise ActionPlanDatasetError("Unsafe image asset path.")
                target = (data_dir / image_path).resolve()
                try:
                    target.relative_to(data_dir.resolve())
                except ValueError as exc:
                    raise ActionPlanDatasetError("Image path escapes action-plan dataset.") from exc
                if not target.is_file():
                    raise FileNotFoundError(target)
    fingerprint = canonical_sha({split: artifacts[split]["sft_sha256"] for split in SPLITS})
    if manifest.get("data_fingerprint") != fingerprint:
        raise ActionPlanDatasetError("Action-plan data fingerprint mismatch.")
    return {
        "status": "PASS",
        "phase3_training_mode": "action_plan",
        "optimizer_steps_target": 6000,
        "split_counts": split_counts,
        "host_counts": manifest.get("host_counts"),
        "native_execution_records": 0,
        "native_trace_quota_contribution": 0,
        "desktop_acceptance": "POST_TRAINING_NATIVE_OPERATOR_RELEASE_GATE",
        "data_fingerprint": fingerprint,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--msd-pack-dir", type=Path, required=True,
                        help="Path to the pinned 200/40/50 Modified Swiss Dwellings reference pack built by build_architectural_reference_corpus.py.")
    parser.add_argument("--mechanical-pack-dir", type=Path, required=True,
                        help="Path to the pinned MIT 1,889-record mechanical reference pack built by build_mechanical_reference_corpus.py.")
    args = parser.parse_args()
    result = build_action_plan_dataset(
        args.repo_root, args.output_dir, args.msd_pack_dir, args.mechanical_pack_dir
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
