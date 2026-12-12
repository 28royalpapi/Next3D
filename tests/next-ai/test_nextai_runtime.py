from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from apps.Next3DLauncher import nextai_runtime


class NextAIRuntimePackageTests(unittest.TestCase):
    def test_default_context_size_covers_long_engineering_acceptance_prompts(self):
        self.assertEqual(nextai_runtime.DEFAULT_CONTEXT_SIZE, 16384)

    def _write_model_package(self, root: Path) -> tuple[Path, Path]:
        language = root / "nextai-q4_k_m.gguf"
        projector = root / "mmproj-Q8_0.gguf"
        language.write_bytes(b"GGUF-language-model")
        projector.write_bytes(b"GGUF-vision-projector")
        files = []
        for path, kind in ((language, "language_model"), (projector, "vision_projector")):
            files.append({
                "file": path.name,
                "size_bytes": path.stat().st_size,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "kind": kind,
            })
        manifest = {
            "product": "Next3D NextAI",
            "optimizer_steps": 3000,
            "evaluation": {"status": "PARTIAL_HELDOUT_DIAGNOSTIC_COMPLETE"},
            "total_gguf_bytes": sum(item["size_bytes"] for item in files),
            "language_model_quantization": "Q4_K_M",
            "vision_projector_quantization": "Q8_0",
            "files": files,
            "total_gguf_bytes": sum(item["size_bytes"] for item in files),
        }
        (root / "nextai-model-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        return language, projector

    def test_missing_optional_ai_package_never_blocks_engineering_app(self):
        with tempfile.TemporaryDirectory() as temp:
            status = nextai_runtime.ensure_nextai_runtime(Path(temp), wait_seconds=0)
        self.assertEqual(status["state"], "not-installed")
        self.assertIn("NextAI is not installed yet", status["message"])

    def test_manifest_resolves_verified_language_and_vision_gguf(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            expected = self._write_model_package(root)
            language, projector, manifest = nextai_runtime._resolve_model_files(root)
        self.assertEqual((language, projector), expected)
        self.assertEqual(manifest["language_model_quantization"], "Q4_K_M")
        self.assertEqual(manifest["vision_projector_quantization"], "Q8_0")

    def test_manifest_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._write_model_package(root)
            manifest_path = root / "nextai-model-manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["files"][0]["file"] = "../outside.gguf"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(RuntimeError):
                nextai_runtime._resolve_model_files(root)

    def test_manifest_rejects_tampered_model_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            language, _ = self._write_model_package(root)
            language.write_bytes(b"GGUF-tampered")
            with self.assertRaises(RuntimeError):
                nextai_runtime._resolve_model_files(root)

    def test_server_is_bound_only_to_loopback_and_fixed_model_alias(self):
        self.assertEqual(nextai_runtime.HOST, "127.0.0.1")
        self.assertEqual(nextai_runtime.PORT, 8001)
        self.assertEqual(nextai_runtime.MODEL_ALIAS, "next3d-nextai")


if __name__ == "__main__":
    unittest.main(verbosity=2)
