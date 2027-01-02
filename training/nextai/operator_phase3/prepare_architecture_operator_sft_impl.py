#!/usr/bin/env python3
"""Convert rights-approved architecture-only Phase 3 geometry v2 into image-conditioned SFT.

By default this requires the complete independent planning corpus budget for the
6,000-step run. Tests may call prepare_dataset(..., require_full_training_coverage=False)
with small, synthetic fixtures; no CLI switch weakens the production gate.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

from validate_action_plan_dataset import validate_dataset

HERE = Path(__file__).resolve().parent
BUDGET_PATH = HERE / "phase3_training_budget.v1.json"
OUTPUT_SCHEMA = "nextai.phase3.action-plan-sft.v3"
RECORD_SCHEMA = "nextai.phase3.action-plan-sft-record.v3"
HOSTS = ("autocad", "revit", "freecad", "bimcraft")
SPLITS = ("train", "validation", "test")
NESTED_CONTRACTS_PATH = HERE / "nested_native_tool_contracts.v1.json"
STRUCTURAL_REQUEST_SCHEMA_PATH = HERE / "structural_calculation_request.v3.schema.json"
STRUCTURAL_CODE_PROFILES_PATH = HERE / "structural_code_profiles.v1.json"
STRUCTURAL_CURRICULUM_PATH = HERE / "NEXTAI_STRUCTURAL_PLANNING_CURRICULUM.v1.json"
STRUCTURAL_TASK_FAMILY = "structural_design_orchestration"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def nested_contracts_for_record(record: dict[str, Any]) -> dict[str, Any]:
    registry = json.loads(NESTED_CONTRACTS_PATH.read_text(encoding="utf-8"))
    contract_ids = registry["task_family_contract_map"].get(record["task_family"], [])
    host = str(record["host"])
    selected: dict[str, Any] = {}
    for contract_id in contract_ids:
        contract = json.loads(json.dumps(registry["contracts"][contract_id]))
        contract.pop("source", None)
        if isinstance(contract.get("host_representation"), dict):
            contract["host_representation"] = {
                host: contract["host_representation"].get(host, "No static host support asserted; inspect live runtime catalogue.")
            }
        for key in ("autocad", "revit", "freecad", "bimcraft"):
            if key in contract and isinstance(contract[key], dict):
                contract[key] = contract[key] if key == host else None
        contract["target_host"] = host
        selected[contract_id] = contract
    return selected


def build_structural_request_prompt(record: dict[str, Any]) -> str:
    """Build the request-only prompt; structural tasks do not select native tools."""
    request_schema = json.loads(STRUCTURAL_REQUEST_SCHEMA_PATH.read_text(encoding="utf-8"))
    code_profiles = json.loads(STRUCTURAL_CODE_PROFILES_PATH.read_text(encoding="utf-8"))
    curriculum = json.loads(STRUCTURAL_CURRICULUM_PATH.read_text(encoding="utf-8"))
    image_index = [
        {
            "order": i + 1,
            "drawing_id": item["drawing_id"],
            "sheet_id": item["sheet_id"],
            "sheet_type": item["sheet_type"],
            "discipline": item["discipline"],
            "level": item["level"],
            "source_sha256": item["sha256"],
        }
        for i, item in enumerate(record["reference_images"])
    ]
    return (
        "TASK: Interpret the supplied architectural and structural drawing bundle and prepare a "
        "source-grounded structural calculation request for the user-selected external model. "
        "This is a request-orchestration task only. You are NOT the structural numerical solver. "
        "Do not calculate member sizes, reinforcement quantities, bar diameters, spacing, loads or "
        "soil parameters. Never invent a structural element, support or load.\n\n"
        f"Target host context: {record['host']}\n"
        f"Task family: {record['task_family']}\n"
        f"Reference group: {record['reference_group']['id']} ({record['reference_group']['family']})\n"
        f"Source bundle SHA-256: {record['reference_group']['source_bundle_sha256']}\n"
        f"Requirements SHA-256: {record['reference_group']['requirements_sha256']}\n"
        f"Confirmed requirements: {json.dumps(record['confirmed_requirements'], ensure_ascii=False, indent=2)}\n\n"
        "Source sheet order (image payloads are provided separately in this order):\n"
        f"{json.dumps(image_index, ensure_ascii=False, indent=2)}\n\n"
        "Drawing-grounded interpretation and exact known dimensions, units, source locations, "
        "element identities, support relationships, confidence and explicit unknowns:\n"
        f"{json.dumps(record['interpretation'], ensure_ascii=False, indent=2)}\n\n"
        "Structural recognition rules and building/slab-role principles:\n"
        f"{json.dumps(curriculum.get('building_and_element_reasoning', {}), ensure_ascii=False, indent=2)}\n\n"
        "Required step-by-step structural workflow:\n"
        f"{json.dumps(curriculum.get('step_by_step_workflow', []), ensure_ascii=False, indent=2)}\n\n"
        "Versioned code-profile registry. Require the exact project-selected code title, edition and "
        "National Annex where applicable. Do not silently choose a universal code, mix Eurocode "
        "generations or use withdrawn BS 8110 as a current default:\n"
        f"{json.dumps(code_profiles, ensure_ascii=False, indent=2)}\n\n"
        "Structural external-calculation request schema. Output must conform exactly:\n"
        f"{json.dumps(request_schema, ensure_ascii=False, indent=2)}\n\n"
        "Critical building rules: a ceiling is not a structural slab. A bungalow/single-storey building "
        "does not have an intermediate suspended floor slab just because a ceiling is drawn. Classify "
        "source-confirmed ground-bearing slabs, suspended floor slabs and roof slabs separately. A roof "
        "may be a roof slab or a framed system of beams/trusses/rafters; ask when the drawings do not "
        "establish which. Identify columns from structural plans/schedules, grid position, level, mark "
        "and connections; identify beams from framing plans, spans and supports, not ceiling lines.\n\n"
        "For a two-way slab request the external model for Mx+, Mx-, My+, My- and the required bottom-X, "
        "bottom-Y, top-X and top-Y reinforcement groups, with unit-bearing checks and bar diameter, "
        "spacing, cover, anchorage/development, laps, sections and bar schedule. For beams request "
        "flexure/shear checks, top/bottom longitudinal bars, links/stirrups and anchorage. For columns "
        "request axial/biaxial checks, longitudinal bars, ties/links and lap zones. Foundation and "
        "retaining-wall requests require engineer-reviewed, source-hashed geotechnical evidence.\n\n"
        "Return one JSON object with an external_calculation_request. If a critical input is absent, "
        "mark requires_clarification and list missing_inputs and specific clarification_questions. "
        "Even if all information is present, ready_for_user_consent means only 'show this package to "
        "the user'. ALWAYS keep data_sharing_consent.status=not_granted and transmission_permitted=false. "
        "Keep native_mutation_permitted=false and numerical_design_values_generated=false. The record "
        "must have proposed_actions=[] and external_submission_status=NOT_SUBMITTED_PLANNING_ONLY. "
        "Do not emit native tool IDs, provider calls, calculated design values, approvals or execution claims."
    )


def build_prompt(record: dict[str, Any]) -> str:
    if record.get("task_family") == STRUCTURAL_TASK_FAMILY:
        return build_structural_request_prompt(record)
    is_architecture = record.get("task_family") == "architectural_plan_interpretation"
    catalogue = record["host_capability_catalogue"]
    interpretation = record["interpretation"]
    nested_contracts = nested_contracts_for_record(record)
    image_index = [
        {
            "order": i + 1,
            "drawing_id": item["drawing_id"],
            "sheet_id": item["sheet_id"],
            "sheet_type": item["sheet_type"],
            "discipline": item["discipline"],
            "level": item["level"],
            "source_type": item["source_type"],
        }
        for i, item in enumerate(record["reference_images"])
    ]
    if is_architecture:
        task_instruction = (
            "TASK: Interpret the supplied architectural floor-plan reference and reconstruct what is "
            "actually shown. Do not silently redesign the source. Distinguish directly observed facts, "
            "inferences and unknowns. Recover the perimeter, external walls, internal partitions, room "
            "polygons and room types, doors, windows, opening-to-wall relationships, room connectivity, "
            "stair flights/turns/landings, dimensions, labels, annotations and circulation. Create a level "
            "catalogue and an independent coordinate frame for every source sheet; attach each level to its "
            "own frame and every wall, room, opening and dimension to a declared level. Represent each stair "
            "with distinct from/to levels and level-specific flights and landings. Every flight and landing "
            "must include its own source_location and match the coordinate frame of its assigned level; "
            "staircase endpoint evidence must remain attached to the corresponding floor sheets. Cross-level "
            "circulation must cite that staircase, never a door/window opening. Preserve the source geometry and report "
            "uncertainty instead of inventing a scale, elevation, coordinate transform or dimensions. Then create "
            "a proposed, ordered architectural drawing action plan for the specified native application. "
            "This is planning supervision only: no action has run and no native execution receipt may be claimed."
        )
        principles_heading = "Architectural drawing and spatial-planning principles to apply:"
        nested_guidance = (
            "Nested architectural drawing payload contracts. Apply exact host-specific units, geometry, "
            "wall/opening relationships, room boundaries, stair representation and limitations. A 2D stair "
            "symbol is not proof of a complete 3D stair. Do not infer structural load-bearing status from "
            "visual appearance."
        )
        output_rules = (
            "For architecture, preserve source geometry rather than redesigning it. Classify each wall as "
            "external_perimeter, internal_partition, structural_symbol_unknown or uncertain; never assert "
            "load-bearing from appearance. Classify spaces using the supported room taxonomy. Every door "
            "or window must reference its host wall and the same building level, plus known room connections. "
            "Emit geometry schema nextai.phase3.architectural-geometry.v2 with coordinate_frames and a non-empty "
            "levels catalogue. Each source sheet must retain its own coordinate_frame_id unless a transform is "
            "verified. Every wall, room, opening and dimension must carry a level_id whose source sheet matches "
            "that level's coordinate frame. Staircases require unique IDs and distinct from_level_id/to_level_id; "
            "every stair flight and landing must carry the level_id where it is drawn and its own source_location "
            "on the matching level's source sheet. Room adjacency and opening connections are same-level only. "
            "Cross-level circulation edges must cite a staircase whose endpoints "
            "match the connected room levels. Elevations and scale may remain unknown; do not invent them. Record "
            "coordinate space, units, scale status, evidence status, source sheet/region, confidence and unknowns. "
            "If a dimension or scale cannot be established, mark it unknown. The tool plan must use only the "
            "selected host's exact catalogue and version-specific schemas."
        )
    else:
        task_instruction = (
            "TASK: Interpret every supplied reference image as one ordered engineering drawing/source bundle. "
            "Apply the confirmed requirements and Phase 3 engineering principles, then produce a proposed, "
            "ordered native action plan for the specified application. This is planning supervision only: "
            "do not claim that any action has run, do not invent native object IDs or execution receipts, "
            "and do not use another application's tool IDs."
        )
        principles_heading = "Phase 3 engineering principles to apply:"
        nested_guidance = (
            "Nested native-tool payload contracts. Apply exact units, fields, host-specific differences and "
            "geometry constraints. Do not claim capability the host does not expose."
        )
        output_rules = (
            "Apply the task-specific constraints and use only the selected host's exact catalogue and "
            "version-specific schemas."
        )
    return (
        task_instruction + "\n\n"
        f"Target host: {record['host']}\n"
        f"Task family: {record['task_family']}\n"
        f"Reference group: {record['reference_group']['id']} ({record['reference_group']['family']})\n"
        f"Source bundle SHA-256: {record['reference_group']['source_bundle_sha256']}\n"
        f"Confirmed requirements SHA-256: {record['reference_group']['requirements_sha256']}\n"
        f"Confirmed requirements / user brief: {json.dumps(record['confirmed_requirements'], ensure_ascii=False, indent=2)}\n\n"
        "Reference image order and sheet identities (image payloads are supplied separately in this order):\n"
        f"{json.dumps(image_index, ensure_ascii=False, indent=2)}\n\n"
        "Typed architectural geometry labels. Preserve unknowns and source evidence; do not invent scale, "
        "dimensions, room identities or structural load-bearing status:\n"
        f"{json.dumps(record.get('architectural_geometry', {}), ensure_ascii=False, indent=2)}\n\n"
        f"Record discipline/level: {record['discipline']} / {record['level']}\n"
        "Drawing-grounded interpretation (observations, exact dimension text and locations, room/space identity, "
        "wall/opening relationships, symbols, annotations, confidence, explicit unknowns and assumptions):\n"
        f"{json.dumps(interpretation, ensure_ascii=False, indent=2)}\n\n"
        f"{principles_heading}\n"
        f"{json.dumps(record['principles_applied'], ensure_ascii=False, indent=2)}\n\n"
        "Target-host native capability catalogue. Treat supplied tool IDs, schemas, parameter names, units, "
        "preconditions, side effects and limitations as authoritative for this host/application version. "
        "Select only these tools; never invent operations:\n"
        f"{json.dumps(catalogue, ensure_ascii=False, indent=2)}\n\n"
        f"{nested_guidance}\n"
        f"{json.dumps(nested_contracts, ensure_ascii=False, indent=2)}\n\n"
        f"{output_rules}\n\n"
        "Return a JSON object with keys: host, task_family, reference_group_id, interpretation_summary, "
        "clarifications_required, assumptions, planning_disposition, proposed_actions and verification_plan. "
        "planning_disposition must contain status (actions_proposed or requires_clarification), "
        "mutation_permitted (boolean) and clarification_questions (array). If a critical dimension, location, "
        "wall relationship, level or native capability is unresolved, use requires_clarification, set "
        "mutation_permitted=false, ask specific questions and return an empty proposed_actions array. Never "
        "guess coordinates or submit a speculative native action. Each proposed action must use an exact "
        "tool_id from this host catalogue, have schema-valid arguments, explicit dependency action IDs, "
        "expected postconditions and a verification method. A planning result does not claim execution, native "
        "object creation, undo success or persistence."
    )

def build_completion(record: dict[str, Any]) -> str:
    if record.get("task_family") == STRUCTURAL_TASK_FAMILY:
        request = record["external_calculation_request"]
        disposition = record["planning_disposition"]
        payload = {
            "host": record["host"],
            "task_family": STRUCTURAL_TASK_FAMILY,
            "reference_group_id": record["reference_group"]["id"],
            "interpretation_summary": record["interpretation"],
            "clarifications_required": record["interpretation"].get("unknowns", []),
            "external_calculation_request": request,
            "planning_disposition": disposition,
            "proposed_actions": [],
            "external_submission_status": "NOT_SUBMITTED_PLANNING_ONLY",
            "native_mutation_permitted": False,
            "numerical_design_values_generated": False,
            "execution_status": "NOT_EXECUTED_PLANNING_ONLY",
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)
    interpretation = record["interpretation"]
    payload = {
        "host": record["host"],
        "task_family": record["task_family"],
        "reference_group_id": record["reference_group"]["id"],
        "interpretation_summary": {
            "observations": interpretation.get("observations", []),
            "dimensions": interpretation.get("dimensions", []),
            "units": interpretation.get("units"),
            "confidence": interpretation.get("confidence"),
        },
        "clarifications_required": interpretation.get("unknowns", []),
        "assumptions": interpretation.get("assumptions", []),
        **({"architectural_geometry": record["architectural_geometry"]}
           if record.get("task_family") == "architectural_plan_interpretation"
           and isinstance(record.get("architectural_geometry"), dict) else {}),
        "planning_disposition": record["planning_disposition"],
        "proposed_actions": record["proposed_actions"],
        "verification_plan": record.get("verification_plan", [
            "Inspect the proposed object types and geometry using the target host's native inspection capability.",
            "Compare dimensions, units, topology, hosted openings, room relationships and level relationships with all supplied sheets.",
            "Treat the checks as a proposed verification procedure, not completed execution evidence."
        ]),
        "execution_status": "NOT_EXECUTED_PLANNING_ONLY",
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def prepare_dataset(
    source_root: Path,
    output_root: Path,
    *,
    require_full_training_coverage: bool = True,
) -> dict[str, Any]:
    source_root = source_root.resolve()
    output_root = output_root.resolve()
    if (
        source_root == output_root
        or source_root in output_root.parents
        or output_root in source_root.parents
    ):
        raise ValueError("Source and output dataset directories must be disjoint; neither may contain the other.")
    if output_root.exists() and any(output_root.iterdir()):
        raise FileExistsError(f"Output directory must be empty: {output_root}")

    source_validation = validate_dataset(
        source_root,
        require_full_training_coverage=require_full_training_coverage,
    )
    source_manifest_path = source_root / "dataset_manifest.json"
    source_manifest_sha = sha256_file(source_manifest_path)
    source_manifest = json.loads(source_manifest_path.read_text(encoding="utf-8"))
    planning_budget = json.loads(BUDGET_PATH.read_text(encoding="utf-8"))["planning_supervision"]
    task_family_to_stage = planning_budget["task_family_to_stage"]

    output_root.mkdir(parents=True, exist_ok=True)
    image_hashes: dict[str, str] = {}
    prepared_counts: dict[str, int] = {}
    prepared_host_counts = {split: {host: 0 for host in HOSTS} for split in SPLITS}
    artifact_info: dict[str, dict[str, Any]] = {}
    source_split_hashes: dict[str, str] = {}

    for split in SPLITS:
        source_file = source_root / f"{split}.jsonl"
        source_split_hashes[split] = sha256_file(source_file)
        out_file = output_root / f"{split}.jsonl"
        count = 0
        with source_file.open("r", encoding="utf-8") as source, out_file.open("w", encoding="utf-8") as target:
            for line_number, line in enumerate(source, 1):
                if not line.strip():
                    continue
                record = json.loads(line)
                if record.get("split") != split:
                    raise ValueError(f"{record.get('record_id')}: record split does not match {split}")
                if record.get("task_family") not in task_family_to_stage:
                    raise ValueError(f"{record.get('record_id')}: unsupported Phase 3 task family")
                image_refs: list[str] = []
                image_metadata: list[dict[str, Any]] = []
                for image in record["reference_images"]:
                    relative_image = Path(str(image["path"]))
                    source_image = (source_root / relative_image).resolve()
                    source_image.relative_to(source_root)
                    digest = str(image["sha256"]).lower()
                    if digest not in image_hashes:
                        output_image = (output_root / relative_image).resolve()
                        output_image.relative_to(output_root)
                        output_image.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(source_image, output_image)
                        if sha256_file(output_image) != digest:
                            raise ValueError(f"{record['record_id']}: copied image hash changed")
                        image_hashes[digest] = str(relative_image.as_posix())
                    image_ref = image_hashes[digest]
                    image_refs.append(image_ref)
                    image_metadata.append({
                        "sha256": digest,
                        "drawing_id": image["drawing_id"],
                        "sheet_id": image["sheet_id"],
                        "sheet_type": image["sheet_type"],
                        "discipline": image["discipline"],
                        "level": image["level"],
                    })
                stage = task_family_to_stage[record["task_family"]]
                prompt = build_prompt(record)
                completion = build_completion(record)
                row = {
                    "schema_version": RECORD_SCHEMA,
                    "record_id": record["record_id"],
                    "phase": "operator_phase3_planning",
                    "split": split,
                    "split_group": record["reference_group"]["id"],
                    "source_group_sha256": record["reference_group"]["source_bundle_sha256"],
                    "reference_group_family": record["reference_group"]["family"],
                    "confirmed_requirements_sha256": record["reference_group"]["requirements_sha256"],
                    "domain": f"phase3_action_plan_{record['host']}_{record['task_family']}",
                    "curriculum_stage": stage,
                    "host_scope": [record["host"]],
                    "images": image_refs,
                    "image_metadata": image_metadata,
                    "nested_contracts": nested_contracts_for_record(record),
                    "nested_contract_registry_sha256": sha256_file(NESTED_CONTRACTS_PATH),
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "You are NextAI. " + (
                                    "For structural_design_orchestration, recognise source-backed structural "
                                    "elements, collect design inputs, select the explicit project code basis and "
                                    "prepare an external-calculation request only. Never calculate numerical design "
                                    "values, call an external provider, grant data-sharing consent or create native "
                                    "CAD/BIM actions. A ready request is only for user review."
                                    if record.get("task_family") == STRUCTURAL_TASK_FAMILY else
                                    "You are a careful CAD/BIM engineering operator planner. Interpret all supplied "
                                    "sheets as one source bundle, apply confirmed requirements and engineering "
                                    "principles, select only the active host's supplied native tools, respect full "
                                    "parameter schemas and constraints, and ask for missing information. A proposed "
                                    "plan is not an executed action."
                                )
                            ),
                        },
                        {
                            "role": "user",
                            "content": [
                                *({"type": "image"} for _ in image_refs),
                                {"type": "text", "text": prompt},
                            ],
                        },
                        {"role": "assistant", "content": completion},
                    ],
                    "source_planning_record_id": record["record_id"],
                    "source_reference_image_sha256s": [item["sha256"] for item in image_metadata],
                    "source_reference_group_id": record["reference_group"]["id"],
                    "structural_request_only": record.get("task_family") == STRUCTURAL_TASK_FAMILY,
                    "structural_request_schema_sha256": sha256_file(STRUCTURAL_REQUEST_SCHEMA_PATH) if record.get("task_family") == STRUCTURAL_TASK_FAMILY else None,
                    "structural_code_profile_registry_sha256": sha256_file(STRUCTURAL_CODE_PROFILES_PATH) if record.get("task_family") == STRUCTURAL_TASK_FAMILY else None,
                }
                target.write(canonical_json(row) + "\n")
                count += 1
                prepared_host_counts[split][record["host"]] += 1
        if count != source_validation["split_counts"][split]:
            raise ValueError(f"{split}: prepared {count} rows but source validator counted {source_validation['split_counts'][split]}")
        prepared_counts[split] = count
        artifact_info[split] = {
            "path": f"{split}.jsonl",
            "records": count,
            "sha256": sha256_file(out_file),
        }

    manifest = {
        "schema_version": OUTPUT_SCHEMA,
        "record_schema_version": RECORD_SCHEMA,
        "status": "PASS",
        "phase": "operator_phase3_planning",
        "source_evidence_class": "planning_supervision",
        "native_execution_claimed": False,
        "full_training_coverage": bool(require_full_training_coverage),
        "source_dataset_manifest_sha256": source_manifest_sha,
        "source_dataset_schema_version": source_manifest["schema_version"],
        "source_validation": source_validation,
        "source_split_sha256": source_split_hashes,
        "split_counts": prepared_counts,
        "group_counts": source_validation["group_counts"],
        "family_group_counts": source_validation["family_group_counts"],
        "host_split_counts": prepared_host_counts,
        "distinct_reference_image_count": len(image_hashes),
        "artifacts": artifact_info,
        "data_fingerprint": hashlib.sha256(
            "".join(artifact_info[split]["sha256"] for split in SPLITS).encode("ascii")
        ).hexdigest(),
        "training_rows_are_multimodal": True,
        "supporting_sheet_images_preserved": True,
        "tool_catalogues_embedded_in_user_context": True,
        "nested_contract_registry_sha256": sha256_file(NESTED_CONTRACTS_PATH),
        "nested_contracts_embedded_in_user_context": True,
        "structural_request_contract_embedded_in_user_context": True,
        "structural_request_schema_sha256": sha256_file(STRUCTURAL_REQUEST_SCHEMA_PATH),
        "structural_code_profile_registry_sha256": sha256_file(STRUCTURAL_CODE_PROFILES_PATH),
        "structural_rows_are_request_only": True,
        "structural_training_consent_always_not_granted": True,
        "native_execution_receipts_required_for_training": False,
        "native_connector_acceptance_remains_separate_release_gate": True,
    }
    manifest_path = output_root / "dataset_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    shutil.copy2(source_manifest_path, output_root / "source_planning_manifest.json")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-data-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    result = prepare_dataset(args.source_data_dir, args.output_dir, require_full_training_coverage=True)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
