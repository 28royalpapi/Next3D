#!/usr/bin/env python3
"""List pinned-source ZIP members using HTTP ranges without downloading the full archive."""
from __future__ import annotations

import argparse
import json
import re
import socket
import struct
import time
import urllib.error
import urllib.request
from pathlib import Path


ARCHIVE_PINS = {
    "ARCH": {
        "bytes": 1579459850,
        "sha256": "025e33fb0c0ce3b7a869f4177a0862918cc987408f4cd34e58a0eabd8d9917c4",
        "pin_source": "DrunkOnJava/rvt-rs research/bim4lca-models.tsv",
    },
}
ARCHIVE_URLS = {
    "ARCH": "https://www.nordicsustainableconstruction.com/Media/638593249820446520/ARCH.zip",
    "STRUCTURAL": "https://www.nordicsustainableconstruction.com/Media/638615141390369983/STRUCTURAL.zip",
    "HVAC": "https://www.nordicsustainableconstruction.com/Media/638596535832776143/HVAC.zip",
}

# The VTT origin has intermittently reset HTTPS range requests. Retry only
# temporary transport/server failures; malformed ranges and changed archives
# remain hard failures and are never retried as if they were valid source data.
MAX_RANGE_ATTEMPTS = 4
RETRY_BACKOFF_SECONDS = 1.0
RETRYABLE_HTTP_STATUS = {408, 425, 429, 500, 502, 503, 504}


def _retryable_url_error(error: urllib.error.URLError) -> bool:
    reason = error.reason
    return isinstance(reason, (TimeoutError, ConnectionError, socket.timeout, OSError))


def _pause_before_retry(attempt: int) -> None:
    time.sleep(min(RETRY_BACKOFF_SECONDS * (2 ** attempt), 8.0))


def fetch_range(url: str, start: int, end: int, expected_total: int | None = None) -> tuple[bytes, int]:
    request = urllib.request.Request(
        url,
        headers={
            "Range": f"bytes={start}-{end}",
            "User-Agent": "NextAI-Phase3-VTT-Archive-Inspector/1.0",
        },
    )
    for attempt in range(MAX_RANGE_ATTEMPTS):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                if response.status != 206:
                    raise RuntimeError(f"Expected HTTP 206 byte range, got {response.status} for {url}")
                content_range = response.headers.get("Content-Range", "")
                match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", content_range)
                if not match:
                    raise RuntimeError(f"Missing/invalid Content-Range: {content_range!r}")
                got_start, got_end, total = map(int, match.groups())
                if got_start != start or got_end != end:
                    raise RuntimeError(f"Range mismatch: requested {start}-{end}, got {got_start}-{got_end}")
                if expected_total is not None and total != expected_total:
                    raise RuntimeError(f"Archive size changed: expected {expected_total}, received {total}")
                data = response.read()
            if len(data) != end - start + 1:
                raise RuntimeError(f"Short byte-range read: {len(data)} bytes, expected {end-start+1}")
            return data, total
        except urllib.error.HTTPError as error:
            if error.code not in RETRYABLE_HTTP_STATUS or attempt + 1 >= MAX_RANGE_ATTEMPTS:
                raise
            error.close()
        except urllib.error.URLError as error:
            if not _retryable_url_error(error) or attempt + 1 >= MAX_RANGE_ATTEMPTS:
                raise
        except (TimeoutError, ConnectionError, socket.timeout):
            if attempt + 1 >= MAX_RANGE_ATTEMPTS:
                raise
        _pause_before_retry(attempt)

    raise AssertionError("Unreachable: range retry loop exhausted without returning or raising")


def inspect_zip(url: str) -> dict:
    first, total = fetch_range(url, 0, 0)
    if first != b"P":
        # Range byte zero of a ZIP must begin with the local-file signature.
        raise RuntimeError(f"URL does not begin with a ZIP member signature: {url}")
    tail_size = min(total, 1 << 20)
    tail_start = total - tail_size
    tail, _ = fetch_range(url, tail_start, total - 1, total)
    eocd = tail.rfind(b"PK\x05\x06")
    if eocd < 0 or eocd + 22 > len(tail):
        raise RuntimeError(f"ZIP end-of-central-directory record not found in final MiB: {url}")
    (signature, disk, cd_disk, entries_disk, entries_total, cd_size, cd_offset, comment_len) = struct.unpack(
        "<4s4H2IH", tail[eocd:eocd + 22]
    )
    if signature != b"PK\x05\x06":
        raise RuntimeError("Invalid ZIP end-of-central-directory signature")
    if disk != 0 or cd_disk != 0 or entries_disk != entries_total:
        raise RuntimeError("Multi-disk ZIP archives are not supported by this inspector")
    if entries_total == 0xFFFF or cd_size == 0xFFFFFFFF or cd_offset == 0xFFFFFFFF:
        raise RuntimeError("ZIP64 central directory is not supported by this inspector")
    cd, _ = fetch_range(url, cd_offset, cd_offset + cd_size - 1, total)
    entries = []
    pos = 0
    for _ in range(entries_total):
        if pos + 46 > len(cd):
            raise RuntimeError("Truncated ZIP central directory")
        fields = struct.unpack("<4s6H3I5H2I", cd[pos:pos + 46])
        sig = fields[0]
        if sig != b"PK\x01\x02":
            raise RuntimeError("Invalid central-directory entry signature")
        # Central directory layout: after signature, six 16-bit values,
        # three 32-bit values, five 16-bit values, then two 32-bit values.
        compression = fields[4]
        compressed_bytes = fields[8]
        uncompressed_bytes = fields[9]
        name_len, extra_len, comment_len = fields[10], fields[11], fields[12]
        local_header_offset = fields[16]
        start = pos + 46
        name = cd[start:start + name_len].decode("utf-8", errors="replace")
        entries.append({
            "path": name,
            "compression_method": compression,
            "compressed_bytes": compressed_bytes,
            "uncompressed_bytes": uncompressed_bytes,
            "local_header_offset": local_header_offset,
        })
        pos = start + name_len + extra_len + comment_len
    return {
        "url": url,
        "archive_bytes": total,
        "zip_entry_count": entries_total,
        "central_directory_bytes": cd_size,
        "entries": entries,
        "ifc_entries": [x for x in entries if x["path"].lower().endswith((".ifc", ".ifczip"))],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--archives", nargs="*", choices=sorted(ARCHIVE_URLS), default=["ARCH", "STRUCTURAL", "HVAC"])
    args = parser.parse_args()
    result = {
        "schema_version": "nextai.phase3.vtt-bim4lca-archive-index.v1",
        "source_page": "https://cris.vtt.fi/en/publications/bim-files-to-download/",
        "license": "CC BY-SA 4.0",
        "archives": {name: inspect_zip(ARCHIVE_URLS[name]) for name in args.archives},
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        name: {
            "archive_bytes": value["archive_bytes"],
            "entry_count": value["zip_entry_count"],
            "ifc_files": [{
                "path": item["path"],
                "bytes": item["uncompressed_bytes"],
                "compression_method": item["compression_method"],
            } for item in value["ifc_entries"]],
        }
        for name, value in result["archives"].items()
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
