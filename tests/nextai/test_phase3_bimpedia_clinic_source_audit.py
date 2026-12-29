from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "training/nextai/operator_phase3/audit_bimpedia_clinic_split_models.py"
SPEC = importlib.util.spec_from_file_location("phase3_bimpedia_clinic_audit", SCRIPT)
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


class BIMpediaClinicSourceAuditTests(unittest.TestCase):
    def test_four_source_urls_are_the_published_bimpedia_files(self):
        self.assertEqual(
            {role: item["url"] for role, item in AUDIT.SOURCES.items()},
            {
                "whole_building": "https://bimpedia.org/samples/bimpedia-clinic.ifc",
                "architecture": "https://bimpedia.org/samples/bimpedia-clinic-architecture.ifc",
                "structure": "https://bimpedia.org/samples/bimpedia-clinic-structure.ifc",
                "mep": "https://bimpedia.org/samples/bimpedia-clinic-mep.ifc",
            },
        )

    def test_license_and_candidate_scope_are_not_promoted_to_complete_mep(self):
        self.assertIn("CC BY 4.0", AUDIT.CREDIT)
        self.assertIn("BIMpedia Clinic", AUDIT.CANDIDATE_ID)
        self.assertIn("IfcPipeSegment", AUDIT.FLOW_RELEVANT)
        self.assertIn("IfcUnitaryEquipment", AUDIT.FLOW_RELEVANT)
        self.assertEqual(set(AUDIT.SOURCES), {"whole_building", "architecture", "structure", "mep"})
        self.assertFalse(any("electrical" in role or "plumbing" in role for role in AUDIT.SOURCES))

    def test_sha256_is_deterministic(self):
        self.assertEqual(
            AUDIT.sha256(b"nextai-phase3"),
            "827eceb78efecb9aeba53a63941db26b2ecaefe3960a4205bcf5aeb1cd08871f",
        )

    def test_safe_by_type_handles_optional_schema_classes(self):
        class FakeModel:
            def by_type(self, name):
                if name == "IfcRelConnectsPorts":
                    raise RuntimeError("No matching type")
                return [1, 2]
        model = FakeModel()
        self.assertEqual(len(AUDIT._safe_by_type(model, "IfcWall")), 2)
        self.assertEqual(AUDIT._safe_by_type(model, "IfcRelConnectsPorts"), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
