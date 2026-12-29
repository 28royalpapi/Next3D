from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from host_handoff import (
    HandoffError, claim_next_floor_plan, complete_floor_plan,
    connector_status, publish_approved_floor_plan, publish_approved_multistorey_building,
    write_connector_status,
)


class HostHandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.previous = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self.temp.name

    def tearDown(self):
        if self.previous is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self.previous
        self.temp.cleanup()

    def plan(self):
        return {
            "schema_version": "1.0.0", "units": "mm",
            "envelope": {"width_mm": 12000, "depth_mm": 15000},
            "wall_height_mm": 2700, "wall_thickness_mm": 150,
            "rooms": [
                {"id": "living", "name": "Living", "rect": {"x_mm": 150, "y_mm": 150, "width_mm": 5000, "depth_mm": 4500}},
                {"id": "bed", "name": "Bedroom", "rect": {"x_mm": 5400, "y_mm": 150, "width_mm": 3500, "depth_mm": 3500}}
            ]
        }

    def test_approved_plan_claim_and_native_execution_receipt(self):
        queued = publish_approved_floor_plan("autocad", self.plan())
        pending = json.loads(Path(queued["path"]).read_text(encoding="utf-8"))
        self.assertIs(pending["approved_by_user"], True)
        claimed = claim_next_floor_plan("autocad")
        self.assertIsNotNone(claimed)
        envelope, processing = claimed
        self.assertIsNone(claim_next_floor_plan("autocad"))
        receipt = complete_floor_plan(envelope, processing, {
            "status": "succeeded", "native_object_count": 12, "save_reopen": "PASS"
        })
        self.assertEqual(receipt["result"]["status"], "succeeded")
        result_path = Path(self.temp.name) / "NextAI" / "handoff" / "results" / f"{queued['request_id']}.json"
        self.assertTrue(result_path.is_file())
        self.assertFalse(processing.exists())

    def test_host_queues_are_isolated(self):
        publish_approved_floor_plan("freecad", self.plan())
        self.assertIsNone(claim_next_floor_plan("revit"))
        self.assertIsNotNone(claim_next_floor_plan("freecad"))

    def test_bad_host_and_overlapping_geometry_are_rejected(self):
        with self.assertRaises(HandoffError):
            publish_approved_floor_plan("invented-cad", self.plan())
        bad = self.plan()
        bad["rooms"][1]["rect"]["x_mm"] = 1000
        with self.assertRaises(ValueError):
            publish_approved_floor_plan("revit", bad)

    def multistorey_spec(self):
        def plan(name):
            return {
                "schema_version": "1.0.0", "units": "mm",
                "building_name": "Handoff Mansion", "storey_name": name,
                "envelope": {"width_mm": 6000, "depth_mm": 6000},
                "wall_height_mm": 3000, "wall_thickness_mm": 200,
                "rooms": [
                    {"id": "living-" + name, "name": "Living " + name,
                     "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 2500, "depth_mm": 3000}},
                    {"id": "stair-" + name, "name": "Dog-leg Stairwell " + name,
                     "space_type": "stairwell",
                     "rect": {"x_mm": 2500, "y_mm": 0, "width_mm": 2200, "depth_mm": 4000}},
                    {"id": "bedroom-" + name, "name": "Bedroom " + name,
                     "rect": {"x_mm": 4700, "y_mm": 0, "width_mm": 1300, "depth_mm": 3000}},
                ],
            }
        return {
            "plot": {"width_mm": 7000, "depth_mm": 7000},
            "roof": {"type": "hip", "pitch_degrees": 30, "thickness_mm": 150, "overhang_mm": 300},
            "levels": [
                {"level_id": "ground", "level_name": "Ground Floor",
                 "floor_to_floor_height_mm": 3600, "clear_ceiling_height_mm": 3000,
                 "slab_thickness_mm": 200, "ceiling_service_zone_mm": 200,
                 "floor_plate": {"x_mm": 0, "y_mm": 0, "width_mm": 6000, "depth_mm": 6000},
                 "floor_plan": plan("Ground")},
                {"level_id": "first", "level_name": "First Floor",
                 "floor_to_floor_height_mm": 3200, "clear_ceiling_height_mm": 2700,
                 "slab_thickness_mm": 200, "ceiling_service_zone_mm": 200,
                 "floor_plate": {"x_mm": 0, "y_mm": 0, "width_mm": 6000, "depth_mm": 6000},
                 "floor_plan": plan("First")},
            ],
            "voids": [],
            "staircases": [{
                "type": "dog_leg", "source_level_id": "ground", "upper_level_id": "first",
                "clear_width_mm": 900, "tread_depth_mm": 280, "landing_depth_mm": 900,
                "dog_leg_newel_gap_mm": 150,
                "stairwell_rect": {"x_mm": 2500, "y_mm": 0, "width_mm": 2200, "depth_mm": 4000},
            }],
        }

    def test_approved_multistorey_building_preserves_per_level_hosted_openings(self):
        spec = self.multistorey_spec()
        for level in spec["levels"]:
            plan = level["floor_plan"]
            living_id = "living-" + level["level_name"].split()[0]
            plan["openings"] = [
                {
                    "id": level["level_id"] + "-entry",
                    "kind": "door",
                    "room_id": living_id,
                    "wall": "south",
                    "offset_mm": 700,
                    "width_mm": 900,
                    "height_mm": 2100,
                    "sill_height_mm": 0,
                },
                {
                    "id": level["level_id"] + "-window",
                    "kind": "window",
                    "room_id": living_id,
                    "wall": "north",
                    "offset_mm": 500,
                    "width_mm": 1200,
                    "height_mm": 1200,
                    "sill_height_mm": 900,
                },
            ]

        queued = publish_approved_multistorey_building("freecad", spec)
        claimed = claim_next_floor_plan(
            "freecad", operations=("create_floor_plan", "create_multistorey_building")
        )
        self.assertIsNotNone(claimed)
        envelope, processing = claimed
        levels = envelope["building_spec"]["levels"]
        self.assertEqual([len(item["floor_plan"]["openings"]) for item in levels], [2, 2])
        self.assertEqual(
            [item["floor_plan"]["openings"][0]["id"] for item in levels],
            ["ground-entry", "first-entry"],
        )
        complete_floor_plan(envelope, processing, {"status": "succeeded", "level_count": 2})
        self.assertTrue(Path(queued["path"]).is_file() is False)

    def test_approved_multistorey_building_claim_and_receipt(self):
        spec = self.multistorey_spec()
        queued = publish_approved_multistorey_building("freecad", spec)
        claimed = claim_next_floor_plan(
            "freecad", operations=("create_floor_plan", "create_multistorey_building")
        )
        self.assertIsNotNone(claimed)
        envelope, processing = claimed
        self.assertEqual(envelope["operation"], "create_multistorey_building")
        self.assertEqual(len(envelope["building_spec"]["levels"]), 2)
        receipt = complete_floor_plan(envelope, processing, {
            "status": "succeeded", "level_count": 2, "save_reopen": "PASS"
        })
        self.assertEqual(receipt["result"]["level_count"], 2)
        self.assertFalse(processing.exists())

    def test_multistorey_roof_specification_is_validated_before_queueing(self):
        spec = self.multistorey_spec()
        spec["roof"]["type"] = "unsupported"
        with self.assertRaises(HandoffError):
            publish_approved_multistorey_building("freecad", spec)

        spec = self.multistorey_spec()
        spec["roof"]["pitch_degrees"] = 75
        with self.assertRaises(HandoffError):
            publish_approved_multistorey_building("freecad", spec)

        spec = self.multistorey_spec()
        queued = publish_approved_multistorey_building("freecad", spec)
        pending = json.loads(Path(queued["path"]).read_text(encoding="utf-8"))
        self.assertEqual(pending["building_spec"]["roof"]["type"], "hip")

    def test_multistorey_building_requires_freecad_and_every_stair_transition(self):
        spec = self.multistorey_spec()
        with self.assertRaises(HandoffError):
            publish_approved_multistorey_building("revit", spec)
        spec["staircases"] = []
        with self.assertRaises(HandoffError):
            publish_approved_multistorey_building("freecad", spec)

    def test_connector_status_is_per_host(self):
        write_connector_status("bimcraft", "BIMCraft", "1.0", "bimcraft-mcp", "0.1")
        self.assertEqual(connector_status("bimcraft")["status"], "connected")
        self.assertIsNone(connector_status("autocad"))

    def test_verified_native_viewport_child_is_published_with_document_and_session(self):
        viewport = {
            "host_id": "freecad",
            "document_id": "TestDocument",
            "session_id": "freecad-session",
            "window_handle": "0x123456",
            "process_id": os.getpid(),
            "window_kind": "viewport_child",
            "is_verified_viewport": True,
            "visible": True,
        }
        write_connector_status(
            "freecad", "FreeCAD", "1.0", "freecad-workbench", "0.2.0",
            document_id="TestDocument", session_id="freecad-session",
            native_viewport=viewport,
        )
        saved = connector_status("freecad")
        self.assertEqual(saved["native_viewport"]["window_handle"], "0x123456")
        self.assertEqual(saved["native_viewport"]["document_id"], "TestDocument")
        self.assertEqual(saved["native_viewport"]["session_id"], "freecad-session")

    def test_native_viewport_top_level_or_unverified_window_is_rejected(self):
        base = {
            "host_id": "freecad",
            "document_id": "TestDocument",
            "session_id": "freecad-session",
            "window_handle": "0x123456",
            "process_id": os.getpid(),
            "window_kind": "viewport_child",
            "is_verified_viewport": True,
            "visible": True,
        }
        cases = (
            {**base, "window_kind": "application_frame"},
            {**base, "is_verified_viewport": False},
            {**base, "visible": False},
            {**base, "process_id": os.getpid() + 1},
            {**base, "document_id": "OtherDocument"},
            {**base, "session_id": "stale-session"},
        )
        for viewport in cases:
            with self.subTest(viewport=viewport):
                with self.assertRaises(HandoffError):
                    write_connector_status(
                        "freecad", "FreeCAD", "1.0", "freecad-workbench", "0.2.0",
                        document_id="TestDocument", session_id="freecad-session",
                        native_viewport=viewport,
                    )


if __name__ == "__main__":
    unittest.main(verbosity=2)
