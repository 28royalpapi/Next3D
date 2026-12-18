using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace NextAI.Desktop;

/// <summary>Validates and starts only the packaged 6,000-step local Windows model.</summary>
public sealed class NextAIRuntimeService : IDisposable
{
    private const string Host = "127.0.0.1";
    private const int Port = 8001;
    private const string Alias = "next3d-nextai";
    private static readonly HttpClient Http = new(new HttpClientHandler { UseProxy = false }) { Timeout = TimeSpan.FromSeconds(3) };
    private Process? _process;
    private bool _startedHere;
    private bool _disposed;

    public string State { get; private set; } = "not_started";
    public string Message { get; private set; } = "Local model has not been checked.";

    public async Task<bool> EnsureReadyAsync(CancellationToken token = default)
    {
        if (await IsReadyAsync(token))
        {
            State = "ready"; Message = "Local NextAI model is responding."; return true;
        }
        try
        {
            string runtime = ResolveRuntimeDirectory() ?? throw new DirectoryNotFoundException(
                "Install the verified Windows runtime in runtime\\NextAI beside NextAI.exe or %LOCALAPPDATA%\\NextAI\\runtime\\NextAI.");
            var package = ValidatePackage(runtime);

            // Reuse a server started by another host or by the hidden runtime supervisor.
            // This prevents AutoCAD, Revit and FreeCAD from racing to bind the same port.
            if (_process != null)
            {
                try
                {
                    if (_process.HasExited)
                    {
                        _process.Dispose();
                        _process = null;
                        _startedHere = false;
                    }
                }
                catch
                {
                    try { _process.Dispose(); } catch { }
                    _process = null;
                    _startedHere = false;
                }
            }

            using (Process? existing = FindRunningPackagedServer(package.Server))
            {
                if (existing != null)
                {
                    State = "starting";
                    Message = "Another NextAI host is starting the local model…";
                    if (await WaitForExistingServerAsync(existing, token))
                    {
                        State = "ready";
                        Message = "NextAI is ready. The shared local model is serving all installed hosts.";
                        return true;
                    }
                    if (!existing.HasExited)
                        throw new TimeoutException("The existing NextAI model server did not become ready within five minutes.");
                }
            }

            string state = Path.Combine(runtime, "state");
            Directory.CreateDirectory(state);
            string log = Path.Combine(state, "llama-server.log");
            string errors = Path.Combine(state, "llama-server-error.log");
            string layers = Environment.GetEnvironmentVariable("NEXTAI_N_GPU_LAYERS") ?? "0";
            if (!int.TryParse(layers, out int gpuLayers) || gpuLayers < 0 || gpuLayers > 999)
                throw new InvalidDataException("NEXTAI_N_GPU_LAYERS must be an integer from 0 to 999.");

            var info = new ProcessStartInfo
            {
                FileName = package.Server,
                WorkingDirectory = runtime,
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true
            };
            foreach (string arg in new[] { "--model", package.Model, "--mmproj", package.Projector,
                "--alias", Alias, "--host", Host, "--port", Port.ToString(),
                "--jinja", "--ctx-size", "8192",
                "--threads", Math.Max(1, Math.Min(Environment.ProcessorCount, 8)).ToString(),
                "--threads-batch", Math.Max(1, Math.Min(Environment.ProcessorCount, 8)).ToString(),
                "--timeout", "1800", "--n-gpu-layers", gpuLayers.ToString() })
                info.ArgumentList.Add(arg);

            _process = new Process { StartInfo = info, EnableRaisingEvents = true };
            _process.OutputDataReceived += (_, e) => { if (e.Data is not null) File.AppendAllText(log, e.Data + Environment.NewLine); };
            _process.ErrorDataReceived += (_, e) => { if (e.Data is not null) File.AppendAllText(errors, e.Data + Environment.NewLine); };
            if (!_process.Start()) throw new InvalidOperationException("Windows did not start llama-server.exe.");
            _startedHere = true;
            _process.BeginOutputReadLine();
            _process.BeginErrorReadLine();

            State = "starting"; Message = "Starting the local 6,000-step model…";
            DateTime deadline = DateTime.UtcNow.AddMinutes(5);
            while (DateTime.UtcNow < deadline)
            {
                token.ThrowIfCancellationRequested();
                if (_process.HasExited) throw new InvalidOperationException(
                    $"llama-server.exe exited with code {_process.ExitCode}. See {errors}.");
                if (await IsReadyAsync(token))
                {
                    State = "ready";
                    Message = "NextAI is ready. Inference is local; cloud fallback is disabled.";
                    return true;
                }
                await Task.Delay(1500, token);
            }
            throw new TimeoutException("The local model did not become ready within five minutes.");
        }
        catch (Exception ex)
        {
            State = "failed"; Message = ex.Message; StopStartedProcess(); return false;
        }
    }

    public static string? ResolveRuntimeDirectory()
    {
        string? overridePath = Environment.GetEnvironmentVariable("NEXTAI_RUNTIME_DIR");
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        string[] candidates = {
            overridePath ?? "",
            Path.Combine(AppContext.BaseDirectory, "runtime", "NextAI"),
            Path.Combine(local, "NextAI", "runtime", "NextAI")
        };
        return candidates.Where(x => !string.IsNullOrWhiteSpace(x))
            .Select(Path.GetFullPath)
            .FirstOrDefault(x => File.Exists(Path.Combine(x, "nextai-model-manifest.json")));
    }

    private static (string Server, string Model, string Projector) ValidatePackage(string runtime)
    {
        string manifestPath = Path.Combine(runtime, "nextai-model-manifest.json");
        string receiptPath = Path.Combine(runtime, "runtime-package-receipt.json");
        if (!File.Exists(manifestPath) || !File.Exists(receiptPath))
            throw new FileNotFoundException("NextAI runtime manifest or installation receipt is missing.");
        using JsonDocument manifest = JsonDocument.Parse(File.ReadAllText(manifestPath));
        using JsonDocument receipt = JsonDocument.Parse(File.ReadAllText(receiptPath));
        JsonElement m = manifest.RootElement, r = receipt.RootElement;
        if (m.GetProperty("optimizer_steps").GetInt32() != 6000 || r.GetProperty("optimizer_steps").GetInt32() != 6000)
            throw new InvalidDataException("Only the verified 6,000-step model is accepted.");
        if (m.GetProperty("language_model_quantization").GetString() != "Q4_K_M" ||
            m.GetProperty("vision_projector_quantization").GetString() != "Q8_0")
            throw new InvalidDataException("Expected the Q4_K_M/Q8_0 model pair.");
        if (!m.GetProperty("training_checkpoint_is_not_shipped").GetBoolean() ||
            !m.GetProperty("training_corpus_is_not_shipped").GetBoolean())
            throw new InvalidDataException("The distributable runtime must exclude training data.");
        if (r.GetProperty("model_alias").GetString() != Alias || r.GetProperty("product").GetString() != "Next3D NextAI")
            throw new InvalidDataException("The runtime identity is not NextAI.");
        JsonElement settings = m.GetProperty("runtime");
        if (settings.GetProperty("bind_host").GetString() != Host ||
            settings.GetProperty("cloud_fallback").GetBoolean() ||
            settings.GetProperty("api_key_required").GetBoolean())
            throw new InvalidDataException("Runtime is not local-only.");

        JsonElement[] modelEntries = m.GetProperty("files").EnumerateArray().ToArray();
        string modelRel = modelEntries.Single(x => x.GetProperty("file").GetString()!.Contains("Q4_K_M", StringComparison.OrdinalIgnoreCase)
            && !x.GetProperty("file").GetString()!.Contains("mmproj", StringComparison.OrdinalIgnoreCase)).GetProperty("file").GetString()!;
        string projRel = modelEntries.Single(x => x.GetProperty("file").GetString()!.Contains("mmproj-Q8_0", StringComparison.OrdinalIgnoreCase)).GetProperty("file").GetString()!;
        string model = SafePath(runtime, modelRel);
        string projector = SafePath(runtime, projRel);

        foreach (JsonElement item in r.GetProperty("files").EnumerateArray())
        {
            string relative = item.GetProperty("file").GetString()!;
            string path = SafePath(runtime, relative);
            if (new FileInfo(path).Length != item.GetProperty("size_bytes").GetInt64())
                throw new InvalidDataException("Model file size mismatch: " + relative);
            using FileStream stream = File.OpenRead(path);
            string actual = Convert.ToHexString(SHA256.HashData(stream)).ToLowerInvariant();
            string expected = item.GetProperty("sha256").GetString()!;
            if (!CryptographicOperations.FixedTimeEquals(Convert.FromHexString(actual), Convert.FromHexString(expected)))
                throw new InvalidDataException("Model SHA-256 mismatch: " + relative);
        }

        string server = SafePath(runtime, r.GetProperty("server_binary").GetString()!);
        using (FileStream stream = File.OpenRead(server))
        {
            string actual = Convert.ToHexString(SHA256.HashData(stream)).ToLowerInvariant();
            string expected = r.GetProperty("server_sha256").GetString()!;
            if (!CryptographicOperations.FixedTimeEquals(Convert.FromHexString(actual), Convert.FromHexString(expected)))
                throw new InvalidDataException("Windows llama-server SHA-256 mismatch.");
        }
        return (server, model, projector);
    }

    private static string SafePath(string root, string relative)
    {
        if (Path.IsPathRooted(relative)) throw new InvalidDataException("Runtime receipt contains an absolute path.");
        string prefix = Path.GetFullPath(root) + Path.DirectorySeparatorChar;
        string path = Path.GetFullPath(Path.Combine(root, relative));
        if (!path.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("Runtime receipt contains a path outside NextAI.");
        if (!File.Exists(path)) throw new FileNotFoundException("Runtime package file is missing: " + relative);
        return path;
    }

    private static Process? FindRunningPackagedServer(string expectedPath)
    {
        string expected = Path.GetFullPath(expectedPath);
        Process[] processes = Process.GetProcessesByName(Path.GetFileNameWithoutExtension(expected));
        foreach (Process process in processes)
        {
            bool match = false;
            try
            {
                if (!process.HasExited)
                {
                    string actual = process.MainModule?.FileName ?? "";
                    match = !string.IsNullOrWhiteSpace(actual) &&
                        string.Equals(Path.GetFullPath(actual), expected, StringComparison.OrdinalIgnoreCase);
                }
            }
            catch { }
            if (match)
            {
                foreach (Process other in processes)
                    if (!ReferenceEquals(other, process)) other.Dispose();
                return process;
            }
            process.Dispose();
        }
        return null;
    }

    private static async Task<bool> WaitForExistingServerAsync(Process process, CancellationToken token)
    {
        DateTime deadline = DateTime.UtcNow.AddMinutes(5);
        while (DateTime.UtcNow < deadline)
        {
            token.ThrowIfCancellationRequested();
            try { if (process.HasExited) return false; }
            catch { return false; }
            if (await IsReadyAsync(token)) return true;
            await Task.Delay(1500, token);
        }
        return false;
    }

    private static async Task<bool> IsReadyAsync(CancellationToken token)
    {
        try
        {
            using HttpResponseMessage response = await Http.GetAsync($"http://{Host}:{Port}/health", token);
            if (!response.IsSuccessStatusCode) return false;
            using JsonDocument body = JsonDocument.Parse(await response.Content.ReadAsStringAsync(token));
            return body.RootElement.TryGetProperty("status", out JsonElement state) &&
                state.GetString()?.Equals("ok", StringComparison.OrdinalIgnoreCase) is true;
        }
        catch (HttpRequestException) { return false; }
        catch (TaskCanceledException) { return false; }
        catch (JsonException) { return false; }
    }

    private void StopStartedProcess()
    {
        if (!_startedHere || _process is null) return;
        try { if (!_process.HasExited) _process.Kill(entireProcessTree: true); _process.WaitForExit(5000); } catch { }
        _process.Dispose(); _process = null; _startedHere = false;
    }

    public void Dispose()
    {
        if (_disposed) return;
        _disposed = true;
        StopStartedProcess();
    }
}
