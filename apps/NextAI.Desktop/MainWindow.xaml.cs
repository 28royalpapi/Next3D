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
using System.Windows.Media;
using System.Windows.Threading;
using NextAI.DotNetWorkspace;

namespace NextAI.Desktop;

public sealed record HostOption(string Id, string Name)
{
    public override string ToString() => Name;
}

public sealed record NativeToolDisplay(
    string ToolId,
    string Purpose,
    string SchemaSummary);

public partial class MainWindow : Window
{
    private readonly NextAIRuntimeService _runtime = new();
    private readonly DispatcherTimer _timer = new() { Interval = TimeSpan.FromSeconds(2) };
    private bool _ready;
    private bool _userSelectedHost;
    private bool _changingHostProgrammatically;
    private static readonly string[] HostDetectionOrder = { "autocad", "revit", "freecad", "bimcraft" };
    private NextAIDesignerControl? _assistant;
    private BIMCraftMcpService? _bimCraft;
    private bool _bimCraftStarting;
    private string _attachedViewportIdentity = "";

    public MainWindow()
    {
        InitializeComponent();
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
            RefreshHost();
        };
        _timer.Start();
    }

    private async void Window_Loaded(object sender, RoutedEventArgs e)
    {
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
            VerifyBIMCraftReopenButton.IsEnabled = false;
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

    private async Task MonitorNativeActionReceiptAsync(string requestId, NextAIDesignerControl control, string hostName)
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
                return;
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
            }
            else
            {
                string error = ReadString(result, "error", "The host did not verify the requested operation.");
                control.ReportProgress(hostName + " did not complete a verified native operation: " + error);
                HostState.Text = hostName + " · native action failed";
            }
            RefreshHost();
            return;
        }
        control.ReportProgress(hostName + " has not returned a native execution receipt yet. The action remains pending; no completion is being claimed.");
    }

    private void BuildAssistant()
    {
        if (HostSelector.SelectedItem is not HostOption host) return;
        var control = new NextAIDesignerControl(
            host.Id,
            "detected by native connector",
            () => "Selected host: " + host.Name + ". Its active document remains the source of truth.",
            question => BuildLiveHostQuestionContext(host.Id, host.Name, question),
            workspaceMode: true);
        control.PlanApproved += (_, args) =>
        {
            try
            {
                using JsonDocument? liveStatus = HostHandoffStore.ReadConnectorStatus(host.Id, maxAgeSeconds: 30);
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
                string toolId = host.Id + ".create_floor_plan";
                JsonElement selectedTool = default;
                foreach (JsonElement tool in tools.EnumerateArray())
                    if (ReadString(tool, "tool_id", "") == toolId)
                    {
                        selectedTool = tool;
                        break;
                    }
                if (selectedTool.ValueKind != JsonValueKind.Object)
                    throw new InvalidOperationException(
                        host.Name + " has not advertised the typed floor-plan builder in its live capabilities. " +
                        "The plan was not sent through an untyped fallback queue.");
                string schemaHash = ReadString(selectedTool, "schema_sha256", "");
                string argumentsJson = JsonSerializer.Serialize(new { floor_plan_json = args.FloorPlanJson });
                string id = HostHandoffStore.PublishApprovedNativeAction(
                    host.Id, version, documentId, toolId, schemaHash, argumentsJson, args.IdempotencyKey);
                control.ReportProgress("Approved native floor plan queued for " + host.Name +
                    " (request " + id[..8] + "). Waiting for its native object receipt and verification.");
                HostState.Text = "Queued · native floor plan";
                _ = MonitorNativeActionReceiptAsync(id, control, host.Name);
            }
            catch (Exception ex)
            {
                control.ReportProgress("Could not queue native floor plan: " + ex.Message);
                MessageBox.Show(this, ex.Message, "NextAI native handoff failed", MessageBoxButton.OK, MessageBoxImage.Warning);
            }
        };
        control.NativeActionApproved += (_, args) =>
        {
            try
            {
                using JsonDocument? liveStatus = HostHandoffStore.ReadConnectorStatus(host.Id, maxAgeSeconds: 30);
                if (liveStatus is null)
                    throw new InvalidOperationException("The native host is not connected or its heartbeat is stale. Reconnect before approval.");
                JsonElement status = liveStatus.RootElement;
                string version = ReadString(status, "application_version", "");
                string documentId = ReadString(status, "document_id", "");
                if (string.IsNullOrWhiteSpace(version) || string.IsNullOrWhiteSpace(documentId))
                    throw new InvalidOperationException("The active native document/version is not available. Open a project and refresh the host context.");
                string id = HostHandoffStore.PublishApprovedNativeAction(
                    host.Id, version, documentId, args.ToolId, args.SchemaHash, args.ArgumentsJson, args.IdempotencyKey);
                control.ReportProgress("Approved native operation queued for " + host.Name +
                    " (request " + id[..8] + "). Waiting for the application's execution and verification receipt.");
                HostState.Text = "Queued · native operation";
                _ = MonitorNativeActionReceiptAsync(id, control, host.Name);
            }
            catch (Exception ex)
            {
                control.ReportProgress("Could not queue native operation: " + ex.Message);
                MessageBox.Show(this, ex.Message, "NextAI native action failed", MessageBoxButton.OK, MessageBoxImage.Warning);
            }
        };
        _assistant = control;
        AssistantSurface.Content = control;
    }

    private string BuildLiveHostQuestionContext(string hostId, string hostName, string question)
    {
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
            foreach (JsonElement tool in toolSchemas.EnumerateArray().Take(80))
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
            nativeCommandCatalog = SelectNativeCommands(commandCatalog, tokens, 90);


        var rankedControls = controls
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

        var rankedCommands = commandNames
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
            .Take(Math.Clamp(maximum, 1, 120))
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
            : ReadString(status.RootElement, "product_name", host.Name) + " " +
              ReadString(status.RootElement, "application_version", "unknown");

        RefreshWorkspaceContext(host, status);
    }

    private void RefreshWorkspaceContext(HostOption host, JsonDocument? connectorStatus)
    {
        string version = "not connected";
        string documentId = "";
        JsonElement tools = default;
        JsonDocument? bimCraftCatalog = null;
        try
        {
            if (host.Id == "bimcraft" && _bimCraft is { IsConnected: true })
            {
                bimCraftCatalog = JsonDocument.Parse(JsonSerializer.Serialize(_bimCraft.CaptureNativeUiCatalog()));
                JsonElement root = bimCraftCatalog.RootElement;
                version = ReadString(root, "application_version", _bimCraft.ServerVersion);
                documentId = ReadString(root, "document_id", "");
                if (root.TryGetProperty("available_native_tools", out JsonElement liveTools) &&
                    liveTools.ValueKind == JsonValueKind.Array)
                    tools = liveTools.Clone();
            }
            else if (connectorStatus is not null)
            {
                JsonElement root = connectorStatus.RootElement;
                version = ReadString(root, "application_version", "unknown");
                documentId = ReadString(root, "document_id", "");
                if (root.TryGetProperty("available_native_tools", out JsonElement liveTools) &&
                    liveTools.ValueKind == JsonValueKind.Array)
                    tools = liveTools.Clone();
            }

            ActiveDocumentState.Text = string.IsNullOrWhiteSpace(documentId)
                ? "No active native document is published by this host."
                : "Document: " + documentId + Environment.NewLine + "Version: " + version;
            ViewportHostLabel.Text = host.Name + (string.IsNullOrWhiteSpace(documentId)
                ? " · waiting for live document"
                : " · " + version + " · " + documentId);
            RefreshNativeViewport(host, connectorStatus, documentId);

            var entries = new List<NativeToolDisplay>();
            if (tools.ValueKind == JsonValueKind.Array)
            {
                foreach (JsonElement tool in tools.EnumerateArray())
                {
                    string toolId = ReadString(tool, "tool_id",
                        ReadString(tool, "name", ReadString(tool, "id", "")));
                    if (string.IsNullOrWhiteSpace(toolId)) continue;
                    string purpose = ReadString(tool, "description",
                        ReadString(tool, "purpose",
                            ReadString(tool, "native_operation", "Host-native operation discovered from the live connector.")));
                    string schemaVersion = ReadString(tool, "schema_version", "schema version not supplied");
                    string schemaHash = ReadString(tool, "schema_sha256",
                        ReadString(tool, "schema_hash", "schema hash not supplied"));
                    JsonElement schema = default;
                    if (!tool.TryGetProperty("input_schema", out schema) &&
                        !tool.TryGetProperty("inputSchema", out schema) &&
                        !tool.TryGetProperty("schema", out schema))
                        schema = default;
                    string parameters = "";
                    if (schema.ValueKind == JsonValueKind.Object &&
                        schema.TryGetProperty("properties", out JsonElement properties) &&
                        properties.ValueKind == JsonValueKind.Object)
                        parameters = string.Join(", ", properties.EnumerateObject().Take(8).Select(item => item.Name));
                    string summary = schemaVersion + " · " + schemaHash +
                        (parameters.Length == 0 ? "" : " · " + parameters);
                    entries.Add(new NativeToolDisplay(toolId, purpose, summary));
                }
            }
            NativeToolsList.ItemsSource = entries
                .OrderBy(item => item.ToolId, StringComparer.Ordinal)
                .ToList();
            if (entries.Count == 0)
                ActiveDocumentState.Text += Environment.NewLine +
                    "The connector has not published a typed native tool catalogue yet.";
        }
        catch (Exception ex)
        {
            NativeToolsList.ItemsSource = Array.Empty<NativeToolDisplay>();
            ActiveDocumentState.Text = "Native context unavailable: " + ex.Message;
            NativeViewportControl.Content = null;
            _attachedViewportIdentity = "";
            ViewportPlaceholder.Visibility = Visibility.Visible;
            ViewportHostLabel.Text = host.Name + " · context unavailable";
        }
        finally
        {
            bimCraftCatalog?.Dispose();
        }
    }

    private void RefreshNativeViewport(HostOption host, JsonDocument? connectorStatus, string documentId)
    {
        if (!TryReadNativeViewportDescriptor(
                connectorStatus, host.Id, documentId,
                out IntPtr viewportHandle, out uint processId,
                out string viewportIdentity, out string reason))
        {
            if (NativeViewportControl.Content is not null)
                NativeViewportControl.Content = null;
            _attachedViewportIdentity = "";
            ViewportPlaceholder.Visibility = Visibility.Visible;
            if (!string.IsNullOrWhiteSpace(documentId))
                ViewportHostLabel.Text = host.Name + " · native viewport not published";
            ViewportHostLabel.ToolTip = reason +
                " The black surface will remain empty until the host adapter publishes a verified viewport_child HWND.";
            return;
        }

        if (string.Equals(_attachedViewportIdentity, viewportIdentity, StringComparison.Ordinal))
            return;

        NativeViewportControl.Content = null;
        try
        {
            NativeViewportControl.Content = new NativeViewportHwndHost(viewportHandle, processId);
            ViewportPlaceholder.Visibility = Visibility.Collapsed;
            _attachedViewportIdentity = viewportIdentity;
            ViewportHostLabel.Text = host.Name + " · LIVE NATIVE VIEW";
            ViewportHostLabel.ToolTip = "Embedded viewport child HWND " +
                viewportHandle.ToInt64().ToString("X") +
                " from process " + processId + ". The host application remains the model source of truth.";
        }
        catch (Exception ex)
        {
            NativeViewportControl.Content = null;
            _attachedViewportIdentity = "";
            ViewportPlaceholder.Visibility = Visibility.Visible;
            ViewportHostLabel.Text = host.Name + " · viewport attach blocked";
            ViewportHostLabel.ToolTip = ex.Message;
        }
    }

    private static bool TryReadNativeViewportDescriptor(
        JsonDocument? connectorStatus,
        string expectedHost,
        string expectedDocumentId,
        out IntPtr windowHandle,
        out uint processId,
        out string identity,
        out string reason)
    {
        windowHandle = IntPtr.Zero;
        processId = 0;
        identity = "";
        reason = "The native adapter has not published a viewport child handle.";
        JsonElement root = connectorStatus?.RootElement ?? default;
        if (root.ValueKind != JsonValueKind.Object ||
            !root.TryGetProperty("native_viewport", out JsonElement viewport) ||
            viewport.ValueKind != JsonValueKind.Object)
            return false;

        string host = ReadString(viewport, "host_id", "");
        string document = ReadString(viewport, "document_id", "");
        string session = ReadString(viewport, "session_id", "");
        string kind = ReadString(viewport, "window_kind", "");
        bool verified = viewport.TryGetProperty("is_verified_viewport", out JsonElement verifiedNode) &&
            verifiedNode.ValueKind == JsonValueKind.True;
        bool visible = viewport.TryGetProperty("visible", out JsonElement visibleNode) &&
            visibleNode.ValueKind == JsonValueKind.True;

        if (!verified || !visible || kind != "viewport_child")
        {
            reason = "The adapter has not verified a visible native viewport child window.";
            return false;
        }
        if (host != expectedHost)
        {
            reason = "The viewport host identity does not match the selected native application.";
            return false;
        }
        if (string.IsNullOrWhiteSpace(expectedDocumentId) || document != expectedDocumentId)
        {
            reason = "The native viewport belongs to a different or unpublished drawing document.";
            return false;
        }
        string heartbeatSession = ReadString(root, "session_id", "");
        if (string.IsNullOrWhiteSpace(session) || session != heartbeatSession)
        {
            reason = "The native viewport session is stale or does not match the connector heartbeat.";
            return false;
        }
        if (!viewport.TryGetProperty("process_id", out JsonElement processNode) ||
            processNode.ValueKind != JsonValueKind.Number ||
            !processNode.TryGetUInt32(out processId) || processId == 0)
        {
            reason = "The native viewport did not publish a valid owning process ID.";
            return false;
        }
        if (!viewport.TryGetProperty("window_handle", out JsonElement handleNode))
        {
            reason = "The native viewport did not publish its HWND.";
            return false;
        }

        ulong rawHandle;
        if (handleNode.ValueKind == JsonValueKind.Number)
        {
            if (!handleNode.TryGetUInt64(out rawHandle))
            {
                reason = "The native viewport HWND is outside the unsigned pointer range.";
                return false;
            }
        }
        else if (handleNode.ValueKind == JsonValueKind.String)
        {
            string value = handleNode.GetString()?.Trim() ?? "";
            bool parsed = value.StartsWith("0x", StringComparison.OrdinalIgnoreCase)
                ? ulong.TryParse(value[2..], NumberStyles.HexNumber, CultureInfo.InvariantCulture, out rawHandle)
                : ulong.TryParse(value, NumberStyles.Integer, CultureInfo.InvariantCulture, out rawHandle);
            if (!parsed)
            {
                reason = "The native viewport HWND must be a decimal or 0x-prefixed hexadecimal value.";
                return false;
            }
        }
        else
        {
            reason = "The native viewport HWND must be a number or string.";
            return false;
        }

        if (rawHandle == 0 || (IntPtr.Size == 4 && rawHandle > uint.MaxValue))
        {
            reason = "The native viewport HWND is null or does not fit this Windows process.";
            return false;
        }
        windowHandle = new IntPtr(unchecked((long)rawHandle));
        identity = string.Join("|", host, document, session,
            windowHandle.ToInt64().ToString("X", CultureInfo.InvariantCulture),
            processId.ToString(CultureInfo.InvariantCulture));
        reason = "";
        return true;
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

    private void Window_Closing(object? sender, System.ComponentModel.CancelEventArgs e)
    {
        _timer.Stop();
        _bimCraft?.Dispose();
        _bimCraft = null;
        _runtime.Dispose();
    }
}
