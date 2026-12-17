#!/usr/bin/env python3
"""LoRA SFT trainer for the single Qwen3.5-0.8B NextAI student."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sqlite3
import tempfile
from array import array
from pathlib import Path
from typing import Any, Iterable


class IndexedJSONL:
    """Random-access JSONL dataset backed by a compact byte-offset index.

    Records are parsed on demand. The full corpus is never materialized as a
    Python list, which keeps memory use predictable for million-record training.
    Each worker process lazily owns its own file handle.
    """

    def __init__(self, path: Path):
        self.path = Path(path)
        if not self.path.is_file():
            raise FileNotFoundError(self.path)
        self.offsets = array("Q")
        with self.path.open("rb") as handle:
            while True:
                offset = handle.tell()
                line = handle.readline()
                if not line:
                    break
                if line.strip():
                    self.offsets.append(offset)
        self._handle = None
        self._pid = None

    def __len__(self) -> int:
        return len(self.offsets)

    def __getitem__(self, index: int) -> dict[str, Any]:
        if index < 0:
            index += len(self.offsets)
        if index < 0 or index >= len(self.offsets):
            raise IndexError(index)
        pid = os.getpid()
        if self._handle is None or self._pid != pid:
            self.close()
            self._handle = self.path.open("rb")
            self._pid = pid
        self._handle.seek(self.offsets[index])
        line = self._handle.readline()
        row = json.loads(line)
        if not isinstance(row, dict):
            raise ValueError(f"{self.path} record {index} is not a JSON object.")
        return row

    def __iter__(self):
        for index in range(len(self)):
            yield self[index]

    def close(self) -> None:
        if self._handle is not None:
            self._handle.close()
        self._handle = None
        self._pid = None

    def __getstate__(self):
        state = self.__dict__.copy()
        state["_handle"] = None
        state["_pid"] = None
        return state

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


def inspect_initial_adapter(
    adapter_dir: Path,
    expected_base_model: str,
    expected_lora_rank: int,
) -> dict[str, Any]:
    """Verify an earlier trained LoRA adapter for a fresh-optimizer warm start."""
    adapter_dir = Path(adapter_dir).resolve()
    config_path = adapter_dir / "adapter_config.json"
    state_path = adapter_dir / "trainer_state.json"
    if not adapter_dir.is_dir() or not config_path.is_file() or not state_path.is_file():
        raise FileNotFoundError(
            "Initial adapter must be a Trainer checkpoint directory containing "
            "adapter_config.json and trainer_state.json."
        )
    weights_path = next(
        (candidate for candidate in (
            adapter_dir / "adapter_model.safetensors",
            adapter_dir / "adapter_model.bin",
        ) if candidate.is_file()),
        None,
    )
    if weights_path is None or weights_path.stat().st_size <= 0:
        raise FileNotFoundError("Initial adapter checkpoint weights are missing or empty.")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    trainer_state = json.loads(state_path.read_text(encoding="utf-8"))
    base_model = str(config.get("base_model_name_or_path") or "").strip()
    def model_family(value: str) -> str:
        leaf = value.rstrip("/").split("/")[-1].lower()
        for suffix in ("-bnb-4bit", "-instruct"):
            if leaf.endswith(suffix):
                leaf = leaf[:-len(suffix)]
        return leaf
    if not base_model or model_family(base_model) != model_family(expected_base_model):
        raise ValueError(
            "Initial adapter base model mismatch: "
            f"expected family {model_family(expected_base_model)!r}, found "
            f"{model_family(base_model)!r} from {base_model!r}."
        )
    adapter_rank = config.get("r")
    if not isinstance(adapter_rank, int) or adapter_rank != expected_lora_rank:
        raise ValueError(
            "Initial adapter LoRA rank mismatch: "
            f"expected {expected_lora_rank}, found {adapter_rank!r}."
        )
    parent_step = int(trainer_state.get("global_step", 0))
    if parent_step < 1:
        raise ValueError("Initial adapter trainer_state.json has no positive global_step.")
    digest = hashlib.sha256()
    with weights_path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return {
        "adapter_dir": str(adapter_dir),
        "adapter_weights_file": weights_path.name,
        "adapter_weights_bytes": weights_path.stat().st_size,
        "adapter_weights_sha256": digest.hexdigest(),
        "parent_base_model": base_model,
        "requested_base_model": expected_base_model,
        "parent_optimizer_steps": parent_step,
        "lora_rank": adapter_rank,
        "warm_start_mode": "existing_lora_adapter_with_fresh_optimizer",
        "optimizer_state_reused": False,
    }


def validate_training_splits(
    train_rows: Iterable[dict[str, Any]],
    validation_rows: Iterable[dict[str, Any]],
    test_rows: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    """Fail closed on invalid records, duplicate IDs and cross-split leakage.

    Identity indexes are held in a temporary SQLite file, not large Python sets.
    This keeps validation memory bounded when the corpus grows to hundreds of
    thousands or millions of records.
    """
    splits = {
        "train": train_rows,
        "validation": validation_rows,
        "test": test_rows,
    }
    summaries = {}
    with tempfile.TemporaryDirectory(prefix="nextai-integrity-") as temp_dir:
        db_path = Path(temp_dir) / "identities.sqlite3"
        connection = sqlite3.connect(str(db_path))
        try:
            connection.execute("PRAGMA journal_mode=OFF")
            connection.execute("PRAGMA synchronous=OFF")
            connection.execute("PRAGMA temp_store=FILE")
            connection.execute("PRAGMA cache_size=-16384")
            connection.execute(
                "CREATE TABLE identities ("
                "identity TEXT NOT NULL, split TEXT NOT NULL, "
                "PRIMARY KEY (identity, split)) WITHOUT ROWID"
            )
            connection.execute(
                "CREATE TABLE record_ids ("
                "record_id TEXT NOT NULL, split TEXT NOT NULL, "
                "PRIMARY KEY (record_id, split)) WITHOUT ROWID"
            )
            connection.execute(
                "CREATE TABLE group_ids ("
                "group_type TEXT NOT NULL, group_id TEXT NOT NULL, split TEXT NOT NULL, "
                "PRIMARY KEY (group_type, group_id, split)) WITHOUT ROWID"
            )

            for split_name, rows in splits.items():
                source_path = getattr(rows, "path", None)
                corpus_root = Path(source_path).parent if source_path is not None else Path.cwd()
                record_count = 0
                image_count = 0
                domains: set[str] = set()
                split_fingerprint = hashlib.sha256()

                for index, row in enumerate(rows):
                    if not isinstance(row, dict):
                        raise ValueError(f"{split_name}[{index}] is not a JSON object.")
                    record_count += 1
                    canonical_record = json.dumps(
                        row, sort_keys=True, ensure_ascii=False, separators=(",", ":")
                    )
                    split_fingerprint.update(canonical_record.encode("utf-8"))
                    split_fingerprint.update(b"\n")
                    record_id = str(row.get("record_id") or "").strip()
                    if record_id:
                        cursor = connection.execute(
                            "INSERT OR IGNORE INTO record_ids(record_id, split) VALUES (?, ?)",
                            (record_id, split_name),
                        )
                        if cursor.rowcount == 0:
                            raise ValueError(
                                f"Duplicate record_id {record_id!r} within {split_name}."
                            )
                        connection.execute(
                            "INSERT OR IGNORE INTO identities(identity, split) VALUES (?, ?)",
                            ("record_id:" + record_id, split_name),
                        )

                    for key, group_type in (
                        ("split_group", "split_group"),
                        ("source_group_sha256", "source_group_sha256"),
                    ):
                        value = str(row.get(key) or "").strip()
                        if value:
                            connection.execute(
                                "INSERT OR IGNORE INTO group_ids(group_type, group_id, split) "
                                "VALUES (?, ?, ?)",
                                (group_type, value, split_name),
                            )
                            connection.execute(
                                "INSERT OR IGNORE INTO identities(identity, split) VALUES (?, ?)",
                                (key + ":" + value, split_name),
                            )

                    domains.add(str(row.get("domain") or "unknown"))
                    messages = row.get("messages")
                    if isinstance(messages, list):
                        roles = {
                            message.get("role")
                            for message in messages
                            if isinstance(message, dict)
                        }
                        if "user" not in roles or "assistant" not in roles:
                            raise ValueError(
                                f"{split_name} record {record_id or index!r} must contain user and assistant messages."
                            )
                        last_assistant = next(
                            (
                                message for message in reversed(messages)
                                if isinstance(message, dict) and message.get("role") == "assistant"
                            ),
                            None,
                        )
                        assistant_content = (last_assistant or {}).get("content")
                        has_text = (
                            isinstance(assistant_content, str) and bool(assistant_content.strip())
                        ) or (
                            isinstance(assistant_content, list)
                            and any(
                                isinstance(part, dict)
                                and part.get("type") in {"text", "tool_call"}
                                and (part.get("text") or part.get("tool_call"))
                                for part in assistant_content
                            )
                        ) or bool((last_assistant or {}).get("tool_calls"))
                        if not has_text:
                            raise ValueError(
                                f"{split_name} record {record_id or index!r} has no assistant target."
                            )
                        conversation_row_for_collator(row)
                    else:
                        prompt = str(row.get("prompt") or "").strip()
                        completion = str(row.get("completion") or "").strip()
                        if not prompt or not completion:
                            raise ValueError(
                                f"{split_name} record {record_id or index!r} needs non-empty prompt and completion."
                            )

                    images = row.get("images") or []
                    if not isinstance(images, list):
                        raise ValueError(
                            f"{split_name} record {record_id or index!r} images must be a JSON array."
                        )
                    for image_path in images:
                        candidate = Path(str(image_path))
                        if not candidate.is_absolute():
                            candidate = corpus_root / candidate
                        if not candidate.is_file():
                            raise FileNotFoundError(
                                f"{split_name} record {record_id or index!r} references missing image: {image_path}"
                            )
                        image_count += 1

                connection.commit()
                unique_record_ids = connection.execute(
                    "SELECT COUNT(*) FROM record_ids WHERE split = ?",
                    (split_name,),
                ).fetchone()[0]
                split_group_count = connection.execute(
                    "SELECT COUNT(*) FROM group_ids WHERE split = ? AND group_type = 'split_group'",
                    (split_name,),
                ).fetchone()[0]
                source_group_count = connection.execute(
                    "SELECT COUNT(*) FROM group_ids WHERE split = ? AND group_type = 'source_group_sha256'",
                    (split_name,),
                ).fetchone()[0]
                summaries[split_name] = {
                    "records": record_count,
                    "records_sha256": split_fingerprint.hexdigest(),
                    "unique_record_ids": unique_record_ids,
                    "split_groups": split_group_count,
                    "source_groups": source_group_count,
                    "image_files": image_count,
                    "domains": sorted(domains),
                }

            conflicts = connection.execute(
                "SELECT identity, GROUP_CONCAT(split) AS splits "
                "FROM identities GROUP BY identity HAVING COUNT(*) > 1 LIMIT 8"
            ).fetchall()
            if conflicts:
                sample = [
                    {"identity": identity, "splits": sorted(str(splits_value).split(","))}
                    for identity, splits_value in conflicts
                ]
                raise ValueError(
                    "Data leakage detected: record IDs or source/split groups occur in more than one split: "
                    + json.dumps(sample, ensure_ascii=False)
                )
        finally:
            connection.close()

    return {
        "status": "PASS",
        "cross_split_identity_conflicts": 0,
        "identity_index_storage": "temporary_disk_backed_sqlite",
        "splits": summaries,
        "test_used_for_gradient_updates": False,
    }



CURRICULUM_STAGE_ORDER = (
    # Put the highest-frequency native CAD/BIM workflows first. The next
    # stage teaches observe-plan-execute-verify and guided design intake.
    # Broader engineering foundations and disciplines follow, with integrated
    # projects last. This is a curriculum-order change, not a scope reduction.
    "cad_bim_fluency",
    "operator_methods",
    "foundations",
    "engineering_disciplines",
    "integrated_projects",
)


def curriculum_stage_for_record(row: dict[str, Any]) -> str:
    """Map a record to the progressive engineering learning stage."""
    explicit = str(row.get("curriculum_stage") or "").strip()
    if explicit in CURRICULUM_STAGE_ORDER:
        return explicit

    domain = str(row.get("domain") or "unknown").strip().lower()
    foundation_prefixes = (
        "engineering_statics_",
        "engineering_structural_axial_",
        "engineering_structural_euler_column_",
        "engineering_mechanical_torsion",
        "engineering_hydraulics_",
        "engineering_geotechnical_",
        "engineering_mechanical_gear_ratio",
        "engineering_electrical_",
        "engineering_surveying_",
        "engineering_structural_section_",
        "engineering_beam_reactions_",
        "engineering_fem_axial_",
        "engineering_pipe_continuity_",
        "civil_earthwork_",
        "construction_concrete_quantity",
        "construction_reinforcement_mass",
    )
    if domain.startswith(foundation_prefixes):
        return "foundations"

    if domain.startswith(("cad_", "bim_", "ifc_")) or domain in {
        "swiss_dwellings_floorplan",
        "ifc_model_summary",
        "ifc_element_inventory",
    }:
        return "cad_bim_fluency"

    if domain in {"nextcad_native", "nextbim_native"}:
        return "integrated_projects"
    if domain.startswith(("design_execution_", "bim_execution_")):
        return "integrated_projects"

    if domain in {"nextcad_capability_knowledge", "nextbim_capability_knowledge"}:
        return "operator_methods"
    if domain == "engineering_skill_knowledge" or domain.startswith("design_intake_"):
        return "operator_methods"

    if domain.startswith(("engineering_", "civil_", "construction_")):
        return "engineering_disciplines"

    return "engineering_disciplines"


def _allocate_weighted_counts(total: int, weights: dict[str, float]) -> dict[str, int]:
    """Allocate an exact integer total using deterministic largest remainders."""
    if total < 0:
        raise ValueError("Weighted exposure total cannot be negative.")
    weight_sum = sum(float(value) for value in weights.values())
    if not weights or abs(weight_sum - 1.0) > 1e-6:
        raise ValueError("Native operator host weights must sum to exactly 1.0.")
    raw = {host: total * float(weight) for host, weight in weights.items()}
    counts = {host: int(value) for host, value in raw.items()}
    remainder = total - sum(counts.values())
    order = sorted(
        weights,
        key=lambda host: (raw[host] - counts[host], -list(weights).index(host)),
        reverse=True,
    )
    for host in order[:remainder]:
        counts[host] += 1
    return counts


def build_native_operator_replay_indices(
    rows: Iterable[dict[str, Any]],
    *,
    host_weights: dict[str, float],
    replay_count: int,
    seed: int,
    max_replays_per_source: int = 4,
) -> tuple[list[int], dict[str, Any]]:
    """Sample only verified successful native execution records by host target.

    The source examples remain present once in the main progressive course.
    This separate replay stream deliberately reinforces real native operations,
    not L0 schematic lessons or ordinary answer-only engineering records.
    """
    if replay_count < 0:
        raise ValueError("Native operator replay count cannot be negative.")
    if max_replays_per_source < 1:
        raise ValueError("max_replays_per_source must be positive.")
    if replay_count == 0:
        return [], {
            "requested_exposures": 0,
            "exposures": 0,
            "host_exposures": {host: 0 for host in host_weights},
            "source_records_by_host": {host: 0 for host in host_weights},
            "max_replays_per_source": max_replays_per_source,
        }

    buckets: dict[str, list[int]] = {host: [] for host in host_weights}
    for index, row in enumerate(rows):
        evidence = row.get("operator_training_evidence")
        if not isinstance(evidence, dict):
            continue
        if evidence.get("native_execution_trace") is not True:
            continue
        # Replay only the complete closed-loop episode. A successful write
        # without its live workspace observation and schema-grounded tool-use
        # context is not a useful operator trajectory.
        if evidence.get("workspace_observation") is not True:
            continue
        if evidence.get("tool_use_episode") is not True:
            continue
        host = str(evidence.get("host_id") or "").strip().lower()
        if host in buckets:
            buckets[host].append(index)

    missing = [host for host, indices in buckets.items() if not indices]
    if missing:
        raise RuntimeError(
            "Native operator replay is enabled but verified successful execution "
            "records are missing for: " + ", ".join(missing)
        )

    # Cap repetitions per source trajectory to limit overfitting. The actual
    # replay amount grows automatically as more real host traces are collected.
    max_total_by_host = {
        host: int((len(indices) * max_replays_per_source) / float(host_weights[host]))
        for host, indices in buckets.items()
    }
    effective_count = min(replay_count, min(max_total_by_host.values()))
    target_counts = _allocate_weighted_counts(effective_count, host_weights)
    rng = random.Random(seed)
    replay: list[int] = []
    for host, target in target_counts.items():
        source = list(buckets[host])
        rng.shuffle(source)
        full_cycles, remainder = divmod(target, len(source))
        selected: list[int] = []
        for cycle_index in range(full_cycles):
            cycle = list(source)
            rng.shuffle(cycle)
            selected.extend(cycle)
        if remainder:
            selected.extend(rng.sample(source, remainder))
        replay.extend(selected)
    rng.shuffle(replay)

    return replay, {
        "requested_exposures": replay_count,
        "exposures": len(replay),
        "host_exposures": target_counts,
        "source_records_by_host": {host: len(indices) for host, indices in buckets.items()},
        "max_replays_per_source": max_replays_per_source,
        "was_capped_to_avoid_overfitting": len(replay) < replay_count,
    }


def _spread_order_to_budget(indices: list[int], target_count: int) -> list[int]:
    """Choose a deterministic, evenly spread subset without duplicating records."""
    if target_count < 0:
        raise ValueError("Training exposure target cannot be negative.")
    if target_count > len(indices):
        raise RuntimeError(
            f"Training budget needs {target_count} base exposures, but only "
            f"{len(indices)} progressive base exposures are available."
        )
    if target_count == len(indices):
        return list(indices)
    if target_count == 0:
        return []
    count = len(indices)
    return [
        indices[min(count - 1, ((2 * position + 1) * count) // (2 * target_count))]
        for position in range(target_count)
    ]


def _interleave_operator_replay(
    base_order: list[int],
    replay_order: list[int],
    *,
    chunk_size: int,
) -> list[int]:
    """Spread native execution replay evenly through the bounded training window."""
    if not replay_order:
        return list(base_order)
    if not base_order:
        raise ValueError("Native operator replay requires base curriculum exposures.")
    result: list[int] = []
    cursor = 0
    previous_target = 0
    total_base = len(base_order)
    total_replay = len(replay_order)
    for offset in range(0, total_base, chunk_size):
        chunk = base_order[offset:offset + chunk_size]
        result.extend(chunk)
        cumulative_base = offset + len(chunk)
        cumulative_target = int(round(cumulative_base * total_replay / total_base))
        insert_count = cumulative_target - previous_target
        if insert_count:
            result.extend(replay_order[cursor:cursor + insert_count])
            cursor += insert_count
        previous_target = cumulative_target
    if cursor != total_replay:
        raise RuntimeError("Native operator replay interleave did not consume its exact exposure budget.")
    return result


def build_progressive_curriculum_order(
    rows: Iterable[dict[str, Any]],
    *,
    seed: int = 3407,
    replay_fraction: float = 0.10,
    replay_chunk_size: int = 32,
    operator_replay_fraction: float = 0.0,
    host_weights: dict[str, float] | None = None,
    training_exposure_limit: int | None = None,
) -> tuple[list[int], dict[str, Any]]:
    """Build a progressive course and, for bounded runs, an exact exposure budget.

    When training_exposure_limit is provided, the returned index list has that
    exact length. It samples base-corpus examples across the complete progressive
    order, then interleaves the requested share of genuine native execution traces
    throughout the actual training window. A 50% operator setting therefore means
    50% of examples the optimizer will see, not 50% of an unconsumed full epoch.
    """
    if not 0.0 <= replay_fraction <= 0.5:
        raise ValueError("replay_fraction must be between 0 and 0.5.")
    if replay_chunk_size < 1:
        raise ValueError("replay_chunk_size must be positive.")
    if not 0.0 <= operator_replay_fraction <= 1.0:
        raise ValueError("operator_replay_fraction must be between 0 and 1.")
    if operator_replay_fraction > 0 and not host_weights:
        raise ValueError("Verified native operator replay requires host weights.")
    if training_exposure_limit is not None and (
        isinstance(training_exposure_limit, bool) or training_exposure_limit < 1
    ):
        raise ValueError("training_exposure_limit must be a positive integer.")

    stage_indices: dict[str, list[int]] = {
        stage: [] for stage in CURRICULUM_STAGE_ORDER
    }
    domain_counts: dict[str, dict[str, int]] = {
        stage: {} for stage in CURRICULUM_STAGE_ORDER
    }
    record_fingerprint = hashlib.sha256()
    for index, row in enumerate(rows):
        stage = curriculum_stage_for_record(row)
        stage_indices[stage].append(index)
        domain = str(row.get("domain") or "unknown")
        domain_counts[stage][domain] = domain_counts[stage].get(domain, 0) + 1
        # Hash the full canonical JSON record so a resumed checkpoint cannot
        # silently attach to a changed corpus with the same number of rows.
        canonical_record = json.dumps(
            row, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        )
        record_fingerprint.update(canonical_record.encode("utf-8"))
        record_fingerprint.update(b"\n")

    rng = random.Random(seed)
    for stage_index, stage in enumerate(CURRICULUM_STAGE_ORDER):
        random.Random(seed + 1009 * (stage_index + 1)).shuffle(stage_indices[stage])

    ordered_indices: list[int] = []
    prior_indices: list[int] = []
    unique_row_count = len(rows)  # IndexedJSONL exposes an inexpensive constant-time length.
    stage_reports: dict[str, Any] = {}
    replay_total = 0

    for stage in CURRICULUM_STAGE_ORDER:
        current = stage_indices[stage]
        stage_start = len(ordered_indices)
        replay_count = 0

        for offset in range(0, len(current), replay_chunk_size):
            chunk = current[offset:offset + replay_chunk_size]
            ordered_indices.extend(chunk)
            if prior_indices and replay_fraction > 0 and chunk:
                replay_size = max(1, int(round(len(chunk) * replay_fraction)))
                replay = [rng.choice(prior_indices) for _ in range(replay_size)]
                ordered_indices.extend(replay)
                replay_count += len(replay)

        replay_total += replay_count
        stage_reports[stage] = {
            "unique_records": len(current),
            "replay_records_inserted_after_stage_chunks": replay_count,
            "ordered_positions_added": len(ordered_indices) - stage_start,
            "domain_counts": dict(sorted(domain_counts[stage].items())),
        }
        prior_indices.extend(current)

    assigned_record_count = sum(len(stage_indices[stage]) for stage in CURRICULUM_STAGE_ORDER)
    if assigned_record_count != unique_row_count:
        raise RuntimeError(
            f"Progressive curriculum assigned {assigned_record_count} of {unique_row_count} records."
        )
    if len(ordered_indices) < unique_row_count:
        raise RuntimeError("Progressive curriculum ordering dropped one or more training records.")

    # A bounded run must distribute native operator examples across the
    # exact records the optimiser will consume. Do not spread a small replay
    # pool over an unconsumed 300k+ record epoch.
    native_operator_manifest: dict[str, Any] = {
        "requested_exposures": 0,
        "exposures": 0,
        "host_exposures": {host: 0 for host in (host_weights or {})},
        "source_records_by_host": {host: 0 for host in (host_weights or {})},
        "max_replays_per_source": 4,
    }
    base_exposures_selected = len(ordered_indices)
    if training_exposure_limit is not None:
        total_budget = int(training_exposure_limit)
        target_operator_exposures = int(round(total_budget * operator_replay_fraction))
        target_base_exposures = total_budget - target_operator_exposures
        base_order = _spread_order_to_budget(ordered_indices, target_base_exposures)
        base_exposures_selected = len(base_order)

        native_replay: list[int] = []
        if target_operator_exposures > 0:
            native_replay, native_operator_manifest = build_native_operator_replay_indices(
                rows,
                host_weights=host_weights or {},
                replay_count=target_operator_exposures,
                seed=seed + 7919,
            )
            if len(native_replay) != target_operator_exposures:
                raise RuntimeError(
                    "NATIVE_OPERATOR_REPLAY_BUDGET_NOT_MET: "
                    f"requested {target_operator_exposures} distinct-trace-capped exposures, "
                    f"available {len(native_replay)}. Increase real host trace volume; "
                    "do not raise the per-trace replay cap."
                )
        ordered_indices = _interleave_operator_replay(
            base_order, native_replay, chunk_size=replay_chunk_size
        )
        native_operator_manifest["target_fraction_of_training_budget"] = operator_replay_fraction
        native_operator_manifest["effective_fraction_of_training_budget"] = (
            len(native_replay) / len(ordered_indices) if ordered_indices else 0.0
        )
        native_operator_manifest["training_exposure_limit"] = total_budget
        native_operator_manifest["base_exposures_selected"] = base_exposures_selected
        native_operator_manifest["replay_exposures_inserted"] = len(native_replay)
    elif operator_replay_fraction > 0:
        # Full-epoch compatibility mode. This mode reports the achieved share,
        # which may be much lower than requested when real trace volume is small.
        requested_replay_count = int(round(len(ordered_indices) * operator_replay_fraction))
        native_replay, native_operator_manifest = build_native_operator_replay_indices(
            rows,
            host_weights=host_weights or {},
            replay_count=requested_replay_count,
            seed=seed + 7919,
        )
        effective_replay_fraction = (
            len(native_replay) / len(ordered_indices) if ordered_indices else 0.0
        )
        native_operator_manifest["effective_fraction_of_base_order"] = effective_replay_fraction
        ordered_indices = _interleave_operator_replay(
            ordered_indices, native_replay, chunk_size=replay_chunk_size
        )
    order_digest = hashlib.sha256()
    for index in ordered_indices:
        order_digest.update(str(index).encode("ascii"))
        order_digest.update(b",")

    manifest = {
        "schedule_version": 1,
        "stage_order": list(CURRICULUM_STAGE_ORDER),
        "stages": stage_reports,
        "unique_training_records": len(rows),
        "training_records_sha256": record_fingerprint.hexdigest(),
        "ordered_training_exposures": len(ordered_indices),
        "training_exposure_limit": training_exposure_limit,
        "base_exposures_selected_for_budget": base_exposures_selected,
        "spaced_replay_exposures": replay_total,
        "replay_fraction_per_chunk": replay_fraction,
        "replay_chunk_size": replay_chunk_size,
        "operator_replay_fraction_of_base_order": (
            operator_replay_fraction if training_exposure_limit is None else None
        ),
        "operator_replay_fraction_of_training_budget": (
            operator_replay_fraction if training_exposure_limit is not None else None
        ),
        "operator_replay_host_weights": dict(host_weights or {}),
        "native_operator_replay": native_operator_manifest,
        "sampler": (
            "progressive_spread_bounded_training_window_with_native_operator_replay"
            if training_exposure_limit is not None
            else "progressive_full_epoch_with_interleaved_native_operator_replay"
        ),
        "seed": seed,
        "ordered_index_sha256": order_digest.hexdigest(),
        "method": "Progressive stage blocks with deterministic spaced rehearsal of prior stages",
    }
    return ordered_indices, manifest


def validate_resume_compatibility(
    previous_config: dict[str, Any],
    current_config: dict[str, Any],
) -> None:
    """Require the identical model, data, schedule and optimizer setup on resume."""
    scalar_keys = (
        "base_model",
        "num_train_epochs",
        "max_seq_length",
        "batch_size",
        "gradient_accumulation",
        "learning_rate",
        "lora_rank",
        "precision",
        "seed",
        "train_sampling_strategy",
    )
    differences = [
        key for key in scalar_keys
        if previous_config.get(key) != current_config.get(key)
    ]

    # A resumed run may extend its positive optimizer-step ceiling, but must
    # never reduce it or silently switch between bounded and full-epoch modes.
    previous_max_steps = int(previous_config.get("max_steps", -1))
    current_max_steps = int(current_config.get("max_steps", -1))
    if previous_max_steps != current_max_steps:
        extending_bounded_run = (
            previous_max_steps > 0 and current_max_steps > previous_max_steps
        )
        if not extending_bounded_run:
            differences.append("max_steps")

    previous_schedule = previous_config.get("curriculum_schedule") or {}
    current_schedule = current_config.get("curriculum_schedule") or {}
    schedule_keys = (
        "stage_order",
        "training_records_sha256",
        "ordered_index_sha256",
        "replay_fraction_per_chunk",
        "replay_chunk_size",
        "operator_replay_fraction_of_base_order",
        "operator_replay_fraction_of_training_budget",
        "training_exposure_limit",
        "operator_replay_host_weights",
        "native_operator_replay",
        "seed",
    )
    differences.extend(
        "curriculum_schedule." + key
        for key in schedule_keys
        if previous_schedule.get(key) != current_schedule.get(key)
    )

    previous_splits = (previous_config.get("data_integrity") or {}).get("splits") or {}
    current_splits = (current_config.get("data_integrity") or {}).get("splits") or {}
    for split in ("train", "validation", "test"):
        if previous_splits.get(split, {}).get("records_sha256") != current_splits.get(split, {}).get("records_sha256"):
            differences.append("data_integrity.splits." + split + ".records_sha256")

    if differences:
        raise ValueError(
            "Checkpoint resume refused because the run configuration or corpus changed: "
            + ", ".join(sorted(set(differences)))
        )

def conversation_row_for_collator(
    row: dict[str, Any],
    image_loader=None,
) -> dict[str, Any]:
    """Preserve tool schemas and attach real image assets when a message record has them."""
    messages = row.get("messages")
    if not isinstance(messages, list):
        raise ValueError("A conversational training record must contain a messages list.")
    normalized = []
    for message in messages:
        if not isinstance(message, dict) or not isinstance(message.get("role"), str):
            raise ValueError("Each conversational message needs a role.")
        item = dict(message)
        if isinstance(item.get("content"), str):
            item["content"] = [{"type": "text", "text": item["content"]}]
        normalized.append(item)

    image_paths = [str(path) for path in (row.get("images") or [])]
    if image_paths and image_loader is not None:
        user_index = next(
            (index for index, message in enumerate(normalized) if message["role"] == "user"),
            None,
        )
        if user_index is None:
            raise ValueError("A multimodal conversational record must contain a user message.")
        user_message = normalized[user_index]
        content = user_message.get("content")
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        if not isinstance(content, list):
            raise ValueError("A multimodal user message must have string or list content.")

        loaded_images = [
            {"type": "image", "image": image_loader(path)}
            for path in image_paths
        ]
        rebuilt = []
        image_index = 0
        placeholder_count = 0
        for part in content:
            if isinstance(part, dict) and part.get("type") == "image":
                placeholder_count += 1
                if image_index >= len(loaded_images):
                    raise ValueError("The message contains more image placeholders than image assets.")
                rebuilt.append(loaded_images[image_index])
                image_index += 1
            else:
                rebuilt.append(part)
        if placeholder_count == 0:
            rebuilt = loaded_images + rebuilt
        elif image_index < len(loaded_images):
            rebuilt = loaded_images[image_index:] + rebuilt
        user_message["content"] = rebuilt

    result = {"messages": normalized}
    template_kwargs = dict(row.get("chat_template_kwargs") or {})
    tools = row.get("tools")
    if tools is not None:
        if not isinstance(tools, list) or not tools:
            raise ValueError("The tools field must be a non-empty function-schema list.")
        template_kwargs["tools"] = tools
    if template_kwargs:
        result["chat_template_kwargs"] = template_kwargs
    return result



def conversation_batch_for_collator(
    conversations: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build a Hugging Face transform batch in the per-example shape Unsloth expects.

    Dataset.set_transform receives and returns batches. Each output row must expose
    its messages as a list of role-bearing message objects. Wrapping the existing
    conversation object inside another messages list creates a nested dictionary
    after Dataset scalar unbatching and makes Unsloth fail before optimizer step 1.
    """
    batch_messages: list[list[dict[str, Any]]] = []
    batch_template_kwargs: list[dict[str, Any]] = []
    for index, conversation in enumerate(conversations):
        if not isinstance(conversation, dict):
            raise ValueError(f"Collator conversation {index} must be an object.")
        messages = conversation.get("messages")
        if not isinstance(messages, list) or not messages:
            raise ValueError(
                f"Collator conversation {index} must contain a non-empty messages list."
            )
        if not isinstance(messages[0], dict) or not messages[0].get("role"):
            raise ValueError(
                f"Collator conversation {index} must start with a role-bearing message."
            )
        template_kwargs = conversation.get("chat_template_kwargs") or {}
        if not isinstance(template_kwargs, dict):
            raise ValueError(
                f"Collator conversation {index} chat_template_kwargs must be an object."
            )
        batch_messages.append(messages)
        batch_template_kwargs.append(dict(template_kwargs))
    return {
        "messages": batch_messages,
        "chat_template_kwargs": batch_template_kwargs,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--base-model", default="Qwen/Qwen3.5-0.8B")
    parser.add_argument("--initial-adapter", type=Path, help="Warm-start from an existing LoRA Trainer checkpoint while creating a fresh optimizer.")
    parser.add_argument("--max-steps", type=int, default=-1,
                        help="Set -1 to train for complete epochs; a positive value runs a bounded smoke/debug pass.")
    parser.add_argument("--num-train-epochs", type=float, default=1.0)
    parser.add_argument("--max-seq-length", type=int, default=2048)
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--gradient-accumulation", type=int, default=8)
    parser.add_argument("--learning-rate", type=float, default=1.0e-4)
    parser.add_argument("--lora-rank", type=int, default=16)
    parser.add_argument("--seed", type=int, default=3407)
    parser.add_argument("--curriculum-replay-fraction", type=float, default=0.10)
    parser.add_argument("--curriculum-replay-chunk-size", type=int, default=32)
    parser.add_argument("--operator-replay-fraction", type=float, default=0.0,
                        help="Fraction of the actual bounded training exposure window drawn only from verified successful native execution traces; stratified by audited host_training_weights. Full-epoch mode reports the achieved ratio.")
    parser.add_argument("--skip-gguf", action="store_true")
    parser.add_argument(
        "--skip-evaluation",
        action="store_true",
        help="Skip the full held-out validation sweep for a bounded GPU pilot; training loss and optimizer-step evidence are still recorded.",
    )
    parser.add_argument(
        "--resume-from-checkpoint", type=Path,
        help="Resume the same training run from a Trainer checkpoint directory.",
    )
    parser.add_argument("--save-merged-model", action="store_true",
                        help="Save a temporary merged 16-bit checkpoint for vision-projector Q8 export.")
    args = parser.parse_args()

    if args.max_steps == 0 or args.max_steps < -1 or args.num_train_epochs <= 0:
        parser.error("max-steps must be -1 or positive, and epochs must be positive")
    if args.batch_size < 1 or args.gradient_accumulation < 1:
        parser.error("batch size and gradient accumulation must be positive")
    if not 0.0 <= args.operator_replay_fraction <= 1.0:
        parser.error("--operator-replay-fraction must be between 0 and 1")

    if args.initial_adapter is not None and args.resume_from_checkpoint is not None:
        parser.error("--initial-adapter and --resume-from-checkpoint are mutually exclusive.")
    initial_adapter_info = None
    if args.initial_adapter is not None:
        try:
            initial_adapter_info = inspect_initial_adapter(
                args.initial_adapter, args.base_model, args.lora_rank
            )
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            parser.error(f"Initial adapter validation failed: {exc}")

    train_rows = IndexedJSONL(args.data_dir / "train.jsonl")
    validation_rows = IndexedJSONL(args.data_dir / "validation.jsonl")
    test_path = args.data_dir / "test.jsonl"
    test_rows = IndexedJSONL(test_path) if test_path.is_file() else []
    if not train_rows or not validation_rows:
        raise RuntimeError("Training and validation JSONL must both be non-empty.")
    integrity = validate_training_splits(train_rows, validation_rows, test_rows)
    print("NEXTAI DATA INTEGRITY PASS: " + json.dumps(integrity, ensure_ascii=False))
    corpus_manifest_path = args.data_dir / "manifest.json"
    corpus_manifest = (
        json.loads(corpus_manifest_path.read_text(encoding="utf-8"))
        if corpus_manifest_path.is_file() else {}
    )
    operator_host_weights = corpus_manifest.get("host_training_weights") or {}
    if args.operator_replay_fraction > 0:
        if corpus_manifest.get("operator_evidence_artifacts_verified") is not True:
            raise RuntimeError(
                "Verified native operator replay requires file/hash-verified evidence receipts in manifest.json."
            )
        if not isinstance(operator_host_weights, dict) or not operator_host_weights:
            raise RuntimeError("Verified native operator replay requires audited per-host weights.")
    training_exposure_limit = (
        args.max_steps * args.batch_size * args.gradient_accumulation
        if args.max_steps > 0 else None
    )
    training_indices, curriculum_manifest = build_progressive_curriculum_order(
        train_rows,
        seed=args.seed,
        replay_fraction=args.curriculum_replay_fraction,
        replay_chunk_size=args.curriculum_replay_chunk_size,
        operator_replay_fraction=args.operator_replay_fraction,
        host_weights=operator_host_weights if args.operator_replay_fraction > 0 else None,
        training_exposure_limit=training_exposure_limit,
    )
    if training_exposure_limit is not None and len(training_indices) != training_exposure_limit:
        raise RuntimeError(
            f"Training sampler produced {len(training_indices)} exposures; "
            f"expected the complete bounded budget {training_exposure_limit}."
        )
    print("NEXTAI PROGRESSIVE CURRICULUM: " + json.dumps(curriculum_manifest, ensure_ascii=False))

    # Fail before downloading the model if no CUDA device is available.
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError(
            "CUDA GPU not available. Qwen3.5 LoRA must run in an authorised GPU "
            "environment; no CPU fallback or QLoRA substitution is attempted."
        )

    from PIL import Image
    from unsloth import FastVisionModel
    from unsloth.trainer import UnslothVisionDataCollator
    from trl import SFTConfig, SFTTrainer
    from datasets import Dataset

    def resolve_image_path(path: str | Path) -> Path:
        candidate = Path(path)
        return candidate if candidate.is_absolute() else args.data_dir / candidate

    class ConversationDataset:
        """Hugging Face Arrow Dataset with lazy conversation/image materialization.

        TRL's SFTTrainer validates the dataset type and rejects a plain PyTorch
        Dataset. Keep only compact row indices in Arrow storage; decode JSONL
        records and load image files on demand during collation.
        """
        def __new__(cls, rows, indices=None):
            selected_indices = (
                list(indices) if indices is not None else list(range(len(rows)))
            )
            dataset = Dataset.from_dict({"row_index": selected_indices})

            def materialize(batch):
                conversations = []
                for row_index in batch["row_index"]:
                    row = rows[int(row_index)]
                    if isinstance(row.get("messages"), list):
                        def load_image(path):
                            with Image.open(resolve_image_path(path)) as image:
                                return image.convert("RGB").copy()
                        conversation = conversation_row_for_collator(
                            row,
                            image_loader=load_image if row.get("images") else None,
                        )
                    else:
                        content = []
                        for image_path in row.get("images") or []:
                            with Image.open(resolve_image_path(image_path)) as image:
                                content.append({
                                    "type": "image",
                                    "image": image.convert("RGB").copy(),
                                })
                        prompt = str(row.get("prompt") or "")
                        completion = str(row.get("completion") or "")
                        if content:
                            content.append({"type": "text", "text": prompt})
                            user_content = content
                        else:
                            user_content = prompt
                        messages = []
                        system = str(row.get("system") or "")
                        if system:
                            messages.append({"role": "system", "content": system})
                        messages.extend([
                            {"role": "user", "content": user_content},
                            {
                                "role": "assistant",
                                "content": [{"type": "text", "text": completion}],
                            },
                        ])
                        conversation = {"messages": messages}
                    conversations.append(conversation)
                return conversation_batch_for_collator(conversations)

            dataset.set_transform(materialize)
            return dataset


    # Unsloth recognizes a PEFT adapter directory and restores its exact base
    # model plus trainable adapter weights. This warm-start path deliberately
    # does not restore the old Trainer optimizer/scheduler state.
    model_source = (
        str(args.initial_adapter.resolve())
        if args.initial_adapter is not None else args.base_model
    )
    model, tokenizer = FastVisionModel.from_pretrained(
        model_name=model_source,
        max_seq_length=args.max_seq_length,
        load_in_4bit=False,
        use_gradient_checkpointing="unsloth",
    )
    if args.initial_adapter is None:
        model = FastVisionModel.get_peft_model(
            model,
            # CAD is visual as well as parametric. Adapt the vision pathway with
            # LoRA too, while preserving the frozen base weights and compact export.
            finetune_vision_layers=True,
            finetune_language_layers=True,
            finetune_attention_modules=True,
            finetune_mlp_modules=True,
            r=args.lora_rank,
            lora_alpha=args.lora_rank,
            lora_dropout=0,
            bias="none",
            random_state=args.seed,
            use_rslora=False,
        )
    elif not getattr(model, "peft_config", None):
        raise RuntimeError(
            "Unsloth did not attach the verified initial adapter. "
            "Refusing to create a new adapter on untouched base weights."
        )
    FastVisionModel.for_training(model)

    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    gpu_capability = torch.cuda.get_device_capability(0)
    # T4 is compute capability 7.5: it supports FP16, but not native BF16.
    # is_bf16_supported() may report emulation on some PyTorch builds, so gate
    # BF16 on native hardware capability instead of that broad helper alone.
    use_bf16 = gpu_capability[0] >= 8 and bool(torch.cuda.is_bf16_supported())
    use_fp16 = not use_bf16
    if gpu_capability[0] < 7:
        raise RuntimeError(f"Unsupported CUDA capability for this training profile: {gpu_capability}")
    starting_global_step = 0
    if args.resume_from_checkpoint is not None:
        state_path = args.resume_from_checkpoint / "trainer_state.json"
        if state_path.is_file():
            state_data = json.loads(state_path.read_text(encoding="utf-8"))
            starting_global_step = int(state_data.get("global_step", 0))
    run_config = {
        "base_model": args.base_model,
        "model_source": model_source,
        "warm_start": initial_adapter_info,
        "method": "LoRA supervised fine-tuning with Unsloth-managed precision",
        "max_steps": args.max_steps,
        "global_step_at_start": starting_global_step,
        "num_train_epochs": args.num_train_epochs,
        "max_seq_length": args.max_seq_length,
        "resume_from_checkpoint": str(args.resume_from_checkpoint) if args.resume_from_checkpoint else None,
        "batch_size": args.batch_size,
        "gradient_accumulation": args.gradient_accumulation,
        "effective_batch_size": args.batch_size * args.gradient_accumulation,
        "learning_rate": args.learning_rate,
        "lora_rank": args.lora_rank,
        "precision": "bf16" if use_bf16 else "fp16",
        "gpu_compute_capability": list(gpu_capability),
        "bf16_enabled": use_bf16,
        "fp16_enabled": use_fp16,
        "seed": args.seed,
        "curriculum_schedule": curriculum_manifest,
        "unique_training_records": len(train_rows),
        "ordered_training_exposures": len(training_indices),
        "training_exposure_limit": training_exposure_limit,
        "spaced_replay_exposures": curriculum_manifest["spaced_replay_exposures"],
        "train_sampling_strategy": "sequential_with_interleaved_native_operator_replay",
        "operator_replay_fraction": args.operator_replay_fraction,
        "operator_replay_achieved_fraction": (curriculum_manifest.get("native_operator_replay") or {}).get("effective_fraction_of_training_budget", (curriculum_manifest.get("native_operator_replay") or {}).get("effective_fraction_of_base_order", 0.0)),
        "operator_host_weights": operator_host_weights if args.operator_replay_fraction > 0 else {},
        "data_integrity": integrity,
        "data_loading_strategy": "Indexed JSONL byte offsets with on-demand record parsing",
        "training_record_count": len(train_rows),
        "validation_record_count": len(validation_rows),
        "held_out_test_record_count": len(test_rows),
        "test_set_used_for_training": False,
    }
    if args.resume_from_checkpoint is not None:
        previous_config_path = output / "training_config.json"
        if not previous_config_path.is_file():
            raise FileNotFoundError(
                "Cannot safely resume without the original training_config.json in the run output directory."
            )
        previous_config = json.loads(previous_config_path.read_text(encoding="utf-8"))
        validate_resume_compatibility(previous_config, run_config)

    (output / "curriculum_schedule.json").write_text(
        json.dumps(curriculum_manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (output / "training_config.json").write_text(
        json.dumps(run_config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    config = SFTConfig(
        output_dir=str(output / "checkpoints"),
        max_length=args.max_seq_length,
        max_steps=args.max_steps,
        num_train_epochs=args.num_train_epochs,
        bf16=use_bf16,
        # Use native BF16 on Ampere+ and FP16 on T4/Turing and earlier
        # supported CUDA devices. Never rely on BF16 emulation for T4.
        fp16=use_fp16,
        per_device_train_batch_size=args.batch_size,
        gradient_accumulation_steps=args.gradient_accumulation,
        learning_rate=args.learning_rate,
        warmup_steps=20,
        logging_steps=10,
        save_strategy="steps",
        save_steps=100,
        save_total_limit=2,
        optim="adamw_8bit",
        weight_decay=0.01,
        lr_scheduler_type="cosine",
        seed=args.seed,
        train_sampling_strategy="sequential",
        shuffle_dataset=False,
        report_to="none",
        remove_unused_columns=False,
        dataset_text_field="",
        dataset_kwargs={"skip_prepare_dataset": True},
    )
    trainer = SFTTrainer(
        model=model,
        tokenizer=tokenizer,
        data_collator=UnslothVisionDataCollator(model, tokenizer),
        train_dataset=ConversationDataset(train_rows, indices=training_indices),
        eval_dataset=ConversationDataset(validation_rows),
        args=config,
    )
    if args.resume_from_checkpoint is not None and not args.resume_from_checkpoint.is_dir():
        raise FileNotFoundError(
            f"Resume checkpoint directory does not exist: {args.resume_from_checkpoint}"
        )
    train_metrics = trainer.train(
        resume_from_checkpoint=(
            str(args.resume_from_checkpoint) if args.resume_from_checkpoint else None
        )
    )
    eval_metrics = (
        {
            "status": "SKIPPED_FOR_BOUNDED_PILOT",
            "evaluated_records": 0,
            "reason": "Full-corpus validation is deferred so the bounded GPU pilot can complete within the free runtime window.",
        }
        if args.skip_evaluation
        else trainer.evaluate()
    )

    # Domain-level generative evaluation runs once after training, in the
    # orchestration stage. Do not run a second full validation pass for every
    # domain from inside the trainer.
    validation_by_domain = {
        "status": "PENDING_POST_TRAINING_EVALUATION",
        "domains": integrity["splits"]["validation"]["domains"],
    }
    # Do not inspect held-out test outputs during fine-tuning. The independent
    # base-versus-candidate test comparison is run only after the candidate is
    # fully trained, using the separate post-training evaluation orchestrator.
    test_by_domain = {
        "status": "PENDING_POST_TRAINING",
        "records": len(test_rows),
        "evaluated_during_training": False,
    }

    adapter_dir = output / "adapter"
    model.save_pretrained(str(adapter_dir))
    tokenizer.save_pretrained(str(adapter_dir))

    merged_dir = None
    if args.save_merged_model:
        merged_dir = output / "merged_16bit"
        model.save_pretrained_merged(
            str(merged_dir), tokenizer, save_method="merged_16bit"
        )

    result = {
        "base_model": args.base_model,
        "warm_start": initial_adapter_info,
        "global_step": int(trainer.state.global_step),
        "optimizer_steps_completed": int(trainer.state.global_step),
        "method": "LoRA SFT with Unsloth-managed precision",
        "vision_encoder_weights_frozen": False,
        "vision_encoder_lora_adapted": True,
        "language_layers_trainable": True,
        "train_records": len(train_rows),
        "training_exposures": len(training_indices),
        "spaced_replay_exposures": curriculum_manifest["spaced_replay_exposures"],
        "operator_replay_fraction_requested": args.operator_replay_fraction,
        "operator_replay_achieved_fraction": (curriculum_manifest.get("native_operator_replay") or {}).get("effective_fraction_of_training_budget", (curriculum_manifest.get("native_operator_replay") or {}).get("effective_fraction_of_base_order", 0.0)),
        "training_exposure_limit": training_exposure_limit,
        "operator_host_weights": operator_host_weights if args.operator_replay_fraction > 0 else {},
        "native_operator_replay": curriculum_manifest["native_operator_replay"],
        "curriculum_schedule": str(output / "curriculum_schedule.json"),
        "validation_records": len(validation_rows),
        "held_out_test_records": len(test_rows),
        "data_integrity": integrity,
        "training_config": str(output / "training_config.json"),
        "max_steps": args.max_steps,
        "num_train_epochs": args.num_train_epochs,
        "precision": "bf16" if use_bf16 else "fp16",
        "gpu_compute_capability": list(gpu_capability),
        "bf16_enabled": use_bf16,
        "fp16_enabled": use_fp16,
        "max_seq_length": args.max_seq_length,
        "lora_rank": args.lora_rank,
        "training_metrics": train_metrics.metrics,
        "evaluation_metrics": eval_metrics,
        "validation_metrics_by_domain": validation_by_domain,
        "held_out_test_metrics_by_domain": test_by_domain,
        "test_set_used_for_training": False,
        "adapter": str(adapter_dir),
        "merged_16bit_checkpoint": str(merged_dir) if merged_dir else None,
        "gguf_export": "pending",
        "native_engine_benchmark": "pending",
        "package_size_validation": "pending",
    }
    (output / "training_result.json").write_text(
        json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8"
    )
    if not args.skip_gguf:
        gguf_dir = output / "gguf_q4_k_m"
        model.save_pretrained_gguf(
            str(gguf_dir), tokenizer, quantization_method="q4_k_m"
        )
        result["gguf_export"] = str(gguf_dir)
        gguf_files = []
        for file_path in sorted(gguf_dir.rglob("*.gguf")):
            digest = hashlib.sha256()
            with file_path.open("rb") as handle:
                for block in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(block)
            gguf_files.append({
                "file": str(file_path.relative_to(gguf_dir)),
                "size_bytes": file_path.stat().st_size,
                "sha256": digest.hexdigest(),
            })
        result["gguf_files"] = gguf_files
        result["gguf_total_bytes"] = sum(item["size_bytes"] for item in gguf_files)
        (output / "training_result.json").write_text(
            json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8"
        )
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
