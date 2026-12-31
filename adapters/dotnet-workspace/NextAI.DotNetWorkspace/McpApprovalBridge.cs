using System;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Security.Cryptography;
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

            FloorPlanEditApprovalContext? floorPlanEdit = null;
            string message;
            if (toolId == "autocad.apply_floor_plan_edit")
            {
                floorPlanEdit = ValidateFloorPlanEditProposal(arguments, host, applicationVersion, liveSession, documentId);
                message =
                    "NEXTAI FLOOR-PLAN EDIT PREVIEW — NOTHING HAS BEEN CHANGED\n\n" +
                    "HOST: AUTOCAD " + applicationVersion + "\n" +
                    "DOCUMENT: " + documentId + "\n" +
                    "REQUEST: " + displaySummary + "\n\n" +
                    floorPlanEdit.ReviewText + "\n\n" +
                    "APPROVAL EFFECT: one AutoCAD DWG transaction will replace only the old floor-plan objects belonging to the selected verified NextAI receipt. AutoCAD checks the live drawing revision and verifies the new objects and revision before commit. Undo restores the old objects only while no later drawing edits have been made. The drawing is not saved automatically.\n\n" +
                    "Approve this floor-plan edit?";
            }
            else
            {
                message =
                    "NextAI has received an MCP action proposal. Nothing has been changed yet.\n\n" +
                    "HOST: " + host.ToUpperInvariant() + " " + applicationVersion + "\n" +
                    "DOCUMENT: " + documentId + "\n" +
                    "TOOL: " + toolId + "\n\n" +
                    "REQUEST:\n" + displaySummary + "\n\n" +
                    "ARGUMENTS (validated against the current live tool schema):\n" +
                    argumentsJson + "\n\n" +
                    "Approve sending this operation to the native application?";
            }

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

            if (floorPlanEdit is not null)
            {
                argumentsJson = FinalizeFloorPlanEditArguments(floorPlanEdit);
                using JsonDocument finalizedArguments = JsonDocument.Parse(argumentsJson);
                HostHandoffStore.ValidateNativeToolArguments(finalizedArguments.RootElement, schema);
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

    private sealed class FloorPlanEditApprovalContext
    {
        public string TargetRequestId { get; init; } = string.Empty;
        public Dictionary<string, object?> PermitPayload { get; init; } = new(StringComparer.Ordinal);
        public string ReviewText { get; init; } = string.Empty;
    }

    private static FloorPlanEditApprovalContext ValidateFloorPlanEditProposal(
        JsonElement arguments, string host, string applicationVersion, string activeSessionId, string activeDocumentId)
    {
        if (host != "autocad")
            throw new InvalidDataException("The first floor-plan edit approval route is AutoCAD-only.");
        string targetRequestId = RequiredString(arguments, "target_request_id").ToLowerInvariant();
        string permitJson = RequiredString(arguments, "permit_json");
        if (permitJson.Length > 60_000)
            throw new InvalidDataException("The floor-plan edit permit exceeds the native action argument ceiling.");

        using JsonDocument permitDocument = JsonDocument.Parse(permitJson);
        JsonElement permit = permitDocument.RootElement;
        string permitHash = RequiredString(permit, "permit_sha256").ToLowerInvariant();
        string previewId = RequiredString(permit, "preview_id").ToLowerInvariant();
        string documentId = RequiredString(permit, "document_id");
        string baseRevision = RequiredString(permit, "base_revision_sha256").ToLowerInvariant();
        string beforePlanHash = RequiredString(permit, "before_plan_sha256").ToLowerInvariant();
        string afterPlanHash = RequiredString(permit, "after_plan_sha256").ToLowerInvariant();
        string compressedAfterPlan = RequiredString(permit, "after_plan_deflate_base64");
        if (RequiredString(permit, "host_id") != "autocad" ||
            !string.Equals(documentId, activeDocumentId, StringComparison.Ordinal))
            throw new InvalidOperationException("The floor-plan edit permit belongs to a different host or active DWG.");
        if (permit.GetProperty("explicit_user_approval").ValueKind != JsonValueKind.False ||
            permit.GetProperty("native_apply_permitted").ValueKind != JsonValueKind.False ||
            permit.GetProperty("single_use").ValueKind != JsonValueKind.True ||
            permit.GetProperty("transaction_required").ValueKind != JsonValueKind.True)
            throw new InvalidDataException("The MCP proposal must contain an unapproved, transaction-bound, single-use edit permit.");
        foreach (string hash in new[] { permitHash, previewId, baseRevision, beforePlanHash, afterPlanHash })
            if (!Regex.IsMatch(hash, "^[0-9a-f]{64}$", RegexOptions.CultureInvariant))
                throw new InvalidDataException("The floor-plan edit permit contains an invalid SHA-256 value.");
        if (compressedAfterPlan.Length is < 8 or > 58_000)
            throw new InvalidDataException("The compressed replacement plan exceeds the permitted size.");

        var permitPayload = new Dictionary<string, object?>(StringComparer.Ordinal)
        {
            ["preview_id"] = previewId,
            ["host_id"] = "autocad",
            ["document_id"] = documentId,
            ["base_revision_sha256"] = baseRevision,
            ["before_plan_sha256"] = beforePlanHash,
            ["after_plan_sha256"] = afterPlanHash,
            ["after_plan_deflate_base64"] = compressedAfterPlan,
            ["explicit_user_approval"] = false
        };
        using JsonDocument payloadDocument = JsonDocument.Parse(JsonSerializer.Serialize(permitPayload));
        if (!string.Equals(HostHandoffStore.CanonicalJsonSha256(payloadDocument.RootElement), permitHash, StringComparison.Ordinal))
            throw new InvalidDataException("The unapproved floor-plan permit hash does not match its payload.");

        using JsonDocument targetReceipt = HostHandoffStore.ReadNativeActionResult(targetRequestId)
            ?? throw new InvalidOperationException("The source floor-plan receipt no longer exists.");
        JsonElement targetRoot = targetReceipt.RootElement;
        JsonElement targetRequest = targetRoot.GetProperty("request");
        JsonElement targetResult = targetRoot.GetProperty("result");
        string targetTool = RequiredString(targetResult, "tool_id");
        if (RequiredString(targetRequest, "request_id") != targetRequestId ||
            RequiredString(targetResult, "request_id") != targetRequestId ||
            RequiredString(targetRequest, "host_version") != applicationVersion ||
            RequiredString(targetRequest, "session_id") != activeSessionId ||
            RequiredString(targetRequest, "host_id") != "autocad" ||
            RequiredString(targetResult, "host_id") != "autocad" ||
            RequiredString(targetRequest, "document_id") != documentId ||
            RequiredString(targetResult, "document_id") != documentId ||
            RequiredString(targetResult, "status") != "succeeded" ||
            targetResult.GetProperty("verified").ValueKind != JsonValueKind.True ||
            targetTool is not ("autocad.create_floor_plan" or "autocad.apply_floor_plan_edit"))
            throw new InvalidOperationException("The source receipt is not a verified prior NextAI floor-plan operation in this DWG.");
        string sourcePlanJson = targetTool == "autocad.create_floor_plan"
            ? RequiredString(targetRequest.GetProperty("arguments"), "floor_plan_json")
            : RequiredString(targetResult, "floor_plan_canonical_json");
        using JsonDocument sourcePlan = JsonDocument.Parse(sourcePlanJson);
        if (!string.Equals(HostHandoffStore.CanonicalJsonSha256(sourcePlan.RootElement), beforePlanHash, StringComparison.Ordinal))
            throw new InvalidOperationException("The permit's before-plan hash does not match the selected native receipt.");
        if (!string.Equals(RequiredString(targetResult, "document_revision_sha256"), baseRevision, StringComparison.Ordinal))
            throw new InvalidOperationException("The source receipt's drawing revision does not match this edit preview.");
        if (!targetResult.TryGetProperty("native_object_ids", out JsonElement oldIds) ||
            oldIds.ValueKind != JsonValueKind.Array || oldIds.GetArrayLength() is < 1 or > 5000)
            throw new InvalidDataException("The source receipt contains no bounded set of prior native floor-plan objects.");

        byte[] compressedBytes;
        try { compressedBytes = Convert.FromBase64String(compressedAfterPlan); }
        catch (FormatException exception)
        {
            throw new InvalidDataException("The compressed replacement plan is not valid Base64.", exception);
        }
        byte[] afterPlanBytes = DecompressDeflate(compressedBytes, 4_000_000);
        string afterPlanJson = new UTF8Encoding(false, true).GetString(afterPlanBytes);
        string afterPlanSha = Sha256Hex(afterPlanBytes);
        if (!string.Equals(afterPlanSha, afterPlanHash, StringComparison.Ordinal))
            throw new InvalidDataException("The compressed replacement plan does not match its approved SHA-256.");
        using JsonDocument afterPlan = JsonDocument.Parse(afterPlanJson);
        if (!string.Equals(HostHandoffStore.CanonicalJson(afterPlan.RootElement), afterPlanJson, StringComparison.Ordinal))
            throw new InvalidDataException("The replacement plan is not in the canonical JSON form required by the native verifier.");
        if (!string.Equals(HostHandoffStore.CanonicalJsonSha256(afterPlan.RootElement), afterPlanHash, StringComparison.Ordinal))
            throw new InvalidDataException("The replacement plan's canonical hash does not match the permit.");

        JsonElement envelope = afterPlan.RootElement.GetProperty("envelope");
        double width = envelope.GetProperty("width_mm").GetDouble();
        double depth = envelope.GetProperty("depth_mm").GetDouble();
        int rooms = afterPlan.RootElement.GetProperty("rooms").GetArrayLength();
        int openings = afterPlan.RootElement.TryGetProperty("openings", out JsonElement openingList) &&
            openingList.ValueKind == JsonValueKind.Array ? openingList.GetArrayLength() : 0;
        string roomDiffText = BuildFloorPlanRoomDiff(sourcePlan.RootElement, afterPlan.RootElement);
        string reviewText =
            "SOURCE RECEIPT: " + targetRequestId + "\n" +
            "PREVIEW ID: " + previewId + "\n" +
            "FLOOR PLATE: " + width.ToString("0.###", System.Globalization.CultureInfo.InvariantCulture) +
            " × " + depth.ToString("0.###", System.Globalization.CultureInfo.InvariantCulture) + " mm\n" +
            "ROOMS AFTER EDIT: " + rooms.ToString(System.Globalization.CultureInfo.InvariantCulture) + "\n" +
            "OPENINGS AFTER EDIT: " + openings.ToString(System.Globalization.CultureInfo.InvariantCulture) + "\n\n" +
            "ROOM-LEVEL CHANGE SUMMARY:\n" + roomDiffText + "\n\n" +
            "BEFORE PLAN SHA-256: " + beforePlanHash + "\n" +
            "AFTER PLAN SHA-256: " + afterPlanHash;

        return new FloorPlanEditApprovalContext
        {
            TargetRequestId = targetRequestId,
            PermitPayload = permitPayload,
            ReviewText = reviewText
        };
    }

    private static string BuildFloorPlanRoomDiff(JsonElement beforePlan, JsonElement afterPlan)
    {
        if (!beforePlan.TryGetProperty("rooms", out JsonElement beforeRooms) ||
            beforeRooms.ValueKind != JsonValueKind.Array ||
            !afterPlan.TryGetProperty("rooms", out JsonElement afterRooms) ||
            afterRooms.ValueKind != JsonValueKind.Array)
            throw new InvalidDataException("Both approved floor-plan versions must contain room arrays.");

        var beforeById = beforeRooms.EnumerateArray().ToDictionary(
            room => RequiredString(room, "id"), room => room, StringComparer.Ordinal);
        var afterById = afterRooms.EnumerateArray().ToDictionary(
            room => RequiredString(room, "id"), room => room, StringComparer.Ordinal);
        var changes = new List<string>();
        int added = 0, removed = 0, updated = 0;

        foreach (JsonElement room in afterRooms.EnumerateArray())
        {
            string id = RequiredString(room, "id");
            string name = OptionalString(room, "name");
            string displayName = string.IsNullOrWhiteSpace(name) ? id : name;
            if (!beforeById.TryGetValue(id, out JsonElement previous))
            {
                added++;
                changes.Add("ADDED " + displayName + " [" + id + "] — " + DescribeRoomRect(room));
                continue;
            }

            var details = new List<string>();
            string oldName = OptionalString(previous, "name");
            if (!string.Equals(oldName, name, StringComparison.Ordinal))
                details.Add("name " + Quote(oldName) + " → " + Quote(name));
            string oldType = OptionalString(previous, "space_type");
            string newType = OptionalString(room, "space_type");
            if (!string.Equals(oldType, newType, StringComparison.Ordinal))
                details.Add("function " + Quote(oldType) + " → " + Quote(newType));
            if (!RoomRectEquals(previous, room))
                details.Add("bounds " + DescribeRoomRect(previous) + " → " + DescribeRoomRect(room));
            if (!RoomOptionalNumberEquals(previous, room, "target_area_m2"))
                details.Add("target area " + DescribeOptionalRoomNumber(previous, "target_area_m2") +
                    " → " + DescribeOptionalRoomNumber(room, "target_area_m2"));
            if (details.Count > 0)
            {
                updated++;
                changes.Add("UPDATED " + displayName + " [" + id + "] — " + string.Join("; ", details));
            }
        }

        foreach (JsonElement room in beforeRooms.EnumerateArray())
        {
            string id = RequiredString(room, "id");
            if (!afterById.ContainsKey(id))
            {
                removed++;
                string name = OptionalString(room, "name");
                changes.Add("REMOVED " + (string.IsNullOrWhiteSpace(name) ? id : name) + " [" + id + "]");
            }
        }

        string summary = "Added: " + added.ToString(System.Globalization.CultureInfo.InvariantCulture) +
            ", removed: " + removed.ToString(System.Globalization.CultureInfo.InvariantCulture) +
            ", updated: " + updated.ToString(System.Globalization.CultureInfo.InvariantCulture) + ".";
        if (changes.Count == 0)
            return summary + "\nNo room identity, function, target-area or rectangular-bound changes detected. Opening changes are represented by the before/after opening counts above.";

        const int maximumDisplayedChanges = 12;
        string visible = string.Join("\n", changes.Take(maximumDisplayedChanges));
        int remaining = changes.Count - maximumDisplayedChanges;
        if (remaining > 0)
            visible += "\n…and " + remaining.ToString(System.Globalization.CultureInfo.InvariantCulture) + " more room changes.";
        return summary + "\n" + visible + "\nOpening changes are represented by the before/after opening counts above.";
    }

    private static bool RoomRectEquals(JsonElement first, JsonElement second)
    {
        if (!first.TryGetProperty("rect", out JsonElement firstRect) ||
            firstRect.ValueKind != JsonValueKind.Object ||
            !second.TryGetProperty("rect", out JsonElement secondRect) ||
            secondRect.ValueKind != JsonValueKind.Object)
            return false;
        foreach (string property in new[] { "x_mm", "y_mm", "width_mm", "depth_mm" })
        {
            if (!firstRect.TryGetProperty(property, out JsonElement firstValue) ||
                !firstValue.TryGetDouble(out double firstNumber) ||
                !secondRect.TryGetProperty(property, out JsonElement secondValue) ||
                !secondValue.TryGetDouble(out double secondNumber) ||
                double.IsNaN(firstNumber) || double.IsInfinity(firstNumber) ||
                double.IsNaN(secondNumber) || double.IsInfinity(secondNumber) ||
                Math.Abs(firstNumber - secondNumber) > 0.001)
                return false;
        }
        return true;
    }

    private static bool RoomOptionalNumberEquals(JsonElement first, JsonElement second, string property)
    {
        bool firstHas = first.TryGetProperty(property, out JsonElement firstValue) && firstValue.ValueKind == JsonValueKind.Number;
        bool secondHas = second.TryGetProperty(property, out JsonElement secondValue) && secondValue.ValueKind == JsonValueKind.Number;
        if (firstHas != secondHas) return false;
        if (!firstHas) return true;
        return firstValue.TryGetDouble(out double firstNumber) && secondValue.TryGetDouble(out double secondNumber) &&
            !double.IsNaN(firstNumber) && !double.IsInfinity(firstNumber) &&
            !double.IsNaN(secondNumber) && !double.IsInfinity(secondNumber) &&
            Math.Abs(firstNumber - secondNumber) <= 0.001;
    }

    private static string DescribeRoomRect(JsonElement room)
    {
        if (!room.TryGetProperty("rect", out JsonElement rect) || rect.ValueKind != JsonValueKind.Object)
            return "bounds unavailable";
        string[] fields = { "x_mm", "y_mm", "width_mm", "depth_mm" };
        var values = new List<string>();
        foreach (string field in fields)
        {
            if (!rect.TryGetProperty(field, out JsonElement value) ||
                !value.TryGetDouble(out double number) ||
                double.IsNaN(number) || double.IsInfinity(number))
                return "bounds unavailable";
            values.Add(number.ToString("0.###", System.Globalization.CultureInfo.InvariantCulture));
        }
        return "x=" + values[0] + ", y=" + values[1] + ", w=" + values[2] + ", d=" + values[3] + " mm";
    }

    private static string DescribeOptionalRoomNumber(JsonElement room, string property)
    {
        if (!room.TryGetProperty(property, out JsonElement value) || value.ValueKind == JsonValueKind.Null)
            return "not specified";
        if (!value.TryGetDouble(out double number) || double.IsNaN(number) || double.IsInfinity(number))
            return "invalid";
        return number.ToString("0.###", System.Globalization.CultureInfo.InvariantCulture) + " m²";
    }

    private static string Quote(string value) => string.IsNullOrWhiteSpace(value) ? "(blank)" : "'" + value + "'";

    private static string FinalizeFloorPlanEditArguments(FloorPlanEditApprovalContext context)
    {
        var approvedPayload = new Dictionary<string, object?>(context.PermitPayload, StringComparer.Ordinal)
        {
            ["explicit_user_approval"] = true
        };
        using JsonDocument payloadDocument = JsonDocument.Parse(JsonSerializer.Serialize(approvedPayload));
        string permitHash = HostHandoffStore.CanonicalJsonSha256(payloadDocument.RootElement);
        var finalizedPermit = new Dictionary<string, object?>(approvedPayload, StringComparer.Ordinal)
        {
            ["permit_sha256"] = permitHash,
            ["native_apply_permitted"] = true,
            ["single_use"] = true,
            ["transaction_required"] = true
        };
        string permitJson = JsonSerializer.Serialize(finalizedPermit);
        return JsonSerializer.Serialize(new
        {
            target_request_id = context.TargetRequestId,
            permit_json = permitJson
        });
    }

    private static byte[] DecompressDeflate(byte[] compressed, int maximumOutputBytes)
    {
        using var input = new MemoryStream(compressed, writable: false);
        using var deflate = new DeflateStream(input, CompressionMode.Decompress, leaveOpen: false);
        using var output = new MemoryStream();
        byte[] buffer = new byte[81920];
        int read;
        while ((read = deflate.Read(buffer, 0, buffer.Length)) > 0)
        {
            if (output.Length + read > maximumOutputBytes)
                throw new InvalidDataException("The decompressed floor plan exceeds the 4 MB safety limit.");
            output.Write(buffer, 0, read);
        }
        return output.ToArray();
    }

    private static string Sha256Hex(byte[] bytes)
    {
        using SHA256 sha = SHA256.Create();
        return BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-", string.Empty).ToLowerInvariant();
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
