from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

import host_handoff
from host_handoff import HandoffError, publish_approved_multistorey_mep


class MultiStoreyMEPHandoffTests(unittest.TestCase):
    def building_spec(self):
        return {
            "building_name": "NextAI Multi-Storey Acceptance",
            "plot": {"width_mm": 20000, "depth_mm": 24000},
            "levels": [
                {
                    "level_id": "ground",
                    "level_name": "Ground Floor",
                    "floor_to_floor_height_mm": 4200,
                    "clear_ceiling_height_mm": 3900,
                    "slab_thickness_mm": 200,
                    "ceiling_service_zone_mm": 100,
                    "floor_plate": {
                        "x_mm": 0, "y_mm": 0,
                        "width_mm": 12000, "depth_mm": 18000,
                    },
                    "floor_plan": self.floor_plan(12000, 18000, "Ground Floor"),
                },
                {
                    "level_id": "first",
                    "level_name": "First Floor — Setback",
                    "floor_to_floor_height_mm": 3200,
                    "clear_ceiling_height_mm": 2800,
                    "slab_thickness_mm": 200,
                    "ceiling_service_zone_mm": 100,
                    "floor_plate": {
                        "x_mm": 1500, "y_mm": 1000,
                        "width_mm": 9000, "depth_mm": 14000,
                    },
                    "floor_plan": self.floor_plan(9000, 14000, "First Floor — Setback"),
                },
            ],
            "voids": [],
        }

    @staticmethod
    def floor_plan(width: float, depth: float, name: str) -> dict:
        return {
            "schema_version": "1.0.0",
            "units": "mm",
            "building_name": "NextAI Multi-Storey Acceptance",
            "building_type": "residential",
            "storey_name": name,
            "envelope": {"width_mm": width, "depth_mm": depth},
            "wall_height_mm": 2700,
            "wall_thickness_mm": 150,
            "rooms": [
                {
                    "id": "living",
                    "name": "Living Room",
                    "rect": {
                        "x_mm": 0, "y_mm": 0,
                        "width_mm": width * 0.6, "depth_mm": depth * 0.6,
                    },
                },
                {
                    "id": "kitchen",
                    "name": "Kitchen",
                    "rect": {
                        "x_mm": width * 0.6, "y_mm": 0,
                        "width_mm": width * 0.4, "depth_mm": depth * 0.4,
                    },
                },
                {
                    "id": "bathroom",
                    "name": "Bathroom",
                    "rect": {
                        "x_mm": width * 0.6, "y_mm": depth * 0.5,
                        "width_mm": width * 0.3, "depth_mm": depth * 0.3,
                    },
                },
            ],
        }

    @staticmethod
    def brief() -> dict:
        return {
            "jurisdiction": "Nigeria, Lagos",
            "standards": {
                "electrical": "Project electrical design basis — schematic only",
                "mechanical": "Project mechanical design basis — schematic only",
                "plumbing": "Project plumbing and drainage basis — schematic only",
            },
            "electrical": {
                "distribution_board_room_id": "kitchen",
                "lighting_points_by_room": {"living": 3, "kitchen": 2, "bathroom": 1},
                "socket_outlets_by_room": {"living": 4, "kitchen": 3, "bathroom": 1},
            },
            "mechanical": {
                "mechanical_plant_room_id": "kitchen",
                "supply_rooms": ["living"],
                "extract_rooms": ["kitchen", "bathroom"],
            },
            "plumbing": {
                "plumbing_stack_room_id": "bathroom",
                "water_source_room_id": "kitchen",
                "fixtures_by_room": {
                    "bathroom": ["wc", "wash_basin", "shower"],
                    "kitchen": ["kitchen_sink"],
                },
            },
        }

    def test_queues_six_native_sheet_requests_after_separate_approval(self):
        spec = self.building_spec()
        approvals = {"ground": True, "first": True}
        briefs = {"ground": self.brief(), "first": self.brief()}
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(host_handoff, "root_dir", return_value=Path(directory)):
                result = publish_approved_multistorey_mep(
                    "freecad", spec, ["electrical", "mechanical", "plumbing"],
                    briefs, approvals,
                )
            self.assertEqual(result["status"], "queued")
            self.assertEqual(result["level_count"], 2)
            self.assertEqual(result["sheet_count"], 6)
            envelope_path = Path(result["path"])
            self.assertTrue(envelope_path.is_file())
            envelope = json.loads(envelope_path.read_text(encoding="utf-8"))
            self.assertEqual(envelope["operation"], "create_multistorey_mep_sheets")
            self.assertTrue(envelope["approved_by_user"])
            self.assertTrue(envelope["mep_approved_by_user"])
            self.assertEqual(envelope["mep_package"]["sheet_count"], 6)
            self.assertFalse(envelope["mep_package"]["construction_approved"])
            self.assertEqual(envelope["mep_package"]["engineering_validation"], "not_performed")
            self.assertEqual(
                {sheet["sheet_id"] for sheet in envelope["mep_package"]["sheets"]},
                {
                    "ground-electrical", "ground-mechanical", "ground-plumbing",
                    "first-electrical", "first-mechanical", "first-plumbing",
                },
            )

    def test_refuses_mep_until_each_storey_is_approved(self):
        spec = self.building_spec()
        with self.assertRaisesRegex(HandoffError, "not been approved"):
            publish_approved_multistorey_mep(
                "freecad", spec, ["electrical"],
                {"ground": self.brief(), "first": self.brief()},
                {"ground": True, "first": False},
            )

    def test_requires_a_separate_design_brief_for_every_level(self):
        spec = self.building_spec()
        with self.assertRaisesRegex(HandoffError, "independent MEP brief"):
            publish_approved_multistorey_mep(
                "freecad", spec, ["plumbing"],
                {"ground": self.brief()},
                {"ground": True, "first": True},
            )

    def test_rejects_native_multistorey_mep_on_non_freecad_hosts(self):
        spec = self.building_spec()
        with self.assertRaisesRegex(HandoffError, "only for the FreeCAD"):
            publish_approved_multistorey_mep(
                "autocad", spec, ["electrical"],
                {"ground": self.brief(), "first": self.brief()},
                {"ground": True, "first": True},
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
