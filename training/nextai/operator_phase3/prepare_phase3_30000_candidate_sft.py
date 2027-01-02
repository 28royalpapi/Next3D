#!/usr/bin/env python3
"""Build a separate 30k-candidate multimodal SFT package from a full immutable corpus.

This converter does not alter the 6k planning converter or train/submit a model.
It accepts only a complete candidate dataset whose write-once manifest revalidates.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from validate_phase3_30000_candidate_dataset import (
    MANIFEST_SCHEMA_PATH as SOURCE_MANIFEST_SCHEMA,
    RECORD_SCHEMA_PATH as SOURCE_RECORD_SCHEMA,
    SPLITS,
    canonical_json,
    sha256_file,
    verify_candidate_manifest,
)

HERE = Path(__file__).resolve().parent
CANDIDATE_PATH = HERE / "phase3_training_30000_candidate.v1.json"
OUTPUT_MANIFEST_SCHEMA = HERE / "phase3_training_30000_candidate_sft_manifest.v1.schema.json"
NESTED_CONTRACTS_PATH = HERE / "nested_native_tool_contracts.v1.json"
CODE_PROFILE_REGISTRY_PATH = HERE / "engineering_discipline_code_profiles.v1.json"

HOSTS = ("autocad", "revit", "freecad", "bimcraft")
FAMILIES = (
    "tool_capability_grounding",
    "architectural_building",
    "architectural_edit_building",
    "structural_calculation_request_building",
    "structural_detailing_building",
    "electrical_building",
    "plumbing_building",
    "coordinated_mep_building",
    "mechanical_component_assembly",
    "edit_recovery_planning",
    "integrated_operator_planning",
)
FAMILY_STAGE = {
    "tool_capability_grounding": "live_workspace_and_native_tool_grounding",
    "architectural_building": "architectural_drawing_interpretation_and_reconstruction",
    "architectural_edit_building": "architectural_existing_model_editing_and_preservation",
    "structural_calculation_request_building": "structural_design_orchestration_and_detailing",
    "structural_detailing_building": "structural_design_orchestration_and_detailing",
    "electrical_building": "electrical_design_drawing_and_native_action_planning",
    "plumbing_building": "plumbing_water_supply_and_drainage_drawing",
    "coordinated_mep_building": "hvac_mechanical_services_and_coordinated_mep",
    "mechanical_component_assembly": "dimensioned_mechanical_parts_and_assemblies",
    "edit_recovery_planning": "native_edit_undo_recovery_and_persistence",
    "integrated_operator_planning": "integrated_end_to_end_engineering_operator_tasks",
}


def _fail(message: str) -> None:
    raise ValueError(message)


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        _fail(str(path) + " must contain a JSON object")
    return value


def _image_destination(output_root: Path, digest: str, source_path: Path) -> Path:
    extension = source_path.suffix.lower()
    if extension not in {".png", ".jpg", ".jpeg", ".webp"}:
        _fail("unsupported multimodal asset extension: " + extension)
    return output_root / "images" / digest[:2] / (digest + extension)


def _copy_asset(
    *,
    source_root: Path,
    output_root: Path,
    relative_path: str,
    expected_sha256: str,
    copied: dict[str, str],
) -> str:
    source = (source_root / relative_path).resolve()
    try:
        source.relative_to(source_root.resolve())
    except ValueError:
        _fail("candidate image path escapes dataset root: " + relative_path)
    if not source.is_file() or sha256_file(source) != expected_sha256:
        _fail("candidate image is missing or its SHA-256 changed: " + relative_path)
    if expected_sha256 in copied:
        return copied[expected_sha256]
    destination = _image_destination(output_root, expected_sha256, source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        _fail("unexpected pre-existing SFT image destination: " + str(destination))
    shutil.copy2(source, destination)
    if sha256_file(destination) != expected_sha256:
        destination.unlink(missing_ok=True)
        _fail("copied SFT image SHA-256 changed: " + relative_path)
    relative_destination = destination.relative_to(output_root).as_posix()
    copied[expected_sha256] = relative_destination
    return relative_destination


def _ordered_images(
    record: dict[str, Any],
    source_root: Path,
    output_root: Path,
    copied: dict[str, str],
) -> tuple[list[str], list[dict[str, Any]]]:
    refs: list[str] = []
    metadata: list[dict[str, Any]] = []
    for index, item in enumerate(record["reference_images"], 1):
        ref = _copy_asset(
            source_root=source_root,
            output_root=output_root,
            relative_path=item["path"],
            expected_sha256=item["sha256"],
            copied=copied,
        )
        refs.append(ref)
        metadata.append({
            "order": len(refs),
            "role": "reference_drawing_sheet",
            "sha256": item["sha256"],
            "path": ref,
            "drawing_id": item["drawing_id"],
            "sheet_id": item["sheet_id"],
            "sheet_type": item["sheet_type"],
            "discipline": item["discipline"],
            "level": item["level"],
        })
    observation = record.get("host_ui_observation")
    if observation:
        ref = _copy_asset(
            source_root=source_root,
            output_root=output_root,
            relative_path=observation["path"],
            expected_sha256=observation["sha256"],
            copied=copied,
        )
        refs.append(ref)
        metadata.append({
            "order": len(refs),
            "role": "host_specific_ui_observation",
            "sha256": observation["sha256"],
            "path": ref,
            "host": observation["host"],
            "application_version": observation["application_version"],
            "snapshot_kind": observation["snapshot_kind"],
            "captured_at": observation["captured_at"],
        })
    if not refs:
        _fail(record["record_id"] + ": SFT record has no image payload")
    return refs, metadata


def _nested_contracts_for_record(record: dict[str, Any]) -> dict[str, Any]:
    registry = _read_json(NESTED_CONTRACTS_PATH)
    family = record["task_family"]
    selected: list[str] = []
    if family in {"architectural_building", "architectural_edit_building"}:
        selected = ["single_floor_plan", "multi_storey_building"]
    elif family == "coordinated_mep_building":
        selected = ["single_floor_plan", "multi_storey_building", "mep_drawing_scope"]
    elif family == "integrated_operator_planning":
        selected = ["single_floor_plan", "multi_storey_building", "mep_drawing_scope"]
    elif family == "mechanical_component_assembly":
        selected = ["controlled_mechanical_part_seed"]
    return {
        "registry_schema_version": registry["schema_version"],
        "registry_sha256": sha256_file(NESTED_CONTRACTS_PATH),
        "contracts": {key: registry["contracts"][key] for key in selected},
    }


def build_candidate_prompt(record: dict[str, Any]) -> str:
    family = record["task_family"]
    host = record["host"]
    images = [
        {
            "order": index,
            "role": "reference_drawing_sheet",
            "drawing_id": image["drawing_id"],
            "sheet_id": image["sheet_id"],
            "sheet_type": image["sheet_type"],
            "discipline": image["discipline"],
            "level": image["level"],
            "sha256": image["sha256"],
        }
        for index, image in enumerate(record["reference_images"], 1)
    ]
    observation = record.get("host_ui_observation")
    if observation:
        images.append({
            "order": len(images) + 1,
            "role": "host_specific_ui_observation",
            "host": observation["host"],
            "application_version": observation["application_version"],
            "snapshot_kind": observation["snapshot_kind"],
            "sha256": observation["sha256"],
        })
    catalogue = record["host_capability_catalogue"]
    rights = record["source_rights"]
    nested = _nested_contracts_for_record(record)
    code_registry = _read_json(CODE_PROFILE_REGISTRY_PATH)
    blocks = [
        "You are NextAI, the native CAD/BIM engineering operator's planning system.",
        "This is a multimodal Phase 3 planning-supervision example, not an execution trace. You must not claim that a native operation ran, create invented object IDs, fabricate an application receipt, or treat a proposal as saved geometry.",
        f"Target native host: {host}",
        f"Host application/version: {catalogue['application']} {catalogue['application_version']}",
        f"Task family: {family}",
        f"Training curriculum stage: {FAMILY_STAGE[family]}",
        f"Reference group: {record['reference_group']['id']}",
        f"Shared source bundle SHA-256: {record['reference_group']['source_bundle_sha256']}",
        f"Confirmed-requirements SHA-256: {record['reference_group']['requirements_sha256']}",
        "Image payload order (reference drawing bytes are identical across required paired hosts; the host UI observation is separately captured for this exact application/version):",
        json.dumps(images, ensure_ascii=False, indent=2),
        "Confirmed task requirements:",
        json.dumps(record["confirmed_requirements"], ensure_ascii=False, indent=2),
        "Source-grounded interpretation, dimensions, uncertainties and assumptions:",
        json.dumps(record["interpretation"], ensure_ascii=False, indent=2),
        "Engineering/operator principles:",
        json.dumps(record["principles_applied"], ensure_ascii=False, indent=2),
        "Exact live native capability catalogue. Use only these tool IDs and their exact schemas, units, preconditions and limitations:",
        json.dumps(catalogue, ensure_ascii=False, indent=2),
        "Family-specific source evidence and task inventory:",
        json.dumps(record["family_payload"], ensure_ascii=False, indent=2),
        "Project-selected discipline code basis. Do not substitute a remembered or universal code edition:",
        json.dumps(record.get("discipline_code_basis"), ensure_ascii=False, indent=2),
        "Code-profile registry rules and jurisdiction/discipline scope:",
        json.dumps(code_registry, ensure_ascii=False, indent=2),
        "Relevant nested native drawing/MEP/mechanical-part contracts and host-specific limits:",
        json.dumps(nested, ensure_ascii=False, indent=2),
        "Source-use provenance (already reviewed for this record; do not infer additional usage rights):",
        json.dumps({
            "source_reference": rights["source_reference"],
            "license_name": rights["license_name"],
            "terms_reference": rights["terms_reference"],
            "source_sha256": rights["source_sha256"],
            "training_use_authorized": rights["training_use_authorized"],
            "covered_asset_sha256s": rights["covered_asset_sha256s"],
            "conditions": rights["conditions"],
        }, ensure_ascii=False, indent=2),
    ]
    if family in {"structural_calculation_request_building", "structural_detailing_building"}:
        blocks.extend([
            "Structural source rules: determine occupied level count as upper storeys + ground. A bungalow has zero upper storeys and must not gain an intermediate suspended slab; a ceiling is not a slab. Each upper occupied floor needs its source-confirmed suspended slab or explicit alternative system. Identify the actual roof system separately.",
            "Recognise slabs, beams, columns, foundations, stairs, structural walls, braces, cantilevers and load paths only from source evidence. Cantilevers require source-identified restraint/support/backspan and external anchorage, bending, shear and serviceability checks.",
            "Do not perform numerical structural design. Do not invent bar sizes, quantities, spacing, loads, soil values or material properties. The selected external model performs calculations; a qualified independent engineer reviews the exact result. You do not approve yourself.",
            "Structural request records remain unsubmitted with consent not granted. Structural detailing records must bind to a separate exact-request user authorization/transmission receipt, raw provider response, normalized result, and independent engineer review. A native drawing plan is only a proposal and cannot authorize native mutation.",
        ])
        request = record["external_calculation_request"]
        source_context = {
            "project_context": request["project_context"],
            "source_model_context": request["source_model_context"],
            "element_inventory": request["element_inventory"],
            "slab_schedule": request["slab_schedule"],
            "roof_system": request["roof_system"],
            "design_basis": request["design_basis"],
            "load_basis": request["load_basis"],
            "site_context": request["site_context"],
            "requested_calculation_scope": request["requested_calculations"],
        }
        blocks.extend([
            "Source-derived structural context and member inventory (these are inputs to the request/plan, not numerical solver outputs):",
            json.dumps(source_context, ensure_ascii=False, indent=2),
            "Structural request schema, including exact fields, role distinctions and units:",
            json.dumps(_read_json(HERE / "structural_calculation_request.v3.schema.json"), ensure_ascii=False, indent=2),
        ])
        if family == "structural_calculation_request_building":
            blocks.extend([
                "Produce the source-backed external-calculation request from the supplied project context and drawings. Preserve all member IDs and unknowns. Do not include a calculation result or transmission receipt. The consent state must remain not_granted.",
            ])
        else:
            blocks.extend([
                "Exact user-authorised transmission receipt:",
                json.dumps(record["transmission_receipt"], ensure_ascii=False, indent=2),
                "Exact external model result, including every member check, reinforcement group, quantity, bar mark and BBS entry:",
                json.dumps(record["external_calculation_result"], ensure_ascii=False, indent=2),
                "Structural result schema:",
                json.dumps(_read_json(HERE / "structural_calculation_result.v2.schema.json"), ensure_ascii=False, indent=2),
                "Transmission receipt schema:",
                json.dumps(_read_json(HERE / "structural_calculation_transmission_receipt.v1.schema.json"), ensure_ascii=False, indent=2),
                "Native drawing-plan schema. Return only a proposal that binds to the exact live host tools and reviewed operation mapping:",
                json.dumps(_read_json(HERE / "structural_native_drawing_plan.v1.schema.json"), ensure_ascii=False, indent=2),
                "The external result has already received independent engineer review. Use the reviewed member data without changing values or omitting bars/sheets. Do not perform native execution.",
            ])
    if family in {"electrical_building", "plumbing_building", "coordinated_mep_building"}:
        blocks.extend([
            "Do not guess electrical ratings, circuit loading, cable sizes, water pipe sizes or drainage slopes. Use values only where source-confirmed with units and provenance; otherwise ask a specific clarification question and stop dependent action planning.",
            "Verify system connectivity and component endpoints. Do not call disconnected diagram symbols a connected native service system. Coordinated MEP must preserve levels, risers, shafts, openings, access clearances and clash status.",
        ])
    if family == "architectural_building":
        blocks.append("Distinguish door from window using source symbol, annotation, native category, wall host and opening geometry. Preserve room adjacency, walls, levels and hosted opening topology.")
    if family == "architectural_edit_building":
        blocks.append("Edit the identified existing native object. For window resizing or door movement, preserve every explicitly listed unaffected element, identity and relationship. Do not redraw the whole plan to hide a local edit.")
    if family == "mechanical_component_assembly":
        blocks.append("Mechanical part/assembly machining geometry is in AutoCAD and FreeCAD only. Use supplied dimensions, datums, holes, slots, radii, chamfers, fillets, sections and tolerances; do not invent material or fit data.")
    blocks.extend([
        "Return one structured JSON answer matching the source record's family and the exact host. If any critical input is missing or uncertain, request clarification and return no dependent native actions.",
        "A human-reviewed example is training ground truth for planning only. It does not certify engineering correctness or native application acceptance.",
    ])
    return "\n\n".join(blocks)


def build_candidate_completion(record: dict[str, Any]) -> str:
    family = record["task_family"]
    if family == "structural_calculation_request_building":
        payload = {
            "host": record["host"],
            "task_family": family,
            "reference_group_id": record["reference_group"]["id"],
            "interpretation_summary": record["interpretation"],
            "discipline_code_basis": record["discipline_code_basis"],
            "external_calculation_request": record["external_calculation_request"],
            "planning_disposition": record["planning_disposition"],
            "clarifications_required": record["interpretation"]["unknowns"],
            "proposed_actions": [],
            "external_submission_status": "NOT_SUBMITTED_PLANNING_ONLY",
            "data_sharing_consent": "NOT_GRANTED",
            "native_mutation_permitted": False,
            "numerical_design_values_generated": False,
            "execution_status": "NOT_EXECUTED_PLANNING_ONLY",
        }
    elif family == "structural_detailing_building":
        payload = {
            "host": record["host"],
            "task_family": family,
            "reference_group_id": record["reference_group"]["id"],
            "external_calculation_request": record["external_calculation_request"],
            "transmission_receipt": record["transmission_receipt"],
            "external_calculation_result": record["external_calculation_result"],
            "structural_native_drawing_plan": record["structural_native_drawing_plan"],
            "planning_disposition": record["planning_disposition"],
            "proposed_actions": [],
            "external_submission_status": "PROVIDER_RESPONSE_RECEIVED_USER_AUTHORIZED",
            "engineering_review_status": "INDEPENDENT_HASH_BOUND_APPROVAL_PRESENT",
            "native_mutation_permitted": False,
            "native_execution_authorized": False,
            "numerical_design_values_generated_locally": False,
            "execution_status": "DRAWING_PLAN_PROPOSAL_ONLY_NOT_EXECUTED",
        }
    else:
        payload = {
            "host": record["host"],
            "task_family": family,
            "reference_group_id": record["reference_group"]["id"],
            "interpretation_summary": record["interpretation"],
            "discipline_code_basis": record.get("discipline_code_basis"),
            "planning_disposition": record["planning_disposition"],
            "clarifications_required": record["interpretation"]["unknowns"],
            "assumptions": record["interpretation"]["assumptions"],
            "family_plan": record["family_payload"],
            "proposed_actions": record["proposed_actions"],
            "verification_plan": record["verification_plan"],
            "execution_status": "NOT_EXECUTED_PLANNING_ONLY",
        }
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)


def _validate_sft_row_safety(row: dict[str, Any], completion: dict[str, Any]) -> None:
    """Enforce family-specific structural boundaries in every serialized SFT row."""
    rid = str(row.get("record_id") or "<missing>")
    family = row.get("task_family")
    is_request = family == "structural_calculation_request_building"
    is_detail = family == "structural_detailing_building"
    if row.get("structural_request_only") is not is_request:
        _fail(rid + ": structural_request_only flag must match the task family")
    if row.get("structural_detailing_proposal_only") is not is_detail:
        _fail(rid + ": structural_detailing_proposal_only flag must match the task family")
    if completion.get("planning_disposition", {}).get("mutation_permitted") is not False:
        _fail(rid + ": SFT planning completion must never authorize native mutation")

    if is_request:
        if completion.get("external_submission_status") != "NOT_SUBMITTED_PLANNING_ONLY":
            _fail(rid + ": structural request completion must remain unsubmitted")
        if completion.get("data_sharing_consent") != "NOT_GRANTED" or completion.get("proposed_actions") != []:
            _fail(rid + ": structural request completion must preserve ungranted consent and no native actions")
        if completion.get("native_mutation_permitted") is not False or completion.get("numerical_design_values_generated") is not False:
            _fail(rid + ": structural request completion enables local calculation or native mutation")
        if any(key in completion for key in ("external_calculation_result", "transmission_receipt", "structural_native_drawing_plan")):
            _fail(rid + ": structural request completion must not contain an external result or drawing plan")
        return

    if is_detail:
        if completion.get("external_submission_status") != "PROVIDER_RESPONSE_RECEIVED_USER_AUTHORIZED":
            _fail(rid + ": structural detail completion must carry an authorised received response")
        if not all(key in completion for key in ("transmission_receipt", "external_calculation_result", "structural_native_drawing_plan")):
            _fail(rid + ": structural detailing completion omits receipt, result or native drawing proposal")
        if completion.get("native_mutation_permitted") is not False or completion.get("native_execution_authorized") is not False or completion.get("proposed_actions") != []:
            _fail(rid + ": structural detailing completion cannot authorize native mutation/execution")
        if completion.get("engineering_review_status") != "INDEPENDENT_HASH_BOUND_APPROVAL_PRESENT":
            _fail(rid + ": structural detailing completion must retain independent engineer review evidence")
        if completion.get("execution_status") != "DRAWING_PLAN_PROPOSAL_ONLY_NOT_EXECUTED":
            _fail(rid + ": structural detailing completion must remain a non-executed drawing proposal")
        return

    if completion.get("execution_status") != "NOT_EXECUTED_PLANNING_ONLY":
        _fail(rid + ": generic SFT completion must remain planning-only")
    if any(key in completion for key in ("external_calculation_result", "transmission_receipt", "structural_native_drawing_plan")):
        _fail(rid + ": non-structural SFT family must not carry structural result/receipt/drawing artifacts")


def _jsonl_records(path: Path):
    with path.open("r", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as exc:
                _fail(f"{path.name}:{line_number}: invalid JSON: {exc}")


def _write_exclusive(path: Path, data: bytes) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except Exception:
        path.unlink(missing_ok=True)
        raise


def prepare_candidate_sft(source_root: Path, output_root: Path) -> dict[str, Any]:
    source_root = source_root.resolve()
    output_root = output_root.resolve()
    if source_root == output_root or source_root in output_root.parents or output_root in source_root.parents:
        _fail("source and SFT output directories must be disjoint")
    if output_root.exists() and any(output_root.iterdir()):
        raise FileExistsError("SFT output directory must be empty: " + str(output_root))

    # This verifies the source hashes, all reviewed records, every family quota and
    # the complete 15,000-record / 3,915-group manifest before any conversion starts.
    source_receipt = verify_candidate_manifest(source_root)
    source_manifest_path = source_root / "candidate_dataset_manifest.json"
    source_manifest_sha = sha256_file(source_manifest_path)
    source_manifest = _read_json(source_manifest_path)
    candidate = _read_json(CANDIDATE_PATH)
    output_schema = _read_json(OUTPUT_MANIFEST_SCHEMA)
    Draft202012Validator.check_schema(output_schema)

    output_root.mkdir(parents=True, exist_ok=True)
    copied_images: dict[str, str] = {}
    split_counts = {split: 0 for split in SPLITS}
    family_counts = {split: Counter() for split in SPLITS}
    host_counts = {split: Counter() for split in SPLITS}
    source_split_hashes = dict(source_manifest["source_split_sha256"])
    artifact_info: dict[str, dict[str, Any]] = {}

    for split in SPLITS:
        source_file = source_root / f"{split}.jsonl"
        output_file = output_root / f"{split}.jsonl"
        with output_file.open("xb") as target:
            for record in _jsonl_records(source_file):
                if record["split"] != split:
                    _fail(record["record_id"] + ": split label differs from split file")
                images, image_metadata = _ordered_images(record, source_root, output_root, copied_images)
                prompt = build_candidate_prompt(record)
                completion = build_candidate_completion(record)
                row = {
                    "schema_version": "nextai.phase3.30000-candidate-sft-row.v1",
                    "record_id": record["record_id"],
                    "phase": "operator_phase3_30000_candidate",
                    "split": split,
                    "split_group": record["reference_group"]["id"],
                    "reference_group_family": record["reference_group"]["family"],
                    "task_family": record["task_family"],
                    "host_scope": [record["host"]],
                    "curriculum_stage": FAMILY_STAGE[record["task_family"]],
                    "source_bundle_sha256": record["reference_group"]["source_bundle_sha256"],
                    "confirmed_requirements_sha256": record["reference_group"]["requirements_sha256"],
                    "source_record_sha256": hashlib.sha256(canonical_json(record)).hexdigest(),
                    "images": images,
                    "image_roles": [item["role"] for item in image_metadata],
                    "image_metadata": image_metadata,
                    "nested_contracts": _nested_contracts_for_record(record),
                    "nested_contract_registry_sha256": sha256_file(NESTED_CONTRACTS_PATH),
                    "engineering_code_profile_registry_sha256": sha256_file(CODE_PROFILE_REGISTRY_PATH),
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "You are NextAI. Produce source-grounded, host-specific engineering plans. "
                                "Never claim native execution. Never invent missing dimensions, code clauses, "
                                "member forces, steel schedules, pipe diameters or electrical ratings. "
                                "Structural numerical design belongs to the user-selected external model, "
                                "and any structural result requires independent engineer review."
                            ),
                        },
                        {
                            "role": "user",
                            "content": [
                                *({"type": "image"} for _ in images),
                                {"type": "text", "text": prompt},
                            ],
                        },
                        {"role": "assistant", "content": completion},
                    ],
                    "source_rights_evidence_sha256": record["source_rights"]["authorization_evidence_sha256"],
                    "human_review_artifact_sha256": record["review"]["review_artifact_sha256"],
                    "source_record_reviewed": True,
                    "evidence_class": "planning_supervision",
                    "native_execution_claimed": False,
                    "structural_request_only": record["task_family"] == "structural_calculation_request_building",
                    "structural_detailing_proposal_only": record["task_family"] == "structural_detailing_building",
                    "provider_transmission_occurred_during_training": False,
                }
                target.write(canonical_json(row) + "\n")
                split_counts[split] += 1
                family_counts[split][record["task_family"]] += 1
                host_counts[split][record["host"]] += 1
        artifact_info[split] = {
            "path": f"{split}.jsonl",
            "record_count": split_counts[split],
            "sha256": sha256_file(output_file),
        }
    if any(set(family_counts[split]) != set(FAMILIES) for split in SPLITS):
        _fail("SFT conversion omitted one or more required task families from a split")
    if split_counts != source_receipt["split_counts"]:
        _fail("SFT row counts differ from the verified candidate source manifest")

    payload = {
        "schema_version": "nextai.phase3.30000-candidate-sft-manifest.v1",
        "status": "PASS",
        "immutable": True,
        "evidence_class": "planning_supervision",
        "native_execution_claimed": False,
        "candidate_training_authorized": False,
        "source_candidate_manifest_sha256": source_manifest_sha,
        "candidate_contract_sha256": sha256_file(CANDIDATE_PATH),
        "candidate_record_schema_sha256": sha256_file(SOURCE_RECORD_SCHEMA),
        "source_candidate_manifest_schema_sha256": sha256_file(SOURCE_MANIFEST_SCHEMA),
        "sft_manifest_schema_sha256": sha256_file(OUTPUT_MANIFEST_SCHEMA),
        "nested_contract_registry_sha256": sha256_file(NESTED_CONTRACTS_PATH),
        "engineering_code_profile_registry_sha256": sha256_file(CODE_PROFILE_REGISTRY_PATH),
        "sft_builder_sha256": sha256_file(Path(__file__)),
        "source_split_sha256": source_split_hashes,
        "split_sha256": {split: artifact_info[split]["sha256"] for split in SPLITS},
        "split_record_counts": split_counts,
        "split_family_counts": {
            split: {family: int(family_counts[split].get(family, 0)) for family in FAMILIES}
            for split in SPLITS
        },
        "split_host_counts": {
            split: {host: int(host_counts[split].get(host, 0)) for host in HOSTS}
            for split in SPLITS
        },
        "image_asset_count": len(copied_images),
        "data_fingerprint": hashlib.sha256(
            "".join(artifact_info[split]["sha256"] for split in SPLITS).encode("ascii")
        ).hexdigest(),
        "created_at": datetime.now().astimezone().isoformat(),
        "multimodal_images_preserved": True,
        "host_ui_observations_preserved": True,
        "all_eleven_families_present": True,
        "structural_request_rows_are_request_only": True,
        "structural_detail_rows_are_proposal_only": True,
        "no_local_structural_calculation": True,
        "no_provider_transmission_by_training": True,
        "native_execution_claimed_false": True,
        "kaggle_submission_allowed": False,
    }
    errors = list(Draft202012Validator(
        output_schema,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    ).iter_errors(payload))
    if errors:
        _fail("SFT manifest schema failed: " + "; ".join(error.message for error in errors[:10]))

    manifest_bytes = (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    manifest_path = output_root / "candidate_sft_manifest.json"
    sidecar_path = output_root / "candidate_sft_manifest.sha256"
    _write_exclusive(manifest_path, manifest_bytes)
    digest = hashlib.sha256(manifest_bytes).hexdigest()
    try:
        _write_exclusive(sidecar_path, (digest + "\n").encode("ascii"))
    except Exception:
        manifest_path.unlink(missing_ok=True)
        raise
    shutil.copy2(source_manifest_path, output_root / "source_candidate_dataset_manifest.json")
    verified = verify_candidate_sft_manifest(output_root)
    return {
        "status": "PASS",
        "verification": verified,
        "sft_manifest_sha256": digest,
        "source_candidate_manifest_sha256": source_manifest_sha,
        "split_record_counts": split_counts,
        "split_family_counts": payload["split_family_counts"],
        "split_host_counts": payload["split_host_counts"],
        "image_asset_count": len(copied_images),
        "kaggle_submission_allowed": False,
        "candidate_training_authorized": False,
    }


def verify_candidate_sft_manifest(output_root: Path) -> dict[str, Any]:
    """Re-read and verify the immutable SFT package after conversion or before handoff."""
    root = output_root.resolve()
    manifest_path = root / "candidate_sft_manifest.json"
    sidecar_path = root / "candidate_sft_manifest.sha256"
    source_manifest_path = root / "source_candidate_dataset_manifest.json"
    if not manifest_path.is_file() or not sidecar_path.is_file() or not source_manifest_path.is_file():
        _fail("SFT manifest, sidecar and source-corpus manifest copy are all required")
    manifest_bytes = manifest_path.read_bytes()
    actual_manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
    if sidecar_path.read_text(encoding="ascii").strip().lower() != actual_manifest_sha:
        _fail("SFT manifest sidecar SHA-256 mismatch")
    manifest = _read_json(manifest_path)
    schema = _read_json(OUTPUT_MANIFEST_SCHEMA)
    Draft202012Validator.check_schema(schema)
    errors = list(Draft202012Validator(
        schema, format_checker=Draft202012Validator.FORMAT_CHECKER
    ).iter_errors(manifest))
    if errors:
        _fail("SFT manifest schema failed: " + "; ".join(error.message for error in errors[:10]))
    if sha256_file(source_manifest_path) != manifest["source_candidate_manifest_sha256"]:
        _fail("copied source candidate manifest hash differs from SFT manifest")
    expected_hashes = {
        "candidate_contract_sha256": CANDIDATE_PATH,
        "candidate_record_schema_sha256": SOURCE_RECORD_SCHEMA,
        "source_candidate_manifest_schema_sha256": SOURCE_MANIFEST_SCHEMA,
        "sft_manifest_schema_sha256": OUTPUT_MANIFEST_SCHEMA,
        "nested_contract_registry_sha256": NESTED_CONTRACTS_PATH,
        "engineering_code_profile_registry_sha256": CODE_PROFILE_REGISTRY_PATH,
        "sft_builder_sha256": Path(__file__),
    }
    for key, path in expected_hashes.items():
        if manifest[key] != sha256_file(path):
            _fail("SFT manifest code/schema provenance mismatch: " + key)

    family_counts = {split: Counter() for split in SPLITS}
    host_counts = {split: Counter() for split in SPLITS}
    split_counts = {split: 0 for split in SPLITS}
    group_split: dict[str, str] = {}
    group_rows: dict[str, list[dict[str, Any]]] = {}
    asset_split: dict[str, str] = {}
    observed_assets: set[str] = set()
    candidate_contract = _read_json(CANDIDATE_PATH)
    expected_group_hosts = {
        family: set(hosts)
        for family, hosts in candidate_contract["data_coverage"]["reference_group_family_hosts"].items()
    }
    structural_request_rows = 0
    structural_detail_rows = 0
    for split in SPLITS:
        path = root / f"{split}.jsonl"
        if not path.is_file() or sha256_file(path) != manifest["split_sha256"][split]:
            _fail(split + ".jsonl is missing or differs from SFT manifest SHA-256")
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                _fail(f"{split}.jsonl:{line_number}: invalid SFT JSON: {exc}")
            rid = row.get("record_id", "<missing>")
            if row.get("split") != split or row.get("evidence_class") != "planning_supervision":
                _fail(rid + ": SFT split/evidence class mismatch")
            if row.get("native_execution_claimed") is not False or row.get("provider_transmission_occurred_during_training") is not False:
                _fail(rid + ": SFT row must never claim native execution or transmit data during training")
            if row.get("curriculum_stage") != FAMILY_STAGE.get(row.get("task_family")):
                _fail(rid + ": SFT curriculum stage differs from the candidate task family")
            group = row.get("split_group")
            prior = group_split.setdefault(group, split)
            if prior != split:
                _fail("SFT reference group leaked across splits: " + str(group))
            host_scope = row.get("host_scope")
            if not isinstance(host_scope, list) or len(host_scope) != 1 or host_scope[0] not in HOSTS:
                _fail(rid + ": SFT row must identify exactly one native host")
            group_rows.setdefault(group, []).append({
                "split": split,
                "family": row.get("reference_group_family"),
                "task_family": row.get("task_family"),
                "host": host_scope[0],
                "source_bundle_sha256": row.get("source_bundle_sha256"),
                "requirements_sha256": row.get("confirmed_requirements_sha256"),
                "reference_image_hashes": [],
            })
            images = row.get("images")
            metadata = row.get("image_metadata")
            roles = row.get("image_roles")
            if not isinstance(images, list) or not images or len(images) != len(metadata) or len(images) != len(roles):
                _fail(rid + ": SFT image refs, roles and metadata counts differ")
            messages = row.get("messages")
            if not isinstance(messages, list) or len(messages) != 3 or messages[1].get("role") != "user":
                _fail(rid + ": SFT messages must be system/user/assistant")
            user_content = messages[1].get("content")
            image_parts = [part for part in user_content if part.get("type") == "image"]
            text_parts = [part for part in user_content if part.get("type") == "text"]
            if len(image_parts) != len(images) or len(text_parts) != 1:
                _fail(rid + ": SFT user message does not align one-to-one with ordered image refs")
            for index, (image_ref, item, role) in enumerate(zip(images, metadata, roles), 1):
                if item.get("order") != index or item.get("path") != image_ref or item.get("role") != role:
                    _fail(rid + ": SFT image order/role/path metadata mismatch")
                image_path = (root / image_ref).resolve()
                try:
                    image_path.relative_to(root)
                except ValueError:
                    _fail(rid + ": SFT image path escapes output directory")
                if not image_path.is_file() or sha256_file(image_path) != item.get("sha256"):
                    _fail(rid + ": SFT image content missing or hash mismatch")
                digest = item["sha256"]
                if item.get("role") == "reference_drawing_sheet":
                    group_rows[group][-1]["reference_image_hashes"].append(digest)
                elif item.get("role") == "host_specific_ui_observation":
                    if item.get("host") != host_scope[0]:
                        _fail(rid + ": host-specific UI image was captured for a different host")
                prior_asset_split = asset_split.setdefault(digest, split)
                if prior_asset_split != split:
                    _fail("SFT image asset leaked across splits: " + digest)
                observed_assets.add(digest)
            try:
                completion = json.loads(messages[2]["content"])
            except (KeyError, json.JSONDecodeError):
                _fail(rid + ": assistant SFT completion must be valid JSON")
            family = row["task_family"]
            disposition = completion.get("planning_disposition") or {}
            _validate_sft_row_safety(row, completion)
            split_counts[split] += 1
            family_counts[split][family] += 1
            host_counts[split][row["host_scope"][0]] += 1

    for group_id, members in group_rows.items():
        family = members[0]["task_family"]
        expected_hosts = expected_group_hosts.get(family)
        observed_hosts = {member["host"] for member in members}
        if expected_hosts is None or observed_hosts != expected_hosts or len(members) != len(expected_hosts):
            _fail("SFT paired reference group has an incomplete or duplicate host set: " + group_id)
        identities = {
            (
                member["family"],
                member["task_family"],
                member["source_bundle_sha256"],
                member["requirements_sha256"],
                tuple(sorted(member["reference_image_hashes"])),
            )
            for member in members
        }
        if len(identities) != 1:
            _fail("SFT paired group host records disagree on shared source bundle/requirements: " + group_id)
    if split_counts != manifest["split_record_counts"]:
        _fail("SFT split record counts differ from manifest")
    if len(observed_assets) != manifest["image_asset_count"]:
        _fail("SFT image asset count differs from manifest")
    for split in SPLITS:
        actual_families = {family: int(family_counts[split].get(family, 0)) for family in FAMILIES}
        actual_hosts = {host: int(host_counts[split].get(host, 0)) for host in HOSTS}
        if actual_families != manifest["split_family_counts"][split]:
            _fail(split + ": SFT family distribution differs from manifest")
        if actual_hosts != manifest["split_host_counts"][split]:
            _fail(split + ": SFT host distribution differs from manifest")
        if set(family for family, count in actual_families.items() if count > 0) != set(FAMILIES):
            _fail(split + ": SFT output is missing one or more candidate task families")
    if structural_request_rows == 0 or structural_detail_rows == 0:
        _fail("SFT package must contain both structural request and reviewed-detail proposal examples")
    return {
        "status": "PASS",
        "sft_manifest_sha256": actual_manifest_sha,
        "split_record_counts": split_counts,
        "image_asset_count": len(observed_assets),
        "structural_request_rows": structural_request_rows,
        "structural_detailing_rows": structural_detail_rows,
        "native_execution_claimed": False,
        "kaggle_submission_allowed": False,
        "candidate_training_authorized": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-data-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    receipt = prepare_candidate_sft(args.source_data_dir, args.output_dir)
    print(json.dumps(receipt, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
