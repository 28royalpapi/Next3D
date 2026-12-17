using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;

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
        string adapterId, string adapterVersion, bool connected = true)
    {
        string host = ValidateHost(hostId);
        var value = new
        {
            schema_version = SchemaVersion, host_id = host, product_name = productName,
            application_version = applicationVersion, adapter_id = adapterId,
            adapter_version = adapterVersion, operating_system = "windows",
            status = connected ? "connected" : "disconnected",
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

    public static string PublishApprovedOperatorPlan(string hostId, string operatorPlanJson)
    {
        string host = ValidateHost(hostId);
        // All four native adapters consume the same typed, user-approved local handoff.
        // Host-specific executors remain responsible for validating each command.
        if (!Hosts.Contains(host, StringComparer.Ordinal))
            throw new InvalidOperationException("No native operator handoff is registered for this host.");
        using JsonDocument plan = JsonDocument.Parse(operatorPlanJson);
        JsonElement root = plan.RootElement;
        if (root.ValueKind != JsonValueKind.Object ||
            root.GetProperty("schema_version").GetString() != "nextai-native-operator-plan/1.0" ||
            root.GetProperty("host_id").GetString() != host ||
            string.IsNullOrWhiteSpace(root.GetProperty("application_version").GetString()) ||
            string.IsNullOrWhiteSpace(root.GetProperty("document_id").GetString()) ||
            !root.TryGetProperty("actions", out JsonElement actions) ||
            actions.ValueKind != JsonValueKind.Array || actions.GetArrayLength() is < 1 or > 40)
            throw new InvalidDataException("The approved native operator plan does not meet the BIMCraft handoff contract.");

        foreach (JsonElement action in actions.EnumerateArray())
        {
            if (action.ValueKind != JsonValueKind.Object ||
                !action.TryGetProperty("tool", out JsonElement tool) || tool.ValueKind != JsonValueKind.String ||
                !(tool.GetString() ?? "").StartsWith(host + ".", StringComparison.Ordinal) ||
                !action.TryGetProperty("arguments", out JsonElement arguments) || arguments.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException("Every native operator action must use the selected host's typed command prefix and an arguments object.");
        }

        string requestId = Guid.NewGuid().ToString("N");
        var envelope = new
        {
            schema_version = SchemaVersion,
            request_id = requestId,
            host_id = host,
            created_at_utc = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture),
            approved_by_user = true,
            operation = "execute_operator_plan",
            operator_plan = root,
            state = "queued"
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
                string operation = root.GetProperty("operation").GetString() ?? "";
                bool commonValid = root.GetProperty("schema_version").GetString() == SchemaVersion &&
                    root.GetProperty("host_id").GetString() == host &&
                    root.GetProperty("approved_by_user").GetBoolean();
                bool floorPlanValid = operation == "create_floor_plan" &&
                    root.TryGetProperty("floor_plan", out JsonElement floorPlan) &&
                    floorPlan.ValueKind == JsonValueKind.Object;
                bool operatorPlanValid = operation == "execute_operator_plan" &&
                    root.TryGetProperty("operator_plan", out JsonElement operatorPlan) &&
                    operatorPlan.ValueKind == JsonValueKind.Object &&
                    operatorPlan.TryGetProperty("schema_version", out JsonElement planSchema) &&
                    planSchema.GetString() == "nextai-native-operator-plan/1.0" &&
                    operatorPlan.TryGetProperty("host_id", out JsonElement planHost) &&
                    planHost.GetString() == host &&
                    operatorPlan.TryGetProperty("actions", out JsonElement planActions) &&
                    planActions.ValueKind == JsonValueKind.Array &&
                    planActions.GetArrayLength() >= 1 &&
                    planActions.GetArrayLength() <= (host == "freecad" ? 20 : 40);
                bool valid = commonValid && (floorPlanValid || operatorPlanValid);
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

    public static JsonDocument? TryReadReceipt(string requestId, string hostId)
    {
        string host = ValidateHost(hostId);
        if (requestId is null || requestId.Length != 32 || requestId.Any(c => !Uri.IsHexDigit(c)))
            return null;
        string path = Path.Combine(RootDirectory, "results", requestId + ".json");
        try
        {
            using JsonDocument parsed = JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8));
            JsonElement root = parsed.RootElement;
            if (root.GetProperty("schema_version").GetString() != SchemaVersion ||
                root.GetProperty("request_id").GetString() != requestId ||
                root.GetProperty("host_id").GetString() != host ||
                !root.TryGetProperty("result", out JsonElement result) ||
                result.ValueKind != JsonValueKind.Object)
                return null;
            return JsonDocument.Parse(root.GetRawText());
        }
        catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException ||
            ex is JsonException || ex is KeyNotFoundException || ex is ArgumentException)
        {
            return null;
        }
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
