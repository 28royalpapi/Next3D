from __future__ import annotations

"""Extract a review-only, hash-pinned plan-vector schedule from Amatect's original DWG DXF derivative.

This preserves source entities and proposed local coordinates. It does NOT classify walls,
rooms, openings or stairs, and it never emits training-eligible records.
"""
import argparse
import collections
import hashlib
import json
import re
from pathlib import Path

import ezdxf
from ezdxf import bbox
from ezdxf.select import Window, select_by_bbox

INCH_TO_MM = 25.4
DWG_SHA256 = "a8a06a5aebf91fd79398b505d299f8becd9e5deee9832603bd813dfc6bd6ab43"
DXF_SHA256 = "ed9fd441c86ba971dd006d77dc92e2168f2cb1ca152d9bd24d76216e813357bf"
REGIONS = (
    {
        "sheet": "A1.2", "level_id": "first-floor",
        "window": (1700.0, 6420.0, 2320.0, 6840.0),
        "origin": (1824.000078465245, 6577.274715468215),
        "footprint": (1824.000078465245, 6577.274715468215, 2208.000078465245, 6769.274715468215),
        "labels": {"LIVING ROOM", "KITCHEN", "DINING", "WC", "UTILITY", "COATS",
                   "LAUNDRY", "FRONT PORCH", "BACK PORCH"},
    },
    {
        "sheet": "A1.3", "level_id": "second-floor",
        "window": (3330.0, 6420.0, 3970.0, 6840.0),
        "origin": (3456.000078465245, 6577.274715468215),
        "footprint": (3456.000078465245, 6577.274715468215, 3840.000078465245, 6769.274715468215),
        "labels": {"MAIN BEDROOM", "BEDROOM", "BATHROOM", "STAIR HALL"},
    },
)


def point2(point, origin):
    return {
        "local_mm": [round((float(point[0]) - origin[0]) * INCH_TO_MM, 4),
                     round((float(point[1]) - origin[1]) * INCH_TO_MM, 4)],
        "wcs_in": [round(float(point[0]), 6), round(float(point[1]), 6)],
    }


def point3(point, origin):
    p = point2(point, origin)
    p["local_mm"].append(round(float(point[2]) * INCH_TO_MM, 4))
    p["wcs_in"].append(round(float(point[2]), 6))
    return p


def plain_text(entity):
    if entity.dxftype() == "MTEXT":
        return entity.plain_text()
    return entity.dxf.get("text", "")


def geometry(entity, origin):
    kind, d = entity.dxftype(), entity.dxf
    if kind == "LINE":
        return {"start": point3(d.start, origin), "end": point3(d.end, origin)}
    if kind == "LWPOLYLINE":
        return {"closed": bool(entity.closed), "vertices": [
            {"point": point2((x, y), origin), "bulge": round(float(b), 8)}
            for x, y, b in entity.get_points("xyb")
        ]}
    if kind == "POLYLINE":
        return {"closed": bool(entity.is_closed),
                "vertices": [point3(v.dxf.location, origin) for v in entity.vertices]}
    if kind == "ARC":
        return {"center": point3(d.center, origin),
                "radius_mm": round(float(d.radius) * INCH_TO_MM, 4),
                "start_angle_degrees": round(float(d.start_angle), 6),
                "end_angle_degrees": round(float(d.end_angle), 6)}
    if kind == "CIRCLE":
        return {"center": point3(d.center, origin),
                "radius_mm": round(float(d.radius) * INCH_TO_MM, 4)}
    if kind == "ELLIPSE":
        return {"center": point3(d.center, origin),
                "major_axis_endpoint": point3(d.major_axis, origin),
                "ratio": round(float(d.ratio), 8),
                "start_param": float(d.start_param), "end_param": float(d.end_param)}
    if kind == "SPLINE":
        return {"degree": int(d.degree),
                "control_points": [point3(p, origin) for p in entity.control_points],
                "fit_points": [point3(p, origin) for p in entity.fit_points]}
    if kind == "DIMENSION":
        measurement = None
        try:
            measurement = float(entity.get_measurement())
        except Exception:
            pass
        return {
            "dimension_type": int(d.dimtype),
            "measurement_in": round(measurement, 6) if measurement is not None else None,
            "measurement_mm": round(measurement * INCH_TO_MM, 4) if measurement is not None else None,
            "text_override": d.get("text"),
            "extension_point_1": point3(d.defpoint2, origin) if d.hasattr("defpoint2") else None,
            "extension_point_2": point3(d.defpoint3, origin) if d.hasattr("defpoint3") else None,
            "dimension_line_point": point3(d.defpoint, origin) if d.hasattr("defpoint") else None,
        }
    if kind in {"TEXT", "MTEXT", "ATTRIB", "ATTDEF"}:
        height = d.get("char_height") if kind == "MTEXT" else d.get("height")
        insert = d.get("insert")
        return {"text": plain_text(entity),
                "insert": point3(insert, origin) if insert else None,
                "height_in": height, "rotation_degrees": d.get("rotation", 0)}
    if kind == "INSERT":
        return {"block_name": d.name, "insert": point3(d.insert, origin),
                "rotation_degrees": round(float(d.get("rotation", 0)), 6),
                "xscale": round(float(d.get("xscale", 1)), 8),
                "yscale": round(float(d.get("yscale", 1)), 8),
                "zscale": round(float(d.get("zscale", 1)), 8)}
    if kind == "LEADER":
        return {"vertices": [point3(p, origin) for p in entity.vertices],
                "annotation_type": int(d.get("annotation_type", 0))}
    if kind == "HATCH":
        return {"solid_fill": bool(d.get("solid_fill", 0)),
                "pattern_name": d.get("pattern_name"),
                "paths": [{"path_type_flags": int(p.path_type_flags),
                           "edge_count": len(getattr(p, "edges", []))} for p in entity.paths]}
    return {"raw_type": kind}


def summarise_dimensions(records):
    """Expose measured source dimensions separately from semantic interpretation."""
    schedule = []
    for record in records:
        if record.get("entity_type") != "DIMENSION":
            continue
        value = record.get("geometry") or {}
        schedule.append({
            "handle": record.get("handle"),
            "layer": record.get("layer"),
            "dimension_type": value.get("dimension_type"),
            "measurement_in": value.get("measurement_in"),
            "measurement_mm": value.get("measurement_mm"),
            "text_override": value.get("text_override"),
            "extension_point_1": value.get("extension_point_1"),
            "extension_point_2": value.get("extension_point_2"),
            "dimension_line_point": value.get("dimension_line_point"),
        })
    measured = [item for item in schedule if isinstance(item["measurement_in"], (int, float))]
    rounded_values = sorted({round(float(item["measurement_in"]), 4) for item in measured})
    return {
        "count": len(schedule),
        "measured_count": len(measured),
        "unmeasured_count": len(schedule) - len(measured),
        "measurement_unit": "inch (source DXF $INSUNITS=1)",
        "converted_unit": "mm",
        "unique_measurements_in": rounded_values,
        "schedule": sorted(schedule, key=lambda item: item["handle"] or ""),
        "semantic_assignment_status": "NOT_REVIEWED_DIMENSIONS_ARE_SOURCE_GEOMETRY_NOT_ROOM_OR_WALL_LABELS",
    }


def summarise_source_markers(records, local_origin_wcs_in):
    """Keep source-authored block names, labels and coordinates for human review."""
    import re

    insert_schedule = []
    text_schedule = []
    block_counts = collections.Counter()
    category_counts = collections.Counter()
    room_labels = []
    stair_annotations = []
    for record in records:
        kind = record.get("entity_type")
        geometry = record.get("geometry") or {}
        if kind == "INSERT":
            block_name = str(geometry.get("block_name") or "")
            lowered = block_name.casefold()
            if "door plan" in lowered:
                category = "door_symbol"
            elif "window plan" in lowered:
                category = "window_symbol"
            elif any(term in lowered for term in ("sink", "toilet", "lavatory", "shower", "tub", "bath")):
                category = "plumbing_fixture_symbol"
            elif any(term in lowered for term in ("stove", "boiler", "radiator", "water_heater")):
                category = "appliance_or_heating_symbol"
            elif "callout" in lowered or "border" in lowered:
                category = "sheet_annotation_or_border"
            else:
                category = "unclassified_block"
            block_counts[block_name] += 1
            category_counts[category] += 1
            source_bbox = record.get("bbox") or {}
            min_wcs = source_bbox.get("min_wcs_in")
            max_wcs = source_bbox.get("max_wcs_in")
            transformed_bbox_local_mm = None
            if (
                isinstance(min_wcs, list) and len(min_wcs) >= 2
                and isinstance(max_wcs, list) and len(max_wcs) >= 2
            ):
                ox, oy = map(float, local_origin_wcs_in[:2])
                transformed_bbox_local_mm = [
                    round((float(min_wcs[0]) - ox) * INCH_TO_MM, 4),
                    round((float(min_wcs[1]) - oy) * INCH_TO_MM, 4),
                    round((float(max_wcs[0]) - ox) * INCH_TO_MM, 4),
                    round((float(max_wcs[1]) - oy) * INCH_TO_MM, 4),
                ]
            insert_schedule.append({
                "handle": record.get("handle"),
                "layer": record.get("layer"),
                "block_name": block_name,
                "source_block_category": category,
                "insert_transform_anchor_wcs_in": geometry.get("insert", {}).get("wcs_in"),
                "rotation_degrees": geometry.get("rotation_degrees"),
                "transformed_source_bbox_wcs_in": source_bbox,
                "transformed_source_bbox_local_mm": transformed_bbox_local_mm,
                "placement_basis": "transformed virtual-block bounding box; raw INSERT anchor is retained separately because block base points can be offset",
                "scale": {
                    "x": geometry.get("xscale"),
                    "y": geometry.get("yscale"),
                    "z": geometry.get("zscale"),
                },
                "classification_basis": "source-authored DXF block name only; geometry/host semantics remain under human review",
            })
        elif kind == "MTEXT":
            text_value = str(geometry.get("text") or "").replace("\\P", "\\n").strip()
            if not text_value:
                continue
            item = {
                "handle": record.get("handle"),
                "layer": record.get("layer"),
                "text": text_value,
                "position": geometry.get("insert") or geometry.get("position"),
            }
            text_schedule.append(item)
            if re.search(r"\b(living|kitchen|dining|bedroom|bathroom|bed|laundry|utility|foyer|hall|porch|wc)\b", text_value, re.I):
                room_labels.append(item)
            if re.search(r"\b(stair|stairs|riser|risers|tread|treads|landing|landings|winder|up|down)\b", text_value, re.I):
                stair_annotations.append(item)
    return {
        "insert_count": len(insert_schedule),
        "insert_category_counts": dict(sorted(category_counts.items())),
        "named_block_counts": dict(sorted(block_counts.items())),
        "insert_schedule": sorted(insert_schedule, key=lambda item: item["handle"] or ""),
        "mtext_count": len(text_schedule),
        "room_label_count": len(room_labels),
        "room_labels": room_labels,
        "stair_annotation_count": len(stair_annotations),
        "stair_annotations": stair_annotations,
        "semantic_review_status": "PARTIAL_SOURCE_BLOCK_AND_TEXT_MARKERS_EXTRACTED_WALL_AND_OPENING_BOUNDARIES_STILL_REQUIRE_HUMAN_RECONCILIATION",
    }


def extract(dxf_path: Path, dwg_path: Path | None) -> dict:
    dxf_bytes = dxf_path.read_bytes()
    dxf_sha = hashlib.sha256(dxf_bytes).hexdigest()
    if dxf_sha != DXF_SHA256:
        raise ValueError(f"DXF_SHA256_MISMATCH expected={DXF_SHA256} actual={dxf_sha}")
    dwg_sha = DWG_SHA256
    if dwg_path is not None:
        dwg_sha = hashlib.sha256(dwg_path.read_bytes()).hexdigest()
        if dwg_sha != DWG_SHA256:
            raise ValueError(f"DWG_SHA256_MISMATCH expected={DWG_SHA256} actual={dwg_sha}")

    document = ezdxf.readfile(dxf_path)
    modelspace = document.modelspace()
    audit = document.audit()
    cache = bbox.Cache()
    plans = []
    for region in REGIONS:
        x0, y0, x1, y1 = region["window"]
        ox, oy = region["origin"]
        selected = select_by_bbox(modelspace,
                                  Window((x0, y0), (x1, y1)).is_overlapping_bbox,
                                  cache=cache)
        records = []
        counts, layers = collections.Counter(), collections.Counter()
        for entity in sorted(selected, key=lambda e: (e.dxftype(), e.dxf.get("handle") or "")):
            kind = entity.dxftype()
            counts[kind] += 1
            layers[entity.dxf.layer] += 1
            try:
                ext = bbox.extents((entity,), fast=True, cache=cache)
                entity_bbox = {
                    "min_wcs_in": [round(float(ext.extmin.x), 6), round(float(ext.extmin.y), 6)],
                    "max_wcs_in": [round(float(ext.extmax.x), 6), round(float(ext.extmax.y), 6)],
                } if ext.has_data else None
            except Exception:
                entity_bbox = None
            records.append({
                "handle": entity.dxf.get("handle"), "entity_type": kind,
                "layer": entity.dxf.layer, "geometry": geometry(entity, (ox, oy)),
                "bbox": entity_bbox,
            })
        labels = []
        for entity in selected:
            if entity.dxftype() not in {"TEXT", "MTEXT"}:
                continue
            value = re.sub(r"\s+", " ", plain_text(entity)).strip().upper()
            if value in region["labels"] or (value and any(
                marker in value for marker in ("RISERS @", "TYP", "16'", "32'")
            )):
                labels.append({
                    "label": value, "handle": entity.dxf.get("handle"),
                    "entity_type": entity.dxftype(),
                    "position": point3(entity.dxf.insert, (ox, oy)),
                })
        fx0, fy0, fx1, fy1 = region["footprint"]
        dimension_audit = summarise_dimensions(records)
        source_markers = summarise_source_markers(records, region["origin"])
        plans.append({
            "sheet": region["sheet"], "level_id": region["level_id"],
            "dimension_audit": dimension_audit,
            "source_markers": source_markers,
            "window_wcs_in": list(region["window"]),
            "candidate_local_origin": {
                "wcs_in": list(region["origin"]),
                "approval_status": "PROPOSED_NOT_HUMAN_APPROVED",
            },
            "source_unit": "inch (DXF $INSUNITS=1)", "target_unit": "mm",
            "inch_to_mm": INCH_TO_MM,
            "principal_footprint": {
                "wcs_bbox_in": [round(v, 6) for v in (fx0, fy0, fx1, fy1)],
                "local_bbox_mm": [0.0, 0.0,
                                  round((fx1 - fx0) * INCH_TO_MM, 4),
                                  round((fy1 - fy0) * INCH_TO_MM, 4)],
                "width_in": round(fx1 - fx0, 6), "depth_in": round(fy1 - fy0, 6),
                "width_ft": round((fx1 - fx0) / 12, 6),
                "depth_ft": round((fy1 - fy0) / 12, 6),
                "width_mm": round((fx1 - fx0) * INCH_TO_MM, 4),
                "depth_mm": round((fy1 - fy0) * INCH_TO_MM, 4),
            },
            "visible_labels": sorted(labels, key=lambda item: item["label"]),
            "entity_counts": dict(sorted(counts.items())),
            "layer_counts": dict(sorted(layers.items())),
            "entity_count": len(records), "entities": records,
            "classification_caveat": (
                "Generic/numeric source layers cannot safely identify wall, opening, door/window, "
                "room-boundary or stair roles. All entities remain source vector primitives."
            ),
        })
    return {
        "schema_version": "nextai.phase3.source-dwg-plan-vector-coordinate-audit.v1",
        "status": "EXTRACTED_FROM_HASH_VERIFIED_ORIGINAL_DWG_DXF_DERIVATIVE_REVIEW_ONLY",
        "source": {
            "dwg_sha256": dwg_sha, "dxf_sha256": dxf_sha,
            "dxf_acadver": document.header.get("$ACADVER"),
            "dxf_insunits": document.header.get("$INSUNITS"),
            "dxf_measurement": document.header.get("$MEASUREMENT"),
            "dxf_modelspace_entity_count": len(modelspace),
            "ezdxf_parser_version": ezdxf.__version__,
            "audit_errors": len(audit.errors), "audit_fixes": len(audit.fixes),
        },
        "source_dimensions": {
            "first_floor_finish_mm": 0.0, "second_floor_finish_mm": 3048.0,
            "source_text": {"first_floor": "+0'-0\"", "second_floor": "+10'-0\""},
            "source_sheet": "A3.0/A3.2", "level_schedule_human_review_required": True,
        },
        "plans": plans, "not_training_eligible": True,
        "admission_blockers": [
            "Private/internal Phase 3 architecture-planning use is conditionally approved by the project owner under CC BY-SA 3.0 with attribution and ShareAlike controls; this is not legal advice and does not approve proprietary adapter distribution. Keep an adapter trained on this source private pending a separate release decision or distribute it under CC BY-SA 3.0.",
            "Plan origin/datum and vector-to-semantic room/wall/opening mapping are not human approved.",
            "LibreDWG derivative generated 317 audit repairs; unsupported/unstable classes require review against original DWG/PDF and native AutoCAD.",
            "No host-native application execution evidence is contained in this geometry extraction.",
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dxf", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--dwg", type=Path)
    args = parser.parse_args()
    result = extract(args.dxf, args.dwg)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(args.out),
        "sha256": hashlib.sha256(args.out.read_bytes()).hexdigest(),
        "plans": [{
            "sheet": plan["sheet"], "entity_count": plan["entity_count"],
            "entity_counts": plan["entity_counts"], "room_label_count": len(plan["visible_labels"]),
            "principal_footprint": plan["principal_footprint"],
        } for plan in result["plans"]],
        "source_audit_errors": result["source"]["audit_errors"],
        "source_audit_fixes": result["source"]["audit_fixes"],
        "positive_training_eligible": False,
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
