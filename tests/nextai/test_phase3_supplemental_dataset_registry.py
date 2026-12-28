import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "training/nextai/operator_phase3/supplemental_dataset_registry.v1.json"


class Phase3SupplementalDatasetRegistryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = json.loads(REGISTRY.read_text(encoding="utf-8"))

    def test_open_dataset_candidates_are_registered_but_not_admitted(self):
        self.assertEqual(len(self.registry["candidates"]), 7)
        for candidate in self.registry["candidates"]:
            self.assertEqual(candidate["user_approval_status"], "AWAITING_USER_REVIEW")
            self.assertEqual(candidate["training_admission_status"], "NOT_ADMITTED")
            self.assertNotIn("native action traces", candidate.get("formats", []))

    def test_architecture_sources_are_synthetic_and_not_dimensioned_cad(self):
        furnished = next(x for x in self.registry["candidates"] if x["id"] == "benikm91-synthetic-floorplans-with-furnitures")
        self.assertEqual(furnished["license"], "CC-BY-4.0")
        self.assertEqual(furnished["sample_counts"]["train"], 512436)
        self.assertTrue(any("no per-plan real-world dimensions" in item for item in furnished["limitations"]))
        high_res = next(x for x in self.registry["candidates"] if x["id"] == "benikm91-synthetic-floorplans-512")
        self.assertEqual(high_res["sample_counts"]["train"], 450000)
        self.assertTrue(any("Manhattan-only" in item for item in high_res["limitations"]))

    def test_mechanical_dataset_has_operation_sequences_but_not_host_receipts(self):
        item = next(x for x in self.registry["candidates"] if x["id"] == "adskai-zero-to-cad-100k")
        self.assertEqual(item["license"], "Apache-2.0")
        self.assertEqual(item["sample_counts"]["train"], 81015)
        self.assertIn("CadQuery Python source", item["formats"])
        self.assertTrue(any("not native AutoCAD/FreeCAD toolbar receipts" in note for note in item["limitations"]))

    def test_mep_dataset_units_are_explicitly_unverified(self):
        item = next(x for x in self.registry["candidates"] if x["id"] == "ihnf-mep-plant-room-pipe-routing")
        self.assertEqual(item["sample_counts"]["cases"], 7)
        self.assertTrue(any("units are not explicitly stated" in note for note in item["limitations"]))

    def test_innerscene_mep_pages_are_cc0_but_individual_download_required(self):
        sources = self.registry["innerscene_mep_cc0_sources"]
        self.assertEqual(len(sources), 18)
        for source in sources:
            self.assertEqual(source["license"], "CC0-1.0")
            self.assertEqual(source["download_status"], "INDIVIDUAL_DOWNLOAD_REQUIRED_BULK_ENDPOINT_GUARD")
            self.assertEqual(source["training_admission_status"], "NOT_ADMITTED")
        self.assertTrue(any(x["id"] == "two-storey-house-lighting" for x in sources))
        self.assertTrue(any(x["id"] == "hvac-open-office-fcus" for x in sources))

    def test_noncommercial_and_sharealike_risk_sources_are_not_selected(self):
        excluded = {item["id"]: item for item in self.registry["excluded_or_deferred"]}
        self.assertEqual(excluded["markov-ai-cad-1000-hours"]["license"], "CC-BY-NC-4.0")
        self.assertEqual(excluded["Voxel51-FloorPlanCAD"]["license"], "CC-BY-SA-4.0")
        self.assertIn("Non-commercial", excluded["markov-ai-cad-1000-hours"]["reason"])

    def test_registry_never_counts_reference_assets_as_native_sessions(self):
        rules = " ".join(self.registry["global_admission_rules"])
        self.assertIn("do not count as real native host sessions", rules)
        self.assertIn("real host create/edit/undo/save/close/reopen evidence", rules)


if __name__ == "__main__":
    unittest.main(verbosity=2)
