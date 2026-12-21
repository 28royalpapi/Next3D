#!/usr/bin/env python3
"""Add first-party dialogue-only examples to a validated native operator SFT corpus.

The dialogue examples teach communication, terminology and clarification behaviour.
They are deliberately separate from execution evidence and never increase the
7,600 reference-derived native-operation learning record count in dataset_manifest.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

HOSTS = ("autocad", "revit", "freecad", "bimcraft")
SPLITS = ("train", "validation", "test")
EXPECTED_NATIVE_ALLOCATION = {
    "autocad": 2660,
    "revit": 2660,
    "freecad": 1140,
    "bimcraft": 1140,
}
HERE = Path(__file__).resolve().parent
DEFAULT_CORPUS = HERE / "operator_dialogue_examples.v1.json"
CURRICULUM_PATH = HERE / "operator_step_curriculum.v1.json"


class DialogueDatasetError(ValueError):
    """Raised when an auxiliary dialogue corpus is invalid or unsafe to append."""


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DialogueDatasetError(f"Could not read JSON file {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise DialogueDatasetError(f"{path} must contain a JSON object.")
    return value


def _validate_corpus(corpus: dict[str, Any], curriculum: dict[str, Any]) -> list[dict[str, Any]]:
    if corpus.get("schema_version") != "nextai.operator-dialogue-corpus.v1":
        raise DialogueDatasetError("Unsupported operator dialogue corpus schema_version.")
    if corpus.get("supported_hosts") != list(HOSTS):
        raise DialogueDatasetError("Dialogue corpus must target AutoCAD, Revit, FreeCAD and BIMCraft exactly.")
    examples = corpus.get("examples")
    if not isinstance(examples, list) or not examples:
        raise DialogueDatasetError("Dialogue corpus has no examples.")
    valid_stages = set(curriculum.get("curriculum_stage_order", []))
    seen_ids: set[str] = set()
    split_counts: Counter[str] = Counter()
    stage_train_counts: Counter[str] = Counter()
    for index, example in enumerate(examples):
        if not isinstance(example, dict):
            raise DialogueDatasetError(f"examples[{index}] must be an object.")
        example_id = str(example.get("id") or "").strip()
        if not example_id or example_id in seen_ids:
            raise DialogueDatasetError(f"examples[{index}] has a missing or duplicate id.")
        seen_ids.add(example_id)
        split = example.get("split")
        if split not in SPLITS:
            raise DialogueDatasetError(f"{example_id}: split must be train, validation or test.")
        stage = example.get("stage")
        if stage not in valid_stages:
            raise DialogueDatasetError(f"{example_id}: unknown curriculum stage {stage!r}.")
        messages = example.get("messages")
        if not isinstance(messages, list) or len(messages) < 2:
            raise DialogueDatasetError(f"{example_id}: at least one user/assistant exchange is required.")
        roles: set[str] = set()
        for turn in messages:
            if not isinstance(turn, list) or len(turn) != 2:
                raise DialogueDatasetError(f"{example_id}: each message must be [role, content].")
            role, content = turn
            if role not in {"user", "assistant"} or not isinstance(content, str) or not content.strip():
                raise DialogueDatasetError(f"{example_id}: invalid message role or empty content.")
            roles.add(role)
        if not {"user", "assistant"}.issubset(roles):
            raise DialogueDatasetError(f"{example_id}: both user and assistant turns are required.")
        # Reject actual evidence-shaped fields, not ordinary prose that may discuss
        # tool schemas, object IDs or execution receipts as concepts.
        forbidden_fields = {
            "native_result", "native_object_ids", "transaction_id",
            "tool_schema", "tool_schema_hash", "native_execution_receipt",
            "execution_receipt", "native_action_receipt",
        }

        def contains_evidence_field(value: Any) -> bool:
            if isinstance(value, dict):
                for key, child in value.items():
                    if str(key).casefold() in forbidden_fields:
                        return True
                    if contains_evidence_field(child):
                        return True
            elif isinstance(value, list):
                return any(contains_evidence_field(child) for child in value)
            return False

        if contains_evidence_field(example):
            raise DialogueDatasetError(f"{example_id}: dialogue-only examples cannot contain native execution evidence.")
        split_counts[split] += 1
        if split == "train":
            stage_train_counts[stage] += 1

    if set(split_counts) != set(SPLITS):
        raise DialogueDatasetError("Dialogue corpus must have train, validation and test examples.")
    missing_train_stages = sorted(stage for stage in valid_stages if stage_train_counts[stage] < 2)
    if missing_train_stages:
        raise DialogueDatasetError(
            "Dialogue training examples must provide at least two examples in every operator stage: "
            + ", ".join(missing_train_stages)
        )
    return examples


def _render_row(
    example: dict[str, Any],
    host: str,
    corpus: dict[str, Any],
) -> dict[str, Any]:
    host_rule = corpus["host_semantic_rules"][host]
    system = (
        corpus["system_policy"]
        + "\n\nActive host: " + host.upper() + ".\n"
        + "Host-specific semantic rule: " + host_rule
        + "\n\nThis is a dialogue-only learning example. Do not claim a native operation "
          "has run; use live host inspection and genuine tool receipts for execution."
    )
    messages = [{"role": "system", "content": system}]
    messages.extend({"role": role, "content": content} for role, content in example["messages"])
    return {
        "record_id": f"operator-dialogue-{host}-{example['id']}",
        "split": example["split"],
        "split_group": f"operator-dialogue-scenario:{example['id']}",
        "application": host,
        "host_scope": [host],
        "domain": example["domain"],
        "scenario_family": f"operator_dialogue_{example['id']}",
        "curriculum_stage": example["stage"],
        "phase": "operator_phase2",
        "record_type": "operator_dialogue_only",
        "native_execution_evidence": False,
        "native_trace_record": False,
        "semantic_concepts": example.get("concepts", []),
        "images": [],
        "messages": messages,
    }


def append_dialogue_examples(
    data_dir: Path,
    corpus_path: Path = DEFAULT_CORPUS,
) -> dict[str, Any]:
    """Append deterministic dialogue rows once; refuse a modified or partial rerun."""
    data_dir = data_dir.resolve()
    manifest_path = data_dir / "dataset_manifest.json"
    dialogue_manifest_path = data_dir / "dialogue_augmentation_manifest.json"
    native_manifest = _read_json(manifest_path)
    if native_manifest.get("schema_version") != "nextai.operator-phase2-dataset.v1":
        raise DialogueDatasetError("Input must be a prepared Phase 2 operator dataset.")
    if native_manifest.get("status") != "PASS":
        raise DialogueDatasetError("Phase 2 operator dataset manifest is not PASS.")
    if native_manifest.get("training_record_count") != 7600:
        raise DialogueDatasetError("Expected exactly 7,600 reference-derived native operation learning records.")
    if native_manifest.get("training_allocation_actual") != EXPECTED_NATIVE_ALLOCATION:
        raise DialogueDatasetError("Operation reference host allocation does not match 35/35/15/15.")
    if native_manifest.get("training_evidence_class") != "reference_derived_native_operation_procedure":
        raise DialogueDatasetError("Dialogue augmentation requires the approved reference-derived operator corpus.")
    if native_manifest.get("native_trace_training_records") != 0:
        raise DialogueDatasetError("Reference-derived dialogue augmentation must not relabel documentation examples as native executions.")
    if native_manifest.get("native_host_acceptance_status") != "DEFERRED_POST_TRAINING":
        raise DialogueDatasetError("Desktop acceptance must remain an explicit post-training release gate.")
    if native_manifest.get("native_host_acceptance_actual_desktop") is not False:
        raise DialogueDatasetError("Do not fabricate actual desktop acceptance for the reference-derived training corpus.")

    corpus = _read_json(corpus_path)
    curriculum = _read_json(CURRICULUM_PATH)
    examples = _validate_corpus(corpus, curriculum)
    corpus_hash = sha256_file(corpus_path)

    split_paths = {split: data_dir / f"{split}.jsonl" for split in SPLITS}
    for split, path in split_paths.items():
        if not path.is_file() or not path.read_text(encoding="utf-8").strip():
            raise DialogueDatasetError(f"Prepared native SFT split is missing or empty: {path}")

    # Idempotent reruns are allowed only when all previously augmented files still
    # match their recorded hashes and the same dialogue corpus is being used.
    if dialogue_manifest_path.is_file():
        previous = _read_json(dialogue_manifest_path)
        if previous.get("dialogue_corpus_sha256") != corpus_hash:
            raise DialogueDatasetError("Dialogue corpus changed after augmentation; rebuild the native SFT directory.")
        for split, path in split_paths.items():
            if sha256_file(path) != previous.get("combined_split_sha256", {}).get(split):
                raise DialogueDatasetError(
                    f"{split}.jsonl changed after dialogue augmentation; refusing to append twice."
                )
        return {**previous, "already_applied": True}

    rows_by_split: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for example in examples:
        for host in HOSTS:
            rows_by_split[example["split"]].append(_render_row(example, host, corpus))

    expected_rows = {split: len([x for x in examples if x["split"] == split]) * len(HOSTS) for split in SPLITS}
    actual_rows = {split: len(rows_by_split[split]) for split in SPLITS}
    if actual_rows != expected_rows:
        raise DialogueDatasetError(f"Expanded dialogue counts mismatch: expected {expected_rows}, got {actual_rows}.")

    # Verify each host has dialogue examples in every stage of the train split.
    host_stage_counts: dict[str, Counter[str]] = {
        host: Counter() for host in HOSTS
    }
    for row in rows_by_split["train"]:
        host_stage_counts[row["host_scope"][0]][row["curriculum_stage"]] += 1
    for host in HOSTS:
        missing = [
            stage for stage in curriculum["curriculum_stage_order"]
            if host_stage_counts[host][stage] < 2
        ]
        if missing:
            raise DialogueDatasetError(
                f"{host} lacks two training dialogues in stages: {', '.join(missing)}"
            )

    # Reject any pre-existing dialogue IDs before writing.
    existing_ids: set[str] = set()
    base_split_hashes: dict[str, str] = {}
    base_split_counts: dict[str, int] = {}
    for split, path in split_paths.items():
        raw = path.read_bytes()
        base_split_hashes[split] = sha256_bytes(raw)
        lines = [line for line in raw.decode("utf-8").splitlines() if line.strip()]
        base_split_counts[split] = len(lines)
        for line_number, line in enumerate(lines, 1):
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise DialogueDatasetError(f"{split}.jsonl:{line_number} is invalid JSON: {exc}") from exc
            record_id = str(row.get("record_id") or "")
            if record_id.startswith("operator-dialogue-"):
                raise DialogueDatasetError("Dialogue records already exist but no valid augmentation manifest was found.")
            if record_id:
                existing_ids.add(record_id)

    temporary_paths: dict[str, Path] = {}
    combined_hashes: dict[str, str] = {}
    combined_counts: dict[str, int] = {}
    for split, path in split_paths.items():
        serialised_rows = []
        for row in rows_by_split[split]:
            if row["record_id"] in existing_ids:
                raise DialogueDatasetError(f"Dialogue record ID already exists: {row['record_id']}")
            serialised_rows.append(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
        base_text = path.read_text(encoding="utf-8").rstrip("\n")
        combined_text = base_text + "\n" + "\n".join(serialised_rows) + "\n"
        temporary = path.with_name(path.name + ".dialogue.tmp")
        temporary.write_text(combined_text, encoding="utf-8")
        temporary_paths[split] = temporary
        combined_hashes[split] = sha256_file(temporary)
        combined_counts[split] = base_split_counts[split] + len(rows_by_split[split])

    for split, path in split_paths.items():
        temporary_paths[split].replace(path)

    result = {
        "schema_version": "nextai.operator-dialogue-augmentation-manifest.v1",
        "status": "PASS",
        "dialogue_corpus_sha256": corpus_hash,
        "native_operation_training_records": 7600,
        "native_trace_training_records": 0,
        "training_evidence_class": "reference_derived_native_operation_procedure",
        "native_host_allocation": EXPECTED_NATIVE_ALLOCATION,
        "native_execution_records_added": 0,
        "dialogue_source_scenarios": len(examples),
        "dialogue_only_records_added": actual_rows,
        "combined_sft_record_counts": combined_counts,
        "native_split_sha256_before_augmentation": base_split_hashes,
        "combined_split_sha256": combined_hashes,
        "host_stage_training_dialogue_counts": {
            host: dict(sorted(host_stage_counts[host].items())) for host in HOSTS
        },
        "dialogue_examples_are_native_execution_evidence": False,
        "already_applied": False,
    }
    dialogue_manifest_path.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    args = parser.parse_args()
    result = append_dialogue_examples(args.data_dir, args.corpus)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
