using System.Net.Http;
using System.Text;
using System.Text.Json;
using System.IO;
using Exception = System.Exception;
using Autodesk.AutoCAD.Runtime;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using Autodesk.AutoCAD.Windows;
using System.Windows.Forms.Integration;
using NextAI.DotNetWorkspace;
using AcApp = Autodesk.AutoCAD.ApplicationServices.Core.Application;

[assembly: ExtensionApplication(typeof(NextAI.AutoCAD.NextAIExtension))]
[assembly: CommandClass(typeof(NextAI.AutoCAD.NextAICommands))]
[assembly: CommandClass(typeof(NextAI.AutoCAD.NextAIHostAcceptanceCommands))]
[assembly: CommandClass(typeof(NextAI.AutoCAD.NextAINativeActionCommands))]

namespace NextAI.AutoCAD;

public sealed class NextAIExtension : IExtensionApplication
{
    internal static PaletteSet? Palette;
    private static bool _shownOnFirstDrawing;
    private static System.Windows.Forms.Timer? _handoffTimer;
    private static bool _handoffQueued;
    private static bool _nativeActionQueued;
    private static object? _nativeUiCatalog;
    private static DateTime _lastNativeUiCatalogCaptureUtc = DateTime.MinValue;

    private static void RefreshNativeUiCatalog()
    {
        if (DateTime.UtcNow - _lastNativeUiCatalogCaptureUtc < TimeSpan.FromSeconds(5))
            return;
        _nativeUiCatalog = NativeRibbonCatalog.Capture("autocad", HostInfo.Version());
        _lastNativeUiCatalogCaptureUtc = DateTime.UtcNow;
    }

    public void Initialize()
    {
        Environment.SetEnvironmentVariable("NEXTAI_HOST_ID", "autocad");
        // Take an initial read-only ribbon snapshot. The heartbeat refreshes it
        // periodically after the UI finishes loading or the workspace changes.
        RefreshNativeUiCatalog();
        // Register the active AutoCAD process and its observed Ribbon surface.
        // Failure to reach the optional local broker must not interrupt AutoCAD startup.
        _ = BrokerRegistration.RegisterAsync().ContinueWith(
            _ => { },
            TaskScheduler.Default);
        _handoffTimer = new System.Windows.Forms.Timer { Interval = 2000 };
        _handoffTimer.Tick += (_, _) => PollApprovedHandoff();
        _handoffTimer.Start();
        AcApp.DocumentManager.DocumentCreated += (_, _) => UpdatePanel();
        try
        {
            Palette ??= BuildPalette();
            Palette.Visible = true;
            _shownOnFirstDrawing = true;
        }
        catch
        {
            // Some AutoCAD start-page states defer palette creation until a drawing is activated.
            _shownOnFirstDrawing = false;
        }
        AcApp.DocumentManager.DocumentActivated += (_, _) =>
        {
            UpdatePanel();
            if (!_shownOnFirstDrawing)
            {
                Palette ??= BuildPalette();
                Palette.Visible = true;
                _shownOnFirstDrawing = true;
            }
        };
    }

    public void Terminate()
    {
        _handoffTimer?.Stop();
        _handoffTimer?.Dispose();
        _handoffTimer = null;
        try { HostHandoffStore.WriteConnectorStatus("autocad", HostInfo.Product(), HostInfo.Version(),
            "autocad-managed-dotnet", "0.1.0", connected: false, nativeUiCatalog: _nativeUiCatalog); } catch { }
    }

    private static void PollApprovedHandoff()
    {
        try
        {
            RefreshNativeUiCatalog();
            var doc = AcApp.DocumentManager.MdiActiveDocument;
            HostHandoffStore.WriteConnectorStatus("autocad", HostInfo.Product(), HostInfo.Version(),
                "autocad-managed-dotnet", "0.1.0", nativeUiCatalog: _nativeUiCatalog,
                availableNativeTools: AutoCADNativeToolDispatcher.BuildLiveTools(),
                documentId: AutoCADNativeToolDispatcher.ActiveDocumentId(doc),
                sessionId: AutoCADNativeToolDispatcher.SessionId);
            if (doc is null)
            {
                NativeGeometrySnapshotStore.Clear("autocad");
                return;
            }
            try { AutoCADNativeToolDispatcher.PublishGeometrySnapshot(doc); }
            catch { /* A failed read-only snapshot must never interrupt AutoCAD or native action polling. */ }

            // Native typed actions have their own queue and receipt lifecycle. The
            // existing floor-plan queue remains intact and is processed afterwards.
            if (!_nativeActionQueued)
            {
                var nativeAction = HostHandoffStore.TryClaimNextNativeAction("autocad");
                if (nativeAction is not null)
                {
                    NextAINativeActionCommands.PendingAction = nativeAction.Value;
                    _nativeActionQueued = true;
                    doc.SendStringToExecute("NEXTAIPROCESSNATIVEACTION ", true, false, false);
                    return;
                }
            }
            if (_handoffQueued || _nativeActionQueued) return;
            var claimed = HostHandoffStore.TryClaimNext("autocad");
            if (claimed is null) return;
            NextAICommands.PendingHandoff = claimed.Value;
            _handoffQueued = true;
            doc.SendStringToExecute("NEXTAIPROCESSHANDOFF ", true, false, false);
        }
        catch
        {
            // Never interrupt AutoCAD's UI loop because the optional NextAI handoff store is unavailable.
        }
    }

    internal static void HandoffFinished() => _handoffQueued = false;
    internal static void NativeActionFinished() => _nativeActionQueued = false;

    [CommandMethod("NEXTAI", CommandFlags.Session)]
    public static void ShowWorkspace()
    {
        Palette ??= BuildPalette();
        Palette.Visible = true;
        UpdatePanel();
    }

    private static PaletteSet BuildPalette()
    {
        var palette = new PaletteSet("NextAI",
            new Guid("A4CEFA7D-4E47-4CE3-9DD4-2B2D6B29A7E1"))
        {
            Style = PaletteSetStyles.ShowAutoHideButton | PaletteSetStyles.ShowCloseButton,
            MinimumSize = new System.Drawing.Size(340, 460),
            Size = new System.Drawing.Size(370, 560)
        };
        palette.Add("NextAI", new NextAIWorkspaceControl());
        return palette;
    }

    internal static void UpdatePanel()
    {
        if (Palette is null) return;
        Palette.Text = $"NextAI — AutoCAD {HostInfo.Version()}";
    }
}

internal static class HostInfo
{
    internal static string Version()
    {
        try { return Convert.ToString(AcApp.GetSystemVariable("ACADVER")) ?? "unknown"; }
        catch { return "unknown"; }
    }

    internal static string Product()
    {
        try { return Convert.ToString(AcApp.GetSystemVariable("PRODUCT")) ?? "AutoCAD"; }
        catch { return "AutoCAD"; }
    }
}

internal sealed class NextAIWorkspaceControl : System.Windows.Forms.UserControl
{
    internal static NextAIDesignerControl? ActiveDesigner;

    public NextAIWorkspaceControl()
    {
        var designer = new NextAIDesignerControl("autocad", HostInfo.Version(), CurrentDrawingContext);
        ActiveDesigner = designer;
        designer.NativeActionApproved += (_, args) =>
        {
            try
            {
                var active = AcApp.DocumentManager.MdiActiveDocument
                    ?? throw new InvalidOperationException("Open an AutoCAD drawing before approving a native action.");
                string requestId = HostHandoffStore.PublishApprovedNativeAction(
                    "autocad",
                    HostInfo.Version(),
                    AutoCADNativeToolDispatcher.ActiveDocumentId(active),
                    args.ToolId,
                    args.SchemaHash,
                    args.ArgumentsJson,
                    args.IdempotencyKey);
                designer.ReportProgress("Approved AutoCAD native action queued. Request " + requestId + "; waiting for the host execution receipt.");
            }
            catch (Exception ex)
            {
                designer.ReportProgress("Could not queue the approved AutoCAD native action. No drawing changes were made. " + ex.Message);
                AcApp.ShowAlertDialog("NextAI could not queue the native action. No drawing changes were made.\\n" + ex.Message);
            }
        };
        designer.PlanApproved += (_, args) =>
        {
            designer.ReportProgress("Plan approved. Sending native DWG drawing operations to AutoCAD…");
            NextAICommands.PendingFloorPlanJson = args.FloorPlanJson;
            AcApp.DocumentManager.MdiActiveDocument?.SendStringToExecute("NEXTAIBUILDFLOORPLAN ", true, false, false);
        };

        var designerHost = new ElementHost
        {
            Child = designer,
            Dock = System.Windows.Forms.DockStyle.Fill,
            Width = 356,
            Height = 540,
            AutoSize = false
        };
        Controls.Add(designerHost);
    }

    private static string CurrentDrawingContext()
    {
        var doc = AcApp.DocumentManager.MdiActiveDocument;
        return JsonSerializer.Serialize(new
        {
            host_id = "autocad",
            product_name = HostInfo.Product(),
            application_version = HostInfo.Version(),
            connection = doc is null ? "connected_no_active_document" : "connected",
            document_id = AutoCADNativeToolDispatcher.ActiveDocumentId(doc),
            session_id = AutoCADNativeToolDispatcher.SessionId,
            document_summary = doc is null
                ? "No drawing is currently open."
                : $"Drawing: {doc.Name}; drawing units enum: {doc.Database.Insunits}. Model-space geometry is the source of truth; inspect before modifying existing entities.",
            available_native_tools = AutoCADNativeToolDispatcher.BuildLiveTools(),
            native_ui_catalog = NativeRibbonCatalog.Capture("autocad", HostInfo.Version())
        });
    }
}

internal static class BrokerRegistration
{
    private static readonly HttpClient Http = new() { Timeout = TimeSpan.FromSeconds(2) };

    internal static async Task RegisterAsync()
    {
        var tokenPath = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "NextAI", "broker.token");
        if (!File.Exists(tokenPath)) throw new FileNotFoundException("Install NextAI and its local broker token first.");
        string token = File.ReadAllText(tokenPath).Trim();
        if (token.Length < 32) throw new InvalidOperationException("NextAI broker token is invalid.");
        var payload = new
        {
            host = new
            {
                host_id = "autocad",
                product_name = HostInfo.Product(),
                application_version = HostInfo.Version(),
                adapter_id = "autocad-managed-dotnet",
                adapter_version = "0.1.0",
                api_version = HostInfo.Version(),
                operating_system = "windows",
                capability_profile = "general-cad"
            },
            capabilities = new[]
            {
                new { id = "autocad.inspect_drawing", access = "observe", status = "implemented" },
                new { id = "autocad.create_line", access = "create", status = "implemented" },
                new { id = "autocad.create_layer", access = "create", status = "implemented" }
            },
            native_ui_catalog = NativeRibbonCatalog.Capture("autocad", HostInfo.Version())
        };
        using var request = new HttpRequestMessage(HttpMethod.Post, "http://127.0.0.1:8020/v1/hosts/register");
        request.Headers.Authorization = new System.Net.Http.Headers.AuthenticationHeaderValue("Bearer", token);
        request.Content = new StringContent(JsonSerializer.Serialize(payload), Encoding.UTF8, "application/json");
        using var response = await Http.SendAsync(request);
        response.EnsureSuccessStatusCode();
    }
}

public sealed class NextAICommands
{
    internal static string? PendingFloorPlanJson;
    internal static (JsonDocument Envelope, string ProcessingPath)? PendingHandoff;

    [CommandMethod("NEXTAIPROCESSHANDOFF")]
    public void ProcessStandaloneApprovedPlan()
    {
        var doc = AcApp.DocumentManager.MdiActiveDocument;
        var handoff = PendingHandoff;
        PendingHandoff = null;
        if (handoff is null || doc is null)
        {
            NextAIExtension.HandoffFinished();
            return;
        }
        var (envelope, processingPath) = handoff.Value;
        string requestId = envelope.RootElement.GetProperty("request_id").GetString() ?? "";
        try
        {
            if (envelope.RootElement.GetProperty("host_id").GetString() != "autocad" ||
                !envelope.RootElement.GetProperty("approved_by_user").GetBoolean())
                throw new InvalidOperationException("The queued AutoCAD plan is not user-approved for this host.");
            string json = envelope.RootElement.GetProperty("floor_plan").GetRawText();
            var spec = FloorPlanBuilder.FromContractJson(json);
            var receipt = FloorPlanBuilder.Build(doc, spec, userApproved: true);
            HostHandoffStore.Complete(requestId, "autocad", processingPath,
                JsonSerializer.Serialize(new { status = "succeeded", native_receipt = receipt,
                    save_reopen = "not_performed", instruction = "Save the active DWG to persist the native entities." }));
            NextAIWorkspaceControl.ActiveDesigner?.ReportProgress("Standalone NextAI plan committed as native DWG entities.");
        }
        catch (Exception ex)
        {
            HostHandoffStore.Complete(requestId, "autocad", processingPath,
                JsonSerializer.Serialize(new { status = "failed", error = ex.Message, transaction_rollback = true }));
            NextAIWorkspaceControl.ActiveDesigner?.ReportProgress("Standalone NextAI AutoCAD operation failed; the DWG transaction was rolled back.");
            AcApp.ShowAlertDialog("NextAI did not complete the approved handoff. No partial transaction was retained.\n" + ex.Message);
        }
        finally
        {
            envelope.Dispose();
            NextAIExtension.HandoffFinished();
        }
    }

    [CommandMethod("NEXTAIBUILDFLOORPLAN")]
    public void BuildApprovedFloorPlan()
    {
        var doc = AcApp.DocumentManager.MdiActiveDocument;
        if (doc is null) return;
        string? json = PendingFloorPlanJson;
        PendingFloorPlanJson = null;
        if (string.IsNullOrWhiteSpace(json))
        {
            AcApp.ShowAlertDialog("No approved NextAI floor-plan proposal is queued.");
            return;
        }
        try
        {
            using JsonDocument contract = JsonDocument.Parse(json);
            JsonElement root = contract.RootElement;
            bool multiStorey = root.TryGetProperty("levels", out JsonElement levels) &&
                levels.ValueKind == JsonValueKind.Array && levels.GetArrayLength() > 1;
            NextAIWorkspaceControl.ActiveDesigner?.ReportProgress(
                multiStorey
                    ? "Creating a separate editable DWG floor plan for each approved storey…"
                    : "Creating editable DWG wall strips, room outlines, labels and dimensions…");
            IReadOnlyDictionary<string, object> receipt;
            if (multiStorey)
            {
                receipt = FloorPlanBuilder.BuildMultiStorey(doc, json, userApproved: true);
                NextAIWorkspaceControl.ActiveDesigner?.ReportProgress(
                    "Validated and committed " + receipt["level_count"] + " native storey plans with " +
                    receipt["created_object_count"] + " DWG entities.");
                AcApp.ShowAlertDialog(
                    "NextAI generated separate editable DWG plans for " + receipt["level_count"] +
                    " storeys.\\nRooms: " + receipt["room_count"] +
                    "; entities: " + receipt["created_object_count"] +
                    ".\\nThe floor plans are placed side-by-side in model space. Save the drawing to keep them.");
            }
            else
            {
                var spec = FloorPlanBuilder.FromContractJson(json);
                receipt = FloorPlanBuilder.Build(doc, spec, userApproved: true);
                NextAIWorkspaceControl.ActiveDesigner?.ReportProgress(
                    "Validated and committed " + receipt["created_object_count"] + " native DWG entities.");
                AcApp.ShowAlertDialog(
                    "NextAI generated the native AutoCAD floor-plan drawing.\\n" +
                    "Rooms: " + receipt["room_count"] + "; entities created: " + receipt["created_object_count"] +
                    ".\\nThis is an editable DWG drafting plan, not a semantic BIM model. Save the drawing to keep it.");
            }
        }
        catch (Exception ex)
        {
            NextAIWorkspaceControl.ActiveDesigner?.ReportProgress("AutoCAD operation failed; DWG transaction rolled back.");
            AcApp.ShowAlertDialog("NextAI did not complete the floor plan. The DWG transaction was rolled back.\\n" + ex.Message);
        }
    }

    [CommandMethod("NEXTAIBUILDMEP")]
    public void BuildApprovedMepSchematic()
    {
        var doc = AcApp.DocumentManager.MdiActiveDocument;
        if (doc is null) return;

        var prompt = new Autodesk.AutoCAD.EditorInput.PromptStringOptions(
            "\\nFull path to the approved NextAI MEP drawing JSON: ")
        {
            AllowSpaces = true,
            UseDefaultValue = false
        };
        Autodesk.AutoCAD.EditorInput.PromptResult selected = doc.Editor.GetString(prompt);
        if (selected.Status != Autodesk.AutoCAD.EditorInput.PromptStatus.OK ||
            string.IsNullOrWhiteSpace(selected.StringResult))
            return;

        try
        {
            string path = Path.GetFullPath(selected.StringResult.Trim().Trim('"'));
            if (!File.Exists(path))
                throw new FileNotFoundException("The selected MEP drawing JSON file does not exist.", path);

            string json = File.ReadAllText(path);
            var spec = MEPDrawingBuilder.FromContractJson(json);
            string serviceSummary = string.Join(", ", spec.Services);
            string summary =
                "Create the approved MEP schematic overlay in the active DWG?\\n\\n" +
                "Building: " + spec.BuildingName + "\\nStorey: " + spec.StoreyName +
                "\\nServices: " + serviceSummary +
                "\\nDevices: " + spec.Devices.Count + "; routes: " + spec.Routes.Count +
                "\\nJurisdiction: " + spec.Jurisdiction +
                "\\n\\nThis is a schematic proposal only. Electrical sizing, HVAC loads, pipe/duct sizing, code compliance and clash coordination have NOT been performed. It is NOT approved for construction.";
            var answer = System.Windows.Forms.MessageBox.Show(
                summary, "Approve NextAI MEP schematic",
                System.Windows.Forms.MessageBoxButtons.YesNo,
                System.Windows.Forms.MessageBoxIcon.Warning);
            if (answer != System.Windows.Forms.DialogResult.Yes)
            {
                NextAIWorkspaceControl.ActiveDesigner?.ReportProgress("MEP schematic declined. No DWG entities were changed.");
                return;
            }

            NextAIWorkspaceControl.ActiveDesigner?.ReportProgress("Creating approved MEP schematic layers, symbols and route polylines…");
            var receipt = MEPDrawingBuilder.Build(doc, spec, userApproved: true);
            NextAIWorkspaceControl.ActiveDesigner?.ReportProgress(
                "MEP schematic committed: " + receipt["device_count"] + " devices and " +
                receipt["route_count"] + " routes. Engineering validation remains outstanding.");
            AcApp.ShowAlertDialog(
                "NextAI created an editable MEP schematic overlay.\\n" +
                "Devices: " + receipt["device_count"] + "; routes: " + receipt["route_count"] + ".\\n" +
                "This is not an engineered or construction-approved MEP design. Save the DWG to persist the drawing.");
        }
        catch (Exception ex)
        {
            NextAIWorkspaceControl.ActiveDesigner?.ReportProgress("MEP schematic creation failed; DWG transaction rolled back.");
            AcApp.ShowAlertDialog("NextAI did not create the MEP schematic.\\n" + ex.Message);
        }
    }

    [CommandMethod("NEXTAIINSPECT")]
    public void InspectDrawing()
    {
        var doc = AcApp.DocumentManager.MdiActiveDocument;
        if (doc is null) return;
        using var tr = doc.Database.TransactionManager.StartTransaction();
        var blockTable = (BlockTable)tr.GetObject(doc.Database.BlockTableId, OpenMode.ForRead);
        var modelSpace = (BlockTableRecord)tr.GetObject(blockTable[BlockTableRecord.ModelSpace], OpenMode.ForRead);
        var count = modelSpace.Cast<ObjectId>()
            .Count(id => tr.GetObject(id, OpenMode.ForRead, false) is Entity);
        tr.Commit();
        AcApp.ShowAlertDialog($"NextAI inspected {HostInfo.Product()} {HostInfo.Version()}\nDrawing: {doc.Name}\nModel-space entities: {count}");
    }

    [CommandMethod("NEXTAICREATELINE")]
    public void CreateLine()
    {
        var doc = AcApp.DocumentManager.MdiActiveDocument;
        if (doc is null) return;
        var answer = System.Windows.Forms.MessageBox.Show(
            "Create a 1000-unit line on layer NEXTAI-ASSISTANT in model space?",
            "Confirm NextAI drawing change",
            System.Windows.Forms.MessageBoxButtons.YesNo,
            System.Windows.Forms.MessageBoxIcon.Question);
        if (answer != System.Windows.Forms.DialogResult.Yes) return;

        using (doc.LockDocument())
        using (var tr = doc.Database.TransactionManager.StartTransaction())
        {
            var db = doc.Database;
            var layers = (LayerTable)tr.GetObject(db.LayerTableId, OpenMode.ForRead);
            const string layerName = "NEXTAI-ASSISTANT";
            ObjectId layerId;
            if (layers.Has(layerName)) layerId = layers[layerName];
            else
            {
                layers.UpgradeOpen();
                var layer = new LayerTableRecord { Name = layerName };
                layerId = layers.Add(layer);
                tr.AddNewlyCreatedDBObject(layer, true);
            }
            var blockTable = (BlockTable)tr.GetObject(db.BlockTableId, OpenMode.ForRead);
            var modelSpace = (BlockTableRecord)tr.GetObject(blockTable[BlockTableRecord.ModelSpace], OpenMode.ForWrite);
            var line = new Line(new Point3d(0, 0, 0), new Point3d(1000, 0, 0)) { LayerId = layerId };
            modelSpace.AppendEntity(line);
            tr.AddNewlyCreatedDBObject(line, true);
            tr.Commit();
        }
        AcApp.ShowAlertDialog("NextAI created one native AutoCAD line. Use UNDO to reverse the change.");
    }
}
