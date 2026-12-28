from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from host_handoff import (
    HandoffError,
    claim_next_native_action,
    complete_native_action,
    publish_approved_native_action,
    write_connector_status,
)


def canonical_hash(value):
    payload = json.dumps(
        value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class NativeActionHandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.previous_local = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self.temp.name
        self.host = "freecad"
        self.version = "1.0.0"
        self.document_id = "NextAI_Test_Drawing"
        self.session_id = "freecad-test-session"
        self.schema = {
            "type": "object",
            "properties": {
                "start": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
                "end": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
                "units": {"type": "string", "enum": ["mm"]},
                "coordinate_system": {"type": "string", "enum": ["document_world"]},
            },
            "required": ["start", "end", "units", "coordinate_system"],
            "additionalProperties": False,
        }
        self.tool = {
            "host": self.host,
            "tool_id": "freecad.create_draft_line",
            "schema_version": "freecad-draft-api-1.0.0",
            "schema": self.schema,
            "schema_sha256": canonical_hash(self.schema),
            "read_only": False,
        }
        self.publish_status()

    def tearDown(self):
        if self.previous_local is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self.previous_local
        self.temp.cleanup()

    def publish_status(self, *, document_id=None, session_id=None, tools=None):
        return write_connector_status(
            self.host, "FreeCAD", self.version,
            "freecad-native-python-workbench", "0.2.0",
            available_native_tools=[self.tool] if tools is None else tools,
            document_id=self.document_id if document_id is None else document_id,
            session_id=self.session_id if session_id is None else session_id,
        )

    def arguments(self):
        return {
            "start": [0, 0, 0],
            "end": [5000, 0, 0],
            "units": "mm",
            "coordinate_system": "document_world",
        }

    def publish(self, *, arguments=None, tool_id=None, schema_hash=None, idempotency_key=None):
        return publish_approved_native_action(
            self.host, self.version, self.document_id,
            tool_id or self.tool["tool_id"],
            schema_hash or self.tool["schema_sha256"],
            self.arguments() if arguments is None else arguments,
            idempotency_key=idempotency_key,
        )

    def test_approved_native_action_round_trips_with_live_receipt(self):
        queued = self.publish()
        self.assertEqual(queued["status"], "queued")
        pending = json.loads(Path(queued["path"]).read_text(encoding="utf-8"))
        self.assertEqual(pending["schema_version"], "nextai.native-action.v1")
        self.assertEqual(pending["session_id"], self.session_id)
        self.assertEqual(pending["document_id"], self.document_id)
        self.assertTrue(pending["approval_required"])
        self.assertEqual(pending["approval_status"], "approved")
        self.assertEqual(pending["schema_hash"], self.tool["schema_sha256"])

        claimed = claim_next_native_action(
            self.host, self.version, self.document_id, self.session_id
        )
        self.assertIsNotNone(claimed)
        envelope, processing = claimed
        self.assertEqual(envelope["request_id"], queued["request_id"])
        self.assertTrue(envelope["operation_id"])
        self.assertIsNone(claim_next_native_action(
            self.host, self.version, self.document_id, self.session_id
        ))

        result = {
            "request_id": envelope["request_id"],
            "operation_id": envelope["operation_id"],
            "host_id": self.host,
            "host_version": self.version,
            "document_id": self.document_id,
            "tool_id": self.tool["tool_id"],
            "status": "succeeded",
            "verified": True,
            "native_operation": "Draft.make_line",
            "native_object_ids": ["Line001"],
            "geometry": {"length_mm": 5000},
        }
        receipt = complete_native_action(envelope, processing, result)
        self.assertEqual(receipt["result"]["status"], "succeeded")
        self.assertEqual(receipt["result"]["native_object_ids"], ["Line001"])
        self.assertFalse(processing.exists())
        result_path = (
            Path(self.temp.name) / "NextAI" / "handoff" / "native-actions"
            / "results" / f"{queued['request_id']}.json"
        )
        self.assertTrue(result_path.is_file())

    def test_duplicate_approval_with_same_idempotency_key_returns_original_request(self):
        key = "a" * 32
        first = self.publish(idempotency_key=key)
        second = self.publish(idempotency_key=key)
        self.assertEqual(first["request_id"], second["request_id"])
        self.assertEqual(first["status"], "queued")
        self.assertEqual(second["status"], "deduplicated")
        pending_files = list(
            (Path(self.temp.name) / "NextAI" / "handoff" / "native-actions"
             / "pending" / self.host).glob("*.json")
        )
        self.assertEqual(len(pending_files), 1)

    def test_reusing_idempotency_key_for_different_arguments_is_rejected(self):
        key = "b" * 32
        self.publish(idempotency_key=key)
        changed = self.arguments()
        changed["end"] = [6000, 0, 0]
        with self.assertRaisesRegex(HandoffError, "different native action"):
            self.publish(arguments=changed, idempotency_key=key)

    def test_distinct_approval_keys_allow_intentional_identical_operations(self):
        first = self.publish(idempotency_key="c" * 32)
        second = self.publish(idempotency_key="d" * 32)
        self.assertNotEqual(first["request_id"], second["request_id"])
        self.assertEqual(first["status"], "queued")
        self.assertEqual(second["status"], "queued")

    def test_idempotency_key_recovery_requeues_orphaned_pending_action(self):
        key = "e" * 32
        first = self.publish(idempotency_key=key)
        pending = Path(first["path"])
        pending.unlink()
        second = self.publish(idempotency_key=key)
        self.assertEqual(first["request_id"], second["request_id"])
        self.assertTrue(Path(second["path"]).is_file())

    def test_live_schema_rejects_invalid_arguments_before_queueing(self):
        with self.assertRaisesRegex(HandoffError, "schema validation"):
            self.publish(arguments={"start": [0, 0], "end": [5000, 0]})
        with self.assertRaisesRegex(HandoffError, "schema"):
            self.publish(schema_hash="0" * 64)

    def test_publish_rejects_stale_document_and_foreign_tool(self):
        with self.assertRaisesRegex(HandoffError, "document changed"):
            publish_approved_native_action(
                self.host, self.version, "another_document",
                self.tool["tool_id"], self.tool["schema_sha256"], self.arguments(),
            )
        with self.assertRaisesRegex(HandoffError, "does not advertise"):
            self.publish(tool_id="autocad.create_line")

    def _assert_rejected_receipt(self, request_id):
        result_path = (
            Path(self.temp.name) / "NextAI" / "handoff" / "native-actions"
            / "results" / f"{request_id}.json"
        )
        self.assertTrue(result_path.is_file())
        receipt = json.loads(result_path.read_text(encoding="utf-8"))
        self.assertEqual(receipt["result"]["status"], "rejected")
        self.assertFalse(receipt["result"]["verified"])
        self.assertEqual(receipt["result"]["native_object_ids"], [])
        self.assertTrue(receipt["result"]["operation_id"])

    def test_claim_rejects_action_when_active_document_changes(self):
        queued = self.publish()
        self.publish_status(document_id="OtherDrawing")
        with self.assertRaisesRegex(HandoffError, "stale, unapproved"):
            claim_next_native_action(
                self.host, self.version, "OtherDrawing", self.session_id
            )
        processing = (
            Path(self.temp.name) / "NextAI" / "handoff" / "native-actions"
            / "processing" / self.host / f"{queued['request_id']}.json"
        )
        self.assertFalse(processing.exists())
        self._assert_rejected_receipt(queued["request_id"])

    def test_claim_rejects_action_when_host_session_changes(self):
        queued = self.publish()
        self.publish_status(session_id="restarted-freecad-session")
        with self.assertRaisesRegex(HandoffError, "stale, unapproved"):
            claim_next_native_action(
                self.host, self.version, self.document_id, "restarted-freecad-session"
            )
        self.assertFalse(Path(queued["path"]).exists())
        self._assert_rejected_receipt(queued["request_id"])

    def test_success_receipt_requires_verified_native_object_ids(self):
        queued = self.publish()
        envelope, processing = claim_next_native_action(
            self.host, self.version, self.document_id, self.session_id
        )
        with self.assertRaisesRegex(HandoffError, "object identifiers"):
            complete_native_action(envelope, processing, {
                "request_id": queued["request_id"],
                "operation_id": envelope["operation_id"],
                "host_id": self.host,
                "status": "succeeded",
                "verified": True,
                "native_operation": "Draft.make_line",
                "native_object_ids": [],
            })
        self.assertTrue(processing.exists())

    def test_failed_receipt_does_not_claim_native_success(self):
        queued = self.publish()
        envelope, processing = claim_next_native_action(
            self.host, self.version, self.document_id, self.session_id
        )
        receipt = complete_native_action(envelope, processing, {
            "request_id": queued["request_id"],
            "operation_id": envelope["operation_id"],
            "host_id": self.host,
            "status": "failed",
            "verified": False,
            "native_operation": "not_completed",
            "native_object_ids": [],
            "error": "Native operation rejected by the active host.",
        })
        self.assertEqual(receipt["result"]["status"], "failed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
