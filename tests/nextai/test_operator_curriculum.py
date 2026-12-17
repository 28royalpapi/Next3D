from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TRAINING = ROOT / "training" / "nextai"
if str(TRAINING) not in sys.path:
    sys.path.insert(0, str(TRAINING))

from build_operator_curriculum import HOSTS, VERSION, build
from audit_nextai_corpus import audit_corpus
from train_nextai import IndexedJSONL, validate_training_splits


class TinyTokenizer:
    name_or_path = "test-tokenizer"

    def encode(self, text, add_special_tokens=False):
        return str(text).split()


class OperatorCurriculumTests(unittest.TestCase):
    def test_image_grounded_operator_corpus_is_clean_and_balanced(self):
        with tempfile.TemporaryDirectory(prefix="nextai-operator-curriculum-") as temporary:
            root = Path(temporary)
            manifest = build(root, per_topic=18, seed=350017)

            self.assertEqual(manifest["curriculum_version"], VERSION)
            self.assertEqual(manifest["records"], {
                "train": 315,
                "validation": 50,
                "test": 45,
            })
            self.assertEqual(manifest["two_bedroom_examples"], 50)
            self.assertGreaterEqual(manifest["images"], 622)
            self.assertEqual(manifest["unique_image_files"], manifest["images"])
            for split in ("train", "validation", "test"):
                self.assertEqual(set(manifest["host_counts"][split]), set(HOSTS))
                self.assertTrue(all(value > 0 for value in manifest["host_counts"][split].values()))

            integrity = audit_corpus(root, TinyTokenizer(), require_test=True)
            self.assertEqual(integrity["status"], "PASS")
            self.assertEqual(integrity["cross_split_identity_leakage"], 0)
            self.assertEqual(integrity["cross_split_exact_model_input_leakage"], 0)
            self.assertEqual(integrity["missing_image_file_count"], 0)

            training_integrity = validate_training_splits(
                IndexedJSONL(root / "train.jsonl"),
                IndexedJSONL(root / "validation.jsonl"),
                IndexedJSONL(root / "test.jsonl"),
            )
            self.assertEqual(training_integrity["status"], "PASS")
            self.assertFalse(training_integrity["test_used_for_gradient_updates"])

            with (root / "train.jsonl").open(encoding="utf-8") as handle:
                rows = [__import__("json").loads(line) for line in handle if line.strip()]
            storey_followups = [row for row in rows if row["topic"] == "storey_count_followup"]
            self.assertTrue(storey_followups)
            for row in storey_followups:
                target = __import__("json").loads(row["messages"][-1]["content"])
                updates = target["brief_updates"]
                self.assertEqual(updates["storey_intent"], "multi")
                self.assertNotIn("storeys", updates)
                question = updates["required_clarification"].lower()
                self.assertIn("how many storeys", question)
                self.assertIn("ground floor", question)

            # New 500-step v2 specialist tasks must be multimodal and keep the
            # clarification-before-write discipline.
            specialist_topics = {
                "staircase_coordination",
                "opening_schedule_detail",
                "roof_form_coordination",
                "cad_native_operations",
            }
            for topic in specialist_topics:
                selected = [row for row in rows if row["topic"] == topic]
                self.assertTrue(selected, f"Missing specialist topic: {topic}")
                for row in selected:
                    self.assertTrue(row["images"], f"{topic} must be image-grounded")
                    self.assertTrue(all((root / item).is_file() for item in row["images"]))
                    target = __import__("json").loads(row["messages"][-1]["content"])
                    self.assertTrue(target["brief_updates"].get("required_clarification"))
                    self.assertIsNone(target["floor_plan"])
                    self.assertIsNone(target["building_spec"])
            stair_targets = [
                __import__("json").loads(row["messages"][-1]["content"])
                for row in rows if row["topic"] == "staircase_coordination"
            ]
            for target in stair_targets:
                stair = target["brief_updates"]["vertical_circulation"]
                self.assertEqual(stair["stair_type"], "dog_leg")
                self.assertTrue(stair["slab_opening_required"])
            roof_targets = [
                __import__("json").loads(row["messages"][-1]["content"])
                for row in rows if row["topic"] == "roof_form_coordination"
            ]
            for target in roof_targets:
                self.assertEqual(
                    target["brief_updates"]["combined_elevations_required"],
                    ["front", "rear", "left", "right"],
                )
            opening_targets = [
                __import__("json").loads(row["messages"][-1]["content"])
                for row in rows if row["topic"] == "opening_schedule_detail"
            ]
            for target in opening_targets:
                self.assertTrue(target["brief_updates"]["native_wall_host_required"])

            complete_bungalow = [row for row in rows if row["topic"] == "complete_bungalow"]
            complete_multi = [row for row in rows if row["topic"] == "complete_multistorey"]
            self.assertTrue(complete_bungalow)
            self.assertTrue(complete_multi)
            for row in complete_bungalow:
                target = __import__("json").loads(row["messages"][-1]["content"])
                plan = target["floor_plan"]
                self.assertEqual(plan["roof"]["type"], target["brief_updates"]["roof_type"])
                self.assertEqual(target["brief_updates"]["storey_intent"], "single")
                self.assertEqual(target["brief_updates"]["storeys"], 1)
                self.assertEqual(len(plan["rooms"]), len(target["brief_updates"]["room_program"]))
                self.assertEqual(len(plan["openings"]), 6)
            for row in complete_multi:
                target = __import__("json").loads(row["messages"][-1]["content"])
                building = target["building_spec"]
                self.assertEqual(len(building["levels"]), 2)
                self.assertEqual(building["roof"]["type"], target["brief_updates"]["roof_type"])
                self.assertEqual(target["brief_updates"]["storey_intent"], "multi")
                self.assertEqual(target["brief_updates"]["storeys"], 2)
                self.assertNotEqual(
                    building["levels"][0]["floor_plate"],
                    building["levels"][1]["floor_plate"],
                )
                self.assertEqual(len(building["staircases"]), 1)
                self.assertEqual(
                    [len(level["floor_plan"]["rooms"]) for level in building["levels"]],
                    [len(schedule["rooms"]) for schedule in target["brief_updates"]["level_room_programs"]],
                )
                for level in building["levels"]:
                    rects = []
                    for room in level["floor_plan"]["rooms"]:
                        rect = room["rect"]
                        self.assertGreaterEqual(rect["x_mm"], 0)
                        self.assertGreaterEqual(rect["y_mm"], 0)
                        self.assertLessEqual(rect["x_mm"] + rect["width_mm"], level["floor_plate"]["width_mm"])
                        self.assertLessEqual(rect["y_mm"] + rect["depth_mm"], level["floor_plate"]["depth_mm"])
                        for prior in rects:
                            overlap_x = min(rect["x_mm"] + rect["width_mm"], prior[0] + prior[2]) - max(rect["x_mm"], prior[0])
                            overlap_y = min(rect["y_mm"] + rect["depth_mm"], prior[1] + prior[3]) - max(rect["y_mm"], prior[1])
                            self.assertFalse(overlap_x > 0 and overlap_y > 0, "Room rectangles overlap.")
                        rects.append((rect["x_mm"], rect["y_mm"], rect["width_mm"], rect["depth_mm"]))
                    counts = target["brief_updates"]["level_opening_counts"][
                        0 if level["level_id"] == "ground" else 1
                    ]
                    openings = level["floor_plan"]["openings"]
                    self.assertEqual(sum(1 for op in openings if op["kind"] == "door"), counts["door_count"])
                    self.assertEqual(sum(1 for op in openings if op["kind"] == "window"), counts["window_count"])

                    # Every opening must fit its identified room wall, not merely
                    # have a syntactically valid width and offset.
                    room_by_id = {room["id"]: room for room in level["floor_plan"]["rooms"]}
                    for opening in openings:
                        host_room = room_by_id[opening["room_id"]]
                        rect = host_room["rect"]
                        wall_length = rect["width_mm"] if opening["wall"] in {"north", "south"} else rect["depth_mm"]
                        self.assertLessEqual(
                            opening["offset_mm"] + opening["width_mm"],
                            wall_length,
                            f"Opening {opening['id']} extends past its host room wall.",
                        )

                    # The stairwell rectangle must be represented as a dedicated
                    # room box on both levels and must not overlap adjacent rooms.
                    stair = building["staircases"][0]["stairwell_rect"]
                    plate = level["floor_plate"]
                    stair_local = {
                        "x_mm": stair["x_mm"] - plate["x_mm"],
                        "y_mm": stair["y_mm"] - plate["y_mm"],
                        "width_mm": stair["width_mm"],
                        "depth_mm": stair["depth_mm"],
                    }
                    stair_rooms = [
                        room for room in level["floor_plan"]["rooms"]
                        if room["space_type"] == "stairwell"
                    ]
                    self.assertEqual(len(stair_rooms), 1)
                    self.assertEqual(stair_rooms[0]["rect"], stair_local)
                    for room in level["floor_plan"]["rooms"]:
                        if room["id"] == stair_rooms[0]["id"]:
                            continue
                        rect = room["rect"]
                        overlap_x = min(
                            stair_local["x_mm"] + stair_local["width_mm"],
                            rect["x_mm"] + rect["width_mm"],
                        ) - max(stair_local["x_mm"], rect["x_mm"])
                        overlap_y = min(
                            stair_local["y_mm"] + stair_local["depth_mm"],
                            rect["y_mm"] + rect["depth_mm"],
                        ) - max(stair_local["y_mm"], rect["y_mm"])
                        self.assertFalse(overlap_x > 0 and overlap_y > 0, "Stairwell overlaps another room box.")


            # Fifty distinct two-bedroom plans are split 35/10/5 and
            # each contains exactly two bedrooms, valid room boxes, hosted openings and a roof.
            validation_rows = [
                __import__("json").loads(line)
                for line in (root / "validation.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            test_rows = [
                __import__("json").loads(line)
                for line in (root / "test.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            two_bedroom_rows = [
                row for collection in (rows, validation_rows, test_rows)
                for row in collection if row["topic"] == "two_bedroom_floorplan"
            ]
            self.assertEqual(len(two_bedroom_rows), 50)
            self.assertEqual(sum(row["split"] == "train" for row in two_bedroom_rows), 35)
            self.assertEqual(sum(row["split"] == "validation" for row in two_bedroom_rows), 10)
            self.assertEqual(sum(row["split"] == "test" for row in two_bedroom_rows), 5)
            self.assertEqual(len({row["record_id"] for row in two_bedroom_rows}), 50)
            roof_types = set()
            layout_signatures = set()
            for row in two_bedroom_rows:
                target = __import__("json").loads(row["messages"][-1]["content"])
                plan = target["floor_plan"]
                bedroom_rooms = [r for r in plan["rooms"] if r["space_type"] == "bedroom"]
                self.assertEqual(len(bedroom_rooms), 2)
                self.assertEqual(len(plan["openings"]), 9)
                self.assertEqual(plan["roof"]["type"], target["brief_updates"]["roof_type"])
                roof_types.add(plan["roof"]["type"])
                self.assertEqual(len(row["images"]), 2)
                self.assertTrue(any("two_bedroom_plan" in name for name in row["images"]))
                self.assertTrue(any("four_side_elevations" in name for name in row["images"]))
                plate = plan["envelope"]
                rects = []
                normalized_signature = []
                room_area_total = 0
                for room in plan["rooms"]:
                    rect = room["rect"]
                    self.assertGreater(rect["width_mm"], 0)
                    self.assertGreater(rect["depth_mm"], 0)
                    self.assertGreaterEqual(rect["x_mm"], 0)
                    self.assertGreaterEqual(rect["y_mm"], 0)
                    self.assertLessEqual(rect["x_mm"] + rect["width_mm"], plate["width_mm"])
                    self.assertLessEqual(rect["y_mm"] + rect["depth_mm"], plate["depth_mm"])
                    for prior in rects:
                        ox = min(rect["x_mm"] + rect["width_mm"], prior[0] + prior[2]) - max(rect["x_mm"], prior[0])
                        oy = min(rect["y_mm"] + rect["depth_mm"], prior[1] + prior[3]) - max(rect["y_mm"], prior[1])
                        self.assertFalse(ox > 0 and oy > 0, "Two-bedroom room boxes overlap.")
                    rects.append((rect["x_mm"], rect["y_mm"], rect["width_mm"], rect["depth_mm"]))
                    room_area_total += rect["width_mm"] * rect["depth_mm"]
                    normalized_signature.append((
                        room["id"],
                        round(rect["x_mm"] / plate["width_mm"], 4),
                        round(rect["y_mm"] / plate["depth_mm"], 4),
                        round(rect["width_mm"] / plate["width_mm"], 4),
                        round(rect["depth_mm"] / plate["depth_mm"], 4),
                    ))
                self.assertEqual(room_area_total, plate["width_mm"] * plate["depth_mm"],
                                 "Two-bedroom room boxes must tile the floor plate without gaps.")
                layout_signatures.add(tuple(sorted(normalized_signature)))
                room_by_id = {r["id"]: r for r in plan["rooms"]}
                for opening in plan["openings"]:
                    host_room = room_by_id[opening["room_id"]]
                    rect = host_room["rect"]
                    wall_length = rect["width_mm"] if opening["wall"] in {"north", "south"} else rect["depth_mm"]
                    self.assertLessEqual(opening["offset_mm"] + opening["width_mm"], wall_length)
            self.assertEqual(roof_types, {"gable", "hip", "flat", "shed", "mansard"})
            self.assertGreaterEqual(len(layout_signatures), 5,
                                    "The 50 examples must contain at least five genuinely different room arrangements.")

            # Ensure the user-requested two-apartment intake example explicitly
            # asks bungalow vs upper floors instead of guessing from unit count.
            examples = [row for row in rows if row["topic"] == "bungalow_gate"]
            self.assertTrue(examples)
            for row in examples:
                target = __import__("json").loads(row["messages"][-1]["content"])
                clarification = target["brief_updates"]["required_clarification"].lower()
                self.assertIn("bungalow", clarification)
                self.assertIn("upper floors", clarification)


if __name__ == "__main__":
    unittest.main()
