#!/usr/bin/env python3
"""Start and inspect the bundled local NextAI llama.cpp multimodal runtime.

This helper never downloads a model, contacts a remote inference service, or
prevents NextCAD / Next BIM from opening when the optional AI package is absent.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

HOST = "127.0.0.1"
PORT = 8001
MODEL_ALIAS = "next3d-nextai"
MAX_STATUS_BYTES = 1_000_000
WAIT_SECONDS = 1.5
DEFAULT_CONTEXT_SIZE = 8192


def _runtime_dir(app_root: Path) -> Path:
    override = os.environ.get("NEXTAI_RUNTIME_DIR")
    return Path(override).expanduser().resolve() if override else app_root / "runtime" / "NextAI"


def _http_json(path: str, timeout: float = 0.4) -> dict | None:
    if path not in {"/health", "/v1/models"}:
        return None
    request = Request(
        f"http://{HOST}:{PORT}{path}",
        headers={"Accept": "application/json"},
        method="GET",
    )
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            raw = response.read(MAX_STATUS_BYTES + 1)
    except (OSError, URLError):
        return None
    if len(raw) > MAX_STATUS_BYTES:
        return None
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _server_model_ready() -> bool:
    health = _http_json("/health")
    if not health or str(health.get("status", "")).casefold() != "ok":
        return False
    models = _http_json("/v1/models")
    if not models or not isinstance(models.get("data"), list):
        return False
    return any(
        isinstance(item, dict)
        and str(item.get("id", "")).casefold() == MODEL_ALIAS.casefold()
        for item in models["data"]
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _resolve_model_files(runtime_dir: Path) -> tuple[Path, Path, dict]:
    manifest_path = runtime_dir / "nextai-model-manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"NextAI model manifest is missing: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("product") != "Next3D NextAI":
        raise RuntimeError("The local model manifest is not a Next3D NextAI package.")
    if int(manifest.get("optimizer_steps", 0)) != 6000:
        raise RuntimeError("The local NextAI package does not carry the verified 6,000-step checkpoint receipt.")
    if manifest.get("evaluation", {}).get("status") != "PARTIAL_HELDOUT_DIAGNOSTIC_COMPLETE":
        raise RuntimeError("The local NextAI package has not passed its held-out candidate evaluation.")
    total_bytes = int(manifest.get("total_gguf_bytes", 0))
    if total_bytes <= 0 or total_bytes > 1_500_000_000:
        raise RuntimeError("The local NextAI GGUF artifacts exceed the 1.5 GB release ceiling.")
    if manifest.get("language_model_quantization") != "Q4_K_M":
        raise RuntimeError("NextAI language model must be Q4_K_M before packaging.")
    if manifest.get("vision_projector_quantization") != "Q8_0":
        raise RuntimeError("NextAI vision projector must be Q8_0 before packaging.")
    entries = manifest.get("files")
    if not isinstance(entries, list):
        raise RuntimeError("NextAI model manifest has no file inventory.")
    main_entry = next((item for item in entries if item.get("kind") == "language_model"), None)
    vision_entry = next((item for item in entries if item.get("kind") == "vision_projector"), None)
    if not main_entry or not vision_entry:
        raise RuntimeError("NextAI package needs both language-model and vision-projector files.")
    files = []
    for entry in (main_entry, vision_entry):
        rel = Path(str(entry.get("file", "")))
        if rel.is_absolute() or ".." in rel.parts:
            raise RuntimeError("NextAI model manifest contains an unsafe relative model path.")
        path = runtime_dir / rel
        if not path.is_file():
            raise FileNotFoundError(f"NextAI model file is missing: {path}")
        if path.stat().st_size != int(entry.get("size_bytes", -1)):
            raise RuntimeError(f"NextAI model file size does not match its manifest: {path.name}")
        expected_hash = str(entry.get("sha256", "")).lower()
        if expected_hash and _sha256(path) != expected_hash:
            raise RuntimeError(f"NextAI model SHA-256 does not match its manifest: {path.name}")
        if path.stat().st_size > int(manifest.get("total_gguf_bytes", 0)):
            raise RuntimeError(f"NextAI model file exceeds the package total: {path.name}")
        with path.open("rb") as handle:
            if handle.read(4) != b"GGUF":
                raise RuntimeError(f"NextAI model file is not a valid GGUF container: {path.name}")
        files.append(path)
    return files[0], files[1], manifest


def _find_server_binary(runtime_dir: Path) -> Path:
    override = os.environ.get("NEXT3D_LLAMA_SERVER")
    if override:
        binary = Path(override).expanduser().resolve()
        if binary.is_file():
            return binary
        raise FileNotFoundError(f"NEXT3D_LLAMA_SERVER does not exist: {binary}")
    names = ("llama-server.exe", "llama-server") if os.name == "nt" else ("llama-server", "llama-server.exe")
    candidates = [runtime_dir / "bin" / name for name in names]
    candidates += [runtime_dir / name for name in names]
    for candidate in candidates:
        if candidate.is_file() and (os.name == "nt" or os.access(candidate, os.X_OK)):
            return candidate.resolve()
    raise FileNotFoundError("The bundled llama-server executable is not installed in runtime/NextAI/bin.")


def ensure_nextai_runtime(app_root: str | Path, wait_seconds: float = WAIT_SECONDS) -> dict:
    """Start the local server if its packaged model is present; never blocks app launch."""
    app_root = Path(app_root).resolve()
    runtime_dir = _runtime_dir(app_root)
    if _server_model_ready():
        return {
            "state": "ready",
            "endpoint": f"http://{HOST}:{PORT}/v1/chat/completions",
            "model": MODEL_ALIAS,
            "message": "Local NextAI model is ready.",
        }
    try:
        model_path, mmproj_path, manifest = _resolve_model_files(runtime_dir)
        server = _find_server_binary(runtime_dir)
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        return {
            "state": "not-installed",
            "endpoint": f"http://{HOST}:{PORT}/v1/chat/completions",
            "model": MODEL_ALIAS,
            "message": f"NextAI is not installed yet: {exc}",
        }

    state_dir = runtime_dir / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    log_path = state_dir / "llama-server.log"
    pid_path = state_dir / "llama-server.pid"
    if pid_path.is_file():
        try:
            pid = int(pid_path.read_text(encoding="utf-8").strip())
            os.kill(pid, 0)
            return {
                "state": "starting",
                "endpoint": f"http://{HOST}:{PORT}/v1/chat/completions",
                "model": MODEL_ALIAS,
                "message": "The local NextAI model server is still starting.",
            }
        except (OSError, ValueError, ProcessLookupError):
            pid_path.unlink(missing_ok=True)

    try:
        gpu_layers = int(os.environ.get("NEXTAI_N_GPU_LAYERS", "99"))
    except ValueError as exc:
        return {
            "state": "failed",
            "endpoint": f"http://{HOST}:{PORT}/v1/chat/completions",
            "model": MODEL_ALIAS,
            "message": "NEXTAI_N_GPU_LAYERS must be a non-negative integer.",
        }
    if gpu_layers < 0 or gpu_layers > 999:
        return {
            "state": "failed",
            "endpoint": f"http://{HOST}:{PORT}/v1/chat/completions",
            "model": MODEL_ALIAS,
            "message": "NEXTAI_N_GPU_LAYERS must be between 0 and 999.",
        }
    command = [
        str(server),
        "--model", str(model_path),
        "--mmproj", str(mmproj_path),
        "--alias", MODEL_ALIAS,
        "--host", HOST,
        "--port", str(PORT),
        "--jinja",
        "--ctx-size", str(DEFAULT_CONTEXT_SIZE),
        "--threads", str(max(1, min(os.cpu_count() or 4, 8))),
        "--threads-batch", str(max(1, min(os.cpu_count() or 4, 8))),
        "--timeout", "1800",
        "--n-gpu-layers", str(gpu_layers),
    ]
    log_handle = log_path.open("ab")
    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    try:
        process = subprocess.Popen(
            command,
            cwd=str(runtime_dir),
            stdin=subprocess.DEVNULL,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            close_fds=os.name != "nt",
            start_new_session=os.name != "nt",
            creationflags=creationflags,
            env={**os.environ, "LLAMA_ARG_HOST": HOST, "LLAMA_ARG_PORT": str(PORT)},
        )
        pid_path.write_text(str(process.pid), encoding="utf-8")
    except OSError as exc:
        log_handle.close()
        return {
            "state": "failed",
            "endpoint": f"http://{HOST}:{PORT}/v1/chat/completions",
            "model": MODEL_ALIAS,
            "message": f"Could not start the local NextAI server: {exc}",
        }

    # Keep application startup responsive. Native workspaces poll /health later.
    deadline = time.monotonic() + max(0.0, wait_seconds)
    while time.monotonic() < deadline:
        if _server_model_ready():
            return {
                "state": "ready",
                "endpoint": f"http://{HOST}:{PORT}/v1/chat/completions",
                "model": MODEL_ALIAS,
                "message": "Local NextAI model is ready.",
            }
        if process.poll() is not None:
            pid_path.unlink(missing_ok=True)
            return {
                "state": "failed",
                "endpoint": f"http://{HOST}:{PORT}/v1/chat/completions",
                "model": MODEL_ALIAS,
                "message": f"NextAI server exited with code {process.returncode}. See {log_path}.",
            }
        time.sleep(0.1)
    return {
        "state": "starting",
        "endpoint": f"http://{HOST}:{PORT}/v1/chat/completions",
        "model": MODEL_ALIAS,
        "message": "The local NextAI model server is starting. The engineering application will open without waiting for it.",
    }
