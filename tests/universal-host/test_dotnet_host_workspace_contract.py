from __future__ import annotations

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class DotNetNativeWorkspaceContractTests(unittest.TestCase):
    def test_autoCAD_and_revit_embed_the_same_local_conversation_control(self):
        auto = (ROOT / "adapters/autocad/NextAI.AutoCAD/NextAIExtension.cs").read_text(encoding="utf-8")
        revit = (ROOT / "adapters/revit/NextAI.Revit/NextAIApplication.cs").read_text(encoding="utf-8")
        control = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        self.assertIn("NextAIDesignerControl", auto)
        self.assertIn("NextAIDesignerControl", revit)
        self.assertIn("PlanApproved", auto)
        self.assertIn("PlanApproved", revit)
        self.assertIn("127.0.0.1:8001/v1/chat/completions", control)
        self.assertIn("next3d-nextai", control)
        self.assertIn('Content = "Approve & Create"', control)
        self.assertIn("Designed by Yakub Muhammed Olajuwon", control)
        self.assertIn("WHAT NEXTAI IS DOING", control)
        self.assertIn("public void ReportProgress(string message)", control)
        self.assertIn("RenderFloorPlanPreview", control)
        self.assertIn("SCHEMATIC PREVIEW", control)
        self.assertIn("new Canvas", control)
        self.assertIn("Visibility.Collapsed", control)

    def test_shared_dotnet_designer_includes_live_version_matched_workspace_each_turn(self):
        source = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        client = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/LiveWorkspaceClient.cs").read_text(encoding="utf-8")
        self.assertIn("ReadWorkspaceJsonAsync(_hostId, _hostVersion)", source)
        self.assertIn("live_workspace = liveWorkspace", source)
        self.assertIn("workspace_observation", source)
        self.assertIn("expectedVersion", client)
        self.assertIn("application_version", client)

    def test_global_prompt_distinguishes_new_design_from_existing_project_operator_mode(self):
        source = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        self.assertIn("MODE SELECTION IS MANDATORY", source)
        self.assertIn("For a DIRECT EDIT to an EXISTING open drawing or BIM project", source)
        self.assertIn("For a NEW building or design brief", source)
        self.assertIn("typed operator_plan", source)
        self.assertNotIn("Your only job is to interview the user and prepare a validated proposal", source)

    def test_shared_designer_sends_native_viewport_image_as_multimodal_content_part(self):
        source = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        workspace = (ROOT / "adapters/universal-host/live_workspace.py").read_text(encoding="utf-8")
        self.assertIn('TryGetProperty("viewport_image"', source)
        self.assertIn('type = "image_url"', source)
        self.assertIn("data:image/jpeg;base64,", source)
        self.assertIn("object userContent = userMessage", source)
        self.assertIn('new { type = "text", text = userMessage }', source)
        self.assertIn('messages.Add(new { role = "user", content = userContent })', source)
        self.assertIn("viewportDataUrl", source)
        self.assertIn("viewport_image = viewportImageMetadata", source)
        self.assertIn('normalised["viewport_image"]', workspace)
        self.assertIn('"viewport_image": snapshot.get("viewport_image")', workspace)

    def test_autocad_and_revit_capture_native_workspace_before_network_awaits(self):
        autocad = (ROOT / "adapters/autocad/NextAI.AutoCAD/AutoCADWorkspaceObserver.cs").read_text(encoding="utf-8")
        revit = (ROOT / "adapters/revit/NextAI.Revit/RevitWorkspaceObserver.cs").read_text(encoding="utf-8")
        auto_capture = autocad.index("object snapshot = Capture(doc);")
        auto_register = autocad.index("await BrokerRegistration.RegisterAsync(")
        revit_capture = revit.index("object snapshot = Capture(uiapp, uidoc, applicationVersion);")
        revit_register = revit.index("await BrokerRegistration.RegisterAsync(applicationVersion)")
        self.assertLess(auto_capture, auto_register)
        self.assertLess(revit_capture, revit_register)

    def test_autodesk_native_window_capture_runs_off_the_host_ui_thread(self):
        autocad = (ROOT / "adapters/autocad/NextAI.AutoCAD/AutoCADWorkspaceObserver.cs").read_text(encoding="utf-8")
        revit = (ROOT / "adapters/revit/NextAI.Revit/RevitWorkspaceObserver.cs").read_text(encoding="utf-8")
        helper = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NativeViewportCapture.cs").read_text(encoding="utf-8")
        self.assertLess(autocad.index("object snapshot = Capture(doc);"), autocad.index("Task.Run(() => NativeViewportCapture.CaptureWindow"))
        self.assertLess(revit.index("object snapshot = Capture(uiapp, uidoc, applicationVersion);"), revit.index("Task.Run(() => NativeViewportCapture.CaptureWindow"))
        self.assertIn("AttachViewportImage(snapshot, image)", autocad)
        self.assertIn("AttachViewportImage(snapshot, image)", revit)
        self.assertIn("public static object AttachViewportImage", helper)
        self.assertIn("PrintWindow(hwnd", helper)

    def test_all_dotnet_hosts_capture_their_own_native_application_window(self):
        helper = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NativeViewportCapture.cs").read_text(encoding="utf-8")
        autocad = (ROOT / "adapters/autocad/NextAI.AutoCAD/AutoCADWorkspaceObserver.cs").read_text(encoding="utf-8")
        revit = (ROOT / "adapters/revit/NextAI.Revit/RevitWorkspaceObserver.cs").read_text(encoding="utf-8")
        bimcraft = (ROOT / "apps/NextAI.Desktop/BIMCraftMcpService.cs").read_text(encoding="utf-8")
        self.assertIn("PrintWindow(hwnd", helper)
        self.assertIn("JpegBitmapEncoder", helper)
        self.assertIn("MaximumRawImageBytes", helper)
        self.assertIn("maxWidth = 800", helper)
        self.assertIn("outputWidth", helper)
        self.assertIn("Substring(0, Math.Min(100", helper)
        self.assertIn("CaptureWindow(", autocad)
        self.assertIn("AcApp.MainWindow.Handle", autocad)
        self.assertIn("uiapp.MainWindowHandle", revit)
        self.assertIn('FindProcessWindow("bimcraft", "nextbim")', bimcraft)

    def test_multimodal_host_panel_accepts_bounded_png_and_jpeg_viewports(self):
        source = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        self.assertIn('imageData.StartsWith("/9j/"', source)
        self.assertIn('imageData.StartsWith("iVBORw0KGgo"', source)
        self.assertIn('viewportDataUrl = "data:" + mime + ";base64," + imageData', source)
        self.assertIn("imageData.Length <= 300000", source)
        self.assertIn("imageWidth <= 1600", source)
        self.assertIn("imageHeight <= 1200", source)

    def test_dotnet_designer_exposes_approved_host_specific_operator_plans(self):
        source = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        self.assertIn('operator_plan = new', source)
        self.assertIn('OperatorPlanApproved', source)
        self.assertIn('ValidateAndWrapOperatorPlan', source)
        self.assertIn('autocad.move_entity', source)
        self.assertIn('autocad.create_box_solid', source)
        self.assertIn('revit.place_door', source)
        self.assertIn('revit.create_floor', source)
        self.assertIn('observation_is_live', source)

    def test_autocad_operator_dispatch_uses_native_transaction_executor(self):
        source = (ROOT / "adapters/autocad/NextAI.AutoCAD/NextAIExtension.cs").read_text(encoding="utf-8")
        self.assertIn('CommandMethod("NEXTAIOPERATE")', source)
        self.assertIn("NativeOperatorExecutor.Execute(doc, json)", source)
        executor = (ROOT / "adapters/autocad/NextAI.AutoCAD/NativeOperatorExecutor.cs").read_text(encoding="utf-8")
        self.assertIn("StartTransaction()", executor)
        self.assertIn("LockDocument()", executor)
        self.assertIn("revision_hash", executor)
        self.assertIn("autocad.erase_entity", executor)
        self.assertIn('case "autocad.create_box_solid"', executor)
        self.assertIn("solid.CreateBox(lengthX, lengthY, height)", executor)

    def test_revit_publishes_native_levels_wall_types_and_loaded_family_symbols(self):
        observer = (ROOT / "adapters/revit/NextAI.Revit/RevitWorkspaceObserver.cs").read_text(encoding="utf-8")
        journal = (ROOT / "adapters/universal-host/live_workspace.py").read_text(encoding="utf-8")
        self.assertIn("nativeCatalogue", observer)
        self.assertIn("family_symbols", observer)
        self.assertIn("WallKind.Basic", observer)
        self.assertIn('"native_catalogue": _clean(snapshot.get("native_catalogue") or {})', journal)
        self.assertIn('"native_catalogue": snapshot["native_catalogue"]', journal)

    def test_autoCAD_and_revit_executors_reject_a_stale_live_revision(self):
        autocad = (ROOT / "adapters/autocad/NextAI.AutoCAD/NativeOperatorExecutor.cs").read_text(encoding="utf-8")
        revit = (ROOT / "adapters/revit/NextAI.Revit/RevitNativeOperatorExecutor.cs").read_text(encoding="utf-8")
        self.assertIn('GetProperty("revision_hash")', autocad)
        self.assertIn('GetProperty("model_revision_hash")', autocad)
        self.assertIn("The DWG changed after approval", autocad)
        self.assertIn('TryGetProperty("model_revision_hash"', revit)
        self.assertIn("The Revit model changed after approval", revit)

    def test_operator_plan_uses_model_revision_hash_not_transient_view_state(self):
        source = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        autocad = (ROOT / "adapters/autocad/NextAI.AutoCAD/NativeOperatorExecutor.cs").read_text(encoding="utf-8")
        revit = (ROOT / "adapters/revit/NextAI.Revit/RevitNativeOperatorExecutor.cs").read_text(encoding="utf-8")
        self.assertIn("model_revision_hash = workspace.TryGetProperty", source)
        self.assertIn('GetProperty("model_revision_hash")', autocad)
        self.assertIn('TryGetProperty("model_revision_hash"', revit)
        self.assertNotIn("double.IsFinite", source)
        self.assertNotIn("double.IsFinite", autocad)

    def test_revit_hosted_family_category_is_stable_and_localization_independent(self):
        observer = (ROOT / "adapters/revit/NextAI.Revit/RevitWorkspaceObserver.cs").read_text(encoding="utf-8")
        executor = (ROOT / "adapters/revit/NextAI.Revit/RevitNativeOperatorExecutor.cs").read_text(encoding="utf-8")
        designer = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        self.assertIn("RevitElementIdCompat.ToInt64(symbol.Category!.Id)", observer)
        self.assertIn("BuiltInCategory.OST_Doors", executor)
        self.assertIn("BuiltInCategory.OST_Windows", executor)
        self.assertIn("categoryKind", designer)
        self.assertNotIn('category.Contains(door ? "door" : "window", StringComparison.OrdinalIgnoreCase)', designer)

    def test_bimcraft_desktop_mcp_service_registers_and_publishes_live_workspace(self):
        source = (ROOT / "apps/NextAI.Desktop/BIMCraftMcpService.cs").read_text(encoding="utf-8")
        self.assertIn("v1/hosts/register", source)
        self.assertIn("RegisterBrokerHost()", source)
        self.assertIn("PublishWorkspaceSnapshot", source)
        self.assertIn('["native_catalogue"]', source)
        self.assertIn('["objects"] = objects', source)
        self.assertIn("LiveWorkspaceClient.PublishWorkspaceAsync", source)

    def test_bimcraft_operator_uses_live_catalogue_and_approved_atomic_handoff(self):
        designer = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        handoff = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/HostHandoffStore.cs").read_text(encoding="utf-8")
        service = (ROOT / "apps/NextAI.Desktop/BIMCraftMcpService.cs").read_text(encoding="utf-8")
        main = (ROOT / "apps/NextAI.Desktop/MainWindow.xaml.cs").read_text(encoding="utf-8")
        self.assertIn('case "bimcraft":', designer)
        self.assertIn("CollectNativeToolIds(commands, prefix, discovered)", designer)
        self.assertIn("ValidateBIMCraftCommandArguments", service)
        self.assertIn("PublishApprovedOperatorPlan", handoff)
        self.assertIn('operation = "execute_operator_plan"', handoff)
        self.assertIn("PublishWorkspaceSnapshot", service)
        self.assertIn("OperatorPlanApproved", main)
        self.assertIn("ReadConnectorStatus", main)

    def test_bimcraft_operator_queue_executes_native_command_plan_with_revision_guard(self):
        service = (ROOT / "apps/NextAI.Desktop/BIMCraftMcpService.cs").read_text(encoding="utf-8")
        self.assertIn('operation == "execute_operator_plan"', service)
        self.assertIn("ExecuteApprovedOperatorPlan", service)
        self.assertIn("BuildOperatorScript", service)
        self.assertIn("model_revision_hash", service)
        self.assertIn("dry_run = true", service)
        self.assertIn("dry_run = false", service)
        self.assertIn('CallTool("inspect_model"', service)
        self.assertIn("PublishWorkspaceSnapshot(force: true)", service)
        self.assertIn("ValidateBIMCraftCommandArguments", service)
        self.assertIn("JsonTypeMatches", service)

    def test_shared_operator_and_autocad_executor_are_net48_compatible(self):
        designer = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        autocad = (ROOT / "adapters/autocad/NextAI.AutoCAD/NativeOperatorExecutor.cs").read_text(encoding="utf-8")
        self.assertNotIn("double.IsFinite", designer)
        self.assertNotIn("double.IsFinite", autocad)

    def test_revit_family_hosting_uses_language_neutral_category_ids(self):
        observer = (ROOT / "adapters/revit/NextAI.Revit/RevitWorkspaceObserver.cs").read_text(encoding="utf-8")
        executor = (ROOT / "adapters/revit/NextAI.Revit/RevitNativeOperatorExecutor.cs").read_text(encoding="utf-8")
        designer = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        self.assertIn("category_kind", observer)
        self.assertIn("BuiltInCategory.OST_Doors", executor)
        self.assertIn("BuiltInCategory.OST_Windows", executor)
        self.assertIn("categoryKind", designer)
        self.assertNotIn('category.IndexOf(door ? "door" : "window"', designer)

    def test_no_legacy_host_code_uses_double_is_finite(self):
        for path in (
            ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs",
            ROOT / "adapters/autocad/NextAI.AutoCAD/NativeOperatorExecutor.cs",
            ROOT / "adapters/revit/NextAI.Revit/RevitNativeOperatorExecutor.cs",
        ):
            self.assertNotIn("double.IsFinite", path.read_text(encoding="utf-8"))

    def test_native_handoff_receipts_return_to_the_desktop_operator_ui(self):
        handoff = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/HostHandoffStore.cs").read_text(encoding="utf-8")
        main = (ROOT / "apps/NextAI.Desktop/MainWindow.xaml.cs").read_text(encoding="utf-8")
        service = (ROOT / "apps/NextAI.Desktop/BIMCraftMcpService.cs").read_text(encoding="utf-8")
        self.assertIn("TryReadReceipt", handoff)
        self.assertIn("RefreshPendingReceipt", main)
        self.assertIn("CompleteNativeOperation", main)
        self.assertIn("_queuePollActive", service)
        self.assertIn("Interlocked.Exchange", service)

    def test_bimcraft_operator_exposes_full_undoable_edit_catalogue_and_checks_required_args(self):
        designer = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        service = (ROOT / "apps/NextAI.Desktop/BIMCraftMcpService.cs").read_text(encoding="utf-8")
        self.assertIn("Take(256)", designer)
        self.assertIn("undo.ValueKind == JsonValueKind.True", designer)
        self.assertIn('string.Equals(kind.GetString(), "edit"', designer)
        self.assertIn("ReadBimCraftTextParameters", designer)
        self.assertIn("ReadBimCraftTextParameters", service)
        self.assertIn("parameter.Value && !arguments.TryGetProperty", designer)
        self.assertIn("parameter.Value && !arguments.TryGetProperty", service)

    def test_shared_desktop_routes_freecad_approved_native_operator_plans(self):
        handoff = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/HostHandoffStore.cs").read_text(encoding="utf-8")
        main = (ROOT / "apps/NextAI.Desktop/MainWindow.xaml.cs").read_text(encoding="utf-8")
        designer = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        self.assertIn('host != "freecad"', handoff)
        self.assertIn('host.Id != "freecad"', main)
        self.assertIn('case "freecad":', designer)
        self.assertIn('CollectNativeToolIds(commands, prefix, discovered)', designer)
        self.assertIn('tool.StartsWith("freecad."', designer)

    def test_freecad_operator_handoff_is_version_matched_open_document_and_twenty_step_bounded(self):
        panel = (ROOT / "adapters/freecad/NextAIWorkbench/nextai_panel.py").read_text(encoding="utf-8")
        handoff = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/HostHandoffStore.cs").read_text(encoding="utf-8")
        designer = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        self.assertIn("App.Version()[:3]", panel)
        self.assertIn('(host == "freecad" ? 20 : 40)', handoff)
        self.assertIn('(host == "freecad" ? 20 : 40)', handoff)
        self.assertIn('string.Equals(documentIdNode.GetString(), "no-open-document"', designer)
        self.assertIn('string.Equals(_hostId, "freecad"', designer)
        self.assertIn("maxItems = maxOperatorActions", designer)
        self.assertIn("actions.GetArrayLength() > maxOperatorActions", designer)

    def test_bimcraft_cli_is_discovered_without_manual_path_configuration(self):
        source = (ROOT / "apps/NextAI.Desktop/BIMCraftMcpService.cs").read_text(encoding="utf-8")
        self.assertIn("ResolveBimCraftCli", source)
        self.assertIn('Process.GetProcessesByName(processName)', source)
        self.assertIn('Path.Combine(folder, cliName)', source)
        self.assertIn("SpecialFolder.ProgramFiles", source)
        self.assertIn("SpecialFolder.LocalApplicationData", source)
        self.assertIn('Environment.GetEnvironmentVariable("BIMCRAFT_CLI")', source)

    def test_running_bimcraft_is_auto_selected_before_its_heartbeat_exists(self):
        source = (ROOT / "apps/NextAI.Desktop/MainWindow.xaml.cs").read_text(encoding="utf-8")
        self.assertIn("IsBimCraftProcessRunning", source)
        self.assertIn('Process.GetProcessesByName("bimcraft")', source)
        self.assertIn('Process.GetProcessesByName("nextbim")', source)
        self.assertIn('detected = "bimcraft"', source)
        self.assertIn("NextAI searches standard install folders and falls back to PATH", source)

    def test_revit_dockable_pane_opens_automatically_after_startup(self):
        source = (ROOT / "adapters/revit/NextAI.Revit/NextAIApplication.cs").read_text(encoding="utf-8")
        self.assertIn("application.Idling += ShowNextAIOnFirstIdle", source)
        self.assertIn("GetDockablePane(new DockablePaneId(PaneGuid)).Show()", source)
        self.assertIn("application.Idling -= ShowNextAIOnFirstIdle", source)
        self.assertIn("NextAI could not auto-open", source)

    def test_autocad_executes_approved_plan_in_native_command_and_transaction(self):
        source = (ROOT / "adapters/autocad/NextAI.AutoCAD/NextAIExtension.cs").read_text(encoding="utf-8")
        builder = (ROOT / "adapters/autocad/NextAI.AutoCAD/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        self.assertIn("NEXTAIBUILDFLOORPLAN", source)
        self.assertIn("FloorPlanBuilder.Build", source)
        self.assertIn("StartTransaction", builder)
        self.assertIn("AlignedDimension", builder)
        self.assertIn("not semantic BIM Rooms", builder)

    def test_revit_executes_approved_plan_through_external_event_and_transaction(self):
        source = (ROOT / "adapters/revit/NextAI.Revit/NextAIApplication.cs").read_text(encoding="utf-8")
        builder = (ROOT / "adapters/revit/NextAI.Revit/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        self.assertIn("QueueFloorPlan", source)
        self.assertIn("externalEvent.Raise()", source)
        self.assertIn("FloorPlanBuilder.Build", source)
        self.assertIn("Wall.Create", builder)
        self.assertIn("NewRoom", builder)
        self.assertIn("room.Area", builder)
        self.assertIn("transaction.RollBack", builder)

    def test_opening_support_is_host_specific_and_never_silently_omitted(self):
        source = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        self.assertIn('openings.GetArrayLength() > 0', source)
        self.assertIn('!string.Equals(_hostId, "autocad", StringComparison.OrdinalIgnoreCase)', source)
        self.assertIn("Revit, FreeCAD and BIMCraft remain gated", source)
        # AutoCAD is limited to validated plan-view drafting symbols; the shared
        # designer does not claim hosted Revit/FreeCAD/BIMCraft door families.
        self.assertIn("supports plan-view wall gaps and symbols only", source)

    def test_opt_in_native_trace_capture_is_visible_for_all_four_hosts(self):
        designer = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        recorder = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NativeOperatorTraceRecorder.cs").read_text(encoding="utf-8")
        self.assertIn('_hostId is "autocad" or "revit" or "freecad" or "bimcraft"', designer)
        self.assertIn("ArmForNextApprovedExecution(_hostId)", designer)
        self.assertIn('host is not ("autocad" or "revit" or "freecad" or "bimcraft")', recorder)
        self.assertIn("ConsumeCapturePermission(hostId)", recorder)
        self.assertIn("DiscardPendingOneShotCapture(string hostId)", recorder)

    def test_freecad_and_bimcraft_training_traces_require_exact_live_tool_schemas(self):
        recorder = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NativeOperatorTraceRecorder.cs").read_text(encoding="utf-8")
        freecad = (ROOT / "adapters/freecad/NextAIWorkbench/nextai_panel.py").read_text(encoding="utf-8")
        bimcraft = (ROOT / "apps/NextAI.Desktop/BIMCraftMcpService.cs").read_text(encoding="utf-8")
        main = (ROOT / "apps/NextAI.Desktop/MainWindow.xaml.cs").read_text(encoding="utf-8")
        self.assertIn('TryGetProperty("live_tool_schemas"', recorder)
        self.assertIn('source.GetString() != "live_host"', recorder)
        self.assertIn('["schema"] = exactSchema.Clone()', recorder)
        self.assertIn('operator_receipt["live_tool_schemas"] = live_tool_schemas', freecad)
        self.assertIn('schema = commandRecord.Clone()', bimcraft)
        self.assertIn('live_tool_schemas = liveSchemasPresent ? freecadSchemas.Clone() : default', main)
        self.assertIn('live_tool_schemas = liveSchemasPresent ? bimcraftSchemas.Clone() : default', main)

    def test_standalone_native_trace_only_counts_when_post_revision_matches_host_receipt(self):
        main = (ROOT / "apps/NextAI.Desktop/MainWindow.xaml.cs").read_text(encoding="utf-8")
        self.assertIn('string.Equals(resultRevision, observedRevision, StringComparison.Ordinal)', main)
        self.assertIn('string.Equals(afterRevisionNode.GetString(), observedRevision, StringComparison.Ordinal)', main)
        self.assertIn('NativeOperatorTraceRecorder.TryRecordSuccessfulExecution(', main)

    def test_autocad_reopen_lifecycle_records_native_save_reopen_evidence(self):
        source = (ROOT / "adapters/autocad/NextAI.AutoCAD/NextAIExtension.cs").read_text(encoding="utf-8")
        recorder = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NativeOperatorTraceRecorder.cs").read_text(encoding="utf-8")
        self.assertIn("DocumentToBeDestroyed += OnDocumentToBeDestroyed", source)
        self.assertIn("DocumentCreated += OnDocumentCreated", source)
        self.assertIn("args.Document?.Name", source)
        self.assertIn("ClosedDrawingPaths.Add(fullPath)", source)
        self.assertIn("ClosedDrawingPaths.Remove(fullPath)", source)
        self.assertIn("TryRecordPendingSaveReopen(\n                \"autocad\"", source)
        self.assertIn("ModelContentHash(reopenedRoot)", recorder)
        self.assertIn("TryRecordSaveReopen(host, recordId, savedNativeFilePath, reopenedWorkspaceJson)", recorder)

    def test_shared_l3_verifier_requires_a_host_close_marker_and_all_four_hosts(self):
        recorder = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NativeOperatorTraceRecorder.cs").read_text(encoding="utf-8")
        self.assertIn("RecordNativeDocumentClosed(", recorder)
        self.assertIn("nextai-native-document-close-marker.v1", recorder)
        self.assertIn("native_file_path_sha256", recorder)
        self.assertIn("HasMatchingNativeCloseMarker(", recorder)
        self.assertIn("expectedHostVersion, expectedProjectHash, savedNativeFilePath, reopenedObservedAt)", recorder)
        self.assertIn('host is not ("autocad" or "revit" or "freecad" or "bimcraft")', recorder)
        self.assertIn("ModelContentHash(reopenedRoot)", recorder)
        self.assertIn("TryRecordPendingSaveReopen(string hostId, string reopenedWorkspaceJson)", recorder)
        self.assertIn("TryReadObservationTime(reopenedRoot", recorder)
        self.assertIn("reopenedObservedAt > closedAt", recorder)
        journal = (ROOT / "adapters/universal-host/live_workspace.py").read_text(encoding="utf-8")
        self.assertIn('"last_observed_at": current["last_observed_at"]', journal)

    def test_desktop_polls_l3_markers_for_all_four_connected_hosts(self):
        source = (ROOT / "apps/NextAI.Desktop/MainWindow.xaml.cs").read_text(encoding="utf-8")
        self.assertIn("await PollPendingNativeSaveReopenReceiptsAsync()", source)
        self.assertIn("foreach (string hostId in HostDetectionOrder)", source)
        self.assertIn("ReadConnectorStatus(hostId, maxAgeSeconds: 20)", source)
        self.assertIn("TryRecordPendingSaveReopen(hostId, workspace)", source)
        self.assertIn("ReadWorkspaceJsonAsync(hostId, version)", source)
        self.assertIn("ReadWorkspaceJsonAsync(hostId, version)", source)

    def test_freecad_native_document_close_emits_shared_lifecycle_marker(self):
        source = (ROOT / "adapters/freecad/NextAIWorkbench/workspace_observer.py").read_text(encoding="utf-8")
        self.assertIn("def slotDeletedDocument(self, document)", source)
        self.assertIn("_record_native_close_marker(", source)
        self.assertIn('"FreeCAD.slotDeletedDocument"', source)
        self.assertIn('Path(local) / "NextAI" / "operator-traces" / "lifecycle" / "closed"', source)

    def test_bimcraft_desktop_service_emits_close_marker_before_any_model_inspection(self):
        service = (ROOT / "apps/NextAI.Desktop/BIMCraftMcpService.cs").read_text(encoding="utf-8")
        marker_branch = service.index("if (HasExplicitNullActiveDocument(desktopMap))")
        model_inspection = service.index('JsonElement inspected = CallTool("inspect_model", new { });')
        self.assertLess(marker_branch, model_inspection)
        self.assertIn('RecordNativeDocumentClosed(\n                        "bimcraft"', service)
        self.assertIn("_lastObservedDocumentId", service)
        self.assertIn("_lastObservedDocumentPath", service)
        self.assertIn("private static bool HasExplicitNullActiveDocument", service)

    def test_bimcraft_emits_close_marker_only_from_explicit_live_null_document(self):
        source = (ROOT / "adapters/bimcraft/mcp_client.py").read_text(encoding="utf-8")
        self.assertIn("explicit_null_document = False", source)
        self.assertIn('if explicit_null_document and isinstance(previous, dict):', source)
        self.assertIn('"BIMCraft.desktop_context.active_document_null"', source)
        self.assertIn("def _record_native_close_marker(", source)
        self.assertIn("self._last_observed_document = None", source)
        self.assertNotIn("self._record_native_close_marker(\n                        \"bimcraft\",\n                        previous", source.split("def close(self)", 1)[-1])

    def test_revit_document_opened_lifecycle_records_native_save_reopen_evidence(self):
        source = (ROOT / "adapters/revit/NextAI.Revit/NextAIApplication.cs").read_text(encoding="utf-8")
        recorder = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NativeOperatorTraceRecorder.cs").read_text(encoding="utf-8")
        self.assertIn("using Autodesk.Revit.DB.Events;", source)
        self.assertIn("ControlledApplication.DocumentClosing += OnDocumentClosingForOperatorEvidence", source)
        self.assertIn("ControlledApplication.DocumentClosed += OnDocumentClosedForOperatorEvidence", source)
        self.assertIn("ControlledApplication.DocumentOpened += OnDocumentOpenedForOperatorEvidence", source)
        self.assertIn("args.Document?.PathName", source)
        self.assertIn("ClosingProjectPathsByDocumentId[args.DocumentId]", source)
        self.assertIn("args.Status != RevitAPIEventStatus.Succeeded", source)
        self.assertIn("ClosedProjectPaths.Remove(fullPath)", source)
        self.assertIn('TryRecordPendingSaveReopen(\n                "revit"', source)
        self.assertIn("ControlledApplication.DocumentOpened -= OnDocumentOpenedForOperatorEvidence", source)
        self.assertIn("model_content_unchanged", recorder)

    def test_first_dotnet_floor_plan_slice_refuses_incomplete_multi_storey_claims(self):
        source = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        self.assertIn("The shared room/wall proposal is not by itself a complete building.", source)
        self.assertIn("Do not claim native multi-storey creation", source)
        self.assertIn("ValidateBuildingSpec(buildingSpec)", source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
