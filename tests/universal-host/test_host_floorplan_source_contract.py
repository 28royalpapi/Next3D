from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))
from floorplan_contract import validate_floor_plan, plan_metrics, wall_segments


class HostFloorPlanSourceContractTests(unittest.TestCase):
    def test_autocad_builder_creates_native_dw_geometry_and_dimensions_in_transaction(self):
        source = (ROOT / "adapters/autocad/NextAI.AutoCAD/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        for token in ("TransactionManager.StartTransaction", "Polyline", "MText", "AlignedDimension"):
            self.assertIn(token, source)

    def test_revit_builder_creates_native_walls_and_bounded_rooms_through_transaction(self):
        source = (ROOT / "adapters/revit/NextAI.Revit/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        for token in ("Wall.Create", "NewRoom", "room.Area", "NewRoomTag", "transaction.RollBack", "transaction.Commit"):
            self.assertIn(token, source)

    def test_freecad_builder_uses_native_arch_wall_space_and_building_part(self):
        source = (ROOT / "adapters/freecad/NextAIWorkbench/floorplan_builder.py").read_text(encoding="utf-8")
        for token in ("Arch.makeWall", "Arch.makeSpace", "Arch.makeBuildingPart", "Draft.make_text", "Draft.make_dimension"):
            self.assertIn(token, source)
        for token in ("doc.openTransaction", "doc.commitTransaction", "doc.abortTransaction"):
            self.assertIn(token, source)


    def test_revit_creates_hosted_doors_windows_and_uses_per_level_floor_plate_offsets(self):
        executor = (ROOT / "adapters/revit/NextAI.Revit/RevitNativeOperatorExecutor.cs").read_text(encoding="utf-8")
        builder = (ROOT / "adapters/revit/NextAI.Revit/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        for token in (
            'case "revit.place_door":', 'case "revit.place_window":',
            "BuiltInCategory.OST_Doors", "BuiltInCategory.OST_Windows",
            "doc.Create.NewFamilyInstance", "instance.Host.Id != host.Id",
        ):
            self.assertIn(token, executor)
        for token in (
            "spec.OffsetXMm = levelPlate.GetProperty",
            "spec.OffsetYMm = levelPlate.GetProperty",
            "ToInternal(x1 + spec.OffsetXMm)",
            "ToInternal(y1 + spec.OffsetYMm)",
        ):
            self.assertIn(token, builder)
    def test_bimcraft_writes_are_based_on_live_command_discovery_and_dry_run(self):
        source = (ROOT / "adapters/bimcraft/mcp_client.py").read_text(encoding="utf-8")
        for token in ("list_commands", "_command_ids", "build_atomic_command_script",
                      '"dry_run": True', "awaiting_user_approval", "FORBIDDEN_COMMANDS"):
            self.assertIn(token, source)


    def test_autocad_and_revit_consume_the_same_approved_windows_handoff(self):
        autocad = (ROOT / "adapters/autocad/NextAI.AutoCAD/NextAIExtension.cs").read_text(encoding="utf-8")
        revit = (ROOT / "adapters/revit/NextAI.Revit/NextAIApplication.cs").read_text(encoding="utf-8")
        for source in (autocad, revit):
            for token in ("HostHandoffStore.TryClaimNext", "WriteConnectorStatus", "HostHandoffStore.Complete"):
                self.assertIn(token, source)
        self.assertIn("NEXTAIPROCESSHANDOFF", autocad)
        self.assertIn("ExternalEvent", revit)
        self.assertIn("QueueFloorPlanFromHandoff", revit)

    def test_autodesk_addins_compile_the_shared_handoff_store(self):
        for path in ("adapters/autocad/NextAI.AutoCAD/NextAI.AutoCAD.csproj",
                     "adapters/revit/NextAI.Revit/NextAI.Revit.csproj"):
            source = (ROOT / path).read_text(encoding="utf-8")
            self.assertIn("HostHandoffStore.cs", source)

    def test_nextcad_tool_schemas_expose_native_openings_on_every_storey(self):
        import ast

        registry_path = ROOT / "adapters/nextcad-ai/NextAI/next_ai/tool_registry.py"
        registry_source = registry_path.read_text(encoding="utf-8")
        module = ast.parse(registry_source, filename=str(registry_path))
        assignment = next(
            node for node in module.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "TOOLS" for target in node.targets)
        )
        by_name = {}
        for node in assignment.value.elts:
            if not isinstance(node, ast.Dict):
                continue
            name_node = next(
                (value for key, value in zip(node.keys, node.values)
                 if isinstance(key, ast.Constant) and key.value == "name"),
                None,
            )
            if isinstance(name_node, ast.Constant) and name_node.value in {
                "queue_architectural_floor_plan", "queue_multistorey_building",
            }:
                by_name[name_node.value] = ast.literal_eval(node)

        single = by_name["queue_architectural_floor_plan"]["parameters"]["properties"]["floor_plan"]["properties"]
        multi = by_name["queue_multistorey_building"]["parameters"]["properties"]["building_spec"]["properties"]["levels"]["items"]["properties"]["floor_plan"]["properties"]
        building_spec_schema = by_name["queue_multistorey_building"]["parameters"]["properties"]["building_spec"]["properties"]
        self.assertIn("roof", building_spec_schema)
        roof_schema = building_spec_schema["roof"]
        self.assertEqual(
            roof_schema["properties"]["type"]["enum"],
            ["flat", "gable", "hip", "shed", "mansard"],
        )
        for properties in (single, multi):
            self.assertIn("openings", properties)
            opening_schema = properties["openings"]
            self.assertEqual(opening_schema["type"], "array")
            self.assertEqual(opening_schema["maxItems"], 120)
            item = opening_schema["items"]
            self.assertEqual(item["properties"]["kind"]["enum"], ["door", "window"])
            self.assertEqual(item["properties"]["wall"]["enum"], ["north", "south", "east", "west"])
            self.assertTrue({
                "id", "kind", "room_id", "wall", "offset_mm",
                "width_mm", "height_mm", "sill_height_mm",
            }.issubset(set(item["required"])))

        agent = (ROOT / "adapters/nextcad-ai/NextAI/next_ai/ui.py").read_text(encoding="utf-8")
        self.assertIn("ask how many doors and how many windows", agent)
        builder = (ROOT / "adapters/freecad/NextAIWorkbench/floorplan_builder.py").read_text(encoding="utf-8")
        self.assertIn('Arch.makeWindowPreset("Simple door"', builder)
        self.assertIn('Arch.makeWindowPreset("Fixed"', builder)
        self.assertIn("native_opening.Hosts = [host]", builder)
        self.assertIn('"opening_objects": list(item.get("opening_objects", []))', builder)
        for token in (
            "def _create_native_roof(",
            'roof_type not in {"flat", "gable", "hip", "shed", "mansard"}',
            "Part.makeLoft([base, top], True, True)",
            '"roof_objects": roof_objects',
        ):
            self.assertIn(token, builder)
        macro = (ROOT / "scripts/accept_nextai_freecad_multistorey.FCMacro").read_text(encoding="utf-8")
        self.assertIn('"type": "hip"', macro)
        self.assertIn('report["checks"]["save_close_reopen_roof"] = "PASS"', macro)

    def test_shared_designer_collects_and_preserves_approved_opening_schedules(self):
        shared = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        for token in (
            '"door_count"', '"window_count"', '"opening_schedule"',
            'How many doors should this floor plan contain?',
            'How many windows should this floor plan contain?',
            "ValidateOpeningSchedule(plan, rooms",
            'solved["openings"] = requestedOpenings',
            'suppliedOpenings.DeepClone().AsArray()',
        ):
            self.assertIn(token, shared)
        self.assertNotIn('solved.Remove("openings")', shared)
        self.assertIn('!string.Equals(_hostId, "revit", StringComparison.OrdinalIgnoreCase)', shared)
        self.assertIn("BIMCraft remains gated until its live native door/window command path passes acceptance.", shared)

    def test_autocad_maps_shared_wall_offsets_to_native_opening_symbols(self):
        source = (ROOT / "adapters/autocad/NextAI.AutoCAD/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        for token in (
            'opening.TryGetProperty("wall", out JsonElement wallNode)',
            'opening.GetProperty("offset_mm").GetDouble()',
            "FindConnectingRoom(",
            "IsExterior = isExterior",
            "AddOpeningSymbol(db, modelSpace, tr, spec, opening",
        ):
            self.assertIn(token, source)

    def test_shared_designer_outputs_distinct_multistorey_schedules_and_openings(self):
        source = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        for token in (
            '"level_room_programs"', '"level_opening_counts"',
            "HasValidLevelRoomPrograms(storeyCount)",
            "HasValidLevelOpeningCounts(storeyCount)",
            "var buildingSpecSchema = new",
            "multiStoreyFloorPlanSchema",
            "ValidateBuildingSpec(buildingSpec)",
            "SummariseBuildingSpec(buildingSpec)",
            "The current Autodesk native plan-detail path",
            'type = new { @enum = new[] { "straight", "dog_leg", "half_turn" } }',
            "level.GetProperty(\"floor_plate\")",
        ):
            self.assertIn(token, source)
        self.assertIn("Storey {levelName} changed its confirmed floor-plate", source)
        self.assertIn("The staircase well must fit within both adjacent floor plates.", source)

    def test_autocad_and_revit_create_native_stair_plan_details_for_each_adjacent_level(self):
        autocad = (ROOT / "adapters/autocad/NextAI.AutoCAD/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        revit = (ROOT / "adapters/revit/NextAI.Revit/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        for token in (
            "CreateMultiStoreyStairDetails(",
            "NEXTAI-STAIRS",
            "floor_to_floor_height_mm",
            "stairwell is outside one of the adjacent storey floor plates",
            '["stair_status"] = "native_autocad_2d_plan_detail_only_not_a_3d_bim_stair"',
            "double station = down ? run - tread * treadDepth : tread * treadDepth;",
        ):
            self.assertIn(token, autocad)
        for token in (
            "CreateStairPlanDetails(",
            "NewDetailCurve(view",
            "riserHeight < 150 || riserHeight > 190",
            "native_revit_2d_detail_curves_on_both_connected_floor_plans",
            "three_dimensional_stair_element",
            "double station = reverse ? run - i * treadDepth : i * treadDepth;",
        ):
            self.assertIn(token, revit)

    def test_autocad_operator_dispatches_dimensioned_floor_plans_and_native_drafting_primitives(self):
        executor = (ROOT / "adapters/autocad/NextAI.AutoCAD/NativeOperatorExecutor.cs").read_text(encoding="utf-8")
        extension = (ROOT / "adapters/autocad/NextAI.AutoCAD/NextAIExtension.cs").read_text(encoding="utf-8")
        builder = (ROOT / "adapters/autocad/NextAI.AutoCAD/FloorPlanBuilder.cs").read_text(encoding="utf-8")

        self.assertIn('firstTool == "autocad.create_dimensioned_floor_plan"', executor)
        self.assertIn("FloorPlanBuilder.FromContractJson(floorPlan.GetRawText())", executor)
        self.assertIn("FloorPlanBuilder.Build(document, floorPlanSpec, userApproved: true)", executor)
        self.assertIn('case "autocad.create_arc":', executor)
        self.assertIn('case "autocad.create_aligned_dimension":', executor)
        for capability in (
            "autocad.create_dimensioned_floor_plan",
            "autocad.create_arc",
            "autocad.create_aligned_dimension",
        ):
            self.assertIn(capability, extension)

        # AutoCAD's architectural drawing method uses native door arcs,
        # window linework and dimension entities rather than semantic BIM objects.
        for native_entity in ("new Arc(", "new AlignedDimension(", "NEXTAI-DOOR-SWINGS",
                             "NEXTAI-WINDOWS", "NEXTAI-DIMENSIONS"):
            self.assertIn(native_entity, builder)

    def test_metrics_are_actual_from_the_shared_room_rectangles(self):
        plan = {
            "schema_version": "1.0.0", "units": "mm",
            "envelope": {"width_mm": 12000, "depth_mm": 18000},
            "wall_height_mm": 3000, "wall_thickness_mm": 200,
            "rooms": [
                {"id": "a", "name": "A", "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 6000, "depth_mm": 5000}},
                {"id": "b", "name": "B", "rect": {"x_mm": 6000, "y_mm": 0, "width_mm": 6000, "depth_mm": 5000}},
            ]
        }
        self.assertEqual(plan_metrics(validate_floor_plan(plan))["total_room_area_m2"], 60.0)
        self.assertGreater(len(wall_segments(plan)), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
