from __future__ import annotations
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "training" / "nextai" / "operator_phase3" / "phase3_architecture_kaggle_preflight.py"
REGISTER = ROOT / "training" / "nextai" / "operator_phase3" / "architecture_reference_source_register.v1.json"

class ArchitectureKagglePreflightTests(unittest.TestCase):
    def test_preflight_never_submits_a_kernel_or_starts_gpu_training(self):
        temp = tempfile.TemporaryDirectory()
        try:
            env = os.environ.copy()
            env.pop("KAGGLE_API_TOKEN", None)
            env["KAGGLE_AUTH_STEP_OUTCOME"] = "failure"
            env["GITHUB_SHA"] = "unit-test"
            subprocess.run([sys.executable, str(SCRIPT)], cwd=temp.name, env=env,
                           text=True, capture_output=True, check=True)
            receipt = json.loads((Path(temp.name) / "phase3-architecture-kaggle-preflight-receipt.json").read_text())
            self.assertEqual(receipt["status"], "BLOCKED")
            self.assertFalse(receipt["training_submission_allowed"])
            self.assertTrue(receipt["preflight_only_no_submission"])
            self.assertFalse(receipt["kernel_push_attempted"])
            self.assertFalse(receipt["gpu_training_started"])
            self.assertIn("KAGGLE_API_TOKEN_MISSING", receipt["blockers"])
        finally:
            temp.cleanup()

    def test_source_register_has_no_implicit_admission(self):
        register = json.loads(REGISTER.read_text(encoding="utf-8"))
        admitted = [
            x for x in register["sources"]
            if x.get("admission_status") == "APPROVED_FOR_TRAINING"
            and x.get("training_allowed") is True
            and x.get("approved_source_files")
        ]
        self.assertEqual(admitted, [])

    def test_preflight_workflow_contains_no_kaggle_kernel_submission_command(self):
        workflow = (ROOT / ".github" / "workflows" / "nextai-phase3-architecture-kaggle-preflight.yml").read_text(encoding="utf-8")
        self.assertIn("preflight_only_no_submission", SCRIPT.read_text(encoding="utf-8"))
        self.assertNotIn("kaggle kernels push", workflow.lower())
        self.assertNotIn("kaggle kernels output", workflow.lower())
        self.assertIn("phase3_architecture_kaggle_preflight.py", workflow)

if __name__ == "__main__":
    unittest.main()
