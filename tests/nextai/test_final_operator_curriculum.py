from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILDER_DIR = ROOT / "training" / "nextai" / "final-operator-training"
sys.path.insert(0, str(BUILDER_DIR))

import build_final_operator_curriculum as curriculum


class FinalOperatorCurriculumTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="nextai-final-operator-")
        cls.output = Path(cls.temp.name) / "corpus"
        cls.manifest = curriculum.build(cls.output, seed=350017, skip_images=False)
        cls.rows = {
            split: [
                json.loads(line)
                for line in (cls.output / f"{split}.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            for split in ("train", "validation", "test")
        }

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_exact_split_and_total_counts(self):
        self.assertEqual(self.manifest["records"], {"train": 576, "validation": 128, "test": 128})
        self.assertEqual(self.manifest["total_records"], 832)
        self.assertEqual(self.manifest["skill_families"], 26)
        self.assertEqual(sum(len(rows) for rows in self.rows.values()), 832)

    def test_all_four_hosts_are_represented_in_every_split(self):
        expected = {"autocad", "revit", "freecad", "bimcraft"}
        for split, rows in self.rows.items():
            self.assertEqual({row["application"] for row in rows}, expected)
            self.assertEqual(set(self.manifest["host_counts"][split]), expected)
            self.assertTrue(all(count > 0 for count in self.manifest["host_counts"][split].values()))

    def test_skill_families_are_held_out_as_groups(self):
        split_skills = {
            split: {row["curriculum_skill_id"] for row in rows}
            for split, rows in self.rows.items()
        }
        self.assertFalse(split_skills["train"] & split_skills["validation"])
        self.assertFalse(split_skills["train"] & split_skills["test"])
        self.assertFalse(split_skills["validation"] & split_skills["test"])
        self.assertEqual(
            {key: len(value) for key, value in split_skills.items()},
            {"train": 18, "validation": 4, "test": 4},
        )

    def test_all_eight_interaction_modes_are_present_per_host_and_split(self):
        expected = {mode[0] for mode in curriculum.MODES}
        for split, rows in self.rows.items():
            self.assertEqual({row["scenario_mode"] for row in rows}, expected)
            for host in curriculum.HOSTS:
                modes = {row["scenario_mode"] for row in rows if row["application"] == host}
                self.assertEqual(modes, expected)

    def test_training_contains_operator_history_skills_and_all_curriculum_stages(self):
        training_skills = {row["curriculum_skill_id"] for row in self.rows["train"]}
        self.assertTrue({
            "native-object-inspection",
            "live-capability-discovery",
            "in-place-revision",
            "multi-host-workflow",
        }.issubset(training_skills))
        training_stages = {row["curriculum_stage"] for row in self.rows["train"]}
        self.assertTrue({"cad_bim_fluency", "engineering_disciplines", "operator_methods"}.issubset(training_stages))
        validation_stages = {row["curriculum_stage"] for row in self.rows["validation"]}
        test_stages = {row["curriculum_stage"] for row in self.rows["test"]}
        self.assertTrue({"cad_bim_fluency", "operator_methods"}.issubset(validation_stages))
        self.assertTrue({"cad_bim_fluency", "engineering_disciplines", "operator_methods"}.issubset(test_stages))

    def test_3d_is_the_default_and_l0_does_not_fake_native_execution(self):
        for rows in self.rows.values():
            for row in rows:
                self.assertEqual(row["evidence_level"], "L0_authored_learning_example")
                self.assertFalse(row["native_execution_claimed"])
                self.assertEqual(row["native_execution"]["tool_schemas_included"], False)
                self.assertEqual(row["native_execution"]["claimed"], False)
                assistant = json.loads(row["messages"][-1]["content"])
                self.assertEqual(assistant["plan"], [])
                self.assertEqual(assistant["brief_updates"]["modelling_mode"], "3d_default")
                user = row["messages"][1]["content"]
                self.assertIn('"available_tools": []', user)
                self.assertIn("exact live schema", user.lower())

    def test_images_are_real_unique_schematic_assets_and_not_screenshots(self):
        images = []
        for rows in self.rows.values():
            for row in rows:
                self.assertEqual(len(row["images"]), 1)
                image_path = self.output / row["images"][0]
                self.assertTrue(image_path.is_file(), image_path)
                with curriculum.Image.open(image_path) as image:
                    self.assertEqual(image.size, (960, 620))
                    self.assertEqual(image.format, "PNG")
                images.append(image_path)
        self.assertEqual(len(images), 832)
        self.assertEqual(len({path.name for path in images}), 832)
        self.assertEqual(self.manifest["images"], 832)
        self.assertEqual(self.manifest["unique_image_files"], 832)
        self.assertTrue(self.manifest["images_are_schematic"])

    def test_manifest_explicitly_forbids_l0_execution_claims_and_test_training(self):
        policy = self.manifest["training_policy"]
        self.assertFalse(policy["test_split_used_for_gradient_updates"])
        self.assertFalse(policy["validation_split_used_for_gradient_updates"])
        self.assertEqual(policy["native_writes_without_live_tool_schema"], "forbidden")
        self.assertTrue(policy["revision_history_is_distinct_from_camera_navigation"])


if __name__ == "__main__":
    unittest.main()
