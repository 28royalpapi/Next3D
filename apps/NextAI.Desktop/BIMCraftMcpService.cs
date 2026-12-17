using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using NextAI.DotNetWorkspace;

namespace NextAI.Desktop;

/// <summary>
/// Connects to the user's existing BIMCraft desktop project through its official local MCP CLI.
/// Every write is derived from the live command catalogue, dry-run first, then executed as one
/// user-approved atomic batch. No command ids or parameter names are invented by this adapter.
/// </summary>
public sealed class BIMCraftMcpService : IDisposable
{
    private const string ProtocolVersion = "2025-06-18";
    private const string AdapterVersion = "0.2.0";
    private static readonly HttpClient BrokerHttp = new() { Timeout = TimeSpan.FromSeconds(2) };
    private readonly BlockingCollection<string> _lines = new(new ConcurrentQueue<string>());
    private readonly object _writeGate = new();
    private readonly object _requestGate = new();
    private Process? _process;
    private Task? _readerTask;
    private long _requestId;
    private string _serverVersion = "";
    private string _protocol = "";
    private Dictionary<string, JsonElement> _mcpTools = new(StringComparer.Ordinal);
    private volatile bool _disposed;
    private bool _brokerRegistered;
    private DateTime _lastWorkspacePublishUtc = DateTime.MinValue;
    private string? _lastObservedDocumentId;
    private string? _lastObservedDocumentPath;
    private int _queuePollActive;

    public bool IsConnected { get; private set; }
    public string Message { get; private set; } = "BIMCraft is not connected.";
    public IReadOnlyCollection<string> DiscoveredCommands { get; private set; } = Array.Empty<string>();
    public string ServerVersion => _serverVersion;

    private static string ResolveBimCraftCli()
    {
        // An explicit override remains available for portable/custom installs.
        string configured = Environment.GetEnvironmentVariable("BIMCRAFT_CLI")?.Trim() ?? "";
        if (!string.IsNullOrWhiteSpace(configured)) return configured;

        // In normal desktop use the BIMCraft project is already open. Its CLI is
        // installed beside the running executable, so customers do not have to
        // edit PATH or set an environment variable.
        foreach (string processName in new[] { "bimcraft", "nextbim" })
        {
            foreach (Process host in Process.GetProcessesByName(processName))
            {
                using (host)
                {
                    try
                    {
                        string? hostPath = host.MainModule?.FileName;
                        string? folder = string.IsNullOrWhiteSpace(hostPath)
                            ? null : Path.GetDirectoryName(hostPath);
                        if (string.IsNullOrWhiteSpace(folder)) continue;
                        foreach (string cliName in new[] { "bimcraft-cli.exe", "nextbim-cli.exe" })
                        {
                            string candidate = Path.Combine(folder, cliName);
                            if (File.Exists(candidate)) return candidate;
                        }
                    }
                    catch
                    {
                        // Process metadata can be protected by Windows; continue
                        // to the next process and then the normal PATH fallback.
                    }
                }
            }
        }

        // Search common per-user and machine install folders for a standard install.
        string programFiles = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
        string localPrograms = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "Programs");
        foreach (string folder in new[]
        {
            Path.Combine(programFiles, "BIMCraft"),
            Path.Combine(programFiles, "Next BIM"),
            Path.Combine(programFiles, "NextBIM"),
            Path.Combine(localPrograms, "BIMCraft"),
            Path.Combine(localPrograms, "Next BIM"),
            Path.Combine(localPrograms, "NextBIM")
        })
        {
            foreach (string cliName in new[] { "bimcraft-cli.exe", "nextbim-cli.exe" })
            {
                string candidate = Path.Combine(folder, cliName);
                if (File.Exists(candidate)) return candidate;
            }
        }

        // Last fallback supports PATH-based portable or package-manager installs.
        return "bimcraft-cli";
    }

    public void Start()
    {
        ObjectDisposedException.ThrowIf(_disposed, this);
        if (IsConnected) return;
        string executable = ResolveBimCraftCli();

        var info = new ProcessStartInfo
        {
            FileName = executable,
            UseShellExecute = false,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            CreateNoWindow = true,
            WorkingDirectory = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile)
        };
        info.ArgumentList.Add("mcp");
        info.ArgumentList.Add("--connect");
        if (OperatingSystem.IsWindows())
            info.Environment["NEXTAI_HOST_ID"] = "bimcraft";

        try
        {
            _process = new Process { StartInfo = info, EnableRaisingEvents = true };
            _process.ErrorDataReceived += (_, _) => { /* MCP stderr is diagnostic only; never shown as model instructions. */ };
            if (!_process.Start()) throw new InvalidOperationException("Windows did not start bimcraft-cli.");
            _process.BeginErrorReadLine();
            _readerTask = Task.Run(ReadStdoutLoop);

            JsonElement initialized = Request("initialize", new
            {
                protocolVersion = ProtocolVersion,
                capabilities = new { },
                clientInfo = new { name = "NextAI", version = AdapterVersion }
            });
            Notify("notifications/initialized", new { });
            _protocol = initialized.TryGetProperty("protocolVersion", out var protocol)
                ? protocol.GetString() ?? "" : "";
            if (!initialized.TryGetProperty("serverInfo", out var serverInfo) ||
                !serverInfo.TryGetProperty("version", out var serverVersion))
                throw new InvalidDataException("BIMCraft did not publish its native MCP server version.");
            _serverVersion = serverVersion.GetString() ?? "";
            ValidateServerCompatibility(_serverVersion, _protocol);

            JsonElement toolsResult = Request("tools/list", new { });
            if (!toolsResult.TryGetProperty("tools", out var toolArray) || toolArray.ValueKind != JsonValueKind.Array)
                throw new InvalidDataException("BIMCraft MCP did not return its live tools catalogue.");
            _mcpTools = toolArray.EnumerateArray()
                .Where(x => x.TryGetProperty("name", out var name) && name.ValueKind == JsonValueKind.String)
                .ToDictionary(x => x.GetProperty("name").GetString()!, x => x.Clone(), StringComparer.Ordinal);

            foreach (string required in new[] { "inspect_model", "list_commands", "query_elements", "script" })
                if (!_mcpTools.ContainsKey(required))
                    throw new InvalidDataException("The installed BIMCraft MCP server does not advertise required tool " + required + ".");

            DiscoveredCommands = DiscoverCommands();
            if (DiscoveredCommands.Count == 0)
                throw new InvalidDataException("BIMCraft's live list_commands catalogue returned no typed command ids.");

            IsConnected = true;
            Message = "Connected to the open BIMCraft project through local MCP " + _protocol +
                      " (server " + _serverVersion + ").";
            WriteHeartbeat(true);
            try
            {
                RegisterBrokerHost();
                PublishWorkspaceSnapshot(force: true);
            }
            catch (Exception ex)
            {
                Message += " The live-workspace broker is not ready: " + ex.Message;
            }
        }
        catch
        {
            CloseProcess();
            throw;
        }
    }

    private static void ValidateServerCompatibility(string serverVersion, string protocol)
    {
        if (!Version.TryParse(serverVersion, out Version? actual) || actual < new Version(0, 12, 0))
            throw new InvalidDataException("BIMCraft server 0.12.0 or later is required; detected " + serverVersion + ".");
        if (protocol is not ("2025-06-18" or "2025-03-26" or "2024-11-05"))
            throw new InvalidDataException("Unsupported BIMCraft MCP protocol: " + protocol);
    }

    private void ReadStdoutLoop()
    {
        try
        {
            if (_process?.StandardOutput is null) return;
            string? line;
            while ((line = _process.StandardOutput.ReadLine()) is not null)
                _lines.Add(line);
        }
        catch (InvalidOperationException) { }
        finally
        {
            try { _lines.Add(""); } catch { }
        }
    }

    private JsonElement Request(string method, object parameters)
    {
        lock (_requestGate)
        {
            if (_process is null || _process.HasExited)
                throw new IOException("BIMCraft MCP process is not running.");
            long id = Interlocked.Increment(ref _requestId);
            Send(new { jsonrpc = "2.0", id, method, @params = parameters });
            DateTime deadline = DateTime.UtcNow.AddSeconds(25);
            while (DateTime.UtcNow < deadline)
            {
                if (!_lines.TryTake(out string? line, TimeSpan.FromSeconds(1)))
                    continue;
                if (string.IsNullOrWhiteSpace(line))
                {
                    if (_process.HasExited) throw new IOException("BIMCraft MCP process closed its output stream.");
                    continue;
                }
                using JsonDocument message = JsonDocument.Parse(line);
                JsonElement root = message.RootElement;
                if (!root.TryGetProperty("id", out JsonElement responseId) ||
                    responseId.ValueKind != JsonValueKind.Number || responseId.GetInt64() != id)
                    continue;
                if (root.TryGetProperty("error", out JsonElement error))
                    throw new InvalidOperationException("BIMCraft MCP " + method + " failed: " + error.GetRawText());
                if (!root.TryGetProperty("result", out JsonElement result) || result.ValueKind != JsonValueKind.Object)
                    throw new InvalidDataException("BIMCraft MCP " + method + " returned no result object.");
                return result.Clone();
            }
            throw new TimeoutException("Timed out waiting for BIMCraft MCP method " + method + ".");
        }
    }

    private void Notify(string method, object parameters) =>
        Send(new { jsonrpc = "2.0", method, @params = parameters });

    private void Send(object message)
    {
        if (_process?.StandardInput is null || _process.HasExited)
            throw new IOException("BIMCraft MCP stdin is not available.");
        string json = JsonSerializer.Serialize(message);
        lock (_writeGate)
        {
            _process.StandardInput.WriteLine(json);
            _process.StandardInput.Flush();
        }
    }

    private JsonElement CallTool(string name, object arguments)
    {
        if (!_mcpTools.ContainsKey(name))
            throw new InvalidOperationException("BIMCraft did not advertise MCP tool " + name + ".");
        JsonElement result = Request("tools/call", new { name, arguments });
        if (result.TryGetProperty("isError", out JsonElement isError) && isError.ValueKind == JsonValueKind.True)
            throw new InvalidOperationException("BIMCraft MCP tool " + name + " returned isError.");
        return ExtractStructuredContent(result);
    }

    private static JsonElement ExtractStructuredContent(JsonElement result)
    {
        if (result.TryGetProperty("structuredContent", out JsonElement structured))
            return structured.Clone();
        if (result.TryGetProperty("content", out JsonElement content) && content.ValueKind == JsonValueKind.Array)
        {
            var textParts = new List<string>();
            foreach (JsonElement item in content.EnumerateArray())
            {
                if (!item.TryGetProperty("text", out JsonElement text) || text.ValueKind != JsonValueKind.String)
                    continue;
                textParts.Add(text.GetString() ?? "");
            }
            if (textParts.Count == 1)
            {
                try
                {
                    using JsonDocument parsed = JsonDocument.Parse(textParts[0]);
                    return parsed.RootElement.Clone();
                }
                catch (JsonException)
                {
                    using JsonDocument plain = JsonDocument.Parse(JsonSerializer.Serialize(textParts[0]));
                    return plain.RootElement.Clone();
                }
            }
            if (textParts.Count > 1)
            {
                using JsonDocument combined = JsonDocument.Parse(JsonSerializer.Serialize(textParts));
                return combined.RootElement.Clone();
            }
        }
        return result.Clone();
    }

    private void RegisterBrokerHost()
    {
        if (_brokerRegistered) return;
        string tokenPath = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "NextAI", "broker.token");
        if (!File.Exists(tokenPath))
            throw new FileNotFoundException("NextAI broker token is missing; BIMCraft MCP can connect, but live operator observation is unavailable.");
        string token = File.ReadAllText(tokenPath).Trim();
        if (token.Length < 32) throw new InvalidOperationException("NextAI broker token is invalid.");

        var payload = new
        {
            host = new
            {
                host_id = "bimcraft",
                product_name = "BIMCraft",
                application_version = _serverVersion,
                adapter_id = "bimcraft-local-mcp",
                adapter_version = AdapterVersion,
                api_version = _protocol,
                operating_system = "windows",
                capability_profile = "semantic-bim"
            },
            capabilities = new[]
            {
                new { id = "bimcraft.inspect_model", access = "observe", status = "implemented" },
                new { id = "bimcraft.list_commands", access = "observe", status = "implemented" },
                new { id = "bimcraft.query_elements", access = "observe", status = "implemented" },
                new { id = "bimcraft.execute_atomic", access = "modify", status = "implemented" }
            }
        };
        using var request = new HttpRequestMessage(HttpMethod.Post, "http://127.0.0.1:8020/v1/hosts/register");
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token);
        request.Content = new StringContent(JsonSerializer.Serialize(payload), System.Text.Encoding.UTF8, "application/json");
        using HttpResponseMessage response = BrokerHttp.SendAsync(request).GetAwaiter().GetResult();
        response.EnsureSuccessStatusCode();
        _brokerRegistered = true;
    }

    private static bool HasExplicitNullActiveDocument(JsonElement desktopMap)
    {
        if (desktopMap.ValueKind != JsonValueKind.Object) return false;
        bool sawNull = false;
        foreach (string key in new[] { "document", "active_document", "project" })
        {
            if (!desktopMap.TryGetProperty(key, out JsonElement value)) continue;
            if (value.ValueKind == JsonValueKind.Object) return false;
            if (value.ValueKind == JsonValueKind.Null) sawNull = true;
        }
        return sawNull;
    }

    private static JsonElement FindObject(JsonElement root, params string[] names)
    {
        if (root.ValueKind == JsonValueKind.Object)
        {
            foreach (string name in names)
                if (root.TryGetProperty(name, out JsonElement value) && value.ValueKind == JsonValueKind.Object)
                    return value;
            foreach (JsonProperty property in root.EnumerateObject())
            {
                JsonElement found = FindObject(property.Value, names);
                if (found.ValueKind == JsonValueKind.Object) return found;
            }
        }
        else if (root.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement item in root.EnumerateArray())
            {
                JsonElement found = FindObject(item, names);
                if (found.ValueKind == JsonValueKind.Object) return found;
            }
        }
        return default;
    }

    private static JsonElement FindArray(JsonElement root, params string[] names)
    {
        if (root.ValueKind == JsonValueKind.Object)
        {
            foreach (string name in names)
                if (root.TryGetProperty(name, out JsonElement value) && value.ValueKind == JsonValueKind.Array)
                    return value;
            foreach (JsonProperty property in root.EnumerateObject())
            {
                JsonElement found = FindArray(property.Value, names);
                if (found.ValueKind == JsonValueKind.Array) return found;
            }
        }
        else if (root.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement item in root.EnumerateArray())
            {
                JsonElement found = FindArray(item, names);
                if (found.ValueKind == JsonValueKind.Array) return found;
            }
        }
        return default;
    }

    private static string ReadFirstString(JsonElement root, params string[] names)
    {
        foreach (string name in names)
            if (root.ValueKind == JsonValueKind.Object &&
                root.TryGetProperty(name, out JsonElement value) &&
                value.ValueKind is JsonValueKind.String or JsonValueKind.Number &&
                !string.IsNullOrWhiteSpace(value.ToString()))
                return value.ToString();
        return "";
    }

    private static Dictionary<string, object?> NativeObject(JsonElement raw)
    {
        var result = new Dictionary<string, object?>(StringComparer.Ordinal);
        string id = ReadFirstString(raw, "id", "uid", "element_id", "guid", "uuid");
        if (raw.ValueKind == JsonValueKind.Object &&
            raw.TryGetProperty("id", out JsonElement numericId) &&
            numericId.ValueKind == JsonValueKind.Number &&
            string.IsNullOrWhiteSpace(id))
            id = numericId.ToString();
        if (string.IsNullOrWhiteSpace(id)) return result;
        result["id"] = id;
        foreach (string key in new[]
        {
            "name", "label", "type", "type_name", "category", "level", "level_id",
            "host_id", "parent_id", "bounds", "bounding_box", "location", "position",
            "parameters", "properties", "relationships"
        })
        {
            if (raw.ValueKind == JsonValueKind.Object &&
                raw.TryGetProperty(key, out JsonElement value) &&
                value.ValueKind is not (JsonValueKind.Null or JsonValueKind.Undefined))
                result[key == "type_name" ? "type" : key == "bounding_box" ? "bounds" :
                       key == "position" ? "location" : key] = value.Clone();
        }
        return result;
    }

    private bool PublishWorkspaceSnapshot(bool force = false)
    {
        if (!IsConnected || _disposed) return false;
        if (!force && (DateTime.UtcNow - _lastWorkspacePublishUtc).TotalSeconds < 3) return true;
        try
        {
            RegisterBrokerHost();
            JsonElement desktop = _mcpTools.ContainsKey("desktop_context")
                ? CallTool("desktop_context", new { })
                : default;
            JsonElement desktopMap = FindObject(desktop, "context", "desktop");
            if (desktopMap.ValueKind != JsonValueKind.Object) desktopMap = desktop;

            // Only an explicit null active document from a still-connected
            // desktop MCP service is a BIMCraft close event. MCP disconnection
            // and service shutdown never create a persistence marker.
            if (HasExplicitNullActiveDocument(desktopMap))
            {
                string previousId = _lastObservedDocumentId ?? "";
                string previousPath = _lastObservedDocumentPath ?? "";
                if (!string.IsNullOrWhiteSpace(previousId) && !string.IsNullOrWhiteSpace(previousPath))
                    NativeOperatorTraceRecorder.RecordNativeDocumentClosed(
                        "bimcraft", _serverVersion, previousId, previousPath,
                        "BIMCraft.desktop_context.active_document_null");
                _lastObservedDocumentId = null;
                _lastObservedDocumentPath = null;
                _lastWorkspacePublishUtc = DateTime.UtcNow;
                return true;
            }

            JsonElement inspected = CallTool("inspect_model", new { });
            JsonElement commandCatalogue = CallTool("list_commands", new { });
            JsonElement modelMap = FindObject(inspected, "model", "project");
            if (modelMap.ValueKind != JsonValueKind.Object) modelMap = inspected;

            JsonElement rawDocument = FindObject(desktopMap, "document", "active_document", "project");
            if (rawDocument.ValueKind != JsonValueKind.Object)
                rawDocument = FindObject(modelMap, "document", "active_document", "project");
            var document = new Dictionary<string, object?>(StringComparer.Ordinal);
            if (rawDocument.ValueKind == JsonValueKind.Object)
            {
                string id = ReadFirstString(rawDocument, "id", "uid", "uuid", "guid");
                if (!string.IsNullOrWhiteSpace(id)) document["id"] = id;
                foreach (string key in new[] { "name", "label", "path", "file", "dirty", "modified" })
                    if (rawDocument.TryGetProperty(key, out JsonElement value)) document[key] = value.Clone();
                string path = ReadFirstString(rawDocument, "path", "file");
                if (!string.IsNullOrWhiteSpace(id) && !string.IsNullOrWhiteSpace(path))
                {
                    _lastObservedDocumentId = id;
                    _lastObservedDocumentPath = path;
                }
            }

            JsonElement rawObjects = FindArray(modelMap, "objects", "elements");
            if (rawObjects.ValueKind != JsonValueKind.Array)
                rawObjects = FindArray(inspected, "objects", "elements");
            var objects = new List<Dictionary<string, object?>>();
            int reportedCount = rawObjects.ValueKind == JsonValueKind.Array ? rawObjects.GetArrayLength() : 0;
            if (rawObjects.ValueKind == JsonValueKind.Array)
            {
                foreach (JsonElement raw in rawObjects.EnumerateArray().Take(3000))
                {
                    Dictionary<string, object?> item = NativeObject(raw);
                    if (item.Count > 0) objects.Add(item);
                }
            }

            JsonElement activeView = FindObject(desktopMap, "active_view", "view");
            JsonElement selection = FindArray(desktopMap, "selection", "selected_elements");
            JsonElement units = FindObject(desktopMap, "units");
            if (units.ValueKind != JsonValueKind.Object) units = FindObject(modelMap, "units");
            JsonElement coordinates = FindObject(desktopMap, "coordinate_system");
            if (coordinates.ValueKind != JsonValueKind.Object) coordinates = FindObject(modelMap, "coordinate_system");
            var snapshot = new Dictionary<string, object?>(StringComparer.Ordinal)
            {
                ["application_name"] = "BIMCraft",
                ["application_version"] = _serverVersion,
                ["document"] = document,
                ["active_view"] = activeView.ValueKind == JsonValueKind.Object ? activeView.Clone() : new Dictionary<string, object?>(),
                ["selection"] = selection.ValueKind == JsonValueKind.Array ? selection.Clone() : Array.Empty<object>(),
                ["units"] = units.ValueKind == JsonValueKind.Object ? units.Clone() : new Dictionary<string, object?>(),
                ["coordinate_system"] = coordinates.ValueKind == JsonValueKind.Object ? coordinates.Clone() : new Dictionary<string, object?>(),
                ["active_command"] = ReadFirstString(desktopMap, "active_command"),
                ["objects"] = objects,
                ["object_count"] = Math.Max(reportedCount, objects.Count),
                ["objects_truncated"] = reportedCount > objects.Count,
                ["native_catalogue"] = new Dictionary<string, object?> { ["commands"] = commandCatalogue.Clone() },
                ["workspace_summary"] = new { source = "BIMCraft live MCP desktop_context + inspect_model + list_commands", observed_at = DateTimeOffset.UtcNow }
            };
            IntPtr bimCraftWindow = NativeViewportCapture.FindProcessWindow("bimcraft", "nextbim");
            var viewportImage = NativeViewportCapture.CaptureWindow(
                bimCraftWindow, "BIMCraft main application window");
            if (viewportImage is not null)
                snapshot["viewport_image"] = viewportImage;
            bool published = LiveWorkspaceClient.PublishWorkspaceAsync("bimcraft", snapshot).GetAwaiter().GetResult();
            _lastWorkspacePublishUtc = DateTime.UtcNow;
            return published;
        }
        catch (Exception ex)
        {
            Message = "BIMCraft is connected, but live workspace observation failed: " + ex.Message;
            return false;
        }
    }

    private IReadOnlyCollection<string> DiscoverCommands()
    {
        JsonElement catalogue = CallTool("list_commands", new { });
        var result = new HashSet<string>(StringComparer.Ordinal);
        CollectCommandIds(catalogue, result);
        return result.OrderBy(x => x, StringComparer.Ordinal).ToArray();
    }

    private static void CollectCommandIds(JsonElement value, HashSet<string> found)
    {
        if (value.ValueKind == JsonValueKind.Object)
        {
            if (value.TryGetProperty("id", out JsonElement id) && id.ValueKind == JsonValueKind.String)
            {
                bool hasParameters = value.TryGetProperty("parameters", out _) ||
                                     value.TryGetProperty("params", out _) ||
                                     value.TryGetProperty("params_doc", out _) ||
                                     value.TryGetProperty("description", out _) ||
                                     value.TryGetProperty("label", out _);
                if (hasParameters) found.Add(id.GetString()!);
            }
            foreach (JsonProperty property in value.EnumerateObject())
                CollectCommandIds(property.Value, found);
        }
        else if (value.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement child in value.EnumerateArray()) CollectCommandIds(child, found);
        }
    }

    private Dictionary<string, JsonElement> LoadCommandRecords()
    {
        JsonElement catalogue = CallTool("list_commands", new { });
        var records = new Dictionary<string, JsonElement>(StringComparer.Ordinal);
        CollectCommandRecords(catalogue, records);
        DiscoveredCommands = records.Keys.OrderBy(x => x, StringComparer.Ordinal).ToArray();
        return records;
    }

    private static void CollectCommandRecords(JsonElement value, Dictionary<string, JsonElement> records)
    {
        if (value.ValueKind == JsonValueKind.Object)
        {
            if (value.TryGetProperty("id", out JsonElement id) && id.ValueKind == JsonValueKind.String)
            {
                string commandId = id.GetString()!;
                if (value.TryGetProperty("parameters", out _) || value.TryGetProperty("params", out _) ||
                    value.TryGetProperty("params_doc", out _) || value.TryGetProperty("description", out _))
                    records[commandId] = value.Clone();
            }
            foreach (JsonProperty property in value.EnumerateObject())
                CollectCommandRecords(property.Value, records);
        }
        else if (value.ValueKind == JsonValueKind.Array)
            foreach (JsonElement child in value.EnumerateArray()) CollectCommandRecords(child, records);
    }

    private static string ParameterDescription(JsonElement record)
    {
        foreach (string key in new[] { "parameters", "params_doc", "params" })
        {
            if (!record.TryGetProperty(key, out JsonElement item)) continue;
            if (item.ValueKind == JsonValueKind.String) return item.GetString() ?? "";
            if (item.ValueKind == JsonValueKind.Object) return item.GetRawText();
        }
        return "";
    }

    private static void RequireCommand(Dictionary<string, JsonElement> records, string id, params string[] requiredKeys)
    {
        if (!records.TryGetValue(id, out JsonElement record))
            throw new InvalidOperationException("BIMCraft's live command catalogue does not advertise the required native command '" + id + "'.");
        string parameters = ParameterDescription(record);
        foreach (string key in requiredKeys)
            if (!Regex.IsMatch(parameters, @"\b" + Regex.Escape(key) + @"\b", RegexOptions.IgnoreCase))
                throw new InvalidOperationException("BIMCraft's live '" + id + "' command does not document parameter '" + key + "'.");
        if (record.TryGetProperty("undoable", out JsonElement undoable) && undoable.ValueKind == JsonValueKind.False)
            throw new InvalidOperationException("BIMCraft command '" + id + "' is not undoable and is not accepted for this model change.");
        if (record.TryGetProperty("registration_kind", out JsonElement kind) && kind.ValueKind == JsonValueKind.String &&
            kind.GetString() != "edit")
            throw new InvalidOperationException("BIMCraft command '" + id + "' is not registered as a native edit command.");
    }

    private static string BuildScript(JsonElement plan, Dictionary<string, JsonElement> records, string requestId)
    {
        if (plan.TryGetProperty("levels", out JsonElement requestedLevels) &&
            requestedLevels.ValueKind == JsonValueKind.Array && requestedLevels.GetArrayLength() > 1)
            return BuildMultiStoreyScript(plan, records, requestId);
        if (plan.TryGetProperty("storeys", out JsonElement requestedStoreys) &&
            requestedStoreys.ValueKind == JsonValueKind.Number && requestedStoreys.TryGetInt32(out int storeyCount) && storeyCount > 1)
            throw new InvalidOperationException("A multi-storey BIMCraft request must provide an independent floor_plan for every level.");
        if (!plan.TryGetProperty("envelope", out JsonElement envelope))
            throw new InvalidDataException("Approved BIMCraft floor plan has no envelope.");
        double width = envelope.GetProperty("width_mm").GetDouble();
        double depth = envelope.GetProperty("depth_mm").GetDouble();
        double wallHeight = plan.GetProperty("wall_height_mm").GetDouble();
        double wallThickness = plan.GetProperty("wall_thickness_mm").GetDouble();
        if (plan.TryGetProperty("openings", out JsonElement unsupportedOpenings) &&
            unsupportedOpenings.ValueKind == JsonValueKind.Array && unsupportedOpenings.GetArrayLength() > 0)
            throw new InvalidOperationException(
                "The current BIMCraft adapter does not yet create native door/window elements from NextAI openings. " +
                "The plan was rejected before MCP dry-run or execution; no BIMCraft commands were sent.");
        JsonElement rooms = plan.GetProperty("rooms");
        if (rooms.ValueKind != JsonValueKind.Array || rooms.GetArrayLength() == 0)
            throw new InvalidDataException("Approved BIMCraft floor plan has no rooms.");
        if (width <= 0 || depth <= 0 || wallHeight <= 0 || wallThickness <= 0)
            throw new InvalidDataException("BIMCraft plan dimensions must be positive millimetres.");

        RequireCommand(records, "level", "elevation", "name");
        RequireCommand(records, "type", "category", "name", "thickness");
        RequireCommand(records, "wall", "points", "height", "type", "level");
        RequireCommand(records, "floor", "boundary", "type", "level");
        RequireCommand(records, "room", "point", "level", "name");

        string suffix = requestId[..8];
        string levelName = "NextAI Ground " + suffix;
        string wallType = "NextAI Wall " + wallThickness.ToString("0.###", CultureInfo.InvariantCulture) + " " + suffix;
        string floorType = "NextAI Floor " + suffix;
        var steps = new List<(string Command, object Parameters)>
        {
            ("level", new { elevation = 0, name = levelName, extent = new[] { new[] { 0.0, 0.0 }, new[] { width, depth } } }),
            ("type", new { category = "wall", name = wallType, thickness = wallThickness }),
            ("type", new { category = "floor", name = floorType, thickness = wallThickness })
        };

        var edges = new SortedDictionary<string, (double X1, double Y1, double X2, double Y2)>(StringComparer.Ordinal);
        foreach (JsonElement room in rooms.EnumerateArray())
        {
            JsonElement rect = room.GetProperty("rect");
            double x = rect.GetProperty("x_mm").GetDouble();
            double y = rect.GetProperty("y_mm").GetDouble();
            double w = rect.GetProperty("width_mm").GetDouble();
            double h = rect.GetProperty("depth_mm").GetDouble();
            if (w <= 0 || h <= 0 || x < 0 || y < 0 || x + w > width || y + h > depth)
                throw new InvalidDataException("BIMCraft room rectangle lies outside the plan envelope.");
            AddEdge(edges, x, y, x + w, y);
            AddEdge(edges, x + w, y, x + w, y + h);
            AddEdge(edges, x + w, y + h, x, y + h);
            AddEdge(edges, x, y + h, x, y);
        }

        foreach (var edge in edges.Values)
        {
            steps.Add(("wall", new
            {
                points = new[] { new[] { edge.X1, edge.Y1 }, new[] { edge.X2, edge.Y2 } },
                height = wallHeight, type = wallType, level = levelName
            }));
        }

        steps.Add(("floor", new
        {
            boundary = new[] { new[] { 0.0, 0.0 }, new[] { width, 0.0 }, new[] { width, depth }, new[] { 0.0, depth } },
            type = floorType, level = levelName
        }));

        int roomIndex = 0;
        foreach (JsonElement room in rooms.EnumerateArray())
        {
            JsonElement rect = room.GetProperty("rect");
            double x = rect.GetProperty("x_mm").GetDouble();
            double y = rect.GetProperty("y_mm").GetDouble();
            double w = rect.GetProperty("width_mm").GetDouble();
            double h = rect.GetProperty("depth_mm").GetDouble();
            string name = room.TryGetProperty("name", out JsonElement roomName) ? roomName.GetString() ?? "Room" : "Room";
            string number = room.TryGetProperty("id", out JsonElement roomId) ? roomId.GetString() ?? (++roomIndex).ToString() : (++roomIndex).ToString();
            steps.Add(("room", new
            {
                point = new[] { x + w / 2.0, y + h / 2.0 },
                level = levelName, name, number
            }));
        }

        // The command IDs and parameter descriptors were just read from this running BIMCraft process.
        return string.Join("\n", steps.Select(step =>
            step.Command + " " + JsonSerializer.Serialize(step.Parameters)));
    }

    private static string BuildMultiStoreyScript(JsonElement specification, Dictionary<string, JsonElement> records, string requestId)
    {
        JsonElement levels = specification.GetProperty("levels");
        if (levels.ValueKind != JsonValueKind.Array || levels.GetArrayLength() < 2 || levels.GetArrayLength() > 100)
            throw new InvalidDataException("A BIMCraft multi-storey plan requires 2–100 independently defined levels.");
        RequireCommand(records, "level", "elevation", "name");
        RequireCommand(records, "type", "category", "name", "thickness");
        RequireCommand(records, "wall", "points", "height", "type", "level");
        RequireCommand(records, "floor", "boundary", "type", "level");
        RequireCommand(records, "room", "point", "level", "name");
        string requestSuffix = requestId[..8];
        var steps = new List<(string Command, object Parameters)>();
        var levelIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var levelNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        double nextElevation = 0;
        foreach (JsonElement level in levels.EnumerateArray())
        {
            string levelId = level.GetProperty("level_id").GetString() ?? "";
            string levelName = level.GetProperty("level_name").GetString() ?? "";
            if (string.IsNullOrWhiteSpace(levelId) || string.IsNullOrWhiteSpace(levelName) ||
                !levelIds.Add(levelId) || !levelNames.Add(levelName))
                throw new InvalidDataException("Every BIMCraft storey requires a unique level_id and level_name.");
            if (!level.TryGetProperty("floor_plan", out JsonElement plan) || plan.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException("BIMCraft storey " + levelName + " requires its own floor_plan object.");
            if (plan.TryGetProperty("openings", out JsonElement openings) && openings.ValueKind == JsonValueKind.Array && openings.GetArrayLength() > 0)
                throw new InvalidOperationException("BIMCraft native door/window placement is not implemented yet. This multi-storey proposal was rejected before MCP dry-run or execution.");
            JsonElement envelope = plan.GetProperty("envelope");
            double width = envelope.GetProperty("width_mm").GetDouble();
            double depth = envelope.GetProperty("depth_mm").GetDouble();
            double wallHeight = plan.GetProperty("wall_height_mm").GetDouble();
            double wallThickness = plan.GetProperty("wall_thickness_mm").GetDouble();
            JsonElement rooms = plan.GetProperty("rooms");
            if (rooms.ValueKind != JsonValueKind.Array || rooms.GetArrayLength() == 0 ||
                width <= 0 || depth <= 0 || wallHeight <= 0 || wallThickness <= 0)
                throw new InvalidDataException("BIMCraft storey dimensions and room programme must be positive and non-empty.");
            double offsetX = 0;
            double offsetY = 0;
            if (level.TryGetProperty("floor_plate", out JsonElement plate) && plate.ValueKind == JsonValueKind.Object)
            {
                offsetX = plate.GetProperty("x_mm").GetDouble();
                offsetY = plate.GetProperty("y_mm").GetDouble();
                if (Math.Abs(plate.GetProperty("width_mm").GetDouble() - width) > 1.0 ||
                    Math.Abs(plate.GetProperty("depth_mm").GetDouble() - depth) > 1.0)
                    throw new InvalidDataException("BIMCraft storey " + levelName + " floor_plan envelope does not match its independent floor_plate.");
            }
            double elevation = level.TryGetProperty("finished_floor_elevation_mm", out JsonElement datum) && datum.ValueKind == JsonValueKind.Number
                ? datum.GetDouble() : nextElevation;
            double floorToFloor = level.TryGetProperty("floor_to_floor_height_mm", out JsonElement f2f) && f2f.ValueKind == JsonValueKind.Number
                ? f2f.GetDouble() : wallHeight + 300;
            if (double.IsNaN(elevation) || double.IsInfinity(elevation) || double.IsNaN(floorToFloor) || double.IsInfinity(floorToFloor) || floorToFloor < 2000)
                throw new InvalidDataException("BIMCraft level elevations and floor-to-floor heights must be finite and valid.");
            nextElevation = elevation + floorToFloor;
            string suffix = requestSuffix + "-" + levelId;
            string wallType = "NextAI Wall " + levelName + " " + wallThickness.ToString("0.###", CultureInfo.InvariantCulture) + " " + suffix;
            string floorType = "NextAI Floor " + levelName + " " + suffix;
            string nativeLevelName = "NextAI " + levelName + " " + suffix;
            steps.Add(("level", new { elevation, name = nativeLevelName, extent = new[] { new[] { offsetX, offsetY }, new[] { offsetX + width, offsetY + depth } } }));
            steps.Add(("type", new { category = "wall", name = wallType, thickness = wallThickness }));
            steps.Add(("type", new { category = "floor", name = floorType, thickness = wallThickness }));
            var edges = new SortedDictionary<string, (double X1, double Y1, double X2, double Y2)>(StringComparer.Ordinal);
            foreach (JsonElement room in rooms.EnumerateArray())
            {
                JsonElement rect = room.GetProperty("rect");
                double x = rect.GetProperty("x_mm").GetDouble();
                double y = rect.GetProperty("y_mm").GetDouble();
                double w = rect.GetProperty("width_mm").GetDouble();
                double h = rect.GetProperty("depth_mm").GetDouble();
                if (w <= 0 || h <= 0 || x < 0 || y < 0 || x + w > width || y + h > depth)
                    throw new InvalidDataException("BIMCraft room rectangle lies outside the " + levelName + " plan envelope.");
                AddEdge(edges, x + offsetX, y + offsetY, x + w + offsetX, y + offsetY);
                AddEdge(edges, x + w + offsetX, y + offsetY, x + w + offsetX, y + h + offsetY);
                AddEdge(edges, x + w + offsetX, y + h + offsetY, x + offsetX, y + h + offsetY);
                AddEdge(edges, x + offsetX, y + h + offsetY, x + offsetX, y + offsetY);
            }
            foreach (var edge in edges.Values)
                steps.Add(("wall", new { points = new[] { new[] { edge.X1, edge.Y1 }, new[] { edge.X2, edge.Y2 } }, height = wallHeight, type = wallType, level = nativeLevelName }));
            steps.Add(("floor", new { boundary = new[] { new[] { offsetX, offsetY }, new[] { offsetX + width, offsetY }, new[] { offsetX + width, offsetY + depth }, new[] { offsetX, offsetY + depth } }, type = floorType, level = nativeLevelName }));
            int roomIndex = 0;
            foreach (JsonElement room in rooms.EnumerateArray())
            {
                JsonElement rect = room.GetProperty("rect");
                double x = rect.GetProperty("x_mm").GetDouble();
                double y = rect.GetProperty("y_mm").GetDouble();
                double w = rect.GetProperty("width_mm").GetDouble();
                double h = rect.GetProperty("depth_mm").GetDouble();
                string roomName = room.TryGetProperty("name", out JsonElement name) ? name.GetString() ?? "Room" : "Room";
                string roomId = room.TryGetProperty("id", out JsonElement id) ? id.GetString() ?? (++roomIndex).ToString(CultureInfo.InvariantCulture) : (++roomIndex).ToString(CultureInfo.InvariantCulture);
                steps.Add(("room", new { point = new[] { x + w / 2.0 + offsetX, y + h / 2.0 + offsetY }, level = nativeLevelName, name = roomName, number = levelId + "-" + roomId }));
            }
        }
        return string.Join("\n", steps.Select(step => step.Command + " " + JsonSerializer.Serialize(step.Parameters)));
    }
    private static void AddEdge(
        SortedDictionary<string, (double X1, double Y1, double X2, double Y2)> edges,
        double x1, double y1, double x2, double y2)
    {
        string p1 = x1.ToString("0.###", CultureInfo.InvariantCulture) + "," + y1.ToString("0.###", CultureInfo.InvariantCulture);
        string p2 = x2.ToString("0.###", CultureInfo.InvariantCulture) + "," + y2.ToString("0.###", CultureInfo.InvariantCulture);
        string key = string.CompareOrdinal(p1, p2) <= 0 ? p1 + "|" + p2 : p2 + "|" + p1;
        if (!edges.ContainsKey(key)) edges[key] = (x1, y1, x2, y2);
    }

    public async Task PollApprovedQueueAsync()
    {
        if (!IsConnected || _disposed) return;
        if (Interlocked.Exchange(ref _queuePollActive, 1) != 0) return;
        try
        {
            await Task.Run(() => PollApprovedQueueSync());
        }
        finally
        {
            Interlocked.Exchange(ref _queuePollActive, 0);
        }
    }

    private void PollApprovedQueueSync()
    {
        WriteHeartbeat(true);
        PublishWorkspaceSnapshot();
        var claimed = HostHandoffStore.TryClaimNext("bimcraft");
        if (claimed is null) return;
        JsonDocument envelope = claimed.Value.Envelope;
        string processingPath = claimed.Value.ProcessingPath;
        string requestId = envelope.RootElement.GetProperty("request_id").GetString() ?? "";
        try
        {
            if (envelope.RootElement.GetProperty("approved_by_user").ValueKind != JsonValueKind.True)
                throw new InvalidOperationException("BIMCraft plan has not been explicitly approved by the user.");

            string operation = envelope.RootElement.GetProperty("operation").GetString() ?? "";
            if (operation == "execute_operator_plan")
            {
                ExecuteApprovedOperatorPlan(envelope.RootElement.GetProperty("operator_plan"), requestId, processingPath);
                return;
            }

            if (operation != "create_floor_plan" ||
                !envelope.RootElement.TryGetProperty("floor_plan", out JsonElement plan))
                throw new InvalidDataException("The approved BIMCraft handoff contains an unsupported operation.");

            Dictionary<string, JsonElement> commands = LoadCommandRecords();
            string script = BuildScript(plan, commands, requestId);
            JsonElement preview = CallTool("script", new { text = script, atomic = true, dry_run = true });
            if (IndicatesFailure(preview))
                throw new InvalidOperationException("BIMCraft native script dry-run failed: " + preview.GetRawText());
            JsonElement execution = CallTool("script", new { text = script, atomic = true, dry_run = false });
            if (IndicatesFailure(execution))
                throw new InvalidOperationException("BIMCraft atomic native script failed: " + execution.GetRawText());
            JsonElement inspection = CallTool("inspect_model", new { });
            if (IndicatesFailure(inspection))
                throw new InvalidOperationException("BIMCraft post-execution inspection failed.");
            PublishWorkspaceSnapshot(force: true);
            HostHandoffStore.Complete(requestId, "bimcraft", processingPath, JsonSerializer.Serialize(new
            {
                status = "executed_unverified",
                native_command_count = script.Split('\n').Length,
                native_command_ids = script.Split('\n').Select(line => line.Split(' ')[0]).ToArray(),
                dry_run = preview,
                execution,
                post_execution_inspection = inspection,
                geometry_validation = "Model inspection returned; save/reopen and detailed geometry checks were not performed.",
                save_reopen = "not_performed",
                instruction = "Review the native BIMCraft project and save it to persist the changes."
            }));
            Message = "Approved BIMCraft floor plan executed. The model was re-inspected; full validation remains outstanding.";
        }
        catch (Exception ex)
        {
            try
            {
                HostHandoffStore.Complete(requestId, "bimcraft", processingPath, JsonSerializer.Serialize(new
                {
                    status = "failed_or_unverified",
                    error = ex.Message,
                    partial_state_unknown = true,
                    instruction = "Inspect the active BIMCraft project before retrying; confirm the resulting native model."
                }));
            }
            catch { }
            Message = "BIMCraft handoff failed or could not be verified: " + ex.Message;
        }
        finally
        {
            envelope.Dispose();
            try { WriteHeartbeat(IsConnected); } catch { }
        }
    }

    private void ExecuteApprovedOperatorPlan(JsonElement plan, string requestId, string processingPath)
    {
        if (!PublishWorkspaceSnapshot(force: true))
            throw new InvalidOperationException("NextAI could not refresh the current BIMCraft document. No action was sent.");
        string? liveJson = LiveWorkspaceClient.ReadWorkspaceJsonAsync("bimcraft", _serverVersion).GetAwaiter().GetResult();
        if (string.IsNullOrWhiteSpace(liveJson))
            throw new InvalidOperationException("The live BIMCraft workspace snapshot is unavailable. No action was sent.");
        using JsonDocument liveDocument = JsonDocument.Parse(liveJson);
        JsonElement live = liveDocument.RootElement;

        if (plan.GetProperty("schema_version").GetString() != "nextai-native-operator-plan/1.0" ||
            plan.GetProperty("host_id").GetString() != "bimcraft" ||
            plan.GetProperty("application_version").GetString() != _serverVersion)
            throw new InvalidOperationException("The approved plan does not match this BIMCraft adapter version.");

        string expectedDocumentId = plan.GetProperty("document_id").GetString() ?? "";
        string actualDocumentId = live.TryGetProperty("document", out JsonElement doc) &&
                                  doc.TryGetProperty("id", out JsonElement docId)
            ? docId.ToString() : "";
        if (string.IsNullOrWhiteSpace(expectedDocumentId) ||
            !string.Equals(expectedDocumentId, actualDocumentId, StringComparison.Ordinal))
            throw new InvalidOperationException("The active BIMCraft document changed after the action plan was prepared.");

        string expectedRevision = plan.TryGetProperty("model_revision_hash", out JsonElement expectedHash)
            ? expectedHash.GetString() ?? "" : "";
        string actualRevision = live.TryGetProperty("model_revision_hash", out JsonElement currentHash)
            ? currentHash.GetString() ?? "" : "";
        if (string.IsNullOrWhiteSpace(expectedRevision) ||
            !string.Equals(expectedRevision, actualRevision, StringComparison.Ordinal))
            throw new InvalidOperationException("The BIMCraft model changed after approval. NextAI stopped before writing; observe the model again.");

        Dictionary<string, JsonElement> commands = LoadCommandRecords();
        string script = BuildOperatorScript(plan, commands);
        JsonElement preview = CallTool("script", new { text = script, atomic = true, dry_run = true });
        if (IndicatesFailure(preview))
            throw new InvalidOperationException("BIMCraft native operator dry-run failed. No write was executed: " + preview.GetRawText());

        JsonElement execution = CallTool("script", new { text = script, atomic = true, dry_run = false });
        if (IndicatesFailure(execution))
            throw new InvalidOperationException("BIMCraft native atomic execution failed: " + execution.GetRawText());

        JsonElement inspection = CallTool("inspect_model", new { });
        if (IndicatesFailure(inspection))
            throw new InvalidOperationException("BIMCraft accepted the commands but post-execution model inspection failed.");
        if (!PublishWorkspaceSnapshot(force: true))
            throw new InvalidOperationException("BIMCraft commands were sent but the updated native model could not be published for verification.");

        string? afterJson = LiveWorkspaceClient.ReadWorkspaceJsonAsync("bimcraft", _serverVersion).GetAwaiter().GetResult();
        string afterRevision = "";
        if (!string.IsNullOrWhiteSpace(afterJson))
        {
            using JsonDocument after = JsonDocument.Parse(afterJson);
            if (after.RootElement.TryGetProperty("model_revision_hash", out JsonElement hash))
                afterRevision = hash.GetString() ?? "";
        }
        if (string.IsNullOrWhiteSpace(afterRevision) || string.Equals(afterRevision, actualRevision, StringComparison.Ordinal))
            throw new InvalidOperationException("BIMCraft returned an execution response, but the observed model revision did not change. Treat the operation as unverified.");

        var liveToolSchemas = plan.GetProperty("actions").EnumerateArray().Select(action =>
        {
            string toolName = action.GetProperty("tool").GetString() ?? "";
            if (!toolName.StartsWith("bimcraft.", StringComparison.Ordinal))
                throw new InvalidOperationException("Cannot capture a non-BIMCraft tool schema.");
            string commandId = toolName.Substring("bimcraft.".Length);
            if (!commands.TryGetValue(commandId, out JsonElement commandRecord))
                throw new InvalidOperationException("BIMCraft live command schema disappeared for " + commandId);
            return new
            {
                tool_name = toolName,
                schema_version = _serverVersion,
                schema_source = "live_host",
                schema = commandRecord.Clone()
            };
        }).ToArray();

        HostHandoffStore.Complete(requestId, "bimcraft", processingPath, JsonSerializer.Serialize(new
        {
            status = "executed_unverified",
            operation = "execute_operator_plan",
            live_tool_schemas = liveToolSchemas,
            goal = plan.GetProperty("goal").GetString(),
            native_command_count = script.Split('\n').Length,
            native_command_ids = script.Split('\n').Select(line => line.Split(' ')[0]).ToArray(),
            dry_run = preview,
            execution,
            post_execution_inspection = inspection,
            model_revision_hash_before = actualRevision,
            model_revision_hash_after = afterRevision,
            geometry_validation = "Native model re-inspected and model revision changed; semantic geometry validation and save/reopen remain outstanding.",
            save_reopen = "not_performed",
            instruction = "Review the native BIMCraft project and save it to persist the accepted changes."
        }));
        Message = "Approved BIMCraft operator actions executed atomically and the native model revision changed. Save/reopen validation remains outstanding.";
    }

    private static string BuildOperatorScript(JsonElement plan, Dictionary<string, JsonElement> records)
    {
        if (!plan.TryGetProperty("actions", out JsonElement actions) ||
            actions.ValueKind != JsonValueKind.Array || actions.GetArrayLength() is < 1 or > 40)
            throw new InvalidDataException("BIMCraft operator plans require between one and forty typed actions.");

        var lines = new List<string>();
        foreach (JsonElement action in actions.EnumerateArray())
        {
            string tool = action.GetProperty("tool").GetString() ?? "";
            if (!tool.StartsWith("bimcraft.", StringComparison.Ordinal))
                throw new InvalidOperationException("The BIMCraft executor received an action for another native host.");
            string commandId = tool.Substring("bimcraft.".Length);
            if (!records.TryGetValue(commandId, out JsonElement record))
                throw new InvalidOperationException("BIMCraft no longer advertises native command '" + commandId + "'.");
            if (!record.TryGetProperty("undoable", out JsonElement undoable) || undoable.ValueKind != JsonValueKind.True)
                throw new InvalidOperationException("BIMCraft command '" + commandId + "' is not explicitly marked undoable.");
            if (!record.TryGetProperty("registration_kind", out JsonElement kind) ||
                kind.ValueKind != JsonValueKind.String ||
                !string.Equals(kind.GetString(), "edit", StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("BIMCraft command '" + commandId + "' is not explicitly registered as an edit command.");

            JsonElement arguments = action.GetProperty("arguments");
            if (arguments.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException("BIMCraft command arguments must be a JSON object.");
            ValidateBIMCraftCommandArguments(commandId, record, arguments);
            lines.Add(commandId + " " + arguments.GetRawText());
        }
        return string.Join("\n", lines);
    }

    private static void ValidateBIMCraftCommandArguments(string commandId, JsonElement record, JsonElement arguments)
    {
        JsonElement descriptor = default;
        foreach (string key in new[] { "parameters", "params", "params_doc" })
            if (record.TryGetProperty(key, out descriptor)) break;

        if (descriptor.ValueKind == JsonValueKind.Object)
        {
            JsonElement properties = descriptor.TryGetProperty("properties", out JsonElement props) &&
                                     props.ValueKind == JsonValueKind.Object ? props : descriptor;
            foreach (JsonProperty argument in arguments.EnumerateObject())
            {
                if (!properties.TryGetProperty(argument.Name, out JsonElement schema))
                    throw new InvalidOperationException("BIMCraft command '" + commandId + "' does not advertise parameter '" + argument.Name + "'.");
                if (schema.ValueKind == JsonValueKind.Object &&
                    schema.TryGetProperty("type", out JsonElement type) &&
                    type.ValueKind == JsonValueKind.String &&
                    !JsonTypeMatches(argument.Value, type.GetString() ?? ""))
                    throw new InvalidOperationException("BIMCraft parameter '" + argument.Name + "' has the wrong JSON type.");
            }
            if (descriptor.TryGetProperty("required", out JsonElement required) && required.ValueKind == JsonValueKind.Array)
                foreach (JsonElement name in required.EnumerateArray())
                    if (name.ValueKind == JsonValueKind.String && !arguments.TryGetProperty(name.GetString()!, out _))
                        throw new InvalidOperationException("BIMCraft command '" + commandId + "' requires parameter '" + name.GetString() + "'.");
        }
        else if (descriptor.ValueKind == JsonValueKind.String)
        {
            Dictionary<string, bool> parameters = ReadBimCraftTextParameters(descriptor.GetString() ?? "");
            foreach (JsonProperty argument in arguments.EnumerateObject())
                if (!parameters.ContainsKey(argument.Name))
                    throw new InvalidOperationException("BIMCraft command '" + commandId + "' does not define argument '" + argument.Name + "'.");
            foreach (KeyValuePair<string, bool> parameter in parameters)
                if (!parameter.Value && !arguments.TryGetProperty(parameter.Key, out _))
                    throw new InvalidOperationException("BIMCraft command '" + commandId + "' requires argument '" + parameter.Key + "'.");
        }
        else if (arguments.EnumerateObject().Any())
        {
            throw new InvalidOperationException("BIMCraft command '" + commandId + "' has no parameter schema; arguments were rejected.");
        }
    }

    private static Dictionary<string, bool> ReadBimCraftTextParameters(string descriptorText)
    {
        var parameters = new Dictionary<string, bool>(StringComparer.Ordinal);
        int start = descriptorText.IndexOf('{');
        if (start < 0) return parameters;
        int depth = 0;
        int segmentStart = start + 1;
        for (int i = start + 1; i < descriptorText.Length; i++)
        {
            char current = descriptorText[i];
            if (current is '{' or '[' or '(') depth++;
            else if (current is '}' or ']' or ')')
            {
                if (depth == 0 && current == '}')
                {
                    AddBimCraftParameterSegment(descriptorText.Substring(segmentStart, i - segmentStart), parameters);
                    return parameters;
                }
                if (depth > 0) depth--;
            }
            else if (depth == 0 && (current == ',' || current == '|'))
            {
                AddBimCraftParameterSegment(descriptorText.Substring(segmentStart, i - segmentStart), parameters);
                segmentStart = i + 1;
            }
        }
        return parameters;
    }

    private static void AddBimCraftParameterSegment(string segment, Dictionary<string, bool> parameters)
    {
        Match match = Regex.Match(segment,
            @"^\s*(?<name>[A-Za-z_][A-Za-z0-9_]*)\s*(?<optional>\?)?\s*(?=:|$)");
        if (match.Success)
            parameters[match.Groups["name"].Value] = match.Groups["optional"].Success;
    }

    private static bool JsonTypeMatches(JsonElement value, string type) =>
        type.ToLowerInvariant() switch
        {
            "string" => value.ValueKind == JsonValueKind.String,
            "number" => value.ValueKind == JsonValueKind.Number,
            "integer" => value.ValueKind == JsonValueKind.Number && value.TryGetInt64(out _),
            "boolean" => value.ValueKind is JsonValueKind.True or JsonValueKind.False,
            "array" => value.ValueKind == JsonValueKind.Array,
            "object" => value.ValueKind == JsonValueKind.Object,
            _ => true
        };

    private static bool IndicatesFailure(JsonElement result)
    {
        if (result.ValueKind == JsonValueKind.Object)
        {
            foreach (JsonProperty property in result.EnumerateObject())
            {
                if (property.Name.Equals("isError", StringComparison.OrdinalIgnoreCase) &&
                    property.Value.ValueKind == JsonValueKind.True) return true;
                if ((property.Name.Equals("status", StringComparison.OrdinalIgnoreCase) ||
                     property.Name.Equals("state", StringComparison.OrdinalIgnoreCase)) &&
                    property.Value.ValueKind == JsonValueKind.String &&
                    new[] { "failed", "error", "rejected" }.Contains(property.Value.GetString(), StringComparer.OrdinalIgnoreCase))
                    return true;
                if (property.Name.Equals("success", StringComparison.OrdinalIgnoreCase) &&
                    property.Value.ValueKind == JsonValueKind.False) return true;
            }
        }
        return false;
    }

    private void WriteHeartbeat(bool connected)
    {
        HostHandoffStore.WriteConnectorStatus("bimcraft", "BIMCraft", _serverVersion,
            "bimcraft-local-mcp", AdapterVersion, connected);
    }

    public void Dispose()
    {
        if (_disposed) return;
        _disposed = true;
        try { if (_process is { HasExited: false }) _process.Kill(entireProcessTree: true); } catch { }
        try { if (_process is not null) _process.Dispose(); } catch { }
        _process = null;
        IsConnected = false;
        try { WriteHeartbeat(false); } catch { }
    }

    private void CloseProcess()
    {
        try { if (_process is { HasExited: false }) _process.Kill(entireProcessTree: true); } catch { }
        try { _process?.Dispose(); } catch { }
        _process = null;
        IsConnected = false;
        try { WriteHeartbeat(false); } catch { }
    }
}
