import importlib.util
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "training/nextai/operator_phase3/materialize_zero_to_cad_mechanical_references.py"
SPEC = importlib.util.spec_from_file_location("phase3_mechanical_reference_materializer", SCRIPT)
MATERIALIZER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MATERIALIZER)


class Phase3MechanicalReferenceMaterializerTests(unittest.TestCase):
    def test_even_sampling_selects_unique_rows_across_each_parquet_shard(self):
        indices = MATERIALIZER.sample_indices(3000, 84)
        self.assertEqual(len(indices), 84)
        self.assertEqual(len(set(indices)), 84)
        self.assertEqual(indices[0], 0)
        self.assertEqual(indices[-1], 2999)

    def test_save_file_uses_pack_relative_paths_and_hashes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            target = root / "train" / "sample" / "part.step"
            result = MATERIALIZER.save_file(target, b"ISO-10303-21;", root)
            self.assertEqual(result["path"], "train/sample/part.step")
            self.assertEqual(target.read_bytes(), b"ISO-10303-21;")
            self.assertEqual(result["sha256"], MATERIALIZER.sha256_bytes(b"ISO-10303-21;"))

    def test_curated_parquet_shards_cover_train_validation_and_test(self):
        self.assertEqual([x[0] for x in MATERIALIZER.SHARDS["train"]], ["0000.parquet", "0013.parquet", "0025.parquet"])
        self.assertEqual([x[2] for x in MATERIALIZER.SHARDS["train"]], [84, 83, 83])
        self.assertEqual(MATERIALIZER.SHARDS["validation"][0][0], "0000.parquet")
        self.assertEqual(MATERIALIZER.SHARDS["test"][0][0], "0000.parquet")

    def test_download_file_retries_transient_http_errors_and_checks_parquet_signature(self):
        from unittest.mock import patch
        import urllib.error
        import io

        payload = b"PAR1dataPAR1"

        class FakeResponse(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        transient = urllib.error.HTTPError(
            "https://example.invalid/shard.parquet", 429, "rate limited", {}, None
        )
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "sample.parquet"
            with patch.object(
                MATERIALIZER.urllib.request,
                "urlopen",
                side_effect=[transient, FakeResponse(payload)],
            ) as mocked:
                with patch.object(MATERIALIZER.time, "sleep"):
                    result = MATERIALIZER.download_file("https://example.invalid/shard.parquet", target)
            self.assertEqual(mocked.call_count, 2)
            self.assertEqual(result["bytes"], len(payload))
            self.assertEqual(result["sha256"], MATERIALIZER.sha256_file(target))

    def test_download_file_rejects_non_parquet_http_payload(self):
        import io
        from unittest.mock import patch

        class FakeResponse(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "bad.parquet"
            with patch.object(MATERIALIZER.urllib.request, "urlopen", return_value=FakeResponse(b"<html>bad</html>")):
                with self.assertRaisesRegex(RuntimeError, "Parquet PAR1 signature"):
                    MATERIALIZER.download_file("https://example.invalid/shard.parquet", target)

    def test_parquet_schema_selection_includes_views_code_operations_and_geometry(self):
        for column in ("uuid", "cadquery_file", "cadquery_ops_json", "step_file", "stl_file"):
            self.assertIn(column, MATERIALIZER.COLUMNS)
        for index in range(8):
            self.assertIn(f"image_{index}", MATERIALIZER.COLUMNS)

    def test_mechanical_pack_is_reference_only_not_native_session_evidence(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('"reference_only": True', source)
        self.assertIn('"native_session_count": 0', source)
        self.assertIn('"positive_training_eligible": False', source)
        self.assertIn("not native AutoCAD/FreeCAD toolbar receipts", source)

    def test_sample_counts_match_phase3_mechanical_budget(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("fixed at 250/25/25", source)
        self.assertEqual(sum(item[2] for item in MATERIALIZER.SHARDS["train"]), 250)
        self.assertEqual(MATERIALIZER.SHARDS["validation"][0][2], 25)
        self.assertEqual(MATERIALIZER.SHARDS["test"][0][2], 25)
        self.assertIn('"source_parquet_shards": source_shards', SCRIPT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
