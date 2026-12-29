#!/usr/bin/env python3
"""Materialize public engineering drawing sources with verified file and licence provenance."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import mimetypes
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath


USER_AGENT = "NextAI-Reference-Materializer/1.0 (+https://github.com/28royalpapi/Next3D)"
MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_extract_zip(data: bytes, destination: Path) -> list[Path]:
    destination.mkdir(parents=True, exist_ok=True)
    root = destination.resolve()
    extracted: list[Path] = []
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = archive.infolist()
        for member in members:
            relative = PurePosixPath(member.filename)
            target = (destination / Path(*relative.parts)).resolve()
            mode = member.external_attr >> 16
            if (
                relative.is_absolute()
                or ".." in relative.parts
                or not target.is_relative_to(root)
                or (mode & 0o170000) == 0o120000
            ):
                raise ValueError(f"Unsafe archive member: {member.filename}")
        for member in members:
            if member.is_dir():
                continue
            target = destination / Path(*PurePosixPath(member.filename).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)
            extracted.append(target)
    return extracted


def is_bulk_download_guard(data: bytes) -> bool:
    return b"BULK DOWNLOADS ARE NOT ALLOWED" in data.upper()


def classify_file(data: bytes, name: str = "") -> str:
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"PK\x03\x04"):
        return "zip"
    sample = data[:4096].lstrip().lower()
    if b"<svg" in sample or (b"<?xml" in sample and b"<svg" in sample):
        return "svg"
    upper = data[:65536].upper()
    if b"SECTION" in upper and (b"ENTITIES" in upper or b"HEADER" in upper or b"TABLES" in upper):
        return "dxf"
    suffix = Path(name).suffix.lower()
    if suffix in {".pdf", ".svg", ".dxf"}:
        return suffix[1:]
    return "unknown"


def license_claim_for(candidate: dict, sheet: dict) -> str | None:
    """Resolve the per-sheet licence first, then the candidate-level licence."""
    return (
        sheet.get("license")
        or sheet.get("licence")
        or candidate.get("license")
        or candidate.get("licence")
    )


def download(url: str) -> tuple[bytes | None, dict]:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/octet-stream,application/zip,application/pdf,image/svg+xml,*/*",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=75) as response:
            status = getattr(response, "status", 200)
            content_type = response.headers.get("Content-Type", "")
            length = response.headers.get("Content-Length")
            if length and int(length) > MAX_DOWNLOAD_BYTES:
                return None, {"status": "REJECTED_TOO_LARGE", "http_status": status, "content_type": content_type, "content_length": int(length)}
            data = response.read(MAX_DOWNLOAD_BYTES + 1)
            if len(data) > MAX_DOWNLOAD_BYTES:
                return None, {"status": "REJECTED_TOO_LARGE", "http_status": status, "content_type": content_type, "bytes_read": len(data)}
            if data.lstrip().lower().startswith((b"<!doctype html", b"<html")):
                return None, {"status": "REJECTED_HTML_NOT_SOURCE_FILE", "http_status": status, "content_type": content_type, "bytes_read": len(data)}
            if is_bulk_download_guard(data):
                return None, {
                    "status": "REJECTED_BULK_DOWNLOAD_GUARD_DECOY",
                    "http_status": status,
                    "content_type": content_type,
                    "bytes_read": len(data),
                    "guard_message": "BULK DOWNLOADS ARE NOT ALLOWED",
                }
            return data, {"status": "HTTP_200", "http_status": status, "content_type": content_type, "bytes_read": len(data)}
    except urllib.error.HTTPError as exc:
        return None, {"status": "HTTP_ERROR", "http_status": exc.code, "reason": str(exc.reason)}
    except Exception as exc:  # network/provider failures are recorded, not hidden
        return None, {"status": "DOWNLOAD_ERROR", "error": f"{type(exc).__name__}: {exc}"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--candidate-id", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    registry = json.loads(args.registry.read_text(encoding="utf-8"))
    candidate = next((item for item in registry["candidates"] if item["id"] == args.candidate_id), None)
    if candidate is None:
        raise SystemExit(f"Candidate not found: {args.candidate_id}")

    output = args.output_dir
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True, exist_ok=True)

    manifest = {
        "schema_version": "nextai.phase3.reference-source-materialization.v1",
        "candidate_id": candidate["id"],
        "source": candidate.get("source"),
        "license_claim": license_claim_for(candidate, {}),
        "declared_sheet_count": candidate.get("declared_sheet_count"),
        "located_sheet_count": len(candidate.get("sheets", [])),
        "materialization_complete": False,
        "positive_training_eligible": False,
        "source_page_access_and_download_results": [],
        "caveat": "Downloaded source files are unverified reference candidates, not native host action traces, not proof of same-building MEP completeness, and not construction-certified drawings. Licence compatibility and human review remain separate admission gates.",
    }

    for index, sheet in enumerate(candidate.get("sheets", []), start=1):
        page_url = sheet["source_page_url"]
        slug = urllib.parse.urlparse(page_url).path.rstrip("/").split("/")[-1]
        download_url = sheet.get("download_url") or f"https://www.innerscene.com/api/library/{slug}/download"
        sheet_id = sheet.get("sheet") or sheet.get("sheet_id") or f"INDEX_{index:02d}"
        sheet_dir = output / re.sub(r"[^A-Za-z0-9_-]+", "_", sheet_id)
        sheet_dir.mkdir(parents=True, exist_ok=True)

        data, response = download(download_url)
        item = {
            "sheet": sheet_id,
            "discipline": sheet.get("discipline"),
            "title": sheet.get("title"),
            "source_page_url": page_url,
            "download_url": download_url,
            "download_url_origin": "explicit_registry" if sheet.get("download_url") else "derived_from_observed_innerscene_api_pattern_unverified_until_http_success",
            "license_claim": license_claim_for(candidate, sheet),
            "response": response,
            "files": [],
            "status": "FAILED",
        }
        if data is not None:
            detected = classify_file(data)
            if detected == "zip":
                archive_path = sheet_dir / "original-download.zip"
                archive_path.write_bytes(data)
                item["archive"] = {"path": str(archive_path.relative_to(output)), "sha256": sha256_bytes(data), "bytes": len(data)}
                try:
                    extracted = safe_extract_zip(data, sheet_dir / "extracted")
                except Exception as exc:
                    item["status"] = "REJECTED_UNSAFE_OR_INVALID_ARCHIVE"
                    item["archive_error"] = f"{type(exc).__name__}: {exc}"
                    extracted = []
                for file_path in extracted:
                    payload = file_path.read_bytes()
                    file_type = classify_file(payload, file_path.name)
                    if file_type in {"pdf", "dxf", "svg"}:
                        item["files"].append({
                            "path": str(file_path.relative_to(output)),
                            "type": file_type,
                            "bytes": len(payload),
                            "sha256": sha256_bytes(payload),
                        })
            elif detected in {"pdf", "dxf", "svg"}:
                suffix = "." + detected
                file_path = sheet_dir / ("source" + suffix)
                file_path.write_bytes(data)
                item["files"].append({
                    "path": str(file_path.relative_to(output)),
                    "type": detected,
                    "bytes": len(data),
                    "sha256": sha256_bytes(data),
                })
            else:
                item["unknown_payload"] = {
                    "bytes": len(data),
                    "sha256": sha256_bytes(data),
                    "first_32_bytes_hex": data[:32].hex(),
                }
            if item["files"]:
                item["status"] = "DOWNLOADED_AND_FILE_SIGNATURES_VERIFIED"
        manifest["source_page_access_and_download_results"].append(item)
        print(f"{sheet_id}: {item['status']} ({len(item['files'])} source files)", flush=True)
        time.sleep(0.2)

    successes = [item for item in manifest["source_page_access_and_download_results"] if item["status"] == "DOWNLOADED_AND_FILE_SIGNATURES_VERIFIED"]
    manifest["downloaded_sheet_count"] = len(successes)
    manifest["failed_sheet_count"] = len(manifest["source_page_access_and_download_results"]) - len(successes)
    manifest["bulk_download_guard_rejection_count"] = sum(
        1 for item in manifest["source_page_access_and_download_results"]
        if item.get("response", {}).get("status") == "REJECTED_BULK_DOWNLOAD_GUARD_DECOY"
    )
    manifest["source_files_materialized"] = sum(len(item["files"]) for item in successes)
    manifest["materialization_complete"] = (
        manifest["downloaded_sheet_count"] == manifest["located_sheet_count"]
        and manifest["located_sheet_count"] == manifest["declared_sheet_count"]
    )
    manifest["positive_training_eligible"] = False
    (output / "source-materialization-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "downloaded_sheet_count": manifest["downloaded_sheet_count"],
        "located_sheet_count": manifest["located_sheet_count"],
        "declared_sheet_count": manifest["declared_sheet_count"],
        "source_files_materialized": manifest["source_files_materialized"],
        "materialization_complete": manifest["materialization_complete"],
        "positive_training_eligible": False,
    }, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
