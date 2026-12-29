using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using NextAI.DotNetWorkspace;

namespace NextAI.McpServer;

internal static class Program
{
    private static readonly string[] Hosts = { "autocad", "revit", "freecad", "bimcraft" };
    private static readonly string[] ProtocolVersions = { "2025-11-25", "2025-06-18", "2025-03-26" };
    private const string ServerName = "nextai-local-workspace";
    private const string ServerVersion = "0.1.0";
    private const int MaximumMessageCharacters = 1_000_000;
    private const int MaximumArgumentCharacters = 64 * 1024;
    private static readonly JsonDocument EmptyObject = JsonDocument.Parse("{}");

    private static string LocalNextAiRoot
    {
        get
        {
            string root = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (string.IsNullOrWhiteSpace(root))
                root = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
                    "AppData", "Local");
            return Path.Combine(root, "NextAI");
        }
    }

    private static string McpRoot => Path.Combine(LocalNextAiRoot, "mcp");
    private static string PendingDirectory => Path.Combine(McpRoot, "pending");
    private static string ProcessingDirectory => Path.Combine(McpRoot, "processing");
    private static string ResultsDirectory => Path.Combine(McpRoot, "results");

    [STAThread]
    private static int Main()
    {
        // MCP stdio is the entire transport. stdout is reserved for JSON-RPC;
        // diagnostics must never be written to it.
        try
        {
            Console.InputEncoding = new UTF8Encoding(false);
            Console.OutputEncoding = new UTF8Encoding(false);
            string? line;
            while ((line = Console.ReadLine()) is not null)
            {
                if (line.Length > MaximumMessageCharacters)
                {
                    WriteResponse(new
                    {
                        jsonrpc = "2.0",
                        id = (object?)null,
                        error = new { code = -32700, message = "MCP request exceeds the 1 MB message limit." }
                    });
                    continue;
                }

                object? response;
                try
                {
                    using JsonDocument message = JsonDocument.Parse(line);
                    response = HandleMessage(message.RootElement);
                }
                catch (JsonException)
                {
                    response = new
                    {
                        jsonrpc = "2.0",
                        id = (object?)null,
                        error = new { code = -32700, message = "Parse error." }
                    };
                }
                catch (Exception ex)
                {
                    response = new
                    {
                        jsonrpc = "2.0",
                        id = (object?)null,
                        error = new { code = -32603, message = ex.GetBaseException().Message }
                    };
                }

                if (response is not null) WriteResponse(response);
            }
            return 0;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine("NextAI local MCP stopped: " + ex.GetBaseException().Message);
            return 1;
        }
    }

    private static void WriteResponse(object response)
    {
        Console.Out.WriteLine(JsonSerializer.Serialize(response));
        Console.Out.Flush();
    }

    private static object? HandleMessage(JsonElement message)
    {
        if (message.ValueKind != JsonValueKind.Object)
            return RpcError(null, -32600, "Invalid JSON-RPC message.");

        JsonElement idElement = message.TryGetProperty("id", out JsonElement id) ? id.Clone() : default;
        object? requestId = idElement.ValueKind == JsonValueKind.Undefined ? null : idElement;
        string method = GetString(message, "method");
        JsonElement parameters = message.TryGetProperty("params", out JsonElement p) &&
            p.ValueKind == JsonValueKind.Object ? p : default;

        if (method == "notifications/initialized") return null;
        if (method.StartsWith("notifications/", StringComparison.Ordinal)) return null;

        if (method == "initialize")
        {
            string requested = GetString(parameters, "protocolVersion");
            string protocol = ProtocolVersions.Contains(requested, StringComparer.Ordinal)
                ? requested
                : ProtocolVersions[0];
            return RpcResult(requestId, new
            {
                protocolVersion = protocol,
                capabilities = new { tools = new { listChanged = false } },
                serverInfo = new { name = ServerName, version = ServerVersion },
                instructions =
                    "NextAI is a local-first Windows CAD/BIM operator. Use exact live host tools only. " +
                    "Native writes require explicit approval in the local NextAI Desktop application."
            });
        }

        if (method == "ping") return RpcResult(requestId, new Dictionary<string, object>());
        if (method == "tools/list")
            return RpcResult(requestId, new { tools = BuildMcpToolList() });

        if (method == "tools/call")
        {
            string name = GetString(parameters, "name");
            JsonElement arguments = parameters.TryGetProperty("arguments", out JsonElement args) &&
                args.ValueKind == JsonValueKind.Object
                    ? args
                    : EmptyObject.RootElement;
            try
            {
                object value = CallTool(name, arguments);
                return RpcResult(requestId, ToolResult(value, false));
            }
            catch (Exception ex)
            {
                return RpcResult(requestId, ToolResult(new
                {
                    error = ex.GetBaseException().GetType().Name,
                    message = ex.GetBaseException().Message
                }, true));
            }
        }

        return RpcError(requestId, -32601, "Method not found: " + method);
    }

    private static object RpcResult(object? id, object result) =>
        new { jsonrpc = "2.0", id, result };

    private static object RpcError(object? id, int code, string message) =>
        new { jsonrpc = "2.0", id, error = new { code, message } };

    private static object ToolResult(object value, bool isError)
    {
        string text = JsonSerializer.Serialize(value, new JsonSerializerOptions { WriteIndented = true });
        return new
        {
            content = new[] { new { type = "text", text } },
            structuredContent = value,
            isError
        };
    }

    private static object[] ToolDefinitions()
    {
        object hostSchema = new
        {
            type = "string",
            @enum = Hosts
        };
        return new object[]
        {
            new
            {
                name = "nextai.workspace_status",
                title = "Inspect NextAI workspace",
                description = "Read recent local connector status for AutoCAD, Revit, FreeCAD and BIMCraft.",
                inputSchema = new { type = "object", properties = new Dictionary<string, object>(), additionalProperties = false },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.list_native_tools",
                title = "List live native CAD/BIM tools",
                description = "Return exact typed tools, input schemas and schema hashes published by one connected native host. No toolbar-name inference.",
                inputSchema = new
                {
                    type = "object",
                    properties = new { host = hostSchema },
                    required = new[] { "host" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.floor_plan_contract",
                title = "Get the NextAI floor-plan drawing contract",
                description = "Read the host-neutral floor-plan format before planning. Coordinates are millimetres from the lower-left envelope origin. The native host remains responsible for final schema and geometry validation.",
                inputSchema = new { type = "object", properties = new Dictionary<string, object>(), additionalProperties = false },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.building_model_contract",
                title = "Get the complete multi-storey building intent contract",
                description =
                    "Return the host-independent architectural and MEP design-intent contract for one coordinated building. " +
                    "It covers multiple levels, room geometry and adjacency, wall and opening schedules, voids, floor plates, " +
                    "vertical circulation (including dog-leg and open-well half-turn stairs), explicit dimensions, 3D intent, " +
                    "MEP discipline requests, jurisdiction and unknown/assumed/confirmed values. This is a planning contract, " +
                    "not a claim that every host already implements every operation. Check the live native capability catalogue " +
                    "and use only the exact typed host tools exposed by tools/list. Ask for missing critical dimensions instead of guessing.",
                inputSchema = new { type = "object", properties = new Dictionary<string, object>(), additionalProperties = false },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.native_capability_catalog",
                title = "Get the grouped four-host native capability catalogue",
                description = "Return live, hash-verified typed capabilities for every connected AutoCAD, Revit, FreeCAD and BIMCraft host, grouped by drawing concept with search keywords. Optionally filter to one host. Only these exact IDs and schemas may be invoked.",
                inputSchema = new
                {
                    type = "object",
                    properties = new { host = hostSchema },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.request_floor_plan",
                title = "Submit a complete native floor plan for local approval",
                description =
                    "Submit a complete single-storey floor plan to the exact live create_floor_plan tool on AutoCAD, Revit or FreeCAD. " +
                    "Use nextai.floor_plan_contract, then inspect nextai.list_native_tools and copy that host's exact tool schema hash. " +
                    "BIMCraft currently exposes its own live bimcraft.execute command/params contract; use nextai.request_native_action with that exact schema instead. " +
                    "The plan is preflight-validated for units, envelope, wall dimensions, room identities, bounds and overlaps before a local proposal is created. " +
                    "NextAI Desktop must show the whole proposal and the Windows user must approve it. This tool does not itself edit the model.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        host = hostSchema,
                        tool_id = new { type = "string", minLength = 1, maxLength = 240 },
                        schema_hash = new { type = "string", pattern = "^[a-fA-F0-9]{64}$" },
                        floor_plan_json = new { type = "string", minLength = 2, maxLength = 65536 },
                        action_summary = new { type = "string", minLength = 1, maxLength = 800 }
                    },
                    required = new[] { "host", "tool_id", "schema_hash", "floor_plan_json", "action_summary" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = false, destructiveHint = false, idempotentHint = false, openWorldHint = false }
            },
            new
            {
                name = "nextai.request_native_action",
                title = "Request a native action for local approval",
                description =
                    "Propose one typed operation against the active host. The proposal is written to a local queue. " +
                    "NextAI Desktop must display it and the Windows user must explicitly approve it before the native host receives it. " +
                    "This tool does not itself edit the model.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        host = hostSchema,
                        tool_id = new { type = "string", minLength = 1, maxLength = 240 },
                        schema_hash = new { type = "string", pattern = "^[a-fA-F0-9]{64}$" },
                        arguments = new { type = "object" },
                        action_summary = new { type = "string", minLength = 1, maxLength = 800 }
                    },
                    required = new[] { "host", "tool_id", "schema_hash", "arguments", "action_summary" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = false, destructiveHint = false, idempotentHint = false, openWorldHint = false }
            },
            new
            {
                name = "nextai.action_status",
                title = "Check proposed native action",
                description = "Check local approval and native execution status for an MCP action proposal.",
                inputSchema = new
                {
                    type = "object",
                    properties = new { request_id = new { type = "string", pattern = "^[a-fA-F0-9]{32}$" } },
                    required = new[] { "request_id" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.recent_native_receipts",
                title = "Read recent native execution receipts",
                description = "Read a bounded set of recent receipts returned by the selected native host. Queued proposals are not receipts.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        host = hostSchema,
                        limit = new { type = "integer", minimum = 1, maximum = 20 }
                    },
                    required = new[] { "host" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            }
        };
    }

    private static object CallTool(string name, JsonElement arguments)
    {
        return name switch
        {
            "nextai.workspace_status" => WorkspaceStatus(),
            "nextai.list_native_tools" => ListNativeTools(RequiredHost(arguments)),
            "nextai.floor_plan_contract" => FloorPlanContract(),
            "nextai.building_model_contract" => BuildingModelContract(),
            "nextai.native_capability_catalog" => NativeCapabilityCatalog(arguments),
            "nextai.request_floor_plan" => RequestFloorPlan(arguments),

            "nextai.request_native_action" => RequestNativeAction(arguments),
            "nextai.action_status" => ActionStatus(GetRequiredString(arguments, "request_id")),
            "nextai.recent_native_receipts" => RecentNativeReceipts(
                RequiredHost(arguments),
                GetInt(arguments, "limit", 10)),
            _ => CallDiscoveredNativeTool(name, arguments)
        };
    }

    private sealed record NativeToolInfo(
        string HostId,
        string ApplicationVersion,
        string ToolId,
        string Description,
        string SchemaHash,
        bool ReadOnly,
        JsonElement Schema);

    private static object[] BuildMcpToolList()
    {
        var result = new List<object>(ToolDefinitions());
        // Native IDs are namespaced by host (autocad.*, revit.*, freecad.*, bimcraft.*),
        // so they cannot collide with the fixed nextai.* management tools.
        var names = new HashSet<string>(StringComparer.Ordinal);

        foreach (NativeToolInfo tool in ReadLiveNativeTools())
        {
            if (!names.Add(tool.ToolId)) continue;
            string category = CapabilityCategory(tool.ToolId, tool.Description, tool.ReadOnly);
            string[] keywords = CapabilityKeywords(tool.ToolId, tool.Description);
            result.Add(new
            {
                name = tool.ToolId,
                title = tool.ToolId,
                description =
                    $"LIVE NATIVE TOOL | Host: {tool.HostId} | Application version: {tool.ApplicationVersion} | " +
                    $"Concept: {category} | Search keywords: {string.Join(", ", keywords)} | " +
                    $"{tool.Description} | The input schema is the exact schema published by the connected host. " +
                    "Calling this tool creates a local NextAI approval proposal; it does not execute CAD/BIM changes until a Windows user approves it.",
                inputSchema = tool.Schema,
                annotations = new
                {
                    readOnlyHint = tool.ReadOnly,
                    destructiveHint = !tool.ReadOnly,
                    idempotentHint = tool.ReadOnly,
                    openWorldHint = false
                }
            });
        }
        return result.ToArray();
    }

    private static List<NativeToolInfo> ReadLiveNativeTools(string? onlyHost = null)
    {
        var discovered = new List<NativeToolInfo>();
        IEnumerable<string> hosts = onlyHost is null ? Hosts : new[] { onlyHost };
        foreach (string host in hosts)
        {
            using JsonDocument? status = HostHandoffStore.ReadConnectorStatus(host, maxAgeSeconds: 30);
            if (status is null) continue;
            JsonElement root = status.RootElement;
            if (!root.TryGetProperty("available_native_tools", out JsonElement tools) ||
                tools.ValueKind != JsonValueKind.Array) continue;

            string version = GetString(root, "application_version");
            foreach (JsonElement tool in tools.EnumerateArray())
            {
                string toolId = GetString(tool, "tool_id");
                if (string.IsNullOrWhiteSpace(toolId) ||
                    toolId.Length > 128 ||
                    !toolId.StartsWith(host + ".", StringComparison.Ordinal) ||
                    !string.Equals(GetString(tool, "host"), host, StringComparison.Ordinal) ||
                    !tool.TryGetProperty("schema", out JsonElement schema) ||
                    schema.ValueKind != JsonValueKind.Object) continue;

                string schemaHash = GetString(tool, "schema_sha256");
                string actualHash = HostHandoffStore.ComputeSchemaHash(schema);
                if (!Regex.IsMatch(schemaHash, "^[a-fA-F0-9]{64}$", RegexOptions.CultureInvariant) ||
                    !string.Equals(schemaHash, actualHash, StringComparison.OrdinalIgnoreCase)) continue;

                discovered.Add(new NativeToolInfo(
                    host,
                    version,
                    toolId,
                    GetString(tool, "description"),
                    schemaHash.ToLowerInvariant(),
                    GetBool(tool, "read_only"),
                    schema.Clone()));
            }
        }
        return discovered
            .GroupBy(item => item.ToolId, StringComparer.Ordinal)
            .Select(group => group.First())
            .OrderBy(item => item.HostId, StringComparer.Ordinal)
            .ThenBy(item => item.ToolId, StringComparer.Ordinal)
            .ToList();
    }

    private static string CapabilityCategory(string toolId, string description, bool readOnly)
    {
        string value = (toolId + " " + description).ToLowerInvariant();
        static bool Has(string text, params string[] terms) => terms.Any(term => text.Contains(term, StringComparison.Ordinal));
        if (Has(value, "duct", "pipe", "cable", "conduit", "hvac", "plumbing", "electrical", "sprinkler", "mep"))
            return "MEP and building services";
        if (Has(value, "solid", "boolean", "pad", "pocket", "revolve", "extrude", "cylinder", "mechanical", "fillet", "chamfer"))
            return "3D solids and mechanical";
        if (Has(value, "wall", "floor", "room", "door", "window", "stair", "roof", "level", "family", "bim", "grid", "opening", "slab"))
            return "Architecture and BIM";
        if (Has(value, "dimension", "annotation", "text", "tag", "label", "sheet", "section", "elevation"))
            return "Dimensions, annotation and sheets";
        if (Has(value, "constraint", "sketch", "coincident", "horizontal", "vertical", "tangent"))
            return "Sketches and constraints";
        if (Has(value, "line", "polyline", "arc", "circle", "rectangle", "spline", "curve", "polygon", "draw"))
            return "2D drafting and drawing";
        if (Has(value, "trim", "offset", "extend", "move", "copy", "rotate", "mirror", "delete", "erase", "undo", "modify"))
            return "Modify and edit geometry";
        if (Has(value, "view", "camera", "zoom", "orbit", "render", "sectionbox"))
            return "Views and inspection";
        if (Has(value, "save", "open", "export", "import", "project", "file"))
            return "Projects and files";
        return readOnly ? "Inspect and analyse workspace" : "Other native operation";
    }

    private static string[] CapabilityKeywords(string toolId, string description)
    {
        string value = (toolId + " " + description).ToLowerInvariant();
        string[] tokens = {
            "line", "polyline", "arc", "circle", "rectangle", "sketch", "constraint",
            "trim", "offset", "extend", "move", "copy", "rotate", "mirror", "undo",
            "dimension", "annotation", "sheet", "wall", "floor", "room", "door",
            "window", "stair", "roof", "level", "void", "solid", "mechanical",
            "duct", "pipe", "cable", "conduit", "electrical", "plumbing", "hvac",
            "view", "section", "elevation", "save", "export", "inspect"
        };
        return tokens.Where(token => value.Contains(token, StringComparison.Ordinal))
            .Distinct(StringComparer.Ordinal)
            .ToArray();
    }

    private static object NativeCapabilityCatalog(JsonElement arguments)
    {
        string host = GetString(arguments, "host").Trim().ToLowerInvariant();
        if (host.Length > 0 && !Hosts.Contains(host, StringComparer.Ordinal))
            throw new ArgumentException("host must be AutoCAD, Revit, FreeCAD or BIMCraft.");
        List<NativeToolInfo> tools = ReadLiveNativeTools(host.Length == 0 ? null : host);
        var groups = tools
            .GroupBy(tool => CapabilityCategory(tool.ToolId, tool.Description, tool.ReadOnly), StringComparer.Ordinal)
            .OrderBy(group => group.Key, StringComparer.Ordinal)
            .Select(group => new
            {
                category = group.Key,
                tool_count = group.Count(),
                tools = group.Select(tool => new
                {
                    host = tool.HostId,
                    application_version = tool.ApplicationVersion,
                    tool_id = tool.ToolId,
                    description = tool.Description,
                    keywords = CapabilityKeywords(tool.ToolId, tool.Description),
                    read_only = tool.ReadOnly,
                    schema_sha256 = tool.SchemaHash,
                    input_schema = tool.Schema
                }).ToArray()
            }).ToArray();
        return new
        {
            schema_version = "nextai.native-capability-catalog.v1",
            live_only = true,
            approval_boundary = "NextAI Desktop local Windows approval",
            total_tool_count = tools.Count,
            connected_hosts = tools.Select(tool => tool.HostId).Distinct(StringComparer.Ordinal).ToArray(),
            groups
        };
    }

    private static object CallDiscoveredNativeTool(string toolId, JsonElement arguments)
    {
        string? host = Hosts.FirstOrDefault(candidate =>
            toolId.StartsWith(candidate + ".", StringComparison.Ordinal));
        if (host is null)
            throw new KeyNotFoundException("Unknown NextAI MCP tool: " + toolId);
        if (arguments.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("Native tool arguments must be a JSON object.");

        NativeToolInfo? selected = ReadLiveNativeTools(host)
            .FirstOrDefault(tool => string.Equals(tool.ToolId, toolId, StringComparison.Ordinal));
        if (selected is null)
            throw new InvalidOperationException(
                $"Native tool '{toolId}' is not currently advertised by a connected {host} host. Reconnect the host and refresh MCP tools.");

        using JsonDocument wrapper = JsonDocument.Parse(JsonSerializer.Serialize(new
        {
            host,
            tool_id = selected.ToolId,
            schema_hash = selected.SchemaHash,
            action_summary = $"External reasoning requested {selected.ToolId}. Review the active document and the full parameter set in the local approval dialog.",
            arguments = arguments.Clone()
        }));
        return RequestNativeAction(wrapper.RootElement);
    }

    private static object BuildingModelContract() => new
    {
        schema_version = "nextai.building-model-intent.v1",
        units = "mm",
        coordinate_system = new
        {
            origin = "lower_left_of_building_footprint",
            x_axis = "east_or_project_right",
            y_axis = "north_or_project_up",
            z_axis = "vertical_from_ground_level_datum"
        },
        required_top_level_fields = new[]
        {
            "building", "levels", "vertical_circulation", "roof", "engineering", "uncertainty_register"
        },
        building = new
        {
            required = new[] { "name", "footprint.width_mm", "footprint.depth_mm" },
            optional = new[] { "plot", "setbacks", "orientation", "site_constraints" }
        },
        levels = new
        {
            description = "One ordered record per storey; every level has its own independently defined floor plan.",
            required = new[] { "id", "name", "elevation_mm", "floor_to_floor_height_mm", "clear_ceiling_height_mm", "slab_thickness_mm", "floor_plan" },
            floor_plan = new
            {
                required = new[] { "schema_version=1.0.0", "units=mm", "envelope", "wall_height_mm", "wall_thickness_mm", "rooms" },
                room = new
                {
                    required = new[] { "id", "name", "rect.x_mm", "rect.y_mm", "rect.width_mm", "rect.depth_mm" },
                    optional = new[] { "space_type", "target_area_m2", "min_area_m2", "max_area_m2", "adjacent_to", "ensuite_for_room_id", "is_entry", "grid_ref" },
                    geometry = "rectangular or resolved from explicitly labelled grid axes; do not silently approximate unsupported polygons"
                },
                wall_geometry = "Derived from the exterior envelope and shared room boundaries. No duplicate coincident partition walls.",
                openings = new
                {
                    kinds = new[] { "door", "window" },
                    required = new[] { "id", "kind", "room_id", "wall", "offset_mm", "width_mm", "height_mm", "sill_height_mm" },
                    wall_values = new[] { "north", "south", "east", "west" },
                    note = "Openings are explicit wall-hosted records; do not draw a gap without a matching door/window schedule."
                },
                voids = new
                {
                    description = "Open-to-below areas and stair openings are slab voids, not rooms.",
                    required = new[] { "id", "rect" }
                }
            }
        },
        vertical_circulation = new
        {
            required = new[] { "id", "kind", "lower_level_id", "upper_level_id", "footprint", "opening", "clear_width_mm" },
            kinds = new[] { "staircase", "elevator" },
            stair_shapes = new[] { "straight", "l", "dog_leg", "half_turn", "spiral" },
            note = "Dog-leg compact flights and open-well half-turn flights are distinct geometry; stair and slab opening must align across adjacent levels."
        },
        roof = new
        {
            types = new[] { "flat", "gable", "hip", "shed", "mansard" },
            required = new[] { "type", "height_mm" },
            note = "Only roof forms with an implemented native host operation may be executed; otherwise ask for clarification or report unsupported geometry."
        },
        three_dimensional_intent = new
        {
            modes = new[] { "two_dimensional_drawing", "three_dimensional_massing", "native_parametric_model" },
            objects = new[] { "walls", "floor_slabs", "slab_openings", "doors", "windows", "stairs", "roof", "mep_routes", "equipment", "views" },
            note = "2D lines and annotations must not be reported as connected 3D BIM elements."
        },
        engineering = new
        {
            services_requested = new[] { "architectural", "electrical", "mechanical", "plumbing" },
            required_for_mep = new[] { "jurisdiction.country", "jurisdiction.code" },
            note = "MEP intent includes discipline, level, room/zone, route, equipment and explicit calculation references where engineering checks are requested. Structural design is outside the current product scope."
        },
        uncertainty_register = new
        {
            required_each_item = new[] { "field", "status", "value", "source", "confidence", "question" },
            statuses = new[] { "confirmed", "derived", "proposed", "assumed", "unknown" },
            rules = new[]
            {
                "Never convert assumed or unknown values into confirmed dimensions.",
                "Derived values must state their source and derivation.",
                "Ask a specific question for any unknown critical dimension, floor datum, stair opening, wall location or MEP design basis.",
                "Only confirmed and validated values may be treated as approval inputs."
            }
        },
        execution = new
        {
            sequence = new[] { "inspect_active_host", "discover_exact_native_tools", "validate_design_intent", "propose_ordered_native_actions", "local_user_approval", "native_execute", "verify_native_receipts", "save_and_reopen_verify" },
            instruction = "Use exact live tool IDs and input schemas. Do not infer executable commands from observed ribbon labels. Tool calls create approval proposals; they do not bypass NextAI Desktop approval."
        },
        current_boundary = new
        {
            existing_validator = "adapters/universal-host/building_model.py and floorplan_contract.py",
            single_storey_mcp_shortcut = "nextai.request_floor_plan",
            multi_storey_execution = "Use the exact discovered native tool sequence; do not submit the full building to the single-storey shortcut.",
            schema_validation = "The host-specific input schema is authoritative at execution time."
        },
        schema = LoadBuildingModelIntentSchema()
    };

    private static JsonElement LoadBuildingModelIntentSchema()
    {
        const string resourceName = "NextAI.McpServer.building-model-intent.schema.v1.json";
        using Stream stream = typeof(Program).Assembly.GetManifestResourceStream(resourceName)
            ?? throw new FileNotFoundException("Embedded NextAI building-model intent schema is missing.");
        using JsonDocument document = JsonDocument.Parse(stream);
        return document.RootElement.Clone();
    }

    private static object WorkspaceStatus()
    {
        var hosts = new List<object>();
        foreach (string host in Hosts)
        {
            using JsonDocument? status = HostHandoffStore.ReadConnectorStatus(host, maxAgeSeconds: 30);
            if (status is null)
            {
                hosts.Add(new { host_id = host, connected = false, status = "offline_or_stale" });
                continue;
            }

            JsonElement root = status.RootElement;
            int toolCount = root.TryGetProperty("available_native_tools", out JsonElement tools) &&
                tools.ValueKind == JsonValueKind.Array ? tools.GetArrayLength() : 0;
            hosts.Add(new
            {
                host_id = host,
                connected = true,
                product_name = GetString(root, "product_name"),
                application_version = GetString(root, "application_version"),
                document_id = GetString(root, "document_id"),
                session_id = GetString(root, "session_id"),
                tool_count = toolCount,
                last_seen_utc = GetString(root, "last_seen_utc")
            });
        }

        return new
        {
            workspace = "NextAI local Windows workspace",
            transport = "stdio",
            cloud_dependency = false,
            hosts,
            note = "Native writes require a separate Windows approval in NextAI Desktop."
        };
    }

    private static object ListNativeTools(string host)
    {
        using JsonDocument? status = HostHandoffStore.ReadConnectorStatus(host, maxAgeSeconds: 30);
        if (status is null)
            return new { host_id = host, connected = false, status = "offline_or_stale", tools = Array.Empty<object>() };

        JsonElement root = status.RootElement;
        var discovered = new List<object>();
        if (root.TryGetProperty("available_native_tools", out JsonElement tools) &&
            tools.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement tool in tools.EnumerateArray())
            {
                string toolId = GetString(tool, "tool_id");
                if (!toolId.StartsWith(host + ".", StringComparison.Ordinal) ||
                    !tool.TryGetProperty("schema", out JsonElement schema) ||
                    schema.ValueKind != JsonValueKind.Object)
                    continue;
                string schemaHash = GetString(tool, "schema_sha256");
                string actualHash = HostHandoffStore.ComputeSchemaHash(schema);
                if (!string.Equals(schemaHash, actualHash, StringComparison.OrdinalIgnoreCase))
                    continue;
                discovered.Add(new
                {
                    tool_id = toolId,
                    description = GetString(tool, "description"),
                    schema_version = GetString(tool, "schema_version"),
                    schema_sha256 = schemaHash,
                    read_only = GetBool(tool, "read_only"),
                    schema = schema.Clone()
                });
            }
        }

        return new
        {
            host_id = host,
            connected = true,
            product_name = GetString(root, "product_name"),
            application_version = GetString(root, "application_version"),
            document_id = GetString(root, "document_id"),
            session_id = GetString(root, "session_id"),
            tool_count = discovered.Count,
            tools = discovered
        };
    }

    private static object FloorPlanContract() => new
    {
        schema_version = "1.0.0",
        units = "mm",
        coordinate_origin = "lower_left_of_building_envelope",
        required_top_level_fields = new[]
        {
            "schema_version", "units", "envelope", "wall_height_mm",
            "wall_thickness_mm", "rooms"
        },
        envelope = new
        {
            required = new[] { "width_mm", "depth_mm" },
            minimum_edge_mm = 1500,
            maximum_edge_mm = 100000
        },
        wall_height_mm = new { minimum = 2000, maximum = 10000 },
        wall_thickness_mm = new { minimum = 50, maximum = 1000 },
        rooms = new
        {
            minimum_count = 1,
            maximum_count = 500,
            required_fields = new[] { "id", "name", "rect" },
            rect_required_fields = new[] { "x_mm", "y_mm", "width_mm", "depth_mm" },
            minimum_edge_mm = 900,
            rule = "Each rectangle must fit inside the envelope. Room rectangles may share edges but may not overlap."
        },
        optional_room_fields = new[]
        {
            "space_type", "is_entry", "adjacent_to", "target_area_m2",
            "min_area_m2", "max_area_m2", "dimension_status", "ensuite_for_room_id"
        },
        optional_top_level_fields = new[]
        {
            "building_name", "building_type", "storey_name", "plot",
            "floor_plate", "design_status"
        },
        execution = new
        {
            supported_native_tool_ids = new[]
            {
                "autocad.create_floor_plan", "revit.create_floor_plan", "freecad.create_floor_plan"
            },
            native_argument = "floor_plan_json",
            bimcraft = "Use the live bimcraft.execute schema and list_commands command/params contract through nextai.request_native_action.",
            approval = "Required in NextAI Desktop before the host receives the action",
            receipt = "Only a verified native host receipt proves that geometry was created"
        },
        notes = new[]
        {
            "Do not invent site dimensions, setbacks, wall thickness, openings, or code compliance.",
            "A schematic must be explicitly identified as unscaled by the user before submission.",
            "This MCP convenience route accepts explicit rectangular room coordinates; grid_ref-only rooms, openings, roofs and multi-storey geometry are not yet supported by this route.",
            "This single-storey contract is not a substitute for the separately validated multi-storey workflow.",
            "The target host performs the full authoritative floor-plan contract validation before mutation."
        }
    };

    private static object RequestFloorPlan(JsonElement request)
    {
        string host = RequiredHost(request);
        string toolId = GetRequiredString(request, "tool_id");
        string schemaHash = GetRequiredString(request, "schema_hash");
        string floorPlanJson = GetRequiredString(request, "floor_plan_json");
        string summary = GetRequiredString(request, "action_summary");

        if (host == "bimcraft")
            throw new InvalidDataException(
                "BIMCraft uses its live bimcraft.execute tool and command/params catalogue. " +
                "Call nextai.list_native_tools, then submit the exact bimcraft.execute schema through nextai.request_native_action.");
        if (!string.Equals(toolId, host + ".create_floor_plan", StringComparison.Ordinal))
            throw new InvalidDataException("The floor-plan route only accepts the exact host-prefixed create_floor_plan tool on AutoCAD, Revit or FreeCAD.");
        if (floorPlanJson.Length > MaximumArgumentCharacters)
            throw new InvalidDataException("The floor-plan JSON exceeds the 64 KB native action limit.");

        using JsonDocument plan = JsonDocument.Parse(floorPlanJson);
        ValidateFloorPlanProposal(plan.RootElement);

        using JsonDocument wrapper = JsonDocument.Parse(JsonSerializer.Serialize(new
        {
            host,
            tool_id = toolId,
            schema_hash = schemaHash,
            action_summary = summary,
            arguments = new { floor_plan_json = floorPlanJson }
        }));
        return RequestNativeAction(wrapper.RootElement);
    }

    private static void ValidateFloorPlanProposal(JsonElement plan)
    {
        if (plan.ValueKind != JsonValueKind.Object ||
            GetString(plan, "schema_version") != "1.0.0" ||
            GetString(plan, "units") != "mm")
            throw new InvalidDataException("The floor plan must be an object with schema_version 1.0.0 and explicit units='mm'.");

        if (!plan.TryGetProperty("envelope", out JsonElement envelope) ||
            envelope.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("The floor plan requires an envelope object.");

        double width = RequiredFiniteNumber(envelope, "width_mm", 1500, 100000);
        double depth = RequiredFiniteNumber(envelope, "depth_mm", 1500, 100000);
        RequiredFiniteNumber(plan, "wall_height_mm", 2000, 10000);
        RequiredFiniteNumber(plan, "wall_thickness_mm", 50, 1000);

        if (!plan.TryGetProperty("rooms", out JsonElement rooms) ||
            rooms.ValueKind != JsonValueKind.Array ||
            rooms.GetArrayLength() is < 1 or > 500)
            throw new InvalidDataException("The floor plan must contain between 1 and 500 rooms.");

        var rectangles = new List<(string Id, double X, double Y, double Width, double Depth)>();
        var ids = new HashSet<string>(StringComparer.Ordinal);
        int index = 0;
        foreach (JsonElement room in rooms.EnumerateArray())
        {
            if (room.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException($"rooms[{index}] must be an object.");
            string id = GetString(room, "id");
            string name = GetString(room, "name");
            if (string.IsNullOrWhiteSpace(id) || !ids.Add(id))
                throw new InvalidDataException($"rooms[{index}].id must be non-empty and unique.");
            if (string.IsNullOrWhiteSpace(name) || name.Length > 80)
                throw new InvalidDataException($"rooms[{index}].name must contain 1 to 80 characters.");
            if (!room.TryGetProperty("rect", out JsonElement rect) || rect.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException($"rooms[{index}].rect is required by the MCP floor-plan route.");

            double x = RequiredFiniteNumber(rect, "x_mm", 0, width);
            double y = RequiredFiniteNumber(rect, "y_mm", 0, depth);
            double roomWidth = RequiredFiniteNumber(rect, "width_mm", 900, width);
            double roomDepth = RequiredFiniteNumber(rect, "depth_mm", 900, depth);
            if (x + roomWidth > width + 0.000001 || y + roomDepth > depth + 0.000001)
                throw new InvalidDataException($"Room '{name}' extends outside the declared building envelope.");
            rectangles.Add((id, x, y, roomWidth, roomDepth));
            index++;
        }

        for (int i = 0; i < rectangles.Count; i++)
        for (int j = i + 1; j < rectangles.Count; j++)
        {
            var a = rectangles[i];
            var b = rectangles[j];
            double overlapX = Math.Min(a.X + a.Width, b.X + b.Width) - Math.Max(a.X, b.X);
            double overlapY = Math.Min(a.Y + a.Depth, b.Y + b.Depth) - Math.Max(a.Y, b.Y);
            if (overlapX > 0.001 && overlapY > 0.001)
                throw new InvalidDataException($"Rooms '{a.Id}' and '{b.Id}' overlap. Resolve the geometry before submission.");
        }
    }

    private static double RequiredFiniteNumber(JsonElement value, string property, double minimum, double maximum)
    {
        if (value.ValueKind != JsonValueKind.Object ||
            !value.TryGetProperty(property, out JsonElement node) ||
            node.ValueKind != JsonValueKind.Number ||
            !node.TryGetDouble(out double result) ||
            double.IsNaN(result) || double.IsInfinity(result) ||
            result < minimum || result > maximum)
            throw new InvalidDataException($"{property} must be a finite number between {minimum:g} and {maximum:g} mm.");
        return result;
    }

    private static object RequestNativeAction(JsonElement request)
    {
        string host = RequiredHost(request);
        string toolId = GetRequiredString(request, "tool_id");
        string schemaHash = GetRequiredString(request, "schema_hash").ToLowerInvariant();
        string summary = GetRequiredString(request, "action_summary");
        if (summary.Length > 800) throw new InvalidDataException("action_summary exceeds 800 characters.");
        if (!Regex.IsMatch(schemaHash, "^[0-9a-f]{64}$", RegexOptions.CultureInvariant))
            throw new InvalidDataException("schema_hash must be a 64-character SHA-256.");

        if (!request.TryGetProperty("arguments", out JsonElement arguments) ||
            arguments.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("arguments must be a JSON object.");
        string argumentsJson = arguments.GetRawText();
        if (argumentsJson.Length > MaximumArgumentCharacters)
            throw new InvalidDataException("Native action arguments exceed 64 KB.");

        if (!toolId.StartsWith(host + ".", StringComparison.Ordinal))
            throw new InvalidDataException("The tool ID is not namespaced for the selected native host.");

        using JsonDocument status = HostHandoffStore.ReadConnectorStatus(host, maxAgeSeconds: 30)
            ?? throw new InvalidOperationException("The selected native host is offline or its heartbeat is stale.");
        JsonElement statusRoot = status.RootElement;
        if (!statusRoot.TryGetProperty("available_native_tools", out JsonElement tools) ||
            tools.ValueKind != JsonValueKind.Array)
            throw new InvalidOperationException("The selected host has not published live native tools.");

        JsonElement selected = default;
        foreach (JsonElement tool in tools.EnumerateArray())
        {
            if (string.Equals(GetString(tool, "tool_id"), toolId, StringComparison.Ordinal))
            {
                selected = tool;
                break;
            }
        }
        if (selected.ValueKind != JsonValueKind.Object ||
            !string.Equals(GetString(selected, "host"), host, StringComparison.Ordinal))
            throw new InvalidOperationException("The exact native tool is not available in the selected host.");

        string currentHash = GetString(selected, "schema_sha256");
        if (!string.Equals(currentHash, schemaHash, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("The live schema hash changed. Refresh capabilities and plan again.");
        if (!selected.TryGetProperty("schema", out JsonElement schema) ||
            schema.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("The live native tool has no JSON schema.");
        HostHandoffStore.ValidateNativeToolArguments(arguments, schema);

        string requestId = Guid.NewGuid().ToString("N");
        var proposal = new
        {
            schema_version = "nextai.mcp-action-proposal.v1",
            request_id = requestId,
            host_id = host,
            application_version = GetString(statusRoot, "application_version"),
            document_id = GetString(statusRoot, "document_id"),
            session_id = GetString(statusRoot, "session_id"),
            tool_id = toolId,
            schema_hash = currentHash,
            arguments,
            action_summary = summary,
            created_at_utc = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture),
            state = "awaiting_local_approval",
            approval_boundary = "NextAI Desktop Windows approval dialog"
        };

        string path = Path.Combine(PendingDirectory, requestId + ".json");
        AtomicWrite(path, JsonSerializer.Serialize(proposal, new JsonSerializerOptions { WriteIndented = true }));
        return new
        {
            request_id = requestId,
            status = "awaiting_local_approval",
            host_id = host,
            tool_id = toolId,
            message = "Saved locally. No CAD/BIM operation has been queued or executed. NextAI Desktop must obtain the user's approval."
        };
    }

    private static object ActionStatus(string requestId)
    {
        if (!Regex.IsMatch(requestId, "^[a-fA-F0-9]{32}$", RegexOptions.CultureInvariant))
            throw new InvalidDataException("request_id must be a 32-character hexadecimal ID.");
        requestId = requestId.ToLowerInvariant();
        string resultPath = Path.Combine(ResultsDirectory, requestId + ".json");
        if (File.Exists(resultPath))
        {
            using JsonDocument proposal = JsonDocument.Parse(File.ReadAllText(resultPath, Encoding.UTF8));
            JsonElement root = proposal.RootElement;
            string nativeRequestId = GetString(root, "native_request_id");
            if (nativeRequestId.Length > 0)
            {
                using JsonDocument? receipt = HostHandoffStore.ReadNativeActionResult(nativeRequestId);
                if (receipt is not null)
                    return new
                    {
                        request_id = requestId,
                        status = "native_receipt_available",
                        proposal_result = root.Clone(),
                        native_receipt = receipt.RootElement.Clone()
                    };
                return new
                {
                    request_id = requestId,
                    status = "queued_or_processing_in_native_host",
                    proposal_result = root.Clone(),
                    native_request_id = nativeRequestId
                };
            }
            return new { request_id = requestId, proposal_result = root.Clone(), status = GetString(root, "status") };
        }

        if (File.Exists(Path.Combine(PendingDirectory, requestId + ".json")))
            return new { request_id = requestId, status = "awaiting_local_approval" };
        if (File.Exists(Path.Combine(ProcessingDirectory, requestId + ".json")))
            return new { request_id = requestId, status = "approval_dialog_open" };
        return new { request_id = requestId, status = "not_found_or_expired" };
    }

    private static object RecentNativeReceipts(string host, int limit)
    {
        if (limit is < 1 or > 20) throw new ArgumentOutOfRangeException(nameof(limit));
        using JsonDocument? status = HostHandoffStore.ReadConnectorStatus(host, maxAgeSeconds: 30);
        if (status is null)
            return new { host_id = host, count = 0, receipts = Array.Empty<JsonElement>() };
        string documentId = GetString(status.RootElement, "document_id");
        var receipts = HostHandoffStore.ReadRecentNativeActionReceipts(host, documentId, maxCount: limit);
        return new { host_id = host, count = receipts.Count, receipts };
    }

    private static void AtomicWrite(string path, string json)
    {
        string directory = Path.GetDirectoryName(path)!;
        Directory.CreateDirectory(directory);
        string temp = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        File.WriteAllText(temp, json, new UTF8Encoding(false));
        if (File.Exists(path)) File.Replace(temp, path, null, true);
        else File.Move(temp, path);
    }

    private static string RequiredHost(JsonElement value)
    {
        string host = GetRequiredString(value, "host").ToLowerInvariant();
        if (!Hosts.Contains(host, StringComparer.Ordinal))
            throw new ArgumentException("host must be AutoCAD, Revit, FreeCAD or BIMCraft.");
        return host;
    }

    private static string GetRequiredString(JsonElement value, string key)
    {
        string result = GetString(value, key);
        if (string.IsNullOrWhiteSpace(result)) throw new InvalidDataException("Missing required field: " + key);
        return result;
    }

    private static string GetString(JsonElement value, string key)
    {
        return value.ValueKind == JsonValueKind.Object &&
            value.TryGetProperty(key, out JsonElement node) &&
            node.ValueKind == JsonValueKind.String
                ? node.GetString() ?? string.Empty
                : string.Empty;
    }

    private static bool GetBool(JsonElement value, string key)
    {
        return value.ValueKind == JsonValueKind.Object &&
            value.TryGetProperty(key, out JsonElement node) &&
            node.ValueKind == JsonValueKind.True;
    }

    private static int GetInt(JsonElement value, string key, int fallback)
    {
        return value.ValueKind == JsonValueKind.Object &&
            value.TryGetProperty(key, out JsonElement node) &&
            node.TryGetInt32(out int result)
                ? result
                : fallback;
    }
}
