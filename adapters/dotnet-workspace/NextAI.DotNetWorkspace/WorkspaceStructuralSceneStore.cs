using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace NextAI.DotNetWorkspace;

/// <summary>Standalone structural draft storage, separate from native host geometry and action queues.</summary>
public static class WorkspaceStructuralSceneStore
{
    public const string SceneSchemaVersion = "nextai.workspace-structural-scene.v1";
    public const string ReceiptSchemaVersion = "nextai.workspace-structural-scene-receipt.v1";
    private const int MaximumFileBytes = 16 * 1024 * 1024;
    private const int MaximumMembers = 5000;
    private const int MaximumBarPaths = 20000;
    private const int MaximumVerticesPerBar = 4096;
    private const int MaximumTotalVertices = 200000;
    private static readonly JsonSerializerOptions JsonOptions = new() { WriteIndented = true };

    public static string ScenePath =>
        Path.Combine(HostHandoffStore.RootDirectory, "workspace", "structural-scene.json");

    public static object Publish(string drawingIntentJson)
    {
        if (string.IsNullOrWhiteSpace(drawingIntentJson) ||
            Encoding.UTF8.GetByteCount(drawingIntentJson) > MaximumFileBytes)
            throw new InvalidDataException("Workspace structural drawing intent is empty or exceeds the local scene size limit.");

        using JsonDocument intentDocument = JsonDocument.Parse(drawingIntentJson);
        JsonElement intent = intentDocument.RootElement;
        ValidateDrawingIntent(intent);

        JsonElement members = intent.GetProperty("structural_members");
        JsonElement bars = intent.GetProperty("reinforcement_bar_paths");
        int vertexCount = CountBarVertices(bars);
        string sceneId = Guid.NewGuid().ToString("N");
        string publishedAt = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture);

        var scene = new
        {
            schema_version = SceneSchemaVersion,
            scene_id = sceneId,
            published_at_utc = publishedAt,
            source_candidate_sha256 = Text(intent, "source_candidate_sha256"),
            source_project_document_sha256 = Text(intent, "source_project_document_sha256"),
            units = "mm",
            structural_members = members.Clone(),
            reinforcement_bar_paths = bars.Clone(),
            structural_member_count = members.GetArrayLength(),
            reinforcement_bar_path_count = bars.GetArrayLength(),
            reinforcement_centerline_vertex_count = vertexCount,
            workspace_review_required = true,
            native_host_execution_available = false,
            native_mutation_permitted = false,
            engineering_design_approved = false,
            issue_for_construction = false
        };

        string sceneJson = JsonSerializer.Serialize(scene, JsonOptions);
        string sceneHash = Sha256(sceneJson);
        var envelope = new
        {
            schema_version = ReceiptSchemaVersion,
            scene_id = sceneId,
            published_at_utc = publishedAt,
            scene_sha256 = sceneHash,
            scene_json = sceneJson
        };
        AtomicWrite(ScenePath, JsonSerializer.Serialize(envelope, JsonOptions));

        return new
        {
            status = "workspace_structural_scene_published",
            scene_schema_version = SceneSchemaVersion,
            scene_id = sceneId,
            scene_sha256 = sceneHash,
            structural_member_count = members.GetArrayLength(),
            reinforcement_bar_path_count = bars.GetArrayLength(),
            reinforcement_centerline_vertex_count = vertexCount,
            saved_locally = true,
            workspace_review_required = true,
            engineering_design_approved = false,
            issue_for_construction = false,
            native_mutation_permitted = false,
            native_host_execution_available = false
        };
    }

    public static JsonDocument? Read()
    {
        try
        {
            string path = ScenePath;
            if (!File.Exists(path)) return null;
            var info = new FileInfo(path);
            if (info.Length <= 0 || info.Length > MaximumFileBytes) return null;

            using JsonDocument envelopeDocument = JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8));
            JsonElement envelope = envelopeDocument.RootElement;
            string envelopeSceneId = Text(envelope, "scene_id");
            string envelopePublishedAt = Text(envelope, "published_at_utc");
            string envelopeHash = Text(envelope, "scene_sha256");
            if (Text(envelope, "schema_version") != ReceiptSchemaVersion ||
                string.IsNullOrWhiteSpace(envelopeSceneId) ||
                string.IsNullOrWhiteSpace(envelopePublishedAt) ||
                !IsSha256(envelopeHash)) return null;

            string sceneJson = Text(envelope, "scene_json");
            if (string.IsNullOrWhiteSpace(sceneJson) ||
                Encoding.UTF8.GetByteCount(sceneJson) > MaximumFileBytes ||
                !string.Equals(Sha256(sceneJson), envelopeHash, StringComparison.Ordinal))
                return null;

            using JsonDocument sceneDocument = JsonDocument.Parse(sceneJson);
            JsonElement sceneRoot = sceneDocument.RootElement;
            if (!string.Equals(Text(sceneRoot, "scene_id"), envelopeSceneId, StringComparison.Ordinal) ||
                !string.Equals(Text(sceneRoot, "published_at_utc"), envelopePublishedAt, StringComparison.Ordinal))
                return null;
            ValidatePersistedScene(sceneRoot);
            return JsonDocument.Parse(sceneRoot.GetRawText());
        }
        catch (Exception ex) when (
            ex is IOException || ex is UnauthorizedAccessException || ex is JsonException ||
            ex is InvalidDataException || ex is ArgumentException || ex is FormatException ||
            ex is OverflowException)
        {
            return null;
        }
    }

    public static object Status()
    {
        using JsonDocument? scene = Read();
        if (scene is null)
            return new { status = "no_workspace_structural_scene", scene_available = false, native_mutation_permitted = false };
        JsonElement root = scene.RootElement;
        return new
        {
            status = "workspace_structural_scene_available",
            scene_available = true,
            scene_id = Text(root, "scene_id"),
            scene_sha256 = Sha256(root.GetRawText()),
            published_at_utc = Text(root, "published_at_utc"),
            structural_member_count = Int(root, "structural_member_count"),
            reinforcement_bar_path_count = Int(root, "reinforcement_bar_path_count"),
            reinforcement_centerline_vertex_count = Int(root, "reinforcement_centerline_vertex_count"),
            workspace_review_required = true,
            engineering_design_approved = false,
            issue_for_construction = false,
            native_mutation_permitted = false
        };
    }

    public static bool Clear()
    {
        string path = ScenePath;
        if (!File.Exists(path)) return false;
        File.Delete(path);
        return true;
    }

    private static void ValidateDrawingIntent(JsonElement intent)
    {
        if (intent.ValueKind != JsonValueKind.Object ||
            Text(intent, "status") != "workspace_structural_drawing_intent_prepared" ||
            Text(intent, "schema_version") != "nextai.workspace-structural-drawing-intent.v1" ||
            Text(intent, "target_surface") != "nextai_standalone_workspace")
            throw new InvalidDataException("Only a Next3D-prepared workspace structural drawing intent can be published.");
        if (!Bool(intent, "workspace_output_permitted") ||
            Bool(intent, "native_mutation_permitted") || Bool(intent, "native_host_execution_available") ||
            Bool(intent, "engineering_design_approved") || Bool(intent, "issue_for_construction") ||
            !Bool(intent, "workspace_review_required"))
            throw new InvalidDataException("The structural intent does not satisfy the workspace-only draft and review boundary.");
        if (!IsSha256(Text(intent, "source_candidate_sha256")) ||
            !IsSha256(Text(intent, "source_project_document_sha256")))
            throw new InvalidDataException("The workspace scene must retain exact candidate and source-document SHA-256 bindings.");
        JsonElement members = intent.TryGetProperty("structural_members", out JsonElement m) ? m : default;
        JsonElement bars = intent.TryGetProperty("reinforcement_bar_paths", out JsonElement b) ? b : default;
        ValidateGeometry(members, bars);
    }

    private static void ValidatePersistedScene(JsonElement scene)
    {
        if (Text(scene, "schema_version") != SceneSchemaVersion || Text(scene, "units") != "mm" ||
            Bool(scene, "native_host_execution_available") || Bool(scene, "native_mutation_permitted") ||
            Bool(scene, "engineering_design_approved") || Bool(scene, "issue_for_construction") ||
            !Bool(scene, "workspace_review_required") ||
            !IsSha256(Text(scene, "source_candidate_sha256")) ||
            !IsSha256(Text(scene, "source_project_document_sha256")))
            throw new InvalidDataException("The persisted workspace scene does not satisfy its source-bound draft-only schema.");
        JsonElement members = scene.TryGetProperty("structural_members", out JsonElement m) ? m : default;
        JsonElement bars = scene.TryGetProperty("reinforcement_bar_paths", out JsonElement b) ? b : default;
        ValidateGeometry(members, bars);
        if (Int(scene, "structural_member_count") != members.GetArrayLength() ||
            Int(scene, "reinforcement_bar_path_count") != bars.GetArrayLength() ||
            Int(scene, "reinforcement_centerline_vertex_count") != CountBarVertices(bars))
            throw new InvalidDataException("Persisted scene counts do not match its structural records and centre-lines.");
    }

    private static void ValidateGeometry(JsonElement members, JsonElement bars)
    {
        if (members.ValueKind != JsonValueKind.Array || members.GetArrayLength() is < 1 or > MaximumMembers)
            throw new InvalidDataException("A workspace structural scene requires between 1 and 5,000 validated structural members.");
        if (bars.ValueKind != JsonValueKind.Array || bars.GetArrayLength() > MaximumBarPaths)
            throw new InvalidDataException("The reinforcement bar path collection is missing or exceeds the local scene limit.");

        var memberIds = new HashSet<string>(StringComparer.Ordinal);
        foreach (JsonElement member in members.EnumerateArray())
        {
            string id = Text(member, "member_id");
            if (string.IsNullOrWhiteSpace(id) || !memberIds.Add(id) ||
                string.IsNullOrWhiteSpace(Text(member, "member_type")) ||
                string.IsNullOrWhiteSpace(Text(member, "level_id")))
                throw new InvalidDataException("Structural member IDs, member types and source level IDs must be unique and non-empty.");
        }

        var barIds = new HashSet<string>(StringComparer.Ordinal);
        foreach (JsonElement bar in bars.EnumerateArray())
        {
            string barId = Text(bar, "bar_id");
            string memberId = Text(bar, "member_id");
            if (string.IsNullOrWhiteSpace(barId) || !barIds.Add(barId) || !memberIds.Contains(memberId))
                throw new InvalidDataException("Every reinforcement path must have a unique bar ID and refer to a member in the same scene.");
            JsonElement shape = bar.TryGetProperty("shape", out JsonElement sh) ? sh : default;
            if (Text(shape, "representation") != "3d_centerline_mm" ||
                !shape.TryGetProperty("vertices", out JsonElement vertices) ||
                vertices.ValueKind != JsonValueKind.Array ||
                vertices.GetArrayLength() is < 2 or > MaximumVerticesPerBar)
                throw new InvalidDataException("Each reinforcement bar must provide a bounded 3D millimetre centreline.");
            foreach (JsonElement vertex in vertices.EnumerateArray())
            {
                if (vertex.ValueKind != JsonValueKind.Array || vertex.GetArrayLength() != 3 ||
                    vertex.EnumerateArray().Any(v => v.ValueKind != JsonValueKind.Number ||
                        !v.TryGetDouble(out double n) || double.IsNaN(n) || double.IsInfinity(n)))
                    throw new InvalidDataException("Every reinforcement centreline vertex must contain exactly three finite millimetre coordinates.");
            }
        }
        if (CountBarVertices(bars) > MaximumTotalVertices)
            throw new InvalidDataException("The workspace scene exceeds the total reinforcement centreline vertex limit.");
    }

    private static int CountBarVertices(JsonElement bars)
    {
        int total = 0;
        foreach (JsonElement bar in bars.EnumerateArray())
        {
            if (!bar.TryGetProperty("shape", out JsonElement shape) ||
                !shape.TryGetProperty("vertices", out JsonElement vertices) ||
                vertices.ValueKind != JsonValueKind.Array) continue;
            total = checked(total + vertices.GetArrayLength());
        }
        return total;
    }

    private static void AtomicWrite(string path, string json)
    {
        byte[] bytes = Encoding.UTF8.GetBytes(json);
        if (bytes.Length <= 0 || bytes.Length > MaximumFileBytes)
            throw new InvalidDataException("The workspace scene envelope exceeds the local storage size limit.");
        string directory = Path.GetDirectoryName(path)!;
        Directory.CreateDirectory(directory);
        string temporary = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            using (var stream = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                stream.Write(bytes, 0, bytes.Length);
                stream.Flush(true);
            }
            if (File.Exists(path)) File.Replace(temporary, path, null, true);
            else File.Move(temporary, path);
        }
        finally
        {
            try { if (File.Exists(temporary)) File.Delete(temporary); } catch { }
        }
    }

    private static string Text(JsonElement value, string name) =>
        value.ValueKind == JsonValueKind.Object && value.TryGetProperty(name, out JsonElement node) &&
        node.ValueKind == JsonValueKind.String ? node.GetString() ?? string.Empty : string.Empty;

    private static bool Bool(JsonElement value, string name) =>
        value.ValueKind == JsonValueKind.Object && value.TryGetProperty(name, out JsonElement node) &&
        node.ValueKind == JsonValueKind.True;

    private static int Int(JsonElement value, string name) =>
        value.ValueKind == JsonValueKind.Object && value.TryGetProperty(name, out JsonElement node) &&
        node.TryGetInt32(out int result) ? result : -1;

    private static bool IsSha256(string value) =>
        value.Length == 64 && value.All(c => c >= '0' && c <= '9' || c >= 'a' && c <= 'f');

    private static string Sha256(string value)
    {
        using SHA256 algorithm = SHA256.Create();
        return BitConverter.ToString(algorithm.ComputeHash(Encoding.UTF8.GetBytes(value)))
            .Replace("-", string.Empty).ToLowerInvariant();
    }
}
