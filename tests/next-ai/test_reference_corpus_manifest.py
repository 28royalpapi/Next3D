from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import download_nextai_reference_samples as downloader

MANIFEST = ROOT / "training/nextai/reference-corpus/CURATED_CAD_BIM_DRAWINGS.v1.json"
COMMANDS = ROOT / "docs/next-ai/catalogs/FOUR_APPLICATION_COMMAND_INVENTORY.v1.json"


class CuratedReferenceCorpusTests(unittest.TestCase):
    def test_manifest_has_eighteen_selected_native_examples(self):
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(data["total_selected_drawings"], 18)
        self.assertEqual(len(data["samples"]), 18)
        self.assertEqual(sum(x["application"] == "AutoCAD" for x in data["samples"]), 4)
        self.assertEqual(sum(x["application"].startswith("Revit") for x in data["samples"]), 7)
        self.assertEqual(sum(x["application"] == "AutoCAD-compatible DXF" for x in data["samples"]), 5)
        self.assertEqual(sum(x["discipline"] == "plumbing_mep" for x in data["samples"]), 2)

    def test_noncommercial_examples_are_explicitly_separated(self):
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
        cad_env = [x for x in data["samples"] if x["dataset"] == "markov-ai/cad-environments"]
        self.assertEqual(len(cad_env), 11)
        self.assertTrue(all(x["license"] == "CC-BY-NC-4.0" for x in cad_env))
        selected, skipped = downloader.select_files(data)
        self.assertEqual(skipped, 11)
        self.assertTrue(all(sample["license"] == "CC-BY-4.0" for sample, _ in selected))
        opted_in, skipped_opt_in = downloader.select_files(data, include_noncommercial_prototype=True)
        self.assertEqual(skipped_opt_in, 0)
        self.assertEqual(len(opted_in), 48)
        opted_in_with_context, _ = downloader.select_files(
            data, include_noncommercial_prototype=True, include_context=True
        )
        self.assertEqual(len(opted_in_with_context), 54)

    def test_manifest_excludes_videos_and_frame_event_archives(self):
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
        for sample in data["samples"]:
            for section in ("files", "context_files"):
                for item in sample.get(section, []):
                    self.assertFalse(item["path"].lower().endswith(".mp4"))
                    self.assertNotIn("frame_events.json", item["path"])

    def test_every_selected_file_has_exact_source_url_and_expected_size(self):
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
        for sample in data["samples"]:
            for item in sample["files"] + sample.get("context_files", []):
                prefix = f"https://huggingface.co/datasets/{sample['dataset']}/resolve/"
                self.assertTrue(item["download_url"].startswith(prefix))
                self.assertGreater(item["bytes"], 0)

    def test_downloader_dry_run_does_not_create_output_directory(self):
        with TemporaryDirectory() as temp:
            output = Path(temp) / "not-created"
            result = downloader.main(["--output", str(output), "--dry-run"])
            self.assertEqual(result, 0)
            self.assertFalse(output.exists())

    def test_command_inventory_counts_are_consistent(self):
        data = json.loads(COMMANDS.read_text(encoding="utf-8"))
        by_id = {item["id"]: item for item in data["applications"]}
        self.assertEqual(set(by_id), {"autocad", "revit", "bimcraft", "freecad"})
        self.assertEqual(by_id["autocad"]["current_nextai_capability_count"], len(by_id["autocad"]["current_nextai_capabilities"]))
        self.assertEqual(by_id["revit"]["current_nextai_capability_count"], len(by_id["revit"]["current_nextai_capabilities"]))
        self.assertEqual(by_id["bimcraft"]["current_catalogue_count"], len(by_id["bimcraft"]["current_catalogue_commands"]))
        self.assertEqual(by_id["freecad"]["current_nextai_tool_count"], len(by_id["freecad"]["current_nextai_tools"]))
        self.assertEqual(by_id["freecad"]["source_workbench_module_count"], 32)


if __name__ == "__main__":
    unittest.main()
