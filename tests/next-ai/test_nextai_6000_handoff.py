from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from smoke_nextai_model import acceptance_system_prompt


class NextAI6000StepHandoffTests(unittest.TestCase):
    def test_posttraining_metadata_uses_the_completed_kaggle_training_kernel(self):
        metadata = json.loads(
            (ROOT / "ops/kaggle/nextai-posttraining/kernel-metadata.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            metadata["kernel_sources"],
            ["habeeblateef/nextai-qwen3-5-cad-bim-priority-training"],
        )
        self.assertEqual(
            metadata["id"],
            "habeeblateef/nextai-qwen3-5-cad-bim-priority-posttraining-6000",
        )
        import re
        generated_slug = re.sub(r"[^a-z0-9]+", "-", metadata["title"].casefold()).strip("-")
        self.assertEqual(metadata["id"].split("/", 1)[1], generated_slug)

    def test_export_notebook_verifies_six_thousand_steps_and_exports_the_correct_bundle(self):
        notebook = json.loads(
            (ROOT / "ops/kaggle/nextai-posttraining/nextai_post_training_evaluation.ipynb").read_text(
                encoding="utf-8"
            )
        )
        source = "\n".join(
            "".join(cell.get("source", []))
            if isinstance(cell.get("source", []), list)
            else str(cell.get("source", ""))
            for cell in notebook.get("cells", [])
        )
        self.assertIn("actual_optimizer_steps", source)
        self.assertIn("!=6000", source)
        self.assertIn("kaggle_execution_receipt.json", source)
        self.assertIn("nextai-step6000-q4-k-m-q8-projector.tar.gz", source)
        self.assertIn("'optimizer_steps':6000", source)
        self.assertNotIn("optimizer_steps_completed,0))!=3000", source)

    def test_application_runtime_requires_six_thousand_step_release_candidate(self):
        package = (ROOT / "scripts/package_nextai_runtime.py").read_text(encoding="utf-8")
        installer = (ROOT / "scripts/install_nextai_runtime.py").read_text(encoding="utf-8")
        runtime = (ROOT / "apps/Next3DLauncher/nextai_runtime.py").read_text(encoding="utf-8")
        self.assertIn("nextai-step6000-q4-k-m-q8-projector.tar.gz", package)
        self.assertIn("!= 6000", installer)
        self.assertIn("!= 6000", runtime)
        self.assertNotIn("!= 3000", installer)
        self.assertNotIn("!= 3000", runtime)

    def test_live_operator_prompt_is_not_mistaken_for_an_empty_plan_example(self):
        prompt = acceptance_system_prompt()
        self.assertIn("plan: []", prompt)
        self.assertIsNone(re.search(r'["\\']plan["\\']\\s*:\\s*\\[\\s*\\]', prompt))

    def test_bedroom_benchmark_uses_only_the_two_native_tools_it_measures(self):
        macro = (ROOT / "training/nextai/nextcad_bedroom_virtual_acceptance.FCMacro").read_text(encoding="utf-8")
        self.assertIn('"available_tools": available', macro)
        self.assertIn('"create_arch_wall", "create_part_box"', macro)
        self.assertIn('separators=(",", ":")', macro)
        self.assertNotIn('json.dumps(context, ensure_ascii=False)', macro)

    def test_freecad_bedroom_and_operation_suites_are_independent(self):
        workflow = (ROOT / ".github/workflows/nextai-posttraining-evaluation.yml").read_text(encoding="utf-8")
        self.assertGreaterEqual(workflow.count("steps.freecad_baseline.outcome == 'success'"), 2)
        self.assertIn("--keep-runtime", workflow)
        self.assertIn("nextai-freecad-native-operation-acceptance_projects/*.FCStd", workflow)

    def test_model_driven_freecad_bedroom_uses_real_provider_and_native_dispatch(self):
        macro = (ROOT / "training/nextai/nextcad_bedroom_virtual_acceptance.FCMacro").read_text(encoding="utf-8")
        runner = (ROOT / "scripts/run_nextcad_ai_bedroom_acceptance.py").read_text(encoding="utf-8")
        self.assertIn("provider.chat", macro)
        self.assertIn("tool_registry.execute_approved_plan", macro)
        self.assertIn("create_arch_wall", macro)
        self.assertIn("create_part_box", macro)
        self.assertIn("App.closeDocument", macro)
        self.assertIn("App.openDocument", macro)
        self.assertIn("optimizer_steps", runner)
        self.assertIn("NEXTAI_N_GPU_LAYERS", runner)
        self.assertIn('NEXTAI_MAX_RESPONSE_TOKENS"] = "2048"', runner)


if __name__ == "__main__":
    unittest.main(verbosity=2)
