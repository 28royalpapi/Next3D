import importlib.util
import io
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "training/nextai/operator_phase3/materialize_reference_sources.py"
SPEC = importlib.util.spec_from_file_location("phase3_source_materializer", SCRIPT)
MATERIALIZER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MATERIALIZER)


class Phase3ReferenceSourceMaterializerTests(unittest.TestCase):
    def test_classifies_pdf_svg_dxf_and_zip_signatures(self):
        self.assertEqual(MATERIALIZER.classify_file(b"%PDF-1.7\\n"), "pdf")
        self.assertEqual(MATERIALIZER.classify_file(b"<?xml version='1.0'?><svg></svg>"), "svg")
        self.assertEqual(MATERIALIZER.classify_file(b"0\\nSECTION\\n2\\nENTITIES\\n0\\nEOF\\n"), "dxf")
        self.assertEqual(MATERIALIZER.classify_file(bytes.fromhex("504b0304")), "zip")

    def test_innerscene_bulk_download_guard_dxf_is_rejected_not_materialized(self):
        payload = (
            b"0\\nSECTION\\n2\\nENTITIES\\n0\\nTEXT\\n1\\n"
            b"BULK DOWNLOADS ARE NOT ALLOWED. INNERSCENE.COM/TOOLS/LIBRARY. REF TEST"
        )
        self.assertTrue(MATERIALIZER.is_bulk_download_guard(payload))

        class FakeResponse(io.BytesIO):
            status = 200
            headers = {"Content-Type": "application/octet-stream"}
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        with patch.object(MATERIALIZER.urllib.request, "urlopen", return_value=FakeResponse(payload)):
            data, metadata = MATERIALIZER.download("https://www.innerscene.com/api/library/test/download")
        self.assertIsNone(data)
        self.assertEqual(metadata["status"], "REJECTED_BULK_DOWNLOAD_GUARD_DECOY")

    def test_safe_zip_extraction_preserves_valid_source_file(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("A-201/plan.pdf", b"%PDF-1.7\\n")
        with tempfile.TemporaryDirectory() as temp:
            extracted = MATERIALIZER.safe_extract_zip(buffer.getvalue(), Path(temp) / "out")
            self.assertEqual(len(extracted), 1)
            self.assertTrue(extracted[0].is_file())
            self.assertEqual(extracted[0].read_bytes(), b"%PDF-1.7\\n")

    def test_safe_zip_extraction_rejects_path_traversal(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("../escape.txt", "not allowed")
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                MATERIALIZER.safe_extract_zip(buffer.getvalue(), Path(temp) / "out")
            self.assertFalse((Path(temp) / "escape.txt").exists())

    def test_materialization_manifest_reads_license_and_licence_spellings(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("def license_claim_for", source)
        self.assertIn('sheet.get("licence")', source)
        self.assertIn('candidate.get("licence")', source)

    def test_license_claim_resolution_supports_sheet_and_candidate_spelling(self):
        self.assertEqual(
            MATERIALIZER.license_claim_for(
                {"licence": "CC BY-SA 3.0"},
                {"licence": "CC BY-SA 3.0 with sheet-specific notice"},
            ),
            "CC BY-SA 3.0 with sheet-specific notice",
        )
        self.assertEqual(
            MATERIALIZER.license_claim_for({"licence": "CC BY-SA 3.0"}, {}),
            "CC BY-SA 3.0",
        )
        self.assertEqual(
            MATERIALIZER.license_claim_for(
                {"license": "CC0-1.0"},
                {"licence": "CC BY 4.0"},
            ),
            "CC BY 4.0",
        )

    def test_source_download_does_not_promote_files_to_positive_training_examples(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('"positive_training_eligible": False', source)
        self.assertIn('"materialization_complete": False', source)
        self.assertIn("not native host action traces", source)
        self.assertIn("REJECTED_BULK_DOWNLOAD_GUARD_DECOY", source)
        self.assertIn("derived_from_observed_innerscene_api_pattern_unverified_until_http_success", source)

    def test_all_source_downloads_are_hash_recorded(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('"sha256": sha256_bytes(data)', source)
        self.assertIn('"sha256": sha256_bytes(payload)', source)
        self.assertIn("downloaded_sheet_count", source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
