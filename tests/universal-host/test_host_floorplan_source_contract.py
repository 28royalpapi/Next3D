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
        for token in ("TransactionManager.StartTransaction", "Polyline", "MText", "AlignedDimension",
                      "Layout area:", "room.AreaM2", '"room_area_measurement_basis"'):
            self.assertIn(token, source)

    def test_revit_builder_creates_native_walls_and_bounded_rooms_through_transaction(self):
        source = (ROOT / "adapters/revit/NextAI.Revit/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        for token in ("Wall.Create", "NewRoom", "room.Area", "NewRoomTag", "TextNote.Create",
                      "room_area_annotation_element_ids", "native_revit_room_area_from_closed_room_boundaries",
                      "transaction.RollBack", "transaction.Commit"):
            self.assertIn(token, source)

    def test_freecad_builder_uses_native_arch_wall_space_and_building_part(self):
        source = (ROOT / "adapters/freecad/NextAIWorkbench/floorplan_builder.py").read_text(encoding="utf-8")
        for token in ("Arch.makeWall", "Arch.makeSpace", "Arch.makeBuildingPart", "Draft.make_text", "Draft.make_dimension",
                      "Layout area (allocated):", "Native clear-face area:", "NextAIAllocatedAreaM2", "rectangular_space_allocation_area_not_native_net_area"):
            self.assertIn(token, source)
        for token in ("doc.openTransaction", "doc.commitTransaction", "doc.abortTransaction"):
            self.assertIn(token, source)

    def test_revit_unions_partial_shared_wall_intervals_before_native_wall_creation(self):
        source = (ROOT / "adapters/revit/NextAI.Revit/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        self.assertIn("MergeCollinearIntervals", source)
        self.assertIn("mergedIntervals", source)
        self.assertIn("Room-box edges are not separate closed wall boxes", source)
        self.assertNotIn("var raw = new Dictionary<string, Segment>", source)

    def test_revit_creates_hosted_doors_windows_and_uses_per_level_floor_plate_offsets(self):
        source = (ROOT / "adapters/revit/NextAI.Revit/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        for token in (
            "public sealed class OpeningSpec",
            "BuiltInCategory.OST_Doors",
            "BuiltInCategory.OST_Windows",
            "CreateOpeningFamilySymbol",
            "doc.Create.NewFamilyInstance(",
            "FindOpeningHost(",
            "instance.Host.Id != host.Id",
            "spec.OffsetXMm = levelPlate.GetProperty",
            "spec.OffsetYMm = levelPlate.GetProperty",
            "ToInternal(interval.Start + spec.OffsetXMm)",
            "ToInternal(group.Key.Coordinate + spec.OffsetYMm)",
            '["opening_element_ids"] = createdOpeningIds',
        ):
            self.assertIn(token, source)

    def test_plan_script_uses_confirmed_room_area_targets_and_native_approval_gates(self):
        bridge = (ROOT / "adapters/universal-host/planscript_bridge.mjs").read_text(encoding="utf-8")
        for token in (
            "hasConfirmedTargetArea",
            "room.target_area_m2",
            "targetArea,",
            "requestedRoomById",
            "target_area_m2: Number(requested.target_area_m2)",
            "min_area_m2: Number(requested.min_area_m2)",
            "max_area_m2: Number(requested.max_area_m2)",
        ):
            self.assertIn(token, bridge)

        designer = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        self.assertIn("not a separately closed wall box", designer)
        self.assertIn("one four-sided external perimeter", designer)
        self.assertIn("confirmed target_area_m2", designer)
        self.assertIn("allowedAreaDeviation", designer)
        self.assertIn("min_area_m2", designer)
        self.assertIn("max_area_m2", designer)
        self.assertIn('"area_reserves_m2"', designer)
        self.assertIn("distributed_reserve_areas_m2", designer)
        self.assertIn("remaining_unallocated_area_m2", designer)
        self.assertIn("The plan was rejected", designer)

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

    def test_freecad_builder_hosts_native_openings_and_builds_a_roof(self):
        builder = (ROOT / "adapters/freecad/NextAIWorkbench/floorplan_builder.py").read_text(encoding="utf-8")
        for token in (
            "Arch.makeWindowPreset(",
            "native_opening.Hosts = [host]",
            "def _create_native_roof(",
            "Part.makeLoft([base, top], True, True)",
            '"roof_objects": [obj.Name for obj in created_roofs]',
        ):
            self.assertIn(token, builder)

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
            "AddOpeningSymbol(modelSpace",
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
            "AutoCAD 2D plan symbols, FreeCAD Arch hosted objects and Revit hosted family instances",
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

    def test_autocad_floorplan_edit_is_live_approved_transactional_and_reversible(self):
        dispatcher = (ROOT / "adapters/autocad/NextAI.AutoCAD/AutoCADNativeToolDispatcher.cs").read_text(encoding="utf-8")
        builder = (ROOT / "adapters/autocad/NextAI.AutoCAD/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        for token in (
            '"autocad.apply_floor_plan_edit"',
            'private static string ApplyFloorPlanEdit(',
            'HostHandoffStore.ReadNativeActionResult(targetRequestId)',
            'explicit_user_approval',
            'after_plan_deflate_base64',
            'CanonicalJsonSha256(payloadDocument.RootElement)',
            'DecompressDeflateBase64(afterPlanDeflateBase64, maximumOutputBytes: 4_000_000)',
            'ConsumeFloorPlanEditPermit(permitHash, permitJson)',
            'ComputeModelSpaceRevisionSha256(document)',
            'replaceObjectHandles: oldIds',
            'replaced_native_object_ids = oldIds',
            'transaction_status = "committed"',
            'ReleaseFloorPlanEditPermit(permitPath)',
            'The AutoCAD drawing changed after the floor-plan edit; undo is blocked',
            'restored_original_revision = undoAfterRevisionSha256 is not null',
        ):
            self.assertIn(token, dispatcher)
        self.assertEqual(dispatcher.count('private static string ApplyFloorPlanEdit('), 1)
        self.assertIn('targetTool == "autocad.apply_floor_plan_edit"', dispatcher)
        self.assertIn('entity.Erase(false)', dispatcher)
        self.assertIn('oldEntity.OwnerId != modelSpace.ObjectId', builder)
        self.assertIn('oldEntity.Erase()', builder)
        self.assertIn('replaced_object_ids', builder)
        self.assertIn('tr.Abort()', builder)
        self.assertIn('expectedReplacedHandles.SequenceEqual(actualReplacedHandles', builder)
        self.assertIn('same-transaction ModelSpace read-back', builder)
        self.assertIn('AutoCADNativeToolDispatcher.ComputeModelSpaceRevisionSha256(document, tr)', builder)
        self.assertIn('document_revision_sha256', builder)
        self.assertIn('ComputeModelSpaceRevisionSha256(Document document, Transaction transaction)', dispatcher)
        self.assertIn('ReadString(builderDocument.RootElement, "document_revision_sha256")', dispatcher)
        self.assertIn('DecompressDeflateBase64(string encoded, int maximumOutputBytes)', dispatcher)
        self.assertIn('ToString("R", CultureInfo.InvariantCulture).ToLowerInvariant()', dispatcher)
        self.assertIn('DescribeTool("autocad.apply_floor_plan_edit"', dispatcher)
        self.assertIn('"maxLength":60000', dispatcher)
        self.assertIn('permitJson.Length > 60_000', dispatcher)

    def test_autocad_floorplan_edit_mcp_proposal_is_finalized_only_after_local_approval(self):
        program = (ROOT / "apps/NextAI.McpServer/Program.cs").read_text(encoding="utf-8")
        bridge = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/McpApprovalBridge.cs").read_text(encoding="utf-8")
        handoff = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/HostHandoffStore.cs").read_text(encoding="utf-8")
        self.assertIn('name = "nextai.propose_floor_plan_edit"', program)
        self.assertIn('"nextai.propose_floor_plan_edit" => ProposeFloorPlanEdit(arguments)', program)
        self.assertIn('HostHandoffStore.ReadNativeActionResult(targetRequestId)', program)
        self.assertIn('sourceRequest, "session_id"', program)
        self.assertIn('RejectMultiStoreyFloorPlan(afterPlan.RootElement)', program)
        self.assertIn('["explicit_user_approval"] = false', program)
        self.assertIn('["native_apply_permitted"] = false', program)
        self.assertIn('native_mutation_performed = false', program)
        self.assertIn('object pendingApproval = RequestNativeAction(actionRequest.RootElement)', program)
        self.assertIn('local_approval_request = pendingApproval', program)
        self.assertIn('toolId == "autocad.apply_floor_plan_edit"', bridge)
        self.assertIn('ValidateFloorPlanEditProposal(arguments, host, applicationVersion, liveSession, documentId)', bridge)
        self.assertIn('permit.GetProperty("explicit_user_approval").ValueKind != JsonValueKind.False', bridge)
        self.assertIn('permit.GetProperty("native_apply_permitted").ValueKind != JsonValueKind.False', bridge)
        self.assertIn('private static string FinalizeFloorPlanEditArguments(', bridge)
        self.assertIn('["explicit_user_approval"] = true', bridge)
        self.assertIn('["native_apply_permitted"] = true', bridge)
        approval_at = bridge.index('MessageBoxResult decision = MessageBox.Show(')
        finalize_at = bridge.index('argumentsJson = FinalizeFloorPlanEditArguments(floorPlanEdit)')
        publish_at = bridge.index('HostHandoffStore.PublishApprovedNativeAction(')
        self.assertLess(approval_at, finalize_at)
        self.assertLess(finalize_at, publish_at)
        self.assertIn('public static string CanonicalJson(JsonElement value)', handoff)
        self.assertIn('public static string CanonicalJsonSha256(JsonElement value)', handoff)
        self.assertIn('BuildFloorPlanRoomDiff(sourcePlan.RootElement, afterPlan.RootElement)', bridge)
        self.assertIn('ROOM-LEVEL CHANGE SUMMARY:', bridge)
        self.assertIn('ADDED ', bridge)
        self.assertIn('UPDATED ', bridge)
        self.assertIn('REMOVED ', bridge)
        self.assertIn('RoomRectEquals(previous, room)', bridge)
        self.assertIn('RoomOptionalNumberEquals(previous, room, "target_area_m2")', bridge)
        self.assertIn('const int maximumDisplayedChanges = 12', bridge)
        self.assertIn('Opening changes are represented by the before/after opening counts above.', bridge)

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
