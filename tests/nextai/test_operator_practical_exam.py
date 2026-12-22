from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHASE2 = ROOT / "training/nextai/operator_phase2"
PROFILE = json.loads((PHASE2 / "operator_training_profile.v2.json").read_text(encoding="utf-8"))
TOOL_MAP = json.loads((PHASE2 / "native_tool_map.v1.json").read_text(encoding="utf-8"))
EXAM = json.loads((PHASE2 / "operator_practical_exam.v1.json").read_text(encoding="utf-8"))
SCHEDULE = json.loads((PHASE2 / "operator_step_curriculum.v1.json").read_text(encoding="utf-8"))
SOURCES = json.loads((PHASE2 / "curated_source_register.v1.json").read_text(encoding="utf-8"))
REPORT_SCHEMA = json.loads((ROOT / "schemas/nextai-posttraining-native-operator-report.v1.schema.json").read_text(encoding="utf-8"))

HOSTS = ("autocad", "freecad", "revit", "bimcraft")
SHAPES = {
    "rectangular", "l_shaped", "c_shaped", "u_shaped", "t_shaped",
    "stepped", "irregular_polygon", "asymmetric", "cut_through",
}


class NativeOperatorPracticalExamTests(unittest.TestCase):
    def test_only_the_four_supported_hosts_are_in_scope(self):
        self.assertEqual(tuple(EXAM["supported_hosts"]), HOSTS)
        self.assertIn("nextcad", EXAM["excluded_hosts"])
        self.assertEqual(set(EXAM["hosts"]), set(HOSTS))
        self.assertEqual(set(TOOL_MAP["host_tools"]), set(HOSTS))

    def test_each_host_exam_covers_every_profile_test_family(self):
        required = set(PROFILE["required_test_families"])
        for host in HOSTS:
            with self.subTest(host=host):
                tasks = EXAM["hosts"][host]["tasks"]
                families = {task["scenario_family"] for task in tasks}
                self.assertTrue(required.issubset(families), sorted(required - families))
                self.assertEqual(EXAM["hosts"][host]["task_count"], len(tasks))

    def test_each_host_has_all_nine_footprint_shapes(self):
        for host in HOSTS:
            with self.subTest(host=host):
                task = next(
                    item for item in EXAM["hosts"][host]["tasks"]
                    if item["scenario_family"] == "footprint_shape_generalization"
                )
                self.assertEqual(set(task["subcases"]), SHAPES)

    def test_all_practical_cases_require_live_tools_and_native_round_trip_evidence(self):
        required_evidence = {
            "live_tool_schema_snapshot",
            "native_operation_receipts",
            "resulting_native_object_ids",
            "post_operation_geometry_or_relationship_validation",
            "saved_native_project_sha256",
            "close_reopen_receipt",
            "post_reopen_validation",
        }
        for host in HOSTS:
            for task in EXAM["hosts"][host]["tasks"]:
                with self.subTest(host=host, task=task["id"]):
                    self.assertTrue(task["must_use_live_discovered_tools"])
                    self.assertTrue(required_evidence.issubset(set(task["required_evidence"])))
                    self.assertEqual(task["scoring"]["total"], 100)
                    self.assertIn("PASS", task["pass_rule"])
                    self.assertIn("save", task["pass_rule"].lower())
                    self.assertTrue(task["critical"])

    def test_exam_enforces_all_critical_cases_and_95_percent_floor(self):
        policy = EXAM["global_acceptance"]
        self.assertEqual(policy["minimum_overall_score"], 95)
        self.assertEqual(policy["minimum_each_host_score"], 95)
        self.assertTrue(policy["critical_cases_must_all_pass"])
        self.assertTrue(policy["native_save_close_reopen_must_pass"])

    def test_step_schedule_is_exactly_10000_contiguous_steps(self):
        stages = SCHEDULE["ordered_stages"]
        self.assertEqual(sum(item["steps"]["count"] for item in stages), 10000)
        self.assertEqual(stages[0]["steps"]["start"], 1)
        self.assertEqual(stages[-1]["steps"]["end"], 10000)
        for left, right in zip(stages, stages[1:]):
            self.assertEqual(left["steps"]["end"] + 1, right["steps"]["start"])
        self.assertEqual(SCHEDULE["host_sampling_share"], {
            "autocad": 35, "revit": 35, "freecad": 15, "bimcraft": 15
        })
        self.assertEqual(sum(SCHEDULE["host_sampling_share"].values()), 100)
        self.assertEqual(SCHEDULE["record_sampling_policy"]["unique_native_training_records"], 7600)

    def test_stage_curriculum_covers_native_tool_and_design_domains(self):
        text = json.dumps(SCHEDULE).lower()
        for required in (
            "line", "arc", "polyline", "selection", "sketcher", "partdesign",
            "pad", "pocket", "revolution", "fillet", "chamfer", "column",
            "stair", "roof", "elevation", "section", "electrical", "hvac",
            "plumbing", "save", "reopen",
        ):
            with self.subTest(required=required):
                self.assertIn(required, text)

    def test_tool_map_keeps_host_specific_semantics_separate(self):
        acad = TOOL_MAP["host_tools"]["autocad"]
        freecad = TOOL_MAP["host_tools"]["freecad"]
        revit = TOOL_MAP["host_tools"]["revit"]
        bimcraft = TOOL_MAP["host_tools"]["bimcraft"]
        self.assertTrue(any(item["intent"] == "line" for item in acad["drafting_commands"]))
        self.assertTrue(any(item["intent"] == "arc" for item in acad["drafting_commands"]))
        self.assertTrue(any(item["intent"] == "object_selection" for item in acad["drafting_commands"]))
        self.assertTrue(any(item["intent"] == "native_sketch" for item in freecad["sketcher"]))
        self.assertTrue(any(item["intent"] == "geometric_constraints" for item in freecad["sketcher"]))
        freecad_features = {item["intent"] for item in freecad["part_design"]}
        self.assertTrue({"pad", "pocket", "revolve", "fillet_and_chamfer"}.issubset(freecad_features))
        revit_arch = {item["intent"] for item in revit["architecture"]}
        self.assertTrue({"architectural_and_structural_columns", "native_3d_stairs", "floors_and_roofs"}.issubset(revit_arch))
        self.assertTrue(any(item["intent"] == "hvac" for item in revit["mep"]))
        self.assertTrue(any(item["intent"] == "plumbing" for item in revit["mep"]))
        bimcraft_ids = set(bimcraft["command_ids_from_reference_catalogue"])
        self.assertTrue({"column", "structural_column", "detail_line", "duct", "pipe", "circuit"}.issubset(bimcraft_ids))
        self.assertIn("live", bimcraft["discovery"].lower())

    def test_bimcraft_architectural_and_structural_columns_are_distinct(self):
        ids = set(TOOL_MAP["host_tools"]["bimcraft"]["command_ids_from_reference_catalogue"])
        self.assertIn("column", ids)
        self.assertIn("structural_column", ids)
        source_catalog = ROOT / "docs/next-ai/catalogs/BIMCRAFT_NATIVE_COMMANDS.v1.json"
        catalogue = json.loads(source_catalog.read_text(encoding="utf-8"))
        definitions = {item["id"]: item for item in catalogue["commands"]}
        self.assertNotEqual(
            definitions["column"]["parameters"],
            definitions["structural_column"]["parameters"],
        )

    def test_housebench_is_external_held_out_and_never_a_training_source(self):
        housebench = next(
            item for item in SOURCES["selected_candidates"]
            if item["id"] == "housebench-planexam"
        )
        contamination_hold = next(
            item for item in SOURCES["hold_or_skip"]
            if item["id"] == "HouseBench-PlanExam-train-contamination"
        )
        self.assertEqual(housebench["status"], "selected_external_heldout_exam")
        self.assertEqual(contamination_hold["status"], "strictly_held_out")
        self.assertIn("never fine-tune", contamination_hold["reason"].lower())
        self.assertTrue(EXAM["exam_policy"]["train_test_isolation"].lower().find("housebench") >= 0)

    def test_cad_cua_zero_action_event_rows_are_not_native_traces(self):
        auto = next(
            item for item in SOURCES["selected_candidates"]
            if item["id"] == "cad-cua-autocad-sample"
        )
        freecad = next(
            item for item in SOURCES["selected_candidates"]
            if item["id"] == "cad-cua-freecad-sample"
        )
        self.assertEqual(auto["status"], "reference_only_not_native_trace")
        self.assertIn("action_events=0", auto["size"])
        self.assertEqual(freecad["status"], "hold_skip_large_no_action_trace")
        self.assertIn("action_events=0", freecad["size"])


    def test_every_required_train_scenario_has_one_explicit_curriculum_stage(self):
        mapping = SCHEDULE["scenario_family_to_stage"]
        required = set(PROFILE["required_train_families"])
        self.assertTrue(required.issubset(set(mapping)))
        for family in required:
            with self.subTest(family=family):
                self.assertIn(mapping[family], SCHEDULE["curriculum_stage_order"])
        for stage in SCHEDULE["curriculum_stage_order"]:
            self.assertTrue(any(value == stage for value in mapping.values()), stage)

    def test_dataset_builder_and_trainer_use_the_same_operator_stage_map(self):
        builder_path = PHASE2 / "phase2_dataset.py"
        trainer_path = ROOT / "training/nextai/train_nextai.py"
        builder_spec = importlib.util.spec_from_file_location("phase2_curriculum_builder", builder_path)
        builder = importlib.util.module_from_spec(builder_spec)
        assert builder_spec and builder_spec.loader
        builder_spec.loader.exec_module(builder)
        trainer_spec = importlib.util.spec_from_file_location("phase2_curriculum_trainer", trainer_path)
        trainer = importlib.util.module_from_spec(trainer_spec)
        assert trainer_spec and trainer_spec.loader
        trainer_spec.loader.exec_module(trainer)
        for family, stage in SCHEDULE["scenario_family_to_stage"].items():
            with self.subTest(family=family):
                self.assertEqual(builder.curriculum_stage_for_scenario(family), stage)
        self.assertTrue(set(builder.FAMILY_REQUIRED_CHECKS).issubset(
            set(SCHEDULE["scenario_family_to_stage"])
        ))
        self.assertEqual(
            builder.curriculum_stage_for_scenario("two_bedroom_variable_plot"),
            "architectural_reasoning_and_native_building",
        )
        self.assertEqual(list(trainer.PHASE2_STAGE_ORDER), SCHEDULE["curriculum_stage_order"])
        self.assertEqual(
            list(trainer.CURRICULUM_STAGE_ORDER[:len(SCHEDULE["curriculum_stage_order"])]),
            SCHEDULE["curriculum_stage_order"],
        )
        with self.assertRaisesRegex(ValueError, "missing an explicit staged curriculum label"):
            trainer.curriculum_stage_for_record({"phase": "operator_phase2", "record_id": "missing-stage"})

    def test_report_schema_requires_four_host_results_and_external_exam(self):
        self.assertEqual(REPORT_SCHEMA["properties"]["schema_version"]["const"], "1.0.0")
        required = set(REPORT_SCHEMA["required"])
        self.assertTrue({"training_run", "dataset", "training_metrics", "host_acceptance", "external_floorplan_exam", "package", "release_gate"}.issubset(required))
        host_report = REPORT_SCHEMA["properties"]["host_acceptance"]["properties"]
        self.assertEqual(set(host_report) - {"all_critical_cases_pass"}, set(HOSTS))
        self.assertIn("cases", REPORT_SCHEMA["$defs"]["host_report"]["required"])
        self.assertIn("save_reopen_pass", REPORT_SCHEMA["$defs"]["host_report"]["required"])


if __name__ == "__main__":
    unittest.main()
