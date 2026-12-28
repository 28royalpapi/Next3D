import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "training/nextai/operator_phase3/materialize_synthetic_floorplan_references.py"
SPEC = importlib.util.spec_from_file_location("phase3_synthetic_floorplan_renderer", SCRIPT)
RENDERER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RENDERER)


class Phase3SyntheticArchitectureRendererTests(unittest.TestCase):
    def test_renderer_returns_512_square_grayscale_plan(self):
        row = {
            "nodes": [
                {"class": "outside wall", "points": [[40, 40], [180, 40]]},
                {"class": "inside wall", "points": [[40, 40], [40, 180]]},
                {"class": "door", "points": [[40, 80], [40, 100]]},
                {"class": "window", "points": [[80, 40], [120, 40]]},
                {"class": "bedroom"},
            ],
            "relationships": [
                {"type": "borders", "nodes": [0, 4]},
                {"type": "borders", "nodes": [1, 4]},
            ],
            "furnishing": {"items": [{"kind": "bed", "box": [60, 80, 100, 120]}]},
        }
        image = RENDERER.render_plan(row)
        self.assertEqual(image.size, (512, 512))
        self.assertEqual(image.mode, "L")
        self.assertLess(image.getpixel((80, 80)), 255)

    def test_renderer_uses_relative_pixel_scale_and_does_not_invent_door_swing(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('scale_status": "PIXEL_RELATIVE_ONLY_NO_REAL_WORLD_DIMENSIONS"', source)
        self.assertIn("door_swing_arcs", source)
        self.assertIn("not_drawn_source_does_not_provide_hinge_or_swing_direction", source)

    def test_pack_is_marked_reference_only_and_not_native_training_evidence(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('"reference_only": True', source)
        self.assertIn('"native_session_count": 0', source)
        self.assertIn('"positive_training_eligible": False', source)
        self.assertIn("native_host_action_trace", source)

    def test_train_validation_test_targets_match_phase3_architecture_budget(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('default=469', source)
        self.assertIn('default=47', source)
        self.assertIn('train_offsets = [0, 102000, 204000, 306000, 408000]', source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
