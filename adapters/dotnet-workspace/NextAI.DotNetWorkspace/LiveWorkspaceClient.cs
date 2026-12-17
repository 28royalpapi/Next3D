using System;
using System.IO;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Threading.Tasks;

namespace NextAI.DotNetWorkspace;

/// <summary>
/// Reads the latest version-matched native workspace snapshot from the
/// per-user loopback broker. Missing broker state is explicitly non-fatal:
/// the assistant must then tell the user it cannot see the active drawing.
/// </summary>
public static class LiveWorkspaceClient
{
    private static readonly HttpClient Http = new() { Timeout = TimeSpan.FromSeconds(2) };

    public static async Task<bool> PublishWorkspaceAsync(string hostId, object snapshot)
    {
        string host = HostHandoffStore.ValidateHost(hostId);
        string tokenPath = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "NextAI", "broker.token");
        if (!File.Exists(tokenPath)) return false;
        string token = File.ReadAllText(tokenPath).Trim();
        if (token.Length < 32) return false;
        string json = System.Text.Json.JsonSerializer.Serialize(new { snapshot });
        using var request = new HttpRequestMessage(
            HttpMethod.Post, "http://127.0.0.1:8020/v1/hosts/" + host + "/workspace");
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token);
        request.Content = new StringContent(json, System.Text.Encoding.UTF8, "application/json");
        try
        {
            using HttpResponseMessage response = await Http.SendAsync(request).ConfigureAwait(false);
            return response.IsSuccessStatusCode;
        }
        catch (HttpRequestException) { return false; }
        catch (TaskCanceledException) { return false; }
        catch (IOException) { return false; }
    }

    public static async Task<string?> ReadWorkspaceJsonAsync(string hostId, string? expectedVersion = null)
    {
        string host = HostHandoffStore.ValidateHost(hostId);
        string tokenPath = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "NextAI", "broker.token");
        if (!File.Exists(tokenPath)) return null;
        string token = File.ReadAllText(tokenPath).Trim();
        if (token.Length < 32) return null;

        using var request = new HttpRequestMessage(
            HttpMethod.Get, "http://127.0.0.1:8020/v1/hosts/" + host + "/workspace");
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token);
        try
        {
            using HttpResponseMessage response = await Http.SendAsync(request).ConfigureAwait(false);
            if (!response.IsSuccessStatusCode) return null;
            string body = await response.Content.ReadAsStringAsync().ConfigureAwait(false);
            using var parsed = System.Text.Json.JsonDocument.Parse(body);
            if (!parsed.RootElement.TryGetProperty("workspace", out var workspace) ||
                workspace.ValueKind != System.Text.Json.JsonValueKind.Object)
                return null;
            if (!workspace.TryGetProperty("application_version", out var version) ||
                (!string.IsNullOrWhiteSpace(expectedVersion) &&
                 !string.Equals(version.GetString(), expectedVersion, StringComparison.Ordinal)))
                return null;
            return workspace.GetRawText();
        }
        catch (HttpRequestException) { return null; }
        catch (TaskCanceledException) { return null; }
        catch (IOException) { return null; }
        catch (System.Text.Json.JsonException) { return null; }
    }
}
