import importlib.util
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))
SCRIPT = ROOT / "training/nextai/operator_phase3/materialize_synthetic_mep_reference_pack.py"
SPEC = importlib.util.spec_from_file_location("phase3_synthetic_mep_pack", SCRIPT)
PACK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PACK)

from mep_auto_layout import generate_mep_auto_layout
from mep_drawing_generator import render_mep_svg


class Phase3SyntheticMepReferencePackTests(unittest.TestCase):
    def test_split_counts_match_phase3_mep_reference_budget(self):
        self.assertEqual(PACK.COUNTS, {"train": 281, "validation": 28, "test": 28})
        self.assertEqual(sum(PACK.COUNTS.values()), 337)

    def test_synthetic_room_plan_generates_three_discipline_mep_schematic(self):
        plan, selected = PACK.build_architectural_plan(1234, "train", 0)
        brief = PACK.build_brief(1234, selected)
        self.assertTrue(plan["synthetic_reference"])
        self.assertTrue(plan["training_only"])
        result = generate_mep_auto_layout(
            plan,
            architectural_plan_approved=False,
            requested_services=PACK.SERVICES,
            brief=brief,
            synthetic_reference_mode=True,
        )
        self.assertEqual(set(result["services"]), {"electrical", "mechanical", "plumbing"})
        self.assertTrue(result["synthetic_reference_mode"])
        self.assertTrue(result["approval_required"])
        self.assertEqual(result["engineering_validation"]["status"], "not_performed")
        self.assertEqual(result["layout_generation"]["status"], "synthetic_schematic_not_for_construction")
        self.assertEqual(result["layout_generation"]["architectural_plan_approval"], "synthetic_input_not_human_approved")
        self.assertGreater(len(result["elements"]), 0)
        self.assertGreater(len(result["routes"]), 0)

    def test_generated_mep_elements_stay_inside_their_assigned_rooms(self):
        plan, selected = PACK.build_architectural_plan(909, "validation", 0)
        result = generate_mep_auto_layout(
            plan,
            architectural_plan_approved=False,
            requested_services=PACK.SERVICES,
            brief=PACK.build_brief(909, selected),
            synthetic_reference_mode=True,
        )
        rooms = {room["id"]: room["rect"] for room in plan["rooms"]}
        for item in result["elements"]:
            rect = rooms[item["room_id"]]
            self.assertGreaterEqual(item["x_mm"], rect["x_mm"])
            self.assertGreaterEqual(item["y_mm"], rect["y_mm"])
            self.assertLessEqual(item["x_mm"], rect["x_mm"] + rect["width_mm"])
            self.assertLessEqual(item["y_mm"], rect["y_mm"] + rect["depth_mm"])

    def test_generated_utility_room_has_only_a_floor_drain_without_cold_water_feed(self):
        plan, selected = PACK.build_architectural_plan(20261228, "train", 0)
        result = generate_mep_auto_layout(
            plan,
            architectural_plan_approved=False,
            requested_services=["plumbing"],
            brief=PACK.build_brief(20261228, selected),
            synthetic_reference_mode=True,
        )
        utility_rooms = {
            room["id"] for room in plan["rooms"]
            if room["id"].startswith("utility_")
        }
        self.assertEqual(len(utility_rooms), 1)
        utility_devices = [
            item for item in result["elements"] if item["room_id"] in utility_rooms
        ]
        self.assertTrue(utility_devices)
        self.assertTrue(all(item["kind"] == "floor_drain" for item in utility_devices))
        self.assertFalse(any(
            route["kind"] == "cold_water"
            and any(room_id in route["id"] for room_id in utility_rooms)
            for route in result["routes"]
        ))

    def test_preview_is_svg_and_keeps_construction_approval_gate(self):
        plan, selected = PACK.build_architectural_plan(777, "test", 0)
        result = generate_mep_auto_layout(
            plan,
            architectural_plan_approved=False,
            requested_services=PACK.SERVICES,
            brief=PACK.build_brief(777, selected),
            synthetic_reference_mode=True,
        )
        svg = render_mep_svg(plan, result)
        self.assertIn("<svg", svg)
        self.assertIn("data-discipline", svg)
        self.assertTrue(result["approval_required"])
        self.assertEqual(result["engineering_validation"]["status"], "not_performed")

    def test_native_approval_cannot_be_bypassed_by_unflagged_plan(self):
        plan, selected = PACK.build_architectural_plan(321, "train", 0)
        plan.pop("synthetic_reference")
        plan.pop("training_only")
        with self.assertRaisesRegex(ValueError, "explicitly flagged synthetic"):
            generate_mep_auto_layout(
                plan,
                architectural_plan_approved=False,
                requested_services=PACK.SERVICES,
                brief=PACK.build_brief(321, selected),
                synthetic_reference_mode=True,
            )

    def test_all_samples_remain_reference_only_not_native_action_records(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('"reference_only": True', source)
        self.assertIn('"native_session_count": 0', source)
        self.assertIn('"positive_training_eligible": False', source)
        self.assertIn('"native_host_action_trace": False', source)
        self.assertIn('"approval_required_before_native_host_write": True', source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
