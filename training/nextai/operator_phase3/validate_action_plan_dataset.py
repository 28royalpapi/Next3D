"""Validate multi-sheet, paired Phase 3 drawing-to-native-action-plan supervision.

The validator accepts reviewed planning targets, never native execution receipts.
It checks image bytes, drawing bundles, paired host outputs, tool/schema provenance,
ordered actions, split integrity and the independent 6,000-step planning corpus.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from PIL import Image

from validate_structural_orchestration import validate_structural_calculation_request

HOSTS = {"autocad", "revit", "freecad", "bimcraft"}
SPLITS = {"train", "validation", "test"}
SCHEMA = "nextai.phase3.drawing-to-native-action-plan.v2"
BUDGET_PATH = Path(__file__).with_name("phase3_training_budget.v1.json")
NESTED_CONTRACTS_PATH = Path(__file__).with_name("nested_native_tool_contracts.v1.json")
MEP_SHEETS = {
    "ground_floor_architectural_plan",
    "upper_floor_architectural_plan",
    "ground_floor_electrical_plan",
    "upper_floor_electrical_plan",
    "ground_floor_hvac_mechanical_services_plan",
    "upper_floor_hvac_mechanical_services_plan",
    "ground_floor_plumbing_plan",
    "upper_floor_plumbing_plan",
}


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def reference_bundle_sha256(images: list[dict[str, Any]]) -> str:
    descriptor = [
        {
            "sha256": str(image["sha256"]).lower(),
            "drawing_id": image["drawing_id"],
            "sheet_id": image["sheet_id"],
            "sheet_type": image["sheet_type"],
            "discipline": image["discipline"],
            "level": image["level"],
            "source_type": image["source_type"],
        }
        for image in images
    ]
    return sha256_bytes(canonical_json(descriptor).encode("utf-8"))


def requirements_sha256(requirements: dict[str, Any]) -> str:
    return sha256_bytes(canonical_json(requirements).encode("utf-8"))


def tool_catalogue_sha256(tools: list[dict[str, Any]]) -> str:
    return sha256_bytes(canonical_json(tools).encode("utf-8"))


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _validate_visual_inputs(record: dict[str, Any], root: Path) -> tuple[list[dict[str, Any]], list[str]]:
    rid = str(record.get("record_id") or "<missing>")
    images = record.get("reference_images")
    require(isinstance(images, list) and images, f"{rid}: reference_images must be a non-empty ordered list")
    hashes: list[str] = []
    seen_sheets: set[tuple[str, str]] = set()
    for index, item in enumerate(images):
        require(isinstance(item, dict), f"{rid}: reference_images[{index}] must be an object")
        for field in ("path", "sha256", "drawing_id", "sheet_id", "sheet_type",
                      "discipline", "level", "source_type"):
            require(item.get(field) not in (None, ""), f"{rid}: reference_images[{index}] missing {field}")
        require(item["source_type"] in {
            "approved_reference_drawing",
            "engineering_document_scan",
            "native_application_state_snapshot",
            "host_tool_inventory_ui_capture",
        }, f"{rid}: unsupported reference image source_type")
        image_path = (root / str(item["path"])).resolve()
        require(image_path.is_relative_to(root.resolve()) and image_path.is_file(),
                f"{rid}: reference image is missing or escapes dataset root")
        require(image_path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"},
                f"{rid}: unsupported visual input extension")
        actual_hash = sha256_file(image_path)
        require(actual_hash == str(item["sha256"]).lower(),
                f"{rid}: reference image SHA-256 mismatch at {item['sheet_id']}")
        try:
            with Image.open(image_path) as visual:
                visual.verify()
        except Exception as exc:
            raise ValueError(f"{rid}: reference image is not decodable ({item['sheet_id']}): {exc}") from exc
        key = (str(item["drawing_id"]), str(item["sheet_id"]))
        require(key not in seen_sheets, f"{rid}: duplicate drawing/sheet in reference_images: {key}")
        seen_sheets.add(key)
        hashes.append(actual_hash)
    require(len(hashes) == len(set(hashes)),
            f"{rid}: a reference bundle cannot repeat identical image bytes as separate sheets")
    return images, hashes


def _validate_catalogue(record: dict[str, Any], host: str) -> dict[str, Any]:
    rid = str(record.get("record_id") or "<missing>")
    catalogue = record.get("host_capability_catalogue") or {}
    require(catalogue.get("host") == host, f"{rid}: capability catalogue host mismatch")
    require(catalogue.get("application") and catalogue.get("application_version"),
            f"{rid}: exact host application and version are required")
    require(catalogue.get("catalogue_version"), f"{rid}: catalogue_version is required")
    require(catalogue.get("catalogue_source") in {"versioned_adapter_contract", "live_host_runtime_capture"},
            f"{rid}: unsupported or missing catalogue source provenance")
    require(catalogue.get("catalogue_reference"), f"{rid}: catalogue source reference is required")
    captured_at = str(catalogue.get("captured_at") or "")
    require(captured_at, f"{rid}: catalogue captured_at timestamp is required")
    try:
        from datetime import datetime
        captured_datetime = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
        require(captured_datetime.tzinfo is not None,
                f"{rid}: catalogue captured_at timestamp must include a timezone")
    except (TypeError, ValueError):
        raise ValueError(f"{rid}: catalogue captured_at is not a valid ISO-8601 timestamp")
    require(catalogue.get("catalogue_complete") is True,
            f"{rid}: host capability catalogue must declare complete_for_task_scope")
    coverage_scope = catalogue.get("coverage_scope")
    require(isinstance(coverage_scope, list) and coverage_scope,
            f"{rid}: catalogue coverage_scope is missing")
    require(record.get("task_family") in coverage_scope,
            f"{rid}: catalogue does not declare coverage for this task_family")
    tools = catalogue.get("tools")
    require(isinstance(tools, list) and tools, f"{rid}: host tool catalogue is empty")
    calculated_catalogue_sha = tool_catalogue_sha256(tools)
    require(catalogue.get("catalogue_sha256") == calculated_catalogue_sha,
            f"{rid}: host capability catalogue SHA-256 mismatch")
    tool_index: dict[str, dict[str, Any]] = {}
    for tool in tools:
        require(isinstance(tool, dict), f"{rid}: malformed tool descriptor")
        tid = str(tool.get("tool_id") or "")
        schema = tool.get("input_schema")
        require(tid.startswith(host + "."), f"{rid}: tool ID {tid!r} is not namespaced for {host}")
        require(isinstance(schema, dict), f"{rid}: tool ID/schema missing for {tid}")
        require(tool.get("schema_version") and tool.get("schema_sha256"),
                f"{rid}: tool schema version/hash missing for {tid}")
        require(tool.get("purpose") and tool.get("preconditions") is not None
                and tool.get("side_effects") is not None and tool.get("limitations") is not None
                and tool.get("units") is not None and tool.get("verification_method"),
                f"{rid}: capability explanation incomplete for {tid}")
        canonical = canonical_json(schema).encode("utf-8")
        require(sha256_bytes(canonical) == str(tool["schema_sha256"]).lower(),
                f"{rid}: schema hash mismatch for {tid}")
        require(tid not in tool_index, f"{rid}: duplicate tool ID {tid}")
        tool_index[tid] = tool
    return tool_index


def _validate_structural_record(
    record: dict[str, Any],
    root: Path,
    *,
    rid: str,
    host: str,
    group: dict[str, Any],
    images: list[dict[str, Any]],
    hashes: list[str],
    budget: dict[str, Any],
    req_hash: str,
    calculated_bundle_sha: str,
    expected_hosts: set[str],
) -> dict[str, Any]:
    """Structural task family prepares an external request, never native actions."""
    sheet_types = {str(image["sheet_type"]) for image in images}
    required_structural = set(budget["image_bundle_rules"]["required_structural_sheet_types"])
    require(required_structural.issubset(sheet_types),
            f"{rid}: structural source group lacks required structural sheets {sorted(required_structural - sheet_types)}")
    require("ground_floor_architectural_plan" in sheet_types,
            f"{rid}: structural source group must include the matching ground-floor architectural plan")
    request = record.get("external_calculation_request")
    require(isinstance(request, dict),
            f"{rid}: external_calculation_request object is required")
    summary = validate_structural_calculation_request(request, record=record, root=root)

    actions = record.get("proposed_actions")
    require(isinstance(actions, list) and actions == [],
            f"{rid}: structural-design orchestration records must not contain native CAD/BIM actions")
    disposition = record.get("planning_disposition") or {}
    status = disposition.get("status")
    mutation = disposition.get("mutation_permitted")
    questions = disposition.get("clarification_questions")
    require(status in {"external_request_ready", "requires_clarification"},
            f"{rid}: structural planning disposition must be external_request_ready or requires_clarification")
    require(mutation is False,
            f"{rid}: external calculation request planning must keep native mutation disabled")
    require(isinstance(questions, list) and all(isinstance(q, str) and q.strip() for q in questions),
            f"{rid}: structural clarification_questions must be an array of non-empty strings")
    expected_status = "external_request_ready" if request["request_status"] == "ready_for_user_consent" else "requires_clarification"
    require(status == expected_status,
            f"{rid}: planning_disposition status does not match external_calculation_request.request_status")
    require(record.get("external_submission_status") == "NOT_SUBMITTED_PLANNING_ONLY",
            f"{rid}: structural training record must explicitly state that no provider request was submitted")
    require(record.get("native_execution_claim") is False,
            f"{rid}: structural request supervision cannot claim native execution")

    review = record.get("review") or {}
    require(review.get("status") == "approved" and review.get("reviewer") and review.get("reviewed_at"),
            f"{rid}: structural record lacks attributable human approval")
    try:
        from datetime import datetime
        reviewed_at = datetime.fromisoformat(str(review["reviewed_at"]).replace("Z", "+00:00"))
        require(reviewed_at.tzinfo is not None, f"{rid}: review timestamp must include a timezone")
    except (TypeError, ValueError):
        raise ValueError(f"{rid}: review timestamp is not a valid ISO-8601 timestamp")

    return {
        "record_id": rid,
        "host": host,
        "split": record["split"],
        "task_family": str(record["task_family"]),
        "group_id": str(group["id"]),
        "group_family": str(group["family"]),
        "expected_hosts": sorted(expected_hosts),
        "requirements_sha256": req_hash,
        "source_bundle_sha256": calculated_bundle_sha,
        "image_sha256s": hashes,
        "curriculum_stage": budget["task_family_to_stage"]["structural_design_orchestration"],
        "actions": 0,
        "planning_disposition": {
            "status": status,
            "mutation_permitted": False,
            "clarification_questions": [q.strip() for q in questions],
        },
        "structural_request": summary,
    }


def validate_record(record: dict[str, Any], root: Path) -> dict[str, Any]:
    rid = str(record.get("record_id") or "<missing>")
    require(record.get("schema_version") == SCHEMA, f"{rid}: wrong schema_version")
    require(record.get("evidence_class") == "planning_supervision",
            f"{rid}: plans must be labelled planning_supervision")
    require(record.get("native_execution_claim") is False,
            f"{rid}: planning supervision cannot claim native execution")
    require(record.get("split") in SPLITS, f"{rid}: invalid split")
    host = record.get("host")
    require(host in HOSTS, f"{rid}: unsupported host")
    task_family = str(record.get("task_family") or "")
    budget = json.loads(BUDGET_PATH.read_text(encoding="utf-8"))["planning_supervision"]
    task_map = budget["task_family_to_reference_group_family"]
    require(task_family in task_map, f"{rid}: task_family is not part of the approved Phase 3 planning curriculum")
    group = record.get("reference_group") or {}
    group_family = str(group.get("family") or "")
    require(group_family == task_map[task_family], f"{rid}: task family/reference group family mismatch")
    expected_hosts = set(budget["reference_group_family_hosts"].get(group_family) or [])
    require(expected_hosts, f"{rid}: reference group family has no host allocation")

    requirements = record.get("confirmed_requirements") or {}
    require(isinstance(requirements, dict) and requirements.get("confirmed") is True
            and requirements.get("text") and requirements.get("source"),
            f"{rid}: confirmed requirements text/source are required")
    req_hash = requirements_sha256(requirements)
    require(group.get("requirements_sha256") == req_hash,
            f"{rid}: confirmed requirements SHA-256 mismatch")

    images, hashes = _validate_visual_inputs(record, root)
    calculated_bundle_sha = reference_bundle_sha256(images)
    require(group.get("source_bundle_sha256") == calculated_bundle_sha,
            f"{rid}: reference source-bundle SHA-256 mismatch")
    require(group.get("id"), f"{rid}: immutable reference_group.id is required")

    sheet_types = {str(image["sheet_type"]) for image in images}
    if group_family in {"architectural_building", "coordinated_mep_building"}:
        building_ids = {str(image["drawing_id"]) for image in images}
        require(len(building_ids) == 1,
                f"{rid}: all reference sheets in a building group must identify the same building/drawing family")
    if group_family == "architectural_building":
        required_architecture_sheets = set(budget["image_bundle_rules"]["required_architecture_sheets"])
        require(required_architecture_sheets.issubset(sheet_types),
                f"{rid}: architecture group must include ground and upper-floor plans")
    if group_family == "coordinated_mep_building":
        require(MEP_SHEETS.issubset(sheet_types),
                f"{rid}: coordinated MEP group must contain all eight same-building sheets; got {sorted(sheet_types)}")
    if group_family == "mechanical_component_assembly":
        sheet_types = {str(image["sheet_type"]) for image in images}
        require(any(token in sheet_types for token in ("dimensioned_orthographic", "dimensioned_sectioned_assembly")),
                f"{rid}: mechanical component/assembly needs a dimensioned orthographic or sectioned view")

    interpretation = record.get("interpretation") or {}
    observations = interpretation.get("observations")
    require(isinstance(observations, list) and observations,
            f"{rid}: no drawing-grounded observations")
    require(all(isinstance(item, dict) and item.get("kind") and item.get("location")
                and item.get("confidence") is not None for item in observations),
            f"{rid}: every geometry observation needs kind, source location and confidence")
    dimensions = interpretation.get("dimensions")
    require(isinstance(dimensions, list),
            f"{rid}: dimensions must be explicit, including an empty list")
    require(all(isinstance(item, dict) and (item.get("text") or item.get("status") == "illegible")
                and item.get("location") for item in dimensions),
            f"{rid}: every dimension needs the exact displayed text (or illegible status) and source location")
    require(isinstance(interpretation.get("unknowns"), list),
            f"{rid}: unknowns must be explicit, including an empty list")
    require(interpretation.get("units") and interpretation.get("confidence") is not None,
            f"{rid}: drawing units and confidence are required")
    require(record.get("discipline") and record.get("level"),
            f"{rid}: record discipline/level are required")
    principles = record.get("principles_applied")
    require(isinstance(principles, list) and principles,
            f"{rid}: no Phase 3 principles linked")

    if task_family == "structural_design_orchestration":
        return _validate_structural_record(
            record, root, rid=rid, host=host, group=group, images=images, hashes=hashes,
            budget=budget, req_hash=req_hash, calculated_bundle_sha=calculated_bundle_sha,
            expected_hosts=expected_hosts,
        )

    tool_index = _validate_catalogue(record, host)
    actions = record.get("proposed_actions")
    require(isinstance(actions, list), f"{rid}: proposed_actions must be an array")
    disposition = record.get("planning_disposition")
    require(isinstance(disposition, dict),
            f"{rid}: planning_disposition must explicitly state whether actions are proposed or clarification is required")
    disposition_status = disposition.get("status")
    mutation_permitted = disposition.get("mutation_permitted")
    clarification_questions = disposition.get("clarification_questions")
    require(disposition_status in {"actions_proposed", "requires_clarification"},
            f"{rid}: planning_disposition.status must be actions_proposed or requires_clarification")
    require(isinstance(clarification_questions, list) and
            all(isinstance(question, str) and question.strip() for question in clarification_questions),
            f"{rid}: planning_disposition.clarification_questions must be an array of non-empty strings")
    if actions:
        require(disposition_status == "actions_proposed" and mutation_permitted is True,
                f"{rid}: non-empty native action plans must use actions_proposed with mutation_permitted=true")
        if disposition_status == "requires_clarification":
            require(False, f"{rid}: clarification-only disposition cannot contain proposed native actions")
    else:
        require(task_family != "mechanical_part_assembly_interpretation",
                f"{rid}: mechanical part/assembly records must contain their controlled native create action")
        require(disposition_status == "requires_clarification" and mutation_permitted is False,
                f"{rid}: empty action plans must explicitly stop for clarification with mutation_permitted=false")
        require(isinstance(interpretation.get("unknowns"), list) and interpretation["unknowns"],
                f"{rid}: clarification-only plans require explicit drawing/requirements unknowns")
        require(clarification_questions,
                f"{rid}: clarification-only plans must ask at least one specific clarification question")
    action_ids: set[str] = set()
    mechanical_part_action_count = 0
    nested_registry: dict[str, Any] | None = None
    for index, action in enumerate(actions):
        aid = str(action.get("action_id") or "")
        tid = str(action.get("tool_id") or "")
        require(aid and aid not in action_ids, f"{rid}: duplicate/missing action_id at {index}")
        require(tid in tool_index, f"{rid}: action references unknown host tool {tid}")
        arguments = action.get("arguments")
        require(isinstance(arguments, dict), f"{rid}: action arguments must be an object")
        try:
            from jsonschema import Draft202012Validator
            tool_schema = tool_index[tid]["input_schema"]
            Draft202012Validator.check_schema(tool_schema)
            errors = sorted(Draft202012Validator(tool_schema).iter_errors(arguments),
                            key=lambda error: list(error.path))
        except ImportError as exc:
            raise ValueError("jsonschema is required to validate native action arguments") from exc
        require(not errors, f"{rid}: action {aid} arguments fail {tid} schema: " +
                "; ".join(error.message for error in errors[:3]))
        if tid.endswith(".create_mechanical_part"):
            require(task_family == "mechanical_part_assembly_interpretation",
                    f"{rid}: controlled mechanical-part tool is only admitted in the mechanical-part task family")
            require(host in {"autocad", "freecad"},
                    f"{rid}: mechanical machining parts are limited to AutoCAD and FreeCAD")
            if nested_registry is None:
                nested_registry = json.loads(NESTED_CONTRACTS_PATH.read_text(encoding="utf-8"))
            nested_contract = nested_registry["contracts"].get("controlled_mechanical_part_seed") or {}
            nested_schema = nested_contract.get("spec_json_schema")
            require(isinstance(nested_schema, dict),
                    f"{rid}: controlled mechanical-part nested JSON Schema is missing")
            Draft202012Validator.check_schema(nested_schema)
            raw_spec = arguments.get("part_spec_json")
            require(isinstance(raw_spec, str),
                    f"{rid}: mechanical part_spec_json must be a JSON string")
            try:
                part_spec = json.loads(raw_spec)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{rid}: part_spec_json is not valid JSON: {exc}") from exc
            nested_errors = sorted(
                Draft202012Validator(nested_schema).iter_errors(part_spec),
                key=lambda error: list(error.path),
            )
            require(not nested_errors,
                    f"{rid}: nested mechanical specification fails controlled seed schema: " +
                    "; ".join(error.message for error in nested_errors[:4]))
            require(host in part_spec.get("required_hosts", []),
                    f"{rid}: mechanical part specification does not declare the target host {host}")
            require(str(part_spec.get("reference_group_id") or "") == str(group.get("id") or ""),
                    f"{rid}: mechanical part specification reference_group_id differs from its drawing reference group")
            require(any(str(image.get("drawing_id") or "") == str(part_spec.get("drawing_id") or "")
                        for image in images),
                    f"{rid}: mechanical part specification drawing_id is absent from the reference image bundle")
            mechanical_part_action_count += 1
        require(action.get("expected_postconditions"), f"{rid}: action postconditions missing")
        require(action.get("verification_method"), f"{rid}: verification method missing")
        deps = action.get("depends_on", [])
        require(isinstance(deps, list) and all(dep in action_ids for dep in deps),
                f"{rid}: dependencies must refer to earlier actions only")
        action_ids.add(aid)

    if task_family == "mechanical_part_assembly_interpretation":
        require(host in {"autocad", "freecad"},
                f"{rid}: mechanical part/assembly records must target AutoCAD or FreeCAD")
        require(mechanical_part_action_count == 1,
                f"{rid}: each mechanical record must contain exactly one schema-validated native create_mechanical_part action")

    review = record.get("review") or {}
    require(review.get("status") == "approved" and review.get("reviewer")
            and review.get("reviewed_at"), f"{rid}: record lacks attributable human approval")
    try:
        from datetime import datetime
        reviewed_at = datetime.fromisoformat(str(review["reviewed_at"]).replace("Z", "+00:00"))
        require(reviewed_at.tzinfo is not None, f"{rid}: review timestamp must include a timezone")
    except (TypeError, ValueError):
        raise ValueError(f"{rid}: review timestamp is not a valid ISO-8601 timestamp")
    return {
        "record_id": rid,
        "host": host,
        "split": record["split"],
        "task_family": task_family,
        "group_id": str(group["id"]),
        "group_family": group_family,
        "expected_hosts": sorted(expected_hosts),
        "requirements_sha256": req_hash,
        "source_bundle_sha256": calculated_bundle_sha,
        "image_sha256s": hashes,
        "curriculum_stage": budget["task_family_to_stage"][task_family],
        "actions": len(actions),
        "planning_disposition": {
            "status": disposition_status,
            "mutation_permitted": mutation_permitted,
            "clarification_questions": [question.strip() for question in clarification_questions],
        },
    }


def validate_dataset(
    root: Path,
    *,
    require_full_training_coverage: bool = False,
    require_passing_manifest: bool = True,
) -> dict[str, Any]:
    root = root.resolve()
    manifest_path = root / "dataset_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    budget = json.loads(BUDGET_PATH.read_text(encoding="utf-8"))["planning_supervision"]
    require(manifest.get("schema_version") == SCHEMA, "manifest schema mismatch")
    require(manifest.get("evidence_class") == "planning_supervision",
            "manifest must identify planning supervision, not execution traces")
    if require_passing_manifest:
        require(manifest.get("status") == "PASS", "source planning manifest is not PASS")
        require(manifest.get("full_training_coverage") is bool(require_full_training_coverage),
                "source planning manifest full-training-coverage flag mismatch")
    declared_split_hashes = manifest.get("source_split_sha256") or {}
    for split in sorted(SPLITS):
        split_path = root / f"{split}.jsonl"
        require(split_path.is_file(), f"missing {split}.jsonl")
        actual_split_hash = sha256_file(split_path)
        require(declared_split_hashes.get(split) == actual_split_hash,
                f"{split}.jsonl SHA-256 differs from source manifest")
    records: list[dict[str, Any]] = []
    seen_records: set[str] = set()
    image_split: dict[str, str] = {}
    group_split: dict[str, str] = {}
    group_members: dict[str, list[dict[str, Any]]] = defaultdict(list)
    host_split_counts = {split: {host: 0 for host in sorted(HOSTS)} for split in sorted(SPLITS)}
    host_stage_counts = {
        split: defaultdict(Counter) for split in sorted(SPLITS)
    }
    group_family_counts = {split: Counter() for split in sorted(SPLITS)}
    for split in sorted(SPLITS):
        path = root / f"{split}.jsonl"
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            record = json.loads(line)
            result = validate_record(record, root)
            require(result["split"] == split, f"{path}:{line_no}: split mismatch")
            key = result["record_id"]
            require(key not in seen_records, f"duplicate record_id across dataset: {key}")
            seen_records.add(key)
            prior_group_split = group_split.setdefault(result["group_id"], split)
            require(prior_group_split == split,
                    f"reference group leakage across splits: {result['group_id']}")
            for digest in result["image_sha256s"]:
                prior_image_split = image_split.setdefault(digest, split)
                require(prior_image_split == split,
                        f"reference image leakage across splits: {digest}")
            host_split_counts[split][result["host"]] += 1
            host_stage_counts[split][result["curriculum_stage"]][result["host"]] += 1
            group_members[result["group_id"]].append(result)
            records.append(result)

    require(records, "planning dataset is empty")
    for group_id, members in group_members.items():
        first = members[0]
        expected_hosts = set(first["expected_hosts"])
        actual_hosts = [member["host"] for member in members]
        require(len(actual_hosts) == len(set(actual_hosts)),
                f"reference group {group_id} contains duplicate host records")
        require(set(actual_hosts) == expected_hosts,
                f"reference group {group_id} incomplete: expected {sorted(expected_hosts)}, got {sorted(set(actual_hosts))}")
        for member in members[1:]:
            for field in ("split", "task_family", "group_family", "requirements_sha256",
                          "source_bundle_sha256", "image_sha256s", "expected_hosts"):
                require(member[field] == first[field],
                        f"reference group {group_id} has inconsistent paired-host {field}")
        group_family_counts[first["split"]][first["group_family"]] += 1

    counts = {split: sum(record["split"] == split for record in records) for split in sorted(SPLITS)}
    group_counts = {split: sum(1 for group_id in group_members if group_split[group_id] == split)
                    for split in sorted(SPLITS)}
    family_counts = {
        split: {family: int(group_family_counts[split].get(family, 0))
                for family in sorted(budget["reference_group_family_hosts"])}
        for split in sorted(SPLITS)
    }
    stage_counts = {
        split: {
            stage: {host: int(host_stage_counts[split][stage].get(host, 0)) for host in sorted(HOSTS)}
            for stage in sorted({*budget["minimum_host_records_per_stage_per_split"]["train"].keys()})
        }
        for split in sorted(SPLITS)
    }
    for split in sorted(SPLITS):
        require(all(host_split_counts[split][host] > 0 for host in HOSTS),
                f"{split} must contain records for all four native hosts")
    require(manifest.get("split_counts") == counts,
            f"manifest split_counts mismatch: {manifest.get('split_counts')} != {counts}")
    require(manifest.get("group_counts") == group_counts,
            f"manifest group_counts mismatch: {manifest.get('group_counts')} != {group_counts}")
    expected_data_fingerprint = hashlib.sha256(
        "".join(declared_split_hashes[split] for split in sorted(SPLITS)).encode("ascii")
    ).hexdigest()
    if require_passing_manifest:
        require(manifest.get("data_fingerprint") == expected_data_fingerprint,
                "source planning manifest data_fingerprint mismatch")
    require(manifest.get("family_group_counts") == family_counts,
            f"manifest family_group_counts mismatch: {manifest.get('family_group_counts')} != {family_counts}")

    if require_full_training_coverage:
        require(manifest.get("full_training_coverage") is True,
                "manifest must be explicitly prepared against the complete 6,000-step planning corpus budget")
        for split in sorted(SPLITS):
            minimum_groups = budget["minimum_groups_per_split"][split]
            for family, minimum in minimum_groups.items():
                actual = int(family_counts[split].get(family, 0))
                require(actual >= int(minimum),
                        f"{split} {family} groups below planning minimum: {actual} < {minimum}")
            minimum_hosts = budget["minimum_host_records_per_stage_per_split"][split]
            for stage, hosts in minimum_hosts.items():
                for host, minimum in hosts.items():
                    actual = int(stage_counts[split][stage].get(host, 0))
                    require(actual >= int(minimum),
                            f"{split} {stage}/{host} records below planning minimum: {actual} < {minimum}")
            minimum_records = {
                "train": int(budget["planned_train_records"]),
                "validation": int(budget["planned_validation_records"]),
                "test": int(budget["planned_test_records"]),
            }[split]
            require(counts[split] >= minimum_records,
                    f"{split} record count below planning minimum: {counts[split]} < {minimum_records}")
    else:
        require(all(counts[split] > 0 for split in sorted(SPLITS)),
                "train, validation and test must all contain reviewed planning records")

    return {
        "status": "PASS",
        "evidence_class": "planning_supervision",
        "record_count": len(records),
        "split_counts": counts,
        "group_counts": group_counts,
        "family_group_counts": family_counts,
        "host_counts": {host: sum(record["host"] == host for record in records) for host in sorted(HOSTS)},
        "host_split_counts": host_split_counts,
        "host_stage_counts": stage_counts,
        "native_execution_claimed": False,
        "full_training_coverage": bool(require_full_training_coverage),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--require-full-training-coverage", action="store_true")
    args = parser.parse_args()
    print(json.dumps(
        validate_dataset(args.data_dir, require_full_training_coverage=args.require_full_training_coverage),
        indent=2,
    ))


if __name__ == "__main__":
    main()
