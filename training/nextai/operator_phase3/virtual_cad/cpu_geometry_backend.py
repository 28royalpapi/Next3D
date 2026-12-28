"""CPU-only virtual CAD geometry execution for Phase 3 preflight.

This backend executes a canonical geometry plan into an editable DXF and independently
reopens/checks the result. It is deliberately NOT an AutoCAD, Revit, FreeCAD, or
BIMCraft adapter. Receipts are labelled virtual and are never eligible as positive
native-application traces.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Mapping
import sys

import ezdxf
from ezdxf import units
from shapely.geometry import Polygon

REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
UNIVERSAL_HOST_DIR = REPOSITORY_ROOT / "adapters" / "universal-host"
sys.path.insert(0, str(UNIVERSAL_HOST_DIR))
from floorplan_contract import (  # noqa: E402
    FloorPlanError,
    validate_floor_plan,
    wall_segments as build_floor_plan_wall_segments,
)

SCHEMA_VERSION = "nextai.virtual-cad-action-plan.v1"
RECEIPT_SCHEMA = "nextai.virtual-cad-execution-receipt.v1"
SUPPORTED_TARGET_HOSTS = {"autocad", "revit", "freecad", "bimcraft"}
SUPPORTED_OPERATIONS = {"line", "polyline", "circle", "text", "aligned_dimension"}


class VirtualCADPlanError(ValueError):
    """Raised when a canonical virtual-CAD plan is malformed or geometrically invalid."""


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _number(value: Any, field: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise VirtualCADPlanError(f"{field} must be a finite number.") from exc
    if not math.isfinite(result):
        raise VirtualCADPlanError(f"{field} must be a finite number.")
    return result


def _point(value: Any, field: str) -> tuple[float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise VirtualCADPlanError(f"{field} must be a two-coordinate [x, y] point.")
    return _number(value[0], field + "[0]"), _number(value[1], field + "[1]")


def _wall_segments_with_openings(floor_plan: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Create unique wall segments with each validated door/window interval cut out."""
    normalized = validate_floor_plan(floor_plan)
    base_segments = build_floor_plan_wall_segments(normalized)
    rooms = {room["id"]: room for room in normalized["rooms"]}
    cuts_by_segment: dict[int, list[tuple[float, float, str, str]]] = {
        index: [] for index in range(len(base_segments))
    }

    for opening in normalized["openings"]:
        room = rooms[opening["room_id"]]
        rect = room["rect"]
        wall = opening["wall"]
        if wall in {"north", "south"}:
            coordinate = rect["y_mm"] + (rect["depth_mm"] if wall == "north" else 0.0)
            start = rect["x_mm"] + opening["offset_mm"]
            end = start + opening["width_mm"]
            orientation = "horizontal"
        else:
            coordinate = rect["x_mm"] + (rect["width_mm"] if wall == "east" else 0.0)
            start = rect["y_mm"] + opening["offset_mm"]
            end = start + opening["width_mm"]
            orientation = "vertical"

        matches = []
        for index, segment in enumerate(base_segments):
            a = segment["start_mm"]
            b = segment["end_mm"]
            if abs(a[0] - b[0]) <= 1e-6:
                segment_orientation = "vertical"
                fixed = a[0]
                low, high = sorted((a[1], b[1]))
            elif abs(a[1] - b[1]) <= 1e-6:
                segment_orientation = "horizontal"
                fixed = a[1]
                low, high = sorted((a[0], b[0]))
            else:
                continue
            if (
                segment_orientation == orientation
                and abs(fixed - coordinate) <= 1e-3
                and start >= low - 1e-3
                and end <= high + 1e-3
            ):
                matches.append(index)
        if len(matches) != 1:
            raise VirtualCADPlanError(
                f"Opening {opening['id']!r} does not resolve to exactly one generated wall "
                f"segment (matched {len(matches)}). Check its room, wall side and offset."
            )
        cuts_by_segment[matches[0]].append((start, end, opening["id"], opening["kind"]))

    result: list[dict[str, Any]] = []
    for index, segment in enumerate(base_segments):
        a = segment["start_mm"]
        b = segment["end_mm"]
        if abs(a[0] - b[0]) <= 1e-6:
            orientation = "vertical"
            fixed = a[0]
            low, high = sorted((a[1], b[1]))
        else:
            orientation = "horizontal"
            fixed = a[1]
            low, high = sorted((a[0], b[0]))
        cursor = low
        cuts = sorted(cuts_by_segment[index], key=lambda item: (item[0], item[1]))
        for cut_start, cut_end, opening_id, opening_kind in cuts:
            cut_start = max(low, cut_start)
            cut_end = min(high, cut_end)
            if cut_start > cursor + 1e-6:
                start_point, end_point = (
                    ([fixed, cursor], [fixed, cut_start])
                    if orientation == "vertical"
                    else ([cursor, fixed], [cut_start, fixed])
                )
                result.append({
                    "start_mm": start_point,
                    "end_mm": end_point,
                    "kind": segment["kind"],
                })
            cursor = max(cursor, cut_end)
        if high > cursor + 1e-6:
            start_point, end_point = (
                ([fixed, cursor], [fixed, high])
                if orientation == "vertical"
                else ([cursor, fixed], [high, fixed])
            )
            result.append({
                "start_mm": start_point,
                "end_mm": end_point,
                "kind": segment["kind"],
            })
    return result


def validate_plan(plan: Mapping[str, Any]) -> dict[str, Any]:
    """Validate a canonical, explicitly dimensioned 2D action plan."""
    if plan.get("schema_version") != SCHEMA_VERSION:
        raise VirtualCADPlanError(f"schema_version must be {SCHEMA_VERSION!r}.")
    drawing_id = str(plan.get("drawing_id") or "").strip()
    if not drawing_id:
        raise VirtualCADPlanError("drawing_id is required.")
    target_host = str(plan.get("target_host") or "").strip().lower()
    if target_host not in SUPPORTED_TARGET_HOSTS:
        raise VirtualCADPlanError(
            "target_host must be one of: " + ", ".join(sorted(SUPPORTED_TARGET_HOSTS))
        )
    if str(plan.get("units") or "").lower() != "mm":
        raise VirtualCADPlanError("This initial CPU backend requires explicit millimetre units.")
    actions = plan.get("actions")
    if not isinstance(actions, list) or not actions:
        raise VirtualCADPlanError("actions must be a non-empty list.")

    seen_ids: set[str] = set()
    validated: list[dict[str, Any]] = []
    for index, raw in enumerate(actions):
        prefix = f"actions[{index}]"
        if not isinstance(raw, Mapping):
            raise VirtualCADPlanError(f"{prefix} must be an object.")
        action = dict(raw)
        action_id = str(action.get("action_id") or "").strip()
        if not action_id or action_id in seen_ids:
            raise VirtualCADPlanError(f"{prefix}.action_id must be non-empty and unique.")
        seen_ids.add(action_id)
        operation = str(action.get("operation") or "").strip().lower()
        if operation not in SUPPORTED_OPERATIONS:
            raise VirtualCADPlanError(f"{prefix}.operation {operation!r} is unsupported.")
        layer = str(action.get("layer") or "0").strip()
        if not layer:
            raise VirtualCADPlanError(f"{prefix}.layer cannot be empty.")
        normalized: dict[str, Any] = {
            "action_id": action_id,
            "operation": operation,
            "layer": layer,
        }

        if operation == "line":
            start = _point(action.get("start"), prefix + ".start")
            end = _point(action.get("end"), prefix + ".end")
            if math.dist(start, end) <= 1e-9:
                raise VirtualCADPlanError(f"{prefix} line has zero length.")
            normalized.update(start=start, end=end)

        elif operation == "polyline":
            vertices = action.get("vertices")
            if not isinstance(vertices, list):
                raise VirtualCADPlanError(f"{prefix}.vertices must be a list.")
            points = [_point(point, f"{prefix}.vertices[{i}]") for i, point in enumerate(vertices)]
            closed = action.get("closed", False)
            if not isinstance(closed, bool):
                raise VirtualCADPlanError(f"{prefix}.closed must be boolean.")
            if len(points) < (3 if closed else 2):
                raise VirtualCADPlanError(f"{prefix} has too few vertices.")
            if len(set(points)) != len(points):
                raise VirtualCADPlanError(f"{prefix} contains duplicate vertices.")
            if closed:
                polygon = Polygon(points)
                if not polygon.is_valid or polygon.area <= 1e-6:
                    raise VirtualCADPlanError(
                        f"{prefix} closed polyline must form a valid, non-zero-area polygon."
                    )
            normalized.update(vertices=points, closed=closed)

        elif operation == "circle":
            center = _point(action.get("center"), prefix + ".center")
            radius = _number(action.get("radius"), prefix + ".radius")
            if radius <= 0:
                raise VirtualCADPlanError(f"{prefix}.radius must be greater than zero.")
            normalized.update(center=center, radius=radius)

        elif operation == "text":
            insert = _point(action.get("insert"), prefix + ".insert")
            value = str(action.get("value") or "").strip()
            height = _number(action.get("height", 250), prefix + ".height")
            if not value or height <= 0:
                raise VirtualCADPlanError(f"{prefix} requires non-empty text and positive height.")
            normalized.update(insert=insert, value=value, height=height)

        elif operation == "aligned_dimension":
            p1 = _point(action.get("p1"), prefix + ".p1")
            p2 = _point(action.get("p2"), prefix + ".p2")
            if math.dist(p1, p2) <= 1e-9:
                raise VirtualCADPlanError(f"{prefix} dimension has zero length.")
            distance = _number(action.get("offset", 500), prefix + ".offset")
            expected = action.get("expected_mm")
            tolerance = _number(action.get("tolerance_mm", 0.5), prefix + ".tolerance_mm")
            actual = math.dist(p1, p2)
            if expected is not None and abs(actual - _number(expected, prefix + ".expected_mm")) > tolerance:
                raise VirtualCADPlanError(
                    f"{prefix} expected dimension does not match geometry: "
                    f"measured {actual:.3f} mm."
                )
            normalized.update(p1=p1, p2=p2, offset=distance, measured_mm=actual)

        validated.append(normalized)

    normalized_plan = {
        "schema_version": SCHEMA_VERSION,
        "drawing_id": drawing_id,
        "target_host": target_host,
        "units": "mm",
        "actions": validated,
    }
    floor_plan = plan.get("floor_plan")
    if floor_plan is not None:
        try:
            normalized_plan["floor_plan"] = validate_floor_plan(floor_plan)
        except FloorPlanError as exc:
            raise VirtualCADPlanError(f"floor_plan is invalid: {exc}") from exc
    return normalized_plan


def execute_plan(plan: Mapping[str, Any], output_dir: Path) -> dict[str, Any]:
    """Execute the plan on CPU, export DXF, reopen it, and issue a virtual-only receipt."""
    normalized = validate_plan(plan)
    output_dir = Path(output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in normalized["drawing_id"])
    dxf_path = output_dir / f"{stem}.dxf"
    receipt_path = output_dir / f"{stem}.virtual_receipt.json"

    document = ezdxf.new("R2013", setup=True)
    document.units = units.MM
    modelspace = document.modelspace()
    layer_names = sorted({item["layer"] for item in normalized["actions"]})
    for layer_name in layer_names:
        if layer_name not in document.layers:
            document.layers.new(layer_name)
    entity_counts: Counter[str] = Counter()
    dimensional_checks: list[dict[str, Any]] = []

    for action in normalized["actions"]:
        operation = action["operation"]
        layer = action["layer"]
        if operation == "line":
            modelspace.add_line(action["start"], action["end"], dxfattribs={"layer": layer})
            entity_counts["LINE"] += 1
        elif operation == "polyline":
            modelspace.add_lwpolyline(
                action["vertices"], close=action["closed"], dxfattribs={"layer": layer}
            )
            entity_counts["LWPOLYLINE"] += 1
        elif operation == "circle":
            modelspace.add_circle(
                action["center"], action["radius"], dxfattribs={"layer": layer}
            )
            entity_counts["CIRCLE"] += 1
        elif operation == "text":
            modelspace.add_text(
                action["value"],
                dxfattribs={"layer": layer, "height": action["height"], "insert": action["insert"]},
            )
            entity_counts["TEXT"] += 1
        elif operation == "aligned_dimension":
            builder = modelspace.add_aligned_dim(
                p1=action["p1"],
                p2=action["p2"],
                distance=action["offset"],
                dimstyle="Standard",
                dxfattribs={"layer": layer},
            )
            builder.render()
            entity_counts["DIMENSION"] += 1
            dimensional_checks.append({
                "action_id": action["action_id"],
                "measured_mm": round(action["measured_mm"], 6),
                "expected_mm": action.get("expected_mm"),
                "status": "PASS",
            })

    floor_plan_report = None
    if normalized.get("floor_plan") is not None:
        floor_plan = normalized["floor_plan"]
        wall_geometry = _wall_segments_with_openings(floor_plan)
        for segment in wall_geometry:
            layer = "A-WALL-EXT" if segment["kind"] == "exterior" else "A-WALL-PART"
            modelspace.add_line(
                segment["start_mm"], segment["end_mm"],
                dxfattribs={"layer": layer},
            )
            entity_counts["LINE"] += 1
        floor_plan_report = {
            "status": "PASS_VIRTUAL_FLOORPLAN_GEOMETRY_ONLY",
            "room_count": len(floor_plan["rooms"]),
            "opening_count": len(floor_plan["openings"]),
            "wall_segment_count_after_opening_cuts": len(wall_geometry),
            "wall_segments_after_opening_cuts": wall_geometry,
            "openings": [
                {
                    "id": opening["id"],
                    "kind": opening["kind"],
                    "room_id": opening["room_id"],
                    "host_wall": opening["wall"],
                    "offset_mm": opening["offset_mm"],
                    "width_mm": opening["width_mm"],
                    "sill_height_mm": opening["sill_height_mm"],
                    "height_mm": opening["height_mm"],
                    "wall_gap_created": True,
                }
                for opening in floor_plan["openings"]
            ],
            "door_leaf_hinge_swing_clearance": "NOT_EVALUATED_BY_THIS_2D_CPU_BACKEND",
            "native_host_relationships": "NOT_EVALUATED_VIRTUAL_ONLY",
        }

    document.saveas(dxf_path)
    reopened = ezdxf.readfile(dxf_path)
    auditor = reopened.audit()
    if auditor.errors:
        raise RuntimeError(f"DXF audit found {len(auditor.errors)} error(s).")
    reopened_entities = list(reopened.modelspace())
    reopened_counts = Counter(entity.dxftype() for entity in reopened_entities)
    for entity_type, count in entity_counts.items():
        if reopened_counts[entity_type] != count:
            raise RuntimeError(
                f"DXF round-trip count mismatch for {entity_type}: "
                f"expected {count}, found {reopened_counts[entity_type]}."
            )

    source_reference_sha256 = plan.get("source_reference_sha256")
    if source_reference_sha256 is not None:
        source_reference_sha256 = str(source_reference_sha256).lower()
        if len(source_reference_sha256) != 64 or any(
            char not in "0123456789abcdef" for char in source_reference_sha256
        ):
            raise VirtualCADPlanError("source_reference_sha256 must be a valid SHA-256 digest.")

    receipt = {
        "schema_version": RECEIPT_SCHEMA,
        "record_id": normalized["drawing_id"],
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "evidence_class": "virtual_cpu_geometry_execution",
        "execution_backend": {
            "name": "ezdxf_cpu_geometry_backend",
            "ezdxf_version": ezdxf.__version__,
            "cpu_only": True,
        },
        "target_host": normalized["target_host"],
        "target_host_is_not_execution_host": True,
        "native_application_executed": False,
        "native_application_verified": False,
        "native_execution_receipt_present": False,
        "positive_phase3_native_training_eligible": False,
        "source_reference_sha256": source_reference_sha256,
        "action_plan_sha256": _sha256_bytes(_canonical_json(normalized)),
        "outputs": {
            "dxf_path": dxf_path.name,
            "dxf_sha256": _sha256_file(dxf_path),
            "dxf_round_trip_reopened": True,
        },
        "geometry_validation": {
            "status": "PASS_VIRTUAL_GEOMETRY_ONLY",
            "planned_actions": len(normalized["actions"]),
            "reopened_entity_count": len(reopened_entities),
            "entity_counts": dict(sorted(reopened_counts.items())),
            "dimensional_checks": dimensional_checks,
            "dxf_audit_errors": 0,
            "floor_plan": floor_plan_report,
        },
        "limitations": [
            "This backend does not launch or control any target CAD/BIM application.",
            "A DXF result is not a native DWG, RVT, FCStd, or BIMCraft project.",
            "No real toolbar, ribbon, workbench, MCP tool, native undo, or native save/reopen event is claimed.",
            "This receipt must not be converted into a positive native Phase 3 training trace.",
        ],
    }
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path, help="Canonical JSON action plan.")
    parser.add_argument("--output-dir", required=True, type=Path, help="Output directory.")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    receipt = execute_plan(plan, args.output_dir)
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
