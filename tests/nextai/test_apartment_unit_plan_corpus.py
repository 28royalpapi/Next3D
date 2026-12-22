from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHASE2 = ROOT / "training" / "nextai" / "operator_phase2"
sys.path.insert(0, str(PHASE2))

from build_apartment_unit_plan_corpus import (  # noqa: E402
    ApartmentUnitPackError,
    _unit_identity,
    _selected_geometry_source_keys,
)


class ApartmentUnitIdentityTests(unittest.TestCase):
    def test_reused_raw_apartment_id_is_disambiguated_by_plan_and_floor(self):
        # The source reuses apartment_id across plan/floor contexts. The unit
        # instance key must therefore include site, building, plan and floor.
        first = {
            "unit_key": ("12|340|901", 12, 340, 901, 501, "24fd9ebbd9ce84467aed0e146ca72510")
        }
        second = {
            "unit_key": ("12|340|901", 12, 340, 901, 502, "24fd9ebbd9ce84467aed0e146ca72510")
        }
        third = {
            "unit_key": ("12|340|902", 12, 340, 902, 501, "24fd9ebbd9ce84467aed0e146ca72510")
        }

        self.assertEqual(first["unit_key"][-1], second["unit_key"][-1])
        self.assertNotEqual(_unit_identity(first), _unit_identity(second))
        self.assertNotEqual(_unit_identity(first), _unit_identity(third))


    def test_train_geometry_scan_includes_train_and_validation_but_test_scan_is_held_out_only(self):
        selected = {
            "train": {(1, 10, 100): True},
            "validation": {(2, 20, 200): True},
            "test": {(3, 30, 300): True},
        }
        train_keys, train_files = _selected_geometry_source_keys("train", selected)
        test_keys, test_files = _selected_geometry_source_keys("test", selected)

        self.assertEqual(train_keys, {(1, 10, 100), (2, 20, 200)})
        self.assertEqual(test_keys, {(3, 30, 300)})
        self.assertEqual(train_files, ("geometries/train-00000-of-00001.parquet",))
        self.assertEqual(test_files, ("geometries/test-00000-of-00001.parquet",))

    def test_unknown_geometry_source_split_is_rejected(self):
        with self.assertRaisesRegex(ApartmentUnitPackError, "Unsupported geometry source split"):
            _selected_geometry_source_keys("validation", {
                "train": {}, "validation": {}, "test": {},
            })

    def test_identical_composite_source_unit_key_is_stable(self):
        key = ("12|340|901", 12, 340, 901, 501, "24fd9ebbd9ce84467aed0e146ca72510")
        self.assertEqual(_unit_identity({"unit_key": key}), _unit_identity({"unit_key": key}))

    def test_missing_or_malformed_composite_key_is_rejected(self):
        for item in ({}, {"unit_key": ("only", "five", "parts", 1, 2)}):
            with self.subTest(item=item):
                with self.assertRaises(ApartmentUnitPackError):
                    _unit_identity(item)


if __name__ == "__main__":
    unittest.main()
