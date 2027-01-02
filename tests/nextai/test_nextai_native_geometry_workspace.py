from __future__ import annotations

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class NativeGeometryWorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot_schema = json.loads(
            read("adapters/universal-host/native-geometry-snapshot.schema.v1.json")
        )
        cls.store = read(
            "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NativeGeometrySnapshotStore.cs"
        )
        cls.window = read("apps/NextAI.Desktop/MainWindow.xaml.cs")
        cls.xaml = read("apps/NextAI.Desktop/MainWindow.xaml")
        cls.bimcraft = read("apps/NextAI.Desktop/BIMCraftMcpService.cs")
        cls.autocad = read("adapters/autocad/NextAI.AutoCAD/AutoCADNativeToolDispatcher.cs")
        cls.revit = read("adapters/revit/NextAI.Revit/RevitNativeToolDispatcher.cs")
        cls.freecad = read("adapters/freecad/NextAIWorkbench/native_action_dispatcher.py")
        cls.freecad_panel = read("adapters/freecad/NextAIWorkbench/nextai_panel.py")
        cls.native_workflow = read(".github/workflows/nextai-native-connector-contract.yml")
        cls.multistorey_fixture = json.loads(read("tests/next-ai/fixtures/building-model-intent-ci.json"))

    def test_freecad_multistorey_smoke_uses_isolated_canonical_fixture(self):
        # The Windows MCP smoke later reuses $buildingModelJson for a separate
        # compact AutoCAD proxy fixture. FreeCAD must retain the canonical
        # multi-storey source, not inherit the overwritten 6 x 8 m dog-leg/flat case.
        self.assertEqual(self.multistorey_fixture["building"]["footprint"]["width_mm"], 12000)
        self.assertEqual(self.multistorey_fixture["building"]["footprint"]["depth_mm"], 18000)
        self.assertEqual(self.multistorey_fixture["vertical_circulation"][0]["shape"], "half_turn")
        self.assertEqual(self.multistorey_fixture["roof"]["type"], "gable")
        self.assertIn(
            '$nativeMultiStoreyBuildingModelJson = $buildingModelJson',
            self.native_workflow,
        )
        self.assertIn(
            '$freecadIntent = ConvertFrom-Json -InputObject $nativeMultiStoreyBuildingModelJson -AsHashtable',
            self.native_workflow,
        )
        self.assertIn(
            '$buildingModelJson = ConvertTo-Json -InputObject $buildingIntent -Depth 50 -Compress',
            self.native_workflow,
        )

    def test_snapshot_schema_is_host_scoped_and_preserves_native_ids(self):
        self.assertEqual(
            self.snapshot_schema["properties"]["schema_version"]["const"],
            "nextai.native-geometry-snapshot.v1",
        )
        self.assertEqual(
            set(self.snapshot_schema["properties"]["host_id"]["enum"]),
            {"autocad", "revit", "freecad", "bimcraft"},
        )
        required = set(self.snapshot_schema["required"])
        self.assertTrue({
            "host_version", "session_id", "document_id", "captured_at_utc",
            "coordinate_space", "millimeters_per_unit", "objects",
        }.issubset(required))
        object_required = set(self.snapshot_schema["$defs"]["nativeObject"]["required"])
        self.assertTrue({"native_object_id", "native_type", "geometry"}.issubset(object_required))
        geometry_alternatives = self.snapshot_schema["$defs"]["nativeObject"]["properties"]["geometry"]["oneOf"]
        geometry_types = {
            alternative["properties"]["type"]["const"]
            for alternative in geometry_alternatives
        }
        self.assertTrue({"polyline", "circle", "bounds", "point", "mesh"}.issubset(geometry_types))
        mesh_schema = next(
            alternative for alternative in geometry_alternatives
            if alternative["properties"]["type"]["const"] == "mesh"
        )
        self.assertEqual(mesh_schema["properties"]["vertices"]["maxItems"], 50000)
        self.assertEqual(mesh_schema["properties"]["triangles"]["maxItems"], 100000)

    def test_freecad_solids_publish_bounded_meshes_and_workspace_renders_wireframe_edges(self):
        self.assertIn("shape.tessellate(1.0)", self.freecad_panel)
        self.assertIn('"type": "mesh"', self.freecad_panel)
        self.assertIn('"vertices": vertices', self.freecad_panel)
        self.assertIn('"triangles": triangles', self.freecad_panel)
        self.assertIn('geometryType == "mesh"', self.window)
        self.assertIn("rawTriangles", self.window)
        self.assertIn("AddMeshEdge", self.window)
        self.assertIn("paths.Count >= 40000", self.window)

    def test_snapshot_store_is_atomic_local_and_rejects_stale_snapshots(self):
        self.assertIn("HostHandoffStore.RootDirectory", self.store)
        self.assertIn('Path.Combine(HostHandoffStore.RootDirectory, "geometry", host + ".json")', self.store)
        self.assertIn("File.Replace(temporary, path, null, true)", self.store)
        self.assertIn("maxAgeSeconds = 10", self.store)
        self.assertIn("SchemaVersion", self.store)
        self.assertIn("Clear(string hostId)", self.store)

    def test_autocad_snapshot_uses_entity_handles_and_actual_modelspace_geometry(self):
        self.assertIn("PublishGeometrySnapshot(Document document)", self.autocad)
        self.assertIn("entity.Handle.ToString()", self.autocad)
        self.assertIn("BlockTableRecord.ModelSpace", self.autocad)
        self.assertIn("autocad.select_object", self.autocad)
        self.assertIn("Editor.SetImpliedSelection", self.autocad)

    def test_revit_snapshot_uses_element_ids_and_selection_api(self):
        self.assertIn("PublishGeometrySnapshot(Document document", self.revit)
        self.assertIn("native_object_id = id", self.revit)
        self.assertIn("revit.select_elements", self.revit)
        self.assertIn("Selection.SetElementIds", self.revit)
        self.assertIn("TryBuildTessellatedMesh(element)", self.revit)
        self.assertIn("face.Triangulate()", self.revit)
        self.assertIn('new { type = "mesh", vertices, triangles }', self.revit)
        self.assertIn("maximumVertices = 50000", self.revit)
        self.assertIn("maximumTriangles = 100000", self.revit)
        self.assertIn("if (truncated || vertices.Count < 3 || triangles.Count == 0) return null;", self.revit)

    def test_freecad_snapshot_uses_document_names_and_real_shape_edges(self):
        self.assertIn("_publish_freecad_geometry_snapshot", self.freecad_panel)
        self.assertIn("native_object_id", self.freecad_panel)
        self.assertIn("shape.Edges", self.freecad_panel)
        self.assertIn("edge.discretize", self.freecad_panel)
        self.assertIn("freecad.select_objects", self.freecad)
        self.assertIn("Gui.Selection.addSelection", self.freecad)

    def test_bimcraft_snapshot_and_viewport_selection_use_connected_desktop_api(self):
        self.assertIn('CallTool("query_elements"', self.bimcraft)
        self.assertIn("GeometryIdentity", self.bimcraft)
        self.assertIn('"runs"', self.bimcraft)
        self.assertIn('"boundary"', self.bimcraft)
        self.assertIn('"courtyards"', self.bimcraft)
        self.assertIn("CollectBimCraftLevelData", self.bimcraft)
        self.assertIn("ResolveNativeElementIdentity", self.bimcraft)
        self.assertIn('"select_by_id"', self.bimcraft)
        self.assertIn('_mcpTools.ContainsKey("desktop_show")', self.bimcraft)
        self.assertIn('CallTool("desktop_show"', self.bimcraft)
        self.assertIn('TryGetProperty("selection"', self.bimcraft)
        self.assertIn('TryGetProperty("active_view"', self.bimcraft)
        self.assertIn("MatchesNativeElementIdentity", self.bimcraft)
        self.assertIn("Let agents move my view", self.bimcraft)
        self.assertIn("native_desktop_selection", self.bimcraft)
        self.assertIn('"desktop_context", "desktop_show", "inspect_model"', self.bimcraft)
        self.assertIn('mcpName == "desktop_show"', self.bimcraft)
        self.assertIn("ExecuteBimCraftDesktopShow", self.bimcraft)
        self.assertIn("selected_native_object_ids = selectedIds", self.bimcraft)
        self.assertIn("bimcraft:desktop_context:project:", self.bimcraft)
        self.assertIn("The active BIMCraft project changed while desktop_show was navigating or selecting.", self.bimcraft)
        self.assertNotIn("GUI selection not exposed by MCP", self.window)
        self.assertIn("native desktop selection verified", self.window)

    def test_bimcraft_desktop_show_is_a_live_approval_gated_native_tool(self):
        self.assertIn('foreach (string name in new[] { "desktop_context", "desktop_show"', self.bimcraft)
        self.assertIn('tool_id = "bimcraft." + name', self.bimcraft)
        # BIMCraft's MCP tools/list response is the authoritative live schema source.
        self.assertIn('TryGetProperty("inputSchema"', self.bimcraft)
        self.assertIn("HostHandoffStore.ComputeSchemaHash(schema)", self.bimcraft)
        self.assertIn("BuildLiveNativeTools()", self.bimcraft)
        self.assertIn("read_only = readOnly.Contains(name)", self.bimcraft)
        self.assertIn("PublishApprovedNativeAction", self.window)
        self.assertIn('user_permission = "File > Settings > Agents > Let agents move my view"', self.bimcraft)
        self.assertIn('CallTool("desktop_show", arguments.Clone())', self.bimcraft)
        self.assertIn("model_geometry_changed = false", self.bimcraft)
        self.assertIn('permission_default = "off"', self.bimcraft)

    def test_all_four_native_hosts_have_save_close_reopen_geometry_acceptance(self):
        persistence = read("adapters/dotnet-workspace/NextAI.DotNetWorkspace/NativeGeometryPersistenceAcceptance.cs")
        window_xaml = self.xaml
        window = self.window
        self.assertIn("nextai.native-geometry-persistence-baseline.v1", persistence)
        self.assertIn("CaptureBaseline", persistence)
        self.assertIn("VerifyReopened", persistence)
        self.assertIn("geometry_sha256", persistence)
        self.assertIn("native_object_ids", persistence)
        self.assertIn("MissingNativeObjectIds", persistence)
        self.assertIn("AddedNativeObjectIds", persistence)
        self.assertIn("nextai.native-geometry-persistence-receipt.v1", persistence)
        self.assertIn("close_reopen_user_attested = true", persistence)
        self.assertIn("CaptureGeometryBaseline_Click", window_xaml)
        self.assertIn("VerifyGeometryReopen_Click", window_xaml)
        self.assertIn("NativeGeometryPersistenceAcceptance.CaptureBaseline", window)
        self.assertIn("NativeGeometryPersistenceAcceptance.VerifyReopened", window)
        self.assertIn("Have you saved the current native project", window)
        self.assertIn("Have you saved the project", window)
        for host in ('"autocad"', '"revit"', '"freecad"', '"bimcraft"'):
            self.assertIn(host, self.window)

    def test_workspace_renders_snapshots_in_plan_and_axonometric_projection(self):
        self.assertIn("NativeViewportSurface", self.xaml)
        self.assertIn("NativeViewportModeToggle", self.xaml)
        self.assertIn("RefreshNativeViewport", self.window)
        self.assertIn("AXONOMETRIC 3D PROJECTION", self.window)
        self.assertIn("PLAN XY PROJECTION", self.window)
        self.assertIn('geometryType == "point"', self.window)
        self.assertIn("NativeGeometrySnapshotStore.Read", self.window)
        self.assertIn("_lastViewportRenderKey", self.window)

    def test_viewport_supports_view_only_camera_navigation_and_fit(self):
        for markup in (
            'MouseRightButtonDown="NativeViewportSurface_RightButtonDown"',
            'MouseRightButtonUp="NativeViewportSurface_RightButtonUp"',
            'MouseDown="NativeViewportSurface_MiddleButtonDown"',
            'MouseUp="NativeViewportSurface_MiddleButtonUp"',
            'MouseMove="NativeViewportSurface_MouseMove"',
            'MouseWheel="NativeViewportSurface_MouseWheel"',
            'LostMouseCapture="NativeViewportSurface_LostMouseCapture"',
            'Click="NativeViewportFit_Click"',
            'Right-drag: orbit',
            'Middle-drag: pan',
        ):
            self.assertIn(markup, self.xaml)
        for behaviour in (
            "_nativeViewportYawRadians",
            "_nativeViewportPitchRadians",
            "_nativeViewportZoom",
            "_nativeViewportPanX",
            "_nativeViewportPanY",
            "NativeViewportSurface.CaptureMouse()",
            "MouseButton.Middle",
            "MouseButton.Right",
            "Math.Clamp(_nativeViewportZoom * factor, 0.15, 12.0)",
            "NativeViewportFit_Click",
            "NativeViewportSurface_LostMouseCapture",
            "_nativeViewportOrbitDragging = false",
            "_nativeViewportPanDragging = false",
            "fitScale * _nativeViewportZoom",
            "_nativeViewportPanX",
            "_nativeViewportPanY",
        ):
            self.assertIn(behaviour, self.window)
        # Mouse-down on a left-click selection must not start a pan gesture.
        self.assertIn("if (e.ChangedButton != MouseButton.Middle) return;", self.window)

    def test_viewport_selection_is_bound_to_host_document_and_session(self):
        self.assertIn("RouteNativeViewportSelection", self.window)
        self.assertIn("host_version", self.window)
        self.assertIn("session_id", self.window)
        self.assertIn("document_id", self.window)
        self.assertIn("PublishApprovedNativeAction", self.window)
        self.assertIn("SetNativeSelectionContext", self.window)

    def test_provider_switch_keeps_one_designer_control(self):
        providers = read("adapters/dotnet-workspace/NextAI.DotNetWorkspace/ReasoningProviders.cs")
        designer = read("adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs")
        self.assertIn("interface IReasoningProvider", providers)
        self.assertIn("LocalNextAIReasoningProvider", providers)
        self.assertIn("OpenAiCompatibleReasoningProvider", providers)
        self.assertIn("SetReasoningProvider", designer)
        self.assertIn("SwitchHost", designer)
        self.assertIn("SetReasoningProvider(new OpenAiCompatibleReasoningProvider())", self.window)
        self.assertIn("SetReasoningProvider(new LocalNextAIReasoningProvider())", self.window)
        self.assertIn("The same NextAI conversation remains open", self.window)
        self.assertNotIn("AssistantSurface.Content = ExternalReasoningCard()", self.window)

    def test_local_reasoner_can_propose_ordered_live_native_drawing_sequences(self):
        designer = read("adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs")
        self.assertIn("native_action_sequence", designer)
        self.assertIn("maxItems = 256", designer)
        self.assertIn("BuildNativeActionResponseSchema(projectContext, _hostId)", designer)
        self.assertIn("NativeActionSequenceApproved", designer)
        self.assertIn("ValidateNativeActionAgainstLiveTools(action, projectContext)", designer)
        self.assertIn("NativeActionSequenceJson", designer)
        self.assertIn("ExecuteNativeActionSequenceAsync", self.window)
        self.assertIn("Select exactly one mutation path per response", designer)
        self.assertIn("must be a separate mutation response", designer)
        self.assertIn("A native operation must be a separate mutation response", designer)
        self.assertIn("bimcraft.desktop_show", self.bimcraft)
        self.assertIn("HostHandoffStore.ValidateNativeToolArguments(arguments, schema)", self.window)
        self.assertIn("MonitorNativeActionReceiptAsync(requestId, control, activeHost.Name)", self.window)
        self.assertIn("active host version, document or session changed during the sequence", self.window)
        self.assertIn("Remaining operations were not queued", self.window)

    def test_external_mcp_can_submit_one_approved_native_drawing_sequence(self):
        program = read("apps/NextAI.McpServer/Program.cs")
        bridge = read("adapters/dotnet-workspace/NextAI.DotNetWorkspace/McpApprovalBridge.cs")
        self.assertIn("nextai.request_native_action_sequence", program)
        self.assertIn("maxItems = 256", program)
        self.assertIn("RequestNativeActionSequence(arguments)", program)
        self.assertIn("ValidateNativeToolArguments(arguments, schema)", program)
        self.assertIn("nextai.mcp-action-sequence-proposal.v1", program)
        self.assertIn("ProcessSequenceProposal(root, requestId, owner)", bridge)
        self.assertIn("ValidateNativeToolArguments(arguments, schema)", bridge)
        self.assertIn("ShowSequenceApprovalDialog(owner, message)", bridge)
        self.assertIn("VerticalScrollBarVisibility = ScrollBarVisibility.Auto", bridge)
        self.assertIn("Approve complete sequence", bridge)
        self.assertIn("approved-sequences", bridge)
        self.assertIn("TryClaimNextApprovedSequence", bridge)
        self.assertIn("approved_by_user = true", bridge)
        self.assertIn("CompleteApprovedSequence", bridge)
        self.assertIn("approved_sequence_ready", bridge)
        self.assertIn("executing_native_sequence", bridge)
        self.assertIn("TryClaimNextApprovedSequence(", self.window)
        self.assertIn("ExecuteNativeActionSequenceAsync(", self.window)
        self.assertIn("CompleteApprovedSequence(", self.window)

    def test_revit_exposes_native_straight_and_dog_leg_3d_stairs(self):
        dispatcher = read("adapters/revit/NextAI.Revit/RevitNativeToolDispatcher.cs")
        workflow = read(".github/workflows/nextai-native-connector-contract.yml")
        self.assertIn('DescribeTool("revit.create_stair", stairSchema.RootElement, false)', dispatcher)
        self.assertIn('New-NextAiCiNativeTool "revit" "revit.create_stair"', workflow)
        self.assertIn('native_3d_stairs -ne $true', workflow)
        for target in ('2021', '2022', '2023', '2024', '2025', '2026', '2027'):
            self.assertIn('Year = "' + target + '"', workflow)
        self.assertIn('"coordinate_system":{"type":"string","enum":["project_internal_origin"]}', dispatcher)
        self.assertIn('ReadString(arguments, "coordinate_system") != "project_internal_origin"', dispatcher)
        self.assertIn('"revit.create_stair" => CreateStair', dispatcher)
        self.assertIn("new StairsEditScope(document", dispatcher)
        self.assertIn("StairsRun.CreateStraightRun", dispatcher)
        self.assertIn("StairsLanding.CanCreateAutomaticLanding", dispatcher)
        self.assertIn("StairsLanding.CreateAutomaticLanding", dispatcher)
        self.assertIn("persistedStairs.GetStairsRuns()", dispatcher)
        self.assertIn("persistedStairs.GetStairsLandings()", dispatcher)
        self.assertIn('"run_element_ids", "landing_element_ids"', dispatcher)
        self.assertIn('or "revit.create_stair"', dispatcher)
        self.assertIn("dog_leg_has_automatic_native_landing", dispatcher)
        self.assertIn("landing_parent_relationships_read_back = true", dispatcher)
        self.assertIn("landing_geometry_read_back = true", dispatcher)
        self.assertIn("generated stair was removed instead of returning an unverified success receipt", dispatcher)

    def test_revit_3d_shell_claims_only_native_slabs_openings_and_roof(self):
        mcp = read("apps/NextAI.McpServer/Program.cs")
        builder = read("adapters/revit/NextAI.Revit/FloorPlanBuilder.cs")
        self.assertIn("native_floor_slabs = true", mcp)
        self.assertIn("native_slab_openings_and_stair_wells = true", mcp)
        self.assertIn("native_roof_geometry = true", mcp)
        self.assertIn("native_3d_stairs = architectureNativeTools.Any", mcp)
        self.assertIn("CreateNativeFloorSlab", builder)
        self.assertIn("CreateFloorSlabOpening", builder)
        self.assertIn("CreateNativeFootprintRoof", builder)
        self.assertIn("native_2d_plan_detail_only_not_a_3d_revit_stair_element", builder)


if __name__ == "__main__":
    unittest.main()


    def test_bimcraft_room_area_readback_requires_explicit_square_units(self):
        self.assertIn("CollectBimCraftRoomAreaMeasurements", self.bimcraft)
        self.assertIn("TryReadBimCraftNativeRoomAreaM2", self.bimcraft)
        self.assertIn('"area_m2"', self.bimcraft)
        self.assertIn('"area_units"', self.bimcraft)
        self.assertIn('"pending_host_geometry_readback"', self.bimcraft)
        self.assertIn('CallTool("query_elements", new { })', self.bimcraft)
