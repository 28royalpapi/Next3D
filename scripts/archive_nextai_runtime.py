#!/usr/bin/env python3
"""Create a portable NextAI runtime tarball while excluding transient process state.

The tar format preserves POSIX executable permissions for llama-server. GitHub's
ZIP artifact transport does not reliably preserve those permissions, so consumers
must download the ZIP and unpack this inner tarball.
"""
from __future__ import annotations

import argparse
import json
import shutil
import tarfile
import tempfile
from pathlib import Path


def archive_runtime(source: Path, output: Path) -> dict:
    source = source.resolve()
    output = output.resolve()
    manifest = source / "nextai-model-manifest.json"
    receipt = source / "runtime-package-receipt.json"
    binary_candidates = [source / "bin" / "llama-server", source / "bin" / "llama-server.exe"]
    binary = next((p for p in binary_candidates if p.is_file()), None)
    if not manifest.is_file() or not receipt.is_file() or binary is None:
        raise FileNotFoundError("NextAI runtime is incomplete: model manifest, package receipt or llama-server is missing.")

    manifest_data = json.loads(manifest.read_text(encoding="utf-8"))
    if manifest_data.get("product") != "Next3D NextAI":
        raise RuntimeError("Runtime manifest does not identify Next3D NextAI.")
    if int(manifest_data.get("optimizer_steps", 0)) != 3000:
        raise RuntimeError("Runtime manifest does not carry the completed 3,000-step training receipt.")
    if manifest_data.get("evaluation", {}).get("status") != "PARTIAL_HELDOUT_DIAGNOSTIC_COMPLETE":
        raise RuntimeError("Runtime manifest does not carry the completed held-out diagnostic receipt.")

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="nextai-runtime-archive-") as temp:
        staged = Path(temp) / "NextAI"
        shutil.copytree(
            source,
            staged,
            ignore=shutil.ignore_patterns("state", "*.pid", "*.log", "*.lock", "__pycache__"),
        )
        staged_binary = next((p for p in (staged / "bin" / "llama-server", staged / "bin" / "llama-server.exe") if p.is_file()), None)
        if staged_binary is None:
            raise RuntimeError("llama-server was not copied into the clean package.")
        if staged_binary.name != "llama-server.exe":
            staged_binary.chmod(staged_binary.stat().st_mode | 0o111)
        with tarfile.open(output, "w:gz") as archive:
            archive.add(staged, arcname="NextAI", recursive=True)
        with tarfile.open(output, "r:gz") as archive:
            names = archive.getnames()
            if any("/state/" in name or name.endswith((".pid", ".log", ".lock")) for name in names):
                raise RuntimeError("Runtime archive unexpectedly contains transient process state.")
            binary_entry = next((m for m in archive.getmembers() if m.name.endswith("/bin/" + staged_binary.name)), None)
            if binary_entry is None:
                raise RuntimeError("Runtime archive is missing llama-server.")
            if staged_binary.name != "llama-server.exe" and not (binary_entry.mode & 0o111):
                raise RuntimeError("Runtime archive did not preserve executable permission bits.")
    return {
        "result": "PASS",
        "archive": str(output),
        "archive_bytes": output.stat().st_size,
        "server_binary": binary.name,
        "transient_state_excluded": True,
        "posix_executable_mode_preserved": binary.name == "llama-server.exe" or bool(binary.stat().st_mode & 0o111),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("runtime/NextAI"))
    parser.add_argument("--output", type=Path, default=Path("artifacts/nextai-runtime-bundle.tar.gz"))
    args = parser.parse_args()
    receipt = archive_runtime(args.source, args.output)
    print(json.dumps(receipt, indent=2))
    print("NEXTAI_RUNTIME_ARCHIVE=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
