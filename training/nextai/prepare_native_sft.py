#!/usr/bin/env python3
"""Prepare validated NextAI native traces as compact SFT JSONL."""

from __future__ import annotations

import argparse
import json
import hashlib
from collections import defaultdict
from pathlib import Path
from typing import Any
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from schema_validation import SchemaValidationError, validate_training_record

ADAPTER_ROOT = Path(__file__).resolve().parents[2] / "adapters" / "nextcad-ai" / "NextAI"
if str(ADAPTER_ROOT) not in sys.path:
    sys.path.insert(0, str(ADAPTER_ROOT))
from next_ai import tool_registry as NEXTCAD_TOOL_REGISTRY

SYSTEM_PROMPT = """You are NextAI, an engineering-focused CAD/BIM operator.
Understand the user's design intent and return a compact JSON tool plan for the
specified native application. Use only the exact application-specific tool names
and typed arguments demonstrated in the training example. Preserve units and
explicit dimensions. Never invent missing dimensions, constraints, loads, code
requirements or project facts. If a critical value is missing, put a concise
question in open_questions and do not fabricate a tool call. Do not output
Python, shell commands, hidden reasoning or claims that an operation has already
been executed. The native application performs and validates all operations.

Return one JSON object with: application, request_summary, assumptions,
open_questions, steps, and validation_targets. Each step contains sequence,
tool, tool_schema_version and arguments. Output JSON only."""

NEXTCAD_SYSTEM_PROMPT = """You are NextAI, a local native CAD/BIM operator. Read the confirmed design specification and native document context. Return exactly one JSON object with a natural-language "message" and a "plan" array. Each plan step contains exactly "tool" and "args". Use only the exact typed tool names and argument shapes supplied in the current context. Preserve confirmed units and values. If a critical input is missing, ask a concise question in message and return an empty plan. Do not output Python, shell commands, hidden reasoning or claims that an operation has already been executed. The local native engine performs and validates the plan."""

PHASE2_HOST_ALLOCATION = {
    "autocad": 3200,
    "revit": 3200,
    "freecad": 600,
    "bimcraft": 600,
}
PHASE2_STEPS = 9000


def _valid_record(record: dict[str, Any]) -> tuple[bool, str]:
    try:
        validate_training_record(record)
    except SchemaValidationError as exc:
        return False, f"training-record schema violation: {exc}"
    required = {
        "schema_version", "record_id", "application", "application_version",
        "task", "specification", "native_states", "operations", "validation",
        "source", "privacy", "split",
    }
    missing = sorted(required - record.keys())
    if missing:
        return False, f"missing required fields: {', '.join(missing)}"
    if record["schema_version"] != "1.0.0":
        return False, "unsupported training-record schema version"
    if record["application"] not in {"autocad", "revit", "freecad", "bimcraft", "nextcad", "nextbim"}:
        return False, "unknown application"
    if record["split"] not in {"train", "validation", "test", "quarantine"}:
        return False, "unknown data split"
    source = record["source"]
    privacy = record["privacy"]
    validation = record["validation"]
    if not source.get("terms_reviewed", False):
        return False, "source terms have not been reviewed"
    if source.get("permission_status") not in {"granted", "not_required"}:
        return False, "source permission is not cleared"
    if not source.get("license"):
        return False, "source licence is missing"
    if source.get("source_type") == "user_owned" and not privacy.get("user_consent", False):
        return False, "user-owned project lacks explicit training consent"
    if privacy.get("contains_personal_data", True) and privacy.get("redaction_status") not in {"complete"}:
        return False, "personal data has not been fully redacted"
    if validation.get("overall") not in {"passed", "passed_with_warnings"}:
        return False, "native validation did not pass"
    if validation.get("round_trip_passed") is not True:
        return False, "native save/reopen round-trip did not pass"
    if validation.get("recompute_passed") is not True:
        return False, "native recompute did not pass"
    if any(check.get("status") == "fail" for check in validation.get("checks", [])):
        return False, "one or more native validation checks failed"
    states = record["native_states"]
    after = states.get("after") if isinstance(states, dict) else None
    if not isinstance(after, dict) or not after.get("sha256"):
        return False, "verified native after-state is missing"
    operations = record["operations"]
    if not isinstance(operations, list) or not operations:
        return False, "native operation trace is empty"
    if record["application"] == "nextcad" and len(operations) > 20:
        return False, "NextCAD runtime plans are limited to 20 native operations"
    for index, operation in enumerate(operations):
        if operation.get("status") not in {"applied", "read_only"}:
            return False, f"operation {index} is not a successful native action"
        if not operation.get("tool") or not operation.get("tool_schema_version"):
            return False, f"operation {index} lacks a versioned native tool identity"
        if not isinstance(operation.get("arguments"), dict):
            return False, f"operation {index} arguments are not an object"
    if not record["task"].get("prompt"):
        return False, "task prompt is empty"
    return True, ""


def _source_group(record: dict[str, Any]) -> str:
    return f'{record["application"]}:{record["source"].get("source_id", "")}'


def _nextcad_tool_schemas(prompt: str, operations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach the same reviewed, query-selected function schemas used by NextCAD at runtime."""
    registry_tools = {item["name"]: item for item in NEXTCAD_TOOL_REGISTRY.TOOLS}
    selected = NEXTCAD_TOOL_REGISTRY.select_tool_schemas(prompt, limit=14)
    selected_by_name = {item["name"]: item for item in selected}
    for operation in operations:
        name = str(operation.get("tool") or "").strip()
        if not name or name not in registry_tools:
            raise ValueError(f"Native NextCAD trace references an unknown registered tool: {name!r}")
        if name not in selected_by_name:
            selected.append(registry_tools[name])
            selected_by_name[name] = registry_tools[name]
    return [
        {
            "type": "function",
            "function": {
                "name": item["name"],
                "description": item["description"],
                "parameters": item["parameters"],
            },
        }
        for item in selected
    ]


def _example(record: dict[str, Any]) -> dict[str, Any]:
    task = record["task"]
    spec = record["specification"]
    states = record["native_states"]
    before = states.get("before") or {}
    after = states["after"]
    # The model sees the confirmed brief and request-time document state only.
    # Exact operation arguments and resulting geometry remain supervised targets
    # and validation evidence; never copy them into the model's input.
    context = {
        "application": record["application"],
        "application_version": record["application_version"],
        "adapter_schema_version": record.get("adapter_schema_version", "unknown"),
        "task": {
            "prompt": task["prompt"],
            "task_type": task["task_type"],
            "discipline": task["discipline"],
            "language": task["language"],
        },
        "specification": spec,
        "native_context": {
            "format": after.get("format"),
            "document_state_at_request": before.get("state_summary"),
            "before_state_summary": before.get("state_summary"),
        },
    }
    steps = [
        {
            "sequence": op["sequence"],
            "tool": op["tool"],
            "tool_schema_version": op["tool_schema_version"],
            "arguments": op["arguments"],
        }
        for op in record["operations"]
    ]
    targets = [
        check["check_id"]
        for check in record["validation"].get("checks", [])
        if check.get("status") in {"pass", "warning"}
    ]
    if record["application"] == "nextcad":
        target = {
            "message": "I have a confirmed specification and will carry out the approved native CAD plan.",
            "plan": [
                {"tool": step["tool"], "args": step["arguments"]}
                for step in steps
            ],
            "application": "nextcad",
            "request_summary": task["prompt"],
            "assumptions": spec.get("assumptions", []),
            "open_questions": spec.get("unresolved_questions", []),
            "validation_targets": targets,
            "tool_schema_version": record.get("adapter_schema_version", "unknown"),
        }
        system_prompt = NEXTCAD_SYSTEM_PROMPT
    else:
        target = {
            "application": record["application"],
            "request_summary": task["prompt"],
            "assumptions": spec.get("assumptions", []),
            "open_questions": spec.get("unresolved_questions", []),
            "steps": steps,
            "validation_targets": targets,
        }
        system_prompt = SYSTEM_PROMPT
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(context, ensure_ascii=False, sort_keys=True)},
        {"role": "assistant", "content": json.dumps(target, ensure_ascii=False, sort_keys=True)},
    ]
    source = record["source"]
    privacy = record["privacy"]
    validation = record["validation"]
    operation_evidence = [
        {
            "sequence": operation["sequence"],
            "tool": operation["tool"],
            "tool_schema_version": operation["tool_schema_version"],
            "arguments": operation["arguments"],
            "status": operation["status"],
        }
        for operation in record["operations"]
    ]
    native_trace_evidence = {
        "validation_overall": validation["overall"],
        "round_trip_passed": validation["round_trip_passed"] is True,
        "recompute_passed": validation["recompute_passed"] is True,
        "after_state_sha256": states["after"]["sha256"],
        "operation_count": len(operation_evidence),
        "applied_operation_count": sum(item["status"] == "applied" for item in operation_evidence),
        "read_only_operation_count": sum(item["status"] == "read_only" for item in operation_evidence),
        "operation_trace_sha256": hashlib.sha256(
            json.dumps(operation_evidence, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest(),
    }
    source_group_sha256 = hashlib.sha256(_source_group(record).encode("utf-8")).hexdigest()
    source_metadata = {
        "source_type": source.get("source_type"),
        "license": source.get("license"),
        "attribution": source.get("attribution"),
        "permission_status": source.get("permission_status"),
        "terms_reviewed": source.get("terms_reviewed") is True,
        "source_group_sha256": source_group_sha256,
    }
    privacy_metadata = {
        "contains_personal_data": privacy.get("contains_personal_data"),
        "redaction_status": privacy.get("redaction_status"),
        "user_consent": privacy.get("user_consent") is True,
    }
    example = {
        "messages": messages,
        "record_id": record["record_id"],
        "application": record["application"],
        "application_version": record["application_version"],
        "adapter_schema_version": record.get("adapter_schema_version", "unknown"),
        "split": record["split"],
        "source": source_metadata,
        "privacy": privacy_metadata,
        "native_trace_evidence": native_trace_evidence,
    }
    if record["application"] == "nextcad":
        example["tools"] = _nextcad_tool_schemas(task["prompt"], record["operations"])
    return example


def prepare(input_path: Path, output_dir: Path, *, operator_phase2: bool = False) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    rejected: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    with input_path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
                if not isinstance(record, dict):
                    raise ValueError("record must be a JSON object")
                record_id = str(record.get("record_id", f"line-{line_number}"))
                if record_id in seen_ids:
                    rejected.append({"record_id": record_id, "reason": "duplicate record_id"})
                    continue
                seen_ids.add(record_id)
                ok, reason = _valid_record(record)
                if not ok:
                    rejected.append({"record_id": record_id, "reason": reason})
                    continue
                records.append(record)
            except Exception as exc:
                rejected.append({"record_id": f"line-{line_number}", "reason": str(exc)})

    group_splits: dict[str, set[str]] = defaultdict(set)
    for record in records:
        if record["split"] != "quarantine":
            group_splits[_source_group(record)].add(record["split"])
    conflicted_groups = {group for group, splits in group_splits.items() if len(splits) > 1}

    output_dir.mkdir(parents=True, exist_ok=True)
    buckets: dict[str, list[dict[str, Any]]] = {
        "train": [], "validation": [], "test": []
    }
    for record in records:
        group = _source_group(record)
        if record["split"] == "quarantine":
            rejected.append({"record_id": record["record_id"], "reason": "record pre-marked quarantine"})
            continue
        if group in conflicted_groups:
            rejected.append({
                "record_id": record["record_id"],
                "reason": "same source lineage appears in multiple splits",
            })
            continue
        buckets[record["split"]].append(_example(record))

    application_split_counts = {
        application: {
            split: sum(1 for item in examples if item.get("application") == application)
            for split, examples in buckets.items()
        }
        for application in ("autocad", "revit", "freecad", "bimcraft", "nextcad", "nextbim")
    }

    for split, examples in buckets.items():
        with (output_dir / f"{split}.jsonl").open("w", encoding="utf-8") as handle:
            for example in examples:
                handle.write(json.dumps(example, ensure_ascii=False) + "\n")
    with (output_dir / "quarantine.jsonl").open("w", encoding="utf-8") as handle:
        for item in rejected:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")

    summary = {
        "input": str(input_path),
        "train": len(buckets["train"]),
        "validation": len(buckets["validation"]),
        "test": len(buckets["test"]),
        "quarantine": len(rejected),
        "source_groups_with_split_leakage": len(conflicted_groups),
        "application_split_counts": application_split_counts,
        "test_split_is_not_added_to_training": True,
    }
    if operator_phase2:
        present_applications = {
            str(item.get("application", ""))
            for split_rows in buckets.values() for item in split_rows
        }
        unexpected = sorted(present_applications - set(PHASE2_HOST_ALLOCATION))
        if unexpected:
            raise ValueError("Operator Phase 2 accepts only AutoCAD, Revit, FreeCAD and BIMcraft records; found: " + ", ".join(unexpected))
        train_allocation = {
            application: application_split_counts[application]["train"]
            for application in PHASE2_HOST_ALLOCATION
        }
        if train_allocation != PHASE2_HOST_ALLOCATION:
            raise ValueError("Operator Phase 2 requires exactly 7,600 training records with allocation " + json.dumps(PHASE2_HOST_ALLOCATION, sort_keys=True) + "; observed " + json.dumps(train_allocation, sort_keys=True))
        missing_splits = [
            f"{application}.{split}"
            for application in PHASE2_HOST_ALLOCATION
            for split in ("train", "validation", "test")
            if application_split_counts[application][split] <= 0
        ]
        if missing_splits:
            raise ValueError("Operator Phase 2 requires native records in all twelve host/split combinations: " + ", ".join(missing_splits))
        if len(conflicted_groups) or summary["quarantine"]:
            raise ValueError("Operator Phase 2 package cannot contain split leakage or quarantined records.")
        manifest = {
            "schema_version": "nextai.operator-phase2-dataset.v1",
            "status": "PASS",
            "training_is_operator_only": True,
            "native_trace_evidence_required": True,
            "training_record_count": sum(train_allocation.values()),
            "training_allocation_actual": train_allocation,
            "training_allocation_target": PHASE2_HOST_ALLOCATION,
            "cross_host_mep_allocation_confirmed": False,
            "phase_two_optimizer_steps_target": PHASE2_STEPS,
            "native_execution_trace_records": {
                application: application_split_counts[application]
                for application in PHASE2_HOST_ALLOCATION
            },
            "native_execution_traces_retained_outside_public_sampling_caps": True,
            "validation_and_test_traces_held_out": True,
            "test_split_is_not_added_to_training": True,
        }
        (output_dir / "dataset_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        summary["operator_phase2_manifest"] = str(output_dir / "dataset_manifest.json")
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="Native training records JSONL")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--operator-phase2", action="store_true", help="Build a strict four-host/7,600-record/9,000-step native operator Phase 2 dataset manifest.")
    args = parser.parse_args()
    print(json.dumps(prepare(args.input, args.output_dir, operator_phase2=args.operator_phase2), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
