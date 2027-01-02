from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

SCRIPT = Path(__file__).resolve().parents[2] / "training/nextai/operator_phase3/audit_bimpedia_clinic_split_models.py"
SPEC = importlib.util.spec_from_file_location("phase3_bimpedia_clinic_audit", SCRIPT)
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


class BIMpediaClinicSourceAuditTests(unittest.TestCase):
    def test_four_source_urls_are_the_published_bimpedia_files(self):
        self.assertEqual(
            {role: item["url"] for role, item in AUDIT.SOURCES.items()},
            {
                "whole_building": "https://bimpedia.org/samples/bimpedia-clinic.ifc",
                "architecture": "https://bimpedia.org/samples/bimpedia-clinic-architecture.ifc",
                "structure": "https://bimpedia.org/samples/bimpedia-clinic-structure.ifc",
                "mep": "https://bimpedia.org/samples/bimpedia-clinic-mep.ifc",
            },
        )

    def test_license_and_candidate_scope_are_not_promoted_to_complete_mep(self):
        self.assertIn("CC BY 4.0", AUDIT.CREDIT)
        self.assertIn("bimpedia-clinic", AUDIT.CANDIDATE_ID)
        self.assertIn("IfcPipeSegment", AUDIT.FLOW_RELEVANT)
        self.assertIn("IfcUnitaryEquipment", AUDIT.FLOW_RELEVANT)
        self.assertEqual(set(AUDIT.SOURCES), {"whole_building", "architecture", "structure", "mep"})
        self.assertFalse(any("electrical" in role or "plumbing" in role for role in AUDIT.SOURCES))

    def test_sha256_is_deterministic(self):
        self.assertEqual(
            AUDIT.sha256(b"nextai-phase3"),
            "827eceb78efecb9aeba53a63941db26b2ecaefe3960a4205bcf5aeb1cd08871f",
        )

    def test_safe_by_type_handles_optional_schema_classes(self):
        class FakeModel:
            def by_type(self, name):
                if name == "IfcRelConnectsPorts":
                    raise RuntimeError("No matching type")
                return [1, 2]
        model = FakeModel()
        self.assertEqual(len(AUDIT._safe_by_type(model, "IfcWall")), 2)
        self.assertEqual(AUDIT._safe_by_type(model, "IfcRelConnectsPorts"), [])

    def test_download_retries_transient_network_unreachable_then_validates_ifc(self):
        class Response:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _limit):
                return b"ISO-10303-21;\\nEND-ISO-10303-21;"

        network_failure = URLError(OSError(101, "Network is unreachable"))
        with patch.object(
            AUDIT.urllib.request, "urlopen", side_effect=[network_failure, Response()]
        ) as urlopen, patch.object(AUDIT.time, "sleep") as sleep:
            data = AUDIT.download("https://example.invalid/model.ifc")

        self.assertTrue(data.startswith(b"ISO-10303-21;"))
        self.assertEqual(urlopen.call_count, 2)
        sleep.assert_called_once_with(1.0)

    def test_download_does_not_retry_permanent_http_404(self):
        error = HTTPError(
            "https://example.invalid/model.ifc", 404, "Not Found", None, None
        )
        with patch.object(AUDIT.urllib.request, "urlopen", side_effect=error) as urlopen, patch.object(
            AUDIT.time, "sleep"
        ) as sleep:
            with self.assertRaises(HTTPError):
                AUDIT.download("https://example.invalid/model.ifc")

        self.assertEqual(urlopen.call_count, 1)
        sleep.assert_not_called()

    def test_download_does_not_retry_invalid_ifc_payload(self):
        class Response:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _limit):
                return b"<html>temporary access page</html>"

        with patch.object(AUDIT.urllib.request, "urlopen", return_value=Response()) as urlopen, patch.object(
            AUDIT.time, "sleep"
        ) as sleep:
            with self.assertRaises(ValueError):
                AUDIT.download("https://example.invalid/model.ifc")

        self.assertEqual(urlopen.call_count, 1)
        sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
