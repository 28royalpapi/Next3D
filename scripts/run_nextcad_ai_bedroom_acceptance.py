#!/usr/bin/env python3
"""Launch the actual local NextAI model inside a disposable FreeCAD bedroom test."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def stop_started_runtime(runtime_dir: Path) -> None:
    pid_path = runtime_dir / "state" / "llama-server.pid"
    if not pid_path.is_file():
        return
    try:
        pid = int(pid_path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        pid_path.unlink(missing_ok=True)
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        try:
            os.kill(pid, 15)
        except ProcessLookupError:
            pass
    pid_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", required=True, help="Built FreeCAD/NextCAD GUI executable")
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts" / "nextai-freecad-bedroom-acceptance.json")
    parser.add_argument("--timeout-seconds", type=int, default=1800)
    parser.add_argument("--runtime-dir", type=Path, default=ROOT / "runtime" / "NextAI")
    parser.add_argument("--keep-runtime", action="store_true", help="Do not stop a runtime started by this test")
    args = parser.parse_args()
    if args.timeout_seconds < 60:
        parser.error("--timeout-seconds must be at least 60")

    executable = Path(args.executable)
    if not executable.is_absolute():
        executable = (Path.cwd() / executable).resolve()
    if not executable.is_file():
        raise FileNotFoundError(f"FreeCAD executable not found: {executable}")

    runtime_dir = args.runtime_dir.expanduser().resolve()
    manifest_path = runtime_dir / "nextai-model-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if int(manifest.get("optimizer_steps", 0)) != 6000:
        raise RuntimeError("This virtual CAD test requires the verified 6,000-step NextAI package.")
    if manifest.get("runtime", {}).get("model_alias") != "next3d-nextai":
        raise RuntimeError("The installed local package does not expose the NextAI model alias.")
    if manifest.get("runtime", {}).get("cloud_fallback") is not False:
        raise RuntimeError("The runtime must explicitly disable remote/cloud fallback.")

    os.environ["NEXTAI_RUNTIME_DIR"] = str(runtime_dir)
    os.environ["NEXTAI_N_GPU_LAYERS"] = "0"
    sys.path.insert(0, str(ROOT / "apps" / "Next3DLauncher"))
    import nextai_runtime

    was_ready = nextai_runtime._server_model_ready()
    started_by_test = not was_ready
    status = nextai_runtime.ensure_nextai_runtime(ROOT, wait_seconds=1.0)
    deadline = time.monotonic() + args.timeout_seconds
    while time.monotonic() < deadline and not nextai_runtime._server_model_ready():
        if status.get("state") in {"not-installed", "failed"}:
            raise RuntimeError(status.get("message", "The local NextAI runtime could not start."))
        time.sleep(1.0)
    if not nextai_runtime._server_model_ready():
        raise TimeoutError("The local NextAI model did not become ready before the FreeCAD test timeout.")

    output = args.output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    project = output.with_suffix(".FCStd")
    macro = ROOT / "training" / "nextai" / "nextcad_bedroom_virtual_acceptance.FCMacro"
    if not macro.is_file():
        raise FileNotFoundError(f"FreeCAD bedroom acceptance macro not found: {macro}")
    for path in (output, project):
        path.unlink(missing_ok=True)

    env = os.environ.copy()
    env["NEXTAI_RUNTIME_DIR"] = str(runtime_dir)
    env["NEXTAI_N_GPU_LAYERS"] = "0"
    env["NEXTAI_REQUEST_TIMEOUT_SECONDS"] = "900"
    env["NEXTAI_MAX_RESPONSE_TOKENS"] = "2048"
    env["NEXT3D_HOME"] = str(ROOT)
    env["NEXT3D_NEXTCAD_AI_MODULE_PATH"] = str(
        ROOT / "upstream" / "FreeCAD" / "src" / "Mod" / "NextAI"
    )
    env["NEXT3D_NEXTCAD_AI_BEDROOM_REPORT"] = str(output)
    env["NEXT3D_NEXTCAD_AI_BEDROOM_PROJECT"] = str(project)

    log_path = output.with_suffix(".launcher.log")
    try:
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                [str(executable), str(macro)],
                cwd=str(ROOT),
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                end = time.monotonic() + args.timeout_seconds
                report = None
                while time.monotonic() < end:
                    if output.is_file() and output.stat().st_size:
                        try:
                            candidate = json.loads(output.read_text(encoding="utf-8"))
                        except (OSError, ValueError):
                            candidate = None
                        if isinstance(candidate, dict):
                            report = candidate
                            break
                    code = process.poll()
                    if code is not None:
                        raise RuntimeError(
                            f"FreeCAD exited before writing the acceptance report (code {code}); see {log_path}"
                        )
                    time.sleep(1.0)
                if report is None:
                    raise TimeoutError(f"FreeCAD model-driven bedroom acceptance timed out; see {log_path}")
                if report.get("status") != "PASS":
                    raise RuntimeError(
                        "The actual NextAI model did not complete the native bedroom task:\n"
                        + json.dumps(report, indent=2, ensure_ascii=False)
                        + f"\nFreeCAD log: {log_path}"
                    )
                if not project.is_file() or project.stat().st_size == 0:
                    raise RuntimeError("FreeCAD did not save its bedroom FCStd document.")
                print(
                    "NEXTAI_FREECAD_BEDROOM_ACCEPTANCE_PASS "
                    + json.dumps({
                        "model_steps": 6000,
                        "native_objects": report.get("measurements", {}).get("native_object_count"),
                        "walls": report.get("measurements", {}).get("native_wall_count"),
                        "part_boxes": report.get("measurements", {}).get("editable_part_box_count"),
                        "project": str(project),
                        "report": str(output),
                    })
                )
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)
    finally:
        if started_by_test and not args.keep_runtime:
            stop_started_runtime(runtime_dir)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"NEXTAI_FREECAD_BEDROOM_ACCEPTANCE_FAIL: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
