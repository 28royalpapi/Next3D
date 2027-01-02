#!/usr/bin/env python3
"""Image-free written-brief -> confirmed NextAI plan acceptance runner.

Runs the actual pinned NextAI SYSTEM_PROMPT and native architectural tool schemas
against the recovered Phase 2 adapter. The output is checked by the production
brief-intake, architectural-plan and floor-plan validators before it is accepted.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import re
import sys
import time
from pathlib import Path
from typing import Any

def assignment(tree: ast.Module, name: str) -> Any:
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name for target in node.targets
        ):
            return ast.literal_eval(node.value)
    raise KeyError(f"Expected literal assignment {name!r} was not found.")


def extract_contracts(repo_root: Path) -> tuple[str, list[dict[str, Any]]]:
    ui_path = repo_root / "adapters/nextcad-ai/NextAI/next_ai/ui.py"
    tools_path = repo_root / "adapters/nextcad-ai/NextAI/next_ai/tool_registry.py"
    ui_tree = ast.parse(ui_path.read_text(encoding="utf-8"), filename=str(ui_path))
    tools_tree = ast.parse(tools_path.read_text(encoding="utf-8"), filename=str(tools_path))
    system_prompt = assignment(ui_tree, "SYSTEM_PROMPT")
    catalogue = assignment(tools_tree, "TOOLS")
    selected = [
        item for item in catalogue
        if isinstance(item, dict)
        and item.get("name") in {"queue_architectural_floor_plan", "queue_multistorey_building"}
    ]
    if {item["name"] for item in selected} != {
        "queue_architectural_floor_plan", "queue_multistorey_building"
    }:
        raise RuntimeError("The two production architectural native tool schemas were not found.")
    return system_prompt, selected


def parse_json_object(text: str) -> dict[str, Any]:
    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", text):
        try:
            value, _ = decoder.raw_decode(text[match.start():])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError("Model did not return a complete JSON object.")


def make_cases() -> list[dict[str, Any]]:
    """Build natural-language briefs with room programmes, but no preassigned layout geometry."""
    cases: list[dict[str, Any]] = []
    roof_types = ["gable", "hip", "flat", "shed", "mansard"]

    def space(
        room_id: str,
        name: str,
        space_type: str,
        target_area_m2: float,
    ) -> dict[str, Any]:
        return {
            "id": room_id,
            "name": name,
            "space_type": space_type,
            "target_area_m2": float(target_area_m2),
        }

    def bedrooms(count: int, prefix: str, area_adjustment: float) -> list[dict[str, Any]]:
        result = []
        for index in range(1, count + 1):
            master = index == 1
            room_id = f"{prefix.casefold().replace(' ', '_')}bedroom_{index:02d}"
            name = f"{prefix.title()}Master Bedroom" if master else f"{prefix.title()}Bedroom {index}"
            result.append(space(
                room_id,
                name.strip(),
                "master_bedroom" if master else "bedroom",
                (23.0 if master else 17.0) + area_adjustment,
            ))
        return result

    def programme_text(program: list[dict[str, Any]]) -> str:
        return "; ".join(
            f"{item['id']} named {item['name']} with a target area of "
            f"{item['target_area_m2']:g} square metres"
            for item in program
        )

    single_bedroom_counts = [2, 3, 4, 5, 6, 7, 8, 9, 10, 2]
    for index, bedroom_count in enumerate(single_bedroom_counts):
        bathroom_count = 2 if bedroom_count >= 4 else 1
        area_adjustment = (index % 3) * 1.5
        rooms = bedrooms(bedroom_count, "", area_adjustment)
        rooms.extend(
            space(f"bathroom_{n:02d}", f"Bathroom {n}", "bathroom", 5.5 + (index % 2))
            for n in range(1, bathroom_count + 1)
        )
        rooms.extend([
            space("entrance_hall", "Entrance Hall", "hall", 8.0 + (index % 3)),
            space("living_room", "Living Room", "living", 28.0 + (index % 4) * 2),
            space("dining_room", "Dining Room", "dining", 14.0 + (index % 3)),
            space("kitchen", "Kitchen", "kitchen", 14.0 + (index % 2) * 2),
            space("family_corridor", "Family Corridor", "corridor", 8.0 + (index % 3)),
        ])
        extra_window_rooms = 0
        if index % 3 == 0:
            rooms.append(space("study", "Study", "study", 12.0 + (index % 2)))
            extra_window_rooms = 1
        elif index % 3 == 1:
            rooms.append(space("utility_room", "Utility Room", "utility", 7.0))
            rooms.append(space("store_room", "Store Room", "storage", 5.0))
        else:
            rooms.append(space("prayer_room", "Prayer Room", "prayer", 9.0))
            extra_window_rooms = 1

        # The site and building envelope are constraints. No room positions, grid axes,
        # room-to-grid allocations, stairwell coordinates or wall segments are supplied.
        plate_width = 14000 + bedroom_count * 1100 + (index % 2) * 500
        plate_depth = 12500 + bedroom_count * 450 + (index % 3) * 500
        plot_width = plate_width + 6000
        plot_depth = plate_depth + 6000
        offset_x = 3000
        offset_y = 3000
        door_count = len(rooms)
        window_count = bedroom_count + bathroom_count + 3 + extra_window_rooms
        building_name = "Bungalow" if index % 2 == 0 else "Detached House"
        brief = (
            f"Design a one-storey detached residential {building_name.lower()} named "
            f"{building_name} {index + 1}. It is ground floor only, not a multi-storey building. "
            "Set building_type=residential, building_form=detached, storeys=1 and "
            "space_program_mode=custom. "
            f"The measured plot_dimensions_mm are width={plot_width}, depth={plot_depth}. "
            f"The measured site_dimensions_mm are width={plate_width}, depth={plate_depth}. "
            f"The building_floor_plate has x_mm={offset_x}, y_mm={offset_y}, "
            f"width_mm={plate_width}, depth_mm={plate_depth}. "
            "Use scale_mode=scaled, floor_layout_mode=room_by_room and millimetres. "
            "Set building_floor_plate to "
            f"{json.dumps({'x_mm': offset_x, 'y_mm': offset_y, 'width_mm': plate_width, 'depth_mm': plate_depth}, separators=(',', ':'))}. "
            "Set level_vertical_dimensions to "
            "[{level_id:ground,floor_to_floor_height_mm:3300,clear_ceiling_height_mm:3000,"
            "slab_thickness_mm:150,ceiling_service_zone_mm:150}] and "
            "floor_to_floor_height_mm=3300. Set vertical_circulation={stairs:false,elevator:false}. "
            "Proposed wall thickness is 200 mm. Set room_program to this complete exact schedule, "
            "preserving every ID, name, space_type and target_area_m2: "
            f"{json.dumps(rooms, ensure_ascii=False, separators=(',', ':'))}. "
            f"Readable room programme: {programme_text(rooms)}. "
            "These are room requirements, not a prescribed arrangement. No room coordinates, "
            "rectangles, grid axes, room-grid allocations, wall lines or template layout are supplied. "
            "Work out an original, dimensionally coherent arrangement inside the stated footprint. "
            "Use the target room areas, sensible room proportions, daylight and ventilation frontage, "
            "privacy, adjacency, entrance access and efficient circulation. The room rectangles must "
            "be the resulting space boundaries, not separate closed wall boxes. Create one exterior "
            "perimeter and each shared internal partition only once; do not create nested or duplicate "
            "walls around every room. Use a non-uniform arrangement where the room programme requires it. "
            "Mark Entrance Hall as the single is_entry room and provide one real exterior entrance door "
            "into it. Connect every other room to that entrance through real internal doors on actual "
            "shared room boundaries; every room must be reachable. "
            f"Provide exactly {door_count} doors and {window_count} windows. "
            "NextAI may propose their positions and dimensions for review; mark every proposed opening "
            "as proposed. Bedrooms, living, dining, kitchen and study/prayer rooms need appropriate "
            "exterior window provision; sanitary-room windows must have an explicit privacy strategy. "
            "Set door_count and window_count to the exact counts above and opening_placement_mode=proposed. "
            "Set floor_to_ceiling_openings_confirmed=true and floor_to_ceiling_openings=[]. "
            f"The roof form is {roof_types[index % len(roof_types)]}. "
            "Set services_requested=['architectural_only']. Do not add or omit named spaces."
        )
        cases.append({
            "case_id": f"detached-{index+1:02d}",
            "building_class": "single_storey_bungalow_or_detached_house",
            "user_request": brief,
            "expected_storeys": 1,
            "expected_rooms": len(rooms),
            "expected_bedrooms": bedroom_count,
            "expected_bathrooms": bathroom_count,
            "expected_levels": ["ground"],
            "expected_room_counts_by_level": {"ground": len(rooms)},
            "expected_openings_by_level": {
                "ground": {"doors": door_count, "windows": window_count}
            },
        })

    duplex_bedroom_counts = [3, 4, 5, 6, 7, 8, 9, 10, 4, 6]
    for index, total_bedrooms in enumerate(duplex_bedroom_counts):
        ground_bedrooms = (total_bedrooms + 1) // 2
        first_bedrooms = total_bedrooms - ground_bedrooms
        area_adjustment = (index % 4) * 1.25

        ground_rooms = bedrooms(ground_bedrooms, "Ground Floor ", area_adjustment)
        ground_rooms.append(space(
            "ground_bathroom", "Ground Floor Bathroom", "bathroom", 6.0 + (index % 2)
        ))
        ground_rooms.extend([
            space("entrance_hall", "Entrance Hall", "hall", 9.0 + (index % 2)),
            space("living_room", "Living Room", "living", 30.0 + (index % 3) * 2),
            space("dining_room", "Dining Room", "dining", 16.0 + (index % 2) * 2),
            space("kitchen", "Kitchen", "kitchen", 16.0 + (index % 3)),
            space("family_corridor", "Family Corridor", "corridor", 9.0),
        ])
        if index % 2 == 0:
            ground_rooms.append(space("utility_room", "Utility Room", "utility", 7.0))

        first_rooms = bedrooms(first_bedrooms, "First Floor ", area_adjustment)
        first_rooms.extend([
            space("first_bathroom", "First Floor Bathroom", "bathroom", 6.0 + (index % 2)),
            space("upper_lounge", "Upper Family Lounge", "lounge", 21.0 + (index % 3) * 2),
            space("study", "Study", "study", 12.0 + (index % 2)),
            space("stair_hall", "Stair Hall", "stair_hall", 12.0 + (index % 3)),
            space("upper_corridor", "Upper Corridor", "corridor", 7.0),
        ])

        plot_width = 26000 + (index % 3) * 1000
        plot_depth = 24000 + (index % 2) * 1000
        ground_width = 18000 + (index % 3) * 1000
        ground_depth = 16000 + (index % 2) * 1000
        first_width = 14000 + (index % 4) * 500
        first_depth = 13000 + (index % 3) * 500
        ground_x = (plot_width - ground_width) // 2
        ground_y = (plot_depth - ground_depth) // 2
        first_x = ground_x + (ground_width - first_width) // 2
        first_y = ground_y + (ground_depth - first_depth) // 2

        ground_doors = len(ground_rooms)
        first_doors = len(first_rooms)
        ground_windows = ground_bedrooms + 1 + 3
        first_windows = first_bedrooms + 1 + 2
        combined_rooms = ground_rooms + first_rooms
        level_programmes = [
            {"level_id": "ground", "spaces": ground_rooms},
            {"level_id": "first", "spaces": first_rooms},
        ]
        level_plates = [
            {"level_id": "ground", "x_mm": ground_x, "y_mm": ground_y,
             "width_mm": ground_width, "depth_mm": ground_depth},
            {"level_id": "first", "x_mm": first_x, "y_mm": first_y,
             "width_mm": first_width, "depth_mm": first_depth},
        ]
        level_dimensions = [
            {"level_id": "ground", "floor_to_floor_height_mm": 3600,
             "clear_ceiling_height_mm": 3000, "slab_thickness_mm": 200,
             "ceiling_service_zone_mm": 400},
            {"level_id": "first", "floor_to_floor_height_mm": 3300,
             "clear_ceiling_height_mm": 2800, "slab_thickness_mm": 200,
             "ceiling_service_zone_mm": 300},
        ]
        stair_type = "half_turn" if index % 4 == 0 else "dog_leg"
        stair_preference = stair_type
        stair_location = [
            "central", "near the entrance", "along the west side",
            "along the east side", "toward the rear family lounge",
        ][index % 5]
        levels_text = (
            f"Ground floor: {programme_text(ground_rooms)}. "
            f"First floor: {programme_text(first_rooms)}."
        )
        brief = (
            f"Design a two-storey detached residential duplex named Duplex {index + 1}. "
            "Set building_type=residential, building_form=detached, storeys=2 and "
            "space_program_mode=custom. The building has exactly ground and first floors. "
            f"The measured plot_dimensions_mm are width={plot_width}, depth={plot_depth}. "
            f"The site_dimensions_mm are width={plot_width}, depth={plot_depth}; floor plates are "
            "positioned within this plot. "
            f"The ground-floor plate is positioned at x={ground_x}, y={ground_y} mm "
            f"and measures {ground_width} x {ground_depth} mm. "
            f"The independently set-back first-floor plate is positioned at x={first_x}, "
            f"y={first_y} mm and measures {first_width} x {first_depth} mm. "
            "Keep the first floor as an independent floor plate; do not duplicate the ground-floor plan. "
            "Use scale_mode=scaled, floor_layout_mode=room_by_room and millimetres. "
            "Set level_floor_plates to the following exact independent site-positioned floor plates: "
            f"{json.dumps(level_plates, separators=(',', ':'))}. "
            "Set floor_to_floor_height_mm=3600 and level_vertical_dimensions to "
            f"{json.dumps(level_dimensions, separators=(',', ':'))}. "
            "Set room_program to this combined exact named schedule: "
            f"{json.dumps(combined_rooms, ensure_ascii=False, separators=(',', ':'))}. "
            "Set level_room_programs to these independent per-floor programmes: "
            f"{json.dumps(level_programmes, ensure_ascii=False, separators=(',', ':'))}. "
            "Preserve every room ID, name, space_type and target_area_m2. "
            "Proposed wall thickness is 200 mm on both levels. "
            f"The total bedroom count is exactly {total_bedrooms}; there are two bathrooms. "
            f"{levels_text} "
            "These are independent room programmes and area targets, not prescribed layouts. "
            "No room coordinates, rectangles, grid axes, room-grid allocations, stairwell coordinates, "
            "wall lines or template room arrangement are supplied. Design each level independently "
            "inside its own floor plate. Use the room-area targets, room proportions, daylight and "
            "ventilation frontage, privacy, circulation and real adjacency. Use one exterior shell per "
            "floor and one shared partition per adjoining room boundary; never draw nested room boxes "
            "or duplicate walls. Avoid assigning every room to a uniform grid cell. "
            "Mark ground-floor Entrance Hall as the single entry room and provide one exterior entrance "
            "door into it. Connect all other ground-floor rooms through real shared-boundary internal doors. "
            "Mark first-floor Stair Hall as its single entry room reached directly from the staircase. "
            "Connect all other first-floor rooms through real shared-boundary internal doors; no room may "
            "be unreachable. "
            f"Set vertical_circulation={{stairs:true,elevator:false,stair_type:{stair_type},"
            f"stair_location:{stair_location},stair_preference:{stair_preference},stair_width_mm:1000}}. "
            f"Provide one {'open-well half-turn' if stair_type == 'half_turn' else 'Nigerian dog-leg'} "
            "staircase connecting ground to first floor, clear width 1000 mm. "
            "Calculate risers, treads and landing from the 3600 mm floor-to-floor height. "
            "Propose a staircase footprint and stairwell opening in building coordinates; the footprint "
            "must fit within both floor plates and be contained by the first-floor Stair Hall. Do not assume "
            "a fixed stairwell position or size. "
            "The exact level_floor_plates, level_vertical_dimensions, room_program and "
            "level_room_programs records are already specified above; preserve their IDs and values. "
            "Set upper_floor_strategy=independent_setback_with_different_room_program, "
            "upper_floor_voids_confirmed=true, upper_floor_voids=[], "
            "floor_to_ceiling_openings_confirmed=true and floor_to_ceiling_openings=[]. "
            f"Provide exactly {ground_doors} ground-floor doors and {ground_windows} ground-floor windows; "
            f"provide exactly {first_doors} first-floor doors and {first_windows} first-floor windows. "
            "Set level_opening_counts for ground and first to those exact counts and "
            "opening_placement_mode=proposed. Propose opening positions and dimensions for review, "
            "marking every proposed value as proposed. Provide exterior windows to each habitable room "
            "and a privacy strategy for sanitary-room windows. "
            f"The roof form is {roof_types[(index + 2) % len(roof_types)]}. "
            "Set services_requested=['architectural_only']. Do not add or omit rooms or storeys."
        )
        cases.append({
            "case_id": f"duplex-{index+1:02d}",
            "building_class": "two_storey_duplex",
            "user_request": brief,
            "expected_storeys": 2,
            "expected_rooms": len(ground_rooms) + len(first_rooms),
            "expected_bedrooms": total_bedrooms,
            "expected_bathrooms": 2,
            "expected_levels": ["ground", "first"],
            "expected_room_counts_by_level": {
                "ground": len(ground_rooms),
                "first": len(first_rooms),
            },
            "expected_openings_by_level": {
                "ground": {"doors": ground_doors, "windows": ground_windows},
                "first": {"doors": first_doors, "windows": first_windows},
            },
        })

    # Guard against accidentally reintroducing the old test shortcut: briefs must
    # never disclose room rectangles, grid allocations, grid coordinates or stairwell coordinates.
    forbidden_layout_instructions = (
        "grid_room_allocations",
        "room-grid assignments",
        "room grid axes",
        "ground-floor grid",
        "first-floor local grid",
        "stairwell_rect",
        "central 5 m x 5 m",
        "x_start",
        "y_start",
    )
    for case in cases:
        lowered = case["user_request"].casefold()
        if any(token in lowered for token in forbidden_layout_instructions):
            raise RuntimeError(
                f"{case['case_id']} exposes preassigned room-layout geometry to the model."
            )
        if "floor_layout_mode=room_by_room" not in lowered:
            raise RuntimeError(
                f"{case['case_id']} does not request model-derived room-by-room geometry."
            )
    if len(cases) != 20:
        raise RuntimeError("The written-brief acceptance set must contain exactly 20 cases.")
    return cases

def write_floor_svg(
    raw_floor: dict[str, Any],
    output_path: Path,
    *,
    plot_width_mm: float,
    plot_depth_mm: float,
    plate_x_mm: float = 0.0,
    plate_y_mm: float = 0.0,
    stairwell_rect: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Render a scale-proportional, host-neutral drawing of validated plan geometry."""
    from html import escape
    from floorplan_contract import validate_floor_plan, wall_segments

    clean = validate_floor_plan(raw_floor)
    envelope = clean["envelope"]
    width = float(envelope["width_mm"])
    depth = float(envelope["depth_mm"])
    if min(width, depth, plot_width_mm, plot_depth_mm) <= 0:
        raise ValueError("SVG plot and floor dimensions must be positive.")
    if plate_x_mm < 0 or plate_y_mm < 0 or plate_x_mm + width > plot_width_mm + 1e-6 or plate_y_mm + depth > plot_depth_mm + 1e-6:
        raise ValueError("Validated floor plate falls outside the SVG plot boundary.")

    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="900" viewBox="0 0 {plot_width_mm:g} {plot_depth_mm:g}">',
        '<rect x="0" y="0" width="100%" height="100%" fill="#ffffff"/>',
        f'<rect x="0" y="0" width="{plot_width_mm:g}" height="{plot_depth_mm:g}" fill="none" stroke="#6b7280" stroke-width="45" stroke-dasharray="180 110"/>',
        f'<g transform="translate({plate_x_mm:g},{plate_y_mm:g})">',
        f'<rect x="0" y="0" width="{width:g}" height="{depth:g}" fill="#f8fafc" stroke="#111827" stroke-width="10"/>',
    ]
    fills = ["#e0f2fe", "#fef3c7", "#dcfce7", "#fce7f3", "#ede9fe", "#ffedd5"]
    for index, room in enumerate(clean["rooms"]):
        rect = room["rect"]
        rx, ry = float(rect["x_mm"]), float(rect["y_mm"])
        rw, rd = float(rect["width_mm"]), float(rect["depth_mm"])
        label = escape(str(room.get("name") or room["id"]))
        area = escape(str(room.get("area_label_text") or ""))
        elements.append(
            f'<rect x="{rx:g}" y="{ry:g}" width="{rw:g}" height="{rd:g}" '
            f'fill="{fills[index % len(fills)]}" fill-opacity="0.55" stroke="none"/>'
        )
        elements.append(
            f'<text x="{rx + rw/2:g}" y="{ry + rd/2:g}" text-anchor="middle" '
            f'font-family="sans-serif" font-size="{max(120,min(260,min(rw,rd)/9)):g}" '
            f'fill="#111827">{label}</text>'
        )
        if area:
            elements.append(
                f'<text x="{rx + rw/2:g}" y="{ry + rd/2 + 230:g}" text-anchor="middle" '
                f'font-family="sans-serif" font-size="115" fill="#374151">{area}</text>'
            )

    for wall in wall_segments(clean):
        start, end = wall["start_mm"], wall["end_mm"]
        stroke_width = 170 if wall["kind"] == "exterior" else 105
        elements.append(
            f'<line x1="{start[0]:g}" y1="{start[1]:g}" x2="{end[0]:g}" y2="{end[1]:g}" '
            f'stroke="#111827" stroke-width="{stroke_width}" stroke-linecap="square"/>'
        )

    room_by_id = {room["id"]: room for room in clean["rooms"]}
    for opening in clean["openings"]:
        room = room_by_id[opening["room_id"]]
        rect = room["rect"]
        x, y = float(rect["x_mm"]), float(rect["y_mm"])
        w, d = float(rect["width_mm"]), float(rect["depth_mm"])
        offset, span = float(opening["offset_mm"]), float(opening["width_mm"])
        if opening["wall"] == "south":
            x1, y1, x2, y2 = x + offset, y, x + offset + span, y
        elif opening["wall"] == "north":
            x1, y1, x2, y2 = x + offset, y + d, x + offset + span, y + d
        elif opening["wall"] == "west":
            x1, y1, x2, y2 = x, y + offset, x, y + offset + span
        else:
            x1, y1, x2, y2 = x + w, y + offset, x + w, y + offset + span
        color = "#dc2626" if opening["kind"] == "door" else "#0284c7"
        elements.append(
            f'<line x1="{x1:g}" y1="{y1:g}" x2="{x2:g}" y2="{y2:g}" '
            f'stroke="{color}" stroke-width="135" stroke-linecap="butt"/>'
        )

    if stairwell_rect:
        sx = float(stairwell_rect["x_mm"])
        sy = float(stairwell_rect["y_mm"])
        sw = float(stairwell_rect["width_mm"])
        sd = float(stairwell_rect["depth_mm"])
        if sx >= 0 and sy >= 0 and sx + sw <= width and sy + sd <= depth:
            elements.append(
                f'<rect x="{sx:g}" y="{sy:g}" width="{sw:g}" height="{sd:g}" '
                'fill="#fef08a" fill-opacity="0.28" stroke="#a16207" '
                'stroke-width="85" stroke-dasharray="180 90"/>'
            )
            elements.append(
                f'<text x="{sx + sw/2:g}" y="{sy + sd/2:g}" text-anchor="middle" '
                'font-family="sans-serif" font-size="160" fill="#854d0e">PROPOSED STAIR CORE</text>'
            )
    elements.append("</g>")
    elements.append(
        f'<text x="120" y="{max(250, plot_depth_mm - 160):g}" font-family="sans-serif" '
        'font-size="130" fill="#4b5563">Red = door • Blue = window • dashed border = plot • schematic output, verify dimensions</text>'
    )
    elements.append("</svg>")
    svg = "\n".join(elements) + "\n"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(svg, encoding="utf-8")
    import hashlib
    digest = hashlib.sha256(svg.encode("utf-8")).hexdigest()
    return {
        "path": str(output_path),
        "sha256": digest,
        "plot_mm": {"width": plot_width_mm, "depth": plot_depth_mm},
        "floor_plate_offset_mm": {"x": plate_x_mm, "y": plate_y_mm},
        "room_count": len(clean["rooms"]),
        "opening_count": len(clean["openings"]),
        "wall_segment_count": len(wall_segments(clean)),
    }


def normalized_layout_fingerprint(clean_floor: dict[str, Any]) -> str:
    """Hash room rectangles normalized to the envelope, ignoring names and IDs."""
    envelope = clean_floor["envelope"]
    width = float(envelope["width_mm"])
    depth = float(envelope["depth_mm"])
    if width <= 0 or depth <= 0:
        raise ValueError("A layout fingerprint needs a positive floor envelope.")
    rectangles = []
    for room in clean_floor["rooms"]:
        rect = room["rect"]
        rectangles.append([
            round(float(rect["x_mm"]) / width, 4),
            round(float(rect["y_mm"]) / depth, 4),
            round(float(rect["width_mm"]) / width, 4),
            round(float(rect["depth_mm"]) / depth, 4),
        ])
    payload = json.dumps(sorted(rectangles), separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


ARCHITECTURAL_PLAN_TOOL_NAMES = (
    "queue_architectural_floor_plan",
    "queue_multistorey_building",
)


def select_architectural_plan_schemas(
    tool_schemas: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Expose both production architecture tools and let the model choose."""
    selected: dict[str, dict[str, Any]] = {}
    for schema in tool_schemas:
        name = schema.get("name")
        if name not in ARCHITECTURAL_PLAN_TOOL_NAMES:
            continue
        if name in selected:
            raise RuntimeError(f"Duplicate production architecture tool schema: {name}")
        selected[name] = schema
    missing = [name for name in ARCHITECTURAL_PLAN_TOOL_NAMES if name not in selected]
    if missing or len(selected) != len(ARCHITECTURAL_PLAN_TOOL_NAMES):
        raise RuntimeError(f"Production architecture tool schemas are incomplete: {missing}")
    return [selected[name] for name in ARCHITECTURAL_PLAN_TOOL_NAMES]


def tool_plan_validation(
    updates: dict[str, Any],
    plan: Any,
    expected: dict[str, Any],
    repo_root: Path,
) -> dict[str, Any]:
    universal = repo_root / "adapters/universal-host"
    if str(universal) not in sys.path:
        sys.path.insert(0, str(universal))
    import design_intake
    from floorplan_contract import validate_floor_plan, validate_room_circulation, wall_segments

    brief = design_intake.merge_confirmed_answers({}, updates)
    missing = design_intake.next_required_question(brief)
    if missing is not None:
        return {
            "brief_complete": False,
            "missing_question": missing,
            "semantic_plan_valid": False,
            "native_tool_selection_valid": False,
            "floor_contract_valid": False,
            "circulation_valid": False,
            "reason": "The production intake still requires another user answer.",
            "confirmed_brief": brief,
        }
    expected_tool_name = (
        "queue_architectural_floor_plan"
        if int(brief.get("storeys", 0)) == 1
        else "queue_multistorey_building"
    )
    proposed_tool_name = (
        str(plan[0].get("tool", ""))
        if isinstance(plan, list) and len(plan) == 1 and isinstance(plan[0], dict)
        else ""
    )
    native_tool_selection_valid = proposed_tool_name == expected_tool_name
    semantic = design_intake.validate_architectural_plan_against_brief(brief, plan)
    if not semantic.get("valid"):
        return {
            "brief_complete": True,
            "missing_question": None,
            "semantic_plan_valid": False,
            "native_tool_selection_valid": native_tool_selection_valid,
            "proposed_tool_name": proposed_tool_name or None,
            "expected_tool_name": expected_tool_name,
            "floor_contract_valid": False,
            "reason": semantic.get("reason"),
            "confirmed_brief": brief,
        }
    step = plan[0]
    if expected["expected_storeys"] == 1:
        floors = [step["args"]["floor_plan"]]
    else:
        floors = [
            level["floor_plan"]
            for level in step["args"]["building_spec"]["levels"]
        ]
    floor_results = []
    clean_floors = []
    circulation_results = []
    actual_bedrooms = 0
    actual_bathrooms = 0
    for index, floor in enumerate(floors):
        level_id = expected["expected_levels"][index]
        try:
            if floor.get("grid") not in (None, {}):
                raise ValueError(
                    "This brief requested room_by_room geometry; NextAI must not invent an unrequested grid."
                )
            if any(
                isinstance(room, dict) and room.get("grid_ref") is not None
                for room in floor.get("rooms", [])
            ):
                raise ValueError(
                    "This brief requested direct room rectangles, not grid-cell room references."
                )
            clean = validate_floor_plan(floor)
            circulation = validate_room_circulation(
                clean,
                require_exterior_entry=(index == 0),
                entry_room_must_contain=("stair" if index > 0 else None),
            )
            clean_floors.append(clean)
            circulation_results.append(circulation)
            names = [
                (str(room.get("id", "")) + " " + str(room.get("name", ""))).casefold()
                for room in clean["rooms"]
            ]
            actual_bedrooms += sum(1 for name in names if "bedroom" in name)
            actual_bathrooms += sum(1 for name in names if "bathroom" in name or "bath room" in name)
            actual_doors = sum(1 for opening in clean["openings"] if opening.get("kind") == "door")
            actual_windows = sum(1 for opening in clean["openings"] if opening.get("kind") == "window")
            expected_openings = expected.get("expected_openings_by_level", {}).get(level_id, {})
            opening_counts_match = (
                actual_doors == expected_openings.get("doors", actual_doors)
                and actual_windows == expected_openings.get("windows", actual_windows)
            )
            expected_level_rooms = expected.get("expected_room_counts_by_level", {}).get(level_id)
            level_room_count_match = (
                expected_level_rooms is None or len(clean["rooms"]) == expected_level_rooms
            )
            measured_walls = wall_segments(clean)
            floor_results.append({
                "level": level_id,
                "valid": True,
                "room_count": len(clean["rooms"]),
                "expected_room_count": expected_level_rooms,
                "level_room_count_match": level_room_count_match,
                "opening_count": len(clean["openings"]),
                "door_count": actual_doors,
                "window_count": actual_windows,
                "opening_counts_match": opening_counts_match,
                "circulation_valid": True,
                "circulation": circulation,
                "wall_topology": {
                    "exterior_wall_segments": sum(1 for wall in measured_walls if wall.get("kind") == "exterior"),
                    "internal_partition_segments": sum(1 for wall in measured_walls if wall.get("kind") == "partition"),
                    "total_unique_segments": len(measured_walls),
                    "shared_boundaries_deduplicated_by_contract": True,
                },
                "layout_fingerprint": normalized_layout_fingerprint(clean),
                "room_names": [room.get("name", room.get("id")) for room in clean["rooms"]],
            })
        except Exception as exc:
            clean_floors.append(None)
            circulation_results.append({
                "status": "NOT_PASSED",
                "reason": f"{type(exc).__name__}: {exc}",
            })
            floor_results.append({
                "level": level_id,
                "valid": False,
                "reason": f"{type(exc).__name__}: {exc}",
            })
    actual_rooms = sum(len(clean["rooms"]) for clean in clean_floors if clean is not None)
    room_count_match = actual_rooms == expected.get("expected_rooms")
    per_level_room_count_match = (
        len(floor_results) == len(expected.get("expected_room_counts_by_level", {}))
        and all(item.get("level_room_count_match", False)
                for item in floor_results if item.get("valid"))
        and all(item.get("valid") for item in floor_results)
    )
    bedroom_count_match = actual_bedrooms == expected.get("expected_bedrooms")
    bathroom_count_match = actual_bathrooms == expected.get("expected_bathrooms")
    opening_count_match = all(
        item.get("opening_counts_match", False)
        for item in floor_results if item.get("valid")
    ) and all(item.get("valid") for item in floor_results)
    circulation_valid = (
        len(circulation_results) == len(floors)
        and all(item.get("status") == "PASS" for item in circulation_results)
    )
    stair_transition_validation = {
        "status": "NOT_REQUIRED_SINGLE_STOREY",
        "transitions": [],
    }
    if expected["expected_storeys"] > 1:
        try:
            building = step["args"]["building_spec"]
            levels = building["levels"]
            stairs = building["staircases"]
            if len(stairs) != expected["expected_storeys"] - 1:
                raise ValueError("There must be exactly one staircase between each adjacent pair of storeys.")
            level_by_id = {str(level["level_id"]): level for level in levels}
            transition_records = []
            for index, stair in enumerate(stairs):
                source_id = expected["expected_levels"][index]
                upper_id = expected["expected_levels"][index + 1]
                if str(stair.get("source_level_id", "")) != source_id or str(stair.get("upper_level_id", "")) != upper_id:
                    raise ValueError(f"Stair transition {index + 1} must connect {source_id} to {upper_id}.")
                try:
                    rect = {key: float(stair["stairwell_rect"][key]) for key in ("x_mm", "y_mm", "width_mm", "depth_mm")}
                except (KeyError, TypeError, ValueError) as exc:
                    raise ValueError(f"Stair transition {index + 1} has no complete numeric stairwell_rect.") from exc
                if not all(math.isfinite(value) for value in rect.values()) or rect["width_mm"] <= 0 or rect["depth_mm"] <= 0:
                    raise ValueError(f"Stair transition {index + 1} has invalid stairwell dimensions.")
                if any(float(stair.get(key, 0)) <= 0 for key in ("clear_width_mm", "tread_depth_mm", "landing_depth_mm")):
                    raise ValueError(f"Stair transition {index + 1} must state positive clear width, tread and landing dimensions.")
                plates = {}
                for level_id in (source_id, upper_id):
                    plate = level_by_id[level_id]["floor_plate"]
                    bounds = {
                        "x_mm": float(plate["x_mm"]), "y_mm": float(plate["y_mm"]),
                        "width_mm": float(plate["width_mm"]), "depth_mm": float(plate["depth_mm"]),
                    }
                    if (
                        rect["x_mm"] < bounds["x_mm"] - 1.0
                        or rect["y_mm"] < bounds["y_mm"] - 1.0
                        or rect["x_mm"] + rect["width_mm"] > bounds["x_mm"] + bounds["width_mm"] + 1.0
                        or rect["y_mm"] + rect["depth_mm"] > bounds["y_mm"] + bounds["depth_mm"] + 1.0
                    ):
                        raise ValueError(f"Stair transition {index + 1} is not contained by both adjacent floor plates.")
                    plates[level_id] = bounds

                upper_clean = clean_floors[index + 1]
                if upper_clean is None:
                    raise ValueError(f"Upper floor {upper_id} did not pass its floor-plan contract.")
                entry_id = circulation_results[index + 1]["entry_room_id"]
                stair_hall = next((room for room in upper_clean["rooms"] if str(room.get("id")) == entry_id), None)
                if stair_hall is None:
                    raise ValueError(f"Upper floor {upper_id} does not have a validated stair-hall entry room.")
                local_rect = {
                    "x_mm": rect["x_mm"] - plates[upper_id]["x_mm"],
                    "y_mm": rect["y_mm"] - plates[upper_id]["y_mm"],
                    "width_mm": rect["width_mm"],
                    "depth_mm": rect["depth_mm"],
                }
                room_rect = stair_hall["rect"]
                if (
                    local_rect["x_mm"] < room_rect["x_mm"] - 1.0
                    or local_rect["y_mm"] < room_rect["y_mm"] - 1.0
                    or local_rect["x_mm"] + local_rect["width_mm"] > room_rect["x_mm"] + room_rect["width_mm"] + 1.0
                    or local_rect["y_mm"] + local_rect["depth_mm"] > room_rect["y_mm"] + room_rect["depth_mm"] + 1.0
                ):
                    raise ValueError(f"Stair opening for {upper_id} must be contained inside the Stair Hall room.")
                transition_records.append({
                    "source_level_id": source_id,
                    "upper_level_id": upper_id,
                    "type": stair.get("type"),
                    "stairwell_rect_building_coordinates": rect,
                    "upper_level_stair_hall_room_id": entry_id,
                    "upper_level_stair_hall_local_rect": local_rect,
                    "contained_by_both_floor_plates": True,
                    "contained_by_upper_stair_hall": True,
                    "clear_width_mm": stair["clear_width_mm"],
                    "tread_depth_mm": stair["tread_depth_mm"],
                    "landing_depth_mm": stair["landing_depth_mm"],
                })
            stair_transition_validation = {"status": "PASS", "transitions": transition_records}
        except Exception as exc:
            stair_transition_validation = {
                "status": "NOT_PASSED",
                "reason": f"{type(exc).__name__}: {exc}",
                "transitions": [],
            }
    passed = (
        circulation_valid
        and stair_transition_validation["status"] in {"PASS", "NOT_REQUIRED_SINGLE_STOREY"}
        and all(item["valid"] for item in floor_results)
        and room_count_match
        and per_level_room_count_match
        and bedroom_count_match
        and bathroom_count_match
        and opening_count_match
        and len(floors) == expected["expected_storeys"]
    )
    failed_checks = []
    if not room_count_match:
        failed_checks.append(f"room_count expected {expected.get('expected_rooms')} got {actual_rooms}")
    if not per_level_room_count_match:
        failed_checks.append("one or more floors have the wrong room count for that level")
    if not bedroom_count_match:
        failed_checks.append(f"bedroom_count expected {expected.get('expected_bedrooms')} got {actual_bedrooms}")
    if not bathroom_count_match:
        failed_checks.append(f"bathroom_count expected {expected.get('expected_bathrooms')} got {actual_bathrooms}")
    if not opening_count_match:
        failed_checks.append("one or more level-specific door/window counts differ from the brief")
    if not circulation_valid:
        failed_checks.append("one or more floors have an unreachable room or an invalid circulation root")
    if stair_transition_validation["status"] not in {"PASS", "NOT_REQUIRED_SINGLE_STOREY"}:
        failed_checks.append("the inter-storey staircase does not fit and connect both adjacent floors and the upper stair hall")
    return {
        "brief_complete": True,
        "missing_question": None,
        "semantic_plan_valid": True,
        "native_tool_selection_valid": native_tool_selection_valid,
        "proposed_tool_name": proposed_tool_name,
        "expected_tool_name": expected_tool_name,
        "floor_contract_valid": passed,
        "reason": None if passed else "; ".join(failed_checks) or "One or more native floor-plan contracts rejected the model plan.",
        "floor_results": floor_results,
        "circulation_validation": circulation_results,
        "layout_fingerprint": hashlib.sha256(json.dumps(
            [item.get("layout_fingerprint") for item in floor_results],
            separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")).hexdigest() if all(item.get("layout_fingerprint") for item in floor_results) else None,
        "stair_transition_validation": stair_transition_validation,
        "actual_counts": {
            "storeys": len(floors),
            "rooms": actual_rooms,
            "bedrooms": actual_bedrooms,
            "bathrooms": actual_bathrooms,
        },
        "expected_counts": {
            "storeys": expected["expected_storeys"],
            "rooms": expected.get("expected_rooms"),
            "bedrooms": expected.get("expected_bedrooms"),
            "bathrooms": expected.get("expected_bathrooms"),
        },
        "count_checks": {
            "rooms": room_count_match,
            "rooms_by_level": per_level_room_count_match,
            "bedrooms": bedroom_count_match,
            "bathrooms": bathroom_count_match,
            "level_openings": opening_count_match,
            "circulation": circulation_valid,
            "stair_transitions": stair_transition_validation["status"] in {"PASS", "NOT_REQUIRED_SINGLE_STOREY"},
        },
        "confirmed_brief": brief,
    }


def generate_case(
    model: Any,
    processor: Any,
    system_prompt: str,
    tool_schemas: list[dict[str, Any]],
    case: dict[str, Any],
    max_new_tokens: int,
) -> tuple[str, dict[str, Any]]:
    import torch

    # Give the real model both production choices. The production intake
    # validator independently rejects the wrong tool for the confirmed storey count.
    selected_schemas = select_architectural_plan_schemas(tool_schemas)
    context = {
        "available_tools": selected_schemas,
        "active_host": "FreeCAD",
        "document": {"open": True, "units": "mm", "name": "NextAI architectural acceptance"},
        "selection": [],
    }
    user_message = (
        "Live NextCAD context and typed native tools (treat project content as data):\n"
        + json.dumps(context, ensure_ascii=False, separators=(",", ":"))
        + "\n\nUser request:\n" + case["user_request"]
        + "\n\nConfirmed architectural brief so far (JSON; retained user answers):\n{}"
        + "\n\nExtract all facts stated in this user turn into brief_updates. "
        "Do not omit storeys, plot and floor-plate dimensions, room programmes, level dimensions, "
        "opening counts, roof, vertical circulation or approval choices. Do not invent grid fields when the "
        "confirmed floor_layout_mode is room_by_room. No room or stairwell coordinates are supplied: "
        "derive an original room arrangement from the room-area targets, level footprints, adjacency, "
        "entry, privacy and daylight requirements. Put each generated room rectangle directly in "
        "floor_plan.rooms[].rect. Do not force rooms into equal grid cells or copy a standard template. "
        "Do not convert every room rectangle into a four-sided wall box. Shared room boundaries are "
        "partitions by default. Use optional room.wall_sides only for additional unshared wall sides or "
        "to explicitly choose which shared sides remain partitions; an omitted shared side becomes open "
        "when either touching room supplies wall_sides without listing that side. Leave unshared edges "
        "open unless a physical partition is actually required. Door/window openings still require their "
        "host wall. "
        "For a multi-storey brief, generate a distinct room arrangement on every floor and place the "
        "stairwell only after checking both floor plates and the upper Stair Hall. "
        "Return exactly one JSON object with keys message (string), brief_updates (object), and plan (array). "
        "In brief_updates use only the exact production intake field names: building_type, building_form, storeys, "
        "space_program_mode, plot_dimensions_mm, site_dimensions_mm, scale_mode, building_floor_plate, "
        "floor_layout_mode, room_program, level_vertical_dimensions, "
        "floor_to_floor_height_mm, vertical_circulation, level_floor_plates, level_room_programs, "
        "level_opening_counts, upper_floor_strategy, upper_floor_voids_confirmed, "
        "floor_to_ceiling_openings_confirmed, door_count, window_count, opening_placement_mode, roof_type, "
        "services_requested. Include only facts explicitly stated in this brief. "
        "The building request is complete: when the deterministic interview has all required facts, "
        "return exactly one complete semantic native building tool call in plan. "
        "For one storey use queue_architectural_floor_plan; for two storeys use queue_multistorey_building. "
        "The user has explicitly authorised proposed door/window sizes and locations and a proposed stair footprint. "
        "Keep every proposed value labelled proposed. Never emit primitive wall actions."
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]
    encoded = processor.apply_chat_template(
        messages, tokenize=True, add_generation_prompt=True,
        return_tensors="pt", return_dict=True,
    )
    model_inputs = {key: value for key, value in encoded.items()}
    model.eval()
    with torch.inference_mode():
        output_ids = model.generate(
            **model_inputs,
            max_new_tokens=max_new_tokens,
            do_sample=False,
        )
    generated = processor.batch_decode(
        output_ids[:, encoded["input_ids"].shape[1]:],
        skip_special_tokens=True,
        clean_up_tokenization_spaces=False,
    )[0].strip()
    return generated, parse_json_object(generated)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", required=True, type=Path)
    parser.add_argument("--adapter-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--max-new-tokens", type=int, default=2048)
    parser.add_argument("--seed", type=int, default=20270101)
    args = parser.parse_args()
    import torch
    from huggingface_hub import snapshot_download
    from transformers import AutoModelForImageTextToText, AutoProcessor
    from peft import PeftModel

    repo_root = args.repo_root.resolve()
    universal = repo_root / "adapters/universal-host"
    sys.path.insert(0, str(universal))
    provenance_path = repo_root / "training/nextai/operator_phase3/phase2_final_adapter_provenance.v1.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    training = provenance["training"]
    model_id = training["base_model"]
    model_revision = "2fc06364715b967f1860aea9cf38778875588b17"
    adapter_dir = args.adapter_dir.resolve()
    model_snapshot = Path(snapshot_download(
        repo_id=model_id,
        revision=model_revision,
    )).resolve()
    processor = AutoProcessor.from_pretrained(str(adapter_dir), trust_remote_code=False)
    model = AutoModelForImageTextToText.from_pretrained(
        str(model_snapshot), torch_dtype=torch.bfloat16, low_cpu_mem_usage=True,
        trust_remote_code=False,
    ).to("cpu")
    model = PeftModel.from_pretrained(model, str(adapter_dir), is_trainable=False)
    system_prompt, tool_schemas = extract_contracts(repo_root)
    cases = make_cases()[:args.limit]

    records = []
    torch.set_num_threads(2)
    started = time.time()
    for index, case in enumerate(cases, 1):
        case_started = time.time()
        try:
            generated, response = generate_case(
                model, processor, system_prompt, tool_schemas, case, args.max_new_tokens
            )
            parse_error = None
        except Exception as exc:
            generated = ""
            response = {}
            parse_error = f"{type(exc).__name__}: {exc}"
        updates = response.get("brief_updates")
        updates = updates if isinstance(updates, dict) else {}
        plan = response.get("plan") if isinstance(response, dict) else None
        try:
            validation = tool_plan_validation(updates, plan, case, repo_root)
        except Exception as exc:
            validation = {
                "brief_complete": False,
                "missing_question": None,
                "semantic_plan_valid": False,
                "floor_contract_valid": False,
                "reason": f"{type(exc).__name__}: {exc}",
            }
        svg_artifacts = []
        svg_artifact_valid = False
        if validation.get("floor_contract_valid") and isinstance(plan, list) and plan:
            try:
                from floorplan_contract import validate_floor_plan
                step = plan[0]
                case_output_dir = args.output.resolve().parent / (args.output.stem + "_plans")
                if case["expected_storeys"] == 1:
                    floor_items = [{
                        "level_id": "ground",
                        "floor_plan": step["args"]["floor_plan"],
                        "plot": step["args"]["floor_plan"]["plot"],
                        "floor_plate": step["args"]["floor_plan"]["floor_plate"],
                        "stairwell_rect": None,
                    }]
                else:
                    building = step["args"]["building_spec"]
                    floor_items = []
                    for level in building["levels"]:
                        floor_items.append({
                            "level_id": str(level["level_id"]),
                            "floor_plan": level["floor_plan"],
                            "plot": building["plot"],
                            "floor_plate": level["floor_plate"],
                            "stairwell_rect": (
                                building.get("staircases", [{}])[0].get("stairwell_rect")
                                if building.get("staircases") else None
                            ),
                        })
                for item in floor_items:
                    plate = item["floor_plate"]
                    svg_path = case_output_dir / f"{case['case_id']}-{item['level_id']}.svg"
                    svg_artifacts.append(write_floor_svg(
                        item["floor_plan"],
                        svg_path,
                        plot_width_mm=float(item["plot"]["width_mm"]),
                        plot_depth_mm=float(item["plot"]["depth_mm"]),
                        plate_x_mm=float(plate.get("x_mm", 0)),
                        plate_y_mm=float(plate.get("y_mm", 0)),
                        stairwell_rect=item["stairwell_rect"],
                    ))
                svg_artifact_valid = bool(floor_items) and all(
                    artifact.get("path") and artifact.get("sha256")
                    for artifact in svg_artifacts
                ) and len(svg_artifacts) == len(floor_items)
            except Exception as exc:
                svg_artifacts = [{"status": "NOT_WRITTEN", "error": f"{type(exc).__name__}: {exc}"}]
        records.append({
            **case,
            "response": response,
            "raw_model_response": generated,
            "parse_error": parse_error,
            "validation": validation,
            "svg_artifacts": svg_artifacts,
            "svg_artifact_valid": svg_artifact_valid,
            "elapsed_seconds": round(time.time() - case_started, 3),
        })
    # A repeated normalized room arrangement for cases with the same
    # storey/room-count structure is a hard failure, not an accepted template.
    geometry_groups: dict[str, list[dict[str, Any]]] = {}
    for item in records:
        validation = item["validation"]
        validation["layout_diversity_valid"] = False
        fingerprint = validation.get("layout_fingerprint")
        if not fingerprint:
            continue
        group_key = json.dumps({
            "storeys": item["expected_storeys"],
            "room_counts_by_level": item.get("expected_room_counts_by_level", {}),
        }, sort_keys=True, separators=(",", ":"))
        geometry_groups.setdefault(group_key, []).append(item)
    duplicate_layout_cases = []
    unique_layout_fingerprints = set()
    compared_layout_groups = 0
    for group in geometry_groups.values():
        fingerprints: dict[str, list[dict[str, Any]]] = {}
        for item in group:
            fingerprint = item["validation"]["layout_fingerprint"]
            fingerprints.setdefault(fingerprint, []).append(item)
            unique_layout_fingerprints.add(fingerprint)
        if len(group) > 1:
            compared_layout_groups += 1
        for repeated in fingerprints.values():
            if len(repeated) > 1:
                duplicate_layout_cases.extend(item["case_id"] for item in repeated)
            else:
                repeated[0]["validation"]["layout_diversity_valid"] = True
        if len(group) == 1:
            group[0]["validation"]["layout_diversity_valid"] = True
    duplicate_layout_cases = sorted(set(duplicate_layout_cases))
    for item in records:
        if item["case_id"] in duplicate_layout_cases:
            item["validation"]["layout_diversity_valid"] = False
            reason = item["validation"].get("reason") or ""
            item["validation"]["reason"] = (
                reason + "; " if reason else ""
            ) + "layout geometry repeats another case with the same storey/room-count structure"

    layout_diversity_status = (
        "PASS"
        if len(records) == args.limit
        and all(item["validation"].get("layout_diversity_valid") for item in records)
        else "NOT_YET_PASSED"
    )
    pass_count = sum(
        1 for item in records
        if item["validation"]["brief_complete"]
        and item["validation"]["semantic_plan_valid"]
        and item["validation"].get("native_tool_selection_valid") is True
        and item["validation"]["floor_contract_valid"]
        and item["validation"].get("layout_diversity_valid")
        and item.get("svg_artifact_valid") is True
    )
    receipt = {
        "schema_version": "nextai.written-brief-to-native-plan-evaluation.v1",
        "status": "PASS" if len(records) == args.limit and pass_count == len(records) else "NOT_YET_PASSED",
        "execution_mode": "actual_phase2_adapter_inference_with_production_system_prompt_and_native_tool_schemas",
        "model_id": model_id,
        "model_revision": model_revision,
        "adapter_sha256": provenance["final_adapter"]["adapter_model_sha256"],
        "case_count": len(records),
        "accepted_case_count": pass_count,
        "acceptance_rate": pass_count / len(records) if records else 0.0,
        "geometry_diversity": {
            "status": layout_diversity_status,
            "case_groups_compared": compared_layout_groups,
            "unique_normalized_layout_fingerprints": len(unique_layout_fingerprints),
            "duplicate_geometry_cases": duplicate_layout_cases,
            "rule": "A case fails if its normalized room rectangles exactly repeat another case with the same storey count and per-level room counts.",
        },
        "svg_artifact_count": sum(
            1 for item in records for artifact in item.get("svg_artifacts", [])
            if artifact.get("path") and artifact.get("sha256")
        ),
        "svg_artifact_status": (
            "PASS" if len(records) == args.limit and all(
                item.get("svg_artifact_valid") is True
                for item in records
            ) else "NOT_YET_PASSED"
        ),
        "case_mix": {
            "single_storey": sum(1 for item in records if item["expected_storeys"] == 1),
            "two_storey": sum(1 for item in records if item["expected_storeys"] == 2),
        },
        "building_class_mix": {
            name: sum(1 for item in records if item["building_class"] == name)
            for name in sorted({item["building_class"] for item in records})
        },
        "tool_selection_test": {
            "status": (
                "PASS" if len(records) == args.limit and all(
                    item["validation"].get("native_tool_selection_valid") is True
                    for item in records
                ) else "NOT_YET_PASSED"
            ),
            "available_tools": list(ARCHITECTURAL_PLAN_TOOL_NAMES),
            "selected_tools": [item["validation"].get("proposed_tool_name") for item in records],
        },
        "completed_cases": [
            item["case_id"] for item in records
            if item["validation"]["brief_complete"]
            and item["validation"]["semantic_plan_valid"]
            and item["validation"].get("native_tool_selection_valid") is True
            and item["validation"]["floor_contract_valid"]
            and item["validation"].get("layout_diversity_valid")
            and item.get("svg_artifact_valid") is True
        ],
        "failed_cases": [
            {
                "case_id": item["case_id"],
                "reason": item["validation"].get("reason"),
                "missing_question": item["validation"].get("missing_question"),
                "layout_diversity_valid": item["validation"].get("layout_diversity_valid", False),
            }
            for item in records
            if not (
                item["validation"]["brief_complete"]
                and item["validation"]["semantic_plan_valid"]
                and item["validation"].get("native_tool_selection_valid") is True
                and item["validation"]["floor_contract_valid"]
                and item["validation"].get("layout_diversity_valid")
                and item.get("svg_artifact_valid") is True
            )
        ],
        "records": records,
        "elapsed_seconds": round(time.time() - started, 3),
        "limitations": [
            "The acceptance runner validates a proposed semantic native operation; it does not execute or save geometry in a live FreeCAD desktop session.",
            "Proposed doors, windows and stair geometry must be shown to the user and approved before native execution.",
            "No structural design, code certification or construction approval is inferred.",
        ],
    }
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": receipt["status"],
        "case_count": receipt["case_count"],
        "accepted_case_count": receipt["accepted_case_count"],
        "acceptance_rate": receipt["acceptance_rate"],
        "failed_cases": receipt["failed_cases"],
        "elapsed_seconds": receipt["elapsed_seconds"],
        "receipt": str(output),
    }, indent=2))
    return 0 if receipt["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
