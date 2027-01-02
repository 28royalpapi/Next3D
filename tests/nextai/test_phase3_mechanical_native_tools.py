from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
DISPATCHER_PATH = ROOT / "adapters/freecad/NextAIWorkbench/native_action_dispatcher.py"
SPEC = importlib.util.spec_from_file_location("nextai_freecad_native_action_dispatcher", DISPATCHER_PATH)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class FakeShape:
    def __init__(self):
        self.fusions = 0
        self.cuts = 0

    def fuse(self, other):
        self.fusions += 1
        return self

    def cut(self, other):
        self.cuts += 1
        return self


class FakePart:
    boxes = 0
    cylinders = 0

    @classmethod
    def makeBox(cls, *args):
        cls.boxes += 1
        return FakeShape()

    @classmethod
    def makeCylinder(cls, *args):
        cls.cylinders += 1
        return FakeShape()


class FakeApp:
    @staticmethod
    def Vector(*coordinates):
        return tuple(coordinates)


class FreeCADMechanicalNativeToolTests(unittest.TestCase):
    def load_spec(self, drawing_id: str) -> dict:
        path = ROOT / "training/nextai/operator_phase3/mechanical" / f"{drawing_id}_geometry_spec.json"
        return json.loads(path.read_text(encoding="utf-8"))

    def test_freecad_live_catalogue_exposes_versioned_mechanical_part_action(self):
        tools = MODULE.build_live_tools()
        matches = [tool for tool in tools if tool["tool_id"] == "freecad.create_mechanical_part"]
        self.assertEqual(len(matches), 1)
        tool = matches[0]
        self.assertEqual(tool["schema_version"], "freecad-draft-api-1.1.0")
        self.assertEqual(tool["read_only"], False)
        self.assertIn("part_spec_json", tool["schema"]["properties"])
        self.assertEqual(tool["schema"]["required"], ["part_spec_json"])
        self.assertEqual(len(tool["schema_sha256"]), 64)

    def test_bracket_seed_uses_native_part_box_and_boolean_feature_operations(self):
        FakePart.boxes = FakePart.cylinders = 0
        shape, expected, label, thread_note, expected_volume = MODULE._build_controlled_mechanical_seed(
            FakeApp, FakePart, self.load_spec("MCH-001")
        )
        self.assertEqual(expected, (100.0, 60.0, 70.0))
        self.assertIn("L-shaped mounting bracket", label)
        self.assertIsNone(thread_note)
        self.assertAlmostEqual(expected_volume, 111859.29248889735, delta=0.01)
        self.assertGreaterEqual(shape.fusions, 1)
        self.assertEqual(shape.cuts, 4)
        self.assertGreater(FakePart.boxes, 0)
        self.assertEqual(FakePart.cylinders, 6)

    def test_stepped_shaft_seed_uses_four_native_cylinders_and_a_keyway_cut(self):
        FakePart.boxes = FakePart.cylinders = 0
        shape, expected, label, thread_note, expected_volume = MODULE._build_controlled_mechanical_seed(
            FakeApp, FakePart, self.load_spec("MCH-002")
        )
        self.assertEqual(expected, (120.0, 30.0, 30.0))
        self.assertIn("stepped shaft", label)
        self.assertEqual(thread_note, "M20 x 1.5")
        self.assertAlmostEqual(expected_volume, 62445.97530957709, delta=0.01)
        self.assertEqual(FakePart.cylinders, 4)
        self.assertEqual(shape.cuts, 1)

    def test_unknown_mechanical_drawing_id_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unsupported controlled mechanical drawing_id"):
            MODULE._build_controlled_mechanical_seed(
                FakeApp, FakePart, {"drawing_id": "MCH-999", "geometry": {}}
            )

    def test_autocad_dispatcher_exposes_native_solid_creation_boolean_and_receipt_undo(self):
        source = (ROOT / "adapters/autocad/NextAI.AutoCAD/AutoCADNativeToolDispatcher.cs").read_text(encoding="utf-8")
        self.assertIn('SchemaVersion = "autocad-native-api-1.1.0"', source)
        self.assertIn('"autocad.create_mechanical_part"', source)
        self.assertIn("CreateBox(", source)
        self.assertIn("CreateFrustum(", source)
        self.assertIn("BooleanOperationType.BoolUnite", source)
        self.assertIn("BooleanOperationType.BoolSubtract", source)
        self.assertIn("GeometricExtents", source)
        self.assertIn("MassProperties.Volume", source)
        self.assertIn("precommit_geometry_validated = true", source)
        self.assertIn("A failed post-append read-back must not leave an unreceipted native solid behind.", source)
        self.assertIn("if (appended)", source)
        self.assertIn("Point3d centerPoint", source)
        self.assertIn("new Point3d(cx, webT / 2, holeZ)", source)
        self.assertIn("new Point3d(cx - spacing / 2, slotY, baseT / 2)", source)
        self.assertIn("new Point3d(cursor + length / 2, 0, 0)", source)
        self.assertIn('DescribeTool("autocad.create_mechanical_part", mechanicalPartSchema.RootElement, false)', source)
        undo_start = source.index("private static string UndoNativeAction")
        undo = source[undo_start:]
        self.assertIn('"autocad.create_mechanical_part"', undo)
        self.assertIn("ReadNativeActionResult(targetRequestId)", undo)
        self.assertIn("target_action_reversed = true", undo)


if __name__ == "__main__":
    unittest.main(verbosity=2)
