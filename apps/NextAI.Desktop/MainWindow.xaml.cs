using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;
using NextAI.DotNetWorkspace;

namespace NextAI.Desktop;

public sealed record HostOption(string Id, string Name)
{
    public override string ToString() => Name;
}

public partial class MainWindow : Window
{
    private readonly NextAIRuntimeService _runtime = new();
    private readonly DispatcherTimer _timer = new() { Interval = TimeSpan.FromSeconds(2) };
    private readonly DispatcherTimer _runtimeSupervisorTimer = new() { Interval = TimeSpan.FromSeconds(15) };
    private readonly bool _runtimeOnly;
    private bool _runtimeSupervisorBusy;
    private bool _ready;
    private bool _userSelectedHost;
    private bool _changingHostProgrammatically;
    private static readonly string[] HostDetectionOrder = { "autocad", "revit", "freecad", "bimcraft" };
    private NextAIDesignerControl? _assistant;
    private string _assistantHostId = "";
    private string _assistantHostVersion = "";
    private BIMCraftMcpService? _bimCraft;
    private bool _bimCraftStarting;
    private string? _pendingHandoffRequestId;
    private string? _pendingHandoffHostId;
    private NextAIDesignerControl? _pendingHandoffControl;
    private string? _pendingOperatorTracePlanJson;
    private string? _pendingOperatorTraceBeforeWorkspaceJson;
    private string? _pendingOperatorTraceVersion;
    private bool _pendingOperatorTraceConsent;

    public MainWindow(bool runtimeOnly = false)
    {
        _runtimeOnly = runtimeOnly;
        InitializeComponent();
        if (_runtimeOnly)
        {
            // The host-launched runtime process has no visible window or taskbar button.
            ShowInTaskbar = false;
            WindowStyle = WindowStyle.None;
            ResizeMode = ResizeMode.NoResize;
            Width = 1;
            Height = 1;
            Opacity = 0;
            WindowState = WindowState.Minimized;
        }
        _changingHostProgrammatically = true;
        HostSelector.ItemsSource = new List<HostOption>
        {
            new("autocad", "AutoCAD"), new("revit", "Revit"),
            new("freecad", "FreeCAD"), new("bimcraft", "BIMCraft")
        };
        HostSelector.SelectedIndex = 0;
        _changingHostProgrammatically = false;
        _timer.Tick += async (_, _) =>
        {
            RefreshHost();
            if (SelectedHostId() == "bimcraft" && _bimCraft is { IsConnected: true })
                await _bimCraft.PollApprovedQueueAsync();
            RefreshPendingReceipt();
            await PollPendingNativeSaveReopenReceiptsAsync();
            RefreshHost();
        };
        _runtimeSupervisorTimer.Tick += async (_, _) => await EnsureRuntimeOnlyAsync();
        if (!_runtimeOnly) _timer.Start();
        else _runtimeSupervisorTimer.Start();
    }

    private async void Window_Loaded(object sender, RoutedEventArgs e)
    {
        if (_runtimeOnly)
        {
            await EnsureRuntimeOnlyAsync();
            return;
        }

        ModelState.Text = "Verifying local model…";
        _ready = await _runtime.EnsureReadyAsync();
        ModelState.Text = _ready ? "Model ready · local only" : "Model not ready";
        ModelState.ToolTip = _runtime.Message;
        if (_ready) BuildAssistant();
        else AssistantSurface.Content = StatusCard(_runtime.Message);
        _ = EnsureSelectedHostConnectedAsync();
        RefreshHost();
    }

    private void HostSelector_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (!_changingHostProgrammatically) _userSelectedHost = true;
        if (_ready) BuildAssistant();
        _ = EnsureSelectedHostConnectedAsync();
        RefreshHost();
    }

    private async Task EnsureSelectedHostConnectedAsync()
    {
        if (SelectedHostId() != "bimcraft")
        {
            _bimCraft?.Dispose();
            _bimCraft = null;
            return;
        }
        if (_bimCraft is { IsConnected: true } || _bimCraftStarting) return;

        _bimCraftStarting = true;
        HostState.Text = "BIMCraft · connecting…";
        try
        {
            var service = new BIMCraftMcpService();
            await Task.Run(service.Start);
            _bimCraft = service;
            HostState.Text = "BIMCraft · connected";
            HostState.ToolTip = service.Message + Environment.NewLine +
                "Live native commands: " + string.Join(", ", service.DiscoveredCommands.Take(25));
        }
        catch (Exception ex)
        {
            _bimCraft?.Dispose();
            _bimCraft = null;
            HostState.Text = "BIMCraft · not connected";
            HostState.ToolTip = ex.Message;
            ModelState.ToolTip = "Keep the BIMCraft desktop project open and enable its local Agent bridge under File > Settings > Agents. NextAI searches standard install folders and falls back to PATH. " + ex.Message;
        }
        finally
        {
            _bimCraftStarting = false;
            RefreshHost();
        }
    }

    private string? SelectedHostId() => (HostSelector.SelectedItem as HostOption)?.Id;

    private void BuildAssistant(string? detectedVersion = null)
    {
        if (HostSelector.SelectedItem is not HostOption host) return;
        string version = detectedVersion ?? "detected by native connector";
        if (string.IsNullOrWhiteSpace(detectedVersion))
        {
            using var status = HostHandoffStore.ReadConnectorStatus(host.Id, maxAgeSeconds: 20);
            if (status is not null)
                version = status.RootElement.GetProperty("application_version").GetString() ?? version;
        }
        var control = new NextAIDesignerControl(host.Id, version,
            () => "Selected host: " + host.Name + ". Its active document remains the source of truth.");
        _assistantHostId = host.Id;
        _assistantHostVersion = version;
        control.PlanApproved += (_, args) =>
        {
            try
            {
                string id = HostHandoffStore.PublishApprovedFloorPlan(host.Id, args.FloorPlanJson);
                _pendingHandoffRequestId = id;
                _pendingHandoffHostId = host.Id;
                _pendingHandoffControl = control;
                control.ReportProgress("Approved proposal queued for " + host.Name + " (request " + id[..8] +
                    "). Waiting for native creation and validation receipt.");
                HostState.Text = "Queued · awaiting host";
            }
            catch (Exception ex)
            {
                control.ReportProgress("Could not queue approved proposal: " + ex.Message);
                MessageBox.Show(this, ex.Message, "NextAI handoff failed", MessageBoxButton.OK, MessageBoxImage.Warning);
            }
        };
        control.OperatorPlanApproved += (_, args) =>
        {
            try
            {
                if (host.Id != "bimcraft" && host.Id != "freecad")
                    throw new InvalidOperationException("The standalone action queue routes native typed operations to FreeCAD and BIMCraft. AutoCAD and Revit use their embedded native panels.");

                string? evidenceBefore = null;
                string evidenceVersion = "";
                bool evidenceConsent = args.CaptureTrainingEvidence;
                if (evidenceConsent)
                {
                    try
                    {
                        using JsonDocument approvedPlan = JsonDocument.Parse(args.PlanJson);
                        JsonElement planRoot = approvedPlan.RootElement;
                        evidenceVersion = planRoot.GetProperty("application_version").GetString() ?? "";
                        string expectedDocumentId = planRoot.GetProperty("document_id").GetString() ?? "";
                        string expectedRevision = planRoot.GetProperty("model_revision_hash").GetString() ?? "";
                        evidenceBefore = LiveWorkspaceClient.ReadWorkspaceJsonAsync(host.Id, evidenceVersion)
                            .GetAwaiter().GetResult();
                        if (string.IsNullOrWhiteSpace(evidenceBefore))
                            throw new InvalidOperationException("The current live workspace snapshot is unavailable.");
                        using JsonDocument beforeDocument = JsonDocument.Parse(evidenceBefore);
                        JsonElement beforeRoot = beforeDocument.RootElement;
                        string actualDocumentId = beforeRoot.GetProperty("document").GetProperty("id").GetString() ?? "";
                        string actualRevision = beforeRoot.GetProperty("model_revision_hash").GetString() ?? "";
                        if (beforeRoot.GetProperty("host_id").GetString() != host.Id ||
                            beforeRoot.GetProperty("application_version").GetString() != evidenceVersion ||
                            actualDocumentId != expectedDocumentId ||
                            actualRevision != expectedRevision)
                            throw new InvalidOperationException("The live workspace changed after the plan was prepared; no training trace was armed.");
                    }
                    catch (Exception captureError)
                    {
                        evidenceConsent = false;
                        evidenceBefore = null;
                        NativeOperatorTraceRecorder.DiscardPendingOneShotCapture(host.Id);
                        control.ReportProgress("Local training capture was skipped: " + captureError.Message +
                            ". The approved operation can still continue.");
                    }
                }

                string id = HostHandoffStore.PublishApprovedOperatorPlan(host.Id, args.PlanJson);
                _pendingHandoffRequestId = id;
                _pendingHandoffHostId = host.Id;
                _pendingHandoffControl = control;
                _pendingOperatorTracePlanJson = evidenceConsent ? args.PlanJson : null;
                _pendingOperatorTraceBeforeWorkspaceJson = evidenceConsent ? evidenceBefore : null;
                _pendingOperatorTraceVersion = evidenceConsent ? evidenceVersion : null;
                _pendingOperatorTraceConsent = evidenceConsent;
                control.ReportProgress("Approved " + host.Name + " native actions queued (request " + id[..8] +
                    "). The native adapter will check the live revision, execute the typed operations and inspect the project.");
                HostState.Text = "Operator actions queued · " + host.Name;
            }
            catch (Exception ex)
            {
                NativeOperatorTraceRecorder.DiscardPendingOneShotCapture(host.Id);
                _pendingOperatorTracePlanJson = null;
                _pendingOperatorTraceBeforeWorkspaceJson = null;
                _pendingOperatorTraceVersion = null;
                _pendingOperatorTraceConsent = false;
                control.CompleteNativeOperation("The approved operator plan could not be queued; no changes were made.", ex.Message);
                MessageBox.Show(this, ex.Message, "NextAI operator handoff", MessageBoxButton.OK, MessageBoxImage.Warning);
            }
        };
        _assistant = control;
        AssistantSurface.Content = control;
    }

    private void RefreshPendingReceipt()
    {
        if (string.IsNullOrWhiteSpace(_pendingHandoffRequestId) ||
            string.IsNullOrWhiteSpace(_pendingHandoffHostId))
            return;

        using var receipt = HostHandoffStore.TryReadReceipt(
            _pendingHandoffRequestId, _pendingHandoffHostId);
        if (receipt is null) return;

        var result = receipt.RootElement.GetProperty("result");
        string status = result.TryGetProperty("status", out var state)
            ? state.GetString() ?? "unknown" : "unknown";
        string message = status switch
        {
            "executed_unverified" =>
                "Native " + (_pendingHandoffHostId ?? "host") + " actions were executed and the updated model was re-inspected. Save/reopen validation is still outstanding.",
            "failed_or_unverified" or "failed" =>
                "The native " + (_pendingHandoffHostId ?? "host") + " operation failed or could not be verified. Inspect the open model before retrying.",
            "succeeded" =>
                "The native host reported success. Review the model and confirm it before relying on the result.",
            _ => "The native host returned a receipt with status: " + status + ". Review it before continuing."
        };
        string? traceId = TryCapturePendingNativeOperatorTrace(result);
        _pendingHandoffControl?.CompleteNativeOperation(message, result.GetRawText());
        if (!string.IsNullOrWhiteSpace(traceId))
            _pendingHandoffControl?.ReportProgress("Opt-in native training trace saved locally (" + traceId[..Math.Min(12, traceId.Length)] + "). No upload was performed; save/reopen evidence is still separate.");
        HostState.Text = (_pendingHandoffHostId ?? "Native host") + " · " + status;
        _pendingHandoffRequestId = null;
        _pendingHandoffHostId = null;
        _pendingHandoffControl = null;
    }

    private string? TryCapturePendingNativeOperatorTrace(JsonElement hostResult)
    {
        string? planJson = _pendingOperatorTracePlanJson;
        string? beforeJson = _pendingOperatorTraceBeforeWorkspaceJson;
        string? version = _pendingOperatorTraceVersion;
        string? host = _pendingHandoffHostId;
        bool consent = _pendingOperatorTraceConsent;

        _pendingOperatorTracePlanJson = null;
        _pendingOperatorTraceBeforeWorkspaceJson = null;
        _pendingOperatorTraceVersion = null;
        _pendingOperatorTraceConsent = false;

        if (!consent || string.IsNullOrWhiteSpace(planJson) ||
            string.IsNullOrWhiteSpace(beforeJson) || string.IsNullOrWhiteSpace(version) ||
            string.IsNullOrWhiteSpace(host))
        {
            NativeOperatorTraceRecorder.DiscardPendingOneShotCapture(host);
            return null;
        }

        try
        {
            using JsonDocument planDocument = JsonDocument.Parse(planJson);
            JsonElement planRoot = planDocument.RootElement;
            string documentId = planRoot.GetProperty("document_id").GetString() ?? "";
            string? afterJson = LiveWorkspaceClient.ReadWorkspaceJsonAsync(host, version)
                .GetAwaiter().GetResult();
            if (string.IsNullOrWhiteSpace(afterJson))
                throw new InvalidOperationException("The post-execution live workspace snapshot is unavailable.");
            using JsonDocument afterDocument = JsonDocument.Parse(afterJson);
            JsonElement afterRoot = afterDocument.RootElement;
            string expectedDocumentId = planRoot.GetProperty("document_id").GetString() ?? "";
            string actualDocumentId = afterRoot.GetProperty("document").GetProperty("id").GetString() ?? "";
            string afterObservedVersion = afterRoot.GetProperty("application_version").GetString() ?? "";
            if (afterRoot.GetProperty("host_id").GetString() != host ||
                afterObservedVersion != version ||
                actualDocumentId != expectedDocumentId)
                throw new InvalidOperationException("The post-action observation no longer matches the approved host, version and document.");

            bool nativeCommitted = false;
            object canonicalReceipt;
            if (host == "freecad")
            {
                bool success = hostResult.TryGetProperty("success", out JsonElement successNode) &&
                    successNode.ValueKind == JsonValueKind.True;
                bool transaction = hostResult.TryGetProperty("transaction_id", out JsonElement transactionNode) &&
                    transactionNode.ValueKind == JsonValueKind.String &&
                    !string.IsNullOrWhiteSpace(transactionNode.GetString());
                bool operations = hostResult.TryGetProperty("operations", out JsonElement operationsNode) &&
                    operationsNode.ValueKind == JsonValueKind.Array && operationsNode.GetArrayLength() > 0;
                bool revisionChanged = hostResult.TryGetProperty("model_revision_changed", out JsonElement changedNode) &&
                    changedNode.ValueKind == JsonValueKind.True;
                string resultRevision = hostResult.TryGetProperty("model_revision_hash_after", out JsonElement resultRevisionNode)
                    ? resultRevisionNode.GetString() ?? "" : "";
                string observedRevision = afterRoot.TryGetProperty("model_revision_hash", out JsonElement observedRevisionNode)
                    ? observedRevisionNode.GetString() ?? "" : "";
                bool liveSchemasPresent = hostResult.TryGetProperty("live_tool_schemas", out JsonElement freecadSchemas) &&
                    freecadSchemas.ValueKind == JsonValueKind.Array &&
                    freecadSchemas.GetArrayLength() == planRoot.GetProperty("actions").GetArrayLength();
                nativeCommitted = success && transaction && operations && revisionChanged &&
                    liveSchemasPresent && !string.IsNullOrWhiteSpace(resultRevision) &&
                    string.Equals(resultRevision, observedRevision, StringComparison.Ordinal);
                canonicalReceipt = new
                {
                    status = "executed",
                    transaction = "committed",
                    host_id = host,
                    transaction_id = transactionNode.ValueKind == JsonValueKind.String ? transactionNode.GetString() : "",
                    operations = operationsNode.ValueKind == JsonValueKind.Array ? operationsNode.Clone() : default,
                    live_tool_schemas = liveSchemasPresent ? freecadSchemas.Clone() : default,
                    native_result = hostResult.Clone()
                };
            }
            else if (host == "bimcraft")
            {
                bool expectedStatus = hostResult.TryGetProperty("status", out JsonElement statusNode) &&
                    statusNode.GetString() == "executed_unverified";
                bool expectedOperation = hostResult.TryGetProperty("operation", out JsonElement operationNode) &&
                    operationNode.GetString() == "execute_operator_plan";
                bool beforeRevision = hostResult.TryGetProperty("model_revision_hash_before", out JsonElement beforeRevisionNode) &&
                    beforeRevisionNode.ValueKind == JsonValueKind.String &&
                    !string.IsNullOrWhiteSpace(beforeRevisionNode.GetString());
                bool afterRevision = hostResult.TryGetProperty("model_revision_hash_after", out JsonElement afterRevisionNode) &&
                    afterRevisionNode.ValueKind == JsonValueKind.String &&
                    !string.IsNullOrWhiteSpace(afterRevisionNode.GetString());
                bool changed = beforeRevision && afterRevision &&
                    !string.Equals(beforeRevisionNode.GetString(), afterRevisionNode.GetString(), StringComparison.Ordinal);
                bool execution = hostResult.TryGetProperty("execution", out JsonElement executionNode) &&
                    executionNode.ValueKind == JsonValueKind.Object;
                bool inspection = hostResult.TryGetProperty("post_execution_inspection", out JsonElement inspectionNode) &&
                    inspectionNode.ValueKind == JsonValueKind.Object;
                bool liveSchemasPresent = hostResult.TryGetProperty("live_tool_schemas", out JsonElement bimcraftSchemas) &&
                    bimcraftSchemas.ValueKind == JsonValueKind.Array &&
                    bimcraftSchemas.GetArrayLength() == planRoot.GetProperty("actions").GetArrayLength();
                string observedRevision = afterRoot.TryGetProperty("model_revision_hash", out JsonElement observedRevisionNode)
                    ? observedRevisionNode.GetString() ?? "" : "";
                nativeCommitted = expectedStatus && expectedOperation && changed && execution && inspection &&
                    liveSchemasPresent &&
                    string.Equals(afterRevisionNode.GetString(), observedRevision, StringComparison.Ordinal);
                canonicalReceipt = new
                {
                    status = "executed",
                    transaction = "committed",
                    host_id = host,
                    model_revision_hash_before = beforeRevisionNode.ValueKind == JsonValueKind.String ? beforeRevisionNode.GetString() : "",
                    model_revision_hash_after = afterRevisionNode.ValueKind == JsonValueKind.String ? afterRevisionNode.GetString() : "",
                    execution = executionNode.ValueKind == JsonValueKind.Object ? executionNode.Clone() : default,
                    post_execution_inspection = inspectionNode.ValueKind == JsonValueKind.Object ? inspectionNode.Clone() : default,
                    live_tool_schemas = liveSchemasPresent ? bimcraftSchemas.Clone() : default,
                    native_result = hostResult.Clone()
                };
            }
            else
            {
                NativeOperatorTraceRecorder.DiscardPendingOneShotCapture(host);
                return null;
            }

            if (!nativeCommitted)
            {
                NativeOperatorTraceRecorder.DiscardPendingOneShotCapture(host);
                return null;
            }

            return NativeOperatorTraceRecorder.TryRecordSuccessfulExecution(
                host, version, documentId, planJson, beforeJson, canonicalReceipt, afterJson);
        }
        catch (Exception ex)
        {
            NativeOperatorTraceRecorder.DiscardPendingOneShotCapture(host ?? string.Empty);
            _pendingHandoffControl?.ReportProgress(
                "The native operation completed, but its local training trace was not captured: " + ex.Message);
            return null;
        }
    }

    private static UIElement StatusCard(string message)
    {
        var panel = new StackPanel { Margin = new Thickness(18) };
        panel.Children.Add(new TextBlock { Text = "NextAI model runtime", FontSize = 18, FontWeight = FontWeights.SemiBold, Foreground = Brushes.DarkSlateGray });
        panel.Children.Add(new TextBlock { Text = message, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 12, 0, 0), Foreground = Brushes.DimGray });
        return panel;
    }

    private async Task PollPendingNativeSaveReopenReceiptsAsync()
    {
        // Each host writes an explicit local close marker. A fresh live workspace
        // alone is not enough: the recorder checks that marker, native file path,
        // host version, project identity and reopened model-content hash.
        foreach (string hostId in HostDetectionOrder)
        {
            try
            {
                using var status = HostHandoffStore.ReadConnectorStatus(hostId, maxAgeSeconds: 20);
                string? version = status?.RootElement.GetProperty("application_version").GetString();
                // Python-hosted FreeCAD/BIMCraft can have a fresh broker workspace
                // even when no .NET connector heartbeat file exists.
                string? workspace = await LiveWorkspaceClient.ReadWorkspaceJsonAsync(hostId, version);
                if (string.IsNullOrWhiteSpace(workspace)) continue;
                int completed = NativeOperatorTraceRecorder.TryRecordPendingSaveReopen(hostId, workspace);
                if (completed > 0)
                    _assistant?.ReportProgress(
                        "Verified " + hostId + " native save–close–reopen persistence for " +
                        completed + " opt-in operator trace(s). Reopened model contents matched.");
            }
            catch
            {
                // Optional evidence polling must never block normal CAD/BIM operation.
            }
        }
    }

    private void RefreshHost()
    {
        // Native add-ins heartbeat through the per-user handoff directory.
        // Prefer the currently selected live host; otherwise select an open,
        // connected host without requiring the user to choose it manually.
        if (!_userSelectedHost)
        {
            string? current = SelectedHostId();
            bool currentConnected = current is not null && IsHostConnected(current);
            if (!currentConnected)
            {
                string? detected = HostDetectionOrder.FirstOrDefault(IsHostConnected);
                // BIMCraft's standalone bridge is started by this application,
                // so it cannot publish its own heartbeat before selection.
                // Detect the real desktop process first to break that cycle.
                if (detected is null && IsBimCraftProcessRunning())
                    detected = "bimcraft";
                if (detected is not null && detected != current)
                {
                    HostOption? option = HostSelector.Items.OfType<HostOption>()
                        .FirstOrDefault(item => item.Id == detected);
                    if (option is not null)
                    {
                        _changingHostProgrammatically = true;
                        try { HostSelector.SelectedItem = option; }
                        finally { _changingHostProgrammatically = false; }
                    }
                }
            }
        }

        if (HostSelector.SelectedItem is not HostOption host) return;
        using var status = HostHandoffStore.ReadConnectorStatus(host.Id, maxAgeSeconds: 20);
        HostState.Text = status is null ? host.Name + " · waiting for native app" : host.Name + " · connected";
        HostState.ToolTip = status is null
            ? "Open the native application after installing its NextAI connector. The assistant automatically detects a live connector."
            : status.RootElement.GetProperty("product_name").GetString() + " " +
              status.RootElement.GetProperty("application_version").GetString();
        if (_ready && status is not null)
        {
            string version = status.RootElement.GetProperty("application_version").GetString() ?? "";
            if (!string.Equals(_assistantHostId, host.Id, StringComparison.Ordinal) ||
                !string.Equals(_assistantHostVersion, version, StringComparison.Ordinal))
                BuildAssistant(version);
        }
    }

    private static bool IsHostConnected(string hostId)
    {
        using var status = HostHandoffStore.ReadConnectorStatus(hostId, maxAgeSeconds: 20);
        return status is not null;
    }

    private static bool IsBimCraftProcessRunning()
    {
        return Process.GetProcessesByName("bimcraft").Length > 0
            || Process.GetProcessesByName("nextbim").Length > 0;
    }

    private async void InstallConnectors_Click(object sender, RoutedEventArgs e)
    {
        string script = Path.Combine(AppContext.BaseDirectory, "Install-NextAI-Connectors.ps1");
        if (!File.Exists(script))
        {
            MessageBox.Show(this,
                "The native connector installer is not included in this NextAI package. Download the complete NextAI-Standalone-Windows folder.",
                "NextAI connector installer missing", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }

        InstallConnectorsButton.IsEnabled = false;
        InstallConnectorsButton.Content = "Installing…";
        try
        {
            var start = new ProcessStartInfo
            {
                FileName = "powershell.exe",
                WorkingDirectory = AppContext.BaseDirectory,
                UseShellExecute = false,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                CreateNoWindow = true
            };
            foreach (string argument in new[]
            {
                "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script
            }) start.ArgumentList.Add(argument);

            using var process = new Process { StartInfo = start };
            if (!process.Start()) throw new InvalidOperationException("Windows could not start the connector installer.");
            Task<string> stdout = process.StandardOutput.ReadToEndAsync();
            Task<string> stderr = process.StandardError.ReadToEndAsync();
            await process.WaitForExitAsync();
            string output = await stdout;
            string error = await stderr;
            if (process.ExitCode != 0)
                throw new InvalidOperationException(
                    "The native connector installer exited with code " + process.ExitCode + "." +
                    Environment.NewLine + error + Environment.NewLine + output);

            MessageBox.Show(this,
                "Connector installation finished. Restart any CAD/BIM application that was open during installation." +
                Environment.NewLine + Environment.NewLine + output,
                "NextAI connectors", MessageBoxButton.OK, MessageBoxImage.Information);
            RefreshHost();
        }
        catch (Exception ex)
        {
            MessageBox.Show(this,
                ex.Message + Environment.NewLine + Environment.NewLine +
                "For AutoCAD/Revit AppBundle installation, close those applications and rerun NextAI as administrator if Windows denies installation access.",
                "NextAI connector installation failed", MessageBoxButton.OK, MessageBoxImage.Warning);
        }
        finally
        {
            InstallConnectorsButton.IsEnabled = true;
            InstallConnectorsButton.Content = "Install connectors";
        }
    }

    private async Task EnsureRuntimeOnlyAsync()
    {
        if (_runtimeSupervisorBusy) return;
        _runtimeSupervisorBusy = true;
        try
        {
            _ready = await _runtime.EnsureReadyAsync();
            ModelState.Text = _ready ? "Background model ready · local only" : "Background model unavailable";
            ModelState.ToolTip = _runtime.Message;
        }
        finally
        {
            _runtimeSupervisorBusy = false;
        }
    }

    private void Window_Closing(object? sender, System.ComponentModel.CancelEventArgs e)
    {
        _timer.Stop();
        _runtimeSupervisorTimer.Stop();
        _bimCraft?.Dispose();
        _bimCraft = null;
        _runtime.Dispose();
    }
}
