using System;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace NextAI.DotNetWorkspace;

/// <summary>
/// Model-neutral provider boundary. Providers return an OpenAI-compatible chat-completions
/// response body; the shared NextAI designer owns the structured engineering response contract.
/// </summary>
public interface IReasoningProvider
{
    string ProviderId { get; }
    string Model { get; }
    bool RequiresLocalRuntime { get; }
    bool IsConfigured { get; }
    string StatusMessage { get; }
    Task<string> CompleteAsync(string requestJson, CancellationToken cancellationToken = default);
}

public sealed class LocalNextAIReasoningProvider : IReasoningProvider
{
    private static readonly HttpClient Client = new(new HttpClientHandler { UseProxy = false })
    {
        Timeout = TimeSpan.FromSeconds(900)
    };

    public string ProviderId => "local-nextai";
    public string Model => "next3d-nextai";
    public bool RequiresLocalRuntime => true;
    public bool IsConfigured => true;
    public string StatusMessage => "Local NextAI model · loopback only";

    public async Task<string> CompleteAsync(string requestJson, CancellationToken cancellationToken = default)
    {
        using var request = new HttpRequestMessage(HttpMethod.Post,
            "http://127.0.0.1:8001/v1/chat/completions");
        request.Content = new StringContent(requestJson, Encoding.UTF8, "application/json");
        using HttpResponseMessage response = await Client.SendAsync(request, cancellationToken).ConfigureAwait(false);
        string body = await response.Content.ReadAsStringAsync(cancellationToken).ConfigureAwait(false);
        response.EnsureSuccessStatusCode();
        return body;
    }
}

/// <summary>
/// Optional external OpenAI-compatible provider. No API key or cloud endpoint is bundled.
/// Configure NEXTAI_REASONING_ENDPOINT, NEXTAI_REASONING_MODEL and optionally
/// NEXTAI_REASONING_API_KEY. ChatGPT's consumer subscription is not an API credential;
/// its separate MCP tunnel remains a separate external-client route.
/// </summary>
public sealed class OpenAiCompatibleReasoningProvider : IReasoningProvider
{
    private static readonly HttpClient Client = new(new HttpClientHandler())
    {
        Timeout = TimeSpan.FromSeconds(900)
    };

    private readonly Uri? _endpoint;
    private readonly string _apiKey;

    public string ProviderId => "openai-compatible";
    public string Model { get; }
    public bool RequiresLocalRuntime => false;
    public bool IsConfigured => _endpoint is not null;
    public string StatusMessage => IsConfigured
        ? "External reasoning endpoint · " + _endpoint!.Host
        : "External provider not configured · use local MCP client or configure an OpenAI-compatible endpoint";

    public OpenAiCompatibleReasoningProvider(
        string? endpoint = null,
        string? model = null,
        string? apiKey = null)
    {
        string rawEndpoint = (endpoint ?? Environment.GetEnvironmentVariable("NEXTAI_REASONING_ENDPOINT") ?? "").Trim();
        Model = (model ?? Environment.GetEnvironmentVariable("NEXTAI_REASONING_MODEL") ?? "").Trim();
        _apiKey = (apiKey ?? Environment.GetEnvironmentVariable("NEXTAI_REASONING_API_KEY") ?? "").Trim();

        if (Uri.TryCreate(rawEndpoint, UriKind.Absolute, out Uri? parsed) &&
            (parsed.Scheme == Uri.UriSchemeHttp || parsed.Scheme == Uri.UriSchemeHttps) &&
            !string.IsNullOrWhiteSpace(Model))
            _endpoint = parsed;
    }

    public async Task<string> CompleteAsync(string requestJson, CancellationToken cancellationToken = default)
    {
        if (_endpoint is null)
            throw new InvalidOperationException(
                "No external OpenAI-compatible provider is configured. Set NEXTAI_REASONING_ENDPOINT and NEXTAI_REASONING_MODEL. " +
                "Alternatively, connect ChatGPT or another MCP client to NextAI's local MCP server; no cloud API is required for local NextAI.");

        using var request = new HttpRequestMessage(HttpMethod.Post, _endpoint);
        if (!string.IsNullOrWhiteSpace(_apiKey))
            request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", _apiKey);
        request.Content = new StringContent(requestJson, Encoding.UTF8, "application/json");
        using HttpResponseMessage response = await Client.SendAsync(request, cancellationToken).ConfigureAwait(false);
        string body = await response.Content.ReadAsStringAsync(cancellationToken).ConfigureAwait(false);
        response.EnsureSuccessStatusCode();
        return body;
    }
}
