from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHASE3 = ROOT / "training" / "nextai" / "operator_phase3"
IMAGE_DIR = PHASE3 / "reference_images"
REGISTRY = PHASE3 / "reference_source_registry.v1.json"
INVENTORY = PHASE3 / "phase3_reference_asset_inventory.v1.json"
BUDGET = PHASE3 / "phase3_training_budget.v1.json"
CHALLENGES = PHASE3 / "two_blind_reconstruction_challenges.v1.json"
QUALITY_GATE = PHASE3 / "reference_drawing_quality_gate.md"


class Phase3ReferenceSourceGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
        cls.inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))
        cls.budget = json.loads(BUDGET.read_text(encoding="utf-8"))
        cls.challenges = json.loads(CHALLENGES.read_text(encoding="utf-8"))
        cls.gate = QUALITY_GATE.read_text(encoding="utf-8")

    def test_assistant_generated_floorplan_sheets_are_not_admitted(self):
        self.assertTrue(self.inventory["tracked_image_files"]["engineering_reference_drawings_tracked"])
        self.assertEqual(self.inventory["tracked_image_files"]["count"], 6)
        self.assertEqual(len(self.inventory["approved_visual_reference_previews"]), 4)
        self.assertEqual(
            {item["id"] for item in self.inventory["approved_visual_reference_previews"]},
            {"A-201", "A-202", "E-101", "PL-DETAIL"},
        )
        self.assertTrue(all(
            item["user_approved"] and not item["positive_training_eligible"]
            for item in self.inventory["approved_visual_reference_previews"]
        ))
        self.assertEqual(self.inventory["controlled_reference_image_bundles"], [])
        self.assertFalse(self.budget["reference_image_package"]["assistant_generated_floorplan_drafts_admitted"])
        self.assertEqual(self.budget["reference_image_package"]["active_reference_image_count"], 4)
        self.assertIn("REJECTED", self.inventory["draft_disposition"]["status"])
        self.assertFalse(self.inventory["draft_disposition"]["positive_training_eligibility"])
        self.assertEqual(self.inventory["phase3_action_trace_assets"]["status"], "NOT_CAPTURED")
        gaps = " ".join(self.inventory["key_gaps"])
        self.assertIn("user-approved CC0 preview PNGs", gaps)
        self.assertIn("original DXF/PDF/SVG source files are not yet materialized", gaps)
        self.assertNotIn("no user approval is recorded", gaps)

    def test_old_synthetic_geometry_and_image_manifests_are_absent(self):
        forbidden = (
            "A-101_ground_floor_architecture.svg",
            "A-102_first_floor_architecture.svg",
            "reference_image_bundle_manifest.v1.json",
            "source_geometry.v1.json",
            "nextai_two_storey_mansion_geometry.v1.json",
        )
        for name in forbidden:
            self.assertFalse((IMAGE_DIR / name).exists(), name)

    def test_cc0_source_candidates_are_traceable_and_not_misgrouped(self):
        candidates = {item["id"]: item for item in self.registry["candidates"]}
        duplex = candidates["innerscene-4br-duplex-12x13m"]
        self.assertEqual(duplex["licence"], "CC0-1.0 public domain per source pages")
        self.assertIn("A-01", duplex["missing_required_sheet"])
        power = candidates["innerscene-two-storey-house-power-plans-8x12m"]
        self.assertIn("Do not join", power["limitation"])
        self.assertEqual(candidates["autodesk-snowdon-towers-multidiscipline-revit-sample"]["training_status"],
                         "REFERENCE_AND_DESKTOP_FIXTURE_CANDIDATE_RIGHTS_REVIEW_REQUIRED")

    def test_existing_m101_hvac_source_is_tracked_once_but_not_admitted_as_complete_mep(self):
        candidate = next(
            item for item in self.registry["candidates"]
            if item["id"] == "innerscene-house-drafting-set-17x9m-14-sheet"
        )
        self.assertEqual(len(candidate["sheets"]), 12)
        self.assertEqual(sum(1 for sheet in candidate["sheets"] if sheet.get("sheet_id") == "M-101"), 1)
        m101 = next(
            sheet for sheet in candidate["sheets"]
            if sheet.get("sheet_id") == "M-101"
        )
        self.assertEqual(m101["discipline"], "hvac")
        self.assertIn("52ca880f", m101["source_page_url"])
        self.assertEqual(m101["license"], "CC0-1.0 public domain explicitly stated on source page")
        self.assertEqual(m101["materialization_status"], "BLOCKED_AUTOMATED_DOWNLOAD_HTTP_429")
        self.assertFalse(m101["positive_training_eligible"])
        self.assertIn("upper-floor HVAC", candidate["source_index_note"])
        self.assertIn("M-101 was already present in the 12/14 source registry", self.inventory["source_update_note"])
        self.assertEqual(self.inventory["materialization_status"], "BLOCKED_BULK_DOWNLOAD_GUARD_NO_ORIGINAL_SOURCE_BYTES_MATERIALIZED")
        self.assertTrue(any("11 of 12 indexed sheet endpoints returned small DXF guard decoys" in item for item in self.inventory["key_gaps"]))
        audit = self.inventory["source_materialization_audit"]
        self.assertEqual(audit["guard_decoys_rejected"], 11)
        self.assertEqual(audit["http_429"], 1)
        self.assertEqual(audit["accepted_original_files"], 0)
        self.assertEqual(audit["corrected_workflow_run_id"], 52310065248)
        self.assertEqual(self.inventory["package_gate"]["status"],
                         "BLOCKED_PENDING_ORIGINAL_SOURCE_MATERIALIZATION_MEP_COMPLETION_AND_WINDOWS_NATIVE_REPLAYS")

    def test_same_reference_host_replay_is_preserved_but_has_no_fake_seed(self):
        self.assertTrue(self.budget["reference_image_package"]["same_reference_image_bytes_across_all_required_hosts"])
        self.assertEqual(
            self.budget["reference_image_package"]["architecture_and_same_building_mep_hosts"],
            ["autocad", "revit", "freecad", "bimcraft"],
        )
        architecture = next(item for item in self.challenges["challenges"]
                            if item["id"] == "challenge_A_architectural_multistorey_residential")
        self.assertNotIn("seed_reference_bundle", architecture["input_package"])
        self.assertEqual(architecture["input_package"]["seed_reference_bundle_status"],
                         "WAITING_FOR_REAL_SOURCE_LED_MULTI_STOREY_DRAWING_PACKAGE")

    def test_quality_gate_contains_wall_hosted_opening_checks(self):
        for phrase in ("real gap/opening in its host wall", "swing arc", "wall-hosted door/window families",
                       "actual opening", "same-building", "same image bytes"):
            self.assertIn(phrase.lower(), self.gate.lower())


if __name__ == "__main__":
    unittest.main()
