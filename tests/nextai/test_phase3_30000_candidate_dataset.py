from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
PHASE3 = ROOT / "training" / "nextai" / "operator_phase3"
if str(PHASE3) not in sys.path:
    sys.path.insert(0, str(PHASE3))

from validate_action_plan_dataset import reference_bundle_sha256, requirements_sha256, tool_catalogue_sha256
from validate_phase3_30000_candidate_dataset import (
    FAMILY_HOSTS,
    MANIFEST_SCHEMA_PATH,
    RECORD_SCHEMA_PATH,
    _validate_architectural_edits,
    _validate_architectural_topology,
    _validate_action_targets,
    _validate_edit_recovery,
    _validate_opening_inventory,
    _validate_structural_case,
    _validate_system_graph,
    validate_candidate_dataset,
    validate_candidate_record,
)


def sha_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def make_candidate_record(root: Path, host: str, *, group_id: str = "shared-tool-grounding-001") -> dict:
    shared_image = root / "shared-task-reference.png"
    if not shared_image.exists():
        Image.new("RGB", (48, 32), (40, 70, 110)).save(shared_image, format="PNG")
    shared_hash = sha_bytes(shared_image.read_bytes())

    ui_image = root / f"{host}-toolbar.png"
    Image.new("RGB", (64, 48), (20 + sum(ord(char) for char in host) % 200, 90, 130)).save(ui_image, format="PNG")
    ui_hash = sha_bytes(ui_image.read_bytes())

    rights_evidence = root / f"{host}-rights.txt"
    rights_evidence.write_text("Approved internal capture and source-use record.", encoding="utf-8")
    rights_hash = sha_bytes(rights_evidence.read_bytes())

    review_evidence = root / f"{host}-review.txt"
    review_evidence.write_text("Independent review checked source, labels and host catalogue.", encoding="utf-8")
    review_hash = sha_bytes(review_evidence.read_bytes())

    requirements = {
        "confirmed": True,
        "source": "reviewed-task-brief",
        "text": "Identify the active host and map the visible toolbar operation to its exact live tool schema.",
    }
    images = [{
        "path": shared_image.name,
        "sha256": shared_hash,
        "drawing_id": "SHARED-TASK-001",
        "sheet_id": "TASK-001",
        "sheet_type": "shared_task_reference",
        "discipline": "general",
        "level": "task",
        "source_type": "approved_reference_drawing",
    }]

    tool_schema = {
        "type": "object",
        "properties": {"context": {"type": "string"}},
        "required": ["context"],
        "additionalProperties": False,
    }
    tool = {
        "tool_id": f"{host}.inspect_workspace",
        "schema_version": "test-live-catalogue-v1",
        "input_schema": tool_schema,
        "schema_sha256": sha_bytes(json.dumps(
            tool_schema, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")),
        "purpose": "Read the active workspace and visible host tools.",
        "units": "not_applicable",
        "preconditions": ["the intended native application is open"],
        "side_effects": [],
        "limitations": ["read-only observation"],
        "verification_method": "return the active host and exact tool catalogue",
    }
    tools = [tool]
    catalogue = {
        "host": host,
        "application": {"autocad": "AutoCAD", "revit": "Revit", "freecad": "FreeCAD", "bimcraft": "BIMCraft"}[host],
        "application_version": "2027",
        "catalogue_version": "test-live-catalogue-v1",
        "catalogue_source": "live_host_runtime_capture",
        "catalogue_reference": f"live-capture://{host}/2027/session-001",
        "captured_at": "2026-12-31T01:00:00Z",
        "catalogue_complete": True,
        "coverage_scope": ["tool_capability_grounding"],
        "tools": tools,
        "catalogue_sha256": tool_catalogue_sha256(tools),
    }
    return {
        "schema_version": "nextai.phase3.30000-candidate-record.v1",
        "record_id": f"{group_id}-{host}",
        "split": "train",
        "evidence_class": "planning_supervision",
        "native_execution_claim": False,
        "task_family": "tool_capability_grounding",
        "discipline": "workspace",
        "level": "active_document",
        "host": host,
        "reference_group": {
            "id": group_id,
            "family": "tool_capability_grounding",
            "requirements_sha256": requirements_sha256(requirements),
            "source_bundle_sha256": reference_bundle_sha256(images),
        },
        "confirmed_requirements": requirements,
        "reference_images": images,
        "host_ui_observation": {
            "path": ui_image.name,
            "sha256": ui_hash,
            "captured_at": "2026-12-31T01:00:00Z",
            "host": host,
            "application_version": "2027",
            "snapshot_kind": "toolbar_or_workbench",
            "source_type": "native_application_state_snapshot",
        },
        "interpretation": {
            "observations": [{"kind": "toolbar_control", "location": "top ribbon/workbench region", "confidence": 0.99}],
            "dimensions": [],
            "unknowns": [],
            "assumptions": [],
            "units": "not_applicable",
            "confidence": 0.99,
        },
        "principles_applied": ["observe-before-action", "bind-visible-control-to-live-schema"],
        "host_capability_catalogue": catalogue,
        "planning_disposition": {
            "status": "actions_proposed",
            "mutation_permitted": False,
            "clarification_questions": [],
        },
        "proposed_actions": [{
            "action_id": "OBS-001",
            "tool_id": tool["tool_id"],
            "arguments": {"context": "toolbar"},
            "depends_on": [],
            "expected_postconditions": ["the current host tool catalogue is returned without document mutation"],
            "verification_method": "compare the returned tool IDs and input schemas with the live registry",
        }],
        "verification_plan": ["confirm active host", "compare exact tool schema hash"],
        "review": {
            "status": "approved",
            "reviewer": "Independent candidate-data reviewer",
            "reviewed_at": "2026-12-31T02:00:00Z",
            "review_artifact_sha256": review_hash,
            "review_artifact_path": review_evidence.name,
        },
        "source_rights": {
            "source_reference": "controlled source register SHARED-TASK-001",
            "license_name": "owned internal test fixture",
            "terms_reference": "internal training-use authorization",
            "source_sha256": shared_hash,
            "training_use_authorized": True,
            "authorization_evidence_sha256": rights_hash,
            "authorization_evidence_path": rights_evidence.name,
            "covered_asset_sha256s": sorted([shared_hash, ui_hash]),
            "reviewed_by": "Source-use reviewer",
            "reviewed_at": "2026-12-31T02:00:00Z",
            "conditions": ["internal training use only"],
        },
        "family_payload": {},
    }


class Phase3ThirtyThousandCandidateDatasetTests(unittest.TestCase):
    def test_candidate_record_schema_and_live_host_ui_capture_validate(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            record = make_candidate_record(root, "autocad")
            receipt = validate_candidate_record(record, root)
            self.assertEqual(receipt["task_family"], "tool_capability_grounding")
            self.assertEqual(receipt["expected_hosts"], sorted(FAMILY_HOSTS["tool_capability_grounding"]))
            self.assertEqual(len(receipt["image_sha256s"]), 1)

    def test_host_ui_screenshots_are_distinct_while_shared_group_drawings_remain_identical(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            records = [
                make_candidate_record(root, host)
                for host in ("autocad", "revit", "freecad", "bimcraft")
            ]
            for record in records:
                validate_candidate_record(record, root)
            self.assertEqual(len({r["reference_group"]["source_bundle_sha256"] for r in records}), 1)
            self.assertEqual(len({r["host_ui_observation"]["sha256"] for r in records}), 4)
            for record in records:
                self.assertEqual(
                    record["source_rights"]["covered_asset_sha256s"],
                    sorted([record["reference_images"][0]["sha256"], record["host_ui_observation"]["sha256"]]),
                )

    def test_complete_host_pair_can_use_different_host_ui_images_for_one_shared_reference_group(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            records = [make_candidate_record(root, host) for host in ("autocad", "revit", "freecad", "bimcraft")]
            for split in ("train", "validation", "test"):
                (root / f"{split}.jsonl").write_text(
                    "".join(json.dumps(record) + "\n" for record in records) if split == "train" else "",
                    encoding="utf-8",
                )
            receipt = validate_candidate_dataset(root, require_full_coverage=False)
            self.assertEqual(receipt["status"], "PARTIAL_TEST_PASS")
            self.assertEqual(receipt["summary"]["record_counts"]["train"], 4)
            self.assertEqual(receipt["summary"]["group_counts"]["train"], 1)

    def test_candidate_manifest_schema_is_valid_and_fail_closed(self):
        from jsonschema import Draft202012Validator
        schema = json.loads(MANIFEST_SCHEMA_PATH.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        errors = list(Draft202012Validator(schema).iter_errors({
            "schema_version": "nextai.phase3.30000-candidate-dataset-manifest.v1",
            "status": "BLOCKED",
        }))
        self.assertTrue(errors)

    def test_paired_candidate_group_requires_all_four_hosts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            records = [make_candidate_record(root, host) for host in ("autocad", "revit", "freecad")]
            for split in ("train", "validation", "test"):
                (root / f"{split}.jsonl").write_text(
                    "".join(json.dumps(record) + "\n" for record in records) if split == "train" else "",
                    encoding="utf-8",
                )
            with self.assertRaisesRegex(ValueError, "missing or adds host records"):
                validate_candidate_dataset(root, require_full_coverage=False)

    def test_group_must_not_cross_train_validation_and_test(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            train = [make_candidate_record(root, host) for host in ("autocad", "revit", "freecad", "bimcraft")]
            validation = [make_candidate_record(root, host, group_id="leaked-group") for host in ("autocad", "revit", "freecad", "bimcraft")]
            validation[0]["reference_group"]["id"] = train[0]["reference_group"]["id"]
            for record in validation:
                record["reference_group"]["id"] = train[0]["reference_group"]["id"]
            for split, records in (("train", train), ("validation", validation), ("test", [])):
                for record in records:
                    record["split"] = split
                (root / f"{split}.jsonl").write_text(
                    "".join(json.dumps(record) + "\n" for record in records), encoding="utf-8"
                )
            with self.assertRaisesRegex(ValueError, "leakage across train/validation/test"):
                validate_candidate_dataset(root, require_full_coverage=False)

    def test_every_architectural_opening_must_be_classified_and_hosted(self):
        record = {
            "record_id": "ARCH-OPEN-001",
            "family_payload": {
                "openings": [{
                    "element_id": "W-01",
                    "opening_type": "window",
                    "wall_host_id": "WALL-01",
                    "source_sheet_id": "A-101",
                    "source_location": "north elevation grid 2",
                    "recognition_evidence": {"symbol": "window tag W1", "native_category": "Windows"},
                }]
            },
        }
        _validate_opening_inventory(record)
        record["family_payload"]["openings"][0]["opening_type"] = "ambiguous"
        with self.assertRaisesRegex(ValueError, "classified as door or window"):
            _validate_opening_inventory(record)

    def test_existing_window_resize_and_door_move_must_preserve_unaffected_elements(self):
        record = {
            "record_id": "ARCH-EDIT-001",
            "family_payload": {
                "rooms": [
                    {"room_id": "ROOM-01", "level_id": "GF", "source_sheet_id": "A-101", "source_location": "inside grid A/1", "room_use": "living"},
                    {"room_id": "ROOM-02", "level_id": "GF", "source_sheet_id": "A-101", "source_location": "inside grid B/1", "room_use": "kitchen"},
                ],
                "walls": [{
                    "wall_id": "WALL-01", "level_id": "GF", "source_sheet_id": "A-101", "source_location": "grid A-B/1",
                    "wall_kind": "internal", "room_a_id": "ROOM-01", "room_b_id": "ROOM-02",
                }],
                "openings": [{
                    "element_id": "WIN-01", "opening_type": "window", "wall_host_id": "WALL-01",
                }, {
                    "element_id": "DOOR-01", "opening_type": "door", "wall_host_id": "WALL-01",
                }],
                "edit_intents": [{
                    "target_element_id": "WIN-01",
                    "operation": "resize_existing_window",
                    "target_category": "window",
                    "before_state_sha256": "a" * 64,
                    "source_location": "A-101 north wall",
                    "preserve_element_ids": ["WALL-01", "DOOR-01", "ROOM-01"],
                }, {
                    "target_element_id": "DOOR-01",
                    "operation": "move_existing_door",
                    "target_category": "door",
                    "before_state_sha256": "b" * 64,
                    "source_location": "A-101 east wall",
                    "preserve_element_ids": ["WALL-01", "WIN-01", "ROOM-01"],
                }],
            },
        }
        _validate_architectural_edits(record)
        record["family_payload"]["edit_intents"][0]["preserve_element_ids"] = []
        with self.assertRaisesRegex(ValueError, "unaffected elements"):
            _validate_architectural_edits(record)

    def test_plumbing_and_electrical_connections_must_reference_real_components(self):
        record = {
            "record_id": "MEP-GRAPH-001",
            "family_payload": {
                "system_inventory": [
                    {"component_id": "DB-01", "component_type": "distribution_board", "level_id": "GF", "source_sheet_id": "E-101", "source_location": "electrical cupboard", "system_id": "PWR-01"},
                    {"component_id": "LT-01", "component_type": "lighting_fixture", "level_id": "GF", "source_sheet_id": "E-101", "source_location": "living room", "system_id": "PWR-01"},
                ],
                "system_connections": [{
                    "connection_id": "CIR-01", "from_component_id": "DB-01", "to_component_id": "LT-01",
                    "relationship": "feeds", "system_id": "PWR-01",
                }],
                "covered_system_types": ["distribution_board", "lighting_fixture"],
            },
        }
        covered = _validate_system_graph(record, {"distribution_board", "lighting_fixture"}, "electrical")
        self.assertEqual(covered, {"distribution_board", "lighting_fixture"})
        record["family_payload"]["system_connections"][0]["to_component_id"] = "MISSING-01"
        with self.assertRaisesRegex(ValueError, "endpoints must reference inventoried"):
            _validate_system_graph(record, {"distribution_board", "lighting_fixture"}, "electrical")

    def test_edit_recovery_must_have_observed_state_and_rollback(self):
        record = {
            "record_id": "UNDO-001",
            "family_payload": {
                "edit_recovery": {
                    "target_element_id": "WALL-01",
                    "observed_host_state_sha256": "c" * 64,
                    "operation": "move",
                    "precondition_checks": ["confirm the active document and selected element"],
                    "rollback_steps": ["restore the saved geometry snapshot using host undo"],
                    "postcondition_checks": ["read back the same element ID and original geometry after undo"],
                    "execution_claimed": False,
                }
            },
        }
        _validate_edit_recovery(record)
        record["family_payload"]["edit_recovery"]["rollback_steps"] = []
        with self.assertRaisesRegex(ValueError, "rollback_steps"):
            _validate_edit_recovery(record)



    def test_plumbing_pipe_diameter_and_drainage_slope_must_be_sourced_or_clarified(self):
        record = {
            "record_id": "PLUMB-PIPE-001",
            "reference_images": [{"sha256": "a" * 64}],
            "planning_disposition": {
                "status": "actions_proposed",
                "mutation_permitted": False,
                "clarification_questions": [],
            },
            "proposed_actions": [{"action_id": "A1"}],
            "family_payload": {
                "system_inventory": [{
                    "component_id": "PIPE-01",
                    "component_type": "sanitary_drainage",
                    "element_kind": "pipe_segment",
                    "level_id": "GF",
                    "source_sheet_id": "P-101",
                    "source_location": "bathroom branch to stack",
                    "system_id": "SAN-01",
                    "design_parameters": [{
                        "name": "diameter", "status": "source_confirmed",
                        "value": 110, "units": "mm",
                        "source_sheet_id": "P-101", "source_location": "pipe schedule row 4",
                        "source_reference": "Approved plumbing pipe schedule",
                        "source_sha256": "a" * 64,
                    }],
                }],
                "system_connections": [],
                "covered_system_types": ["sanitary_drainage"],
            },
        }
        with self.assertRaisesRegex(ValueError, "lacks explicit diameter/slope parameter state"):
            _validate_system_graph(record, {"sanitary_drainage"}, "plumbing")

        question = "Confirm the designed drainage gradient for PIPE-01 from the approved plumbing specification."
        record["planning_disposition"] = {
            "status": "requires_clarification",
            "mutation_permitted": False,
            "clarification_questions": [question],
        }
        record["proposed_actions"] = []
        record["family_payload"]["system_inventory"][0]["design_parameters"].append({
            "name": "slope", "status": "requires_clarification",
            "value": None, "clarification_question": question,
        })
        covered = _validate_system_graph(record, {"sanitary_drainage"}, "plumbing")
        self.assertEqual(covered, {"sanitary_drainage"})


    def test_source_rights_and_review_hashes_bind_the_exact_per_host_assets(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            record = make_candidate_record(root, "autocad")
            validate_candidate_record(record, root)

            broken = json.loads(json.dumps(record))
            broken["source_rights"]["covered_asset_sha256s"] = [record["reference_images"][0]["sha256"]]
            with self.assertRaisesRegex(ValueError, "does not cover the exact reference/UI image assets"):
                validate_candidate_record(broken, root)

            broken = json.loads(json.dumps(record))
            broken["source_rights"]["authorization_evidence_path"] = "../outside.txt"
            with self.assertRaisesRegex(ValueError, "path escapes"):
                validate_candidate_record(broken, root)

            broken = json.loads(json.dumps(record))
            (root / broken["review"]["review_artifact_path"]).write_text("tampered", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "human review artifact SHA-256 mismatch"):
                validate_candidate_record(broken, root)

    def test_bungalow_structural_case_has_no_invented_suspended_floor_and_source_roof(self):
        record = {
            "record_id": "STR-BUNGALOW-001",
            "task_family": "structural_calculation_request_building",
            "family_payload": {"cantilever_member_ids": []},
            "external_calculation_request": {
                "project_context": {
                    "building_type": "bungalow",
                    "storeys_above_ground": 0,
                    "storey_count": 1,
                },
                "element_inventory": [{
                    "element_id": "GB-01", "element_type": "ground_bearing_slab", "support_element_ids": []
                }, {
                    "element_id": "R-01", "element_type": "roof_slab", "support_element_ids": ["GB-01"]
                }],
                "slab_schedule": {"suspended_floor_slab_ids": []},
                "roof_system": {
                    "system_type": "reinforced_concrete_roof_slab",
                    "identification_status": "confirmed_from_source",
                    "member_ids": ["R-01"],
                },
            },
        }
        coverage = _validate_structural_case(record, record["external_calculation_request"])
        self.assertIn("structural_archetype:bungalow", coverage)
        self.assertIn("roof_system:reinforced_concrete_roof_slab", coverage)

        record["external_calculation_request"]["slab_schedule"]["suspended_floor_slab_ids"] = ["SUSP-01"]
        with self.assertRaisesRegex(ValueError, "must not include an intermediate suspended floor slab"):
            _validate_structural_case(record, record["external_calculation_request"])

    def test_multi_storey_structural_case_and_cantilever_need_source_supported_supports(self):
        request = {
            "project_context": {
                "building_type": "multi_storey_residential",
                "storeys_above_ground": 2,
                "storey_count": 3,
            },
            "element_inventory": [{
                "element_id": "BM-CANT-01",
                "element_type": "beam",
                "support_element_ids": ["COL-01"],
            }, {
                "element_id": "COL-01",
                "element_type": "column",
                "support_element_ids": ["FD-01"],
            }, {
                "element_id": "FD-01",
                "element_type": "foundation",
                "support_element_ids": [],
            }, {
                "element_id": "RS-01",
                "element_type": "roof_slab",
                "support_element_ids": ["COL-01"],
            }],
            "slab_schedule": {"suspended_floor_slab_ids": ["SLAB-FF", "SLAB-SF"]},
            "roof_system": {
                "system_type": "steel_truss",
                "identification_status": "confirmed_from_source",
                "member_ids": ["RS-01"],
            },
        }
        record = {
            "record_id": "STR-CANT-001",
            "task_family": "structural_calculation_request_building",
            "family_payload": {"cantilever_member_ids": ["BM-CANT-01"]},
        }
        coverage = _validate_structural_case(record, request)
        self.assertIn("structural_archetype:multi_storey", coverage)
        self.assertIn("cantilever_present", coverage)
        self.assertIn("roof_system:steel_truss", coverage)

        request["element_inventory"][0]["support_element_ids"] = []
        with self.assertRaisesRegex(ValueError, "requires source-identified support/backspan"):
            _validate_structural_case(record, request)


    def test_architectural_topology_requires_existing_room_host_and_adjacent_room_ids(self):
        record = {
            "record_id": "ARCH-TOPOLOGY-001",
            "family_payload": {
                "rooms": [
                    {"room_id": "R1", "level_id": "GF", "source_sheet_id": "A-101", "source_location": "left room", "room_use": "living", "adjacent_room_ids": ["R2"]},
                    {"room_id": "R2", "level_id": "GF", "source_sheet_id": "A-101", "source_location": "right room", "room_use": "kitchen", "adjacent_room_ids": ["R1"]},
                ],
                "walls": [
                    {"wall_id": "W1", "level_id": "GF", "source_sheet_id": "A-101", "source_location": "shared partition", "wall_kind": "internal", "room_a_id": "R1", "room_b_id": "R2"},
                    {"wall_id": "W2", "level_id": "GF", "source_sheet_id": "A-101", "source_location": "north external wall", "wall_kind": "external", "room_a_id": "R1", "room_b_id": None},
                ],
                "openings": [
                    {"element_id": "D1", "opening_type": "door", "wall_host_id": "W1", "level_id": "GF", "adjacent_room_ids": ["R1", "R2"]},
                    {"element_id": "WN1", "opening_type": "window", "wall_host_id": "W2", "level_id": "GF", "adjacent_room_ids": ["R1"]},
                ],
            },
        }
        covered = _validate_architectural_topology(record)
        self.assertIn("door_window_topology", covered)

        record["family_payload"]["openings"][0]["wall_host_id"] = "MISSING-WALL"
        with self.assertRaisesRegex(ValueError, "wall host absent"):
            _validate_architectural_topology(record)

        record["family_payload"]["openings"][0]["wall_host_id"] = "W1"
        record["family_payload"]["openings"][0]["adjacent_room_ids"] = ["R1"]
        with self.assertRaisesRegex(ValueError, "room adjacency does not match"):
            _validate_architectural_topology(record)

    def test_room_adjacency_must_match_source_wall_topology(self):
        record = {
            "record_id": "ARCH-ADJ-001",
            "family_payload": {
                "rooms": [
                    {"room_id": "R1", "level_id": "GF", "source_sheet_id": "A-101", "source_location": "left", "room_use": "living", "adjacent_room_ids": []},
                    {"room_id": "R2", "level_id": "GF", "source_sheet_id": "A-101", "source_location": "right", "room_use": "kitchen", "adjacent_room_ids": []},
                ],
                "walls": [
                    {"wall_id": "W1", "level_id": "GF", "source_sheet_id": "A-101", "source_location": "partition", "wall_kind": "internal", "room_a_id": "R1", "room_b_id": "R2"}
                ],
                "openings": [
                    {"element_id": "D1", "opening_type": "door", "wall_host_id": "W1", "level_id": "GF", "adjacent_room_ids": ["R1", "R2"]}
                ],
            },
        }
        with self.assertRaisesRegex(ValueError, "room adjacency does not match"):
            _validate_architectural_topology(record)


    def test_multi_component_service_system_must_be_connected_and_not_cross_system(self):
        record = {
            "record_id": "MEP-DISCONNECTED-001",
            "family_payload": {
                "system_inventory": [
                    {"component_id": "DB-01", "component_type": "distribution_board", "level_id": "GF", "source_sheet_id": "E-101", "source_location": "electrical room", "system_id": "PWR-01", "design_parameters": []},
                    {"component_id": "LT-01", "component_type": "lighting_fixture", "level_id": "GF", "source_sheet_id": "E-101", "source_location": "living room", "system_id": "PWR-01", "design_parameters": []},
                ],
                "system_connections": [],
                "covered_system_types": ["distribution_board", "lighting_fixture"],
            },
            "planning_disposition": {"status": "actions_proposed", "mutation_permitted": False, "clarification_questions": []},
            "proposed_actions": [{"action_id": "A1"}],
        }
        with self.assertRaisesRegex(ValueError, "is disconnected"):
            _validate_system_graph(record, {"distribution_board", "lighting_fixture"}, "electrical")

        record["family_payload"]["system_connections"] = [{
            "connection_id": "E1", "from_component_id": "DB-01", "to_component_id": "LT-01",
            "relationship": "feeds", "system_id": "DIFFERENT-SYSTEM",
        }]
        with self.assertRaisesRegex(ValueError, "same declared system_id"):
            _validate_system_graph(record, {"distribution_board", "lighting_fixture"}, "electrical")


    def test_candidate_schema_never_allows_proposed_actions_to_authorize_mutation(self):
        from jsonschema import Draft202012Validator
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            record = make_candidate_record(root, "autocad")
            schema = json.loads(RECORD_SCHEMA_PATH.read_text(encoding="utf-8"))
            Draft202012Validator.check_schema(schema)
            self.assertFalse(list(Draft202012Validator(schema).iter_errors(record)))
            record["planning_disposition"]["mutation_permitted"] = True
            errors = list(Draft202012Validator(schema).iter_errors(record))
            self.assertTrue(errors)

    def test_action_plan_validator_keeps_mutation_false_even_when_actions_are_proposed(self):
        record = {
            "record_id": "PLAN-ONLY-001",
            "planning_disposition": {
                "status": "actions_proposed",
                "mutation_permitted": True,
                "clarification_questions": [],
            },
            "proposed_actions": [{
                "action_id": "A1", "tool_id": "host.create",
                "arguments": {"length": 1000}, "depends_on": [],
                "expected_postconditions": ["source-confirmed object is proposed"],
                "verification_method": "inspect the host object after explicit approval",
            }],
        }
        tool_index = {
            "host.create": {
                "input_schema": {
                    "type": "object",
                    "properties": {"length": {"type": "number"}},
                    "required": ["length"],
                    "additionalProperties": False,
                }
            }
        }
        with self.assertRaisesRegex(ValueError, "must never authorize native mutation"):
            _validate_action_targets(record, tool_index)
        record["planning_disposition"]["mutation_permitted"] = False
        self.assertIsNone(_validate_action_targets(record, tool_index))

if __name__ == "__main__":
    unittest.main()
