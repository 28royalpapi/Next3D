#!/usr/bin/env python3
"""Materialize an attributed 300-record Zero-to-CAD mechanical reference subset from Parquet shards."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq


DATASET = "ADSKAILab/Zero-To-CAD-100k"
SOURCE_URL = f"https://huggingface.co/datasets/{DATASET}"
LICENSE = "Apache-2.0"
COLUMNS = [
    "uuid", "cadquery_file", "num_faces", "face_latency_ms",
    "cadquery_ops_json", "cadquery_ops_count", "ops_latency_ms",
    "num_renders", "image_0", "image_1", "image_2", "image_3",
    "image_4", "image_5", "image_6", "image_7", "stl_file", "step_file",
]
SHARDS = {
    "train": [
        ("0000.parquet", "https://huggingface.co/datasets/ADSKAILab/Zero-To-CAD-100k/resolve/refs%2Fconvert%2Fparquet/default/train/0000.parquet", 84),
        ("0013.parquet", "https://huggingface.co/datasets/ADSKAILab/Zero-To-CAD-100k/resolve/refs%2Fconvert%2Fparquet/default/train/0013.parquet", 83),
        ("0025.parquet", "https://huggingface.co/datasets/ADSKAILab/Zero-To-CAD-100k/resolve/refs%2Fconvert%2Fparquet/default/train/0025.parquet", 83),
    ],
    "validation": [
        ("0000.parquet", "https://huggingface.co/datasets/ADSKAILab/Zero-To-CAD-100k/resolve/refs%2Fconvert%2Fparquet/default/validation/0000.parquet", 25),
    ],
    "test": [
        ("0000.parquet", "https://huggingface.co/datasets/ADSKAILab/Zero-To-CAD-100k/resolve/refs%2Fconvert%2Fparquet/default/test/0000.parquet", 25),
    ],
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_file(url: str, destination: Path, *, attempts: int = 5) -> dict:
    """Download a source Parquet shard with bounded retries and strict file-signature checks."""
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "NextAI-Phase3-Mechanical-Reference-Pack/1.0",
            "Accept": "application/octet-stream",
        },
    )
    last_error = None
    transient_statuses = {408, 425, 429, 500, 502, 503, 504}
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=300) as response, destination.open("wb") as output:
                shutil.copyfileobj(response, output)
            size = destination.stat().st_size
            if size < 8:
                raise RuntimeError(f"Downloaded Parquet shard is too small: {size} bytes.")
            with destination.open("rb") as source:
                if source.read(4) != b"PAR1":
                    raise RuntimeError("Downloaded source does not begin with the Parquet PAR1 signature.")
                source.seek(-4, 2)
                if source.read(4) != b"PAR1":
                    raise RuntimeError("Downloaded source does not end with the Parquet PAR1 signature.")
            return {"bytes": size, "sha256": sha256_file(destination)}
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code not in transient_statuses or attempt + 1 >= attempts:
                raise RuntimeError(
                    f"Parquet source download failed with HTTP {exc.code}: {url}"
                ) from exc
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            last_error = exc
            if attempt + 1 >= attempts:
                break
        time.sleep(min(30, 3 * (2 ** attempt)))
    raise RuntimeError(f"Parquet source download failed after {attempts} attempts: {url}: {last_error}")


def sample_indices(row_count: int, count: int) -> list[int]:
    if row_count < count:
        raise RuntimeError(f"Parquet shard has {row_count} rows; {count} are required.")
    if count == 1:
        return [row_count // 2]
    return [int(round(i * (row_count - 1) / (count - 1))) for i in range(count)]


def save_file(path: Path, data: bytes, root: Path) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {
        "path": str(path.relative_to(root)),
        "bytes": len(data),
        "sha256": sha256_bytes(data),
    }


def process_shard(
    split: str,
    shard_name: str,
    url: str,
    count: int,
    output: Path,
    temp_dir: Path,
    seen_uuids: set[str],
    manifest_samples: list[dict],
    source_shards: list[dict],
) -> None:
    parquet_path = temp_dir / f"{split}-{shard_name}"
    print(f"Downloading {split}/{shard_name}", flush=True)
    download_receipt = download_file(url, parquet_path)
    parquet_sha = download_receipt["sha256"]
    table = pq.read_table(parquet_path, columns=COLUMNS)
    source_shards.append({
        "split": split,
        "filename": shard_name,
        "url": url,
        "bytes": download_receipt["bytes"],
        "sha256": parquet_sha,
        "source_row_count": int(table.num_rows),
        "selected_row_count": int(count),
        "parquet_signature_verified": True,
    })
    indices = sample_indices(table.num_rows, count)
    selected = table.take(pa.array(indices))
    records = selected.to_pylist()

    for local_index, row in zip(indices, records):
        uuid = str(row.get("uuid") or "")
        if not uuid or uuid in seen_uuids:
            raise RuntimeError(f"Missing or duplicate Zero-to-CAD UUID: {uuid!r}")
        seen_uuids.add(uuid)
        sample_id = f"{split}-{shard_name.replace('.parquet','')}-row-{local_index:05d}-{uuid}"
        sample_dir = output / split / sample_id
        sample_dir.mkdir(parents=True, exist_ok=True)
        files = {}

        cadquery = row.get("cadquery_file")
        step = row.get("step_file")
        stl = row.get("stl_file")
        operations = row.get("cadquery_ops_json")
        if not isinstance(cadquery, bytes) or not cadquery:
            raise RuntimeError(f"{sample_id} has no CadQuery source bytes.")
        if not isinstance(step, bytes) or not step.lstrip().startswith(b"ISO-10303-21"):
            raise RuntimeError(f"{sample_id} STEP source failed ISO-10303-21 signature validation.")
        if not isinstance(stl, bytes) or len(stl) < 84:
            raise RuntimeError(f"{sample_id} STL source is too small to be valid.")
        if isinstance(operations, bytes):
            operations = operations.decode("utf-8")
        parsed_operations = json.loads(operations)
        files["cadquery_file"] = save_file(sample_dir / "cadquery.py", cadquery, output)
        files["step_file"] = save_file(sample_dir / "part.step", step, output)
        files["stl_file"] = save_file(sample_dir / "part.stl", stl, output)

        for image_index in range(8):
            field = f"image_{image_index}"
            image_data = row.get(field)
            if not isinstance(image_data, bytes) or not image_data.startswith(b"\x89PNG\r\n\x1a\n"):
                raise RuntimeError(f"{sample_id} {field} failed PNG signature validation.")
            files[field] = save_file(sample_dir / f"{field}.png", image_data, output)

        operations_path = sample_dir / "operations.json"
        operations_path.write_text(json.dumps(parsed_operations, indent=2) + "\n", encoding="utf-8")
        files["cadquery_ops_json"] = {
            "path": str(operations_path.relative_to(output)),
            "bytes": operations_path.stat().st_size,
            "sha256": sha256_file(operations_path),
        }
        metadata = {
            "sample_id": sample_id,
            "uuid": uuid,
            "source_dataset": DATASET,
            "source_url": SOURCE_URL,
            "source_license": LICENSE,
            "source_split": split,
            "source_parquet_shard": shard_name,
            "source_parquet_sha256": parquet_sha,
            "source_shard_row_index": local_index,
            "num_faces": row.get("num_faces"),
            "cadquery_ops_count": row.get("cadquery_ops_count"),
            "face_latency_ms": row.get("face_latency_ms"),
            "ops_latency_ms": row.get("ops_latency_ms"),
            "num_renders": row.get("num_renders"),
            "synthetic": True,
            "native_host_action_trace": False,
            "positive_training_eligible": False,
            "limitations": [
                "Synthetic mechanical CAD data, not real-world surveyed parts.",
                "CadQuery construction sequences are not native AutoCAD/FreeCAD toolbar receipts.",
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
            "source_parquet_shard": shard_name,
            "source_shard_row_index": local_index,
            "num_faces": row.get("num_faces"),
            "cadquery_ops_count": row.get("cadquery_ops_count"),
            "native_host_action_trace": False,
            "metadata_path": str(metadata_path.relative_to(output)),
            "metadata_sha256": sha256_file(metadata_path),
        })
    parquet_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--train-count", type=int, default=250)
    parser.add_argument("--validation-count", type=int, default=25)
    parser.add_argument("--test-count", type=int, default=25)
    args = parser.parse_args()

    if (args.train_count, args.validation_count, args.test_count) != (250, 25, 25):
        raise ValueError("The curated mechanical candidate pack is fixed at 250/25/25 to match the approved Phase 3 budget.")

    output = args.output_dir
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True, exist_ok=True)

    seen_uuids: set[str] = set()
    manifest_samples: list[dict] = []
    source_shards: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="nextai-zero-to-cad-") as temp:
        temp_dir = Path(temp)
        for split, shards in SHARDS.items():
            for shard_name, url, count in shards:
                process_shard(
                    split, shard_name, url, count, output, temp_dir,
                    seen_uuids, manifest_samples, source_shards
                )

    counts = {
        split: sum(1 for item in manifest_samples if item["split"] == split)
        for split in ("train", "validation", "test")
    }
    manifest = {
        "schema_version": "nextai.phase3.synthetic-mechanical-reference.v1",
        "source_dataset": DATASET,
        "source_url": SOURCE_URL,
        "source_license": LICENSE,
        "attribution": "Autodesk Research, Zero-to-CAD 100K, Apache License 2.0. Paper: https://arxiv.org/abs/2604.24479",
        "counts": counts,
        "total_samples": len(manifest_samples),
        "unique_uuid_count": len(seen_uuids),
        "source_parquet_shards": source_shards,
        "source_parquet_shard_count": len(source_shards),
        "reference_only": True,
        "native_session_count": 0,
        "positive_training_eligible": False,
        "limitations": [
            "Synthetic parametric mechanical parts generated by the Zero-to-CAD pipeline.",
            "CadQuery source and operation metadata are not actual host toolbar recordings.",
            "Use as mechanical geometry/operation reference and pair with genuine AutoCAD/FreeCAD host sessions before training admission."
        ],
        "samples": manifest_samples,
    }
    (output / "dataset_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (output / "ATTRIBUTION.md").write_text(
        "# Attribution and license\n\n"
        "Source: [Autodesk Research Zero-to-CAD 100K](" + SOURCE_URL + ").\n\n"
        "License: Apache-2.0. Preserve the Apache-2.0 license and notices when redistributing this dataset.\n\n"
        "This pack samples 250 train, 25 validation and 25 test records, including eight rendered views, CadQuery source, operation JSON, STEP and STL files. "
        "The data is synthetic and is not native AutoCAD/FreeCAD toolbar evidence.\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "counts": counts,
        "total_samples": len(manifest_samples),
        "unique_uuid_count": len(seen_uuids),
        "native_session_count": 0,
        "positive_training_eligible": False,
    }, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
