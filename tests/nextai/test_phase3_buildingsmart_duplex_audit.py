from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "training/nextai/operator_phase3/audit_buildingsmart_duplex_multimodel.py"
SPEC = importlib.util.spec_from_file_location("phase3_buildingsmart_duplex_audit", SCRIPT)
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


class BuildingSmartDuplexAuditTests(unittest.TestCase):
    def test_source_urls_are_pinned_and_paths_are_encoded(self):
        url = AUDIT.source_url("Duplex_A_20110907.ifc")
        self.assertIn(AUDIT.SOURCE_COMMIT, url)
        self.assertIn("IFC%202.3.0.1%20%28IFC%202x3%29", url)
        self.assertTrue(url.endswith("Duplex_A_20110907.ifc"))

    def test_expected_files_are_four_models_from_same_pinned_building(self):
        self.assertEqual(
            set(AUDIT.SOURCES),
            {"architecture", "combined_mep", "electrical", "rooms_and_heating"},
        )
        self.assertEqual(len({item["sha256"] for item in AUDIT.SOURCES.values()}), 4)
        self.assertTrue(all(len(item["sha256"]) == 64 for item in AUDIT.SOURCES.values()))
        self.assertTrue(all(item["bytes"] > 0 for item in AUDIT.SOURCES.values()))

    def test_source_hash_is_deterministic(self):
        self.assertEqual(
            AUDIT.sha256_bytes(b"nextai-phase3"),
            "827eceb78efecb9aeba53a63941db26b2ecaefe3960a4205bcf5aeb1cd08871f",
        )

    def test_type_descriptor_preserves_ifc_type_and_semantics(self):
        entity = SimpleNamespace(
            Name="Pipe Segment Type",
            ElementType="Domestic Cold Water",
            PredefinedType="RIGIDSEGMENT",
            Description="Test type",
        )
        entity.is_a = lambda: "IfcPipeSegmentType"
        result = AUDIT.type_descriptor(entity)
        self.assertEqual(result["ifc_class"], "IfcPipeSegmentType")
        self.assertEqual(result["name"], "Pipe Segment Type")
        self.assertEqual(result["element_type"], "Domestic Cold Water")
        self.assertEqual(result["predefined_type"], "RIGIDSEGMENT")

    def test_none_type_descriptor_is_explicit(self):
        self.assertIsNone(AUDIT.type_descriptor(None))

    def test_count_by_type_does_not_crash_for_schema_missing_class(self):
        class FakeModel:
            def by_type(self, name):
                if name == "IfcRelNests":
                    raise RuntimeError("Entity with name IfcRelNests not found")
                return [1, 2, 3]
        model = FakeModel()
        self.assertEqual(AUDIT.count_by_type(model, "IfcSystem"), 3)
        self.assertEqual(AUDIT.count_by_type(model, "IfcRelNests"), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
