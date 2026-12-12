#!/usr/bin/env python3
"""Install a verified NextAI GGUF candidate and platform-matched llama-server.

The script packages a model candidate only after its 3,000-step receipt, held-out
diagnostic, Q4_K_M language GGUF, Q8_0 vision projector, hashes and size limit pass.
It never downloads model files or training data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import tempfile
from pathlib import Path
from typing import Any

MAX_MODEL_BYTES = 1_500_000_000
MODEL_ALIAS = "next3d-nextai"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def safe_relative(value: str) -> Path:
    path = Path(value)
    if not value or path.is_absolute() or ".." in path.parts:
        raise ValueError(f"Unsafe model file path in manifest: {value!r}")
    return path


def validate_model_dir(model_dir: Path) -> tuple[dict[str, Any], list[tuple[Path, Path]]]:
    manifest_path = model_dir / "nextai-model-manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"NextAI model manifest is missing: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("product") != "Next3D NextAI":
        raise RuntimeError("Model candidate is not labelled Next3D NextAI.")
    if int(manifest.get("optimizer_steps", 0)) != 3000:
        raise RuntimeError("Model candidate does not prove 3,000 cumulative optimizer steps.")
    if manifest.get("evaluation", {}).get("status") != "PARTIAL_HELDOUT_DIAGNOSTIC_COMPLETE":
        raise RuntimeError("Held-out base-versus-candidate evaluation is not complete.")
    if manifest.get("language_model_quantization") != "Q4_K_M":
        raise RuntimeError("The release language model must be quantized Q4_K_M.")
    if manifest.get("vision_projector_quantization") != "Q8_0":
        raise RuntimeError("The release vision projector must be quantized Q8_0.")
    if manifest.get("training_checkpoint_is_not_shipped") is not True:
        raise RuntimeError("Training checkpoint must not be included in the runtime package.")
    if manifest.get("training_corpus_is_not_shipped") is not True:
        raise RuntimeError("Training corpus must not be included in the runtime package.")
    total_bytes = int(manifest.get("total_gguf_bytes", 0))
    if total_bytes <= 0 or total_bytes > MAX_MODEL_BYTES:
        raise RuntimeError(f"GGUF model artifacts exceed the 1.5 GB ceiling or have no size: {total_bytes}")

    entries = manifest.get("files")
    if not isinstance(entries, list) or not entries:
        raise RuntimeError("Model candidate has no GGUF file inventory.")
    source_files: list[tuple[Path, Path]] = []
    kinds = set()
    summed = 0
    for entry in entries:
        relative = safe_relative(str(entry.get("file", "")))
        source = model_dir / relative
        if not source.is_file():
            raise FileNotFoundError(f"Candidate model file is missing: {source}")
        size = source.stat().st_size
        if size != int(entry.get("size_bytes", -1)):
            raise RuntimeError(f"Size mismatch in candidate file: {relative}")
        digest = str(entry.get("sha256", "")).lower()
        if not digest or sha256(source) != digest:
            raise RuntimeError(f"SHA-256 mismatch or missing digest for candidate file: {relative}")
        with source.open("rb") as handle:
            if handle.read(4) != b"GGUF":
                raise RuntimeError(f"Candidate model file is not GGUF: {relative}")
        kind = str(entry.get("kind", ""))
        if kind not in {"language_model", "vision_projector"}:
            raise RuntimeError(f"Unknown GGUF file kind: {kind}")
        kinds.add(kind)
        summed += size
        source_files.append((source, relative))
    if kinds != {"language_model", "vision_projector"}:
        raise RuntimeError("Both language-model and vision-projector GGUF files are required.")
    if summed != total_bytes:
        raise RuntimeError(f"Manifest total {total_bytes} does not match file sum {summed}.")
    if manifest.get("runtime", {}).get("model_alias") not in (None, MODEL_ALIAS):
        raise RuntimeError("Candidate model alias does not match the Next3D runtime.")
    return manifest, source_files


def install(
    model_dir: Path,
    server_binary: Path,
    destination: Path,
    support_dir: Path | None = None,
) -> dict[str, Any]:
    model_dir = model_dir.resolve()
    server_binary = server_binary.resolve()
    destination = destination.resolve()
    if not server_binary.is_file():
        raise FileNotFoundError(f"llama-server binary not found: {server_binary}")
    manifest, files = validate_model_dir(model_dir)
    if support_dir is not None and not support_dir.is_dir():
        raise FileNotFoundError(f"llama-server support directory not found: {support_dir}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="nextai-runtime-stage-", dir=destination.parent) as temp:
        stage = Path(temp) / "NextAI"
        stage.mkdir(parents=True)
        for source, relative in files:
            target = stage / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)

        binary_name = "llama-server.exe" if os.name == "nt" else "llama-server"
        binary_target = stage / "bin" / binary_name
        binary_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(server_binary, binary_target)
        if os.name != "nt":
            binary_target.chmod(binary_target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

        support_count = 0
        if support_dir is not None:
            for source in support_dir.rglob("*"):
                if not source.is_file():
                    continue
                relative = source.relative_to(support_dir)
                target = stage / "bin" / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
                support_count += 1

        packaged_manifest = dict(manifest)
        packaged_manifest.setdefault("product", "Next3D NextAI")
        packaged_manifest["runtime"] = {
            "server": "llama.cpp",
            "endpoint": "http://127.0.0.1:8001/v1/chat/completions",
            "health_endpoint": "http://127.0.0.1:8001/health",
            "model_alias": MODEL_ALIAS,
            "bind_host": "127.0.0.1",
            "port": 8001,
            "cloud_fallback": False,
            "api_key_required": False,
        }
        (stage / "nextai-model-manifest.json").write_text(
            json.dumps(packaged_manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        package_receipt = {
            "product": "Next3D NextAI",
            "model_alias": MODEL_ALIAS,
            "optimizer_steps": 3000,
            "total_gguf_bytes": int(manifest["total_gguf_bytes"]),
            "server_binary": str(binary_target.relative_to(stage)),
            "server_sha256": sha256(binary_target),
            "support_file_count": support_count,
            "files": [
                {
                    "file": str(relative),
                    "size_bytes": source.stat().st_size,
                    "sha256": sha256(source),
                }
                for source, relative in files
            ],
        }
        (stage / "runtime-package-receipt.json").write_text(
            json.dumps(package_receipt, indent=2) + "\n", encoding="utf-8"
        )

        # Verify the stage is launchable before atomically replacing an older package.
        staged_binary = stage / "bin" / binary_name
        if not staged_binary.is_file() or not os.access(staged_binary, os.X_OK) and os.name != "nt":
            raise RuntimeError("Staged llama-server is not executable.")
        for source, relative in files:
            if not (stage / relative).is_file():
                raise RuntimeError(f"Staged GGUF file is missing: {relative}")
        backup = destination.with_name(destination.name + ".previous")
        if backup.exists():
            shutil.rmtree(backup)
        if destination.exists():
            destination.replace(backup)
        try:
            stage.replace(destination)
        except Exception:
            if backup.exists() and not destination.exists():
                backup.replace(destination)
            raise
        if backup.exists():
            shutil.rmtree(backup)

    return package_receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--server-binary", type=Path, required=True)
    parser.add_argument("--support-dir", type=Path)
    parser.add_argument("--destination", type=Path, default=Path("runtime/NextAI"))
    args = parser.parse_args()
    print(json.dumps(install(args.model_dir, args.server_binary, args.destination, args.support_dir), indent=2))
    print("NEXTAI_RUNTIME_INSTALL=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
