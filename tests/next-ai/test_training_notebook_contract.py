from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NOTEBOOK = ROOT / "training" / "nextai" / "NextAI_Qwen35_Engineering_Student.ipynb"
RUNNER = ROOT / "training" / "nextai" / "run_large_scale_training.py"
KAGGLE_NOTEBOOK = ROOT / "training" / "nextai" / "kaggle" / "nextai_kaggle_training.ipynb"
POSTTRAINING_NOTEBOOK = ROOT / "ops" / "kaggle" / "nextai-posttraining" / "nextai_post_training_evaluation.ipynb"


class TrainingNotebookContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
        cls.code = [
            (cell.get("source", []) if isinstance(cell.get("source", []), str)
             else "".join(cell.get("source", [])))
            for cell in cls.notebook.get("cells", [])
            if cell.get("cell_type") == "code"
        ]

    def test_kaggle_notebook_pins_supported_unsloth_stack(self):
        notebook = json.loads(KAGGLE_NOTEBOOK.read_text(encoding="utf-8"))
        sources = [
            (cell.get("source", []) if isinstance(cell.get("source", []), str)
             else "".join(cell.get("source", [])))
            for cell in notebook.get("cells", [])
            if cell.get("cell_type") == "code"
        ]
        install = next((source for source in sources if "%pip install" in source), "")
        self.assertIn("'transformers==5.17.0'", install)
        self.assertIn("'trl==1.15.0'", install)
        self.assertNotIn("transformers==5.24.1", install)

    def test_notebook_uses_complete_audited_corpus_and_bounded_runner(self):
        source = next((item for item in self.code if "run_large_scale_training.py" in item), "")
        self.assertIn('"--data-archive"', source)
        self.assertIn('"--pilot"', source)
        self.assertIn('"--require-native-traces"', source)
        self.assertIn('"--skip-upload"', source)
        self.assertNotIn("prepare_public_corpora.py", source)
        self.assertNotIn('"--max-steps", "-1"', source)

    def test_notebook_requires_passing_archive_and_heldout_protection(self):
        source = "\n".join(self.code)
        self.assertIn("nextai-audited-training-corpus.zip", source)
        self.assertIn('audit.get("status") != "PASS"', source)
        self.assertIn('manifest.get("test_not_used_for_training") is not True', source)

    def test_notebook_persists_candidate_and_evaluation_reports(self):
        source = "\n".join(self.code)
        for item in (
            "training_result.json", "base_heldout_evaluation.json",
            "candidate_heldout_evaluation.json", "base_engineering_benchmark.json",
            "candidate_engineering_benchmark.json", "adapter",
        ):
            self.assertIn(item, source)

    def test_posttraining_export_discovers_unsloth_materialized_gguf_directory(self):
        notebook = json.loads(POSTTRAINING_NOTEBOOK.read_text(encoding="utf-8"))
        sources = [
            (cell.get("source", []) if isinstance(cell.get("source", []), str)
             else "".join(cell.get("source", [])))
            for cell in notebook.get("cells", [])
            if cell.get("cell_type") == "code"
        ]
        export = next((source for source in sources if "save_pretrained_gguf" in source), "")
        self.assertIn("GGUF_REQUEST_DIR", export)
        self.assertIn("OUTPUT_DIR.rglob('*.gguf')", export)
        self.assertIn("'Q4_K_M' in path.name.upper()", export)
        self.assertIn("'MMPROJ' not in path.name.upper()", export)
        self.assertIn("GGUF_DIR=q4_main_files[0].parent", export)
        compile(export, str(POSTTRAINING_NOTEBOOK), "exec")

    def test_runner_preserves_base_candidate_evaluation_and_independent_benchmark(self):
        runner = RUNNER.read_text(encoding="utf-8")
        for item in (
            "evaluate_nextai.py", "run_engineering_benchmark.py",
            "base_heldout_evaluation.json", "candidate_heldout_evaluation.json",
            "engineering_benchmark_comparison.json",
        ):
            self.assertIn(item, runner)


if __name__ == "__main__":
    unittest.main()
