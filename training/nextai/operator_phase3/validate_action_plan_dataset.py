"""Validate Phase 3 drawing-grounded native action-plan supervision.

Planning records are deliberately distinct from native execution receipts. This
validator checks evidence linkage and schema conformity; it does not claim that
a host executed the proposed actions.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

HOSTS = {"autocad", "revit", "freecad", "bimcraft"}
SPLITS = {"train", "validation", "test"}
SCHEMA = "nextai.phase3.drawing-to-native-action-plan.v1"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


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
    require(record.get("task_family"), f"{rid}: task_family is required")
    require(record.get("drawing_id") or (record.get("reference_image") or {}).get("drawing_id"),
            f"{rid}: drawing identity is required")
    require(record.get("discipline"), f"{rid}: discipline is required")
    require(record.get("level"), f"{rid}: drawing level is required")
    image = record.get("reference_image") or {}
    image_path = (root / str(image.get("path") or "")).resolve()
    require(image_path.is_file() and image_path.is_relative_to(root.resolve()),
            f"{rid}: reference image is missing or escapes dataset root")
    actual_hash = sha256_file(image_path)
    require(actual_hash == str(image.get("sha256") or "").lower(),
            f"{rid}: reference image SHA-256 mismatch")
    require(image_path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"},
            f"{rid}: unsupported visual input")
    interpretation = record.get("interpretation") or {}
    require(isinstance(interpretation.get("observations"), list) and interpretation["observations"],
            f"{rid}: no drawing-grounded observations")
    require(isinstance(interpretation.get("unknowns"), list),
            f"{rid}: unknowns must be explicit, including an empty list")
    require(interpretation.get("units"), f"{rid}: drawing units/unknown-unit status required")
    principles = record.get("principles_applied")
    require(isinstance(principles, list) and principles,
            f"{rid}: no Phase 3 principles linked")
    catalogue = record.get("host_capability_catalogue") or {}
    require(catalogue.get("host") == host, f"{rid}: capability catalogue host mismatch")
    require(catalogue.get("application") and catalogue.get("application_version"),
            f"{rid}: exact host application and version are required")
    require(catalogue.get("catalogue_version"), f"{rid}: capability catalogue version is required")
    tools = catalogue.get("tools")
    require(isinstance(tools, list) and tools, f"{rid}: host tool catalogue is empty")
    tool_index = {}
    for tool in tools:
        tid = str(tool.get("tool_id") or "")
        schema = tool.get("input_schema")
        require(tid and isinstance(schema, dict), f"{rid}: tool ID/schema missing")
        require(tool.get("schema_version") and tool.get("schema_sha256"),
                f"{rid}: tool schema version/hash missing")
        require(tool.get("purpose") and tool.get("preconditions") is not None
                and tool.get("side_effects") is not None and tool.get("limitations") is not None
                and tool.get("units") is not None and tool.get("verification_method"),
                f"{rid}: capability explanation incomplete for {tid}")
        canonical = json.dumps(schema, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        require(hashlib.sha256(canonical).hexdigest() == tool["schema_sha256"],
                f"{rid}: schema hash mismatch for {tid}")
        require(tid not in tool_index, f"{rid}: duplicate tool ID {tid}")
        tool_index[tid] = tool
    actions = record.get("proposed_actions")
    require(isinstance(actions, list) and actions, f"{rid}: proposed action sequence is empty")
    action_ids = set()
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
        require(action.get("expected_postconditions"), f"{rid}: action postconditions missing")
        require(action.get("verification_method"), f"{rid}: verification method missing")
        deps = action.get("depends_on", [])
        require(isinstance(deps, list) and all(dep in action_ids for dep in deps),
                f"{rid}: dependencies must refer to earlier actions only")
        action_ids.add(aid)
    review = record.get("review") or {}
    require(review.get("status") == "approved" and review.get("reviewer")
            and review.get("reviewed_at"), f"{rid}: record lacks attributable human approval")
    return {"record_id": rid, "host": host, "split": record["split"],
            "actions": len(actions), "image_sha256": actual_hash}


def validate_dataset(root: Path) -> dict[str, Any]:
    manifest_path = root / "dataset_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    require(manifest.get("schema_version") == SCHEMA, "manifest schema mismatch")
    require(manifest.get("evidence_class") == "planning_supervision",
            "manifest must identify planning supervision, not execution traces")
    records = []
    seen = set()
    image_split = {}
    host_split_counts = {split: {host: 0 for host in HOSTS} for split in SPLITS}
    for split in sorted(SPLITS):
        path = root / f"{split}.jsonl"
        require(path.is_file(), f"missing {split}.jsonl")
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            record = json.loads(line)
            result = validate_record(record, root)
            require(result["split"] == split, f"{path}:{line_no}: split mismatch")
            key = result["record_id"]
            require(key not in seen, f"duplicate record_id across dataset: {key}")
            seen.add(key)
            prior_split = image_split.setdefault(result["image_sha256"], split)
            require(prior_split == split,
                    f"reference image leakage across splits: {result['image_sha256']}")
            host_split_counts[split][result["host"]] += 1
            records.append(result)
    counts = {split: sum(r["split"] == split for r in records) for split in SPLITS}
    require(records, "planning dataset is empty")
    require(all(counts[split] > 0 for split in SPLITS),
            "train, validation and test must all contain reviewed planning records")
    for split in SPLITS:
        require(all(host_split_counts[split][host] > 0 for host in HOSTS),
                f"{split} must contain records for all four native hosts")
    declared = manifest.get("split_counts")
    require(declared == counts, f"manifest split_counts mismatch: {declared} != {counts}")
    return {"status": "PASS", "evidence_class": "planning_supervision",
            "record_count": len(records), "split_counts": counts,
            "host_counts": {host: sum(r["host"] == host for r in records) for host in HOSTS},
            "host_split_counts": host_split_counts,
            "native_execution_claimed": False}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(validate_dataset(args.data_dir), indent=2))


if __name__ == "__main__":
    main()
