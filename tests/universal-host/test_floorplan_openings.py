from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from floorplan_contract import FloorPlanError, validate_floor_plan


class FloorPlanOpeningContractTests(unittest.TestCase):
    def plan(self, openings):
        return {
            "schema_version": "1.0.0",
            "units": "mm",
            "building_name": "Door and Window Acceptance",
            "building_type": "residential",
            "storey_name": "Ground Floor",
            "envelope": {"width_mm": 12000, "depth_mm": 9000},
            "wall_height_mm": 3000,
            "wall_thickness_mm": 200,
            "rooms": [
                {
                    "id": "living",
                    "name": "Living Room",
                    "rect": {
                        "x_mm": 0, "y_mm": 0,
                        "width_mm": 6000, "depth_mm": 5000,
                    },
                },
                {
                    "id": "kitchen",
                    "name": "Kitchen",
                    "rect": {
                        "x_mm": 6000, "y_mm": 0,
                        "width_mm": 4000, "depth_mm": 4000,
                    },
                },
            ],
            "openings": openings,
        }

    def test_accepts_hosted_door_and_window_with_explicit_dimensions(self):
        plan = validate_floor_plan(self.plan([
            {
                "id": "front-door",
                "kind": "door",
                "room_id": "living",
                "wall": "south",
                "offset_mm": 1200,
                "width_mm": 900,
                "height_mm": 2100,
                "sill_height_mm": 0,
            },
            {
                "id": "living-window",
                "kind": "window",
                "room_id": "living",
                "wall": "west",
                "offset_mm": 1000,
                "width_mm": 1500,
                "height_mm": 1200,
                "sill_height_mm": 900,
            },
        ]))
        self.assertEqual(len(plan["openings"]), 2)
        self.assertEqual(plan["openings"][0]["kind"], "door")
        self.assertEqual(plan["openings"][0]["height_mm"], 2100)
        self.assertEqual(plan["openings"][1]["kind"], "window")
        self.assertEqual(plan["openings"][1]["sill_height_mm"], 900)

    def test_rejects_opening_on_unknown_wall_side(self):
        with self.assertRaisesRegex(FloorPlanError, "wall must be north"):
            validate_floor_plan(self.plan([{
                "id": "bad", "kind": "door", "room_id": "living",
                "wall": "middle", "offset_mm": 0, "width_mm": 900,
                "height_mm": 2100,
            }]))

    def test_rejects_opening_for_unknown_room(self):
        with self.assertRaisesRegex(FloorPlanError, "existing room"):
            validate_floor_plan(self.plan([{
                "id": "bad", "kind": "door", "room_id": "missing",
                "wall": "south", "offset_mm": 0, "width_mm": 900,
                "height_mm": 2100,
            }]))

    def test_rejects_opening_that_overruns_its_room_wall(self):
        with self.assertRaisesRegex(FloorPlanError, "extends beyond"):
            validate_floor_plan(self.plan([{
                "id": "bad", "kind": "door", "room_id": "living",
                "wall": "south", "offset_mm": 5600, "width_mm": 900,
                "height_mm": 2100,
            }]))

    def test_rejects_overlapping_openings_on_same_room_wall(self):
        with self.assertRaisesRegex(FloorPlanError, "overlap"):
            validate_floor_plan(self.plan([
                {
                    "id": "door-a", "kind": "door", "room_id": "living",
                    "wall": "south", "offset_mm": 800, "width_mm": 1000,
                    "height_mm": 2100,
                },
                {
                    "id": "door-b", "kind": "door", "room_id": "living",
                    "wall": "south", "offset_mm": 1500, "width_mm": 1000,
                    "height_mm": 2100,
                },
            ]))

    def test_rejects_door_window_collision_described_from_opposite_sides_of_shared_wall(self):
        # Living Room east and Kitchen west are the same physical partition.
        # Room-local offsets overlap even though the room IDs differ.
        with self.assertRaisesRegex(FloorPlanError, "same physical wall"):
            validate_floor_plan(self.plan([
                {
                    "id": "living-door",
                    "kind": "door",
                    "room_id": "living",
                    "wall": "east",
                    "offset_mm": 1000,
                    "width_mm": 1000,
                    "height_mm": 2100,
                    "destination_room_id": "kitchen",
                },
                {
                    "id": "kitchen-window",
                    "kind": "window",
                    "room_id": "kitchen",
                    "wall": "west",
                    "offset_mm": 1500,
                    "width_mm": 1200,
                    "height_mm": 1200,
                    "sill_height_mm": 900,
                    "destination_room_id": "living",
                    "placement_context": "internal_glazing",
                    "explicit_user_approval": True,
                },
            ]))

    def test_requires_window_sill_height_and_explicit_opening_height(self):
        with self.assertRaisesRegex(FloorPlanError, "sill_height_mm is required"):
            validate_floor_plan(self.plan([{
                "id": "window", "kind": "window", "room_id": "living",
                "wall": "north", "offset_mm": 500, "width_mm": 1200,
                "height_mm": 1200,
            }]))
        with self.assertRaisesRegex(FloorPlanError, "height_mm"):
            validate_floor_plan(self.plan([{
                "id": "door", "kind": "door", "room_id": "living",
                "wall": "south", "offset_mm": 500, "width_mm": 900,
            }]))

    def test_rejects_opening_above_clear_wall_height_or_nonzero_door_sill(self):
        with self.assertRaisesRegex(FloorPlanError, "extends above"):
            validate_floor_plan(self.plan([{
                "id": "window", "kind": "window", "room_id": "living",
                "wall": "north", "offset_mm": 500, "width_mm": 1200,
                "height_mm": 1800, "sill_height_mm": 1500,
            }]))
        with self.assertRaisesRegex(FloorPlanError, "door sill_height_mm must be zero"):
            validate_floor_plan(self.plan([{
                "id": "door", "kind": "door", "room_id": "living",
                "wall": "south", "offset_mm": 500, "width_mm": 900,
                "height_mm": 2100, "sill_height_mm": 100,
            }]))

    def test_native_tool_schemas_expose_every_opening_field_required_by_floor_plan_validation(self):
        source = (
            ROOT / "adapters/nextcad-ai/NextAI/next_ai/tool_registry.py"
        ).read_text(encoding="utf-8")
        # Both single- and multi-storey floor-plan schemas are closed objects.
        # These fields must be declared or the model cannot express a valid
        # internal door, approved internal glazing or bathroom privacy choice.
        required_schema_fields = (
            '"destination_room_id": {"type": "string"',
            '"placement_context": {"enum": ["exterior", "internal_door", "internal_glazing"]}',
            '"explicit_user_approval": {"type": "boolean"}',
            '"privacy_strategy": {"enum": ["high_sill", "obscure_glazing"',
        )
        for field in required_schema_fields:
            with self.subTest(field=field):
                self.assertEqual(source.count(field), 2)

    def test_windows_desktop_approval_gate_enforces_per_room_exterior_windows_and_privacy(self):
        source = (
            ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs"
        ).read_text(encoding="utf-8")
        for token in (
            "ValidateOpeningSchedule(plan, rooms",
            "IsExteriorWall(",
            "exteriorWindowRoomIds",
            "HasConfirmedWindowException",
            "IsSanitaryRoom(",
            "privacy_strategy",
            "Residential room",
            "Bathroom/ensuite window",
            "requireStableRoomId: true",
            "ventilation_or_daylight_basis_reference",
        ):
            self.assertIn(token, source)
        self.assertIn("Window dimensions remain user-selected or governed by the verified local design requirements.", source)

    def test_windows_desktop_brief_schema_only_accepts_explicitly_approved_window_exceptions(self):
        source = (
            ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs"
        ).read_text(encoding="utf-8")
        self.assertIn('"explicit_user_approval": { "const": true }', source)
        self.assertIn('"reason": { "type": "string", "minLength": 8', source)
        self.assertIn('"ventilation_or_daylight_basis_reference"', source)
        self.assertIn('"window_exceptions": {', source)
        self.assertIn('"privacy_strategy": { "enum": ["high_sill"', source)
        self.assertIn("The total window count never replaces the residential per-room rule", source)
        self.assertIn("A zero total is therefore only acceptable when every room", source)

    def test_native_designer_enforces_exterior_windows_per_residential_room(self):
        source = (
            ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs"
        ).read_text(encoding="utf-8")
        for token in (
            "ValidateOpeningSchedule(plan, rooms",
            "IsExteriorWall(",
            "exteriorWindowRoomIds",
            "HasConfirmedWindowException",
            "IsSanitaryRoom(",
            "privacy_strategy",
            "Residential room",
            "Bathroom/ensuite window",
            "requireStableRoomId: true",
            "ventilation_or_daylight_basis_reference",
        ):
            self.assertIn(token, source)
        self.assertIn(
            "Window dimensions remain user-selected or governed by the verified local design requirements.",
            source,
        )

    def test_native_designer_exception_schema_requires_user_approval_and_basis(self):
        source = (
            ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs"
        ).read_text(encoding="utf-8")
        self.assertIn('"explicit_user_approval": { "const": true }', source)
        self.assertIn('"reason": { "type": "string", "minLength": 8', source)
        self.assertIn('"ventilation_or_daylight_basis_reference"', source)
        self.assertIn('"privacy_strategy": { "enum": ["high_sill"', source)


    def test_approved_room_specific_window_exception_is_not_replaced_by_fake_internal_window(self):
        plan = self.plan([])
        plan["rooms"][0]["window_exception"] = {
            "explicit_user_approval": True,
            "reason": "Internal courtyard boundary has no exterior opening.",
            "ventilation_or_daylight_basis_reference": "Architect-approved lightwell strategy L-01",
        }
        plan["window_exceptions"] = [{
            "room_id": "kitchen",
            "explicit_user_approval": True,
            "reason": "Internal courtyard boundary has no exterior opening.",
            "ventilation_or_daylight_basis_reference": "Architect-approved lightwell strategy L-02",
        }]
        cleaned = validate_floor_plan(plan)
        policy = cleaned["residential_window_policy"]
        self.assertEqual(policy["status"], "complete")
        self.assertEqual(
            {item["room_id"] for item in policy["approved_no_window_exceptions"]},
            {"living", "kitchen"},
        )

    def test_residential_policy_reports_rooms_missing_exterior_windows(self):
        plan = validate_floor_plan(self.plan([]))
        policy = plan["residential_window_policy"]
        self.assertEqual(policy["status"], "requires_window_or_exception_resolution")
        self.assertEqual(
            {item["room_id"] for item in policy["habitable_and_enclosed_rooms_missing_exterior_windows"]},
            {"living", "kitchen"},
        )
        self.assertIn("not_building_code_certification", policy["policy_role"])

    def test_internal_glazing_does_not_satisfy_exterior_window_preference(self):
        plan = validate_floor_plan(self.plan([{
            "id": "living-internal-glazing",
            "kind": "window",
            "room_id": "living",
            "wall": "east",
            "offset_mm": 1000,
            "width_mm": 1200,
            "height_mm": 1000,
            "sill_height_mm": 900,
            "destination_room_id": "kitchen",
            "placement_context": "internal_glazing",
            "explicit_user_approval": True,
        }]))
        missing = {
            item["room_id"]
            for item in plan["residential_window_policy"]["habitable_and_enclosed_rooms_missing_exterior_windows"]
        }
        self.assertEqual(missing, {"living", "kitchen"})

    def test_bathroom_window_needs_explicit_privacy_strategy_not_assumed_size(self):
        spec = self.plan([
            {
                "id": "living-window", "kind": "window", "room_id": "living",
                "wall": "west", "offset_mm": 500, "width_mm": 1400,
                "height_mm": 1200, "sill_height_mm": 900,
            },
            {
                "id": "kitchen-window", "kind": "window", "room_id": "kitchen",
                "wall": "south", "offset_mm": 500, "width_mm": 1000,
                "height_mm": 900, "sill_height_mm": 1200,
            },
        ])
        spec["rooms"].append({
            "id": "bathroom", "name": "Shared Bathroom", "space_type": "bathroom",
            "rect": {"x_mm": 6000, "y_mm": 4000, "width_mm": 2000, "depth_mm": 5000},
        })
        spec["openings"].append({
            "id": "bathroom-window", "kind": "window", "room_id": "bathroom",
            "wall": "north", "offset_mm": 100, "width_mm": 800,
            "height_mm": 600, "sill_height_mm": 1800,
        })
        plan = validate_floor_plan(spec)
        policy = plan["residential_window_policy"]
        self.assertEqual(policy["status"], "requires_bathroom_privacy_decision")
        self.assertEqual(
            [item["room_id"] for item in policy["sanitary_rooms_missing_privacy_strategy"]],
            ["bathroom"],
        )
        self.assertIn("no universal size is assumed", policy["bathroom_window_size_basis"])

        spec["openings"][-1]["privacy_strategy"] = "high_sill_and_obscure_glazing"
        updated = validate_floor_plan(spec)
        self.assertEqual(
            updated["residential_window_policy"]["status"],
            "complete",
        )

    def test_global_window_exception_register_survives_floor_plan_normalization(self):
        spec = self.plan([])
        spec["window_exceptions"] = [{
            "room_id": "living",
            "room_name": "Living Room",
            "explicit_user_approval": True,
            "reason": "The owner approved a documented mechanical ventilation alternative.",
            "ventilation_or_daylight_basis_reference": "MEP-VENT-001",
        }]
        plan = validate_floor_plan(spec)
        policy = plan["residential_window_policy"]
        self.assertEqual(
            [item["room_id"] for item in policy["approved_no_window_exceptions"]],
            ["living"],
        )
        self.assertEqual(
            [item["room_id"] for item in policy["habitable_and_enclosed_rooms_missing_exterior_windows"]],
            ["kitchen"],
        )
        self.assertEqual(plan["window_exceptions"][0]["ventilation_or_daylight_basis_reference"], "MEP-VENT-001")

    def test_global_window_exception_requires_approval_and_evidence(self):
        spec = self.plan([])
        spec["window_exceptions"] = [{
            "room_id": "living",
            "explicit_user_approval": False,
            "reason": "No window requested.",
            "ventilation_or_daylight_basis_reference": "MEP-VENT-001",
        }]
        with self.assertRaisesRegex(FloorPlanError, "explicit_user_approval=true"):
            validate_floor_plan(spec)

    def test_window_exception_room_name_must_resolve_unambiguously(self):
        spec = self.plan([])
        spec["rooms"].append({
            "id": "living-copy", "name": "Living Room",
            "rect": {"x_mm": 0, "y_mm": 5000, "width_mm": 6000, "depth_mm": 4000},
        })
        spec["window_exceptions"] = [{
            "room_name": "Living Room",
            "explicit_user_approval": True,
            "reason": "The owner approved a documented alternative.",
            "ventilation_or_daylight_basis_reference": "MEP-VENT-001",
        }]
        with self.assertRaisesRegex(FloorPlanError, "exactly one room"):
            validate_floor_plan(spec)

    def test_mixed_use_plan_applies_the_residential_window_policy(self):
        spec = self.plan([])
        spec["building_type"] = "mixed_use"
        plan = validate_floor_plan(spec)
        self.assertEqual(
            plan["residential_window_policy"]["status"],
            "requires_window_or_exception_resolution",
        )

    def test_no_window_exception_requires_user_approval_and_basis_reference(self):
        spec = self.plan([])
        spec["rooms"][0]["window_exception"] = {
            "explicit_user_approval": True,
            "reason": "Internal room uses a designed mechanical ventilation/daylight alternative.",
            "ventilation_or_daylight_basis_reference": "MEP-VENT-01",
        }
        plan = validate_floor_plan(spec)
        policy = plan["residential_window_policy"]
        self.assertEqual(
            [item["room_id"] for item in policy["approved_no_window_exceptions"]],
            ["living"],
        )
        self.assertEqual(
            [item["room_id"] for item in policy["habitable_and_enclosed_rooms_missing_exterior_windows"]],
            ["kitchen"],
        )

    def test_rejects_duplicate_opening_ids(self):
        item = {
            "id": "same", "kind": "door", "room_id": "living",
            "wall": "south", "offset_mm": 500, "width_mm": 900,
            "height_mm": 2100,
        }
        with self.assertRaisesRegex(FloorPlanError, "unique"):
            validate_floor_plan(self.plan([item, dict(item, offset_mm=2000)]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
