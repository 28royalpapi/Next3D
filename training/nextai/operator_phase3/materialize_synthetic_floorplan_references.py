#!/usr/bin/env python3
"""Build a small, attributed synthetic architecture reference pack from the public HF rows API."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


DATASET = "benikm91/synthetic-floorplans-with-furnitures-for-transcription"
LICENSE = "CC-BY-4.0"
SOURCE_URL = f"https://huggingface.co/datasets/{DATASET}"
ROWS_URL = "https://datasets-server.huggingface.co/rows"
IMAGE_SIZE = 512
SCALE = 2.0


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_rows(split: str, offset: int, length: int, retries: int = 4) -> list[dict]:
    query = urllib.parse.urlencode({
        "dataset": DATASET,
        "config": "default",
        "split": split,
        "offset": offset,
        "length": length,
    })
    url = f"{ROWS_URL}?{query}"
    request = urllib.request.Request(url, headers={
        "User-Agent": "NextAI-Phase3-Reference-Pack/1.0",
        "Accept": "application/json",
    })
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                payload = json.loads(response.read().decode("utf-8"))
            rows = payload.get("rows", [])
            if len(rows) != length:
                raise RuntimeError(f"HF rows API returned {len(rows)} rows; expected {length} for {split}@{offset}.")
            return rows
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(3 * (2 ** attempt))
                continue
            raise
    raise RuntimeError(f"Could not retrieve {split}@{offset} after {retries} attempts.")


def point_xy(point: list[float]) -> tuple[int, int]:
    return int(round(float(point[0]) * SCALE)), int(round(float(point[1]) * SCALE))


def draw_segment(draw: ImageDraw.ImageDraw, points: list[list[float]], fill: int, width: int) -> None:
    if len(points) >= 2:
        draw.line([point_xy(points[0]), point_xy(points[1])], fill=fill, width=width)


def render_plan(row: dict) -> Image.Image:
    """Independently render geometry from the CC-BY structured record; not the dataset's original image."""
    image = Image.new("L", (IMAGE_SIZE, IMAGE_SIZE), 255)
    draw = ImageDraw.Draw(image)
    nodes = row.get("nodes", [])
    relationships = row.get("relationships", [])
    font = ImageFont.load_default()

    # Walls first.
    for node in nodes:
        kind = str(node.get("class", "")).lower()
        if "wall" in kind:
            draw_segment(draw, node.get("points", []), fill=0, width=6)

    # Openings are represented by two points along the host wall.
    for node in nodes:
        kind = str(node.get("class", "")).lower()
        if kind not in {"door", "outside door", "window"}:
            continue
        points = node.get("points", [])
        if len(points) < 2:
            continue
        p1 = point_xy(points[0])
        p2 = point_xy(points[1])
        draw.line([p1, p2], fill=255, width=10)
        dx = p2[0] - p1[0]
        dy = p2[1] - p1[1]
        length = max((dx * dx + dy * dy) ** 0.5, 1.0)
        nx = -dy / length
        ny = dx / length
        half_wall = 4
        for x, y in (p1, p2):
            a = (int(round(x - nx * half_wall)), int(round(y - ny * half_wall)))
            b = (int(round(x + nx * half_wall)), int(round(y + ny * half_wall)))
            draw.line([a, b], fill=0, width=2)
        if kind == "window":
            draw.line([p1, p2], fill=0, width=2)

    # Room labels: derive a safe label position from the bounding box of its border segments.
    border_points: dict[int, list[tuple[float, float]]] = {}
    for relation in relationships:
        if relation.get("type") != "borders":
            continue
        pair = relation.get("nodes", [])
        if len(pair) != 2:
            continue
        first, second = int(pair[0]), int(pair[1])
        if first < 0 or first >= len(nodes) or second < 0 or second >= len(nodes):
            continue
        boundary_kinds = {"inside wall", "outside wall", "door", "outside door", "window"}
        first_kind = str(nodes[first].get("class", "")).lower()
        second_kind = str(nodes[second].get("class", "")).lower()
        if first_kind in boundary_kinds and second_kind not in boundary_kinds:
            boundary_index, room_index = first, second
        elif second_kind in boundary_kinds and first_kind not in boundary_kinds:
            boundary_index, room_index = second, first
        else:
            continue
        boundary = nodes[boundary_index]
        if "points" not in boundary or not isinstance(boundary.get("points"), list):
            continue
        border_points.setdefault(room_index, []).extend(
            (float(p[0]), float(p[1])) for p in boundary["points"] if len(p) >= 2
        )

    for index, node in enumerate(nodes):
        room_name = str(node.get("class", "")).lower()
        if room_name in {"wall", "inside wall", "outside wall", "door", "outside door", "window"}:
            continue
        if not room_name:
            continue
        points = border_points.get(index, [])
        if points:
            x = int(round((min(p[0] for p in points) + max(p[0] for p in points)) * SCALE / 2))
            y = int(round((min(p[1] for p in points) + max(p[1] for p in points)) * SCALE / 2))
            draw.text((x, y), room_name.replace("_", " "), fill=80, font=font, anchor="mm")

    # Furniture is deliberately simplified to labelled bounding boxes; no unrecorded swing arcs are invented.
    furnishing = row.get("furnishing", {})
    for item in furnishing.get("items", []):
        box = item.get("box")
        if not isinstance(box, list) or len(box) != 4:
            continue
        x1, y1, x2, y2 = [int(round(float(v) * SCALE)) for v in box]
        draw.rectangle((x1, y1, x2, y2), outline=90, width=1)
        kind = str(item.get("kind", ""))[:3]
        if x2 - x1 >= 16 and y2 - y1 >= 10 and kind:
            draw.text(((x1 + x2) // 2, (y1 + y2) // 2), kind, fill=90, font=font, anchor="mm")

    return image


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--train-count", type=int, default=469)
    parser.add_argument("--validation-count", type=int, default=47)
    parser.add_argument("--test-count", type=int, default=47)
    args = parser.parse_args()

    output = args.output_dir
    if output.exists():
        import shutil
        shutil.rmtree(output)
    output.mkdir(parents=True, exist_ok=True)

    train_offsets = [0, 102000, 204000, 306000, 408000]
    train_rows: list[dict] = []
    for offset in train_offsets:
        train_rows.extend(fetch_rows("train", offset, 100))
        time.sleep(1.0)
    train_rows = train_rows[:args.train_count]
    validation_rows = fetch_rows("validation", 0, args.validation_count)
    test_rows = fetch_rows("test", 0, args.test_count)

    splits = {
        "train": train_rows,
        "validation": validation_rows,
        "test": test_rows,
    }
    seen_seeds: set[str] = set()
    manifest_rows = []
    for split, rows in splits.items():
        split_dir = output / split
        split_dir.mkdir(parents=True, exist_ok=True)
        for position, wrapped in enumerate(rows):
            row = wrapped.get("row", wrapped)
            seed = str(row.get("seed", "unknown"))
            if seed in seen_seeds:
                raise RuntimeError(f"Duplicate synthetic floorplan seed across splits: {seed}")
            seen_seeds.add(seed)
            row_index = int(wrapped.get("row_idx", position))
            sample_id = f"{split}-{row_index:06d}-seed-{seed}"
            image_path = split_dir / f"{sample_id}.png"
            record_path = split_dir / f"{sample_id}.json"
            image = render_plan(row)
            image.save(image_path, format="PNG", optimize=True)
            record = {
                "sample_id": sample_id,
                "source_dataset": DATASET,
                "source_split": split,
                "source_row_index": row_index,
                "seed": seed,
                "source_license": LICENSE,
                "source_url": SOURCE_URL,
                "synthetic": True,
                "scale_status": "PIXEL_RELATIVE_ONLY_NO_REAL_WORLD_DIMENSIONS",
                "native_host_action_trace": False,
                "positive_training_eligible": False,
                "rendering": {
                    "renderer": "NextAI independent Pillow renderer",
                    "source_image_size": "256x256",
                    "rendered_image_size": "512x512",
                    "scale_factor": SCALE,
                    "wall_width_px": 6,
                    "door_swing_arcs": "not_drawn_source_does_not_provide_hinge_or_swing_direction",
                    "furniture": "simplified labelled bounding boxes",
                    "changes": "independently rendered from structured CC-BY records; not the original dataset image",
                },
                "record": row,
            }
            record_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
            manifest_rows.append({
                "sample_id": sample_id,
                "split": split,
                "seed": seed,
                "image_path": str(image_path.relative_to(output)),
                "record_path": str(record_path.relative_to(output)),
                "image_sha256": sha256_file(image_path),
                "record_sha256": sha256_file(record_path),
                "native_host_action_trace": False,
            })

    manifest = {
        "schema_version": "nextai.phase3.synthetic-architecture-reference.v1",
        "source_dataset": DATASET,
        "source_url": SOURCE_URL,
        "source_license": LICENSE,
        "attribution": "benikm91, synthetic-floorplans-with-furnitures-for-transcription, CC BY 4.0. https://huggingface.co/datasets/benikm91/synthetic-floorplans-with-furnitures-for-transcription",
        "changes": "563 selected structured records were independently rendered as 512x512 PNG images with simplified room labels and furniture bounding boxes.",
        "counts": {split: len(rows) for split, rows in splits.items()},
        "total_samples": len(manifest_rows),
        "unique_seed_count": len(seen_seeds),
        "reference_only": True,
        "native_session_count": 0,
        "positive_training_eligible": False,
        "limitations": [
            "All plans are synthetic and Manhattan-style.",
            "Source coordinates are pixel-relative and do not supply per-plan real-world dimensions.",
            "No door swing arcs are inferred because hinge/swing direction is not provided.",
            "These references do not count as real native AutoCAD/Revit/FreeCAD/BIMCraft sessions.",
            "User approval and pairing with genuine host execution receipts are required before training admission."
        ],
        "samples": manifest_rows,
    }
    (output / "dataset_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (output / "ATTRIBUTION.md").write_text(
        "# Attribution and license\n\n"
        "Source: [benikm91/synthetic-floorplans-with-furnitures-for-transcription]("
        + SOURCE_URL + ").\n\n"
        "License: CC BY 4.0. Attribution: benikm91. Changes: selected structured records were independently rendered "
        "to 512x512 PNGs, with simplified room labels and furniture bounding boxes. The original generator code was not copied.\n\n"
        "These are synthetic visual references only. They are not dimensioned construction drawings and are not native host action traces.\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "counts": manifest["counts"],
        "total_samples": manifest["total_samples"],
        "unique_seed_count": manifest["unique_seed_count"],
        "native_session_count": 0,
        "positive_training_eligible": False,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
