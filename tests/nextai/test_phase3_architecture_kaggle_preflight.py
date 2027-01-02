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

    def test_source_register_only_admits_the_hash_pinned_msd_source(self):
        register = json.loads(REGISTER.read_text(encoding="utf-8"))
        admitted = [
            x for x in register["sources"]
            if x.get("admission_status") == "APPROVED_FOR_TRAINING"
            and x.get("training_allowed") is True
            and x.get("approved_source_files")
        ]
        self.assertEqual([x["id"] for x in admitted], ["modified-swiss-dwellings-enriched"])
        source = admitted[0]
        self.assertEqual(source["revision"], "fcf10091b7f8133a984cd5eb7778d48579f87673")
        self.assertEqual(source["approved_license_spdx"], "CC-BY-4.0")
        self.assertEqual(len(source["approved_source_files"]), 6)
        for item in source["approved_source_files"]:
            self.assertEqual(item["source_project_id"], "philippds/modified-swiss-dwellings-enriched")
            self.assertEqual(item["source_version"], source["revision"])
            self.assertTrue(item["source_file_path"].startswith("msd-source/"))
            self.assertTrue(item["source_repository_path"].startswith(("data/", "geometries/")))
            self.assertEqual(item["source_bundle"], "nextai-msd-architecture-acquisition-evidence")
            digest = item["source_file_sha256"]
            self.assertEqual(len(digest), 64)
            self.assertTrue(all(character in "0123456789abcdef" for character in digest))
        for candidate in register["sources"]:
            if candidate["id"] != source["id"]:
                self.assertFalse(candidate.get("training_allowed", False), candidate["id"])
                self.assertNotEqual(candidate.get("admission_status"), "APPROVED_FOR_TRAINING")

    def test_preflight_workflow_contains_no_kaggle_kernel_submission_command(self):
        workflow = (ROOT / ".github" / "workflows" / "nextai-phase3-architecture-kaggle-preflight.yml").read_text(encoding="utf-8")
        self.assertIn("preflight_only_no_submission", SCRIPT.read_text(encoding="utf-8"))
        self.assertNotIn("kaggle kernels push", workflow.lower())
        self.assertNotIn("kaggle kernels output", workflow.lower())
        self.assertIn("phase3_architecture_kaggle_preflight.py", workflow)

if __name__ == "__main__":
    unittest.main()
