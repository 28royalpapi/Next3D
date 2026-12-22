#!/usr/bin/env python3
"""Extract individual apartment-unit plans from the pinned MSD geometry table.

Each exported unit sheet is rendered from the source room, wall, door and window
polygons. No room geometry is invented or dimension units silently converted.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

DATASET_ID = "philippds/modified-swiss-dwellings-enriched"
DATASET_REVISION = "fcf10091b7f8133a984cd5eb7778d48579f87673"
LICENSE = "CC-BY-4.0"
DATASET_URL = f"https://huggingface.co/datasets/{DATASET_ID}"
CITATION = [
    "van Engelenburg et al., Modified Swiss Dwellings, ECCV 2024, https://arxiv.org/abs/2407.10121",
    "Standfest et al., Swiss Dwellings v3.0.0, https://doi.org/10.5281/zenodo.7788422",
]
SPLITS = ("train", "validation", "test")
MIN_TRAIN_UNITS = 200
MIN_DISTINCT_TYPOLOGIES = 30
REQUIRED_BEDROOM_COUNTS = {1, 2, 3}


class ApartmentUnitPackError(RuntimeError):
    pass


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _int(value: Any) -> int | None:
    try:
        if value is None:
            return None
        number = int(value)
        return number
    except (TypeError, ValueError, OverflowError):
        return None


def _plan_key(row: dict[str, Any]) -> tuple[int, int, int] | None:
    values = (_int(row.get("site_id")), _int(row.get("building_id")), _int(row.get("plan_id")))
    if any(value is None for value in values):
        return None
    return values  # type: ignore[return-value]


def _unit_key(row: dict[str, Any]) -> tuple[str, int, int, int, int, str] | None:
    plan = _plan_key(row)
    floor_id = _int(row.get("floor_id"))
    apartment_id = row.get("apartment_id")
    if plan is None or floor_id is None or apartment_id in (None, ""):
        return None
    return ("|".join(map(str, plan)), plan[0], plan[1], plan[2], floor_id, str(apartment_id))


def _unit_identity(item: dict[str, Any]) -> str:
    """Return the source-unique apartment instance key, not the reused raw apartment_id."""
    unit_key = item.get("unit_key")
    if not isinstance(unit_key, tuple) or len(unit_key) != 6:
        raise ApartmentUnitPackError("Apartment unit identity must include plan, site, building, floor and source apartment ID.")
    return "|".join(str(value) for value in unit_key)


def _unit_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    room_counts = Counter(
        str(row.get("roomtype") or "Unknown")
        for row in rows
        if str(row.get("entity_type") or "").lower() == "area"
    )
    bedroom_count = int(room_counts.get("Bedroom", 0))
    bathroom_count = int(room_counts.get("Bathroom", 0))
    kitchen_count = int(room_counts.get("Kitchen", 0))
    living_count = int(room_counts.get("Livingroom", 0))
    dining_count = int(room_counts.get("Dining", 0))
    balcony_count = int(room_counts.get("Balcony", 0))
    door_count = sum(
        1 for row in rows
        if str(row.get("entity_type") or "").lower() == "opening"
        and "door" in str(row.get("entity_subtype") or "").lower()
    )
    window_count = sum(
        1 for row in rows
        if str(row.get("entity_type") or "").lower() == "opening"
        and "window" in str(row.get("entity_subtype") or "").lower()
    )
    wall_count = sum(
        1 for row in rows
        if str(row.get("entity_type") or "").lower() == "separator"
    )
    elevation_values = [float(row["elevation"]) for row in rows if isinstance(row.get("elevation"), (int, float))]
    signature = (
        f"{bedroom_count}BR-{bathroom_count}BA-{kitchen_count}K-"
        f"{living_count}L-{dining_count}D-{balcony_count}B"
    )
    return {
        "bedrooms": bedroom_count,
        "bathrooms": bathroom_count,
        "kitchens": kitchen_count,
        "living_rooms": living_count,
        "dining_rooms": dining_count,
        "balconies": balcony_count,
        "room_type_counts": dict(sorted(room_counts.items())),
        "door_count": door_count,
        "window_count": window_count,
        "wall_segment_count": wall_count,
        "elevation_values_source_units": sorted(set(round(v, 4) for v in elevation_values)),
        "typology_signature": signature,
        "source_coordinate_units": "not established by the source card; no conversion applied",
    }


def _geometry_records(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from shapely import wkt

    output = []
    for row in rows:
        raw = row.get("geom")
        if not isinstance(raw, str) or not raw.strip():
            continue
        try:
            geometry = wkt.loads(raw)
        except Exception as exc:
            raise ApartmentUnitPackError(
                f"Could not parse source geometry for apartment {row.get('apartment_id')}: {exc}"
            ) from exc
        if geometry.is_empty or not geometry.is_valid:
            raise ApartmentUnitPackError(
                f"Invalid/empty source geometry in apartment {row.get('apartment_id')}."
            )
        output.append({
            "entity_type": str(row.get("entity_type") or "unknown"),
            "entity_subtype": str(row.get("entity_subtype") or "unknown"),
            "roomtype": str(row.get("roomtype") or "unknown"),
            "unit_usage": str(row.get("unit_usage") or "unknown"),
            "elevation": row.get("elevation"),
            "height": row.get("height"),
            "area_id": _int(row.get("area_id")),
            "unit_id": _int(row.get("unit_id")),
            "geometry_wkt": raw,
            "_geometry": geometry,
        })
    if not output:
        raise ApartmentUnitPackError("Selected apartment contains no parseable source geometries.")
    if not any(item["entity_type"].lower() == "area" for item in output):
        raise ApartmentUnitPackError("Selected apartment has no room/area polygons.")
    return output


def _flatten_polygon(geometry):
    kind = geometry.geom_type
    if kind == "Polygon":
        yield geometry
    elif kind == "MultiPolygon":
        yield from geometry.geoms
    elif kind == "GeometryCollection":
        for member in geometry.geoms:
            yield from _flatten_polygon(member)


def _flatten_line(geometry):
    kind = geometry.geom_type
    if kind == "LineString":
        yield geometry
    elif kind == "MultiLineString":
        yield from geometry.geoms
    elif kind == "GeometryCollection":
        for member in geometry.geoms:
            yield from _flatten_line(member)


def _render_unit(rows: list[dict[str, Any]], summary: dict[str, Any], png_path: Path, svg_path: Path) -> tuple[str, int, int]:
    from PIL import Image, ImageDraw, ImageFont

    geometries = _geometry_records(rows)
    min_x = min(item["_geometry"].bounds[0] for item in geometries)
    min_y = min(item["_geometry"].bounds[1] for item in geometries)
    max_x = max(item["_geometry"].bounds[2] for item in geometries)
    max_y = max(item["_geometry"].bounds[3] for item in geometries)
    span_x = max(max_x - min_x, 1e-6)
    span_y = max(max_y - min_y, 1e-6)
    width, height = 1200, 1200
    margin, label_band = 70, 88
    drawable_height = height - 2 * margin - label_band
    scale = min((width - 2 * margin) / span_x, drawable_height / span_y)
    offset_x = (width - span_x * scale) / 2
    offset_y = margin + label_band + (drawable_height - span_y * scale) / 2

    def point_xy(point):
        x = offset_x + (float(point[0]) - min_x) * scale
        y = height - (offset_y + (float(point[1]) - min_y) * scale)
        return (int(round(x)), int(round(y)))

    def polygon_coords(polygon):
        return [point_xy(coord) for coord in polygon.exterior.coords]

    palette = {
        "Bedroom": "#e7e3dc", "Bathroom": "#dceaf2", "Kitchen": "#efe6d2",
        "Livingroom": "#e3eadf", "Dining": "#f0e5dc", "Corridor": "#eeece7",
        "Balcony": "#e0eee9", "Storeroom": "#e9e3ed", "default": "#f4f1eb",
    }
    draw_items = []
    for item in geometries:
        entity_type = item["entity_type"].lower()
        subtype = item["entity_subtype"].lower()
        if entity_type == "area":
            z = 0
            fill = palette.get(item["roomtype"], palette["default"])
            outline = "#77716a"
            stroke = 3
        elif entity_type == "separator":
            z = 1
            fill, outline, stroke = "#8c8983", "#292724", 2
        elif entity_type == "opening" and "window" in subtype:
            z = 2
            fill, outline, stroke = "#b7d7e6", "#285d79", 5
        elif entity_type == "opening" and "door" in subtype:
            z = 3
            fill, outline, stroke = "#c99f72", "#79542f", 4
        else:
            z = 1
            fill, outline, stroke = "#ddd8d0", "#4e4a45", 2
        draw_items.append((z, item, fill, outline, stroke))

    image = Image.new("RGB", (width, height), "#ffffff")
    draw = ImageDraw.Draw(image)
    try:
        font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        label_font = ImageFont.truetype(font_path, 22)
        title_font = ImageFont.truetype(font_path, 28)
    except OSError:
        label_font = ImageFont.load_default()
        title_font = ImageFont.load_default()

    for _z, item, fill, outline, stroke in sorted(draw_items, key=lambda value: value[0]):
        geometry = item["_geometry"]
        for polygon in _flatten_polygon(geometry):
            coords = polygon_coords(polygon)
            if len(coords) >= 3:
                draw.polygon(coords, fill=fill, outline=outline, width=stroke)
        for line in _flatten_line(geometry):
            coords = [point_xy(p) for p in line.coords]
            if len(coords) >= 2 and item["entity_type"].lower() != "area":
                draw.line(coords, fill=outline, width=stroke)

    for item in geometries:
        if item["entity_type"].lower() != "area":
            continue
        geometry = item["_geometry"]
        if not hasattr(geometry, "centroid"):
            continue
        centroid = point_xy((geometry.centroid.x, geometry.centroid.y))
        label = item["roomtype"] or "Room"
        box = draw.textbbox((0, 0), label, font=label_font)
        tx, ty = box[2] - box[0], box[3] - box[1]
        draw.text((centroid[0] - tx // 2, centroid[1] - ty // 2), label, fill="#25231f", font=label_font)

    title = summary["typology_signature"]
    draw.text((margin, 24), f"Apartment plan · {title}", fill="#20201e", font=title_font)
    draw.text(
        (margin, 58),
        f'{summary["door_count"]} doors · {summary["window_count"]} windows · {summary["wall_segment_count"]} wall segments',
        fill="#5b5852", font=label_font,
    )
    png_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(png_path, format="PNG", optimize=True)

    # Keep a deterministic vector SVG of the exact WKT source geometry beside the raster.
    svg_parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#fff"/>',
        f'<text x="{margin}" y="38" font-family="sans-serif" font-size="28" fill="#20201e">Apartment plan · {title}</text>',
    ]
    for _z, item, fill, outline, stroke in sorted(draw_items, key=lambda value: value[0]):
        geometry = item["_geometry"]
        for polygon in _flatten_polygon(geometry):
            coords = [point_xy(coord) for coord in polygon.exterior.coords]
            points = " ".join(f"{x},{y}" for x, y in coords)
            svg_parts.append(
                f'<polygon points="{points}" fill="{fill}" stroke="{outline}" stroke-width="{stroke}"/>'
            )
    for item in geometries:
        if item["entity_type"].lower() == "area":
            pt = point_xy((item["_geometry"].centroid.x, item["_geometry"].centroid.y))
            svg_parts.append(
                f'<text x="{pt[0]}" y="{pt[1]}" text-anchor="middle" font-family="sans-serif" font-size="18" fill="#25231f">{item["roomtype"]}</text>'
            )
    svg_parts.append("</svg>")
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    svg_path.write_text("\n".join(svg_parts) + "\n", encoding="utf-8")
    del geometries, draw_items
    return _sha(png_path), width, height


def _select_units(candidates: list[dict[str, Any]], split: str, count: int) -> list[dict[str, Any]]:
    if split != "train":
        ordered = sorted(candidates, key=lambda item: (item["building_key"], item["plan_id"], item["apartment_id"]))
        selected = ordered[:count]
        if len(selected) < count:
            raise ApartmentUnitPackError(f"Only {len(selected)} {split} apartment units found; {count} required.")
        return selected

    eligible = [
        item for item in candidates
        if item["summary"]["bedrooms"] in range(1, 6)
        and item["summary"]["room_type_counts"].get("Bedroom", 0) >= 1
    ]
    selected: list[dict[str, Any]] = []
    selected_keys: set[tuple[str, int, int, int, int, str]] = set()
    signatures: set[str] = set()

    # Select one example for each observed apartment room-programme signature first.
    for item in sorted(eligible, key=lambda value: (value["summary"]["typology_signature"], value["building_key"], value["apartment_id"])):
        signature = item["summary"]["typology_signature"]
        if signature not in signatures:
            selected.append(item)
            signatures.add(signature)
            selected_keys.add(item["unit_key"])
            if len(selected) >= count or len(signatures) >= MIN_DISTINCT_TYPOLOGIES:
                break

    bedroom_coverage = {item["summary"]["bedrooms"] for item in selected}
    for bedroom_count in sorted(REQUIRED_BEDROOM_COUNTS - bedroom_coverage):
        candidate = next((item for item in eligible if item["summary"]["bedrooms"] == bedroom_count and item["unit_key"] not in selected_keys), None)
        if candidate is None:
            raise ApartmentUnitPackError(f"No real {bedroom_count}-bedroom apartment unit found in {split}.")
        selected.append(candidate)
        selected_keys.add(candidate["unit_key"])

    for item in sorted(eligible, key=lambda value: (value["building_key"], value["plan_id"], value["apartment_id"])):
        if len(selected) >= count:
            break
        if item["unit_key"] in selected_keys:
            continue
        selected.append(item)
        selected_keys.add(item["unit_key"])

    if len(selected) < count:
        raise ApartmentUnitPackError(f"Only {len(selected)} eligible apartment units found; {count} required.")
    if len(signatures) < MIN_DISTINCT_TYPOLOGIES:
        signatures = {item["summary"]["typology_signature"] for item in selected}
    if len(signatures) < MIN_DISTINCT_TYPOLOGIES:
        raise ApartmentUnitPackError(
            f"Only {len(signatures)} distinct apartment programmes could be selected; {MIN_DISTINCT_TYPOLOGIES} required."
        )
    selected_bedrooms = {item["summary"]["bedrooms"] for item in selected}
    if not REQUIRED_BEDROOM_COUNTS.issubset(selected_bedrooms):
        raise ApartmentUnitPackError(f"Apartment selection lacks 1/2/3-bedroom coverage: {sorted(selected_bedrooms)}.")
    return selected[:count]


def _selected_geometry_source_keys(
    source_split: str,
    selected_plans: dict[str, dict[tuple[int, int, int], bool]],
) -> tuple[set[tuple[int, int, int]], tuple[str, ...]]:
    if source_split == "train":
        return (
            set(selected_plans["train"].keys()) | set(selected_plans["validation"].keys()),
            ("geometries/train-00000-of-00001.parquet",),
        )
    if source_split == "test":
        return (
            set(selected_plans["test"].keys()),
            ("geometries/test-00000-of-00001.parquet",),
        )
    raise ApartmentUnitPackError(f"Unsupported geometry source split: {source_split}")


def _download_and_scan_selected_geometry(
    *,
    source_split: str,
    selected_plans: dict[str, dict[tuple[int, int, int], bool]],
):
    """Read only selected plan rows from the pinned local Parquet geometry files.

    Hugging Face streaming over the entire 925k-row geometry split is slow and
    provides no progress signal. Download the pinned Parquet shard once into the
    Hub cache, then let Arrow push the selected site/building/plan filters down
    into the Parquet scanner. Exact composite plan keys are checked again in
    Python before a row is yielded.
    """
    try:
        import pyarrow.dataset as ds
        from huggingface_hub import hf_hub_download
    except ImportError as exc:
        raise RuntimeError("Install pyarrow and huggingface_hub for the pinned geometry scan.") from exc

    allowed_keys, shard_names = _selected_geometry_source_keys(source_split, selected_plans)

    if not allowed_keys:
        return

    print(
        f"APARTMENT_GEOMETRY_SCAN_START source_split={source_split} "
        f"selected_plans={len(allowed_keys)}",
        file=sys.stderr,
        flush=True,
    )
    parquet_paths = []
    for filename in shard_names:
        local_path = hf_hub_download(
            repo_id=DATASET_ID,
            filename=filename,
            repo_type="dataset",
            revision=DATASET_REVISION,
        )
        parquet_paths.append(local_path)
        print(
            f"APARTMENT_GEOMETRY_SHARD_READY source_split={source_split} "
            f"file={filename} bytes={Path(local_path).stat().st_size}",
            file=sys.stderr,
            flush=True,
        )

    plan_ids = sorted({key[2] for key in allowed_keys})
    site_ids = sorted({key[0] for key in allowed_keys})
    building_ids = sorted({key[1] for key in allowed_keys})
    predicate = (
        ds.field("plan_id").isin(plan_ids)
        & ds.field("site_id").isin(site_ids)
        & ds.field("building_id").isin(building_ids)
    )
    columns = [
        "apartment_id", "site_id", "building_id", "plan_id", "floor_id",
        "unit_id", "area_id", "unit_usage", "entity_type", "entity_subtype",
        "geom", "elevation", "height", "roomtype",
    ]
    dataset = ds.dataset(parquet_paths, format="parquet")
    scanner = dataset.scanner(
        columns=columns,
        filter=predicate,
        batch_size=8192,
        use_threads=True,
    )
    matched_rows = 0
    for batch_number, batch in enumerate(scanner.to_batches(), 1):
        values = batch.to_pydict()
        for offset in range(batch.num_rows):
            row = {name: column[offset] for name, column in values.items()}
            key = _plan_key(row)
            if key not in allowed_keys:
                continue
            matched_rows += 1
            if matched_rows % 50000 == 0:
                print(
                    f"APARTMENT_GEOMETRY_SCAN_PROGRESS source_split={source_split} "
                    f"matched_rows={matched_rows} batches={batch_number}",
                    file=sys.stderr,
                    flush=True,
                )
            yield row
    print(
        f"APARTMENT_GEOMETRY_SCAN_COMPLETE source_split={source_split} "
        f"matched_rows={matched_rows}",
        file=sys.stderr,
        flush=True,
    )


def build_apartment_unit_pack(pack_dir: Path) -> dict[str, Any]:
    try:
        import pyarrow.dataset as _dataset  # noqa: F401
        from huggingface_hub import hf_hub_download as _hf_download  # noqa: F401
    except ImportError as exc:
        raise RuntimeError("Install pyarrow and huggingface_hub to scan the pinned MSD geometry Parquet files.") from exc
    try:
        from shapely import wkt as _wkt  # noqa: F401
    except ImportError as exc:
        raise RuntimeError("Install shapely to validate the source apartment polygons.") from exc

    pack_dir = pack_dir.resolve()
    manifest_path = pack_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("Build the architectural floorplate pack before apartment-unit extraction.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("status") != "PASS" or manifest.get("dataset_revision") != DATASET_REVISION:
        raise ApartmentUnitPackError("Architectural floorplate pack is not verified against the pinned source.")

    existing = pack_dir / "apartment_units" / "manifest.json"
    if existing.is_file():
        cached = json.loads(existing.read_text(encoding="utf-8"))
        validate_apartment_unit_pack(pack_dir)
        return {**cached, "already_prepared": True}

    selected_plans: dict[str, dict[tuple[int, int, int], bool]] = {
        split: {
            (int(item["site_id"]), int(item["building_id"]), int(item["plan_id"])): True
            for item in manifest["records"] if item["split"] == split
        }
        for split in SPLITS
    }
    grouped: dict[tuple[str, int, int, int, int, str], list[dict[str, Any]]] = defaultdict(list)
    split_source_counts = Counter()
    for source_split in ("train", "test"):
        for row in _download_and_scan_selected_geometry(
            source_split=source_split,
            selected_plans=selected_plans,
        ):
            key = _plan_key(row)
            if key is None:
                continue
            if key in selected_plans["train"]:
                target_split = "train"
            elif key in selected_plans["validation"] and source_split == "train":
                target_split = "validation"
            elif key in selected_plans["test"] and source_split == "test":
                target_split = "test"
            else:
                continue
            if str(row.get("unit_usage") or "").upper() != "RESIDENTIAL":
                continue
            unit_key = _unit_key(row)
            if unit_key is None:
                continue
            grouped[unit_key].append(dict(row))
            split_source_counts[target_split] += 1
    print(
        "APARTMENT_GEOMETRY_SELECTED_SOURCE_ROWS="
        + json.dumps(dict(split_source_counts), sort_keys=True),
        file=sys.stderr,
        flush=True,
    )

    candidates_by_split: dict[str, list[dict[str, Any]]] = {split: [] for split in SPLITS}
    for unit_key, rows in grouped.items():
        first = rows[0]
        plan = _plan_key(first)
        if plan is None:
            continue
        split = (
            "train" if plan in selected_plans["train"]
            else "validation" if plan in selected_plans["validation"]
            else "test"
        )
        summary = _unit_summary(rows)
        if summary["bedrooms"] < 1:
            continue
        candidate = {
            "unit_key": unit_key,
            "apartment_id": str(first["apartment_id"]),
            "site_id": plan[0],
            "building_id": plan[1],
            "plan_id": plan[2],
            "floor_id": int(first["floor_id"]),
            "building_key": (plan[0], plan[1]),
            "source_split": split,
            "summary": summary,
            "rows": rows,
        }
        candidates_by_split[split].append(candidate)

    counts = {"train": MIN_TRAIN_UNITS, "validation": 40, "test": 50}
    selected = {
        split: _select_units(candidates_by_split[split], split, count)
        for split, count in counts.items()
    }
    train_signatures = {item["summary"]["typology_signature"] for item in selected["train"]}
    train_bedrooms = {item["summary"]["bedrooms"] for item in selected["train"]}
    if len(train_signatures) < MIN_DISTINCT_TYPOLOGIES or not REQUIRED_BEDROOM_COUNTS.issubset(train_bedrooms):
        raise ApartmentUnitPackError("Selected training units do not satisfy typology and 1/2/3-bedroom coverage.")

    unit_root = pack_dir / "apartment_units"
    records = []
    ids_by_split: dict[str, set[str]] = {split: set() for split in SPLITS}
    building_splits: dict[tuple[int, int], str] = {}
    for split in SPLITS:
        for index, item in enumerate(selected[split], 1):
            key = _unit_identity(item)
            if key in ids_by_split[split]:
                raise ApartmentUnitPackError(f"Duplicate source apartment unit key in {split}: {key}.")
            ids_by_split[split].add(key)
            building = item["building_key"]
            previous = building_splits.get(building)
            if previous is not None and previous != split:
                raise ApartmentUnitPackError("Apartment building appears in more than one data split.")
            building_splits[building] = split
            stem = f"apartment-{index:04d}-{hashlib.sha256(key.encode()).hexdigest()[:10]}"
            image_rel = Path("images") / split / f"{stem}.png"
            svg_rel = Path("svg") / split / f"{stem}.svg"
            summary = item["summary"]
            png_path = unit_root / image_rel
            svg_path = unit_root / svg_rel
            image_hash, image_width, image_height = _render_unit(item["rows"], summary, png_path, svg_path)

            geometry_rel = Path("geometry") / split / f"{stem}.json"
            geometry_path = unit_root / geometry_rel
            geometry_path.parent.mkdir(parents=True, exist_ok=True)
            geometry_rows = [
                {key: value for key, value in row.items() if key != "_geometry"}
                for row in _geometry_records(item["rows"])
            ]
            geometry_path.write_text(
                json.dumps(geometry_rows, ensure_ascii=False, separators=(",", ":")) + "\n",
                encoding="utf-8",
            )
            geometry_hash = _sha(geometry_path)
            record = {
                "record_id": f"msd-apartment-unit-{split}-{index:04d}",
                "split": split,
                "apartment_id": item["apartment_id"],
                "apartment_unit_key": key,
                "site_id": item["site_id"],
                "building_id": item["building_id"],
                "plan_id": item["plan_id"],
                "floor_id": item["floor_id"],
                "source_dataset": DATASET_ID,
                "source_revision": DATASET_REVISION,
                "source_url": DATASET_URL,
                "license": LICENSE,
                "attribution": CITATION,
                "image_path": (Path("apartment_units") / image_rel).as_posix(),
                "image_sha256": image_hash,
                "image_width": image_width,
                "image_height": image_height,
                "svg_path": (Path("apartment_units") / svg_rel).as_posix(),
                "svg_sha256": _sha(svg_path),
                "geometry_path": (Path("apartment_units") / geometry_rel).as_posix(),
                "geometry_sha256": geometry_hash,
                "native_execution_evidence": False,
                "counts_toward_native_trace_quota": False,
                "source_coordinate_units": summary["source_coordinate_units"],
                **{key: value for key, value in summary.items() if key != "source_coordinate_units"},
            }
            records.append(record)

    unit_manifest = {
        "schema_version": "nextai.apartment-unit-reference-pack.v1",
        "status": "PASS",
        "dataset_id": DATASET_ID,
        "dataset_revision": DATASET_REVISION,
        "license": LICENSE,
        "source_url": DATASET_URL,
        "source_geometry_config": "geometries",
        "record_count": len(records),
        "split_counts": {split: sum(1 for record in records if record["split"] == split) for split in SPLITS},
        "training_apartment_unit_count": sum(1 for record in records if record["split"] == "train"),
        "distinct_training_apartment_ids": len({record["apartment_id"] for record in records if record["split"] == "train"}),
        "distinct_training_apartment_unit_keys": len({record["apartment_unit_key"] for record in records if record["split"] == "train"}),
        "distinct_training_typology_count": len(train_signatures),
        "training_bedroom_count_coverage": sorted(train_bedrooms),
        "training_typology_signatures": sorted(train_signatures),
        "training_building_groups": len({(record["site_id"], record["building_id"]) for record in records if record["split"] == "train"}),
        "geometry_source_rows_scanned_for_selected_plans": dict(split_source_counts),
        "native_execution_evidence": False,
        "counts_toward_native_trace_quota": False,
        "coordinate_unit_policy": "Source geometry values retained verbatim; no assumption or conversion to mm, m or m².",
        "records": records,
    }
    canonical = json.dumps(unit_manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    unit_manifest["manifest_sha256"] = hashlib.sha256(canonical).hexdigest()
    unit_manifest_path = unit_root / "manifest.json"
    unit_root.mkdir(parents=True, exist_ok=True)
    unit_manifest_path.write_text(json.dumps(unit_manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    validation = validate_apartment_unit_pack(pack_dir)

    main_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    main_manifest["selected_apartment_unit_count"] = unit_manifest["training_apartment_unit_count"]
    main_manifest["distinct_apartment_unit_typology_count"] = unit_manifest["distinct_training_typology_count"]
    main_manifest["apartment_unit_bedroom_count_coverage"] = unit_manifest["training_bedroom_count_coverage"]
    main_manifest["apartment_unit_reference_manifest_path"] = "apartment_units/manifest.json"
    main_manifest["apartment_unit_reference_manifest_sha256"] = unit_manifest["manifest_sha256"]
    main_manifest.pop("manifest_sha256", None)
    main_manifest["manifest_sha256"] = hashlib.sha256(
        json.dumps(main_manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    manifest_path.write_text(json.dumps(main_manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {
        "status": "PASS",
        "already_prepared": False,
        "training_apartment_unit_count": unit_manifest["training_apartment_unit_count"],
        "split_counts": unit_manifest["split_counts"],
        "distinct_training_typology_count": unit_manifest["distinct_training_typology_count"],
        "bedroom_count_coverage": unit_manifest["training_bedroom_count_coverage"],
        "paired_storey_floorplate_groups": main_manifest.get("paired_storey_group_count"),
        "staircase_floorplates": main_manifest.get("staircase_reference_records"),
        "manifest_sha256": unit_manifest["manifest_sha256"],
        "validation": validation,
    }


def validate_apartment_unit_pack(pack_dir: Path) -> dict[str, Any]:
    unit_root = pack_dir.resolve() / "apartment_units"
    manifest_path = unit_root / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("Apartment-unit plan manifest is missing.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != "nextai.apartment-unit-reference-pack.v1" or manifest.get("status") != "PASS":
        raise ApartmentUnitPackError("Apartment-unit manifest is not PASS.")
    if manifest.get("dataset_id") != DATASET_ID or manifest.get("dataset_revision") != DATASET_REVISION or manifest.get("license") != LICENSE:
        raise ApartmentUnitPackError("Apartment-unit source attribution/licence mismatch.")
    unhashed = dict(manifest)
    declared_hash = str(unhashed.pop("manifest_sha256", ""))
    computed_hash = hashlib.sha256(json.dumps(unhashed, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
    if declared_hash != computed_hash:
        raise ApartmentUnitPackError("Apartment-unit manifest SHA-256 mismatch.")
    records = manifest.get("records") or []
    counts = {split: sum(1 for item in records if item.get("split") == split) for split in SPLITS}
    if counts != {"train": 200, "validation": 40, "test": 50}:
        raise ApartmentUnitPackError(f"Apartment unit split counts mismatch: {counts}.")
    train = [item for item in records if item.get("split") == "train"]
    if len({str(item.get("apartment_unit_key") or "") for item in train}) != 200:
        raise ApartmentUnitPackError("Training apartment source unit keys are not 200 distinct units.")
    if any(not item.get("apartment_unit_key") for item in records):
        raise ApartmentUnitPackError("Every apartment record must retain its composite source unit key.")
    if len({str(item["apartment_unit_key"]) for item in records}) != len(records):
        raise ApartmentUnitPackError("Duplicate composite apartment unit keys are not permitted.")
    signatures = {str(item["typology_signature"]) for item in train}
    bedrooms = {int(item["bedrooms"]) for item in train}
    if len(signatures) < MIN_DISTINCT_TYPOLOGIES:
        raise ApartmentUnitPackError(f"Only {len(signatures)} unit typologies are present; 30 required.")
    if not REQUIRED_BEDROOM_COUNTS.issubset(bedrooms):
        raise ApartmentUnitPackError(f"Training apartments lack one/two/three-bedroom coverage: {sorted(bedrooms)}.")
    building_split: dict[tuple[int, int], str] = {}
    image_hashes: set[str] = set()
    for record in records:
        if record.get("native_execution_evidence") is not False or record.get("counts_toward_native_trace_quota") is not False:
            raise ApartmentUnitPackError("Apartment geometry examples cannot claim native execution evidence.")
        if record.get("license") != LICENSE or record.get("source_revision") != DATASET_REVISION:
            raise ApartmentUnitPackError("Apartment source licence/revision mismatch.")
        building = (int(record["site_id"]), int(record["building_id"]))
        previous = building_split.get(building)
        if previous is not None and previous != record["split"]:
            raise ApartmentUnitPackError("Apartment building leaked across train/validation/test.")
        building_split[building] = str(record["split"])
        for path_key, hash_key in (("image_path", "image_sha256"), ("svg_path", "svg_sha256"), ("geometry_path", "geometry_sha256")):
            path = (pack_dir / str(record.get(path_key) or "")).resolve()
            if pack_dir.resolve() not in path.parents or not path.is_file():
                raise FileNotFoundError(f"Apartment plan asset missing: {record.get(path_key)}")
            if _sha(path) != record.get(hash_key):
                raise ApartmentUnitPackError(f"Apartment asset SHA-256 mismatch: {record.get(path_key)}")
        digest = str(record["image_sha256"])
        if digest in image_hashes:
            raise ApartmentUnitPackError("Duplicate apartment unit plan images are not permitted.")
        image_hashes.add(digest)
    return {
        "status": "PASS",
        "training_apartment_unit_count": len(train),
        "split_counts": counts,
        "distinct_training_typology_count": len(signatures),
        "bedroom_count_coverage": sorted(bedrooms),
        "unique_unit_image_hashes": len(image_hashes),
    }


def append_apartment_unit_examples(pack_dir: Path, sft_dir: Path) -> dict[str, Any]:
    pack_dir = pack_dir.resolve()
    sft_dir = sft_dir.resolve()
    validation = validate_apartment_unit_pack(pack_dir)
    manifest = json.loads((pack_dir / "apartment_units" / "manifest.json").read_text(encoding="utf-8"))
    paths = {split: sft_dir / f"{split}.jsonl" for split in SPLITS}
    for path in paths.values():
        if not path.is_file():
            raise FileNotFoundError(f"Native operation SFT split missing: {path}")
    augmentation_path = sft_dir / "apartment_unit_augmentation_manifest.json"
    pack_hash = manifest["manifest_sha256"]
    if augmentation_path.exists():
        existing = json.loads(augmentation_path.read_text(encoding="utf-8"))
        if existing.get("apartment_unit_pack_manifest_sha256") != pack_hash:
            raise ApartmentUnitPackError("Apartment-unit pack changed after SFT augmentation.")
        for split, path in paths.items():
            if _sha(path) != existing.get("combined_split_sha256", {}).get(split):
                raise ApartmentUnitPackError(f"{split} SFT changed after apartment-unit augmentation.")
        return {**existing, "already_applied": True}

    host_cycle = ["autocad"] * 7 + ["revit"] * 7 + ["freecad"] * 3 + ["bimcraft"] * 3
    host_index = 0
    added = {split: [] for split in SPLITS}
    for item in manifest["records"]:
        source_image = (pack_dir / item["image_path"]).resolve()
        digest = item["image_sha256"]
        relative = Path("assets") / f"{digest}.png"
        target = sft_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            if _sha(target) != digest:
                raise ApartmentUnitPackError(f"Apartment image hash mismatch in SFT assets: {relative}")
        else:
            import shutil
            shutil.copyfile(source_image, target)
        host = host_cycle[host_index % len(host_cycle)]
        host_index += 1
        prompt = {
            "instruction": "Interpret this individual apartment plan as a unit, not as the entire building floorplate.",
            "source_apartment_id": item["apartment_id"],
            "source_apartment_unit_key": item["apartment_unit_key"],
            "source_site_building_plan_floor": [item["site_id"], item["building_id"], item["plan_id"], item["floor_id"]],
            "unit_type": item["typology_signature"],
            "room_type_counts": item["room_type_counts"],
            "door_count": item["door_count"],
            "window_count": item["window_count"],
            "wall_segment_count": item["wall_segment_count"],
            "source_coordinate_units": item["source_coordinate_units"],
            "geometry_reference_path": item["geometry_path"],
            "svg_reference_path": item["svg_path"],
            "required_reasoning": [
                "Identify the bedroom count and distinguish the apartment from shared building circulation.",
                "Identify kitchen, living, dining, bathrooms, balconies, corridor and storage where present.",
                "Relate room polygons to wall and opening geometry.",
                "Do not infer door swings, dimensions, sill heights or code compliance when not present in the source.",
                "Explain how a different bedroom programme would require a new adjacency/circulation solution, not blind room duplication.",
            ],
        }
        row = {
            "record_id": f"apartment-unit-reference-{item['record_id']}",
            "split": item["split"],
            "split_group": f"msd-building:{item['site_id']}:{item['building_id']}",
            "source_group_sha256": hashlib.sha256(f"{item['site_id']}:{item['building_id']}".encode()).hexdigest(),
            "application": host,
            "host_scope": [host],
            "domain": "architecture",
            "scenario_family": "architectural_apartment_unit_interpretation",
            "curriculum_stage": "architectural_reasoning_and_native_building",
            "phase": "operator_phase2",
            "record_type": "apartment_unit_geometry_reference_only",
            "native_execution_evidence": False,
            "native_trace_record": False,
            "counts_toward_native_trace_quota": False,
            "source_dataset": DATASET_ID,
            "source_dataset_revision": DATASET_REVISION,
            "source_license": LICENSE,
            "source_apartment_id": item["apartment_id"],
            "source_apartment_unit_key": item["apartment_unit_key"],
            "source_building_key": [item["site_id"], item["building_id"]],
            "apartment_typology": item["typology_signature"],
            "bedroom_count": item["bedrooms"],
            "images": [relative.as_posix()],
            "messages": [
                {"role": "system", "content": f"You are NextAI, a careful {host} architectural operator. Interpret source geometry and maintain native host semantics; do not claim to have executed an operation from this reference."},
                {"role": "user", "content": [
                    {"type": "image"},
                    {"type": "text", "text": json.dumps(prompt, ensure_ascii=False, sort_keys=True)},
                ]},
                {"role": "assistant", "content": json.dumps({
                    "record_type": "apartment_unit_geometry_interpretation",
                    "unit_type": item["typology_signature"],
                    "room_type_counts": item["room_type_counts"],
                    "opening_counts": {"doors": item["door_count"], "windows": item["window_count"]},
                    "walls": item["wall_segment_count"],
                    "native_execution_evidence": False,
                    "source_coordinate_units": item["source_coordinate_units"],
                    "reasoning_target": "Distinguish the apartment's private room programme and circulation from common building spaces; use live host-native objects when later asked to reconstruct it.",
                }, ensure_ascii=False, sort_keys=True)},
            ],
        }
        added[item["split"]].append(row)

    base_hashes = {}
    combined_hashes = {}
    for split, path in paths.items():
        base_hashes[split] = _sha(path)
        serialized = "\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in added[split])
        with path.open("a", encoding="utf-8") as handle:
            if serialized:
                handle.write(serialized + "\n")
        combined_hashes[split] = _sha(path)

    result = {
        "schema_version": "nextai.apartment-unit-augmentation.v1",
        "status": "PASS",
        "apartment_unit_pack_manifest_sha256": pack_hash,
        "apartment_unit_reference_examples_added": {split: len(added[split]) for split in SPLITS},
        "total_apartment_unit_reference_examples_added": sum(len(items) for items in added.values()),
        "native_operation_training_records_added": 0,
        "native_execution_evidence": False,
        "validation": validation,
        "base_split_sha256": base_hashes,
        "combined_split_sha256": combined_hashes,
    }
    augmentation_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack-dir", type=Path, required=True)
    parser.add_argument("--append-to-sft-dir", type=Path)
    args = parser.parse_args()
    if args.append_to_sft_dir:
        result = append_apartment_unit_examples(args.pack_dir, args.append_to_sft_dir)
    else:
        result = build_apartment_unit_pack(args.pack_dir)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
