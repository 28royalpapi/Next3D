using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace NextAI.DotNetWorkspace;

/// <summary>
/// Two-stage, user-attested save/close/reopen acceptance for snapshots from all four native hosts.
/// The baseline records exact native object IDs and captured geometry; it is not a substitute
/// for the user actually saving and reopening the native document.
/// </summary>
public static class NativeGeometryPersistenceAcceptance
{
    public const string SchemaVersion = "nextai.native-geometry-persistence-baseline.v1";

    public static string BaselinePath(string hostId)
    {
        string host = HostHandoffStore.ValidateHost(hostId);
        return Path.Combine(HostHandoffStore.RootDirectory, "persistence", host + ".baseline.json");
    }

    public static string CaptureBaseline(string hostId, JsonElement snapshot)
    {
        string host = HostHandoffStore.ValidateHost(hostId);
        ValidateSnapshot(host, snapshot);

        string documentId = RequiredString(snapshot, "document_id");
        string hostVersion = RequiredString(snapshot, "host_version");
        string geometryHash = ComputeGeometryHash(snapshot);
        int objectCount = snapshot.GetProperty("objects").GetArrayLength();
        string[] objectIds = ReadNativeObjectIds(snapshot);

        var baseline = new
        {
            schema_version = SchemaVersion,
            host_id = host,
            host_version = hostVersion,
            document_id = documentId,
            captured_at_utc = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture),
            geometry_sha256 = geometryHash,
            object_count = objectCount,
            native_object_ids = objectIds,
            snapshot = snapshot.Clone()
        };

        string path = BaselinePath(host);
        string directory = Path.GetDirectoryName(path)!;
        Directory.CreateDirectory(directory);
        string temporary = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        byte[] bytes = Encoding.UTF8.GetBytes(JsonSerializer.Serialize(baseline));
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
        return geometryHash;
    }

    public static PersistenceComparison VerifyReopened(string hostId, JsonElement currentSnapshot)
    {
        string host = HostHandoffStore.ValidateHost(hostId);
        ValidateSnapshot(host, currentSnapshot);
        string path = BaselinePath(host);
        if (!File.Exists(path))
            throw new InvalidOperationException("No persistence baseline exists for " + host + ". Capture a baseline before saving and reopening the native project.");

        using JsonDocument baselineDocument = JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8));
        JsonElement baseline = baselineDocument.RootElement;
        if (baseline.ValueKind != JsonValueKind.Object ||
            RequiredString(baseline, "schema_version") != SchemaVersion ||
            RequiredString(baseline, "host_id") != host ||
            !baseline.TryGetProperty("snapshot", out JsonElement baselineSnapshot) ||
            baselineSnapshot.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("The stored native geometry persistence baseline is invalid.");

        string baselineDocumentId = RequiredString(baseline, "document_id");
        string currentDocumentId = RequiredString(currentSnapshot, "document_id");
        if (!string.Equals(baselineDocumentId, currentDocumentId, StringComparison.Ordinal))
            throw new InvalidOperationException(
                "The reopened native document identity differs from the baseline. Baseline: " +
                baselineDocumentId + "; current: " + currentDocumentId + ".");

        string baselineVersion = RequiredString(baseline, "host_version");
        string currentVersion = RequiredString(currentSnapshot, "host_version");
        if (!string.Equals(baselineVersion, currentVersion, StringComparison.Ordinal))
            throw new InvalidOperationException(
                "The native application version changed between baseline and reopen. Baseline: " +
                baselineVersion + "; current: " + currentVersion + ".");

        string baselineHash = RequiredString(baseline, "geometry_sha256");
        string currentHash = ComputeGeometryHash(currentSnapshot);
        int baselineCount = baseline.GetProperty("object_count").GetInt32();
        int currentCount = currentSnapshot.GetProperty("objects").GetArrayLength();
        string[] baselineIds = baseline.GetProperty("native_object_ids")
            .EnumerateArray().Select(item => item.GetString() ?? string.Empty).ToArray();
        string[] currentIds = ReadNativeObjectIds(currentSnapshot);
        string[] missingIds = baselineIds.Except(currentIds, StringComparer.Ordinal).ToArray();
        string[] addedIds = currentIds.Except(baselineIds, StringComparer.Ordinal).ToArray();
        bool geometryMatches = string.Equals(baselineHash, currentHash, StringComparison.Ordinal);

        var comparison = new PersistenceComparison(
            host, baselineDocumentId, baselineVersion, baselineCount, currentCount,
            baselineHash, currentHash, missingIds, addedIds, geometryMatches);
        WriteVerificationReceipt(comparison);
        return comparison;
    }

    private static void WriteVerificationReceipt(PersistenceComparison comparison)
    {
        string path = Path.Combine(
            HostHandoffStore.RootDirectory, "persistence", comparison.HostId + ".verification.json");
        string directory = Path.GetDirectoryName(path)!;
        Directory.CreateDirectory(directory);
        var receipt = new
        {
            schema_version = "nextai.native-geometry-persistence-receipt.v1",
            verified_at_utc = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture),
            status = comparison.Passed ? "passed" : "failed",
            host_id = comparison.HostId,
            document_id = comparison.DocumentId,
            host_version = comparison.HostVersion,
            baseline_object_count = comparison.BaselineObjectCount,
            reopened_object_count = comparison.ReopenedObjectCount,
            baseline_geometry_sha256 = comparison.BaselineGeometrySha256,
            reopened_geometry_sha256 = comparison.ReopenedGeometrySha256,
            missing_native_object_ids = comparison.MissingNativeObjectIds,
            added_native_object_ids = comparison.AddedNativeObjectIds,
            geometry_matches = comparison.GeometryMatches,
            close_reopen_user_attested = true
        };
        string temporary = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        byte[] bytes = Encoding.UTF8.GetBytes(JsonSerializer.Serialize(receipt));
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

    private static void ValidateSnapshot(string host, JsonElement snapshot)
    {
        if (snapshot.ValueKind != JsonValueKind.Object ||
            RequiredString(snapshot, "schema_version") != NativeGeometrySnapshotStore.SchemaVersion ||
            RequiredString(snapshot, "host_id") != host ||
            !snapshot.TryGetProperty("objects", out JsonElement objects) ||
            objects.ValueKind != JsonValueKind.Array)
            throw new InvalidDataException("A fresh native geometry snapshot for " + host + " is required.");

        _ = RequiredString(snapshot, "host_version");
        _ = RequiredString(snapshot, "document_id");
        _ = RequiredString(snapshot, "session_id");
        _ = ReadNativeObjectIds(snapshot);
    }

    private static string[] ReadNativeObjectIds(JsonElement snapshot)
    {
        var ids = new List<string>();
        foreach (JsonElement item in snapshot.GetProperty("objects").EnumerateArray())
        {
            if (item.ValueKind != JsonValueKind.Object ||
                !item.TryGetProperty("native_object_id", out JsonElement id) ||
                id.ValueKind != JsonValueKind.String ||
                string.IsNullOrWhiteSpace(id.GetString()))
                throw new InvalidDataException("Every persisted geometry record must retain its exact native_object_id.");
            ids.Add(id.GetString()!);
        }
        if (ids.Distinct(StringComparer.Ordinal).Count() != ids.Count)
            throw new InvalidDataException("The native geometry snapshot contains duplicate native object IDs.");
        return ids.OrderBy(id => id, StringComparer.Ordinal).ToArray();
    }

    private static string ComputeGeometryHash(JsonElement snapshot)
    {
        var records = new List<string>();
        foreach (JsonElement item in snapshot.GetProperty("objects").EnumerateArray())
        {
            // Serialize only each native object record; snapshot timestamps and session IDs
            // deliberately do not enter the geometry digest.
            records.Add(item.GetRawText());
        }
        records.Sort(StringComparer.Ordinal);
        string canonical = string.Join("\n", records);
        using SHA256 sha = SHA256.Create();
        byte[] digest = sha.ComputeHash(Encoding.UTF8.GetBytes(canonical));
        return BitConverter.ToString(digest).Replace("-", string.Empty).ToLowerInvariant();
    }

    private static string RequiredString(JsonElement value, string property)
    {
        if (value.ValueKind != JsonValueKind.Object ||
            !value.TryGetProperty(property, out JsonElement node) ||
            node.ValueKind != JsonValueKind.String ||
            string.IsNullOrWhiteSpace(node.GetString()))
            throw new InvalidDataException("Native geometry persistence data is missing " + property + ".");
        return node.GetString()!;
    }
}

public sealed class PersistenceComparison
{
    public string HostId { get; }
    public string DocumentId { get; }
    public string HostVersion { get; }
    public int BaselineObjectCount { get; }
    public int ReopenedObjectCount { get; }
    public string BaselineGeometrySha256 { get; }
    public string ReopenedGeometrySha256 { get; }
    public string[] MissingNativeObjectIds { get; }
    public string[] AddedNativeObjectIds { get; }
    public bool GeometryMatches { get; }

    public bool Passed =>
        GeometryMatches &&
        BaselineObjectCount == ReopenedObjectCount &&
        MissingNativeObjectIds.Length == 0 &&
        AddedNativeObjectIds.Length == 0;

    public PersistenceComparison(string hostId, string documentId, string hostVersion,
        int baselineObjectCount, int reopenedObjectCount, string baselineGeometrySha256,
        string reopenedGeometrySha256, string[] missingNativeObjectIds,
        string[] addedNativeObjectIds, bool geometryMatches)
    {
        HostId = hostId;
        DocumentId = documentId;
        HostVersion = hostVersion;
        BaselineObjectCount = baselineObjectCount;
        ReopenedObjectCount = reopenedObjectCount;
        BaselineGeometrySha256 = baselineGeometrySha256;
        ReopenedGeometrySha256 = reopenedGeometrySha256;
        MissingNativeObjectIds = missingNativeObjectIds;
        AddedNativeObjectIds = addedNativeObjectIds;
        GeometryMatches = geometryMatches;
    }
}
