from __future__ import annotations

import json
import re
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
NOTEBOOK = (
    ROOT
    / "training"
    / "nextai"
    / "kaggle-operator-phase3-6000"
    / "nextai_phase3_native_operator_6000.ipynb"
)


class Phase3NotebookSyntaxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))

    def test_notebook_is_valid_v4_document(self):
        self.assertEqual(4, self.notebook.get("nbformat"))
        self.assertIsInstance(self.notebook.get("cells"), list)
        self.assertGreaterEqual(len(self.notebook["cells"]), 8)

    def test_all_python_cells_compile_after_notebook_magics(self):
        compiled = 0
        for index, cell in enumerate(self.notebook["cells"]):
            if cell.get("cell_type") != "code":
                continue
            source = cell.get("source", "")
            if isinstance(source, list):
                source = "".join(source)
            source = source.replace("\r\n", "\n")
            first_line = next((line.strip() for line in source.splitlines() if line.strip()), "")
            # The first code cell is intentionally a Kaggle %pip magic cell,
            # not Python source. All ordinary Python cells must compile.
            if first_line.startswith("%") or first_line.startswith("!"):
                continue
            compile(source, f"{NOTEBOOK.name}:cell-{index}", "exec")
            compiled += 1
        self.assertGreaterEqual(compiled, 7)

    def test_phase3_action_plan_training_does_not_require_desktop_acceptance_gate(self):
        cell0 = "".join(self.notebook["cells"][0].get("source", []))
        cell3 = "".join(self.notebook["cells"][3].get("source", []))
        cell4 = "".join(self.notebook["cells"][4].get("source", []))
        cell5 = "".join(self.notebook["cells"][5].get("source", []))
        cell6 = "".join(self.notebook["cells"][6].get("source", []))
        cell7 = "".join(self.notebook["cells"][7].get("source", []))

        self.assertIn("drawing-to-native-action-plan", cell0.lower())
        self.assertIn("desktop acceptance is not a pre-training gate", cell0.lower())
        self.assertIn("SOURCE_COMMIT_SHA", cell3)
        self.assertIn("build_drawing_action_plan_dataset.py", cell4)
        self.assertIn("--msd-pack-dir", cell4)
        self.assertIn("--mechanical-pack-dir", cell4)
        self.assertIn("approved_user_reference_sheet_ids", cell4)
        self.assertNotIn("native_connector_acceptance_gate.json", cell4)
        self.assertNotIn("FOUR_HOST_NATIVE_ACCEPTANCE_GATE_NOT_PASS", cell4)
        self.assertIn("validate_phase3_action_plan_manifest", cell5)
        self.assertNotIn("validate_operator_phase3_manifest", cell5)
        self.assertNotIn("FOUR_HOST_NATIVE_ACCEPTANCE_GATE", cell5)
        self.assertIn('"--phase3-mode", "action_plan"', cell6)
        self.assertNotIn("--native-acceptance-gate", cell6)
        self.assertIn("NOT_RUN_BY_KAGGLE_TRAINING", cell7)
        self.assertIn('"native_execution_records_in_training_data": 0', cell7)

        trainer = (ROOT / "training" / "nextai" / "train_nextai.py").read_text(encoding="utf-8")
        self.assertIn('parser.add_argument("--phase3-mode"', trainer)
        self.assertIn("validate_phase3_action_plan_manifest", trainer)
        self.assertIn("desktop_acceptance_required_before_training", trainer)
        self.assertIn('args.phase3_mode == "verified_native_trace"', trainer)
        self.assertNotIn('parser.error("Phase 3 requires the four-host native desktop acceptance PASS report.")', trainer)

    def test_phase2_final_adapter_dataset_zip_is_safely_extracted_before_hash_search(self):
        cell2 = self.notebook["cells"][2].get("source", "")
        if isinstance(cell2, list):
            cell2 = "".join(cell2)
        self.assertIn("safe_extract_zip", cell2)
        self.assertIn("phase2-final.zip", cell2)
        self.assertIn("UNSAFE_PHASE2_ZIP_MEMBER", cell2)
        self.assertIn("archive.extractall(destination)", cell2)
        self.assertIn("PHASE2_FINAL_ADAPTER_ZIP_EXTRACTED=PASS", cell2)
        cell4 = self.notebook["cells"][4].get("source", "")
        if isinstance(cell4, list):
            cell4 = "".join(cell4)
        self.assertIn("search_roots = (INPUT_ROOT, WORK_ROOT)", cell4)

    def test_phase3_kernel_metadata_attaches_only_verified_phase2_adapter_input_so_far(self):
        metadata_path = NOTEBOOK.with_name("kernel-metadata.json")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        self.assertEqual(
            metadata["dataset_sources"],
            ["habeeblateef/nextai-phase2-final-adapter-verified-20261228"],
        )
        self.assertEqual(metadata["enable_gpu"], True)
        self.assertEqual(metadata["machine_shape"], "NvidiaTeslaT4")

    def test_preflight_cell_pins_an_immutable_source_commit(self):
        cell = self.notebook["cells"][3]
        source = cell.get("source", "")
        if isinstance(source, list):
            source = "".join(source)
        self.assertGreater(source.count("\n"), 10, "preflight cell must retain real line breaks")
        self.assertRegex(source, r'SOURCE_COMMIT_SHA = "[0-9a-f]{40}"')
        self.assertIn('git", "-C", str(REPO_DIR), "fetch", "--depth", "1", "origin", SOURCE_COMMIT_SHA', source)
        self.assertIn("PHASE3_SOURCE_COMMIT_MISMATCH", source)
        self.assertIn("test_phase3_action_plan_dataset.py", source)
        self.assertNotIn("SOURCE_BRANCH", source)


if __name__ == "__main__":
    unittest.main()
