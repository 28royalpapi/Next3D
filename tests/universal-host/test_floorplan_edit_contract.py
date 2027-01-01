from __future__ import annotations

import base64
import copy
import hashlib
import unittest
import zlib

from floorplan_edit_contract import (
    FloorPlanEditError,
    authorize_floorplan_edit,
    canonical_sha256,
    preview_floorplan_edit,
    validate_floorplan_edit_receipt,
)


def _plan():
    return {
        "schema_version": "1.0.0",
        "units": "mm",
        "building_name": "Edit Contract Test",
        "building_type": "residential",
        "storey_name": "Ground Floor",
        "envelope": {"width_mm": 12000, "depth_mm": 8000},
        "wall_height_mm": 3000,
        "wall_thickness_mm": 200,
        "rooms": [
            {"id":"living","name":"Living Room","space_type":"living_room","is_entry":False,
             "rect":{"x_mm":1000,"y_mm":1000,"width_mm":5000,"depth_mm":5000}},
            {"id":"kitchen","name":"Kitchen","space_type":"kitchen",
             "rect":{"x_mm":6000,"y_mm":1000,"width_mm":5000,"depth_mm":5000}},
        ],
        "openings": [],
    }


class FloorPlanEditContractTests(unittest.TestCase):
    def setUp(self):
        self.plan = _plan()
        self.document_id = "doc-01"
        self.revision = "a" * 64

    def _preview(self, operations):
        return preview_floorplan_edit(
            self.plan,
            {"document_id":self.document_id,"base_revision_sha256":self.revision,"operations":operations},
            host_id="autocad",
            current_document_id=self.document_id,
            current_revision_sha256=self.revision,
        )

    def test_preview_moves_room_without_mutating_original_plan(self):
        original=copy.deepcopy(self.plan)
        preview=self._preview([{"type":"move_room","room_id":"living","x_mm":1000,"y_mm":1100}])
        self.assertEqual(self.plan,original)
        self.assertEqual(preview["updated_floor_plan"]["rooms"][0]["rect"]["y_mm"],1100)
        self.assertFalse(preview["native_apply_permitted"])

    def test_multi_operation_preview_is_atomic_when_a_later_operation_fails(self):
        original = copy.deepcopy(self.plan)
        with self.assertRaisesRegex(FloorPlanEditError, "resized below 1500 mm"):
            self._preview([
                {"type": "move_shared_partition", "room_a_id": "living", "room_b_id": "kitchen",
                 "axis": "vertical", "delta_mm": 250},
                {"type": "resize_room", "room_id": "living", "width_mm": 1000, "depth_mm": 8000},
            ])
        self.assertEqual(self.plan, original)

    def test_shared_partition_edit_changes_both_room_faces_without_overlap(self):
        preview=self._preview([{
            "type":"move_shared_partition","room_a_id":"living","room_b_id":"kitchen",
            "axis":"vertical","delta_mm":250
        }])
        left,right=preview["updated_floor_plan"]["rooms"]
        self.assertEqual(left["rect"]["width_mm"],5250)
        self.assertEqual(right["rect"]["x_mm"],6250)
        self.assertEqual(right["rect"]["width_mm"],4750)
        self.assertEqual(len(preview["wall_segments"]), 5)
        partitions = [
            segment for segment in preview["wall_segments"]
            if segment["kind"] == "partition"
        ]
        self.assertEqual(len(partitions), 1)
        self.assertEqual(partitions[0]["start_mm"], [6250.0, 1000.0])
        self.assertEqual(partitions[0]["end_mm"], [6250.0, 6000.0])
        self.assertEqual(
            hashlib.sha256(preview["before_plan_canonical_json"].encode("utf-8")).hexdigest(),
            preview["before_plan_sha256"],
        )
        self.assertEqual(
            hashlib.sha256(preview["after_plan_canonical_json"].encode("utf-8")).hexdigest(),
            preview["after_plan_sha256"],
        )

    def test_invalid_resize_or_opening_collision_is_rejected(self):
        with self.assertRaisesRegex(FloorPlanEditError,"resized below 1500 mm"):
            self._preview([{"type":"resize_room","room_id":"living","width_mm":1000,"depth_mm":8000}])
        self.plan["openings"]=[{
            "id":"D1","kind":"door","room_id":"living","wall":"east",
            "offset_mm":100,"width_mm":900,"height_mm":2100,"sill_height_mm":0,
            "destination_room_id":"kitchen"
        }]
        with self.assertRaises(FloorPlanEditError):
            self._preview([{"type":"move_opening","opening_id":"D1","offset_mm":6000}])

    def test_edit_cannot_target_stale_document_or_revision(self):
        with self.assertRaisesRegex(FloorPlanEditError,"active native document"):
            preview_floorplan_edit(
                self.plan,{"document_id":"different","base_revision_sha256":self.revision,
                           "operations":[{"type":"move_room","room_id":"living","x_mm":1000,"y_mm":1000}]},
                host_id="autocad",current_document_id=self.document_id,current_revision_sha256=self.revision
            )
        with self.assertRaisesRegex(FloorPlanEditError,"stale"):
            preview_floorplan_edit(
                self.plan,{"document_id":self.document_id,"base_revision_sha256":"b"*64,
                           "operations":[{"type":"move_room","room_id":"living","x_mm":0,"y_mm":0}]},
                host_id="autocad",current_document_id=self.document_id,current_revision_sha256=self.revision
            )

    def test_native_apply_requires_explicit_approval_and_unchanged_revision(self):
        preview=self._preview([{"type":"move_room","room_id":"living","x_mm":1000,"y_mm":1200}])
        with self.assertRaisesRegex(FloorPlanEditError,"explicit user approval"):
            authorize_floorplan_edit(preview,explicit_user_approval=False,
                active_document_id=self.document_id,current_revision_sha256=self.revision)
        with self.assertRaisesRegex(FloorPlanEditError,"changed after the preview"):
            authorize_floorplan_edit(preview,explicit_user_approval=True,
                active_document_id=self.document_id,current_revision_sha256="c"*64)
        permit=authorize_floorplan_edit(preview,explicit_user_approval=True,
            active_document_id=self.document_id,current_revision_sha256=self.revision)
        self.assertTrue(permit["native_apply_permitted"])
        self.assertTrue(permit["transaction_required"])
        compressed = base64.b64decode(permit["after_plan_deflate_base64"], validate=True)
        restored = zlib.decompress(compressed, wbits=-zlib.MAX_WBITS).decode("utf-8")
        self.assertEqual(restored, preview["after_plan_canonical_json"])
        self.assertNotIn("before_plan_canonical_json", permit)
        self.assertNotIn("after_plan_canonical_json", permit)
        self.assertLessEqual(len(permit["after_plan_deflate_base64"]), 58_000)
        payload = {key: value for key, value in permit.items() if key not in {
            "permit_sha256", "native_apply_permitted", "single_use", "transaction_required"
        }}
        self.assertEqual(permit["permit_sha256"], canonical_sha256(payload))

    def test_committed_native_receipt_must_match_approved_base_and_new_revision(self):
        preview=self._preview([{"type":"move_room","room_id":"living","x_mm":0,"y_mm":200}])
        permit=authorize_floorplan_edit(preview,explicit_user_approval=True,
            active_document_id=self.document_id,current_revision_sha256=self.revision)
        receipt={
            "transaction_status":"committed","transaction_id":"TX-77","document_id":self.document_id,
            "before_revision_sha256":self.revision,
            "before_plan_sha256":permit["before_plan_sha256"],
            "resulting_plan_sha256":permit["after_plan_sha256"],
            "after_revision_sha256":"d"*64,
            "rollback_performed":False,"native_object_ids":["Wall:11","Room:12"]
        }
        verified=validate_floorplan_edit_receipt(permit,receipt)
        self.assertEqual(verified["status"],"native_edit_committed")
        receipt["after_revision_sha256"]=self.revision
        with self.assertRaisesRegex(FloorPlanEditError,"new 64-character"):
            validate_floorplan_edit_receipt(permit,receipt)
        receipt["after_revision_sha256"]="d"*64
        receipt["resulting_plan_sha256"]="e"*64
        with self.assertRaisesRegex(FloorPlanEditError,"exact approved after-plan hash"):
            validate_floorplan_edit_receipt(permit,receipt)
        receipt["resulting_plan_sha256"]=permit["after_plan_sha256"]
        receipt["before_plan_sha256"]="f"*64
        with self.assertRaisesRegex(FloorPlanEditError,"exact previewed before-plan hash"):
            validate_floorplan_edit_receipt(permit,receipt)

