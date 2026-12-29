using System;
using System.Globalization;
using System.Text.Json;

namespace NextAI.Desktop;

/// <summary>
/// Strictly validates the viewport identity published by a native host adapter.
/// A process main-window handle, stale document handle or unverified child is rejected.
/// </summary>
internal sealed record NativeViewportDescriptor(
    string HostId,
    string DocumentId,
    string SessionId,
    IntPtr WindowHandle,
    uint ProcessId)
{
    public string Identity =>
        HostId + "|" + DocumentId + "|" + SessionId + "|" +
        WindowHandle.ToInt64().ToString("X", CultureInfo.InvariantCulture) + "|" +
        ProcessId.ToString(CultureInfo.InvariantCulture);

    public static bool TryRead(
        JsonElement connectorStatus,
        string expectedHost,
        string expectedDocumentId,
        string expectedSessionId,
        out NativeViewportDescriptor? descriptor,
        out string reason)
    {
        descriptor = null;
        reason = "The native adapter has not published a viewport child handle.";
        if (connectorStatus.ValueKind != JsonValueKind.Object ||
            !connectorStatus.TryGetProperty("native_viewport", out JsonElement viewport) ||
            viewport.ValueKind != JsonValueKind.Object)
            return false;

        string host = ReadString(viewport, "host_id");
        string document = ReadString(viewport, "document_id");
        string session = ReadString(viewport, "session_id");
        string kind = ReadString(viewport, "window_kind");
        bool verified = viewport.TryGetProperty("is_verified_viewport", out JsonElement verifiedNode) &&
            verifiedNode.ValueKind == JsonValueKind.True;
        bool visible = viewport.TryGetProperty("visible", out JsonElement visibleNode) &&
            visibleNode.ValueKind == JsonValueKind.True;

        if (!verified || !visible || kind != "viewport_child")
        {
            reason = "The adapter has not verified a visible native viewport child window.";
            return false;
        }
        if (!string.Equals(host, expectedHost, StringComparison.Ordinal))
        {
            reason = "The viewport host identity does not match the selected native application.";
            return false;
        }
        if (string.IsNullOrWhiteSpace(expectedDocumentId) ||
            !string.Equals(document, expectedDocumentId, StringComparison.Ordinal))
        {
            reason = "The native viewport belongs to a different or unpublished drawing document.";
            return false;
        }
        if (string.IsNullOrWhiteSpace(session) ||
            (!string.IsNullOrWhiteSpace(expectedSessionId) &&
             !string.Equals(session, expectedSessionId, StringComparison.Ordinal)))
        {
            reason = "The native viewport session is stale or does not match the connector heartbeat.";
            return false;
        }
        if (!viewport.TryGetProperty("process_id", out JsonElement processNode) ||
            processNode.ValueKind != JsonValueKind.Number ||
            !processNode.TryGetUInt32(out uint processId) || processId == 0)
        {
            reason = "The native viewport did not publish a valid owning process ID.";
            return false;
        }

        if (!viewport.TryGetProperty("window_handle", out JsonElement handleNode))
        {
            reason = "The native viewport did not publish its HWND.";
            return false;
        }

        ulong rawHandle;
        if (handleNode.ValueKind == JsonValueKind.Number)
        {
            if (!handleNode.TryGetUInt64(out rawHandle))
            {
                reason = "The native viewport HWND is outside the unsigned pointer range.";
                return false;
            }
        }
        else if (handleNode.ValueKind == JsonValueKind.String)
        {
            string value = handleNode.GetString()?.Trim() ?? "";
            bool parsed = value.StartsWith("0x", StringComparison.OrdinalIgnoreCase)
                ? ulong.TryParse(value[2..], NumberStyles.HexNumber, CultureInfo.InvariantCulture, out rawHandle)
                : ulong.TryParse(value, NumberStyles.Integer, CultureInfo.InvariantCulture, out rawHandle);
            if (!parsed)
            {
                reason = "The native viewport HWND must be a decimal or 0x-prefixed hexadecimal value.";
                return false;
            }
        }
        else
        {
            reason = "The native viewport HWND must be a number or string.";
            return false;
        }

        if (rawHandle == 0 || (IntPtr.Size == 4 && rawHandle > uint.MaxValue))
        {
            reason = "The native viewport HWND is null or does not fit this Windows process.";
            return false;
        }

        descriptor = new NativeViewportDescriptor(
            host, document, session,
            new IntPtr(unchecked((long)rawHandle)), processId);
        reason = "";
        return true;
    }

    private static string ReadString(JsonElement node, string property) =>
        node.TryGetProperty(property, out JsonElement value) && value.ValueKind == JsonValueKind.String
            ? value.GetString() ?? ""
            : "";
}
