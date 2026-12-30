import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from staircase_design import (
    StaircaseDesignError,
    build_stair_flight_profile_points,
    generate_staircase_options,
    verify_stair_landing_bounds,
)


class StaircaseGeometryContractTests(unittest.TestCase):
    def test_straight_flight_has_one_more_riser_than_treads_and_reaches_upper_floor(self):
        option = generate_staircase_options(
            2800, clear_width_mm=1000, target_riser_height_mm=175,
            tread_depth_mm=280, include_types=["straight"],
        )["options"][0]
        self.assertEqual(option["riser_count"], 16)
        self.assertEqual(option["flight_riser_counts"], [16])
        self.assertEqual(option["flight_tread_counts"], [15])
        self.assertEqual(option["going_count"], 15)
        points = build_stair_flight_profile_points(
            x_mm=0, y_start_mm=0, z_start_mm=0,
            riser_count=option["flight_riser_counts"][0],
            tread_count=option["flight_tread_counts"][0],
            tread_depth_mm=280, riser_height_mm=option["riser_height_mm"],
        )
        self.assertAlmostEqual(max(point[2] for point in points), 2800, delta=0.1)
        self.assertAlmostEqual(max(point[1] for point in points), 4200)

    def test_even_dogleg_splits_risers_equally_not_goings(self):
        option = generate_staircase_options(
            2800, clear_width_mm=1000, target_riser_height_mm=175,
            tread_depth_mm=280, landing_depth_mm=1000, dog_leg_newel_gap_mm=150,
            include_types=["dog_leg"],
        )["options"][0]
        self.assertEqual(option["riser_count"], 16)
        self.assertEqual(option["flight_riser_counts"], [8, 8])
        self.assertEqual(option["flight_tread_counts"], [7, 7])
        self.assertEqual(sum(option["flight_riser_counts"]), 16)
        self.assertEqual(sum(option["flight_tread_counts"]), 14)
        self.assertEqual(option["footprint_mm"], {"width_mm": 2150, "depth_mm": 2960})

    def test_odd_half_turn_splits_risers_and_treads_without_losing_floor_rise(self):
        option = generate_staircase_options(
            3000, clear_width_mm=1000, target_riser_height_mm=175,
            tread_depth_mm=280, landing_depth_mm=1000, half_turn_open_well_mm=600,
            include_types=["half_turn"],
        )["options"][0]
        self.assertEqual(option["riser_count"], 17)
        self.assertEqual(option["flight_riser_counts"], [9, 8])
        self.assertEqual(option["flight_tread_counts"], [8, 7])
        self.assertEqual(sum(option["flight_riser_counts"]), 17)
        self.assertEqual(sum(option["flight_tread_counts"]), 15)

    def test_reverse_flight_profile_meets_its_landing_at_exact_rise(self):
        points = build_stair_flight_profile_points(
            x_mm=2000, y_start_mm=2960, z_start_mm=1400,
            riser_count=8, tread_count=7, tread_depth_mm=280,
            riser_height_mm=175, direction=-1,
        )
        self.assertEqual(min(point[1] for point in points), 1000)
        self.assertEqual(max(point[1] for point in points), 2960)
        self.assertEqual(max(point[2] for point in points), 2800)

    def test_profile_rejects_inconsistent_flight_counts_and_bad_direction(self):
        for kwargs in (
            dict(riser_count=8, tread_count=8),
            dict(riser_count=8, tread_count=6),
            dict(riser_count=8, tread_count=7, direction=0),
            dict(riser_count=8, tread_count=7, direction=True),
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(StaircaseDesignError):
                    build_stair_flight_profile_points(
                        x_mm=0, y_start_mm=0, z_start_mm=0,
                        tread_depth_mm=280, riser_height_mm=175, **kwargs,
                    )

    def test_installed_freecad_dogleg_acceptance_macro_is_fail_closed_and_reopens_native_geometry(self):
        macro = (ROOT / "scripts" / "accept_nextai_freecad_dogleg_stair.FCMacro").read_text(encoding="utf-8")
        self.assertIn("_create_native_staircase(", macro)
        self.assertIn("doc.openTransaction(", macro)
        self.assertIn("doc.abortTransaction()", macro)
        self.assertIn('builder_receipt.get("landing_geometry_continuity_verified") is not True', macro)
        self.assertIn("doc.saveAs(str(PROJECT_PATH))", macro)
        self.assertIn("App.closeDocument(document_name)", macro)
        self.assertIn("App.openDocument(str(PROJECT_PATH))", macro)
        self.assertIn("obj.Shape.isValid()", macro)
        self.assertIn("if PROJECT_PATH.exists() or RECEIPT_PATH.exists():", macro)
        self.assertIn('"simulation": False', macro)

    def test_native_dogleg_landing_bounds_require_both_physical_interfaces(self):
        first = {"x_min": 0, "x_max": 1000, "y_min": 0, "y_max": 1960, "z_min": 0, "z_max": 1400}
        second = {"x_min": 1150, "x_max": 2150, "y_min": 1000, "y_max": 2960, "z_min": 1400, "z_max": 2800}
        landing = {"x_min": 0, "x_max": 2150, "y_min": 1960, "y_max": 2960, "z_min": 1250, "z_max": 1400}
        self.assertTrue(verify_stair_landing_bounds(
            first, second, landing, clear_width_mm=1000, landing_depth_mm=1000,
            flight_gap_mm=150, intermediate_elevation_mm=1400, upper_elevation_mm=2800,
        ))
        cases = (
            (dict(first, y_max=1950), second, landing),
            (first, dict(second, y_max=2950), landing),
            (first, second, dict(landing, z_max=1390)),
            (first, dict(second, x_min=1155, x_max=2155), landing),
            (first, dict(second, x_min=1160, x_max=2160), landing),
            (first, second, dict(landing, y_max=2900)),
            (first, dict(second, z_max=2790), landing),
        )
        for bad_first, bad_second, bad_landing in cases:
            with self.subTest(first=bad_first, second=bad_second, landing=bad_landing):
                with self.assertRaises(StaircaseDesignError):
                    verify_stair_landing_bounds(
                        bad_first, bad_second, bad_landing, clear_width_mm=1000,
                        landing_depth_mm=1000, flight_gap_mm=150,
                        intermediate_elevation_mm=1400, upper_elevation_mm=2800,
                    )

    def test_freecad_native_builder_uses_separate_riser_and_tread_counts_and_checks_landing_elevation(self):
        source = (ROOT / "adapters" / "freecad" / "NextAIWorkbench" / "floorplan_builder.py").read_text(encoding="utf-8")
        self.assertIn("riser_count=riser_counts[0]", source)
        self.assertIn("tread_count=tread_counts[0]", source)
        self.assertIn("riser_count=first_risers, tread_count=first_treads", source)
        self.assertIn("riser_count=second_risers, tread_count=second_treads", source)
        self.assertIn("landing_level_z - landing_thickness", source)
        self.assertIn("sum(riser_counts) != int(option[\"riser_count\"])", source)
        self.assertIn("sum(tread_counts) != expected_flight_treads", source)
        self.assertIn("stair_top_z - upper_floor_z", source)
        self.assertIn("verify_stair_landing_bounds(", source)
        self.assertIn("intermediate_elevation_mm=intermediate_floor_z", source)
        self.assertIn("upper_elevation_mm=upper_floor_z", source)
        self.assertIn('"landing_geometry_continuity_verified": landing_geometry_continuity_verified', source)


if __name__ == "__main__":
    unittest.main()
