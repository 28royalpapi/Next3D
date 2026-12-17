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
        self.publish_count = 0

    def publish(self, snapshot):
        self.publish_count += 1
        self.snapshot = snapshot
        document = snapshot.get("document") or {}
        if not document.get("id") or not document.get("name"):
            raise ValueError("A stable document ID and name are required.")
        return {"status": "changed", "sequence": self.publish_count}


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

    def test_live_render_image_is_attached_to_the_workspace_snapshot(self):
        import base64
        import struct

        client = object.__new__(BIMCraftMCPClient)
        client._tools = {
            "render": {
                "inputSchema": {"type": "object", "properties": {}, "required": []}
            }
        }
        client.compatibility = SimpleNamespace(detected_version="0.12.0")
        client._workspace_publisher = FakePublisher()
        client.desktop_context = lambda: {
            "document": {"id": "project-render", "name": "Rendered project"},
            "active_view": {"name": "3D"},
        }
        client.inspect_model = lambda: {"objects": [], "object_count": 0}

        png = (
            b"\x89PNG\r\n\x1a\n"
            + struct.pack(">I", 13)
            + b"IHDR"
            + struct.pack(">II", 320, 240)
            + bytes((8, 2, 0, 0, 0))
            + (b"\x00" * 40)
        )
        encoded = base64.b64encode(png).decode("ascii")
        calls = []

        def request(method, params):
            calls.append((method, params))
            return {
                "content": [
                    {"type": "image", "mimeType": "image/png", "data": encoded}
                ]
            }

        client._request = request
        result = client.observe_workspace()
        snapshot = client._workspace_publisher.snapshot

        self.assertEqual(result["status"], "observed")
        self.assertEqual(calls, [("tools/call", {"name": "render", "arguments": {}})])
        self.assertEqual(snapshot["viewport_image"]["mime_type"], "image/png")
        self.assertEqual(snapshot["viewport_image"]["width"], 320)
        self.assertEqual(snapshot["viewport_image"]["height"], 240)
        self.assertEqual(
            snapshot["workspace_summary"]["viewport_capture_status"],
            "captured",
        )

    def test_render_is_not_called_when_live_schema_requires_parameters(self):
        client = object.__new__(BIMCraftMCPClient)
        client._tools = {
            "render": {
                "inputSchema": {
                    "type": "object",
                    "required": ["view_id"],
                    "properties": {"view_id": {"type": "string"}},
                }
            }
        }
        client.compatibility = SimpleNamespace(detected_version="0.12.0")
        client._workspace_publisher = FakePublisher()
        client.desktop_context = lambda: {
            "document": {"id": "project-no-guess", "name": "No guessed render args"}
        }
        client.inspect_model = lambda: {"objects": []}
        client._request = lambda *_args, **_kwargs: self.fail(
            "NextAI must not invent a required render argument."
        )

        result = client.observe_workspace()
        snapshot = client._workspace_publisher.snapshot
        self.assertEqual(result["status"], "observed")
        self.assertNotIn("viewport_image", snapshot)
        self.assertEqual(
            snapshot["workspace_summary"]["viewport_capture_status"],
            "render_requires_live_parameters",
        )

    def test_recent_bimcraft_viewport_image_is_reused_between_render_polls(self):
        import base64
        import struct

        client = object.__new__(BIMCraftMCPClient)
        client._tools = {
            "render": {
                "inputSchema": {"type": "object", "properties": {}, "required": []}
            }
        }
        client.compatibility = SimpleNamespace(detected_version="0.12.0")
        client._workspace_publisher = FakePublisher()
        client.desktop_context = lambda: {
            "document": {"id": "project-cache", "name": "Cached viewport"}
        }
        client.inspect_model = lambda: {"objects": []}
        png = (
            b"\x89PNG\r\n\x1a\n"
            + struct.pack(">I", 13)
            + b"IHDR"
            + struct.pack(">II", 320, 240)
            + bytes((8, 2, 0, 0, 0))
            + (b"\x00" * 40)
        )
        encoded = base64.b64encode(png).decode("ascii")
        calls = []

        def request(method, params):
            calls.append((method, params))
            return {
                "content": [
                    {"type": "image", "mimeType": "image/png", "data": encoded}
                ]
            }

        client._request = request
        first = client.observe_workspace()
        first_image = client._workspace_publisher.snapshot["viewport_image"]
        second = client.observe_workspace()
        second_snapshot = client._workspace_publisher.snapshot

        self.assertEqual(first["status"], "observed")
        self.assertEqual(second["status"], "observed")
        self.assertEqual(len(calls), 1, "Render polling should be rate limited.")
        self.assertEqual(second_snapshot["viewport_image"], first_image)
        self.assertEqual(
            second_snapshot["workspace_summary"]["viewport_capture_status"],
            "cached",
        )

    def test_explicit_live_null_document_writes_shared_l3_close_marker(self):
        import hashlib
        import json
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as temp:
            native_file = Path(temp) / "clinic.bim"
            native_file.write_bytes(b"saved BIMCraft project")
            client = object.__new__(BIMCraftMCPClient)
            client._observing_workspace = False
            client._broker_error = ""
            client._last_observed_document = {
                "id": "bimcraft-project-uid-81",
                "name": "Clinic",
                "path": str(native_file),
                "application_version": "0.12.0",
            }
            client.desktop_context = lambda: {"document": None}
            client.inspect_model = lambda: self.fail(
                "An explicit native no-document state should be handled before inspecting model elements."
            )
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": temp}):
                result = client.observe_workspace()
                project_hash = hashlib.sha256(
                    b"bimcraft|bimcraft-project-uid-81"
                ).hexdigest()
                marker_path = (
                    Path(temp) / "NextAI" / "operator-traces" / "lifecycle"
                    / "closed" / "bimcraft" / (project_hash + ".json")
                )
                marker = json.loads(marker_path.read_text(encoding="utf-8"))

            self.assertEqual(result["status"], "document_closed")
            self.assertTrue(marker["close_confirmed"])
            self.assertEqual(marker["application_version"], "0.12")
            self.assertEqual(marker["source_type"], "native_host_close_event")
            self.assertFalse(marker["synthetic"])
            self.assertEqual(
                marker["close_event"],
                "BIMCraft.desktop_context.active_document_null",
            )
            self.assertIsNone(client._last_observed_document)

    def test_missing_document_field_is_not_misclassified_as_native_close(self):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as temp:
            client = object.__new__(BIMCraftMCPClient)
            client._observing_workspace = False
            client._broker_error = ""
            client._last_observed_document = {
                "id": "bimcraft-project-uid-82",
                "name": "Warehouse",
                "path": str(Path(temp) / "warehouse.bim"),
                "application_version": "0.12.0",
            }
            client.desktop_context = lambda: {"active_view": {"name": "3D"}}
            client.inspect_model = lambda: {"objects": []}
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": temp}):
                result = client.observe_workspace()
                lifecycle = Path(temp) / "NextAI" / "operator-traces" / "lifecycle"

            self.assertEqual(result["status"], "document_identity_unavailable")
            self.assertTrue(client._last_observed_document)
            self.assertFalse(lifecycle.exists())

    def test_bimcraft_native_uid_is_normalized_as_the_document_id(self):
        client = object.__new__(BIMCraftMCPClient)
        client._tools = {}
        client.compatibility = SimpleNamespace(detected_version="0.12.0")
        client._workspace_publisher = FakePublisher()
        client.desktop_context = lambda: {
            "document": {"uid": "native-project-uid", "label": "Warehouse", "file": "/models/warehouse.bim"}
        }
        client.inspect_model = lambda: {"objects": []}
        result = client.observe_workspace()
        self.assertEqual(result["status"], "observed")
        self.assertEqual(client._workspace_publisher.snapshot["document"]["id"], "native-project-uid")
        self.assertEqual(client._workspace_publisher.snapshot["document"]["name"], "Warehouse")
        self.assertEqual(client._workspace_publisher.snapshot["document"]["path"], "/models/warehouse.bim")

    def test_background_observer_repeats_until_stopped(self):
        import threading

        client = object.__new__(BIMCraftMCPClient)
        client._process = SimpleNamespace(poll=lambda: None)
        client._observation_stop = threading.Event()
        client._observation_interval = 0.01
        client._broker_error = ""
        observed = threading.Event()
        calls = []

        def observe():
            calls.append(1)
            if len(calls) >= 2:
                observed.set()
            return {"status": "observed"}

        client.observe_workspace = observe
        client._start_workspace_observer()
        try:
            self.assertTrue(observed.wait(1.0), "The live observer did not poll repeatedly.")
            self.assertGreaterEqual(len(calls), 2)
        finally:
            client._observation_stop.set()
            thread = client._observation_thread
            if thread is not None:
                thread.join(timeout=1.0)

    def test_missing_object_identity_is_not_invented(self):
        client = object.__new__(BIMCraftMCPClient)
        client._tools = {}
        client.compatibility = SimpleNamespace(detected_version="0.12.0")
        client._workspace_publisher = FakePublisher()
        client.desktop_context = lambda: {"document": {"name": "Unidentified model"}}
        client.inspect_model = lambda: {"objects": [{"name": "Unnamed object without stable identity"}]}
        result = client.observe_workspace()
        self.assertEqual(result["status"], "document_identity_unavailable")
        self.assertEqual(client._workspace_publisher.publish_count, 0)


if __name__ == "__main__":
    unittest.main()
