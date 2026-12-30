using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using System.Text.Json;

namespace NextAI.DotNetWorkspace;

/// <summary>
/// Atomic, local-only publication of read-only geometry captured from the active native document.
/// Object identifiers remain native host identifiers; this store never invents replacement IDs.
/// </summary>
public static class NativeGeometrySnapshotStore
{
    public const string SchemaVersion = "nextai.native-geometry-snapshot.v1";
    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        // Snapshot property names are explicitly snake_case, keeping the store compatible
        // with the net48 host adapters as well as the newer Windows desktop target.
        WriteIndented = false
    };

    public static string SnapshotPath(string hostId)
    {
        string host = HostHandoffStore.ValidateHost(hostId);
        return Path.Combine(HostHandoffStore.RootDirectory, "geometry", host + ".json");
    }

    public static void Write(
        string hostId,
        string hostVersion,
        string sessionId,
        string documentId,
        double millimetersPerDrawingUnit,
        string coordinateSpace,
        object[] objects,
        object? bounds = null)
    {
        string host = HostHandoffStore.ValidateHost(hostId);
        if (string.IsNullOrWhiteSpace(hostVersion) ||
            string.IsNullOrWhiteSpace(sessionId) ||
            string.IsNullOrWhiteSpace(documentId))
            throw new InvalidDataException("A geometry snapshot requires the live host version, session ID and document ID.");
        if (double.IsNaN(millimetersPerDrawingUnit) || double.IsInfinity(millimetersPerDrawingUnit) || millimetersPerDrawingUnit <= 0)
            throw new InvalidDataException("A geometry snapshot requires a positive finite mm-per-unit conversion.");
        if (string.IsNullOrWhiteSpace(coordinateSpace))
            throw new InvalidDataException("A geometry snapshot must declare its coordinate space.");
        objects ??= Array.Empty<object>();

        var payload = new
        {
            schema_version = SchemaVersion,
            host_id = host,
            host_version = hostVersion,
            session_id = sessionId,
            document_id = documentId,
            captured_at_utc = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture),
            coordinate_space = coordinateSpace,
            source_units = "native_host_units",
            millimeters_per_unit = millimetersPerDrawingUnit,
            objects,
            bounds
        };
        byte[] bytes = Encoding.UTF8.GetBytes(JsonSerializer.Serialize(payload, JsonOptions));
        string path = SnapshotPath(host);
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
            if (File.Exists(path))
                File.Replace(temporary, path, null, true);
            else
                File.Move(temporary, path);
        }
        finally
        {
            try { if (File.Exists(temporary)) File.Delete(temporary); } catch { }
        }
    }

    public static JsonDocument? Read(string hostId, int maxAgeSeconds = 10)
    {
        string path = SnapshotPath(hostId);
        try
        {
            using JsonDocument snapshot = JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8));
            JsonElement root = snapshot.RootElement;
            if (root.ValueKind != JsonValueKind.Object ||
                !root.TryGetProperty("schema_version", out JsonElement schema) ||
                schema.GetString() != SchemaVersion ||
                !root.TryGetProperty("host_id", out JsonElement host) ||
                host.GetString() != HostHandoffStore.ValidateHost(hostId) ||
                !root.TryGetProperty("objects", out JsonElement objects) ||
                objects.ValueKind != JsonValueKind.Array ||
                !root.TryGetProperty("captured_at_utc", out JsonElement captured))
                return null;

            DateTimeOffset timestamp = DateTimeOffset.Parse(captured.GetString()!, CultureInfo.InvariantCulture);
            double age = (DateTimeOffset.UtcNow - timestamp).TotalSeconds;
            if (age < 0 || age > maxAgeSeconds) return null;
            return JsonDocument.Parse(root.GetRawText());
        }
        catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException ||
            ex is JsonException || ex is FormatException || ex is ArgumentException ||
            ex is InvalidOperationException || ex is KeyNotFoundException)
        {
            return null;
        }
    }

    public static void Clear(string hostId)
    {
        string path = SnapshotPath(hostId);
        try { if (File.Exists(path)) File.Delete(path); }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }
}
