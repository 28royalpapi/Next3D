using System;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Threading;
using Microsoft.Win32;

namespace NextAI.DotNetWorkspace
{
    /// <summary>
    /// Starts the per-user NextAI background runtime when a native CAD/BIM host loads.
    /// This class deliberately uses .NET Framework 4.0-compatible APIs for AutoCAD 2014.
    /// </summary>
    public static class NextAIRuntimeBootstrap
    {
        private const string HealthUrl = "http://127.0.0.1:8001/health";
        private const string MutexName = "Local\\NextAI.RuntimeBootstrap";

        public static void EnsureStarted()
        {
            if (IsHealthy()) return;

            using (var mutex = new Mutex(false, MutexName))
            {
                bool ownsMutex = false;
                try
                {
                    try { ownsMutex = mutex.WaitOne(0); }
                    catch (AbandonedMutexException) { ownsMutex = true; }
                    if (!ownsMutex) return;

                    // Another host or the visible NextAI desktop may have started it
                    // between the first health check and acquiring the mutex.
                    if (IsHealthy() || IsNextAIProcessRunning()) return;

                    string executable = ResolveNextAIExecutable();
                    if (string.IsNullOrWhiteSpace(executable) || !File.Exists(executable))
                    {
                        WriteDiagnostic("NextAI.exe was not found; the host panel will remain installed but offline.");
                        return;
                    }

                    var start = new ProcessStartInfo
                    {
                        FileName = executable,
                        Arguments = "--runtime-only",
                        WorkingDirectory = Path.GetDirectoryName(executable),
                        UseShellExecute = false,
                        CreateNoWindow = true,
                        WindowStyle = ProcessWindowStyle.Hidden
                    };
                    Process.Start(start);
                    WriteDiagnostic("Started the per-user NextAI runtime host.");
                }
                catch (Exception ex)
                {
                    WriteDiagnostic("Could not start the local runtime: " + ex.Message);
                }
                finally
                {
                    if (ownsMutex)
                    {
                        try { mutex.ReleaseMutex(); } catch { }
                    }
                }
            }
        }

        private static bool IsHealthy()
        {
            HttpWebRequest request = null;
            try
            {
                request = (HttpWebRequest)WebRequest.Create(HealthUrl);
                request.Proxy = null;
                request.Method = "GET";
                request.Timeout = 350;
                request.ReadWriteTimeout = 350;
                using (var response = (HttpWebResponse)request.GetResponse())
                    return response.StatusCode == HttpStatusCode.OK;
            }
            catch { return false; }
            finally { if (request != null) request.Abort(); }
        }

        private static bool IsNextAIProcessRunning()
        {
            Process[] processes = new Process[0];
            bool found = false;
            try
            {
                processes = Process.GetProcessesByName("NextAI");
                foreach (Process process in processes)
                {
                    try { if (!process.HasExited) found = true; }
                    catch { }
                    finally { process.Dispose(); }
                }
            }
            catch
            {
                foreach (Process process in processes)
                    try { process.Dispose(); } catch { }
            }
            return found;
        }

        private static string ResolveNextAIExecutable()
        {
            try
            {
                object configured = Registry.GetValue(
                    @"HKEY_CURRENT_USER\Software\Next3D\NextAI", "InstallDir", null);
                string installDir = configured as string;
                if (!string.IsNullOrWhiteSpace(installDir))
                {
                    string candidate = Path.Combine(installDir, "NextAI.exe");
                    if (File.Exists(candidate)) return candidate;
                }
            }
            catch { }

            string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            return Path.Combine(local, "Programs", "NextAI", "NextAI.exe");
        }

        private static void WriteDiagnostic(string message)
        {
            try
            {
                string root = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                    "NextAI", "state");
                Directory.CreateDirectory(root);
                File.AppendAllText(Path.Combine(root, "runtime-bootstrap.log"),
                    DateTime.UtcNow.ToString("o") + " " + message + Environment.NewLine);
            }
            catch { }
        }
    }
}