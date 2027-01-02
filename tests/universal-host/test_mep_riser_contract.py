from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from building_level_stack import assemble_level_stack
from mep_riser_contract import MEPRiserError, validate_mep_riser_routes


class MEPRiserContractTests(unittest.TestCase):
    def stack(self):
        return assemble_level_stack(
            plot={"width_mm": 20000, "depth_mm": 24000},
            levels=[
                {
                    "level_id": "ground", "level_name": "Ground Floor",
                    "floor_to_floor_height_mm": 4200,
                    "clear_ceiling_height_mm": 3900,
                    "slab_thickness_mm": 200,
                    "ceiling_service_zone_mm": 100,
                    "floor_plate": {"x_mm": 0, "y_mm": 0, "width_mm": 12000, "depth_mm": 18000},
                },
                {
                    "level_id": "first", "level_name": "First Floor",
                    "floor_to_floor_height_mm": 3200,
                    "clear_ceiling_height_mm": 2800,
                    "slab_thickness_mm": 200,
                    "ceiling_service_zone_mm": 100,
                    "floor_plate": {"x_mm": 1500, "y_mm": 1000, "width_mm": 9000, "depth_mm": 14000},
                },
                {
                    "level_id": "roof", "level_name": "Roof Level",
                    "floor_to_floor_height_mm": 3000,
                    "clear_ceiling_height_mm": 2600,
                    "slab_thickness_mm": 200,
                    "ceiling_service_zone_mm": 100,
                    "floor_plate": {"x_mm": 2000, "y_mm": 1500, "width_mm": 8000, "depth_mm": 12000},
                },
            ],
        )

    def route(self):
        return {
            "route_id": "R-PL-01",
            "service": "plumbing",
            "system_id": "soil-stack-01",
            "shaft_id": "shaft-bathroom-01",
            "from_level_id": "ground",
            "to_level_id": "first",
            "start_point_mm": [5000, 6000, 0],
            "end_point_mm": [5000, 6000, 4200],
            "source_reference": "approved architectural shaft GA-01",
        }

    def test_verifies_vertical_alignment_level_datums_and_floor_plate_containment(self):
        result = validate_mep_riser_routes(self.stack(), [self.route()])
        self.assertEqual(result["status"], "geometry_continuity_verified")
        self.assertEqual(result["route_count"], 1)
        self.assertEqual(result["routes"][0]["vertical_rise_mm"], 4200)
        self.assertEqual(result["routes"][0]["geometry_status"], "vertical_alignment_and_level_datums_verified")
        self.assertEqual(result["routes"][0]["engineering_design_status"], "not_performed")
        self.assertFalse(result["engineering_design_performed"])
        self.assertFalse(result["clash_detection_performed"])
        self.assertFalse(result["native_host_execution_performed"])
        self.assertFalse(result["construction_approved"])

    def test_allows_a_riser_to_continue_across_non_adjacent_storeys(self):
        route = self.route()
        route["to_level_id"] = "roof"
        route["end_point_mm"] = [5000, 6000, 7400]
        result = validate_mep_riser_routes(self.stack(), [route])
        self.assertEqual(result["routes"][0]["vertical_rise_mm"], 7400)

    def test_rejects_horizontal_offset_disguised_as_vertical_riser(self):
        route = self.route()
        route["end_point_mm"] = [5100, 6000, 4200]
        with self.assertRaisesRegex(MEPRiserError, "not vertically aligned"):
            validate_mep_riser_routes(self.stack(), [route])

    def test_rejects_endpoint_not_matching_level_datum(self):
        route = self.route()
        route["end_point_mm"] = [5000, 6000, 4100]
        with self.assertRaisesRegex(MEPRiserError, "finished-floor datum"):
            validate_mep_riser_routes(self.stack(), [route])

    def test_rejects_riser_outside_upper_floor_plate_even_if_inside_lower_plate(self):
        route = self.route()
        route["start_point_mm"] = [1000, 500, 0]
        route["end_point_mm"] = [1000, 500, 4200]
        with self.assertRaisesRegex(MEPRiserError, "outside first.floor_plate"):
            validate_mep_riser_routes(self.stack(), [route])

    def test_rejects_reverse_storey_direction(self):
        route = self.route()
        route["from_level_id"] = "first"
        route["to_level_id"] = "ground"
        route["start_point_mm"] = [5000, 6000, 4200]
        route["end_point_mm"] = [5000, 6000, 0]
        with self.assertRaisesRegex(MEPRiserError, "lower level to a higher level"):
            validate_mep_riser_routes(self.stack(), [route])

    def test_rejects_unknown_level_and_missing_source_reference(self):
        route = self.route()
        route["to_level_id"] = "second"
        with self.assertRaisesRegex(MEPRiserError, "level absent"):
            validate_mep_riser_routes(self.stack(), [route])
        route = self.route()
        route["source_reference"] = " "
        with self.assertRaisesRegex(MEPRiserError, "requires system_id, shaft_id and source_reference"):
            validate_mep_riser_routes(self.stack(), [route])

    def test_rejects_duplicate_route_ids_and_unexpected_fields(self):
        route = self.route()
        with self.assertRaisesRegex(MEPRiserError, "unique and non-empty"):
            validate_mep_riser_routes(self.stack(), [route, dict(route)])
        route["unverified_system_size"] = "DN100"
        with self.assertRaisesRegex(MEPRiserError, "unexpected unverified_system_size"):
            validate_mep_riser_routes(self.stack(), [route])

    def test_rejects_invalid_tolerance_and_empty_routes_are_explicit(self):
        with self.assertRaisesRegex(MEPRiserError, "between 0 and 50"):
            validate_mep_riser_routes(self.stack(), [], tolerance_mm=100)
        result = validate_mep_riser_routes(self.stack(), [])
        self.assertEqual(result["status"], "no_risers_submitted")
        self.assertEqual(result["route_count"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
