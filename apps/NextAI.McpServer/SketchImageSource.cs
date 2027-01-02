using System;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.Win32;
using NextAI.DotNetWorkspace;

namespace NextAI.McpServer;

/// <summary>
/// Local, user-selected sketch image provenance and MCP image delivery.
/// The selected image is never sent until a connected MCP client explicitly
/// calls nextai.get_active_sketch_image.
/// </summary>
internal static class SketchImageSource
{
    private const string SchemaVersion = "nextai.local-sketch-source.v1";
    private const long MaximumImageBytes = 8L * 1024 * 1024;

    private sealed record ActiveImageRecord(
        string SchemaVersion,
        string FilePath,
        string FileName,
        string MimeType,
        long SizeBytes,
        string Sha256,
        string SourceRef,
        string SelectedAtUtc);

    private static string SketchDirectory =>
        Path.Combine(HostHandoffStore.RootDirectory, "mcp", "sketch");

    private static string ActiveRecordPath => Path.Combine(SketchDirectory, "active.json");

    public static object SelectImage()
    {
        if (!Environment.UserInteractive ||
            System.Threading.Thread.CurrentThread.GetApartmentState() != System.Threading.ApartmentState.STA)
            throw new InvalidOperationException("The sketch image picker requires an interactive Windows STA desktop session.");

        var dialog = new OpenFileDialog
        {
            Title = "Select a floor-plan sketch for NextAI",
            Filter = "Sketch images (*.png;*.jpg;*.jpeg)|*.png;*.jpg;*.jpeg|PNG images (*.png)|*.png|JPEG images (*.jpg;*.jpeg)|*.jpg;*.jpeg",
            FilterIndex = 1,
            CheckFileExists = true,
            Multiselect = false,
            DefaultExt = ".png",
            AddExtension = true
        };

        if (dialog.ShowDialog() != true)
            return new { status = "cancelled", note = "No sketch image was selected. The current active sketch source was not changed." };

        ActiveImageRecord record = RegisterPath(dialog.FileName);
        return PublicMetadata(record, "selected");
    }

    // Used by the Windows integration test and the picker. It never trusts a
    // previously stored hash: it reads the selected bytes and calculates SHA-256.
    private static ActiveImageRecord RegisterPath(string filePath)
    {
        string fullPath = Path.GetFullPath(filePath);
        string extension = Path.GetExtension(fullPath).ToLowerInvariant();
        string mimeType = extension switch
        {
            ".png" => "image/png",
            ".jpg" or ".jpeg" => "image/jpeg",
            _ => throw new InvalidDataException("NextAI sketch input currently supports PNG and JPEG images only.")
        };

        var info = new FileInfo(fullPath);
        if (!info.Exists) throw new FileNotFoundException("The selected sketch image does not exist.", fullPath);
        if (info.Length <= 0 || info.Length > MaximumImageBytes)
            throw new InvalidDataException($"The selected image must be between 1 byte and {MaximumImageBytes / (1024 * 1024)} MB.");

        byte[] bytes = ReadImageBytes(fullPath);
        if (!HasImageSignature(bytes, mimeType))
            throw new InvalidDataException("The selected file extension does not match a valid PNG/JPEG image signature.");
        string hash = Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
        string sourceRef = "nextai-local-sketch://" + hash;
        var record = new ActiveImageRecord(
            SchemaVersion,
            fullPath,
            Path.GetFileName(fullPath),
            mimeType,
            bytes.LongLength,
            hash,
            sourceRef,
            DateTimeOffset.UtcNow.ToString("O"));

        Directory.CreateDirectory(SketchDirectory);
        string temporary = ActiveRecordPath + "." + Guid.NewGuid().ToString("N") + ".tmp";
        File.WriteAllText(temporary, JsonSerializer.Serialize(record), new UTF8Encoding(false));
        if (File.Exists(ActiveRecordPath)) File.Move(temporary, ActiveRecordPath, true);
        else File.Move(temporary, ActiveRecordPath);
        return record;
    }

    public static object GetImageToolResult()
    {
        (ActiveImageRecord record, byte[] bytes) = ReadAndVerifyActiveImage();
        string text =
            $"NextAI local sketch image selected: {record.FileName}. " +
            $"SHA-256: {record.Sha256}. Size: {record.SizeBytes} bytes. " +
            "The image bytes were verified against the locally stored selection record. " +
            "This MCP result shares the image with the connected reasoning client. " +
            $"Use source_ref '{record.SourceRef}' and the supplied sha256 in nextai.sketch-observation.v1.";

        return new
        {
            content = new object[]
            {
                new { type = "text", text },
                new
                {
                    type = "image",
                    data = Convert.ToBase64String(bytes),
                    mimeType = record.MimeType
                }
            },
            structuredContent = new
            {
                schema_version = SchemaVersion,
                file_name = record.FileName,
                mime_type = record.MimeType,
                size_bytes = record.SizeBytes,
                sha256 = record.Sha256,
                source_ref = record.SourceRef,
                source_file_bytes_verified = true
            },
            isError = false
        };
    }

    public static bool MatchesActiveSource(string sourceRef, string sha256)
    {
        if (!File.Exists(ActiveRecordPath)) return false;
        var verified = ReadAndVerifyActiveImage();
        ActiveImageRecord record = verified.Record;
        return string.Equals(record.SourceRef, sourceRef, StringComparison.Ordinal) &&
               string.Equals(record.Sha256, sha256, StringComparison.OrdinalIgnoreCase);
    }

    private static byte[] ReadImageBytes(string path)
    {
        using var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
        long length = stream.Length;
        if (length <= 0 || length > MaximumImageBytes)
            throw new InvalidDataException($"The sketch image must be between 1 byte and {MaximumImageBytes / (1024 * 1024)} MB.");
        byte[] bytes = new byte[checked((int)length)];
        stream.ReadExactly(bytes);
        if (stream.ReadByte() != -1)
            throw new InvalidDataException("The sketch image changed size while it was being read.");
        return bytes;
    }

    private static bool HasImageSignature(byte[] bytes, string mimeType) => mimeType switch
    {
        "image/png" => bytes.Length >= 8 &&
            bytes[0] == 0x89 && bytes[1] == 0x50 && bytes[2] == 0x4E && bytes[3] == 0x47 &&
            bytes[4] == 0x0D && bytes[5] == 0x0A && bytes[6] == 0x1A && bytes[7] == 0x0A,
        "image/jpeg" => bytes.Length >= 3 && bytes[0] == 0xFF && bytes[1] == 0xD8 && bytes[2] == 0xFF,
        _ => false
    };

    private static (ActiveImageRecord Record, byte[] Bytes) ReadAndVerifyActiveImage()
    {
        if (!File.Exists(ActiveRecordPath))
            throw new FileNotFoundException("No local sketch image is selected. Call nextai.select_sketch_image first.");

        ActiveImageRecord? record;
        try
        {
            record = JsonSerializer.Deserialize<ActiveImageRecord>(
                File.ReadAllText(ActiveRecordPath, Encoding.UTF8));
        }
        catch (JsonException ex)
        {
            throw new InvalidDataException("The local sketch selection record is invalid.", ex);
        }

        if (record is null || record.SchemaVersion != SchemaVersion ||
            string.IsNullOrWhiteSpace(record.FilePath) ||
            string.IsNullOrWhiteSpace(record.Sha256) ||
            string.IsNullOrWhiteSpace(record.SourceRef))
            throw new InvalidDataException("The local sketch selection record is incomplete.");

        if (!File.Exists(record.FilePath))
            throw new FileNotFoundException("The selected sketch image is no longer present at its original location.", record.FilePath);

        var info = new FileInfo(record.FilePath);
        if (info.Length <= 0 || info.Length > MaximumImageBytes || info.Length != record.SizeBytes)
            throw new InvalidDataException("The selected sketch image size changed after selection.");

        byte[] bytes = ReadImageBytes(record.FilePath);
        if (bytes.LongLength != record.SizeBytes)
            throw new InvalidDataException("The selected sketch image size changed after it was read.");
        string extension = Path.GetExtension(record.FilePath).ToLowerInvariant();
        string expectedMime = extension switch
        {
            ".png" => "image/png",
            ".jpg" or ".jpeg" => "image/jpeg",
            _ => ""
        };
        if (!string.Equals(record.MimeType, expectedMime, StringComparison.Ordinal) ||
            !HasImageSignature(bytes, record.MimeType))
            throw new InvalidDataException("The selected sketch image type or file signature changed after selection.");
        string actualHash = Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
        if (!string.Equals(actualHash, record.Sha256, StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("The selected sketch image changed after selection; reselect it to refresh provenance.");

        if (!string.Equals(record.SourceRef, "nextai-local-sketch://" + actualHash, StringComparison.Ordinal))
            throw new InvalidDataException("The local sketch source reference does not match its verified SHA-256.");

        return (record, bytes);
    }

    private static object PublicMetadata(ActiveImageRecord record, string status) => new
    {
        status,
        schema_version = SchemaVersion,
        file_name = record.FileName,
        mime_type = record.MimeType,
        size_bytes = record.SizeBytes,
        sha256 = record.Sha256,
        source_ref = record.SourceRef,
        source_file_bytes_verified = true,
        note = "The image remains on this Windows computer until an MCP client calls nextai.get_active_sketch_image."
    };
}
