#!/usr/bin/env python3
"""Build a fail-closed, write-once Phase 3 planning corpus manifest."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import tempfile

from validate_action_plan_dataset import (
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


def _write_exclusive(path: Path, payload: bytes) -> None:
    """Create a file without replacing an existing manifest or digest."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    except Exception:
        try:
            path.unlink(missing_ok=True)
        finally:
            raise


def verify_manifest(data_dir: Path) -> dict:
    """Independently verify manifest bytes, split hashes and complete corpus coverage."""
    root = data_dir.resolve()
    manifest_path = root / "dataset_manifest.json"
    digest_path = root / "dataset_manifest.sha256"
    if not manifest_path.is_file() or not digest_path.is_file():
        raise FileNotFoundError("A PASS dataset_manifest.json and its SHA-256 sidecar are both required.")
    expected = digest_path.read_text(encoding="ascii").strip().lower()
    if len(expected) != 64 or any(char not in "0123456789abcdef" for char in expected):
        raise ValueError("Manifest SHA-256 sidecar is malformed.")
    actual = sha256_file(manifest_path)
    if actual != expected:
        raise ValueError("Immutable dataset manifest SHA-256 mismatch.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("status") != "PASS" or manifest.get("immutable") is not True:
        raise ValueError("Dataset manifest is not an immutable PASS manifest.")
    summary = validate_dataset(root, require_full_training_coverage=True)
    return {
        "status": "PASS",
        "manifest_sha256": actual,
        "data_fingerprint": manifest.get("data_fingerprint"),
        "validation_summary": summary,
    }


def build_manifest(data_dir: Path) -> dict:
    root = data_dir.resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Planning data directory does not exist: {root}")

    manifest_path = root / "dataset_manifest.json"
    digest_path = root / "dataset_manifest.sha256"
    if manifest_path.exists() or digest_path.exists():
        raise FileExistsError(
            "A dataset manifest or digest already exists. Manifests are write-once; "
            "create a new versioned dataset directory instead of overwriting it."
        )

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
        "immutable": True,
        "integrity": {
            "algorithm": "sha256",
            "sidecar": "dataset_manifest.sha256",
            "write_policy": "write_once_new_versioned_directory_for_changes",
        },
        "split_counts": split_counts,
        "group_counts": group_counts,
        "family_group_counts": family_group_counts,
        "source_split_sha256": source_split_sha256,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "builder": "build_action_plan_dataset_manifest.py",
    }

    # The validator reads the manifest from its canonical path. Create a unique
    # pending file without clobbering anything, then remove it on every failure.
    pending_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    _write_exclusive(manifest_path, pending_bytes)
    try:
        summary = validate_dataset(
            root,
            require_full_training_coverage=True,
            require_passing_manifest=False,
        )
        manifest["status"] = "PASS"
        manifest["validation_summary"] = summary
        manifest["data_fingerprint"] = hashlib.sha256(
            "".join(source_split_sha256[split] for split in sorted(SPLITS)).encode("ascii")
        ).hexdigest()
        final_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

        # Replace only the exact pending bytes written above. A concurrent change
        # is treated as a conflict, never overwritten silently.
        if manifest_path.read_bytes() != pending_bytes:
            raise RuntimeError("Pending manifest changed during validation; refusing to overwrite it.")
        descriptor, temporary_name = tempfile.mkstemp(
            prefix="dataset_manifest.", suffix=".tmp", dir=root
        )
        temporary = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(final_bytes)
                handle.flush()
                os.fsync(handle.fileno())
            if manifest_path.read_bytes() != pending_bytes:
                raise RuntimeError("Pending manifest changed before finalisation.")
            os.replace(temporary, manifest_path)
        finally:
            temporary.unlink(missing_ok=True)

        manifest_digest = hashlib.sha256(final_bytes).hexdigest()
        _write_exclusive(digest_path, (manifest_digest + "\n").encode("ascii"))
        verified = verify_manifest(root)
        if verified["validation_summary"] != summary:
            raise RuntimeError("Persisted source manifest changed its validation result.")
        return manifest
    except Exception:
        # Only remove the pending/unfinalised manifest. A completed PASS manifest
        # is retained for diagnosis and must never be silently replaced.
        if manifest_path.is_file():
            try:
                current = json.loads(manifest_path.read_text(encoding="utf-8"))
                if current.get("status") == "PENDING_VALIDATION":
                    manifest_path.unlink()
            except Exception:
                pass
        if digest_path.exists() and manifest_path.exists():
            try:
                if json.loads(manifest_path.read_text(encoding="utf-8")).get("status") != "PASS":
                    digest_path.unlink()
            except Exception:
                pass
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    result = verify_manifest(args.data_dir) if args.verify_only else build_manifest(args.data_dir)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
