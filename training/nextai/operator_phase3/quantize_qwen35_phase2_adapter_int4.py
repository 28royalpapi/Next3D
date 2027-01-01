#!/usr/bin/env python3
"""Quantize, serialize, reload and image-test the merged Phase 2 NextAI model."""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import resource
import time
import traceback
from pathlib import Path
from typing import Any

import torch
from PIL import Image, ImageOps

from architecture_vision_output import (
    ARCHITECTURE_VISION_PROMPT,
    validate_architecture_vision_response,
)


MODEL_ID = "Qwen/Qwen3.5-0.8B"
MODEL_REVISION = "2fc06364715b967f1860aea9cf38778875588b17"
MAX_PACKAGE_BYTES = 800 * 1024 * 1024
PHASE2_HASHES = {
    "adapter_model.safetensors": "3c4631b2a3fc7f1b4760c17bff5717baf88db976e12816b295b6177d343f6b74",
    "adapter_config.json": "50b81cafc1ded836085dfa11bd19c9cad99ffd5263dc7fa063508e7ab58e8734",
    "processor_config.json": "bfbc24af59a3e73a9cd0653b8d4ae758dfaec4e3e6c15dfb1c6c8ee8d5683c85",
    "tokenizer.json": "06b9509352d2af50381ab2247e083b80d32d5c0aba91c272ca9ff729b6a0e523",
    "tokenizer_config.json": "a27c2005b0a17cfdfddaa59ef7aef683100544c3602ab42f56bdd2c89e871175",
    "chat_template.jinja": "273d8e0e683b885071fb17e08d71e5f2a5ddfb5309756181681de4f5a1822d80",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def directory_inventory(root: Path) -> list[dict[str, Any]]:
    return [
        {
            "path": path.relative_to(root).as_posix(),
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }
        for path in sorted(item for item in root.rglob("*") if item.is_file())
    ]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--adapter-dir", required=True, type=Path)
    parser.add_argument("--image", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args()
    adapter_dir = args.adapter_dir.resolve()
    image_path = args.image.resolve()
    output_dir = args.output_dir.resolve()
    receipt_path = args.receipt.resolve()
    started = time.time()
    receipt: dict[str, Any] = {
        "schema_version": "nextai.quantized-vision-package-receipt.v1",
        "status": "NOT_YET_PASSED",
        "model_id": MODEL_ID,
        "model_revision": MODEL_REVISION,
        "target_max_package_bytes": MAX_PACKAGE_BYTES,
        "runtime": {
            "python": platform.python_version(),
            "torch": torch.__version__,
            "device": "cpu",
            "torchao": "0.17.0 (pinned; verified at runtime)",
        },
        "phase2_adapter": {"hashes_verified": False, "files": {}},
        "quantization": {
            "backend": "TorchAO",
            "scheme": "CPU A16W4 INT4 weight-only, tinygemm, group_size=128",
            "status": "NOT_RUN",
        },
        "reload_and_image_inference": {"status": "NOT_RUN"},
    }
    try:
        for filename, expected_hash in PHASE2_HASHES.items():
            path = adapter_dir / filename
            if not path.is_file():
                raise FileNotFoundError(f"Required Phase 2 adapter file is missing: {filename}")
            actual_hash = sha256_file(path)
            if actual_hash != expected_hash:
                raise RuntimeError(f"Phase 2 adapter hash mismatch for {filename}: {actual_hash}")
            receipt["phase2_adapter"]["files"][filename] = {
                "bytes": path.stat().st_size,
                "sha256": actual_hash,
            }
        receipt["phase2_adapter"]["hashes_verified"] = True

        from huggingface_hub import snapshot_download
        from peft import PeftModel
        import torchao
        from transformers import (
            AutoConfig,
            AutoModelForImageTextToText,
            AutoProcessor,
            GenerationConfig,
        )
        from torchao.prototype.quantization.int4 import (
            Int4OpaqueTensor,
            Int4WeightOnlyOpaqueTensorConfig,
        )
        from torchao.quantization import Int8WeightOnlyConfig, quantize_

        if torchao.__version__ != "0.17.0":
            raise RuntimeError(
                f"CPU INT4 workflow requires torchao==0.17.0, got {torchao.__version__}"
            )
        torch.set_num_threads(2)
        snapshot_path = Path(snapshot_download(
            repo_id=MODEL_ID,
            revision=MODEL_REVISION,
        )).resolve()
        processor = AutoProcessor.from_pretrained(str(adapter_dir), trust_remote_code=False)
        base_model = AutoModelForImageTextToText.from_pretrained(
            str(snapshot_path),
            torch_dtype=torch.bfloat16,
            low_cpu_mem_usage=True,
            trust_remote_code=False,
        ).to("cpu")
        model = PeftModel.from_pretrained(
            base_model,
            str(adapter_dir),
            is_trainable=False,
        )
        if not hasattr(model, "merge_and_unload"):
            raise RuntimeError("PEFT runtime cannot merge the recovered Phase 2 adapter.")
        model = model.merge_and_unload(safe_merge=True)
        model.eval()
        if any(parameter.device.type != "cpu" for parameter in model.parameters()):
            raise RuntimeError("Merged base/adapter model is not fully on CPU.")

        # TorchAO's CPU A16W4 path uses Int4OpaqueTensor, not the generic
        # Int4PlainInt32Tensor/PLAIN_INT32 path (which is unsupported on CPU).
        config = Int4WeightOnlyOpaqueTensorConfig(
            group_size=128,
            int4_choose_qparams_algorithm="tinygemm",
            set_inductor_config=False,
        )
        quantize_(model, config)
        quantized_embedding_modules: list[str] = []

        def select_embedding(module: torch.nn.Module, fqn: str) -> bool:
            selected = isinstance(module, torch.nn.Embedding)
            if selected:
                quantized_embedding_modules.append(fqn)
            return selected

        # The single high-cardinality token embedding is the remaining large
        # bf16 tensor after linear INT4 conversion. Quantize this lookup table
        # to per-group INT8 so the complete model package can meet its fixed cap
        # without leaving the model's largest embedding in bf16.
        embedding_config = Int8WeightOnlyConfig()  # per-row; keeps the embedding package below the fixed size cap
        quantize_(model, embedding_config, filter_fn=select_embedding)
        if not quantized_embedding_modules:
            raise RuntimeError("No token embedding was converted to groupwise INT8.")

        quantized_modules = [
            {
                "name": name,
                "module_type": type(module).__name__,
                "weight_type": type(module.weight).__name__,
                "weight_module": type(module.weight).__module__,
                "weight_shape": list(module.weight.shape),
            }
            for name, module in model.named_modules()
            if isinstance(module, torch.nn.Linear)
            and isinstance(module.weight, Int4OpaqueTensor)
        ]
        if not quantized_modules:
            raise RuntimeError("TorchAO CPU path converted no linear weights to Int4OpaqueTensor.")
        remaining_linear_modules = [
            name for name, module in model.named_modules()
            if isinstance(module, torch.nn.Linear)
            and not isinstance(module.weight, Int4OpaqueTensor)
        ]
        state_path = output_dir / "model_state.pt"
        if output_dir.exists():
            import shutil
            shutil.rmtree(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        # Opaque CPU INT4 tensors are not supported by Transformers' safetensors
        # flattening route. Persist the exact tensor-subclass state_dict with
        # torch.save and re-create the module graph before loading it.
        model.config.save_pretrained(output_dir)
        if getattr(model, "generation_config", None) is not None:
            model.generation_config.save_pretrained(output_dir)
        processor.save_pretrained(output_dir)
        torch.save(model.state_dict(), state_path)
        quantization_metadata = {
            "schema_version": "nextai.torchao-cpu-int4-package.v1",
            "model_id": MODEL_ID,
            "model_revision": MODEL_REVISION,
            "torch_version": torch.__version__,
            "torchao_version": torchao.__version__,
            "quantized_tensor_type": "torchao.prototype.quantization.int4.Int4OpaqueTensor",
            "config_type": "torchao.prototype.quantization.int4.Int4WeightOnlyOpaqueTensorConfig",
            "scheme": "CPU A16W4 INT4 weight-only, tinygemm, group_size=128",
            "activation_dtype": "bfloat16",
            "state_dict_format": "PyTorch torch.save state_dict; tensor subclass payloads preserved",
            "state_dict_file": "model_state.pt",
            "state_dict_sha256": sha256_file(state_path),
            "converted_module_count": len(quantized_modules),
            "converted_module_sample": quantized_modules[:30],
            "embedding_scheme": "per-row INT8 weight-only; CPU embedding lookup",
            "quantized_embedding_module_count": len(quantized_embedding_modules),
            "quantized_embedding_module_names": quantized_embedding_modules,
            "unconverted_linear_module_count": len(remaining_linear_modules),
            "unconverted_linear_module_sample": remaining_linear_modules[:60],
        }
        (output_dir / "quantization_metadata.json").write_text(
            json.dumps(quantization_metadata, indent=2, ensure_ascii=False) + "\\n",
            encoding="utf-8",
        )
        model_files = directory_inventory(output_dir)
        package_bytes = sum(item["bytes"] for item in model_files)
        state_bytes = state_path.stat().st_size
        receipt["quantization"] = {
            "status": "PASS",
            "backend": "TorchAO",
            "scheme": quantization_metadata["scheme"],
            "tensor_type": quantization_metadata["quantized_tensor_type"],
            "converted_module_count": len(quantized_modules),
            "converted_module_sample": quantized_modules[:30],
            "embedding_scheme": "per-row INT8 weight-only",
            "quantized_embedding_module_count": len(quantized_embedding_modules),
            "quantized_embedding_module_names": quantized_embedding_modules,
            "unconverted_linear_module_count": len(remaining_linear_modules),
            "state_dict_file": "model_state.pt",
            "state_dict_bytes": state_bytes,
            "state_dict_sha256": sha256_file(state_path),
            "save_pretrained_safetensors": False,
            "serialization_format": "torch.save_state_dict",
        }
        receipt["package"] = {
            "directory": str(output_dir),
            "total_bytes": package_bytes,
            "total_mib": round(package_bytes / (1024 * 1024), 3),
            "state_dict_bytes": state_bytes,
            "max_allowed_bytes": MAX_PACKAGE_BYTES,
            "under_800_mib": package_bytes <= MAX_PACKAGE_BYTES,
            "files": model_files,
        }
        if package_bytes > MAX_PACKAGE_BYTES:
            raise RuntimeError(
                f"Complete CPU INT4 package is {package_bytes} bytes, above the unchanged "
                f"{MAX_PACKAGE_BYTES}-byte limit."
            )

        del model, base_model
        import gc
        gc.collect()
        # Rebuild the same architecture from the saved config without loading any
        # base weights, transform the matching linears to CPU INT4, then load the
        # exact saved quantized state. The model package is therefore self-contained.
        reloaded_processor = AutoProcessor.from_pretrained(
            str(output_dir),
            trust_remote_code=False,
        )
        reloaded_config = AutoConfig.from_pretrained(
            str(output_dir),
            trust_remote_code=False,
        )
        reloaded = AutoModelForImageTextToText.from_config(
            reloaded_config,
            torch_dtype=torch.bfloat16,
            trust_remote_code=False,
        ).to("cpu")
        reloaded_config_int4 = Int4WeightOnlyOpaqueTensorConfig(
            group_size=128,
            int4_choose_qparams_algorithm="tinygemm",
            set_inductor_config=False,
        )
        quantize_(reloaded, reloaded_config_int4)
        quantized_reload_embedding_modules: list[str] = []

        def select_reload_embedding(module: torch.nn.Module, fqn: str) -> bool:
            selected = isinstance(module, torch.nn.Embedding)
            if selected:
                quantized_reload_embedding_modules.append(fqn)
            return selected

        quantize_(
            reloaded,
            Int8WeightOnlyConfig(),
            filter_fn=select_reload_embedding,
        )
        if quantized_reload_embedding_modules != quantized_embedding_modules:
            raise RuntimeError(
                "Reconstructed model has a different token embedding quantization map: "
                f"{quantized_reload_embedding_modules} != {quantized_embedding_modules}"
            )
        quantized_reload_module_count = sum(
            1 for _name, module in reloaded.named_modules()
            if isinstance(module, torch.nn.Linear)
            and isinstance(module.weight, Int4OpaqueTensor)
        )
        if quantized_reload_module_count != len(quantized_modules):
            raise RuntimeError(
                "Fresh architecture reconstruction quantized a different number of modules: "
                f"{quantized_reload_module_count} != {len(quantized_modules)}"
            )
        expected_state_sha256 = sha256_file(state_path)
        if expected_state_sha256 != quantization_metadata["state_dict_sha256"]:
            raise RuntimeError("Saved INT4 state_dict SHA-256 changed before reload.")
        saved_state = torch.load(
            state_path,
            map_location="cpu",
            weights_only=False,
        )
        incompatible = reloaded.load_state_dict(saved_state, strict=True, assign=True)
        if incompatible.missing_keys or incompatible.unexpected_keys:
            raise RuntimeError(
                "Reconstructed INT4 model state is incomplete: "
                f"missing={incompatible.missing_keys}, unexpected={incompatible.unexpected_keys}"
            )
        del saved_state
        gc.collect()
        reloaded.eval()
        reloaded.generation_config = GenerationConfig.from_pretrained(
            str(output_dir),
            trust_remote_code=False,
        )
        with Image.open(image_path) as source:
            source_image = source.convert("RGB")
            image = ImageOps.pad(
                source_image,
                (512, 512),
                method=Image.Resampling.LANCZOS,
                color="white",
            )
        messages = [{
            "role": "user",
            "content": [
                {"type": "image", "image": image},
                {
                    "type": "text",
                    "text": (
                        ARCHITECTURE_VISION_PROMPT
                    ),
                },
            ],
        }]
        model_inputs = reloaded_processor.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
            return_tensors="pt",
            return_dict=True,
        )
        if "pixel_values" not in model_inputs:
            raise RuntimeError("Reloaded package processor did not produce pixel_values.")
        pixel_values = model_inputs["pixel_values"]
        if not isinstance(pixel_values, torch.Tensor) or pixel_values.numel() == 0:
            raise RuntimeError("Reloaded package processor produced empty pixel_values.")
        if not torch.isfinite(pixel_values).all():
            raise RuntimeError("Reloaded package processor produced non-finite pixel_values.")
        input_ids = model_inputs.get("input_ids")
        image_token_id = getattr(reloaded.config, "image_token_id", None)
        if input_ids is None or input_ids.ndim != 2 or image_token_id is None:
            raise RuntimeError("Reloaded image processor/model token contract is incomplete.")
        if not torch.any(input_ids == int(image_token_id)):
            raise RuntimeError("Reloaded processor prompt contains no model image token.")
        with torch.inference_mode():
            output_ids = reloaded.generate(
                **model_inputs,
                max_new_tokens=768,
                do_sample=False,
            )
        if output_ids.ndim != 2 or output_ids.shape[0] != 1:
            raise RuntimeError("Reloaded model returned an unexpected generation shape.")
        generated = reloaded_processor.batch_decode(
            output_ids[:, input_ids.shape[1]:],
            skip_special_tokens=True,
            clean_up_tokenization_spaces=False,
        )[0].strip()
        receipt["reload_and_image_inference"]["generated_text"] = generated
        receipt["reload_and_image_inference"]["generated_token_count"] = int(
            output_ids.shape[1] - input_ids.shape[1]
        )
        try:
            generated_json, architecture_vision_evidence = validate_architecture_vision_response(generated)
        except ValueError as exc:
            receipt["reload_and_image_inference"]["architecture_output_validation_error"] = str(exc)
            raise RuntimeError(str(exc)) from exc
        after_reload_files = directory_inventory(output_dir)
        after_reload_bytes = sum(item["bytes"] for item in after_reload_files)
        saved_inventory = [
            (item["path"], item["bytes"], item["sha256"]) for item in model_files
        ]
        reloaded_inventory = [
            (item["path"], item["bytes"], item["sha256"]) for item in after_reload_files
        ]
        inventory_preserved = saved_inventory == reloaded_inventory
        receipt["package"]["total_bytes_after_reload"] = after_reload_bytes
        receipt["package"]["file_inventory_unchanged_after_reload"] = inventory_preserved
        receipt["reload_and_image_inference"] = {
            "status": "PASS",
            "generated_text": generated,
            "generated_json": generated_json,
            "generated_json_valid": True,
            "architecture_vision_evidence": architecture_vision_evidence,
            "processor_class_after_reload": type(reloaded_processor).__name__,
            "pixel_values_finite_after_reload": True,
            "image_token_present_after_reload": True,
            "quantized_modules_after_rebuild": quantized_reload_module_count,
            "quantized_embedding_modules_after_rebuild": quantized_reload_embedding_modules,
            "state_dict_strict_reload": True,
            "state_dict_sha256_verified_before_reload": expected_state_sha256,
            "input_image_sha256": sha256_file(image_path),
            "input_image_dimensions_px": list(image.size),
            "package_bytes_after_reload": after_reload_bytes,
            "saved_file_inventory_preserved": inventory_preserved,
        }
        receipt["status"] = (
            "PASS"
            if package_bytes <= MAX_PACKAGE_BYTES
            and after_reload_bytes <= MAX_PACKAGE_BYTES
            and inventory_preserved
            and receipt["quantization"]["status"] == "PASS"
            and receipt["reload_and_image_inference"]["status"] == "PASS"
            else "NOT_YET_PASSED"
        )
        receipt["limitations"] = [
            "INT4 weight-only inference is a packaging and runtime result, not a proof of architectural accuracy.",
            "The model package size excludes the Python/PyTorch runtime and the NextAI desktop installer.",
            "CPU image inference does not establish performance on a deployment GPU or every supported Windows host.",
        ]
    except Exception as exc:
        receipt["error"] = f"{type(exc).__name__}: {exc}"
        receipt["traceback"] = traceback.format_exc()
        receipt["quantization"]["status"] = (
            "FAILED" if receipt["quantization"]["status"] == "NOT_RUN" else receipt["quantization"]["status"]
        )
        receipt["reload_and_image_inference"]["status"] = "FAILED"
    receipt["elapsed_seconds"] = round(time.time() - started, 3)
    receipt["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(
        json.dumps(receipt, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "status": receipt["status"],
        "error": receipt.get("error"),
        "total_package_bytes": receipt.get("package", {}).get("total_bytes"),
        "under_800_mib": receipt.get("package", {}).get("under_800_mib"),
        "quantized_modules": receipt.get("quantization", {}).get("converted_module_count"),
        "reload_and_image_inference": receipt.get("reload_and_image_inference", {}).get("status"),
        "elapsed_seconds": receipt["elapsed_seconds"],
    }, indent=2))
    return 0 if receipt["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
