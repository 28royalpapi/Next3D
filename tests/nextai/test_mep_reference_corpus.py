from __future__ import annotations

import hashlib
import json
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHASE2 = ROOT / "training" / "nextai" / "operator_phase2"
import sys
sys.path.insert(0, str(PHASE2))

from build_mep_reference_corpus import (  # noqa: E402
    DISCIPLINES, HOSTS, SPLITS, _render_source_drawing,
    append_mep_examples, read_catalog, validate_mep_pack,
)


def tiny_png(width=4, height=4):
    def chunk(kind, data):
        raw = kind + data
        return struct.pack(">I", len(data)) + raw + struct.pack(">I", zlib.crc32(raw) & 0xffffffff)
    rows = b"".join(b"\x00" + b"\xff\xff\xff" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


class MEPReferenceCorpusTests(unittest.TestCase):
    def make_pack(self, root: Path):
        catalog = read_catalog()
        records = []
        source_bytes = tiny_png(640, 480)
        for index, source in enumerate(catalog["sources"]):
            drawing = root / "drawings" / f"{source['id']}.dxf"
            image = root / "images" / f"{source['id']}.png"
            drawing.parent.mkdir(parents=True, exist_ok=True)
            image.parent.mkdir(parents=True, exist_ok=True)
            drawing.write_text(f"0\nSECTION\n2\nENTITIES\n999\nsource-{index}\n0\nENDSEC\n0\nEOF\n", encoding="ascii")
            image.write_bytes(source_bytes + bytes([index]))
            records.append({
                **source,
                "record_id": f"innerscene-mep-{source['id']}",
                "license": "CC0-1.0",
                "attribution": "Innerscene original model; CC0 public-domain dedication.",
                "declared_drawing_units": "millimetres, as stated on the source drawing page",
                "drawing_path": f"drawings/{source['id']}.dxf",
                "image_path": f"images/{source['id']}.png",
                "drawing_sha256": hashlib.sha256(drawing.read_bytes()).hexdigest(),
                "image_sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
                "native_execution_evidence": False,
                "counts_toward_native_trace_quota": False,
                "counts_toward_7600_operation_reference_quota": False,
            })
        manifest = {
            "schema_version": "nextai.mep-drawing-reference-pack.v1",
            "status": "PASS",
            "publisher": catalog["publisher"],
            "catalog_path": "mep_drawing_sources.v1.json",
            "catalog_sha256": hashlib.sha256((PHASE2 / "mep_drawing_sources.v1.json").read_bytes()).hexdigest(),
            "license": "CC0-1.0",
            "record_count": 9,
            "split_counts": {"train": 3, "validation": 3, "test": 3},
            "discipline_split_coverage": {
                split: {discipline: 1 for discipline in DISCIPLINES} for split in SPLITS
            },
            "unique_drawing_hashes": 9,
            "unique_image_hashes": 9,
            "disciplines": list(DISCIPLINES),
            "native_execution_evidence": False,
            "counts_toward_native_trace_quota": False,
            "records": records,
        }
        canonical = json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        manifest["manifest_sha256"] = hashlib.sha256(canonical).hexdigest()
        (root / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    def test_renderer_uses_in_memory_layer_visibility_fallback_without_mutating_source(self):
        try:
            import ezdxf
        except ImportError:
            self.skipTest("ezdxf is not installed in this environment.")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            document = ezdxf.new("R2010")
            layer = document.layers.new("HVAC_DUCTS")
            modelspace = document.modelspace()
            modelspace.add_line((0, 0), (6000, 0), dxfattribs={"layer": layer.dxf.name})
            modelspace.add_line((0, 0), (0, 4000), dxfattribs={"layer": layer.dxf.name})
            layer.off()
            image = root / "mep-layer-visibility.png"
            result = _render_source_drawing(document, "hidden-layer-fixture", image)
            self.assertEqual(result["render_layout_name"], "Model")
            self.assertEqual(result["render_layer_visibility_mode"], "all_layers_visible_render_override")
            self.assertGreater(result["visible_pixel_fraction"], 0.00001)
            self.assertTrue(image.is_file())
            self.assertTrue(layer.is_off(), "Rendering must not mutate the downloaded source document.")

    def test_renderer_falls_back_to_a_nonempty_paperspace_layout(self):
        try:
            import ezdxf
        except ImportError:
            self.skipTest("ezdxf is not installed in this environment.")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            document = ezdxf.new("R2010")
            paperspace = document.layouts.new("MEP-SHEET")
            paperspace.add_line((0, 0), (6000, 0))
            paperspace.add_line((0, 0), (0, 4000))
            image = root / "mep-paperspace.png"
            result = _render_source_drawing(document, "paperspace-fixture", image)
            self.assertEqual(result["render_layout_name"], "MEP-SHEET")
            self.assertGreater(result["visible_pixel_fraction"], 0.00001)
            self.assertTrue(image.is_file())

    def test_catalog_has_all_disciplines_in_every_split_and_cc0_source_links(self):
        catalog = read_catalog()
        self.assertEqual(catalog["license"], "CC0-1.0")
        self.assertEqual(len(catalog["sources"]), 9)
        for split in SPLITS:
            self.assertEqual(
                {row["discipline"] for row in catalog["sources"] if row["split"] == split},
                set(DISCIPLINES),
            )

    def test_pack_validation_and_host_expanded_augmentation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pack = root / "mep"
            pack.mkdir()
            self.make_pack(pack)
            validation = validate_mep_pack(pack)
            self.assertEqual(validation["status"], "PASS")
            self.assertEqual(validation["record_count"], 9)

            sft = root / "sft"
            sft.mkdir()
            for split in SPLITS:
                (sft / f"{split}.jsonl").write_text(
                    json.dumps({"record_id": f"base-{split}", "messages": [
                        {"role": "user", "content": "base"},
                        {"role": "assistant", "content": "base"},
                    ]}) + "\n",
                    encoding="utf-8",
                )
            result = append_mep_examples(pack, sft)
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(result["total_mep_records_added"], 36)
            self.assertEqual(result["mep_records_added"], {
                "train": 12, "validation": 12, "test": 12
            })
            rows = [
                json.loads(line)
                for line in (sft / "train.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            mep_rows = [row for row in rows if row.get("record_type") == "mep_drawing_interpretation_only"]
            self.assertEqual(len(mep_rows), 12)
            self.assertEqual({row["application"] for row in mep_rows}, set(HOSTS))
            self.assertEqual({row["service_discipline"] for row in mep_rows}, set(DISCIPLINES))
            self.assertTrue(all(row["native_execution_evidence"] is False for row in mep_rows))
            self.assertTrue(all(row["counts_toward_7600_operation_reference_quota"] is False for row in mep_rows))


if __name__ == "__main__":
    unittest.main()
