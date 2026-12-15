"""Production adapter for the pinned deterministic PlanScript room-layout solver."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Mapping, Sequence

from architectural_workflow import create_plan_intent
from floorplan_contract import FloorPlanError, validate_floor_plan

ROOT = Path(__file__).resolve().parents[2]
BRIDGE = ROOT / "scripts" / "nextai_planscript_bridge.mjs"
PINNED_REVISION = "6b0a0c08ec4e58ac8001681833fd03546cd144ab"


class PlanScriptIntegrationError(RuntimeError):
    """PlanScript is unavailable or could not produce validated geometry."""


def solve_architectural_plan(
    *,
    building_name: str,
    footprint_width_mm: float,
    footprint_depth_mm: float,
    room_program: Sequence[Mapping[str, Any]],
    front_edge: str = "south",
    preferred_layout: str = "traditional",
    include_stairwell: bool = False,
    stair_preferred_zone: str = "center",
    profiles: Sequence[str] = ("traditional", "mirrored", "open"),
    timeout_seconds: int = 120,
) -> dict[str, Any]:
    """Generate validated layout options from requirements, not LLM coordinates."""
    node = os.environ.get("NEXTAI_NODE_EXECUTABLE") or shutil.which("node")
    if not node:
        raise PlanScriptIntegrationError(
            "Node.js was not found. Install the pinned Node.js runtime to use the PlanScript layout engine."
        )
    if not BRIDGE.is_file():
        raise PlanScriptIntegrationError(f"PlanScript bridge is missing: {BRIDGE}")
    solver_entry = ROOT / "research" / "vendor" / "planscript" / "dist" / "index.js"
    if not solver_entry.is_file():
        raise PlanScriptIntegrationError(
            "The pinned PlanScript dependency has not been built. Run python scripts/build_nextai_planscript.py to apply the audited corridor fallback and build it."
        )

    try:
        intent = create_plan_intent(
            footprint_width_mm=footprint_width_mm,
            footprint_depth_mm=footprint_depth_mm,
            room_program=list(room_program),
            front_edge=front_edge,
            preferred_layout=preferred_layout,
            include_stairwell=include_stairwell,
            stair_preferred_zone=stair_preferred_zone,
        )
        payload = json.dumps(
            {"building_name": building_name, "intent": intent, "profiles": list(profiles)},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        result = subprocess.run(
            [node, str(BRIDGE)],
            input=payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout_seconds,
            cwd=str(ROOT),
            check=False,
        )
    except (ValueError, TypeError, OSError, subprocess.TimeoutExpired) as exc:
        raise PlanScriptIntegrationError(f"PlanScript invocation failed: {exc}") from exc

    if result.returncode != 0:
        diagnostic = (result.stderr or result.stdout or "No diagnostic was returned.").strip()
        raise PlanScriptIntegrationError(f"PlanScript failed to solve the architectural brief: {diagnostic[-4000:]}")
    try:
        response = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise PlanScriptIntegrationError("PlanScript returned invalid JSON.") from exc

    if response.get("engine_revision") != PINNED_REVISION or response.get("result") != "VALIDATED_2D_LAYOUT_PROPOSALS":
        raise PlanScriptIntegrationError("PlanScript output did not pass the pinned-engine result contract.")

    alternatives = response.get("alternatives")
    if not isinstance(alternatives, list) or not alternatives:
        raise PlanScriptIntegrationError("PlanScript returned no usable layout alternatives.")
    checked = []
    for alternative in alternatives:
        if not isinstance(alternative, Mapping):
            continue
        plan = {
            "schema_version": "1.0.0",
            "units": "mm",
            "building_name": building_name,
            "building_type": "residential",
            "storey_name": "Ground Floor",
            "envelope": {
                "width_mm": float(footprint_width_mm),
                "depth_mm": float(footprint_depth_mm),
            },
            "wall_height_mm": 3000,
            "wall_thickness_mm": 200,
            "rooms": alternative.get("rooms"),
            "openings": alternative.get("openings", []),
            "design_status": "proposed",
        }
        try:
            validated = validate_floor_plan(plan)
        except FloorPlanError as exc:
            raise PlanScriptIntegrationError(
                f"PlanScript alternative '{alternative.get('profile')}' failed the shared millimetre contract: {exc}"
            ) from exc
        checked.append({
            **dict(alternative),
            "floor_plan": validated,
            "approval_required": True,
            "native_application_execution": "not_performed",
        })
    if not checked:
        raise PlanScriptIntegrationError("PlanScript alternatives failed the NextAI floor-plan contract.")
    return {
        "schema_version": "1.0.0",
        "engine": "PlanScript",
        "engine_revision": PINNED_REVISION,
        "source_of_truth": "confirmed room programme and footprint",
        "dimensions": "millimetres",
        "alternatives": checked,
        "failed_profiles": response.get("failed_profiles", []),
        "approval_required": True,
    }
