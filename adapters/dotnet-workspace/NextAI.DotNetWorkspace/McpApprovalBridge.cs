using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Controls;
using MessageBox = System.Windows.MessageBox;

namespace NextAI.DotNetWorkspace;

/// <summary>
/// Local approval boundary for MCP-originated actions.
/// MCP can request a typed operation, but the Windows user must approve it here
/// before the normal schema-checked native host handoff is created.
/// </summary>
public static class McpApprovalBridge
{
    private static readonly string[] Hosts = { "autocad", "revit", "freecad", "bimcraft" };

    private static string McpRoot => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "NextAI", "mcp");

    private static string PendingDirectory => Path.Combine(McpRoot, "pending");
    private static string ProcessingDirectory => Path.Combine(McpRoot, "processing");
    private static string ResultsDirectory => Path.Combine(McpRoot, "results");

    /// <summary>
    /// Processes at most one proposal on the UI thread. Returns true when a proposal
    /// was handled. A proposal never changes a CAD/BIM document before the user says Yes.
    /// </summary>
    public static bool ProcessNextPendingRequest(Window? owner = null)
    {
        if (!Directory.Exists(PendingDirectory)) return false;
        Directory.CreateDirectory(ProcessingDirectory);
        Directory.CreateDirectory(ResultsDirectory);

        string? selected = Directory.GetFiles(PendingDirectory, "*.json")
            .OrderBy(path => path, StringComparer.Ordinal)
            .FirstOrDefault();
        if (selected is null) return false;

        string processingPath = Path.Combine(ProcessingDirectory, Path.GetFileName(selected));
        try
        {
            File.Move(selected, processingPath);
        }
        catch (IOException)
        {
            return false;
        }

        string requestId = Path.GetFileNameWithoutExtension(processingPath);
        try
        {
            if (!Regex.IsMatch(requestId, "^[0-9a-f]{32}$", RegexOptions.CultureInvariant))
                throw new InvalidDataException("The MCP approval request has an invalid request ID.");

            using JsonDocument request = JsonDocument.Parse(File.ReadAllText(processingPath, Encoding.UTF8));
            JsonElement root = request.RootElement;
            string proposalSchema = RequiredString(root, "schema_version");
            if (!string.Equals(RequiredString(root, "request_id"), requestId, StringComparison.Ordinal) ||
                RequiredString(root, "state") != "awaiting_local_approval")
                throw new InvalidDataException("The MCP approval proposal schema, ID or state is invalid.");
            if (proposalSchema == "nextai.mcp-action-sequence-proposal.v1")
            {
                ProcessSequenceProposal(root, requestId, owner);
                return true;
            }
            if (proposalSchema != "nextai.mcp-action-proposal.v1")
                throw new InvalidDataException("The MCP approval proposal schema version is unsupported.");
            string host = RequiredString(root, "host_id").ToLowerInvariant();
            if (!Hosts.Contains(host, StringComparer.Ordinal))
                throw new InvalidDataException("The MCP request targets an unsupported native host.");

            string toolId = RequiredString(root, "tool_id");
            string applicationVersion = RequiredString(root, "application_version");
            string documentId = RequiredString(root, "document_id");
            string schemaHash = RequiredString(root, "schema_hash");
            string summary = OptionalString(root, "action_summary");
            if (!root.TryGetProperty("arguments", out JsonElement arguments) ||
                arguments.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException("MCP action arguments must be a JSON object.");
            string argumentsJson = arguments.GetRawText();
            if (argumentsJson.Length > 64 * 1024)
                throw new InvalidDataException("MCP action arguments exceed the 64 KB safety limit.");

            using JsonDocument status = HostHandoffStore.ReadConnectorStatus(host, maxAgeSeconds: 30)
                ?? throw new InvalidOperationException("The target native host is disconnected or its heartbeat is stale.");
            JsonElement statusRoot = status.RootElement;
            string liveVersion = RequiredString(statusRoot, "application_version");
            string liveDocument = OptionalString(statusRoot, "document_id");
            string liveSession = OptionalString(statusRoot, "session_id");
            string proposedSession = OptionalString(root, "session_id");
            if (proposedSession.Length > 0 &&
                !string.Equals(liveSession, proposedSession, StringComparison.Ordinal))
                throw new InvalidOperationException("The native application session changed after the MCP proposal was created.");
            if (!string.Equals(liveVersion, applicationVersion, StringComparison.Ordinal))
                throw new InvalidOperationException("The native application version changed after the MCP proposal was created.");
            if (!string.Equals(liveDocument, documentId, StringComparison.Ordinal))
                throw new InvalidOperationException("The active CAD/BIM document changed after the MCP proposal was created.");

            if (!statusRoot.TryGetProperty("available_native_tools", out JsonElement tools) ||
                tools.ValueKind != JsonValueKind.Array)
                throw new InvalidOperationException("The selected host has not published live typed native tools.");

            JsonElement selectedTool = default;
            foreach (JsonElement tool in tools.EnumerateArray())
            {
                if (tool.ValueKind == JsonValueKind.Object &&
                    string.Equals(OptionalString(tool, "tool_id"), toolId, StringComparison.Ordinal))
                {
                    selectedTool = tool;
                    break;
                }
            }
            if (selectedTool.ValueKind != JsonValueKind.Object)
                throw new InvalidOperationException("The proposed tool is no longer available in the active host.");

            string actualHash = RequiredString(selectedTool, "schema_sha256");
            if (!string.Equals(actualHash, schemaHash, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("The live native tool schema changed. The proposal must be regenerated.");

            if (!selectedTool.TryGetProperty("schema", out JsonElement schema) ||
                schema.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException("The active native tool has no valid input schema.");

            HostHandoffStore.ValidateNativeToolArguments(arguments, schema);

            string displaySummary = string.IsNullOrWhiteSpace(summary)
                ? "An external assistant has proposed a native CAD/BIM action."
                : summary.Trim();
            if (displaySummary.Length > 800) displaySummary = displaySummary[..800];

            string message =
                "NextAI has received an MCP action proposal. Nothing has been changed yet.\n\n" +
                "HOST: " + host.ToUpperInvariant() + " " + applicationVersion + "\n" +
                "DOCUMENT: " + documentId + "\n" +
                "TOOL: " + toolId + "\n\n" +
                "REQUEST:\n" + displaySummary + "\n\n" +
                "ARGUMENTS (validated against the current live tool schema):\n" +
                argumentsJson + "\n\n" +
                "Approve sending this operation to the native application?";

            MessageBoxResult decision = MessageBox.Show(
                owner,
                message,
                "NextAI — approve MCP native action",
                MessageBoxButton.YesNo,
                MessageBoxImage.Warning,
                MessageBoxResult.No);

            if (decision != MessageBoxResult.Yes)
            {
                WriteResult(requestId, new
                {
                    request_id = requestId,
                    status = "rejected_by_local_user",
                    host_id = host,
                    tool_id = toolId,
                    message = "The Windows user rejected the MCP proposal. No native operation was queued."
                });
                return true;
            }

            string nativeRequestId = HostHandoffStore.PublishApprovedNativeAction(
                host,
                applicationVersion,
                documentId,
                toolId,
                schemaHash,
                argumentsJson,
                requestId);

            WriteResult(requestId, new
            {
                request_id = requestId,
                status = "queued_for_native_host",
                host_id = host,
                tool_id = toolId,
                native_request_id = nativeRequestId,
                message = "The Windows user approved the proposal. The native host has been given the typed action request; execution is not yet verified."
            });
            return true;
        }
        catch (Exception ex)
        {
            WriteResult(requestId, new
            {
                request_id = requestId,
                status = "rejected_or_blocked",
                message = ex.GetBaseException().Message
            });
            return true;
        }
        finally
        {
            try { File.Delete(processingPath); } catch { }
        }
    }

    private static void ProcessSequenceProposal(JsonElement root, string requestId, Window? owner)
    {
        string host = RequiredString(root, "host_id").ToLowerInvariant();
        if (!Hosts.Contains(host, StringComparer.Ordinal))
            throw new InvalidDataException("The MCP drawing sequence targets an unsupported native host.");
        string applicationVersion = RequiredString(root, "application_version");
        string documentId = RequiredString(root, "document_id");
        string proposedSession = RequiredString(root, "session_id");
        if (!root.TryGetProperty("actions", out JsonElement actions) ||
            actions.ValueKind != JsonValueKind.Array || actions.GetArrayLength() is < 1 or > 256)
            throw new InvalidDataException("The MCP drawing sequence must contain between 1 and 256 operations.");

        using JsonDocument status = HostHandoffStore.ReadConnectorStatus(host, maxAgeSeconds: 30)
            ?? throw new InvalidOperationException("The target native host is disconnected or its heartbeat is stale.");
        JsonElement statusRoot = status.RootElement;
        if (RequiredString(statusRoot, "application_version") != applicationVersion ||
            OptionalString(statusRoot, "document_id") != documentId ||
            OptionalString(statusRoot, "session_id") != proposedSession)
            throw new InvalidOperationException("The native host version, document or session changed after the MCP sequence was prepared.");
        if (!statusRoot.TryGetProperty("available_native_tools", out JsonElement liveTools) ||
            liveTools.ValueKind != JsonValueKind.Array)
            throw new InvalidOperationException("The selected host has not published its exact live native tool catalogue.");

        var approvedActions = new System.Collections.Generic.List<object>();
        var reviewLines = new System.Collections.Generic.List<string>();
        int totalArgumentCharacters = 0;
        int index = 0;
        foreach (JsonElement action in actions.EnumerateArray())
        {
            if (action.ValueKind != JsonValueKind.Object ||
                !action.TryGetProperty("arguments", out JsonElement arguments) ||
                arguments.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException("Every MCP drawing sequence step requires typed object arguments.");
            string toolId = RequiredString(action, "tool_id");
            string schemaHash = RequiredString(action, "schema_hash");
            string summary = RequiredString(action, "summary");
            if (summary.Length > 800 ||
                !toolId.StartsWith(host + ".", StringComparison.Ordinal) ||
                !Regex.IsMatch(schemaHash, "^[0-9a-fA-F]{64}$", RegexOptions.CultureInvariant))
                throw new InvalidDataException("A drawing step has an invalid host tool ID, summary or schema hash.");

            JsonElement selectedTool = default;
            foreach (JsonElement tool in liveTools.EnumerateArray())
            {
                if (OptionalString(tool, "tool_id") == toolId)
                {
                    selectedTool = tool;
                    break;
                }
            }
            if (selectedTool.ValueKind != JsonValueKind.Object ||
                OptionalString(selectedTool, "host") != host)
                throw new InvalidOperationException("The proposed native tool is no longer available: " + toolId);
            string liveHash = RequiredString(selectedTool, "schema_sha256");
            if (!string.Equals(liveHash, schemaHash, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("The live schema hash changed for " + toolId + ". Refresh capabilities and prepare the sequence again.");
            if (!selectedTool.TryGetProperty("schema", out JsonElement schema) ||
                schema.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException("The live native tool has no typed input schema: " + toolId);
            HostHandoffStore.ValidateNativeToolArguments(arguments, schema);
            totalArgumentCharacters += arguments.GetRawText().Length;
            if (totalArgumentCharacters > 256 * 1024)
                throw new InvalidDataException("The complete approved native drawing sequence exceeds the 256 KB argument limit.");

            string idempotencyKey = Guid.NewGuid().ToString("N");
            approvedActions.Add(new
            {
                tool_id = toolId,
                schema_hash = liveHash,
                arguments = arguments.Clone(),
                idempotency_key = idempotencyKey,
                summary
            });
            reviewLines.Add(
                (index + 1).ToString(System.Globalization.CultureInfo.InvariantCulture) + ". " +
                toolId + " — " + summary + Environment.NewLine + arguments.GetRawText());
            index++;
        }

        string message =
            "An external model has proposed a complete native CAD/BIM drawing sequence. Nothing has been changed yet.\n\n" +
            "HOST: " + host.ToUpperInvariant() + " " + applicationVersion + "\n" +
            "DOCUMENT: " + documentId + "\n" +
            "OPERATIONS: " + index.ToString(System.Globalization.CultureInfo.InvariantCulture) + "\n\n" +
            string.Join(Environment.NewLine + Environment.NewLine, reviewLines) +
            "\n\nApprove the complete sequence? NextAI will execute each operation serially, revalidate the live host and schema, and wait for a successful verified receipt after every operation. The sequence is not atomic; completed earlier steps remain if a later step fails.";

        bool approvedByUser = ShowSequenceApprovalDialog(owner, message);
        if (!approvedByUser)
        {
            WriteResult(requestId, new
            {
                request_id = requestId,
                status = "rejected_by_local_user",
                host_id = host,
                action_count = index,
                message = "The Windows user rejected the complete external drawing sequence. No native operation was queued."
            });
            return;
        }

        string approvedDirectory = Path.Combine(McpRoot, "approved-sequences");
        Directory.CreateDirectory(approvedDirectory);
        var approved = new
        {
            schema_version = "nextai.mcp-approved-action-sequence.v1",
            request_id = requestId,
            host_id = host,
            application_version = applicationVersion,
            document_id = documentId,
            session_id = proposedSession,
            actions = approvedActions,
            approved_by_user = true,
            state = "approved"
        };
        string approvedPath = Path.Combine(approvedDirectory, requestId + ".json");
        string temporary = approvedPath + "." + Guid.NewGuid().ToString("N") + ".tmp";
        File.WriteAllText(temporary, JsonSerializer.Serialize(approved,
            new JsonSerializerOptions { WriteIndented = true }), new UTF8Encoding(false));
        File.Move(temporary, approvedPath);
        WriteResult(requestId, new
        {
            request_id = requestId,
            status = "approved_sequence_ready",
            host_id = host,
            action_count = index,
            message = "The Windows user approved the sequence. It is ready for serial execution; no native operation is yet verified."
        });
    }

    private static bool ShowSequenceApprovalDialog(Window? owner, string content)
    {
        var dialog = new Window
        {
            Title = "NextAI — review and approve native drawing sequence",
            Width = 900,
            Height = 680,
            MinWidth = 620,
            MinHeight = 420,
            ResizeMode = ResizeMode.CanResize,
            WindowStartupLocation = owner is null
                ? WindowStartupLocation.CenterScreen
                : WindowStartupLocation.CenterOwner,
            ShowInTaskbar = false
        };
        if (owner is not null) dialog.Owner = owner;

        var layout = new Grid { Margin = new Thickness(14) };
        layout.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        layout.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

        var review = new TextBox
        {
            Text = content,
            IsReadOnly = true,
            AcceptsReturn = true,
            TextWrapping = TextWrapping.Wrap,
            VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
            HorizontalScrollBarVisibility = ScrollBarVisibility.Auto,
            FontFamily = new System.Windows.Media.FontFamily("Consolas"),
            FontSize = 13,
            Padding = new Thickness(10),
            Margin = new Thickness(0, 0, 0, 12)
        };
        Grid.SetRow(review, 0);
        layout.Children.Add(review);

        var buttons = new StackPanel
        {
            Orientation = Orientation.Horizontal,
            HorizontalAlignment = HorizontalAlignment.Right
        };
        var decline = new Button
        {
            Content = "Decline",
            Width = 112,
            Height = 34,
            Margin = new Thickness(0, 0, 8, 0),
            IsCancel = true
        };
        var approve = new Button
        {
            Content = "Approve complete sequence",
            Width = 210,
            Height = 34,
            IsDefault = true
        };
        decline.Click += (_, _) => dialog.DialogResult = false;
        approve.Click += (_, _) => dialog.DialogResult = true;
        buttons.Children.Add(decline);
        buttons.Children.Add(approve);
        Grid.SetRow(buttons, 1);
        layout.Children.Add(buttons);
        dialog.Content = layout;
        return dialog.ShowDialog() == true;
    }

    public static bool TryClaimNextApprovedSequence(
        string hostId, out string requestId, out string actionsJson)
    {
        requestId = string.Empty;
        actionsJson = string.Empty;
        string host = hostId.ToLowerInvariant();
        if (!Hosts.Contains(host, StringComparer.Ordinal))
            throw new ArgumentOutOfRangeException(nameof(hostId), "Unsupported native host.");

        string approvedDirectory = Path.Combine(McpRoot, "approved-sequences");
        string processingDirectory = Path.Combine(McpRoot, "processing-sequences");
        if (!Directory.Exists(approvedDirectory)) return false;
        Directory.CreateDirectory(processingDirectory);
        foreach (string path in Directory.GetFiles(approvedDirectory, "*.json")
                     .OrderBy(item => item, StringComparer.Ordinal))
        {
            string processingPath = Path.Combine(processingDirectory, Path.GetFileName(path));
            try { File.Move(path, processingPath); }
            catch (IOException) { continue; }

            try
            {
                using JsonDocument document = JsonDocument.Parse(File.ReadAllText(processingPath, Encoding.UTF8));
                JsonElement root = document.RootElement;
                string claimedHost = RequiredString(root, "host_id");
                if (claimedHost != host)
                {
                    File.Move(processingPath, path);
                    continue;
                }
                if (RequiredString(root, "schema_version") != "nextai.mcp-approved-action-sequence.v1" ||
                    RequiredString(root, "state") != "approved" ||
                    root.GetProperty("approved_by_user").ValueKind != JsonValueKind.True)
                    throw new InvalidDataException("The approved MCP sequence failed its local approval contract.");
                JsonElement actions = root.GetProperty("actions");
                if (actions.ValueKind != JsonValueKind.Array || actions.GetArrayLength() is < 1 or > 256)
                    throw new InvalidDataException("The approved MCP sequence contains an invalid number of operations.");
                requestId = RequiredString(root, "request_id");
                actionsJson = actions.GetRawText();
                WriteResult(requestId, new
                {
                    request_id = requestId,
                    status = "executing_native_sequence",
                    host_id = host,
                    action_count = actions.GetArrayLength(),
                    message = "NextAI Desktop is executing the approved sequence serially and waiting for verified native receipts."
                });
                return true;
            }
            catch
            {
                try { File.Delete(processingPath); } catch { }
                throw;
            }
        }
        return false;
    }

    public static void CompleteApprovedSequence(
        string requestId, string status, string message, int completedActions)
    {
        if (!Regex.IsMatch(requestId, "^[0-9a-f]{32}$", RegexOptions.CultureInvariant))
            throw new InvalidDataException("Approved MCP sequence ID is invalid.");
        if (status is not ("succeeded" or "failed" or "blocked"))
            throw new ArgumentOutOfRangeException(nameof(status));
        WriteResult(requestId, new
        {
            request_id = requestId,
            status,
            completed_actions = completedActions,
            message
        });
        string processingPath = Path.Combine(
            McpRoot, "processing-sequences", requestId + ".json");
        try { File.Delete(processingPath); } catch { }
    }

    private static void WriteResult(string requestId, object value)
    {
        string path = Path.Combine(ResultsDirectory, requestId + ".json");
        string temp = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        Directory.CreateDirectory(ResultsDirectory);
        File.WriteAllText(temp, JsonSerializer.Serialize(value, new JsonSerializerOptions
        {
            WriteIndented = true
        }), new UTF8Encoding(false));
        if (File.Exists(path)) File.Replace(temp, path, null, true);
        else File.Move(temp, path);
    }

    private static string RequiredString(JsonElement value, string property)
    {
        string result = OptionalString(value, property);
        if (string.IsNullOrWhiteSpace(result))
            throw new InvalidDataException("MCP proposal is missing required field: " + property);
        return result;
    }

    private static string OptionalString(JsonElement value, string property)
    {
        return value.ValueKind == JsonValueKind.Object &&
            value.TryGetProperty(property, out JsonElement node) &&
            node.ValueKind == JsonValueKind.String
                ? node.GetString() ?? string.Empty
                : string.Empty;
    }
}
