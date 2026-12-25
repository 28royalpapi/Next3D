using System.Diagnostics;
using Microsoft.Win32;
using System.Security.Cryptography;
using System.Text.Json;

namespace NextAI.RuntimeHost;

/// <summary>
/// Per-user hidden supervisor for the single local NextAI llama.cpp server.
/// It waits while no CAD/BIM host is open, starts the verified model when one
/// appears, and releases the model after the host applications have been idle.
/// </summary>
internal static class Program
{
    private const string Host = "127.0.0.1";
    private const int Port = 8001;
    private const string Alias = "next3d-nextai";
    private const string MutexName = @"Local\NextAI.RuntimeHost.v1";
    private const string StopEventName = @"Local\NextAI.RuntimeHost.Stop.v1";
    private static readonly TimeSpan PollInterval = TimeSpan.FromSeconds(2);
    private static readonly TimeSpan IdleGrace = TimeSpan.FromMinutes(2);
    private static readonly TimeSpan RestartBackoff = TimeSpan.FromSeconds(10);
    private static readonly HttpClient Http = new(new HttpClientHandler { UseProxy = false })
    {
        Timeout = TimeSpan.FromSeconds(3)
    };
    private static readonly object LogLock = new();

    [STAThread]
    private static int Main(string[] args)
    {
        try
        {
            string mode = args.FirstOrDefault(x => x.StartsWith("--", StringComparison.Ordinal)) ?? "--background";
            string? configuredRuntime = GetArgument(args, "--runtime-dir");
            string runtime = Path.GetFullPath(string.IsNullOrWhiteSpace(configuredRuntime)
                ? DefaultRuntimeDirectory()
                : configuredRuntime);

            return mode switch
            {
                "--ensure" => Ensure(runtime, ParseWaitSeconds(args)),
                "--stop" => StopSupervisor(),
                "--background" => RunBackground(runtime),
                _ => 2
            };
        }
        catch (Exception ex)
        {
            Log("FATAL " + ex);
            return 2;
        }
    }

    private static int Ensure(string runtimeDirectory, int waitSeconds)
    {
        if (IsModelReady())
        {
            StartBackground(runtimeDirectory);
            return 0;
        }

        StartBackground(runtimeDirectory);
        DateTime deadline = DateTime.UtcNow.AddSeconds(waitSeconds);
        string startupError = Path.Combine(runtimeDirectory, "state", "runtime-host-startup-error.txt");
        while (DateTime.UtcNow < deadline)
        {
            if (IsModelReady()) return 0;
            if (File.Exists(startupError))
            {
                string detail = File.ReadAllText(startupError).Trim();
                if (!string.IsNullOrWhiteSpace(detail))
                {
                    Log("Ensure detected a local runtime startup error: " + detail);
                    return 4;
                }
            }
            Thread.Sleep(1500);
        }

        Log("Ensure timed out waiting for local model health. See the runtime log for the last startup error.");
        return 4;
    }

    private static void StartBackground(string runtimeDirectory)
    {
        string executable = Environment.ProcessPath
            ?? throw new InvalidOperationException("Windows did not provide the Runtime Host executable path.");
        var info = new ProcessStartInfo
        {
            FileName = executable,
            Arguments = "--background --runtime-dir " + Quote(runtimeDirectory),
            UseShellExecute = false,
            CreateNoWindow = true,
            WorkingDirectory = AppContext.BaseDirectory
        };
        using Process? child = Process.Start(info);
        if (child is null) throw new InvalidOperationException("Windows could not start the background NextAI Runtime Host.");
        Log("Background supervisor requested.");
    }

    private static int StopSupervisor()
    {
        try
        {
            using EventWaitHandle stop = EventWaitHandle.OpenExisting(StopEventName);
            stop.Set();
        }
        catch (WaitHandleCannotBeOpenedException)
        {
            // Already stopped.
        }

        // Also remove the per-user auto-start entry when called by the uninstaller.
        try
        {
            using RegistryKey? run = Registry.CurrentUser.OpenSubKey(
                @"Software\Microsoft\Windows\CurrentVersion\Run", writable: true);
            run?.DeleteValue("NextAI Runtime Host", throwOnMissingValue: false);
        }
        catch (Exception ex)
        {
            Log("Could not remove the per-user startup entry: " + ex.Message);
        }
        return 0;
    }

    private static int RunBackground(string runtimeDirectory)
    {
        using var mutex = new Mutex(initiallyOwned: true, MutexName, out bool createdNew);
        if (!createdNew)
        {
            Log("A Runtime Host instance is already active; duplicate launch ignored.");
            return 0;
        }

        using var stop = new EventWaitHandle(false, EventResetMode.AutoReset, StopEventName);
        Process? server = null;
        DateTime serverStartedUtc = DateTime.MinValue;
        DateTime lastHostSeen = DateTime.MinValue;
        DateTime lastStartAttempt = DateTime.MinValue;
        bool loggedIdle = false;
        Log("Runtime Host monitoring started.");

        AppDomain.CurrentDomain.ProcessExit += (_, _) => StopServer(server);
        while (!stop.WaitOne(PollInterval))
        {
            bool hostOpen = IsSupportedHostOpen();
            if (hostOpen)
            {
                lastHostSeen = DateTime.UtcNow;
                loggedIdle = false;

                if (server is not null && SafeHasExited(server))
                {
                    Log("llama-server exited. It will be restarted if the local package remains valid.");
                    DisposeServer(server);
                    server = null;
                    serverStartedUtc = DateTime.MinValue;
                }

                if (server is not null && !IsModelReady() &&
                    serverStartedUtc != DateTime.MinValue &&
                    DateTime.UtcNow - serverStartedUtc > TimeSpan.FromMinutes(5))
                {
                    Log("Local model did not become healthy within five minutes; restarting the packaged server.");
                    StopServer(server);
                    DisposeServer(server);
                    server = null;
                    serverStartedUtc = DateTime.MinValue;
                }

                if (server is null && !IsModelReady() &&
                    DateTime.UtcNow - lastStartAttempt >= RestartBackoff)
                {
                    lastStartAttempt = DateTime.UtcNow;
                    string startupError = Path.Combine(runtimeDirectory, "state", "runtime-host-startup-error.txt");
                    try
                    {
                        try { if (File.Exists(startupError)) File.Delete(startupError); } catch { }
                        server = StartModelServer(runtimeDirectory);
                        serverStartedUtc = DateTime.UtcNow;
                        Log("Local model server process started.");
                    }
                    catch (Exception ex)
                    {
                        try
                        {
                            Directory.CreateDirectory(Path.GetDirectoryName(startupError)!);
                            File.WriteAllText(startupError, ex.Message);
                        }
                        catch { }
                        Log("Model startup failed: " + ex.Message);
                    }
                }
                else if (server is null && IsModelReady())
                {
                    // A previously running local server is already healthy.
                    // Do not launch a duplicate on the same fixed port.
                }
            }
            else
            {
                if (!loggedIdle)
                {
                    Log("No supported CAD/BIM host is open. The supervisor is waiting without loading the model.");
                    loggedIdle = true;
                }

                if (server is not null && lastHostSeen != DateTime.MinValue &&
                    DateTime.UtcNow - lastHostSeen >= IdleGrace)
                {
                    Log("All supported hosts have been closed. Releasing the local model after the idle grace period.");
                    StopServer(server);
                    DisposeServer(server);
                    server = null;
                    serverStartedUtc = DateTime.MinValue;
                    lastHostSeen = DateTime.MinValue;
                }
            }
        }

        Log("Stop requested; shutting down the local model server.");
        StopServer(server);
        DisposeServer(server);
        Log("Runtime Host stopped.");
        return 0;
    }

    private static Process StartModelServer(string runtimeDirectory)
    {
        var package = ValidateRuntimePackage(runtimeDirectory);
        int threads = Math.Max(1, Math.Min(Environment.ProcessorCount, 8));
        string gpuLayers = Environment.GetEnvironmentVariable("NEXTAI_N_GPU_LAYERS") ?? "0";
        if (!int.TryParse(gpuLayers, out int parsedLayers) || parsedLayers < 0 || parsedLayers > 999)
            parsedLayers = 0;

        Directory.CreateDirectory(Path.Combine(runtimeDirectory, "state"));
        var info = new ProcessStartInfo
        {
            FileName = package.Server,
            WorkingDirectory = runtimeDirectory,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true
        };
        foreach (string arg in new[]
        {
            "--model", package.Model,
            "--mmproj", package.Projector,
            "--alias", Alias,
            "--host", Host,
            "--port", Port.ToString(),
            "--jinja",
            "--ctx-size", "8192",
            "--threads", threads.ToString(),
            "--threads-batch", threads.ToString(),
            "--timeout", "1800",
            "--n-gpu-layers", parsedLayers.ToString()
        })
            info.ArgumentList.Add(arg);

        info.Environment["LLAMA_ARG_HOST"] = Host;
        info.Environment["LLAMA_ARG_PORT"] = Port.ToString();

        var process = new Process { StartInfo = info, EnableRaisingEvents = true };
        string logPath = Path.Combine(runtimeDirectory, "state", "llama-server.log");
        string errorPath = Path.Combine(runtimeDirectory, "state", "llama-server-error.log");
        process.OutputDataReceived += (_, e) => { if (e.Data is not null) AppendLog(logPath, e.Data); };
        process.ErrorDataReceived += (_, e) => { if (e.Data is not null) AppendLog(errorPath, e.Data); };
        if (!process.Start())
        {
            process.Dispose();
            throw new InvalidOperationException("Windows could not start the packaged llama-server.exe.");
        }
        process.BeginOutputReadLine();
        process.BeginErrorReadLine();
        return process;
    }

    private static (string Server, string Model, string Projector) ValidateRuntimePackage(string root)
    {
        string manifestPath = Path.Combine(root, "nextai-model-manifest.json");
        string receiptPath = Path.Combine(root, "runtime-package-receipt.json");
        if (!File.Exists(manifestPath) || !File.Exists(receiptPath))
            throw new FileNotFoundException("The installed NextAI model manifest or package receipt is missing.");

        using JsonDocument manifest = JsonDocument.Parse(File.ReadAllText(manifestPath));
        using JsonDocument receipt = JsonDocument.Parse(File.ReadAllText(receiptPath));
        JsonElement m = manifest.RootElement;
        JsonElement r = receipt.RootElement;

        if (ReadString(m, "product") != "Next3D NextAI" ||
            ReadString(r, "product") != "Next3D NextAI" ||
            ReadInt(m, "optimizer_steps") != 6000 ||
            ReadInt(r, "optimizer_steps") != 6000)
            throw new InvalidDataException("The installed model is not the verified NextAI 6,000-step package.");
        if (!ReadBool(m, "training_checkpoint_is_not_shipped") ||
            !ReadBool(m, "training_corpus_is_not_shipped"))
            throw new InvalidDataException("The distributable runtime must exclude training checkpoints and training corpora.");
        if (ReadString(m, "language_model_quantization") != "Q4_K_M" ||
            ReadString(m, "vision_projector_quantization") != "Q8_0")
            throw new InvalidDataException("The installed NextAI package does not contain the required Q4_K_M/Q8_0 model pair.");

        JsonElement evaluation = m.GetProperty("evaluation");
        if (ReadString(evaluation, "status") != "PARTIAL_HELDOUT_DIAGNOSTIC_COMPLETE")
            throw new InvalidDataException("The installed model package is missing its recorded evaluation status.");

        JsonElement runtime = m.GetProperty("runtime");
        if (ReadString(runtime, "bind_host") != Host ||
            ReadString(runtime, "model_alias") != Alias ||
            ReadInt(runtime, "port") != Port ||
            !IsExplicitFalse(runtime, "cloud_fallback") ||
            !IsExplicitFalse(runtime, "api_key_required"))
            throw new InvalidDataException("The model runtime is not configured for local-only NextAI inference.");

        var modelEntries = m.GetProperty("files").EnumerateArray().ToArray();
        JsonElement languageEntry = modelEntries.Single(x => ReadString(x, "kind") == "language_model");
        JsonElement projectorEntry = modelEntries.Single(x => ReadString(x, "kind") == "vision_projector");
        string modelRelative = ReadString(languageEntry, "file");
        string projectorRelative = ReadString(projectorEntry, "file");
        string model = SafePath(root, modelRelative);
        string projector = SafePath(root, projectorRelative);

        long total = 0;
        foreach (JsonElement item in modelEntries)
        {
            string relative = ReadString(item, "file");
            string path = SafePath(root, relative);
            long size = new FileInfo(path).Length;
            if (size != ReadLong(item, "size_bytes"))
                throw new InvalidDataException("NextAI model file size mismatch: " + relative);
            using (FileStream header = File.OpenRead(path))
            {
                byte[] signature = new byte[4];
                if (header.Read(signature, 0, signature.Length) != signature.Length ||
                    System.Text.Encoding.ASCII.GetString(signature) != "GGUF")
                    throw new InvalidDataException("NextAI model file is not a GGUF container: " + relative);
            }
            if (!HashMatches(path, ReadString(item, "sha256")))
                throw new InvalidDataException("NextAI model SHA-256 mismatch: " + relative);
            total += size;
        }
        if (total != ReadLong(m, "total_gguf_bytes") || total > 1_500_000_000)
            throw new InvalidDataException("NextAI GGUF package size does not match its manifest or exceeds the release ceiling.");

        string server = SafePath(root, ReadString(r, "server_binary"));
        if (!HashMatches(server, ReadString(r, "server_sha256")))
            throw new InvalidDataException("The packaged llama-server.exe failed its SHA-256 check.");

        return (server, model, projector);
    }

    private static bool IsModelReady()
    {
        try
        {
            using HttpResponseMessage health = Http.GetAsync($"http://{Host}:{Port}/health").GetAwaiter().GetResult();
            if (!health.IsSuccessStatusCode) return false;
            using HttpResponseMessage models = Http.GetAsync($"http://{Host}:{Port}/v1/models").GetAwaiter().GetResult();
            if (!models.IsSuccessStatusCode) return false;
            string body = models.Content.ReadAsStringAsync().GetAwaiter().GetResult();
            return body.Contains(Alias, StringComparison.Ordinal);
        }
        catch
        {
            return false;
        }
    }

    private static bool IsSupportedHostOpen()
    {
        string[] hostNames = { "acad", "revit", "freecad", "freecadcmd", "bimcraft", "nextbim", "nextai" };
        try
        {
            foreach (Process process in Process.GetProcesses())
            {
                try
                {
                    if (hostNames.Contains(process.ProcessName, StringComparer.OrdinalIgnoreCase))
                        return true;
                }
                catch { }
                finally { process.Dispose(); }
            }
        }
        catch { }
        return false;
    }

    private static string DefaultRuntimeDirectory()
    {
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        return Path.Combine(local, "NextAI", "runtime", "NextAI");
    }

    private static void StopServer(Process? server)
    {
        if (server is null) return;
        try
        {
            if (!server.HasExited) server.Kill(entireProcessTree: true);
            server.WaitForExit(5000);
        }
        catch (Exception ex) { Log("Server shutdown warning: " + ex.Message); }
    }

    private static void DisposeServer(Process server)
    {
        try { server.Dispose(); } catch { }
    }

    private static bool SafeHasExited(Process process)
    {
        try { return process.HasExited; }
        catch { return true; }
    }

    private static string SafePath(string root, string relative)
    {
        if (string.IsNullOrWhiteSpace(relative) || Path.IsPathRooted(relative))
            throw new InvalidDataException("The runtime manifest contains an invalid relative path.");
        string prefix = Path.GetFullPath(root).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
        string path = Path.GetFullPath(Path.Combine(root, relative));
        if (!path.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("The runtime manifest points outside the installed NextAI folder.");
        if (!File.Exists(path)) throw new FileNotFoundException("A required NextAI runtime file is missing: " + relative);
        return path;
    }

    private static bool HashMatches(string path, string expected)
    {
        using FileStream stream = File.OpenRead(path);
        byte[] actual = SHA256.HashData(stream);
        byte[] claimed;
        try { claimed = Convert.FromHexString(expected); }
        catch { return false; }
        return CryptographicOperations.FixedTimeEquals(actual, claimed);
    }

    private static string? GetArgument(string[] args, string name)
    {
        for (int i = 0; i < args.Length - 1; i++)
            if (args[i].Equals(name, StringComparison.OrdinalIgnoreCase)) return args[i + 1];
        return null;
    }

    private static int ParseWaitSeconds(string[] args)
    {
        string value = GetArgument(args, "--wait-seconds") ?? string.Empty;
        return int.TryParse(value, out int parsed) ? Math.Clamp(parsed, 10, 300) : 180;
    }

    private static string Quote(string value) => "\"" + value.Replace("\"", "\\\"") + "\"";
    private static string ReadString(JsonElement e, string name) =>
        e.TryGetProperty(name, out JsonElement v) && v.ValueKind == JsonValueKind.String ? v.GetString() ?? "" : "";
    private static int ReadInt(JsonElement e, string name) =>
        e.TryGetProperty(name, out JsonElement v) && v.TryGetInt32(out int n) ? n : -1;
    private static long ReadLong(JsonElement e, string name) =>
        e.TryGetProperty(name, out JsonElement v) && v.TryGetInt64(out long n) ? n : -1;
    private static bool ReadBool(JsonElement e, string name) =>
        e.TryGetProperty(name, out JsonElement v) && v.ValueKind == JsonValueKind.True;
    private static bool IsExplicitFalse(JsonElement e, string name) =>
        e.TryGetProperty(name, out JsonElement v) && v.ValueKind == JsonValueKind.False;

    private static void AppendLog(string path, string line)
    {
        try { File.AppendAllText(path, DateTimeOffset.Now.ToString("O") + " " + line + Environment.NewLine); }
        catch { }
    }

    private static void Log(string message)
    {
        try
        {
            lock (LogLock)
            {
                string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                string folder = Path.Combine(local, "NextAI", "Logs");
                Directory.CreateDirectory(folder);
                File.AppendAllText(Path.Combine(folder, "runtime-host.log"),
                    DateTimeOffset.Now.ToString("O") + " " + message + Environment.NewLine);
            }
        }
        catch { }
    }
}
