#!/usr/bin/env python3
"""Install the completed NextAI candidate from a downloaded Actions artifact.

This consumes an already-produced compact model bundle. It never starts Kaggle,
training, model fine-tuning, or a remote inference service.
"""
from __future__ import annotations

import argparse
import json
import sys
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from install_nextai_runtime import install  # noqa: E402

BUNDLE_NAME = "nextai-step6000-q4-k-m-q8-projector.tar.gz"
MANIFEST_NAME = "nextai-model/nextai-model-manifest.json"


def locate_bundle(root: Path) -> Path:
    matches = sorted(root.rglob(BUNDLE_NAME))
    if len(matches) != 1:
        raise RuntimeError(
            f"Expected exactly one {BUNDLE_NAME} under {root}; found {len(matches)}."
        )
    return matches[0]


def safe_extract_model_bundle(bundle: Path, destination: Path) -> Path:
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(bundle, "r:gz") as archive:
        members = archive.getmembers()
        names = {member.name for member in members}
        if MANIFEST_NAME not in names:
            raise RuntimeError(f"Model archive is missing {MANIFEST_NAME}.")
        for member in members:
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts:
                raise RuntimeError(f"Unsafe path in model archive: {member.name}")
            if member.issym() or member.islnk() or not (member.isdir() or member.isfile()):
                raise RuntimeError(f"Unsupported archive entry: {member.name}")
        archive.extractall(destination, members=members, filter="data")

    model_dir = destination / "nextai-model"
    manifest_path = model_dir / "nextai-model-manifest.json"
    if not manifest_path.is_file():
        raise RuntimeError("Extracted model manifest is missing.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("optimizer_steps") != 6000:
        raise RuntimeError("The model bundle does not identify the completed 6,000-step candidate.")
    if manifest.get("evaluation", {}).get("status") != "PARTIAL_HELDOUT_DIAGNOSTIC_COMPLETE":
        raise RuntimeError("The model bundle does not contain the recorded held-out diagnostic.")
    if manifest.get("language_model_quantization") != "Q4_K_M":
        raise RuntimeError("The language model is not Q4_K_M.")
    if manifest.get("vision_projector_quantization") != "Q8_0":
        raise RuntimeError("The vision projector is not Q8_0.")
    entries = manifest.get("files")
    if not isinstance(entries, list) or not entries:
        raise RuntimeError("The 6,000-step export has no GGUF file inventory.")
    summed_bytes = sum(int(item.get("size_bytes", -1)) for item in entries)
    total_bytes = int(manifest.get("total_gguf_bytes", 0))
    if summed_bytes != total_bytes:
        raise RuntimeError("The 6,000-step export byte count does not match its file inventory.")
    if total_bytes <= 0 or total_bytes > 1_500_000_000:
        raise RuntimeError(f"The 6,000-step export exceeds the 1.5 GB model limit: {total_bytes} bytes.")
    if {item.get("kind") for item in entries} != {"language_model", "vision_projector"}:
        raise RuntimeError("The 6,000-step export must contain both language-model and vision-projector GGUF files.")
    return model_dir


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-root", type=Path, required=True,
                        help="Directory containing the extracted GitHub Actions artifact.")
    parser.add_argument("--server-binary", type=Path, required=True,
                        help="Platform-matched, locally built llama-server executable.")
    parser.add_argument("--destination", type=Path, default=ROOT / "runtime" / "NextAI")
    parser.add_argument("--report", type=Path, default=ROOT / "artifacts" / "nextai-runtime-package.json")
    args = parser.parse_args()

    artifact_root = args.artifact_root.resolve()
    server_binary = args.server_binary.resolve()
    if not artifact_root.is_dir():
        raise FileNotFoundError(f"Artifact directory does not exist: {artifact_root}")
    if not server_binary.is_file():
        raise FileNotFoundError(f"llama-server executable does not exist: {server_binary}")

    bundle = locate_bundle(artifact_root)
    with tempfile.TemporaryDirectory(prefix="nextai-candidate-") as temp:
        model_dir = safe_extract_model_bundle(bundle, Path(temp))
        receipt = install(model_dir, server_binary, args.destination.resolve())

    report = {
        "result": "PASS",
        "source_bundle": str(bundle),
        "destination": str(args.destination.resolve()),
        "model_alias": receipt["model_alias"],
        "optimizer_steps": receipt["optimizer_steps"],
        "total_gguf_bytes": receipt["total_gguf_bytes"],
        "server_binary": receipt["server_binary"],
        "server_sha256": receipt["server_sha256"],
        "files": receipt["files"],
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print("NEXTAI_RUNTIME_PACKAGE=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
