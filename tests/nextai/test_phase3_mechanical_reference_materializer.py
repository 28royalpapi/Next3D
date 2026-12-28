import base64
import importlib.util
import tempfile
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "training/nextai/operator_phase3/materialize_zero_to_cad_mechanical_references.py"
SPEC = importlib.util.spec_from_file_location("phase3_mechanical_reference_materializer", SCRIPT)
MATERIALIZER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MATERIALIZER)


class Phase3MechanicalReferenceMaterializerTests(unittest.TestCase):
    def test_base64_binary_decode_and_sha256(self):
        payload = b"ISO-10303-21;\nEND-ISO-10303-21;"
        encoded = base64.b64encode(payload).decode("ascii")
        self.assertEqual(MATERIALIZER.decode_base64(encoded), payload)
        self.assertEqual(len(MATERIALIZER.sha256_bytes(payload)), 64)

    def test_write_bytes_uses_pack_relative_manifest_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            target = root / "train" / "sample" / "part.step"
            result = MATERIALIZER.write_bytes(target, b"ISO-10303-21;", root)
            self.assertEqual(result["path"], "train/sample/part.step")
            self.assertEqual(target.read_bytes(), b"ISO-10303-21;")
            self.assertEqual(result["sha256"], MATERIALIZER.sha256_bytes(b"ISO-10303-21;"))

    def test_materializer_requires_all_eight_views_and_step_source(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("IMAGE_FIELDS = [f\"image_{index}\" for index in range(8)]", source)
        self.assertIn("ISO-10303-21", source)
        self.assertIn("cadquery_ops_json", source)
        self.assertIn("stl_file", source)

    def test_mechanical_pack_is_reference_only_not_native_session_evidence(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('"reference_only": True', source)
        self.assertIn('"native_session_count": 0', source)
        self.assertIn('"positive_training_eligible": False', source)
        self.assertIn("not native AutoCAD/FreeCAD toolbar receipts", source)

    def test_sample_counts_match_phase3_mechanical_budget(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("default=250", source)
        self.assertIn("default=25", source)
        self.assertIn('fetch_rows("train", offset, 5)', source)
        self.assertIn("train_offsets = [int(index * 81015 / 50) for index in range(50)]", source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
