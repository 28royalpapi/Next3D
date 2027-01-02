using System.IO;
using System.Net.Http;
using System.Reflection;
using System.Text;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using Autodesk.Revit.Attributes;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Architecture;
using Autodesk.Revit.DB.Structure;
using Autodesk.Revit.UI;
using Autodesk.Revit.UI.Events;
using NextAI.DotNetWorkspace;

namespace NextAI.Revit;

public sealed class NextAIApplication : IExternalApplication
{
    internal static readonly Guid PaneGuid = new("A0D8FAE3-A93B-4764-B024-E9A1C1D641C0");
    private static NextAIPage? _page;
    private static NextAIEventHandler? _handler;
    private static ExternalEvent? _externalEvent;
    private static UIControlledApplication? _startupApplication;
    private static int _startupPaneAttempts;
    private static System.Windows.Threading.DispatcherTimer? _handoffTimer;
    private static bool _handoffQueued;
    private static object? _nativeUiCatalog;
    private static DateTime _lastNativeUiCatalogCaptureUtc = DateTime.MinValue;

    private static void RefreshNativeUiCatalog(string version)
    {
        if (DateTime.UtcNow - _lastNativeUiCatalogCaptureUtc < TimeSpan.FromSeconds(5))
            return;
        _nativeUiCatalog = NativeRibbonCatalog.Capture("revit", version);
        _lastNativeUiCatalogCaptureUtc = DateTime.UtcNow;
    }

    public Result OnStartup(UIControlledApplication application)
    {
        Environment.SetEnvironmentVariable("NEXTAI_HOST_ID", "revit");
        _handler = new NextAIEventHandler();
        _externalEvent = ExternalEvent.Create(_handler);
        _page = new NextAIPage(_handler, _externalEvent, application.ControlledApplication.VersionNumber);
        application.RegisterDockablePane(new DockablePaneId(PaneGuid), "NextAI", new NextAIPaneProvider(_page));
        AddRibbonLauncher(application);
        RefreshNativeUiCatalog(application.ControlledApplication.VersionNumber);

        // DockablePane.Show is deferred until Revit begins idling after the UI has loaded.
        // Keep the ribbon button as a fallback if Revit temporarily rejects startup docking.
        _startupApplication = application;
        _startupPaneAttempts = 0;
        application.Idling += ShowNextAIOnFirstIdle;
        _handoffTimer = new System.Windows.Threading.DispatcherTimer(
            System.Windows.Threading.DispatcherPriority.Background)
        {
            Interval = TimeSpan.FromSeconds(2)
        };
        _handoffTimer.Tick += (_, _) => PollApprovedHandoff(application.ControlledApplication.VersionNumber);
        _handoffTimer.Start();
        application.ControlledApplication.ApplicationInitialized += async (_, _) =>
        {
            try { await BrokerRegistration.RegisterAsync(application.ControlledApplication.VersionNumber); }
            catch { /* Revit startup must remain usable when the optional local broker is absent. */ }
        };
        return Result.Succeeded;
    }

    private static void ShowNextAIOnFirstIdle(object? sender, IdlingEventArgs args)
    {
        var application = _startupApplication;
        if (application is null) return;

        try
        {
            application.GetDockablePane(new DockablePaneId(PaneGuid)).Show();
            application.Idling -= ShowNextAIOnFirstIdle;
            NextAIPage.ReportProgress("NextAI is open and ready in Revit.");
        }
        catch (Exception ex)
        {
            _startupPaneAttempts++;
            if (_startupPaneAttempts >= 5)
            {
                application.Idling -= ShowNextAIOnFirstIdle;
                NextAIPage.ReportProgress("NextAI could not auto-open. Use the NextAI ribbon button. " + ex.Message);
            }
        }
    }

    private static void PollApprovedHandoff(string version)
    {
        try
        {
            if (_handoffQueued || _handler is null || _externalEvent is null) return;

            // Revit's active UIDocument is available only in a valid Revit API context.
            // Ask the ExternalEvent handler to refresh it before publishing executable
            // tool availability; never infer a project identity from the desktop process.
            if (DateTime.UtcNow - NextAIEventHandler.LastContextRefreshUtc > TimeSpan.FromSeconds(3))
            {
                _handler.QueueContextRefresh();
                _externalEvent.Raise();
                return;
            }

            RefreshNativeUiCatalog(version);
            HostHandoffStore.WriteConnectorStatus(
                "revit", "Autodesk Revit", version, "revit-dotnet", "0.2.0",
                nativeUiCatalog: _nativeUiCatalog,
                availableNativeTools: RevitNativeToolDispatcher.BuildLiveTools(),
                documentId: NextAIEventHandler.LastKnownDocumentId,
                sessionId: RevitNativeToolDispatcher.SessionId);

            var nativeAction = HostHandoffStore.TryClaimNextNativeAction("revit");
            if (nativeAction is not null)
            {
                _handler.QueueNativeActionFromHandoff(nativeAction.Value.Envelope, nativeAction.Value.ProcessingPath);
                _handoffQueued = true;
                _externalEvent.Raise();
                return;
            }

            var claimed = HostHandoffStore.TryClaimNext("revit");
            if (claimed is null) return;
            var value = claimed.Value;
            _handler.QueueFloorPlanFromHandoff(value.Envelope, value.ProcessingPath);
            _handoffQueued = true;
            _externalEvent.Raise();
        }
        catch
        {
            // Revit remains usable if no standalone NextAI queue is installed or reachable.
        }
    }

    internal static void HandoffFinished() => _handoffQueued = false;

    private static void AddRibbonLauncher(UIControlledApplication application)
    {
        const string tabName = "NextAI";
        try { application.CreateRibbonTab(tabName); }
        catch (Autodesk.Revit.Exceptions.ArgumentException) { /* The tab already exists. */ }

        var panel = application.CreateRibbonPanel(tabName, "Engineering Assistant");
        var button = new PushButtonData(
            "NextAIShowWorkspace",
            "Next AI",
            Assembly.GetExecutingAssembly().Location,
            typeof(NextAIShowWorkspaceCommand).FullName!);
        button.ToolTip = "Open the local NextAI engineering workspace for the active Revit project.";
        panel.AddItem(button);

        var acceptanceButton = new PushButtonData(
            "NextAINativeAcceptance",
            "Native Test",
            Assembly.GetExecutingAssembly().Location,
            typeof(NextAINativeAcceptanceCommand).FullName!);
        acceptanceButton.ToolTip =
            "Run an isolated native two-storey Revit test with hosted doors/windows and verify the saved project by reopening it.";
        panel.AddItem(acceptanceButton);

        var lineAcceptance = new PushButtonData(
            "NextAINativeLineAcceptance",
            "Line Test",
            Assembly.GetExecutingAssembly().Location,
            typeof(NextAIRevitNativeLineAcceptanceCommand).FullName!);
        lineAcceptance.ToolTip =
            "Run a native ModelCurve create/edit test through the typed gateway, then exercise Revit's actual Undo command.";
        panel.AddItem(lineAcceptance);

        var undoVerification = new PushButtonData(
            "NextAIRevitVerifyUndo",
            "Verify Undo",
            Assembly.GetExecutingAssembly().Location,
            typeof(NextAIRevitVerifyNativeUndoCommand).FullName!);
        undoVerification.ToolTip =
            "Verify that Revit's native Undo restored the original ModelCurve geometry and save the acceptance project.";
        panel.AddItem(undoVerification);

        var reopenVerification = new PushButtonData(
            "NextAIRevitVerifyReopen",
            "Verify Reopen",
            Assembly.GetExecutingAssembly().Location,
            typeof(NextAIRevitVerifyNativeReopenCommand).FullName!);
        reopenVerification.ToolTip =
            "Verify the native ElementId and geometry after closing and reopening the saved RVT acceptance copy.";
        panel.AddItem(reopenVerification);
    }

    public Result OnShutdown(UIControlledApplication application)
    {
        if (_startupApplication is not null)
            _startupApplication.Idling -= ShowNextAIOnFirstIdle;
        _startupApplication = null;
        _startupPaneAttempts = 0;
        _externalEvent?.Dispose();
        _externalEvent = null;
        _handler = null;
        _page = null;
        return Result.Succeeded;
    }
}

[Transaction(TransactionMode.Manual)]
public sealed class NextAIShowWorkspaceCommand : IExternalCommand
{
    public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
    {
        commandData.Application.GetDockablePane(new DockablePaneId(NextAIApplication.PaneGuid)).Show();
        return Result.Succeeded;
    }
}

internal sealed class NextAIPaneProvider : IDockablePaneProvider
{
    private readonly FrameworkElement _page;
    internal NextAIPaneProvider(FrameworkElement page) => _page = page;

    public void SetupDockablePane(DockablePaneProviderData data)
    {
        data.FrameworkElement = _page;
        data.InitialState = new DockablePaneState { DockPosition = DockPosition.Right };
    }
}

internal enum RequestKind { None, RefreshContext, InspectProject, CreateSampleWall, CreateFloorPlan, ExecuteNativeAction }

internal sealed class NextAIEventHandler : IExternalEventHandler
{
    private readonly object _gate = new();
    private RequestKind _request;
    private string? _pendingFloorPlanJson;
    private JsonDocument? _pendingEnvelope;
    private string? _processingPath;
    private bool _pendingNativeAction;
    internal static readonly string SessionId = Guid.NewGuid().ToString("N");
    internal static string LastKnownDocumentId { get; private set; } = string.Empty;
    internal static DateTime LastContextRefreshUtc { get; private set; } = DateTime.MinValue;

    internal void QueueContextRefresh()
    {
        lock (_gate) _request = RequestKind.RefreshContext;
    }

    internal void QueueNativeActionFromHandoff(JsonDocument envelope, string processingPath)
    {
        lock (_gate)
        {
            _pendingEnvelope = envelope;
            _processingPath = processingPath;
            _pendingNativeAction = true;
            _request = RequestKind.ExecuteNativeAction;
        }
    }

    internal void QueueFloorPlanFromHandoff(JsonDocument envelope, string processingPath)
    {
        lock (_gate)
        {
            _pendingEnvelope = envelope;
            _processingPath = processingPath;
            _pendingFloorPlanJson = envelope.RootElement.GetProperty("floor_plan").GetRawText();
            _request = RequestKind.CreateFloorPlan;
        }
    }

    internal void Queue(RequestKind request)
    {
        lock (_gate) _request = request;
    }

    internal void QueueFloorPlan(string json)
    {
        if (string.IsNullOrWhiteSpace(json)) throw new ArgumentException("The approved floor-plan JSON is empty.", nameof(json));
        lock (_gate)
        {
            _pendingFloorPlanJson = json;
            _request = RequestKind.CreateFloorPlan;
        }
    }

    public string GetName() => "NextAI native Revit operation dispatcher";

    public void Execute(UIApplication uiapp)
    {
        RequestKind request;
        string? floorPlanJson;
        JsonDocument? handoffEnvelope;
        string? processingPath;
        bool nativeAction;
        lock (_gate)
        {
            request = _request;
            _request = RequestKind.None;
            floorPlanJson = _pendingFloorPlanJson;
            _pendingFloorPlanJson = null;
            handoffEnvelope = _pendingEnvelope;
            _pendingEnvelope = null;
            processingPath = _processingPath;
            _processingPath = null;
            nativeAction = _pendingNativeAction;
            _pendingNativeAction = false;
        }
        var doc = uiapp.ActiveUIDocument?.Document;
        LastKnownDocumentId = RevitNativeToolDispatcher.ActiveDocumentId(doc);
        LastContextRefreshUtc = DateTime.UtcNow;
        string requestId = handoffEnvelope?.RootElement.GetProperty("request_id").GetString() ?? "";
        string operationId = handoffEnvelope?.RootElement.GetProperty("operation_id").GetString() ?? "";
        if (request == RequestKind.RefreshContext)
        {
            if (doc is null)
                NativeGeometrySnapshotStore.Clear("revit");
            else
            {
                try { RevitNativeToolDispatcher.PublishGeometrySnapshot(doc, uiapp.Application.VersionNumber); }
                catch { /* Read-only viewport capture must not interrupt Revit's API event loop. */ }
            }
            return;
        }
        if (doc is null)
        {
            NativeGeometrySnapshotStore.Clear("revit");
            if (handoffEnvelope is not null && processingPath is not null)
            {
                if (nativeAction)
                {
                    HostHandoffStore.CompleteNativeAction(requestId, "revit", processingPath,
                        JsonSerializer.Serialize(new { request_id = requestId, operation_id = operationId, host_id = "revit", status = "failed",
                            verified = false, native_operation = "not_completed", native_object_ids = Array.Empty<string>(),
                            error = "No active Revit document was open.", saved = false, save_reopen = "not_performed" }));
                }
                else
                {
                    HostHandoffStore.Complete(requestId, "revit", processingPath,
                        JsonSerializer.Serialize(new { status = "failed", error = "No active Revit document was open." }));
                }
                handoffEnvelope.Dispose();
                NextAIApplication.HandoffFinished();
            }
            TaskDialog.Show("NextAI", "Open a Revit project first.");
            return;
        }

        if (request == RequestKind.ExecuteNativeAction && handoffEnvelope is not null && processingPath is not null)
        {
            try
            {
                string result = RevitNativeToolDispatcher.Execute(uiapp, handoffEnvelope.RootElement);
                HostHandoffStore.CompleteNativeAction(requestId, "revit", processingPath, result);
                NextAIPage.ReportProgress("Revit verified the native model operation. Element receipt recorded.");
            }
            catch (Exception ex)
            {
                string failed = JsonSerializer.Serialize(new
                {
                    request_id = requestId, operation_id = operationId, host_id = "revit", status = "failed",
                    verified = false, native_operation = "not_completed",
                    native_object_ids = Array.Empty<string>(), error = ex.Message,
                    saved = false, save_reopen = "not_performed"
                });
                HostHandoffStore.CompleteNativeAction(requestId, "revit", processingPath, failed);
                NextAIPage.ReportProgress("Revit native action failed: " + ex.Message);
                TaskDialog.Show("NextAI native action failed", ex.Message);
            }
            finally
            {
                handoffEnvelope.Dispose();
                NextAIApplication.HandoffFinished();
            }
            return;
        }

        if (request == RequestKind.InspectProject)
        {
            var levels = new FilteredElementCollector(doc).OfClass(typeof(Level)).Cast<Level>()
                .OrderBy(level => level.Elevation).Select(level => level.Name).ToArray();
            var elements = new FilteredElementCollector(doc).WhereElementIsNotElementType().GetElementCount();
            TaskDialog.Show("NextAI project inspection",
                $"Host: Revit {uiapp.Application.VersionNumber}\nProject: {doc.Title}\nLevels: {levels.Length}\nModel instances: {elements}\n" +
                string.Join(", ", levels));
            return;
        }

        if (request == RequestKind.CreateFloorPlan)
        {
            if (string.IsNullOrWhiteSpace(floorPlanJson))
            {
                TaskDialog.Show("NextAI", "The approved floor-plan proposal was not available. No changes were made.");
                return;
            }
            try
            {
                using JsonDocument contract = JsonDocument.Parse(floorPlanJson);
                JsonElement contractRoot = contract.RootElement;
                bool multiStorey = contractRoot.TryGetProperty("levels", out JsonElement levels) &&
                    levels.ValueKind == JsonValueKind.Array && levels.GetArrayLength() > 1;
                if (multiStorey)
                {
                    NextAIPage.ReportProgress("Creating native Revit levels, walls, bounded Rooms and plan views for each approved storey…");
                    var multiReceipt = FloorPlanBuilder.BuildMultiStorey(uiapp, floorPlanJson, userApproved: true);
                    if (handoffEnvelope is not null && processingPath is not null)
                    {
                        HostHandoffStore.Complete(requestId, "revit", processingPath,
                            JsonSerializer.Serialize(new { status = "succeeded", native_receipt = multiReceipt,
                                save_reopen = "not_performed", instruction = "Save the active Revit project to persist the native multi-storey elements." }));
                    }
                    NextAIPage.ReportProgress("Validated and committed " + multiReceipt["level_count"] + " native Revit storeys.");
                    TaskDialog.Show("NextAI multi-storey floor plans",
                        "Generated native Revit plans for " + multiReceipt["level_count"] + " storeys.\\n" +
                        "Walls: " + multiReceipt["wall_count"] + "; Rooms: " + multiReceipt["room_count"] + ".\\n" +
                        "Each storey has its own Revit Level and Floor Plan view. Save the project to keep the changes.");
                }
                else
                {
                var spec = FloorPlanBuilder.FromContractJson(floorPlanJson);
                NextAIPage.ReportProgress("Creating native Revit Walls and bounded Rooms in one transaction…");
                var receipt = FloorPlanBuilder.Build(uiapp, spec, userApproved: true);
                if (handoffEnvelope is not null && processingPath is not null)
                {
                    HostHandoffStore.Complete(requestId, "revit", processingPath,
                        JsonSerializer.Serialize(new { status = "succeeded", native_receipt = receipt,
                            save_reopen = "not_performed", instruction = "Save the active Revit project to persist the native elements." }));
                }
                NextAIPage.ReportProgress("Validated and committed " + receipt["room_count"] + " native Revit Rooms.");
                TaskDialog.Show("NextAI floor plan",
                    $"Generated native Revit floor plan.\\nLevel: {receipt["level"]}\\n" +
                    $"Walls: {((System.Collections.Generic.List<string>)receipt["wall_element_ids"]).Count}; " +
                    $"Rooms: {receipt["room_count"]}.\\n" +
                    "Room boundaries and areas were checked in Revit. Save the project to keep the changes.");
            }
                }
            catch (Exception ex)
            {
                if (handoffEnvelope is not null && processingPath is not null)
                {
                    HostHandoffStore.Complete(requestId, "revit", processingPath,
                        JsonSerializer.Serialize(new { status = "failed", error = ex.Message, transaction_rollback = true }));
                }
                NextAIPage.ReportProgress("Revit operation failed; transaction rolled back.");
                TaskDialog.Show("NextAI floor-plan generation failed",
                    "The Revit transaction was rolled back; no partial floor plan was retained.\\n" + ex.Message);
            }
            finally
            {
                handoffEnvelope?.Dispose();
                if (handoffEnvelope is not null) NextAIApplication.HandoffFinished();
            }
            return;
        }

        if (request == RequestKind.CreateSampleWall)
        {
            var level = new FilteredElementCollector(doc).OfClass(typeof(Level)).Cast<Level>()
                .OrderBy(item => item.Elevation).FirstOrDefault();
            var wallType = new FilteredElementCollector(doc).OfClass(typeof(WallType)).Cast<WallType>()
                .FirstOrDefault(item => item.Kind == WallKind.Basic);
            if (level is null || wallType is null)
            {
                TaskDialog.Show("NextAI", "A level and basic wall type are required. No changes were made.");
                return;
            }

            var mm = UnitTypeId.Millimeters;
            var start = new XYZ(0, 0, level.Elevation);
            var end = new XYZ(UnitUtils.ConvertToInternalUnits(5000, mm), 0, level.Elevation);
            var height = UnitUtils.ConvertToInternalUnits(3000, mm);
            using var transaction = new Transaction(doc, "NextAI: create sample native wall");
            transaction.Start();
            try
            {
                var wall = Wall.Create(doc, Line.CreateBound(start, end), wallType.Id, level.Id, height, 0, false, false);
                doc.Regenerate();
                if (wall is null || wall.Location is not LocationCurve curve ||
                    Math.Abs(curve.Curve.Length - UnitUtils.ConvertToInternalUnits(5000, mm)) > 0.01)
                    throw new InvalidOperationException("Revit wall geometry validation failed.");
                transaction.Commit();
                TaskDialog.Show("NextAI", $"Created native Revit wall. Element ID: {wall.Id}\nLength: 5000 mm\nHeight: 3000 mm.");
            }
            catch (Exception ex)
            {
                transaction.RollBack();
                TaskDialog.Show("NextAI operation failed", ex.Message);
            }
        }
    }
}

internal sealed class NextAIPage : UserControl
{
    private static NextAIDesignerControl? _designer;

    internal static void ReportProgress(string message) => _designer?.ReportProgress(message);

    internal NextAIPage(NextAIEventHandler handler, ExternalEvent externalEvent, string applicationVersion)
    {
        var designer = new NextAIDesignerControl(
            "revit",
            applicationVersion,
            () => CurrentProjectContext(applicationVersion));
        _designer = designer;
        designer.NativeActionApproved += (_, args) =>
        {
            try
            {
                using JsonDocument live = HostHandoffStore.ReadConnectorStatus("revit", maxAgeSeconds: 30)
                    ?? throw new InvalidOperationException("The Revit native connector is not connected or its heartbeat is stale.");
                string version = live.RootElement.GetProperty("application_version").GetString() ?? "";
                string documentId = live.RootElement.GetProperty("document_id").GetString() ?? "";
                string requestId = HostHandoffStore.PublishApprovedNativeAction(
                    "revit", version, documentId, args.ToolId, args.SchemaHash,
                    args.ArgumentsJson, args.IdempotencyKey);
                designer.ReportProgress("Approved Revit native action queued. Request " + requestId + "; waiting for the host execution receipt.");
            }
            catch (Exception ex)
            {
                designer.ReportProgress("Could not queue the approved Revit native action. No model changes were made. " + ex.Message);
                TaskDialog.Show("NextAI", "Could not queue the native action. No Revit model changes were made.\\n" + ex.Message);
            }
        };
        designer.PlanApproved += (_, args) =>
        {
            try
            {
                designer.ReportProgress("Approval received. Dispatching Revit API changes through ExternalEvent…");
                handler.QueueFloorPlan(args.FloorPlanJson);
                externalEvent.Raise();
            }
            catch (Exception ex)
            {
                designer.ReportProgress("Could not queue the Revit operation. No model changes were made.");
                TaskDialog.Show("NextAI", "Could not queue the approved Revit floor plan: " + ex.Message);
            }
        };
        Content = designer;
        Width = 356;
        MinWidth = 320;
        MaxWidth = 390;
    }

    private static string CurrentProjectContext(string applicationVersion)
    {
        using JsonDocument? live = HostHandoffStore.ReadConnectorStatus("revit", maxAgeSeconds: 30);
        if (live is not null)
            return live.RootElement.GetRawText();

        return JsonSerializer.Serialize(new
        {
            host_id = "revit",
            product_name = "Autodesk Revit",
            application_version = applicationVersion,
            connection = "waiting_for_live_connector_heartbeat",
            document_id = NextAIEventHandler.LastKnownDocumentId,
            session_id = RevitNativeToolDispatcher.SessionId,
            available_native_tools = Array.Empty<object>(),
            native_ui_catalog = NativeRibbonCatalog.Capture("revit", applicationVersion)
        });
    }
}

internal static class BrokerRegistration
{
    private static readonly HttpClient Http = new() { Timeout = TimeSpan.FromSeconds(2) };

    internal static async Task RegisterAsync(string version)
    {
        var tokenPath = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "NextAI", "broker.token");
        if (!File.Exists(tokenPath)) return;
        string token = File.ReadAllText(tokenPath);
        token = token.Trim();
        if (token.Length < 32) return;
        var payload = new
        {
            host = new
            {
                host_id = "revit",
                product_name = "Autodesk Revit",
                application_version = version,
                adapter_id = "revit-dotnet",
                adapter_version = "0.1.0",
                api_version = version,
                operating_system = "windows",
                capability_profile = "building-bim"
            },
            capabilities = new[]
            {
                new { id = "revit.inspect_project", access = "observe", status = "implemented" },
                new { id = "revit.create_wall", access = "create", status = "implemented" }
            },
            native_ui_catalog = NativeRibbonCatalog.Capture("revit", version)
        };
        using var request = new HttpRequestMessage(HttpMethod.Post, "http://127.0.0.1:8020/v1/hosts/register");
        request.Headers.Authorization = new System.Net.Http.Headers.AuthenticationHeaderValue("Bearer", token);
        request.Content = new StringContent(JsonSerializer.Serialize(payload), Encoding.UTF8, "application/json");
        using var response = await Http.SendAsync(request);
        response.EnsureSuccessStatusCode();
    }
}
