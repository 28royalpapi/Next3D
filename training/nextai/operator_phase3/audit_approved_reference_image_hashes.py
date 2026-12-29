#!/usr/bin/env python3
"""Recompute byte-level hashes for user-approved Phase 3 reference PNGs."""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path


def inspect_image(root: Path, item: dict) -> dict:
    relative = str(item.get("path") or "")
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"Reference image path escapes repository root: {relative}")
    if not path.is_file():
        raise FileNotFoundError(f"Approved reference image is missing: {relative}")
    payload = path.read_bytes()
    if len(payload) < 24 or payload[:8] != b"\x89PNG\r\n\x1a\n" or payload[12:16] != b"IHDR":
        raise ValueError(f"Reference image is not a valid PNG with IHDR: {relative}")
    width, height = struct.unpack(">II", payload[16:24])
    actual_sha256 = hashlib.sha256(payload).hexdigest()
    actual_sha1 = hashlib.sha1(payload).hexdigest()
    recorded_sha256 = str(item.get("sha256") or "").lower()
    legacy_digest = str(item.get("legacy_digest_unverified") or "").lower()
    if legacy_digest == actual_sha256:
        legacy_match = "sha256"
    elif legacy_digest == actual_sha1:
        legacy_match = "sha1"
    elif legacy_digest:
        legacy_match = "neither"
    else:
        legacy_match = "not_recorded"
    return {
        "sheet": item.get("sheet"),
        "path": relative,
        "bytes": len(payload),
        "dimensions_px": [width, height],
        "actual_sha256": actual_sha256,
        "actual_sha1": actual_sha1,
        "recorded_sha256": recorded_sha256 or None,
        "recorded_sha256_matches_actual": recorded_sha256 == actual_sha256,
        "legacy_digest_unverified": legacy_digest or None,
        "legacy_digest_actual_match": legacy_match,
    }


def build_report(root: Path) -> dict:
    observations_path = root / "training/nextai/operator_phase3/reference_images/approved_reference_image_observations.v1.json"
    observations = json.loads(observations_path.read_text(encoding="utf-8"))
    rows = [inspect_image(root, item) for item in observations.get("images", [])]
    bad = [row for row in rows if not row["recorded_sha256_matches_actual"]]
    return {
        "schema_version": "nextai.phase3.approved-reference-image-hash-audit.v1",
        "status": "PASS_HASHES_RECOMPUTED" if not bad else "SOURCE_DIGEST_METADATA_MISMATCH",
        "purpose": "Actual SHA-256 values computed from committed PNG bytes; legacy field is inspected but never trusted.",
        "images": rows,
        "image_count": len(rows),
        "legacy_digest_matches_sha1": sum(row["legacy_digest_actual_match"] == "sha1" for row in rows),
        "legacy_digest_matches_sha256": sum(row["legacy_digest_actual_match"] == "sha256" for row in rows),
        "legacy_digest_mismatches": sum(row["legacy_digest_actual_match"] == "neither" for row in rows),
        "training_eligibility_changed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = build_report(args.repo_root.resolve())
    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if report["status"] == "PASS_HASHES_RECOMPUTED" else 2


if __name__ == "__main__":
    raise SystemExit(main())
