from __future__ import annotations

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
CANDIDATE_PATH = (
    ROOT / "training" / "nextai" / "operator_phase3" / "phase3_training_30000_candidate.v1.json"
)
ACTIVE_BUDGET_PATH = (
    ROOT / "training" / "nextai" / "operator_phase3" / "phase3_training_budget.v1.json"
)


class Phase3ThirtyThousandCandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.candidate = json.loads(CANDIDATE_PATH.read_text(encoding="utf-8"))
        cls.active_budget = json.loads(ACTIVE_BUDGET_PATH.read_text(encoding="utf-8"))

    def test_ten_stage_candidate_totals_exactly_30000_steps(self):
        stages = self.candidate["stages"]
        self.assertEqual(len(stages), 10)
        self.assertEqual(sum(stage["steps"] for stage in stages), 30000)
        self.assertEqual(stages[0]["start"], 1)
        self.assertEqual(stages[-1]["end"], 30000)
        for prior, current in zip(stages, stages[1:]):
            self.assertEqual(prior["end"] + 1, current["start"])
        for stage in stages:
            self.assertEqual(stage["end"] - stage["start"] + 1, stage["steps"])
            self.assertEqual(sum(stage["host_steps"].values()), stage["steps"])

    def test_candidate_links_detailed_native_drawing_curriculum(self):
        path = self.candidate["discipline_drawing_curriculum"]
        curriculum = json.loads((ROOT / path).read_text(encoding="utf-8"))
        self.assertIn("resize_existing_window", curriculum["architecture"]["editing_tasks"])
        self.assertIn("move_existing_door", curriculum["architecture"]["editing_tasks"])
        self.assertIn("circuit", " ".join(curriculum["electrical"]["system_inventory"]))
        self.assertIn("soil and waste drainage", curriculum["plumbing"]["system_inventory"])
        self.assertIn("coordinate ceiling zones", " ".join(curriculum["hvac_mechanical_services"]["workflow"]))
        self.assertEqual(
            set(curriculum["mechanical_components"]["target_hosts"]),
            {"autocad", "freecad"},
        )
        self.assertIn(
            "source dimensions",
            " ".join(curriculum["shared_verification"]["documentation"]),
        )

    def test_candidate_covers_all_required_learning_areas(self):
        names = {stage["name"] for stage in self.candidate["stages"]}
        self.assertTrue(any("architectural_drawing" in name for name in names))
        self.assertTrue(any("architectural_existing_model_editing" in name for name in names))
        self.assertTrue(any("structural_design_orchestration" in name for name in names))
        self.assertTrue(any("electrical" in name for name in names))
        self.assertTrue(any("plumbing" in name for name in names))
        self.assertTrue(any("hvac_mechanical_services" in name for name in names))
        self.assertTrue(any("mechanical_parts" in name for name in names))
        self.assertTrue(any("native_edit_undo" in name for name in names))
        self.assertEqual(
            self.candidate["structural_coverage"]["storeys_above_ground_supported"],
            [0, 1, 2, 3, 4, 5],
        )
        self.assertEqual(
            set(self.candidate["structural_coverage"]["reinforcement_outputs"]),
            {
                "slab main/distribution bars; bottom-X/bottom-Y/top-X/top-Y where applicable",
                "beam top/bottom longitudinal bars and stirrups/shear links",
                "column longitudinal bars and ties/confinement links",
                "foundation bars, starters/dowels and anchorage where applicable",
                "bar marks, diameter, spacing, cover, laps, development, curtailment and schedules",
                "sections, hooks/bends and bar-bending schedule",
            },
        )

    def test_structural_drawing_package_covers_roof_reinforcement_and_cantilevers(self):
        rules = self.candidate["structural_drawing_package_rules"]
        self.assertIn("structural_foundation_plan", rules["common_required_sheets"])
        self.assertIn("structural_reinforcement_details", rules["common_required_sheets"])
        self.assertIn("structural_bar_bending_schedule", rules["common_required_sheets"])
        self.assertEqual(
            set(rules["roof_system_requirement"]["accepted_alternatives"]),
            {"structural_roof_slab_plan", "structural_roof_framing_plan"},
        )
        self.assertEqual(rules["bungalow"]["storeys_above_ground"], 0)
        self.assertIn(
            "no invented intermediate suspended floor slab",
            rules["bungalow"]["required_understanding"][3],
        )
        self.assertEqual(
            rules["multi_storey"]["storeys_above_ground_supported"],
            [1, 2, 3, 4, 5],
        )
        self.assertIn(
            "anchorage/development and support-zone detailing",
            rules["cantilever"]["mandatory_external_checks"],
        )
        self.assertIn(
            "The bar-bending schedule must cross-reference element marks, bar marks, diameter, shape, cut length and quantity.",
            rules["reinforcement_schedule_rules"],
        )

    def test_candidate_has_a_structural_drawing_plan_contract_but_not_live_execution(self):
        candidate = self.candidate["implementation_readiness"]["30000_candidate_only"]
        self.assertEqual(
            candidate["external_result_to_host_specific_structural_detail_action_plan_training"],
            "PLAN_SCHEMA_AND_VALIDATOR_IMPLEMENTED; LIVE_HOST_TOOL_MAPPINGS_AND_SFT_NOT_CONNECTED",
        )
        self.assertTrue((ROOT / "training" / "nextai" / "operator_phase3" / "structural_native_drawing_plan.v1.schema.json").exists())
        self.assertTrue((ROOT / "training" / "nextai" / "operator_phase3" / "validate_structural_native_drawing_plan.py").exists())
        self.assertIn("real host receipts", self.candidate["implementation_readiness"]["next_candidate_gates"][-1])

    def test_candidate_requires_exact_project_selected_codes_for_every_discipline(self):
        policy = self.candidate["code_basis_policy"]
        self.assertIn("architecture", policy["scope"])
        self.assertIn("electrical", policy["scope"])
        self.assertIn("plumbing", policy["scope"])
        self.assertIn("hvac", policy["scope"])
        self.assertIn("mechanical_component", policy["scope"])
        self.assertIn("structural", policy["scope"])
        self.assertIn("No universal or remembered-code default", policy["selection_rule"])
        self.assertIn("exact standard, edition, clause", policy["formula_rule"])
        self.assertEqual(
            self.candidate["implementation_readiness"]["30000_candidate_only"]["multi_discipline_code_basis_contract"],
            "SCHEMA_REGISTRY_VALIDATOR_AND_11_FAMILY_SFT_CONTEXT_INTEGRATION_IMPLEMENTED",
        )

    def test_candidate_links_roof_aware_structural_request_result_and_drawing_contracts(self):
        structural = self.candidate["structural_coverage"]
        self.assertTrue((ROOT / structural["request_schema"]).exists())
        self.assertTrue((ROOT / structural["calculation_result_schema"]).exists())
        self.assertTrue((ROOT / structural["calculation_result_validator"]).exists())
        self.assertTrue((ROOT / structural["native_drawing_plan_schema"]).exists())
        self.assertTrue((ROOT / structural["native_drawing_plan_validator"]).exists())
        self.assertTrue((ROOT / structural["transmission_receipt_schema"]).exists())
        self.assertTrue((ROOT / structural["transmission_receipt_validator"]).exists())
        data = self.candidate["data_coverage"]
        self.assertTrue((ROOT / data["candidate_record_schema"]).exists())
        self.assertTrue((ROOT / data["candidate_dataset_validator"]).exists())
        self.assertTrue((ROOT / data["candidate_manifest_schema"]).exists())
        self.assertTrue((ROOT / data["candidate_sft_manifest_schema"]).exists())
        self.assertTrue((ROOT / data["candidate_sft_builder"]).exists())
        workflow = " ".join(structural["external_calculation_workflow"]).lower()
        self.assertIn("explicit user authorization", workflow)
        self.assertIn("normalized-result hash", workflow)
        self.assertIn("steel_truss", structural["roof_systems_supported"])
        self.assertIn("reinforced_concrete_roof_slab", structural["roof_systems_supported"])

    def test_candidate_record_quotas_match_30000_step_training_design(self):
        coverage = self.candidate["data_coverage"]
        self.assertEqual(coverage["split_record_targets"], {
            "train": 12000,
            "validation": 1500,
            "test": 1500,
        })
        self.assertEqual(coverage["expected_total_records"], 15000)
        self.assertEqual(sum(coverage["split_reference_group_targets"].values()), 3915)
        for split, families in coverage["family_group_targets"].items():
            record_count = sum(
                group_count * len(coverage["reference_group_family_hosts"][family])
                for family, group_count in families.items()
            )
            self.assertEqual(record_count, coverage["split_record_targets"][split])

    def test_mechanical_part_training_is_not_fabricated_for_unsupported_hosts(self):
        hosts = self.candidate["data_coverage"]["reference_group_family_hosts"][
            "mechanical_component_assembly"
        ]
        self.assertEqual(set(hosts), {"autocad", "freecad"})

    def test_candidate_is_not_misrepresented_as_a_training_ready_dataset(self):
        readiness = self.candidate["implementation_readiness"]
        candidate = readiness["30000_candidate_only"]
        self.assertTrue(candidate["candidate_specific_dataset_validator"].startswith("IMPLEMENTED_RECORD_SCHEMA"))
        self.assertTrue(candidate["candidate_specific_sft_builder_for_all_11_task_families"].startswith("IMPLEMENTED_SEPARATE_MULTIMODAL_BUILDER"))
        self.assertTrue(candidate["candidate_specific_sft_builder_for_all_11_task_families"].startswith("IMPLEMENTED_SEPARATE_MULTIMODAL_BUILDER"))
        self.assertEqual(candidate["external_result_to_host_specific_structural_detail_action_plan_training"], "PLAN_SCHEMA_AND_VALIDATOR_IMPLEMENTED; LIVE_HOST_TOOL_MAPPINGS_AND_SFT_NOT_CONNECTED")
        self.assertTrue(candidate["candidate_kaggle_notebook_and_resume_receipt"].startswith("IMPLEMENTED_SEPARATE_CANDIDATE_NOTEBOOK"))
        self.assertIn("DATASET_PUBLICATION_AND_GPU_LAUNCH_STILL_BLOCKED", candidate["candidate_kaggle_notebook_and_resume_receipt"])
        self.assertEqual(candidate["reviewed_source_records_and_images"], "NOT_YET_ASSEMBLED")
        self.assertIn("does not prove mathematical engineering correctness", readiness["evidence_boundary"][0])

    def test_gpu_split_is_a_benchmark_dependent_candidate_not_a_time_promise(self):
        quota = self.candidate["quota_plan"]
        self.assertEqual(quota["desired_split"]["current_window_step_target"], 20000)
        self.assertEqual(quota["desired_split"]["january_2_window_step_target"], 10000)
        self.assertEqual(quota["status"], "UNVERIFIED_THROUGHPUT_TARGET_NOT_A_RUNTIME_PROMISE")
        self.assertTrue(quota["no_runtime_estimate_without_benchmark"])

    def test_candidate_does_not_change_the_active_6000_step_training_guard(self):
        active = self.active_budget["optimizer_steps"]
        self.assertEqual(active["planned_additional_steps"], 6000)
        self.assertEqual(active["target_global_step"], 6000)
        self.assertEqual(
            self.candidate["active_guard_policy"]["current_active_phase3_additional_step_guard"],
            6000,
        )
        self.assertFalse(self.candidate["active_guard_policy"]["change_active_guard"])
        self.assertEqual(
            self.candidate["status"],
            "CANDIDATE_DEFINED_DATASET_AND_GPU_PREFLIGHT_NOT_YET_PASSED_LAUNCH_NOT_AUTHORIZED",
        )



    def test_twenty_thousand_plus_ten_thousand_quota_windows_cover_exactly_30000(self):
        quota = self.candidate["quota_plan"]
        split = quota["desired_split"]
        self.assertEqual(split["current_window_step_target"], 20000)
        self.assertEqual(split["january_2_window_step_target"], 10000)
        self.assertEqual(split["current_window_step_target"] + split["january_2_window_step_target"], 30000)
        self.assertTrue(quota["windows_are_separate_not_stacked"])
        self.assertTrue(quota["no_runtime_estimate_without_benchmark"])
        self.assertIn("checkpoint", " ".join(quota["rules"]).lower())
        self.assertIn("resume", " ".join(quota["rules"]).lower())

    def test_host_step_totals_cover_all_30000_updates_without_losing_a_host(self):
        totals = {}
        for stage in self.candidate["stages"]:
            for host, steps in stage["host_steps"].items():
                totals[host] = totals.get(host, 0) + steps
        self.assertEqual(set(totals), {"autocad", "revit", "freecad", "bimcraft"})
        self.assertEqual(sum(totals.values()), 30000)
        self.assertEqual(totals, {"autocad": 10956, "revit": 9454, "freecad": 5546, "bimcraft": 4044})

    def test_structural_cases_cover_bungalow_multistorey_and_cantilever(self):
        structural = self.candidate["structural_coverage"]
        bungalow = structural["archetypes"]["bungalow"]["required_concepts"]
        multi = structural["archetypes"]["multi_storey"]["required_concepts"]
        cantilever = structural["archetypes"]["cantilever"]["required_concepts"]
        self.assertTrue(any("ground-bearing slab" in item for item in bungalow))
        self.assertTrue(any("no invented intermediate suspended floor slab" in item for item in bungalow))
        self.assertTrue(any("level-by-level" in item for item in multi))
        self.assertTrue(any("load path" in item for item in multi))
        self.assertTrue(any("anchorage/development" in item for item in cantilever))
        self.assertGreaterEqual(structural["archetypes"]["cantilever"]["minimum_share_of_structural_cases"], 0.3)
        self.assertEqual(
            self.candidate["structural_drawing_package_rules"]["reinforcement_schedule_rules"][0],
            "Every beam mark must map to top/bottom main reinforcement and links/stirrups as returned by the calculation model.",
        )

if __name__ == "__main__":
    unittest.main()
