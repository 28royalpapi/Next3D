from __future__ import annotations

import hashlib
import importlib.util
import json
import struct
import tempfile
import zlib
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[2] / "training/nextai/operator_phase2/phase2_dataset.py"
SPEC = importlib.util.spec_from_file_location("phase2_dataset", MODULE_PATH)
phase2 = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(phase2)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_test_png(path: Path, seed: int) -> str:
    """Create a deterministic, drawing-like 512px raster for CPU unit tests."""
    width = height = 512
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            wall = (
                x in (32, 480) or y in (32, 480)
                or (x == 256 and 32 < y < 480)
                or (y == 256 and 32 < x < 480)
                or (x == 160 + (seed % 5) * 8 and 80 < y < 420)
                or (y == 160 + (seed % 7) * 6 and 80 < x < 420)
                or (
                    400 <= y < 410 and 40 <= x < 168
                    and ((seed >> ((x - 40) // 8)) & 1) == 1
                )
            )
            text_stroke = (
                50 <= y <= 62 and (x + seed * 3) % 19 < 12
            ) or (
                450 <= y <= 462 and (x + seed * 5) % 23 < 14
            )
            value = 0 if wall or text_stroke else 255
            row.extend((value, value, value))
        rows.append(bytes(row))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    payload = bytes([137]) + b"PNG" + bytes([13, 10, 26, 10]) + chunk(b"IHDR", ihdr)
    payload += chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return digest(path)


def make_record(root: Path, *, source_type="native_application_session", bucket="autocad",
                host_scope=None, family="two_bedroom_variable_plot", split="test",
                domain="architecture"):
    host_scope = host_scope or ([bucket] if bucket in phase2.HOSTS else ["autocad", "revit"])
    for folder in ("projects", "receipts"):
        (root / folder).mkdir(exist_ok=True)
    project = root / "projects" / "sample.native"
    receipt = root / "receipts" / "sample.json"
    project.write_bytes(b"native-project-test-fixture")
    receipt.write_text(json.dumps({"host_process_seen": True}), encoding="utf-8")
    before_hash = "1" * 64
    after_hash = "2" * 64
    visual_inputs = []

    def add_visual(sheet_id, kind, discipline, level_id=None):
        visual_path = root / "visuals" / f"{sheet_id}.png"
        stable_seed = int.from_bytes(hashlib.sha256(sheet_id.encode("utf-8")).digest()[:2], "big")
        image_hash = write_test_png(visual_path, seed=stable_seed)
        visual_inputs.append({
            "sheet_id": sheet_id,
            "kind": kind,
            "discipline": discipline,
            "level_id": level_id,
            "title": sheet_id.replace("-", " ").title(),
            "scale": "1:100",
            "artifact": {
                "path": str(visual_path.relative_to(root)),
                "sha256": image_hash,
            },
            "source": {
                "source_type": "user_owned",
                "terms_reviewed": True,
                "permission_status": "granted",
                "license": "test-fixture-only",
                "user_consent": True,
            },
        })

    if family == "distinct_ground_first_floor":
        add_visual("ground-plan", "architectural_floor_plan", "architecture", "ground")
        add_visual("first-plan", "architectural_floor_plan", "architecture", "first")
    else:
        add_visual("ground-plan", "architectural_floor_plan", "architecture", "ground")
    if bucket == "cross_host_mep":
        service = "electrical"
        add_visual("electrical-plan", "electrical_plan", service, "ground")

    host_runtime = {
        host: {
            "application_version": "test-version",
            "tool_schema_version": "schema-v1",
            "session_id": "session-" + host,
            "process_id": 12345,
        }
        for host in host_scope
    }
    available_tools = []
    actions = []
    for sequence, host in enumerate(host_scope):
        tool_id = "native_create"
        available_tools.append({
            "host": host,
            "tool_id": tool_id,
            "schema_version": "schema-v1",
            "schema": {"type": "object", "properties": {"length_mm": {"type": "number"}}},
        })
        actions.append({
            "sequence": sequence,
            "host": host,
            "tool_id": tool_id,
            "tool_schema_version": "schema-v1",
            "arguments": {"length_mm": 1000 + sequence},
            "status": "succeeded",
            "transaction_id": "tx-" + str(sequence),
            "native_result": {"created_object_ids": ["object-" + str(sequence)]},
            "before_state_sha256": before_hash if sequence == 0 else after_hash,
            "after_state_sha256": after_hash,
        })
    def make_floor_plan(width: int, depth: int, *, upper: bool = False):
        rooms = [
            {"id": "bedroom-1", "name": "Bedroom 1", "space_type": "bedroom",
             "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 3500, "depth_mm": 4000}},
            {"id": "bedroom-2", "name": "Bedroom 2", "space_type": "bedroom",
             "rect": {"x_mm": 3500, "y_mm": 0, "width_mm": 3500, "depth_mm": 4000}},
            {"id": "living", "name": "Living Room" if not upper else "Family Lounge",
             "space_type": "living",
             "rect": {"x_mm": 0, "y_mm": 4000, "width_mm": 5000, "depth_mm": 4000}},
        ]
        if upper:
            rooms[0]["rect"]["x_mm"] = 500
            rooms[1]["rect"]["x_mm"] = 4000
            rooms[2]["rect"] = {"x_mm": 0, "y_mm": 4000, "width_mm": 4500, "depth_mm": 3500}
        return {
            "schema_version": "1.0.0",
            "units": "mm",
            "plot": {"width_mm": 20000, "depth_mm": 15000},
            "floor_plate": {"x_mm": 0 if not upper else 1000, "y_mm": 0 if not upper else 1000,
                            "width_mm": width, "depth_mm": depth},
            "envelope": {"width_mm": width, "depth_mm": depth},
            "wall_height_mm": 3000,
            "wall_thickness_mm": 200,
            "grid": None,
            "rooms": rooms,
            "openings": [],
            "roof": {"type": "flat", "pitch_degrees": 0, "thickness_mm": 150, "overhang_mm": 0,
                     "ridge_direction": "x"},
        }

    model_target = {
        "message": "I have prepared the confirmed two-bedroom proposal.",
        "brief_updates": {},
        "floor_plan": make_floor_plan(12000, 9000),
        "building_spec": None,
    }
    if family == "distinct_ground_first_floor":
        ground_plan = make_floor_plan(12000, 9000)
        upper_plan = make_floor_plan(10000, 8000, upper=True)
        model_target["floor_plan"] = None
        model_target["building_spec"] = {
            "schema_version": "1.0.0",
            "units": "mm",
            "plot": {"width_mm": 20000, "depth_mm": 15000},
            "levels": [
                {"level_id": "ground", "level_name": "Ground Floor",
                 "floor_plate": {"x_mm": 0, "y_mm": 0, "width_mm": 12000, "depth_mm": 9000},
                 "floor_to_floor_height_mm": 3200, "clear_ceiling_height_mm": 2800,
                 "slab_thickness_mm": 200, "ceiling_service_zone_mm": 100,
                 "floor_plan": ground_plan},
                {"level_id": "first", "level_name": "First Floor",
                 "floor_plate": {"x_mm": 1000, "y_mm": 1000, "width_mm": 10000, "depth_mm": 8000},
                 "floor_to_floor_height_mm": 3200, "clear_ceiling_height_mm": 2800,
                 "slab_thickness_mm": 200, "ceiling_service_zone_mm": 100,
                 "floor_plan": upper_plan},
            ],
            "staircases": [{
                "source_level_id": "ground", "upper_level_id": "first", "type": "dog_leg",
                "clear_width_mm": 1000, "tread_depth_mm": 280, "landing_depth_mm": 1000,
                "stairwell_rect": {"x_mm": 4000, "y_mm": 3000, "width_mm": 3000, "depth_mm": 4000},
            }],
        }


    return {
        "schema_version": "nextai.native-operator-trace.v1",
        "record_id": "record-" + family + "-" + bucket,
        "split": split,
        "allocation_bucket": bucket,
        "host_scope": host_scope,
        "project_lineage_id": "lineage-" + bucket + "-" + family,
        "task": {
            "prompt": "Create the approved native design.",
            "task_type": "create",
            "domain": domain,
            "scenario_family": family,
            "service_discipline": "electrical" if bucket == "cross_host_mep" else None,
            "confirmed_specification": {"plot_width_mm": 20000, "plot_depth_mm": 15000},
            "acceptance_requirements": ["native_recompute", "save_close_reopen"],
        },
        "runtime": {"hosts": host_runtime, "available_tools": available_tools},
        "visual_inputs": visual_inputs,
        "model_io": {
            "contract": "nextai_designer_control.v1",
            "input": {
                "host_context": {
                    "host_id": host_scope[0],
                    "application_version": host_runtime[host_scope[0]]["application_version"],
                    "project": {"document": "empty"},
                },
                "confirmed_brief": {"building_type": "residential", "bedrooms": 2, "plot_width_mm": 20000, "plot_depth_mm": 15000},
                "user_message": "Create a two-bedroom residential floor plan on the confirmed plot dimensions.",
            },
"target": model_target,
        },
        "native_states": {
            "before": {"sha256": before_hash, "state_summary": {"document": "empty"}},
            "after": {"sha256": after_hash, "state_summary": {"document": "populated"}},
        },
        "actions": actions,
        "round_trip": {
            "close_confirmed": True,
            "reopen_confirmed": True,
            "reopened_state_sha256": after_hash,
            "saved_file": {
                "path": "projects/sample.native",
                "sha256": digest(project),
            },
        },
        "validation": {
            "status": "PASS",
            "checks": [
                {"check_id": "native_recompute", "status": "PASS"},
                {"check_id": "save_close_reopen", "status": "PASS"},
                *(
                    [
                        {"check_id": "mep_routes_connected", "status": "PASS"},
                        {"check_id": "mep_vertical_riser_continuity", "status": "PASS"},
                        {"check_id": "mep_floor_sheet_coverage", "status": "PASS"},
                    ]
                    if family == "mep_coordination"
                    else [
                        {"check_id": "two_bedrooms_exact", "status": "PASS"},
                        {"check_id": "plot_dimensions_respected", "status": "PASS"},
                    ]
                ),
            ],
        },
        "provenance": {
            "capture_mode": "live_native_application",
            "application_process_observed": True,
            "source": {
                "source_type": source_type,
                "terms_reviewed": True,
                "permission_status": "granted",
                "license": "test-license",
            },
            "privacy": {"contains_personal_data": False, "redaction_status": "not_needed"},
            "capture_receipt": {
                "path": "receipts/sample.json",
                "sha256": digest(receipt),
            },
        },
    }


def attach_native_action_plan(record, *, domain, drawing_discipline, service_discipline=None):
    """Give a test trace the same image-grounded, live-tool action-plan contract."""
    host = record["host_scope"][0]
    visual = next(
        (item for item in record["visual_inputs"] if item["discipline"] == drawing_discipline),
        None,
    )
    if visual is None:
        visual = record["visual_inputs"][0]
        visual.update({
            "sheet_id": drawing_discipline + "-source-sheet",
            "kind": "detail" if drawing_discipline == "mechanical" else drawing_discipline + "_plan",
            "discipline": drawing_discipline,
            "title": drawing_discipline.title() + " engineering drawing",
            "scale": "1:1",
            "level_id": None,
        })
    sheet_id = visual["sheet_id"]
    available_tools = [
        item for item in record["runtime"]["available_tools"]
        if item["host"] == host
    ]
    record["task"]["domain"] = domain
    record["task"]["service_discipline"] = service_discipline
    record["model_io"] = {
        "contract": "nextai_action_plan.v2",
        "input": {
            "host_context": {
                "host_id": host,
                "application_version": record["runtime"]["hosts"][host]["application_version"],
            },
            "user_message": "Interpret the supplied engineering drawing and recreate the approved design in the active application.",
            "confirmed_specification": {
                "units": "mm",
                "drawing_discipline": drawing_discipline,
                "recreate_visible_geometry": True,
            },
            "drawing_discipline": drawing_discipline,
            "service_discipline": service_discipline,
            "available_native_tools": available_tools,
        },
        "target": {
            "schema_version": "2.0.0",
            "host": {"host_id": host},
            "approved_by_user": True,
            "drawing_interpretation": {
                "discipline": drawing_discipline,
                "source_sheet_ids": [sheet_id],
                "symbols": [{
                    "symbol": "Ø",
                    "meaning": "diameter dimension",
                    "source_sheet_id": sheet_id,
                }],
                "terminology": [{
                    "term": "bore",
                    "meaning": "internal cylindrical opening",
                    "source_sheet_id": sheet_id,
                }],
                "dimensions": [{
                    "value": 20,
                    "unit": "mm",
                    "meaning": "specified feature diameter",
                    "source_sheet_id": sheet_id,
                }],
                "relationships": [],
                "uncertainties": [],
            },
            "steps": [{
                "tool": available_tools[0]["tool_id"],
                "tool_schema_version": available_tools[0]["schema_version"],
                "arguments": {"length_mm": 1000},
                "risk": "project_change",
                "confirmation": "before_plan_execution",
            }],
        },
    }
    required_checks = phase2.FAMILY_REQUIRED_CHECKS.get(record["task"]["scenario_family"], set())
    existing = {item["check_id"] for item in record["validation"]["checks"]}
    record["validation"]["checks"].extend(
        {"check_id": item, "status": "PASS"}
        for item in sorted(required_checks - existing)
    )
    return record


class OperatorPhase2RecordTests(unittest.TestCase):
    def test_hvac_is_a_distinct_required_drawing_and_coordination_family(self):
        self.assertIn("hvac_plan_to_native_dwg", phase2.REQUIRED_TRAIN_FAMILIES)
        self.assertIn("hvac_plan_to_native_dwg", phase2.REQUIRED_TEST_FAMILIES)
        self.assertIn("hvac_plan_to_native_dwg", phase2.REQUIRED_HOST_TRAIN_FAMILIES["autocad"])
        self.assertIn("hvac_plan_to_native_dwg", phase2.REQUIRED_HOST_TRAIN_FAMILIES["freecad"])
        self.assertIn("hvac_coordination", phase2.REQUIRED_HOST_TRAIN_FAMILIES["revit"])
        self.assertIn("hvac_coordination", phase2.REQUIRED_HOST_TRAIN_FAMILIES["bimcraft"])
        self.assertIn("hvac_coordination", phase2.REQUIRED_HOST_TEST_FAMILIES["revit"])
        self.assertIn("hvac_coordination", phase2.REQUIRED_HOST_TEST_FAMILIES["bimcraft"])
        self.assertIn("hvac_design", phase2.TASK_DOMAINS)
        self.assertEqual(phase2.DOMAIN_VISUAL_DISCIPLINES["hvac_design"], {"mechanical"})

    def test_accepts_trace_with_native_process_tool_and_roundtrip_evidence(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root)
            summary = phase2.validate_record(record, root, allow_test_fixture=True)
            self.assertEqual(summary["record_id"], record["record_id"])
            self.assertEqual(summary["action_count"], 1)

    def test_materialize_training_images_copies_hash_verified_assets(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root)
            record["_evidence_root"] = str(root)
            example = phase2._to_sft(record)
            output = root / "prepared"
            rewritten = phase2.materialize_training_images(example, root, output)
            self.assertEqual(len(rewritten), 1)
            copied = output / rewritten[0]
            self.assertTrue(copied.is_file())
            self.assertEqual(digest(copied), digest(root / "visuals" / "ground-plan.png"))
            self.assertTrue(rewritten[0].startswith("assets/"))

    def test_rejects_synthetic_records_as_operator_training(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root, source_type="synthetic")
            with self.assertRaisesRegex(phase2.DatasetError, "synthetic/authored"):
                phase2.validate_record(record, root)

    def test_four_bedroom_training_family_rejects_two_bedroom_geometry(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root, family="four_bedroom_apartment_design")
            target = record["model_io"]["target"]
            with self.assertRaisesRegex(phase2.DatasetError, "exactly 4 bedrooms"):
                phase2._validate_designer_target(record, target)

    def test_paired_dogleg_family_requires_explicit_identical_upper_floor_request(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root, family="distinct_ground_first_floor")
            record["task"]["scenario_family"] = "paired_three_bedroom_dogleg_identical_upper"
            record["task"]["confirmed_specification"]["upper_floor_strategy"] = "independently_designed"
            with self.assertRaisesRegex(phase2.DatasetError, "requires explicit user confirmation"):
                phase2._validate_designer_target(record, record["model_io"]["target"])

    def test_paired_dogleg_family_rejects_floors_without_six_bedrooms(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root, family="distinct_ground_first_floor")
            record["task"]["scenario_family"] = "paired_three_bedroom_dogleg_identical_upper"
            record["task"]["confirmed_specification"]["upper_floor_strategy"] = "identical_repeat"
            with self.assertRaisesRegex(phase2.DatasetError, "exactly six bedrooms"):
                phase2._validate_designer_target(record, record["model_io"]["target"])

    def test_two_bedroom_scenario_requires_actual_room_count_and_plot_checks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root)
            record["validation"]["checks"] = [
                {"check_id": "native_recompute", "status": "PASS"},
                {"check_id": "save_close_reopen", "status": "PASS"},
            ]
            with self.assertRaisesRegex(phase2.DatasetError, "two_bedrooms_exact"):
                phase2.validate_record(record, root, allow_test_fixture=True)

    def test_distinct_floor_family_requires_distinct_native_floor_plate_checks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root, family="distinct_ground_first_floor")
            record["validation"]["checks"].extend([
                {"check_id": "ground_floor_native_plan", "status": "PASS"},
                {"check_id": "first_floor_native_plan", "status": "PASS"},
                {"check_id": "stair_connects_levels", "status": "PASS"},
            ])
            with self.assertRaisesRegex(phase2.DatasetError, "floor_plate_geometry_distinct"):
                phase2.validate_record(record, root, allow_test_fixture=True)

    def test_rejects_plan_without_live_application_process(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root)
            record["provenance"]["application_process_observed"] = False
            with self.assertRaisesRegex(phase2.DatasetError, "process observation"):
                phase2.validate_record(record, root, allow_test_fixture=True)

    def test_rejects_missing_close_reopen_evidence(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root)
            record["round_trip"]["reopen_confirmed"] = False
            with self.assertRaisesRegex(phase2.DatasetError, "reopen was not verified"):
                phase2.validate_record(record, root, allow_test_fixture=True)

    def test_rejects_wrong_saved_file_hash(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root)
            record["round_trip"]["saved_file"]["sha256"] = "a" * 64
            with self.assertRaisesRegex(phase2.DatasetError, "SHA-256 does not match"):
                phase2.validate_record(record, root, allow_test_fixture=True)

    def test_rejects_unknown_or_undiscovered_native_tool(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root)
            record["actions"][0]["tool_id"] = "unregistered_tool"
            with self.assertRaisesRegex(phase2.DatasetError, "not discovered at runtime"):
                phase2.validate_record(record, root, allow_test_fixture=True)

    def test_rejects_discontinuous_native_state_chain(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root)
            second_action = dict(record["actions"][0])
            second_action["sequence"] = 1
            second_action["before_state_sha256"] = "3" * 64
            record["actions"].append(second_action)
            with self.assertRaisesRegex(phase2.DatasetError, "state chain is discontinuous"):
                phase2.validate_record(record, root, allow_test_fixture=True)

    def test_accepts_one_host_native_trace_as_one_part_of_cross_host_mep_lineage(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root, bucket="cross_host_mep", host_scope=["autocad"],
                                 family="mep_coordination", domain="mep_coordination")
            attach_native_action_plan(
                record, domain="mep_coordination",
                drawing_discipline="electrical", service_discipline="electrical"
            )
            summary = phase2.validate_record(
                record, root, allow_test_fixture=True,
                confirm_cross_host_mep_allocation=True,
            )
            self.assertEqual(summary["host_scope"], ["autocad"])
            self.assertEqual(summary["allocation_bucket"], "cross_host_mep")

    def test_cross_host_mep_record_is_rejected_without_explicit_allocation_approval(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(
                root, bucket="cross_host_mep", host_scope=["autocad"],
                family="mep_coordination", domain="mep_coordination"
            )
            attach_native_action_plan(
                record, domain="mep_coordination",
                drawing_discipline="electrical", service_discipline="electrical"
            )
            with self.assertRaisesRegex(phase2.DatasetError, "requires explicit.*approval"):
                phase2.validate_record(record, root, allow_test_fixture=True)

    def test_host_specific_mechanical_drawing_uses_live_native_action_plan(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root, bucket="autocad",
                                 family="mechanical_detail_to_native_cad",
                                 domain="mechanical_design")
            attach_native_action_plan(
                record, domain="mechanical_design", drawing_discipline="mechanical"
            )
            summary = phase2.validate_record(record, root, allow_test_fixture=True)
            self.assertEqual(summary["allocation_bucket"], "autocad")
            self.assertEqual(summary["domain"], "mechanical_design")
            self.assertIn("mechanical", summary["visual_disciplines"])

    def test_action_plan_requires_explicit_symbol_and_terminology_interpretation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root, family="mechanical_detail_to_native_cad",
                                 domain="mechanical_design")
            attach_native_action_plan(
                record, domain="mechanical_design", drawing_discipline="mechanical"
            )
            record["model_io"]["target"]["drawing_interpretation"]["symbols"] = []
            with self.assertRaisesRegex(phase2.DatasetError, "non-empty symbols"):
                phase2.validate_record(record, root, allow_test_fixture=True)

    def test_mechanical_domain_rejects_an_architectural_only_source_sheet(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(
                root, family="drawing_to_native_reconstruction",
                domain="mechanical_design"
            )
            with self.assertRaisesRegex(phase2.DatasetError, "requires matching"):
                phase2.validate_record(record, root, allow_test_fixture=True)

    def test_action_plan_must_cite_the_supplied_source_drawing_sheet(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root, family="mechanical_detail_to_native_cad",
                                 domain="mechanical_design")
            attach_native_action_plan(
                record, domain="mechanical_design", drawing_discipline="mechanical"
            )
            record["model_io"]["target"]["drawing_interpretation"]["source_sheet_ids"] = [
                "not-in-the-attached-drawings"
            ]
            with self.assertRaisesRegex(phase2.DatasetError, "cite the supplied source sheets"):
                phase2.validate_record(record, root, allow_test_fixture=True)

    def test_mechanical_drawing_domain_cannot_use_architecture_only_designer_contract(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root, family="mechanical_detail_to_native_cad",
                                 domain="mechanical_design")
            record["visual_inputs"][0].update({
                "sheet_id": "mechanical-source-sheet",
                "kind": "detail",
                "discipline": "mechanical",
                "title": "Mechanical Engineering Detail Drawing",
                "scale": "1:1",
                "level_id": None,
            })
            with self.assertRaisesRegex(phase2.DatasetError, "requires the native action-plan contract"):
                phase2.validate_record(record, root, allow_test_fixture=True)

    def test_sft_user_context_does_not_leak_after_state_or_native_results(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = make_record(root)
            record["_evidence_root"] = str(root)
            example = phase2._to_sft(record)
            user_content = example["messages"][1]["content"]
            self.assertIsInstance(user_content, list)
            self.assertEqual(user_content[0]["type"], "image")
            user_context = json.loads(user_content[-1]["text"])
            assistant_target = json.loads(example["messages"][2]["content"])
            self.assertEqual(user_context["host_context"]["host_id"], "autocad")
            self.assertIn("confirmed_brief", user_context)
            self.assertEqual(len(user_context["visual_sheet_manifest"]), 1)
            self.assertEqual(example["images"], ["visuals/ground-plan.png"])
            self.assertEqual(set(assistant_target), {"message", "brief_updates", "floor_plan", "building_spec"})
            self.assertEqual(assistant_target["floor_plan"]["rooms"][0]["name"], "Bedroom 1")
            self.assertIsNone(assistant_target["building_spec"])
            self.assertNotIn("native_result", json.dumps(user_context))
            self.assertNotIn("native_result", assistant_target)

    def test_training_allocation_rejects_a_shortfall(self):
        train = []
        for bucket, count in phase2.HOST_BUCKET_TARGETS.items():
            for index in range(count):
                host_scope = [bucket] if bucket in phase2.HOSTS else ["autocad", "revit"]
                train.append({
                    "allocation_bucket": bucket,
                    "scenario_family": phase2.REQUIRED_TRAIN_FAMILIES[index % len(phase2.REQUIRED_TRAIN_FAMILIES)],
                    "project_lineage_id": f"{bucket}-{index}",
                    "host_scope": host_scope,
                })
        train.pop()
        val = [{"allocation_bucket": bucket, "scenario_family": "validation",
                "project_lineage_id": "val-" + bucket,
                "host_scope": [bucket]}
               for bucket in phase2.HOST_BUCKET_TARGETS]
        test = []
        for host in phase2.HOSTS:
            for family in phase2.REQUIRED_TEST_FAMILIES:
                test.append({"allocation_bucket": host, "scenario_family": family,
                             "project_lineage_id": f"test-{host}-{family}", "host_scope": [host]})
        with self.assertRaisesRegex(phase2.DatasetError, "expected exactly"):
            phase2._check_coverage({"train": train, "validation": val, "test": test})

    def test_rejects_project_lineage_leakage_between_splits(self):
        reports = {
            "train": [{"project_lineage_id": "same-project"}],
            "validation": [{"project_lineage_id": "same-project"}],
            "test": [{"project_lineage_id": "independent-test"}],
        }
        with self.assertRaisesRegex(phase2.DatasetError, "leaks between"):
            phase2._validate_split_lineage(reports)


if __name__ == "__main__":
    unittest.main()
