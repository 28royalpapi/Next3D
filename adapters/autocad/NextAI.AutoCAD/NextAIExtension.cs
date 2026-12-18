using System.Collections.Generic;
using System.Net.Http;
using System.Text;
using System.Text.Json;
using System.Threading.Tasks;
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

namespace NextAI.AutoCAD;

public sealed class NextAIExtension : IExtensionApplication
{
    internal static PaletteSet? Palette;
    private static bool _shownOnFirstDrawing;
    private static System.Windows.Forms.Timer? _handoffTimer;
    private static System.Windows.Forms.Timer? _workspaceTimer;
    private static bool _handoffQueued;
    private static readonly object PendingReopenGate = new();
    private static readonly HashSet<string> ClosedDrawingPaths = new(StringComparer.OrdinalIgnoreCase);
    private static readonly HashSet<string> PendingOpenedDrawingPaths = new(StringComparer.OrdinalIgnoreCase);

    public void Initialize()
    {
        Environment.SetEnvironmentVariable("NEXTAI_HOST_ID", "autocad");
        NextAIRuntimeBootstrap.EnsureStarted();
        RegisterBrokerSafely();
        _handoffTimer = new System.Windows.Forms.Timer { Interval = 2000 };
        _handoffTimer.Tick += (_, _) => PollApprovedHandoff();
        _handoffTimer.Start();
        _workspaceTimer = new System.Windows.Forms.Timer { Interval = 1200 };
        _workspaceTimer.Tick += async (_, _) =>
        {
            await AutoCADWorkspaceObserver.PublishAsync();
            await TryRecordPendingSaveReopenForActiveDrawingAsync();
        };
        _workspaceTimer.Start();
        AcApp.DocumentManager.DocumentToBeDestroyed += OnDocumentToBeDestroyed;
        AcApp.DocumentManager.DocumentCreated += OnDocumentCreated;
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
        _workspaceTimer?.Stop();
        _workspaceTimer?.Dispose();
        _workspaceTimer = null;
        AcApp.DocumentManager.DocumentToBeDestroyed -= OnDocumentToBeDestroyed;
        AcApp.DocumentManager.DocumentCreated -= OnDocumentCreated;
        lock (PendingReopenGate)
        {
            ClosedDrawingPaths.Clear();
            PendingOpenedDrawingPaths.Clear();
        }
        try { HostHandoffStore.WriteConnectorStatus("autocad", HostInfo.Product(), HostInfo.Version(),
            "autocad-managed-dotnet", "0.1.0", connected: false); } catch { }
    }

    private static void OnDocumentCreated(object sender, Autodesk.AutoCAD.ApplicationServices.DocumentCollectionEventArgs args)
    {
        try
        {
            string path = args.Document?.Name ?? "";
            // DocumentCreated also fires for a brand-new untitled drawing.
            // Only a file that already existed at open time can prove a reopen.
            if (!string.IsNullOrWhiteSpace(path) && File.Exists(path))
            {
                string fullPath = Path.GetFullPath(path);
                lock (PendingReopenGate)
                {
                    // Opening a file is only a reopen candidate after AutoCAD
                    // has reported destruction of that same drawing in this run.
                    if (ClosedDrawingPaths.Remove(fullPath))
                        PendingOpenedDrawingPaths.Add(fullPath);
                }
            }
        }
        catch
        {
            // Evidence reconciliation is optional; never interrupt AutoCAD document creation.
        }
        UpdatePanel();
    }

    private static void OnDocumentToBeDestroyed(
        object sender,
        Autodesk.AutoCAD.ApplicationServices.DocumentCollectionEventArgs args)
    {
        try
        {
            string path = args.Document?.Name ?? "";
            if (!string.IsNullOrWhiteSpace(path) && File.Exists(path))
            {
                string fullPath = Path.GetFullPath(path);
                string documentId = args.Document?.Database.FingerprintGuid.ToString("D") ?? "";
                NativeOperatorTraceRecorder.RecordNativeDocumentClosed(
                    "autocad", HostInfo.Version(), documentId, fullPath, "AutoCAD.DocumentToBeDestroyed");
                lock (PendingReopenGate) ClosedDrawingPaths.Add(fullPath);
            }
        }
        catch
        {
            // Optional persistence evidence must not interrupt document close.
        }
    }

    private static async Task TryRecordPendingSaveReopenForActiveDrawingAsync()
    {
        var document = AcApp.DocumentManager.MdiActiveDocument;
        string path = document?.Name ?? "";
        if (string.IsNullOrWhiteSpace(path) || !File.Exists(path))
            return;
        string fullPath;
        try { fullPath = Path.GetFullPath(path); }
        catch { return; }
        lock (PendingReopenGate)
            if (!PendingOpenedDrawingPaths.Contains(fullPath))
                return;

        try
        {
            string? workspace = await LiveWorkspaceClient.ReadWorkspaceJsonAsync("autocad", HostInfo.Version());
            if (string.IsNullOrWhiteSpace(workspace))
                return;
            int completed = NativeOperatorTraceRecorder.TryRecordPendingSaveReopen(
                "autocad", fullPath, workspace);
            lock (PendingReopenGate) PendingOpenedDrawingPaths.Remove(fullPath);
            if (completed > 0)
                ActiveDesignerForEvidence()?.ReportProgress(
                    "Verified AutoCAD save–close–reopen persistence for " + completed +
                    " opt-in native operator trace(s). The model content matched after reopening.");
        }
        catch
        {
            // Native document opening must remain unaffected by optional training evidence.
        }
    }

    private static NextAIDesignerControl? ActiveDesignerForEvidence() =>
        NextAIWorkspaceControl.ActiveDesigner;

    private static async void RegisterBrokerSafely()
    {
        try { await BrokerRegistration.RegisterAsync(); }
        catch { /* Keep AutoCAD fully usable when the local NextAI broker is unavailable. */ }
    }

    private static void PollApprovedHandoff()
    {
        try
        {
            HostHandoffStore.WriteConnectorStatus("autocad", HostInfo.Product(), HostInfo.Version(),
                "autocad-managed-dotnet", "0.1.0");
            if (_handoffQueued || AcApp.DocumentManager.MdiActiveDocument is not { } doc) return;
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
        designer.PlanApproved += (_, args) =>
        {
            designer.ReportProgress("Plan approved. Sending native DWG drawing operations to AutoCAD…");
            NextAICommands.PendingFloorPlanJson = args.FloorPlanJson;
            AcApp.DocumentManager.MdiActiveDocument?.SendStringToExecute("NEXTAIBUILDFLOORPLAN ", true, false, false);
        };
        designer.OperatorPlanApproved += (_, args) =>
        {
            NextAICommands.PendingOperatorPlanJson = args.PlanJson;
            AcApp.DocumentManager.MdiActiveDocument?.SendStringToExecute("NEXTAIOPERATE ", true, false, false);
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
        if (doc is null) return "No drawing is currently open.";
        return $"Drawing: {doc.Name}; host version: {HostInfo.Version()}; drawing units enum: {doc.Database.Insunits}. " +
               "The current model-space geometry is the source of truth. Inspect before modifying existing geometry.";
    }
}

internal static class BrokerRegistration
{
    private static readonly HttpClient Http = new() { Timeout = TimeSpan.FromSeconds(2) };
    private static bool _registered;

    internal static async Task RegisterAsync()
    {
        if (_registered) return;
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
                new { id = "autocad.create_dimensioned_floor_plan", access = "create", status = "implemented" },
                new { id = "autocad.create_3d_wall_shell", access = "create", status = "implemented" },
                new { id = "autocad.create_arc", access = "create", status = "implemented" },
                new { id = "autocad.create_aligned_dimension", access = "create", status = "implemented" },
                new { id = "autocad.create_line", access = "create", status = "implemented" },
                new { id = "autocad.create_polyline", access = "create", status = "implemented" },
                new { id = "autocad.create_circle", access = "create", status = "implemented" },
                new { id = "autocad.create_box_solid", access = "create", status = "implemented" },
                new { id = "autocad.create_sphere", access = "create", status = "implemented" },
                new { id = "autocad.create_torus", access = "create", status = "implemented" },
                new { id = "autocad.create_wedge", access = "create", status = "implemented" },
                new { id = "autocad.create_text", access = "create", status = "implemented" },
                new { id = "autocad.move_entity", access = "modify", status = "implemented" },
                new { id = "autocad.copy_entity", access = "modify", status = "implemented" },
                new { id = "autocad.rotate_entity", access = "modify", status = "implemented" },
                new { id = "autocad.insert_block_reference", access = "create", status = "implemented" },
                new { id = "autocad.erase_entity", access = "modify", status = "implemented" },
                new { id = "autocad.set_entity_layer", access = "modify", status = "implemented" },
                new { id = "autocad.set_standard_view", access = "modify", status = "implemented" }
            }
        };
        using var request = new HttpRequestMessage(HttpMethod.Post, "http://127.0.0.1:8020/v1/hosts/register");
        request.Headers.Authorization = new System.Net.Http.Headers.AuthenticationHeaderValue("Bearer", token);
        request.Content = new StringContent(JsonSerializer.Serialize(payload), Encoding.UTF8, "application/json");
        using var response = await Http.SendAsync(request).ConfigureAwait(false);
        response.EnsureSuccessStatusCode();
        _registered = true;
    }
}

public sealed class NextAICommands
{
    internal static string? PendingFloorPlanJson;
    internal static string? PendingOperatorPlanJson;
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

    [CommandMethod("NEXTAIOPERATE")]
    public void ExecuteApprovedOperatorPlan()
    {
        var doc = AcApp.DocumentManager.MdiActiveDocument;
        string? json = PendingOperatorPlanJson;
        PendingOperatorPlanJson = null;
        if (doc is null || string.IsNullOrWhiteSpace(json))
        {
            NativeOperatorTraceRecorder.DiscardPendingOneShotCapture("autocad");
            NextAIWorkspaceControl.ActiveDesigner?.CompleteNativeOperation(
                "AutoCAD operator plan was not executed: the active drawing or approved plan is unavailable.");
            return;
        }
        try
        {
            var receipt = NativeOperatorExecutor.Execute(doc, json);
            string text = JsonSerializer.Serialize(receipt);
            NextAIWorkspaceControl.ActiveDesigner?.CompleteNativeOperation(
                "AutoCAD native operator transaction committed. Review the active DWG and save it to persist the changes.",
                text);
        }
        catch (Exception ex)
        {
            NativeOperatorTraceRecorder.DiscardPendingOneShotCapture("autocad");
            NextAIWorkspaceControl.ActiveDesigner?.CompleteNativeOperation(
                "AutoCAD native operator operation failed. The complete transaction was rolled back.",
                ex.Message);
            AcApp.ShowAlertDialog("NextAI did not complete the approved DWG operation. The transaction was rolled back.\n" + ex.Message);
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
