using System;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;

namespace NextAI.DotNetWorkspace;

/// <summary>
/// Read-only desktop access to the canonical Next3D architectural project store.
/// The MCP server publishes revisions; the standalone workspace reads those exact
/// saved revisions for internal rendering. No external CAD/BIM product is needed.
/// </summary>
public static class ArchitecturalWorkspaceSceneStore
{
    private const string ManifestSchema = "nextai.architectural-workspace-project-manifest.v1";
    private const string RevisionSchema = "nextai.architectural-workspace-revision.v1";

    public static string WorkspaceRoot =>
        Path.Combine(HostHandoffStore.RootDirectory, "workspace", "architecture");

    public static string GetLatestRevisionFingerprint()
    {
        if (!Directory.Exists(WorkspaceRoot)) return string.Empty;
        var latest = Directory.EnumerateDirectories(WorkspaceRoot)
            .Select(directory =>
            {
                string path = Path.Combine(directory, "manifest.json");
                if (!File.Exists(path)) return null;
                try
                {
                    using JsonDocument document = JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8));
                    JsonElement root = document.RootElement;
                    if (Text(root, "schema_version") != ManifestSchema) return null;
                    string updated = Text(root, "updated_at_utc");
                    if (!DateTimeOffset.TryParse(updated, CultureInfo.InvariantCulture,
                        DateTimeStyles.RoundtripKind, out DateTimeOffset timestamp)) return null;
                    return new
                    {
                        ProjectId = Text(root, "project_id"),
                        Revision = Number(root, "current_revision"),
                        ModelHash = Text(root, "current_model_sha256"),
                        UpdatedAt = timestamp
                    };
                }
                catch (Exception ex) when (ex is IOException or JsonException or InvalidOperationException or ArgumentException)
                {
                    return null;
                }
            })
            .Where(item => item is not null)
            .OrderByDescending(item => item!.UpdatedAt)
            .FirstOrDefault();
        return latest is null ? string.Empty :
            string.Join("|", latest.ProjectId, latest.Revision, latest.ModelHash,
                latest.UpdatedAt.ToString("O", CultureInfo.InvariantCulture));
    }

    public static JsonDocument? ReadLatest()
    {
        if (!Directory.Exists(WorkspaceRoot)) return null;
        var candidates = Directory.EnumerateDirectories(WorkspaceRoot)
            .Select(TryReadManifest)
            .Where(item => item is not null)
            .OrderByDescending(item => item!.UpdatedAtUtc)
            .ToArray();
        foreach (var candidate in candidates)
        {
            if (candidate is null) continue;
            JsonDocument? scene = TryReadProject(candidate.DirectoryPath, candidate.Manifest);
            if (scene is not null) return scene;
        }
        return null;
    }

    public static JsonDocument? Read(string projectId)
    {
        string id = SafeProjectId(projectId);
        string directory = Path.Combine(WorkspaceRoot, id);
        ManifestCandidate? candidate = TryReadManifest(directory);
        return candidate is null ? null : TryReadProject(directory, candidate.Manifest);
    }

    private static ManifestCandidate? TryReadManifest(string directory)
    {
        string path = Path.Combine(directory, "manifest.json");
        if (!File.Exists(path)) return null;
        try
        {
            using JsonDocument document = JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8));
            JsonElement root = document.RootElement;
            if (Text(root, "schema_version") != ManifestSchema ||
                Text(root, "project_id") != Path.GetFileName(directory))
                return null;
            int revision = Number(root, "current_revision");
            string revisionId = Text(root, "current_revision_id");
            string updated = Text(root, "updated_at_utc");
            if (revision < 1 || string.IsNullOrWhiteSpace(revisionId) ||
                !DateTimeOffset.TryParse(updated, CultureInfo.InvariantCulture,
                    DateTimeStyles.RoundtripKind, out DateTimeOffset updatedAt))
                return null;
            return new ManifestCandidate(directory, root.Clone(), updatedAt);
        }
        catch (Exception ex) when (ex is IOException or JsonException or InvalidOperationException or ArgumentException)
        {
            return null;
        }
    }

    private static JsonDocument? TryReadProject(string directory, JsonElement manifest)
    {
        try
        {
            string revisionId = Text(manifest, "current_revision_id");
            string revisionPath = Path.Combine(directory, "revisions", revisionId + ".json");
            if (!File.Exists(revisionPath)) return null;
            using JsonDocument revision = JsonDocument.Parse(File.ReadAllText(revisionPath, Encoding.UTF8));
            JsonElement root = revision.RootElement;
            if (Text(root, "schema_version") != RevisionSchema ||
                Text(root, "project_id") != Text(manifest, "project_id") ||
                Number(root, "revision") != Number(manifest, "current_revision") ||
                Text(root, "model_sha256") != Text(manifest, "current_model_sha256"))
                return null;

            string modelJson = Text(root, "model_json");
            string validationJson = Text(root, "validation_json");
            using JsonDocument model = JsonDocument.Parse(modelJson);
            using JsonDocument validation = JsonDocument.Parse(validationJson);
            if (Text(model.RootElement, "schema_version") != "nextai.architectural-building-model.v2")
                return null;

            string view = JsonSerializer.Serialize(new
            {
                workspace = "Next3D_internal_architectural_workspace",
                manifest = manifest.Clone(),
                revision = Number(root, "revision"),
                revision_id = Text(root, "revision_id"),
                model_sha256 = Text(root, "model_sha256"),
                model = model.RootElement.Clone(),
                geometry_validation = validation.RootElement.Clone(),
                native_application_commands_used = false,
                native_host_execution_status = "NOT_EXECUTED",
                export_status = Text(manifest, "export_status")
            });
            return JsonDocument.Parse(view);
        }
        catch (Exception ex) when (ex is IOException or JsonException or InvalidOperationException or ArgumentException)
        {
            return null;
        }
    }

    private static string SafeProjectId(string projectId)
    {
        string value = (projectId ?? string.Empty).Trim();
        if (value.Length is < 1 or > 80 ||
            value.Any(character => !char.IsLetterOrDigit(character) && character is not '_' and not '-'))
            throw new ArgumentException("Invalid Next3D architectural project ID.", nameof(projectId));
        return value;
    }

    private static string Text(JsonElement element, string name) =>
        element.ValueKind == JsonValueKind.Object &&
        element.TryGetProperty(name, out JsonElement value) &&
        value.ValueKind == JsonValueKind.String ? value.GetString() ?? string.Empty : string.Empty;

    private static int Number(JsonElement element, string name) =>
        element.ValueKind == JsonValueKind.Object &&
        element.TryGetProperty(name, out JsonElement value) &&
        value.TryGetInt32(out int number) ? number : 0;

    private sealed record ManifestCandidate(string DirectoryPath, JsonElement Manifest, DateTimeOffset UpdatedAtUtc);
}
