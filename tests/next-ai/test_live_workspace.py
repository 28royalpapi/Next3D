from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters/universal-host"))

from live_workspace import LiveWorkspaceError, LiveWorkspaceJournal
from broker import BrokerState
from nextai_host_core import HostContractError


def snapshot(objects=None, *, selection=None, view=None, document_id="doc-1", version="2025.1", native_catalogue=None):
    return {
        "application_name": "Test CAD",
        "application_version": version,
        "document": {"id": document_id, "name": "model.dwg"},
        "units": {"linear": "mm"},
        "coordinate_system": {"name": "WCS"},
        "active_view": view or {"name": "Model", "projection": "orthographic"},
        "selection": selection or [],
        "active_command": "",
        "objects": objects or [],
        "native_catalogue": native_catalogue or {},
        "object_count": len(objects or []),
    }


class LiveWorkspaceJournalTests(unittest.TestCase):
    def test_first_snapshot_opens_workspace_and_reports_objects(self):
        journal = LiveWorkspaceJournal()
        result = journal.publish("autocad", snapshot([
            {"id": "A1", "label": "Exterior wall", "type": "Polyline"}
        ]))
        self.assertEqual(result["status"], "changed")
        self.assertEqual(result["sequence"], 1)
        self.assertEqual(result["changes"][0]["kind"], "workspace_opened")
        current = journal.current("autocad")
        self.assertEqual(current["snapshot"]["objects"][0]["id"], "A1")

    def test_manually_added_modified_and_deleted_objects_are_observed(self):
        journal = LiveWorkspaceJournal()
        journal.publish("revit", snapshot([
            {"uid": "wall-1", "label": "Wall A", "type_id": "Wall"}
        ]))
        added = journal.publish("revit", snapshot([
            {"uid": "wall-1", "label": "Wall A", "type_id": "Wall"},
            {"uid": "door-1", "label": "Door A", "type_id": "FamilyInstance"}
        ]))
        self.assertIn("objects_added", [item["kind"] for item in added["changes"]])
        changed = journal.publish("revit", snapshot([
            {"uid": "wall-1", "label": "Wall A edited", "type_id": "Wall"},
            {"uid": "door-1", "label": "Door A", "type_id": "FamilyInstance"}
        ]))
        self.assertIn("objects_modified", [item["kind"] for item in changed["changes"]])
        removed = journal.publish("revit", snapshot([
            {"uid": "door-1", "label": "Door A", "type_id": "FamilyInstance"}
        ]))
        self.assertIn("objects_deleted", [item["kind"] for item in removed["changes"]])

    def test_selection_and_view_changes_are_distinct_from_geometry_changes(self):
        journal = LiveWorkspaceJournal()
        journal.publish("freecad", snapshot())
        result = journal.publish("freecad", snapshot(
            selection=[{"id": "Body"}],
            view={"name": "Isometric", "projection": "perspective"},
        ))
        kinds = {item["kind"] for item in result["changes"]}
        self.assertIn("selection_changed", kinds)
        self.assertIn("view_changed", kinds)
        self.assertNotIn("objects_added", kinds)

    def test_identical_snapshot_does_not_create_noise_events(self):
        journal = LiveWorkspaceJournal()
        sample = snapshot([{"id": "box", "type": "Part::Box"}])
        first = journal.publish("freecad", sample)
        second = journal.publish("freecad", sample)
        self.assertEqual(first["sequence"], second["sequence"])
        self.assertEqual(second["status"], "unchanged")

    def test_document_switch_is_explicit(self):
        journal = LiveWorkspaceJournal()
        journal.publish("autocad", snapshot())
        result = journal.publish("autocad", snapshot(document_id="doc-2"))
        self.assertIn("document_switched", [item["kind"] for item in result["changes"]])

    def test_rejects_missing_stable_identity_duplicate_ids_and_unsupported_host(self):
        journal = LiveWorkspaceJournal()
        with self.assertRaises(LiveWorkspaceError):
            journal.publish("autocad", {"application_version": "2025", "document": {}})
        with self.assertRaises(LiveWorkspaceError):
            journal.publish("autocad", snapshot([{"label": "No durable ID"}]))
        with self.assertRaises(LiveWorkspaceError):
            journal.publish("autocad", snapshot([{"id": "same"}, {"id": "same"}]))
        with self.assertRaises(LiveWorkspaceError):
            journal.publish("unknown-cad", snapshot())

    def test_journal_is_bounded_and_reports_history_gaps(self):
        journal = LiveWorkspaceJournal(max_events=8)
        journal.publish("bimcraft", snapshot())
        for index in range(12):
            journal.publish("bimcraft", snapshot(selection=[{"id": str(index)}]))
        events = journal.events_since("bimcraft", after_sequence=0)
        self.assertLessEqual(len(events["events"]), 8)
        self.assertTrue(events["history_gap"])

    def test_operator_context_exposes_broker_observation_time_for_reopen_verification(self):
        journal = LiveWorkspaceJournal()
        journal.publish("freecad", snapshot())
        context = journal.operator_context("freecad")
        self.assertGreater(context["last_observed_at"], 0.0)
        self.assertTrue(context["observation_is_live"])

    def test_operator_context_contains_current_geometry_selection_and_recent_changes(self):
        journal = LiveWorkspaceJournal()
        journal.publish("freecad", snapshot([
            {"id": "Body", "type": "PartDesign::Body", "bounds_mm": [0, 0, 0, 100, 80, 40]}
        ]))
        journal.publish("freecad", snapshot(
            [{"id": "Body", "type": "PartDesign::Body", "bounds_mm": [0, 0, 0, 120, 80, 40]}],
            selection=[{"id": "Body"}],
        ))
        context = journal.operator_context("freecad")
        self.assertTrue(context["observation_is_live"])
        self.assertEqual(context["objects"][0]["id"], "Body")
        self.assertEqual(context["selection"][0]["id"], "Body")
        self.assertTrue(context["recent_changes"])

    def test_autocad_block_definitions_survive_normalisation_for_native_block_insertion(self):
        catalogue = {
            "block_definitions": [
                {"name": "Door_900", "handle": "2A", "is_dynamic": False},
                {"name": "Window_1200", "handle": "2B", "is_dynamic": True},
            ]
        }
        journal = LiveWorkspaceJournal()
        journal.publish("autocad", snapshot(native_catalogue=catalogue))
        observed = journal.operator_context("autocad")["native_catalogue"]["block_definitions"]
        self.assertEqual([item["name"] for item in observed], ["Door_900", "Window_1200"])
        self.assertTrue(observed[1]["is_dynamic"])

    def test_native_host_catalogue_survives_normalisation_and_is_available_to_the_operator(self):
        catalogue = {
            "levels": [{"unique_id": "level-1", "name": "Level 1"}],
            "wall_types": [{"unique_id": "wall-type-1", "name": "Generic - 200mm"}],
            "family_symbols": [{"unique_id": "door-type-1", "name": "Single-Flush", "category": "Doors"}],
        }
        journal = LiveWorkspaceJournal()
        journal.publish("revit", snapshot(native_catalogue=catalogue))
        context = journal.operator_context("revit")
        self.assertEqual(context["native_catalogue"]["levels"][0]["unique_id"], "level-1")
        self.assertEqual(context["native_catalogue"]["wall_types"][0]["unique_id"], "wall-type-1")
        self.assertEqual(context["native_catalogue"]["family_symbols"][0]["category"], "Doors")

    def test_model_revision_hash_ignores_selection_view_and_active_command(self):
        journal = LiveWorkspaceJournal()
        geometry = [{"id": "wall-1", "type": "Wall", "bounds": [0, 0, 0, 100, 10, 300]}]
        first = snapshot(geometry, selection=[], view={"name": "Plan"}, native_catalogue={})
        first["active_command"] = ""
        journal.publish("autocad", first)
        initial_hash = journal.operator_context("autocad")["model_revision_hash"]

        selected_and_zoomed = snapshot(
            geometry,
            selection=[{"id": "wall-1"}],
            view={"name": "Isometric", "scale": 2},
            native_catalogue={},
        )
        selected_and_zoomed["active_command"] = "MOVE"
        journal.publish("autocad", selected_and_zoomed)
        self.assertEqual(journal.operator_context("autocad")["model_revision_hash"], initial_hash)

    def test_model_revision_hash_changes_when_native_geometry_or_catalogue_changes(self):
        journal = LiveWorkspaceJournal()
        journal.publish("revit", snapshot(
            [{"id": "wall-1", "type": "Wall", "bounds": [0, 0, 0, 100, 10, 300]}],
            native_catalogue={"wall_types": [{"unique_id": "type-a"}]},
        ))
        initial_hash = journal.operator_context("revit")["model_revision_hash"]
        journal.publish("revit", snapshot(
            [{"id": "wall-1", "type": "Wall", "bounds": [0, 0, 0, 120, 10, 300]}],
            native_catalogue={"wall_types": [{"unique_id": "type-a"}]},
        ))
        self.assertNotEqual(journal.operator_context("revit")["model_revision_hash"], initial_hash)

    def test_bounded_native_viewport_image_is_available_to_operator_context(self):
        journal = LiveWorkspaceJournal()
        image_data = "/9j/" + ("A" * 100)
        state = snapshot(
            [{"id": "wall-1", "type": "Wall"}],
            native_catalogue={},
        )
        state["viewport_image"] = {
            "mime_type": "image/jpeg",
            "data_base64": image_data,
            "width": 768,
            "height": 576,
            "source": "FreeCAD active 3D viewport",
            "captured_at": "2026-12-17T12:00:00+00:00",
        }
        journal.publish("freecad", state)
        context = journal.operator_context("freecad")
        self.assertEqual(context["viewport_image"]["mime_type"], "image/jpeg")
        self.assertEqual(context["viewport_image"]["width"], 768)
        self.assertEqual(context["viewport_image"]["data_base64"], image_data)

    def test_oversized_or_untrusted_viewport_image_is_not_forwarded(self):
        journal = LiveWorkspaceJournal()
        state = snapshot([{"id": "wall-1", "type": "Wall"}])
        state["viewport_image"] = {
            "mime_type": "image/jpeg",
            "data_base64": "/9j/" + ("A" * 300_001),
            "width": 768,
            "height": 576,
        }
        journal.publish("freecad", state)
        context = journal.operator_context("freecad")
        self.assertIsNone(context["viewport_image"])

    def test_viewport_camera_image_does_not_change_model_revision_identity(self):
        journal = LiveWorkspaceJournal()
        state = snapshot([{"id": "wall-1", "type": "Wall"}])
        state["viewport_image"] = {
            "mime_type": "image/jpeg", "data_base64": "/9j/" + ("A" * 100),
            "width": 768, "height": 576,
        }
        journal.publish("freecad", state)
        first_hash = journal.operator_context("freecad")["model_revision_hash"]
        state["viewport_image"] = {
            "mime_type": "image/jpeg", "data_base64": "/9j/" + ("B" * 100),
            "width": 768, "height": 576,
        }
        journal.publish("freecad", state)
        self.assertEqual(journal.operator_context("freecad")["model_revision_hash"], first_hash)

    def test_oversized_combined_snapshot_drops_image_but_keeps_native_geometry(self):
        journal = LiveWorkspaceJournal()
        large_properties = {f"property_{index}": "x" * 4096 for index in range(100)}
        objects = [
            {"id": "wall-a", "type": "Wall", "properties": large_properties},
            {"id": "wall-b", "type": "Wall", "properties": large_properties},
        ]
        state = snapshot(objects)
        state["viewport_image"] = {
            "mime_type": "image/jpeg",
            "data_base64": "/9j/" + ("A" * 100_000),
            "width": 768,
            "height": 576,
        }
        journal.publish("freecad", state)
        context = journal.operator_context("freecad")
        self.assertEqual(len(context["objects"]), 2)
        self.assertEqual(context["objects"][0]["type"], "Wall")
        self.assertIsNone(context["viewport_image"])

    def test_rejects_non_finite_geometry_values(self):
        journal = LiveWorkspaceJournal()
        with self.assertRaises(LiveWorkspaceError):
            journal.publish("freecad", snapshot([{"id": "bad", "volume": float("nan")}]))

    def test_broker_requires_registered_host_and_matching_version_for_live_observation(self):
        state = BrokerState()
        with self.assertRaises(HostContractError):
            state.publish_workspace("autocad", snapshot())
        state.registry.register({
            "host": {
                "host_id": "autocad",
                "product_name": "AutoCAD",
                "application_version": "2025.1",
                "adapter_id": "autocad-test",
                "adapter_version": "0.1",
                "operating_system": "windows",
            },
            "capabilities": [{"id": "autocad.inspect", "access": "observe", "status": "implemented"}],
        })
        with self.assertRaises(HostContractError):
            state.publish_workspace("autocad", snapshot(version="2026.0"))
        receipt = state.publish_workspace("autocad", snapshot([
            {"id": "H1", "type": "Line", "label": "Wall axis"}
        ]))
        self.assertEqual(receipt["status"], "changed")
        context = state.current_workspace("autocad")
        self.assertTrue(context["observation_is_live"])
        self.assertEqual(context["objects"][0]["id"], "H1")


if __name__ == "__main__":
    unittest.main()
