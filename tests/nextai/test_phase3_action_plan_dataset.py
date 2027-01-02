import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

TEST_ROOT = Path(__file__).resolve().parents[2]
PHASE3_DIR = TEST_ROOT / "training" / "nextai" / "operator_phase3"
TRAINING_DIR = TEST_ROOT / "training" / "nextai"
sys.path.insert(0, str(PHASE3_DIR))
sys.path.insert(0, str(TRAINING_DIR))

from build_action_plan_dataset_manifest import build_manifest, verify_manifest
from validate_action_plan_dataset import (
    SCHEMA,
    requirements_sha256,
    reference_bundle_sha256,
    tool_catalogue_sha256,
    validate_dataset,
    validate_record,
)
from prepare_action_plan_sft import build_completion, prepare_dataset, nested_contracts_for_record
from train_nextai import (
    validate_operator_phase3_planning_manifest,
    build_progressive_curriculum_order,
    curriculum_stage_for_record,
    PHASE3_STAGE_ORDER,
    conversation_row_for_collator,
)


HOSTS = ("autocad", "revit", "freecad", "bimcraft")
SPLITS = ("train", "validation", "test")


def schema_and_hash():
    schema = {
        "type": "object",
        "properties": {
            "start": {
                "type": "array",
                "items": {"type": "number"},
                "minItems": 2,
                "maxItems": 2,
            }
        },
        "required": ["start"],
        "additionalProperties": False,
    }
    digest = hashlib.sha256(
        json.dumps(schema, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()
    return schema, digest


def reviewed_record(root: Path, split: str, host: str) -> dict:
    schema, schema_hash = schema_and_hash()
    tool_id = f"{host}.create_line"
    requirements = {
        "confirmed": True,
        "source": "user-approved-project-brief",
        "text": "Reconstruct the approved reference drawing accurately and preserve its visible dimensions.",
    }
    reference_images = []
    for index, (sheet_id, sheet_type, level) in enumerate((
        ("A-101", "ground_floor_architectural_plan", "ground_floor"),
        ("A-102", "upper_floor_architectural_plan", "upper_floor"),
    )):
        image_path = root / f"{split}-{sheet_id}.png"
        if not image_path.exists():
            split_index = SPLITS.index(split)
            Image.new("RGB", (32, 24), color=(30 + index + split_index * 40, 40, 60)).save(image_path, format="PNG")
        reference_images.append({
            "path": image_path.name,
            "sha256": hashlib.sha256(image_path.read_bytes()).hexdigest(),
            "drawing_id": f"fixture-building-{split}",
            "sheet_id": sheet_id,
            "sheet_type": sheet_type,
            "discipline": "architecture",
            "level": level,
            "source_type": "approved_reference_drawing",
        })
    catalogue_tools = [{
        "tool_id": tool_id,
        "schema_version": "1.0",
        "input_schema": schema,
        "schema_sha256": schema_hash,
        "purpose": "Create a native line in this host",
        "units": "mm",
        "preconditions": ["active writable document"],
        "side_effects": ["creates one native line object"],
        "limitations": ["does not create a wall or room"],
        "verification_method": "inspect returned native object",
    }]
    catalogue = {
        "host": host,
        "application": {
            "autocad": "AutoCAD",
            "revit": "Revit",
            "freecad": "FreeCAD",
            "bimcraft": "BIMCraft",
        }[host],
        "application_version": "fixture-version",
        "catalogue_version": "fixture-catalogue-v1",
        "catalogue_source": "versioned_adapter_contract",
        "catalogue_reference": "tests/fixtures/native-tool-catalogue.json",
        "captured_at": "2026-12-28T12:00:00Z",
        "catalogue_complete": True,
        "coverage_scope": ["architectural_plan_interpretation"],
        "tools": catalogue_tools,
        "catalogue_sha256": tool_catalogue_sha256(catalogue_tools),
    }
    return {
        "schema_version": SCHEMA,
        "record_id": f"{split}-{host}-001",
        "evidence_class": "planning_supervision",
        "native_execution_claim": False,
        "split": split,
        "task_family": "architectural_plan_interpretation",
        "discipline": "architecture",
        "level": "multi_level",
        "host": host,
        "reference_images": reference_images,
        "confirmed_requirements": requirements,
        "reference_group": {
            "id": f"fixture-building-{split}",
            "family": "architectural_building",
            "requirements_sha256": requirements_sha256(requirements),
            "source_bundle_sha256": reference_bundle_sha256(reference_images),
        },
        "interpretation": {
            "observations": [{"kind": "wall", "location": "image-space bounding region x=4..12,y=3..18", "confidence": 0.99}],
            "dimensions": [{"text": "6000 mm", "location": "bottom dimension string"}],
            "unknowns": [],
            "assumptions": [],
            "units": "mm",
            "confidence": 0.99,
        },
        "principles_applied": ["wall-continuity", "shared-partition-single-instance"],
        "host_capability_catalogue": catalogue,
        "planning_disposition": {
            "status": "actions_proposed",
            "mutation_permitted": True,
            "clarification_questions": [],
        },
        "proposed_actions": [{
            "action_id": "a1",
            "tool_id": tool_id,
            "arguments": {"start": [0, 0]},
            "depends_on": [],
            "expected_postconditions": ["native line exists"],
            "verification_method": "inspect returned native object",
        }],
        "verification_plan": ["inspect native geometry"],
        "review": {
            "status": "approved",
            "reviewer": "independent-reviewer-fixture",
            "reviewed_at": "2026-12-28T12:00:00Z",
        },
    }


def reviewed_mechanical_record(root: Path, split: str, host: str, drawing_id: str = "MCH-001") -> dict:
    record = reviewed_record(root, split, host)
    image_path = root / f"{split}-A-101.png"
    spec = json.loads(
        (PHASE3_DIR / "mechanical" / f"{drawing_id}_geometry_spec.json").read_text(encoding="utf-8")
    )
    image = {
        "path": image_path.name,
        "sha256": hashlib.sha256(image_path.read_bytes()).hexdigest(),
        "drawing_id": drawing_id,
        "sheet_id": drawing_id,
        "sheet_type": "dimensioned_orthographic",
        "discipline": "mechanical",
        "level": "part",
        "source_type": "approved_reference_drawing",
    }
    record["record_id"] = f"{split}-{host}-{drawing_id}"
    record["task_family"] = "mechanical_part_assembly_interpretation"
    record["discipline"] = "mechanical"
    record["level"] = "part"
    record["reference_images"] = [image]
    record["reference_group"] = {
        "id": spec["reference_group_id"],
        "family": "mechanical_component_assembly",
        "requirements_sha256": requirements_sha256(record["confirmed_requirements"]),
        "source_bundle_sha256": reference_bundle_sha256([image]),
    }
    record["interpretation"] = {
        "observations": [
            {"kind": "dimensioned_mechanical_part", "location": f"full drawing sheet {drawing_id}", "confidence": 0.99}
        ],
        "dimensions": [
            {"text": "100 x 60 x 70 mm" if drawing_id == "MCH-001" else "120 mm overall length", "location": "drawing dimension strings"}
        ],
        "unknowns": ["Material, fits, tolerances and load rating are not specified."],
        "assumptions": [],
        "units": "mm",
        "confidence": 0.99,
    }
    record["principles_applied"] = [
        "preserve-explicit-dimensions",
        "one-valid-native-solid",
        "do-not-infer-unspecified-manufacturing-data",
    ]
    tool_id = f"{host}.create_mechanical_part"
    schema = {
        "type": "object",
        "properties": {
            "part_spec_json": {"type": "string", "minLength": 20, "maxLength": 100000}
        },
        "required": ["part_spec_json"],
        "additionalProperties": False,
    }
    tool = {
        "tool_id": tool_id,
        "schema_version": "autocad-native-api-1.1.0" if host == "autocad" else "freecad-draft-api-1.1.0",
        "input_schema": schema,
        "schema_sha256": hashlib.sha256(
            json.dumps(schema, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest(),
        "purpose": "Create one controlled native mechanical-part solid from its explicit dimensioned specification.",
        "units": "mm",
        "preconditions": ["active writable native document"],
        "side_effects": ["creates one native 3D solid in the active document"],
        "limitations": ["controlled MCH-001/MCH-002 seeds only; not load-rated or manufacturing released"],
        "verification_method": "read native solid back and measure extents and analytic volume",
    }
    catalogue = record["host_capability_catalogue"]
    catalogue["coverage_scope"] = ["mechanical_part_assembly_interpretation"]
    catalogue["catalogue_version"] = tool["schema_version"]
    catalogue["tools"] = [tool]
    catalogue["catalogue_sha256"] = tool_catalogue_sha256([tool])
    record["proposed_actions"] = [{
        "action_id": "create-controlled-mechanical-solid",
        "tool_id": tool_id,
        "arguments": {"part_spec_json": json.dumps(spec, ensure_ascii=False)},
        "depends_on": [],
        "expected_postconditions": ["one valid native solid with expected millimetre extents and analytic volume"],
        "verification_method": "read native object back and compare extents and volume to the controlled specification",
    }]
    return record


def reviewed_mep_record(root: Path, split: str, host: str) -> dict:
    record = reviewed_record(root, split, host)
    sheet_definitions = [
        ("A-201", "ground_floor_architectural_plan", "architecture", "ground_floor"),
        ("A-202", "upper_floor_architectural_plan", "architecture", "upper_floor"),
        ("E-101", "ground_floor_electrical_plan", "electrical", "ground_floor"),
        ("E-102", "upper_floor_electrical_plan", "electrical", "upper_floor"),
        ("M-101", "ground_floor_hvac_mechanical_services_plan", "mechanical_services", "ground_floor"),
        ("M-102", "upper_floor_hvac_mechanical_services_plan", "mechanical_services", "upper_floor"),
        ("P-101", "ground_floor_plumbing_plan", "plumbing", "ground_floor"),
        ("P-102", "upper_floor_plumbing_plan", "plumbing", "upper_floor"),
    ]
    images = []
    for index, (sheet_id, sheet_type, discipline, level) in enumerate(sheet_definitions):
        image_path = root / f"{split}-mep-{sheet_id}.png"
        if not image_path.exists():
            split_index = SPLITS.index(split)
            Image.new("RGB", (32, 24), color=(80, 30 + index + split_index * 20, 90)).save(image_path, format="PNG")
        images.append({
            "path": image_path.name,
            "sha256": hashlib.sha256(image_path.read_bytes()).hexdigest(),
            "drawing_id": f"fixture-mep-building-{split}",
            "sheet_id": sheet_id,
            "sheet_type": sheet_type,
            "discipline": discipline,
            "level": level,
            "source_type": "approved_reference_drawing",
        })
    record["record_id"] = f"{split}-mep-{host}-001"
    record["task_family"] = "coordinated_mep_plan_interpretation"
    record["discipline"] = "coordinated_mep"
    record["level"] = "whole_building"
    record["reference_images"] = images
    record["reference_group"] = {
        "id": f"fixture-mep-building-{split}",
        "family": "coordinated_mep_building",
        "requirements_sha256": requirements_sha256(record["confirmed_requirements"]),
        "source_bundle_sha256": reference_bundle_sha256(images),
    }
    record["host_capability_catalogue"]["coverage_scope"] = ["coordinated_mep_plan_interpretation"]
    record["host_capability_catalogue"]["catalogue_sha256"] = tool_catalogue_sha256(
        record["host_capability_catalogue"]["tools"]
    )
    return record


class ActionPlanDatasetTests(unittest.TestCase):
    def test_approved_reference_observation_sha256_matches_committed_png_bytes(self):
        observations_path = PHASE3_DIR / "reference_images" / "approved_reference_image_observations.v1.json"
        observations = json.loads(observations_path.read_text(encoding="utf-8"))
        self.assertEqual(observations["image_hash_integrity_status"], "SHA256_RECOMPUTED_FROM_COMMITTED_PNG_BYTES")
        self.assertEqual(len(observations["images"]), 4)
        for image in observations["images"]:
            payload = (TEST_ROOT / image["path"]).read_bytes()
            actual = hashlib.sha256(payload).hexdigest()
            self.assertEqual(len(image["sha256"]), 64)
            self.assertEqual(image["sha256"], actual, image["path"])
            self.assertTrue(image.get("legacy_digest_unverified"))
            self.assertEqual(
                image["legacy_digest_status"],
                "UNVERIFIED_40_CHAR_VALUE_DID_NOT_MATCH_COMMITTED_FILE_SHA1_OR_SHA256",
            )

    def test_first_four_host_review_queue_cannot_be_mistaken_for_approved_training(self):
        path = PHASE3_DIR / "review_queue" / "innerscene-17x9m-four-host-architecture-plan-review.v1.json"
        draft = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(draft["status"], "DRAFT_FOR_HUMAN_REVIEW_NOT_TRAINING_ELIGIBLE")
        self.assertEqual(draft["review"]["status"], "PENDING_HUMAN_REVIEW")
        self.assertIsNone(draft["review"]["reviewer"])
        self.assertIsNone(draft["review"]["reviewed_at"])
        self.assertFalse(draft["review"]["eligible_for_training"])
        self.assertFalse(draft["planning_disposition"]["mutation_permitted"])
        self.assertEqual(draft["planning_disposition"]["status"], "requires_clarification")
        by_host = {item["host"]: item for item in draft["host_plans"]}
        self.assertEqual(
            set(by_host),
            {"autocad", "revit", "freecad", "bimcraft"},
        )
        self.assertTrue(all(item["proposed_actions"] == [] for item in draft["host_plans"]))
        self.assertEqual(len(draft["reference_group"]["source_bundle_paths"]), 2)
        requirements = draft["reference_group"]["confirmed_requirements"]
        canonical_requirements = json.dumps(
            requirements, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        self.assertEqual(
            hashlib.sha256(canonical_requirements).hexdigest(),
            draft["reference_group"]["confirmed_requirements_sha256"],
        )
        self.assertEqual(
            draft["reference_group"]["confirmed_requirements_status"],
            "PROJECT_DIRECTIVE_CONFIRMED_HASHED_2026-12-29",
        )
        self.assertNotIn("faithful reconstruction", draft["planning_disposition"]["clarification_questions"][0].lower())
        execution = draft["native_builder_capability_comparison"]
        self.assertIn("native multi-storey", execution["autocad"])
        self.assertIn("native multi-storey", execution["revit"])
        self.assertIn("native multistorey_building", execution["freecad"])
        self.assertIn("native multi-storey atomic", execution["bimcraft"])
        self.assertEqual(by_host["autocad"]["level_execution_strategy"]["operation_count"], 1)
        self.assertEqual(by_host["revit"]["level_execution_strategy"]["operation_count"], 1)
        self.assertEqual(by_host["freecad"]["level_execution_strategy"]["operation_count"], 1)
        self.assertEqual(by_host["bimcraft"]["level_execution_strategy"]["operation_count"], 1)
        self.assertIn("BuildMultiStorey", by_host["autocad"]["level_execution_strategy"]["dispatch"])
        self.assertIn("BuildMultiStorey", by_host["revit"]["level_execution_strategy"]["dispatch"])
        self.assertIn("build_multistorey_building", by_host["freecad"]["level_execution_strategy"]["dispatch"])
        self.assertTrue(by_host["bimcraft"]["level_execution_strategy"]["dry_run_required"])

    def test_reviewed_clarification_only_plan_is_valid_and_never_permits_mutation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = reviewed_record(root, "train", "autocad")
            record["proposed_actions"] = []
            record["interpretation"]["unknowns"] = [
                "The internal wall offset is not legible in the approved preview."
            ]
            record["planning_disposition"] = {
                "status": "requires_clarification",
                "mutation_permitted": False,
                "clarification_questions": [
                    "Please confirm the internal wall offset from the original dimensioned drawing."
                ],
            }

            result = validate_record(record, root)
            self.assertEqual(result["actions"], 0)
            self.assertEqual(result["planning_disposition"]["status"], "requires_clarification")
            self.assertFalse(result["planning_disposition"]["mutation_permitted"])
            completion = json.loads(build_completion(record))
            self.assertEqual(completion["planning_disposition"], record["planning_disposition"])
            self.assertEqual(completion["proposed_actions"], [])
            self.assertEqual(completion["execution_status"], "NOT_EXECUTED_PLANNING_ONLY")

            missing_disposition = json.loads(json.dumps(record))
            del missing_disposition["planning_disposition"]
            with self.assertRaisesRegex(ValueError, "planning_disposition"):
                validate_record(missing_disposition, root)

            unsafe_disposition = json.loads(json.dumps(record))
            unsafe_disposition["planning_disposition"]["mutation_permitted"] = True
            with self.assertRaisesRegex(ValueError, "mutation_permitted=false"):
                validate_record(unsafe_disposition, root)

            no_unknowns = json.loads(json.dumps(record))
            no_unknowns["interpretation"]["unknowns"] = []
            with self.assertRaisesRegex(ValueError, "explicit drawing/requirements unknowns"):
                validate_record(no_unknowns, root)

            no_question = json.loads(json.dumps(record))
            no_question["planning_disposition"]["clarification_questions"] = []
            with self.assertRaisesRegex(ValueError, "ask at least one specific clarification question"):
                validate_record(no_question, root)

    def test_clarification_only_disposition_cannot_contain_native_actions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = reviewed_record(root, "train", "autocad")
            record["planning_disposition"] = {
                "status": "requires_clarification",
                "mutation_permitted": False,
                "clarification_questions": ["Confirm the missing dimension."],
            }
            record["interpretation"]["unknowns"] = ["A critical dimension is unreadable."]
            with self.assertRaisesRegex(ValueError, "non-empty native action plans"):
                validate_record(record, root)

    def test_mechanical_record_cannot_use_a_clarification_only_empty_action_plan(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = reviewed_mechanical_record(root, "train", "autocad", "MCH-001")
            record["proposed_actions"] = []
            record["planning_disposition"] = {
                "status": "requires_clarification",
                "mutation_permitted": False,
                "clarification_questions": ["Confirm the missing mechanical dimension."],
            }
            record["interpretation"]["unknowns"] = ["A critical feature dimension is unreadable."]
            with self.assertRaisesRegex(ValueError, "mechanical part/assembly records must contain"):
                validate_record(record, root)

    def test_mechanical_record_validates_nested_spec_and_exact_source_group_binding(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            valid = reviewed_mechanical_record(root, "train", "autocad", "MCH-001")
            result = validate_record(valid, root)
            self.assertEqual(result["group_family"], "mechanical_component_assembly")
            self.assertEqual(result["expected_hosts"], ["autocad", "freecad"])
            self.assertEqual(result["actions"], 1)

            wrong_units = json.loads(json.dumps(valid))
            wrong_spec = json.loads(wrong_units["proposed_actions"][0]["arguments"]["part_spec_json"])
            wrong_spec["units"] = "in"
            wrong_units["proposed_actions"][0]["arguments"]["part_spec_json"] = json.dumps(wrong_spec)
            with self.assertRaisesRegex(ValueError, "nested mechanical specification"):
                validate_record(wrong_units, root)

            wrong_source = json.loads(json.dumps(valid))
            wrong_source["reference_group"]["id"] = "unrelated-group"
            with self.assertRaisesRegex(ValueError, "reference_group_id differs"):
                validate_record(wrong_source, root)

            wrong_drawing = json.loads(json.dumps(valid))
            shaft_spec = json.loads(
                (PHASE3_DIR / "mechanical" / "MCH-002_geometry_spec.json").read_text(encoding="utf-8")
            )
            wrong_drawing["reference_group"]["id"] = shaft_spec["reference_group_id"]
            wrong_drawing["proposed_actions"][0]["arguments"]["part_spec_json"] = json.dumps(shaft_spec)
            with self.assertRaisesRegex(ValueError, "drawing_id is absent"):
                validate_record(wrong_drawing, root)

    def test_controlled_mechanical_seed_json_schemas_match_the_two_source_specs(self):
        from jsonschema import Draft202012Validator

        registry = json.loads((PHASE3_DIR / "nested_native_tool_contracts.v1.json").read_text(encoding="utf-8"))
        schema = registry["contracts"]["controlled_mechanical_part_seed"]["spec_json_schema"]
        validator = Draft202012Validator(schema)
        for drawing_id in ("MCH-001", "MCH-002"):
            spec = json.loads(
                (PHASE3_DIR / "mechanical" / f"{drawing_id}_geometry_spec.json").read_text(encoding="utf-8")
            )
            self.assertEqual(list(validator.iter_errors(spec)), [], drawing_id)

            wrong_units = json.loads(json.dumps(spec))
            wrong_units["units"] = "in"
            self.assertTrue(list(validator.iter_errors(wrong_units)), drawing_id + " wrong units")

            wrong_hosts = json.loads(json.dumps(spec))
            wrong_hosts["required_hosts"] = ["autocad", "revit"]
            self.assertTrue(list(validator.iter_errors(wrong_hosts)), drawing_id + " wrong host allocation")

        invalid_bracket = json.loads(
            (PHASE3_DIR / "mechanical" / "MCH-001_geometry_spec.json").read_text(encoding="utf-8")
        )
        invalid_bracket["geometry"]["web_holes"]["diameter"] = 14
        self.assertTrue(list(validator.iter_errors(invalid_bracket)))

    def test_mechanical_training_prompt_binds_only_autocad_and_freecad_native_part_schemas(self):
        family = "mechanical_part_assembly_interpretation"
        records = {
            host: nested_contracts_for_record({"task_family": family, "host": host})
            for host in ("autocad", "freecad")
        }
        for host, prepared in records.items():
            self.assertEqual(set(prepared), {"controlled_mechanical_part_seed"})
            contract = prepared["controlled_mechanical_part_seed"]
            self.assertEqual(contract["target_host"], host)
            self.assertEqual(contract["supported_seed_ids"], ["MCH-001", "MCH-002"])
            self.assertEqual(set(contract["host_tools"]), {"autocad", "freecad"})
            target = contract["host_tools"][host]
            self.assertEqual(target["tool_id"], f"{host}.create_mechanical_part")
            self.assertEqual(target["input_schema"]["required"], ["part_spec_json"])
            self.assertEqual(
                target["input_schema"]["properties"]["part_spec_json"],
                {"type": "string", "minLength": 20, "maxLength": 100000},
            )
            self.assertTrue(target["schema_version"].endswith("-1.1.0"))
            other = "freecad" if host == "autocad" else "autocad"
            self.assertEqual(
                contract["host_tools"][other]["tool_id"],
                f"{other}.create_mechanical_part",
            )
        registry = json.loads((PHASE3_DIR / "nested_native_tool_contracts.v1.json").read_text(encoding="utf-8"))
        self.assertEqual(
            set(registry["task_family_contract_map"][family]),
            {"controlled_mechanical_part_seed"},
        )
        budget = json.loads((PHASE3_DIR / "phase3_training_budget.v1.json").read_text(encoding="utf-8"))
        self.assertEqual(
            set(budget["planning_supervision"]["reference_group_family_hosts"]["mechanical_component_assembly"]),
            {"autocad", "freecad"},
        )
        self.assertNotIn("revit", budget["planning_supervision"]["reference_group_family_hosts"]["mechanical_component_assembly"])
        self.assertNotIn("bimcraft", budget["planning_supervision"]["reference_group_family_hosts"]["mechanical_component_assembly"])

    def create_valid_source_dataset(self, root: Path) -> None:
        records_by_split = {}
        for split in SPLITS:
            records = (
                [reviewed_record(root, split, host) for host in HOSTS]
                + [reviewed_mep_record(root, split, host) for host in HOSTS]
            )
            records_by_split[split] = records
            (root / f"{split}.jsonl").write_text(
                "".join(json.dumps(record) + "\n" for record in records),
                encoding="utf-8",
            )
        family_counts = {
            split: {
                "architectural_building": 1,
                "coordinated_mep_building": 1,
                "edit_recovery_planning": 0,
                "integrated_operator_planning": 0,
                "mechanical_component_assembly": 0,
                "structural_building": 0,
                "tool_capability_grounding": 0,
            }
            for split in SPLITS
        }
        split_hashes = {
            split: hashlib.sha256((root / f"{split}.jsonl").read_bytes()).hexdigest()
            for split in SPLITS
        }
        (root / "dataset_manifest.json").write_text(
            json.dumps({
                "schema_version": SCHEMA,
                "status": "PASS",
                "evidence_class": "planning_supervision",
                "native_execution_claimed": False,
                "full_training_coverage": False,
                "split_counts": {split: len(records) for split, records in records_by_split.items()},
                "group_counts": {split: 2 for split in SPLITS},
                "family_group_counts": family_counts,
                "source_split_sha256": split_hashes,
                "data_fingerprint": hashlib.sha256(
                    "".join(split_hashes[split] for split in sorted(SPLITS)).encode("ascii")
                ).hexdigest(),
            }),
            encoding="utf-8",
        )

    def test_accepts_reviewed_plans_for_all_hosts_and_splits_without_execution_claim(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.create_valid_source_dataset(root)
            result = validate_dataset(root)
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(result["record_count"], 24)
            self.assertFalse(result["native_execution_claimed"])
            self.assertEqual(result["group_counts"], {"test": 2, "train": 2, "validation": 2})
            self.assertTrue(all(
                result["host_split_counts"][split][host] == 2
                for split in SPLITS
                for host in HOSTS
            ))

    def test_converts_multi_image_plans_and_validates_trainer_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "source"
            output = Path(temp) / "prepared"
            root.mkdir()
            self.create_valid_source_dataset(root)
            manifest = prepare_dataset(root, output, require_full_training_coverage=False)
            self.assertEqual(manifest["status"], "PASS")
            self.assertEqual(manifest["source_evidence_class"], "planning_supervision")
            self.assertFalse(manifest["native_execution_claimed"])
            self.assertFalse(manifest["full_training_coverage"])
            self.assertEqual(manifest["split_counts"], {"train": 8, "validation": 8, "test": 8})
            prepared_rows = [
                json.loads(line)
                for line in (output / "train.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            row = prepared_rows[0]
            self.assertEqual(row["phase"], "operator_phase3_planning")
            self.assertEqual(
                curriculum_stage_for_record(row),
                "architectural_image_to_native_reconstruction",
            )
            self.assertIn("architectural_image_to_native_reconstruction", PHASE3_STAGE_ORDER)
            self.assertEqual(row["host_scope"], ["autocad"])
            self.assertEqual(row["messages"][-1]["role"], "assistant")
            self.assertIn("proposed_actions", row["messages"][-1]["content"])
            prepared_target = json.loads(row["messages"][-1]["content"])
            self.assertEqual(prepared_target["planning_disposition"]["status"], "actions_proposed")
            self.assertTrue(prepared_target["planning_disposition"]["mutation_permitted"])
            self.assertEqual(len(row["images"]), 2)
            self.assertIn("nextai.multi-storey-building.v1", row["nested_contracts"]["multi_storey_building"]["contract_id"])
            stair_schema = row["nested_contracts"]["multi_storey_building"]["staircase"]
            self.assertIn("dog_leg", stair_schema["type"])
            self.assertEqual(
                set(row["nested_contracts"]["multi_storey_building"]["host_representation"]),
                {"autocad"},
            )
            self.assertIn("nested_contract_registry_sha256", row)
            mep_row = next(
                item for item in prepared_rows
                if item["reference_group_family"] == "coordinated_mep_building"
                and item["host_scope"] == ["revit"]
            )
            self.assertEqual(len(mep_row["images"]), 8)
            mep_scope = mep_row["nested_contracts"]["mep_drawing_scope"]["revit"]
            self.assertTrue(any("not connected Pipe systems" in item for item in mep_scope["limitations"]))
            mep_user = next(message for message in mep_row["messages"] if message["role"] == "user")
            self.assertEqual(
                sum(1 for part in mep_user["content"] if part.get("type") == "image"),
                8,
            )
            mep_prompt = next(part["text"] for part in mep_user["content"] if part.get("type") == "text")
            self.assertIn("not connected Pipe systems", mep_prompt)
            self.assertIn("dog_leg", mep_prompt)
            self.assertTrue(all((output / image_path).is_file() for image_path in mep_row["images"]))
            loaded_images = []
            multimodal_row = conversation_row_for_collator(
                mep_row,
                image_loader=lambda path: loaded_images.append(path) or {"loaded": path},
            )
            mep_user_content = next(
                message["content"]
                for message in multimodal_row["messages"]
                if message["role"] == "user"
            )
            attached_images = [
                part["image"]
                for part in mep_user_content
                if isinstance(part, dict) and part.get("type") == "image"
            ]
            self.assertEqual(len(attached_images), 8)
            self.assertEqual(loaded_images, mep_row["images"])
            self.assertEqual(
                [item["loaded"] for item in attached_images],
                mep_row["images"],
            )
            ordered_indices, curriculum_report = build_progressive_curriculum_order(
                prepared_rows,
                seed=3407,
                replay_fraction=0.10,
                replay_chunk_size=32,
            )
            self.assertEqual(len(ordered_indices), 9)
            self.assertEqual(curriculum_report["spaced_replay_exposures"], 1)
            self.assertEqual(
                curriculum_report["stages"]["architectural_image_to_native_reconstruction"]["unique_records"],
                4,
            )
            self.assertEqual(
                curriculum_report["stages"]["same_building_coordinated_mep_reconstruction"]["unique_records"],
                4,
            )
            validation = validate_operator_phase3_planning_manifest(
                manifest,
                data_dir=output,
                source_data_dir=root,
                max_steps=6000,
                enforce_full_training_coverage=False,
            )
            self.assertEqual(validation["status"], "PASS")
            self.assertEqual(validation["evidence_class"], "planning_supervision")
            self.assertFalse(validation["native_execution_claimed"])

    def test_trainer_rejects_tampered_prepared_action_plan_even_with_recomputed_hashes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "source"
            output = Path(temp) / "prepared"
            root.mkdir()
            self.create_valid_source_dataset(root)
            manifest = prepare_dataset(root, output, require_full_training_coverage=False)
            train_path = output / "train.jsonl"
            rows = [json.loads(line) for line in train_path.read_text(encoding="utf-8").splitlines()]
            target = json.loads(rows[0]["messages"][-1]["content"])
            target["proposed_actions"][0]["arguments"]["start"] = [123, 456]
            rows[0]["messages"][-1]["content"] = json.dumps(target, ensure_ascii=False, indent=2)
            train_path.write_text(
                "".join(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
                        for row in rows),
                encoding="utf-8",
            )
            manifest["artifacts"]["train"]["sha256"] = hashlib.sha256(train_path.read_bytes()).hexdigest()
            manifest["data_fingerprint"] = hashlib.sha256(
                "".join(manifest["artifacts"][split]["sha256"] for split in SPLITS).encode("ascii")
            ).hexdigest()
            (output / "dataset_manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "action-plan target differs from the reviewed source"):
                validate_operator_phase3_planning_manifest(
                    manifest,
                    data_dir=output,
                    source_data_dir=root,
                    max_steps=6000,
                    enforce_full_training_coverage=False,
                )

    def test_rejects_small_fixture_as_full_6000_step_training_corpus(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.create_valid_source_dataset(root)
            with self.assertRaises(ValueError):
                validate_dataset(root, require_full_training_coverage=True)

    def test_rejects_incomplete_host_pair(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.create_valid_source_dataset(root)
            rows = (root / "train.jsonl").read_text(encoding="utf-8").splitlines()
            (root / "train.jsonl").write_text("\n".join(rows[:-1]) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                validate_dataset(root)

    def test_kaggle_preflight_requires_independent_manifest_sidecar_verification(self):
        workflow = (TEST_ROOT / ".github/workflows/nextai-phase3-kaggle-preflight.yml").read_text(encoding="utf-8")
        gate = (TEST_ROOT / "training/nextai/operator_phase3/phase3_kaggle_preflight.py").read_text(encoding="utf-8")

        # Manifest and immutable sidecar checks live in the dedicated, unit-tested
        # planning-supervision gate module rather than duplicated YAML source text.
        self.assertIn("from phase3_kaggle_preflight import", workflow)
        self.assertIn("def planning_manifest_header_blockers(", gate)
        self.assertIn('manifest.get("immutable") is not True', gate)
        self.assertIn("def validate_manifest_sidecars(", gate)
        self.assertIn("dataset_manifest.sha256", gate)
        self.assertIn("PHASE3_DATASET_MANIFEST_SHA256_MISMATCH", gate)
        self.assertIn("validate_manifest_sidecars(manifest_path)", workflow)
        self.assertIn("from build_action_plan_dataset_manifest import verify_manifest", workflow)
        self.assertIn("verification = verify_manifest(manifest_path.parent)", workflow)
        self.assertIn("PHASE3_DATASET_INDEPENDENT_VALIDATION_FAILED", workflow)

        # Kaggle preflight must verify a distinct private Phase 3 dataset and
        # read it back; it must never submit or start the GPU training job.
        self.assertIn("validate_kernel_dataset_bindings(kernel_metadata, notebook)", workflow)
        self.assertIn("PHASE3_DATASET_NOT_FOUND_IN_KAGGLE_MYPRIVATE_LIST", workflow)
        self.assertIn("kagglehub.dataset_download(PHASE3_DATASET_SLUG)", workflow)
        self.assertIn('"training_submission_allowed": not blockers', workflow)
        self.assertIn('"training_kernel_push_attempted": False', workflow)
        self.assertIn('"gpu_training_started": False', workflow)

        # Native execution receipts are a separate evidence class and are not a
        # prerequisite for the approved planning_supervision corpus.
        self.assertNotIn("NO_POSITIVE_NATIVE_TRAINING_RECORDS_HAVE_BEEN_ADMITTED", workflow)
        self.assertNotIn("SAME_BUILDING_EIGHT_SHEET_COORDINATED_MEP_PACKAGE_IS_INCOMPLETE", workflow)

    def test_manifest_builder_fails_closed_without_leaving_a_published_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.create_valid_source_dataset(root)
            # The shared fixture writes a placeholder PASS manifest for validator tests.
            # Exercise the write-once builder from a clean output directory instead.
            (root / "dataset_manifest.json").unlink()
            with self.assertRaises(ValueError):
                build_manifest(root)
            self.assertFalse((root / "dataset_manifest.json").exists())
            self.assertFalse((root / "dataset_manifest.sha256").exists())

    def test_manifest_builder_never_overwrites_an_existing_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.create_valid_source_dataset(root)
            manifest = root / "dataset_manifest.json"
            original = b'{"status":"PASS","immutable":true}\n'
            manifest.write_bytes(original)
            with self.assertRaisesRegex(FileExistsError, "write-once"):
                build_manifest(root)
            self.assertEqual(manifest.read_bytes(), original)

    def test_independent_manifest_verifier_rejects_tampered_manifest_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = root / "dataset_manifest.json"
            manifest.write_text('{"status":"PASS","immutable":true}\n', encoding="utf-8")
            (root / "dataset_manifest.sha256").write_text("0" * 64 + "\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                verify_manifest(root)

    def test_rejects_unreviewed_or_falsely_executed_records(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            record = {
                "schema_version": SCHEMA,
                "record_id": "bad",
                "evidence_class": "native_execution_trace",
                "native_execution_claim": True,
            }
            with self.assertRaises(ValueError):
                validate_record(record, root)


class Phase3ReviewQueueSafeguardTests(unittest.TestCase):
    def test_amatect_farmhouse_candidate_cannot_be_promoted_without_review_and_licence_clearance(self):
        candidate_path = (
            TEST_ROOT / "training" / "nextai" / "operator_phase3" / "review_queue"
            / "AMATECT_FARMHOUSE_V001_FOUR_HOST_ARCHITECTURE_REVIEW.v1.json"
        )
        candidate = json.loads(candidate_path.read_text(encoding="utf-8"))

        self.assertEqual(
            candidate["status"],
            "DRAFT_FOR_HUMAN_VISUAL_COORDINATE_AND_HOST_PLAN_REVIEW_NOT_TRAINING_ELIGIBLE",
        )
        self.assertEqual(candidate["evidence_class"], "planning_supervision_candidate")
        self.assertFalse(candidate["native_execution_claim"])
        self.assertFalse(candidate["positive_training_eligible"])
        self.assertFalse(candidate["admission"]["admitted_to_train_validation_test"])
        self.assertEqual(candidate["reviewer"]["status"], "NOT_REVIEWED")
        self.assertEqual(candidate["proposed_scope"]["vector_geometry"]["dimension_audit"]["sheets"]["A1.2"]["dimension_entity_count"], 59)
        self.assertEqual(candidate["proposed_scope"]["vector_geometry"]["dimension_audit"]["sheets"]["A1.3"]["dimension_entity_count"], 55)
        self.assertEqual(candidate["reference_group"]["source_pdf_sha256"],
                         "5d3c5552f4fc5710e1bef0b92c6c5f35f460da47b22e7a80e9e4183b56dbfdbf")
        self.assertEqual(candidate["reference_group"]["source_pdf_sha1"],
                         "bea8a1911b9cebffadaebee5c603dfa360a41ece")
        self.assertEqual(candidate["reference_group"]["source_license"], "CC BY-SA 3.0")
        self.assertEqual(
            candidate["reference_group"]["license_compatibility_status"],
            "PROJECT_OWNER_CONDITIONALLY_APPROVED_PRIVATE_TRAINING_USE_CC_BY_SA_3_0",
        )
        self.assertEqual(
            {item["host"] for item in candidate["host_plans"]},
            {"autocad", "revit", "freecad", "bimcraft"},
        )
        self.assertEqual(
            [item["sheet"] for item in candidate["reference_group"]["source_images"]],
            ["A1.2", "A1.3", "A3.0", "A3.2", "A4.0"],
        )
        self.assertIn(
            { "sheet": "A3.0", "text": "+10'-0\"", "meaning": "second-floor finish elevation; 10 ft above first-floor finish", "status": "visible_level_elevation" },
            candidate["proposed_scope"]["confirmed_dimension_text"],
        )
        self.assertIn(
            { "sheet": "A4.0", "text": "10\" TYP", "meaning": "typical stair tread depth", "status": "visible_stair_detail_annotation" },
            candidate["proposed_scope"]["confirmed_dimension_text"],
        )
        for image in candidate["reference_group"]["source_images"]:
            self.assertRegex(image["sha256"], r"^[0-9a-f]{64}$")
        for host_plan in candidate["host_plans"]:
            self.assertEqual(host_plan["proposed_actions"], [])
            self.assertTrue(host_plan["plan_status"].startswith("STOPPED_PENDING_"))
            inspection = host_plan["non_mutating_preflight"]
            self.assertIn("read_only", inspection.get("discovery_sequence", [{}])[0] if host_plan["host"] == "bimcraft" else inspection)
            if host_plan["host"] == "bimcraft":
                self.assertEqual(
                    [item["tool_id"] for item in inspection["discovery_sequence"]],
                    ["bimcraft.desktop_context", "bimcraft.inspect_model", "bimcraft.list_commands"],
                )
                self.assertTrue(all(item["read_only"] and item["arguments"] == {} for item in inspection["discovery_sequence"]))
                self.assertTrue(inspection["schema_hash_status"].startswith("CAPTURE_FROM_LIVE_"))
            else:
                self.assertTrue(inspection["read_only"])
                self.assertEqual(inspection["arguments"], {})
                self.assertEqual(inspection["input_schema"], {
                    "type": "object", "properties": {}, "additionalProperties": False
                })
                self.assertTrue(inspection["schema_hash_status"].startswith("CAPTURE_FROM_LIVE_"))
            self.assertEqual(inspection["mutation"], "NONE")
        self.assertEqual(candidate["reviewer"]["status"], "NOT_REVIEWED")
        self.assertFalse(candidate["reviewer"]["approval_claimed"])
        self.assertFalse(candidate["admission"]["positive_training_eligible"])
        self.assertFalse(candidate["admission"]["admitted_to_train_validation_test"])
        source_cad = candidate["reference_group"]["source_cad"]
        self.assertEqual(
            source_cad["dwg_sha256"],
            "a8a06a5aebf91fd79398b505d299f8becd9e5deee9832603bd813dfc6bd6ab43",
        )
        self.assertEqual(
            source_cad["conversion"]["dxf_sha256"],
            "ed9fd441c86ba971dd006d77dc92e2168f2cb1ca152d9bd24d76216e813357bf",
        )
        self.assertEqual(
            [item["entities"] for item in source_cad["vector_audit"]["sheets"]],
            [553, 477],
        )
        self.assertEqual(
            source_cad["vector_audit"]["sha256"],
            "20b12f9413c9b408e913e5898872a41fd7dbd178f5bc9b0872b0fb4207a43c13",
        )
        self.assertEqual(
            source_cad["vector_audit"]["sheets"][0]["hatches"],
            1,
        )
        self.assertEqual(
            source_cad["vector_audit"]["sheets"][1]["ellipses"],
            1,
        )
        self.assertEqual(source_cad["vector_audit"]["bytes"], 1031803)
        self.assertEqual(
            source_cad["vector_audit"]["proposed_local_footprint_mm"],
            {"width": 9753.6, "depth": 4876.8},
        )
        self.assertEqual(
            source_cad["vector_audit"]["origin_approval_status"],
            "PROPOSED_NOT_HUMAN_APPROVED",
        )
        self.assertEqual(
            source_cad["vector_audit"]["semantic_classification_status"],
            "UNMAPPED_VECTOR_PRIMITIVES",
        )
        self.assertTrue(candidate["admission"]["positive_training_eligible"] is False)




if __name__ == "__main__":
    unittest.main()
