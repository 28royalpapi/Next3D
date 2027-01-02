using System;
using System.Collections.Generic;
using System.Globalization;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Text.Encodings.Web;
using System.Security.Cryptography;
using System.Text.RegularExpressions;

namespace NextAI.DotNetWorkspace;

/// <summary>
/// Per-user local handoff shared by the standalone assistant and four native host adapters.
/// Queuing a proposal is not a receipt that native geometry has been created.
/// </summary>
public static class HostHandoffStore
{
    public const string SchemaVersion = "1.0.0";
    private static readonly string[] Hosts = { "autocad", "revit", "freecad", "bimcraft" };

    public static string RootDirectory
    {
        get
        {
            string basePath = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (string.IsNullOrWhiteSpace(basePath))
                basePath = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "AppData", "Local");
            return Path.Combine(basePath, "NextAI", "handoff");
        }
    }

    public static string ValidateHost(string hostId)
    {
        string host = (hostId ?? string.Empty).Trim().ToLowerInvariant();
        if (!Hosts.Contains(host, StringComparer.Ordinal))
            throw new ArgumentException("Unsupported NextAI host: " + hostId, nameof(hostId));
        return host;
    }

    private static void AtomicWrite(string path, string json)
    {
        string directory = Path.GetDirectoryName(path)!;
        Directory.CreateDirectory(directory);
        string temp = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        File.WriteAllText(temp, json, new UTF8Encoding(false));
        if (File.Exists(path)) File.Replace(temp, path, null, true);
        else File.Move(temp, path);
    }

    public static void WriteConnectorStatus(string hostId, string productName, string applicationVersion,
        string adapterId, string adapterVersion, bool connected = true, object? nativeUiCatalog = null,
        IReadOnlyList<object>? availableNativeTools = null, string? documentId = null, string? sessionId = null)
    {
        string host = ValidateHost(hostId);
        var value = new
        {
            schema_version = SchemaVersion, host_id = host, product_name = productName,
            application_version = applicationVersion, adapter_id = adapterId,
            adapter_version = adapterVersion, operating_system = "windows",
            status = connected ? "connected" : "disconnected",
            session_id = connected ? (sessionId ?? (host + ":" + adapterId + ":" + applicationVersion + ":" +
                Environment.MachineName + ":" + Process.GetCurrentProcess().Id.ToString(CultureInfo.InvariantCulture))) : null,
            document_id = connected ? (documentId ?? string.Empty) : null,
            available_native_tools = connected ? availableNativeTools : null,
            // Read-only UI observations are supplied to the local model as context,
            // never promoted to executable capabilities.
            native_ui_catalog = connected ? nativeUiCatalog : null,
            last_seen_utc = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture)
        };
        string path = Path.Combine(RootDirectory, "connectors", host + ".json");
        AtomicWrite(path, JsonSerializer.Serialize(value, new JsonSerializerOptions { WriteIndented = true }));
    }

    public static JsonDocument? ReadConnectorStatus(string hostId, int maxAgeSeconds = 20)
    {
        string host = ValidateHost(hostId);
        string path = Path.Combine(RootDirectory, "connectors", host + ".json");
        try
        {
            using JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8));
            JsonElement root = doc.RootElement;
            if (root.GetProperty("schema_version").GetString() != SchemaVersion ||
                root.GetProperty("host_id").GetString() != host ||
                root.GetProperty("status").GetString() != "connected") return null;
            DateTimeOffset seen = DateTimeOffset.Parse(root.GetProperty("last_seen_utc").GetString()!, CultureInfo.InvariantCulture);
            double age = (DateTimeOffset.UtcNow - seen).TotalSeconds;
            if (age < 0 || age > maxAgeSeconds) return null;
            return JsonDocument.Parse(root.GetRawText());
        }
        catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException ||
            ex is JsonException || ex is KeyNotFoundException || ex is FormatException || ex is ArgumentException)
        {
            return null;
        }
    }


    /// <summary>
    /// Creates a typed native action only from the active host's recently published live tool registry.
    /// This queues a request; it is not evidence that the host executed it.
    /// </summary>
    public static string PublishApprovedNativeAction(string hostId, string applicationVersion,
        string documentId, string toolId, string schemaHash, string argumentsJson, string? requestedIdempotencyKey = null)
    {
        string host = ValidateHost(hostId);
        using JsonDocument status = ReadConnectorStatus(host, maxAgeSeconds: 30)
            ?? throw new InvalidOperationException("The target native application is not connected or its tool registry is stale.");
        JsonElement statusRoot = status.RootElement;
        string liveVersion = statusRoot.GetProperty("application_version").GetString() ?? "";
        string liveDocument = statusRoot.TryGetProperty("document_id", out JsonElement docNode)
            ? docNode.GetString() ?? "" : "";
        string liveSession = statusRoot.TryGetProperty("session_id", out JsonElement sessionNode)
            ? sessionNode.GetString() ?? "" : "";
        if (!string.Equals(liveVersion, applicationVersion, StringComparison.Ordinal))
            throw new InvalidOperationException("The requested host version no longer matches the connected native application.");
        if (!string.Equals(liveDocument, documentId, StringComparison.Ordinal))
            throw new InvalidOperationException("The active native document changed. Refresh host context before executing this action.");
        if (!statusRoot.TryGetProperty("available_native_tools", out JsonElement tools) ||
            tools.ValueKind != JsonValueKind.Array)
            throw new InvalidOperationException("The connected host has not published a live executable native-tool registry.");

        JsonElement selected = default;
        foreach (JsonElement item in tools.EnumerateArray())
        {
            if (item.ValueKind == JsonValueKind.Object &&
                item.TryGetProperty("tool_id", out JsonElement id) &&
                string.Equals(id.GetString(), toolId, StringComparison.Ordinal))
            {
                selected = item;
                break;
            }
        }
        if (selected.ValueKind != JsonValueKind.Object)
            throw new InvalidOperationException("The selected native tool is not advertised by the active host: " + toolId);
        if (!string.Equals(selected.GetProperty("host").GetString(), host, StringComparison.Ordinal))
            throw new InvalidOperationException("The selected native tool belongs to a different application.");
        string currentHash = selected.GetProperty("schema_sha256").GetString() ?? "";
        if (!string.Equals(currentHash, schemaHash, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("The native tool schema changed after NextAI planned this action. Refresh the live tool catalogue.");
        if (!selected.TryGetProperty("schema", out JsonElement schema) || schema.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("The selected native tool has no executable JSON input schema.");

        using JsonDocument arguments = JsonDocument.Parse(argumentsJson);
        if (arguments.RootElement.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("Native tool arguments must be a JSON object.");
        string? schemaError = ValidateJsonSchema(arguments.RootElement, schema, "$");
        if (schemaError != null)
            throw new InvalidDataException("Native tool arguments failed live schema validation: " + schemaError);

        bool readOnly = selected.TryGetProperty("read_only", out JsonElement readOnlyNode) &&
            readOnlyNode.ValueKind == JsonValueKind.True;
        string idempotencyKey = string.IsNullOrWhiteSpace(requestedIdempotencyKey)
            ? Guid.NewGuid().ToString("N")
            : requestedIdempotencyKey.Trim().ToLowerInvariant();
        if (idempotencyKey.Length != 32 || idempotencyKey.Any(c => !Uri.IsHexDigit(c)))
            throw new InvalidDataException("Native action idempotency_key must be a 32-character hexadecimal token.");

        string fingerprintPayload = JsonSerializer.Serialize(new
        {
            host, liveVersion, liveSession, liveDocument, toolId, schemaHash = currentHash,
            arguments = arguments.RootElement
        });
        using JsonDocument fingerprintDocument = JsonDocument.Parse(fingerprintPayload);
        string payloadHash = ComputeSchemaHash(fingerprintDocument.RootElement);
        string idempotencyDirectory = Path.Combine(RootDirectory, "native-actions", "idempotency", host);
        Directory.CreateDirectory(idempotencyDirectory);
        string idempotencyPath = Path.Combine(idempotencyDirectory, idempotencyKey + ".json");

        string requestId = Guid.NewGuid().ToString("N");
        var envelope = new
        {
            schema_version = "nextai.native-action.v1",
            request_id = requestId,
            operation_id = Guid.NewGuid().ToString("N"),
            session_id = liveSession,
            host_id = host,
            host_version = liveVersion,
            document_id = liveDocument,
            tool_id = toolId,
            schema_hash = currentHash,
            arguments = arguments.RootElement,
            approval_required = !readOnly,
            approval_status = readOnly ? "not_required" : "approved",
            idempotency_key = idempotencyKey,
            payload_hash = payloadHash,
            created_at = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture),
            state = "queued"
        };
        string envelopeJson = JsonSerializer.Serialize(envelope, new JsonSerializerOptions { WriteIndented = true });

        // CreateNew is the cross-process atomic reservation. Repeated submissions
        // with the same logical key resolve to the original request; a key reused
        // for different arguments is rejected rather than silently dropping work.
        try
        {
            using var reservation = new FileStream(idempotencyPath, FileMode.CreateNew, FileAccess.Write, FileShare.None);
            byte[] bytes = Encoding.UTF8.GetBytes(envelopeJson);
            reservation.Write(bytes, 0, bytes.Length);
            reservation.Flush(true);
        }
        catch (IOException) when (File.Exists(idempotencyPath))
        {
            using JsonDocument existing = JsonDocument.Parse(File.ReadAllText(idempotencyPath, Encoding.UTF8));
            JsonElement old = existing.RootElement;
            if (!string.Equals(old.GetProperty("payload_hash").GetString(), payloadHash, StringComparison.Ordinal))
                throw new InvalidOperationException("This idempotency key was already used for a different native action. Create a new action approval to perform a distinct operation.");
            string originalRequestId = old.GetProperty("request_id").GetString() ?? "";
            if (originalRequestId.Length != 32 || originalRequestId.Any(c => !Uri.IsHexDigit(c)))
                throw new InvalidDataException("The persisted idempotency record contains an invalid request ID.");
            string resultPath = Path.Combine(RootDirectory, "native-actions", "results", originalRequestId + ".json");
            string processingPath = Path.Combine(RootDirectory, "native-actions", "processing", host, originalRequestId + ".json");
            string pendingPath = Path.Combine(RootDirectory, "native-actions", "pending", host, originalRequestId + ".json");
            if (!File.Exists(resultPath) && !File.Exists(processingPath) && !File.Exists(pendingPath))
                AtomicWrite(pendingPath, old.GetRawText());
            return originalRequestId;
        }

        string pending = Path.Combine(RootDirectory, "native-actions", "pending", host, requestId + ".json");
        AtomicWrite(pending, envelopeJson);
        return requestId;
    }

    /// <summary>Claims the next typed action for exactly one host process.</summary>
    public static (JsonDocument Envelope, string ProcessingPath)? TryClaimNextNativeAction(
        string hostId, string? requiredRequestId = null)
    {
        string host = ValidateHost(hostId);
        using JsonDocument? status = ReadConnectorStatus(host, maxAgeSeconds: 30);
        if (status is null) return null;
        JsonElement statusRoot = status.RootElement;
        string liveSession = statusRoot.TryGetProperty("session_id", out JsonElement session)
            ? session.GetString() ?? "" : "";
        string liveVersion = statusRoot.TryGetProperty("application_version", out JsonElement versionNode)
            ? versionNode.GetString() ?? "" : "";
        string liveDocument = statusRoot.TryGetProperty("document_id", out JsonElement documentNode)
            ? documentNode.GetString() ?? "" : "";
        string pending = Path.Combine(RootDirectory, "native-actions", "pending", host);
        string processing = Path.Combine(RootDirectory, "native-actions", "processing", host);
        if (!Directory.Exists(pending)) return null;
        Directory.CreateDirectory(processing);
        foreach (string path in Directory.GetFiles(pending, "*.json").OrderBy(x => x, StringComparer.Ordinal))
        {
            if (!string.IsNullOrWhiteSpace(requiredRequestId) &&
                !string.Equals(Path.GetFileNameWithoutExtension(path), requiredRequestId, StringComparison.OrdinalIgnoreCase))
                continue;
            string target = Path.Combine(processing, Path.GetFileName(path));
            try { File.Move(path, target); } catch (IOException) { continue; }
            try
            {
                JsonDocument envelope = JsonDocument.Parse(File.ReadAllText(target, Encoding.UTF8));
                JsonElement root = envelope.RootElement;
                bool approvalRequired = root.GetProperty("approval_required").GetBoolean();
                string approvalStatus = root.GetProperty("approval_status").GetString() ?? "";
                string toolId = root.GetProperty("tool_id").GetString() ?? "";
                string expectedHash = root.GetProperty("schema_hash").GetString() ?? "";
                bool valid = root.GetProperty("schema_version").GetString() == "nextai.native-action.v1" &&
                    root.GetProperty("host_id").GetString() == host &&
                    root.GetProperty("host_version").GetString() == liveVersion &&
                    root.GetProperty("document_id").GetString() == liveDocument &&
                    root.GetProperty("session_id").GetString() == liveSession &&
                    (approvalRequired ? approvalStatus == "approved" : approvalStatus == "not_required");

                JsonElement liveTools = statusRoot.TryGetProperty("available_native_tools", out JsonElement available)
                    ? available : default;
                JsonElement selected = default;
                if (valid && liveTools.ValueKind == JsonValueKind.Array)
                {
                    foreach (JsonElement item in liveTools.EnumerateArray())
                    {
                        if (item.ValueKind == JsonValueKind.Object &&
                            item.TryGetProperty("tool_id", out JsonElement id) &&
                            string.Equals(id.GetString(), toolId, StringComparison.Ordinal))
                        {
                            selected = item;
                            break;
                        }
                    }
                }
                JsonElement inputSchema = default;
                JsonElement arguments = default;
                valid = valid && selected.ValueKind == JsonValueKind.Object &&
                    selected.TryGetProperty("host", out JsonElement selectedHost) &&
                    selectedHost.GetString() == host &&
                    selected.TryGetProperty("schema_sha256", out JsonElement selectedHash) &&
                    string.Equals(selectedHash.GetString(), expectedHash, StringComparison.OrdinalIgnoreCase) &&
                    selected.TryGetProperty("schema", out inputSchema) &&
                    root.TryGetProperty("arguments", out arguments);
                if (valid)
                {
                    string? schemaError = ValidateJsonSchema(arguments, inputSchema, "$");
                    valid = schemaError is null;
                }
                if (!valid)
                {
                    envelope.Dispose();
                    throw new InvalidDataException("Native action is stale, unapproved, schema-invalid or addressed to another host/document.");
                }
                return (envelope, target);
            }
            catch (Exception ex)
            {
                // Preserve a rejection receipt so the desktop can stop waiting and
                // explain why an approved request was not executed.
                try
                {
                    using JsonDocument rejected = JsonDocument.Parse(File.ReadAllText(target, Encoding.UTF8));
                    JsonElement rejectedRequest = rejected.RootElement;
                    string rejectedId = rejectedRequest.TryGetProperty("request_id", out JsonElement idNode)
                        ? idNode.GetString() ?? "" : "";
                    string rejectedOperationId = rejectedRequest.TryGetProperty("operation_id", out JsonElement operationNode)
                        ? operationNode.GetString() ?? "" : "";
                    if (rejectedId.Length == 32 && rejectedId.All(Uri.IsHexDigit) &&
                        !string.IsNullOrWhiteSpace(rejectedOperationId))
                    {
                        var rejection = new
                        {
                            schema_version = "nextai.native-action-receipt.v1",
                            request = rejectedRequest,
                            result = new
                            {
                                request_id = rejectedId,
                                operation_id = rejectedOperationId,
                                host_id = host,
                                status = "rejected",
                                verified = false,
                                native_operation = "not_executed",
                                native_object_ids = Array.Empty<string>(),
                                error = ex.Message,
                                saved = false,
                                save_reopen = "not_performed"
                            },
                            completed_at = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture)
                        };
                        AtomicWrite(Path.Combine(RootDirectory, "native-actions", "results", rejectedId + ".json"),
                            JsonSerializer.Serialize(rejection, new JsonSerializerOptions { WriteIndented = true }));
                    }
                }
                catch { /* malformed queue items still get removed; no unverifiable receipt is written */ }
                try { File.Delete(target); } catch { }
                throw;
            }
        }
        return null;
    }

    /// <summary>
    /// Persists an execution receipt. Mutating operations cannot be marked successful
    /// unless the host reports verified native objects and its actual native operation.
    /// </summary>
    public static void CompleteNativeAction(string requestId, string hostId, string processingPath, string resultJson)
    {
        string host = ValidateHost(hostId);
        if (requestId.Length != 32 || requestId.Any(c => !Uri.IsHexDigit(c)))
            throw new ArgumentException("Invalid native action request id.", nameof(requestId));
        using JsonDocument envelope = JsonDocument.Parse(File.ReadAllText(processingPath, Encoding.UTF8));
        using JsonDocument result = JsonDocument.Parse(resultJson);
        JsonElement action = envelope.RootElement;
        JsonElement body = result.RootElement;
        string operationId = action.GetProperty("operation_id").GetString() ?? "";
        if (action.GetProperty("request_id").GetString() != requestId ||
            action.GetProperty("host_id").GetString() != host ||
            body.GetProperty("request_id").GetString() != requestId ||
            body.GetProperty("host_id").GetString() != host ||
            body.GetProperty("operation_id").GetString() != operationId)
            throw new InvalidDataException("Native execution receipt identity does not match the queued action/operation.");
        string state = body.GetProperty("status").GetString() ?? "";
        if (state is not ("succeeded" or "failed" or "rejected"))
            throw new InvalidDataException("Native execution receipt status must be succeeded, failed or rejected.");
        if (state == "succeeded")
        {
            if (!body.TryGetProperty("verified", out JsonElement verified) || verified.ValueKind != JsonValueKind.True)
                throw new InvalidDataException("A native operation cannot be reported successful without post-execution verification.");
            if (!body.TryGetProperty("native_operation", out JsonElement operation) ||
                string.IsNullOrWhiteSpace(operation.GetString()))
                throw new InvalidDataException("A native success receipt must identify the actual host operation.");
            bool mutating = action.GetProperty("approval_required").GetBoolean();
            if (mutating && (!body.TryGetProperty("native_object_ids", out JsonElement objectIds) ||
                objectIds.ValueKind != JsonValueKind.Array || objectIds.GetArrayLength() == 0))
                throw new InvalidDataException("A mutating native success receipt must contain actual native object identifiers.");
        }
        var receipt = new
        {
            schema_version = "nextai.native-action-receipt.v1",
            request = action,
            result = body,
            completed_at = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture)
        };
        string destination = Path.Combine(RootDirectory, "native-actions", "results", requestId + ".json");
        AtomicWrite(destination, JsonSerializer.Serialize(receipt, new JsonSerializerOptions { WriteIndented = true }));
        File.Delete(processingPath);
    }

    public static JsonDocument? ReadNativeActionResult(string requestId)
    {
        if (string.IsNullOrWhiteSpace(requestId) || requestId.Length != 32 ||
            requestId.Any(c => !Uri.IsHexDigit(c))) return null;
        string path = Path.Combine(RootDirectory, "native-actions", "results", requestId + ".json");
        try { return JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8)); }
        catch (IOException) { return null; }
        catch (JsonException) { return null; }
    }

    public static IReadOnlyList<JsonElement> ReadRecentNativeActionReceipts(
        string hostId, string documentId, int maxCount = 8)
    {
        string host = ValidateHost(hostId);
        if (string.IsNullOrWhiteSpace(documentId) || maxCount < 1) return Array.Empty<JsonElement>();
        string folder = Path.Combine(RootDirectory, "native-actions", "results");
        if (!Directory.Exists(folder)) return Array.Empty<JsonElement>();
        var receipts = new List<(DateTime Timestamp, JsonElement Value)>();
        foreach (string path in Directory.GetFiles(folder, "*.json")
            .OrderByDescending(File.GetLastWriteTimeUtc).Take(Math.Max(24, maxCount * 4)))
        {
            try
            {
                using JsonDocument receipt = JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8));
                JsonElement root = receipt.RootElement;
                if (!root.TryGetProperty("request", out JsonElement request) ||
                    !root.TryGetProperty("result", out JsonElement result) ||
                    request.GetProperty("host_id").GetString() != host ||
                    request.GetProperty("document_id").GetString() != documentId ||
                    result.GetProperty("status").GetString() != "succeeded" ||
                    !result.TryGetProperty("verified", out JsonElement verified) ||
                    verified.ValueKind != JsonValueKind.True)
                    continue;
                DateTime timestamp = File.GetLastWriteTimeUtc(path);
                receipts.Add((timestamp, root.Clone()));
            }
            catch (Exception ex) when (ex is IOException or JsonException or InvalidOperationException or KeyNotFoundException)
            {
                // Ignore corrupt/incomplete receipts; they are never model execution permissions.
            }
        }
        return receipts.OrderByDescending(item => item.Timestamp)
            .Take(maxCount).Select(item => item.Value).ToArray();
    }

    /// <summary>
    /// Canonical JSON shared by the native floor-plan edit permit producer and AutoCAD verifier.
    /// Object properties are ordinal-sorted; non-integer numbers use invariant round-trip form.
    /// </summary>
    public static string CanonicalJson(JsonElement value)
    {
        using var stream = new MemoryStream();
        using (var writer = new Utf8JsonWriter(stream,
            new JsonWriterOptions { Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping }))
        {
            WriteCanonicalPlanJson(writer, value);
        }
        return Encoding.UTF8.GetString(stream.ToArray());
    }

    public static string CanonicalJsonSha256(JsonElement value)
    {
        byte[] bytes = Encoding.UTF8.GetBytes(CanonicalJson(value));
        using SHA256 sha = SHA256.Create();
        return BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-", string.Empty).ToLowerInvariant();
    }

    private static void WriteCanonicalPlanJson(Utf8JsonWriter writer, JsonElement value)
    {
        switch (value.ValueKind)
        {
            case JsonValueKind.Object:
                writer.WriteStartObject();
                foreach (JsonProperty property in value.EnumerateObject().OrderBy(item => item.Name, StringComparer.Ordinal))
                {
                    writer.WritePropertyName(property.Name);
                    WriteCanonicalPlanJson(writer, property.Value);
                }
                writer.WriteEndObject();
                break;
            case JsonValueKind.Array:
                writer.WriteStartArray();
                foreach (JsonElement item in value.EnumerateArray())
                    WriteCanonicalPlanJson(writer, item);
                writer.WriteEndArray();
                break;
            case JsonValueKind.String:
                writer.WriteStringValue(value.GetString());
                break;
            case JsonValueKind.Number:
                string rawNumber = value.GetRawText();
                if (rawNumber.IndexOfAny(new[] { '.', 'e', 'E' }) >= 0)
                {
                    double numericValue = value.GetDouble();
                    if (double.IsNaN(numericValue) || double.IsInfinity(numericValue))
                        throw new InvalidDataException("Canonical JSON does not permit non-finite numbers.");
                    string canonicalNumber = numericValue.ToString("R", CultureInfo.InvariantCulture).ToLowerInvariant();
                    if (canonicalNumber.IndexOfAny(new[] { '.', 'e' }) < 0)
                        canonicalNumber += ".0";
                    writer.WriteRawValue(canonicalNumber, skipInputValidation: false);
                }
                else
                {
                    writer.WriteRawValue(rawNumber, skipInputValidation: false);
                }
                break;
            case JsonValueKind.True:
                writer.WriteBooleanValue(true);
                break;
            case JsonValueKind.False:
                writer.WriteBooleanValue(false);
                break;
            case JsonValueKind.Null:
                writer.WriteNullValue();
                break;
            default:
                throw new InvalidDataException("Unsupported JSON token in canonical floor-plan data.");
        }
    }

    public static string ComputeSchemaHash(JsonElement schema)
    {
        using var stream = new MemoryStream();
        using (var writer = new Utf8JsonWriter(stream))
        {
            WriteCanonicalJson(writer, schema);
        }
        using SHA256 sha = SHA256.Create();
        byte[] digest = sha.ComputeHash(stream.ToArray());
        return BitConverter.ToString(digest).Replace("-", string.Empty).ToLowerInvariant();
    }

    private static void WriteCanonicalJson(Utf8JsonWriter writer, JsonElement value)
    {
        switch (value.ValueKind)
        {
            case JsonValueKind.Object:
                writer.WriteStartObject();
                foreach (JsonProperty property in value.EnumerateObject().OrderBy(p => p.Name, StringComparer.Ordinal))
                {
                    writer.WritePropertyName(property.Name);
                    WriteCanonicalJson(writer, property.Value);
                }
                writer.WriteEndObject();
                break;
            case JsonValueKind.Array:
                writer.WriteStartArray();
                foreach (JsonElement item in value.EnumerateArray()) WriteCanonicalJson(writer, item);
                writer.WriteEndArray();
                break;
            case JsonValueKind.String: writer.WriteStringValue(value.GetString()); break;
            case JsonValueKind.Number:
                if (value.TryGetInt64(out long integer)) writer.WriteNumberValue(integer);
                else writer.WriteNumberValue(value.GetDouble());
                break;
            case JsonValueKind.True: writer.WriteBooleanValue(true); break;
            case JsonValueKind.False: writer.WriteBooleanValue(false); break;
            case JsonValueKind.Null: writer.WriteNullValue(); break;
        }
        writer.Flush();
    }

    public static void ValidateNativeToolArguments(JsonElement arguments, JsonElement schema)
    {
        if (arguments.ValueKind != JsonValueKind.Object || schema.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("Native tool arguments and schema must both be JSON objects.");
        string? error = ValidateJsonSchema(arguments, schema, "$");
        if (error is not null)
            throw new InvalidDataException("Native action arguments failed live schema validation: " + error);
    }

    private static string? ValidateJsonSchema(JsonElement value, JsonElement schema, string path)
    {
        if (schema.TryGetProperty("type", out JsonElement type))
        {
            string expected = type.ValueKind == JsonValueKind.String ? type.GetString() ?? "" : "";
            bool match = expected switch
            {
                "object" => value.ValueKind == JsonValueKind.Object,
                "array" => value.ValueKind == JsonValueKind.Array,
                "string" => value.ValueKind == JsonValueKind.String,
                "number" => value.ValueKind == JsonValueKind.Number,
                "integer" => value.ValueKind == JsonValueKind.Number && value.TryGetInt64(out _),
                "boolean" => value.ValueKind is JsonValueKind.True or JsonValueKind.False,
                "null" => value.ValueKind == JsonValueKind.Null,
                _ => true
            };
            if (!match) return path + ": expected " + expected + ".";
        }
        if (schema.TryGetProperty("enum", out JsonElement values) && values.ValueKind == JsonValueKind.Array)
        {
            bool found = values.EnumerateArray().Any(item => item.GetRawText() == value.GetRawText());
            if (!found) return path + ": value is outside the allowed enum.";
        }
        if (value.ValueKind == JsonValueKind.Object)
        {
            if (schema.TryGetProperty("required", out JsonElement required) && required.ValueKind == JsonValueKind.Array)
                foreach (JsonElement name in required.EnumerateArray())
                    if (!value.TryGetProperty(name.GetString() ?? "", out _))
                        return path + ": missing required property " + name.GetString() + ".";
            JsonElement properties = schema.TryGetProperty("properties", out JsonElement props) ? props : default;
            foreach (JsonProperty property in value.EnumerateObject())
            {
                if (properties.ValueKind == JsonValueKind.Object && properties.TryGetProperty(property.Name, out JsonElement child))
                {
                    string? error = ValidateJsonSchema(property.Value, child, path + "." + property.Name);
                    if (error != null) return error;
                }
                else if (schema.TryGetProperty("additionalProperties", out JsonElement additional) &&
                    additional.ValueKind == JsonValueKind.False)
                    return path + ": additional property " + property.Name + " is not allowed.";
            }
        }
        if (value.ValueKind == JsonValueKind.Array)
        {
            if (schema.TryGetProperty("minItems", out JsonElement min) && value.GetArrayLength() < min.GetInt32())
                return path + ": array has fewer than minItems.";
            if (schema.TryGetProperty("maxItems", out JsonElement max) && value.GetArrayLength() > max.GetInt32())
                return path + ": array has more than maxItems.";
            if (schema.TryGetProperty("items", out JsonElement items))
            {
                int index = 0;
                foreach (JsonElement item in value.EnumerateArray())
                {
                    string? error = ValidateJsonSchema(item, items, path + "[" + index.ToString(CultureInfo.InvariantCulture) + "]");
                    if (error != null) return error;
                    index++;
                }
            }
        }
        if (value.ValueKind == JsonValueKind.String)
        {
            string valueText = value.GetString() ?? "";
            if (schema.TryGetProperty("minLength", out JsonElement min) && valueText.Length < min.GetInt32())
                return path + ": string is shorter than minLength.";
            if (schema.TryGetProperty("maxLength", out JsonElement max) && valueText.Length > max.GetInt32())
                return path + ": string is longer than maxLength.";
            if (schema.TryGetProperty("pattern", out JsonElement pattern) &&
                !Regex.IsMatch(valueText, pattern.GetString() ?? ".*"))
                return path + ": string does not match the required pattern.";
        }
        if (value.ValueKind == JsonValueKind.Number)
        {
            double number = value.GetDouble();
            if (schema.TryGetProperty("minimum", out JsonElement minimum) && number < minimum.GetDouble())
                return path + ": value is below minimum.";
            if (schema.TryGetProperty("maximum", out JsonElement maximum) && number > maximum.GetDouble())
                return path + ": value is above maximum.";
        }
        return null;
    }

    public static string PublishApprovedFloorPlan(string hostId, string floorPlanJson)
    {
        string host = ValidateHost(hostId);
        using JsonDocument plan = JsonDocument.Parse(floorPlanJson);
        JsonElement root = plan.RootElement;
        if (root.ValueKind != JsonValueKind.Object ||
            !root.TryGetProperty("schema_version", out JsonElement schema) || schema.GetString() != "1.0.0" ||
            !root.TryGetProperty("rooms", out JsonElement rooms) ||
            rooms.ValueKind != JsonValueKind.Array || rooms.GetArrayLength() == 0)
            throw new InvalidDataException("The approved NextAI floor plan is not a valid v1.0.0 plan.");
        string requestId = Guid.NewGuid().ToString("N");
        var envelope = new
        {
            schema_version = SchemaVersion, request_id = requestId, host_id = host,
            created_at_utc = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture),
            approved_by_user = true, operation = "create_floor_plan", floor_plan = root, state = "queued"
        };
        string path = Path.Combine(RootDirectory, "pending", host, requestId + ".json");
        AtomicWrite(path, JsonSerializer.Serialize(envelope, new JsonSerializerOptions { WriteIndented = true }));
        return requestId;
    }

    public static (JsonDocument Envelope, string ProcessingPath)? TryClaimNext(string hostId)
    {
        string host = ValidateHost(hostId);
        string pending = Path.Combine(RootDirectory, "pending", host);
        string processing = Path.Combine(RootDirectory, "processing", host);
        if (!Directory.Exists(pending)) return null;
        Directory.CreateDirectory(processing);
        foreach (string path in Directory.GetFiles(pending, "*.json").OrderBy(x => x, StringComparer.Ordinal))
        {
            string target = Path.Combine(processing, Path.GetFileName(path));
            try { File.Move(path, target); } catch (IOException) { continue; }
            try
            {
                JsonDocument envelope = JsonDocument.Parse(File.ReadAllText(target, Encoding.UTF8));
                JsonElement root = envelope.RootElement;
                bool valid = root.GetProperty("schema_version").GetString() == SchemaVersion &&
                    root.GetProperty("host_id").GetString() == host &&
                    root.GetProperty("approved_by_user").GetBoolean() &&
                    root.GetProperty("operation").GetString() == "create_floor_plan";
                if (!valid) throw new InvalidDataException("Pending plan failed the native approval contract.");
                return (envelope, target);
            }
            catch
            {
                try { File.Delete(target); } catch { }
                throw;
            }
        }
        return null;
    }

    public static void Complete(string requestId, string hostId, string processingPath, string resultJson)
    {
        string host = ValidateHost(hostId);
        if (requestId.Length != 32 || requestId.Any(c => !Uri.IsHexDigit(c)))
            throw new ArgumentException("Invalid native handoff request id.", nameof(requestId));
        using JsonDocument result = JsonDocument.Parse(resultJson);
        var receipt = new
        {
            schema_version = SchemaVersion, request_id = requestId, host_id = host,
            completed_at_utc = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture),
            result = result.RootElement
        };
        string destination = Path.Combine(RootDirectory, "results", requestId + ".json");
        AtomicWrite(destination, JsonSerializer.Serialize(receipt, new JsonSerializerOptions { WriteIndented = true }));
        File.Delete(processingPath);
    }
}
