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
        },
        "phase2_adapter": {"hashes_verified": False, "files": {}},
        "quantization": {
            "backend": "TorchAO",
            "scheme": "INT4 weight-only, group_size=128, CPU PLAIN_INT32 packing",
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
        from transformers import AutoModelForImageTextToText, AutoProcessor, TorchAoConfig
        from torchao.quantization import Int4WeightOnlyConfig, quantize_
        from torchao.quantization.quantize_.workflows import Int4PackingFormat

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

        config = Int4WeightOnlyConfig(
            group_size=128,
            int4_packing_format=Int4PackingFormat.PLAIN_INT32,
        )
        quantize_(model, config)
        quantized_modules = [
            {
                "name": name,
                "module_type": type(module).__name__,
                "weight_type": type(module.weight).__name__,
                "weight_module": type(module.weight).__module__,
            }
            for name, module in model.named_modules()
            if isinstance(module, torch.nn.Linear)
            and (
                "torchao" in type(module.weight).__module__.lower()
                or "int4" in type(module.weight).__name__.lower()
            )
        ]
        if not quantized_modules:
            raise RuntimeError("TorchAO did not convert any linear weights to an INT4 representation.")
        # Save the exact TorchAO config so Transformers can reconstruct INT4 tensors
        # when the artifact is reloaded on the same CPU device.
        model.config.quantization_config = TorchAoConfig(quant_type=config).to_dict()

        if output_dir.exists():
            import shutil
            shutil.rmtree(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        model.save_pretrained(
            output_dir,
            safe_serialization=True,
        )
        processor.save_pretrained(output_dir)
        model_files = directory_inventory(output_dir)
        package_bytes = sum(item["bytes"] for item in model_files)
        safetensors_bytes = sum(
            item["bytes"] for item in model_files
            if item["path"].endswith(".safetensors")
        )
        receipt["quantization"] = {
            "status": "PASS",
            "backend": "TorchAO",
            "scheme": "INT4 weight-only, group_size=128, CPU PLAIN_INT32 packing",
            "converted_module_count": len(quantized_modules),
            "converted_module_sample": quantized_modules[:30],
            "save_pretrained_safetensors": True,
        }
        receipt["package"] = {
            "directory": str(output_dir),
            "total_bytes": package_bytes,
            "total_mib": round(package_bytes / (1024 * 1024), 3),
            "safetensors_bytes": safetensors_bytes,
            "max_allowed_bytes": MAX_PACKAGE_BYTES,
            "under_800_mib": package_bytes <= MAX_PACKAGE_BYTES,
            "files": model_files,
        }

        del model, base_model
        reloaded_processor = AutoProcessor.from_pretrained(
            str(output_dir),
            trust_remote_code=False,
        )
        reloaded = AutoModelForImageTextToText.from_pretrained(
            str(output_dir),
            torch_dtype=torch.bfloat16,
            low_cpu_mem_usage=True,
            device_map="cpu",
            trust_remote_code=False,
        )
        reloaded.eval()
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
                        "This is an architectural floor plan. Return one short JSON object "
                        "with keys walls, rooms, doors, windows and staircase_areas. "
                        "Use true, false or null; use null when uncertain."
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
                max_new_tokens=96,
                do_sample=False,
            )
        if output_ids.ndim != 2 or output_ids.shape[0] != 1:
            raise RuntimeError("Reloaded model returned an unexpected generation shape.")
        generated = reloaded_processor.batch_decode(
            output_ids[:, input_ids.shape[1]:],
            skip_special_tokens=True,
            clean_up_tokenization_spaces=False,
        )[0].strip()
        if len(generated) < 3:
            raise RuntimeError("Quantized image-conditioned model returned an empty response.")
        decoder = json.JSONDecoder()
        generated_json = None
        for match in re.finditer(r"\{", generated):
            try:
                candidate, _end = decoder.raw_decode(generated[match.start():])
            except json.JSONDecodeError:
                continue
            if isinstance(candidate, dict):
                generated_json = candidate
                break
        expected_fields = {"walls", "rooms", "doors", "windows", "staircase_areas"}
        if not isinstance(generated_json, dict) or not expected_fields.issubset(generated_json):
            raise RuntimeError("Reloaded INT4 model did not return the required parseable JSON fields.")
        if any(generated_json[key] not in (True, False, None) for key in expected_fields):
            raise RuntimeError("Reloaded INT4 JSON fields must be true, false or null.")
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
            "processor_class_after_reload": type(reloaded_processor).__name__,
            "pixel_values_finite_after_reload": True,
            "image_token_present_after_reload": True,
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
