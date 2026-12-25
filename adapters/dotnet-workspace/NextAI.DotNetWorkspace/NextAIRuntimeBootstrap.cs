using System;
using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Threading.Tasks;

namespace NextAI.DotNetWorkspace
{
    /// <summary>
    /// Starts the single per-user NextAI Runtime Host when a native panel is used.
    /// Compatible with the current shared .NET Framework/.NET host adapter targets.
    /// </summary>
    public static class NextAIRuntimeBootstrap
    {
        private static readonly HttpClient Http = new HttpClient(new HttpClientHandler { UseProxy = false })
        {
            Timeout = TimeSpan.FromSeconds(3)
        };

        public static async Task EnsureReadyAsync()
        {
            if (await IsReadyAsync().ConfigureAwait(false)) return;

            string executable = ResolveRuntimeHost();
            if (string.IsNullOrWhiteSpace(executable))
                throw new InvalidOperationException(
                    "NextAI's local runtime component is missing. Use the NextAI installer Repair option; no remote model will be used.");

            string runtime = ResolveRuntimeDirectory();
            var start = new ProcessStartInfo
            {
                FileName = executable,
                Arguments = "--ensure --runtime-dir " + Quote(runtime) + " --wait-seconds 240",
                WorkingDirectory = Path.GetDirectoryName(executable),
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true
            };

            using (var process = new Process { StartInfo = start })
            {
                if (!process.Start())
                    throw new InvalidOperationException("Windows could not start the local NextAI runtime.");
                Task<string> stdout = process.StandardOutput.ReadToEndAsync();
                Task<string> stderr = process.StandardError.ReadToEndAsync();
                bool exited = await Task.Run(() => process.WaitForExit(250000)).ConfigureAwait(false);
                if (!exited)
                {
                    try { process.Kill(); } catch { }
                    throw new TimeoutException("The local NextAI model is taking too long to start. Retry from the assistant panel.");
                }
                string output = await stdout.ConfigureAwait(false);
                string error = await stderr.ConfigureAwait(false);
                if (process.ExitCode != 0)
                {
                    string log = Path.Combine(
                        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                        "NextAI", "Logs", "runtime-host.log");
                    throw new InvalidOperationException(
                        "NextAI could not start its local model. No drawing changes were made. " +
                        "Use NextAI Setup > Repair. If the issue continues, share this diagnostic file: " + log);
                }
            }

            if (!await IsReadyAsync().ConfigureAwait(false))
                throw new InvalidOperationException("The local NextAI model has not passed its ready check. No drawing changes were made.");
        }

        public static string ResolveRuntimeHost()
        {
            string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string[] candidates =
            {
                Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "NextAI.RuntimeHost.exe"),
                Path.Combine(local, "Programs", "NextAI", "NextAI.RuntimeHost.exe"),
                Path.Combine(local, "NextAI", "NextAI.RuntimeHost.exe")
            };
            foreach (string candidate in candidates)
                if (File.Exists(candidate)) return candidate;
            return null;
        }

        public static string ResolveRuntimeDirectory()
        {
            string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string shared = Path.Combine(local, "NextAI", "runtime", "NextAI");
            if (File.Exists(Path.Combine(shared, "nextai-model-manifest.json"))) return shared;

            string packaged = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "runtime", "NextAI");
            if (File.Exists(Path.Combine(packaged, "nextai-model-manifest.json"))) return packaged;
            return shared;
        }

        private static async Task<bool> IsReadyAsync()
        {
            try
            {
                using (HttpResponseMessage health = await Http.GetAsync("http://127.0.0.1:8001/health").ConfigureAwait(false))
                {
                    if (!health.IsSuccessStatusCode) return false;
                }
                using (HttpResponseMessage models = await Http.GetAsync("http://127.0.0.1:8001/v1/models").ConfigureAwait(false))
                {
                    if (!models.IsSuccessStatusCode) return false;
                    string body = await models.Content.ReadAsStringAsync().ConfigureAwait(false);
                    return body.IndexOf("next3d-nextai", StringComparison.Ordinal) >= 0;
                }
            }
            catch
            {
                return false;
            }
        }

        private static string Quote(string value) => "\"" + value.Replace("\"", "\\\"") + "\"";
    }
}
