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
    connector_status, publish_approved_floor_plan, write_connector_status,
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

    def test_connector_status_is_per_host(self):
        write_connector_status("bimcraft", "BIMCraft", "1.0", "bimcraft-mcp", "0.1")
        self.assertEqual(connector_status("bimcraft")["status"], "connected")
        self.assertIsNone(connector_status("autocad"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
