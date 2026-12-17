#!/usr/bin/env python3
"""Download only selected NextAI CAD/BIM reference files from Hugging Face.

By default this downloads permissively licensed CC-BY-4.0 samples only.
CC-BY-NC-4.0 examples require an explicit non-commercial-prototype opt-in.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path, PurePosixPath
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = (
    ROOT / "training" / "nextai" / "reference-corpus"
    / "CURATED_CAD_BIM_DRAWINGS.v1.json"
)


def load_manifest(path: Path = DEFAULT_MANIFEST) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != "1.0.0":
        raise ValueError(f"Unsupported reference-corpus manifest version: {data.get('schema_version')!r}")
    if not isinstance(data.get("samples"), list) or not data["samples"]:
        raise ValueError("Reference-corpus manifest has no selected samples.")
    if data.get("total_selected_drawings") != len(data["samples"]):
        raise ValueError("Reference-corpus sample count does not match its declared total.")
    return data


def _safe_relative_path(value: str) -> Path:
    pure = PurePosixPath(value)
    if not value or pure.is_absolute() or any(part in {"", ".", ".."} for part in pure.parts):
        raise ValueError(f"Unsafe manifest path: {value!r}")
    return Path(*pure.parts)


def select_files(
    manifest: dict[str, Any],
    *,
    include_noncommercial_prototype: bool = False,
    include_context: bool = False,
) -> tuple[list[tuple[dict[str, Any], dict[str, Any]]], int]:
    selected: list[tuple[dict[str, Any], dict[str, Any]]] = []
    skipped_noncommercial = 0
    for sample in manifest["samples"]:
        licence = sample.get("license")
        if licence == "CC-BY-NC-4.0" and not include_noncommercial_prototype:
            skipped_noncommercial += 1
            continue
        if licence not in {"CC-BY-4.0", "CC-BY-NC-4.0"}:
            raise ValueError(f"Unrecognised licence on sample {sample.get('id')}: {licence!r}")
        dataset = sample.get("dataset")
        if not isinstance(dataset, str) or "/" not in dataset:
            raise ValueError(f"Sample {sample.get('id')} has an invalid dataset repo ID.")
        for item in [*sample.get("files", []), *(sample.get("context_files", []) if include_context else [])]:
            path = item.get("path")
            url = item.get("download_url")
            if not isinstance(path, str) or not isinstance(url, str):
                raise ValueError(f"Sample {sample.get('id')} contains a file without path/download_url.")
            _safe_relative_path(path)
            prefix = f"https://huggingface.co/datasets/{dataset}/resolve/"
            if not url.startswith(prefix):
                raise ValueError(f"Download URL does not match declared repo {dataset}: {url!r}")
            if not isinstance(item.get("bytes"), int) or item["bytes"] <= 0:
                raise ValueError(f"Sample {sample.get('id')} has an invalid file size for {path}.")
            if path.lower().endswith(".mp4") or path.endswith("frame_events.json"):
                raise ValueError(f"Video/frame-event assets are excluded from this curated downloader: {path}")
            selected.append((sample, item))
    return selected, skipped_noncommercial


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "nextai-reference-samples")
    parser.add_argument(
        "--include-noncommercial-prototype",
        action="store_true",
        help="Include CC-BY-NC-4.0 samples for non-commercial prototyping only; this grants no commercial rights.",
    )
    parser.add_argument(
        "--include-context",
        action="store_true",
        help="Also fetch selected narration, rubric and action-trajectory JSON; no videos/frame-event archives.",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    try:
        manifest = load_manifest(args.manifest)
        selected, skipped_noncommercial = select_files(
            manifest,
            include_noncommercial_prototype=args.include_noncommercial_prototype,
            include_context=args.include_context,
        )
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"MANIFEST_ERROR: {exc}", file=sys.stderr)
        return 2

    expected_bytes = sum(item["bytes"] for _, item in selected)
    print(f"SELECTED_FILES={len(selected)}")
    print(f"EXPECTED_BYTES={expected_bytes}")
    print(f"EXPECTED_MIB={expected_bytes / (1024 * 1024):.2f}")
    print(f"NONCOMMERCIAL_SAMPLES_SKIPPED={skipped_noncommercial}")
    print(f"OUTPUT_DIRECTORY={args.output}")

    if args.dry_run:
        for sample, item in selected:
            print(
                f"{sample['license']}\t{sample['dataset']}\t"
                f"{item['path']}\t{item['bytes']}\t{item['role']}"
            )
        print("DOWNLOAD_STATUS=DRY_RUN")
        return 0

    try:
        from huggingface_hub import hf_hub_download
    except ImportError:
        print(
            "MISSING_DEPENDENCY: install huggingface_hub with "
            "'python -m pip install huggingface_hub'.",
            file=sys.stderr,
        )
        return 2

    args.output.mkdir(parents=True, exist_ok=True)
    downloaded: list[dict[str, Any]] = []
    errors: list[str] = []
    for sample, item in selected:
        dataset = sample["dataset"]
        filename = item["path"]
        target = args.output / dataset.replace("/", "__") / _safe_relative_path(filename)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            cached = Path(hf_hub_download(repo_id=dataset, repo_type="dataset", filename=filename))
            shutil.copy2(cached, target)
            actual_bytes = target.stat().st_size
            if actual_bytes != item["bytes"]:
                raise IOError(
                    f"size mismatch for {filename}: expected {item['bytes']}, received {actual_bytes}"
                )
            downloaded.append({
                "sample_id": sample["id"],
                "dataset": dataset,
                "license": sample["license"],
                "path": filename,
                "output_path": str(target.relative_to(args.output)),
                "bytes": actual_bytes,
                "sha256": _sha256(target),
                "role": item["role"],
                "format": item["format"],
                "source_url": item["download_url"],
            })
            print(f"DOWNLOADED={dataset}/{filename} BYTES={actual_bytes}")
        except Exception as exc:  # report individual failures without hiding the rest.
            errors.append(f"{dataset}/{filename}: {exc}")
            print(f"DOWNLOAD_FAILED={dataset}/{filename}: {exc}", file=sys.stderr)

    provenance = {
        "schema_version": "1.0.0",
        "manifest": str(args.manifest),
        "noncommercial_prototype_opt_in": args.include_noncommercial_prototype,
        "context_files_included": args.include_context,
        "downloaded_count": len(downloaded),
        "downloaded_bytes": sum(x["bytes"] for x in downloaded),
        "files": downloaded,
        "errors": errors,
        "license_warning": (
            "CC-BY-NC-4.0 examples are non-commercial only unless separate "
            "permission is obtained. The opt-in does not create commercial rights."
        ),
    }
    (args.output / "download-provenance.json").write_text(
        json.dumps(provenance, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    if errors:
        (args.output / "download-errors.txt").write_text("\n".join(errors) + "\n", encoding="utf-8")
    print(f"DOWNLOADED_FILES={len(downloaded)}")
    print(f"DOWNLOADED_BYTES={provenance['downloaded_bytes']}")
    print(f"FAILED_FILES={len(errors)}")
    print("DOWNLOAD_STATUS=" + ("PASS" if not errors else "PARTIAL_FAILURE"))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
