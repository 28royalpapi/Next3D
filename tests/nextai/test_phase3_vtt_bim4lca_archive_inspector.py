from __future__ import annotations

import importlib.util
from io import BytesIO
from pathlib import Path
import struct
import unittest
import zipfile

SCRIPT = Path(__file__).resolve().parents[2] / "training/nextai/operator_phase3/inspect_vtt_bim4lca_archives.py"
SPEC = importlib.util.spec_from_file_location("phase3_vtt_zip_indexer", SCRIPT)
INSPECT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(INSPECT)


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
        self.assertEqual(
            [(x["path"], x["uncompressed_bytes"]) for x in result["entries"]],
            [
                ("ARCH/IFC/office.ifc", len(b"ISO-10303-21;")),
                ("ARCH/REVIT/office.rvt", len(b"dummy-rvt")),
                ("ARCH/IFC/terrain.ifc", len(b"ISO-10303-21;")),
            ],
        )
        self.assertEqual(
            [x["path"] for x in result["ifc_entries"]],
            ["ARCH/IFC/office.ifc", "ARCH/IFC/terrain.ifc"],
        )
        self.assertEqual(len({x["local_header_offset"] for x in result["entries"]}), 3)

    def test_source_archive_is_pinned_to_known_arch_sha256(self):
        self.assertEqual(INSPECT.ARCHIVE_PINS["ARCH"]["bytes"], 1579459850)
        self.assertEqual(
            INSPECT.ARCHIVE_PINS["ARCH"]["sha256"],
            "025e33fb0c0ce3b7a869f4177a0862918cc987408f4cd34e58a0eabd8d9917c4",
        )



if __name__ == "__main__":
    unittest.main(verbosity=2)
