from __future__ import annotations

import importlib.util
from io import BytesIO
from pathlib import Path
import struct
import unittest
import urllib.error
import zipfile
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[2] / "training/nextai/operator_phase3/inspect_vtt_bim4lca_archives.py"
SPEC = importlib.util.spec_from_file_location("phase3_vtt_zip_indexer", SCRIPT)
INSPECT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(INSPECT)


class _RangeResponse(BytesIO):
    def __init__(self, body: bytes, start: int, end: int, total: int):
        super().__init__(body)
        self.status = 206
        self.headers = {"Content-Range": f"bytes {start}-{end}/{total}"}

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()
        return False


class VTTBIM4LCAArchiveInspectorTests(unittest.TestCase):
    def test_official_archive_urls_match_the_publication_links(self):
        self.assertEqual(
            INSPECT.ARCHIVE_URLS,
            {
                "ARCH": "https://www.nordicsustainableconstruction.com/Media/638593249820446520/ARCH.zip",
                "STRUCTURAL": "https://www.nordicsustainableconstruction.com/Media/638615141390369983/STRUCTURAL.zip",
                "HVAC": "https://www.nordicsustainableconstruction.com/Media/638596535832776143/HVAC.zip",
            },
        )

    def test_archive_indexer_extracts_ifc_member_without_full_download(self):
        buffer = BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("ARCH/IFC/office.ifc", b"ISO-10303-21;")
            archive.writestr("ARCH/REVIT/office.rvt", b"dummy-rvt")
            archive.writestr("ARCH/IFC/terrain.ifc", b"ISO-10303-21;")
        blob = buffer.getvalue()

        def fake_fetch_range(url, start, end, expected_total=None):
            if expected_total is not None:
                self.assertEqual(expected_total, len(blob))
            return blob[start:end + 1], len(blob)

        old = INSPECT.fetch_range
        try:
            INSPECT.fetch_range = fake_fetch_range
            result = INSPECT.inspect_zip("https://example.invalid/ARCH.zip")
        finally:
            INSPECT.fetch_range = old

        self.assertEqual(result["archive_bytes"], len(blob))
        self.assertEqual(result["zip_entry_count"], 3)
        # These checks pin every central-directory field index. In particular,
        # the name/extra/comment lengths are fields 10-12, while compressed and
        # uncompressed byte counts are fields 8-9 in <4s6H3I5H2I.
        self.assertEqual(
            [
                (
                    item["path"],
                    item["compression_method"],
                    item["compressed_bytes"],
                    item["uncompressed_bytes"],
                    item["local_header_offset"],
                )
                for item in result["entries"]
            ],
            [
                ("ARCH/IFC/office.ifc", zipfile.ZIP_DEFLATED, 15, len(b"ISO-10303-21;"), 0),
                ("ARCH/REVIT/office.rvt", zipfile.ZIP_DEFLATED, 11, len(b"dummy-rvt"), 64),
                ("ARCH/IFC/terrain.ifc", zipfile.ZIP_DEFLATED, 15, len(b"ISO-10303-21;"), 126),
            ],
        )
        self.assertEqual(
            [x["path"] for x in result["ifc_entries"]],
            ["ARCH/IFC/office.ifc", "ARCH/IFC/terrain.ifc"],
        )

    def test_source_archive_is_pinned_to_known_arch_sha256(self):
        self.assertEqual(INSPECT.ARCHIVE_PINS["ARCH"]["bytes"], 1579459850)
        self.assertEqual(
            INSPECT.ARCHIVE_PINS["ARCH"]["sha256"],
            "025e33fb0c0ce3b7a869f4177a0862918cc987408f4cd34e58a0eabd8d9917c4",
        )

    def test_transient_tls_connection_reset_retries_the_same_range(self):
        payload = b"P"
        response = _RangeResponse(payload, start=0, end=0, total=123)
        reset = urllib.error.URLError(ConnectionResetError("TLS peer reset the connection"))
        with patch.object(INSPECT.urllib.request, "urlopen", side_effect=[reset, response]) as open_range:
            with patch.object(INSPECT.time, "sleep") as sleep:
                data, total = INSPECT.fetch_range("https://example.invalid/archive.zip", 0, 0)

        self.assertEqual((data, total), (payload, 123))
        self.assertEqual(open_range.call_count, 2)
        sleep.assert_called_once_with(1.0)
        request = open_range.call_args_list[0].args[0]
        self.assertEqual(request.get_header("Range"), "bytes=0-0")

    def test_non_retryable_transport_error_is_not_retried(self):
        failure = urllib.error.URLError(ValueError("invalid URL"))
        with patch.object(INSPECT.urllib.request, "urlopen", side_effect=failure) as open_range:
            with patch.object(INSPECT.time, "sleep") as sleep:
                with self.assertRaises(urllib.error.URLError):
                    INSPECT.fetch_range("https://example.invalid/archive.zip", 0, 0)

        open_range.assert_called_once()
        sleep.assert_not_called()

    def test_transient_transport_failure_stops_after_bounded_attempts(self):
        failure = urllib.error.URLError(ConnectionResetError("connection reset"))
        with patch.object(INSPECT.urllib.request, "urlopen", side_effect=failure) as open_range:
            with patch.object(INSPECT.time, "sleep") as sleep:
                with self.assertRaises(urllib.error.URLError):
                    INSPECT.fetch_range("https://example.invalid/archive.zip", 0, 0)

        self.assertEqual(open_range.call_count, INSPECT.MAX_RANGE_ATTEMPTS)
        self.assertEqual(sleep.call_count, INSPECT.MAX_RANGE_ATTEMPTS - 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
