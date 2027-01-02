using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.IO.Compression;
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
                    "Next3D is its own local-first architectural design and geometry workspace. The canonical building model, walls, spaces, openings, stairs, levels, grids and 3D geometry are created and stored inside Next3D. AutoCAD, Revit, FreeCAD and BIMCraft are not the construction workspace and must not receive drawing commands in this architecture workflow. Their registered object types and modelling concepts inform Next3D's export/interoperability mappings later. " +
                    "For the canonical brief contract, first retrieve nextai.get_architectural_design_brief_schema and conform every partial or complete brief to its versioned schema; then call nextai.assess_architectural_design_brief. call nextai.assess_architectural_design_brief with the information already supplied by the user. Ask the returned highest-priority next_questions conversationally, no more than three at a time; do not present a long questionnaire when one focused question will resolve the next blocker. Preserve answers as explicit project data and rerun the assessment. Do not invent a site boundary, storey count, room area, level assignment, room function, entry position or mixed-use zone. Do not begin spatial synthesis while can_begin_concept_planning is false. A missing code edition blocks code-aware review, not an explicitly labelled early concept. Ask for the user's intended architectural character and form: regular polygons, triangles, pentagons, hexagons, radial/courtyard forms, curved or freeform geometry are valid design intents where supported by the semantic geometry contract; never silently reduce them to a generic rectangle. " +
                    "For every architectural task, retrieve nextai.get_architectural_governance, the applicable nextai.get_architectural_rulebook modules, nextai.get_building_typology, and the relevant nextai.get_architectural_space_profile or nextai.get_architectural_space_profiles. Resolve the room/space programme with nextai.resolve_architectural_space_program before geometric synthesis. Preserve each room's function, target square metres, soft area band, furniture/fixtures, clearances, privacy, adjacencies, openings and service requirements. Explicit user/project areas override draft room-profile recommendations. For mixed-use buildings, declare functional_use for every room. The room-programme resolver checks each selected profile against its declared applicable building uses and blocks mismatches. Any draft suggested area or external-access assumption must remain proposed until confirmed. " +
                    "Retrieve relevant component profiles using nextai.get_architectural_component_profile or nextai.get_architectural_component_profiles. Resolve wall assemblies, doors/windows, stair forms, floor build-ups, roof forms, facade systems and ceilings into typed Next3D semantic objects with explicit geometry, layer/build-up, dependency and quality-check data. Component profiles are draft non-statutory guidance; project specifications and verified rulebook values take precedence. Never invent fire ratings, acoustic ratings, stair code limits, structural sizing or tested product performance. Record each level's user-confirmed circulation_origin_space_id: the entrance room on the entry level and a real stair/lift arrival lobby on every upper level. Use open_connections only for actual open passages between spaces sharing a physical boundary; never infer a link from proximity or room names. " +
                    "Follow mandatory architectural rules as non-compensatory gates. Keep unknowns unresolved and ask focused questions. Build one host-independent semantic building model with exact millimetre geometry. Use nextai.architectural_building_model_v2_contract for polygonal, curved, multi-building or complex geometry, then call nextai.validate_architectural_building_model_v2 and nextai.review_architectural_design_quality. Repair every geometry/semantic FAIL, resolve project-basis blockers and address design-quality findings before advancing the design stage. The quality review uses non-compensatory gates and deliberately calculates no aggregate quality score. The validator also reports whether each room connects to the user-confirmed per-level circulation origin through modeled doors or explicit open_connections. Repair missing origins and disconnected room groups; never infer passages. This connectivity screen does not prove accessible widths or compliant fire escape. A geometry PASS or preliminary quality screen is not code, life-safety, accessibility, environmental or professional approval; those remain separate source-verified rulebook and professional-review gates. " +
                    "Publish validated candidates to nextai.publish_architectural_workspace_model_v2 and inspect them through nextai.get_architectural_workspace_project. Then retrieve a per-level 2D vector review drawing through nextai.get_architectural_workspace_plan_view and verify that rendered rooms, walls and openings agree with the saved semantic geometry. Use nextai.get_architectural_workspace_schedules on that same saved revision to produce level, room, wall, door/window, furniture/fixture, vertical-circulation, floor/ceiling, roof, facade, grid-axis and usage-zone schedules. Check each room's usage_zone_id, room-profile applicability, measured net area, target deviation, opening status and unresolved schedule items. Resolve missing source dimensions rather than filling them with guesses. This writes a reviewable revision into the Next3D workspace only. For user-requested changes to a saved project, first call nextai.preview_architectural_workspace_edit with the current revision and model hash, show the exact before/after changes and validation outcome, and ask for explicit user approval. Never call nextai.apply_architectural_workspace_edit until the user has approved that exact preview and approval phrase; the apply tool rechecks the base revision/hash under the project lock. Do not call nextai.native_capability_catalog, nextai.list_native_tools, nextai.request_building_model, nextai.request_floor_plan or native host action tools to construct architecture. Export to CAD/BIM formats is a later, separately verified exchange stage. " +
                    "This active workstream is architecture only. Do not initiate structural design/calculation/reinforcement workflows or structural tools until the user explicitly opens the structural phase after architectural acceptance. No Kaggle/model training is required for this architecture execution path. " +
                    "For hand-drawn reconstruction: call nextai.select_sketch_image, then nextai.get_active_sketch_image to share the actual selected PNG/JPEG as an MCP image block; analyse the image visually, preserve unknowns instead of guessing, and return nextai.sketch-observation.v1 vector strokes with the source path/hash and user-confirmed calibration. " +
                    "Inspect Next3D's own internal 2D/3D workspace views and compare them with the canonical semantic model, actual dimensions and revision validation. Do not rely on a connected external application's viewport to judge the canonical project. " +
                    "Call nextai.preview_sketch_geometry for the read-only normalised millimetre preview and resolve its warnings and assumptions. Resolve every room programme before geometry. For orthogonal concave floor plates with optional internal holes, call nextai.solve_orthogonal_polygonal_space_plan with explicit area targets and review its bounded candidate placements; this preview supports rectangular room regions only and does not construct walls, doors, windows, furniture or circulation. Preserve all exact source coordinates and geometry in the v2 semantic model. Sloped or curved floor plates and non-rectangular room regions remain review-only until their matching internal solver is implemented. Do not use legacy host-compiled v1 request_building_model/request_floor_plan routes for architecture authoring. " +
                    "After the model completes its rubric-based assessment, submit all 26 checks in nextai.architectural-design-review.v1 to nextai.validate_architectural_design_review. The validator enforces completeness, evidence presence and non-compensatory gates; it does not independently verify the truth of model findings or certify code compliance. Never mark every item PASS merely to obtain a ready state. Before presenting any concept as a strong architectural proposal, retrieve nextai.get_architectural_design_quality_rubric and assess every applicable check with evidence. Keep client preference, geometry, quantitative performance, specialist verification and regulatory compliance as separate categories. Report PASS, FAIL, UNKNOWN or NOT_APPLICABLE; do not produce a weighted average that hides a blocking failure. Mark code, fire, accessibility, egress and specialist interfaces UNKNOWN unless the project jurisdiction, applicable edition and evidence have been verified. For architectural character, historic styles, regional/vernacular traditions or hybrid design languages, retrieve nextai.get_architectural_design_language_catalogue and then the exact profile(s) that match the user's stated precedent. Treat this as a source-backed starter lexicon, not an exhaustive classification or design recipe. A country is not a style, and a religious identity is not permission to infer ritual or spatial requirements. Ask for the project's actual city/region/site, named precedents or reference images, intended fidelity (historically faithful, interpretive, hybrid or contemporary), cultural/use requirements, locally available materials/crafts and verified climate/site data. Translate only selected evidence into the spatial sequence, form, massing, facade rhythm, openings, roof, shading/daylight, landscape, materials and detail. If the requested language is absent, preserve it as a user-defined open-world brief; never substitute the nearest catalogue label. Keep style decisions separate from code compliance, environmental validation and structural feasibility. For any sports_recreation project, retrieve nextai.get_sports_venue_space_programme and compile the requested spectator, athlete, officials, media, staff, medical, hospitality and service spaces as a specialist programme. Do not force them into residential room profiles. Treat each profile as a functional brief only: the catalogue supplies no room areas, fixture numbers, exit widths, seating dimensions or statutory quotas. Ask for project-specific requirements and keep unknowns unresolved. For stadium architecture, first clarify the sport, field-of-play dimensions/orientation, site boundary, target spectator capacity, stand form, seat pitch, row depth, riser, aisle arrangement, tier offsets and concourse requirements. Never infer these dimensions or silently substitute a layout. After a successful oval-bowl concept, call nextai.preview_stadium_oval_bowl_building_model_v2 to translate the field, row spaces, tier transitions, concourse and seating arrays into the host-independent semantic Building Model v2. It must pass the real v2 geometry/semantic validator. This is a review-only candidate and must not be saved, published or treated as an approved project revision. Preserve the validation result and unresolved code, sightline, accessibility, egress and facility questions. Choose the stadium geometry route from the user-confirmed stand concept: for four separate straight stands, call nextai.plan_stadium_architecture; for a continuous concentric oval bowl, call nextai.plan_stadium_oval_bowl after collecting the inner elliptical opening axes, bowl orientation, tier/row/aisle inputs, concourse depth and site curve tolerance. Do not translate an oval or horseshoe request into four stands. The oval tool creates analytic concentric elliptical annulus geometry, seat-bay arrays, tier elevations and a back-of-bowl concourse with computed concept capacity; it does not generate asymmetric/multi-centre or horseshoe/freeform bowls, roofs/facilities, sightlines, crowd-flow, accessibility quotas or code compliance. Both routes are review-only, do not publish the canonical model, and perform no structural design. Preserve all NOT_ASSESSED fields. For parametric architectural shapes, call nextai.generate_architectural_parametric_geometry. It constructs exact regular polygons (3–128 sides), custom concave polygon rings and holes, circles, ellipses, rounded rectangles, circular sectors and annular sectors in millimetres. Insert the returned geometry into the correct semantic object and coordinate frame, then run the v2 geometry/semantic validator. This constructor does not position rooms, solve spatial relationships, add walls/openings or publish a project; those remain separate planning and workspace steps. " +
                    "For general geometry designs, use the Next3D geometry contract and validator to check coordinate frames, references, assumptions and component dependencies without authorising writes. " +
                    "For general 3D primitive design tasks, call nextai.geometry_design_contract, prepare a complete nextai.geometry-design-intent.v1 document, call nextai.compile_geometry_design, then submit only its returned actions to nextai.request_native_action_sequence. " +
                    "Do not use the primitive compiler for unsupported curves, feature graphs, constraints or dimensions; report those limitations and use exact live native tools or ask for clarification. " +
                    "For structural work, use the standalone NextAI workspace only. Retrieve nextai.structural_workflow_contract and nextai.get_structural_member_design_route for every column, beam and slab system. Follow the route's required source inputs, classifications, effects, checks, reinforcement groups and diagrams. Use only the exact project-selected code edition and source-reviewed load combinations; never assume or invent load factors. The structural workflow contract exposes the embedded verified method-pack registry. Every reported PASS must bind an exact admitted pack ID/hash, clause, source document and source SHA matching the project code profile, exact edition, National Annex and member family. With no matching admitted pack, block numerical design and reinforcement drawing intent; a model-generated clause string or source hash alone is not sufficient. Keep all other external calculations draft, and never route structural members or reinforcement to AutoCAD, Revit, FreeCAD or BIMCraft in this release. " +
                    "Only when nextai.prepare_structural_drawing_intent returns workspace_structural_drawing_intent_prepared may you call nextai.publish_workspace_structural_scene to save the validated draft in the standalone workspace. Before/after publication, use nextai.workspace_structural_scene_status to inspect the local draft; use nextai.clear_workspace_structural_scene only when the user asks to remove it. " +
                    "For a new structural layout from a blank project, first call nextai.prepare_workspace_structural_project with the completed user-approved brief. Give the selected external model the exact unmodified brief and the returned project_json_sha256, provider ID and model ID; require its concept to echo those exact values. Then call nextai.publish_workspace_structural_concept with the same brief and bound concept. Never ask the model to guess or calculate the hash. The project-preparation tool requires an explicit millimetre footprint, ordered level elevations, selected code and edition, structural system, selected external model and user data-sharing consent. The concept route renders beam, column and slab geometry in the standalone workspace only; it is conceptual geometry, not structural calculation, code verification, design approval or construction information. " +
                    "If footprint, level elevations or design basis are missing, ask for the missing project facts rather than fabricating site dimensions. Keep the verified calculation-method gate separate; never turn a conceptual preview into a calculation candidate or native host action. " +
                    "The workspace preview renders only explicit 3D millimetre centre-lines supplied by the validated intent. Never invent missing beam/column placements, spans or reinforcement coordinates. A preview is not numerical design, independent verification, engineering approval or an issue-for-construction drawing. " +
                    "For non-building CAD/product/part tasks, first call nextai.geometry_design_contract, decompose the concept into measurable primitives and ordered features, then inspect nextai.native_capability_catalog and use only exact live native tools. " +
                    "A preview is not a native drawing receipt. Native writes require explicit approval in the local NextAI Desktop application."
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
                // MCP image content must be returned as an image content block,
                // not JSON-serialised inside a text result.
                if (name == "nextai.get_active_sketch_image")
                    return RpcResult(requestId, SketchImageSource.GetImageToolResult());

                if (name == "nextai.get_native_view_snapshot")
                    return RpcResult(requestId, GetNativeViewSnapshotToolResult(arguments));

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

    private static object GetNativeViewSnapshotToolResult(JsonElement arguments)
    {
        string host = GetString(arguments, "host");
        if (host != "freecad")
            throw new InvalidDataException("Native viewport images are currently supported only for the FreeCAD GUI adapter.");

        string folder = Path.Combine(LocalNextAiRoot, "handoff", "viewport");
        string imagePath = Path.Combine(folder, "freecad.png");
        string metadataPath = Path.Combine(folder, "freecad.json");
        if (!File.Exists(imagePath) || !File.Exists(metadataPath))
            return ToolResult(new
            {
                error = "viewport_snapshot_unavailable",
                message = "The connected FreeCAD workbench has not published a native viewport image yet. Open a document and allow the GUI poller to capture its current view."
            }, true);

        using JsonDocument metadata = JsonDocument.Parse(File.ReadAllText(metadataPath, Encoding.UTF8));
        JsonElement record = metadata.RootElement;
        if (GetString(record, "schema_version") != "nextai.native-view-snapshot.v1" ||
            GetString(record, "host_id") != "freecad" ||
            GetString(record, "mime_type") != "image/png" ||
            GetString(record, "image_file") != "freecad.png")
            throw new InvalidDataException("The FreeCAD viewport image metadata has an unsupported schema or file identity.");

        using JsonDocument status = HostHandoffStore.ReadConnectorStatus("freecad", maxAgeSeconds: 30)
            ?? throw new InvalidOperationException("FreeCAD is offline or its connector heartbeat is stale.");
        JsonElement live = status.RootElement;
        if (GetString(record, "application_version") != GetString(live, "application_version") ||
            GetString(record, "document_id") != GetString(live, "document_id") ||
            GetString(record, "session_id") != GetString(live, "session_id"))
            throw new InvalidOperationException("The FreeCAD viewport image belongs to a different application version, session or active document. Wait for a fresh native capture.");

        string capturedAtText = GetString(record, "captured_at_utc");
        if (!DateTimeOffset.TryParse(capturedAtText, CultureInfo.InvariantCulture,
                DateTimeStyles.AssumeUniversal | DateTimeStyles.AdjustToUniversal, out DateTimeOffset capturedAt))
            throw new InvalidDataException("The FreeCAD viewport capture timestamp is invalid.");
        TimeSpan captureAge = DateTimeOffset.UtcNow - capturedAt;
        if (captureAge < TimeSpan.FromSeconds(-5) || captureAge > TimeSpan.FromSeconds(15))
            throw new InvalidOperationException("The FreeCAD viewport image is stale or future-dated. Wait for the active GUI document to publish a fresh image.");

        long declaredSize = record.TryGetProperty("size_bytes", out JsonElement sizeNode) &&
            sizeNode.TryGetInt64(out long sizeValue) ? sizeValue : -1;
        byte[] bytes = File.ReadAllBytes(imagePath);
        if (declaredSize != bytes.LongLength || bytes.Length < 64 || bytes.Length > 8 * 1024 * 1024)
            throw new InvalidDataException("The FreeCAD viewport image size does not match its metadata or exceeds the 8 MB limit.");
        if (bytes.Length < 8 ||
            !bytes.AsSpan(0, 8).SequenceEqual(new byte[] { 137, 80, 78, 71, 13, 10, 26, 10 }))
            throw new InvalidDataException("The FreeCAD viewport file is not a valid PNG image.");

        string actualHash = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(bytes)).ToLowerInvariant();
        if (!string.Equals(actualHash, GetString(record, "sha256"), StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("The FreeCAD viewport image SHA-256 does not match its capture record.");

        var structured = new
        {
            schema_version = "nextai.native-view-image-result.v1",
            host_id = "freecad",
            application_version = GetString(record, "application_version"),
            document_id = GetString(record, "document_id"),
            session_id = GetString(record, "session_id"),
            captured_at_utc = GetString(record, "captured_at_utc"),
            width_px = GetInt(record, "width_px", 1280),
            height_px = GetInt(record, "height_px", 960),
            sha256 = actualHash,
            camera_changed_by_capture = GetBool(record, "camera_changed_by_capture"),
            document_modified_by_capture = GetBool(record, "document_modified_by_capture")
        };
        return new
        {
            content = new object[]
            {
                new { type = "image", data = Convert.ToBase64String(bytes), mimeType = "image/png" },
                new { type = "text", text = JsonSerializer.Serialize(structured, new JsonSerializerOptions { WriteIndented = true }) }
            },
            structuredContent = structured,
            isError = false
        };
    }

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
                name = "nextai.geometry_design_contract",
                title = "Get the general-purpose CAD geometry and feature contract",
                description =
                    "Return the host-neutral NextAI geometry intent contract for general 2D drafting, 3D parts, surfaces, solids, sketches, assemblies and feature operations. " +
                    "Use it to decompose a design into measurable geometry, dependencies, constraints and acceptance assertions. This is design intent only: " +
                    "inspect the live host capability catalogue, compile only to exact native tools and schemas actually advertised by the connected application, " +
                    "and use the approval-gated native action sequence. Unsupported operations must be reported, never silently simulated as unrelated 2D linework.",
                inputSchema = new { type = "object", properties = new Dictionary<string, object>(), additionalProperties = false },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.inspect_geometry_design",
                title = "Validate general CAD geometry intent against a live host",
                description =
                    "Validate a host-neutral general CAD geometry/feature graph, coordinate frame, references, constraints, dimensions and uncertainty register. " +
                    "Return exact live native tool IDs and unresolved capability requirements. This is a read-only design preflight, not native execution or engineering certification.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        host = hostSchema,
                        geometry_design_json = new { type = "string", minLength = 2, maxLength = 524288 }
                    },
                    required = new[] { "host", "geometry_design_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.compile_geometry_design",
                title = "Compile general 3D geometry into native drawing actions",
                description =
                    "Compile a restricted, validated subset of nextai.geometry-design-intent.v1 into exact live native 3D primitive actions for AutoCAD, Revit or FreeCAD. " +
                    "Current supported entities are boxes and cylinders on all three hosts, plus cones, spheres and tori on AutoCAD and FreeCAD. " +
                    "The design must use an identity document-world coordinate frame and contain no uncompiled feature graph, constraints, dimensions or assertions. " +
                    "The result is a typed action plan only; submit its actions to nextai.request_native_action_sequence for explicit Windows approval. " +
                    "No native mutation, engineering certification or save/reopen occurs in this compiler.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        host = hostSchema,
                        geometry_design_json = new { type = "string", minLength = 2, maxLength = 524288 }
                    },
                    required = new[] { "host", "geometry_design_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_architectural_space_profiles",
                title = "Get Next3D room and space function guidelines",
                description =
                    "Return the versioned draft architectural space-profile library. Each profile describes its room function, applicable building uses, suggested m² target and soft range, preferred proportions, furniture/fixtures, layout guidance, clearances, privacy, adjacency, openings, services and quality checks. Numeric areas are non-statutory Next3D design recommendations, not building-code minima, and must be confirmed or overridden for each project.",
                inputSchema = new { type = "object", properties = new Dictionary<string, object>(), additionalProperties = false },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_architectural_space_profile",
                title = "Get one named Next3D space profile",
                description =
                    "Resolve an exact profile_id or documented alias such as master_bedroom, ensuite_bathroom, external_access_bathroom, kitchen or dining_room. Returns the profile's proposed function, m² guidance, equipment, clearance, relationship, opening and service requirements. The profile is guidance, not statutory approval.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        profile_id = new { type = "string", minLength = 1, maxLength = 100 }
                    },
                    required = new[] { "profile_id" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.resolve_architectural_space_program",
                title = "Resolve and validate a building's room-by-room space programme",
                description =
                    "Accept a level-specific schedule of uniquely identified spaces and resolve each room against the NextAI profile library. Uses explicit user m² values first; otherwise surfaces a draft profile suggestion and returns REQUIRES_USER_CONFIRMATION. A malformed explicit area is rejected and never replaced by a profile default. Checks each profile against applicable_building_uses; mixed-use projects require a functional_use for every room, and single-use projects reject a conflicting room-level functional_use. Enforces user/project min/max room-area bounds, validates adjacency targets, reports one-way adjacency, detects direct adjacency conflicts with profile separation guidance, checks en-suite bedroom links and external bathroom access confirmation, and reports room-area bands and total area. It does not place geometry, assert code compliance or authorise mutation.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        request_json = new { type = "string", minLength = 2, maxLength = 2097152 }
                    },
                    required = new[] { "request_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_architectural_design_brief_schema",
                title = "Retrieve the canonical typed NextAI architectural design brief schema",
                description =
                    "Return the complete embedded JSON Schema for nextai.architectural-design-brief.v1, covering project jurisdiction, site location/boundary/orientation, levels, room programme, entry, design references and fidelity, cultural/material context, environmental evidence, accessibility needs and specialist sports/stadium geometry. Partial briefs are valid. Unknown values must remain unresolved; the schema does not establish statutory dimensions or code compliance.",
                inputSchema = new { type = "object", properties = new Dictionary<string, object>(), additionalProperties = false },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.assess_architectural_design_brief",
                title = "Assess an architectural brief and return the next user questions",
                description =
                    "Run a deterministic completeness gate on a partial or complete architectural design brief. Checks building use, measured site boundary, north/orientation, storeys and level elevations, room functions and areas, mixed-use zones, room-level assignments, entrance/approach, user design character, environmental context, accessibility needs and the exact regulatory basis. Returns the highest-priority next questions (up to three) plus all outstanding questions. Concept-planning blockers are separate from information required only for code-aware review. It never invents missing values, creates geometry, publishes a project or permits mutation. Supply schema_version=nextai.architectural-design-brief.v1 and the information already known; partial briefs are valid.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        brief_json = new { type = "string", minLength = 2, maxLength = 2097152 }
                    },
                    required = new[] { "brief_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.generate_architectural_parametric_geometry",
                title = "Generate regular polygonal and curved architectural geometry",
                description =
                    "Construct read-only parametric 2D geometry in millimetres for regular polygons, arbitrary custom concave polygon rings with holes, circles, ellipses, rounded rectangles, circular sectors and annular sectors. Regular polygons support 3–128 sides. Circles use connected circular-arc segments and ellipses use rational quadratic NURBS segments that match the v2 semantic geometry contract. Supply a unique ID and explicit dimensions for each shape. Returns geometry and coordinate-frame identity; it does not place rooms, solve adjacency, create walls/openings, validate building-wide relationships or mutate/publish a project. Insert the returned geometry into the v2 semantic model, then validate that full model with nextai.validate_architectural_building_model_v2.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        request_json = new { type = "string", minLength = 2, maxLength = 2097152 }
                    },
                    required = new[] { "request_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.solve_orthogonal_polygonal_space_plan",
                title = "Generate a review-only layout inside an orthogonal polygonal floor plate",
                description =
                    "Run NextAI's deterministic bounded room-placement planner for simple orthogonal concave floor plates with optional internal holes. Supply explicit room target_area_m2 values, exact profile IDs where applicable, preferred_aspect_ratio for custom rooms, and relationship constraints. It creates axis-aligned rectangular room-region candidates only; it does not create walls, doors, windows, furniture, corridors, stairs or native objects. It rejects sloped/curved boundaries, never writes the canonical project, and never assesses code compliance, accessibility, fire safety or professional approval. Run nextai.resolve_architectural_space_program first.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        request_json = new { type = "string", minLength = 2, maxLength = 60000 }
                    },
                    required = new[] { "request_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.validate_architectural_design_review",
                title = "Validate an evidence-backed non-compensatory architectural design review",
                description =
                    "Validate a complete nextai.architectural-design-review.v1 submission against all 26 canonical rubric checks. Enforces unique known check IDs, one assessment per check, evidence for PASS/FAIL, reasons for UNKNOWN/NOT_APPLICABLE, and blocking gate logic. Produces no weighted score, approves no building, makes no statutory compliance certification and never mutates or publishes the project. This validates submission structure and gate arithmetic; it does not independently prove the model's findings.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        review_json = new { type = "string", minLength = 2, maxLength = 2097152 }
                    },
                    required = new[] { "review_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_architectural_design_quality_rubric",
                title = "Retrieve the evidence-led architectural design quality review rubric",
                description =
                    "Return 26 non-statutory architectural design review checks spanning brief fidelity, programme, adjacency, zoning, circulation, accessibility, fire, daylight, ventilation, thermal/climate response, rain/flood, acoustics, privacy, geometry, area/capacity, furniture/equipment, vertical circulation, discipline interfaces, services, materials, maintenance, site/public realm, adaptability, lighting, security and constructability. Each check defines required evidence, assessment approach and gate. Every result is PASS, FAIL, UNKNOWN or NOT_APPLICABLE. No compensating weighted score. This is not a building-code or regulatory compliance engine.",
                inputSchema = new { type = "object", properties = new Dictionary<string, object>(), additionalProperties = false },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_architectural_design_language_catalogue",
                title = "Retrieve the source-backed open-world architectural design-language lexicon",
                description =
                    "Return the 20-profile source-backed starter lexicon for European Gothic, Baroque and Neoclassical references; plural Islamic traditions; Hausa and Yoruba compound traditions; Swahili coastal precedents; Old Havana and Cubanacán precedents; climate-responsive tropical design; critical regionalism; and open user-defined/hybrid design language. Each profile has scope, documented spatial/form/envelope cues, contextual cautions and cited sources. This is not exhaustive, not a design generator and not a code rulebook. A country must never be treated as a style.",
                inputSchema = new { type = "object", properties = new Dictionary<string, object>(), additionalProperties = false },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_architectural_design_language_profile",
                title = "Retrieve one exact architectural design-language reference profile",
                description = "Retrieve one profile by exact design_language_id. Unknown IDs are returned as an error and must remain user-defined rather than mapped to a nearest style. Profiles are source-backed design references only, not executable geometry or compliance rules.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        design_language_id = new { type = "string", minLength = 3, maxLength = 100 }
                    },
                    required = new[] { "design_language_id" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_sports_venue_space_programme",
                title = "Retrieve specialist sports venue functional spaces and flow requirements",
                description =
                    "Return NextAI's 28-profile specialist sports venue functional programme covering spectator arrival, security, entry, concourses, vomitories, seating, accessible viewing, sanitary facilities, concessions, hospitality, athlete/team/official facilities, player routes, medical, event/security/broadcast control, media, storage, groundskeeping, waste/service, staff welfare and technical rooms. These are functional programme profiles only. The catalogue intentionally provides no area minima, fixture counts, aisle/exit widths, seat pitches, riser heights or accessibility quotas; require project inputs and source-verified code basis. This is not a complete stadium design pack.",
                inputSchema = new
                {
                    type = "object",
                    properties = new Dictionary<string, object>(),
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_sports_venue_space_profile",
                title = "Retrieve one sports venue functional space profile",
                description = "Retrieve one stable sports-venue space profile by exact profile_id. Returns function, user groups, access class, spatial relationships and required project inputs. No statutory areas or dimensions are supplied.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        profile_id = new { type = "string", minLength = 2, maxLength = 100 }
                    },
                    required = new[] { "profile_id" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.preview_stadium_oval_bowl_building_model_v2",
                title = "Compile and validate an oval stadium in Architectural Building Model v2",
                description =
                    "Run the oval-bowl planner and, only when its site and capacity gates pass, compile the field of play, curved seating-row spaces, parametric seat-array furniture components, front-of-bowl transition, inter-tier landings and back-of-bowl concourse into a host-independent Architectural Building Model v2 preview. Run the actual v2 geometry and semantic validator before returning the model. If validation fails, do not present an unvalidated model as ready. This action is preview only: it does not save a project, create a revision, publish, mutate or execute a CAD/BIM host. Roofs, walls, openings, vertical circulation, public facilities, code compliance, sightlines, accessible spectator routes and egress are explicitly unresolved; no structural design is performed.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        request_json = new { type = "string", minLength = 2, maxLength = 2097152 }
                    },
                    required = new[] { "request_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.plan_stadium_oval_bowl",
                title = "Generate a review-only continuous elliptical stadium bowl",
                description =
                    "Generate an analytic concentric elliptical stadium bowl from explicit project dimensions: field of play and orientation, site boundary, bowl orientation and inner semi-axes, target spectator capacity, tier rows/front offsets/row depths/risers/seat pitches/aisle widths, concourse depth and curve tolerance. Returns exact parametric ellipse-annulus row bands, tier geometry/elevations, seat-bay array descriptors, approximate capacity and conservative site-envelope assessment. Uses a Ramanujan perimeter approximation for seat counts. No statutory defaults. Does not generate asymmetric/multi-centre, horseshoe or freeform bowls, roofs/facilities, sightlines/C-values, egress/crowd-flow/accessibility or code compliance; performs no structural design; does not mutate the canonical model.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        request_json = new { type = "string", minLength = 2, maxLength = 2097152 }
                    },
                    required = new[] { "request_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.plan_stadium_architecture",
                title = "Generate a review-only parametric stadium seating and concourse plan",
                description =
                    "Generate four independent straight-sided stadium stands from explicit project-supplied field dimensions, site boundary, target capacity, tier rows, front offsets, seat pitch, row depth, riser height and aisle dimensions. Returns row footprints, seat-array instance parameters, seat counts, tier elevations and back-of-stand concourse zones. All dimensions are inputs, not statutory defaults. This v1 does not generate continuous curved/oval/horseshoe bowls, corner seating, roofs, rooms/facilities or individual chair solids; it does not assess sightlines, C-values, egress, crowd flow, accessibility quotas or code compliance, and it performs no structural design. It never mutates the canonical project.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        request_json = new { type = "string", minLength = 2, maxLength = 2097152 }
                    },
                    required = new[] { "request_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.publish_architectural_workspace_model_v2",
                title = "Build and publish a validated building model into the Next3D workspace",
                description =
                    "Validate and publish the supplied v2 building model into Next3D's own local architectural workspace. Creates a hash-pinned project revision and a semantic scene index for the internal renderer. This operation does not call AutoCAD, Revit, FreeCAD or BIMCraft, does not export a file, and does not certify code compliance or professional approval. Every published revision remains a review candidate with native_application_commands_used=false.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        building_model_json = new { type = "string", minLength = 2, maxLength = 16777216 }
                    },
                    required = new[] { "building_model_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = false, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_architectural_workspace_project",
                title = "Load a Next3D architectural workspace project or revision",
                description =
                    "Read the current or selected historical revision of a Next3D-local architectural workspace project, including its original v2 semantic model, geometry validation result and internal scene index. No external application is contacted.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        project_id = new { type = "string", minLength = 1, maxLength = 80, pattern = "^[A-Za-z0-9_-]+$" },
                        revision = new { type = "integer", minimum = 1 }
                    },
                    required = new[] { "project_id" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_architectural_workspace_plan_view",
                title = "Render an internal Next3D floor-plan view",
                description =
                    "Generate a read-only SVG floor-plan review drawing directly from a saved Next3D semantic building-model v2 revision. Supports polygon and multipolygon room boundaries, holes, tolerance-sampled arcs/Bezier/NURBS, wall centreline strokes, door/window opening symbols, voids and same-coordinate-frame straight x/y grids. Wall-solid offsets, interactive WPF viewport editing, furniture symbols, stairs, sections, elevations, reflected ceiling plans and 3D rendering are not included in this v1 renderer. The SVG is a review view, not construction documentation or code approval.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        project_id = new { type = "string", minLength = 1, maxLength = 80, pattern = "^[A-Za-z0-9_-]+$" },
                        building_id = new { type = "string", minLength = 1, maxLength = 120 },
                        level_id = new { type = "string", minLength = 1, maxLength = 120 },
                        revision = new { type = "integer", minimum = 1 }
                    },
                    required = new[] { "project_id", "building_id", "level_id" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_architectural_workspace_schedules",
                title = "Generate model-derived architectural schedules",
                description =
                    "Generate read-only level, room, wall, door/window, furniture/fixture, vertical-circulation, floor/ceiling, roof and facade schedules from a saved Next3D semantic model revision. Net room areas are taken only from the canonical geometry validator's polygon areas after holes. The schedules preserve model dimension/approval status and list missing door clear widths, hinged-door swing envelopes, unregistered room profiles and undefined wall layer stacks. They do not infer missing dimensions, product performance, code compliance or professional approval.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        project_id = new { type = "string", minLength = 1, maxLength = 80, pattern = "^[A-Za-z0-9_-]+$" },
                        revision = new { type = "integer", minimum = 1 }
                    },
                    required = new[] { "project_id" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.preview_architectural_workspace_edit",
                title = "Preview a revision-bound architectural workspace edit",
                description =
                    "Prepare, but do not save, a typed edit batch against the current Next3D project revision and model hash. Supported operations are rename_space, replace_space_geometry, move_opening, resize_opening, set_wall_thickness, move_grid_axis, add_space_component, replace_space_component_geometry, set_space_component_vertical_extent, remove_space_component, set_door_swing_clearance_geometry and clear_door_swing_clearance_geometry. Room furniture/fixture edits remain profile-bound and must pass the canonical v2 geometry, parent-space containment and declared clearance checks. Returns a change summary, before/after hashes and an exact approval phrase. Preview expires after 15 minutes or an MCP server restart. This does not assess code compliance or structural adequacy.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        request_json = new { type = "string", minLength = 2, maxLength = 2097152 }
                    },
                    required = new[] { "request_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = false, openWorldHint = false }
            },
            new
            {
                name = "nextai.apply_architectural_workspace_edit",
                title = "Apply an explicitly approved Next3D architectural edit",
                description =
                    "Create a new Next3D workspace revision from a previously validated edit preview. Requires the exact project ID, preview ID and approval phrase returned by preview_architectural_workspace_edit. The edit is rejected if the preview expires, the MCP server restarts, or the current revision/model hash differs from the preview base. Never call this tool unless the user has explicitly approved that exact preview.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        project_id = new { type = "string", minLength = 1, maxLength = 80 },
                        preview_id = new { type = "string", minLength = 32, maxLength = 32 },
                        approval_phrase = new { type = "string", minLength = 38, maxLength = 38 }
                    },
                    required = new[] { "project_id", "preview_id", "approval_phrase" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = false, destructiveHint = true, idempotentHint = false, openWorldHint = false }
            },
            new
            {
                name = "nextai.list_architectural_workspace_projects",
                title = "List local Next3D architectural workspace projects",
                description = "List Next3D-local architecture projects and their current revision hashes. This does not enumerate or open external CAD/BIM documents.",
                inputSchema = new { type = "object", properties = new Dictionary<string, object>(), additionalProperties = false },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_architectural_component_profiles",
                title = "Get Next3D internal architectural component profiles",
                description =
                    "Return draft semantic component profiles for walls/assemblies, doors, windows, stair forms, floor build-ups, roof forms, facade systems and suspended ceilings. Profiles define geometry intent, nominal/soft dimensions where appropriate, layer stacks, parameters, dependencies and quality checks. Numeric values are non-statutory, require project confirmation, and are not code limits or structural sizing. These profiles guide construction inside Next3D; they are not commands for external CAD/BIM products.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        component_type = new { type = "string", minLength = 1, maxLength = 80 }
                    },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_architectural_component_profile",
                title = "Get one Next3D architectural component profile",
                description =
                    "Resolve a component_profile_id or a documented alias such as external_masonry_cavity_wall, bathroom_privacy_door, dog_leg_stair, gable_roof_architectural_form or wet_area_floor_build_up. Return construction geometry, layer intent, parameters, dependencies, quality checks and unresolved source requirements.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        component_profile_id = new { type = "string", minLength = 1, maxLength = 120 }
                    },
                    required = new[] { "component_profile_id" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.review_architectural_design_quality",
                title = "Review preliminary architectural design quality",
                description =
                    "Run a read-only preliminary architectural design-quality screen after the canonical v2 geometry/semantic validator. Checks exact room-profile matching and draft area guidance, declared daylight/window relationships, operable-window preferences, door clear-opening data, explicit door-swing evidence, furniture/clearance warnings, and whether external/party/compartment wall layer stacks are modelled. Missing confirmed jurisdiction, approving authority, exact code edition or amendment disposition blocks code-aware review. This screen calculates no aggregate score and cannot compensate for a blocker with unrelated good results. It does not perform statutory code compliance, fire/egress calculations, accessibility calculations, daylight simulation, thermal/acoustic/moisture calculations, structural design or professional approval. All unassessed gates remain explicit.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        building_model_json = new { type = "string", minLength = 2, maxLength = 1000000 }
                    },
                    required = new[] { "building_model_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.architectural_building_model_v2_contract",
                title = "Get the semantic architectural building model v2 contract",
                description =
                    "Return the host-independent v2 architectural building schema for multiple buildings, polygon/multipolygon floor plates and spaces, interior holes, line/arc/cubic-Bezier/rational-NURBS boundary curves, coordinate frames and transforms, orthogonal/rotated/skewed/radial/freeform grids, semantic walls, hosted openings, voids, level links and vertical routes. Use this for non-rectangular/curved design intent. The v2 host-neutral validator exists in adapters/universal-host/architectural_building_model_v2.py, but native v2 compilation and four-host acceptance are not yet complete. Do not submit this v2 payload to v1 request_building_model or request_floor_plan; keep it review-only and mutation_permitted=false.",
                inputSchema = new { type = "object", properties = new Dictionary<string, object>(), additionalProperties = false },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.validate_architectural_building_model_v2",
                title = "Validate semantic architectural building model v2 geometry",
                description =
                    "Run deterministic Next3D runtime validation on a proposed architectural building-model v2 JSON document. Checks project identity and uncertainty disposition, coordinate-frame chains and rigid transforms, polygon/multipolygon and line/arc/cubic-Bezier/rational-NURBS boundary topology at the declared geometry tolerance, site/building/level containment, grids, space areas and overlap, adjacency/separation, wall paths, hosted opening ranges and conflicts, voids and cross-level stair/vertical-route links, plus per-level circulation connectivity from modeled doors, explicit open_connections and the user-confirmed circulation_origin_space_id. Reports missing origins and unreachable rooms without inventing missing doors or passages. A connected graph is not proof of route clearances, accessibility or fire escape. Returns a geometry/semantic result only. It does not assess local building codes, fire/life safety, accessibility, daylight, architectural quality, structural adequacy or native host execution. It cannot authorise mutation.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        building_model_json = new { type = "string", minLength = 2, maxLength = 1000000 }
                    },
                    required = new[] { "building_model_json" },
                    additionalProperties = false
                },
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
                name = "nextai.inspect_building_execution_plan",
                title = "Inspect building plan against live native tools",
                description = "Read-only preflight. Validates shared building intent, compiles the architectural payload where supported, and returns exact live architecture and MEP tool IDs, hashes and schemas. Never queues actions or treats missing tools as supported. BIMCraft uses only its live host-specific tools.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        host = hostSchema,
                        building_model_json = new { type = "string", minLength = 2, maxLength = 65536 }
                    },
                    required = new[] { "host", "building_model_json" },
                    additionalProperties = false
                },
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
                name = "nextai.get_native_view_snapshot",
                title = "See the actual FreeCAD native viewport",
                description =
                    "Return the latest PNG captured from the currently connected FreeCAD GUI viewport. The image is hash-checked and bound to the live FreeCAD application version, session and document. Capture does not change the camera, selection or model. " +
                    "This first visual-feedback adapter is FreeCAD only; AutoCAD, Revit and BIMCraft viewport-image bridges are not yet implemented.",
                inputSchema = new
                {
                    type = "object",
                    properties = new { host = new { type = "string", @enum = new[] { "freecad" } } },
                    required = new[] { "host" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.select_sketch_image",
                title = "Select a local sketch image",
                description = "Open a local Windows file picker for the user to select a PNG/JPEG floor-plan sketch. NextAI stores its file name, byte length and locally computed SHA-256. The image bytes remain on this computer until the connected MCP client separately calls nextai.get_active_sketch_image. Requires an interactive Windows desktop session.",
                inputSchema = new { type = "object", properties = new Dictionary<string, object>(), additionalProperties = false },
                annotations = new { readOnlyHint = false, destructiveHint = false, idempotentHint = false, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_active_sketch_image",
                title = "Share the selected sketch with the reasoning model",
                description = "Read the currently selected local sketch, recompute and verify its SHA-256, then return its actual PNG/JPEG bytes as an MCP image content block to this connected MCP client. Calling this tool explicitly shares the selected image with the connected reasoning model. Copy source_ref and sha256 from structuredContent into nextai.sketch-observation.v1.",
                inputSchema = new { type = "object", properties = new Dictionary<string, object>(), additionalProperties = false },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.sketch_observation_contract",
                title = "Get the sketch observation input contract",
                description = "Return the exact versioned observation schema for vector strokes extracted from a hand-drawn image by a vision model or human trace. The source image hash/path and user-confirmed calibration are required; this contract does not claim that this server performs image segmentation.",
                inputSchema = new { type = "object", properties = new Dictionary<string, object>(), additionalProperties = false },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.preview_sketch_geometry",
                title = "Calibrate and snap sketch stroke geometry",
                description = "Deterministically convert a nextai.sketch-observation.v1 vector trace into millimetre geometry: optional user-confirmed perspective rectification, known-dimension scale calibration, top-left to lower-left conversion, endpoint clustering, near-horizontal/vertical alignment, duplicate removal and topology warnings. It polygonizes already-connected wall-centreline loops into review-only closed room-boundary candidates, without assigning room names or uses. T-junctions must be represented by explicit trace vertices; crossings and open loops remain warnings. Door/window/dimension/annotation strokes are preserved separately. This tool does not identify pixels, generate native objects or permit mutation.",
                inputSchema = new
                {
                    type = "object",
                    properties = new { sketch_observation_json = new { type = "string", minLength = 2, maxLength = 512000 } },
                    required = new[] { "sketch_observation_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.request_building_model",
                title = "Compile a shared building design and request native drawing",
                description =
                    "Accept a complete nextai.building-model-intent.v1 design, validate its levels, floor plans, dimensions, uncertainty register, stair coordination and host limitations, " +
                    "translate it into the selected native host's multi-storey payload, then submit one approval-gated native create_floor_plan action. " +
                    "Host modes: AutoCAD editable 2D storey-plan sets and 2D stair details; Revit native multi-storey levels/walls/Rooms/hosted openings plus optional floor slabs, slab voids/stair wells and flat/gable footprint roofs in three_dimensional_massing mode. The Revit building compiler still emits 2D stair plan details, while a separate live revit.create_stair action creates native straight or dog-leg 3D stair runs after the base/top levels exist; FreeCAD native 3D multi-storey walls/slabs/voids/stairs/roof; BIMCraft native command script for levels/walls/floors/rooms/openings/stairs/slab holes/flat or gable roofs (confirmed stair run_path required). " +
                    "MEP is proposed separately and is not yet verified as coordinated or engineering-solved. Unknown or assumed critical values must be clarified first. It never bypasses local Windows approval.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        host = hostSchema,
                        building_model_json = new { type = "string", minLength = 100, maxLength = 65536 },
                        action_summary = new { type = "string", minLength = 1, maxLength = 800 }
                    },
                    required = new[] { "host", "building_model_json", "action_summary" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = false, destructiveHint = false, idempotentHint = false, openWorldHint = false }
            },
            new
            {
                name = "nextai.request_floor_plan",
                title = "Submit a complete native floor plan for local approval",
                description =
                    "Submit a complete single-storey floor plan to the exact live create_floor_plan tool on AutoCAD, Revit or FreeCAD. " +
                    "Use nextai.floor_plan_contract, then inspect nextai.list_native_tools and copy that host's exact tool schema hash. For BIMCraft, use nextai.request_building_model with the shared multi-storey intent contract instead of this single-storey shortcut. " +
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
                name = "nextai.propose_floor_plan_edit",
                title = "Propose an approval-bound AutoCAD floor-plan edit",
                description =
                    "Prepare a complete single-storey replacement for a previously verified NextAI AutoCAD floor-plan receipt. The source receipt, active DWG, native object IDs and ModelSpace revision are bound into a compressed one-use permit. This tool only creates a pending local approval request: it does not edit the DWG. NextAI Desktop shows the replacement summary; only after the Windows user approves does the local approval bridge finalize the permit and queue autocad.apply_floor_plan_edit. The AutoCAD adapter rechecks the active document/revision, replaces only receipt-owned objects in one DWG transaction, verifies new objects and the resulting revision before commit, and supports guarded undo. Revit, FreeCAD and BIMCraft are not handled by this first edit route.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        target_request_id = new { type = "string", pattern = "^[0-9a-fA-F]{32}$" },
                        after_floor_plan_json = new { type = "string", minLength = 2, maxLength = 500000 },
                        action_summary = new { type = "string", minLength = 1, maxLength = 800 }
                    },
                    required = new[] { "target_request_id", "after_floor_plan_json", "action_summary" },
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
                name = "nextai.request_native_action_sequence",
                title = "Request a complete native drawing sequence for local approval",
                description =
                    "Submit an ordered sequence of 1–256 typed operations for one connected native CAD/BIM host. " +
                    "Every step is validated against the exact live host tool ID, schema hash and argument schema before the proposal is saved. " +
                    "NextAI Desktop shows the complete sequence for one Windows approval, then executes one operation at a time and waits for a successful verified native receipt before continuing. " +
                    "The sequence is not atomic: earlier verified operations remain if a later operation fails. This tool does not itself edit the model.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        host = hostSchema,
                        actions = new
                        {
                            type = "array",
                            minItems = 1,
                            maxItems = 256,
                            items = new
                            {
                                type = "object",
                                properties = new
                                {
                                    tool_id = new { type = "string", minLength = 1, maxLength = 240 },
                                    schema_hash = new { type = "string", pattern = "^[a-fA-F0-9]{64}$" },
                                    arguments = new { type = "object" },
                                    action_summary = new { type = "string", minLength = 1, maxLength = 800 }
                                },
                                required = new[] { "tool_id", "schema_hash", "arguments", "action_summary" },
                                additionalProperties = false
                            }
                        }
                    },
                    required = new[] { "host", "actions" },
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
            },
            new
            {
                name = "nextai.get_architectural_governance",
                title = "Get the installed Next3D architectural governance framework",
                description =
                    "Return the model-independent architectural governance framework, 24 rulebook modules, initial building typology IDs and draft-invariant lifecycle. This is installed Next3D system guidance, not model weights. Always retrieve it before architectural generation or editing. It does not grant native mutation authority or certify code compliance.",
                inputSchema = new { type = "object", properties = new Dictionary<string, object>(), additionalProperties = false },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_architectural_rulebook",
                title = "Get one governed architectural rulebook module",
                description =
                    "Return the selected AR-01..AR-24 module, its repository implementation status and the currently registered core invariants for that module. Optionally bind the lookup to a building typology. Draft or partial rules are not active compliance rules; missing active requirements remain unresolved.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        rulebook_id = new { type = "string", pattern = "^AR-[0-9]{2}$" },
                        building_type_id = new { type = "string", minLength = 1, maxLength = 80 }
                    },
                    required = new[] { "rulebook_id" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_building_typology",
                title = "Get a specialist building-type and occupancy entry",
                description =
                    "Return one building-type catalogue entry and its associated architectural rulebook modules. Initial catalogue entries are not complete specialist packs; unresolved code, occupancy, fire, accessibility and operational requirements must not be assumed satisfied.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        building_type_id = new { type = "string", minLength = 1, maxLength = 80 }
                    },
                    required = new[] { "building_type_id" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_engineering_playbook",
                title = "Get the shared Next3D engineering playbook",
                description =
                    "Return Next3D's installed, versioned engineering drawing principles for the selected discipline. " +
                    "This resource belongs to the Next3D operator system, not to the downloadable NextAI model weights. " +
                    "Any connected reasoning provider—including an external model when the local student is absent—can call this tool and receive the same architecture, structural, electrical, plumbing, HVAC/MEP or mechanical rules. " +
                    "It includes source/uncertainty rules, exact project-selected code profiles, host-independent contracts and native execution boundaries. " +
                    "The structural playbook deliberately assigns numerical design to the user-selected external calculation model and independent engineer review; NextAI does not calculate or self-approve. " +
                    "This tool returns guidance only; it does not approve, transmit project data or mutate a native model.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        discipline = new
                        {
                            type = "string",
                            @enum = new[] { "architecture", "structural", "electrical", "plumbing", "hvac_mep", "mechanical", "all" }
                        }
                    },
                    required = new[] { "discipline" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.structural_workflow_contract",
                title = "Get NextAI structural design structural design rules",
                description = "Return the mandatory structural workflow for the standalone NextAI workspace, including scope patterns, input requirements, reinforcement groups and code-profile selectors. AutoCAD, Revit, FreeCAD and BIMCraft are architecture-only native integrations in this release; native structural/rebar mutation is deferred. The contract contains no design sizes or calculated values.",
                inputSchema = new { type = "object", properties = new Dictionary<string, object>(), additionalProperties = false },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_structural_member_design_route",
                title = "Get the Next3D structural member design route",
                description = "Returns the Next3D-owned calculation workflow for columns, beams, and solid/flat/waffle/ribbed slabs: required source inputs, classifications, analysis effects, design checks, reinforcement groups, diagrams and drawing outputs. It performs no numerical calculation, does not invent load factors and does not approve a design.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        member_type = new { type = "string", @enum = new[] { "column", "beam", "slab" } },
                        slab_system_type = new { type = "string", @enum = new[] { "solid", "flat", "waffle", "ribbed" } }
                    },
                    required = new[] { "member_type" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.get_structural_calculation_method_library",
                title = "Look up verified structural calculation methods for the selected code edition",
                description = "Returns only method packs admitted by Next3D for the exact selected code profile, concrete standard title, edition, National Annex/local adoption and member family. For generic national-implementation or project-selected profiles, supply the exact project-authority standard_title. Each pack must bind clauses, equations, tables, applicability, input units/ranges, load factors, calculation steps, independent verification examples, reinforcement groups and drawing outputs. An empty result means no code-verified method is installed; it is not permission to invent formulas or factors.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        code_profile_id = new { type = "string", minLength = 1 },
                        edition = new { type = "string", minLength = 1 },
                        national_annex_id = new { type = "string" },
                        national_annex_edition = new { type = "string" },
                        member_family = new { type = "string", @enum = new[] { "column", "beam", "solid_slab", "flat_slab", "waffle_slab", "ribbed_slab" } },
                        standard_title = new { type = "string", minLength = 1 }
                    },
                    required = new[] { "code_profile_id", "edition" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.classify_column_stability",
                title = "Classify source-reviewed column bracing and code-bound slenderness",
                description = "Uses an engineer-reviewed global frame stability report to classify bracing independently about X and Y, then applies the exact selected code edition's verified column effective-length factor and short-column slenderness limit from Next3D's admitted method library. It never infers bracing from architectural appearance. If required analysis or verified method-pack evidence is absent, it returns a blocked/clarification state and no short/slender label.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        column_stability_json = new { type = "string", minLength = 2, maxLength = 65536 }
                    },
                    required = new[] { "column_stability_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.classify_column_action_state",
                title = "Classify source-bound axial and biaxial column actions",
                description = "Reads numerical NEd/MxEd/MyEd action results by exact load combination, section and station, with source-bound axis conventions and tolerances. It distinguishes concurrent biaxial actions from separate X/Y uniaxial states at different combinations or stations. It does not infer numerical moments from an image, solve the column or size reinforcement.",
                inputSchema = new
                {
                    type = "object",
                    properties = new { column_actions_json = new { type = "string", minLength = 2, maxLength = 65536 } },
                    required = new[] { "column_actions_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.classify_beam_action_envelope",
                title = "Classify source-bound beam sagging, hogging, shear and torsion actions",
                description = "Classifies numerical beam MEd/VEd/TEd/NEd/deflection records by exact code basis, load combination, source span, section and station. It checks continuous-span support connectivity, explicit cantilever root/free-end stations, moment sign convention and torsion assessment consistency. It labels indicative bottom/top tension zones only; it does not calculate design resistance, deflection acceptance or reinforcement sizes.",
                inputSchema = new { type = "object", properties = new { beam_actions_json = new { type = "string", minLength = 2, maxLength = 65536 } }, required = new[] { "beam_actions_json" }, additionalProperties = false },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.classify_slab_panel_behaviour",
                title = "Classify a source-backed slab panel before structural calculation",
                description = "Next3D deterministically classifies supported regular rectangular panels as one-way, two-way or cantilever from measured clear spans and all four source-backed edge conditions. Four-edge panels require an engineer-reviewed, source-hashed project-code ratio criterion. Panels with openings, irregular geometry, unknown supports or unsupported edge topology are blocked or escalated. Returns the exact moment regions, reinforcement groups and checks required by that classification. This tool performs no numerical structural design, code certification, engineering approval or native mutation.",
                inputSchema = new
                {
                    type = "object",
                    properties = new { panel_json = new { type = "string", minLength = 2, maxLength = 32768 } },
                    required = new[] { "panel_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.prepare_workspace_structural_project",
                title = "Validate a standalone structural project brief and return its source hash",
                description = "Validate the user's standalone structural project brief before any external reasoning call. Requires a millimetre coordinate system, simple footprint polygon, strictly ordered explicit floor/roof elevations, jurisdiction/code/edition, structural system, selected provider/model and explicit data-sharing consent. Returns the exact SHA-256 of the submitted project_json plus the accepted envelope/level facts. Give that exact hash and the same unmodified brief to the selected external model; its concept must echo the hash and provider/model IDs. This only prepares a conceptual workspace brief; it does not calculate or approve a design and does not contact the external provider itself.",
                inputSchema = new
                {
                    type = "object",
                    properties = new { project_json = new { type = "string", minLength = 2, maxLength = 2097152 } },
                    required = new[] { "project_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.publish_workspace_structural_concept",
                title = "Publish a conceptual structural layout in the standalone workspace",
                description = "Publish an external-model-proposed conceptual beam/column/slab layout to the black standalone NextAI workspace. Requires a complete user-supplied project brief with an explicit millimetre footprint, ordered level elevations, selected design code/edition, selected external model and explicit data-sharing consent. The candidate must bind to the exact brief SHA-256 and model identity. Next3D validates geometry bounds, member dimensions, level/footprint placement and finite mesh coordinates, then renders a draft-only workspace scene. This does not run structural calculations, verify code compliance, approve a design, issue construction information or create/modify native AutoCAD, Revit, FreeCAD or BIMCraft objects.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        project_json = new { type = "string", minLength = 2, maxLength = 2097152 },
                        concept_json = new { type = "string", minLength = 2, maxLength = 16777216 }
                    },
                    required = new[] { "project_json", "concept_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = false, destructiveHint = false, idempotentHint = false, openWorldHint = false }
            },
            new
            {
                name = "nextai.workspace_structural_scene_status",
                title = "Inspect the saved standalone structural draft scene",
                description = "Read the locally persisted NextAI workspace structural scene and report its member/bar-path counts and draft-only status. This scene is independent of AutoCAD, Revit, FreeCAD and BIMCraft; it does not read or modify a native document.",
                inputSchema = new { type = "object", properties = new { }, additionalProperties = false },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.publish_workspace_structural_scene",
                title = "Publish a validated structural drawing intent to the standalone workspace",
                description = "Re-run Next3D structural brief/candidate validation, then atomically persist the resulting workspace-only draft scene for the black standalone viewport. The scene stores source hashes, structural member facts and explicit 3D millimetre reinforcement centre-lines. It does not calculate a design, certify a result, approve construction, create native CAD/BIM objects or queue any action in AutoCAD, Revit, FreeCAD or BIMCraft. Publication remains blocked whenever candidate validation or the verified method-pack gate fails.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        design_brief_json = new { type = "string", minLength = 2, maxLength = 65536 },
                        candidate_json = new { type = "string", minLength = 2, maxLength = 65536 }
                    },
                    required = new[] { "design_brief_json", "candidate_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = false, destructiveHint = false, idempotentHint = false, openWorldHint = false }
            },
            new
            {
                name = "nextai.clear_workspace_structural_scene",
                title = "Clear the saved standalone structural draft scene",
                description = "Remove the locally persisted workspace structural draft scene. This does not touch any native CAD/BIM document, model or file.",
                inputSchema = new { type = "object", properties = new { }, additionalProperties = false },
                annotations = new { readOnlyHint = false, destructiveHint = true, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.validate_structural_design_brief",
                title = "Check a structural design brief before external reasoning",
                description = "Read-only validation of the actual host/document snapshot, native levels, building type, measured footprint/spans, structural system, selected code/edition, loads, materials, external provider/model and explicit data-sharing consent. Foundation/retaining scopes require engineer-reviewed soil-report inputs with source hash, page, unit and test-method provenance. Does not call a cloud model or mutate the native project.",
                inputSchema = new
                {
                    type = "object",
                    properties = new { design_brief_json = new { type = "string", minLength = 2, maxLength = 65536 } },
                    required = new[] { "design_brief_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.validate_structural_calculation_candidate",
                title = "Check a returned structural calculation package",
                description = "Validate an external model's draft structural package against the original brief, provider/model identity, native document hash, code-basis hash, requested scopes, Next3D-classified slab behaviour, classification-specific unit-bearing moment regions, checks, reinforcement groups and complete 3D bar paths/layouts. Reports structural completeness only, never solver correctness, code compliance or professional approval.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        design_brief_json = new { type = "string", minLength = 2, maxLength = 65536 },
                        candidate_json = new { type = "string", minLength = 2, maxLength = 65536 }
                    },
                    required = new[] { "design_brief_json", "candidate_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.prepare_structural_drawing_intent",
                title = "Prepare structural drawing intent inside the standalone NextAI workspace",
                description = "Convert a structurally complete draft candidate into a reviewable workspace-only package of structural members and 3D bar centre-lines in millimetres. This does not create native CAD/BIM objects and must never be routed to AutoCAD, Revit, FreeCAD or BIMCraft. Native structural and rebar mutation is deferred in this release.",
                inputSchema = new
                {
                    type = "object",
                    properties = new
                    {
                        design_brief_json = new { type = "string", minLength = 2, maxLength = 65536 },
                        candidate_json = new { type = "string", minLength = 2, maxLength = 65536 }
                    },
                    required = new[] { "design_brief_json", "candidate_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.build_structural_sheet_register",
                title = "Prepare the structural drawing and schedule list",
                description = "Build a draft structural sheet register from confirmed scopes and exact native level IDs: design basis, setting out, global load path, and level-specific slab/beam/column plans and details plus foundations/stairs/retaining structures as requested. It lists outputs; it does not claim any sheet has been drawn.",
                inputSchema = new
                {
                    type = "object",
                    properties = new { design_brief_json = new { type = "string", minLength = 2, maxLength = 65536 } },
                    required = new[] { "design_brief_json" },
                    additionalProperties = false
                },
                annotations = new { readOnlyHint = true, destructiveHint = false, idempotentHint = true, openWorldHint = false }
            },
            new
            {
                name = "nextai.build_4d_construction_schedule",
                title = "Build the 4D construction schedule",
                description = "Create a dependency-checked construction schedule with native element links, equipment IDs, crew counts and one explicit production role per activity. Optional declared crew/equipment capacities enable deterministic earliest-feasible-start resource levelling. User-reported progress_percent and progress_updated_at_utc are carried through; planned dates never infer actual progress. Returns a draft schedule, not a rendered animation or approved programme.",
                inputSchema = new
                {
                    type = "object",
                    properties = new { schedule_json = new { type = "string", minLength = 2, maxLength = 65536 } },
                    required = new[] { "schedule_json" },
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
            "nextai.geometry_design_contract" => LoadGeometryDesignIntentSchema(),
            "nextai.inspect_geometry_design" => InspectGeometryDesign(arguments),
            "nextai.compile_geometry_design" => CompileGeometryDesign(arguments),
            "nextai.validate_architectural_building_model_v2" => ArchitecturalBuildingModelV2Validator.Validate(
                GetRequiredString(arguments, "building_model_json")),
            "nextai.review_architectural_design_quality" => ArchitecturalDesignQualityReview.Review(
                GetRequiredString(arguments, "building_model_json")),
            "nextai.publish_architectural_workspace_model_v2" => ArchitecturalWorkspaceProjectStore.Publish(
                GetRequiredString(arguments, "building_model_json")),
            "nextai.get_architectural_workspace_project" => ArchitecturalWorkspaceProjectStore.GetProject(
                GetRequiredString(arguments, "project_id"), GetInt(arguments, "revision", 0)),
            "nextai.get_architectural_workspace_plan_view" => ArchitecturalWorkspaceProjectStore.GetPlanView(
                GetRequiredString(arguments, "project_id"),
                GetRequiredString(arguments, "building_id"),
                GetRequiredString(arguments, "level_id"),
                GetInt(arguments, "revision", 0)),
            "nextai.get_architectural_workspace_schedules" => ArchitecturalWorkspaceScheduleService.GetSchedules(
                GetRequiredString(arguments, "project_id"),
                GetInt(arguments, "revision", 0)),
            "nextai.preview_architectural_workspace_edit" => ArchitecturalWorkspaceEditService.Preview(
                GetRequiredString(arguments, "request_json")),
            "nextai.apply_architectural_workspace_edit" => ArchitecturalWorkspaceEditService.Apply(
                GetRequiredString(arguments, "project_id"),
                GetRequiredString(arguments, "preview_id"),
                GetRequiredString(arguments, "approval_phrase")),
            "nextai.list_architectural_workspace_projects" => ArchitecturalWorkspaceProjectStore.ListProjects(),
            "nextai.get_architectural_component_profiles" => ArchitecturalComponentProfileCatalog.GetProfilesByType(
                GetString(arguments, "component_type")),
            "nextai.get_architectural_component_profile" => ArchitecturalComponentProfileCatalog.GetProfile(
                GetRequiredString(arguments, "component_profile_id")),
            "nextai.get_architectural_space_profiles" => ArchitecturalSpaceProgramCatalog.GetCatalogue(),
            "nextai.get_architectural_space_profile" => ArchitecturalSpaceProgramCatalog.GetProfile(
                GetRequiredString(arguments, "profile_id")),
            "nextai.resolve_architectural_space_program" => ArchitecturalSpaceProgramCatalog.ResolveProgram(
                GetRequiredString(arguments, "request_json")),
            "nextai.get_architectural_design_brief_schema" => ArchitecturalDesignBriefSchema.Get(),
            "nextai.assess_architectural_design_brief" => ArchitecturalBriefIntakeService.Assess(
                GetRequiredString(arguments, "brief_json")),
            "nextai.generate_architectural_parametric_geometry" => ArchitecturalParametricGeometry.Generate(
                GetRequiredString(arguments, "request_json")),
            "nextai.solve_orthogonal_polygonal_space_plan" => ArchitecturalOrthogonalPolygonPlanner.Solve(
                GetRequiredString(arguments, "request_json")),
            "nextai.validate_architectural_design_review" => ArchitecturalDesignReviewValidator.Validate(
                GetRequiredString(arguments, "review_json")),
            "nextai.get_architectural_design_quality_rubric" => ArchitecturalDesignQualityRubric.Get(),
            "nextai.get_architectural_design_language_catalogue" => ArchitecturalDesignLanguageCatalog.GetCatalogue(),
            "nextai.get_architectural_design_language_profile" => ArchitecturalDesignLanguageCatalog.GetProfile(
                GetRequiredString(arguments, "design_language_id")),
            "nextai.get_sports_venue_space_programme" => SportsVenueSpaceProgramCatalog.GetCatalogue(),
            "nextai.get_sports_venue_space_profile" => SportsVenueSpaceProgramCatalog.GetProfile(
                GetRequiredString(arguments, "profile_id")),
            "nextai.preview_stadium_oval_bowl_building_model_v2" => StadiumOvalBowlModelCompiler.Preview(
                GetRequiredString(arguments, "request_json")),
            "nextai.plan_stadium_oval_bowl" => StadiumOvalBowlPlanner.Plan(
                GetRequiredString(arguments, "request_json")),
            "nextai.plan_stadium_architecture" => StadiumArchitecturePlanner.Plan(
                GetRequiredString(arguments, "request_json")),
            "nextai.architectural_building_model_v2_contract" => LoadArchitecturalBuildingModelV2Schema(),
            "nextai.building_model_contract" => BuildingModelContract(),
            "nextai.get_native_view_snapshot" => throw new InvalidOperationException("Native viewport snapshots must use the MCP image content route."),
            "nextai.select_sketch_image" => SketchImageSource.SelectImage(),
            "nextai.sketch_observation_contract" => LoadSketchObservationSchema(),
            "nextai.preview_sketch_geometry" => PreviewSketchGeometry(arguments),
            "nextai.request_building_model" => RequestBuildingModel(arguments),
            "nextai.native_capability_catalog" => NativeCapabilityCatalog(arguments),
            "nextai.inspect_building_execution_plan" => InspectBuildingExecutionPlan(arguments),
            "nextai.request_floor_plan" => RequestFloorPlan(arguments),
            "nextai.propose_floor_plan_edit" => ProposeFloorPlanEdit(arguments),

            "nextai.request_native_action" => RequestNativeAction(arguments),
            "nextai.request_native_action_sequence" => RequestNativeActionSequence(arguments),
            "nextai.action_status" => ActionStatus(GetRequiredString(arguments, "request_id")),
            "nextai.recent_native_receipts" => RecentNativeReceipts(
                RequiredHost(arguments),
                GetInt(arguments, "limit", 10)),
            "nextai.get_architectural_governance" => ArchitecturalGovernanceCatalog.GetGovernance(),
            "nextai.get_architectural_rulebook" => ArchitecturalGovernanceCatalog.GetRulebook(
                GetRequiredString(arguments, "rulebook_id"), GetString(arguments, "building_type_id")),
            "nextai.get_building_typology" => ArchitecturalGovernanceCatalog.GetBuildingTypology(
                GetRequiredString(arguments, "building_type_id")),
            "nextai.get_engineering_playbook" => EngineeringPlaybookCatalog.Get(GetRequiredString(arguments, "discipline")),
            "nextai.structural_workflow_contract" => StructuralDesignContract.WorkflowContract(),
            "nextai.get_structural_member_design_route" => EngineeringPlaybookCatalog.GetStructuralMemberDesignRoute(
                GetRequiredString(arguments, "member_type"), GetString(arguments, "slab_system_type")),
            "nextai.get_structural_calculation_method_library" => EngineeringPlaybookCatalog.GetStructuralCalculationMethodLibrary(
                GetRequiredString(arguments, "code_profile_id"),
                GetRequiredString(arguments, "edition"),
                GetString(arguments, "national_annex_id"),
                GetString(arguments, "national_annex_edition"),
                GetString(arguments, "member_family"),
                GetString(arguments, "standard_title")),
            "nextai.classify_column_stability" => StructuralDesignContract.ClassifyColumnStability(GetRequiredString(arguments, "column_stability_json")),
            "nextai.classify_column_action_state" => StructuralDesignContract.ClassifyColumnActionState(GetRequiredString(arguments, "column_actions_json")),
            "nextai.classify_beam_action_envelope" => StructuralDesignContract.ClassifyBeamActionEnvelope(GetRequiredString(arguments, "beam_actions_json")),
            "nextai.classify_slab_panel_behaviour" => StructuralDesignContract.ClassifySlabPanelBehaviour(GetRequiredString(arguments, "panel_json")),
            "nextai.validate_structural_design_brief" => StructuralDesignContract.ValidateDesignBrief(GetRequiredString(arguments, "design_brief_json")),
            "nextai.validate_structural_calculation_candidate" => StructuralDesignContract.ValidateCalculationCandidate(GetRequiredString(arguments, "design_brief_json"), GetRequiredString(arguments, "candidate_json")),
            "nextai.prepare_structural_drawing_intent" => StructuralDesignContract.PrepareWorkspaceDrawingIntent(GetRequiredString(arguments, "design_brief_json"), GetRequiredString(arguments, "candidate_json")),
            "nextai.prepare_workspace_structural_project" => WorkspaceStructuralSceneStore.PrepareProject(GetRequiredString(arguments, "project_json")),
            "nextai.publish_workspace_structural_concept" => WorkspaceStructuralSceneStore.PublishConcept(GetRequiredString(arguments, "project_json"), GetRequiredString(arguments, "concept_json")),
            "nextai.workspace_structural_scene_status" => WorkspaceStructuralSceneStore.Status(),
            "nextai.publish_workspace_structural_scene" => PublishWorkspaceStructuralScene(arguments),
            "nextai.clear_workspace_structural_scene" => new { status = WorkspaceStructuralSceneStore.Clear() ? "workspace_structural_scene_cleared" : "no_workspace_structural_scene", native_mutation_permitted = false },
            "nextai.build_structural_sheet_register" => StructuralDesignContract.BuildSheetRegister(GetRequiredString(arguments, "design_brief_json")),
            "nextai.build_4d_construction_schedule" => StructuralDesignContract.Build4DSchedule(GetRequiredString(arguments, "schedule_json")),
            _ => CallDiscoveredNativeTool(name, arguments)
        };
    }

    private static object PublishWorkspaceStructuralScene(JsonElement arguments)
    {
        string briefJson = GetRequiredString(arguments, "design_brief_json");
        string candidateJson = GetRequiredString(arguments, "candidate_json");
        object drawingIntent = StructuralDesignContract.PrepareWorkspaceDrawingIntent(briefJson, candidateJson);
        string drawingIntentJson = JsonSerializer.Serialize(drawingIntent);
        using JsonDocument prepared = JsonDocument.Parse(drawingIntentJson);
        if (!prepared.RootElement.TryGetProperty("status", out JsonElement status) ||
            status.GetString() != "workspace_structural_drawing_intent_prepared")
        {
            return new
            {
                status = "blocked",
                workspace_scene_published = false,
                structural_drawing_intent = prepared.RootElement.Clone(),
                native_mutation_permitted = false,
                gpu_or_external_submission_performed = false
            };
        }
        return WorkspaceStructuralSceneStore.Publish(drawingIntentJson);
    }

    private sealed record NativeToolInfo(
        string HostId,
        string ApplicationVersion,
        string ToolId,
        string Description,
        string SchemaHash,
        bool ReadOnly,
        JsonElement Schema);

    private sealed record BimCraftCommandInfo(
        string CommandId,
        string Parameters,
        string ParameterSchema,
        string RegistrationKind,
        bool? Undoable);

    private static List<BimCraftCommandInfo> ReadLiveBimCraftCommandCatalog()
    {
        using JsonDocument? status = HostHandoffStore.ReadConnectorStatus("bimcraft", maxAgeSeconds: 30);
        if (status is null ||
            !status.RootElement.TryGetProperty("native_ui_catalog", out JsonElement uiCatalog) ||
            uiCatalog.ValueKind != JsonValueKind.Object ||
            !uiCatalog.TryGetProperty("native_command_catalog", out JsonElement commandCatalog))
            return new List<BimCraftCommandInfo>();

        var commands = new Dictionary<string, BimCraftCommandInfo>(StringComparer.Ordinal);
        CollectBimCraftCommandRecords(commandCatalog, commands, 0);
        return commands.Values.OrderBy(command => command.CommandId, StringComparer.Ordinal).ToList();
    }

    private static void CollectBimCraftCommandRecords(
        JsonElement value,
        Dictionary<string, BimCraftCommandInfo> commands,
        int depth)
    {
        if (depth > 24) return;
        if (value.ValueKind == JsonValueKind.Object)
        {
            string id = GetString(value, "id").Trim();
            if (id.Length > 0 && id.Length <= 128)
            {
                string parameters = "";
                foreach (string key in new[] { "parameters", "params_doc", "params" })
                {
                    if (!value.TryGetProperty(key, out JsonElement parameterNode)) continue;
                    parameters = parameterNode.ValueKind switch
                    {
                        JsonValueKind.String => parameterNode.GetString() ?? "",
                        JsonValueKind.Object => parameterNode.GetRawText(),
                        _ => ""
                    };
                    if (parameters.Length > 0) break;
                }

                // Keep the upstream prose parameter description separate from any
                // optional provider-published JSON Schema. Conflating them would make
                // a schema fixture erase the live parameter evidence used by the
                // source-pinned NextAI contract compatibility check.
                string parameterSchema = "";
                if (value.TryGetProperty("parameter_schema", out JsonElement schemaNode))
                {
                    parameterSchema = schemaNode.ValueKind switch
                    {
                        JsonValueKind.String => schemaNode.GetString() ?? "",
                        JsonValueKind.Object => schemaNode.GetRawText(),
                        _ => ""
                    };
                }

                string registrationKind = GetString(value, "registration_kind");
                bool? undoable = value.TryGetProperty("undoable", out JsonElement undoNode) &&
                    undoNode.ValueKind is JsonValueKind.True or JsonValueKind.False
                        ? undoNode.GetBoolean()
                        : null;
                if (parameters.Length > 0 || parameterSchema.Length > 0 ||
                    registrationKind.Length > 0 || undoable.HasValue)
                    commands[id] = new BimCraftCommandInfo(
                        id, parameters, parameterSchema, registrationKind, undoable);
            }

            foreach (JsonProperty property in value.EnumerateObject())
                CollectBimCraftCommandRecords(property.Value, commands, depth + 1);
        }
        else if (value.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement child in value.EnumerateArray())
                CollectBimCraftCommandRecords(child, commands, depth + 1);
        }
    }

    private static bool HasJsonObjectParameterSchema(string parameters)
    {
        if (string.IsNullOrWhiteSpace(parameters)) return false;
        try
        {
            using JsonDocument schema = JsonDocument.Parse(parameters);
            JsonElement root = schema.RootElement;
            return root.ValueKind == JsonValueKind.Object &&
                GetString(root, "type") == "object" &&
                root.TryGetProperty("properties", out JsonElement properties) &&
                properties.ValueKind == JsonValueKind.Object;
        }
        catch (JsonException)
        {
            return false;
        }
    }

    private static string[] BimCraftCommandsForDiscipline(string discipline) => discipline switch
    {
        "electrical" => new[]
        {
            "wire", "wire_type", "circuit", "panel", "distribution_system",
            "cable_tray", "cabling", "conduit", "ground_conductor", "down_conductor", "voltage"
        },
        "mechanical" => new[] { "duct" },
        "plumbing" => new[]
        {
            "pipe", "water_size", "drain_size", "storm_size", "vent_size",
            "reservoir_size", "hydrant_size"
        },
        _ => Array.Empty<string>()
    };

    private static object[] DescribeBimCraftDisciplineCoverage(
        IEnumerable<string> requestedDisciplines,
        IReadOnlyCollection<BimCraftCommandInfo> commands)
    {
        var byId = commands.ToDictionary(command => command.CommandId, StringComparer.Ordinal);
        return requestedDisciplines.Select(discipline =>
        {
            string[] commandIds = BimCraftCommandsForDiscipline(discipline);
            BimCraftCommandInfo[] found = commandIds
                .Where(byId.ContainsKey)
                .Select(id => byId[id])
                .ToArray();
            var described = found.Select(command =>
            {
                bool nativeEdit = string.Equals(command.RegistrationKind, "edit", StringComparison.Ordinal);
                bool undoable = command.Undoable == true;
                bool typedParameters = HasJsonObjectParameterSchema(command.ParameterSchema);
                return new
                {
                    command_id = command.CommandId,
                    registration_kind = command.RegistrationKind,
                    undoable = command.Undoable,
                    parameter_description = command.Parameters,
                    parameter_schema_available = typedParameters,
                    parameter_schema_source = typedParameters ? "live_bimcraft_command_catalogue" : "not_published_by_live_bimcraft_command_catalogue",
                    typed_parameter_schema_available = typedParameters,
                    nextai_local_parameter_contract_available =
                        BimCraftMepCommandContracts.LiveContractCompatible(
                            command.Parameters, command.RegistrationKind, command.Undoable == true, command.CommandId),
                    nextai_native_route_eligible = nativeEdit && undoable &&
                        BimCraftMepCommandContracts.LiveContractCompatible(
                            command.Parameters, command.RegistrationKind, command.Undoable == true, command.CommandId),
                    direct_typed_execution_ready = nativeEdit && undoable && typedParameters
                };
            }).ToArray();
            bool executable = described.Any(command => command.nextai_native_route_eligible);
            return new
            {
                discipline,
                live_command_ids = found.Select(command => command.CommandId).ToArray(),
                commands = described,
                live_native_command_found = found.Length > 0,
                // Keep the native server's advertised parameter schema distinct
                // from NextAI's own source-pinned validation contract.
                direct_typed_execution_ready = described.Any(command => command.direct_typed_execution_ready),
                nextai_local_parameter_contract_ready = executable,
                nextai_native_route_eligible = executable,
                status = found.Length == 0
                    ? "no_matching_live_native_command"
                    : executable
                        ? "live_typed_edit_commands_available_but_not_coordinated"
                        : "live_command_catalogue_found_but_typed_execution_schema_unavailable"
            };
        }).ToArray();
    }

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
            string usage = NativeToolGuidance(tool.ToolId);
            result.Add(new
            {
                name = tool.ToolId,
                title = tool.ToolId,
                description =
                    $"LIVE NATIVE TOOL | Host: {tool.HostId} | Application version: {tool.ApplicationVersion} | " +
                    $"Concept: {category} | Search keywords: {string.Join(", ", keywords)} | " +
                    $"{tool.Description} | {usage}The input schema is the exact schema published by the connected host. " +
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

    private static object SummarizeObservedUiControls(JsonElement catalogue)
    {
        const int maximumControls = 250;
        var controls = new List<object>();
        bool truncated = false;

        if (catalogue.TryGetProperty("tabs", out JsonElement tabs) && tabs.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement tab in tabs.EnumerateArray())
            {
                string tabName = GetString(tab, "title");
                if (!tab.TryGetProperty("panels", out JsonElement panels) || panels.ValueKind != JsonValueKind.Array)
                    continue;
                foreach (JsonElement panel in panels.EnumerateArray())
                {
                    string panelName = GetString(panel, "title");
                    if (panel.TryGetProperty("items", out JsonElement items) && items.ValueKind == JsonValueKind.Array)
                        foreach (JsonElement item in items.EnumerateArray())
                            AddObservedUiItem(item, tabName, panelName, controls, ref truncated, maximumControls);
                }
            }
        }

        return new
        {
            controls,
            returned_count = controls.Count,
            maximum_count = maximumControls,
            truncated
        };
    }

    private static void AddObservedUiItem(
        JsonElement item,
        string tabName,
        string panelName,
        List<object> destination,
        ref bool truncated,
        int maximumControls)
    {
        if (destination.Count >= maximumControls)
        {
            truncated = true;
            return;
        }
        destination.Add(new
        {
            tab = tabName,
            panel = panelName,
            id = GetString(item, "id"),
            text = GetString(item, "text"),
            tooltip = GetString(item, "tooltip"),
            command_parameter = GetString(item, "command_parameter"),
            runtime_type = GetString(item, "runtime_type"),
            is_visible = GetBool(item, "is_visible"),
            is_enabled = GetBool(item, "is_enabled"),
            is_checkable = GetBool(item, "is_checkable")
        });
        if (item.TryGetProperty("children", out JsonElement children) && children.ValueKind == JsonValueKind.Array)
            foreach (JsonElement child in children.EnumerateArray())
                AddObservedUiItem(child, tabName, panelName, destination, ref truncated, maximumControls);
    }

    private static string NativeToolGuidance(string toolId)
    {
        if (toolId.EndsWith(".create_floor_plan", StringComparison.Ordinal))
            return "LOW-LEVEL HOST FLOOR-PLAN TOOL. For a shared multi-storey design brief on AutoCAD, Revit or FreeCAD, prefer nextai.request_building_model, which validates and compiles the common intent into this exact host schema. ";
        string leaf = toolId[(toolId.IndexOf('.') + 1)..];
        return leaf switch
        {
            "create_line" or "create_model_curve" or "create_detail_curve" or "create_draft_line" =>
                "Creates one native straight line/curve in the coordinate system declared by the schema. ",
            "create_polyline" or "create_draft_wire" =>
                "Creates an editable native polyline/wire from ordered vertices; closed controls whether the final point joins the first. ",
            "create_circle" or "create_draft_circle" =>
                "Creates one native circle using a centre and positive radius. ",
            "create_arc" =>
                "Creates one native arc using a centre, radius and start/end angles. ",
            "modify_line" or "modify_model_curve" or "modify_draft_line" =>
                "Edits the identified existing native line/curve; the schema identifies the target object and replacement geometry. ",
            "create_draft_dimension" =>
                "Creates a native dimension object from two measured points and a dimension-line location. ",
            "create_mep_schematic" =>
                "Creates an MEP schematic/documentation drawing, not a fully coordinated live routing system unless the host receipt explicitly confirms connected native services. ",
            "create_mechanical_part" =>
                "Creates only the controlled mechanical seed geometries accepted by the host schema; this is not a general-purpose mechanical part generator. ",
            "undo_native_action" =>
                "Requests a native undo of a previously receipted NextAI action identified in the arguments. ",
            "inspect_drawing" or "inspect_project" or "inspect_document" =>
                "Read-only inspection of the active native drawing/project/document. ",
            _ when toolId.StartsWith("bimcraft.", StringComparison.Ordinal) =>
                "Runtime-discovered BIMCraft command. Follow the exact command and parameter schema returned by the live tool; do not invent command names. ",
            _ => "Executes the native operation described by its exact input schema; do not infer additional geometry or side effects. "
        };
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
            "line", "curve", "segment", "polyline", "wire", "arc", "circle", "rectangle", "sketch", "constraint",
            "trim", "offset", "extend", "move", "copy", "rotate", "mirror", "undo",
            "dimension", "annotation", "sheet", "wall", "floor", "room", "door",
            "window", "stair", "roof", "level", "void", "solid", "mechanical", "part",
            "2d", "3d", "draft", "model", "detail", "plan", "building",
            "duct", "pipe", "cable", "conduit", "electrical", "plumbing", "hvac", "mep",
            "view", "section", "elevation", "save", "export", "inspect"
        };
        return tokens.Where(token => value.Contains(token, StringComparison.Ordinal))
            .Distinct(StringComparer.Ordinal)
            .ToArray();
    }

    private static string[] ValidateSharedBuildingIntentForPlanning(JsonElement model)
    {
        if (model.ValueKind != JsonValueKind.Object ||
            GetString(model, "contract_version") != "nextai.building-model-intent.v1" ||
            GetString(model, "schema_version") != "1.0.0" ||
            GetString(model, "units") != "mm")
            throw new InvalidDataException("Expected contract_version='nextai.building-model-intent.v1', schema_version='1.0.0', units='mm'.");

        if (!model.TryGetProperty("mutation_permitted", out JsonElement mutation) ||
            mutation.ValueKind != JsonValueKind.False)
            throw new InvalidDataException("A building intent never grants write permission. mutation_permitted must be the boolean false.");
        if (GetString(model, "planning_disposition") != "actions_proposed")
            throw new InvalidDataException("The building model still requires clarification. Resolve the uncertainty register before native execution planning.");

        if (!model.TryGetProperty("uncertainty_register", out JsonElement uncertainties) ||
            uncertainties.ValueKind != JsonValueKind.Array)
            throw new InvalidDataException("A complete uncertainty_register is required.");
        foreach (JsonElement item in uncertainties.EnumerateArray())
        {
            string status = GetString(item, "status");
            if (status is "unknown" or "assumed")
                throw new InvalidDataException(
                    $"'{GetString(item, "field")}' is {status}. Ask the listed clarification question before native execution planning: {GetString(item, "question")}");
        }

        if (!model.TryGetProperty("engineering", out JsonElement engineering) ||
            engineering.ValueKind != JsonValueKind.Object ||
            !engineering.TryGetProperty("services_requested", out JsonElement services) ||
            services.ValueKind != JsonValueKind.Array || services.GetArrayLength() == 0)
            throw new InvalidDataException("engineering.services_requested must be a non-empty array.");
        string[] requested = services.EnumerateArray()
            .Select(item => item.ValueKind == JsonValueKind.String ? (item.GetString() ?? "").Trim().ToLowerInvariant() : "")
            .Distinct(StringComparer.Ordinal).ToArray();
        string[] allowed = { "architectural", "electrical", "mechanical", "plumbing" };
        string[] unknown = requested.Where(service => !allowed.Contains(service, StringComparer.Ordinal)).ToArray();
        if (unknown.Length > 0)
            throw new InvalidDataException("Unknown services: " + string.Join(", ", unknown));

        if (!model.TryGetProperty("building", out JsonElement building) ||
            building.ValueKind != JsonValueKind.Object ||
            !building.TryGetProperty("footprint", out JsonElement footprint) ||
            footprint.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("The building identity and footprint are required.");
        _ = RequiredFiniteNumber(footprint, "width_mm", 1500, 100000);
        _ = RequiredFiniteNumber(footprint, "depth_mm", 1500, 100000);

        if (!model.TryGetProperty("levels", out JsonElement levels) ||
            levels.ValueKind != JsonValueKind.Array || levels.GetArrayLength() is < 1 or > 100)
            throw new InvalidDataException("levels must contain 1 to 100 independently defined storeys.");
        var levelIds = new HashSet<string>(StringComparer.Ordinal);
        int levelIndex = 0;
        foreach (JsonElement level in levels.EnumerateArray())
        {
            string id = GetString(level, "id");
            string name = GetString(level, "name");
            if (level.ValueKind != JsonValueKind.Object ||
                string.IsNullOrWhiteSpace(id) || string.IsNullOrWhiteSpace(name) || !levelIds.Add(id))
                throw new InvalidDataException($"levels[{levelIndex}] requires a unique id and name.");
            if (!level.TryGetProperty("floor_plan", out JsonElement floorPlan) ||
                floorPlan.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException($"Level '{name}' requires its own floor_plan object.");
            ValidateFloorPlanProposal(floorPlan);
            levelIndex++;
        }

        if (!model.TryGetProperty("three_dimensional_intent", out JsonElement design3d) ||
            design3d.ValueKind != JsonValueKind.Object ||
            string.IsNullOrWhiteSpace(GetString(design3d, "mode")))
            throw new InvalidDataException("three_dimensional_intent and its mode are required.");
        if (!model.TryGetProperty("roof", out JsonElement roof) || roof.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("A roof specification is required.");
        if (levels.GetArrayLength() > 1 &&
            (!model.TryGetProperty("vertical_circulation", out JsonElement circulation) ||
             circulation.ValueKind != JsonValueKind.Array))
            throw new InvalidDataException("A multi-storey building requires an explicit vertical_circulation array.");

        return requested;
    }

    private static string[] BimCraftBuildingCommandIds() => new[]
    {
        "level", "type", "wall", "floor", "room", "door", "window",
        "stair", "ramp", "roof", "edit_shape", "falls", "railing",
        "column", "beam", "dimension_type", "location", "network"
    };

    private static string[] UntranslatedBuildingIntentSections(
        string host, JsonElement model, IEnumerable<string> requestedMep)
    {
        var sections = new List<string>();
        if (host == "autocad")
        {
            if (model.TryGetProperty("vertical_circulation", out JsonElement circulation) &&
                circulation.ValueKind == JsonValueKind.Array && circulation.GetArrayLength() > 0)
                sections.Add("vertical_circulation/3d_stair_geometry");
            if (model.TryGetProperty("roof", out JsonElement roof) && roof.ValueKind == JsonValueKind.Object)
                sections.Add("roof_geometry");
            if (model.TryGetProperty("levels", out JsonElement levels) && levels.ValueKind == JsonValueKind.Array &&
                levels.EnumerateArray().Any(level =>
                    level.TryGetProperty("voids", out JsonElement voids) &&
                    voids.ValueKind == JsonValueKind.Array && voids.GetArrayLength() > 0))
                sections.Add("levels[].voids/slab_openings");
            if (model.TryGetProperty("levels", out JsonElement hostLevels) &&
                hostLevels.ValueKind == JsonValueKind.Array &&
                hostLevels.EnumerateArray().Any(level =>
                    level.TryGetProperty("slab_thickness_mm", out JsonElement slab) &&
                    slab.ValueKind == JsonValueKind.Number && slab.GetDouble() > 0))
                sections.Add("levels[].slab_thickness_mm/native_floor_slabs");
            if (model.TryGetProperty("three_dimensional_intent", out JsonElement design3d) &&
                design3d.ValueKind == JsonValueKind.Object &&
                GetString(design3d, "mode") != "two_dimensional_drawing")
                sections.Add("three_dimensional_intent");
        }
        else if (host == "revit")
        {
            if (model.TryGetProperty("vertical_circulation", out JsonElement circulation) &&
                circulation.ValueKind == JsonValueKind.Array && circulation.GetArrayLength() > 0)
                sections.Add("vertical_circulation/3d_stair_geometry");
        }

        // MEP coverage is reported separately on the execution-plan mep object.
        // Keep this list strictly architectural so compiled geometry and deferred
        // service intent cannot be conflated.
        return sections.ToArray();
    }

    private static object InspectBuildingExecutionPlan(JsonElement arguments)
    {
        string host = RequiredHost(arguments);
        string raw = GetRequiredString(arguments, "building_model_json");
        if (raw.Length > MaximumArgumentCharacters)
            throw new InvalidDataException("Building model exceeds the 64 KB planning limit.");

        using JsonDocument document = JsonDocument.Parse(raw);
        JsonElement model = document.RootElement;
        string[] requested = ValidateSharedBuildingIntentForPlanning(model);

        List<NativeToolInfo> live = ReadLiveNativeTools(host);
        NativeToolInfo[] architectureNativeTools = live.Where(tool =>
            tool.ToolId.Contains("floor_plan", StringComparison.OrdinalIgnoreCase) ||
            tool.ToolId.Contains("building", StringComparison.OrdinalIgnoreCase) ||
            tool.ToolId.Contains("architect", StringComparison.OrdinalIgnoreCase) ||
            tool.ToolId.Contains("stair", StringComparison.OrdinalIgnoreCase)).ToArray();
        // The plan is executable only when the exact native creation entry point
        // is live. A related inspection/building tool is not a substitute.
        NativeToolInfo? architectureCreateTool = live.FirstOrDefault(tool =>
            string.Equals(tool.ToolId, host + ".create_floor_plan", StringComparison.Ordinal));
        var architectureTools = architectureNativeTools.Select(DescribeLiveTool).ToArray();
        var mepTools = live.Where(tool =>
            (tool.ToolId + " " + tool.Description).Contains("mep", StringComparison.OrdinalIgnoreCase) ||
            (tool.ToolId + " " + tool.Description).Contains("electrical", StringComparison.OrdinalIgnoreCase) ||
            (tool.ToolId + " " + tool.Description).Contains("mechanical", StringComparison.OrdinalIgnoreCase) ||
            (tool.ToolId + " " + tool.Description).Contains("plumbing", StringComparison.OrdinalIgnoreCase) ||
            (tool.ToolId + " " + tool.Description).Contains("duct", StringComparison.OrdinalIgnoreCase) ||
            (tool.ToolId + " " + tool.Description).Contains("pipe", StringComparison.OrdinalIgnoreCase))
            .Select(DescribeLiveTool).ToArray();

        string? compiledArchitecture = CompileBuildingModelPayload(host, model, allowDeferredMep: true);
        var requestedMep = requested.Where(service =>
            service is "electrical" or "mechanical" or "plumbing").ToArray();
        List<BimCraftCommandInfo> bimCraftCommands = host == "bimcraft"
            ? ReadLiveBimCraftCommandCatalog()
            : new List<BimCraftCommandInfo>();
        object[] bimCraftMepCoverage = host == "bimcraft"
            ? DescribeBimCraftDisciplineCoverage(requestedMep, bimCraftCommands)
            : Array.Empty<object>();
        var bimCraftCommandsById = bimCraftCommands.ToDictionary(command => command.CommandId, StringComparer.Ordinal);
        bool bimCraftMepCommandFound = host == "bimcraft" && requestedMep.Any(discipline =>
            BimCraftCommandsForDiscipline(discipline).Any(bimCraftCommandsById.ContainsKey));
        bool bimCraftMepAllDisciplinesFound = host == "bimcraft" &&
            requestedMep.Length > 0 &&
            requestedMep.All(discipline =>
                BimCraftCommandsForDiscipline(discipline).Any(bimCraftCommandsById.ContainsKey));
        // Readiness is an all-requested-disciplines condition. One live wire or
        // pipe command must never make a three-discipline building look covered.
        bool bimCraftMepExecutionReady = host == "bimcraft" &&
            requestedMep.Length > 0 &&
            requestedMep.All(discipline =>
            {
                string[] supportedRoutes = BimCraftMepCommandContracts.CommandsForDiscipline(discipline);
                return supportedRoutes.Length > 0 && supportedRoutes.All(id =>
                    bimCraftCommandsById.TryGetValue(id, out BimCraftCommandInfo? command) &&
                    BimCraftMepCommandContracts.LiveContractCompatible(
                        command.Parameters, command.RegistrationKind, command.Undoable == true, id));
            });
        bool bimCraftNativeMepSchemasPublished = host == "bimcraft" &&
            requestedMep.Length > 0 &&
            requestedMep.All(discipline =>
            {
                string[] supportedRoutes = BimCraftMepCommandContracts.CommandsForDiscipline(discipline);
                return supportedRoutes.Length > 0 && supportedRoutes.All(id =>
                    bimCraftCommandsById.TryGetValue(id, out BimCraftCommandInfo? command) &&
                    HasJsonObjectParameterSchema(command.ParameterSchema));
            });
        NativeToolInfo? mepSchematicTool = host == "bimcraft"
            ? null
            : live.FirstOrDefault(tool => string.Equals(
                tool.ToolId, host + ".create_mep_schematic", StringComparison.Ordinal));
        NativeToolInfo? revitMepRouteTool = host == "revit"
            ? live.FirstOrDefault(tool => string.Equals(
                tool.ToolId, "revit.create_mep_route", StringComparison.Ordinal))
            : null;
        NativeToolInfo? revitMepSegmentTool = host == "revit"
            ? live.FirstOrDefault(tool => string.Equals(
                tool.ToolId, "revit.create_mep_segment", StringComparison.Ordinal))
            : null;
        NativeToolInfo? revitMepTypeCatalogTool = host == "revit"
            ? live.FirstOrDefault(tool => string.Equals(
                tool.ToolId, "revit.inspect_mep_types", StringComparison.Ordinal))
            : null;
        object revitNativeRouteProfile = revitMepRouteTool is not null && revitMepSegmentTool is not null
            ? (object)new
            {
                mode = "native_revit_mep_route_and_segment",
                status = "native_four_type_per_segment_level_revit_mep_routes_implemented_in_code_live_acceptance_pending",
                route_tool = DescribeLiveTool(revitMepRouteTool),
                straight_segment_tool = DescribeLiveTool(revitMepSegmentTool),
                project_type_catalogue_tool = revitMepTypeCatalogTool is null
                    ? null : DescribeLiveTool(revitMepTypeCatalogTool),
                supported_route_kinds = new
                {
                    plumbing = new[] { "pipe" },
                    mechanical = new[] { "duct" },
                    electrical = new[] { "conduit", "cable_tray" }
                },
                required_preflight = new[]
                {
                    "Inspect the active Revit project and resolve exact Level, PipeType/PipingSystemType, DuctType/MechanicalSystemType, ConduitType and CableTrayType ElementIds.",
                    "Use confirmed route start/end/waypoints, units and floor datums; do not infer route coordinates from a schematic or screenshot.",
                    "For a cross-floor route, supply one exact active-project segment_level_ids entry per route segment; each entry is validated against a native Revit Level and read back from the created MEPCurve ReferenceLevel.",
                    "For bent Conduit/CableTray routes, select a live type whose IsWithFitting flag is true; a no-fitting type is only eligible for a straight two-point route.",
                    "Choose one native route kind and one route action per approved storey/discipline.",
                    "Require post-commit native element class, geometry, size, connector and fitting read-back before retaining a successful receipt."
                },
                approval_scope = "one separate user-approved route action per storey and discipline",
                connector_and_elbow_readback_implemented_in_code = true,
                electrical_bent_routes_require_is_with_fitting = true,
                no_fitting_electrical_types_limited_to_straight_routes = true,
                per_segment_level_assignment_supported_in_code = true,
                cross_floor_segment_reference_level_readback_implemented_in_code = true,
                cross_storey_network_graph_verified = false,
                whole_building_mep_coordination_verified = false,
                connected_to_external_equipment_verified = false,
                engineering_sizing_verified = false,
                clash_detection_verified = false,
                code_compliance_verified = false,
                installed_revit_version_acceptance = "pending"
            }
            : (object)new
            {
                mode = "unavailable",
                status = "no_exact_live_revit_mep_route_and_segment_tool_pair",
                route_tool_available = revitMepRouteTool is not null,
                segment_tool_available = revitMepSegmentTool is not null,
                project_type_catalogue_tool_available = revitMepTypeCatalogTool is not null,
                cross_storey_network_graph_verified = false,
                engineering_validation = "not_performed"
            };
        NativeToolInfo? freecadMultiStoreyMepTool = host == "freecad"
            ? live.FirstOrDefault(tool => string.Equals(
                tool.ToolId, "freecad.create_multistorey_mep_sheets", StringComparison.Ordinal))
            : null;
        bool multiStoreyMepRequested = model.GetProperty("levels").GetArrayLength() > 1;
        NativeToolInfo? bimCraftExecuteTool = host == "bimcraft"
            ? live.FirstOrDefault(tool => string.Equals(
                tool.ToolId, "bimcraft.execute", StringComparison.Ordinal))
            : null;
        object mepExecutionProfile;
        if (requestedMep.Length == 0)
        {
            mepExecutionProfile = new
            {
                mode = "not_requested",
                status = "not_requested",
                requested_disciplines = Array.Empty<string>()
            };
        }
        else if (host == "bimcraft")
        {
            mepExecutionProfile = new
            {
                mode = bimCraftMepExecutionReady
                    ? "nextai_locally_typed_bimcraft_native_mep_route_contracts"
                    : "live_native_command_catalogue",
                status = bimCraftMepExecutionReady
                    ? "all_requested_disciplines_have_nextai_source_pinned_parameter_contracts_and_live_undoable_commands_but_coordination_not_verified"
                    : bimCraftMepAllDisciplinesFound
                        ? "all_requested_disciplines_have_live_commands_but_nextai_typed_contract_or_undoability_incomplete"
                        : bimCraftMepCommandFound
                            ? "partial_requested_discipline_coverage"
                            : "no_matching_live_bimcraft_mep_commands",
                requested_disciplines = requestedMep,
                all_requested_disciplines_have_live_commands = bimCraftMepAllDisciplinesFound,
                all_requested_disciplines_have_nextai_local_parameter_contracts = bimCraftMepExecutionReady,
                local_parameter_contract_version = BimCraftMepCommandContracts.ContractVersion,
                local_parameter_contract_source_commit = BimCraftMepCommandContracts.UpstreamCommit,
                native_server_publishes_per_command_json_schema = bimCraftNativeMepSchemasPublished,
                local_contract_validation_before_dry_run = bimCraftMepExecutionReady,
                                execution_scope = "one_storey_per_discipline_native_route",
                generic_execute_tool = bimCraftExecuteTool is null ? null : DescribeLiveTool(bimCraftExecuteTool),
                discipline_coverage = bimCraftMepCoverage,
                coordinated_same_building_execution_verified = false,
                connected_engineering_systems_verified = false,
                engineering_validation = "not_performed",
                expected_level_discipline_unit_count = BuildMepExecutionUnits(
                    host, model, requestedMep, multiStoreyMepRequested,
                    mepSchematicTool, freecadMultiStoreyMepTool,
                    bimCraftExecuteTool, bimCraftCommands, bimCraftMepExecutionReady).Length
            };
        }
        else if (host == "freecad" && multiStoreyMepRequested && freecadMultiStoreyMepTool is not null)
        {
            mepExecutionProfile = new
            {
                mode = "native_multi_storey_mep_sheet_package",
                status = "multi_storey_native_sheet_tool_available_engineering_coordination_not_verified",
                requested_disciplines = requestedMep,
                tool = DescribeLiveTool(freecadMultiStoreyMepTool),
                single_storey_tool = mepSchematicTool is null ? null : DescribeLiveTool(mepSchematicTool),
                one_package_contains_separate_storey_and_discipline_sheets = true,
                storey_elevation_and_floor_plate_offsets_are_part_of_the_package = true,
                cross_level_service_network_coordination_verified = false,
                connected_engineering_systems_verified = false,
                engineering_validation = "not_performed"
            };
        }
        else if (host == "freecad" && multiStoreyMepRequested && mepSchematicTool is not null)
        {
            mepExecutionProfile = new
            {
                mode = "single_storey_only",
                status = "multi_storey_mep_tool_unavailable_single_storey_fallback_only",
                requested_disciplines = requestedMep,
                tool = DescribeLiveTool(mepSchematicTool),
                multi_storey_tool_available = false,
                cross_level_service_network_coordination_verified = false,
                connected_engineering_systems_verified = false,
                engineering_validation = "not_performed"
            };
        }
        else if (mepSchematicTool is not null)
        {
            mepExecutionProfile = new
            {
                mode = "native_editable_2d_schematic",
                status = multiStoreyMepRequested
                    ? "live_per_storey_schematic_tool_available_repeat_for_each_storey"
                    : "live_schematic_tool_available_not_connected_engineering_systems",
                requested_disciplines = requestedMep,
                tool = DescribeLiveTool(mepSchematicTool),
                execution_scope = multiStoreyMepRequested ? "one_storey_per_native_action" : "single_storey",
                one_approved_drawing_contract_carries_all_requested_disciplines = true,
                cross_level_service_network_coordination_verified = false,
                connected_engineering_systems_verified = false,
                engineering_validation = "not_performed"
            };
        }
        else
        {
            mepExecutionProfile = new
            {
                mode = "unavailable",
                status = "no_live_mep_schematic_or_machine_readable_discipline_tools",
                requested_disciplines = requestedMep,
                coordinated_same_building_execution_verified = false,
                connected_engineering_systems_verified = false,
                engineering_validation = "not_performed"
            };
        }

        object architectureExecutionProfile;
        if (host == "autocad")
        {
            architectureExecutionProfile = new
            {
                mode = "editable_2d_multi_storey_drawing",
                live_tool_ids = architectureNativeTools.Select(tool => tool.ToolId).ToArray(),
                independent_storey_plans = true,
                stair_plan_details = true,
                native_3d_stairs = false,
                native_floor_slabs = false,
                slab_open_to_below_voids = false,
                native_roof_geometry = false,
                building_elevation_views = false,
                semantic_bim_rooms = false,
                execution_limit = "AutoCAD creates editable 2D storey plans and 2D stair details only; roof, slabs, 3D stairs and elevations are not generated."
            };
        }
        else if (host == "revit")
        {
            architectureExecutionProfile = new
            {
                mode = "native_revit_multistorey_building",
                live_tool_ids = architectureNativeTools.Select(tool => tool.ToolId).ToArray(),
                native_levels = true,
                native_walls = true,
                bounded_rooms = true,
                hosted_door_window_families = true,
                native_floor_slabs = true,
                native_slab_openings_and_stair_wells = true,
                native_roof_geometry = true,
                stair_plan_details = true,
                native_3d_stairs = architectureNativeTools.Any(tool =>
                    string.Equals(tool.ToolId, "revit.create_stair", StringComparison.Ordinal)),
                native_3d_stair_tool = architectureNativeTools
                    .Where(tool => string.Equals(tool.ToolId, "revit.create_stair", StringComparison.Ordinal))
                    .Select(DescribeLiveTool).FirstOrDefault(),
                native_3d_stair_shapes = new[] { "straight", "dog_leg" },
                native_3d_stairs_execution_scope = "separate approved native Revit action after base/top levels exist; not automatically embedded in the floor-plan builder transaction",
                native_elevation_views = false,
                execution_limit = "Revit creates native levels, walls, bounded Rooms, hosted door/window families, architectural floor slabs, slab openings and footprint roofs. It also exposes a separate native StairsEditScope action for straight and dog-leg 3D stairs. The building floor-plan builder continues to create 2D stair plan details; native 3D stair creation is a separate approved operation and must be read-back verified. Elevation sheets are not claimed."
            };
        }
        else if (host == "freecad")
        {
            architectureExecutionProfile = new
            {
                mode = "native_3d_arch_part_multistorey_building",
                live_tool_ids = architectureNativeTools.Select(tool => tool.ToolId).ToArray(),
                independent_storeys = true,
                native_arch_walls_and_spaces = true,
                native_floor_slabs = true,
                slab_open_to_below_voids = true,
                native_stair_solids = true,
                native_roof_solid = true,
                elevation_views_when_roof_created = true,
                native_solid_validation_in_builder = true,
                execution_limit = "FreeCAD has a native 3D multi-storey builder for levels, walls, slabs, openings, stairs, voids and roof; save/close/reopen identity acceptance remains separate."
            };
        }
        else
        {
            architectureExecutionProfile = new
            {
                mode = "native_bimcraft_multistorey_command_script",
                live_tool_ids = architectureNativeTools.Select(tool => tool.ToolId).ToArray(),
                native_levels_walls_floors_rooms = new[] { "level", "type", "wall", "floor", "room" }
                    .All(id => bimCraftCommandsById.ContainsKey(id)),
                native_door_window_commands = new[] { "door", "window" }
                    .Where(id => bimCraftCommandsById.ContainsKey(id)).ToArray(),
                native_stair_command_discovered = bimCraftCommandsById.ContainsKey("stair"),
                native_roof_command_discovered = bimCraftCommandsById.ContainsKey("roof"),
                native_stair_slab_opening_roof_compiler = compiledArchitecture is not null &&
                    new[] { "level", "type", "wall", "floor", "room", "stair", "roof" }
                        .All(id => bimCraftCommandsById.TryGetValue(id, out BimCraftCommandInfo? command) &&
                            command.RegistrationKind == "edit" && command.Undoable == true),
                required_confirmed_stair_inputs = new[] { "vertical_circulation[].run_path.start_mm", "vertical_circulation[].run_path.end_mm", "vertical_circulation[].run_path.landings" },
                execution_limit = "BIMCraft compiles native levels, walls, floors, rooms, hosted openings, stairs, slab holes and flat/gable roofs through its live undoable command catalogue; a confirmed stair run_path is required. Native save/close/reopen acceptance remains separate."
            };
        }

        return new
        {
            schema_version = "nextai.building-execution-plan.v1",
            host,
            host_connected = live.Count > 0,
            planning_only = true,
            mutation_permitted = false,
            requested_services = requested,
            host_specific_live_tools = host == "bimcraft"
                ? live.Select(DescribeLiveTool).ToArray()
                : Array.Empty<object>(),
            host_specific_native_command_catalog_count = host == "bimcraft" ? bimCraftCommands.Count : 0,
            host_specific_native_commands = host == "bimcraft"
                ? bimCraftCommands
                    .Where(command => BimCraftBuildingCommandIds().Contains(command.CommandId, StringComparer.Ordinal) ||
                        requestedMep.SelectMany(BimCraftCommandsForDiscipline).Contains(command.CommandId, StringComparer.Ordinal))
                    .Select(command => new
                    {
                        command_id = command.CommandId,
                        registration_kind = command.RegistrationKind,
                        undoable = command.Undoable,
                        parameter_description = command.Parameters,
                        parameter_schema_available = HasJsonObjectParameterSchema(command.ParameterSchema),
                        typed_parameter_schema_available = HasJsonObjectParameterSchema(command.ParameterSchema),
                        nextai_local_parameter_contract_available =
                        BimCraftMepCommandContracts.LiveContractCompatible(
                            command.Parameters, command.RegistrationKind, command.Undoable == true, command.CommandId)
                    }).ToArray()
                : Array.Empty<object>(),
            architecture = new
            {
                compiled_payload_json = compiledArchitecture,
                live_tools = architectureTools,
                required_native_tool_id = host + ".create_floor_plan",
                required_native_create_tool_available = architectureCreateTool is not null,
                required_native_create_tool = architectureCreateTool is null ? null : DescribeLiveTool(architectureCreateTool),
                execution_profile = architectureExecutionProfile,
                untranslated_intent_sections = UntranslatedBuildingIntentSections(host, model, requestedMep),
                status = host == "bimcraft"
                    ? compiledArchitecture is not null && architectureCreateTool is not null &&
                        new[] { "level", "type", "wall", "floor", "room", "stair", "roof" }
                            .All(id => bimCraftCommandsById.TryGetValue(id, out BimCraftCommandInfo? command) &&
                                command.RegistrationKind == "edit" && command.Undoable == true)
                        ? "shared_native_multistorey_payload_compiled_live_bimcraft_builder_available"
                        : "bimcraft_native_multistorey_payload_or_required_live_command_unavailable"
                    : compiledArchitecture is null
                        ? "architecture_payload_not_compiled"
                        : architectureCreateTool is not null
                            ? "compiled_and_exact_live_create_floor_plan_tool_found"
                            : "compiled_but_exact_live_create_floor_plan_tool_unavailable"
            },
            mep = new
            {
                requested_disciplines = requestedMep,
                live_tools = mepTools,
                requested_scope = multiStoreyMepRequested ? "multi_storey_building" : "single_storey",
                execution_units = BuildMepExecutionUnits(
                    host, model, requestedMep, multiStoreyMepRequested,
                    mepSchematicTool, freecadMultiStoreyMepTool,
                    bimCraftExecuteTool, bimCraftCommands, bimCraftMepExecutionReady),
                required_native_tool_id = host == "bimcraft" ? "bimcraft.execute" :
                    host == "freecad" && multiStoreyMepRequested ? "freecad.create_multistorey_mep_sheets" :
                    host + ".create_mep_schematic",
                required_native_tool_available = host == "bimcraft"
                    ? bimCraftExecuteTool is not null && bimCraftMepExecutionReady
                    : host == "freecad" && multiStoreyMepRequested
                        ? freecadMultiStoreyMepTool is not null
                        : mepSchematicTool is not null,
                required_native_tool = host == "bimcraft"
                    ? bimCraftExecuteTool is null ? null : DescribeLiveTool(bimCraftExecuteTool)
                    : host == "freecad" && multiStoreyMepRequested
                        ? freecadMultiStoreyMepTool is null ? null : DescribeLiveTool(freecadMultiStoreyMepTool)
                        : mepSchematicTool is null ? null : DescribeLiveTool(mepSchematicTool),
                freecad_multi_storey_tool_available = freecadMultiStoreyMepTool is not null,
                execution_profile = mepExecutionProfile,
                native_route_profile = host == "revit" ? revitNativeRouteProfile : null,
                native_route_tools = host == "revit"
                    ? new[] { revitMepRouteTool, revitMepSegmentTool }
                        .Where(tool => tool is not null).Select(tool => DescribeLiveTool(tool!)).ToArray()
                    : Array.Empty<object>(),
                bimcraft_command_coverage = bimCraftMepCoverage,
                available = requestedMep.Length > 0 && (host == "bimcraft"
                    ? bimCraftMepExecutionReady && bimCraftExecuteTool is not null
                    : host == "freecad" && multiStoreyMepRequested
                        ? freecadMultiStoreyMepTool is not null
                        : mepSchematicTool is not null),
                multi_storey_sheet_package_available = multiStoreyMepRequested &&
                    host == "freecad" && freecadMultiStoreyMepTool is not null,
                status = requestedMep.Length == 0 ? "not_requested" :
                    host == "freecad" && multiStoreyMepRequested && freecadMultiStoreyMepTool is not null
                        ? "multi_storey_sheet_package_tool_available"
                    : host == "freecad" && multiStoreyMepRequested
                        ? "multi_storey_mep_tool_unavailable"
                    : host != "bimcraft" && mepSchematicTool is not null
                        ? multiStoreyMepRequested ? "per_storey_actions_only" : "separate_approval_gated_actions" :
                    host == "bimcraft" && bimCraftMepExecutionReady && bimCraftExecuteTool is not null
                        ? "live_typed_native_mep_action_route_available_but_uncoordinated"
                        : host == "bimcraft" && bimCraftMepAllDisciplinesFound
                            ? "live_commands_found_but_typed_undoable_execution_not_ready"
                            : host == "bimcraft" && bimCraftMepCommandFound
                                ? "partial_live_native_mep_discipline_coverage"
                                : host == "bimcraft" && bimCraftExecuteTool is null
                                    ? "bimcraft_execute_tool_unavailable"
                                    : "no_exact_live_host_mep_tool"
            },
            sequence = host == "bimcraft" && requestedMep.Length > 0 && bimCraftMepExecutionReady
                ? new[]
                {
                    "Resolve critical design inputs and confirm the exact service level, route points, system name, existing BIMCraft type and nominal size.",
                    "Use the NextAI-local wire/duct/pipe parameter schemas pinned to the BIMCraft source revision; the BIMCraft server itself does not publish per-command JSON Schema.",
                    "Prepare one route per requested discipline and storey, preserving the approved architectural level identity and millimetre coordinate system.",
                    "Validate every command against the local schema and current live edit/undoable command description.",
                    "Run the complete batch through BIMCraft's dry-run and atomic script validation before any model mutation.",
                    "Execute only after local Windows approval; verify every native element ID and before/after model snapshot.",
                    "Run BIMCraft network inspection after routes are created, but do not claim cross-level connected-system or engineering compliance without separate verification."
                }
                : host == "bimcraft" && requestedMep.Length > 0 && !bimCraftMepExecutionReady
                ? new[]
                {
                    "Resolve every unknown or assumed critical input.",
                    "Inspect BIMCraft's live command catalogue and exact execute tool schema.",
                    "Do not submit MEP actions while any requested discipline lacks a typed, undoable parameter schema.",
                    "Upgrade the BIMCraft native connector to publish typed command schemas and verified undo receipts for every requested MEP discipline.",
                    "Re-run the building execution preflight before preparing any MEP proposals."
                }
                : host == "freecad" && multiStoreyMepRequested && freecadMultiStoreyMepTool is not null
                    ? new[]
                {
                    "Resolve every unknown or assumed critical input.",
                    "Inspect the active FreeCAD document and refresh exact live tool schemas.",
                    "Submit architecture through freecad.create_floor_plan and verify its native receipt.",
                    "Generate the multi-storey MEP sheet package from the approved architecture and per-level discipline briefs.",
                    "Submit the package through the separately approval-gated freecad.create_multistorey_mep_sheets tool.",
                    "Verify every storey/discipline sheet and native object receipt; then save, close and reopen the document."
                }
                : new[]
                {
                    "Resolve every unknown or assumed critical input.",
                    "Inspect the active document and refresh exact live tool schemas.",
                    "Submit architecture through its exact live native tool.",
                    "Verify the native architecture receipt.",
                    "Submit each requested MEP discipline/storey through separate approved native actions.",
                    "Verify receipts, save, close and reopen the document."
                },
            limitation = host == "autocad"
                ? "AutoCAD architecture currently creates editable 2D storey plans only. Its MEP builder creates an editable 2D schematic overlay, not a calculated or coordinated building-services network; submit one approved MEP drawing per storey."
                : host == "revit"
                    ? "Revit MEP currently creates native 2D detail-curve/text schematic overlays, not connected Pipe/Duct/CableTray/Conduit systems or calculated networks; submit one approved MEP drawing per storey."
                    : host == "freecad"
                        ? "FreeCAD can create one approval-gated package of separate editable MEP sheets per storey and discipline at coordinated level elevations/offsets. It does not calculate connected cross-level service networks, engineering sizing, clash detection or code compliance; save/close/reopen acceptance remains separate."
                        : "BIMCraft exposes live pipe, duct and wire commands. NextAI validates their parameters with a locally authored schema derived from a pinned upstream implementation because the native server publishes prose descriptions, not JSON Schemas. The routes can be proposed per storey and discipline, but same-building cross-level coordination, connected network validation, sizing, clashes and code compliance are not verified.",
            warning = "A plan is not an execution receipt. Every write requires local Windows approval and native host verification."
        };
    }

    private static object[] BuildMepExecutionUnits(
        string host,
        JsonElement model,
        string[] requestedDisciplines,
        bool multiStoreyRequested,
        NativeToolInfo? perStoreyTool,
        NativeToolInfo? freecadMultiStoreyTool,
        NativeToolInfo? bimCraftExecuteTool,
        IReadOnlyCollection<BimCraftCommandInfo> bimCraftCommands,
        bool bimCraftMepExecutionReady)
    {
        if (requestedDisciplines.Length == 0)
            return Array.Empty<object>();

        var levels = new List<(string LevelId, string LevelName)>();
        foreach (JsonElement level in model.GetProperty("levels").EnumerateArray())
        {
            // The building-model-intent.v1 source contract names these fields
            // "id" and "name". The compiled host payload uses "level_id" and
            // "level_name". This planner receives the source intent, so accept
            // its canonical names first while retaining compiled-payload support.
            string levelId = level.TryGetProperty("id", out JsonElement idNode) &&
                idNode.ValueKind == JsonValueKind.String ? idNode.GetString() ?? "" :
                level.TryGetProperty("level_id", out JsonElement compiledIdNode) &&
                compiledIdNode.ValueKind == JsonValueKind.String ? compiledIdNode.GetString() ?? "" : "";
            string levelName = level.TryGetProperty("name", out JsonElement nameNode) &&
                nameNode.ValueKind == JsonValueKind.String ? nameNode.GetString() ?? levelId :
                level.TryGetProperty("level_name", out JsonElement compiledNameNode) &&
                compiledNameNode.ValueKind == JsonValueKind.String ? compiledNameNode.GetString() ?? levelId : levelId;
            if (string.IsNullOrWhiteSpace(levelId))
                return Array.Empty<object>();
            levels.Add((levelId, string.IsNullOrWhiteSpace(levelName) ? levelId : levelName));
        }

        if (host == "freecad" && multiStoreyRequested && freecadMultiStoreyTool is not null)
        {
            return new object[]
            {
                new
                {
                    execution_unit_id = "building-mep-sheet-package",
                    sequence = 1,
                    scope = "whole_building_multi_storey_sheet_package",
                    host_tool_id = freecadMultiStoreyTool.ToolId,
                    level_ids = levels.Select(level => level.LevelId).ToArray(),
                    level_count = levels.Count,
                    requested_disciplines = requestedDisciplines,
                    coordinate_space = "per_sheet_floor_local_with_level_elevation_and_offset_metadata",
                    approval_scope = "one_separate_user_approval_for_the_complete_MEP_package",
                    cross_level_service_network_calculation = false,
                    engineering_validation = "not_performed"
                }
            };
        }

        if (host == "bimcraft")
        {
            if (!bimCraftMepExecutionReady || bimCraftExecuteTool is null)
                return Array.Empty<object>();
            var commandLookup = bimCraftCommands.ToDictionary(command => command.CommandId, StringComparer.Ordinal);
            return levels.SelectMany((level, levelIndex) =>
                requestedDisciplines.Select((discipline, disciplineIndex) =>
                {
                    var contracts = BimCraftMepCommandContracts.CommandsForDiscipline(discipline)
                        .Where(commandLookup.ContainsKey)
                        .Select(commandId => commandLookup[commandId])
                        .Where(command => BimCraftMepCommandContracts.LiveContractCompatible(
                            command.Parameters, command.RegistrationKind, command.Undoable == true, command.CommandId))
                        .Select(command => new
                        {
                            command_id = command.CommandId,
                            parameter_schema_json = BimCraftMepCommandContracts.SchemaJson(command.CommandId),
                            parameter_contract_version = BimCraftMepCommandContracts.ContractVersion,
                            parameter_contract_evidence = "NEXTAI_LOCAL_SCHEMA_DERIVED_FROM_PINNED_BIMCRAFT_SOURCE",
                            source_commit = BimCraftMepCommandContracts.UpstreamCommit,
                            live_parameter_description = command.Parameters,
                            registration_kind = command.RegistrationKind,
                            undoable = command.Undoable
                        }).ToArray();
                    return (object)new
                    {
                        execution_unit_id = $"{level.LevelId}-{discipline}-mep",
                        sequence = levelIndex * requestedDisciplines.Length + disciplineIndex + 1,
                        scope = "one_storey_one_discipline_native_action",
                        host_tool_id = bimCraftExecuteTool.ToolId,
                        level_id = level.LevelId,
                        level_name = level.LevelName,
                        discipline,
                        requested_disciplines = new[] { discipline },
                        command_contracts = contracts,
                        local_parameter_contract_version = BimCraftMepCommandContracts.ContractVersion,
                        native_mep_network_graph_verification_required_after_routes = true,
                        coordinate_space = "floor_local_with_explicit_level",
                        approval_scope = "separate_user_approval_per_storey_and_discipline",
                        cross_level_service_network_calculation = false,
                        engineering_validation = "not_performed"
                    };
                })).ToArray();
        }

        if (perStoreyTool is null)
            return Array.Empty<object>();

        return levels.Select((level, index) => (object)new
        {
            execution_unit_id = $"{level.LevelId}-mep",
            sequence = index + 1,
            scope = "one_storey_per_native_action",
            host_tool_id = perStoreyTool.ToolId,
            level_id = level.LevelId,
            level_name = level.LevelName,
            requested_disciplines = requestedDisciplines,
            coordinate_space = "floor_local",
            approval_scope = "separate_user_approval_per_storey",
            requires_matching_active_view = host == "revit",
            cross_level_service_network_calculation = false,
            engineering_validation = "not_performed"
        }).ToArray();
    }

    private static object DescribeLiveTool(NativeToolInfo tool) => new
    {
        host = tool.HostId,
        application_version = tool.ApplicationVersion,
        tool_id = tool.ToolId,
        description = tool.Description,
        schema_sha256 = tool.SchemaHash,
        read_only = tool.ReadOnly,
        input_schema = tool.Schema
    };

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
                    description = NativeToolGuidance(tool.ToolId) + tool.Description,
                    keywords = CapabilityKeywords(tool.ToolId, tool.Description),
                    read_only = tool.ReadOnly,
                    schema_sha256 = tool.SchemaHash,
                    input_schema = tool.Schema,
                    callable_via_mcp_tools_list = true
                }).ToArray()
            }).ToArray();

        var observedUiCatalogues = new List<object>();
        IEnumerable<string> hostsToInspect = host.Length == 0 ? Hosts : new[] { host };
        foreach (string hostId in hostsToInspect)
        {
            using JsonDocument? status = HostHandoffStore.ReadConnectorStatus(hostId, maxAgeSeconds: 30);
            if (status is null) continue;
            JsonElement root = status.RootElement;
            if (!root.TryGetProperty("native_ui_catalog", out JsonElement observed) ||
                observed.ValueKind is JsonValueKind.Null or JsonValueKind.Undefined) continue;
            observedUiCatalogues.Add(new
            {
                host = hostId,
                application_version = GetString(root, "application_version"),
                execution_eligible = false,
                note = "Read-only observation of visible ribbon/menu/toolbar controls. These labels are context only and are not callable MCP tools or permission to click/execute.",
                source_catalogue = new
                {
                    available = GetBool(observed, "available"),
                    read_only = GetBool(observed, "read_only"),
                    actions_invoked = GetBool(observed, "actions_invoked"),
                    tab_count = GetInt(observed, "tab_count", 0),
                    panel_count = GetInt(observed, "panel_count", 0),
                    item_count = GetInt(observed, "item_count", 0),
                    catalogue_sha256 = GetString(observed, "catalogue_sha256")
                },
                controls = SummarizeObservedUiControls(observed)
            });
        }

        return new
        {
            schema_version = "nextai.native-capability-catalog.v1",
            live_only = true,
            approval_boundary = "NextAI Desktop local Windows approval",
            total_tool_count = tools.Count,
            connected_hosts = tools.Select(tool => tool.HostId).Distinct(StringComparer.Ordinal).ToArray(),
            groups,
            observed_ui_catalogues = observedUiCatalogues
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
            run_path = new
            {
                required_for_bimcraft_execution = new[] { "start_mm", "end_mm", "landings" },
                start_mm = "Confirmed first-riser centre point in building coordinates, mm.",
                end_mm = "Confirmed flight direction/target point in building coordinates, mm; it must remain inside the confirmed stairwell footprint.",
                landings = "Explicit array of {after_risers, turn_degrees}; turns are 0, ±90 or ±180 degrees. Use [] only for straight stairs.",
                note = "The rectangular stair footprint does not define flight direction. BIMCraft execution refuses missing or out-of-footprint run paths instead of guessing."
            },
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
            note = "MEP intent includes discipline, level, room/zone, route, equipment and explicit calculation references where engineering checks are requested. Structural design requests use the dedicated NextAI structural-design workflow; do not mix them with MEP intent."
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

    private static JsonElement LoadArchitecturalBuildingModelV2Schema()
    {
        const string resourceName = "NextAI.McpServer.architectural-building-model.v2.schema.json";
        using Stream stream = typeof(Program).Assembly.GetManifestResourceStream(resourceName)
            ?? throw new FileNotFoundException("Embedded NextAI architectural building-model v2 schema is missing.");
        using JsonDocument document = JsonDocument.Parse(stream);
        return document.RootElement.Clone();
    }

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
            bimcraft = "The single-storey nextai.request_floor_plan shortcut does not accept BIMCraft. Use nextai.request_building_model for shared multi-storey BIMCraft intent, which compiles against the exact live BIMCraft command catalogue; use bimcraft.execute through nextai.request_native_action only for separately approved native command proposals. MEP coordination is not verified.",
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

    private static object InspectGeometryDesign(JsonElement request)
    {
        string host = RequiredHost(request);
        string raw = GetRequiredString(request, "geometry_design_json");
        if (raw.Length > 512 * 1024)
            throw new InvalidDataException("The general geometry design exceeds the 512 KB planning limit.");

        using JsonDocument document = JsonDocument.Parse(raw);
        JsonElement root = document.RootElement;
        if (root.ValueKind != JsonValueKind.Object ||
            GetString(root, "schema_version") != "nextai.geometry-design-intent.v1")
            throw new InvalidDataException("Unsupported or missing nextai.geometry-design-intent.v1 schema_version.");
        if (GetString(root, "units") != "mm")
            throw new InvalidDataException("General geometry intent must use millimetres; convert units before planning.");
        if (!root.TryGetProperty("mutation_permitted", out JsonElement mutation) ||
            mutation.ValueKind != JsonValueKind.False)
            throw new InvalidDataException("Geometry intent is never native-write authority; mutation_permitted must be false.");

        static JsonElement RequiredObject(JsonElement parent, string name)
        {
            if (!parent.TryGetProperty(name, out JsonElement value) || value.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException("Required object is missing: " + name);
            return value;
        }
        static JsonElement RequiredArray(JsonElement parent, string name, int minimum, int maximum)
        {
            if (!parent.TryGetProperty(name, out JsonElement value) || value.ValueKind != JsonValueKind.Array ||
                value.GetArrayLength() < minimum || value.GetArrayLength() > maximum)
                throw new InvalidDataException(name + " must contain " + minimum + " to " + maximum + " records.");
            return value;
        }
        static double[] ReadVector(JsonElement parent, string name)
        {
            if (!parent.TryGetProperty(name, out JsonElement value) ||
                value.ValueKind != JsonValueKind.Array || value.GetArrayLength() != 3)
                throw new InvalidDataException(name + " must be a three-number vector in millimetres.");
            var result = new double[3];
            for (int index = 0; index < 3; index++)
            {
                if (value[index].ValueKind != JsonValueKind.Number ||
                    !value[index].TryGetDouble(out double component) ||
                    !double.IsFinite(component))
                    throw new InvalidDataException(name + " contains a non-finite coordinate.");
                result[index] = component;
            }
            return result;
        }
        static double PositiveNumber(JsonElement parent, string name, bool allowZero = false)
        {
            if (!parent.TryGetProperty(name, out JsonElement value) ||
                value.ValueKind != JsonValueKind.Number ||
                !value.TryGetDouble(out double number) ||
                !double.IsFinite(number) ||
                (allowZero ? number < 0 : number <= 0))
                throw new InvalidDataException(name + (allowZero ? " must be finite and non-negative." : " must be finite and positive."));
            return number;
        }
        static double Dot(double[] left, double[] right) =>
            left[0] * right[0] + left[1] * right[1] + left[2] * right[2];
        static double Length(double[] vector) => Math.Sqrt(Dot(vector, vector));

        JsonElement coordinate = RequiredObject(root, "coordinate_system");
        string frame = GetString(coordinate, "frame");
        if (frame is not ("document_world" or "part_local" or "assembly_local" or "sketch_plane"))
            throw new InvalidDataException("Unsupported or missing coordinate_system.frame.");
        _ = ReadVector(coordinate, "origin_mm");
        double[] xAxis = ReadVector(coordinate, "x_axis");
        double[] yAxis = ReadVector(coordinate, "y_axis");
        double[] zAxis = ReadVector(coordinate, "z_axis");
        if (Math.Abs(Length(xAxis) - 1) > 0.001 ||
            Math.Abs(Length(yAxis) - 1) > 0.001 ||
            Math.Abs(Length(zAxis) - 1) > 0.001 ||
            Math.Abs(Dot(xAxis, yAxis)) > 0.001 ||
            Math.Abs(Dot(xAxis, zAxis)) > 0.001 ||
            Math.Abs(Dot(yAxis, zAxis)) > 0.001)
            throw new InvalidDataException("The design coordinate axes must be unit length and mutually orthogonal.");
        double[] cross = {
            xAxis[1] * yAxis[2] - xAxis[2] * yAxis[1],
            xAxis[2] * yAxis[0] - xAxis[0] * yAxis[2],
            xAxis[0] * yAxis[1] - xAxis[1] * yAxis[0]
        };
        if (Dot(cross, zAxis) < 0.999)
            throw new InvalidDataException("The design coordinate frame must be right-handed.");

        JsonElement design = RequiredObject(root, "design");
        string designName = GetString(design, "name").Trim();
        string domain = GetString(design, "domain");
        if (designName.Length == 0 || GetString(design, "purpose").Trim().Length == 0)
            throw new InvalidDataException("The design requires a name and a clear purpose.");

        JsonElement geometry = RequiredArray(root, "geometry", 1, 2000);
        var knownIds = new HashSet<string>(StringComparer.Ordinal);
        foreach (JsonElement entity in geometry.EnumerateArray())
        {
            if (entity.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException("Every geometry entity must be an object.");
            string id = GetString(entity, "id").Trim();
            if (id.Length == 0 || !knownIds.Add(id))
                throw new InvalidDataException("Geometry entity IDs must be unique and non-empty: " + id);
        }
        var geometryKinds = new Dictionary<string, int>(StringComparer.Ordinal);
        foreach (JsonElement entity in geometry.EnumerateArray())
        {
            string id = GetString(entity, "id");
            string kind = GetString(entity, "kind");
            geometryKinds[kind] = geometryKinds.TryGetValue(kind, out int count) ? count + 1 : 1;
            switch (kind)
            {
                case "point":
                    _ = ReadVector(entity, "position_mm");
                    break;
                case "line":
                    _ = ReadVector(entity, "start_mm");
                    _ = ReadVector(entity, "end_mm");
                    break;
                case "polyline":
                    _ = RequiredArray(entity, "points_mm", 2, 10000);
                    foreach (JsonElement point in entity.GetProperty("points_mm").EnumerateArray())
                        ValidatePoint(point, "polyline " + id);
                    if (!entity.TryGetProperty("closed", out JsonElement closed) ||
                        closed.ValueKind is not (JsonValueKind.True or JsonValueKind.False))
                        throw new InvalidDataException("Polyline '" + id + "' must explicitly state closed=true or false.");
                    break;
                case "arc":
                    _ = ReadVector(entity, "center_mm");
                    _ = PositiveNumber(entity, "radius_mm");
                    _ = ReadFiniteNumber(entity, "start_angle_degrees");
                    _ = ReadFiniteNumber(entity, "end_angle_degrees");
                    break;
                case "circle":
                    _ = ReadVector(entity, "center_mm");
                    _ = PositiveNumber(entity, "radius_mm");
                    break;
                case "ellipse":
                    _ = ReadVector(entity, "center_mm");
                    double major = PositiveNumber(entity, "major_radius_mm");
                    double minor = PositiveNumber(entity, "minor_radius_mm");
                    if (minor > major) throw new InvalidDataException("Ellipse minor radius cannot exceed major radius for " + id + ".");
                    break;
                case "spline":
                    _ = RequiredArray(entity, "control_points_mm", 2, 10000);
                    foreach (JsonElement point in entity.GetProperty("control_points_mm").EnumerateArray())
                        ValidatePoint(point, "spline " + id);
                    break;
                case "box":
                    _ = ReadVector(entity, "position_mm");
                    double[] boxSize = ReadVector(entity, "size_mm");
                    if (boxSize.Any(value => value <= 0))
                        throw new InvalidDataException("Box dimensions must all be positive for " + id + ".");
                    break;
                case "cylinder":
                    _ = ReadVector(entity, "center_mm");
                    _ = PositiveNumber(entity, "radius_mm");
                    _ = PositiveNumber(entity, "height_mm");
                    if (Length(ReadVector(entity, "axis")) < 1e-9) throw new InvalidDataException("Cylinder axis cannot be zero.");
                    break;
                case "cone":
                    _ = ReadVector(entity, "center_mm");
                    _ = PositiveNumber(entity, "base_radius_mm");
                    _ = PositiveNumber(entity, "top_radius_mm", true);
                    _ = PositiveNumber(entity, "height_mm");
                    if (Length(ReadVector(entity, "axis")) < 1e-9) throw new InvalidDataException("Cone axis cannot be zero.");
                    break;
                case "sphere":
                    _ = ReadVector(entity, "center_mm");
                    _ = PositiveNumber(entity, "radius_mm");
                    break;
                case "torus":
                    _ = ReadVector(entity, "center_mm");
                    _ = PositiveNumber(entity, "major_radius_mm");
                    _ = PositiveNumber(entity, "minor_radius_mm");
                    if (Length(ReadVector(entity, "axis")) < 1e-9) throw new InvalidDataException("Torus axis cannot be zero.");
                    break;
                case "profile":
                    _ = RequiredArray(entity, "entity_refs", 1, 1000);
                    foreach (JsonElement reference in entity.GetProperty("entity_refs").EnumerateArray())
                        if (reference.ValueKind != JsonValueKind.String || !knownIds.Contains(reference.GetString() ?? ""))
                            throw new InvalidDataException("Profile '" + id + "' references an unknown geometry entity.");
                    break;
                case "reference_plane":
                    _ = ReadVector(entity, "plane_origin_mm");
                    _ = ReadVector(entity, "normal");
                    break;
                case "coordinate_frame":
                    _ = ReadVector(entity, "position_mm");
                    _ = ReadVector(entity, "axis");
                    break;
                default:
                    throw new InvalidDataException("Unsupported geometry kind '" + kind + "' in entity " + id + ".");
            }
        }

        string[] operations =
        {
            "sketch", "extrude", "revolve", "sweep", "loft", "boolean_union",
            "boolean_subtract", "boolean_intersect", "fillet", "chamfer", "shell",
            "mirror", "linear_pattern", "circular_pattern", "transform", "offset",
            "thicken", "draft", "array", "group", "instance", "annotation", "dimension"
        };
        JsonElement features = RequiredArray(root, "feature_graph", 0, 2000);
        int featureCount = 0;
        foreach (JsonElement feature in features.EnumerateArray())
        {
            if (feature.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException("Every feature must be an object.");
            string id = GetString(feature, "id").Trim();
            string operation = GetString(feature, "operation");
            if (id.Length == 0 || knownIds.Contains(id))
                throw new InvalidDataException("Feature IDs must be unique and must not collide with geometry IDs: " + id);
            if (!operations.Contains(operation, StringComparer.Ordinal))
                throw new InvalidDataException("Unsupported feature operation '" + operation + "' in " + id + ".");
            JsonElement inputs = RequiredArray(feature, "input_ids", 1, 10000);
            foreach (JsonElement input in inputs.EnumerateArray())
                if (input.ValueKind != JsonValueKind.String || !knownIds.Contains(input.GetString() ?? ""))
                    throw new InvalidDataException("Feature '" + id + "' references a missing or forward input.");
            if (feature.TryGetProperty("depends_on", out JsonElement dependencies))
            {
                if (dependencies.ValueKind != JsonValueKind.Array)
                    throw new InvalidDataException("Feature depends_on must be an array.");
                foreach (JsonElement dependency in dependencies.EnumerateArray())
                    if (dependency.ValueKind != JsonValueKind.String || !knownIds.Contains(dependency.GetString() ?? ""))
                        throw new InvalidDataException("Feature '" + id + "' has a missing or forward dependency.");
            }
            _ = RequiredObject(feature, "parameters");
            knownIds.Add(id);
            featureCount++;
        }

        foreach (string collectionName in new[] { "constraints", "dimensions", "design_assertions" })
        {
            JsonElement collection = RequiredArray(root, collectionName, 0, 5000);
            foreach (JsonElement item in collection.EnumerateArray())
            {
                if (item.ValueKind != JsonValueKind.Object)
                    throw new InvalidDataException(collectionName + " entries must be objects.");
                JsonElement references = RequiredArray(item, "entity_ids", 1, 4);
                foreach (JsonElement reference in references.EnumerateArray())
                    if (reference.ValueKind != JsonValueKind.String || !knownIds.Contains(reference.GetString() ?? ""))
                        throw new InvalidDataException(collectionName + " contains an unknown geometry/feature reference.");
                if (item.TryGetProperty("value_mm", out JsonElement valueMm) &&
                    (valueMm.ValueKind != JsonValueKind.Number || !valueMm.TryGetDouble(out double numberMm) || !double.IsFinite(numberMm)))
                    throw new InvalidDataException(collectionName + " contains a non-finite value_mm.");
            }
        }

        JsonElement uncertainty = RequiredArray(root, "uncertainty_register", 0, 5000);
        int unresolvedCount = 0;
        foreach (JsonElement item in uncertainty.EnumerateArray())
        {
            string status = GetString(item, "status");
            if (status is "assumed" or "unknown") unresolvedCount++;
            else if (status is not ("confirmed" or "derived" or "proposed"))
                throw new InvalidDataException("Every uncertainty record requires a valid status.");
        }
        string disposition = GetString(root, "planning_disposition");
        if (disposition is not ("actions_proposed" or "requires_clarification" or "unsupported_by_live_host"))
            throw new InvalidDataException("Invalid general geometry planning_disposition.");
        if (unresolvedCount > 0 && disposition != "requires_clarification")
            throw new InvalidDataException("Assumed or unknown geometry-critical values require planning_disposition=requires_clarification.");

        using JsonDocument? liveStatus = HostHandoffStore.ReadConnectorStatus(host, maxAgeSeconds: 30);
        string[] liveToolIds = liveStatus is not null &&
            liveStatus.RootElement.TryGetProperty("available_native_tools", out JsonElement liveTools) &&
            liveTools.ValueKind == JsonValueKind.Array
                ? liveTools.EnumerateArray().Select(tool => GetString(tool, "tool_id"))
                    .Where(id => id.Length > 0).Distinct(StringComparer.Ordinal).ToArray()
                : Array.Empty<string>();
        JsonElement requiredCapabilities = root.TryGetProperty("required_native_capabilities", out JsonElement requiredNode)
            ? requiredNode
            : default;
        if (requiredCapabilities.ValueKind is not (JsonValueKind.Undefined or JsonValueKind.Array))
            throw new InvalidDataException("required_native_capabilities must be an array of exact live tool IDs.");
        string[] requiredIds = requiredCapabilities.ValueKind == JsonValueKind.Array
            ? requiredCapabilities.EnumerateArray().Select(item =>
            {
                if (item.ValueKind != JsonValueKind.String || string.IsNullOrWhiteSpace(item.GetString()))
                    throw new InvalidDataException("required_native_capabilities entries must be exact tool ID strings.");
                return item.GetString()!;
            }).Distinct(StringComparer.Ordinal).ToArray()
            : Array.Empty<string>();
        string[] missingCapabilities = requiredIds.Except(liveToolIds, StringComparer.Ordinal).ToArray();

        string resultStatus = unresolvedCount > 0 ? "requires_clarification" :
            missingCapabilities.Length > 0 ? "unsupported_by_live_host" :
            liveStatus is null ? "host_offline_or_stale" : "ready_for_native_compilation";
        return new
        {
            schema_version = "nextai.geometry-design-inspection.v1",
            status = resultStatus,
            host_id = host,
            host_connected = liveStatus is not null,
            design_name = designName,
            design_domain = domain,
            coordinate_frame = frame,
            units = "mm",
            geometry_entity_count = geometry.GetArrayLength(),
            geometry_kinds = geometryKinds,
            feature_count = featureCount,
            constraint_count = root.GetProperty("constraints").GetArrayLength(),
            dimension_count = root.GetProperty("dimensions").GetArrayLength(),
            design_assertion_count = root.GetProperty("design_assertions").GetArrayLength(),
            unresolved_value_count = unresolvedCount,
            required_native_capabilities = requiredIds,
            live_native_tool_ids = liveToolIds,
            missing_native_capabilities = missingCapabilities,
            native_mutation_permitted = false,
            native_compile_ready = resultStatus == "ready_for_native_compilation",
            note = "This inspection validates design structure and live tool availability only. It does not compile operations, execute geometry, check engineering codes or replace local Windows approval."
        };
    }

    private static void ValidatePoint(JsonElement point, string label)
    {
        if (point.ValueKind != JsonValueKind.Array || point.GetArrayLength() != 3)
            throw new InvalidDataException(label + " point must contain three coordinates.");
        foreach (JsonElement coordinate in point.EnumerateArray())
            if (coordinate.ValueKind != JsonValueKind.Number ||
                !coordinate.TryGetDouble(out double value) ||
                !double.IsFinite(value))
                throw new InvalidDataException(label + " contains a non-finite coordinate.");
    }

    private static object CompileGeometryDesign(JsonElement request)
    {
        string host = RequiredHost(request);
        if (host is not ("autocad" or "revit" or "freecad"))
            throw new InvalidOperationException("The current general primitive compiler targets AutoCAD, Revit and FreeCAD. BIMCraft requires its live semantic command compiler.");

        string raw = GetRequiredString(request, "geometry_design_json");
        if (raw.Length > 512 * 1024)
            throw new InvalidDataException("The general geometry design exceeds the 512 KB compiler limit.");
        using JsonDocument document = JsonDocument.Parse(raw);
        JsonElement root = document.RootElement;

        // Reuse the same read-only validator used by the independent design inspection tool.
        using JsonDocument inspectionRequest = JsonDocument.Parse(JsonSerializer.Serialize(new
        {
            host,
            geometry_design_json = raw
        }));
        using JsonDocument inspection = JsonDocument.Parse(JsonSerializer.Serialize(
            InspectGeometryDesign(inspectionRequest.RootElement)));
        string inspectionStatus = GetString(inspection.RootElement, "status");
        if (inspectionStatus != "ready_for_native_compilation")
            throw new InvalidOperationException(
                "Geometry design is not ready for native compilation: " + inspectionStatus +
                ". Resolve unknown dimensions, host capability gaps or stale connector state first.");

        JsonElement sourceGeometry = root.GetProperty("geometry");
        if (sourceGeometry.EnumerateArray().Any(entity =>
            GetString(entity, "kind") is "line" or "polyline" or "circle" or "arc"))
            return CompileCurveGeometryDesign(host, root, sourceGeometry);

        JsonElement coordinate = root.GetProperty("coordinate_system");
        if (GetString(coordinate, "frame") != "document_world")
            throw new InvalidDataException("The first native primitive compiler requires coordinate_system.frame=document_world.");
        double[] origin = ReadFiniteVector3(coordinate, "origin_mm");
        double[] xAxis = ReadFiniteVector3(coordinate, "x_axis");
        double[] yAxis = ReadFiniteVector3(coordinate, "y_axis");
        double[] zAxis = ReadFiniteVector3(coordinate, "z_axis");
        if (!VectorAlmostEqual(origin, new[] { 0.0, 0.0, 0.0 }) ||
            !VectorAlmostEqual(xAxis, new[] { 1.0, 0.0, 0.0 }) ||
            !VectorAlmostEqual(yAxis, new[] { 0.0, 1.0, 0.0 }) ||
            !VectorAlmostEqual(zAxis, new[] { 0.0, 0.0, 1.0 }))
            throw new InvalidDataException(
                "The first primitive compiler supports only the identity document-world frame at origin [0,0,0]. Transform the design explicitly before compilation.");

        foreach (string collection in new[] { "feature_graph", "constraints", "dimensions", "design_assertions" })
        {
            if (root.TryGetProperty(collection, out JsonElement nodes) &&
                nodes.ValueKind == JsonValueKind.Array && nodes.GetArrayLength() > 0)
                throw new InvalidDataException(
                    "The first native primitive compiler does not silently omit " + collection +
                    ". Compile that feature type with its native operation path separately.");
        }

        JsonElement geometry = root.GetProperty("geometry");
        if (geometry.ValueKind != JsonValueKind.Array || geometry.GetArrayLength() is < 1 or > 256)
            throw new InvalidDataException("Primitive compilation currently requires 1 to 256 geometry entities per approved native sequence.");

        List<NativeToolInfo> liveTools = ReadLiveNativeTools(host);
        string primitiveToolId = host + ".create_primitive_solid";
        NativeToolInfo primitiveTool = liveTools.FirstOrDefault(tool =>
            string.Equals(tool.ToolId, primitiveToolId, StringComparison.Ordinal) && !tool.ReadOnly)
            ?? throw new InvalidOperationException(
                "The connected " + host + " host does not currently publish its writable " + primitiveToolId + " tool.");

        var actions = new List<object>();
        var summaries = new List<string>();
        int totalArgumentCharacters = 0;
        int entityIndex = 0;
        foreach (JsonElement entity in geometry.EnumerateArray())
        {
            string id = GetString(entity, "id");
            string name = GetString(entity, "name");
            string kind = GetString(entity, "kind");
            string label = string.IsNullOrWhiteSpace(name) ? id : name;
            string nativePrimitive = kind;
            var nativeArguments = new Dictionary<string, object?>(StringComparer.Ordinal)
            {
                ["units"] = "mm",
                ["label"] = label
            };

            switch (kind)
            {
                case "box":
                {
                    double[] position = ReadFiniteVector3(entity, "position_mm");
                    double[] size = ReadFiniteVector3(entity, "size_mm");
                    if (size.Any(value => value <= 0))
                        throw new InvalidDataException("Box '" + id + "' has non-positive dimensions.");
                    nativeArguments["primitive"] = "box";
                    nativeArguments["center_mm"] = new[]
                    {
                        position[0] + size[0] / 2.0,
                        position[1] + size[1] / 2.0,
                        position[2] + size[2] / 2.0
                    };
                    nativeArguments["size_mm"] = size;
                    break;
                }
                case "cylinder":
                {
                    double[] center = ReadFiniteVector3(entity, "center_mm");
                    double[] axis = NormalizeFiniteVector(ReadFiniteVector3(entity, "axis"), "cylinder " + id + " axis");
                    double radius = ReadFiniteNumber(entity, "radius_mm");
                    double height = ReadFiniteNumber(entity, "height_mm");
                    if (radius <= 0 || height <= 0)
                        throw new InvalidDataException("Cylinder '" + id + "' radius and height must be positive.");
                    nativeArguments["primitive"] = "cylinder";
                    nativeArguments["base_center_mm"] = new[]
                    {
                        center[0] - axis[0] * height / 2.0,
                        center[1] - axis[1] * height / 2.0,
                        center[2] - axis[2] * height / 2.0
                    };
                    nativeArguments["axis_mm"] = axis;
                    nativeArguments["radius_mm"] = radius;
                    nativeArguments["height_mm"] = height;
                    break;
                }
                case "cone":
                {
                    if (host == "revit")
                        throw new InvalidDataException("Revit's current DirectShape primitive adapter does not advertise cone creation. This design cannot be compiled for Revit without an implemented live native cone tool.");
                    double[] center = ReadFiniteVector3(entity, "center_mm");
                    double[] axis = NormalizeFiniteVector(ReadFiniteVector3(entity, "axis"), "cone " + id + " axis");
                    double baseRadius = ReadFiniteNumber(entity, "base_radius_mm");
                    double topRadius = ReadFiniteNumber(entity, "top_radius_mm");
                    double height = ReadFiniteNumber(entity, "height_mm");
                    if (baseRadius <= 0 || topRadius < 0 || topRadius >= baseRadius || height <= 0)
                        throw new InvalidDataException("Cone '" + id + "' requires a positive base radius/height and a smaller non-negative top radius.");
                    nativeArguments["primitive"] = "cone";
                    nativeArguments["base_center_mm"] = new[]
                    {
                        center[0] - axis[0] * height / 2.0,
                        center[1] - axis[1] * height / 2.0,
                        center[2] - axis[2] * height / 2.0
                    };
                    nativeArguments["axis_mm"] = axis;
                    nativeArguments["base_radius_mm"] = baseRadius;
                    nativeArguments["top_radius_mm"] = topRadius;
                    nativeArguments["height_mm"] = height;
                    break;
                }
                case "sphere":
                {
                    if (host == "revit")
                        throw new InvalidDataException("Revit's current DirectShape primitive adapter does not advertise sphere creation.");
                    nativeArguments["primitive"] = "sphere";
                    nativeArguments["center_mm"] = ReadFiniteVector3(entity, "center_mm");
                    nativeArguments["radius_mm"] = ReadFiniteNumber(entity, "radius_mm");
                    if ((double)nativeArguments["radius_mm"]! <= 0)
                        throw new InvalidDataException("Sphere '" + id + "' radius must be positive.");
                    break;
                }
                case "torus":
                {
                    if (host == "revit")
                        throw new InvalidDataException("Revit's current DirectShape primitive adapter does not advertise torus creation.");
                    double majorRadius = ReadFiniteNumber(entity, "major_radius_mm");
                    double minorRadius = ReadFiniteNumber(entity, "minor_radius_mm");
                    if (majorRadius <= 0 || minorRadius <= 0 || minorRadius >= majorRadius)
                        throw new InvalidDataException("Torus '" + id + "' requires positive radii with minor_radius_mm < major_radius_mm.");
                    nativeArguments["primitive"] = "torus";
                    nativeArguments["center_mm"] = ReadFiniteVector3(entity, "center_mm");
                    nativeArguments["axis_mm"] = NormalizeFiniteVector(ReadFiniteVector3(entity, "axis"), "torus " + id + " axis");
                    nativeArguments["major_radius_mm"] = majorRadius;
                    nativeArguments["minor_radius_mm"] = minorRadius;
                    break;
                }
                default:
                    throw new InvalidDataException(
                        "The first general native compiler supports only box, cylinder, cone, sphere and torus entities. Unsupported entity '" +
                        id + "' has kind '" + kind + "'. No geometry was dropped.");
            }

            nativeArguments["coordinate_system"] = host switch
            {
                "autocad" => "world",
                "freecad" => "document_world",
                "revit" => "project_internal_origin",
                _ => throw new InvalidOperationException("Unsupported native primitive host.")
            };

            using JsonDocument argumentsDocument = JsonDocument.Parse(
                JsonSerializer.Serialize(nativeArguments));
            JsonElement arguments = argumentsDocument.RootElement;
            HostHandoffStore.ValidateNativeToolArguments(arguments, primitiveTool.Schema);
            string argumentsJson = arguments.GetRawText();
            totalArgumentCharacters += argumentsJson.Length;
            if (totalArgumentCharacters > 256 * 1024)
                throw new InvalidDataException("The compiled primitive action sequence exceeds the 256 KB typed-argument limit.");

            string summary = "Create native " + nativePrimitive + " geometry '" + label + "' from " + id + ".";
            actions.Add(new
            {
                tool_id = primitiveTool.ToolId,
                schema_hash = primitiveTool.SchemaHash,
                arguments = arguments.Clone(),
                action_summary = summary
            });
            summaries.Add((++entityIndex).ToString(CultureInfo.InvariantCulture) + ". " + summary);
        }

        return new
        {
            schema_version = "nextai.compiled-native-geometry-sequence.v1",
            status = "ready_for_native_approval",
            host_id = host,
            application_version = primitiveTool.ApplicationVersion,
            primitive_tool_id = primitiveTool.ToolId,
            native_schema_hash = primitiveTool.SchemaHash,
            geometry_entity_count = geometry.GetArrayLength(),
            action_count = actions.Count,
            actions,
            action_summaries = summaries,
            native_mutation_permitted = false,
            native_execution_started = false,
            next_step = "Submit this exact actions array and host to nextai.request_native_action_sequence. The Windows user must review and approve the complete proposal.",
            limitations = new[]
            {
                "This first general geometry compiler maps only primitive solids; it does not yet compile general curve/profile entities or the feature graph.",
                "Constraints, dimensions and design assertions are rejected rather than silently dropped.",
                "Primitive construction is native geometry, not a parametric feature history or semantic BIM object.",
                "The native sequence remains non-atomic and requires one verified receipt per operation."
            }
        };
    }

    private static object CompileCurveGeometryDesign(string host, JsonElement root, JsonElement geometry)
    {
        if (geometry.GetArrayLength() is < 1 or > 256)
            throw new InvalidDataException("Curve compilation requires 1 to 256 geometry entities.");
        if (geometry.EnumerateArray().Any(entity =>
            GetString(entity, "kind") is not ("line" or "polyline" or "circle" or "arc")))
            throw new InvalidDataException(
                "Curve and primitive solids cannot yet be mixed in one compiled design. Split the design into separately reviewed sequences; no geometry was dropped.");

        JsonElement coordinate = root.GetProperty("coordinate_system");
        if (GetString(coordinate, "frame") != "document_world")
            throw new InvalidDataException("Curve compilation currently requires document_world coordinates.");
        double[] origin = ReadFiniteVector3(coordinate, "origin_mm");
        double[] xAxis = ReadFiniteVector3(coordinate, "x_axis");
        double[] yAxis = ReadFiniteVector3(coordinate, "y_axis");
        double[] zAxis = ReadFiniteVector3(coordinate, "z_axis");
        if (!VectorAlmostEqual(origin, new[] { 0.0, 0.0, 0.0 }) ||
            !VectorAlmostEqual(xAxis, new[] { 1.0, 0.0, 0.0 }) ||
            !VectorAlmostEqual(yAxis, new[] { 0.0, 1.0, 0.0 }) ||
            !VectorAlmostEqual(zAxis, new[] { 0.0, 0.0, 1.0 }))
            throw new InvalidDataException("Curve compilation currently requires the identity document-world frame.");

        List<NativeToolInfo> liveTools = ReadLiveNativeTools(host);
        var actions = new List<object>();
        var summaries = new List<string>();
        int totalArgumentCharacters = 0;
        int entityIndex = 0;

        NativeToolInfo RequireTool(string id)
        {
            return liveTools.FirstOrDefault(tool =>
                string.Equals(tool.ToolId, id, StringComparison.Ordinal) && !tool.ReadOnly)
                ?? throw new InvalidOperationException(
                    "The connected " + host + " host does not currently publish writable " + id + ".");
        }

        void AddAction(string toolId, Dictionary<string, object?> values, string summary)
        {
            NativeToolInfo tool = RequireTool(toolId);
            using JsonDocument argsDocument = JsonDocument.Parse(JsonSerializer.Serialize(values));
            JsonElement args = argsDocument.RootElement;
            HostHandoffStore.ValidateNativeToolArguments(args, tool.Schema);
            string rawArguments = args.GetRawText();
            totalArgumentCharacters += rawArguments.Length;
            if (totalArgumentCharacters > 256 * 1024)
                throw new InvalidDataException("The compiled curve sequence exceeds the 256 KB typed-argument limit.");
            actions.Add(new
            {
                tool_id = tool.ToolId,
                schema_hash = tool.SchemaHash,
                arguments = args.Clone(),
                action_summary = summary
            });
            summaries.Add((++entityIndex).ToString(CultureInfo.InvariantCulture) + ". " + summary);
        }

        string coordinateSystem = host switch
        {
            "autocad" => "world",
            "freecad" => "document_world",
            "revit" => "project_internal_origin",
            _ => throw new InvalidOperationException("Unsupported curve compiler host.")
        };

        foreach (JsonElement entity in geometry.EnumerateArray())
        {
            string id = GetString(entity, "id");
            string name = GetString(entity, "name");
            string label = string.IsNullOrWhiteSpace(name) ? id : name;
            string kind = GetString(entity, "kind");
            if (kind == "line")
            {
                double[] start = ReadFiniteVector3(entity, "start_mm");
                double[] end = ReadFiniteVector3(entity, "end_mm");
                if (VectorAlmostEqual(start, end))
                    throw new InvalidDataException("Line '" + id + "' has zero length.");
                string toolId = host switch
                {
                    "autocad" => "autocad.create_line",
                    "freecad" => "freecad.create_draft_line",
                    "revit" => "revit.create_model_curve",
                    _ => throw new InvalidOperationException("Unsupported line host.")
                };
                var lineArguments = new Dictionary<string, object?>
                {
                    ["start"] = start, ["end"] = end, ["units"] = "mm",
                    ["coordinate_system"] = coordinateSystem
                };
                if (host == "autocad") lineArguments["layer"] = label;
                else if (host == "freecad") lineArguments["label"] = label;
                AddAction(toolId, lineArguments, "Create native line '" + label + "'.");
                continue;
            }

            if (kind == "polyline")
            {
                JsonElement pointNodes = entity.GetProperty("points_mm");
                var points = pointNodes.EnumerateArray()
                    .Select(point => new[] { point[0].GetDouble(), point[1].GetDouble(), point[2].GetDouble() })
                    .ToList();
                bool closed = entity.GetProperty("closed").GetBoolean();
                if (host == "autocad")
                {
                    double elevation = points[0][2];
                    if (points.Any(point => Math.Abs(point[2] - elevation) > 1e-6))
                        throw new InvalidDataException("AutoCAD polyline '" + id + "' must be planar at one elevation; use native 3D line segments or a host tool that supports 3D polylines.");
                    AddAction("autocad.create_polyline", new Dictionary<string, object?>
                    {
                        ["vertices"] = points.Select(point => new[] { point[0], point[1] }).ToArray(),
                        ["closed"] = closed, ["elevation"] = elevation, ["units"] = "mm",
                        ["coordinate_system"] = coordinateSystem, ["layer"] = label
                    }, "Create native polyline '" + label + "'.");
                }
                else if (host == "freecad")
                {
                    AddAction("freecad.create_draft_wire", new Dictionary<string, object?>
                    {
                        ["points"] = points, ["closed"] = closed, ["units"] = "mm",
                        ["coordinate_system"] = coordinateSystem, ["label"] = label
                    }, "Create native polyline '" + label + "'.");
                }
                else
                {
                    int segmentCount = closed ? points.Count : points.Count - 1;
                    for (int index = 0; index < segmentCount; index++)
                    {
                        double[] start = points[index];
                        double[] end = points[(index + 1) % points.Count];
                        if (VectorAlmostEqual(start, end))
                            throw new InvalidDataException("Polyline '" + id + "' contains a zero-length segment.");
                        AddAction("revit.create_model_curve", new Dictionary<string, object?>
                        {
                            ["start"] = start, ["end"] = end, ["units"] = "mm",
                            ["coordinate_system"] = coordinateSystem
                        }, "Create native Revit model-curve segment " + (index + 1).ToString(CultureInfo.InvariantCulture) + " of '" + label + "'.");
                    }
                }
                continue;
            }

            if (kind == "circle")
            {
                if (host == "revit")
                    throw new InvalidDataException("Revit's current live model-curve tool creates line segments only; a native circle tool is not advertised. The circle was not approximated.");
                double[] center = ReadFiniteVector3(entity, "center_mm");
                double radius = ReadFiniteNumber(entity, "radius_mm");
                if (radius <= 0) throw new InvalidDataException("Circle '" + id + "' radius must be positive.");
                var circleArguments = new Dictionary<string, object?>
                {
                    ["center"] = center, ["radius"] = radius, ["units"] = "mm",
                    ["coordinate_system"] = coordinateSystem
                };
                if (host == "autocad") circleArguments["layer"] = label;
                else circleArguments["label"] = label;
                AddAction(host == "freecad" ? "freecad.create_draft_circle" : "autocad.create_circle", circleArguments, "Create native circle '" + label + "'.");
                continue;
            }

            if (kind == "arc")
            {
                if (host != "autocad")
                    throw new InvalidDataException("The connected " + host + " adapter does not currently advertise a native arc-creation tool. The arc was not approximated.");
                double[] center = ReadFiniteVector3(entity, "center_mm");
                double radius = ReadFiniteNumber(entity, "radius_mm");
                double startAngle = ReadFiniteNumber(entity, "start_angle_degrees");
                double endAngle = ReadFiniteNumber(entity, "end_angle_degrees");
                if (radius <= 0 || Math.Abs(endAngle - startAngle) < 1e-9)
                    throw new InvalidDataException("Arc '" + id + "' requires a positive radius and distinct start/end angles.");
                AddAction("autocad.create_arc", new Dictionary<string, object?>
                {
                    ["center"] = center, ["radius"] = radius,
                    ["start_angle_degrees"] = startAngle, ["end_angle_degrees"] = endAngle,
                    ["units"] = "mm", ["coordinate_system"] = coordinateSystem, ["layer"] = label
                }, "Create native arc '" + label + "'.");
            }
        }

        return new
        {
            schema_version = "nextai.compiled-native-geometry-sequence.v1",
            status = "ready_for_native_approval",
            host_id = host,
            geometry_entity_count = geometry.GetArrayLength(),
            action_count = actions.Count,
            actions,
            action_summaries = summaries,
            native_mutation_permitted = false,
            native_execution_started = false,
            next_step = "Submit this exact actions array and host to nextai.request_native_action_sequence. The Windows user must review and approve the complete proposal.",
            limitations = new[]
            {
                "Curves are compiled to exact live host tools: AutoCAD line/polyline/circle/arc, FreeCAD line/polyline/circle, and Revit model-curve line segments.",
                "Revit polylines are emitted as connected native model-curve segments, not as a single polyline element.",
                "Revit circles and non-AutoCAD arcs are rejected rather than approximated.",
                "Curve and primitive-solid entities must currently be submitted as separate reviewed sequences.",
                "Constraints, dimensions and design assertions remain outside this compiler and are never silently omitted.",
                "The compiled sequence is a proposal only; local approval and native receipts are still required."
            }
        };
    }

    private static double[] ReadFiniteVector3(JsonElement parent, string name)
    {
        if (!parent.TryGetProperty(name, out JsonElement value) ||
            value.ValueKind != JsonValueKind.Array || value.GetArrayLength() != 3)
            throw new InvalidDataException(name + " must be a three-component finite vector.");
        var components = new double[3];
        for (int index = 0; index < 3; index++)
        {
            if (value[index].ValueKind != JsonValueKind.Number ||
                !value[index].TryGetDouble(out double component) ||
                double.IsNaN(component) || double.IsInfinity(component))
                throw new InvalidDataException(name + " contains a non-finite component.");
            components[index] = component;
        }
        return components;
    }

    private static double[] NormalizeFiniteVector(double[] vector, string label)
    {
        double length = Math.Sqrt(vector.Sum(value => value * value));
        if (double.IsNaN(length) || double.IsInfinity(length) || length <= 1e-9)
            throw new InvalidDataException(label + " must be non-zero and finite.");
        return vector.Select(value => value / length).ToArray();
    }

    private static bool VectorAlmostEqual(double[] left, double[] right)
    {
        if (left.Length != right.Length) return false;
        return left.Zip(right, (a, b) => Math.Abs(a - b) <= 1e-9).All(equal => equal);
    }

    private static double ReadFiniteNumber(JsonElement parent, string name)
    {
        if (!parent.TryGetProperty(name, out JsonElement value) ||
            value.ValueKind != JsonValueKind.Number ||
            !value.TryGetDouble(out double number) ||
            !double.IsFinite(number))
            throw new InvalidDataException(name + " must be finite.");
        return number;
    }

    private static JsonElement LoadGeometryDesignIntentSchema()
    {
        const string resourceName = "NextAI.McpServer.geometry-design-intent.schema.v1.json";
        using Stream stream = typeof(Program).Assembly.GetManifestResourceStream(resourceName)
            ?? throw new FileNotFoundException("Embedded NextAI general geometry-design intent schema is missing.");
        using JsonDocument document = JsonDocument.Parse(stream);
        return document.RootElement.Clone();
    }

    private static JsonElement LoadSketchObservationSchema()
    {
        const string resourceName = "NextAI.McpServer.sketch-observation.schema.v1.json";
        using Stream stream = typeof(Program).Assembly.GetManifestResourceStream(resourceName)
            ?? throw new FileNotFoundException("Embedded NextAI sketch-observation schema is missing.");
        using JsonDocument document = JsonDocument.Parse(stream);
        return document.RootElement.Clone();
    }

    private static object PreviewSketchGeometry(JsonElement request)
    {
        string rawObservation = GetRequiredString(request, "sketch_observation_json");
        if (rawObservation.Length > 512_000)
            throw new InvalidDataException("The sketch observation exceeds the 512 KB limit.");
        using JsonDocument observation = JsonDocument.Parse(rawObservation);
        JsonElement sourceImage = observation.RootElement.TryGetProperty("source_image", out JsonElement imageNode)
            ? imageNode : default;
        string sourceRef = GetString(sourceImage, "path");
        string sourceHash = GetString(sourceImage, "sha256");
        bool sourceFileBytesVerified = SketchImageSource.MatchesActiveSource(sourceRef, sourceHash);
        object result = SketchGeometryNormalizer.Normalize(observation.RootElement, sourceFileBytesVerified);
        return new
        {
            status = "review_only_preview",
            source = "external_vision_or_human_vector_observation",
            geometry = result,
            note = "This tool normalises supplied vector strokes. It does not inspect the source pixels, identify rooms, infer wall thickness, approve geometry or execute native drawing actions."
        };
    }

    private static object RequestBuildingModel(JsonElement request)
    {
        string host = RequiredHost(request);
        string rawModel = GetRequiredString(request, "building_model_json");
        string summary = GetRequiredString(request, "action_summary");
        if (rawModel.Length > MaximumArgumentCharacters)
            throw new InvalidDataException("The shared building model exceeds the 64 KB action limit.");
        using JsonDocument source = JsonDocument.Parse(rawModel);
        string nativePayload = CompileBuildingModelPayload(host, source.RootElement);
        if (nativePayload.Length > MaximumArgumentCharacters)
            throw new InvalidDataException("The compiled native building payload exceeds the 64 KB action limit.");

        string requiredToolId = host == "bimcraft" ? "bimcraft.create_floor_plan" : host + ".create_floor_plan";
        NativeToolInfo? nativeTool = ReadLiveNativeTools(host)
            .FirstOrDefault(tool => string.Equals(tool.ToolId, requiredToolId, StringComparison.Ordinal));
        if (nativeTool is null)
            throw new InvalidOperationException("The selected host does not currently publish its exact live " + requiredToolId + " tool.");

        using JsonDocument wrapper = JsonDocument.Parse(JsonSerializer.Serialize(new
        {
            host,
            tool_id = nativeTool.ToolId,
            schema_hash = nativeTool.SchemaHash,
            action_summary = summary,
            arguments = new { floor_plan_json = nativePayload }
        }));
        return RequestNativeAction(wrapper.RootElement);
    }

    private static string CompileBuildingModelPayload(string host, JsonElement model, bool allowDeferredMep = false)
    {
        if (model.ValueKind != JsonValueKind.Object ||
            GetString(model, "contract_version") != "nextai.building-model-intent.v1" ||
            GetString(model, "schema_version") != "1.0.0" ||
            GetString(model, "units") != "mm")
            throw new InvalidDataException("Expected contract_version='nextai.building-model-intent.v1', schema_version='1.0.0', units='mm'.");

        if (!model.TryGetProperty("mutation_permitted", out JsonElement mutation) ||
            mutation.ValueKind != JsonValueKind.False)
            throw new InvalidDataException("A building intent never grants write permission. mutation_permitted must be the boolean false.");
        if (GetString(model, "planning_disposition") != "actions_proposed")
            throw new InvalidDataException("The building model still requires clarification. Resolve the uncertainty register before requesting native drawing.");

        if (!model.TryGetProperty("uncertainty_register", out JsonElement uncertainties) ||
            uncertainties.ValueKind != JsonValueKind.Array)
            throw new InvalidDataException("A complete uncertainty_register is required.");
        foreach (JsonElement item in uncertainties.EnumerateArray())
        {
            string status = GetString(item, "status");
            if (status is "unknown" or "assumed")
                throw new InvalidDataException(
                    $"'{GetString(item, "field")}' is {status}. Ask the listed clarification question before creating native geometry: {GetString(item, "question")}");
        }

        if (!model.TryGetProperty("engineering", out JsonElement engineering) ||
            engineering.ValueKind != JsonValueKind.Object ||
            !engineering.TryGetProperty("services_requested", out JsonElement services) ||
            services.ValueKind != JsonValueKind.Array ||
            services.GetArrayLength() == 0)
            throw new InvalidDataException("engineering.services_requested must be a non-empty array.");
        string[] requestedServices = services.EnumerateArray().Select(x => x.GetString() ?? "").ToArray();
        string[] knownServices = { "architectural", "electrical", "mechanical", "plumbing" };
        string[] unsupportedServices = requestedServices
            .Where(service => !knownServices.Contains(service, StringComparer.OrdinalIgnoreCase)).ToArray();
        if (unsupportedServices.Length > 0)
            throw new InvalidDataException("Unsupported engineering services: " + string.Join(", ", unsupportedServices));
        if (!allowDeferredMep && requestedServices.Any(x => !string.Equals(x, "architectural", StringComparison.OrdinalIgnoreCase)))
            throw new InvalidDataException(
                "This action submits architectural geometry only. Inspect the building execution plan and submit MEP as separate exact live native-tool proposals.");

        JsonElement design3d = model.GetProperty("three_dimensional_intent");
        string mode = GetString(design3d, "mode");
        var objects = design3d.TryGetProperty("objects", out JsonElement objectList) &&
            objectList.ValueKind == JsonValueKind.Array
            ? objectList.EnumerateArray().Select(x => x.GetString() ?? "").ToHashSet(StringComparer.Ordinal)
            : new HashSet<string>(StringComparer.Ordinal);
        if (host == "autocad")
        {
            if (mode != "two_dimensional_drawing")
                throw new InvalidDataException("The current AutoCAD multi-storey building builder creates editable 2D storey plans and 2D stair details, not a 3D building model. Select two_dimensional_drawing or use a host with verified 3D building capabilities.");
            string[] unsupported = objects.Where(x => x is "floor_slabs" or "slab_openings" or "roof" or "ducts" or "pipes" or "cable_trays" or "conduits" or "equipment").ToArray();
            if (unsupported.Length > 0)
                throw new InvalidDataException("The current AutoCAD building-plan builder does not create these requested objects: " + string.Join(", ", unsupported));
        }
        else if (host == "revit")
        {
            if (mode is not ("two_dimensional_drawing" or "three_dimensional_massing"))
                throw new InvalidDataException("The current Revit builder supports two_dimensional_drawing or three_dimensional_massing. Native parametric MEP and 3D stair geometry remain separate capability gates.");
            string[] unsupported = objects.Where(x => x is "ducts" or "pipes" or "cable_trays" or "conduits" or "equipment" or "mep_routes").ToArray();
            if (unsupported.Length > 0)
                throw new InvalidDataException("The current Revit architectural builder does not create these requested MEP/equipment objects: " + string.Join(", ", unsupported));
            if (mode == "three_dimensional_massing" &&
                (!objects.Contains("floor_slabs") || !objects.Contains("slab_openings") || !objects.Contains("roof")))
                throw new InvalidDataException("Revit three_dimensional_massing currently requires explicit floor_slabs, slab_openings and roof intent. The building compiler emits 2D stair plan details; after the base/top levels exist, a separate approved revit.create_stair action can create native straight or dog-leg 3D stair runs.");
        }
        else if (host is "freecad" or "bimcraft")
        {
            if (mode == "two_dimensional_drawing")
                throw new InvalidDataException($"The {host} multi-storey building route is a native 3D geometry route; choose three_dimensional_massing or native_parametric_model.");
            string[] unsupported = objects.Where(x => x is "ducts" or "pipes" or "cable_trays" or "conduits" or "equipment").ToArray();
            if (unsupported.Length > 0)
                throw new InvalidDataException($"The {host} multi-storey architectural route does not generate these MEP/equipment objects yet: " + string.Join(", ", unsupported));
        }

        if (!model.TryGetProperty("building", out JsonElement building) ||
            building.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("The building identity and footprint are required.");
        string buildingName = GetString(building, "name");
        if (string.IsNullOrWhiteSpace(buildingName)) buildingName = "NextAI Building";
        JsonElement footprint = building.GetProperty("footprint");
        double buildingWidth = RequiredFiniteNumber(footprint, "width_mm", 1500, 100000);
        double buildingDepth = RequiredFiniteNumber(footprint, "depth_mm", 1500, 100000);
        JsonElement plot = building.TryGetProperty("plot", out JsonElement definedPlot) &&
            definedPlot.ValueKind == JsonValueKind.Object ? definedPlot : footprint;
        double plotWidth = RequiredFiniteNumber(plot, "width_mm", 1500, 100000);
        double plotDepth = RequiredFiniteNumber(plot, "depth_mm", 1500, 100000);
        if (buildingWidth > plotWidth || buildingDepth > plotDepth)
            throw new InvalidDataException("The plot/coordination boundary must contain the complete building footprint.");

        if (!model.TryGetProperty("levels", out JsonElement levels) ||
            levels.ValueKind != JsonValueKind.Array || levels.GetArrayLength() is < 1 or > 100)
            throw new InvalidDataException("levels must contain 1 to 100 independently defined storeys.");

        var levelRows = new List<Dictionary<string, object>>();
        var levelIds = new List<string>();
        var plates = new Dictionary<string, Dictionary<string, double>>(StringComparer.Ordinal);
        double expectedElevation = 0;
        int levelIndex = 0;
        foreach (JsonElement level in levels.EnumerateArray())
        {
            string id = GetString(level, "id");
            string name = GetString(level, "name");
            if (string.IsNullOrWhiteSpace(id) || string.IsNullOrWhiteSpace(name) || levelIds.Contains(id, StringComparer.Ordinal))
                throw new InvalidDataException($"levels[{levelIndex}] requires a unique id and name.");
            double elevation = RequiredFiniteNumber(level, "elevation_mm", 0, 1000000);
            double floorToFloor = RequiredFiniteNumber(level, "floor_to_floor_height_mm", 2000, 20000);
            double clearHeight = RequiredFiniteNumber(level, "clear_ceiling_height_mm", 1800, 15000);
            double slab = RequiredFiniteNumber(level, "slab_thickness_mm", 1, 1500);
            double serviceZone = level.TryGetProperty("ceiling_service_zone_mm", out JsonElement serviceNode)
                ? RequiredFiniteNumber(level, "ceiling_service_zone_mm", 0, 3000) : 0;
            if (clearHeight + slab + serviceZone > floorToFloor + 1e-6)
                throw new InvalidDataException($"Level '{name}' clear ceiling, slab and service zone exceed the floor-to-floor height.");
            if (Math.Abs(elevation - expectedElevation) > 1.0)
                throw new InvalidDataException($"Level '{name}' is not vertically coordinated; expected elevation {expectedElevation:g} mm.");
            expectedElevation = elevation + floorToFloor;

            JsonElement floorPlan = level.GetProperty("floor_plan");
            ValidateFloorPlanProposal(floorPlan);
            double planWidth = RequiredFiniteNumber(floorPlan.GetProperty("envelope"), "width_mm", 1500, 100000);
            double planDepth = RequiredFiniteNumber(floorPlan.GetProperty("envelope"), "depth_mm", 1500, 100000);
            if (RequiredFiniteNumber(floorPlan, "wall_height_mm", 2000, 10000) > clearHeight + 1.0)
                throw new InvalidDataException($"Level '{name}' wall height exceeds its clear ceiling height.");
            JsonElement floorPlate = level.TryGetProperty("floor_plate", out JsonElement fp) &&
                fp.ValueKind == JsonValueKind.Object ? fp : default;
            double plateX = floorPlate.ValueKind == JsonValueKind.Object ? RequiredFiniteNumber(floorPlate, "x_mm", 0, plotWidth) : 0;
            double plateY = floorPlate.ValueKind == JsonValueKind.Object ? RequiredFiniteNumber(floorPlate, "y_mm", 0, plotDepth) : 0;
            double plateW = floorPlate.ValueKind == JsonValueKind.Object ? RequiredFiniteNumber(floorPlate, "width_mm", 1500, 100000) : planWidth;
            double plateD = floorPlate.ValueKind == JsonValueKind.Object ? RequiredFiniteNumber(floorPlate, "depth_mm", 1500, 100000) : planDepth;
            if (Math.Abs(planWidth - plateW) > 1.0 || Math.Abs(planDepth - plateD) > 1.0)
                throw new InvalidDataException($"Level '{name}' floor-plan envelope must match its floor_plate dimensions.");
            if (plateX + plateW > plotWidth + 1e-6 || plateY + plateD > plotDepth + 1e-6)
                throw new InvalidDataException($"Level '{name}' floor plate extends outside the plot/coordination boundary.");
            plates[id] = new Dictionary<string, double>
            {
                ["x_mm"] = plateX, ["y_mm"] = plateY, ["width_mm"] = plateW, ["depth_mm"] = plateD
            };

            var plan = CopyObject(floorPlan);
            plan["building_name"] = buildingName;
            plan["storey_id"] = id;
            plan["storey_name"] = name;
            var levelPayload = new Dictionary<string, object>
            {
                ["level_id"] = id,
                ["level_name"] = name,
                ["finished_floor_elevation_mm"] = elevation,
                ["floor_to_floor_height_mm"] = floorToFloor,
                ["clear_ceiling_height_mm"] = clearHeight,
                ["slab_thickness_mm"] = slab,
                ["ceiling_service_zone_mm"] = serviceZone,
                ["floor_plate"] = plates[id],
                ["floor_plan"] = plan
            };
            levelRows.Add(levelPayload);
            levelIds.Add(id);
            levelIndex++;
        }

        if (levelRows.Count == 1)
        {
            if (host == "freecad" && mode == "two_dimensional_drawing")
                throw new InvalidDataException("FreeCAD native geometry mode requires three_dimensional_massing or native_parametric_model.");
            var single = CopyObject(levels[0].GetProperty("floor_plan"));
            single["building_name"] = buildingName;
            single["storey_id"] = levelIds[0];
            single["storey_name"] = GetString(levels[0], "name");
            single["floor_plate"] = plates[levelIds[0]];
            single["plot"] = new { width_mm = plotWidth, depth_mm = plotDepth };
            single["roof"] = model.GetProperty("roof").Clone();
            return JsonSerializer.Serialize(single);
        }

        var stairRows = new List<Dictionary<string, object>>();
        if (!model.TryGetProperty("vertical_circulation", out JsonElement routes) ||
            routes.ValueKind != JsonValueKind.Array)
            throw new InvalidDataException("vertical_circulation must be an explicit array; use [] only for a single-storey project.");
        foreach (JsonElement route in routes.EnumerateArray())
        {
            string kind = GetString(route, "kind");
            if (kind != "staircase")
                throw new InvalidDataException($"Vertical route '{GetString(route, "id")}' is a {kind}; the shared building compiler currently requires a verified staircase route and does not generate lifts.");
            string lower = GetString(route, "lower_level_id");
            string upper = GetString(route, "upper_level_id");
            int lowerIndex = levelIds.IndexOf(lower);
            int upperIndex = levelIds.IndexOf(upper);
            if (lowerIndex < 0 || upperIndex != lowerIndex + 1)
                throw new InvalidDataException("Each staircase must connect two adjacent declared levels.");
            string shape = GetString(route, "shape").ToLowerInvariant();
            if (shape is not ("straight" or "dog_leg" or "half_turn"))
                throw new InvalidDataException($"Staircase shape '{shape}' is not currently executable by the {host} multi-storey builder. Use straight, dog_leg or half_turn, or request clarification.");
            if (host == "freecad" && stairRows.Any(item =>
                string.Equals((string)item["upper_level_id"], upper, StringComparison.Ordinal)))
                throw new InvalidDataException("The current FreeCAD multi-storey stair builder accepts one primary staircase per adjacent level pair.");

            Dictionary<string, double> footprintRect = ReadRectangle(route.GetProperty("footprint"), $"staircase '{GetString(route, "id")}' footprint");
            Dictionary<string, double> openingRect = ReadRectangle(route.GetProperty("opening"), $"staircase '{GetString(route, "id")}' opening");
            EnsureRectangleInside(footprintRect, plates[lower], "staircase footprint");
            EnsureRectangleInside(openingRect, plates[upper], "upper slab stair opening");
            EnsureRectangleInside(openingRect, footprintRect, "upper slab stair opening within staircase footprint");
            double clearWidth = RequiredFiniteNumber(route, "clear_width_mm", 900, 5000);
            double riserHeight = route.TryGetProperty("riser_height_mm", out JsonElement riserNode)
                ? RequiredFiniteNumber(route, "riser_height_mm", 130, 190) : 180.0;
            double landingDepth = route.TryGetProperty("landing_depth_mm", out JsonElement landingDepthNode)
                ? RequiredFiniteNumber(route, "landing_depth_mm", 700, 5000) : clearWidth;
            var stair = new Dictionary<string, object>
            {
                ["source_level_id"] = lower,
                ["upper_level_id"] = upper,
                ["type"] = shape,
                ["clear_width_mm"] = clearWidth,
                ["stairwell_rect"] = footprintRect,
                ["slab_opening_rect"] = openingRect,
                ["tread_depth_mm"] = route.TryGetProperty("tread_depth_mm", out JsonElement tread) ? RequiredFiniteNumber(route, "tread_depth_mm", 200, 400) : 280,
                ["riser_height_mm"] = riserHeight,
                ["landing_depth_mm"] = landingDepth
            };
            if (host == "bimcraft")
            {
                if (!route.TryGetProperty("run_path", out JsonElement runPath) ||
                    runPath.ValueKind != JsonValueKind.Object ||
                    !runPath.TryGetProperty("start_mm", out JsonElement startPoint) ||
                    !runPath.TryGetProperty("end_mm", out JsonElement endPoint) ||
                    startPoint.ValueKind != JsonValueKind.Array || startPoint.GetArrayLength() != 2 ||
                    endPoint.ValueKind != JsonValueKind.Array || endPoint.GetArrayLength() != 2)
                    throw new InvalidDataException(
                        $"BIMCraft staircase '{GetString(route, "id")}' requires run_path.start_mm and run_path.end_mm. The stairwell rectangle does not define flight orientation.");

                double sx = startPoint[0].GetDouble(), sy = startPoint[1].GetDouble();
                double ex = endPoint[0].GetDouble(), ey = endPoint[1].GetDouble();
                bool InsideFootprint(double x, double y) =>
                    double.IsFinite(x) && double.IsFinite(y) &&
                    x >= footprintRect["x_mm"] - 1.0 && y >= footprintRect["y_mm"] - 1.0 &&
                    x <= footprintRect["x_mm"] + footprintRect["width_mm"] + 1.0 &&
                    y <= footprintRect["y_mm"] + footprintRect["depth_mm"] + 1.0;
                if (!InsideFootprint(sx, sy) || !InsideFootprint(ex, ey) ||
                    Math.Abs(sx - ex) + Math.Abs(sy - ey) < 900)
                    throw new InvalidDataException(
                        $"BIMCraft staircase '{GetString(route, "id")}' run_path points [{sx.ToString(CultureInfo.InvariantCulture)},{sy.ToString(CultureInfo.InvariantCulture)}] -> [{ex.ToString(CultureInfo.InvariantCulture)},{ey.ToString(CultureInfo.InvariantCulture)}] must be distinct and lie inside stairwell rectangle [{footprintRect["x_mm"].ToString(CultureInfo.InvariantCulture)},{footprintRect["y_mm"].ToString(CultureInfo.InvariantCulture)},{footprintRect["width_mm"].ToString(CultureInfo.InvariantCulture)},{footprintRect["depth_mm"].ToString(CultureInfo.InvariantCulture)}].");

                if (!runPath.TryGetProperty("landings", out JsonElement landingPaths) ||
                    landingPaths.ValueKind != JsonValueKind.Array)
                    throw new InvalidDataException(
                        $"BIMCraft staircase '{GetString(route, "id")}' requires an explicit run_path.landings array (use [] for a straight stair).");
                if (landingPaths.GetArrayLength() > 0 && Math.Abs(landingDepth - clearWidth) > 1.0)
                    throw new InvalidDataException(
                        $"BIMCraft staircase '{GetString(route, "id")}' requires landing_depth_mm to equal clear_width_mm because the live native stair command sets landing depth from stair width.");
                int maximumRisers = (int)Math.Ceiling(
                    (RequiredFiniteNumber(levels[upperIndex], "elevation_mm", 0, 1000000) -
                     RequiredFiniteNumber(levels[lowerIndex], "elevation_mm", 0, 1000000)) / riserHeight);
                bool hasHalfTurnLanding = false;
                foreach (JsonElement landingPath in landingPaths.EnumerateArray())
                {
                    int afterRisers = landingPath.TryGetProperty("after_risers", out JsonElement afterNode)
                        ? afterNode.GetInt32() : 0;
                    int turnDegrees = landingPath.TryGetProperty("turn_degrees", out JsonElement turnNode)
                        ? turnNode.GetInt32() : int.MinValue;
                    if (afterRisers < 1 || afterRisers >= maximumRisers ||
                        turnDegrees is not (0 or 90 or -90 or 180 or -180))
                        throw new InvalidDataException(
                            $"BIMCraft staircase '{GetString(route, "id")}' landing turns must be 0, ±90 or ±180 degrees after an intermediate riser.");
                    if (turnDegrees is 180 or -180) hasHalfTurnLanding = true;
                }
                if ((shape is "dog_leg" or "half_turn") && !hasHalfTurnLanding)
                    throw new InvalidDataException(
                        $"BIMCraft {shape} staircase '{GetString(route, "id")}' requires an explicit 180-degree returning landing.");
                if (shape == "straight" && landingPaths.GetArrayLength() > 0)
                    throw new InvalidDataException(
                        $"BIMCraft straight staircase '{GetString(route, "id")}' cannot contain a turning landing.");

                stair["native_path"] = runPath.Clone();
            }
            stairRows.Add(stair);
        }

        if (levels.GetArrayLength() > 1)
        {
            for (int i = 0; i < levelIds.Count - 1; i++)
                if (!stairRows.Any(item =>
                    string.Equals((string)item["source_level_id"], levelIds[i], StringComparison.Ordinal) &&
                    string.Equals((string)item["upper_level_id"], levelIds[i + 1], StringComparison.Ordinal)))
                    throw new InvalidDataException($"A staircase must connect {levelIds[i]} to {levelIds[i + 1]} before native creation.");
        }

        var voidRows = new List<Dictionary<string, object>>();
        for (int i = 0; i < levels.GetArrayLength(); i++)
        {
            JsonElement level = levels[i];
            string upperId = levelIds[i];
            if (!level.TryGetProperty("voids", out JsonElement voids) ||
                voids.ValueKind != JsonValueKind.Array) continue;
            if (i == 0 && voids.GetArrayLength() > 0)
                throw new InvalidDataException("The ground level cannot contain an open-to-below void with no lower source level.");
            foreach (JsonElement voidItem in voids.EnumerateArray())
            {
                Dictionary<string, double> rect = ReadRectangle(voidItem.GetProperty("rect"), "level void");
                rect["x_mm"] += plates[upperId]["x_mm"];
                rect["y_mm"] += plates[upperId]["y_mm"];
                var globalVoid = new Dictionary<string, object>
                {
                    ["id"] = GetString(voidItem, "id"),
                    ["source_level_id"] = levelIds[i - 1],
                    ["upper_level_id"] = upperId,
                    ["rect"] = rect
                };
                voidRows.Add(globalVoid);
            }
        }

        JsonElement roof = model.GetProperty("roof");
        string roofType = GetString(roof, "type");
        double roofHeight = RequiredFiniteNumber(roof, "height_mm", 0, 30000);
        if (host is "freecad" or "bimcraft")
        {
            if (host == "bimcraft" && roofType is not ("flat" or "gable"))
                throw new InvalidDataException("The current BIMCraft shared compiler supports confirmed flat and gable roofs only.");
            double pitch;
            if (roof.TryGetProperty("pitch_degrees", out JsonElement explicitPitch))
                pitch = RequiredFiniteNumber(roof, "pitch_degrees", roofType == "flat" ? 0 : 1, 60);
            else
            {
                string ridge = GetString(roof, "ridge_direction");
                if (string.IsNullOrWhiteSpace(ridge)) ridge = "x";
                double overhang = roof.TryGetProperty("overhang_mm", out JsonElement oh) ? RequiredFiniteNumber(roof, "overhang_mm", 0, 1500) : 0;
                double width = plates[levelIds[^1]]["width_mm"] + 2 * overhang;
                double depth = plates[levelIds[^1]]["depth_mm"] + 2 * overhang;
                double run = roofType switch
                {
                    "flat" => 1,
                    "gable" => (ridge == "x" ? depth : width) / 2.0,
                    "shed" => (ridge == "x" ? depth : width),
                    "hip" or "mansard" => Math.Min(width, depth) / 2.0,
                    _ => throw new InvalidDataException($"FreeCAD does not implement roof type '{roofType}'.")
                };
                pitch = roofType == "flat" ? 0 : Math.Atan(roofHeight / run) * 180.0 / Math.PI;
            }
            var freeCadRoof = new Dictionary<string, object>
            {
                ["type"] = roofType,
                ["pitch_degrees"] = pitch,
                ["ridge_direction"] = GetString(roof, "ridge_direction") is "x" or "y" ? GetString(roof, "ridge_direction") : "x",
                ["thickness_mm"] = roof.TryGetProperty("thickness_mm", out JsonElement thickness) ? RequiredFiniteNumber(roof, "thickness_mm", 50, 500) : 150,
                ["overhang_mm"] = roof.TryGetProperty("overhang_mm", out JsonElement overhangNode) ? RequiredFiniteNumber(roof, "overhang_mm", 0, 1500) : 0
            };
            // Flat roofs permit a zero rise. Other roof forms must preserve the confirmed target rise.
            if (roofType != "flat" && (pitch < 1 || pitch > 60))
                throw new InvalidDataException("The confirmed roof rise produces a FreeCAD roof pitch outside the supported 1–60 degree range.");
            roof = default;
            var compiled = new Dictionary<string, object>
            {
                ["schema_version"] = "1.0.0",
                ["units"] = "mm",
                ["building_name"] = buildingName,
                ["plot"] = new { width_mm = plotWidth, depth_mm = plotDepth },
                ["levels"] = levelRows,
                ["staircases"] = stairRows,
                ["voids"] = voidRows,
                ["roof"] = freeCadRoof
            };
            return JsonSerializer.Serialize(compiled);
        }

        if (host == "autocad" || host == "revit")
        {
            var compiled = new Dictionary<string, object>
            {
                ["schema_version"] = "1.0.0",
                ["units"] = "mm",
                ["building_name"] = buildingName,
                ["plot"] = new { width_mm = plotWidth, depth_mm = plotDepth },
                ["levels"] = levelRows,
                ["staircases"] = stairRows,
                ["voids"] = voidRows
            };
            if (host == "revit")
            {
                compiled["roof"] = roof.Clone();
                compiled["three_dimensional_intent"] = design3d.Clone();
            }
            return JsonSerializer.Serialize(compiled);
        }

        throw new InvalidDataException("The selected host has no shared building-model compiler.");
    }

    private static Dictionary<string, object?> CopyObject(JsonElement source)
    {
        var result = new Dictionary<string, object?>(StringComparer.Ordinal);
        foreach (JsonProperty property in source.EnumerateObject())
            result[property.Name] = property.Value.Clone();
        return result;
    }

    private static Dictionary<string, double> ReadRectangle(JsonElement source, string label)
    {
        if (source.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException($"{label} must be a rectangle object.");
        double x = RequiredFiniteNumber(source, "x_mm", 0, 100000);
        double y = RequiredFiniteNumber(source, "y_mm", 0, 100000);
        double width = RequiredFiniteNumber(source, "width_mm", 900, 100000);
        double depth = RequiredFiniteNumber(source, "depth_mm", 900, 100000);
        return new Dictionary<string, double>
        {
            ["x_mm"] = x, ["y_mm"] = y, ["width_mm"] = width, ["depth_mm"] = depth
        };
    }

    private static void EnsureRectangleInside(
        IReadOnlyDictionary<string, double> inner,
        IReadOnlyDictionary<string, double> outer,
        string label)
    {
        if (inner["x_mm"] < outer["x_mm"] - 1e-6 ||
            inner["y_mm"] < outer["y_mm"] - 1e-6 ||
            inner["x_mm"] + inner["width_mm"] > outer["x_mm"] + outer["width_mm"] + 1e-6 ||
            inner["y_mm"] + inner["depth_mm"] > outer["y_mm"] + outer["depth_mm"] + 1e-6)
            throw new InvalidDataException($"The {label} does not fit inside its required rectangle.");
    }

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

    private static object ProposeFloorPlanEdit(JsonElement request)
    {
        string targetRequestId = GetRequiredString(request, "target_request_id").ToLowerInvariant();
        if (!Regex.IsMatch(targetRequestId, "^[0-9a-f]{32}$", RegexOptions.CultureInvariant))
            throw new InvalidDataException("target_request_id must be a 32-character native receipt ID.");
        string afterFloorPlanJson = GetRequiredString(request, "after_floor_plan_json");
        string summary = GetRequiredString(request, "action_summary");
        if (afterFloorPlanJson.Length > 500_000)
            throw new InvalidDataException("The proposed replacement floor plan exceeds the 500 KB planning input limit.");
        if (summary.Length > 800)
            throw new InvalidDataException("action_summary exceeds 800 characters.");

        using JsonDocument receipt = HostHandoffStore.ReadNativeActionResult(targetRequestId)
            ?? throw new InvalidOperationException("The selected source floor-plan receipt does not exist.");
        JsonElement receiptRoot = receipt.RootElement;
        if (!receiptRoot.TryGetProperty("request", out JsonElement sourceRequest) ||
            !receiptRoot.TryGetProperty("result", out JsonElement sourceResult))
            throw new InvalidDataException("The selected source receipt has no request/result envelope.");

        string sourceToolId = GetString(sourceResult, "tool_id");
        string sourceHost = GetString(sourceRequest, "host_id");
        string sourceDocumentId = GetString(sourceResult, "document_id");
        if (GetString(sourceRequest, "request_id") != targetRequestId ||
            GetString(sourceResult, "request_id") != targetRequestId ||
            sourceHost != "autocad" ||
            GetString(sourceResult, "host_id") != "autocad" ||
            sourceToolId is not ("autocad.create_floor_plan" or "autocad.apply_floor_plan_edit") ||
            GetString(sourceResult, "status") != "succeeded" ||
            !sourceResult.TryGetProperty("verified", out JsonElement verified) ||
            verified.ValueKind != JsonValueKind.True ||
            string.IsNullOrWhiteSpace(sourceDocumentId) ||
            GetString(sourceRequest, "document_id") != sourceDocumentId)
            throw new InvalidOperationException("The source must be a verified prior NextAI single-storey floor-plan creation/edit in one AutoCAD document.");

        string sourcePlanJson = sourceToolId == "autocad.create_floor_plan"
            ? GetString(sourceRequest.GetProperty("arguments"), "floor_plan_json")
            : GetString(sourceResult, "floor_plan_canonical_json");
        if (string.IsNullOrWhiteSpace(sourcePlanJson))
            throw new InvalidDataException("The source receipt does not retain its original floor-plan JSON.");
        using JsonDocument beforePlan = JsonDocument.Parse(sourcePlanJson);
        using JsonDocument afterPlan = JsonDocument.Parse(afterFloorPlanJson);
        ValidateFloorPlanProposal(beforePlan.RootElement);
        ValidateFloorPlanProposal(afterPlan.RootElement);
        RejectMultiStoreyFloorPlan(beforePlan.RootElement);
        RejectMultiStoreyFloorPlan(afterPlan.RootElement);

        if (!sourceResult.TryGetProperty("native_object_ids", out JsonElement nativeIds) ||
            nativeIds.ValueKind != JsonValueKind.Array || nativeIds.GetArrayLength() is < 1 or > 5000)
            throw new InvalidDataException("The source receipt has no bounded list of native floor-plan objects to replace.");
        string baseRevision = GetString(sourceResult, "document_revision_sha256").ToLowerInvariant();
        if (!Regex.IsMatch(baseRevision, "^[0-9a-f]{64}$", RegexOptions.CultureInvariant))
            throw new InvalidDataException("The source receipt does not contain a valid ModelSpace revision SHA-256.");

        using JsonDocument status = HostHandoffStore.ReadConnectorStatus("autocad", maxAgeSeconds: 30)
            ?? throw new InvalidOperationException("AutoCAD is not connected or its heartbeat is stale.");
        JsonElement statusRoot = status.RootElement;
        string applicationVersion = GetString(statusRoot, "application_version");
        string liveDocumentId = GetString(statusRoot, "document_id");
        string liveSessionId = GetString(statusRoot, "session_id");
        if (GetString(sourceRequest, "host_version") != applicationVersion ||
            GetString(sourceRequest, "session_id") != liveSessionId)
            throw new InvalidOperationException("The source receipt belongs to another AutoCAD version or application session.");
        if (!string.Equals(liveDocumentId, sourceDocumentId, StringComparison.Ordinal))
            throw new InvalidOperationException("The active AutoCAD drawing is not the document that owns the selected source receipt.");

        if (!statusRoot.TryGetProperty("available_native_tools", out JsonElement liveTools) ||
            liveTools.ValueKind != JsonValueKind.Array)
            throw new InvalidOperationException("AutoCAD has not published its current native tool catalogue.");
        JsonElement editTool = default;
        foreach (JsonElement item in liveTools.EnumerateArray())
        {
            if (GetString(item, "tool_id") == "autocad.apply_floor_plan_edit")
            {
                editTool = item;
                break;
            }
        }
        if (editTool.ValueKind != JsonValueKind.Object ||
            !editTool.TryGetProperty("schema", out JsonElement editSchema) ||
            editSchema.ValueKind != JsonValueKind.Object)
            throw new InvalidOperationException("The active AutoCAD adapter does not advertise autocad.apply_floor_plan_edit.");
        string editSchemaHash = GetString(editTool, "schema_sha256");
        if (!Regex.IsMatch(editSchemaHash, "^[0-9a-fA-F]{64}$", RegexOptions.CultureInvariant) ||
            !string.Equals(HostHandoffStore.ComputeSchemaHash(editSchema), editSchemaHash, StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("The active AutoCAD floor-plan edit schema/hash pair is invalid.");

        string beforePlanHash = HostHandoffStore.CanonicalJsonSha256(beforePlan.RootElement);
        string afterPlanCanonicalJson = HostHandoffStore.CanonicalJson(afterPlan.RootElement);
        string afterPlanHash = HostHandoffStore.CanonicalJsonSha256(afterPlan.RootElement);
        byte[] afterPlanBytes = Encoding.UTF8.GetBytes(afterPlanCanonicalJson);
        byte[] compressedBytes;
        using (var compressed = new MemoryStream())
        {
            using (var deflate = new DeflateStream(compressed, CompressionLevel.Optimal, leaveOpen: true))
                deflate.Write(afterPlanBytes, 0, afterPlanBytes.Length);
            compressedBytes = compressed.ToArray();
        }
        string compressedAfterPlan = Convert.ToBase64String(compressedBytes);
        if (compressedAfterPlan.Length > 58_000)
            throw new InvalidDataException("The compressed replacement plan exceeds the 58 KB native-permit limit. Simplify the plan or split the work.");

        using JsonDocument previewIdentity = JsonDocument.Parse(JsonSerializer.Serialize(new
        {
            target_request_id = targetRequestId,
            host_id = "autocad",
            document_id = sourceDocumentId,
            base_revision_sha256 = baseRevision,
            before_plan_sha256 = beforePlanHash,
            after_plan_sha256 = afterPlanHash
        }));
        string previewId = HostHandoffStore.CanonicalJsonSha256(previewIdentity.RootElement);
        var permitPayload = new Dictionary<string, object?>(StringComparer.Ordinal)
        {
            ["preview_id"] = previewId,
            ["host_id"] = "autocad",
            ["document_id"] = sourceDocumentId,
            ["base_revision_sha256"] = baseRevision,
            ["before_plan_sha256"] = beforePlanHash,
            ["after_plan_sha256"] = afterPlanHash,
            ["after_plan_deflate_base64"] = compressedAfterPlan,
            ["explicit_user_approval"] = false
        };
        using JsonDocument permitPayloadDocument = JsonDocument.Parse(JsonSerializer.Serialize(permitPayload));
        string permitHash = HostHandoffStore.CanonicalJsonSha256(permitPayloadDocument.RootElement);
        var unapprovedPermit = new Dictionary<string, object?>(permitPayload, StringComparer.Ordinal)
        {
            ["permit_sha256"] = permitHash,
            ["native_apply_permitted"] = false,
            ["single_use"] = true,
            ["transaction_required"] = true
        };
        string permitJson = JsonSerializer.Serialize(unapprovedPermit);
        using JsonDocument nativeArguments = JsonDocument.Parse(JsonSerializer.Serialize(new
        {
            target_request_id = targetRequestId,
            permit_json = permitJson
        }));
        using JsonDocument actionRequest = JsonDocument.Parse(JsonSerializer.Serialize(new
        {
            host = "autocad",
            tool_id = "autocad.apply_floor_plan_edit",
            schema_hash = editSchemaHash,
            arguments = nativeArguments.RootElement,
            action_summary = summary
        }));
        object pendingApproval = RequestNativeAction(actionRequest.RootElement);
        return new
        {
            preview_id = previewId,
            source_request_id = targetRequestId,
            host_id = "autocad",
            document_id = sourceDocumentId,
            source_plan_sha256 = beforePlanHash,
            replacement_plan_sha256 = afterPlanHash,
            replacement_room_count = afterPlan.RootElement.GetProperty("rooms").GetArrayLength(),
            permit_state = "awaiting_explicit_windows_user_approval",
            native_mutation_performed = false,
            local_approval_request = pendingApproval
        };
    }

    private static void RejectMultiStoreyFloorPlan(JsonElement plan)
    {
        if (plan.TryGetProperty("levels", out JsonElement levels) &&
            levels.ValueKind == JsonValueKind.Array && levels.GetArrayLength() > 1)
            throw new InvalidDataException("The first AutoCAD floor-plan edit route supports one storey at a time.");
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

    private static object RequestNativeActionSequence(JsonElement request)
    {
        string host = RequiredHost(request);
        if (!request.TryGetProperty("actions", out JsonElement actions) ||
            actions.ValueKind != JsonValueKind.Array ||
            actions.GetArrayLength() is < 1 or > 256)
            throw new InvalidDataException("A native action sequence must contain between 1 and 256 operations.");

        using JsonDocument status = HostHandoffStore.ReadConnectorStatus(host, maxAgeSeconds: 30)
            ?? throw new InvalidOperationException("The selected native host is offline or its heartbeat is stale.");
        JsonElement statusRoot = status.RootElement;
        string version = GetString(statusRoot, "application_version");
        string documentId = GetString(statusRoot, "document_id");
        string sessionId = GetString(statusRoot, "session_id");
        if (string.IsNullOrWhiteSpace(version) || string.IsNullOrWhiteSpace(documentId) ||
            string.IsNullOrWhiteSpace(sessionId))
            throw new InvalidOperationException("The native host has no complete application/version/document/session identity.");

        if (!statusRoot.TryGetProperty("available_native_tools", out JsonElement liveTools) ||
            liveTools.ValueKind != JsonValueKind.Array)
            throw new InvalidOperationException("The selected native host has not published live typed tools.");

        var prepared = new List<object>();
        var summaries = new List<string>();
        int totalArgumentCharacters = 0;
        int index = 0;
        foreach (JsonElement action in actions.EnumerateArray())
        {
            if (action.ValueKind != JsonValueKind.Object ||
                !action.TryGetProperty("arguments", out JsonElement arguments) ||
                arguments.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException("Every native drawing step requires an object of typed arguments.");

            string toolId = GetRequiredString(action, "tool_id");
            string schemaHash = GetRequiredString(action, "schema_hash").ToLowerInvariant();
            string summary = GetRequiredString(action, "action_summary");
            if (summary.Length > 800 ||
                !Regex.IsMatch(schemaHash, "^[0-9a-f]{64}$", RegexOptions.CultureInvariant))
                throw new InvalidDataException("Every sequence step requires an 800-character summary and a 64-character SHA-256 schema hash.");
            if (!toolId.StartsWith(host + ".", StringComparison.Ordinal))
                throw new InvalidDataException("Every sequence tool ID must belong to the selected native host.");

            JsonElement selected = default;
            foreach (JsonElement tool in liveTools.EnumerateArray())
            {
                if (GetString(tool, "tool_id") == toolId)
                {
                    selected = tool;
                    break;
                }
            }
            if (selected.ValueKind != JsonValueKind.Object ||
                GetString(selected, "host") != host)
                throw new InvalidOperationException("The native host does not currently advertise sequence tool " + toolId + ".");
            string currentHash = GetString(selected, "schema_sha256");
            if (!string.Equals(currentHash, schemaHash, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("The live schema hash for " + toolId + " changed. Refresh tools and prepare the sequence again.");
            if (!selected.TryGetProperty("schema", out JsonElement schema) ||
                schema.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException("The live tool has no typed input schema: " + toolId);
            HostHandoffStore.ValidateNativeToolArguments(arguments, schema);
            totalArgumentCharacters += arguments.GetRawText().Length;
            if (totalArgumentCharacters > 256 * 1024)
                throw new InvalidDataException("The complete native drawing sequence exceeds the 256 KB typed-argument limit.");

            prepared.Add(new
            {
                tool_id = toolId,
                schema_hash = currentHash,
                arguments = arguments.Clone(),
                summary
            });
            summaries.Add($"{++index}. {toolId} — {summary}");
        }

        string requestId = Guid.NewGuid().ToString("N");
        var proposal = new
        {
            schema_version = "nextai.mcp-action-sequence-proposal.v1",
            request_id = requestId,
            host_id = host,
            application_version = version,
            document_id = documentId,
            session_id = sessionId,
            actions = prepared,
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
            action_count = prepared.Count,
            action_summaries = summaries,
            message = "The complete sequence was validated and saved locally. No CAD/BIM operation has been queued or executed; NextAI Desktop must obtain one Windows approval."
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
