from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from mep_drawing_generator import generate_mep_drawing, render_mep_svg, MEPDrawingError


class MEPDrawingGeneratorTests(unittest.TestCase):
    def plan(self):
        return {
            "schema_version": "1.0.0",
            "units": "mm",
            "building_name": "MEP Test House",
            "building_type": "residential",
            "storey_name": "Ground Floor",
            "envelope": {"width_mm": 10000, "depth_mm": 8000},
            "wall_height_mm": 3000,
            "wall_thickness_mm": 200,
            "rooms": [
                {"id": "living", "name": "Living Room",
                 "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 6000, "depth_mm": 5000}},
                {"id": "kitchen", "name": "Kitchen",
                 "rect": {"x_mm": 6000, "y_mm": 0, "width_mm": 4000, "depth_mm": 4000}},
                {"id": "bathroom", "name": "Bathroom",
                 "rect": {"x_mm": 6000, "y_mm": 4000, "width_mm": 3000, "depth_mm": 3000}},
            ],
        }

    def brief(self):
        return {
            "jurisdiction": "Nigeria, Lagos",
            "standards": {
                "electrical": "Project electrical design basis to be confirmed by the licensed designer",
                "mechanical": "Project mechanical services design basis",
                "plumbing": "Project plumbing and drainage design basis",
            },
            "electrical": {
                "devices": [
                    {"id": "db-main", "kind": "distribution_board", "room_id": "kitchen",
                     "x_mm": 6500, "y_mm": 500},
                    {"id": "light-living", "kind": "lighting_point", "room_id": "living",
                     "x_mm": 3000, "y_mm": 2500},
                    {"id": "socket-living", "kind": "socket_outlet", "room_id": "living",
                     "x_mm": 5000, "y_mm": 1000},
                ],
                "routes": [{
                    "id": "circuit-lights-1", "kind": "lighting_circuit",
                    "from_device_id": "db-main", "to_device_id": "light-living",
                    "points": [{"x_mm": 6500, "y_mm": 500}, {"x_mm": 6000, "y_mm": 500},
                               {"x_mm": 3000, "y_mm": 2500}],
                }],
            },
            "mechanical": {
                "devices": [
                    {"id": "supply-living", "kind": "supply_grille", "room_id": "living",
                     "x_mm": 2500, "y_mm": 4000},
                    {"id": "split-living", "kind": "split_unit", "room_id": "living",
                     "x_mm": 5000, "y_mm": 4500},
                ],
                "routes": [{
                    "id": "supply-duct-1", "kind": "supply_duct",
                    "from_device_id": "split-living", "to_device_id": "supply-living",
                    "points": [{"x_mm": 5000, "y_mm": 4500}, {"x_mm": 4000, "y_mm": 4500},
                               {"x_mm": 2500, "y_mm": 4000}],
                }],
            },
            "plumbing": {
                "devices": [
                    {"id": "wc-1", "kind": "wc", "room_id": "bathroom",
                     "x_mm": 7000, "y_mm": 5000},
                    {"id": "basin-1", "kind": "wash_basin", "room_id": "bathroom",
                     "x_mm": 8000, "y_mm": 5000},
                    {"id": "stack-1", "kind": "soil_stack", "room_id": "bathroom",
                     "x_mm": 8500, "y_mm": 6500},
                    {"id": "sink-1", "kind": "kitchen_sink", "room_id": "kitchen",
                     "x_mm": 8000, "y_mm": 1500},
                ],
                "routes": [{
                    "id": "soil-branch-1", "kind": "soil",
                    "from_device_id": "wc-1", "to_device_id": "stack-1",
                    "points": [{"x_mm": 7000, "y_mm": 5000}, {"x_mm": 7600, "y_mm": 5500},
                               {"x_mm": 8500, "y_mm": 6500}],
                }],
            },
        }

    def test_generates_electrical_mechanical_and_plumbing_schematic_layers(self):
        drawing = generate_mep_drawing(
            self.plan(),
            architectural_plan_approved=True,
            requested_services=["electrical", "mechanical", "plumbing"],
            brief=self.brief(),
        )
        self.assertEqual(drawing["drawing_type"], "coordinated_mep_floor_plan")
        self.assertEqual(drawing["services"], ["electrical", "mechanical", "plumbing"])
        self.assertEqual(len(drawing["elements"]), 9)
        self.assertEqual(len(drawing["routes"]), 3)
        self.assertTrue(any(layer["id"] == "E-LIGHTING" for layer in drawing["layers"]))
        self.assertTrue(any(layer["id"] == "M-SUPPLY-DUCT" for layer in drawing["layers"]))
        self.assertTrue(any(layer["id"] == "P-SOIL" for layer in drawing["layers"]))
        self.assertEqual(drawing["engineering_validation"]["status"], "not_performed")
        svg = render_mep_svg(self.plan(), drawing)
        self.assertIn("<svg", svg)
        self.assertIn("db-main", svg)
        self.assertIn("soil-branch-1", svg)
        self.assertIn("Living Room", svg)

    def test_requires_approved_architecture_and_discipline_standards(self):
        with self.assertRaisesRegex(MEPDrawingError, "Approve the architectural"):
            generate_mep_drawing(
                self.plan(), architectural_plan_approved=False,
                requested_services=["electrical"], brief=self.brief(),
            )
        incomplete = self.brief()
        incomplete["standards"]["electrical"] = ""
        with self.assertRaisesRegex(MEPDrawingError, "applicable standard"):
            generate_mep_drawing(
                self.plan(), architectural_plan_approved=True,
                requested_services=["electrical"], brief=incomplete,
            )

    def test_synthetic_reference_mode_requires_flagged_training_plan_and_keeps_approval_gate(self):
        plan = self.plan()
        plan["synthetic_reference"] = True
        plan["training_only"] = True
        brief = self.brief()
        brief["jurisdiction"] = "SYNTHETIC_TRAINING_ONLY"
        brief["standards"]["electrical"] = "Synthetic schematic only; no electrical code compliance claimed."
        drawing = generate_mep_drawing(
            plan,
            architectural_plan_approved=False,
            requested_services=["electrical"],
            brief=brief,
            synthetic_reference_mode=True,
        )
        self.assertTrue(drawing["synthetic_reference_mode"])
        self.assertTrue(drawing["approval_required"])
        self.assertEqual(drawing["engineering_validation"]["status"], "not_performed")
        with self.assertRaisesRegex(MEPDrawingError, "explicitly flagged synthetic"):
            generate_mep_drawing(
                self.plan(),
                architectural_plan_approved=False,
                requested_services=["electrical"],
                brief=brief,
                synthetic_reference_mode=True,
            )

    def test_rejects_devices_outside_room_and_duplicate_ids(self):
        bad = self.brief()
        bad["electrical"]["devices"][1]["x_mm"] = 9000
        with self.assertRaisesRegex(MEPDrawingError, "not inside its assigned room"):
            generate_mep_drawing(
                self.plan(), architectural_plan_approved=True,
                requested_services=["electrical"], brief=bad,
            )
        duplicate = self.brief()
        duplicate["electrical"]["devices"][2]["id"] = "light-living"
        with self.assertRaisesRegex(MEPDrawingError, "globally unique"):
            generate_mep_drawing(
                self.plan(), architectural_plan_approved=True,
                requested_services=["electrical"], brief=duplicate,
            )

    def test_rejects_route_with_unmatched_end_device(self):
        bad = self.brief()
        bad["electrical"]["routes"][0]["to_device_id"] = "missing-device"
        with self.assertRaisesRegex(MEPDrawingError, "unknown electrical endpoint"):
            generate_mep_drawing(
                self.plan(), architectural_plan_approved=True,
                requested_services=["electrical"], brief=bad,
            )

    def test_rejects_route_points_outside_building_envelope(self):
        bad = self.brief()
        bad["electrical"]["routes"][0]["points"][1]["x_mm"] = 12000
        with self.assertRaisesRegex(MEPDrawingError, "outside the building envelope"):
            generate_mep_drawing(
                self.plan(), architectural_plan_approved=True,
                requested_services=["electrical"], brief=bad,
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
