using System;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace NextAI.DotNetWorkspace;

/// <summary>
/// Explicitly opt-in, local-only capture of an approved native operator episode.
/// It never uploads project content. Save/reopen evidence is recorded separately
/// and is not implied by successful execution.
/// </summary>
public static class NativeOperatorEvidenceStore
{
    public const string SchemaVersion = "nextai-native-operator-evidence/1.0";
    private const int MaxEpisodeJsonBytes = 5 * 1024 * 1024;

    public static string RootDirectory
    {
        get
        {
            string basePath = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (string.IsNullOrWhiteSpace(basePath))
                basePath = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
                    "AppData", "Local");
            return Path.Combine(basePath, "NextAI", "operator-evidence", "episodes");
        }
    }

    private static string Sha256(string value)
    {
        byte[] digest = SHA256.HashData(Encoding.UTF8.GetBytes(value ?? string.Empty));
        return Convert.ToHexString(digest).ToLowerInvariant();
    }

    private static void AtomicWrite(string path, string json)
    {
        byte[] bytes = new UTF8Encoding(false).GetBytes(json);
        if (bytes.Length > MaxEpisodeJsonBytes)
            throw new InvalidDataException("The operator evidence episode exceeds the 5 MB local capture limit.");
        string directory = Path.GetDirectoryName(path)!;
        Directory.CreateDirectory(directory);
        string temp = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            using (var stream = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                stream.Write(bytes, 0, bytes.Length);
                stream.Flush(true);
            }
            if (File.Exists(path)) File.Replace(temp, path, null, true);
            else File.Move(temp, path);
        }
        finally
        {
            if (File.Exists(temp)) File.Delete(temp);
        }
    }

    private static string EpisodePath(string episodeId)
    {
        if (string.IsNullOrWhiteSpace(episodeId) || episodeId.Length != 32)
            throw new ArgumentException("Invalid native operator evidence episode ID.", nameof(episodeId));
        foreach (char character in episodeId)
            if (!Uri.IsHexDigit(character))
                throw new ArgumentException("Invalid native operator evidence episode ID.", nameof(episodeId));
        return Path.Combine(RootDirectory, episodeId + ".json");
    }

    public static string Begin(
        string hostId,
        string applicationVersion,
        string userRequest,
        string workspaceSnapshotJson,
        string approvedPlanJson)
    {
        string host = (hostId ?? string.Empty).Trim().ToLowerInvariant();
        if (host is not ("autocad" or "revit" or "freecad" or "bimcraft"))
            throw new ArgumentException("Unsupported native operator evidence host.", nameof(hostId));
        if (string.IsNullOrWhiteSpace(applicationVersion) ||
            string.IsNullOrWhiteSpace(userRequest) ||
            string.IsNullOrWhiteSpace(workspaceSnapshotJson) ||
            string.IsNullOrWhiteSpace(approvedPlanJson))
            throw new InvalidDataException("Opt-in evidence capture requires the request, live workspace and approved native plan.");

        using JsonDocument workspace = JsonDocument.Parse(workspaceSnapshotJson);
        JsonElement snapshot = workspace.RootElement;
        if (snapshot.ValueKind != JsonValueKind.Object ||
            !snapshot.TryGetProperty("observation_is_live", out JsonElement live) ||
            live.ValueKind != JsonValueKind.True ||
            !snapshot.TryGetProperty("host_id", out JsonElement observedHost) ||
            !string.Equals(observedHost.GetString(), host, StringComparison.OrdinalIgnoreCase) ||
            !snapshot.TryGetProperty("application_version", out JsonElement observedVersion) ||
            !string.Equals(observedVersion.GetString(), applicationVersion, StringComparison.Ordinal))
            throw new InvalidDataException("The approved training episode does not contain a live, version-matched native workspace observation.");

        using JsonDocument plan = JsonDocument.Parse(approvedPlanJson);
        JsonElement planRoot = plan.RootElement;
        if (planRoot.ValueKind != JsonValueKind.Object ||
            !planRoot.TryGetProperty("schema_version", out JsonElement planSchema) ||
            planSchema.GetString() != "nextai-native-operator-plan/1.0" ||
            !planRoot.TryGetProperty("host_id", out JsonElement planHost) ||
            !string.Equals(planHost.GetString(), host, StringComparison.OrdinalIgnoreCase) ||
            !planRoot.TryGetProperty("actions", out JsonElement actions) ||
            actions.ValueKind != JsonValueKind.Array || actions.GetArrayLength() == 0)
            throw new InvalidDataException("The approved training episode does not contain a valid host-specific native operator plan.");

        string id = Guid.NewGuid().ToString("N");
        var episode = new
        {
            schema_version = SchemaVersion,
            evidence_id = id,
            record_id = id,
            application = host,
            application_version = applicationVersion,
            source_type = "native_host_capture",
            synthetic = false,
            user_consent = "explicit_opt_in_before_execution",
            captured_at_utc = DateTimeOffset.UtcNow.ToString("O"),
            state = "approved_waiting_for_native_execution",
            user_request = userRequest,
            workspace_before_json = workspaceSnapshotJson,
            workspace_before_sha256 = Sha256(workspaceSnapshotJson),
            approved_plan_json = approvedPlanJson,
            approved_plan_sha256 = Sha256(approvedPlanJson),
            tool_schema_source = "live_native_workspace_catalogue",
            tool_actions = actions.GetArrayLength(),
            native_execution_confirmed = false,
            save_reopen = "not_performed",
            upload_status = "local_only_not_uploaded"
        };
        AtomicWrite(EpisodePath(id), JsonSerializer.Serialize(episode, new JsonSerializerOptions { WriteIndented = true }));
        return id;
    }

    public static void Complete(
        string episodeId,
        string hostId,
        string applicationVersion,
        string executionResultJson,
        string workspaceAfterJson)
    {
        string path = EpisodePath(episodeId);
        using JsonDocument before = JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8));
        JsonElement prior = before.RootElement;
        if (prior.GetProperty("schema_version").GetString() != SchemaVersion ||
            prior.GetProperty("evidence_id").GetString() != episodeId ||
            prior.GetProperty("user_consent").GetString() != "explicit_opt_in_before_execution")
            throw new InvalidDataException("The evidence episode is not a valid explicitly approved capture.");

        string host = (hostId ?? string.Empty).Trim().ToLowerInvariant();
        if (prior.GetProperty("application").GetString() != host ||
            prior.GetProperty("application_version").GetString() != applicationVersion)
            throw new InvalidDataException("The native result does not match the approved evidence episode host/version.");

        using JsonDocument result = JsonDocument.Parse(executionResultJson);
        using JsonDocument after = JsonDocument.Parse(workspaceAfterJson);
        JsonElement afterRoot = after.RootElement;
        if (afterRoot.ValueKind != JsonValueKind.Object ||
            !afterRoot.TryGetProperty("observation_is_live", out JsonElement live) ||
            live.ValueKind != JsonValueKind.True ||
            !afterRoot.TryGetProperty("host_id", out JsonElement observedHost) ||
            !string.Equals(observedHost.GetString(), host, StringComparison.OrdinalIgnoreCase) ||
            !afterRoot.TryGetProperty("application_version", out JsonElement observedVersion) ||
            !string.Equals(observedVersion.GetString(), applicationVersion, StringComparison.Ordinal))
            throw new InvalidDataException("The post-action workspace is not a live, version-matched observation.");

        JsonElement resultRoot = result.RootElement;
        string status = resultRoot.TryGetProperty("status", out JsonElement statusNode)
            ? statusNode.GetString() ?? "unknown"
            : "unknown";
        bool succeeded = status is "succeeded" or "success" or "committed" or "executed_unverified";
        string afterJson = afterRoot.GetRawText();
        string resultJson = resultRoot.GetRawText();
        var completed = new
        {
            schema_version = SchemaVersion,
            evidence_id = episodeId,
            record_id = episodeId,
            application = host,
            application_version = applicationVersion,
            source_type = "native_host_capture",
            synthetic = false,
            user_consent = "explicit_opt_in_before_execution",
            captured_at_utc = prior.GetProperty("captured_at_utc").GetString(),
            completed_at_utc = DateTimeOffset.UtcNow.ToString("O"),
            state = succeeded ? "native_execution_captured" : "native_execution_failed",
            execution_status = succeeded ? "succeeded" : status,
            native_execution_confirmed = succeeded,
            user_request = prior.GetProperty("user_request").GetString(),
            workspace_before_json = prior.GetProperty("workspace_before_json").GetString(),
            workspace_before_sha256 = prior.GetProperty("workspace_before_sha256").GetString(),
            approved_plan_json = prior.GetProperty("approved_plan_json").GetString(),
            approved_plan_sha256 = prior.GetProperty("approved_plan_sha256").GetString(),
            tool_schema_source = prior.GetProperty("tool_schema_source").GetString(),
            tool_actions = prior.GetProperty("tool_actions").GetInt32(),
            execution_result_json = resultJson,
            execution_result_sha256 = Sha256(resultJson),
            workspace_after_json = afterJson,
            workspace_after_sha256 = Sha256(afterJson),
            before_after_document_same = ReadDocumentId(prior.GetProperty("workspace_before_json").GetString()!) ==
                ReadDocumentId(afterJson),
            model_revision_before = ReadRevision(prior.GetProperty("workspace_before_json").GetString()!),
            model_revision_after = ReadRevision(afterJson),
            save_reopen = "not_performed",
            upload_status = "local_only_not_uploaded"
        };
        AtomicWrite(path, JsonSerializer.Serialize(completed, new JsonSerializerOptions { WriteIndented = true }));
        string digest = Sha256(File.ReadAllText(path, Encoding.UTF8));
        AtomicWrite(path + ".sha256", digest + Environment.NewLine);
    }

    public static void MarkIncomplete(
        string episodeId,
        string hostId,
        string applicationVersion,
        string executionResultJson,
        string reason)
    {
        string path = EpisodePath(episodeId);
        using JsonDocument before = JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8));
        JsonElement prior = before.RootElement;
        if (prior.GetProperty("schema_version").GetString() != SchemaVersion ||
            prior.GetProperty("evidence_id").GetString() != episodeId ||
            prior.GetProperty("user_consent").GetString() != "explicit_opt_in_before_execution")
            throw new InvalidDataException("The evidence episode is not a valid explicitly approved capture.");

        string host = (hostId ?? string.Empty).Trim().ToLowerInvariant();
        if (prior.GetProperty("application").GetString() != host ||
            prior.GetProperty("application_version").GetString() != applicationVersion)
            throw new InvalidDataException("The incomplete result does not match the approved evidence episode host/version.");

        using JsonDocument result = JsonDocument.Parse(executionResultJson);
        string resultJson = result.RootElement.GetRawText();
        var incomplete = new
        {
            schema_version = SchemaVersion,
            evidence_id = episodeId,
            record_id = episodeId,
            application = host,
            application_version = applicationVersion,
            source_type = "native_host_capture",
            synthetic = false,
            user_consent = "explicit_opt_in_before_execution",
            captured_at_utc = prior.GetProperty("captured_at_utc").GetString(),
            completed_at_utc = DateTimeOffset.UtcNow.ToString("O"),
            state = "native_execution_missing_post_observation",
            execution_status = "unverified",
            native_execution_confirmed = false,
            failure_reason = reason,
            user_request = prior.GetProperty("user_request").GetString(),
            workspace_before_json = prior.GetProperty("workspace_before_json").GetString(),
            workspace_before_sha256 = prior.GetProperty("workspace_before_sha256").GetString(),
            approved_plan_json = prior.GetProperty("approved_plan_json").GetString(),
            approved_plan_sha256 = prior.GetProperty("approved_plan_sha256").GetString(),
            tool_schema_source = prior.GetProperty("tool_schema_source").GetString(),
            tool_actions = prior.GetProperty("tool_actions").GetInt32(),
            execution_result_json = resultJson,
            execution_result_sha256 = Sha256(resultJson),
            workspace_after_json = (string?)null,
            workspace_after_sha256 = (string?)null,
            save_reopen = "not_performed",
            upload_status = "local_only_not_uploaded"
        };
        AtomicWrite(path, JsonSerializer.Serialize(incomplete, new JsonSerializerOptions { WriteIndented = true }));
        AtomicWrite(path + ".sha256", Sha256(File.ReadAllText(path, Encoding.UTF8)) + Environment.NewLine);
    }

    private static string ReadDocumentId(string workspaceJson)
    {
        using JsonDocument document = JsonDocument.Parse(workspaceJson);
        return document.RootElement.TryGetProperty("document", out JsonElement doc) &&
            doc.TryGetProperty("id", out JsonElement id) ? id.GetString() ?? string.Empty : string.Empty;
    }

    private static string ReadRevision(string workspaceJson)
    {
        using JsonDocument document = JsonDocument.Parse(workspaceJson);
        return document.RootElement.TryGetProperty("model_revision_hash", out JsonElement hash)
            ? hash.GetString() ?? string.Empty : string.Empty;
    }
}
