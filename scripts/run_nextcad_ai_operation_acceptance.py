#!/usr/bin/env python3
"""Run model-generated native CAD acceptance in FreeCADCmd without opening the GUI."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def validate_freecadcmd_executable(value: str | Path) -> Path:
    executable = Path(value)
    if not executable.is_absolute():
        executable = (Path.cwd() / executable).resolve()
    if not executable.is_file():
        raise FileNotFoundError(f"FreeCAD command-line executable not found: {executable}")
    if "freecadcmd" not in executable.name.casefold():
        raise ValueError(
            "This controlled acceptance only permits FreeCADCmd (headless native document engine). "
            "The GUI executable is intentionally rejected."
        )
    return executable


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
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    else:
        try:
            os.kill(pid, 15)
        except ProcessLookupError:
            pass
    pid_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", required=True, help="Path to FreeCADCmd.exe; GUI executables are rejected.")
    parser.add_argument("--output", type=Path,
                        default=ROOT / "artifacts" / "nextai-freecad-native-operation-acceptance.json")
    parser.add_argument("--timeout-seconds", type=int, default=1800)
    parser.add_argument("--runtime-dir", type=Path, default=ROOT / "runtime" / "NextAI")
    parser.add_argument("--keep-runtime", action="store_true")
    args = parser.parse_args()
    if args.timeout_seconds < 60:
        parser.error("--timeout-seconds must be at least 60")

    executable = validate_freecadcmd_executable(args.executable)

    runtime_dir = args.runtime_dir.expanduser().resolve()
    manifest_path = runtime_dir / "nextai-model-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if int(manifest.get("optimizer_steps", 0)) != 6000:
        raise RuntimeError("This operation suite requires the verified 6,000-step NextAI model.")
    if manifest.get("runtime", {}).get("model_alias") != "next3d-nextai":
        raise RuntimeError("The local runtime does not expose the NextAI model alias.")
    if manifest.get("runtime", {}).get("cloud_fallback") is not False:
        raise RuntimeError("Remote/cloud fallback must be disabled for this test.")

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
            raise RuntimeError(status.get("message", "The local NextAI model could not be started."))
        time.sleep(1)
    if not nextai_runtime._server_model_ready():
        raise TimeoutError("Local NextAI did not become ready.")

    output = args.output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.unlink(missing_ok=True)
    macro = ROOT / "training" / "nextai" / "nextcad_native_operation_acceptance.FCMacro"
    if not macro.is_file():
        raise FileNotFoundError(f"Native FreeCAD operation macro missing: {macro}")
    env = os.environ.copy()
    env["NEXTAI_RUNTIME_DIR"] = str(runtime_dir)
    env["NEXTAI_N_GPU_LAYERS"] = "0"
    env["NEXTAI_REQUEST_TIMEOUT_SECONDS"] = "900"
    env["NEXTAI_MAX_RESPONSE_TOKENS"] = "2048"
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["NEXT3D_HOME"] = str(ROOT)
    env["NEXT3D_NEXTCAD_AI_MODULE_PATH"] = str(
        ROOT / "upstream" / "FreeCAD" / "src" / "Mod" / "NextAI"
    )
    env["NEXT3D_NEXTCAD_AI_OPERATIONS_REPORT"] = str(output)

    log_path = output.with_suffix(".launcher.log")
    try:
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen([str(executable), str(macro)], cwd=str(ROOT),
                                       env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                deadline = time.monotonic() + args.timeout_seconds
                report = None
                while time.monotonic() < deadline:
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
                        raise RuntimeError(f"FreeCAD exited before writing its report (code {code}); see {log_path}")
                    time.sleep(1)
                if report is None:
                    raise TimeoutError(f"FreeCAD operation suite timed out; see {log_path}")
                summary = report.get("summary", {})
                if report.get("status") != "PASS" or summary.get("failed") != 0:
                    raise RuntimeError("Model-generated FreeCAD operation suite failed:\n"
                                       + json.dumps(report, indent=2, ensure_ascii=False)
                                       + f"\nFreeCAD log: {log_path}")
                if summary.get("passed") != 5:
                    raise RuntimeError("Expected five separate native operation tests, got "
                                       + str(summary.get("passed")))
                print("NEXTAI_FREECAD_OPERATION_ACCEPTANCE_PASS " + json.dumps({
                    "model_steps": 6000, "passed": summary.get("passed"),
                    "failed": summary.get("failed"), "report": str(output)
                }))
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
        print(f"NEXTAI_FREECAD_OPERATION_ACCEPTANCE_FAIL: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
