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
EXPECTED_SOURCE_COMMIT = "14bab8fcfe775535fdb7735ccf10757134e21564"


def cell_source(notebook: dict, index: int) -> str:
    source = notebook["cells"][index].get("source", "")
    return "".join(source) if isinstance(source, list) else source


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
            if first_line.startswith("%") or first_line.startswith("!"):
                continue
            compile(source, f"{NOTEBOOK.name}:cell-{index}", "exec")
            compiled += 1
        self.assertGreaterEqual(compiled, 7)

    def test_planning_training_uses_reviewed_supervision_without_desktop_gate(self):
        cell4 = cell_source(self.notebook, 4)
        cell5 = cell_source(self.notebook, 5)
        cell6 = cell_source(self.notebook, 6)
        cell7 = cell_source(self.notebook, 7)

        self.assertIn("nextai.phase3.drawing-to-native-action-plan.v2", cell4)
        self.assertIn("full_training_coverage", cell4)
        self.assertIn("native_execution_claimed", cell4)
        self.assertNotIn("native_connector_acceptance_gate.json", cell4)
        self.assertNotIn("FOUR_HOST_NATIVE_ACCEPTANCE_GATE_NOT_PASS", cell4)

        self.assertIn("validate_action_plan_source", cell5)
        self.assertIn("verify_manifest", cell5)
        self.assertIn("PHASE3_SOURCE_MANIFEST_INTEGRITY", cell5)
        self.assertIn("validate_operator_phase3_planning_manifest", cell5)
        self.assertIn("NATIVE_DESKTOP_ACCEPTANCE_GATE=SEPARATE_RELEASE_GATE_NOT_REQUIRED_FOR_PLANNING_TRAINING", cell5)
        self.assertIn("PHASE2_FINAL_ADAPTER_FINGERPRINT_MISMATCH", cell5)

        self.assertIn('"--phase3-planning"', cell6)
        self.assertIn('"--source-planning-data-dir"', cell6)
        self.assertNotIn("--native-acceptance-gate", cell6)

        self.assertIn("phase3_native_execution_evidence_claimed", cell7)
        sft_source = (ROOT / "training" / "nextai" / "operator_phase3" / "prepare_action_plan_sft.py").read_text(encoding="utf-8")
        self.assertIn("requires_clarification", sft_source)
        self.assertIn("mutation_permitted", sft_source)
        self.assertIn("clarification_questions", sft_source)
        self.assertIn("NOT_EXECUTED_PLANNING_ONLY", (ROOT / "training" / "nextai" / "operator_phase3" / "prepare_action_plan_sft.py").read_text(encoding="utf-8"))
        self.assertIn("native_connector_acceptance_gate_sha256", (ROOT / "training" / "nextai" / "train_nextai.py").read_text(encoding="utf-8"))

    def test_native_execution_trace_training_keeps_four_host_gate(self):
        trainer = (ROOT / "training" / "nextai" / "train_nextai.py").read_text(encoding="utf-8")
        self.assertIn(
            "Native-execution Phase 3 requires the four-host native desktop acceptance PASS report.",
            trainer,
        )
        self.assertIn("if args.phase3 and args.native_acceptance_gate is None:", trainer)
        self.assertIn("validate_native_connector_acceptance_gate(args.native_acceptance_gate)", trainer)
        self.assertIn("if args.phase3_planning and args.native_acceptance_gate is not None:", trainer)
        self.assertIn("planning-supervision training must not claim or require a native desktop acceptance gate.", trainer.lower())

    def test_phase2_final_adapter_dataset_zip_is_safely_extracted_before_hash_search(self):
        cell2 = cell_source(self.notebook, 2)
        self.assertIn("safe_extract_zip", cell2)
        self.assertIn("phase2-final.zip", cell2)
        self.assertIn("UNSAFE_PHASE2_ZIP_MEMBER", cell2)
        self.assertIn("archive.extractall(destination)", cell2)
        self.assertIn("PHASE2_FINAL_ADAPTER_ZIP_EXTRACTED=PASS", cell2)
        cell4 = cell_source(self.notebook, 4)
        self.assertIn("search_roots = (INPUT_ROOT, WORK_ROOT)", cell4)

    def test_phase3_kernel_metadata_attaches_phase2_lineage_and_separate_planning_dataset(self):
        metadata_path = NOTEBOOK.with_name("kernel-metadata.json")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        self.assertEqual(
            metadata["dataset_sources"],
            [
                "habeeblateef/nextai-phase2-final-adapter-verified-20261228",
                "habeeblateef/nextai-phase3-planning-supervision-6000",
            ],
        )
        notebook_kaggle = self.notebook.get("metadata", {}).get("kaggle", {})
        self.assertEqual(
            notebook_kaggle.get("dataSources"),
            [
                {
                    "sourceId": "habeeblateef/nextai-phase2-final-adapter-verified-20261228",
                    "sourceType": "dataset",
                },
                {
                    "sourceId": "habeeblateef/nextai-phase3-planning-supervision-6000",
                    "sourceType": "dataset",
                },
            ],
        )
        self.assertEqual(metadata["enable_gpu"], True)
        self.assertEqual(metadata["machine_shape"], "NvidiaTeslaT4")

    def test_preflight_fetches_immutable_validated_source_commit(self):
        cell3 = cell_source(self.notebook, 3)
        self.assertGreater(cell3.count("\n"), 10, "preflight cell must retain real line breaks")
        self.assertIn(f'SOURCE_COMMIT = "{EXPECTED_SOURCE_COMMIT}"', cell3)
        self.assertIn('"fetch", "--depth", "1"', cell3)
        self.assertIn('"checkout", "--detach", "FETCH_HEAD"', cell3)
        self.assertIn("PLANNING_MANIFEST_BUILDER", cell3)
        self.assertIn("PLANNING_NESTED_CONTRACTS", cell3)
        self.assertIn("STRUCTURAL_REQUEST_VALIDATOR", cell3)
        self.assertIn("STRUCTURAL_RESULT_VALIDATOR", cell3)
        self.assertIn("STRUCTURAL_DRAWING_PLAN_VALIDATOR", cell3)
        self.assertIn("ENGINEERING_CODE_BASIS_VALIDATOR", cell3)
        self.assertIn("NEXTAI_MULTIDISCIPLINE_CODE_BASIS_CURRICULUM", cell3)
        self.assertIn("NEXTAI_CROSS_DISCIPLINE_DRAWING_CURRICULUM", cell3)
        self.assertIn("structural_calculation_result.v2.schema.json", cell3)
        self.assertIn("structural_calculation_request.v3.schema.json", cell3)
        self.assertIn("structural_code_profiles.v1.json", cell3)
        self.assertIn("PHASE3_NESTED_NATIVE_TOOL_CONTRACT_REGISTRY=PASS", cell3)
        self.assertIn("test_phase3_action_plan_dataset.py", cell3)
        self.assertIn("test_phase3_structural_orchestration.py", cell3)
        self.assertIn("test_phase3_structural_calculation_result.py", cell3)
        self.assertIn("test_phase3_30000_candidate.py", cell3)
        self.assertIn("test_engineering_discipline_code_basis.py", cell3)
        self.assertIn("test_phase3_structural_native_drawing_plan.py", cell3)
        self.assertIn("test_phase3_cross_discipline_drawing_curriculum.py", cell3)
        self.assertNotIn("SOURCE_BRANCH =", cell3)

    def test_training_profile_keeps_six_thousand_step_planning_budget_separate(self):
        profile_path = ROOT / "training" / "nextai" / "operator_phase3" / "phase3_training_budget.v1.json"
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
        planning = profile["planning_supervision"]
        self.assertEqual(planning["optimizer_steps"], 6000)
        self.assertEqual(planning["planned_train_records"], 2400)
        self.assertEqual(planning["planned_validation_records"], 298)
        self.assertEqual(planning["planned_test_records"], 298)
        self.assertFalse(planning["native_execution_receipts_required"])
        self.assertFalse(planning["four_host_desktop_acceptance_required"])
        self.assertIn("native_execution_trace_launch_gate", profile["optimizer_steps"])
        self.assertIn("planning_supervision_launch_gate", profile["optimizer_steps"])


if __name__ == "__main__":
    unittest.main()
