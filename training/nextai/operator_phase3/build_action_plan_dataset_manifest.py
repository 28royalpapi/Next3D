#!/usr/bin/env python3
"""Build and validate the immutable manifest for a full Phase 3 planning corpus."""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from validate_action_plan_dataset import (
    HOSTS,
    SCHEMA,
    SPLITS,
    validate_dataset,
    validate_record,
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_manifest(data_dir: Path) -> dict:
    root = data_dir.resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Planning data directory does not exist: {root}")

    split_counts: dict[str, int] = {}
    group_counts: dict[str, int] = {}
    family_group_counts: dict[str, dict[str, int]] = {}
    source_split_sha256: dict[str, str] = {}
    budget_path = Path(__file__).with_name("phase3_training_budget.v1.json")
    budget = json.loads(budget_path.read_text(encoding="utf-8"))["planning_supervision"]
    families = sorted(budget["reference_group_family_hosts"])

    for split in sorted(SPLITS):
        path = root / f"{split}.jsonl"
        if not path.is_file():
            raise FileNotFoundError(f"Required split file is missing: {path}")
        source_split_sha256[split] = sha256_file(path)
        group_family: dict[str, str] = {}
        record_count = 0
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                record = json.loads(line)
                result = validate_record(record, root)
                if result["split"] != split:
                    raise ValueError(f"{path}:{line_number}: split mismatch")
                group_id = result["group_id"]
                prior_family = group_family.setdefault(group_id, result["group_family"])
                if prior_family != result["group_family"]:
                    raise ValueError(f"Reference group {group_id} has multiple group families.")
                record_count += 1
        split_counts[split] = record_count
        group_counts[split] = len(group_family)
        family_counter = Counter(group_family.values())
        family_group_counts[split] = {
            family: int(family_counter.get(family, 0))
            for family in families
        }

    manifest = {
        "schema_version": SCHEMA,
        "status": "PENDING_VALIDATION",
        "evidence_class": "planning_supervision",
        "native_execution_claimed": False,
        "full_training_coverage": True,
        "split_counts": split_counts,
        "group_counts": group_counts,
        "family_group_counts": family_group_counts,
        "source_split_sha256": source_split_sha256,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "builder": "build_action_plan_dataset_manifest.py",
    }
    manifest_path = root / "dataset_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        summary = validate_dataset(
            root,
            require_full_training_coverage=True,
            require_passing_manifest=False,
        )
    except Exception as exc:
        manifest["status"] = "FAILED"
        manifest["validation_error"] = str(exc)
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        raise

    manifest["status"] = "PASS"
    manifest["validation_summary"] = summary
    manifest["data_fingerprint"] = hashlib.sha256(
        "".join(source_split_sha256[split] for split in sorted(SPLITS)).encode("ascii")
    ).hexdigest()
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    # Verify the exact persisted manifest and all bound split files once more.
    final_summary = validate_dataset(root, require_full_training_coverage=True)
    if final_summary != summary:
        raise RuntimeError("Persisted source manifest changed its validation result.")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", required=True, type=Path)
    args = parser.parse_args()
    result = build_manifest(args.data_dir)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
