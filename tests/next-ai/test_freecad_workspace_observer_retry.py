from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[2]
OBSERVER_PATH = ROOT / "adapters/freecad/NextAIWorkbench/workspace_observer.py"


class FakeConsole:
    def __init__(self):
        self.messages = []

    def PrintMessage(self, message):
        self.messages.append(("info", message))

    def PrintWarning(self, message):
        self.messages.append(("warning", message))


class FakePublisher:
    def __init__(self, *, fail_first=False):
        self.fail_first = fail_first
        self.calls = 0
        self.snapshots = []

    def publish(self, snapshot):
        self.calls += 1
        self.snapshots.append(snapshot)
        if self.fail_first and self.calls == 1:
            raise RuntimeError("broker restarted")
        return {"status": "changed", "sequence": self.calls, "changes": []}


def load_observer_module():
    adapter_stub = types.ModuleType("adapter")
    adapter_stub.host_identity = lambda: types.SimpleNamespace(host_id="freecad")
    adapter_stub.register_with_broker = lambda: {"status": "registered"}

    publisher_stub = types.ModuleType("workspace_publisher")
    publisher_stub.WorkspacePublisher = lambda host_id: FakePublisher()

    previous_adapter = sys.modules.get("adapter")
    previous_publisher = sys.modules.get("workspace_publisher")
    sys.modules["adapter"] = adapter_stub
    sys.modules["workspace_publisher"] = publisher_stub
    try:
        spec = importlib.util.spec_from_file_location("nextai_freecad_workspace_observer_test", OBSERVER_PATH)
        if spec is None or spec.loader is None:
            raise RuntimeError("Could not load the FreeCAD workspace observer module.")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        if previous_adapter is None:
            sys.modules.pop("adapter", None)
        else:
            sys.modules["adapter"] = previous_adapter
        if previous_publisher is None:
            sys.modules.pop("workspace_publisher", None)
        else:
            sys.modules["workspace_publisher"] = previous_publisher


OBSERVER = load_observer_module()


def make_observer():
    observer = object.__new__(OBSERVER.FreeCADWorkspaceObserver)
    observer.App = types.SimpleNamespace(Console=FakeConsole())
    observer.publisher = None
    observer._host_id = "freecad"
    observer._next_registration_attempt = 0.0
    observer._registration_backoff = 3.0
    observer._dirty = True
    observer._last_attempt = 0.0
    observer._last_warning = -100.0
    observer.snapshot = lambda: {"application_name": "FreeCAD", "document": {"id": "test"}}
    return observer


class FakeView:
    def __init__(self):
        self.camera = "camera-state-1"
        self.orientation = "orientation-1"
        self.camera_type = "Orthographic"

    def getCameraOrientation(self):
        return self.orientation

    def getCamera(self):
        return self.camera

    def getCameraType(self):
        return self.camera_type


class FakeGui:
    def __init__(self, view):
        self.view = view

    def activeDocument(self):
        return types.SimpleNamespace(activeView=lambda: self.view)

    def activeWorkbench(self):
        return types.SimpleNamespace(name=lambda: "Part")


class FreeCADWorkspaceObserverRetryTests(unittest.TestCase):
    def test_native_viewport_capture_returns_bounded_jpeg_payload(self):
        class FakeView:
            def saveImage(self, filename, width, height, background):
                Path(filename).write_bytes(b"\xff\xd8" + b"viewport-image" * 3 + b"\xff\xd9")

        image = OBSERVER._capture_viewport_image(FakeView())
        self.assertEqual(image["mime_type"], "image/jpeg")
        self.assertEqual(image["width"], 768)
        self.assertEqual(image["height"], 576)
        self.assertTrue(image["data_base64"].startswith("/9j/"))
        self.assertEqual(image["source"], "FreeCAD active 3D viewport")

    def test_native_viewport_capture_retries_at_lower_resolution_when_large(self):
        class FakeView:
            def __init__(self):
                self.widths = []
            def saveImage(self, filename, width, height, background):
                self.widths.append(width)
                size = 260_000 if width == 768 else 120_000
                Path(filename).write_bytes(b"\xff\xd8" + (b"x" * (size - 4)) + b"\xff\xd9")

        view = FakeView()
        image = OBSERVER._capture_viewport_image(view)
        self.assertEqual(view.widths, [768, 640])
        self.assertEqual(image["width"], 640)
        self.assertLessEqual(len(image["data_base64"]), 300_000)

    def test_camera_only_change_marks_live_workspace_dirty_and_publishes(self):
        observer = make_observer()
        view = FakeView()
        observer.Gui = FakeGui(view)
        observer._last_view_signature = observer._view_signature()
        observer._dirty = False
        published = []
        def publish():
            published.append(observer._dirty)
            observer._dirty = False
        observer.publish_if_changed = publish

        view.camera = "camera-state-2"
        observer._tick()

        self.assertEqual(published, [True])
        self.assertEqual(observer._last_view_signature[1], "camera-state-2")

        # Orientation and projection changes are also observed independently.
        view.orientation = "orientation-2"
        observer._tick()
        self.assertEqual(published, [True, True])
        self.assertEqual(observer._last_view_signature[0], "orientation-2")

    def test_native_document_delete_writes_shared_l3_close_marker(self):
        import tempfile

        with tempfile.TemporaryDirectory() as temp:
            native_file = Path(temp) / "warehouse.FCStd"
            native_file.write_bytes(b"saved FreeCAD project")
            observer = make_observer()
            observer.App.Version = lambda: (26, 3, 0)
            observer._documents_by_name = {
                "Warehouse": {
                    "id": "freecad-persistent-uid-42",
                    "name": "Warehouse",
                    "path": str(native_file),
                }
            }
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": temp}):
                observer.slotDeletedDocument("Warehouse")
                project_hash = hashlib.sha256(
                    b"freecad|freecad-persistent-uid-42"
                ).hexdigest()
                marker_path = (
                    Path(temp) / "NextAI" / "operator-traces" / "lifecycle"
                    / "closed" / "freecad" / (project_hash + ".json")
                )
                marker = json.loads(marker_path.read_text(encoding="utf-8"))

            self.assertTrue(marker["close_confirmed"])
            self.assertEqual(marker["application_version"], "26.3")
            self.assertEqual(marker["source_type"], "native_host_close_event")
            self.assertFalse(marker["synthetic"])
            self.assertEqual(marker["close_event"], "FreeCAD.slotDeletedDocument")
            self.assertEqual(observer._documents_by_name, {})

    def test_unsaved_freecad_document_close_does_not_emit_l3_marker(self):
        import tempfile

        with tempfile.TemporaryDirectory() as temp:
            observer = make_observer()
            observer.App.Version = lambda: (26, 3, 0)
            observer._documents_by_name = {
                "Untitled": {
                    "id": "freecad-unsaved-uid",
                    "name": "Untitled",
                    "path": "",
                }
            }
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": temp}):
                observer.slotDeletedDocument("Untitled")
                lifecycle = Path(temp) / "NextAI" / "operator-traces" / "lifecycle"
            self.assertFalse(lifecycle.exists())

    def test_broker_unavailable_at_startup_is_retried_without_stopping_observer(self):
        observer = make_observer()
        registration = mock.Mock(side_effect=[RuntimeError("broker not started"), None])
        publisher = FakePublisher()

        with mock.patch.object(OBSERVER, "register_with_broker", registration), \
             mock.patch.object(OBSERVER, "WorkspacePublisher", return_value=publisher), \
             mock.patch.object(OBSERVER.time, "monotonic", side_effect=[1.0, 2.0, 4.1]):
            observer.publish_if_changed(force=True)
            self.assertIsNone(observer.publisher)
            self.assertEqual(observer._next_registration_attempt, 4.0)

            # The next timer tick occurs inside the backoff window; no rapid retry.
            observer.publish_if_changed()
            self.assertEqual(registration.call_count, 1)

            # The later timer tick registers and publishes the current live document.
            observer.publish_if_changed()
            self.assertIs(observer.publisher, publisher)
            self.assertEqual(registration.call_count, 2)
            self.assertEqual(publisher.calls, 1)
            self.assertEqual(publisher.snapshots[0]["application_name"], "FreeCAD")
            self.assertFalse(observer._dirty)

    def test_broker_restart_invalidates_publisher_and_recovers(self):
        observer = make_observer()
        broken_publisher = FakePublisher(fail_first=True)
        recovered_publisher = FakePublisher()
        observer.publisher = broken_publisher
        registration = mock.Mock(return_value={"status": "registered"})

        with mock.patch.object(OBSERVER, "register_with_broker", registration), \
             mock.patch.object(OBSERVER, "WorkspacePublisher", return_value=recovered_publisher), \
             mock.patch.object(OBSERVER.time, "monotonic", side_effect=[1.0, 2.0, 4.1]):
            observer.publish_if_changed(force=True)
            self.assertIsNone(observer.publisher)
            self.assertEqual(observer._next_registration_attempt, 4.0)

            observer.publish_if_changed()
            self.assertEqual(registration.call_count, 0)

            observer.publish_if_changed()
            self.assertIs(observer.publisher, recovered_publisher)
            self.assertEqual(registration.call_count, 1)
            self.assertEqual(recovered_publisher.calls, 1)
            self.assertFalse(observer._dirty)


if __name__ == "__main__":
    unittest.main()
