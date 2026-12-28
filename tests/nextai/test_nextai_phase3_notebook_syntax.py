from __future__ import annotations

import json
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
EXPECTED_SOURCE_BRANCH = "nextai-native-connectors-20261228"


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

    def test_phase3_launch_requires_four_host_gate_and_verifies_phase2_recovery(self):
        cell4 = self.notebook["cells"][4].get("source", "")
        cell5 = self.notebook["cells"][5].get("source", "")
        cell7 = self.notebook["cells"][7].get("source", "")
        if isinstance(cell4, list):
            cell4 = "".join(cell4)
        if isinstance(cell5, list):
            cell5 = "".join(cell5)
        if isinstance(cell7, list):
            cell7 = "".join(cell7)
        self.assertIn("native_connector_acceptance_gate.json", cell4)
        self.assertIn("FOUR_HOST_NATIVE_ACCEPTANCE_GATE_NOT_PASS", cell4)
        self.assertIn("phase2_final_adapter_provenance.v1.json", cell4)
        self.assertIn("training_result_sha256", cell4)
        self.assertIn("final_training_config_file_sha256", cell4)
        self.assertIn("verified_recovery_from_final_adapter_provenance", cell4)
        self.assertIn("PHASE2_FINAL_ADAPTER_FINGERPRINT_MISMATCH", cell5)
        self.assertIn("FOUR_HOST_NATIVE_ACCEPTANCE_GATE=PASS", cell5)
        self.assertIn("native_connector_acceptance_gate_sha256", cell7)
        command_cell = self.notebook["cells"][6].get("source", "")
        if isinstance(command_cell, list):
            command_cell = "".join(command_cell)
        self.assertIn("'--native-acceptance-gate'", command_cell)
        trainer = (ROOT / "training" / "nextai" / "train_nextai.py").read_text(encoding="utf-8")
        self.assertIn("Phase 3 requires the four-host native desktop acceptance PASS report", trainer)
        self.assertIn("native_connector_acceptance_gate_sha256", trainer)
        self.assertIn("PASS_LOCAL_FOUR_HOST_GATE_REPORT_VERIFIED_BEFORE_KAGGLE", cell7)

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

    def test_preflight_cell_clones_current_native_connector_branch(self):
        cell = self.notebook["cells"][3]
        source = cell.get("source", "")
        if isinstance(source, list):
            source = "".join(source)
        self.assertGreater(source.count("\n"), 10, "preflight cell must retain real line breaks")
        self.assertIn(
            f'SOURCE_BRANCH = "{EXPECTED_SOURCE_BRANCH}"',
            source,
        )
        self.assertIn("test_native_connector_acceptance_receipt_contract.py", source)
        self.assertNotIn("first.REPO_DIR", source)


if __name__ == "__main__":
    unittest.main()
