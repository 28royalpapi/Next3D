#!/usr/bin/env python3
"""Materialize a small Apache-2.0 Zero-to-CAD mechanical reference subset from the HF datasets server."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


DATASET = "ADSKAILab/Zero-To-CAD-100k"
SOURCE_URL = f"https://huggingface.co/datasets/{DATASET}"
ROWS_URL = "https://datasets-server.huggingface.co/rows"
LICENSE = "Apache-2.0"
BINARY_FIELDS = {
    "cadquery_file": ("cadquery.py", "text"),
    "stl_file": ("part.stl", "binary"),
    "step_file": ("part.step", "text"),
}
IMAGE_FIELDS = [f"image_{index}" for index in range(8)]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def decode_base64(value: str) -> bytes:
    if value.startswith("data:") and "," in value:
        value = value.split(",", 1)[1]
    return base64.b64decode(value, validate=False)


def fetch_rows(split: str, offset: int, length: int, retries: int = 5) -> list[dict]:
    query = urllib.parse.urlencode({
        "dataset": DATASET,
        "config": "default",
        "split": split,
        "offset": offset,
        "length": length,
    })
    request = urllib.request.Request(
        f"{ROWS_URL}?{query}",
        headers={"User-Agent": "NextAI-Phase3-Mechanical-Reference-Pack/1.0", "Accept": "application/json"},
    )
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                payload = json.loads(response.read().decode("utf-8"))
            rows = payload.get("rows", [])
            if len(rows) != length:
                raise RuntimeError(f"HF rows API returned {len(rows)} rows; expected {length} for {split}@{offset}.")
            return rows
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(5 * (2 ** attempt))
                continue
            raise
    raise RuntimeError(f"Could not retrieve {split}@{offset} after {retries} attempts.")


def write_bytes(path: Path, data: bytes, root: Path) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {"path": str(path.relative_to(root)), "bytes": len(data), "sha256": sha256_bytes(data)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--train-count", type=int, default=250)
    parser.add_argument("--validation-count", type=int, default=25)
    parser.add_argument("--test-count", type=int, default=25)
    args = parser.parse_args()

    output = args.output_dir
    if output.exists():
        import shutil
        shutil.rmtree(output)
    output.mkdir(parents=True, exist_ok=True)

    train_offsets = [int(index * 81015 / 50) for index in range(50)]
    train_rows: list[dict] = []
    for offset in train_offsets:
        train_rows.extend(fetch_rows("train", offset, 5))
        time.sleep(0.5)
    train_rows = train_rows[:args.train_count]
    validation_rows = []
    for offset in [0, 2000, 4000, 6000, 8000]:
        validation_rows.extend(fetch_rows("validation", offset, 5))
        time.sleep(0.5)
    validation_rows = validation_rows[:args.validation_count]
    test_rows = []
    for offset in [0, 2000, 4000, 6000, 8000]:
        test_rows.extend(fetch_rows("test", offset, 5))
        time.sleep(0.5)
    test_rows = test_rows[:args.test_count]

    splits = {"train": train_rows, "validation": validation_rows, "test": test_rows}
    seen_uuids: set[str] = set()
    manifest_samples = []
    for split, wrapped_rows in splits.items():
        for position, wrapped in enumerate(wrapped_rows):
            row = wrapped.get("row", wrapped)
            uuid = str(row.get("uuid", ""))
            if not uuid or uuid in seen_uuids:
                raise RuntimeError(f"Missing or duplicate Zero-to-CAD UUID: {uuid!r}")
            seen_uuids.add(uuid)
            row_index = int(wrapped.get("row_idx", position))
            sample_id = f"{split}-{row_index:06d}-{uuid}"
            sample_dir = output / split / sample_id
            sample_dir.mkdir(parents=True, exist_ok=True)
            files = {}

            for field, (filename, _) in BINARY_FIELDS.items():
                encoded = row.get(field)
                if not isinstance(encoded, str) or not encoded:
                    raise RuntimeError(f"{sample_id} is missing binary field {field}.")
                payload = decode_base64(encoded)
                if field == "step_file" and not payload.lstrip().startswith(b"ISO-10303-21"):
                    raise RuntimeError(f"{sample_id} STEP file failed ISO-10303-21 signature check.")
                if field == "stl_file" and not payload.startswith(b"solid") and len(payload) < 84:
                    raise RuntimeError(f"{sample_id} STL payload is too small to be valid.")
                info = write_bytes(sample_dir / filename, payload, output)
                info["sha256"] = sha256_bytes(payload)
                files[field] = info

            for field in IMAGE_FIELDS:
                encoded = row.get(field)
                if not isinstance(encoded, str) or not encoded:
                    raise RuntimeError(f"{sample_id} is missing rendered view {field}.")
                payload = decode_base64(encoded)
                if not payload.startswith(b"\x89PNG\r\n\x1a\n"):
                    raise RuntimeError(f"{sample_id} {field} failed PNG signature check.")
                files[field] = write_bytes(sample_dir / f"{field}.png", payload, output)

            operations = row.get("cadquery_ops_json", "[]")
            parsed_operations = json.loads(operations) if isinstance(operations, str) else operations
            ops_path = sample_dir / "operations.json"
            ops_path.write_text(json.dumps(parsed_operations, indent=2) + "\n", encoding="utf-8")
            files["cadquery_ops_json"] = {
                "path": str(ops_path),
                "bytes": ops_path.stat().st_size,
                "sha256": sha256_bytes(ops_path.read_bytes()),
            }
            metadata = {
                "sample_id": sample_id,
                "uuid": uuid,
                "source_dataset": DATASET,
                "source_url": SOURCE_URL,
                "source_license": LICENSE,
                "source_split": split,
                "source_row_index": row_index,
                "num_faces": row.get("num_faces"),
                "cadquery_ops_count": row.get("cadquery_ops_count"),
                "num_renders": row.get("num_renders"),
                "synthetic": True,
                "native_host_action_trace": False,
                "positive_training_eligible": False,
                "limitations": [
                    "Synthetic parametric mechanical CAD data, not real-world surveyed parts.",
                    "CadQuery scripts and operation metadata are not native AutoCAD/FreeCAD toolbar receipts.",
                    "Native host create/edit/undo/save/close/reopen sessions must be captured separately."
                ],
                "files": files,
            }
            metadata_path = sample_dir / "sample.json"
            metadata_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
            manifest_samples.append({
                "sample_id": sample_id,
                "uuid": uuid,
                "split": split,
                "source_row_index": row_index,
                "num_faces": row.get("num_faces"),
                "cadquery_ops_count": row.get("cadquery_ops_count"),
                "native_host_action_trace": False,
                "metadata_path": str(metadata_path.relative_to(output)),
                "metadata_sha256": sha256_bytes(metadata_path.read_bytes()),
            })

    manifest = {
        "schema_version": "nextai.phase3.synthetic-mechanical-reference.v1",
        "source_dataset": DATASET,
        "source_url": SOURCE_URL,
        "source_license": LICENSE,
        "attribution": "Autodesk Research, Zero-to-CAD 100K, Apache License 2.0. Paper: https://arxiv.org/abs/2604.24479",
        "counts": {split: len(rows) for split, rows in splits.items()},
        "total_samples": len(manifest_samples),
        "unique_uuid_count": len(seen_uuids),
        "reference_only": True,
        "native_session_count": 0,
        "positive_training_eligible": False,
        "limitations": [
            "Synthetic mechanical parts generated by the Zero-to-CAD pipeline.",
            "CadQuery construction sequences are not actual host toolbar recordings.",
            "Use as mechanical geometry/operation reference and pair with genuine AutoCAD/FreeCAD host sessions before training admission."
        ],
        "samples": manifest_samples,
    }
    (output / "dataset_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (output / "ATTRIBUTION.md").write_text(
        "# Attribution and license\n\n"
        "Source: [Autodesk Research Zero-to-CAD 100K](" + SOURCE_URL + ").\n\n"
        "License: Apache-2.0. Preserve the Apache-2.0 license and notices when redistributing this dataset.\n\n"
        "This pack samples 250 train, 25 validation and 25 test records, including 8 rendered views, CadQuery source, operation JSON, STEP and STL files. "
        "The data is synthetic and is not native AutoCAD/FreeCAD toolbar evidence.\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "counts": manifest["counts"],
        "total_samples": manifest["total_samples"],
        "unique_uuid_count": manifest["unique_uuid_count"],
        "native_session_count": 0,
        "positive_training_eligible": False,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
