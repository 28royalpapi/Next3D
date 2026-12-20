from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOST = ROOT / "adapters" / "universal-host"
sys.path.insert(0, str(HOST))

from residential_topology import validate_residential_topology
from floorplan_contract import FloorPlanError


def opening(identifier, kind, room, wall, offset, width, *, height=2100, sill=0):
    return {
        "id": identifier, "kind": kind,
        "preset": "Simple door" if kind == "door" else "Fixed",
        "room_id": room, "wall": wall, "offset_mm": offset,
        "width_mm": width, "height_mm": height, "sill_height_mm": sill,
    }


def four_bedroom_plan():
    rooms = [
        {"id": "living", "name": "Entry / Living", "space_type": "living",
         "is_entry": True, "rect": {"x_mm": 0, "y_mm": 4000, "width_mm": 6000, "depth_mm": 4000}},
        {"id": "corridor", "name": "Main Corridor", "space_type": "corridor",
         "rect": {"x_mm": 6000, "y_mm": 0, "width_mm": 2000, "depth_mm": 10000}},
        {"id": "bed1", "name": "Bedroom 1", "space_type": "bedroom",
         "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 3000, "depth_mm": 4000}},
        {"id": "bed2", "name": "Bedroom 2", "space_type": "bedroom",
         "rect": {"x_mm": 3000, "y_mm": 0, "width_mm": 3000, "depth_mm": 4000}},
        {"id": "bed3", "name": "Bedroom 3", "space_type": "bedroom",
         "rect": {"x_mm": 8000, "y_mm": 0, "width_mm": 2000, "depth_mm": 4000}},
        {"id": "bed4", "name": "Bedroom 4", "space_type": "bedroom",
         "rect": {"x_mm": 8000, "y_mm": 4000, "width_mm": 2000, "depth_mm": 4000}},
        {"id": "kitchen", "name": "Kitchen", "space_type": "kitchen",
         "rect": {"x_mm": 0, "y_mm": 8000, "width_mm": 6000, "depth_mm": 2000}},
        {"id": "bath", "name": "Bathroom", "space_type": "bathroom",
         "rect": {"x_mm": 8000, "y_mm": 8000, "width_mm": 2000, "depth_mm": 2000}},
    ]
    return {
        "schema_version": "1.0.0", "units": "mm",
        "plot": {"width_mm": 20000, "depth_mm": 20000},
        "floor_plate": {"x_mm": 0, "y_mm": 0, "width_mm": 10000, "depth_mm": 10000},
        "envelope": {"width_mm": 10000, "depth_mm": 10000},
        "wall_height_mm": 3000, "wall_thickness_mm": 200,
        "rooms": rooms,
        "openings": [
            opening("entry-door", "door", "living", "west", 500, 900),
            opening("bed1-door", "door", "bed1", "north", 1000, 900),
            opening("bed2-door", "door", "bed2", "north", 1000, 900),
            opening("living-corridor", "door", "corridor", "west", 5000, 900),
            opening("bed3-door", "door", "bed3", "west", 1500, 900),
            opening("bed4-door", "door", "bed4", "west", 1500, 900),
            opening("kitchen-door", "door", "kitchen", "east", 800, 900),
            opening("bath-door", "door", "bath", "west", 800, 900),
            opening("bed1-window", "window", "bed1", "south", 500, 1200, height=1200, sill=900),
            opening("bed2-window", "window", "bed2", "south", 500, 1200, height=1200, sill=900),
            opening("bed3-window", "window", "bed3", "east", 1000, 1200, height=1200, sill=900),
            opening("bed4-window", "window", "bed4", "east", 1000, 1200, height=1200, sill=900),
        ],
    }


class ResidentialTopologyTests(unittest.TestCase):
    def test_four_bedroom_plan_has_accessible_rooms_external_entry_and_windows(self):
        result = validate_residential_topology(four_bedroom_plan())
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["bedroom_count"], 4)
        self.assertEqual(result["bedrooms_with_exterior_windows"], 4)
        self.assertEqual(result["habitable_room_count"], result["accessible_habitable_room_count"])
        self.assertEqual(result["external_entry_door_count"], 1)
        self.assertEqual(result["unallocated_area_m2"], 0)

    def test_rejects_a_bedroom_disconnected_from_entry_by_doors(self):
        plan = four_bedroom_plan()
        plan["openings"] = [item for item in plan["openings"] if item["id"] != "bed4-door"]
        with self.assertRaisesRegex(FloorPlanError, "disconnected"):
            validate_residential_topology(plan)

    def test_rejects_a_bedroom_window_on_an_internal_wall(self):
        plan = four_bedroom_plan()
        next(item for item in plan["openings"] if item["id"] == "bed4-window")["wall"] = "west"; next(item for item in plan["openings"] if item["id"] == "bed4-window")["offset_mm"] = 100
        with self.assertRaisesRegex(FloorPlanError, "true exterior wall"):
            validate_residential_topology(plan)

    def test_rejects_an_entry_room_without_an_exterior_door(self):
        plan = four_bedroom_plan()
        plan["openings"] = [item for item in plan["openings"] if item["id"] != "entry-door"]
        with self.assertRaisesRegex(FloorPlanError, "door opening to the exterior"):
            validate_residential_topology(plan)


if __name__ == "__main__":
    unittest.main()
