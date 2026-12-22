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



def paired_three_bedroom_plan():
    rooms = []
    openings = []
    for unit_index, shift in ((1, 0), (2, 10000)):
        prefix = f"Apartment {unit_index} — "
        rooms.extend([
            {"id": f"u{unit_index}-entry", "name": prefix + "Entry Corridor",
             "space_type": "corridor", "is_entry": True,
             "rect": {"x_mm": 4000 + shift, "y_mm": 0, "width_mm": 2000, "depth_mm": 10000}},
            {"id": f"u{unit_index}-bed1", "name": prefix + "Bedroom 1",
             "space_type": "bedroom",
             "rect": {"x_mm": shift, "y_mm": 0, "width_mm": 4000, "depth_mm": 3000}},
            {"id": f"u{unit_index}-bed2", "name": prefix + "Bedroom 2",
             "space_type": "bedroom",
             "rect": {"x_mm": 6000 + shift, "y_mm": 0, "width_mm": 4000, "depth_mm": 3000}},
            {"id": f"u{unit_index}-bed3", "name": prefix + "Bedroom 3",
             "space_type": "bedroom",
             "rect": {"x_mm": shift, "y_mm": 7000, "width_mm": 4000, "depth_mm": 3000}},
            {"id": f"u{unit_index}-bath", "name": prefix + "Bathroom",
             "space_type": "bathroom",
             "rect": {"x_mm": shift, "y_mm": 3000, "width_mm": 4000, "depth_mm": 4000}},
            {"id": f"u{unit_index}-living", "name": prefix + "Living Room",
             "space_type": "living",
             "rect": {"x_mm": 6000 + shift, "y_mm": 3000, "width_mm": 4000, "depth_mm": 4000}},
            {"id": f"u{unit_index}-kitchen", "name": prefix + "Kitchen",
             "space_type": "kitchen",
             "rect": {"x_mm": 6000 + shift, "y_mm": 7000, "width_mm": 4000, "depth_mm": 3000}},
        ])
        openings.extend([
            opening(f"u{unit_index}-entry-door", "door", f"u{unit_index}-entry", "south", 500, 900),
            opening(f"u{unit_index}-bed1-door", "door", f"u{unit_index}-bed1", "east", 1000, 900),
            opening(f"u{unit_index}-bed2-door", "door", f"u{unit_index}-bed2", "west", 1000, 900),
            opening(f"u{unit_index}-bed3-door", "door", f"u{unit_index}-bed3", "east", 1000, 900),
            opening(f"u{unit_index}-bath-door", "door", f"u{unit_index}-bath", "east", 1500, 900),
            opening(f"u{unit_index}-living-door", "door", f"u{unit_index}-living", "west", 1500, 900),
            opening(f"u{unit_index}-kitchen-door", "door", f"u{unit_index}-kitchen", "west", 1000, 900),
            opening(f"u{unit_index}-bed1-window", "window", f"u{unit_index}-bed1", "south", 500, 1200, height=1200, sill=900),
            opening(f"u{unit_index}-bed2-window", "window", f"u{unit_index}-bed2", "south", 2000, 1200, height=1200, sill=900),
            opening(f"u{unit_index}-bed3-window", "window", f"u{unit_index}-bed3", "north", 500, 1200, height=1200, sill=900),
        ])
    return {
        "schema_version": "1.0.0", "units": "mm",
        "plot": {"width_mm": 30000, "depth_mm": 20000},
        "floor_plate": {"x_mm": 0, "y_mm": 0, "width_mm": 20000, "depth_mm": 10000},
        "envelope": {"width_mm": 20000, "depth_mm": 10000},
        "wall_height_mm": 3000, "wall_thickness_mm": 200,
        "rooms": rooms, "openings": openings,
    }


def ten_bedroom_mansion_plan():
    """Two-sided, ten-bedroom mansion test with ten individually associated en-suites."""
    rooms = [{
        "id": "main-corridor", "name": "Main Corridor", "space_type": "corridor",
        "is_entry": True,
        "rect": {"x_mm": 0, "y_mm": 13000, "width_mm": 40000, "depth_mm": 4000},
    }]
    openings = [
        opening("mansion-entry", "door", "main-corridor", "west", 1400, 1200)
    ]
    public_types = (
        "living", "family_lounge", "dining", "kitchen", "office",
    )
    for index in range(5):
        x = index * 8000
        for side, bedroom_y, public_y in (
            ("south", 0, 6000),
            ("north", 24000, 17000),
        ):
            bedroom_id = f"{side}-bedroom-{index + 1}"
            ensuite_id = f"{side}-ensuite-{index + 1}"
            public_id = f"{side}-public-{index + 1}"
            rooms.extend([
                {
                    "id": bedroom_id,
                    "name": f"{side.title()} Bedroom {index + 1}",
                    "space_type": "bedroom",
                    "rect": {"x_mm": x, "y_mm": bedroom_y, "width_mm": 5000, "depth_mm": 6000},
                },
                {
                    "id": ensuite_id,
                    "name": f"{side.title()} En-suite {index + 1}",
                    "space_type": "ensuite",
                    "ensuite_for_room_id": bedroom_id,
                    "rect": {
                        "x_mm": x + 5000,
                        "y_mm": bedroom_y if side == "south" else bedroom_y + 3000,
                        "width_mm": 3000,
                        "depth_mm": 3000,
                    },
                },
                {
                    "id": public_id,
                    "name": f"{side.title()} Public Room {index + 1}",
                    "space_type": public_types[index],
                    "rect": {"x_mm": x, "y_mm": public_y, "width_mm": 8000, "depth_mm": 7000},
                },
            ])

            if side == "south":
                bedroom_public_wall = "north"
                public_corridor_wall = "north"
                ensuite_bedroom_offset = 1000
                ensuite_door_offset = 1000
                bedroom_window_wall = "south"
                ensuite_y_offset = 1000
            else:
                bedroom_public_wall = "south"
                public_corridor_wall = "south"
                ensuite_bedroom_offset = 3000
                ensuite_door_offset = 0
                bedroom_window_wall = "north"
                ensuite_y_offset = 0

            openings.extend([
                opening(
                    f"{bedroom_id}-public-door", "door", bedroom_id,
                    bedroom_public_wall, 1000, 900,
                ),
                opening(
                    f"{public_id}-bedroom-door", "door", public_id,
                    "south" if side == "south" else "north", 1000, 900,
                ),
                opening(
                    f"{public_id}-corridor-door", "door", public_id,
                    public_corridor_wall, 1400, 900,
                ),
                opening(
                    f"{bedroom_id}-ensuite-door", "door", bedroom_id,
                    "east", ensuite_bedroom_offset, 900,
                ),
                opening(
                    f"{ensuite_id}-bedroom-door", "door", ensuite_id,
                    "west", ensuite_door_offset, 900,
                ),
                opening(
                    f"{bedroom_id}-exterior-window", "window", bedroom_id,
                    bedroom_window_wall, 1500, 1800, height=1200, sill=900,
                ),
            ])

    return {
        "schema_version": "1.0.0",
        "units": "mm",
        "plot": {"width_mm": 50000, "depth_mm": 40000},
        "floor_plate": {"x_mm": 5000, "y_mm": 5000, "width_mm": 40000, "depth_mm": 30000},
        "envelope": {"width_mm": 40000, "depth_mm": 30000},
        "wall_height_mm": 3200,
        "wall_thickness_mm": 200,
        "rooms": rooms,
        "openings": openings,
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

    def test_two_three_bedroom_apartments_have_independent_entries_and_circulation(self):
        result = validate_residential_topology(
            paired_three_bedroom_plan(),
            expected_entry_count=2,
            entry_name_prefixes=["Apartment 1", "Apartment 2"],
        )
        self.assertEqual(result["bedroom_count"], 6)
        self.assertEqual(result["bedrooms_with_exterior_windows"], 6)
        self.assertEqual(result["external_entry_door_count"], 2)
        self.assertEqual(result["habitable_room_count"], result["accessible_habitable_room_count"])

    def test_ten_bedroom_mansion_has_ten_individually_associated_en_suites(self):
        plan = ten_bedroom_mansion_plan()
        result = validate_residential_topology(plan)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["bedroom_count"], 10)
        self.assertEqual(result["bedrooms_with_exterior_windows"], 10)
        self.assertEqual(result["external_entry_door_count"], 1)
        self.assertEqual(result["habitable_room_count"], result["accessible_habitable_room_count"])
        self.assertEqual(result["gross_floor_plate_area_m2"], 1200.0)
        self.assertEqual(result["unallocated_area_m2"], 90.0)
        ensuite_rooms = [room for room in plan["rooms"] if room["space_type"] == "ensuite"]
        self.assertEqual(len(ensuite_rooms), 10)
        self.assertEqual(
            {room["ensuite_for_room_id"] for room in ensuite_rooms},
            {f"{side}-bedroom-{index}" for side in ("south", "north") for index in range(1, 6)},
        )

    def test_en_suite_must_connect_to_its_designated_bedroom(self):
        plan = ten_bedroom_mansion_plan()
        ensuite = next(room for room in plan["rooms"] if room["id"] == "south-ensuite-1")
        ensuite["ensuite_for_room_id"] = "north-bedroom-1"
        with self.assertRaisesRegex(FloorPlanError, "designated bedroom"):
            validate_residential_topology(plan)

    def test_rejects_a_bedroom_disconnected_from_entry_by_doors(self):
        plan = four_bedroom_plan()
        plan["openings"] = [item for item in plan["openings"] if item["id"] != "bed4-door"]
        with self.assertRaisesRegex(FloorPlanError, "disconnected"):
            validate_residential_topology(plan)

    def test_rejects_a_bedroom_window_on_an_internal_wall(self):
        plan = four_bedroom_plan()
        window = next(item for item in plan["openings"] if item["id"] == "bed4-window")
        window["wall"] = "west"
        window["offset_mm"] = 100
        with self.assertRaisesRegex(FloorPlanError, "true exterior wall"):
            validate_residential_topology(plan)

    def test_rejects_an_entry_room_without_an_exterior_door(self):
        plan = four_bedroom_plan()
        plan["openings"] = [item for item in plan["openings"] if item["id"] != "entry-door"]
        with self.assertRaisesRegex(FloorPlanError, "door opening to the exterior"):
            validate_residential_topology(plan)


if __name__ == "__main__":
    unittest.main()
