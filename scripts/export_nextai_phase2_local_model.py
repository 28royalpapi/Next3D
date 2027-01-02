#!/usr/bin/env python3
"""Recover and optionally export the hash-verified Phase 2 multimodal NextAI adapter.

This is an export-only operation: it does not retrain the model, download the dataset,
ship optimizer state, or claim that the Phase 2 student is release-ready.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

BASE_MODEL = "Qwen/Qwen3.5-0.8B"
ARTIFACT_ID = 17927949245
WORKFLOW_RUN_ID = 51989513087
ARTIFACT_SHA256 = "241bb6598f5f67f370da7bbdba6f8cfbaa2ad004a0fd3626cf88cbdaa5c9c0d6"
ADAPTER_SHA256 = "3c4631b2a3fc7f1b4760c17bff5717baf88db976e12816b295b6177d343f6b74"
ADAPTER_CONFIG_SHA256 = "50b81cafc1ded836085dfa11bd19c9cad99ffd5263dc7fa063508e7ab58e8734"
PHASE1_ADAPTER_WEIGHTS_SHA256 = "ddfc498ee1b900c7e585c5cef9db8f2006471052d07eebeee642f81acd20a971"
OUTPUT_PREFIX = "phase2-kernel-output/nextai-four-host-operator-resume-5200/training-output/"
ADAPTER_PREFIX = OUTPUT_PREFIX + "adapter/"
MAX_MODEL_BYTES = 1_500_000_000
TRAINING_CONFIG_SHA256 = "acb32f1afe0db9862720fd6def0fe614c96ebe451b54602645f4309c0b280227"
PHASE2_RESUME_CONFIG_SHA256 = "7bb4425a33615dca87ff4cf9608a2002033f92582a6bf1abe1105beab9f4e441"
RESUME_RECEIPT_SHA256 = "8cbdea49245a0f560dddeb0af2aaca00d14de614e7f8c2d4f90a4ce1cdcaa037"
TRAINING_RESULT_SHA256 = "b24cfb09ddec656df8621eb2a5236480f0faa315fa9ce44a14534769b4040e2a"
ADAPTER_FILE_SHA256 = {
    "adapter_config.json": ADAPTER_CONFIG_SHA256,
    "adapter_model.safetensors": ADAPTER_SHA256,
    "chat_template.jinja": "273d8e0e683b885071fb17e08d71e5f2a5ddfb5309756181681de4f5a1822d80",
    "tokenizer.json": "06b9509352d2af50381ab2247e083b80d32d5c0aba91c272ca9ff729b6a0e523",
    "tokenizer_config.json": "a27c2005b0a17cfdfddaa59ef7aef683100544c3602ab42f56bdd2c89e871175",
    "processor_config.json": "bfbc24af59a3e73a9cd0653b8d4ae758dfaec4e3e6c15dfb1c6c8ee8d5683c85",
}


ADAPTER_FILES = {
    "README.md",
    "adapter_config.json",
    "adapter_model.safetensors",
    "chat_template.jinja",
    "tokenizer.json",
    "tokenizer_config.json",
    "processor_config.json",
}


class ExportGateError(RuntimeError):
    """Raised when the recovered adapter or its provenance fails a release gate."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _read_json(archive: zipfile.ZipFile, member: str) -> dict[str, Any]:
    try:
        value = json.loads(archive.read(member).decode("utf-8"))
    except (KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ExportGateError(f"Required JSON evidence is missing or invalid: {member}") from exc
    if not isinstance(value, dict):
        raise ExportGateError(f"Evidence must be a JSON object: {member}")
    return value


def _unique_member(names: list[str], suffix: str) -> str:
    matches = [name for name in names if name.endswith(suffix)]
    if len(matches) != 1:
        raise ExportGateError(
            f"Expected exactly one archive member ending in {suffix!r}; found {len(matches)}."
        )
    return matches[0]


def validate_phase2_evidence(
    adapter_config: dict[str, Any],
    training_result: dict[str, Any],
    training_config: dict[str, Any],
    resume_receipt: dict[str, Any],
) -> None:
    """Validate the Phase 2 lineage and the complete multimodal LoRA path."""
    if adapter_config.get("base_model_name_or_path") != BASE_MODEL:
        raise ExportGateError("The adapter does not target the pinned Qwen3.5-0.8B base model.")
    if adapter_config.get("peft_type") != "LORA" or int(adapter_config.get("r", 0)) != 16:
        raise ExportGateError("Expected the Phase 2 rank-16 LoRA adapter.")
    target_modules = str(adapter_config.get("target_modules", "")).lower()
    if "vision" not in target_modules or "language" not in target_modules:
        raise ExportGateError("The adapter must preserve both vision and language LoRA targets.")

    if training_result.get("phase") != "operator_phase2":
        raise ExportGateError("Training result is not the Phase 2 operator run.")
    if training_result.get("base_model") != BASE_MODEL:
        raise ExportGateError("Training result base model does not match the pinned model.")
    if int(training_result.get("phase1_optimizer_steps", 0)) != 6000:
        raise ExportGateError("Phase 1 lineage must contribute exactly 6,000 optimizer steps.")
    if int(training_result.get("phase2_optimizer_steps_completed", 0)) != 10000:
        raise ExportGateError("The Phase 2 final adapter must be at global step 10,000.")
    if int(training_result.get("global_step", 0)) != 10000:
        raise ExportGateError("The final adapter is not from Phase 2 global step 10,000.")
    if int(training_result.get("cumulative_optimizer_steps_completed", 0)) != 16000:
        raise ExportGateError("Cumulative Phase 1 + Phase 2 lineage must equal 16,000 steps.")
    if training_result.get("phase2_resume_optimizer_state_restored") is not True:
        raise ExportGateError("Phase 2 optimizer/scheduler/RNG/scaler resume evidence is missing.")
    if training_result.get("vision_encoder_lora_adapted") is not True or training_result.get("vision_encoder_weights_frozen") is not False:
        raise ExportGateError("Phase 2 did not record trainable vision LoRA weights.")
    if training_result.get("test_set_used_for_training") is not False:
        raise ExportGateError("Held-out test data must not be used for gradient updates.")
    if training_result.get("data_integrity", {}).get("status") != "PASS":
        raise ExportGateError("Phase 2 split-integrity evidence did not pass.")
    if (
        int(training_result.get("train_records", 0)) != 11454
        or int(training_result.get("validation_records", 0)) != 1667
        or int(training_result.get("held_out_test_records", 0)) != 1572
    ):
        raise ExportGateError("The Phase 2 train/validation/held-out split counts do not match provenance.")
    splits = training_result.get("data_integrity", {}).get("splits", {})
    if {
        "train": int(splits.get("train", {}).get("records", 0)),
        "validation": int(splits.get("validation", {}).get("records", 0)),
        "test": int(splits.get("test", {}).get("records", 0)),
    } != {"train": 11454, "validation": 1667, "test": 1572}:
        raise ExportGateError("Phase 2 split-integrity record counts are incomplete or inconsistent.")

    fingerprint = training_config.get("initial_adapter_fingerprint") or {}
    if training_config.get("phase") != "operator_phase2":
        raise ExportGateError("The saved training config is not the Phase 2 continuation.")
    if int(training_config.get("phase2_optimizer_steps_target", 0)) != 10000:
        raise ExportGateError("The saved training config did not target 10,000 Phase 2 steps.")
    if int(training_config.get("cumulative_optimizer_step_target", 0)) != 16000:
        raise ExportGateError("The saved training config has an incorrect cumulative step target.")
    if training_config.get("base_model") != BASE_MODEL:
        raise ExportGateError("Training config base model does not match the pinned model.")
    if fingerprint.get("base_model_name_or_path") != BASE_MODEL:
        raise ExportGateError("Phase 1 adapter fingerprint points to a different base model.")
    if fingerprint.get("adapter_config_sha256") != ADAPTER_CONFIG_SHA256:
        raise ExportGateError("Phase 1 adapter configuration fingerprint is not the pinned lineage.")
    if fingerprint.get("adapter_weights_sha256") != PHASE1_ADAPTER_WEIGHTS_SHA256:
        raise ExportGateError("Phase 1 adapter weights fingerprint is not the pinned lineage.")
    result_fingerprint = training_result.get("initial_adapter_fingerprint") or {}
    if result_fingerprint != fingerprint:
        raise ExportGateError("Training result and saved config disagree about the Phase 1 starting adapter.")

    if resume_receipt.get("status") != "PASS":
        raise ExportGateError("The Phase 2 resume receipt is not PASS.")
    if resume_receipt.get("resume_training_completed") is not True:
        raise ExportGateError("The Phase 2 resume receipt does not confirm completed training.")
    if resume_receipt.get("phase2_optimizer_scheduler_rng_scaler_state_restored") is not True:
        raise ExportGateError("The Phase 2 resume receipt does not prove restored training state.")
    if int(resume_receipt.get("phase2_checkpoint_step_restored", 0)) != 5200:
        raise ExportGateError("Expected the verified Phase 2 recovery point at step 5,200.")
    if int(resume_receipt.get("phase2_global_step_completed", 0)) != 10000:
        raise ExportGateError("The Phase 2 resume receipt does not end at step 10,000.")
    if int(resume_receipt.get("cumulative_step_target", 0)) != 16000:
        raise ExportGateError("The resume receipt cumulative step target is not 16,000.")
    if resume_receipt.get("training_config_sha256") != PHASE2_RESUME_CONFIG_SHA256:
        raise ExportGateError("The Phase 2 resume-config fingerprint does not match its pinned receipt.")

    # These metrics were not computed after the recovered training run. A low
    # aggregate validation loss is not a replacement for per-domain or held-out tests.
    if training_result.get("validation_metrics_by_domain", {}).get("status") != "PENDING_POST_TRAINING_EVALUATION":
        raise ExportGateError("Unexpected Phase 2 per-domain validation state; review the source evidence.")
    if training_result.get("held_out_test_metrics_by_domain", {}).get("status") != "PENDING_POST_TRAINING":
        raise ExportGateError("Unexpected Phase 2 held-out test state; review the source evidence.")


def verify_and_extract(artifact_zip: Path, output_dir: Path) -> dict[str, Any]:
    artifact_zip = artifact_zip.expanduser().resolve()
    output_dir = output_dir.expanduser().resolve()
    if not artifact_zip.is_file():
        raise FileNotFoundError(f"Phase 2 GitHub Actions artifact ZIP not found: {artifact_zip}")
    actual_artifact_sha = sha256_file(artifact_zip)
    if actual_artifact_sha != ARTIFACT_SHA256:
        raise ExportGateError(
            "GitHub Actions artifact SHA-256 mismatch. "
            f"Expected {ARTIFACT_SHA256}; received {actual_artifact_sha}."
        )
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"Output directory must be empty: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(artifact_zip, "r") as archive:
        names = archive.namelist()
        required = {
            "training-output/training_result.json": _unique_member(names, OUTPUT_PREFIX + "training_result.json"),
            "training-output/training_config.json": _unique_member(names, OUTPUT_PREFIX + "training_config.json"),
            "training-output/phase2-resume-receipt.json": _unique_member(names, OUTPUT_PREFIX + "phase2-resume-receipt.json"),
            "adapter/adapter_config.json": _unique_member(names, ADAPTER_PREFIX + "adapter_config.json"),
            "adapter/adapter_model.safetensors": _unique_member(names, ADAPTER_PREFIX + "adapter_model.safetensors"),
            "checkpoint-10000/adapter_config.json": _unique_member(
                names, OUTPUT_PREFIX + "checkpoints/checkpoint-10000/adapter_config.json"
            ),
            "checkpoint-10000/adapter_model.safetensors": _unique_member(
                names, OUTPUT_PREFIX + "checkpoints/checkpoint-10000/adapter_model.safetensors"
            ),
        }
        result_bytes = archive.read(required["training-output/training_result.json"])
        config_evidence_bytes = archive.read(required["training-output/training_config.json"])
        receipt_bytes = archive.read(required["training-output/phase2-resume-receipt.json"])
        if sha256_bytes(result_bytes) != TRAINING_RESULT_SHA256:
            raise ExportGateError("The saved Phase 2 training_result.json SHA-256 does not match provenance.")
        if sha256_bytes(config_evidence_bytes) != TRAINING_CONFIG_SHA256:
            raise ExportGateError("The final Phase 2 training_config.json SHA-256 does not match provenance.")
        if sha256_bytes(receipt_bytes) != RESUME_RECEIPT_SHA256:
            raise ExportGateError("The Phase 2 resume receipt SHA-256 does not match provenance.")

        training_result = json.loads(result_bytes.decode("utf-8"))
        training_config = json.loads(config_evidence_bytes.decode("utf-8"))
        resume_receipt = json.loads(receipt_bytes.decode("utf-8"))
        adapter_config = _read_json(archive, required["adapter/adapter_config.json"])

        config_bytes = archive.read(required["adapter/adapter_config.json"])
        weights_bytes = archive.read(required["adapter/adapter_model.safetensors"])
        if sha256_bytes(config_bytes) != ADAPTER_CONFIG_SHA256:
            raise ExportGateError("Phase 2 adapter_config.json SHA-256 does not match provenance.")
        if sha256_bytes(weights_bytes) != ADAPTER_SHA256:
            raise ExportGateError("Phase 2 adapter_model.safetensors SHA-256 does not match provenance.")
        if sha256_bytes(archive.read(required["checkpoint-10000/adapter_config.json"])) != ADAPTER_CONFIG_SHA256:
            raise ExportGateError("The step-10,000 checkpoint adapter config does not match the final adapter.")
        if sha256_bytes(archive.read(required["checkpoint-10000/adapter_model.safetensors"])) != ADAPTER_SHA256:
            raise ExportGateError("The step-10,000 checkpoint weights do not match the final adapter.")
        validate_phase2_evidence(adapter_config, training_result, training_config, resume_receipt)

        adapter_dir = output_dir / "adapter"
        adapter_dir.mkdir(parents=True)
        extracted: set[str] = set()
        for member in names:
            if not member.startswith(ADAPTER_PREFIX):
                continue
            relative_text = member[len(ADAPTER_PREFIX):]
            relative = PurePosixPath(relative_text)
            if not relative_text or relative.is_absolute() or ".." in relative.parts:
                raise ExportGateError(f"Unsafe adapter path in artifact: {member}")
            if relative_text not in ADAPTER_FILES:
                continue
            content = archive.read(member)
            expected_digest = ADAPTER_FILE_SHA256.get(relative_text)
            if expected_digest and sha256_bytes(content) != expected_digest:
                raise ExportGateError(f"Adapter companion file SHA-256 mismatch: {relative_text}")
            info = archive.getinfo(member)
            mode = (info.external_attr >> 16) & 0xFFFF
            if mode and (mode & 0o170000) == 0o120000:
                raise ExportGateError(f"Symbolic links are not permitted in the adapter artifact: {member}")
            target = adapter_dir.joinpath(*relative.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            extracted.add(relative_text)
        if extracted != ADAPTER_FILES:
            missing = sorted(ADAPTER_FILES - extracted)
            raise ExportGateError("The final adapter directory is incomplete: " + ", ".join(missing))

        evidence_dir = output_dir / "evidence"
        evidence_dir.mkdir()
        for label, member in required.items():
            if not label.startswith("training-output/"):
                continue
            evidence_name = label.split("/", 1)[1]
            (evidence_dir / evidence_name).write_bytes(archive.read(member))

    source_manifest = {
        "schema_version": "nextai.phase2-source-recovery.v1",
        "product": "Next3D NextAI",
        "source": {
            "github_actions_artifact_id": ARTIFACT_ID,
            "github_actions_run_id": WORKFLOW_RUN_ID,
            "artifact_sha256": actual_artifact_sha,
            "artifact_expires_utc": "2027-01-09T18:26:53Z",
        },
        "model_lineage": {
            "base_model": BASE_MODEL,
            "phase1_optimizer_steps": 6000,
            "phase2_optimizer_steps": 10000,
            "cumulative_optimizer_steps": 16000,
            "phase2_global_step": 10000,
            "peft_type": "LORA",
            "lora_rank": 16,
            "vision_encoder_lora_adapted": True,
        },
        "adapter": {
            "file": "adapter/adapter_model.safetensors",
            "size_bytes": len(weights_bytes),
            "sha256": ADAPTER_SHA256,
            "config_sha256": ADAPTER_CONFIG_SHA256,
        },
        "training_evidence": {
            "phase2_resume_receipt": "evidence/phase2-resume-receipt.json",
            "training_config": "evidence/training_config.json",
            "training_result": "evidence/training_result.json",
            "data_integrity": "PASS",
            "held_out_test_used_for_training": False,
            "per_domain_validation": "PENDING_POST_TRAINING_EVALUATION",
            "held_out_test_metrics": "PENDING_POST_TRAINING",
        },
        "export_status": "SOURCE_VERIFIED_EXPORT_NOT_RUN",
        "release_status": "BLOCKED_PENDING_MODEL_EXPORT_PHASE3_AND_POST_TRAINING_EVALUATION",
        "training_checkpoint_shipped": False,
        "training_corpus_shipped": False,
    }
    (output_dir / "phase2-source-manifest.json").write_text(
        json.dumps(source_manifest, indent=2) + "\n", encoding="utf-8"
    )
    return source_manifest


def export_multimodal_gguf(
    output_dir: Path,
    llama_cpp_dir: Path,
    max_model_bytes: int = MAX_MODEL_BYTES,
) -> dict[str, Any]:
    output_dir = output_dir.resolve()
    adapter_dir = output_dir / "adapter"
    merged_dir = output_dir / "merged_16bit"
    gguf_dir = output_dir / "gguf_q4_k_m"
    if not (adapter_dir / "adapter_model.safetensors").is_file():
        raise FileNotFoundError("Verified Phase 2 adapter is missing; run source recovery first.")
    if merged_dir.exists() or gguf_dir.exists():
        raise FileExistsError("Merged or GGUF output already exists; use a fresh export directory.")
    if not (llama_cpp_dir / "convert_hf_to_gguf.py").is_file():
        raise FileNotFoundError("The supplied llama.cpp checkout has no convert_hf_to_gguf.py.")
    quantizer_candidates = [
        llama_cpp_dir / "build" / "bin" / "llama-quantize",
        llama_cpp_dir / "build" / "bin" / "llama-quantize.exe",
    ]
    if not any(path.is_file() for path in quantizer_candidates):
        raise FileNotFoundError("Build llama.cpp first; build/bin/llama-quantize is missing.")

    try:
        from unsloth import FastVisionModel
    except ImportError as exc:
        raise RuntimeError(
            "Export requires the same Unsloth multimodal stack used by Phase 2. "
            "Install the pinned training environment on a CUDA machine; do not use a text-only PEFT merge."
        ) from exc

    model, tokenizer = FastVisionModel.from_pretrained(
        model_name=str(adapter_dir),
        max_seq_length=4096,
        load_in_4bit=False,
        use_gradient_checkpointing="unsloth",
    )
    FastVisionModel.for_inference(model)
    model.save_pretrained_merged(
        str(merged_dir), tokenizer, save_method="merged_16bit"
    )
    model.save_pretrained_gguf(
        str(gguf_dir), tokenizer, quantization_method="q4_k_m"
    )
    del model, tokenizer

    training_dir = Path(__file__).resolve().parents[1] / "training" / "nextai"
    sys.path.insert(0, str(training_dir))
    from compact_multimodal_export import compact_export

    export_manifest = compact_export(merged_dir, llama_cpp_dir, gguf_dir)
    files = export_manifest.get("files", [])
    kinds = {entry.get("kind") for entry in files}
    if kinds != {"language_model", "vision_projector"}:
        raise ExportGateError("Export must produce both language-model and vision-projector GGUF files.")
    if export_manifest.get("language_model_quantization") != "Q4_K_M":
        raise ExportGateError("Language model export is not Q4_K_M.")
    if export_manifest.get("vision_projector_quantization") != "Q8_0":
        raise ExportGateError("Vision projector export is not Q8_0.")
    total = int(export_manifest.get("total_gguf_bytes", 0))
    if total <= 0 or total > max_model_bytes:
        raise ExportGateError(
            f"Phase 2 GGUF package is {total} bytes; the configured ceiling is {max_model_bytes}."
        )

    source_manifest = json.loads(
        (output_dir / "phase2-source-manifest.json").read_text(encoding="utf-8")
    )
    candidate = {
        "schema_version": "nextai.local-model-candidate.v2",
        "product": "Next3D NextAI",
        "base_model": BASE_MODEL,
        "optimizer_steps": 16000,
        "phase1_optimizer_steps": 6000,
        "phase2_optimizer_steps": 10000,
        "phase3_optimizer_steps": 0,
        "model_lineage": source_manifest["model_lineage"],
        "phase2_adapter_sha256": ADAPTER_SHA256,
        "phase2_adapter_config_sha256": ADAPTER_CONFIG_SHA256,
        "language_model_quantization": "Q4_K_M",
        "vision_projector_quantization": "Q8_0",
        "files": files,
        "total_gguf_bytes": total,
        "evaluation": {
            "status": "POST_TRAINING_DOMAIN_AND_HELDOUT_EVALUATION_PENDING",
            "aggregate_validation_loss": 0.24118898808956146,
            "held_out_test_records": 1572,
            "held_out_test_used_for_training": False,
        },
        "native_engine_benchmark": "PENDING",
        "release_status": "NOT_RELEASE_READY_PHASE3_AND_EVALUATION_GATES_OPEN",
        "training_checkpoint_is_not_shipped": True,
        "training_corpus_is_not_shipped": True,
        "runtime": {
            "model_alias": "next3d-nextai",
            "cloud_fallback": False,
            "api_key_required": False,
        },
        "note": (
            "Provisional Phase 2 local-model candidate only. This export preserves Phase 1+2 lineage; "
            "Phase 3 drawing/action-plan training and independent post-training domain/held-out evaluation "
            "must pass before a distributable Local-mode model can be approved."
        ),
    }
    (gguf_dir / "nextai-phase2-model-candidate.json").write_text(
        json.dumps(candidate, indent=2) + "\n", encoding="utf-8"
    )
    return candidate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-zip", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument(
        "--export",
        action="store_true",
        help="After exact source verification, merge the multimodal adapter and export Q4_K_M/Q8_0 GGUF files.",
    )
    parser.add_argument("--llama-cpp-dir", type=Path)
    parser.add_argument("--max-model-bytes", type=int, default=MAX_MODEL_BYTES)
    args = parser.parse_args()

    if args.export and args.llama_cpp_dir is None:
        parser.error("--llama-cpp-dir is required with --export.")
    source = verify_and_extract(args.artifact_zip, args.output_dir)
    print(json.dumps(source, indent=2))
    if args.export:
        candidate = export_multimodal_gguf(
            args.output_dir, args.llama_cpp_dir, args.max_model_bytes
        )
        print(json.dumps(candidate, indent=2))
        print("NEXTAI_PHASE2_MULTIMODAL_EXPORT=PASS_PROVISIONAL")
    else:
        print("NEXTAI_PHASE2_SOURCE_RECOVERY=PASS")
        print("NEXTAI_PHASE2_GGUF_EXPORT=NOT_RUN")
    print("NEXTAI_PHASE2_RELEASE_STATUS=BLOCKED_PENDING_PHASE3_AND_EVALUATION")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
