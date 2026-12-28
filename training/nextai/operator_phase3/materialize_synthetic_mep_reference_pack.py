#!/usr/bin/env python3
"""Create a deterministic, explicitly synthetic MEP schematic reference pack."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

import cairosvg

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from mep_auto_layout import generate_mep_auto_layout
from mep_drawing_generator import render_mep_svg


COUNTS = {"train": 281, "validation": 28, "test": 28}
SERVICES = ["electrical", "mechanical", "plumbing"]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def partition(total: int, count: int, rng: random.Random, minimum: int = 2500) -> list[int]:
    if total < count * minimum:
        raise ValueError("Envelope is too small for the requested room grid.")
    remaining = total - count * minimum
    weights = [rng.random() + 0.5 for _ in range(count)]
    weight_sum = sum(weights)
    sizes = [minimum + int(remaining * weight / weight_sum) for weight in weights]
    sizes[-1] += total - sum(sizes)
    return sizes


def room_types_for_cells(cell_count: int) -> list[tuple[str, str]]:
    required = [
        ("living", "Living Room"),
        ("kitchen", "Kitchen"),
        ("bedroom", "Bedroom 1"),
        ("bathroom", "Bathroom"),
        ("utility", "Utility Room"),
        ("plant", "Plant Room"),
    ]
    extras = [
        ("dining", "Dining Room"),
        ("bedroom", "Bedroom 2"),
        ("corridor", "Corridor"),
        ("bedroom", "Bedroom 3"),
        ("storage", "Storage Room"),
        ("office", "Home Office"),
    ]
    return required + extras[: max(0, cell_count - len(required))]


def build_architectural_plan(seed: int, split: str, sample_index: int) -> tuple[dict, dict[str, str]]:
    rng = random.Random(seed)
    columns, rows = rng.choice([(3, 2), (4, 2), (3, 3), (4, 3)])
    width_mm = rng.choice([12000, 13000, 14000, 15000])
    depth_mm = rng.choice([9000, 10000, 11000])
    col_widths = partition(width_mm, columns, rng)
    row_depths = partition(depth_mm, rows, rng)
    types = room_types_for_cells(columns * rows)
    rng.shuffle(types)

    rooms = []
    x_offsets = [0]
    y_offsets = [0]
    for value in col_widths:
        x_offsets.append(x_offsets[-1] + value)
    for value in row_depths:
        y_offsets.append(y_offsets[-1] + value)

    counts_by_type: dict[str, int] = {}
    type_to_ids: dict[str, list[str]] = {}
    cell_index = 0
    for row_index in range(rows):
        for col_index in range(columns):
            space_type, name = types[cell_index]
            cell_index += 1
            counts_by_type[space_type] = counts_by_type.get(space_type, 0) + 1
            ordinal = counts_by_type[space_type]
            room_id = f"{space_type}_{ordinal}"
            if space_type == "bedroom" and ordinal > 1:
                name = f"Bedroom {ordinal}"
            type_to_ids.setdefault(space_type, []).append(room_id)
            rooms.append({
                "id": room_id,
                "name": name,
                "space_type": space_type,
                "is_entry": space_type == "corridor" and ordinal == 1,
                "rect": {
                    "x_mm": x_offsets[col_index],
                    "y_mm": y_offsets[row_index],
                    "width_mm": col_widths[col_index],
                    "depth_mm": row_depths[row_index],
                },
            })

    required_types = {"living", "kitchen", "bedroom", "bathroom", "utility", "plant"}
    if not required_types.issubset(type_to_ids):
        raise RuntimeError("Generated room grid is missing a required MEP service room.")

    plan = {
        "schema_version": "1.0.0",
        "units": "mm",
        "building_name": f"NextAI Synthetic MEP {split.title()} {sample_index + 1:03d}",
        "building_type": "residential",
        "storey_name": "Ground Floor",
        "envelope": {"width_mm": width_mm, "depth_mm": depth_mm},
        "wall_height_mm": 3000,
        "wall_thickness_mm": 150,
        "synthetic_reference": True,
        "training_only": True,
        "rooms": rooms,
    }
    selected_rooms = {
        "distribution_board_room_id": type_to_ids["utility"][0],
        "mechanical_plant_room_id": type_to_ids["plant"][0],
        "plumbing_stack_room_id": type_to_ids["bathroom"][0],
        "water_source_room_id": type_to_ids["kitchen"][0],
    }
    return plan, selected_rooms


def build_brief(seed: int, selected_rooms: dict[str, str]) -> dict:
    rng = random.Random(seed ^ 0x5A17)
    return {
        "jurisdiction": "SYNTHETIC_TRAINING_ONLY",
        "standards": {
            "electrical": "Synthetic schematic training only; no BS 7671 or local electrical compliance, demand, cable or protection calculations claimed.",
            "mechanical": "Synthetic schematic training only; no CIBSE/ASHRAE compliance, thermal load, ventilation-rate or duct-sizing calculations claimed.",
            "plumbing": "Synthetic schematic training only; no BS EN 12056 or local plumbing compliance, pipe sizing or drainage-gradient calculations claimed.",
        },
        "electrical": {
            "distribution_board_room_id": selected_rooms["distribution_board_room_id"],
        },
        "mechanical": {
            "mechanical_plant_room_id": selected_rooms["mechanical_plant_room_id"],
        },
        "plumbing": {
            "plumbing_stack_room_id": selected_rooms["plumbing_stack_room_id"],
            "water_source_room_id": selected_rooms["water_source_room_id"],
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    output = args.output_dir
    if output.exists():
        import shutil
        shutil.rmtree(output)
    output.mkdir(parents=True, exist_ok=True)

    manifest_samples = []
    total_devices = 0
    total_routes = 0
    for split, count in COUNTS.items():
        split_dir = output / split
        split_dir.mkdir(parents=True, exist_ok=True)
        seed_base = {"train": 0, "validation": 1_000_000, "test": 2_000_000}[split]
        for index in range(count):
            seed = seed_base + index
            plan, selected_rooms = build_architectural_plan(seed, split, index)
            brief = build_brief(seed, selected_rooms)
            drawing = generate_mep_auto_layout(
                plan,
                architectural_plan_approved=False,
                requested_services=SERVICES,
                brief=brief,
                synthetic_reference_mode=True,
            )
            if drawing.get("synthetic_reference_mode") is not True:
                raise RuntimeError("Synthetic MEP drawing did not retain its synthetic-only marker.")
            if drawing.get("approval_required") is not True:
                raise RuntimeError("Synthetic MEP drawing lost the native-write approval gate.")
            if drawing.get("engineering_validation", {}).get("status") != "not_performed":
                raise RuntimeError("Synthetic MEP drawing incorrectly claims engineering validation.")
            if drawing.get("layout_generation", {}).get("architectural_plan_approval") != "synthetic_input_not_human_approved":
                raise RuntimeError("Synthetic MEP drawing incorrectly claims human architectural approval.")
            if set(drawing.get("services", [])) != set(SERVICES):
                raise RuntimeError("Synthetic MEP drawing is missing one or more coordinated disciplines.")

            svg = render_mep_svg(plan, drawing)
            sample_id = f"mep-{split}-{index + 1:04d}-seed-{seed}"
            sample_dir = split_dir / sample_id
            sample_dir.mkdir(parents=True, exist_ok=True)
            plan_path = sample_dir / "architectural_plan.json"
            drawing_path = sample_dir / "mep_drawing.json"
            svg_path = sample_dir / "preview.svg"
            png_path = sample_dir / "preview.png"
            plan_path.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
            drawing_path.write_text(json.dumps(drawing, indent=2) + "\n", encoding="utf-8")
            svg_path.write_text(svg, encoding="utf-8")
            cairosvg.svg2png(bytestring=svg.encode("utf-8"), write_to=str(png_path), output_width=1200)

            devices = len(drawing["elements"])
            routes = len(drawing["routes"])
            total_devices += devices
            total_routes += routes
            sample_meta = {
                "sample_id": sample_id,
                "source": "NextAI deterministic synthetic rectangular room-grid generator",
                "seed": seed,
                "split": split,
                "synthetic_reference": True,
                "architectural_plan_human_approved": False,
                "synthetic_reference_mode": True,
                "services": drawing["services"],
                "room_count": len(plan["rooms"]),
                "device_count": devices,
                "route_count": routes,
                "approval_required": True,
                "engineering_validation": "not_performed",
                "native_host_action_trace": False,
                "positive_training_eligible": False,
                "limitations": [
                    "Synthetic schematic geometry for host-tool training only; not a construction design.",
                    "Room layouts and service positions are generated by deterministic generic rules.",
                    "No jurisdictional compliance, electrical load/cable/protection, HVAC load/duct, pipe sizing, drainage-gradient or clash calculations are performed.",
                    "A human must approve the architectural plan and MEP brief before any native host write."
                ],
                "files": {
                    "architectural_plan": {
                        "path": str(plan_path.relative_to(output)),
                        "sha256": sha256_file(plan_path),
                    },
                    "mep_drawing": {
                        "path": str(drawing_path.relative_to(output)),
                        "sha256": sha256_file(drawing_path),
                    },
                    "preview_svg": {
                        "path": str(svg_path.relative_to(output)),
                        "sha256": sha256_file(svg_path),
                    },
                    "preview_png": {
                        "path": str(png_path.relative_to(output)),
                        "sha256": sha256_file(png_path),
                    },
                },
            }
            meta_path = sample_dir / "sample.json"
            meta_path.write_text(json.dumps(sample_meta, indent=2) + "\n", encoding="utf-8")
            manifest_samples.append({
                "sample_id": sample_id,
                "split": split,
                "seed": seed,
                "room_count": len(plan["rooms"]),
                "device_count": devices,
                "route_count": routes,
                "native_host_action_trace": False,
                "sample_metadata_path": str(meta_path.relative_to(output)),
                "sample_metadata_sha256": sha256_file(meta_path),
            })

    manifest = {
        "schema_version": "nextai.phase3.synthetic-mep-reference.v1",
        "source": "NextAI deterministic synthetic MEP generator",
        "counts": COUNTS,
        "total_samples": len(manifest_samples),
        "total_devices": total_devices,
        "total_routes": total_routes,
        "services": SERVICES,
        "reference_only": True,
        "synthetic_reference": True,
        "native_session_count": 0,
        "positive_training_eligible": False,
        "human_architectural_approval": False,
        "approval_required_before_native_host_write": True,
        "engineering_validation": "not_performed",
        "limitations": [
            "All examples are synthetic, schematic and not for construction.",
            "No engineering calculations or jurisdictional compliance checks are performed.",
            "The synthetic mode does not claim a human approved the architectural plan.",
            "Native host create/edit/undo/save/close/reopen evidence must be captured separately."
        ],
        "samples": manifest_samples,
    }
    (output / "dataset_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (output / "README.md").write_text(
        "# NextAI synthetic MEP reference pack\n\n"
        "This candidate pack contains 281 training, 28 validation and 28 test coordinated MEP schematics. "
        "It is generated from synthetic rectangular room grids using the repository's guarded synthetic-reference mode.\n\n"
        "**Not for construction.** The plans are not human-approved, engineering validation is not performed, "
        "and no electrical, HVAC, plumbing, drainage, code-compliance or clash calculations are claimed. "
        "Every drawing retains approval_required=true. These references do not count as native host action sessions.\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "counts": COUNTS,
        "total_samples": len(manifest_samples),
        "total_devices": total_devices,
        "total_routes": total_routes,
        "native_session_count": 0,
        "positive_training_eligible": False,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
