from __future__ import annotations

import importlib.util
import json
import os
import stat
import tempfile
import tarfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "archive_nextai_runtime.py"
SPEC = importlib.util.spec_from_file_location("archive_nextai_runtime", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


class NextAIRuntimeArchiveTests(unittest.TestCase):
    def test_archive_preserves_server_mode_and_excludes_transient_state(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "runtime" / "NextAI"
            (source / "bin").mkdir(parents=True)
            (source / "state").mkdir()
            (source / "bin" / "llama-server").write_bytes(b"runtime")
            (source / "bin" / "llama-server").chmod(0o755)
            (source / "nextai-model-manifest.json").write_text(json.dumps({
                "product": "Next3D NextAI",
                "optimizer_steps": 3000,
                "evaluation": {"status": "PARTIAL_HELDOUT_DIAGNOSTIC_COMPLETE"},
            }), encoding="utf-8")
            (source / "runtime-package-receipt.json").write_text("{}", encoding="utf-8")
            (source / "state" / "llama-server.pid").write_text("1234", encoding="utf-8")
            (source / "state" / "llama-server.log").write_text("transient", encoding="utf-8")

            output = root / "artifacts" / "bundle.tar.gz"
            receipt = MODULE.archive_runtime(source, output)
            self.assertEqual(receipt["result"], "PASS")
            self.assertTrue(output.is_file())

            with tarfile.open(output, "r:gz") as archive:
                names = archive.getnames()
                self.assertFalse(any("/state/" in name for name in names))
                binary = next(m for m in archive.getmembers() if m.name.endswith("/bin/llama-server"))
                if os.name != "nt":
                    self.assertTrue(binary.mode & stat.S_IXUSR)
                self.assertIn("NextAI/nextai-model-manifest.json", names)


if __name__ == "__main__":
    unittest.main(verbosity=2)
