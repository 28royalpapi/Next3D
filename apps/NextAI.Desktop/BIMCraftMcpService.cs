using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Security.Cryptography;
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
    private const string AdapterVersion = "0.1.0";
    private readonly BlockingCollection<string> _lines = new(new ConcurrentQueue<string>());
    private readonly object _writeGate = new();
    private readonly object _requestGate = new();
    private Process? _process;
    private Task? _readerTask;
    private long _requestId;
    private string _serverVersion = "";
    private string _protocol = "";
    private readonly string _sessionId = Guid.NewGuid().ToString("N");
    private string _activeDocumentId = "";
    private DateTime _lastGeometrySnapshotUtc = DateTime.MinValue;
    private Dictionary<string, JsonElement> _mcpTools = new(StringComparer.Ordinal);
    private JsonElement _nativeCommandCatalog;
    private volatile bool _disposed;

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

    private IReadOnlyCollection<string> DiscoverCommands()
    {
        JsonElement catalogue = CallTool("list_commands", new { });
        _nativeCommandCatalog = catalogue.Clone();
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
        _nativeCommandCatalog = catalogue.Clone();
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

    private static void AddOpeningSteps(
        JsonElement openings,
        JsonElement rooms,
        Dictionary<string, JsonElement> records,
        string levelName,
        double offsetX,
        double offsetY,
        double wallHeightMm,
        string typeNameSuffix,
        List<(string Command, object Parameters)> steps)
    {
        if (openings.ValueKind != JsonValueKind.Array)
            throw new InvalidDataException("BIMCraft openings must be a JSON array.");
        if (openings.GetArrayLength() == 0) return;
        if (string.IsNullOrWhiteSpace(levelName) || !double.IsFinite(wallHeightMm) || wallHeightMm <= 0)
            throw new InvalidDataException("BIMCraft opening placement requires a valid native level and wall height.");

        // Only use live commands whose current catalogue documents the exact fields
        // that this builder will send. The script runner will repeat the live check
        // immediately before dry-run and execution.
        RequireCommand(records, "type", "category", "name", "width", "height");
        RequireCommand(records, "door", "at", "type", "level");
        RequireCommand(records, "window", "at", "type", "level", "sill");

        var roomById = new Dictionary<string, JsonElement>(StringComparer.OrdinalIgnoreCase);
        foreach (JsonElement room in rooms.EnumerateArray())
        {
            string roomId = room.TryGetProperty("id", out JsonElement idNode) && idNode.ValueKind == JsonValueKind.String
                ? idNode.GetString() ?? string.Empty : string.Empty;
            if (string.IsNullOrWhiteSpace(roomId) || !roomById.TryAdd(roomId, room))
                throw new InvalidDataException("Every BIMCraft room containing an opening needs a unique, non-empty room id.");
        }

        var occupiedWallIntervals = new Dictionary<string, List<(double Start, double End)>>(StringComparer.Ordinal);
        int index = 0;
        foreach (JsonElement opening in openings.EnumerateArray())
        {
            index++;
            if (opening.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException("Every BIMCraft opening must be an object.");
            string kind = opening.GetProperty("kind").GetString()?.Trim().ToLowerInvariant() ?? string.Empty;
            if (kind is not ("door" or "window"))
                throw new InvalidDataException("BIMCraft opening kind must be door or window.");
            string preset = opening.TryGetProperty("preset", out JsonElement presetNode) && presetNode.ValueKind == JsonValueKind.String
                ? presetNode.GetString() ?? string.Empty
                : (kind == "door" ? "Simple door" : "Fixed");
            // The default BIMCraft family types have been evidenced in the controlled
            // native session. Other presets need an explicitly selected live family/type;
            // do not silently substitute a visually different opening.
            if ((kind == "door" && preset != "Simple door") ||
                (kind == "window" && preset != "Fixed"))
                throw new InvalidOperationException(
                    "BIMCraft currently accepts only the evidenced Simple door and Fixed window presets. " +
                    "Select a matching live family/type before requesting another opening preset.");

            string roomIdValue = opening.GetProperty("room_id").GetString() ?? string.Empty;
            if (!roomById.TryGetValue(roomIdValue, out JsonElement room))
                throw new InvalidDataException("BIMCraft opening references a missing room: " + roomIdValue);
            JsonElement rect = room.GetProperty("rect");
            double roomX = rect.GetProperty("x_mm").GetDouble();
            double roomY = rect.GetProperty("y_mm").GetDouble();
            double roomWidth = rect.GetProperty("width_mm").GetDouble();
            double roomDepth = rect.GetProperty("depth_mm").GetDouble();
            string wall = opening.GetProperty("wall").GetString()?.Trim().ToLowerInvariant() ?? string.Empty;
            if (wall is not ("north" or "south" or "east" or "west"))
                throw new InvalidDataException("BIMCraft opening wall must be north, south, east or west.");
            double width = opening.GetProperty("width_mm").GetDouble();
            double height = opening.GetProperty("height_mm").GetDouble();
            double sill = opening.TryGetProperty("sill_height_mm", out JsonElement sillNode) &&
                sillNode.ValueKind == JsonValueKind.Number ? sillNode.GetDouble() : (kind == "door" ? 0.0 : double.NaN);
            double offset = opening.GetProperty("offset_mm").GetDouble();
            if (!double.IsFinite(roomX) || !double.IsFinite(roomY) ||
                !double.IsFinite(roomWidth) || !double.IsFinite(roomDepth) ||
                !double.IsFinite(width) || !double.IsFinite(height) ||
                !double.IsFinite(offset) || !double.IsFinite(sill) ||
                roomWidth <= 0 || roomDepth <= 0 || width < 300 || width > 4000 ||
                height < 300 || height > wallHeightMm || offset < 0 || sill < 0 ||
                sill + height > wallHeightMm + 1e-6)
                throw new InvalidDataException("BIMCraft opening dimensions, offset or sill are outside the supported finite wall bounds.");
            if (kind == "door" && Math.Abs(sill) > 1e-6)
                throw new InvalidDataException("A BIMCraft door opening must have a zero sill.");

            double edgeLength;
            double wallCoordinate;
            double intervalStart;
            double pointX;
            double pointY;
            string intervalKey;
            if (wall is "north" or "south")
            {
                edgeLength = roomWidth;
                wallCoordinate = roomY + (wall == "north" ? roomDepth : 0.0);
                intervalStart = roomX + offset;
                pointX = intervalStart + width / 2.0;
                pointY = wallCoordinate;
                intervalKey = "H:" + wallCoordinate.ToString("0.###", CultureInfo.InvariantCulture);
            }
            else
            {
                edgeLength = roomDepth;
                wallCoordinate = roomX + (wall == "east" ? roomWidth : 0.0);
                intervalStart = roomY + offset;
                pointX = wallCoordinate;
                pointY = intervalStart + width / 2.0;
                intervalKey = "V:" + wallCoordinate.ToString("0.###", CultureInfo.InvariantCulture);
            }
            if (offset + width > edgeLength + 1e-6)
                throw new InvalidDataException("BIMCraft opening extends beyond its referenced room wall.");
            double intervalEnd = intervalStart + width;
            if (!occupiedWallIntervals.TryGetValue(intervalKey, out List<(double Start, double End)>? occupied))
            {
                occupied = new List<(double Start, double End)>();
                occupiedWallIntervals.Add(intervalKey, occupied);
            }
            if (occupied.Any(item => Math.Min(item.End, intervalEnd) - Math.Max(item.Start, intervalStart) > 1e-6))
                throw new InvalidDataException("BIMCraft openings overlap on the same physical wall.");
            occupied.Add((intervalStart, intervalEnd));

            string dimension = width.ToString("0.###", CultureInfo.InvariantCulture) + "x" +
                height.ToString("0.###", CultureInfo.InvariantCulture);
            string typeName = "NextAI " + (kind == "door" ? "Door " : "Window ") +
                dimension + " " + Regex.Replace(typeNameSuffix, "[^A-Za-z0-9_-]", "-") + "-" +
                index.ToString("D3", CultureInfo.InvariantCulture);
            steps.Add(("type", new { category = kind, name = typeName, width, height }));
            double[] placement = { pointX + offsetX, pointY + offsetY };
            if (kind == "door")
                steps.Add(("door", new { at = placement, type = typeName, level = levelName }));
            else
                steps.Add(("window", new { at = placement, type = typeName, level = levelName, sill }));
        }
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

        if (plan.TryGetProperty("openings", out JsonElement openings))
            AddOpeningSteps(openings, rooms, records, levelName, 0, 0, wallHeight, suffix, steps);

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

        JsonElement staircases = specification.TryGetProperty("staircases", out JsonElement stairNode) &&
            stairNode.ValueKind == JsonValueKind.Array ? stairNode : default;
        JsonElement voids = specification.TryGetProperty("voids", out JsonElement voidNode) &&
            voidNode.ValueKind == JsonValueKind.Array ? voidNode : default;
        JsonElement roof = specification.TryGetProperty("roof", out JsonElement roofNode) &&
            roofNode.ValueKind == JsonValueKind.Object ? roofNode : default;
        if (staircases.ValueKind == JsonValueKind.Array && staircases.GetArrayLength() > 0)
        {
            RequireCommand(records, "stair", "start", "end", "level", "top_level", "height", "width", "riser", "tread", "landings");
            RequireCommand(records, "floor", "openings");
        }
        if (voids.ValueKind == JsonValueKind.Array && voids.GetArrayLength() > 0)
            RequireCommand(records, "floor", "openings");
        if (roof.ValueKind == JsonValueKind.Object)
            RequireCommand(records, "roof", "level", "boundary", "slope", "overhang", "gables");

        string requestSuffix = requestId[..8];
        var steps = new List<(string Command, object Parameters)>();
        var levelIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var levelNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var nativeLevels = new Dictionary<string, (string Name, double Elevation, double X, double Y, double Width, double Depth)>(StringComparer.OrdinalIgnoreCase);
        var floorOpeningsByLevel = new Dictionary<string, List<double[][]>>(StringComparer.OrdinalIgnoreCase);
        var floorOpeningKeys = new Dictionary<string, HashSet<string>>(StringComparer.OrdinalIgnoreCase);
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
            JsonElement envelope = plan.GetProperty("envelope");
            double width = envelope.GetProperty("width_mm").GetDouble();
            double depth = envelope.GetProperty("depth_mm").GetDouble();
            double wallHeight = plan.GetProperty("wall_height_mm").GetDouble();
            double wallThickness = plan.GetProperty("wall_thickness_mm").GetDouble();
            double slabThickness = level.TryGetProperty("slab_thickness_mm", out JsonElement slabNode)
                ? slabNode.GetDouble() : 150.0;
            JsonElement rooms = plan.GetProperty("rooms");
            if (rooms.ValueKind != JsonValueKind.Array || rooms.GetArrayLength() == 0 ||
                width <= 0 || depth <= 0 || wallHeight <= 0 ||
                wallThickness <= 0 || !double.IsFinite(slabThickness) || slabThickness < 100 || slabThickness > 1500)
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
            nativeLevels.Add(levelId, (nativeLevelName, elevation, offsetX, offsetY, width, depth));
            floorOpeningsByLevel[levelId] = new List<double[][]>();
            floorOpeningKeys[levelId] = new HashSet<string>(StringComparer.Ordinal);
            steps.Add(("level", new { elevation, name = nativeLevelName, extent = new[] { new[] { offsetX, offsetY }, new[] { offsetX + width, offsetY + depth } } }));
            steps.Add(("type", new { category = "wall", name = wallType, thickness = wallThickness }));
            steps.Add(("type", new { category = "floor", name = floorType, thickness = slabThickness }));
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
            if (voids.ValueKind == JsonValueKind.Array)
            {
                foreach (JsonElement voidItem in voids.EnumerateArray())
                {
                    if (!string.Equals(ReadJsonString(voidItem, "upper_level_id"), levelId, StringComparison.OrdinalIgnoreCase))
                        continue;
                    JsonElement rect = voidItem.GetProperty("rect");
                    AddFloorOpening(levelId,
                        rect.GetProperty("x_mm").GetDouble(), rect.GetProperty("y_mm").GetDouble(),
                        rect.GetProperty("width_mm").GetDouble(), rect.GetProperty("depth_mm").GetDouble(),
                        offsetX, offsetY, width, depth, floorOpeningsByLevel, floorOpeningKeys);
                }
            }
            if (staircases.ValueKind == JsonValueKind.Array)
            {
                foreach (JsonElement stair in staircases.EnumerateArray())
                {
                    if (!string.Equals(ReadJsonString(stair, "upper_level_id"), levelId, StringComparison.OrdinalIgnoreCase))
                        continue;
                    JsonElement opening = stair.GetProperty("slab_opening_rect");
                    AddFloorOpening(levelId,
                        opening.GetProperty("x_mm").GetDouble(), opening.GetProperty("y_mm").GetDouble(),
                        opening.GetProperty("width_mm").GetDouble(), opening.GetProperty("depth_mm").GetDouble(),
                        offsetX, offsetY, width, depth, floorOpeningsByLevel, floorOpeningKeys);
                }
            }
            var floorParameters = new Dictionary<string, object>
            {
                ["boundary"] = new[] { new[] { offsetX, offsetY }, new[] { offsetX + width, offsetY }, new[] { offsetX + width, offsetY + depth }, new[] { offsetX, offsetY + depth } },
                ["type"] = floorType,
                ["level"] = nativeLevelName
            };
            if (floorOpeningsByLevel[levelId].Count > 0)
                floorParameters["openings"] = floorOpeningsByLevel[levelId].ToArray();
            steps.Add(("floor", floorParameters));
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
            if (plan.TryGetProperty("openings", out JsonElement openings))
                AddOpeningSteps(openings, rooms, records, nativeLevelName, offsetX, offsetY, wallHeight, suffix, steps);
        }
        if (staircases.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement stair in staircases.EnumerateArray())
            {
                string sourceId = stair.GetProperty("source_level_id").GetString() ?? "";
                string upperId = stair.GetProperty("upper_level_id").GetString() ?? "";
                if (!nativeLevels.TryGetValue(sourceId, out var lower) ||
                    !nativeLevels.TryGetValue(upperId, out var upper) ||
                    string.CompareOrdinal(upperId, sourceId) == 0)
                    throw new InvalidDataException("BIMCraft stair must connect two declared levels.");
                double rise = upper.Elevation - lower.Elevation;
                if (!double.IsFinite(rise) || rise < 2000)
                    throw new InvalidDataException("BIMCraft stair floor-to-floor rise must be finite and at least 2000 mm.");

                JsonElement nativePath = stair.TryGetProperty("native_path", out JsonElement pathNode) &&
                    pathNode.ValueKind == JsonValueKind.Object ? pathNode : default;
                if (nativePath.ValueKind != JsonValueKind.Object ||
                    !nativePath.TryGetProperty("start_mm", out JsonElement startNode) ||
                    !nativePath.TryGetProperty("end_mm", out JsonElement endNode) ||
                    startNode.ValueKind != JsonValueKind.Array || startNode.GetArrayLength() != 2 ||
                    endNode.ValueKind != JsonValueKind.Array || endNode.GetArrayLength() != 2)
                    throw new InvalidDataException("BIMCraft native stair execution requires confirmed native_path.start_mm and native_path.end_mm coordinates; the rectangular stair footprint alone does not define the flight direction.");

                double startX = startNode[0].GetDouble(), startY = startNode[1].GetDouble();
                double endX = endNode[0].GetDouble(), endY = endNode[1].GetDouble();
                if (!double.IsFinite(startX) || !double.IsFinite(startY) ||
                    !double.IsFinite(endX) || !double.IsFinite(endY) ||
                    Math.Abs(startX - endX) + Math.Abs(startY - endY) < 900)
                    throw new InvalidDataException("BIMCraft stair native path requires distinct finite start/end points at least 900 mm apart.");

                JsonElement footprint = stair.GetProperty("stairwell_rect");
                double fx = footprint.GetProperty("x_mm").GetDouble();
                double fy = footprint.GetProperty("y_mm").GetDouble();
                double fw = footprint.GetProperty("width_mm").GetDouble();
                double fd = footprint.GetProperty("depth_mm").GetDouble();
                bool Inside(double x, double y) => x >= fx - 1.0 && y >= fy - 1.0 &&
                    x <= fx + fw + 1.0 && y <= fy + fd + 1.0;
                if (!Inside(startX, startY) || !Inside(endX, endY))
                    throw new InvalidDataException("BIMCraft stair native path start/end points must lie inside the confirmed stairwell footprint.");

                double riser = stair.TryGetProperty("riser_height_mm", out JsonElement riserNode)
                    ? riserNode.GetDouble() : 180.0;
                if (!double.IsFinite(riser) || riser < 130 || riser > 190)
                    throw new InvalidDataException("BIMCraft stair riser height must be between 130 and 190 mm.");
                var landings = new List<object>();
                bool hasHalfTurnLanding = false;
                if (nativePath.TryGetProperty("landings", out JsonElement landingNodes))
                {
                    if (landingNodes.ValueKind != JsonValueKind.Array)
                        throw new InvalidDataException("BIMCraft native stair landings must be an array.");
                    int maximumRisers = (int)Math.Ceiling(rise / riser);
                    foreach (JsonElement landing in landingNodes.EnumerateArray())
                    {
                        int afterRisers = landing.GetProperty("after_risers").GetInt32();
                        int turnDegrees = landing.GetProperty("turn_degrees").GetInt32();
                        if (afterRisers < 1 || afterRisers >= maximumRisers ||
                            turnDegrees is not (0 or 90 or -90 or 180 or -180))
                            throw new InvalidDataException("BIMCraft stair landing requires an intermediate riser count and a 0, ±90 or ±180 degree turn.");
                        if (turnDegrees is 180 or -180) hasHalfTurnLanding = true;
                        landings.Add(new { at = afterRisers, turn = turnDegrees });
                    }
                }
                string stairType = ReadJsonString(stair, "type");
                if ((stairType is "dog_leg" or "half_turn") && !hasHalfTurnLanding)
                    throw new InvalidDataException("A dog-leg/half-turn BIMCraft stair needs an explicit 180-degree returning landing.");
                if (stairType == "straight" && landings.Count > 0)
                    throw new InvalidDataException("A straight BIMCraft stair cannot contain a turning landing.");
                double clearWidth = stair.GetProperty("clear_width_mm").GetDouble();
                double tread = stair.TryGetProperty("tread_depth_mm", out JsonElement treadNode) ? treadNode.GetDouble() : 280.0;
                double landingDepth = stair.TryGetProperty("landing_depth_mm", out JsonElement landingDepthNode)
                    ? landingDepthNode.GetDouble() : clearWidth;
                if (!double.IsFinite(clearWidth) || clearWidth < 700 ||
                    !double.IsFinite(tread) || tread < 200 || tread > 400 ||
                    !double.IsFinite(riser) || riser < 130 || riser > 190)
                    throw new InvalidDataException("BIMCraft stair width, tread and riser values are outside the supported native command range.");
                if (landings.Count > 0 && Math.Abs(landingDepth - clearWidth) > 1.0)
                    throw new InvalidDataException("BIMCraft native landings are generated at stair width; the requested landing_depth_mm must equal clear_width_mm.");

                steps.Add(("stair", new
                {
                    start = new[] { startX, startY },
                    end = new[] { endX, endY },
                    level = lower.Name,
                    top_level = upper.Name,
                    height = rise,
                    width = clearWidth,
                    riser,
                    tread,
                    landings = landings.ToArray()
                }));
            }
        }

        if (roof.ValueKind == JsonValueKind.Object)
        {
            string roofType = ReadJsonString(roof, "type");
            if (roofType is not ("flat" or "gable"))
                throw new InvalidDataException("The current BIMCraft roof compiler supports confirmed flat and gable roofs only; other roof forms remain unsupported.");
            var topLevel = levels.GetArrayLength() > 0
                ? levels[levels.GetArrayLength() - 1] : default;
            string topLevelId = ReadJsonString(topLevel, "level_id");
            if (!nativeLevels.TryGetValue(topLevelId, out var top))
                throw new InvalidDataException("BIMCraft roof requires a compiled top storey.");
            double slope = roof.TryGetProperty("pitch_degrees", out JsonElement slopeNode)
                ? slopeNode.GetDouble()
                : roofType == "flat" ? 0.0 : double.NaN;
            double overhang = roof.TryGetProperty("overhang_mm", out JsonElement overhangNode)
                ? overhangNode.GetDouble() : 0.0;
            string ridgeDirection = ReadJsonString(roof, "ridge_direction");
            if (!double.IsFinite(slope) || (roofType == "flat" ? slope != 0.0 : slope < 1.0 || slope > 60.0) ||
                !double.IsFinite(overhang) || overhang < 0 || overhang > 1500)
                throw new InvalidDataException("BIMCraft roof slope/overhang is outside the supported confirmed range.");
            int[] gables = roofType == "flat" ? Array.Empty<int>() :
                ridgeDirection == "y" ? new[] { 0, 2 } : new[] { 1, 3 };
            steps.Add(("roof", new
            {
                level = top.Name,
                boundary = new[]
                {
                    new[] { top.X, top.Y },
                    new[] { top.X + top.Width, top.Y },
                    new[] { top.X + top.Width, top.Y + top.Depth },
                    new[] { top.X, top.Y + top.Depth }
                },
                slope,
                overhang,
                gables
            }));
        }

        return string.Join("\n", steps.Select(step => step.Command + " " + JsonSerializer.Serialize(step.Parameters)));
    }

    private static void AddFloorOpening(
        string levelId,
        double x, double y, double width, double depth,
        double offsetX, double offsetY, double floorWidth, double floorDepth,
        Dictionary<string, List<double[][]>> openingsByLevel,
        Dictionary<string, HashSet<string>> keysByLevel)
    {
        if (!double.IsFinite(x) || !double.IsFinite(y) ||
            !double.IsFinite(width) || !double.IsFinite(depth) ||
            width < 900 || depth < 900 ||
            x < offsetX - 1.0 || y < offsetY - 1.0 ||
            x + width > offsetX + floorWidth + 1.0 ||
            y + depth > offsetY + floorDepth + 1.0)
            throw new InvalidDataException("BIMCraft slab opening/void must be a finite rectangle fully inside its upper floor plate.");
        string key = string.Join("|", new[] { x, y, width, depth }.Select(value => value.ToString("0.###", CultureInfo.InvariantCulture)));
        if (!keysByLevel[levelId].Add(key)) return;
        foreach (double[][] existing in openingsByLevel[levelId])
        {
            double existingMinX = existing[0][0];
            double existingMinY = existing[0][1];
            double existingMaxX = existing[2][0];
            double existingMaxY = existing[2][1];
            double overlapX = Math.Min(existingMaxX, x + width) - Math.Max(existingMinX, x);
            double overlapY = Math.Min(existingMaxY, y + depth) - Math.Max(existingMinY, y);
            if (overlapX > 1e-6 && overlapY > 1e-6)
                throw new InvalidDataException("BIMCraft slab openings/voids overlap on the same floor plate.");
        }
        openingsByLevel[levelId].Add(new[]
        {
            new[] { x, y }, new[] { x + width, y },
            new[] { x + width, y + depth }, new[] { x, y + depth }
        });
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
        await Task.Run(() => PollApprovedQueueSync());
    }

    private void PollApprovedQueueSync()
    {
        // The standalone UI polls every two seconds; refresh the native-host heartbeat
        // even when no proposal is pending so the assistant shows the live connection.
        WriteHeartbeat(true);

        var nativeAction = HostHandoffStore.TryClaimNextNativeAction("bimcraft");
        if (nativeAction is not null)
        {
            JsonDocument nativeEnvelope = nativeAction.Value.Envelope;
            string nativeProcessingPath = nativeAction.Value.ProcessingPath;
            try
            {
                string nativeResult = ExecuteTypedNativeAction(nativeEnvelope.RootElement);
                HostHandoffStore.CompleteNativeAction(
                    nativeEnvelope.RootElement.GetProperty("request_id").GetString() ?? "",
                    "bimcraft", nativeProcessingPath, nativeResult);
                Message = "BIMCraft completed and verified the approved native action.";
            }
            catch (Exception ex)
            {
                string failedRequestId = nativeEnvelope.RootElement.GetProperty("request_id").GetString() ?? "";
                HostHandoffStore.CompleteNativeAction(failedRequestId, "bimcraft", nativeProcessingPath,
                    JsonSerializer.Serialize(new
                    {
                        request_id = failedRequestId,
                        operation_id = nativeEnvelope.RootElement.GetProperty("operation_id").GetString() ?? "",
                        host_id = "bimcraft",
                        status = "failed",
                        verified = false,
                        native_operation = "not_completed_or_not_verified",
                        native_object_ids = Array.Empty<string>(),
                        error = ex.Message,
                        saved = false,
                        save_reopen = "not_performed"
                    }));
                Message = "BIMCraft native action failed: " + ex.Message;
            }
            finally
            {
                nativeEnvelope.Dispose();
                try { WriteHeartbeat(IsConnected); } catch { }
            }
            return;
        }

        var claimed = HostHandoffStore.TryClaimNext("bimcraft");
        if (claimed is null) return;
        JsonDocument envelope = claimed.Value.Envelope;
        string processingPath = claimed.Value.ProcessingPath;
        string requestId = envelope.RootElement.GetProperty("request_id").GetString() ?? "";
        try
        {
            if (envelope.RootElement.GetProperty("approved_by_user").ValueKind != JsonValueKind.True)
                throw new InvalidOperationException("BIMCraft plan has not been explicitly approved by the user.");
            if (!envelope.RootElement.TryGetProperty("floor_plan", out JsonElement plan))
                throw new InvalidDataException("The approved BIMCraft request has no floor_plan object.");

            Dictionary<string, JsonElement> commands = LoadCommandRecords();
            string script = BuildScript(plan, commands, requestId);

            JsonElement preview = CallTool("script", new { text = script, atomic = true, dry_run = true });
            if (IndicatesFailure(preview))
                throw new InvalidOperationException("BIMCraft native script dry-run failed: " + preview.GetRawText());

            JsonElement execution = CallTool("script", new { text = script, atomic = true, dry_run = false });
            if (IndicatesFailure(execution))
                throw new InvalidOperationException("BIMCraft atomic native script failed: " + execution.GetRawText());

            JsonElement inspection = CallTool("inspect_model", new { });
            HostHandoffStore.Complete(requestId, "bimcraft", processingPath, JsonSerializer.Serialize(new
            {
                status = "succeeded",
                native_command_count = script.Split('\n').Length,
                native_command_ids = script.Split('\n').Select(line => line.Split(' ')[0]).ToArray(),
                dry_run = preview,
                execution,
                post_execution_inspection = inspection,
                geometry_validation = "BIMCraft inspection captured; per-element geometry/room boundary checks still required",
                save_reopen = "not_performed",
                instruction = "Review the native BIMCraft project and save it to persist the accepted model changes."
            }));
            Message = "Approved floor plan was applied through BIMCraft's live native command catalogue.";
        }
        catch (Exception ex)
        {
            try
            {
                HostHandoffStore.Complete(requestId, "bimcraft", processingPath, JsonSerializer.Serialize(new
                {
                    status = "failed",
                    error = ex.Message,
                    partial_state_unknown = true,
                    instruction = "Inspect the active BIMCraft project before retrying; the user must confirm no partial elements remain."
                }));
            }
            catch { }
            Message = "BIMCraft handoff failed: " + ex.Message;
        }
        finally
        {
            envelope.Dispose();
            try { WriteHeartbeat(IsConnected); } catch { }
        }
    }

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

    private IReadOnlyList<object> BuildLiveNativeTools()
    {
        var tools = new List<object>();
        var readOnly = new HashSet<string>(new[]
        {
            "desktop_context", "inspect_model", "list_commands", "query_elements"
        }, StringComparer.Ordinal);
        // Keep the raw script runner internal to approved architectural builders. Exposing it as
        // a generic native tool would bypass the typed per-command structural release gates.
        foreach (string name in new[] { "desktop_context", "desktop_show", "inspect_model", "list_commands", "query_elements", "execute" })
        {
            if (!_mcpTools.TryGetValue(name, out JsonElement liveTool) ||
                !liveTool.TryGetProperty("inputSchema", out JsonElement schema) ||
                schema.ValueKind != JsonValueKind.Object)
                continue;
            if (name == "execute" && !CanUseLiveBimCraftExecute(schema))
                continue;
            tools.Add(new
            {
                host = "bimcraft",
                tool_id = "bimcraft." + name,
                schema_version = "mcp-" + _protocol + "-" + _serverVersion,
                schema = JsonSerializer.Deserialize<object>(schema.GetRawText()),
                schema_sha256 = HostHandoffStore.ComputeSchemaHash(schema),
                read_only = readOnly.Contains(name)
            });
        }
        if (CanUndoNativeBimCraftAction())
        {
            using JsonDocument undoSchema = JsonDocument.Parse(
                """{"type":"object","properties":{"target_request_id":{"type":"string","minLength":32,"maxLength":32,"pattern":"^[0-9a-f]{32}$"}},"required":["target_request_id"],"additionalProperties":false}""");
            tools.Add(new
            {
                host = "bimcraft",
                tool_id = "bimcraft.undo_native_action",
                schema_version = "bimcraft-live-undo-" + _serverVersion + "-" + _protocol,
                schema = JsonSerializer.Deserialize<object>(undoSchema.RootElement.GetRawText()),
                schema_sha256 = HostHandoffStore.ComputeSchemaHash(undoSchema.RootElement),
                read_only = false
            });
        }
        if (CanBuildNativeFloorPlan())
        {
            using JsonDocument floorPlanSchema = JsonDocument.Parse(
                """{"type":"object","properties":{"floor_plan_json":{"type":"string","minLength":10,"maxLength":1000000}},"required":["floor_plan_json"],"additionalProperties":false}""");
            tools.Add(new
            {
                host = "bimcraft",
                tool_id = "bimcraft.create_floor_plan",
                schema_version = "bimcraft-live-command-builder-" + _serverVersion,
                schema = JsonSerializer.Deserialize<object>(floorPlanSchema.RootElement.GetRawText()),
                schema_sha256 = HostHandoffStore.ComputeSchemaHash(floorPlanSchema.RootElement),
                read_only = false
            });
        }
        return tools;
    }

    private static bool CanUseLiveBimCraftExecute(JsonElement schema)
    {
        if (schema.ValueKind != JsonValueKind.Object ||
            !schema.TryGetProperty("properties", out JsonElement properties) ||
            properties.ValueKind != JsonValueKind.Object ||
            !properties.TryGetProperty("command", out JsonElement command) ||
            !properties.TryGetProperty("params", out JsonElement parameters))
            return false;
        return command.TryGetProperty("type", out JsonElement commandType) &&
            commandType.GetString() == "string" &&
            parameters.TryGetProperty("type", out JsonElement parametersType) &&
            parametersType.GetString() == "object";
    }

    private bool CanUndoNativeBimCraftAction()
    {
        if (!_mcpTools.TryGetValue("execute", out JsonElement execute) ||
            !execute.TryGetProperty("inputSchema", out JsonElement schema) ||
            !CanUseLiveBimCraftExecute(schema) ||
            _nativeCommandCatalog.ValueKind == JsonValueKind.Undefined)
            return false;
        try
        {
            var records = new Dictionary<string, JsonElement>(StringComparer.Ordinal);
            CollectCommandRecords(_nativeCommandCatalog, records);
            if (!records.TryGetValue("undo", out JsonElement undo)) return false;
            string description = ParameterDescription(undo).Trim();
            if (description.Length == 0 || description == "{}") return true;
            try
            {
                using JsonDocument parameterSchema = JsonDocument.Parse(description);
                JsonElement root = parameterSchema.RootElement;
                if (root.ValueKind != JsonValueKind.Object) return false;
                bool noProperties = !root.TryGetProperty("properties", out JsonElement props) ||
                    props.ValueKind != JsonValueKind.Object || !props.EnumerateObject().Any();
                bool noRequired = !root.TryGetProperty("required", out JsonElement required) ||
                    required.ValueKind != JsonValueKind.Array || required.GetArrayLength() == 0;
                return noProperties && noRequired;
            }
            catch (JsonException)
            {
                return Regex.IsMatch(description, @"^no parameters?\.?$", RegexOptions.IgnoreCase);
            }
        }
        catch { return false; }
    }

    private static string ModelSnapshotHash(JsonElement snapshot)
    {
        using SHA256 sha = SHA256.Create();
        byte[] digest = sha.ComputeHash(Encoding.UTF8.GetBytes(snapshot.GetRawText()));
        return BitConverter.ToString(digest).Replace("-", string.Empty).ToLowerInvariant();
    }

    private static void ValidateLiveExecuteArguments(
        Dictionary<string, JsonElement> records, string commandId, JsonElement parameters)
    {
        if (!records.TryGetValue(commandId, out JsonElement record))
            throw new InvalidOperationException("BIMCraft live list_commands does not advertise command " + commandId + ".");
        if (parameters.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("BIMCraft execute params must be a JSON object.");
        string description = ParameterDescription(record).Trim();
        if (description.Length == 0)
            throw new InvalidOperationException("BIMCraft command " + commandId +
                " does not publish a machine-readable parameter schema; NextAI will not guess its arguments.");
        try
        {
            using JsonDocument schema = JsonDocument.Parse(description);
            if (schema.RootElement.ValueKind != JsonValueKind.Object ||
                !schema.RootElement.TryGetProperty("type", out JsonElement schemaType) ||
                schemaType.GetString() != "object")
                throw new InvalidOperationException("BIMCraft command " + commandId +
                    " parameter definition is not a JSON Schema object.");
            HostHandoffStore.ValidateNativeToolArguments(parameters, schema.RootElement);
        }
        catch (JsonException)
        {
            throw new InvalidOperationException("BIMCraft command " + commandId +
                " exposes prose parameter documentation rather than a JSON Schema. This command cannot be safely executed by the typed operator yet.");
        }
    }

    private bool CanBuildNativeFloorPlan()
    {
        if (!_mcpTools.ContainsKey("script") || !_mcpTools.ContainsKey("list_commands") ||
            _nativeCommandCatalog.ValueKind == JsonValueKind.Undefined)
            return false;
        try
        {
            var records = new Dictionary<string, JsonElement>(StringComparer.Ordinal);
            CollectCommandRecords(_nativeCommandCatalog, records);
            foreach (string id in new[] { "level", "type", "wall", "floor", "room" })
                RequireCommand(records, id, id switch
                {
                    "level" => new[] { "elevation", "name" },
                    "type" => new[] { "category", "name", "thickness" },
                    "wall" => new[] { "points", "height", "type", "level" },
                    "floor" => new[] { "boundary", "type", "level" },
                    _ => new[] { "point", "level", "name" }
                });
            return true;
        }
        catch { return false; }
    }

    private string ResolveActiveDocumentId()
    {
        string contextTool = _mcpTools.ContainsKey("desktop_context") ? "desktop_context" : "inspect_model";
        JsonElement context = CallTool(contextTool, new { });
        string explicitId = FindDocumentIdentity(context, 0);
        if (!string.IsNullOrWhiteSpace(explicitId))
            return "bimcraft:" + contextTool + ":" + explicitId;

        // desktop_context is deliberately dynamic: selection and active_view
        // change when the user or agent navigates. They are not document identity.
        // Use the connected desktop's stable project label instead of hashing the
        // complete response, which would otherwise make every native selection
        // appear to be a project switch.
        if (contextTool == "desktop_context" &&
            context.TryGetProperty("project", out JsonElement projectNode) &&
            projectNode.ValueKind == JsonValueKind.String &&
            !string.IsNullOrWhiteSpace(projectNode.GetString()))
            return "bimcraft:desktop_context:project:" + projectNode.GetString()!.Trim();

        using SHA256 sha = SHA256.Create();
        byte[] digest = sha.ComputeHash(Encoding.UTF8.GetBytes(context.GetRawText()));
        return "bimcraft:" + contextTool + ":sha256:" +
            BitConverter.ToString(digest).Replace("-", string.Empty).ToLowerInvariant();
    }

    private static string FindDocumentIdentity(JsonElement value, int depth)
    {
        if (depth > 8) return string.Empty;
        if (value.ValueKind == JsonValueKind.Object)
        {
            foreach (string key in new[] { "file_path", "project_path", "project_id", "model_id", "document_id", "file_name" })
                if (value.TryGetProperty(key, out JsonElement id) &&
                    id.ValueKind == JsonValueKind.String && !string.IsNullOrWhiteSpace(id.GetString()))
                    return key + ":" + id.GetString();
            foreach (JsonProperty property in value.EnumerateObject())
            {
                if (property.Value.ValueKind is JsonValueKind.Object or JsonValueKind.Array)
                {
                    string nested = FindDocumentIdentity(property.Value, depth + 1);
                    if (!string.IsNullOrWhiteSpace(nested)) return nested;
                }
            }
        }
        else if (value.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement child in value.EnumerateArray())
            {
                string nested = FindDocumentIdentity(child, depth + 1);
                if (!string.IsNullOrWhiteSpace(nested)) return nested;
            }
        }
        return string.Empty;
    }

    private string ExecuteBimCraftDesktopShow(
        string requestId, string operationId, string activeDocument, JsonElement arguments)
    {
        JsonElement context = CallTool("desktop_show", arguments.Clone());
        if (!string.Equals(ResolveActiveDocumentId(), activeDocument, StringComparison.Ordinal))
            throw new InvalidOperationException("The active BIMCraft project changed while desktop_show was navigating or selecting.");
        if (IndicatesFailure(context) ||
            !context.TryGetProperty("selection", out JsonElement selection) ||
            selection.ValueKind != JsonValueKind.Array ||
            !context.TryGetProperty("active_view", out JsonElement activeView))
            throw new InvalidOperationException("BIMCraft desktop_show did not return a complete native desktop context.");

        var requestedIds = new List<string>();
        bool select = !arguments.TryGetProperty("select", out JsonElement selectNode) ||
            selectNode.ValueKind != JsonValueKind.False;
        if (select && arguments.TryGetProperty("ids", out JsonElement ids))
        {
            if (ids.ValueKind != JsonValueKind.Array)
                throw new InvalidDataException("BIMCraft desktop_show ids must be an array.");
            requestedIds.AddRange(ids.EnumerateArray().Select(item => item.ToString()));
            foreach (string requestedId in requestedIds)
            {
                if (!selection.EnumerateArray().Any(item =>
                    MatchesNativeElementIdentity(item, "id", requestedId) ||
                    MatchesNativeElementIdentity(item, "guid", requestedId)))
                    throw new InvalidOperationException(
                        "BIMCraft desktop_show did not read back requested native selection " + requestedId + ".");
            }
        }
        if (activeView.ValueKind is not (JsonValueKind.Object or JsonValueKind.Null))
            throw new InvalidDataException("BIMCraft desktop_show returned an invalid active_view value.");
        if (activeView.ValueKind == JsonValueKind.Null &&
            (arguments.TryGetProperty("view", out _) ||
             arguments.TryGetProperty("ids", out JsonElement requestedElements) &&
             requestedElements.ValueKind == JsonValueKind.Array &&
             requestedElements.GetArrayLength() > 0))
            throw new InvalidOperationException("BIMCraft desktop_show did not return an active view for the requested elements.");

        string[] selectedIds = selection.EnumerateArray()
            .Select(item => item.ValueKind == JsonValueKind.Object &&
                item.TryGetProperty("id", out JsonElement id) ? id.ToString() : string.Empty)
            .Where(id => !string.IsNullOrWhiteSpace(id))
            .Distinct(StringComparer.Ordinal)
            .ToArray();
        return JsonSerializer.Serialize(new
        {
            request_id = requestId,
            operation_id = operationId,
            host_id = "bimcraft",
            host_version = _serverVersion,
            document_id = activeDocument,
            tool_id = "bimcraft.desktop_show",
            status = "succeeded",
            verified = true,
            native_operation = "BIMCraft connected desktop_show with desktop_context selection/read-back",
            native_object_ids = selectedIds,
            selected_native_object_ids = selectedIds,
            active_view = activeView.Clone(),
            user_permission = "File > Settings > Agents > Let agents move my view",
            model_geometry_changed = false,
            saved = false,
            save_reopen = "not_performed"
        });
    }

    private string ExecuteTypedNativeAction(JsonElement action)
    {
        string requestId = action.GetProperty("request_id").GetString() ?? "";
        string operationId = action.GetProperty("operation_id").GetString() ?? "";
        string expectedDocument = action.GetProperty("document_id").GetString() ?? "";
        string activeDocument = ResolveActiveDocumentId();
        if (!string.Equals(activeDocument, expectedDocument, StringComparison.Ordinal))
            throw new InvalidOperationException("The active BIMCraft project changed after approval. Refresh the native project context.");
        string toolId = action.GetProperty("tool_id").GetString() ?? "";
        if (!toolId.StartsWith("bimcraft.", StringComparison.Ordinal))
            throw new InvalidOperationException("The action is not addressed to the BIMCraft native connector.");
        string mcpName = toolId.Substring("bimcraft.".Length);
        JsonElement arguments = action.GetProperty("arguments");
        if (mcpName == "create_floor_plan")
            return ExecuteFloorPlanNativeAction(requestId, operationId, activeDocument, arguments);
        if (mcpName == "undo_native_action")
            return ExecuteNativeBimCraftUndo(requestId, operationId, activeDocument, arguments);
        if (mcpName == "execute")
            return ExecuteLiveBimCraftCommand(requestId, operationId, activeDocument, arguments);
        if (mcpName == "desktop_show")
            return ExecuteBimCraftDesktopShow(requestId, operationId, activeDocument, arguments);
        if (!_mcpTools.ContainsKey(mcpName))
            throw new InvalidOperationException("BIMCraft no longer advertises MCP tool " + mcpName + ".");

        // Read-only tools use the exact live input schema and return their actual
        // MCP result. The only generic write tool exposed is BIMCraft's live script
        // tool, which is dry-run first and constrained to live undoable edit commands.
        if (mcpName is not ("script" or "execute"))
        {
            if (mcpName is not ("desktop_context" or "desktop_show" or "inspect_model" or "list_commands" or "query_elements"))
                throw new InvalidOperationException("This BIMCraft MCP tool is not enabled by the NextAI native action policy.");
            if (mcpName == "desktop_show")
                return ExecuteBimCraftDesktopShow(requestId, operationId, activeDocument, arguments);
            JsonElement observation = CallTool(mcpName, arguments.Clone());
            return JsonSerializer.Serialize(new
            {
                request_id = requestId, operation_id = operationId, host_id = "bimcraft", host_version = _serverVersion,
                document_id = activeDocument, tool_id = toolId, status = "succeeded", verified = true,
                native_operation = "BIMCraft live MCP tools/call " + mcpName,
                native_object_ids = Array.Empty<string>(), observation, saved = false,
                save_reopen = "not_performed"
            });
        }

        if (!arguments.TryGetProperty("text", out JsonElement textNode) ||
            textNode.ValueKind != JsonValueKind.String)
            throw new InvalidDataException("BIMCraft script action requires its live MCP text parameter.");
        string script = textNode.GetString() ?? "";
        if (string.IsNullOrWhiteSpace(script) || script.Length > 250_000)
            throw new InvalidDataException("BIMCraft native script text is empty or exceeds the allowed limit.");
        if (arguments.TryGetProperty("atomic", out JsonElement atomic) && atomic.ValueKind == JsonValueKind.False)
            throw new InvalidOperationException("NextAI only executes atomic BIMCraft command batches.");
        ValidateLiveBimCraftScript(script);

        JsonElement before = CallTool("inspect_model", new { });
        JsonElement preview = CallTool("script", new { text = script, atomic = true, dry_run = true });
        if (IndicatesFailure(preview))
            throw new InvalidOperationException("BIMCraft native script dry-run failed: " + preview.GetRawText());
        JsonElement execution = CallTool("script", new { text = script, atomic = true, dry_run = false });
        if (IndicatesFailure(execution))
            throw new InvalidOperationException("BIMCraft atomic native script failed: " + execution.GetRawText());
        JsonElement after = CallTool("inspect_model", new { });
        string beforeHash = ModelSnapshotHash(before);
        string afterHash = ModelSnapshotHash(after);
        if (string.Equals(beforeHash, afterHash, StringComparison.Ordinal))
            throw new InvalidOperationException("BIMCraft execution returned without a changed model inspection; the native result is not verified.");
        List<string> objectIds = CollectAffectedNativeObjectIds(before, after, execution);
        if (objectIds.Count == 0)
            throw new InvalidOperationException("BIMCraft native execution and post-inspection exposed no affected object identifiers; execution cannot be reported as verified.");
        string[] commands = script.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries)
            .Select(line => line.Trim().Split(new[] { ' ', '\t' }, 2, StringSplitOptions.RemoveEmptyEntries)[0])
            .ToArray();
        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId, host_id = "bimcraft", host_version = _serverVersion,
            document_id = activeDocument, tool_id = toolId, status = "succeeded", verified = true,
            native_operation = "BIMCraft MCP script atomic execution; live commands: " + string.Join(", ", commands),
            native_object_ids = objectIds,
            pre_execution_model_sha256 = beforeHash,
            post_execution_model_sha256 = afterHash,
            pre_execution_inspection = before,
            dry_run = preview, execution,
            post_execution_inspection = after,
            verification = new { model_snapshot_changed = true, native_object_ids_observed = objectIds.Count },
            saved = false, save_reopen = "not_performed"
        });
    }

    private static readonly HashSet<string> DeferredStructuralNativeCommandIds = new(StringComparer.OrdinalIgnoreCase)
    {
        "beam", "structural_column", "footing", "strip_footing",
        "rebar", "reinforce", "reinforcement_preset", "rebar_detail"
    };

    private static readonly HashSet<string> DeferredStructuralCategories = new(StringComparer.OrdinalIgnoreCase)
    {
        "beam", "beams", "structuralcolumn", "structuralcolumns", "structural column", "structural columns",
        "footing", "footings", "stripfooting", "stripfootings", "strip footing", "strip footings",
        "rebar", "reinforcement", "reinforcing bar", "reinforcing bars"
    };

    private static readonly HashSet<string> StructuralTargetMutationCommands = new(StringComparer.OrdinalIgnoreCase)
    {
        "modify", "delete", "copy", "move", "rotate", "align", "unpin",
        "split", "edit_boundary", "edit_shape", "reset_shape", "wall_length", "tag"
    };

    private static string NormalizeBimCraftCategory(string value) =>
        new string(value.Where(char.IsLetterOrDigit).Select(char.ToLowerInvariant).ToArray());

    private static bool IsDeferredStructuralCategory(string value)
    {
        if (string.IsNullOrWhiteSpace(value)) return false;
        string normalized = NormalizeBimCraftCategory(value);
        return DeferredStructuralCategories.Any(item =>
            NormalizeBimCraftCategory(item) == normalized);
    }

    private static string NativeTargetId(JsonElement value)
    {
        return value.ValueKind is JsonValueKind.String or JsonValueKind.Number
            ? value.ToString().Trim()
            : string.Empty;
    }

    private static bool HasTrueProperty(JsonElement value, params string[] names)
    {
        foreach (string name in names)
            if (value.ValueKind == JsonValueKind.Object &&
                value.TryGetProperty(name, out JsonElement item) &&
                item.ValueKind == JsonValueKind.True)
                return true;
        return false;
    }

    private static IEnumerable<string> ReadStringValues(JsonElement value, string name)
    {
        if (value.ValueKind != JsonValueKind.Object || !value.TryGetProperty(name, out JsonElement item))
            yield break;
        if (item.ValueKind == JsonValueKind.String)
        {
            string text = item.GetString() ?? string.Empty;
            if (!string.IsNullOrWhiteSpace(text)) yield return text;
        }
        else if (item.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement child in item.EnumerateArray())
            {
                string text = NativeTargetId(child);
                if (!string.IsNullOrWhiteSpace(text)) yield return text;
            }
        }
    }

    private static void RejectDeferredStructuralOperation(string commandId, JsonElement parameters)
    {
        if (DeferredStructuralNativeCommandIds.Contains(commandId))
            throw new InvalidOperationException(
                "BIMCraft native structural member/reinforcement execution is unavailable in this release. " +
                "Use the standalone NextAI workspace for structural work; this host integration is architecture-only.");

        if (string.Equals(commandId, "floor", StringComparison.OrdinalIgnoreCase) &&
            HasTrueProperty(parameters, "structural"))
            throw new InvalidOperationException(
                "Structural floor/slab creation in BIMCraft is deferred. Use the standalone NextAI workspace; architectural floor creation remains available.");

        if (commandId is "type" or "delete_type" or "type_parameter")
        {
            foreach (string category in ReadStringValues(parameters, "category"))
                if (IsDeferredStructuralCategory(category))
                    throw new InvalidOperationException(
                        "Structural member types and their parameters cannot be created, changed or deleted in BIMCraft in this release. Use the standalone NextAI workspace.");
        }

        if (string.Equals(commandId, "schedule", StringComparison.OrdinalIgnoreCase))
        {
            foreach (string key in new[] { "category", "categories" })
                foreach (string category in ReadStringValues(parameters, key))
                    if (IsDeferredStructuralCategory(category))
                        throw new InvalidOperationException(
                            "Native structural schedules are deferred in BIMCraft in this release. Prepare structural schedules in the standalone NextAI workspace.");
        }

        if (string.Equals(commandId, "tag", StringComparison.OrdinalIgnoreCase))
        {
            foreach (string category in ReadStringValues(parameters, "category"))
                if (IsDeferredStructuralCategory(category))
                    throw new InvalidOperationException(
                        "Native structural tagging is deferred in BIMCraft in this release. Use the standalone NextAI workspace.");
        }

        if (string.Equals(commandId, "modify", StringComparison.OrdinalIgnoreCase) &&
            HasTrueProperty(parameters, "structural"))
            throw new InvalidOperationException(
                "A BIMCraft floor cannot be converted to a structural slab through native modification in this release. Use the standalone NextAI workspace.");
    }

    private void RejectStructuralTargetMutation(string commandId, JsonElement parameters)
    {
        if (!StructuralTargetMutationCommands.Contains(commandId))
            return;

        var requestedIds = new HashSet<string>(StringComparer.Ordinal);
        foreach (string id in ReadStringValues(parameters, "id")) requestedIds.Add(id);
        foreach (string id in ReadStringValues(parameters, "ids")) requestedIds.Add(id);
        if (string.Equals(commandId, "align", StringComparison.OrdinalIgnoreCase))
            foreach (string id in ReadStringValues(parameters, "to")) requestedIds.Add(id);

        if (requestedIds.Count == 0)
            return;

        if (!_mcpTools.ContainsKey("query_elements"))
            throw new InvalidOperationException(
                "BIMCraft structural-target protection could not inspect the live project. The requested native edit is blocked rather than guessing its discipline.");

        JsonElement inventory = CallTool("query_elements", new { });
        var found = new HashSet<string>(StringComparer.Ordinal);
        bool structuralTargetFound = false;

        void Visit(JsonElement node, int depth)
        {
            if (depth > 24) return;
            if (node.ValueKind == JsonValueKind.Object)
            {
                string id = GeometryIdentity(node);
                if (!string.IsNullOrWhiteSpace(id) && requestedIds.Contains(id))
                {
                    found.Add(id);
                    string category = GeometryText(node, "category", "kind", "type");
                    if (IsDeferredStructuralCategory(category) ||
                        HasTrueProperty(node, "structural", "is_structural", "structural_member"))
                        structuralTargetFound = true;
                }

                foreach (JsonProperty property in node.EnumerateObject())
                    if (property.Value.ValueKind is JsonValueKind.Object or JsonValueKind.Array)
                        Visit(property.Value, depth + 1);
            }
            else if (node.ValueKind == JsonValueKind.Array)
            {
                foreach (JsonElement child in node.EnumerateArray()) Visit(child, depth + 1);
            }
        }

        Visit(inventory, 0);
        if (structuralTargetFound)
            throw new InvalidOperationException(
                "The selected BIMCraft element is structural. Native structural edits, copies, moves, tags and deletes are deferred; use the standalone NextAI workspace.");
        string[] unresolved = requestedIds.Where(id => !found.Contains(id)).ToArray();
        if (unresolved.Length > 0)
            throw new InvalidOperationException(
                "BIMCraft could not classify every target in the live element inventory (" +
                string.Join(", ", unresolved) +
                "). The native edit is blocked to prevent an unverified structural change.");
    }

    private string ExecuteLiveBimCraftCommand(string requestId, string operationId,
        string activeDocument, JsonElement arguments)
    {
        if (!_mcpTools.TryGetValue("execute", out JsonElement executeTool) ||
            !executeTool.TryGetProperty("inputSchema", out JsonElement schema) ||
            !CanUseLiveBimCraftExecute(schema))
            throw new InvalidOperationException("The running BIMCraft MCP server does not advertise the supported execute(command, params) schema.");
        string commandId = arguments.TryGetProperty("command", out JsonElement commandNode) &&
            commandNode.ValueKind == JsonValueKind.String ? commandNode.GetString() ?? "" : "";
        if (string.IsNullOrWhiteSpace(commandId) || commandId == "undo" ||
            !arguments.TryGetProperty("params", out JsonElement parameters))
            throw new InvalidDataException("BIMCraft native execution requires a live command ID and parameter object; undo must use the dedicated receipt-bound action.");
        RejectDeferredStructuralOperation(commandId, parameters);
        RejectStructuralTargetMutation(commandId, parameters);

        Dictionary<string, JsonElement> records = LoadCommandRecords();
        if (BimCraftStructuralCommandContracts.Supports(commandId))
            BimCraftStructuralCommandContracts.Validate(commandId, parameters, records[commandId]);
        else if (BimCraftMepCommandContracts.Supports(commandId))
            BimCraftMepCommandContracts.Validate(commandId, parameters, records[commandId]);
        else
            ValidateLiveExecuteArguments(records, commandId, parameters);
        JsonElement before = CallTool("inspect_model", new { });
        JsonElement execution = CallTool("execute", arguments.Clone());
        if (IndicatesFailure(execution))
            throw new InvalidOperationException("BIMCraft native execute command failed: " + execution.GetRawText());
        JsonElement after = CallTool("inspect_model", new { });
        string beforeHash = ModelSnapshotHash(before);
        string afterHash = ModelSnapshotHash(after);
        if (string.Equals(beforeHash, afterHash, StringComparison.Ordinal))
            throw new InvalidOperationException("BIMCraft execute returned without a changed model inspection; the native operation is not verified.");
        List<string> objectIds = CollectAffectedNativeObjectIds(before, after, execution);
        if (objectIds.Count == 0)
            throw new InvalidOperationException("BIMCraft execution and post-inspection exposed no affected native object identifiers. The operation cannot be reported as verified.");

        object? structuralReadback = commandId == "rebar_detail"
            ? VerifyBimCraftRebarDetailReadback(execution, parameters, records)
            : null;

        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId,
            host_id = "bimcraft", host_version = _serverVersion,
            document_id = activeDocument, tool_id = "bimcraft.execute",
            status = "succeeded", verified = true,
            native_operation = "BIMCraft live MCP tools/call execute command=" + commandId,
            native_command_id = commandId,
            native_object_ids = objectIds,
            pre_execution_model_sha256 = beforeHash,
            post_execution_model_sha256 = afterHash,
            pre_execution_inspection = before,
            execution,
            post_execution_inspection = after,
            native_structural_readback = structuralReadback,
            verification = new
            {
                model_snapshot_changed = true,
                native_object_ids_observed = objectIds.Count,
                detail_view_sets_match_steel_list = structuralReadback is not null
            },
            saved = false, save_reopen = "not_performed"
        });
    }

    private object VerifyBimCraftRebarDetailReadback(
        JsonElement execution,
        JsonElement parameters,
        Dictionary<string, JsonElement> liveCommands)
    {
        if (!liveCommands.TryGetValue("steel_list", out JsonElement steelListCommand))
            throw new InvalidOperationException("BIMCraft live list_commands does not advertise steel_list for reinforcement read-back.");
        BimCraftStructuralCommandContracts.ValidateSteelListReadbackCommand(steelListCommand);
        string[] requestedHostIds = ReadStructuralHostIds(parameters);
        if (requestedHostIds.Length == 0)
            throw new InvalidDataException("The reinforcement detail action has no requested native member IDs.");

        JsonElement views = FindJsonArrayProperty(execution, "views")
            ?? throw new InvalidOperationException("BIMCraft rebar_detail returned no native views array.");
        if (views.GetArrayLength() != requestedHostIds.Length)
            throw new InvalidOperationException("BIMCraft rebar_detail returned a different number of member views than requested.");

        // BIMCraft accepts an element ID or GUID as input, but returns its resolved
        // internal element ID in both rebar_detail.views[].host and steel_list.rows[].host.
        // Compare those canonical output IDs; a GUID input is not text-equal to its ID.
        var nativeHostIds = new HashSet<string>(StringComparer.Ordinal);
        var expected = new Dictionary<string, (double Diameter, int Count, HashSet<string> BarIds)>(StringComparer.Ordinal);
        var viewIds = new List<string>();
        foreach (JsonElement view in views.EnumerateArray())
        {
            string host = JsonScalarString(view, "host");
            if (string.IsNullOrWhiteSpace(host) || !nativeHostIds.Add(host))
                throw new InvalidOperationException("BIMCraft rebar_detail returned a missing or duplicate canonical native member ID.");
            string viewId = JsonScalarString(view, "id");
            if (string.IsNullOrWhiteSpace(viewId))
                throw new InvalidOperationException("A BIMCraft detail view has no native object ID.");
            viewIds.Add(viewId);
            if (!view.TryGetProperty("sets", out JsonElement sets) ||
                sets.ValueKind != JsonValueKind.Array || sets.GetArrayLength() == 0)
                throw new InvalidOperationException("The BIMCraft detail view contains no native reinforcement sets for member " + host + ".");

            foreach (JsonElement set in sets.EnumerateArray())
            {
                string mark = JsonScalarString(set, "mark");
                if (string.IsNullOrWhiteSpace(mark) ||
                    !set.TryGetProperty("diameter", out JsonElement diameterNode) ||
                    !diameterNode.TryGetDouble(out double diameter) || !double.IsFinite(diameter) || diameter <= 0 ||
                    !set.TryGetProperty("count", out JsonElement countNode) ||
                    !countNode.TryGetInt32(out int count) || count < 1 ||
                    !set.TryGetProperty("ids", out JsonElement idsNode) ||
                    idsNode.ValueKind != JsonValueKind.Array || idsNode.GetArrayLength() != count)
                    throw new InvalidOperationException("A BIMCraft detail set lacks its mark, diameter, count or exact native bar IDs.");
                var ids = new HashSet<string>(StringComparer.Ordinal);
                foreach (JsonElement rawId in idsNode.EnumerateArray())
                {
                    string id = rawId.ValueKind is JsonValueKind.String or JsonValueKind.Number ? rawId.ToString() : "";
                    if (string.IsNullOrWhiteSpace(id) || !ids.Add(id))
                        throw new InvalidOperationException("A BIMCraft detail set contains an absent or duplicate native bar ID.");
                }
                string key = host + "|" + mark;
                if (expected.TryGetValue(key, out var aggregate))
                {
                    if (Math.Abs(aggregate.Diameter - diameter) > 0.001)
                        throw new InvalidOperationException("One BIMCraft bar mark maps to different diameters on member " + host + ".");
                    aggregate.BarIds.UnionWith(ids);
                    expected[key] = (aggregate.Diameter, aggregate.Count + count, aggregate.BarIds);
                }
                else
                {
                    expected.Add(key, (diameter, count, ids));
                }
            }
        }

        // This is a read-only native command. It is not exposed as a user-requested write.
        JsonElement steelList = CallTool("execute", new { command = "steel_list", @params = new { ids = requestedHostIds } });
        if (IndicatesFailure(steelList))
            throw new InvalidOperationException("BIMCraft steel_list read-back failed: " + steelList.GetRawText());
        JsonElement rows = FindJsonArrayProperty(steelList, "rows")
            ?? throw new InvalidOperationException("BIMCraft steel_list returned no rows array.");
        var observed = new Dictionary<string, (double Diameter, int Count, HashSet<string> BarIds)>(StringComparer.Ordinal);
        foreach (JsonElement row in rows.EnumerateArray())
        {
            string host = JsonScalarString(row, "host");
            string mark = JsonScalarString(row, "mark");
            if (string.IsNullOrWhiteSpace(host) || string.IsNullOrWhiteSpace(mark) ||
                !row.TryGetProperty("diameter", out JsonElement diameterNode) ||
                !diameterNode.TryGetDouble(out double diameter) ||
                !row.TryGetProperty("count", out JsonElement countNode) ||
                !countNode.TryGetInt32(out int count) ||
                !row.TryGetProperty("bars", out JsonElement barsNode) ||
                barsNode.ValueKind != JsonValueKind.Array)
                throw new InvalidOperationException("A BIMCraft steel_list row is missing host, mark, diameter, count or bar IDs.");
            var ids = new HashSet<string>(StringComparer.Ordinal);
            foreach (JsonElement rawId in barsNode.EnumerateArray())
            {
                string id = rawId.ValueKind is JsonValueKind.String or JsonValueKind.Number ? rawId.ToString() : "";
                if (string.IsNullOrWhiteSpace(id) || !ids.Add(id))
                    throw new InvalidOperationException("BIMCraft steel_list returned an absent or duplicate native bar ID.");
            }
            string key = host + "|" + mark;
            if (observed.ContainsKey(key))
                throw new InvalidOperationException("BIMCraft steel_list returned duplicate host/mark rows; read-back is ambiguous.");
            observed.Add(key, (diameter, count, ids));
        }

        if (expected.Count != observed.Count)
            throw new InvalidOperationException("BIMCraft detail sets and steel_list rows have different group counts.");
        foreach (var entry in expected)
        {
            if (!observed.TryGetValue(entry.Key, out var actual))
                throw new InvalidOperationException("BIMCraft steel_list is missing detail group " + entry.Key + ".");
            if (Math.Abs(entry.Value.Diameter - actual.Diameter) > 0.001 ||
                entry.Value.Count != actual.Count ||
                !entry.Value.BarIds.SetEquals(actual.BarIds))
                throw new InvalidOperationException("BIMCraft detail and steel_list disagree on bar diameter, count or native IDs for " + entry.Key + ".");
        }

        return new
        {
            status = "PASS",
            verification_method = "native_rebar_detail_view_sets_cross_checked_against_read_only_steel_list",
            detail_views = views.Clone(),
            detail_view_native_object_ids = viewIds.ToArray(),
            steel_list_readback = steelList.Clone(),
            detail_view_sets_match_steel_list = true,
            verified_member_count = nativeHostIds.Count,
            verified_bar_group_count = expected.Count,
            verified_bar_count = expected.Values.Sum(value => value.Count),
            structural_calculation_performed = false,
            reinforcement_sizing_or_code_approval_claimed = false,
            native_save_close_reopen = "not_performed"
        };
    }

    private static string[] ReadStructuralHostIds(JsonElement parameters)
    {
        if (parameters.TryGetProperty("host", out JsonElement host))
            return new[] { host.GetString() ?? "" };
        if (parameters.TryGetProperty("hosts", out JsonElement hosts) && hosts.ValueKind == JsonValueKind.Array)
            return hosts.EnumerateArray().Select(item => item.GetString() ?? "")
                .Distinct(StringComparer.Ordinal).ToArray();
        return Array.Empty<string>();
    }

    private static JsonElement? FindJsonArrayProperty(JsonElement root, string propertyName, int depth = 0)
    {
        if (depth > 24) return null;
        if (root.ValueKind == JsonValueKind.Object)
        {
            foreach (JsonProperty property in root.EnumerateObject())
                if (property.NameEquals(propertyName) && property.Value.ValueKind == JsonValueKind.Array)
                    return property.Value;
            foreach (JsonProperty property in root.EnumerateObject())
            {
                JsonElement? found = FindJsonArrayProperty(property.Value, propertyName, depth + 1);
                if (found.HasValue) return found.Value;
            }
        }
        else if (root.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement item in root.EnumerateArray())
            {
                JsonElement? found = FindJsonArrayProperty(item, propertyName, depth + 1);
                if (found.HasValue) return found.Value;
            }
        }
        return null;
    }

    private static string JsonScalarString(JsonElement value, string property)
    {
        if (value.ValueKind != JsonValueKind.Object ||
            !value.TryGetProperty(property, out JsonElement node) ||
            node.ValueKind is not (JsonValueKind.String or JsonValueKind.Number))
            return "";
        return node.ToString();
    }

    private static string ReadJsonString(JsonElement value, string property)
    {
        return value.ValueKind == JsonValueKind.Object &&
            value.TryGetProperty(property, out JsonElement node) &&
            node.ValueKind == JsonValueKind.String
                ? node.GetString() ?? string.Empty
                : string.Empty;
    }

    private string ExecuteNativeBimCraftUndo(string requestId, string operationId,
        string activeDocument, JsonElement arguments)
    {
        if (!CanUndoNativeBimCraftAction())
            throw new InvalidOperationException("The live BIMCraft MCP command catalogue does not expose a parameterless native undo command. Undo is unavailable for this running BIMCraft version.");
        string targetRequestId = arguments.GetProperty("target_request_id").GetString() ?? "";
        using JsonDocument target = HostHandoffStore.ReadNativeActionResult(targetRequestId)
            ?? throw new InvalidOperationException("The target BIMCraft native action receipt was not found.");
        JsonElement targetRequest = target.RootElement.GetProperty("request");
        JsonElement targetResult = target.RootElement.GetProperty("result");
        if (ReadJsonString(targetRequest, "host_id") != "bimcraft" ||
            ReadJsonString(targetResult, "host_id") != "bimcraft" ||
            ReadJsonString(targetResult, "document_id") != activeDocument ||
            ReadJsonString(targetResult, "status") != "succeeded" ||
            !targetResult.TryGetProperty("verified", out JsonElement verified) ||
            verified.ValueKind != JsonValueKind.True)
            throw new InvalidOperationException("Only a verified successful BIMCraft action in the active project can be undone.");
        string expectedBefore = ReadJsonString(targetResult, "pre_execution_model_sha256");
        string expectedAfter = ReadJsonString(targetResult, "post_execution_model_sha256");
        if (!Regex.IsMatch(expectedBefore, "^[0-9a-f]{64}$") ||
            !Regex.IsMatch(expectedAfter, "^[0-9a-f]{64}$"))
            throw new InvalidOperationException("The target BIMCraft receipt has no before/after model fingerprints and cannot be safely undone.");
        JsonElement current = CallTool("inspect_model", new { });
        string currentHash = ModelSnapshotHash(current);
        if (!string.Equals(currentHash, expectedAfter, StringComparison.Ordinal))
            throw new InvalidOperationException("BIMCraft model changed after the target action. A native undo would risk undoing an unrelated edit, so the request was rejected.");

        JsonElement execution = CallTool("execute", new { command = "undo", @params = new { } });
        if (IndicatesFailure(execution))
            throw new InvalidOperationException("BIMCraft native undo command failed: " + execution.GetRawText());
        JsonElement afterUndo = CallTool("inspect_model", new { });
        string restoredHash = ModelSnapshotHash(afterUndo);
        if (!string.Equals(restoredHash, expectedBefore, StringComparison.Ordinal))
            throw new InvalidOperationException("BIMCraft native undo did not restore the exact pre-operation model snapshot.");
        string[] affectedIds = targetResult.TryGetProperty("native_object_ids", out JsonElement ids) &&
            ids.ValueKind == JsonValueKind.Array
            ? ids.EnumerateArray().Select(item => item.ToString()).ToArray()
            : Array.Empty<string>();
        if (affectedIds.Length == 0)
            throw new InvalidOperationException("The target BIMCraft action receipt contains no affected native object IDs; undo cannot return a truthful object receipt.");
        TryWriteBimCraftNativeAcceptanceStage(
            activeDocument, requestId, operationId, targetRequestId, targetRequest,
            targetResult, expectedBefore, restoredHash, affectedIds);

        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId,
            host_id = "bimcraft", host_version = _serverVersion,
            document_id = activeDocument, tool_id = "bimcraft.undo_native_action",
            status = "succeeded", verified = true,
            native_operation = "BIMCraft live MCP execute command=undo",
            native_object_ids = affectedIds,
            undo_of_request_id = targetRequestId,
            pre_undo_model_sha256 = currentHash,
            restored_model_sha256 = restoredHash,
            execution,
            post_undo_inspection = afterUndo,
            verification = new { exact_pre_operation_model_restored = true, native_undo_command_invoked = true },
            saved = false, save_reopen = "not_performed"
        });
    }

    private static string BimCraftAcceptanceDirectory =>
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "NextAI", "acceptance");

    private static string BimCraftAcceptancePendingPath =>
        Path.Combine(BimCraftAcceptanceDirectory, "nextai-bimcraft-native-acceptance-pending.json");

    private static string BimCraftAcceptanceReceiptPath =>
        Path.Combine(BimCraftAcceptanceDirectory, "nextai-bimcraft-native-acceptance.json");

    private static string ComputeFileSha256(string path)
    {
        using SHA256 sha = SHA256.Create();
        return BitConverter.ToString(sha.ComputeHash(File.ReadAllBytes(path)))
            .Replace("-", string.Empty).ToLowerInvariant();
    }

    private static string FindDocumentFilePath(JsonElement value, int depth = 0)
    {
        if (depth > 10) return string.Empty;
        if (value.ValueKind == JsonValueKind.Object)
        {
            foreach (string key in new[] { "file_path", "project_path", "document_path", "file_name" })
            {
                if (!value.TryGetProperty(key, out JsonElement item) || item.ValueKind != JsonValueKind.String)
                    continue;
                string candidate = item.GetString() ?? "";
                if (string.IsNullOrWhiteSpace(candidate) || !Path.IsPathFullyQualified(candidate))
                    continue;
                try
                {
                    string full = Path.GetFullPath(candidate);
                    if (File.Exists(full)) return full;
                }
                catch { }
            }
            foreach (JsonProperty property in value.EnumerateObject())
            {
                if (property.Value.ValueKind is JsonValueKind.Object or JsonValueKind.Array)
                {
                    string nested = FindDocumentFilePath(property.Value, depth + 1);
                    if (!string.IsNullOrWhiteSpace(nested)) return nested;
                }
            }
        }
        else if (value.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement item in value.EnumerateArray())
            {
                string nested = FindDocumentFilePath(item, depth + 1);
                if (!string.IsNullOrWhiteSpace(nested)) return nested;
            }
        }
        return string.Empty;
    }

    private void TryWriteBimCraftNativeAcceptanceStage(
        string activeDocument, string undoRequestId, string undoOperationId,
        string editRequestId, JsonElement editRequest,
        JsonElement editResult, string expectedBefore, string restoredHash,
        string[] editObjectIds)
    {
        try
        {
        if (!string.Equals(expectedBefore, restoredHash, StringComparison.Ordinal))
            throw new InvalidOperationException("BIMCraft acceptance stage cannot be written because native undo did not restore the edit's exact pre-operation snapshot.");

        string createRequestId = string.Empty;
        string createOperationId = string.Empty;
        string createToolId = string.Empty;
        string createCommandId = string.Empty;
        string createSchemaHash = string.Empty;
        string[] createObjectIds = Array.Empty<string>();
        var recent = HostHandoffStore.ReadRecentNativeActionReceipts("bimcraft", activeDocument, 32);
        foreach (JsonElement candidate in recent)
        {
            if (!candidate.TryGetProperty("request", out JsonElement request) ||
                !candidate.TryGetProperty("result", out JsonElement result))
                continue;
            if (ReadJsonString(request, "request_id") == editRequestId ||
                ReadJsonString(result, "tool_id") != "bimcraft.execute" ||
                ReadJsonString(result, "post_execution_model_sha256") != expectedBefore)
                continue;
            if (!result.TryGetProperty("native_object_ids", out JsonElement ids) ||
                ids.ValueKind != JsonValueKind.Array || ids.GetArrayLength() == 0)
                continue;
            createRequestId = ReadJsonString(request, "request_id");
            createOperationId = ReadJsonString(request, "operation_id");
            createToolId = ReadJsonString(result, "tool_id");
            createCommandId = ReadJsonString(result, "native_command_id");
            createSchemaHash = ReadJsonString(request, "schema_hash");
            createObjectIds = ids.EnumerateArray().Select(item => item.ToString()).ToArray();
            break;
        }
        if (string.IsNullOrWhiteSpace(createRequestId))
        {
            Message = "BIMCraft native undo succeeded, but no matching create receipt was found to stage the complete acceptance sequence.";
            return;
        }
        if (!createObjectIds.Intersect(editObjectIds, StringComparer.Ordinal).Any())
        {
            Message = "BIMCraft native undo succeeded, but the create/edit receipts do not identify the same native object. Acceptance staging was withheld.";
            return;
        }
        if (File.Exists(BimCraftAcceptancePendingPath) || File.Exists(BimCraftAcceptanceReceiptPath))
        {
            Message = "BIMCraft native undo succeeded. Archive the previous BIMCraft acceptance receipt before staging another acceptance run.";
            return;
        }

        JsonElement context = CallTool(_mcpTools.ContainsKey("desktop_context") ? "desktop_context" : "inspect_model", new { });
        string projectPath = FindDocumentFilePath(context);
        Directory.CreateDirectory(BimCraftAcceptanceDirectory);
        var stage = new
        {
            schema_version = "nextai.bimcraft.native-acceptance-pending.v1",
            status = "AWAITING_USER_SAVE_CLOSE_REOPEN",
            host_id = "bimcraft",
            host_version = _serverVersion,
            host_process_id = System.Diagnostics.Process.GetCurrentProcess().Id,
            document_id = activeDocument,
            project_path = projectPath,
            created_at_utc = DateTimeOffset.UtcNow.ToString("O"),
            native_operations = new[]
            {
                new {
                    phase = "create", request_id = createRequestId, operation_id = createOperationId,
                    tool_id = createToolId, native_command_id = createCommandId,
                    schema_hash = createSchemaHash, native_object_ids = createObjectIds, status = "PASS"
                },
                new {
                    phase = "edit", request_id = editRequestId,
                    operation_id = ReadJsonString(editRequest, "operation_id"),
                    tool_id = ReadJsonString(editResult, "tool_id"),
                    native_command_id = ReadJsonString(editResult, "native_command_id"),
                    schema_hash = ReadJsonString(editRequest, "schema_hash"),
                    native_object_ids = editObjectIds, status = "PASS"
                }
            },
            native_undo = "PASS",
            undo_request_id = undoRequestId,
            undo_operation_id = undoOperationId,
            undo_target_request_id = editRequestId,
            pre_edit_model_sha256 = expectedBefore,
            restored_model_sha256 = restoredHash,
            instruction = "Save this BIMCraft project, close it, reopen the exact same project, ensure it is the active desktop project, then use NextAI's Verify BIMCraft Reopen control."
        };
        File.WriteAllText(BimCraftAcceptancePendingPath,
            JsonSerializer.Serialize(stage, new JsonSerializerOptions { WriteIndented = true }));
        }
        catch (Exception ex)
        {
            // The native undo already completed and was verified. Acceptance staging
            // must not turn that successful host operation into a false failure receipt.
            Message = "BIMCraft native undo verified. Acceptance staging was unavailable: " + ex.Message;
        }
    }

    public string VerifyNativeUndoAfterReopen()
    {
        if (!IsConnected || _disposed)
            throw new InvalidOperationException("Connect NextAI to the currently open BIMCraft desktop project before reopen verification.");
        WriteHeartbeat(true);
        JsonDocument stageDocument;
        try { stageDocument = JsonDocument.Parse(File.ReadAllText(BimCraftAcceptancePendingPath, Encoding.UTF8)); }
        catch (Exception ex) when (ex is IOException or JsonException)
        {
            throw new InvalidOperationException("No pending BIMCraft create/edit/undo acceptance stage was found. Complete create, edit and native undo first.", ex);
        }
        using (stageDocument)
        {
            if (File.Exists(BimCraftAcceptanceReceiptPath))
                throw new InvalidOperationException("A previous BIMCraft acceptance receipt already exists. Archive it before recording a new run.");
            JsonElement stage = stageDocument.RootElement;
            if (ReadJsonString(stage, "status") != "AWAITING_USER_SAVE_CLOSE_REOPEN")
                throw new InvalidOperationException("The BIMCraft acceptance stage is not awaiting save/close/reopen verification.");
            string activeDocument = ResolveActiveDocumentId();
            if (ReadJsonString(stage, "document_id") != activeDocument)
                throw new InvalidOperationException("The active BIMCraft project identity does not match the project used for create/edit/undo. Reopen the exact same project.");
            JsonElement context = CallTool(_mcpTools.ContainsKey("desktop_context") ? "desktop_context" : "inspect_model", new { });
            string projectPath = FindDocumentFilePath(context);
            if (string.IsNullOrWhiteSpace(projectPath) || !File.Exists(projectPath))
                throw new InvalidOperationException("The live BIMCraft project context does not expose an existing local project file path. Save the project and confirm its path before acceptance can pass.");

            JsonElement inspection = CallTool("inspect_model", new { });
            string currentHash = ModelSnapshotHash(inspection);
            string expectedHash = ReadJsonString(stage, "restored_model_sha256");
            if (!string.Equals(currentHash, expectedHash, StringComparison.Ordinal))
                throw new InvalidOperationException("The reopened BIMCraft model does not match the exact pre-edit state restored by native undo.");

            JsonElement operations = stage.GetProperty("native_operations");
            var report = new
            {
                schema_version = "nextai.bimcraft.native-acceptance.v1",
                status = "PASS",
                host_id = "bimcraft",
                host_version = _serverVersion,
                host_process_id = System.Diagnostics.Process.GetCurrentProcess().Id,
                document_id = activeDocument,
                reopened_project = projectPath,
                native_operations = operations,
                native_undo = "PASS",
                undo_request_id = ReadJsonString(stage, "undo_request_id"),
                undo_operation_id = ReadJsonString(stage, "undo_operation_id"),
                undo_of_request_id = ReadJsonString(stage, "undo_target_request_id"),
                pre_edit_model_sha256 = ReadJsonString(stage, "pre_edit_model_sha256"),
                restored_model_sha256 = currentHash,
                save = "PASS",
                close_reopen = "PASS_USER_CONFIRMED_SAVED_PROJECT_CLOSED_AND_REOPENED_THEN_ACTIVE_MODEL_VERIFIED",
                saved_bimcraft_sha256 = ComputeFileSha256(projectPath),
                native_project = inspection,
                verified_at_utc = DateTimeOffset.UtcNow.ToString("O")
            };
            Directory.CreateDirectory(BimCraftAcceptanceDirectory);
            File.WriteAllText(BimCraftAcceptanceReceiptPath,
                JsonSerializer.Serialize(report, new JsonSerializerOptions { WriteIndented = true }));
            return BimCraftAcceptanceReceiptPath;
        }
    }

    private string ExecuteFloorPlanNativeAction(string requestId, string operationId,
        string activeDocument, JsonElement arguments)
    {
        if (!CanBuildNativeFloorPlan())
            throw new InvalidOperationException("The live BIMCraft command catalogue no longer advertises the native level/type/wall/floor/room operations required for a floor plan.");
        string json = arguments.GetProperty("floor_plan_json").GetString() ?? "";
        using JsonDocument parsed = JsonDocument.Parse(json);
        Dictionary<string, JsonElement> records = LoadCommandRecords();
        string script = BuildScript(parsed.RootElement, records, requestId);
        ValidateLiveBimCraftScript(script);

        JsonElement before = CallTool("inspect_model", new { });
        JsonElement preview = CallTool("script", new { text = script, atomic = true, dry_run = true });
        if (IndicatesFailure(preview))
            throw new InvalidOperationException("BIMCraft floor-plan dry-run failed: " + preview.GetRawText());
        JsonElement execution = CallTool("script", new { text = script, atomic = true, dry_run = false });
        if (IndicatesFailure(execution))
            throw new InvalidOperationException("BIMCraft atomic floor-plan execution failed: " + execution.GetRawText());
        JsonElement after = CallTool("inspect_model", new { });
        string beforeHash = ModelSnapshotHash(before);
        string afterHash = ModelSnapshotHash(after);
        if (string.Equals(beforeHash, afterHash, StringComparison.Ordinal))
            throw new InvalidOperationException("BIMCraft did not show a changed model after the floor-plan script.");
        List<string> ids = CollectAffectedNativeObjectIds(before, after, execution);
        if (ids.Count == 0)
            throw new InvalidOperationException("BIMCraft floor-plan execution and post-inspection exposed no new native object identifiers; the floor plan cannot be marked verified.");
        if (!string.Equals(ResolveActiveDocumentId(), activeDocument, StringComparison.Ordinal))
            throw new InvalidOperationException("The active BIMCraft project changed before room-area readback completed.");
        JsonElement roomAreaReadback = CallTool("query_elements", new { });
        Dictionary<string, object?> roomAreaMeasurement =
            CollectBimCraftRoomAreaMeasurements(roomAreaReadback, parsed.RootElement);

        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId,
            host_id = "bimcraft", host_version = _serverVersion,
            document_id = activeDocument, tool_id = "bimcraft.create_floor_plan",
            status = "succeeded", verified = true,
            native_operation = "BIMCraft live MCP script atomic floor-plan command batch",
            native_object_ids = ids,
            pre_execution_model_sha256 = beforeHash,
            post_execution_model_sha256 = afterHash,
            native_command_ids = script.Split('\n')
                .Select(line => line.Split(' ')[0]).ToArray(),
            pre_execution_inspection = before, dry_run = preview, execution, post_execution_inspection = after,
            verification = new { model_snapshot_changed = true, native_object_ids_observed = ids.Count },
            room_area_readback = roomAreaReadback,
            room_area_measurement = roomAreaMeasurement,
            saved = false, save_reopen = "not_performed",
            limitations = new[] { "Only the evidenced Simple door and Fixed window presets are currently supported; other opening families/types require explicit matching live-family selection. Revit now has a native 2D DetailCurve/TextNote MEP schematic overlay, but connected Revit Pipe/Duct/CableTray/Conduit systems are not implemented. BIMCraft exposes live native pipe, duct, wire and network commands through its generic execute tool; cross-host coordinated MEP orchestration and engineering validation are not yet integrated." }
        });
    }

    private void ValidateLiveBimCraftScript(string script)
    {
        Dictionary<string, JsonElement> records = LoadCommandRecords();
        string[] lines = script.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries);
        if (lines.Length == 0 || lines.Length > 500)
            throw new InvalidDataException("BIMCraft native action must contain between 1 and 500 command lines.");
        var forbidden = new HashSet<string>(new[]
        {
            "new_model", "open", "save", "undo", "redo", "script",
            "pyaddin_save", "pyaddin_run", "pyaddin_button"
        }, StringComparer.OrdinalIgnoreCase);
        foreach (string raw in lines)
        {
            string line = raw.Trim();
            int split = line.IndexOfAny(new[] { ' ', '\t' });
            if (split <= 0 || split == line.Length - 1)
                throw new InvalidDataException("Every BIMCraft script line must contain a live command ID and a JSON parameter object.");
            string commandId = line.Substring(0, split);
            if (forbidden.Contains(commandId))
                throw new InvalidOperationException("BIMCraft command " + commandId + " is forbidden by the native action policy.");
            JsonElement record;
            if (!records.TryGetValue(commandId, out record))
                throw new InvalidOperationException("BIMCraft command is absent from the current live list_commands catalogue: " + commandId);
            if (record.TryGetProperty("undoable", out JsonElement undoable) && undoable.ValueKind == JsonValueKind.False)
                throw new InvalidOperationException("BIMCraft command is not undoable: " + commandId);
            if (record.TryGetProperty("registration_kind", out JsonElement kind) &&
                kind.ValueKind == JsonValueKind.String && kind.GetString() != "edit")
                throw new InvalidOperationException("BIMCraft command is not registered as a native edit: " + commandId);
            using JsonDocument parameters = JsonDocument.Parse(line.Substring(split).Trim());
            if (parameters.RootElement.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException("BIMCraft command parameters must be a JSON object: " + commandId);
            RejectDeferredStructuralOperation(commandId, parameters.RootElement);
            RejectStructuralTargetMutation(commandId, parameters.RootElement);
            if (BimCraftStructuralCommandContracts.Supports(commandId))
                throw new InvalidOperationException("BIMCraft structural rebar_detail must use the single-command typed execute route so its native view and steel_list can be cross-checked.");
            if (BimCraftMepCommandContracts.Supports(commandId))
                BimCraftMepCommandContracts.Validate(commandId, parameters.RootElement, record);
        }
    }

    private static List<string> CollectModelObjectIds(JsonElement inspection)
    {
        var ids = new HashSet<string>(StringComparer.Ordinal);
        CollectModelObjectIds(inspection, ids, false, 0);
        return ids.OrderBy(value => value, StringComparer.Ordinal).ToList();
    }

    private static List<string> CollectAffectedNativeObjectIds(
        JsonElement before, JsonElement after, JsonElement execution)
    {
        // Prefer exact IDs returned by the native execution result. If the host
        // doesn't return them, only newly observed object IDs are accepted.
        List<string> executionIds = CollectModelObjectIds(execution);
        if (executionIds.Count > 0) return executionIds;
        HashSet<string> beforeIds = CollectModelObjectIds(before).ToHashSet(StringComparer.Ordinal);
        return CollectModelObjectIds(after)
            .Where(id => !beforeIds.Contains(id))
            .OrderBy(id => id, StringComparer.Ordinal)
            .ToList();
    }

    private static void CollectModelObjectIds(JsonElement value, HashSet<string> ids, bool insideElementCollection, int depth)
    {
        if (depth > 20) return;
        if (value.ValueKind == JsonValueKind.Object)
        {
            if (insideElementCollection)
            {
                foreach (string key in new[] { "element_id", "object_id", "entity_id", "uuid", "id" })
                    if (value.TryGetProperty(key, out JsonElement id) &&
                        id.ValueKind is JsonValueKind.String or JsonValueKind.Number)
                    {
                        ids.Add(id.ToString());
                        break;
                    }
            }
            foreach (JsonProperty property in value.EnumerateObject())
            {
                bool collection = property.Name is "elements" or "objects" or "entities" or "items" or "components" or "instances" or "views";
                CollectModelObjectIds(property.Value, ids, insideElementCollection || collection, depth + 1);
            }
        }
        else if (value.ValueKind == JsonValueKind.Array)
            foreach (JsonElement item in value.EnumerateArray())
                CollectModelObjectIds(item, ids, insideElementCollection, depth + 1);
    }

    public void ResolveNativeElementIdentity(string nativeObjectId)
    {
        if (!IsConnected)
            throw new InvalidOperationException("BIMCraft is not connected to a live project.");
        if (string.IsNullOrWhiteSpace(nativeObjectId))
            throw new ArgumentException("A BIMCraft native element ID is required.", nameof(nativeObjectId));
        if (!DiscoveredCommands.Contains("select_by_id", StringComparer.Ordinal))
            throw new InvalidOperationException("The live BIMCraft command catalogue does not advertise select_by_id.");
        if (!_mcpTools.ContainsKey("desktop_show") || !_mcpTools.ContainsKey("desktop_context"))
            throw new InvalidOperationException(
                "This BIMCraft desktop MCP version does not expose desktop_show/desktop_context. Update BIMCraft to a desktop-connected MCP build before using native viewport selection.");

        using JsonDocument? snapshot = NativeGeometrySnapshotStore.Read("bimcraft", maxAgeSeconds: 12);
        if (snapshot is null)
            throw new InvalidOperationException("BIMCraft's native geometry snapshot is stale. Refresh the live project before resolving an element.");
        JsonElement root = snapshot.RootElement;
        if (ReadJsonString(root, "document_id") != _activeDocumentId ||
            ReadJsonString(root, "session_id") != _sessionId)
            throw new InvalidOperationException("The selected BIMCraft geometry belongs to a different project or session.");

        bool presentInSnapshot = false;
        if (root.TryGetProperty("objects", out JsonElement objects) && objects.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement item in objects.EnumerateArray())
                if (ReadJsonString(item, "native_object_id") == nativeObjectId)
                {
                    presentInSnapshot = true;
                    break;
                }
        }
        if (!presentInSnapshot)
            throw new InvalidOperationException("The BIMCraft native element ID is no longer present in the current geometry snapshot.");

        // First verify the exact native identity against the active BIMCraft model.
        // select_by_id resolves identity only; desktop_show is the official connected
        // desktop operation that moves the view and changes the real UI selection.
        JsonElement resolvedResult = CallTool("execute", new
        {
            command = "select_by_id",
            @params = new { text = nativeObjectId }
        });
        if (IndicatesFailure(resolvedResult) ||
            !resolvedResult.TryGetProperty("ids", out JsonElement resolvedIds) ||
            resolvedIds.ValueKind != JsonValueKind.Array)
            throw new InvalidOperationException("BIMCraft did not resolve the requested native element ID.");

        bool resolved = resolvedIds.EnumerateArray().Any(item =>
            item.ValueKind == JsonValueKind.String
                ? string.Equals(item.GetString(), nativeObjectId, StringComparison.OrdinalIgnoreCase)
                : item.ValueKind == JsonValueKind.Number &&
                  string.Equals(item.GetRawText(), nativeObjectId, StringComparison.Ordinal));
        if (!resolved)
            throw new InvalidOperationException("BIMCraft select_by_id did not return the exact native element ID from the current snapshot.");

        // This is a desktop-only selection/navigation operation; it changes no model
        // geometry and creates no undo step. BIMCraft itself enforces the user's
        // "Let agents move my view" permission and refuses while the user is drawing.
        JsonElement desktopContext = CallTool("desktop_show", new
        {
            ids = new[] { nativeObjectId },
            select = true,
            margin = 250.0
        });
        if (IndicatesFailure(desktopContext) ||
            !desktopContext.TryGetProperty("selection", out JsonElement selection) ||
            selection.ValueKind != JsonValueKind.Array)
            throw new InvalidOperationException(
                "BIMCraft did not return the desktop selection after desktop_show. Enable File > Settings > Agents > Let agents move my view, then try again.");

        bool selectedInDesktop = selection.EnumerateArray().Any(item =>
            MatchesNativeElementIdentity(item, "id", nativeObjectId) ||
            MatchesNativeElementIdentity(item, "guid", nativeObjectId));
        if (!selectedInDesktop)
            throw new InvalidOperationException(
                "BIMCraft resolved the element but did not report it in the live desktop selection. Check File > Settings > Agents > Let agents move my view and confirm the connected project is visible.");
        if (!desktopContext.TryGetProperty("active_view", out JsonElement activeView) ||
            activeView.ValueKind != JsonValueKind.Object)
            throw new InvalidOperationException(
                "BIMCraft reports the element as selected but did not return an active native view; UI-selection verification is incomplete.");
        if (!string.Equals(ResolveActiveDocumentId(), _activeDocumentId, StringComparison.Ordinal))
            throw new InvalidOperationException("The BIMCraft project changed while native desktop selection was being applied.");

        WriteHeartbeat(true);
    }

    private static bool MatchesNativeElementIdentity(JsonElement element, string propertyName, string expected)
    {
        if (element.ValueKind != JsonValueKind.Object ||
            !element.TryGetProperty(propertyName, out JsonElement value))
            return false;
        if (value.ValueKind == JsonValueKind.String)
            return string.Equals(value.GetString(), expected, StringComparison.OrdinalIgnoreCase);
        if (value.ValueKind == JsonValueKind.Number)
            return string.Equals(value.GetRawText(), expected, StringComparison.Ordinal);
        return false;
    }

    public object CaptureNativeUiCatalog()
    {
        return new
        {
            schema_version = "1.0.0",
            host_id = "bimcraft",
            product = "BIMCraft",
            application_version = _serverVersion,
            protocol_version = _protocol,
            capture_status = "captured_from_live_bimcraft_mcp",
            available = IsConnected,
            read_only = true,
            actions_invoked = false,
            discovery_source = new
            {
                mcp_tools = "live MCP tools/list",
                native_commands = "live BIMCraft list_commands",
                read_only = true,
                actions_invoked = false
            },
            mcp_tools = _mcpTools.Values.Select(item => item.Clone()).ToArray(),
            native_desktop_selection = new
            {
                available = _mcpTools.ContainsKey("desktop_show") && _mcpTools.ContainsKey("desktop_context"),
                operation = "desktop_show",
                verification = "desktop_context.selection plus active_view read-back",
                user_permission = "File > Settings > Agents > Let agents move my view",
                permission_default = "off"
            },
            available_native_tools = BuildLiveNativeTools(),
            document_id = _activeDocumentId,
            session_id = _sessionId,
            native_command_catalog = _nativeCommandCatalog.ValueKind == JsonValueKind.Undefined
                ? JsonSerializer.SerializeToElement(Array.Empty<object>())
                : _nativeCommandCatalog.Clone()
        };
    }


    private static bool TryGeometryPoint(JsonElement node, out double[] point, double planarElevationMm = 0.0)
    {
        point = Array.Empty<double>();
        if (node.ValueKind != JsonValueKind.Array || node.GetArrayLength() is < 2 or > 3)
            return false;
        var values = node.EnumerateArray().Select(value =>
            value.ValueKind == JsonValueKind.Number ? value.GetDouble() : double.NaN).ToArray();
        if (values.Any(value => !double.IsFinite(value))) return false;
        if (values.Length == 2) values = new[] { values[0], values[1], planarElevationMm };
        point = values;
        return true;
    }

    private static bool TryGeometryBounds(JsonElement element, out double[] min, out double[] max, double planarElevationMm = 0.0)
    {
        min = max = Array.Empty<double>();
        foreach (string key in new[] { "bounds", "bounds_mm", "bounding_box", "bbox", "extent", "extents" })
        {
            if (!element.TryGetProperty(key, out JsonElement bounds)) continue;
            if (bounds.ValueKind == JsonValueKind.Array && bounds.GetArrayLength() == 2 &&
                TryGeometryPoint(bounds[0], out double[] arrayMin, planarElevationMm) &&
                TryGeometryPoint(bounds[1], out double[] arrayMax, planarElevationMm))
            {
                min = arrayMin; max = arrayMax; return true;
            }
            if (bounds.ValueKind == JsonValueKind.Object)
            {
                JsonElement minNode = default, maxNode = default;
                double[] objectMin = Array.Empty<double>(), objectMax = Array.Empty<double>();
                bool hasMinNode = bounds.TryGetProperty("min", out minNode) ||
                                  bounds.TryGetProperty("min_mm", out minNode);
                bool hasMaxNode = bounds.TryGetProperty("max", out maxNode) ||
                                  bounds.TryGetProperty("max_mm", out maxNode);
                bool hasMin = hasMinNode && TryGeometryPoint(minNode, out objectMin, planarElevationMm);
                bool hasMax = hasMaxNode && TryGeometryPoint(maxNode, out objectMax, planarElevationMm);
                if (hasMin && hasMax)
                {
                    min = objectMin; max = objectMax; return true;
                }
            }
        }
        return false;
    }

    private static bool TryGeometryPath(JsonElement element, out double[][] points, out bool closed, double planarElevationMm = 0.0)
    {
        points = Array.Empty<double[]>();
        closed = false;
        foreach (string key in new[] { "points", "vertices", "coordinates", "path", "polyline", "outline", "boundary", "axis", "centreline" })
        {
            if (!element.TryGetProperty(key, out JsonElement value) || value.ValueKind != JsonValueKind.Array)
                continue;
            var candidate = new List<double[]>();
            foreach (JsonElement node in value.EnumerateArray())
                if (TryGeometryPoint(node, out double[] point, planarElevationMm)) candidate.Add(point);
            if (candidate.Count >= 2)
            {
                points = candidate.ToArray();
                closed = element.TryGetProperty("closed", out JsonElement closedNode) &&
                    closedNode.ValueKind == JsonValueKind.True;
                return true;
            }
        }

        JsonElement startNode = default, endNode = default;
        double[] start = Array.Empty<double>(), end = Array.Empty<double>();
        bool hasStartNode = element.TryGetProperty("start", out startNode) ||
                            element.TryGetProperty("start_mm", out startNode) ||
                            element.TryGetProperty("from", out startNode);
        bool hasEndNode = element.TryGetProperty("end", out endNode) ||
                          element.TryGetProperty("end_mm", out endNode) ||
                          element.TryGetProperty("to", out endNode);
        bool hasStart = hasStartNode && TryGeometryPoint(startNode, out start, planarElevationMm);
        bool hasEnd = hasEndNode && TryGeometryPoint(endNode, out end, planarElevationMm);
        if (hasStart && hasEnd)
        {
            points = new[] { start, end };
            return true;
        }
        return false;
    }

    private static bool TryBimCraftStairRunAxes(JsonElement element, out double[][][] runs, double planarElevationMm = 0.0)
    {
        runs = Array.Empty<double[][]>();
        if (!element.TryGetProperty("runs", out JsonElement rawRuns) || rawRuns.ValueKind != JsonValueKind.Array)
            return false;

        var parsed = new List<double[][]>();
        foreach (JsonElement run in rawRuns.EnumerateArray())
        {
            if (run.ValueKind != JsonValueKind.Array || run.GetArrayLength() != 2 ||
                !TryGeometryPoint(run[0], out double[] start, planarElevationMm) ||
                !TryGeometryPoint(run[1], out double[] end, planarElevationMm))
                continue;
            if (Math.Abs(start[0] - end[0]) + Math.Abs(start[1] - end[1]) < 1.0)
                continue;
            parsed.Add(new[] { start, end });
        }
        if (parsed.Count == 0) return false;
        runs = parsed.ToArray();
        return true;
    }

    private static string GeometryIdentity(JsonElement element)
    {
        foreach (string key in new[] { "native_object_id", "element_id", "object_id", "id", "guid", "global_id" })
        {
            if (!element.TryGetProperty(key, out JsonElement value)) continue;
            if (value.ValueKind == JsonValueKind.String)
            {
                string text = value.GetString() ?? "";
                if (!string.IsNullOrWhiteSpace(text)) return text;
            }
            if (value.ValueKind == JsonValueKind.Number)
                return value.GetRawText();
        }
        return "";
    }

    private static string GeometryText(JsonElement element, params string[] names)
    {
        foreach (string name in names)
        {
            if (!element.TryGetProperty(name, out JsonElement value)) continue;
            if (value.ValueKind == JsonValueKind.String && !string.IsNullOrWhiteSpace(value.GetString()))
                return value.GetString()!;
            if (value.ValueKind == JsonValueKind.Number || value.ValueKind == JsonValueKind.True ||
                value.ValueKind == JsonValueKind.False)
                return value.GetRawText();
        }
        return "";
    }

    private static bool TryGeometryNumber(JsonElement element, string key, out double value)
    {
        value = 0;
        if (!element.TryGetProperty(key, out JsonElement node) || node.ValueKind != JsonValueKind.Number)
            return false;
        value = node.GetDouble();
        return double.IsFinite(value);
    }

    private static void CollectBimCraftLevelData(
        JsonElement node,
        Dictionary<string, double> elevationsByGuid,
        Dictionary<string, string> namesByGuid,
        int depth = 0)
    {
        if (depth > 24) return;
        if (node.ValueKind == JsonValueKind.Object)
        {
            if (string.Equals(GeometryText(node, "category"), "level", StringComparison.OrdinalIgnoreCase))
            {
                string guid = GeometryText(node, "guid");
                string name = GeometryText(node, "name");
                if (!string.IsNullOrWhiteSpace(guid) && TryGeometryNumber(node, "elevation", out double elevation))
                {
                    elevationsByGuid[guid] = elevation;
                    if (!string.IsNullOrWhiteSpace(name))
                        namesByGuid[guid] = name;
                }
                string nativeId = GeometryIdentity(node);
                if (!string.IsNullOrWhiteSpace(nativeId) && TryGeometryNumber(node, "elevation", out double byIdElevation))
                {
                    elevationsByGuid[nativeId] = byIdElevation;
                    if (!string.IsNullOrWhiteSpace(name))
                        namesByGuid[nativeId] = name;
                }
            }
            foreach (JsonProperty property in node.EnumerateObject())
                if (property.Value.ValueKind is JsonValueKind.Object or JsonValueKind.Array)
                    CollectBimCraftLevelData(property.Value, elevationsByGuid, namesByGuid, depth + 1);
        }
        else if (node.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement child in node.EnumerateArray())
                CollectBimCraftLevelData(child, elevationsByGuid, namesByGuid, depth + 1);
        }
    }

    private static double ResolveBimCraftElementElevation(
        JsonElement element,
        IReadOnlyDictionary<string, double> elevationsByGuid)
    {
        string levelRef = GeometryText(element, "level", "level_id");
        double elevation = !string.IsNullOrWhiteSpace(levelRef) &&
            elevationsByGuid.TryGetValue(levelRef, out double mapped) ? mapped : 0.0;
        string category = GeometryText(element, "category");
        string offsetField = category == "wall" ? "base_offset" :
            category is "door" or "window" ? "sill" : "offset";
        if (TryGeometryNumber(element, offsetField, out double offset))
            elevation += offset;
        return elevation;
    }

    private static string ResolveBimCraftLevelName(
        JsonElement element,
        IReadOnlyDictionary<string, string> namesByGuid)
    {
        string levelRef = GeometryText(element, "level", "level_id");
        return !string.IsNullOrWhiteSpace(levelRef) && namesByGuid.TryGetValue(levelRef, out string? name)
            ? name : levelRef;
    }



    private static bool TryReadBimCraftNativeRoomAreaM2(
        JsonElement room, out double areaM2, out string measurementField)
    {
        areaM2 = 0;
        measurementField = string.Empty;
        foreach (string key in new[] { "native_net_area_m2", "net_area_m2", "area_m2" })
        {
            if (TryGeometryNumber(room, key, out double explicitM2) && explicitM2 > 0)
            {
                areaM2 = explicitM2;
                measurementField = key;
                return true;
            }
        }
        if (!TryGeometryNumber(room, "area", out double area) || area <= 0)
            return false;
        string units = GeometryText(room, "area_units", "area_unit", "units")
            .Trim().Replace("²", "2").Replace(" ", "").ToLowerInvariant();
        if (units is "m2" or "sqm" or "squaremetres" or "squaremeters")
        {
            areaM2 = area;
            measurementField = "area[" + units + "]";
            return true;
        }
        if (units is "mm2" or "squaremillimetres" or "squaremillimeters")
        {
            areaM2 = area / 1_000_000.0;
            measurementField = "area[" + units + "]";
            return true;
        }
        return false;
    }

    private static Dictionary<string, object?> CollectBimCraftRoomAreaMeasurements(
        JsonElement queryResult, JsonElement plan)
    {
        var expected = new Dictionary<string, double>(StringComparer.OrdinalIgnoreCase);
        foreach (JsonElement room in plan.GetProperty("rooms").EnumerateArray())
        {
            string id = room.GetProperty("id").GetString() ?? "";
            JsonElement rect = room.GetProperty("rect");
            double allocated = rect.GetProperty("width_mm").GetDouble()
                * rect.GetProperty("depth_mm").GetDouble() / 1_000_000.0;
            if (string.IsNullOrWhiteSpace(id) || allocated <= 0 || !expected.TryAdd(id, allocated))
                throw new InvalidDataException("BIMCraft floor plan contains duplicate room IDs or invalid allocated room areas.");
        }
        var nativeByRoom = new Dictionary<string, JsonElement>(StringComparer.OrdinalIgnoreCase);
        void Visit(JsonElement node, int depth)
        {
            if (depth > 24) return;
            if (node.ValueKind == JsonValueKind.Object)
            {
                string category = GeometryText(node, "category", "kind", "type");
                if (string.Equals(category, "room", StringComparison.OrdinalIgnoreCase))
                {
                    string number = GeometryText(node, "number", "room_number", "mark");
                    if (!string.IsNullOrWhiteSpace(number) && expected.ContainsKey(number))
                    {
                        if (!nativeByRoom.TryAdd(number, node.Clone()))
                            throw new InvalidDataException("BIMCraft query_elements returned duplicate room number '" + number + "'.");
                    }
                }
                foreach (JsonProperty property in node.EnumerateObject())
                    if (property.Value.ValueKind is JsonValueKind.Object or JsonValueKind.Array)
                        Visit(property.Value, depth + 1);
            }
            else if (node.ValueKind == JsonValueKind.Array)
                foreach (JsonElement child in node.EnumerateArray()) Visit(child, depth + 1);
        }
        Visit(queryResult, 0);

        var receipts = new List<object>();
        var nativeAreas = new Dictionary<string, double>(StringComparer.OrdinalIgnoreCase);
        var allocatedAreas = new Dictionary<string, double>(StringComparer.OrdinalIgnoreCase);
        foreach (var item in expected)
        {
            string roomId = item.Key;
            allocatedAreas[roomId] = Math.Round(item.Value, 4);
            if (!nativeByRoom.TryGetValue(roomId, out JsonElement nativeRoom))
            {
                receipts.Add(new {
                    host_id="bimcraft", room_id=roomId, native_element_id=(string?)null,
                    native_boundary_references=Array.Empty<string>(),
                    allocated_rectangle_area_m2=Math.Round(item.Value, 4),
                    native_net_area_m2=(double?)null, native_net_area_status="pending_host_geometry_readback",
                    measurement_basis="BIMCraft query_elements native room number/area readback",
                    measurement_limitation="No matching native room element was returned by query_elements."
                });
                continue;
            }
            string nativeId = GeometryIdentity(nativeRoom);
            if (TryReadBimCraftNativeRoomAreaM2(nativeRoom, out double nativeArea, out string field))
            {
                nativeAreas[roomId] = Math.Round(nativeArea, 4);
                receipts.Add(new {
                    host_id="bimcraft", room_id=roomId, native_element_id=nativeId,
                    native_boundary_references=new[] { nativeId },
                    allocated_rectangle_area_m2=Math.Round(item.Value, 4),
                    native_net_area_m2=Math.Round(nativeArea, 4), native_net_area_status="verified_from_native_host",
                    measurement_basis="BIMCraft query_elements explicit square-unit native room area",
                    measurement_field=field
                });
            }
            else
            {
                receipts.Add(new {
                    host_id="bimcraft", room_id=roomId,
                    native_element_id=string.IsNullOrWhiteSpace(nativeId) ? null : nativeId,
                    native_boundary_references=Array.Empty<string>(),
                    allocated_rectangle_area_m2=Math.Round(item.Value, 4),
                    native_net_area_m2=(double?)null, native_net_area_status="pending_host_geometry_readback",
                    measurement_basis="BIMCraft query_elements native room readback",
                    measurement_limitation="The live room record exposes no area value with recognized explicit square units."
                });
            }
        }
        int measured = nativeAreas.Count;
        return new Dictionary<string, object?> {
            ["host_id"]="bimcraft", ["expected_room_count"]=expected.Count,
            ["measured_room_count"]=measured, ["pending_room_count"]=expected.Count-measured,
            ["status"]=measured==expected.Count ? "complete" : "pending_native_room_area_readback",
            ["allocated_room_areas_m2"]=allocatedAreas, ["native_net_room_areas_m2"]=nativeAreas,
            ["room_area_measurements"]=receipts
        };
    }

    private static void CollectBimCraftGeometry(
        JsonElement node,
        List<object> records,
        List<double[]> boundsMin,
        List<double[]> boundsMax,
        IReadOnlyDictionary<string, double> elevationsByGuid,
        IReadOnlyDictionary<string, string> namesByGuid,
        int depth = 0)
    {
        if (depth > 24 || records.Count >= 250000) return;
        if (node.ValueKind == JsonValueKind.Object)
        {
            string nativeId = GeometryIdentity(node);
            double planarElevationMm = ResolveBimCraftElementElevation(node, elevationsByGuid);
            string levelName = ResolveBimCraftLevelName(node, namesByGuid);
            if (!string.IsNullOrWhiteSpace(nativeId) &&
                (node.TryGetProperty("category", out _) || node.TryGetProperty("kind", out _) ||
                 node.TryGetProperty("type", out _) || node.TryGetProperty("start", out _) ||
                 node.TryGetProperty("boundary", out _) || node.TryGetProperty("axis", out _) ||
                 node.TryGetProperty("outline", out _) || node.TryGetProperty("at", out _) ||
                 node.TryGetProperty("bounds", out _) || node.TryGetProperty("bounds_mm", out _) ||
                 node.TryGetProperty("geometry", out _)))
            {
                JsonElement geometrySource = node.TryGetProperty("geometry", out JsonElement nestedGeometry) &&
                    nestedGeometry.ValueKind == JsonValueKind.Object ? nestedGeometry : node;
                object? geometry = null;
                string nativeCategory = GeometryText(node, "category");
                if (string.Equals(nativeCategory, "room", StringComparison.OrdinalIgnoreCase) &&
                    node.TryGetProperty("point", out JsonElement roomPointNode) &&
                    TryGeometryPoint(roomPointNode, out double[] roomPoint, planarElevationMm))
                {
                    geometry = new { type = "point", point = roomPoint, marker_kind = "room_location_point" };
                }
                else if (string.Equals(nativeCategory, "stair", StringComparison.OrdinalIgnoreCase) &&
                    TryBimCraftStairRunAxes(geometrySource, out double[][][] nativeStairRuns, planarElevationMm))
                {
                    int runIndex = 0;
                    foreach (double[][] runAxis in nativeStairRuns)
                    {
                        records.Add(new
                        {
                            native_object_id = nativeId,
                            native_type = "stair_run_axis",
                            label = GeometryText(node, "name", "mark") + " run " + (++runIndex).ToString(CultureInfo.InvariantCulture),
                            category = "stair_run_axis",
                            layer_or_level = levelName,
                            visible = true,
                            bounds = (object?)null,
                            fragment_index = runIndex,
                            geometry = new { type = "polyline", closed = false, points = runAxis }
                        });
                    }
                }
                else if (TryGeometryPath(geometrySource, out double[][] points, out bool closed, planarElevationMm))
                {
                    geometry = new { type = "polyline", closed, points };
                }
                else if (TryGeometryBounds(geometrySource, out double[] min, out double[] max, planarElevationMm))
                {
                    geometry = new { type = "bounds", min, max };
                }
                else if ((GeometryText(node, "category") is "door" or "window") &&
                    node.TryGetProperty("at", out JsonElement insertionNode) &&
                    TryGeometryPoint(insertionNode, out double[] insertionPoint, planarElevationMm))
                {
                    // BIMCraft exposes a real insertion coordinate for openings, not their full wall-hosted solid.
                    // Keep it as a point marker; never fabricate a door/window rectangle from width and height alone.
                    geometry = new { type = "point", point = insertionPoint, marker_kind = "native_insertion_point" };
                }
                else if (TryGeometryBounds(node, out min, out max, planarElevationMm))
                {
                    geometry = new { type = "bounds", min, max };
                }

                if (geometry is not null)
                {
                    object? objectBounds = TryGeometryBounds(node, out double[] objMin, out double[] objMax)
                        ? new { min = objMin, max = objMax } : null;
                    if (objectBounds is not null)
                    {
                        boundsMin.Add(objMin);
                        boundsMax.Add(objMax);
                    }
                    records.Add(new
                    {
                        native_object_id = nativeId,
                        native_type = GeometryText(node, "native_type", "category", "type", "kind"),
                        label = GeometryText(node, "label", "name", "mark", "tag"),
                        category = GeometryText(node, "category", "kind", "type"),
                        layer_or_level = levelName,
                        visible = !node.TryGetProperty("visible", out JsonElement visibleNode) ||
                            visibleNode.ValueKind != JsonValueKind.False,
                        bounds = objectBounds,
                        geometry
                    });
                    // Floor.boundary and Floor.openings are exact native BIMCraft rings.
                    // Publish every hole as a separate fragment under the same native floor ID.
                    foreach (string ringKey in new[] { "openings", "courtyards" })
                    {
                        if (!node.TryGetProperty(ringKey, out JsonElement openings) ||
                            openings.ValueKind != JsonValueKind.Array)
                            continue;
                        int openingIndex = 0;
                        foreach (JsonElement ring in openings.EnumerateArray())
                        {
                            var ringPoints = new List<double[]>();
                            if (ring.ValueKind == JsonValueKind.Array)
                            {
                                foreach (JsonElement rawPoint in ring.EnumerateArray())
                                    if (TryGeometryPoint(rawPoint, out double[] ringPoint, planarElevationMm))
                                        ringPoints.Add(ringPoint);
                            }
                            if (ringPoints.Count >= 3)
                            {
                                records.Add(new
                                {
                                    native_object_id = nativeId,
                                    native_type = "floor_opening",
                                    label = GeometryText(node, "name", "mark") + " opening",
                                    category = "floor_opening",
                                    layer_or_level = levelName,
                                    visible = true,
                                    bounds = (object?)null,
                                    fragment_index = ++openingIndex,
                                    geometry = new { type = "polyline", closed = true, points = ringPoints.ToArray() }
                                });
                            }
                        }
                    }
                }
            }
            foreach (JsonProperty property in node.EnumerateObject())
            {
                if (property.Value.ValueKind is JsonValueKind.Object or JsonValueKind.Array)
                    CollectBimCraftGeometry(property.Value, records, boundsMin, boundsMax, elevationsByGuid, namesByGuid, depth + 1);
            }
        }
        else if (node.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement child in node.EnumerateArray())
                CollectBimCraftGeometry(child, records, boundsMin, boundsMax, elevationsByGuid, namesByGuid, depth + 1);
        }
    }

    private void CaptureBimCraftGeometrySnapshot()
    {
        if (!IsConnected || !string.Equals(ResolveActiveDocumentId(), _activeDocumentId, StringComparison.Ordinal))
        {
            NativeGeometrySnapshotStore.Clear("bimcraft");
            return;
        }
        if (DateTime.UtcNow - _lastGeometrySnapshotUtc < TimeSpan.FromSeconds(3))
            return;
        _lastGeometrySnapshotUtc = DateTime.UtcNow;

        JsonElement query = CallTool("query_elements", new { });
        var elevationsByGuid = new Dictionary<string, double>(StringComparer.OrdinalIgnoreCase);
        var namesByGuid = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        CollectBimCraftLevelData(query, elevationsByGuid, namesByGuid);
        var records = new List<object>();
        var boundsMin = new List<double[]>();
        var boundsMax = new List<double[]>();
        CollectBimCraftGeometry(query, records, boundsMin, boundsMax, elevationsByGuid, namesByGuid);

        object? bounds = null;
        if (boundsMin.Count > 0)
        {
            double[] min = new[]
            {
                boundsMin.Min(point => point[0]),
                boundsMin.Min(point => point[1]),
                boundsMin.Min(point => point[2])
            };
            double[] max = new[]
            {
                boundsMax.Max(point => point[0]),
                boundsMax.Max(point => point[1]),
                boundsMax.Max(point => point[2])
            };
            bounds = new { min, max };
        }

        NativeGeometrySnapshotStore.Write(
            "bimcraft", _serverVersion, _sessionId, _activeDocumentId,
            1.0, "project_internal", records.ToArray(), bounds);
    }

    private void WriteHeartbeat(bool connected)
    {
        if (connected && IsConnected)
            _activeDocumentId = ResolveActiveDocumentId();
        HostHandoffStore.WriteConnectorStatus(
            "bimcraft", "BIMCraft", _serverVersion, "bimcraft-local-mcp", AdapterVersion,
            connected, connected ? CaptureNativeUiCatalog() : null,
            availableNativeTools: connected ? BuildLiveNativeTools() : null,
            documentId: connected ? _activeDocumentId : string.Empty,
            sessionId: connected ? _sessionId : null);
        if (connected)
        {
            try { CaptureBimCraftGeometrySnapshot(); }
            catch { /* BIMCraft query failure only makes the snapshot age out; never synthesize geometry. */ }
        }
        else
        {
            NativeGeometrySnapshotStore.Clear("bimcraft");
            _lastGeometrySnapshotUtc = DateTime.MinValue;
        }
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
