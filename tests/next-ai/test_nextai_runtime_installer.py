from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "install_nextai_runtime.py"
SPEC = importlib.util.spec_from_file_location("install_nextai_runtime", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


class NextAIRuntimeInstallerTests(unittest.TestCase):
    def _candidate(self, root: Path) -> tuple[Path, Path]:
        model_dir = root / "candidate"
        model_dir.mkdir()
        language = model_dir / "nextai-q4_k_m.gguf"
        projector = model_dir / "mmproj-Q8_0.gguf"
        language.write_bytes(b"GGUF-language")
        projector.write_bytes(b"GGUF-projector")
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
            "optimizer_steps": 6000,
            "evaluation": {"status": "PARTIAL_HELDOUT_DIAGNOSTIC_COMPLETE"},
            "language_model_quantization": "Q4_K_M",
            "vision_projector_quantization": "Q8_0",
            "training_checkpoint_is_not_shipped": True,
            "training_corpus_is_not_shipped": True,
            "total_gguf_bytes": sum(item["size_bytes"] for item in files),
            "files": files,
        }
        (model_dir / "nextai-model-manifest.json").write_text(
            json.dumps(manifest), encoding="utf-8"
        )
        server = root / ("llama-server.exe" if os.name == "nt" else "llama-server")
        server.write_bytes(b"fake-server-binary")
        if os.name != "nt":
            server.chmod(0o755)
        return model_dir, server

    def test_installs_verified_q4_language_q8_vision_and_local_server(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            model_dir, server = self._candidate(root)
            dest = root / "runtime" / "NextAI"
            receipt = MODULE.install(model_dir, server, dest)
            self.assertEqual(receipt["model_alias"], "next3d-nextai")
            self.assertTrue((dest / "nextai-model-manifest.json").is_file())
            self.assertTrue((dest / "nextai-q4_k_m.gguf").is_file())
            self.assertTrue((dest / "mmproj-Q8_0.gguf").is_file())
            self.assertTrue((dest / "bin" / ("llama-server.exe" if os.name == "nt" else "llama-server")).is_file())
            runtime = json.loads((dest / "nextai-model-manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(runtime["runtime"]["endpoint"], "http://127.0.0.1:8001/v1/chat/completions")

    def test_rejects_candidate_without_completed_evaluation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            model_dir, server = self._candidate(root)
            manifest_path = model_dir / "nextai-model-manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["evaluation"]["status"] = "PENDING"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(RuntimeError):
                MODULE.install(model_dir, server, root / "runtime" / "NextAI")

    def test_rejects_candidate_above_size_ceiling(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            model_dir, server = self._candidate(root)
            manifest_path = model_dir / "nextai-model-manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["total_gguf_bytes"] = 1_500_000_001
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(RuntimeError):
                MODULE.install(model_dir, server, root / "runtime" / "NextAI")


    def test_installs_prebuilt_runtime_artifact_into_the_next3d_product_folder(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            model_dir, server = self._candidate(root)
            package = root / "downloaded-artifact" / "runtime" / "NextAI"
            MODULE.install(model_dir, server, package)
            destination = root / "Next3D" / "runtime" / "NextAI"
            receipt = MODULE.install_runtime_package(package, destination)
            self.assertTrue(receipt["installed"])
            self.assertEqual(receipt["optimizer_steps"], 6000)
            self.assertEqual(receipt["model_alias"], "next3d-nextai")
            self.assertFalse(receipt["cloud_fallback"])
            self.assertTrue((destination / "nextai-model-manifest.json").is_file())
            self.assertTrue((destination / "runtime-package-receipt.json").is_file())
            self.assertTrue((destination / "nextai-q4_k_m.gguf").is_file())
            self.assertTrue((destination / "mmproj-Q8_0.gguf").is_file())
            self.assertTrue((destination / "bin" / ("llama-server.exe" if os.name == "nt" else "llama-server")).is_file())
            installed_manifest = json.loads(
                (destination / "nextai-model-manifest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(installed_manifest["runtime"]["model_alias"], "next3d-nextai")
            self.assertIs(installed_manifest["runtime"]["cloud_fallback"], False)
            self.assertEqual(installed_manifest["optimizer_steps"], 6000)

    def test_tampered_prebuilt_runtime_artifact_does_not_replace_existing_install(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            model_dir, server = self._candidate(root)
            package = root / "prebuilt" / "NextAI"
            MODULE.install(model_dir, server, package)
            destination = root / "Next3D" / "runtime" / "NextAI"
            MODULE.install_runtime_package(package, destination)
            original_manifest = (destination / "nextai-model-manifest.json").read_bytes()
            server_path = package / "bin" / ("llama-server.exe" if os.name == "nt" else "llama-server")
            server_path.write_bytes(b"tampered-server")
            with self.assertRaises(RuntimeError):
                MODULE.install_runtime_package(package, destination)
            self.assertEqual(
                (destination / "nextai-model-manifest.json").read_bytes(),
                original_manifest,
            )
            self.assertTrue(
                (destination / "bin" / ("llama-server.exe" if os.name == "nt" else "llama-server")).is_file()
            )

    def test_prebuilt_runtime_package_rejects_cloud_fallback(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            model_dir, server = self._candidate(root)
            package = root / "prebuilt" / "NextAI"
            MODULE.install(model_dir, server, package)
            manifest_path = package / "nextai-model-manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["runtime"]["cloud_fallback"] = True
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(RuntimeError):
                MODULE.install_runtime_package(package, root / "Next3D" / "runtime" / "NextAI")


if __name__ == "__main__":
    unittest.main(verbosity=2)
