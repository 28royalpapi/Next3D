using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Threading;
using System.Windows.Shapes;
using NextAI.DotNetWorkspace;

namespace NextAI.Desktop;

public sealed record HostOption(string Id, string Name)
{
    public override string ToString() => Name;
}

public partial class MainWindow : Window
{
    private NextAIRuntimeService _runtime = new();
    private readonly DispatcherTimer _timer = new() { Interval = TimeSpan.FromSeconds(2) };
    private bool _externalReasoningMode = Environment.GetCommandLineArgs()
        .Any(argument => string.Equals(argument, "--external-reasoning", StringComparison.OrdinalIgnoreCase));
    private bool _reasoningModeInitialized;
    private bool _changingReasoningMode;
    private bool _ready;
    private bool _userSelectedHost;
    private bool _changingHostProgrammatically;
    private static readonly string[] HostDetectionOrder = { "autocad", "revit", "freecad", "bimcraft" };
    private NextAIDesignerControl? _assistant;
    private BIMCraftMcpService? _bimCraft;
    private bool _bimCraftStarting;
    private bool _nativeSequenceExecuting;
    private string? _pendingPalettePrompt;

    public MainWindow()
    {
        InitializeComponent();
        ReasoningModeSelector.Items.Add(new ComboBoxItem { Content = "Local reasoning", Tag = "local" });
        ReasoningModeSelector.Items.Add(new ComboBoxItem { Content = "External reasoning", Tag = "external" });
        _changingReasoningMode = true;
        ReasoningModeSelector.SelectedIndex = _externalReasoningMode ? 1 : 0;
        _changingReasoningMode = false;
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
            if (_bimCraft is { IsConnected: true })
                await _bimCraft.PollApprovedQueueAsync();
            if (!_nativeSequenceExecuting && McpApprovalBridge.ProcessNextPendingRequest(this))
                HostState.Text = "MCP proposal reviewed · native action not yet verified";
            if (!_nativeSequenceExecuting &&
                _assistant is not null &&
                HostSelector.SelectedItem is HostOption sequenceHost)
            {
                try
                {
                    if (McpApprovalBridge.TryClaimNextApprovedSequence(
                        sequenceHost.Id, out string mcpSequenceRequestId, out string mcpActionsJson))
                    {
                        _ = ExecuteNativeActionSequenceAsync(
                            sequenceHost, _assistant, mcpActionsJson, mcpSequenceRequestId);
                    }
                }
                catch (Exception ex)
                {
                    HostState.Text = "MCP sequence blocked · " + ex.Message;
                }
            }
            RefreshHost();
            RefreshNativeViewport();
        };
        _timer.Start();
    }

    private async void Window_Loaded(object sender, RoutedEventArgs e)
    {
        // Create the conversation surface once. Provider changes never replace it.
        BuildAssistant();
        if (_externalReasoningMode)
        {
            _ready = false;
            _assistant?.SetReasoningProvider(new OpenAiCompatibleReasoningProvider());
            ModelState.Text = "External provider · local model idle";
            ModelState.ToolTip =
                "The chat panel stays active. For an in-app external model, configure NEXTAI_REASONING_ENDPOINT and NEXTAI_REASONING_MODEL. " +
                "ChatGPT can also remain a separate MCP client through the local secure tunnel; a ChatGPT subscription is not an API key.";
        }
        else
        {
            ModelState.Text = "Verifying local model…";
            _ready = await _runtime.EnsureReadyAsync();
            _assistant?.SetReasoningProvider(new LocalNextAIReasoningProvider());
            ModelState.Text = _ready ? "Local reasoner ready" : "Local model unavailable";
            ModelState.ToolTip = _runtime.Message;
        }

        _reasoningModeInitialized = true;
        // Architecture authoring starts and runs in the local Next3D workspace.
        // No external CAD/BIM connector is started as a construction prerequisite.
        RefreshHost();
        RefreshNativeViewport();
    }

    private async void ReasoningModeSelector_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (_changingReasoningMode || !_reasoningModeInitialized) return;
        bool external = (ReasoningModeSelector.SelectedItem as ComboBoxItem)?.Tag?.ToString() == "external";
        if (external == _externalReasoningMode) return;

        _externalReasoningMode = external;
        _runtime.Dispose();
        _runtime = new NextAIRuntimeService();
        BuildAssistant();
        if (external)
        {
            _ready = false;
            _assistant?.SetReasoningProvider(new OpenAiCompatibleReasoningProvider());
            ModelState.Text = "External provider · local model idle";
            ModelState.ToolTip =
                "The same NextAI conversation remains open. Configure NEXTAI_REASONING_ENDPOINT and NEXTAI_REASONING_MODEL for an in-app external provider, " +
                "or connect ChatGPT separately to the local MCP server. No cloud API is required for local reasoning.";
            HostState.Text = "External reasoning · native execution remains local";
            return;
        }

        ModelState.Text = "Verifying local model…";
        _ready = await _runtime.EnsureReadyAsync();
        _assistant?.SetReasoningProvider(new LocalNextAIReasoningProvider());
        ModelState.Text = _ready ? "Local reasoner ready" : "Local model unavailable";
        ModelState.ToolTip = _runtime.Message;
        RefreshHost();
    }

    private void HostSelector_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (!_changingHostProgrammatically) _userSelectedHost = true;
        if (_assistant is not null) BuildAssistant();
        // Host selection is retained only for separately requested export/reference work.
        // It never starts a connector during architectural authoring.
        RefreshHost();
    }

    private async Task EnsureSelectedHostConnectedAsync()
    {
        if (SelectedHostId() != "bimcraft")
        {
            // BIMCraft is an independent local MCP server connection. Keep it
            // alive while another native host is selected so All Host Tools can
            // show the complete four-application capability inventory.
            VerifyBIMCraftReopenButton.IsEnabled = false;
            return;
        }
        if (_bimCraft is { IsConnected: true })
        {
            VerifyBIMCraftReopenButton.IsEnabled = true;
            return;
        }
        if (_bimCraftStarting) return;

        _bimCraftStarting = true;
        HostState.Text = "BIMCraft · connecting…";
        try
        {
            var service = new BIMCraftMcpService();
            await Task.Run(service.Start);
            _bimCraft = service;
            HostState.Text = "BIMCraft · connected";
            VerifyBIMCraftReopenButton.IsEnabled = true;
            HostState.ToolTip = service.Message + Environment.NewLine +
                "Live native commands: " + string.Join(", ", service.DiscoveredCommands.Take(25));
        }
        catch (Exception ex)
        {
            _bimCraft?.Dispose();
            _bimCraft = null;
            HostState.Text = "BIMCraft · not connected";
            VerifyBIMCraftReopenButton.IsEnabled = false;
            HostState.ToolTip = ex.Message;
            ModelState.ToolTip = "Keep the BIMCraft desktop project open and enable its local Agent bridge under File > Settings > Agents. NextAI searches standard install folders and falls back to PATH. " + ex.Message;
        }
        finally
        {
            _bimCraftStarting = false;
            RefreshHost();
        }
    }

    private void CaptureGeometryBaseline_Click(object sender, RoutedEventArgs e)
    {
        string? hostId = SelectedHostId();
        if (string.IsNullOrWhiteSpace(hostId)) return;
        MessageBoxResult saved = MessageBox.Show(
            this,
            "Have you saved the current native project in " + hostId.ToUpperInvariant() +
            " and confirmed that the file on disk is the state you want to test?\n\n" +
            "NextAI will capture the live native object IDs and geometry as the persistence baseline. " +
            "After that, close the project, reopen the exact same saved file, reconnect the host if required, and choose Verify reopened geometry.",
            "Capture native geometry persistence baseline",
            MessageBoxButton.YesNo, MessageBoxImage.Question, MessageBoxResult.No);
        if (saved != MessageBoxResult.Yes) return;

        try
        {
            using JsonDocument? status = HostHandoffStore.ReadConnectorStatus(hostId, maxAgeSeconds: 30);
            if (status is null)
                throw new InvalidOperationException("The selected native host is disconnected or its heartbeat is stale.");
            using JsonDocument? snapshot = NativeGeometrySnapshotStore.Read(hostId, maxAgeSeconds: 15);
            if (snapshot is null)
                throw new InvalidOperationException("No fresh native geometry snapshot is available. Wait for the active host to publish its live geometry and try again.");
            string statusDocument = ReadString(status.RootElement, "document_id", "");
            string snapshotDocument = ReadString(snapshot.RootElement, "document_id", "");
            if (!string.Equals(statusDocument, snapshotDocument, StringComparison.Ordinal))
                throw new InvalidOperationException("The live host document ID does not match the geometry snapshot. Refresh the host before capturing a baseline.");

            string hash = NativeGeometryPersistenceAcceptance.CaptureBaseline(hostId, snapshot.RootElement);
            int count = snapshot.RootElement.GetProperty("objects").GetArrayLength();
            string receiptPath = NativeGeometryPersistenceAcceptance.BaselinePath(hostId);
            HostState.Text = hostId.ToUpperInvariant() + " · persistence baseline captured";
            HostState.ToolTip = "Native records: " + count.ToString(CultureInfo.InvariantCulture) +
                Environment.NewLine + "Geometry SHA-256: " + hash +
                Environment.NewLine + "Baseline: " + receiptPath;
            MessageBox.Show(this,
                "Persistence baseline captured.\n\nNative geometry records: " +
                count.ToString(CultureInfo.InvariantCulture) + "\nSHA-256: " + hash +
                "\n\nNow close the native project, reopen the exact same saved file, and reconnect NextAI before verifying.",
                "NextAI persistence baseline captured",
                MessageBoxButton.OK, MessageBoxImage.Information);
        }
        catch (Exception ex)
        {
            HostState.Text = hostId.ToUpperInvariant() + " · baseline capture blocked";
            HostState.ToolTip = ex.Message;
            MessageBox.Show(this, ex.Message, "Native geometry baseline not captured",
                MessageBoxButton.OK, MessageBoxImage.Warning);
        }
    }

    private void VerifyGeometryReopen_Click(object sender, RoutedEventArgs e)
    {
        string? hostId = SelectedHostId();
        if (string.IsNullOrWhiteSpace(hostId)) return;
        MessageBoxResult reopened = MessageBox.Show(
            this,
            "Have you saved the project, closed it in " + hostId.ToUpperInvariant() +
            ", and reopened the exact same native project file?\n\n" +
            "This check compares the reopened native object IDs and geometry to the saved baseline. " +
            "It does not assume that a successful in-session create receipt proves persistence.",
            "Verify native geometry after close and reopen",
            MessageBoxButton.YesNo, MessageBoxImage.Question, MessageBoxResult.No);
        if (reopened != MessageBoxResult.Yes) return;

        try
        {
            using JsonDocument? status = HostHandoffStore.ReadConnectorStatus(hostId, maxAgeSeconds: 30);
            if (status is null)
                throw new InvalidOperationException("The selected native host is disconnected or its heartbeat is stale. Reconnect the native project first.");
            using JsonDocument? snapshot = NativeGeometrySnapshotStore.Read(hostId, maxAgeSeconds: 15);
            if (snapshot is null)
                throw new InvalidOperationException("The reopened native host has not published a fresh geometry snapshot yet.");
            string statusDocument = ReadString(status.RootElement, "document_id", "");
            string snapshotDocument = ReadString(snapshot.RootElement, "document_id", "");
            if (!string.Equals(statusDocument, snapshotDocument, StringComparison.Ordinal))
                throw new InvalidOperationException("The current host heartbeat and reopened geometry snapshot refer to different documents.");

            PersistenceComparison result =
                NativeGeometryPersistenceAcceptance.VerifyReopened(hostId, snapshot.RootElement);
            string receiptPath = System.IO.Path.Combine(
                HostHandoffStore.RootDirectory, "persistence", hostId + ".verification.json");
            HostState.Text = hostId.ToUpperInvariant() + (result.Passed
                ? " · geometry persistence PASS"
                : " · geometry persistence FAIL");
            HostState.ToolTip = "Baseline objects: " + result.BaselineObjectCount.ToString(CultureInfo.InvariantCulture) +
                Environment.NewLine + "Reopened objects: " + result.ReopenedObjectCount.ToString(CultureInfo.InvariantCulture) +
                Environment.NewLine + "Geometry hash match: " + result.GeometryMatches +
                Environment.NewLine + "Missing native IDs: " + result.MissingNativeObjectIds.Length.ToString(CultureInfo.InvariantCulture) +
                Environment.NewLine + "Added native IDs: " + result.AddedNativeObjectIds.Length.ToString(CultureInfo.InvariantCulture) +
                Environment.NewLine + "Receipt: " + receiptPath;

            string details = "Baseline objects: " + result.BaselineObjectCount.ToString(CultureInfo.InvariantCulture) +
                "\nReopened objects: " + result.ReopenedObjectCount.ToString(CultureInfo.InvariantCulture) +
                "\nGeometry SHA-256 match: " + result.GeometryMatches +
                "\nMissing native IDs: " + (result.MissingNativeObjectIds.Length == 0
                    ? "none" : string.Join(", ", result.MissingNativeObjectIds.Take(20))) +
                "\nAdded native IDs: " + (result.AddedNativeObjectIds.Length == 0
                    ? "none" : string.Join(", ", result.AddedNativeObjectIds.Take(20))) +
                "\n\nReceipt: " + receiptPath;
            MessageBox.Show(this,
                result.Passed
                    ? "Native geometry persistence passed for " + hostId.ToUpperInvariant() + ".\n\n" + details
                    : "Native geometry persistence did not pass for " + hostId.ToUpperInvariant() + ".\n\n" + details,
                result.Passed ? "Native geometry persistence PASS" : "Native geometry persistence FAIL",
                MessageBoxButton.OK,
                result.Passed ? MessageBoxImage.Information : MessageBoxImage.Warning);
        }
        catch (Exception ex)
        {
            HostState.Text = hostId.ToUpperInvariant() + " · reopen verification blocked";
            HostState.ToolTip = ex.Message;
            MessageBox.Show(this, ex.Message, "Native geometry persistence not verified",
                MessageBoxButton.OK, MessageBoxImage.Warning);
        }
    }

    private async void VerifyBIMCraftReopen_Click(object sender, RoutedEventArgs e)
    {
        BIMCraftMcpService? service = _bimCraft;
        if (SelectedHostId() != "bimcraft" || service is null || !service.IsConnected)
        {
            MessageBox.Show(this, "Connect NextAI to the active BIMCraft project first.",
                "BIMCraft acceptance", MessageBoxButton.OK, MessageBoxImage.Information);
            return;
        }
        MessageBoxResult confirmation = MessageBox.Show(
            this,
            "Have you saved the BIMCraft project after the native create/edit/undo test, closed that project, and reopened the exact same project in BIMCraft?\n\n" +
            "NextAI will now inspect the currently open model, compare it with the recorded pre-edit state restored by BIMCraft's native undo, and hash the active BIMC project file.",
            "Verify BIMCraft close/reopen acceptance",
            MessageBoxButton.YesNo,
            MessageBoxImage.Question);
        if (confirmation != MessageBoxResult.Yes) return;

        VerifyBIMCraftReopenButton.IsEnabled = false;
        try
        {
            string receipt = await Task.Run(() => service.VerifyNativeUndoAfterReopen());
            HostState.Text = "BIMCraft · native acceptance PASS";
            HostState.ToolTip = "Native create/edit/undo and close/reopen state verified. Receipt: " + receipt;
            MessageBox.Show(this,
                "BIMCraft native acceptance passed. The reopened model matches the exact state restored by native undo.\n\nReceipt: " + receipt,
                "BIMCraft acceptance PASS", MessageBoxButton.OK, MessageBoxImage.Information);
        }
        catch (Exception ex)
        {
            HostState.Text = "BIMCraft · reopen verification blocked";
            HostState.ToolTip = ex.Message;
            MessageBox.Show(this, ex.Message, "BIMCraft acceptance not passed",
                MessageBoxButton.OK, MessageBoxImage.Warning);
        }
        finally
        {
            VerifyBIMCraftReopenButton.IsEnabled = _bimCraft is { IsConnected: true } &&
                SelectedHostId() == "bimcraft";
        }
    }

    private string? SelectedHostId() => (HostSelector.SelectedItem as HostOption)?.Id;

    private async Task<bool> MonitorNativeActionReceiptAsync(string requestId, NextAIDesignerControl control, string hostName)
    {
        // Poll only the local per-user receipt file. A timeout is reported as pending,
        // never as success or failure, because the desktop host may still be processing.
        for (int attempt = 0; attempt < 240; attempt++)
        {
            await Task.Delay(500);
            using JsonDocument? receipt = HostHandoffStore.ReadNativeActionResult(requestId);
            if (receipt is null) continue;
            if (!receipt.RootElement.TryGetProperty("result", out JsonElement result))
            {
                control.ReportProgress(hostName + " returned a malformed native action receipt. Check the local NextAI handoff log.");
                return false;
            }
            string status = ReadString(result, "status", "unknown");
            string toolId = ReadString(result, "tool_id", "native tool");
            string operation = ReadString(result, "native_operation", "");
            if (status == "succeeded" && result.TryGetProperty("verified", out JsonElement verified) &&
                verified.ValueKind == JsonValueKind.True)
            {
                string[] ids = result.TryGetProperty("native_object_ids", out JsonElement objectIds) &&
                    objectIds.ValueKind == JsonValueKind.Array
                    ? objectIds.EnumerateArray().Select(item => item.ToString()).ToArray()
                    : Array.Empty<string>();
                control.ReportProgress(hostName + " executed and verified " + toolId +
                    " (request " + requestId + "). Native object IDs: " +
                    (ids.Length == 0 ? "(read-only operation)" : string.Join(", ", ids)) +
                    ". To undo this supported operation, refer to request ID " + requestId +
                    ". " + operation);
                HostState.Text = hostName + " · native action verified";
                RefreshHost();
                return true;
            }
            else
            {
                string error = ReadString(result, "error", "The host did not verify the requested operation.");
                control.ReportProgress(hostName + " did not complete a verified native operation: " + error);
                HostState.Text = hostName + " · native action failed";
                RefreshHost();
                return false;
            }
        }
        control.ReportProgress(hostName + " has not returned a native execution receipt yet. The action remains pending; no completion is being claimed.");
        return false;
    }

    private async Task ExecuteNativeActionSequenceAsync(
        HostOption activeHost, NextAIDesignerControl control, string actionsJson,
        string? mcpSequenceRequestId = null)
    {
        _nativeSequenceExecuting = true;
        int completedActions = 0;
        try
        {
            using JsonDocument sequence = JsonDocument.Parse(actionsJson);
            JsonElement actions = sequence.RootElement;
            if (actions.ValueKind != JsonValueKind.Array ||
                actions.GetArrayLength() is < 1 or > 256)
                throw new InvalidDataException("A native drawing sequence must contain 1–256 ordered steps.");

            using JsonDocument? initialStatus = HostHandoffStore.ReadConnectorStatus(
                activeHost.Id, maxAgeSeconds: 30);
            if (initialStatus is null)
                throw new InvalidOperationException("The selected native host is disconnected or its heartbeat is stale.");

            JsonElement initial = initialStatus.RootElement;
            string version = ReadString(initial, "application_version", "");
            string documentId = ReadString(initial, "document_id", "");
            string sessionId = ReadString(initial, "session_id", "");
            if (string.IsNullOrWhiteSpace(version) ||
                string.IsNullOrWhiteSpace(documentId) ||
                string.IsNullOrWhiteSpace(sessionId))
                throw new InvalidOperationException("The selected native host has no complete live version/document/session identity.");

            JsonElement ResolveAndValidate(
                JsonElement connectorStatus, string toolId, string schemaHash, JsonElement arguments)
            {
                if (!toolId.StartsWith(activeHost.Id + ".", StringComparison.Ordinal) ||
                    !System.Text.RegularExpressions.Regex.IsMatch(schemaHash, "^[0-9a-fA-F]{64}$"))
                    throw new InvalidOperationException("A drawing sequence step has an invalid host-scoped tool ID or schema hash.");
                if (!connectorStatus.TryGetProperty("available_native_tools", out JsonElement liveTools) ||
                    liveTools.ValueKind != JsonValueKind.Array)
                    throw new InvalidOperationException("The active native host did not publish its live tool catalogue.");
                foreach (JsonElement tool in liveTools.EnumerateArray())
                {
                    if (ReadString(tool, "tool_id", "") != toolId) continue;
                    if (ReadString(tool, "host", "") != activeHost.Id ||
                        ReadString(tool, "schema_sha256", "") != schemaHash ||
                        !tool.TryGetProperty("schema", out JsonElement schema) ||
                        schema.ValueKind != JsonValueKind.Object)
                        throw new InvalidOperationException("A drawing sequence step no longer matches the exact live host schema hash.");
                    HostHandoffStore.ValidateNativeToolArguments(arguments, schema);
                    return tool;
                }
                throw new InvalidOperationException("The active host no longer advertises native tool " + toolId + ".");
            }

            var prepared = new List<(string ToolId, string SchemaHash, string ArgumentsJson,
                string IdempotencyKey, string Summary)>();
            var uniqueKeys = new HashSet<string>(StringComparer.Ordinal);
            foreach (JsonElement action in actions.EnumerateArray())
            {
                if (action.ValueKind != JsonValueKind.Object ||
                    !action.TryGetProperty("arguments", out JsonElement arguments) ||
                    arguments.ValueKind != JsonValueKind.Object)
                    throw new InvalidDataException("Every drawing sequence step requires an object of typed native arguments.");
                string toolId = ReadString(action, "tool_id", "");
                string schemaHash = ReadString(action, "schema_hash", "");
                string idempotencyKey = ReadString(action, "idempotency_key", "");
                string summary = ReadString(action, "summary", "Native drawing operation.");
                if (!System.Text.RegularExpressions.Regex.IsMatch(idempotencyKey, "^[0-9a-fA-F]{32}$") ||
                    !uniqueKeys.Add(idempotencyKey))
                    throw new InvalidDataException("Every native drawing sequence step must have a unique 32-character idempotency key.");
                ResolveAndValidate(initial, toolId, schemaHash, arguments);
                prepared.Add((toolId, schemaHash, arguments.GetRawText(), idempotencyKey, summary));
            }

            control.ReportProgress("All " + prepared.Count +
                " sequence steps passed the live host/schema preflight. Starting sequential native execution.");
            for (int index = 0; index < prepared.Count; index++)
            {
                using JsonDocument? currentStatus = HostHandoffStore.ReadConnectorStatus(
                    activeHost.Id, maxAgeSeconds: 30);
                if (currentStatus is null)
                    throw new InvalidOperationException("The native host disconnected before step " +
                        (index + 1).ToString(CultureInfo.InvariantCulture) + ".");
                JsonElement current = currentStatus.RootElement;
                if (!string.Equals(SelectedHostId(), activeHost.Id, StringComparison.Ordinal))
                    throw new InvalidOperationException("The selected host changed during the sequence. Remaining steps were not queued.");
                if (ReadString(current, "application_version", "") != version ||
                    ReadString(current, "document_id", "") != documentId ||
                    ReadString(current, "session_id", "") != sessionId)
                    throw new InvalidOperationException("The active host version, document or session changed during the sequence. Remaining steps were not queued.");

                var step = prepared[index];
                using JsonDocument arguments = JsonDocument.Parse(step.ArgumentsJson);
                ResolveAndValidate(current, step.ToolId, step.SchemaHash, arguments.RootElement);
                string requestId = HostHandoffStore.PublishApprovedNativeAction(
                    activeHost.Id, version, documentId, step.ToolId, step.SchemaHash,
                    step.ArgumentsJson, step.IdempotencyKey);
                control.ReportProgress("Executing native drawing step " +
                    (index + 1).ToString(CultureInfo.InvariantCulture) + " of " +
                    prepared.Count.ToString(CultureInfo.InvariantCulture) + ": " +
                    step.ToolId + " — " + step.Summary + ". Awaiting verified receipt.");
                bool verified = await MonitorNativeActionReceiptAsync(requestId, control, activeHost.Name);
                if (!verified)
                {
                    string failureMessage = "Drawing sequence stopped after step " +
                        (index + 1).ToString(CultureInfo.InvariantCulture) +
                        ". Remaining operations were not queued; review the last native receipt before continuing.";
                    control.ReportProgress(failureMessage);
                    if (mcpSequenceRequestId is not null)
                        McpApprovalBridge.CompleteApprovedSequence(
                            mcpSequenceRequestId, "failed", failureMessage, completedActions);
                    return;
                }
                completedActions++;
                if (index + 1 < prepared.Count)
                    control.ReportProgress("Step " + (index + 1).ToString(CultureInfo.InvariantCulture) +
                        " verified. Revalidating the active document before the next native operation.");
            }

            string successMessage = "Complete: all " + prepared.Count +
                " native drawing operations returned successful verified receipts.";
            control.ReportProgress(successMessage);
            HostState.Text = activeHost.Name + " · drawing sequence verified";
            if (mcpSequenceRequestId is not null)
                McpApprovalBridge.CompleteApprovedSequence(
                    mcpSequenceRequestId, "succeeded", successMessage, completedActions);
        }
        catch (Exception ex)
        {
            string failureMessage = "Native drawing sequence stopped safely: " + ex.Message;
            control.ReportProgress(failureMessage);
            HostState.Text = activeHost.Name + " · drawing sequence blocked";
            if (mcpSequenceRequestId is not null)
            {
                try
                {
                    McpApprovalBridge.CompleteApprovedSequence(
                        mcpSequenceRequestId, "blocked", failureMessage, completedActions);
                }
                catch { }
            }
        }
        finally
        {
            _nativeSequenceExecuting = false;
            RefreshHost();
        }
    }

    private void BuildAssistant()
    {
        if (HostSelector.SelectedItem is not HostOption host) return;
        string ProjectContext() =>
            "Selected host: " + host.Name + ". Its active document remains the source of truth.";
        string QuestionContext(string question) =>
            BuildLiveHostQuestionContext(host.Id, host.Name, question);

        if (_assistant is not null)
        {
            _assistant.SwitchHost(host.Id, "detected by native connector", ProjectContext, QuestionContext);
            return;
        }

        var control = new NextAIDesignerControl(
            host.Id,
            "detected by native connector",
            ProjectContext,
            QuestionContext);
        control.PlanApproved += (_, args) =>
        {
            HostOption activeHost = HostSelector.SelectedItem as HostOption ?? host;
            try
            {
                using JsonDocument? liveStatus = HostHandoffStore.ReadConnectorStatus(activeHost.Id, maxAgeSeconds: 30);
                if (liveStatus is null)
                    throw new InvalidOperationException("The selected native host is not connected or its heartbeat is stale.");
                JsonElement status = liveStatus.RootElement;
                string version = ReadString(status, "application_version", "");
                string documentId = ReadString(status, "document_id", "");
                if (string.IsNullOrWhiteSpace(version) || string.IsNullOrWhiteSpace(documentId))
                    throw new InvalidOperationException("The active native project/document is not available. Open it and refresh the host context.");
                if (!status.TryGetProperty("available_native_tools", out JsonElement tools) ||
                    tools.ValueKind != JsonValueKind.Array)
                    throw new InvalidOperationException("The connected host did not publish its live executable tool registry.");
                string toolId = activeHost.Id + ".create_floor_plan";
                JsonElement selectedTool = default;
                foreach (JsonElement tool in tools.EnumerateArray())
                    if (ReadString(tool, "tool_id", "") == toolId)
                    {
                        selectedTool = tool;
                        break;
                    }
                if (selectedTool.ValueKind != JsonValueKind.Object)
                    throw new InvalidOperationException(
                        activeHost.Name + " has not advertised the typed floor-plan builder in its live capabilities. " +
                        "The plan was not sent through an untyped fallback queue.");
                string schemaHash = ReadString(selectedTool, "schema_sha256", "");
                string argumentsJson = JsonSerializer.Serialize(new { floor_plan_json = args.FloorPlanJson });
                string id = HostHandoffStore.PublishApprovedNativeAction(
                    activeHost.Id, version, documentId, toolId, schemaHash, argumentsJson, args.IdempotencyKey);
                control.ReportProgress("Approved native floor plan queued for " + activeHost.Name +
                    " (request " + id[..8] + "). Waiting for its native object receipt and verification.");
                HostState.Text = "Queued · native floor plan";
                _ = MonitorNativeActionReceiptAsync(id, control, activeHost.Name);
            }
            catch (Exception ex)
            {
                control.ReportProgress("Could not queue native floor plan: " + ex.Message);
                MessageBox.Show(this, ex.Message, "NextAI native handoff failed", MessageBoxButton.OK, MessageBoxImage.Warning);
            }
        };
        control.NativeActionApproved += (_, args) =>
        {
            HostOption activeHost = HostSelector.SelectedItem as HostOption ?? host;
            try
            {
                using JsonDocument? liveStatus = HostHandoffStore.ReadConnectorStatus(activeHost.Id, maxAgeSeconds: 30);
                if (liveStatus is null)
                    throw new InvalidOperationException("The native host is not connected or its heartbeat is stale. Reconnect before approval.");
                JsonElement status = liveStatus.RootElement;
                string version = ReadString(status, "application_version", "");
                string documentId = ReadString(status, "document_id", "");
                if (string.IsNullOrWhiteSpace(version) || string.IsNullOrWhiteSpace(documentId))
                    throw new InvalidOperationException("The active native document/version is not available. Open a project and refresh the host context.");
                string id = HostHandoffStore.PublishApprovedNativeAction(
                    activeHost.Id, version, documentId, args.ToolId, args.SchemaHash, args.ArgumentsJson, args.IdempotencyKey);
                control.ReportProgress("Approved native operation queued for " + activeHost.Name +
                    " (request " + id[..8] + "). Waiting for the application's execution and verification receipt.");
                HostState.Text = "Queued · native operation";
                _ = MonitorNativeActionReceiptAsync(id, control, activeHost.Name);
            }
            catch (Exception ex)
            {
                control.ReportProgress("Could not queue native operation: " + ex.Message);
                MessageBox.Show(this, ex.Message, "NextAI native action failed", MessageBoxButton.OK, MessageBoxImage.Warning);
            }
        };
        control.NativeActionSequenceApproved += (_, args) =>
        {
            HostOption activeHost = HostSelector.SelectedItem as HostOption ?? host;
            _ = ExecuteNativeActionSequenceAsync(activeHost, control, args.ActionsJson);
        };
        _assistant = control;
        AssistantSurface.Content = control;
        if (_externalReasoningMode)
            control.SetReasoningProvider(new OpenAiCompatibleReasoningProvider());
        else
            control.SetReasoningProvider(new LocalNextAIReasoningProvider());
        if (!string.IsNullOrWhiteSpace(_pendingPalettePrompt))
        {
            control.SetPromptText(_pendingPalettePrompt);
            _pendingPalettePrompt = null;
        }
    }

    private async void AllHostTools_Click(object sender, RoutedEventArgs e)
    {
        try
        {
            // Discover BIMCraft independently of the selected CAD/BIM panel. Its
            // MCP tools should remain visible beside the other connected hosts.
            if (_bimCraft is not { IsConnected: true } &&
                !_bimCraftStarting &&
                IsBimCraftProcessRunning())
            {
                _bimCraftStarting = true;
                try
                {
                    var service = new BIMCraftMcpService();
                    await Task.Run(service.Start);
                    _bimCraft = service;
                }
                finally
                {
                    _bimCraftStarting = false;
                }
            }

            var contexts = new List<JsonElement>();
            foreach (HostOption host in HostSelector.Items.OfType<HostOption>())
            {
                using JsonDocument context = JsonDocument.Parse(
                    BuildLiveHostQuestionContext(host.Id, host.Name, "__NEXTAI_NATIVE_PALETTE__"));
                contexts.Add(context.RootElement.Clone());
            }

            string combined = JsonSerializer.Serialize(new { host_contexts = contexts });
            var palette = new NativeToolPaletteWindow(
                "workspace",
                "All four native hosts",
                combined,
                (hostId, prompt) => SelectHostAndSetPrompt(hostId, prompt));
            palette.Owner = this;
            palette.ShowDialog();
        }
        catch (Exception ex)
        {
            MessageBox.Show(this,
                "The connected host catalogues could not be combined. No native command was invoked.\n\n" + ex.Message,
                "NextAI native tool palette",
                MessageBoxButton.OK,
                MessageBoxImage.Warning);
        }
    }

    private void SelectHostAndSetPrompt(string hostId, string prompt)
    {
        HostOption? option = HostSelector.Items.OfType<HostOption>()
            .FirstOrDefault(item => string.Equals(item.Id, hostId, StringComparison.Ordinal));
        if (option is null)
        {
            MessageBox.Show(this, "The selected host is not part of this NextAI installation: " + hostId,
                "NextAI", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }

        if (string.Equals(SelectedHostId(), hostId, StringComparison.Ordinal))
        {
            _assistant?.SetPromptText(prompt);
            return;
        }

        // BuildAssistant runs synchronously when the host selector changes and
        // consumes this queued prompt before the host-specific assistant is shown.
        _pendingPalettePrompt = prompt;
        HostSelector.SelectedItem = option;
    }

    private string BuildLiveHostQuestionContext(string hostId, string hostName, string question)
    {
        bool fullPalette = string.Equals(question, "__NEXTAI_NATIVE_PALETTE__", StringComparison.Ordinal);
        JsonElement? catalog = null;
        JsonElement? availableNativeTools = null;
        string documentId = "";
        string sessionId = "";
        string version = "not connected";
        string product = hostName;
        string adapter = "";
        string captureStatus = "not_available";

        if (hostId == "bimcraft" && _bimCraft is { IsConnected: true })
        {
            using JsonDocument live = JsonDocument.Parse(JsonSerializer.Serialize(_bimCraft.CaptureNativeUiCatalog()));
            catalog = live.RootElement.Clone();
            version = _bimCraft.ServerVersion;
            captureStatus = ReadString(live.RootElement, "capture_status", "captured_from_live_bimcraft_mcp");
            documentId = ReadString(live.RootElement, "document_id", "");
            sessionId = ReadString(live.RootElement, "session_id", "");
            if (live.RootElement.TryGetProperty("available_native_tools", out JsonElement tools) &&
                tools.ValueKind == JsonValueKind.Array)
                availableNativeTools = tools.Clone();
        }
        else
        {
            using JsonDocument? status = HostHandoffStore.ReadConnectorStatus(hostId, maxAgeSeconds: 30);
            if (status is not null)
            {
                JsonElement root = status.RootElement;
                product = ReadString(root, "product_name", hostName);
                version = ReadString(root, "application_version", "unknown");
                adapter = ReadString(root, "adapter_id", "");
                documentId = ReadString(root, "document_id", "");
                sessionId = ReadString(root, "session_id", "");
                if (root.TryGetProperty("available_native_tools", out JsonElement tools) &&
                    tools.ValueKind == JsonValueKind.Array)
                    availableNativeTools = tools.Clone();
                if (root.TryGetProperty("native_ui_catalog", out JsonElement observed) &&
                    observed.ValueKind == JsonValueKind.Object)
                {
                    catalog = observed.Clone();
                    captureStatus = ReadString(observed, "capture_status", "captured");
                }
            }
        }

        if (catalog is null)
        {
            return JsonSerializer.Serialize(new
            {
                host_id = hostId,
                product,
                application_version = version,
                adapter,
                connection = "not_connected_or_no_recent_native_heartbeat",
                capture_status = captureStatus,
                document_id = documentId,
                session_id = sessionId,
                available_native_tools = availableNativeTools.HasValue ? (object)availableNativeTools.Value : Array.Empty<object>(),
                native_ui_catalog = (object?)null,
                instruction = "Do not infer available commands from a product version or generic CAD knowledge. Ask the native connector to reconnect before relying on an unobserved UI surface."
            });
        }

        JsonElement ui = catalog.Value;
        var controls = new List<Dictionary<string, object?>>();
        var commandNames = new List<string>();
        int sourceControlCount = 0;
        int sourceCommandCount = 0;
        if (ui.TryGetProperty("tabs", out JsonElement tabs) && tabs.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement tab in tabs.EnumerateArray())
            {
                string tabName = ReadString(tab, "title", ReadString(tab, "id", "Ribbon"));
                if (!tab.TryGetProperty("panels", out JsonElement panels) || panels.ValueKind != JsonValueKind.Array)
                    continue;
                foreach (JsonElement panel in panels.EnumerateArray())
                {
                    string panelName = ReadString(panel, "title", ReadString(panel, "id", "Panel"));
                    if (panel.TryGetProperty("items", out JsonElement items) && items.ValueKind == JsonValueKind.Array)
                    {
                        foreach (JsonElement item in items.EnumerateArray())
                            AddObservedControl(item, tabName, panelName, controls, ref sourceControlCount, 0);
                    }
                }
            }
        }
        if (ui.TryGetProperty("toolbars", out JsonElement toolbars) && toolbars.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement toolbar in toolbars.EnumerateArray())
            {
                string toolbarName = ReadString(toolbar, "title", ReadString(toolbar, "object_name", "Toolbar"));
                if (toolbar.TryGetProperty("actions", out JsonElement actions) && actions.ValueKind == JsonValueKind.Array)
                {
                    foreach (JsonElement action in actions.EnumerateArray())
                        AddObservedControl(action, ReadString(ui, "active_workbench", "FreeCAD"), toolbarName, controls, ref sourceControlCount, 0);
                }
            }
        }

        if (ui.TryGetProperty("registered_commands", out JsonElement registered) && registered.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement command in registered.EnumerateArray())
            {
                if (command.ValueKind != JsonValueKind.String) continue;
                string name = command.GetString() ?? "";
                if (name.Length > 0) commandNames.Add(name);
            }
        }
        sourceCommandCount = ReadInt(ui, "registered_command_count", commandNames.Count);

        var commandMetadata = new Dictionary<string, object?>();
        if (ui.TryGetProperty("registered_command_metadata", out JsonElement metadata) &&
            metadata.ValueKind == JsonValueKind.Object)
        {
            foreach (JsonProperty property in metadata.EnumerateObject().Take(200))
            {
                commandMetadata[property.Name] = property.Value.Clone();
            }
        }

        var mcpTools = new List<JsonElement>();
        if (ui.TryGetProperty("mcp_tools", out JsonElement toolSchemas) && toolSchemas.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement tool in toolSchemas.EnumerateArray().Take(fullPalette ? 300 : 80))
                mcpTools.Add(tool.Clone());
        }
        JsonElement nativeCommandCatalog = default;
        string[] tokens = Regex.Matches((question ?? "") + " " +
            "create draw redraw draft modify edit wall line arc polyline rectangle room door window floor stair roof level grid family dimension layer trim offset move copy mirror extrude sketch pad pocket duct pipe beam column save undo",
            "[a-zA-Z][a-zA-Z0-9_+-]{1,}")
            .Select(match => match.Value.ToLowerInvariant())
            .Distinct()
            .ToArray();

        if (ui.TryGetProperty("native_command_catalog", out JsonElement commandCatalog))
            nativeCommandCatalog = SelectNativeCommands(commandCatalog, tokens, fullPalette ? 600 : 90);


        var rankedControls = fullPalette
            ? controls.Take(2500).ToArray()
            : controls
                .Select(item => new
                {
                    Item = item,
                    Score = ScoreUiItem(item, tokens),
                    Priority = IsTruthy(item, "is_visible") && IsTruthy(item, "is_enabled") ? 1 : 0
                })
                .OrderByDescending(item => item.Score)
                .ThenByDescending(item => item.Priority)
                .ThenBy(item => Convert.ToString(item.Item.GetValueOrDefault("surface"), System.Globalization.CultureInfo.InvariantCulture), StringComparer.Ordinal)
                .Take(140)
                .Select(item => item.Item)
                .ToArray();

        var rankedCommands = fullPalette
            ? commandNames.Take(600).ToArray()
            : commandNames
                .Select(name => new { Name = name, Score = ScoreText(name, tokens) })
                .OrderByDescending(item => item.Score)
                .ThenBy(item => item.Name, StringComparer.Ordinal)
                .Take(140)
                .Select(item => item.Name)
                .ToArray();

        object compactCatalog = new
        {
            schema_version = ReadString(ui, "schema_version", "1.0.0"),
            host_id = hostId,
            product,
            application_version = version,
            capture_status = captureStatus,
            catalogue_sha256 = ReadString(ui, "catalogue_sha256", ""),
            read_only = ReadBool(ui, "read_only", true),
            actions_invoked = ReadBool(ui, "actions_invoked", false),
            available = ReadBool(ui, "available", true),
            observed_control_count = sourceControlCount,
            selected_control_count = rankedControls.Length,
            registered_command_count = sourceCommandCount,
            selected_registered_commands = rankedCommands,
            command_metadata = commandMetadata,
            observed_controls = rankedControls,
            mcp_tools = mcpTools,
            document_id = documentId,
            session_id = sessionId,
            available_native_tools = availableNativeTools.HasValue ? (object)availableNativeTools.Value : Array.Empty<object>(),
            recent_native_action_receipts = HostHandoffStore.ReadRecentNativeActionReceipts(hostId, documentId),
            native_command_catalog = nativeCommandCatalog.ValueKind == JsonValueKind.Undefined
                ? (object?)null : nativeCommandCatalog,
            instruction = "This is a read-only observation of the actual live host UI. It is not an executable command permission. Match model changes to the host's exact typed API/tool schema and user-approval path."
        };

        return JsonSerializer.Serialize(new
        {
            host_id = hostId,
            product,
            application_version = version,
            adapter,
            connection = "connected",
            document_id = documentId,
            session_id = sessionId,
            available_native_tools = availableNativeTools.HasValue ? (object)availableNativeTools.Value : Array.Empty<object>(),
            recent_native_action_receipts = HostHandoffStore.ReadRecentNativeActionReceipts(hostId, documentId),
            native_ui_catalog = compactCatalog
        });
    }

    private static JsonElement SelectNativeCommands(
        JsonElement catalogue,
        IReadOnlyCollection<string> tokens,
        int maximum)
    {
        var records = new List<(JsonElement Value, string Id, int Score)>();
        CollectNativeCommandRecords(catalogue, tokens, records, 0);
        var selected = records
            .GroupBy(item => item.Id, StringComparer.Ordinal)
            .Select(group => group.OrderByDescending(item => item.Score).First())
            .OrderByDescending(item => item.Score)
            .ThenBy(item => item.Id, StringComparer.Ordinal)
            .Take(Math.Clamp(maximum, 1, 600))
            .Select(item => item.Value)
            .ToArray();
        return JsonSerializer.SerializeToElement(selected);
    }

    private static void CollectNativeCommandRecords(
        JsonElement value,
        IReadOnlyCollection<string> tokens,
        List<(JsonElement Value, string Id, int Score)> records,
        int depth)
    {
        if (depth > 8 || records.Count >= 1500) return;
        if (value.ValueKind == JsonValueKind.Object)
        {
            string id = ReadString(value, "id", "");
            bool hasSchema = value.TryGetProperty("parameters", out _) ||
                value.TryGetProperty("params", out _) ||
                value.TryGetProperty("inputSchema", out _) ||
                value.TryGetProperty("params_doc", out _);
            if (id.Length > 0 && hasSchema)
            {
                string description = ReadString(value, "description",
                    ReadString(value, "label", ReadString(value, "name", "")));
                records.Add((value.Clone(), id, ScoreText(id + " " + description, tokens)));
            }
            foreach (JsonProperty property in value.EnumerateObject())
                CollectNativeCommandRecords(property.Value, tokens, records, depth + 1);
        }
        else if (value.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement item in value.EnumerateArray())
                CollectNativeCommandRecords(item, tokens, records, depth + 1);
        }
    }

    private static void AddObservedControl(
        JsonElement item,
        string surface,
        string panel,
        List<Dictionary<string, object?>> destination,
        ref int sourceCount,
        int depth)
    {
        if (depth > 4 || destination.Count >= 2500 || item.ValueKind != JsonValueKind.Object)
            return;
        string id = ReadString(item, "id", ReadString(item, "object_name", ""));
        string text = ReadString(item, "text", "");
        string tooltip = ReadString(item, "tooltip", ReadString(item, "toolTip", ""));
        string command = ReadString(item, "command_parameter",
            ReadString(item, "command_data", ReadString(item, "command", "")));
        if (id.Length > 0 || text.Length > 0 || tooltip.Length > 0 || command.Length > 0)
        {
            sourceCount++;
            destination.Add(new Dictionary<string, object?>(StringComparer.Ordinal)
            {
                ["surface"] = surface,
                ["panel"] = panel,
                ["id"] = id,
                ["text"] = text,
                ["tooltip"] = tooltip,
                ["command"] = command,
                ["shortcut"] = ReadString(item, "shortcut", ""),
                ["is_visible"] = ReadBool(item, "is_visible", false),
                ["is_enabled"] = ReadBool(item, "is_enabled", false),
                ["runtime_type"] = ReadString(item, "runtime_type", "")
            });
        }
        if (item.TryGetProperty("children", out JsonElement children) && children.ValueKind == JsonValueKind.Array)
            foreach (JsonElement child in children.EnumerateArray())
                AddObservedControl(child, surface, panel + " / " + (text.Length > 0 ? text : id), destination, ref sourceCount, depth + 1);
    }

    private static int ScoreUiItem(IReadOnlyDictionary<string, object?> item, IReadOnlyCollection<string> tokens)
    {
        string text = string.Join(" ", new[]
        {
            Convert.ToString(item.GetValueOrDefault("surface"), System.Globalization.CultureInfo.InvariantCulture),
            Convert.ToString(item.GetValueOrDefault("panel"), System.Globalization.CultureInfo.InvariantCulture),
            Convert.ToString(item.GetValueOrDefault("id"), System.Globalization.CultureInfo.InvariantCulture),
            Convert.ToString(item.GetValueOrDefault("text"), System.Globalization.CultureInfo.InvariantCulture),
            Convert.ToString(item.GetValueOrDefault("tooltip"), System.Globalization.CultureInfo.InvariantCulture),
            Convert.ToString(item.GetValueOrDefault("command"), System.Globalization.CultureInfo.InvariantCulture)
        });
        return ScoreText(text, tokens);
    }

    private static int ScoreText(string text, IReadOnlyCollection<string> tokens)
    {
        string value = (text ?? "").ToLowerInvariant();
        int score = 0;
        foreach (string token in tokens)
        {
            if (token.Length > 2 && value.Contains(token, StringComparison.Ordinal))
                score += token.Length > 7 ? 3 : 1;
        }
        return score;
    }

    private static bool IsTruthy(IReadOnlyDictionary<string, object?> item, string key)
        => item.TryGetValue(key, out object? value) && value is true;

    private static string ReadString(JsonElement element, string name, string fallback)
    {
        if (element.ValueKind == JsonValueKind.Object && element.TryGetProperty(name, out JsonElement value) &&
            value.ValueKind == JsonValueKind.String)
            return value.GetString() ?? fallback;
        return fallback;
    }

    private static int ReadInt(JsonElement element, string name, int fallback)
    {
        if (element.ValueKind == JsonValueKind.Object && element.TryGetProperty(name, out JsonElement value) &&
            value.ValueKind == JsonValueKind.Number && value.TryGetInt32(out int parsed))
            return parsed;
        return fallback;
    }

    private static bool ReadBool(JsonElement element, string name, bool fallback)
    {
        if (element.ValueKind == JsonValueKind.Object && element.TryGetProperty(name, out JsonElement value))
        {
            if (value.ValueKind == JsonValueKind.True) return true;
            if (value.ValueKind == JsonValueKind.False) return false;
        }
        return fallback;
    }

    private static UIElement ExternalReasoningCard()
    {
        var panel = new StackPanel { Margin = new Thickness(18) };
        panel.Children.Add(new TextBlock
        {
            Text = "External reasoning mode",
            FontSize = 18,
            FontWeight = FontWeights.SemiBold,
            Foreground = Brushes.WhiteSmoke
        });
        panel.Children.Add(new TextBlock
        {
            Text = "The local NextAI model has not been started and is not required. Connect ChatGPT or another reasoning client to the local NextAI MCP server. Structural design requests stay in the standalone NextAI workspace. For architecture requests, NextAI discovers the selected host's exact native tools, validates the proposed plan and asks for approval here.",
            TextWrapping = TextWrapping.Wrap,
            Margin = new Thickness(0, 12, 0, 0),
            Foreground = new SolidColorBrush(Color.FromRgb(190, 205, 218))
        });
        panel.Children.Add(new TextBlock
        {
            Text = "In this release, only supported architectural operations are sent to AutoCAD, Revit, FreeCAD or BIMCraft. Structural member and reinforcement mutation is unavailable in those hosts; use the standalone NextAI workspace. A proposal is not a completed architectural drawing: wait for the host's verified receipt.",
            TextWrapping = TextWrapping.Wrap,
            Margin = new Thickness(0, 14, 0, 0),
            Foreground = new SolidColorBrush(Color.FromRgb(142, 164, 182))
        });
        return panel;
    }

    private static UIElement StatusCard(string message)
    {
        var panel = new StackPanel { Margin = new Thickness(18) };
        panel.Children.Add(new TextBlock { Text = "NextAI model runtime", FontSize = 18, FontWeight = FontWeights.SemiBold, Foreground = Brushes.DarkSlateGray });
        panel.Children.Add(new TextBlock { Text = message, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 12, 0, 0), Foreground = Brushes.DimGray });
        return panel;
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
        string script = System.IO.Path.Combine(AppContext.BaseDirectory, "Install-NextAI-Connectors.ps1");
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

    private void Window_Closing(object? sender, System.ComponentModel.CancelEventArgs e)
    {
        _timer.Stop();
        _bimCraft?.Dispose();
        _bimCraft = null;
        _runtime.Dispose();
    }


    private sealed record ViewportPoint(double X, double Y, double Z);
    private sealed record ViewportPath(IReadOnlyList<ViewportPoint> Points, bool Closed);
    private sealed record ViewportPrimitive(
        string NativeObjectId,
        string NativeType,
        string Label,
        bool IsBounds,
        bool IsPoint,
        List<ViewportPath> Paths);

    private string? _selectedNativeObjectId;
    private string? _selectedNativeHostId;
    private string? _selectedNativeDocumentId;
    private string? _selectedArchitecturalObjectId;
    private string? _selectedArchitecturalObjectType;
    private string? _selectedArchitecturalFingerprint;
    private bool _nativeViewportIsometric;
    private string _lastViewportRenderKey = string.Empty;
    private string _lastArchitectureRenderProbe = string.Empty;
    private double _nativeViewportYawRadians = -Math.PI / 4.0;
    private double _nativeViewportPitchRadians = Math.PI / 4.0;
    private double _nativeViewportZoom = 1.0;
    private double _nativeViewportPanX;
    private double _nativeViewportPanY;
    private bool _nativeViewportOrbitDragging;
    private bool _nativeViewportPanDragging;
    private Point _nativeViewportLastPointer;
    private long _lastViewportInteractionRenderTicks;

    private void NativeViewportSurface_LeftButtonDown(object sender, MouseButtonEventArgs e)
    {
        // A semantic object handles its own click. A click on the empty canvas
        // clears selection without touching the saved project revision.
        if (!ReferenceEquals(e.OriginalSource, NativeViewportSurface)) return;
        if (_selectedArchitecturalObjectId is null) return;
        _selectedArchitecturalObjectId = null;
        _selectedArchitecturalObjectType = null;
        _selectedArchitecturalFingerprint = null;
        _lastArchitectureRenderProbe = string.Empty;
        _lastViewportRenderKey = string.Empty;
        RefreshNativeViewport();
    }

    private void SelectArchitecturalWorkspaceObject(string objectId, string objectType, string modelFingerprint)
    {
        if (string.IsNullOrWhiteSpace(objectId) || string.IsNullOrWhiteSpace(objectType)) return;
        _selectedArchitecturalObjectId = objectId;
        _selectedArchitecturalObjectType = objectType;
        _selectedArchitecturalFingerprint = modelFingerprint;
        _lastArchitectureRenderProbe = string.Empty;
        _lastViewportRenderKey = string.Empty;
        RefreshNativeViewport();
    }

    private void NativeViewportSurface_SizeChanged(object sender, SizeChangedEventArgs e)
        => RefreshNativeViewport();

    private void NativeViewportSurface_RightButtonDown(object sender, MouseButtonEventArgs e)
    {
        if (e.ChangedButton != MouseButton.Right || !_nativeViewportIsometric) return;
        _nativeViewportOrbitDragging = true;
        _nativeViewportLastPointer = e.GetPosition(NativeViewportSurface);
        NativeViewportSurface.CaptureMouse();
        e.Handled = true;
    }

    private void NativeViewportSurface_RightButtonUp(object sender, MouseButtonEventArgs e)
    {
        if (e.ChangedButton != MouseButton.Right || !_nativeViewportOrbitDragging) return;
        _nativeViewportOrbitDragging = false;
        if (!_nativeViewportPanDragging) NativeViewportSurface.ReleaseMouseCapture();
        _lastViewportRenderKey = string.Empty;
        RefreshNativeViewport();
        e.Handled = true;
    }

    private void NativeViewportSurface_MiddleButtonDown(object sender, MouseButtonEventArgs e)
    {
        if (e.ChangedButton != MouseButton.Middle) return;
        _nativeViewportPanDragging = true;
        _nativeViewportLastPointer = e.GetPosition(NativeViewportSurface);
        NativeViewportSurface.CaptureMouse();
        e.Handled = true;
    }

    private void NativeViewportSurface_MiddleButtonUp(object sender, MouseButtonEventArgs e)
    {
        if (e.ChangedButton != MouseButton.Middle || !_nativeViewportPanDragging) return;
        _nativeViewportPanDragging = false;
        if (!_nativeViewportOrbitDragging) NativeViewportSurface.ReleaseMouseCapture();
        _lastViewportRenderKey = string.Empty;
        RefreshNativeViewport();
        e.Handled = true;
    }

    private void NativeViewportSurface_MouseMove(object sender, MouseEventArgs e)
    {
        if (!_nativeViewportOrbitDragging && !_nativeViewportPanDragging) return;
        Point current = e.GetPosition(NativeViewportSurface);
        Vector delta = current - _nativeViewportLastPointer;
        _nativeViewportLastPointer = current;

        if (_nativeViewportOrbitDragging && _nativeViewportIsometric)
        {
            _nativeViewportYawRadians += delta.X * 0.010;
            _nativeViewportPitchRadians = Math.Clamp(
                _nativeViewportPitchRadians + delta.Y * 0.008,
                0.12, 1.48);
        }
        if (_nativeViewportPanDragging)
        {
            _nativeViewportPanX += delta.X;
            _nativeViewportPanY += delta.Y;
        }

        long now = Environment.TickCount64;
        if (now - _lastViewportInteractionRenderTicks < 32) return;
        _lastViewportInteractionRenderTicks = now;
        _lastViewportRenderKey = string.Empty;
        RefreshNativeViewport();
    }

    private void NativeViewportSurface_MouseWheel(object sender, MouseWheelEventArgs e)
    {
        double factor = Math.Pow(1.0015, e.Delta);
        _nativeViewportZoom = Math.Clamp(_nativeViewportZoom * factor, 0.15, 12.0);
        _lastViewportRenderKey = string.Empty;
        RefreshNativeViewport();
        e.Handled = true;
    }

    private void NativeViewportSurface_LostMouseCapture(object sender, MouseEventArgs e)
    {
        // WPF can transfer capture when the pointer leaves the surface or a modal
        // control takes focus. Do not leave the viewport in a phantom drag state.
        _nativeViewportOrbitDragging = false;
        _nativeViewportPanDragging = false;
    }

    private void NativeViewportFit_Click(object sender, RoutedEventArgs e)
    {
        _nativeViewportYawRadians = -Math.PI / 4.0;
        _nativeViewportPitchRadians = Math.PI / 4.0;
        _nativeViewportZoom = 1.0;
        _nativeViewportPanX = 0;
        _nativeViewportPanY = 0;
        _lastViewportRenderKey = string.Empty;
        RefreshNativeViewport();
    }

    private void NativeViewportModeToggle_Checked(object sender, RoutedEventArgs e)
    {
        _nativeViewportIsometric = true;
        NativeViewportModeToggle.Content = "PLAN VIEW";
        RefreshNativeViewport();
    }

    private void NativeViewportModeToggle_Unchecked(object sender, RoutedEventArgs e)
    {
        _nativeViewportIsometric = false;
        NativeViewportModeToggle.Content = "3D VIEW";
        RefreshNativeViewport();
    }

    private static bool TryReadViewportPoint(JsonElement value, out ViewportPoint point)
    {
        point = new ViewportPoint(0, 0, 0);
        if (value.ValueKind != JsonValueKind.Array || value.GetArrayLength() < 2 || value.GetArrayLength() > 3)
            return false;
        double x = value[0].GetDouble();
        double y = value[1].GetDouble();
        double z = value.GetArrayLength() > 2 ? value[2].GetDouble() : 0;
        if (!double.IsFinite(x) || !double.IsFinite(y) || !double.IsFinite(z))
            return false;
        point = new ViewportPoint(x, y, z);
        return true;
    }

    private Point ProjectViewportPoint(ViewportPoint point, double mmPerUnit)
    {
        double x = point.X * mmPerUnit;
        double y = point.Y * mmPerUnit;
        double z = point.Z * mmPerUnit;
        if (!_nativeViewportIsometric)
            return new Point(x, y);

        double cosYaw = Math.Cos(_nativeViewportYawRadians);
        double sinYaw = Math.Sin(_nativeViewportYawRadians);
        double cosPitch = Math.Cos(_nativeViewportPitchRadians);
        double sinPitch = Math.Sin(_nativeViewportPitchRadians);
        double horizontal = x * cosYaw + y * sinYaw;
        double depth = -x * sinYaw + y * cosYaw;
        return new Point(horizontal, depth * cosPitch - z * sinPitch);
    }

    private bool IsWorkspaceSceneSelected()
    {
        return string.Equals(
            (ViewportSourceSelector.SelectedItem as ComboBoxItem)?.Tag?.ToString(),
            "workspace",
            StringComparison.OrdinalIgnoreCase);
    }

    private void ViewportSourceSelector_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        _lastViewportRenderKey = string.Empty;
        if (IsLoaded) RefreshNativeViewport();
    }

    private void ClearWorkspaceScene_Click(object sender, RoutedEventArgs e)
    {
        bool cleared = WorkspaceStructuralSceneStore.Clear();
        _lastViewportRenderKey = string.Empty;
        RefreshNativeViewport();
        HostState.Text = cleared ? "Workspace structural draft cleared" : "No saved workspace structural draft";
    }

    private void RefreshWorkspaceStructuralViewport()
    {
        // Architectural projects take precedence in the standalone Next3D workspace.
        // The structural scene fallback remains separate and is not mixed into
        // architectural floor plans or elevations.
        string architectureFingerprint = ArchitecturalWorkspaceSceneStore.GetLatestRevisionFingerprint();
        if (!string.IsNullOrWhiteSpace(_selectedArchitecturalObjectId) &&
            !string.Equals(_selectedArchitecturalFingerprint, architectureFingerprint, StringComparison.Ordinal))
        {
            // A semantic ID selected in an older model revision is no longer an
            // approved edit target. Clear it rather than silently retargeting.
            _selectedArchitecturalObjectId = null;
            _selectedArchitecturalObjectType = null;
            _selectedArchitecturalFingerprint = null;
        }
        if (!string.IsNullOrWhiteSpace(architectureFingerprint))
        {
            string architectureProbe = string.Join("|", architectureFingerprint,
                _selectedArchitecturalObjectId ?? "",
                _selectedArchitecturalObjectType ?? "",
                _nativeViewportIsometric ? "iso" : "plan",
                _nativeViewportYawRadians.ToString("0.0000", CultureInfo.InvariantCulture),
                _nativeViewportPitchRadians.ToString("0.0000", CultureInfo.InvariantCulture),
                _nativeViewportZoom.ToString("0.0000", CultureInfo.InvariantCulture),
                _nativeViewportPanX.ToString("0.0", CultureInfo.InvariantCulture),
                _nativeViewportPanY.ToString("0.0", CultureInfo.InvariantCulture),
                NativeViewportSurface.ActualWidth.ToString("0.0", CultureInfo.InvariantCulture),
                NativeViewportSurface.ActualHeight.ToString("0.0", CultureInfo.InvariantCulture));
            if (string.Equals(_lastArchitectureRenderProbe, architectureProbe, StringComparison.Ordinal))
                return;

            using JsonDocument? architecturalProject = ArchitecturalWorkspaceSceneStore.ReadLatest();
            if (architecturalProject is not null)
            {
                _lastViewportRenderKey = ArchitecturalWorkspaceViewportRenderer.Render(
                    NativeViewportSurface, architecturalProject,
                    _nativeViewportIsometric, _nativeViewportYawRadians, _nativeViewportPitchRadians,
                    _nativeViewportZoom, _nativeViewportPanX, _nativeViewportPanY,
                    _selectedArchitecturalObjectId, _selectedArchitecturalObjectType,
                    (objectId, objectType) => SelectArchitecturalWorkspaceObject(
                        objectId, objectType, architectureFingerprint));
                _lastArchitectureRenderProbe = architectureProbe;
                return;
            }
        }
        else
        {
            _lastArchitectureRenderProbe = string.Empty;
        }

        using JsonDocument? sceneDocument = WorkspaceStructuralSceneStore.Read();
        if (sceneDocument is null)
        {
            const string emptyKey = "workspace-scene:empty";
            if (_lastViewportRenderKey == emptyKey) return;
            NativeViewportSurface.Children.Clear();
            NativeViewportSurface.Children.Add(new TextBlock
            {
                Text = "NEXT3D  ·  STANDALONE WORKSPACE\n\n" +
                    "This model space is independent of AutoCAD, Revit, FreeCAD and BIMCraft.\n\n" +
                    "Describe the building or engineering task in NextAI Chat. A validated structural draft can be published here after its source, code-basis and candidate checks pass.\n\n" +
                    "No structural scene is currently saved. NextAI will not invent member positions or reinforcement geometry that the project evidence does not provide.",
                Foreground = new SolidColorBrush(Color.FromRgb(145, 165, 183)),
                FontSize = 13,
                TextWrapping = TextWrapping.Wrap,
                MaxWidth = Math.Max(300, NativeViewportSurface.ActualWidth - 96),
                Margin = new Thickness(30, 72, 30, 30)
            });
            var emptyFooter = new TextBlock
            {
                Text = "WORKSPACE MODEL  ·  NO SAVED STRUCTURAL DRAFT  ·  NATIVE HOSTS NOT REQUIRED",
                Foreground = new SolidColorBrush(Color.FromRgb(110, 132, 150)),
                FontSize = 9
            };
            Canvas.SetLeft(emptyFooter, 12);
            Canvas.SetBottom(emptyFooter, 12);
            NativeViewportSurface.Children.Add(emptyFooter);
            _lastViewportRenderKey = emptyKey;
            return;
        }

        JsonElement root = sceneDocument.RootElement;
        string sceneId = ReadSnapshotString(root, "scene_id");
        string publishedAt = ReadSnapshotString(root, "published_at_utc");
        string renderKey = string.Join("|", "workspace", sceneId, publishedAt,
            _nativeViewportIsometric ? "iso" : "plan",
            _nativeViewportYawRadians.ToString("0.0000", CultureInfo.InvariantCulture),
            _nativeViewportPitchRadians.ToString("0.0000", CultureInfo.InvariantCulture),
            _nativeViewportZoom.ToString("0.0000", CultureInfo.InvariantCulture),
            _nativeViewportPanX.ToString("0.0", CultureInfo.InvariantCulture),
            _nativeViewportPanY.ToString("0.0", CultureInfo.InvariantCulture),
            NativeViewportSurface.ActualWidth.ToString("0.0", CultureInfo.InvariantCulture),
            NativeViewportSurface.ActualHeight.ToString("0.0", CultureInfo.InvariantCulture));
        if (string.Equals(_lastViewportRenderKey, renderKey, StringComparison.Ordinal))
            return;

        NativeViewportSurface.Children.Clear();
        int memberCount = root.TryGetProperty("structural_members", out JsonElement members) &&
            members.ValueKind == JsonValueKind.Array ? members.GetArrayLength() : 0;
        var memberWireframes = new List<(string MemberId, string MemberType, string LevelId, List<(ViewportPoint A, ViewportPoint B)> Edges)>();
        int geometricMemberCount = 0;
        if (members.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement member in members.EnumerateArray())
            {
                if (!member.TryGetProperty("geometry_3d", out JsonElement geometry) ||
                    !geometry.TryGetProperty("vertices", out JsonElement vertices) ||
                    vertices.ValueKind != JsonValueKind.Array ||
                    !geometry.TryGetProperty("edges", out JsonElement edges) ||
                    edges.ValueKind != JsonValueKind.Array)
                    continue;

                var meshVertices = new List<ViewportPoint>(vertices.GetArrayLength());
                foreach (JsonElement rawVertex in vertices.EnumerateArray())
                {
                    if (!TryReadViewportPoint(rawVertex, out ViewportPoint point))
                    {
                        meshVertices.Clear();
                        break;
                    }
                    meshVertices.Add(point);
                }
                if (meshVertices.Count != vertices.GetArrayLength() || meshVertices.Count == 0)
                    continue;

                var meshEdges = new List<(ViewportPoint A, ViewportPoint B)>();
                foreach (JsonElement rawEdge in edges.EnumerateArray())
                {
                    if (rawEdge.ValueKind != JsonValueKind.Array || rawEdge.GetArrayLength() != 2 ||
                        !rawEdge[0].TryGetInt32(out int from) || !rawEdge[1].TryGetInt32(out int to) ||
                        from < 0 || to < 0 || from >= meshVertices.Count || to >= meshVertices.Count || from == to)
                        continue;
                    meshEdges.Add((meshVertices[from], meshVertices[to]));
                }
                if (meshEdges.Count == 0) continue;

                memberWireframes.Add((
                    ReadSnapshotString(member, "member_id"),
                    ReadSnapshotString(member, "member_type"),
                    ReadSnapshotString(member, "level_id"),
                    meshEdges));
                geometricMemberCount++;
            }
        }

        var memberLevels = new Dictionary<string, string>(StringComparer.Ordinal);
        if (members.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement member in members.EnumerateArray())
            {
                string memberId = ReadSnapshotString(member, "member_id");
                if (memberId.Length > 0)
                    memberLevels[memberId] = ReadSnapshotString(member, "level_id");
            }
        }

        var barPaths = new List<(string BarId, string MemberId, string Mark, string Face, string LevelId, List<ViewportPoint> Points)>();
        if (root.TryGetProperty("reinforcement_bar_paths", out JsonElement bars) &&
            bars.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement bar in bars.EnumerateArray())
            {
                if (barPaths.Count >= 20000) break;
                string barId = ReadSnapshotString(bar, "bar_id");
                string memberId = ReadSnapshotString(bar, "member_id");
                string mark = ReadSnapshotString(bar, "bar_mark");
                string face = ReadSnapshotString(bar, "face");
                if (barId.Length == 0 || !memberLevels.TryGetValue(memberId, out string? levelId) ||
                    !bar.TryGetProperty("shape", out JsonElement shape) ||
                    !shape.TryGetProperty("vertices", out JsonElement vertices) ||
                    vertices.ValueKind != JsonValueKind.Array || vertices.GetArrayLength() < 2)
                    continue;

                var points = new List<ViewportPoint>(vertices.GetArrayLength());
                foreach (JsonElement rawVertex in vertices.EnumerateArray())
                {
                    if (!TryReadViewportPoint(rawVertex, out ViewportPoint point))
                    {
                        points.Clear();
                        break;
                    }
                    points.Add(point);
                }
                if (points.Count >= 2)
                    barPaths.Add((barId, memberId, mark, face, levelId, points));
            }
        }

        var allProjected = new List<Point>();
        foreach (var member in memberWireframes)
            foreach (var edge in member.Edges)
            {
                allProjected.Add(ProjectViewportPoint(edge.A, 1.0));
                allProjected.Add(ProjectViewportPoint(edge.B, 1.0));
            }
        foreach (var bar in barPaths)
            foreach (ViewportPoint point in bar.Points)
                allProjected.Add(ProjectViewportPoint(point, 1.0));

        if (allProjected.Count == 0)
        {
            NativeViewportSurface.Children.Add(new TextBlock
            {
                Text = "STRUCTURAL DRAFT STORED  ·  " + memberCount.ToString(CultureInfo.InvariantCulture) +
                    " MEMBERS\n\n" +
                    "No explicit 3D member geometry or reinforcement centre-lines are available to render in this scene.\n\n" +
                    "NextAI will not invent beam spans, column grid coordinates, slab boundaries or bar paths. Supply source-bound or user-confirmed project geometry before a spatial member can be drawn.",
                Foreground = new SolidColorBrush(Color.FromRgb(145, 165, 183)),
                FontSize = 12,
                TextWrapping = TextWrapping.Wrap,
                MaxWidth = Math.Max(300, NativeViewportSurface.ActualWidth - 96),
                Margin = new Thickness(30, 72, 30, 30)
            });
        }
        else
        {
            double minX = allProjected.Min(point => point.X);
            double minY = allProjected.Min(point => point.Y);
            double maxX = allProjected.Max(point => point.X);
            double maxY = allProjected.Max(point => point.Y);
            double width = NativeViewportSurface.ActualWidth;
            double height = NativeViewportSurface.ActualHeight;
            const double padding = 48;
            double rangeX = Math.Max(1, maxX - minX);
            double rangeY = Math.Max(1, maxY - minY);
            double fitScale = Math.Min((width - padding * 2) / rangeX, (height - padding * 2) / rangeY);
            double scale = fitScale * _nativeViewportZoom;
            double drawnWidth = rangeX * scale;
            double drawnHeight = rangeY * scale;
            double offsetX = (width - drawnWidth) / 2.0 + _nativeViewportPanX;
            double offsetY = (height - drawnHeight) / 2.0 - _nativeViewportPanY;

            Point ToCanvas(ViewportPoint point)
            {
                Point projected = ProjectViewportPoint(point, 1.0);
                return new Point(
                    offsetX + (projected.X - minX) * scale,
                    height - offsetY - (projected.Y - minY) * scale);
            }

            foreach (var member in memberWireframes)
            foreach (var edge in member.Edges)
            {
                var polyline = new System.Windows.Shapes.Polyline
                {
                    Points = new PointCollection(new[] { ToCanvas(edge.A), ToCanvas(edge.B) }),
                    Stroke = Brushes.SteelBlue,
                    StrokeThickness = 2.2,
                    Fill = Brushes.Transparent,
                    IsHitTestVisible = false,
                    ToolTip = member.MemberType + " · " + member.MemberId + " · " + member.LevelId +
                        " · workspace conceptual geometry (mm)"
                };
                NativeViewportSurface.Children.Add(polyline);
            }

            foreach (var bar in barPaths)
            {
                var polyline = new System.Windows.Shapes.Polyline
                {
                    Points = new PointCollection(bar.Points.Select(ToCanvas)),
                    Stroke = Brushes.LightSkyBlue,
                    StrokeThickness = 1.8,
                    Fill = Brushes.Transparent,
                    IsHitTestVisible = false,
                    ToolTip = bar.Mark + " · " + bar.Face + " · " + bar.MemberId +
                        " · " + bar.LevelId + " · 3D centre-line (mm)"
                };
                NativeViewportSurface.Children.Add(polyline);
            }
        }

        var title = new TextBlock
        {
            Text = "NEXT3D WORKSPACE  ·  " +
                memberCount.ToString(CultureInfo.InvariantCulture) + " STRUCTURAL MEMBERS  ·  " +
                geometricMemberCount.ToString(CultureInfo.InvariantCulture) + " MODELLED  ·  " +
                barPaths.Count.ToString(CultureInfo.InvariantCulture) + " REINFORCEMENT CENTRE-LINES  ·  " +
                (_nativeViewportIsometric ? "AXONOMETRIC 3D PROJECTION" : "PLAN XY PROJECTION"),
            Foreground = new SolidColorBrush(Color.FromRgb(150, 174, 193)),
            FontSize = 10,
            Background = new SolidColorBrush(Color.FromArgb(210, 8, 15, 23)),
            Padding = new Thickness(8, 5, 8, 5)
        };
        Canvas.SetLeft(title, 10);
        Canvas.SetTop(title, 48);
        NativeViewportSurface.Children.Add(title);

        var disclaimer = new TextBlock
        {
            Text = ReadSnapshotString(root, "scene_mode") == "conceptual_layout_draft"
                ? "CONCEPTUAL STRUCTURAL GEOMETRY ONLY  ·  NO CALCULATIONS  ·  NOT FOR CONSTRUCTION  ·  NO NATIVE HOST MUTATION"
                : "STRUCTURAL CANDIDATE PREVIEW  ·  NOT AN ENGINEERING VERIFICATION  ·  NOT FOR CONSTRUCTION  ·  NO NATIVE HOST MUTATION",
            Foreground = Brushes.WhiteSmoke,
            FontSize = 9,
            Background = new SolidColorBrush(Color.FromArgb(225, 85, 38, 20)),
            Padding = new Thickness(8, 5, 8, 5)
        };
        Canvas.SetLeft(disclaimer, 10);
        Canvas.SetBottom(disclaimer, 10);
        NativeViewportSurface.Children.Add(disclaimer);
        _lastViewportRenderKey = renderKey;
    }

    private void RefreshNativeViewport()
    {
        if (!IsLoaded || NativeViewportSurface.ActualWidth < 100 || NativeViewportSurface.ActualHeight < 100)
            return;
        if (IsWorkspaceSceneSelected())
        {
            RefreshWorkspaceStructuralViewport();
            return;
        }

        string hostId = SelectedHostId();
        using JsonDocument? snapshot = NativeGeometrySnapshotStore.Read(hostId, maxAgeSeconds: 12);
        if (snapshot is null)
        {
            const string waitingKey = "waiting";
            if (_lastViewportRenderKey != hostId + ":" + waitingKey)
            {
                NativeViewportSurface.Children.Clear();
                NativeViewportSurface.Children.Add(new TextBlock
            {
                Text = "LIVE NATIVE VIEWPORT\n\nWaiting for a fresh geometry snapshot from " +
                    (HostSelector.SelectedItem?.ToString() ?? hostId) +
                    ". Open a project/drawing in the native host and let its NextAI connector refresh.",
                Foreground = new SolidColorBrush(Color.FromRgb(145, 165, 183)),
                FontSize = 12,
                TextWrapping = TextWrapping.Wrap,
                MaxWidth = Math.Max(260, NativeViewportSurface.ActualWidth - 72)
                });
                _lastViewportRenderKey = hostId + ":" + waitingKey;
            }
            return;
        }

        JsonElement root = snapshot.RootElement;
        string documentId = ReadSnapshotString(root, "document_id");
        string hostVersion = ReadSnapshotString(root, "host_version");
        string sessionId = ReadSnapshotString(root, "session_id");
        string capturedAt = ReadSnapshotString(root, "captured_at_utc");
        string renderKey = string.Join("|", hostId, hostVersion, sessionId, documentId, capturedAt,
            _nativeViewportIsometric ? "iso" : "plan",
            _nativeViewportYawRadians.ToString("0.0000", CultureInfo.InvariantCulture),
            _nativeViewportPitchRadians.ToString("0.0000", CultureInfo.InvariantCulture),
            _nativeViewportZoom.ToString("0.0000", CultureInfo.InvariantCulture),
            _nativeViewportPanX.ToString("0.0", CultureInfo.InvariantCulture),
            _nativeViewportPanY.ToString("0.0", CultureInfo.InvariantCulture),
            NativeViewportSurface.ActualWidth.ToString("0.0", CultureInfo.InvariantCulture),
            NativeViewportSurface.ActualHeight.ToString("0.0", CultureInfo.InvariantCulture),
            _selectedNativeObjectId ?? "");
        if (string.Equals(_lastViewportRenderKey, renderKey, StringComparison.Ordinal))
            return;
        if (!string.Equals(_selectedNativeHostId, hostId, StringComparison.Ordinal) ||
            !string.Equals(_selectedNativeDocumentId, documentId, StringComparison.Ordinal))
        {
            _selectedNativeObjectId = null;
            _selectedNativeHostId = null;
            _selectedNativeDocumentId = null;
            _assistant?.ClearNativeSelectionContext();
        }

        double mmPerUnit = root.TryGetProperty("millimeters_per_unit", out JsonElement unitNode)
            ? unitNode.GetDouble() : 1.0;
        if (!double.IsFinite(mmPerUnit) || mmPerUnit <= 0)
            return;

        NativeViewportSurface.Children.Clear();
        var primitives = new List<ViewportPrimitive>();
        if (!root.TryGetProperty("objects", out JsonElement objects) || objects.ValueKind != JsonValueKind.Array)
            return;

        foreach (JsonElement item in objects.EnumerateArray())
        {
            if (primitives.Count >= 20000) break;
            if (item.TryGetProperty("visible", out JsonElement visibleNode) &&
                visibleNode.ValueKind == JsonValueKind.False)
                continue;
            if (!item.TryGetProperty("geometry", out JsonElement geometry) || geometry.ValueKind != JsonValueKind.Object)
                continue;

            string geometryType = ReadSnapshotString(geometry, "type");
            string nativeId = ReadSnapshotString(item, "native_object_id");
            string nativeType = ReadSnapshotString(item, "native_type");
            string label = ReadSnapshotString(item, "label");
            if (nativeId.Length == 0) continue;

            var paths = new List<ViewportPath>();
            bool isBounds = false;
            bool isPoint = false;
            if (geometryType == "mesh" &&
                geometry.TryGetProperty("vertices", out JsonElement rawVertices) &&
                rawVertices.ValueKind == JsonValueKind.Array &&
                geometry.TryGetProperty("triangles", out JsonElement rawTriangles) &&
                rawTriangles.ValueKind == JsonValueKind.Array &&
                rawVertices.GetArrayLength() is >= 3 and <= 50000 &&
                rawTriangles.GetArrayLength() is >= 1 and <= 100000)
            {
                var vertices = new List<ViewportPoint>(rawVertices.GetArrayLength());
                foreach (JsonElement rawVertex in rawVertices.EnumerateArray())
                {
                    if (!TryReadViewportPoint(rawVertex, out ViewportPoint vertex))
                    {
                        vertices.Clear();
                        break;
                    }
                    vertices.Add(vertex);
                }
                if (vertices.Count != rawVertices.GetArrayLength()) continue;

                var edgeKeys = new HashSet<long>();
                void AddMeshEdge(int first, int second)
                {
                    if (first < 0 || second < 0 || first >= vertices.Count ||
                        second >= vertices.Count || first == second || paths.Count >= 40000)
                        return;
                    int low = Math.Min(first, second);
                    int high = Math.Max(first, second);
                    long key = ((long)low << 32) | (uint)high;
                    if (edgeKeys.Add(key))
                        paths.Add(new ViewportPath(
                            new[] { vertices[low], vertices[high] }, false));
                }

                foreach (JsonElement triangle in rawTriangles.EnumerateArray())
                {
                    if (triangle.ValueKind != JsonValueKind.Array ||
                        triangle.GetArrayLength() != 3 ||
                        !triangle[0].TryGetInt32(out int a) ||
                        !triangle[1].TryGetInt32(out int b) ||
                        !triangle[2].TryGetInt32(out int d))
                    {
                        paths.Clear();
                        break;
                    }
                    if (a < 0 || b < 0 || d < 0 ||
                        a >= vertices.Count || b >= vertices.Count || d >= vertices.Count)
                    {
                        paths.Clear();
                        break;
                    }
                    AddMeshEdge(a, b);
                    AddMeshEdge(b, d);
                    AddMeshEdge(d, a);
                    if (paths.Count >= 40000) break;
                }
                if (paths.Count == 0) continue;
            }
            else if (geometryType == "polyline" &&
                geometry.TryGetProperty("points", out JsonElement rawPoints) &&
                rawPoints.ValueKind == JsonValueKind.Array)
            {
                var points = new List<ViewportPoint>();
                foreach (JsonElement rawPoint in rawPoints.EnumerateArray())
                    if (TryReadViewportPoint(rawPoint, out ViewportPoint point))
                        points.Add(point);
                if (points.Count < 2) continue;
                bool closed = geometry.TryGetProperty("closed", out JsonElement closedNode) &&
                    closedNode.ValueKind == JsonValueKind.True;
                paths.Add(new ViewportPath(points, closed));
            }
            else if (geometryType == "circle" &&
                geometry.TryGetProperty("center", out JsonElement rawCenter) &&
                TryReadViewportPoint(rawCenter, out ViewportPoint center) &&
                geometry.TryGetProperty("radius", out JsonElement rawRadius))
            {
                double radius = rawRadius.GetDouble();
                if (!double.IsFinite(radius) || radius <= 0) continue;
                var circlePoints = new List<ViewportPoint>();
                const int segments = 48;
                for (int i = 0; i < segments; i++)
                {
                    double angle = 2.0 * Math.PI * i / segments;
                    circlePoints.Add(new ViewportPoint(
                        center.X + radius * Math.Cos(angle),
                        center.Y + radius * Math.Sin(angle),
                        center.Z));
                }
                paths.Add(new ViewportPath(circlePoints, true));
            }
            else if (geometryType == "point" &&
                geometry.TryGetProperty("point", out JsonElement rawPoint) &&
                TryReadViewportPoint(rawPoint, out ViewportPoint point))
            {
                paths.Add(new ViewportPath(new[] { point }, false));
                isPoint = true;
            }
            else if (geometryType == "bounds" &&
                geometry.TryGetProperty("min", out JsonElement rawMin) &&
                geometry.TryGetProperty("max", out JsonElement rawMax) &&
                TryReadViewportPoint(rawMin, out ViewportPoint boxMin) &&
                TryReadViewportPoint(rawMax, out ViewportPoint boxMax))
            {
                var bottom = new[]
                {
                    new ViewportPoint(boxMin.X, boxMin.Y, boxMin.Z),
                    new ViewportPoint(boxMax.X, boxMin.Y, boxMin.Z),
                    new ViewportPoint(boxMax.X, boxMax.Y, boxMin.Z),
                    new ViewportPoint(boxMin.X, boxMax.Y, boxMin.Z)
                };
                var top = new[]
                {
                    new ViewportPoint(boxMin.X, boxMin.Y, boxMax.Z),
                    new ViewportPoint(boxMax.X, boxMin.Y, boxMax.Z),
                    new ViewportPoint(boxMax.X, boxMax.Y, boxMax.Z),
                    new ViewportPoint(boxMin.X, boxMax.Y, boxMax.Z)
                };
                paths.Add(new ViewportPath(bottom, true));
                paths.Add(new ViewportPath(top, true));
                for (int i = 0; i < 4; i++)
                    paths.Add(new ViewportPath(new[] { bottom[i], top[i] }, false));
                isBounds = true;
            }
            else
            {
                continue;
            }

            primitives.Add(new ViewportPrimitive(nativeId, nativeType, label, isBounds, isPoint, paths));
        }

        var allProjected = new List<Point>();
        foreach (ViewportPrimitive primitive in primitives)
        {
            IEnumerable<ViewportPath> activePaths = !_nativeViewportIsometric && primitive.IsBounds
                ? primitive.Paths.Take(1)
                : primitive.Paths;
            foreach (ViewportPath path in activePaths)
                foreach (ViewportPoint point in path.Points)
                    allProjected.Add(ProjectViewportPoint(point, mmPerUnit));
        }

        if (allProjected.Count == 0)
        {
            NativeViewportSurface.Children.Add(new TextBlock
            {
                Text = "Connected to " + hostId + " · " + documentId +
                    "\nThe host published a snapshot, but it contains no supported geometry primitives.",
                Foreground = new SolidColorBrush(Color.FromRgb(145, 165, 183)),
                FontSize = 12,
                TextWrapping = TextWrapping.Wrap,
                MaxWidth = Math.Max(260, NativeViewportSurface.ActualWidth - 72)
            });
            _lastViewportRenderKey = renderKey;
            return;
        }

        double minX = allProjected.Min(point => point.X);
        double minY = allProjected.Min(point => point.Y);
        double maxX = allProjected.Max(point => point.X);
        double maxY = allProjected.Max(point => point.Y);
        double width = NativeViewportSurface.ActualWidth;
        double height = NativeViewportSurface.ActualHeight;
        const double padding = 48;
        double rangeX = Math.Max(1, maxX - minX);
        double rangeY = Math.Max(1, maxY - minY);
        double fitScale = Math.Min((width - padding * 2) / rangeX, (height - padding * 2) / rangeY);
        double scale = fitScale * _nativeViewportZoom;
        double drawnWidth = rangeX * scale;
        double drawnHeight = rangeY * scale;
        double offsetX = (width - drawnWidth) / 2.0 + _nativeViewportPanX;
        double offsetY = (height - drawnHeight) / 2.0 - _nativeViewportPanY;

        Point ToCanvas(ViewportPoint point)
        {
            Point projected = ProjectViewportPoint(point, mmPerUnit);
            return new Point(
                offsetX + (projected.X - minX) * scale,
                height - offsetY - (projected.Y - minY) * scale);
        }

        foreach (ViewportPrimitive primitive in primitives)
        {
            bool selected = string.Equals(_selectedNativeObjectId, primitive.NativeObjectId, StringComparison.Ordinal) &&
                string.Equals(_selectedNativeHostId, hostId, StringComparison.Ordinal) &&
                string.Equals(_selectedNativeDocumentId, documentId, StringComparison.Ordinal);
            Brush stroke = selected ? Brushes.White : Brushes.LightSkyBlue;
            IEnumerable<ViewportPath> activePaths = !_nativeViewportIsometric && primitive.IsBounds
                ? primitive.Paths.Take(1)
                : primitive.Paths;
            foreach (ViewportPath path in activePaths)
            {
                var points = new PointCollection(path.Points.Select(ToCanvas));
                if (primitive.IsPoint && points.Count == 1)
                {
                    Point position = points[0];
                    var marker = new Ellipse
                    {
                        Width = selected ? 11 : 8,
                        Height = selected ? 11 : 8,
                        Fill = selected ? Brushes.White : Brushes.Gold,
                        Stroke = Brushes.Black,
                        StrokeThickness = 1,
                        Tag = primitive.NativeObjectId,
                        ToolTip = primitive.Label + "\\n" + primitive.NativeType +
                            "\nNative ID: " + primitive.NativeObjectId + "\nNative insertion point only"
                    };
                    Canvas.SetLeft(marker, position.X - marker.Width / 2.0);
                    Canvas.SetTop(marker, position.Y - marker.Height / 2.0);
                    marker.MouseLeftButtonDown += NativeViewportShape_MouseLeftButtonDown;
                    NativeViewportSurface.Children.Add(marker);
                    continue;
                }
                if (path.Closed && points.Count >= 3)
                    points.Add(points[0]);
                var shape = new System.Windows.Shapes.Polyline
                {
                    Points = points,
                    Stroke = stroke,
                    StrokeThickness = selected ? 2.8 : 1.2,
                    Fill = Brushes.Transparent,
                    Tag = primitive.NativeObjectId,
                    ToolTip = primitive.Label + "\n" + primitive.NativeType +
                        "\nNative ID: " + primitive.NativeObjectId +
                        (primitive.IsBounds ? "\nNative element bounds" : "")
                };
                shape.MouseLeftButtonDown += NativeViewportShape_MouseLeftButtonDown;
                NativeViewportSurface.Children.Add(shape);
            }
        }

        var viewportTitle = new TextBlock
        {
            Text = hostId.ToUpperInvariant() + "  ·  " + documentId + "  ·  " +
                primitives.Count.ToString(CultureInfo.InvariantCulture) + " native geometry records  ·  " +
                (_nativeViewportIsometric ? "AXONOMETRIC 3D PROJECTION" : "PLAN XY PROJECTION") +
                "  ·  read-only view",
            Foreground = new SolidColorBrush(Color.FromRgb(150, 174, 193)),
            FontSize = 10,
            Background = new SolidColorBrush(Color.FromArgb(210, 8, 15, 23)),
            Padding = new Thickness(8, 5, 8, 5)
        };
        Canvas.SetLeft(viewportTitle, 10);
        Canvas.SetTop(viewportTitle, 10);
        NativeViewportSurface.Children.Add(viewportTitle);

        if (!string.IsNullOrWhiteSpace(_selectedNativeObjectId) &&
            string.Equals(_selectedNativeHostId, hostId, StringComparison.Ordinal) &&
            string.Equals(_selectedNativeDocumentId, documentId, StringComparison.Ordinal))
        {
            var selectedLabel = new TextBlock
            {
                Text = "Selected native object: " + _selectedNativeObjectId +
                    "  ·  selection is routed to the host; edits still require approval",
                Foreground = Brushes.WhiteSmoke,
                FontSize = 10,
                Background = new SolidColorBrush(Color.FromArgb(210, 8, 15, 23)),
                Padding = new Thickness(8, 5, 8, 5)
            };
            Canvas.SetLeft(selectedLabel, 10);
            Canvas.SetBottom(selectedLabel, 10);
            NativeViewportSurface.Children.Add(selectedLabel);
        }
        _lastViewportRenderKey = renderKey;
    }

    private static string ReadSnapshotString(JsonElement value, string property)
        => value.TryGetProperty(property, out JsonElement node) && node.ValueKind == JsonValueKind.String
            ? node.GetString() ?? "" : "";

    private void RouteNativeViewportSelection(
        string hostId, string hostVersion, string documentId, string sessionId, string nativeObjectId)
    {
        if (hostId == "bimcraft")
        {
            if (_bimCraft is not { IsConnected: true })
                throw new InvalidOperationException("BIMCraft is not connected to the active project.");
            _bimCraft.ResolveNativeElementIdentity(nativeObjectId);
            HostState.Text = "BIMCraft · native desktop selection verified";
            if (_assistant is not null)
                _assistant.ReportProgress("BIMCraft selected native element " + nativeObjectId +
                    " in its connected desktop view and verified the returned selection and active view. The BIMCraft user permission 'Let agents move my view' must remain enabled.");
            return;
        }

        using JsonDocument? liveStatus = HostHandoffStore.ReadConnectorStatus(hostId, maxAgeSeconds: 30);
        if (liveStatus is null)
            throw new InvalidOperationException("The native host heartbeat is stale. Reconnect before routing selection.");
        JsonElement status = liveStatus.RootElement;
        if (ReadString(status, "application_version", "") != hostVersion ||
            ReadString(status, "document_id", "") != documentId ||
            ReadString(status, "session_id", "") != sessionId)
            throw new InvalidOperationException("The host version, session or document changed after this viewport snapshot was captured.");

        string toolId = hostId switch
        {
            "autocad" => "autocad.select_object",
            "revit" => "revit.select_elements",
            "freecad" => "freecad.select_objects",
            _ => throw new InvalidOperationException("No native selection adapter is available for " + hostId + ".")
        };
        if (!status.TryGetProperty("available_native_tools", out JsonElement tools) ||
            tools.ValueKind != JsonValueKind.Array)
            throw new InvalidOperationException("The active host did not publish a live native tool catalogue.");
        JsonElement selectedTool = default;
        foreach (JsonElement tool in tools.EnumerateArray())
        {
            if (ReadString(tool, "tool_id", "") == toolId)
            {
                selectedTool = tool;
                break;
            }
        }
        if (selectedTool.ValueKind != JsonValueKind.Object ||
            selectedTool.TryGetProperty("read_only", out JsonElement readOnly) &&
            readOnly.ValueKind != JsonValueKind.True)
            throw new InvalidOperationException("The exact host-native selection tool is not available as a read-only operation.");

        object arguments = hostId switch
        {
            "autocad" => new { object_handle = nativeObjectId },
            "revit" => new { element_ids = new[] { nativeObjectId } },
            "freecad" => new { object_names = new[] { nativeObjectId } },
            _ => throw new InvalidOperationException("Unsupported host selection adapter.")
        };
        string schemaHash = ReadString(selectedTool, "schema_sha256", "");
        string requestId = HostHandoffStore.PublishApprovedNativeAction(
            hostId, hostVersion, documentId, toolId, schemaHash,
            JsonSerializer.Serialize(arguments), Guid.NewGuid().ToString("N"));
        HostState.Text = hostId + " · routing native selection " + nativeObjectId;
        if (_assistant is not null)
            _ = MonitorNativeActionReceiptAsync(requestId, _assistant,
                (HostSelector.SelectedItem as HostOption)?.Name ?? hostId);
    }

    private void NativeViewportShape_MouseLeftButtonDown(object sender, System.Windows.Input.MouseButtonEventArgs e)
    {
        if (sender is not Shape shape || shape.Tag is not string nativeObjectId)
            return;
        _selectedNativeObjectId = nativeObjectId;
        string hostId = SelectedHostId();
        using JsonDocument? snapshot = NativeGeometrySnapshotStore.Read(hostId, maxAgeSeconds: 12);
        if (snapshot is null) return;
        JsonElement root = snapshot.RootElement;
        string documentId = ReadSnapshotString(root, "document_id");
        string sessionId = ReadSnapshotString(root, "session_id");
        string hostVersion = ReadSnapshotString(root, "host_version");
        _selectedNativeHostId = hostId;
        _selectedNativeDocumentId = documentId;
        string nativeType = "";
        string label = "";
        if (root.TryGetProperty("objects", out JsonElement objects) && objects.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement item in objects.EnumerateArray())
            {
                if (ReadSnapshotString(item, "native_object_id") != nativeObjectId) continue;
                nativeType = ReadSnapshotString(item, "native_type");
                label = ReadSnapshotString(item, "label");
                break;
            }
        }
        _assistant?.SetNativeSelectionContext(hostId, hostVersion, documentId, sessionId,
            nativeObjectId, nativeType, label);
        try
        {
            RouteNativeViewportSelection(hostId, hostVersion, documentId, sessionId, nativeObjectId);
        }
        catch (Exception ex)
        {
            HostState.Text = hostId + " · viewport selection not routed";
            HostState.ToolTip = ex.Message;
            _assistant?.ReportProgress("Selected object " + nativeObjectId +
                " is available in NextAI context, but the native host selection could not be changed: " + ex.Message);
        }
        RefreshNativeViewport();
        e.Handled = true;
    }

}
