#!/usr/bin/env python3
"""Prepare a verified NextAI parent LoRA adapter dataset from a Kaggle output bundle.

The script extracts only adapter files and the matching Trainer state. It never
publishes the training corpus, optimizer state or full-precision model weights.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tarfile
from pathlib import Path, PurePosixPath
from typing import Any


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def json_from_archive(archive: tarfile.TarFile, name: str) -> dict[str, Any]:
    stream = archive.extractfile(name)
    if stream is None:
        raise FileNotFoundError(f"Bundle member missing: {name}")
    value = json.load(stream)
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object in {name}")
    return value


def copy_safe_member(archive: tarfile.TarFile, member: tarfile.TarInfo, root: Path) -> Path:
    pure = PurePosixPath(member.name)
    if pure.is_absolute() or ".." in pure.parts:
        raise ValueError(f"Unsafe tar member path: {member.name}")
    destination = root.joinpath(*pure.parts)
    resolved_root = root.resolve()
    resolved_destination = destination.resolve()
    if resolved_root not in resolved_destination.parents and resolved_root != resolved_destination:
        raise ValueError(f"Tar member escapes output directory: {member.name}")
    if member.isdir():
        destination.mkdir(parents=True, exist_ok=True)
        return destination
    if not member.isfile():
        raise ValueError(f"Unsupported archive member type: {member.name}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    source = archive.extractfile(member)
    if source is None:
        raise FileNotFoundError(f"Cannot read tar member: {member.name}")
    with source, destination.open("wb") as handle:
        shutil.copyfileobj(source, handle)
    return destination


def prepare(download_dir: Path, expected_steps: int, output_dir: Path) -> dict[str, Any]:
    download_dir = download_dir.resolve()
    output_dir = output_dir.resolve()
    if expected_steps not in (6000, 12000):
        raise ValueError("Only verified 6,000- or 12,000-step parents are accepted.")
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True)
    receipts = sorted(download_dir.rglob("kaggle_execution_receipt.json"))
    bundles = sorted(download_dir.rglob("nextai-training-output.tar.gz"))
    if len(receipts) != 1 or len(bundles) != 1:
        raise RuntimeError(
            "EXPECTED_ONE_KAGGLE_RECEIPT_AND_BUNDLE: "
            f"receipts={len(receipts)}, bundles={len(bundles)}"
        )
    receipt = json.loads(receipts[0].read_text(encoding="utf-8"))
    expected_status = f"TRAINED_{expected_steps}_STEPS"
    if receipt.get("status") != expected_status:
        raise RuntimeError(f"PARENT_RECEIPT_STATUS_MISMATCH: {receipt.get('status')}")
    if int(receipt.get("actual_optimizer_steps", 0)) != expected_steps:
        raise RuntimeError("PARENT_RECEIPT_STEP_COUNT_MISMATCH")
    if not receipt.get("gpu_name") or receipt.get("hugging_face_upload") is not False:
        raise RuntimeError("PARENT_GPU_OR_PRIVATE_UPLOAD_EVIDENCE_MISSING")

    bundle = bundles[0]
    temporary = output_dir / "_extracted"
    temporary.mkdir()
    adapter_prefix = "nextai-training-output/adapter/"
    checkpoint_prefix = f"nextai-training-output/checkpoints/checkpoint-{expected_steps}/"
    checkpoint_state_name = checkpoint_prefix + "trainer_state.json"
    checkpoint_weight_name = checkpoint_prefix + "adapter_model.safetensors"

    with tarfile.open(bundle, "r:gz") as archive:
        members = archive.getmembers()
        names = {member.name for member in members}
        required = {
            "nextai-training-output/training_result.json",
            "nextai-training-output/compute_manifest.json",
            "nextai-training-output/training_config.json",
            checkpoint_state_name,
            checkpoint_weight_name,
        }
        missing = sorted(required - names)
        if missing:
            raise RuntimeError("PARENT_BUNDLE_MISSING_MEMBERS: " + ", ".join(missing))
        training_result = json_from_archive(archive, "nextai-training-output/training_result.json")
        compute = json_from_archive(archive, "nextai-training-output/compute_manifest.json")
        config = json_from_archive(archive, "nextai-training-output/training_config.json")
        state = json_from_archive(archive, checkpoint_state_name)
        if int(training_result.get("global_step", 0)) != expected_steps:
            raise RuntimeError("PARENT_BUNDLE_TRAINING_RESULT_STEP_MISMATCH")
        if int(state.get("global_step", 0)) != expected_steps:
            raise RuntimeError("PARENT_BUNDLE_CHECKPOINT_STEP_MISMATCH")
        if not compute.get("cuda_available") or not compute.get("gpu_name"):
            raise RuntimeError("PARENT_BUNDLE_CUDA_EVIDENCE_MISSING")
        if int(config.get("lora_rank", 0)) not in (0, 16):
            raise RuntimeError("PARENT_BUNDLE_LORA_RANK_UNEXPECTED")
        adapter_dir = temporary / "adapter"
        for member in members:
            if member.name.startswith(adapter_prefix) and member.isfile():
                relative = PurePosixPath(member.name).relative_to(PurePosixPath(adapter_prefix))
                # Only adapter and processor/config assets are retained, never training state.
                destination = adapter_dir.joinpath(*relative.parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                source = archive.extractfile(member)
                if source is None:
                    raise FileNotFoundError(f"Cannot read adapter bundle member: {member.name}")
                with source, destination.open("wb") as handle:
                    shutil.copyfileobj(source, handle)
        config_path = adapter_dir / "adapter_config.json"
        if not config_path.is_file():
            raise RuntimeError("PARENT_ADAPTER_CONFIG_MISSING")
        checkpoint_weight = temporary / "checkpoint-adapter.safetensors"
        member_by_name = {member.name: member for member in members}
        copy_safe_member(archive, member_by_name[checkpoint_weight_name], temporary)
        extracted_checkpoint_weight = temporary / checkpoint_weight_name
        if not extracted_checkpoint_weight.is_file():
            raise RuntimeError("PARENT_CHECKPOINT_ADAPTER_WEIGHTS_MISSING")
        # Pair the exact latest checkpoint weights with its matching trainer state.
        final_adapter_weights = adapter_dir / "adapter_model.safetensors"
        shutil.copy2(extracted_checkpoint_weight, final_adapter_weights)
        trainer_state_path = adapter_dir / "trainer_state.json"
        copy_safe_member(archive, member_by_name[checkpoint_state_name], temporary)
        shutil.copy2(temporary / checkpoint_state_name, trainer_state_path)

    adapter_config = json.loads((adapter_dir / "adapter_config.json").read_text(encoding="utf-8"))
    base_model = str(adapter_config.get("base_model_name_or_path") or "")
    base_leaf = base_model.rstrip("/").split("/")[-1].lower()
    for suffix in ("-bnb-4bit", "-instruct"):
        if base_leaf.endswith(suffix):
            base_leaf = base_leaf[:-len(suffix)]
    if base_leaf != "qwen3.5-0.8b":
        raise RuntimeError(f"PARENT_MODEL_FAMILY_MISMATCH: {base_model}")
    if int(adapter_config.get("r", 0)) != 16:
        raise RuntimeError(f"PARENT_ADAPTER_RANK_MISMATCH: {adapter_config.get('r')}")

    metadata = {
        "status": "VERIFIED",
        "parent_optimizer_steps": expected_steps,
        "parent_model": base_model,
        "lora_rank": int(adapter_config["r"]),
        "parent_kernel_receipt": receipt,
        "parent_training_config": config,
        "parent_training_result": training_result,
        "parent_compute_manifest": compute,
        "adapter_config_sha256": digest(adapter_dir / "adapter_config.json"),
        "adapter_weights_sha256": digest(final_adapter_weights),
        "adapter_weights_bytes": final_adapter_weights.stat().st_size,
        "trainer_state_sha256": digest(trainer_state_path),
        "optimizer_state_reused": False,
        "training_corpus_included": False,
        "optimizer_files_included": False,
        "merged_full_precision_weights_included": False,
    }
    (output_dir / "parent-metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    # Kaggle's dataset CLI skips nested folders in --dir-mode skip mode.
    # Place the adapter files at the dataset root so every required file is uploaded
    # individually and the training notebook can discover them recursively.
    for adapter_file in sorted(adapter_dir.iterdir()):
        if not adapter_file.is_file():
            raise RuntimeError(f"UNEXPECTED_NESTED_PARENT_ADAPTER_FILE: {adapter_file}")
        destination = output_dir / adapter_file.name
        if destination.exists():
            raise RuntimeError(f"PARENT_DATASET_ROOT_COLLISION: {destination.name}")
        shutil.move(str(adapter_file), str(destination))
    shutil.rmtree(temporary, ignore_errors=True)
    return metadata


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download-dir", type=Path, required=True)
    parser.add_argument("--expected-steps", type=int, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    result = prepare(args.download_dir, args.expected_steps, args.output_dir)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
