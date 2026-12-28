#!/usr/bin/env python3
"""Install a verified NextAI GGUF candidate and platform-matched llama-server.

The script packages a model candidate only after its 6,000-step receipt, held-out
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
    if int(manifest.get("optimizer_steps", 0)) != 6000:
        raise RuntimeError("Model candidate does not prove 6,000 cumulative optimizer steps.")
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
            "optimizer_steps": 6000,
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



def validate_runtime_package(package_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Verify a complete, already-built local runtime package before installation."""
    package_dir = package_dir.resolve()
    if not package_dir.is_dir():
        raise FileNotFoundError(f"NextAI runtime package directory not found: {package_dir}")
    for item in package_dir.rglob("*"):
        if item.is_symlink():
            raise RuntimeError(f"Symbolic links are not permitted in a NextAI package: {item}")
    manifest_path = package_dir / "nextai-model-manifest.json"
    receipt_path = package_dir / "runtime-package-receipt.json"
    if not manifest_path.is_file() or not receipt_path.is_file():
        raise FileNotFoundError("Runtime package needs both nextai-model-manifest.json and runtime-package-receipt.json.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))

    if manifest.get("product") != "Next3D NextAI" or receipt.get("product") != "Next3D NextAI":
        raise RuntimeError("The supplied folder is not a Next3D NextAI runtime package.")
    if int(manifest.get("optimizer_steps", 0)) != 6000 or int(receipt.get("optimizer_steps", 0)) != 6000:
        raise RuntimeError("The runtime package does not prove the completed 6,000-step model.")
    if manifest.get("evaluation", {}).get("status") != "PARTIAL_HELDOUT_DIAGNOSTIC_COMPLETE":
        raise RuntimeError("The 6,000-step candidate has not completed its held-out evaluation.")
    if manifest.get("language_model_quantization") != "Q4_K_M":
        raise RuntimeError("The packaged language model must be Q4_K_M.")
    if manifest.get("vision_projector_quantization") != "Q8_0":
        raise RuntimeError("The packaged vision projector must be Q8_0.")
    if manifest.get("training_checkpoint_is_not_shipped") is not True:
        raise RuntimeError("The runtime package must not contain the training checkpoint.")
    if manifest.get("training_corpus_is_not_shipped") is not True:
        raise RuntimeError("The runtime package must not contain the training corpus.")

    runtime = manifest.get("runtime")
    if not isinstance(runtime, dict):
        raise RuntimeError("The package manifest is missing local runtime settings.")
    expected_runtime = {
        "model_alias": MODEL_ALIAS,
        "endpoint": "http://127.0.0.1:8001/v1/chat/completions",
        "health_endpoint": "http://127.0.0.1:8001/health",
        "bind_host": "127.0.0.1",
        "port": 8001,
        "cloud_fallback": False,
        "api_key_required": False,
    }
    for key, expected in expected_runtime.items():
        if runtime.get(key) != expected:
            raise RuntimeError(f"Runtime setting {key!r} must equal {expected!r}; got {runtime.get(key)!r}.")
    if receipt.get("model_alias") != MODEL_ALIAS:
        raise RuntimeError("Runtime package receipt uses a different model alias.")
    if receipt.get("total_gguf_bytes") != manifest.get("total_gguf_bytes"):
        raise RuntimeError("Runtime package receipt and model manifest disagree about GGUF package size.")

    entries = manifest.get("files")
    receipt_entries = receipt.get("files")
    if not isinstance(entries, list) or not entries or not isinstance(receipt_entries, list):
        raise RuntimeError("The runtime package has no model file inventory.")
    expected_receipt = {
        (str(item.get("file")), int(item.get("size_bytes", -1)), str(item.get("sha256", "")).lower())
        for item in entries
    }
    actual_receipt = {
        (str(item.get("file")), int(item.get("size_bytes", -1)), str(item.get("sha256", "")).lower())
        for item in receipt_entries
    }
    if actual_receipt != expected_receipt:
        raise RuntimeError("The package receipt model inventory does not match the manifest.")

    total = 0
    kinds = set()
    for item in entries:
        relative = safe_relative(str(item.get("file", "")))
        model_file = package_dir / relative
        if not model_file.is_file():
            raise FileNotFoundError(f"Packaged GGUF file is missing: {relative}")
        size = model_file.stat().st_size
        if size != int(item.get("size_bytes", -1)):
            raise RuntimeError(f"Packaged GGUF file size mismatch: {relative}")
        digest = str(item.get("sha256", "")).lower()
        if not digest or sha256(model_file) != digest:
            raise RuntimeError(f"Packaged GGUF file hash mismatch: {relative}")
        with model_file.open("rb") as handle:
            if handle.read(4) != b"GGUF":
                raise RuntimeError(f"Packaged model file is not GGUF: {relative}")
        kind = str(item.get("kind", ""))
        if kind not in {"language_model", "vision_projector"}:
            raise RuntimeError(f"Unknown packaged GGUF kind: {kind}")
        kinds.add(kind)
        total += size
    if kinds != {"language_model", "vision_projector"}:
        raise RuntimeError("The runtime package needs both the language model and vision projector.")
    if total != int(manifest.get("total_gguf_bytes", 0)) or total > MAX_MODEL_BYTES:
        raise RuntimeError("GGUF file inventory exceeds the declared package size or 1.5 GB limit.")

    server_relative = safe_relative(str(receipt.get("server_binary", "")))
    if server_relative.parts[0] != "bin":
        raise RuntimeError("The local inference server must be packaged under bin/.")
    server = package_dir / server_relative
    expected_name = "llama-server.exe" if os.name == "nt" else "llama-server"
    if server.name != expected_name:
        raise RuntimeError(f"Package server must be {expected_name} for this operating system.")
    if not server.is_file():
        raise FileNotFoundError(f"Packaged llama-server binary is missing: {server_relative}")
    if sha256(server) != str(receipt.get("server_sha256", "")).lower():
        raise RuntimeError("Packaged llama-server SHA-256 does not match its receipt.")
    if os.name != "nt" and not os.access(server, os.X_OK):
        raise RuntimeError("Packaged llama-server is not executable.")
    return manifest, receipt


def install_runtime_package(
    runtime_package_dir: Path,
    destination: Path,
) -> dict[str, Any]:
    """Place a verified prebuilt runtime artifact into Next3D/runtime/NextAI.

    This path consumes the Windows/Linux/macOS artifact already produced by CI.
    It does not retrain, download model weights, or contact a remote inference API.
    """
    source = runtime_package_dir.expanduser().resolve()
    destination = destination.expanduser().resolve()
    manifest, receipt = validate_runtime_package(source)
    destination.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="nextai-runtime-package-stage-", dir=destination.parent) as temp:
        stage = Path(temp) / "NextAI"
        shutil.copytree(source, stage, symlinks=False)
        staged_manifest, staged_receipt = validate_runtime_package(stage)
        if staged_manifest.get("optimizer_steps") != 6000 or staged_receipt.get("optimizer_steps") != 6000:
            raise RuntimeError("Staged runtime package changed while it was being copied.")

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

    return {
        "product": "Next3D NextAI",
        "destination": str(destination),
        "model_alias": MODEL_ALIAS,
        "optimizer_steps": 6000,
        "cloud_fallback": False,
        "total_gguf_bytes": int(manifest["total_gguf_bytes"]),
        "server_binary": receipt["server_binary"],
        "installed": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--runtime-package",
        type=Path,
        help="Install an already-built runtime package extracted from the nextai-runtime-Windows Actions artifact.",
    )
    mode.add_argument(
        "--model-dir",
        type=Path,
        help="Build a runtime package from an extracted GGUF candidate directory.",
    )
    parser.add_argument("--server-binary", type=Path)
    parser.add_argument("--support-dir", type=Path)
    parser.add_argument("--destination", type=Path, default=Path("runtime/NextAI"))
    args = parser.parse_args()
    if args.runtime_package is not None:
        if args.server_binary is not None or args.support_dir is not None:
            parser.error("--server-binary and --support-dir cannot be used with --runtime-package.")
        receipt = install_runtime_package(args.runtime_package, args.destination)
        print(json.dumps(receipt, indent=2))
        print("NEXTAI_RUNTIME_PACKAGE_INSTALL=PASS")
        return 0
    if args.server_binary is None:
        parser.error("--server-binary is required when --model-dir is used.")
    print(json.dumps(install(args.model_dir, args.server_binary, args.destination, args.support_dir), indent=2))
    print("NEXTAI_RUNTIME_INSTALL=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
