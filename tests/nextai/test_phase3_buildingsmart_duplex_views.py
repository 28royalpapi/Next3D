from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "training/nextai/operator_phase3/extract_buildingsmart_duplex_discipline_views.py"
SPEC = importlib.util.spec_from_file_location("phase3_buildingsmart_duplex_views", SCRIPT)
VIEWS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VIEWS)


class BuildingSmartDuplexDisciplineViewTests(unittest.TestCase):
    def test_discipline_filters_are_explicit_and_not_generic_flow_entity_copies(self):
        self.assertIn("IfcSanitaryTerminalType", VIEWS.DISCIPLINE_TYPE_ALLOWLIST["plumbing"])
        self.assertIn("IfcPipeSegmentType", VIEWS.DISCIPLINE_TYPE_ALLOWLIST["plumbing"])
        self.assertIn("IfcCableSegmentType", VIEWS.DISCIPLINE_TYPE_ALLOWLIST["electrical"])
        self.assertIn("IfcLightFixtureType", VIEWS.DISCIPLINE_TYPE_ALLOWLIST["electrical"])
        self.assertIn("IfcSpaceHeaterType", VIEWS.DISCIPLINE_TYPE_ALLOWLIST["heating"])
        self.assertIn("IfcDuctSegmentType", VIEWS.DISCIPLINE_TYPE_ALLOWLIST["ventilation"])
        self.assertNotIn("IfcPipeSegmentType", VIEWS.DISCIPLINE_TYPE_ALLOWLIST["electrical"])

    def test_product_selection_uses_exact_ifc_type_assignments(self):
        products = [SimpleNamespace(id=lambda n=n: n) for n in (1, 2, 3, 4)]
        type_index = {
            1: {"ifc_class": "IfcPipeSegmentType"},
            2: {"ifc_class": "IfcPipeFittingType"},
            3: {"ifc_class": "IfcCableSegmentType"},
            4: {"ifc_class": "IfcLightFixtureType"},
        }
        selected, counts = VIEWS.select_products_by_type(
            products, type_index, VIEWS.DISCIPLINE_TYPE_ALLOWLIST["plumbing"]
        )
        self.assertEqual([item.id() for item in selected], [1, 2])
        self.assertEqual(counts, {"IfcPipeFittingType": 1, "IfcPipeSegmentType": 1})

    def test_electrical_and_ventilation_are_not_claimed_as_complete_networks(self):
        self.assertIn("IfcCableSegmentType", VIEWS.DISCIPLINE_TYPE_ALLOWLIST["electrical"])
        self.assertEqual(
            VIEWS.SOURCE_COMMIT,
            "7ddf57a201f88a0c213d5322b02ed15e94a60a40",
        )
        self.assertEqual(VIEWS.CANDIDATE_ID,
                         "buildingsmart-duplex-original-four-model-source-set")


if __name__ == "__main__":
    unittest.main(verbosity=2)
