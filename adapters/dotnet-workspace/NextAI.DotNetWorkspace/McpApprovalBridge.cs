using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Windows;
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
            if (RequiredString(root, "schema_version") != "nextai.mcp-action-proposal.v1" ||
                !string.Equals(RequiredString(root, "request_id"), requestId, StringComparison.Ordinal) ||
                RequiredString(root, "state") != "awaiting_local_approval")
                throw new InvalidDataException("The MCP approval proposal schema, ID or state is invalid.");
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
