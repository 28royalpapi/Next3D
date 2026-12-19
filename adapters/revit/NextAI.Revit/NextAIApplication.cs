using System.Collections.Generic;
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
using Autodesk.Revit.DB.Events;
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
    private static string _hostVersion = "unknown";
    private static readonly Dictionary<int, (string Path, string PersistentId)> ClosingProjectPathsByDocumentId = new();
    private static readonly HashSet<string> ClosedProjectPaths = new(StringComparer.OrdinalIgnoreCase);
    private static readonly HashSet<string> PendingOpenedProjectPaths = new(StringComparer.OrdinalIgnoreCase);

    public Result OnStartup(UIControlledApplication application)
    {
        Environment.SetEnvironmentVariable("NEXTAI_HOST_ID", "revit");
        NextAIRuntimeBootstrap.EnsureStarted();
        _hostVersion = application.ControlledApplication.VersionNumber;
        _handler = new NextAIEventHandler();
        _externalEvent = ExternalEvent.Create(_handler);
        _page = new NextAIPage(_handler, _externalEvent, application.ControlledApplication.VersionNumber);
        application.RegisterDockablePane(new DockablePaneId(PaneGuid), "NextAI", new NextAIPaneProvider(_page));
        AddRibbonLauncher(application);

        // DockablePane.Show is deferred until Revit begins idling after the UI has loaded.
        // Keep the ribbon button as a fallback if Revit temporarily rejects startup docking.
        _startupApplication = application;
        _startupPaneAttempts = 0;
        application.Idling += ShowNextAIOnFirstIdle;
        application.Idling += ObserveWorkspaceOnIdling;
        application.ControlledApplication.DocumentClosing += OnDocumentClosingForOperatorEvidence;
        application.ControlledApplication.DocumentClosed += OnDocumentClosedForOperatorEvidence;
        application.ControlledApplication.DocumentOpened += OnDocumentOpenedForOperatorEvidence;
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

    private static void OnDocumentOpenedForOperatorEvidence(object? sender, DocumentOpenedEventArgs args)
    {
        try
        {
            string path = args.Document?.PathName ?? "";
            // New unsaved projects have no existing native file and cannot
            // satisfy a save-close-reopen persistence receipt.
            if (!string.IsNullOrWhiteSpace(path) && File.Exists(path))
            {
                string fullPath = Path.GetFullPath(path);
                // Revit startup or opening an ordinary project does not count.
                // Require the matching document to have closed successfully first.
                if (ClosedProjectPaths.Remove(fullPath))
                    PendingOpenedProjectPaths.Add(fullPath);
            }
        }
        catch
        {
            // Optional evidence reconciliation must never block a Revit open event.
        }
    }

    private static void OnDocumentClosingForOperatorEvidence(object? sender, DocumentClosingEventArgs args)
    {
        try
        {
            Document? document = args.Document;
            string path = document?.PathName ?? "";
            if (!string.IsNullOrWhiteSpace(path) && File.Exists(path))
            {
                string persistentId = document?.ProjectInformation?.UniqueId ?? document?.Title ?? "";
                ClosingProjectPathsByDocumentId[args.DocumentId] = (Path.GetFullPath(path), persistentId);
            }
        }
        catch
        {
            // Closing evidence is optional and must not interrupt Revit's close flow.
        }
    }

    private static void OnDocumentClosedForOperatorEvidence(object? sender, DocumentClosedEventArgs args)
    {
        try
        {
            if (args.Status != RevitAPIEventStatus.Succeeded) return;
            if (ClosingProjectPathsByDocumentId.TryGetValue(args.DocumentId, out var closed))
            {
                ClosingProjectPathsByDocumentId.Remove(args.DocumentId);
                if (!string.IsNullOrWhiteSpace(closed.Path))
                {
                    NativeOperatorTraceRecorder.RecordNativeDocumentClosed(
                        "revit", _hostVersion, closed.PersistentId, closed.Path,
                        "Revit.DocumentClosed.Succeeded");
                    ClosedProjectPaths.Add(closed.Path);
                }
            }
        }
        catch
        {
            // Ignore optional evidence failures after Revit closes the native document.
        }
    }

    private static async void ObserveWorkspaceOnIdling(object? sender, IdlingEventArgs args)
    {
        if (sender is not UIApplication uiapp) return;
        await RevitWorkspaceObserver.PublishAsync(uiapp, _hostVersion);

        try
        {
            Document? document = uiapp.ActiveUIDocument?.Document;
            string path = document?.PathName ?? "";
            if (string.IsNullOrWhiteSpace(path) || !File.Exists(path)) return;
            string fullPath = Path.GetFullPath(path);
            if (!PendingOpenedProjectPaths.Contains(fullPath)) return;

            string? workspace = await LiveWorkspaceClient.ReadWorkspaceJsonAsync("revit", _hostVersion);
            if (string.IsNullOrWhiteSpace(workspace)) return;
            int completed = NativeOperatorTraceRecorder.TryRecordPendingSaveReopen(
                "revit", fullPath, workspace);
            PendingOpenedProjectPaths.Remove(fullPath);
            if (completed > 0)
                NextAIPage.ReportProgress(
                    "Verified Revit save–close–reopen persistence for " + completed +
                    " opt-in native operator trace(s). The reopened model content matched.");
        }
        catch
        {
            // Never interrupt Revit's Idling loop for optional training evidence.
        }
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
            HostHandoffStore.WriteConnectorStatus("revit", "Autodesk Revit", version, "revit-dotnet", "0.1.0");
            if (_handoffQueued || _handler is null || _externalEvent is null) return;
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
    }

    public Result OnShutdown(UIControlledApplication application)
    {
        if (_startupApplication is not null)
        {
            _startupApplication.Idling -= ShowNextAIOnFirstIdle;
            _startupApplication.Idling -= ObserveWorkspaceOnIdling;
            _startupApplication.ControlledApplication.DocumentClosing -= OnDocumentClosingForOperatorEvidence;
            _startupApplication.ControlledApplication.DocumentClosed -= OnDocumentClosedForOperatorEvidence;
            _startupApplication.ControlledApplication.DocumentOpened -= OnDocumentOpenedForOperatorEvidence;
        }
        _startupApplication = null;
        _startupPaneAttempts = 0;
        ClosingProjectPathsByDocumentId.Clear();
        ClosedProjectPaths.Clear();
        PendingOpenedProjectPaths.Clear();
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

internal enum RequestKind { None, InspectProject, CreateSampleWall, CreateFloorPlan, ExecuteOperatorPlan }

internal sealed class NextAIEventHandler : IExternalEventHandler
{
    private readonly object _gate = new();
    private RequestKind _request;
    private string? _pendingFloorPlanJson;
    private string? _pendingOperatorPlanJson;
    private JsonDocument? _pendingEnvelope;
    private string? _processingPath;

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

    internal void QueueOperatorPlan(string json)
    {
        if (string.IsNullOrWhiteSpace(json)) throw new ArgumentException("The approved native operator plan is empty.", nameof(json));
        lock (_gate)
        {
            _pendingOperatorPlanJson = json;
            _request = RequestKind.ExecuteOperatorPlan;
        }
    }

    public string GetName() => "NextAI native Revit operation dispatcher";

    public void Execute(UIApplication uiapp)
    {
        RequestKind request;
        string? floorPlanJson;
        string? operatorPlanJson;
        JsonDocument? handoffEnvelope;
        string? processingPath;
        lock (_gate)
        {
            request = _request;
            _request = RequestKind.None;
            floorPlanJson = _pendingFloorPlanJson;
            _pendingFloorPlanJson = null;
            operatorPlanJson = _pendingOperatorPlanJson;
            _pendingOperatorPlanJson = null;
            handoffEnvelope = _pendingEnvelope;
            _pendingEnvelope = null;
            processingPath = _processingPath;
            _processingPath = null;
        }
        string requestId = handoffEnvelope?.RootElement.GetProperty("request_id").GetString() ?? "";
        var doc = uiapp.ActiveUIDocument?.Document;
        if (doc is null)
        {
            if (handoffEnvelope is not null && processingPath is not null)
            {
                HostHandoffStore.Complete(requestId, "revit", processingPath,
                    JsonSerializer.Serialize(new { status = "failed", error = "No active Revit document was open." }));
                handoffEnvelope.Dispose();
                NextAIApplication.HandoffFinished();
            }
            if (request == RequestKind.ExecuteOperatorPlan)
            {
                NativeOperatorTraceRecorder.DiscardPendingOneShotCapture("revit");
                NextAIPage.CompleteNativeOperation("No active Revit project was available. No changes were made.");
            }
            TaskDialog.Show("NextAI", "Open a Revit project first.");
            return;
        }


        if (request == RequestKind.ExecuteOperatorPlan)
        {
            if (string.IsNullOrWhiteSpace(operatorPlanJson))
            {
                NativeOperatorTraceRecorder.DiscardPendingOneShotCapture("revit");
                NextAIPage.CompleteNativeOperation("The approved Revit operator plan was unavailable. No changes were made.");
                return;
            }
            try
            {
                var receipt = RevitNativeOperatorExecutor.Execute(uiapp, operatorPlanJson, uiapp.Application.VersionNumber);
                NextAIPage.CompleteNativeOperation(
                    "Revit native operator transaction committed. Review the active model and save the RVT to persist the changes.",
                    JsonSerializer.Serialize(receipt));
            }
            catch (Exception ex)
            {
                NativeOperatorTraceRecorder.DiscardPendingOneShotCapture("revit");
                NextAIPage.CompleteNativeOperation(
                    "Revit did not execute the approved operator plan. Its transaction was rolled back or no transaction was started.",
                    ex.Message);
                TaskDialog.Show("NextAI native operator", ex.Message);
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
    internal static void CompleteNativeOperation(string message, string? receipt = null) =>
        _designer?.CompleteNativeOperation(message, receipt);

    internal NextAIPage(NextAIEventHandler handler, ExternalEvent externalEvent, string applicationVersion)
    {
        var designer = new NextAIDesignerControl(
            "revit",
            applicationVersion,
            () => "The open Revit Document, levels, walls, rooms and loaded family symbols are the source of truth.");
        _designer = designer;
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
        designer.OperatorPlanApproved += (_, args) =>
        {
            try
            {
                designer.ReportProgress("Approved. Dispatching typed native actions through Revit ExternalEvent…");
                handler.QueueOperatorPlan(args.PlanJson);
                externalEvent.Raise();
            }
            catch (Exception ex)
            {
                designer.CompleteNativeOperation("Could not queue the approved Revit operator plan. No model changes were made.", ex.Message);
                TaskDialog.Show("NextAI", "Could not queue the approved Revit operator plan: " + ex.Message);
            }
        };
        Content = designer;
        Width = 356;
        MinWidth = 320;
        MaxWidth = 390;
    }
}

internal static class BrokerRegistration
{
    private static readonly HttpClient Http = new() { Timeout = TimeSpan.FromSeconds(2) };
    private static bool _registered;

    internal static async Task RegisterAsync(string version)
    {
        if (_registered) return;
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
                new { id = "revit.create_wall", access = "create", status = "implemented" },
                new { id = "revit.create_floor", access = "create", status = "implemented" },
                new { id = "revit.create_ceiling", access = "create", status = "implemented" },
                new { id = "revit.create_roof", access = "create", status = "implemented" },
                new { id = "revit.create_stair", access = "create", status = "implemented" },
                new { id = "revit.create_room", access = "create", status = "implemented" },
                new { id = "revit.create_beam", access = "create", status = "implemented" },
                new { id = "revit.create_column", access = "create", status = "implemented" },
                new { id = "revit.create_level", access = "create", status = "implemented" },
                new { id = "revit.create_grid", access = "create", status = "implemented" },
                new { id = "revit.move_element", access = "modify", status = "implemented" },
                new { id = "revit.copy_element", access = "modify", status = "implemented" },
                new { id = "revit.delete_element", access = "modify", status = "implemented" },
                new { id = "revit.set_parameter", access = "modify", status = "implemented" },
                new { id = "revit.place_door", access = "create", status = "implemented" },
                new { id = "revit.place_window", access = "create", status = "implemented" }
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
