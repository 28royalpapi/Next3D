"""Runner for the pinned native building core used by NextAI."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
CRATE = ROOT / "crates" / "nextai-building-engine" / "Cargo.toml"
UPSTREAM = "3b9bf5909f8050e6b27e9fcf20a055e72b00fecb"


class NativeBuildingEngineError(RuntimeError):
    pass


def _command() -> list[str]:
    configured = os.environ.get("NEXTAI_BUILDING_ENGINE")
    if configured:
        return [configured]
    executable = "nextai-building-engine.exe" if os.name == "nt" else "nextai-building-engine"
    candidates = [
        ROOT / "dist" / "building-engine" / executable,
        ROOT / "crates" / "nextai-building-engine" / "target" / "release" / executable,
        ROOT / "target" / "release" / executable,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return [str(candidate)]
    cargo = shutil.which("cargo")
    if cargo and CRATE.is_file():
        # Developer/CI fallback. Production installers should ship the pinned
        # release binary so end users do not need Rust or a compiler.
        return [cargo, "run", "--quiet", "--release", "--manifest-path", str(CRATE)]
    raise NativeBuildingEngineError(
        "The pinned NextAI building-engine executable is not installed. "
        "Build and package crates/nextai-building-engine for this platform."
    )


def build_native_building_model(
    building_model: Mapping[str, Any],
    mep_package: Mapping[str, Any] | None = None,
    *,
    timeout_seconds: int = 240,
) -> dict[str, Any]:
    if not isinstance(building_model, Mapping):
        raise NativeBuildingEngineError("building_model must be an object.")
    upstream_dir = ROOT / "research" / "vendor" / "3d-new-era-ai"
    if not upstream_dir.is_dir():
        raise NativeBuildingEngineError("Pinned 3D New Era building core submodule is not checked out.")
    payload = {"building_model": dict(building_model)}
    if mep_package is not None:
        payload["mep_package"] = dict(mep_package)
    try:
        result = subprocess.run(
            _command(),
            input=json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout_seconds,
            cwd=str(ROOT),
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise NativeBuildingEngineError(f"Native building engine could not run: {exc}") from exc
    if result.returncode != 0:
        message = (result.stderr or result.stdout or "No diagnostic returned.").strip()
        raise NativeBuildingEngineError(f"Native building engine rejected the package: {message[-5000:]}")
    try:
        output = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise NativeBuildingEngineError("Native building engine returned malformed JSON.") from exc
    if output.get("engine") != "NextAI Building Engine" or output.get("upstream_revision") != UPSTREAM:
        raise NativeBuildingEngineError("Native building engine output is not from the pinned upstream revision.")
    checks = output.get("checks", {})
    level_checks = checks.get("levels", [])
    if len(level_checks) != len(building_model.get("levels", [])):
        raise NativeBuildingEngineError("Native building engine did not return a receipt for every level.")
    if len(level_checks) > 1:
        for index, check in enumerate(level_checks[1:], start=2):
            if check.get("derived_stair_openings", 0) < 1:
                raise NativeBuildingEngineError(f"Upper level {index} has no derived stair opening.")
    output["source_contract"] = "NextAI millimetre building model"
    output["release_status"] = "native_core_generated_not_yet_hosted_in_cad_bim_application"
    return output
