from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters/bimcraft"))
sys.path.insert(0, str(ROOT / "adapters/universal-host"))

from mcp_client import BIMCraftMCPClient


class FakePublisher:
    def __init__(self):
        self.snapshot = None

    def publish(self, snapshot):
        self.snapshot = snapshot
        return {"status": "changed", "sequence": 1}


class BIMCraftLiveWorkspaceTests(unittest.TestCase):
    def test_inspected_native_model_is_transformed_into_versioned_workspace_snapshot(self):
        client = object.__new__(BIMCraftMCPClient)
        client._tools = {"desktop_context": {}}
        client.compatibility = SimpleNamespace(detected_version="0.12.0")
        client._workspace_publisher = FakePublisher()
        client.desktop_context = lambda: {
            "document": {"id": "project-42", "name": "Clinic model", "path": "/models/clinic.bim"},
            "active_view": {"name": "3D", "projection": "perspective"},
            "selection": [{"id": "wall-1"}],
            "units": {"length": "mm"},
            "coordinate_system": {"name": "project"},
        }
        client.inspect_model = lambda: {
            "objects": [
                {"uid": "wall-1", "name": "External wall", "type": "Wall", "bounds": [0, 0, 0, 5000, 200, 3000]},
                {"id": "door-1", "name": "Entrance door", "category": "Door"},
            ],
            "object_count": 2,
        }

        result = client.observe_workspace()
        snapshot = client._workspace_publisher.snapshot
        self.assertEqual(result["status"], "observed")
        self.assertEqual(snapshot["application_version"], "0.12.0")
        self.assertEqual(snapshot["document"]["id"], "project-42")
        self.assertEqual(snapshot["objects"][0]["id"], "wall-1")
        self.assertEqual(snapshot["objects"][1]["id"], "door-1")
        self.assertEqual(snapshot["selection"], [{"id": "wall-1"}])
        self.assertEqual(result["native_object_count"], 2)

    def test_missing_object_identity_is_not_invented(self):
        client = object.__new__(BIMCraftMCPClient)
        client._tools = {}
        client.compatibility = SimpleNamespace(detected_version="0.12.0")
        client._workspace_publisher = FakePublisher()
        client.desktop_context = lambda: {"document": {"name": "Unidentified model"}}
        client.inspect_model = lambda: {"objects": [{"name": "Unnamed object without stable identity"}]}
        client.observe_workspace()
        self.assertEqual(client._workspace_publisher.snapshot["objects"], [])


if __name__ == "__main__":
    unittest.main()
