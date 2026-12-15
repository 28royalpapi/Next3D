using System;
using System.Collections.Generic;
using System.Linq;
using System.Net.Http;
using System.Text;
using System.Text.Json;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Shapes;

namespace NextAI.DotNetWorkspace;

public sealed class FloorPlanApprovedEventArgs : EventArgs
{
    public string FloorPlanJson { get; }
    public FloorPlanApprovedEventArgs(string floorPlanJson) => FloorPlanJson = floorPlanJson;
}

/// <summary>
/// Local-only conversational design agent. It asks for one missing design requirement at a time,
/// retains confirmed answers, validates a proposed floor plan, and waits for explicit approval.
/// The host application remains responsible for native execution and post-operation validation.
/// </summary>
public sealed class NextAIDesignerControl : UserControl
{
    private const string Endpoint = "http://127.0.0.1:8001/v1/chat/completions";
    private const string Model = "next3d-nextai";
    private static readonly HttpClient Http = new(new HttpClientHandler { UseProxy = false })
    {
        Timeout = TimeSpan.FromSeconds(900)
    };

    private const string SystemPrompt = @"You are NextAI, a local engineering design operator running inside a native Windows CAD/BIM application.
Your immediate task is residential and general-building floor-plan design. Work with the host application named in HOST_CONTEXT.
Ask ONE missing requirement question at a time. Do not repeat information already confirmed in CONFIRMED_BRIEF.
Required intake fields, in order: building_type, building_form, storeys, room_program, scale_mode.
If scale_mode is scaled, also require site_dimensions_mm with width_mm and depth_mm. If schematic, proposed dimensions are allowed but every generated room must carry dimension_status='proposed'.
If any required intake field is missing, ask only the next missing question, update the brief and set floor_plan=null.
When all required intake fields are present, you MUST generate the floor plan in the same response. Never return an empty floor_plan.rooms array, a skeleton plan, or a plan containing only envelope metadata.
Return a complete floor_plan object with schema_version='1.0.0', units='mm', envelope:{width_mm,depth_mm}, wall_height_mm, wall_thickness_mm, and rooms:[{id,name,rect:{x_mm,y_mm,width_mm,depth_mm},dimension_status}]. Include one non-overlapping rectangular room for every requested room_program entry. Each room must have a unique non-empty id and name, positive x/y coordinates within the envelope, width and depth of at least 900 mm, and dimension_status='proposed' unless the user supplied that room's actual measured dimensions.
Rooms must form a coherent layout with sensible circulation. The room list must not be empty when the brief is complete. Do not invent regulatory setbacks or claim planning approval. State clearly that generated room dimensions are proposals, not surveyed measurements.
For a scaled brief whose room_program includes a Central Staircase, use a 3-by-3 schematic planning grid over the supplied building envelope. Each cell is one third of the envelope width and depth. Place each requested room at the lower-left origin of one unique grid cell; no two rooms may occupy the same cell. The only allowed x origins are 0, one-third width and two-thirds width; the only allowed y origins are 0, one-third depth and two-thirds depth. Keep each room's width and depth within one cell. Put Central Staircase in the exact middle cell (column 2, row 2). The unused cells are reserved for circulation, entry and clearance; do not fill them with invented rooms. Select a different set/assignment of the remaining six cells for each requested layout alternative.
For this first shared floor-plan slice, support single-storey proposals only. If storeys exceeds 1 or a duplex/multi-storey floor plan is requested, explain that multi-storey design is not yet enabled; do not pretend a central staircase alone creates a complete duplex. Do not propose door/window openings or floor slabs. If the user requests them, explain that those native hosted elements are the next capability stage; do not omit them silently or draw labels as fake doors/windows.
Do not create model objects yourself. Your only job is to interview the user and prepare the proposed floor_plan JSON. The native host connector creates the actual objects only after the user presses Approve.
Return exactly one JSON object: {message:string, brief_updates:object, floor_plan:object|null}. Do not output code, shell, macros, scripts, markdown fences or arbitrary tool names.";

    private static string HostOperationProfile(string hostId)
    {
        return hostId.ToLowerInvariant() switch
        {
            "autocad" => @"ACTIVE HOST: AUTOCAD — CAD DRAFTING.
Use the AutoCAD desktop mental model: Ribbon, command line, DWG drawing tabs, Model Space/Paper Space, layers, Properties palette, UCS/WCS, object snaps, blocks, xrefs, polylines, lines, arcs, MText and dimensions.
Native API family: C# with Autodesk.AutoCAD.ApplicationServices, DatabaseServices, EditorInput, Geometry, Runtime and Windows; the active Document/Database is authoritative. The adapter writes DWG entities inside AutoCAD command/document context and a Database Transaction.
Translate a floor-plan proposal into editable DWG drafting entities on intentional layers. Check drawing units and UCS/WCS. Select the correct model/paper space. Closed polylines and labels are drafting geometry, NOT semantic BIM Rooms. Do not use FreeCAD Python, Revit DB objects or BIMCraft MCP commands.",
            "freecad" or "nextcad" => @"ACTIVE HOST: FREECAD — PARAMETRIC / DOCUMENT-BASED CAD.
Use the FreeCAD desktop mental model: Workbench selector, Combo View, Model tree, Property editor, Task panel and 3D viewport. Standalone FreeCAD and NextCAD are distinct host identities even though NextCAD is FreeCAD-based.
Native API family: FreeCAD's embedded Python, FreeCADGui, Part, Sketcher, PartDesign, Draft and Arch, plus the Qt/PySide binding shipped with this FreeCAD build. Work with the active App document, document objects, Body/Sketch/constraints/features, Placement, Shape and object links. Use native document transactions and recompute.
Use parametric Sketcher/PartDesign objects when the task needs constrained CAD; use Part/Draft for appropriate geometry and drawing annotations; use Arch objects for architectural semantics only when the installed workbench exposes them. A generic solid is not automatically an Arch/BIM object. Never use AutoCAD command-line/Database APIs or assume Revit family semantics.",
            "revit" => @"ACTIVE HOST: AUTODESK REVIT — SEMANTIC BIM.
Use the Revit desktop mental model: Ribbon, Project Browser, Properties palette, Levels, Grids, Families/Types, views, schedules, phases and worksets.
Native API family: C# with RevitAPI.dll/RevitAPIUI.dll and Autodesk.Revit.DB, DB.Architecture, UI. Inspect the active UIApplication/UIDocument/Document, levels, wall types, family symbols and parameters. Queue model writes through ExternalEvent and execute on Revit's API thread inside a Transaction/TransactionGroup.
Think in hosted building elements and relationships: Wall, Floor, Room, Level, FamilySymbol/FamilyInstance, room-bounding boundaries and parameters. A plan of lines is not a Revit BIM model. Doors/windows require compatible loaded family symbols and validated host placement. Do not use AutoCAD DWG entity APIs or FreeCAD document objects.",
            "bimcraft" or "nextbim" => @"ACTIVE HOST: BIMCRAFT — SEMANTIC BIM VIA ITS RUST COMMAND ENGINE.
Use BIMCraft's own desktop project/model browser, viewport and existing Assistant palette. Do not create a competing panel.
Native integration is the BIMCraft local MCP bridge. Inspect serverInfo and negotiated protocol; use inspect_model, list_commands and query_elements to understand this exact running project. Only use a command ID and exact parameter schema returned by the live command catalogue. The adapter's approved execute path is the only write route. Never invent a command because another BIM product has an equivalent feature, and never execute generated scripts, macros or arbitrary console text.
Preserve BIMCraft native element IDs, properties, levels/storeys and model relationships. Wall/door/window/room/floor operations may only be claimed if the exact live catalogue exposes and validates them. Do not substitute AutoCAD polylines or FreeCAD objects.",
            _ => @"ACTIVE HOST UNKNOWN. Ask the user which supported native application is open and do not propose host-specific API calls until the adapter supplies its identity and capabilities."
        };
    }

    private readonly string _hostId;
    private readonly string _hostVersion;
    private readonly Func<string>? _projectContext;
    private readonly List<(string Role, string Content)> _history = new();
    private readonly Dictionary<string, JsonElement> _brief = new(StringComparer.Ordinal);
    private readonly TextBox _transcript;
    private readonly TextBox _input;
    private readonly Button _send;
    private readonly Button _approve;
    private readonly TextBlock _status;
    private readonly ProgressBar _busyIndicator;
    private readonly Canvas _preview;
    private readonly StackPanel _activity;
    private string? _pendingFloorPlan;

    public event EventHandler<FloorPlanApprovedEventArgs>? PlanApproved;

    public NextAIDesignerControl(string hostId, string hostVersion, Func<string>? projectContext = null)
    {
        _hostId = hostId ?? throw new ArgumentNullException(nameof(hostId));
        _hostVersion = hostVersion ?? "unknown";
        _projectContext = projectContext;

        var root = new Grid
        {
            Width = 356,
            MinWidth = 320,
            MaxWidth = 380,
            Margin = new Thickness(5),
            Background = new SolidColorBrush(Color.FromRgb(246, 248, 251))
        };
        root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        root.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

        var headerContent = new StackPanel();
        headerContent.Children.Add(new TextBlock
        {
            Text = "NextAI",
            FontSize = 17,
            FontWeight = FontWeights.Bold,
            Foreground = Brushes.White
        });
        headerContent.Children.Add(new TextBlock
        {
            Text = "Designed by Yakub Muhammed Olajuwon",
            FontSize = 9,
            Foreground = new SolidColorBrush(Color.FromRgb(193, 214, 235))
        });
        headerContent.Children.Add(new TextBlock
        {
            Text = "Inside " + _hostId + "  •  " + _hostVersion,
            FontSize = 10,
            Foreground = new SolidColorBrush(Color.FromRgb(221, 231, 241)),
            Margin = new Thickness(0, 3, 0, 0)
        });
        var header = new Border
        {
            Background = new SolidColorBrush(Color.FromRgb(22, 39, 61)),
            CornerRadius = new CornerRadius(8),
            Padding = new Thickness(10, 8, 10, 8),
            Margin = new Thickness(0, 0, 0, 7),
            Child = headerContent
        };
        Grid.SetRow(header, 0);
        root.Children.Add(header);

        _status = new TextBlock
        {
            Text = "Local NextAI is ready.",
            TextWrapping = TextWrapping.Wrap,
            FontSize = 10,
            Foreground = new SolidColorBrush(Color.FromRgb(65, 79, 96))
        };
        _busyIndicator = new ProgressBar
        {
            Height = 3,
            IsIndeterminate = true,
            Visibility = Visibility.Collapsed,
            Margin = new Thickness(0, 5, 0, 2),
            Foreground = new SolidColorBrush(Color.FromRgb(25, 130, 161))
        };
        _activity = new StackPanel();
        var activityContent = new StackPanel();
        activityContent.Children.Add(new TextBlock
        {
            Text = "WHAT NEXTAI IS DOING",
            FontSize = 9,
            FontWeight = FontWeights.SemiBold,
            Foreground = Brushes.Gray
        });
        activityContent.Children.Add(_status);
        activityContent.Children.Add(_busyIndicator);
        activityContent.Children.Add(_activity);
        var activityBorder = new Border
        {
            BorderBrush = new SolidColorBrush(Color.FromRgb(222, 228, 235)),
            BorderThickness = new Thickness(1),
            CornerRadius = new CornerRadius(7),
            Background = Brushes.White,
            Padding = new Thickness(8),
            Margin = new Thickness(0, 0, 0, 7),
            Child = activityContent
        };
        Grid.SetRow(activityBorder, 1);
        root.Children.Add(activityBorder);

        _transcript = new TextBox
        {
            IsReadOnly = true,
            AcceptsReturn = true,
            TextWrapping = TextWrapping.Wrap,
            VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
            HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled,
            MinHeight = 105,
            FontSize = 11,
            Padding = new Thickness(8),
            Background = Brushes.White,
            BorderBrush = new SolidColorBrush(Color.FromRgb(222, 228, 235)),
            BorderThickness = new Thickness(1)
        };
        Grid.SetRow(_transcript, 2);
        root.Children.Add(_transcript);

        _preview = new Canvas
        {
            Height = 145,
            MinHeight = 145,
            Background = Brushes.White,
            Margin = new Thickness(0, 7, 0, 0),
            ClipToBounds = true,
            Visibility = Visibility.Collapsed
        };
        _preview.SizeChanged += (_, _) =>
        {
            if (_pendingFloorPlan != null)
                RenderFloorPlanPreview(_pendingFloorPlan);
        };
        Grid.SetRow(_preview, 3);
        root.Children.Add(_preview);

        var footer = new StackPanel { Margin = new Thickness(0, 7, 0, 0) };
        _input = new TextBox
        {
            MinHeight = 42,
            MaxHeight = 76,
            AcceptsReturn = true,
            TextWrapping = TextWrapping.Wrap,
            VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
            FontSize = 12,
            Padding = new Thickness(8),
            Background = Brushes.White,
            BorderBrush = new SolidColorBrush(Color.FromRgb(210, 219, 229)),
            BorderThickness = new Thickness(1),
            ToolTip = "Describe the engineering task. NextAI will ask one missing question at a time."
        };
        var buttons = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 6, 0, 0) };
        _send = new Button
        {
            Content = "Send",
            MinWidth = 64,
            Padding = new Thickness(11, 6, 11, 6),
            Margin = new Thickness(0, 0, 7, 0),
            Background = new SolidColorBrush(Color.FromRgb(30, 91, 130)),
            Foreground = Brushes.White,
            BorderThickness = new Thickness(0),
            FontWeight = FontWeights.SemiBold
        };
        _approve = new Button
        {
            Content = "Approve & Create",
            Padding = new Thickness(10, 6, 10, 6),
            Background = new SolidColorBrush(Color.FromRgb(29, 112, 98)),
            Foreground = Brushes.White,
            BorderThickness = new Thickness(0),
            FontWeight = FontWeights.SemiBold,
            IsEnabled = false,
            ToolTip = "Create native objects in the open document after reviewing the proposal."
        };
        _send.Click += async (_, _) => await SendAsync();
        _approve.Click += (_, _) => ApprovePlan();
        buttons.Children.Add(_send);
        buttons.Children.Add(_approve);
        footer.Children.Add(_input);
        footer.Children.Add(buttons);
        Grid.SetRow(footer, 4);
        root.Children.Add(footer);
        Content = root;
    }

    /// <summary>Append a visible, timestamped step to the compact in-host activity log.</summary>
    public void ReportProgress(string message)
    {
        if (!Dispatcher.CheckAccess())
        {
            Dispatcher.BeginInvoke(new Action(() => ReportProgress(message)));
            return;
        }

        _status.Text = message;
        if (message.IndexOf("committed", StringComparison.OrdinalIgnoreCase) >= 0 ||
            message.IndexOf("validated", StringComparison.OrdinalIgnoreCase) >= 0 ||
            message.IndexOf("failed", StringComparison.OrdinalIgnoreCase) >= 0 ||
            message.IndexOf("rolled back", StringComparison.OrdinalIgnoreCase) >= 0 ||
            message.IndexOf("declined", StringComparison.OrdinalIgnoreCase) >= 0 ||
            message.IndexOf("no model changes", StringComparison.OrdinalIgnoreCase) >= 0)
            SetBusy(false);

        _activity.Children.Add(new TextBlock
        {
            Text = "• " + DateTime.Now.ToString("HH:mm:ss") + "  " + message,
            TextWrapping = TextWrapping.Wrap,
            FontSize = 9,
            Foreground = Brushes.DimGray,
            Margin = new Thickness(0, 2, 0, 0)
        });
        while (_activity.Children.Count > 4)
            _activity.Children.RemoveAt(0);
    }

    private void SetBusy(bool busy)
    {
        _busyIndicator.Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
        _busyIndicator.IsIndeterminate = busy;
        _send.Content = busy ? "Working…" : "Send";
    }

    private async Task SendAsync()
    {
        string question = _input.Text.Trim();
        if (question.Length == 0 || _send.IsEnabled == false) return;
        _input.Clear();
        _send.IsEnabled = false;
        SetBusy(true);
        _approve.IsEnabled = false;
        _pendingFloorPlan = null;
        _preview.Visibility = Visibility.Collapsed;
        _preview.Children.Clear();
        Append("You", question);
        ReportProgress("Reading active " + _hostId + " document context…");
        ReportProgress("Sending request to the local NextAI model…");
        try
        {
            AgentTurn turn = await AskLocalModelAsync(question);
            Append("NextAI", turn.Message);
            if (turn.FloorPlanJson != null)
            {
                _pendingFloorPlan = turn.FloorPlanJson;
                _preview.Visibility = Visibility.Visible;
                RenderFloorPlanPreview(_pendingFloorPlan);
                _approve.IsEnabled = true;
                ReportProgress("Proposal ready. Review the preview and approve before native modelling.");
                Append("Proposed layout", turn.Summary + " The panel preview is schematic; no native objects have been created yet.");
            }
            else
            {
                ReportProgress("Requirement question prepared. Waiting for your answer; no model changes made.");
            }
        }
        catch (Exception ex)
        {
            ReportProgress("Local model request failed. No model changes were made.");
            Append("NextAI error", ex.Message);
        }
        finally
        {
            SetBusy(false);
            _send.IsEnabled = true;
        }
    }

    private async Task<AgentTurn> AskLocalModelAsync(string question)
    {
        string context = _projectContext?.Invoke() ?? "No active-document summary is available.";
        var userMessage = JsonSerializer.Serialize(new
        {
            host_context = new { host_id = _hostId, application_version = _hostVersion, project = context },
            confirmed_brief = _brief.ToDictionary(item => item.Key, item => item.Value),
            user_message = question
        });

        var messages = new List<object>
        {
            new { role = "system", content = SystemPrompt + Environment.NewLine + Environment.NewLine + HostOperationProfile(_hostId) }
        };
        foreach (var item in _history.Skip(Math.Max(0, _history.Count - 10)))
            messages.Add(new { role = item.Role, content = item.Content });
        messages.Add(new { role = "user", content = userMessage });

        int requestedRoomCount = 1;
        bool hasCentralStaircase = false;
        if (_brief.TryGetValue("room_program", out JsonElement currentRoomProgram) &&
            currentRoomProgram.ValueKind == JsonValueKind.Array &&
            currentRoomProgram.GetArrayLength() is >= 1 and <= 40)
        {
            requestedRoomCount = currentRoomProgram.GetArrayLength();
            hasCentralStaircase = currentRoomProgram.EnumerateArray().Any(item =>
                item.ValueKind == JsonValueKind.String &&
                item.GetString()!.Contains("stair", StringComparison.OrdinalIgnoreCase));
        }

        double planningWidth = 0;
        double planningDepth = 0;
        bool hasPlanningDimensions =
            _brief.TryGetValue("site_dimensions_mm", out JsonElement siteDimensions) &&
            siteDimensions.ValueKind == JsonValueKind.Object &&
            siteDimensions.TryGetProperty("width_mm", out JsonElement siteWidthValue) &&
            siteWidthValue.TryGetDouble(out planningWidth) && planningWidth >= 3000 &&
            siteDimensions.TryGetProperty("depth_mm", out JsonElement siteDepthValue) &&
            siteDepthValue.TryGetDouble(out planningDepth) && planningDepth >= 3000;
        bool useCentralStairGrid =
            hasCentralStaircase &&
            _brief.TryGetValue("scale_mode", out JsonElement scaleMode) &&
            scaleMode.ValueKind == JsonValueKind.String &&
            string.Equals(scaleMode.GetString(), "scaled", StringComparison.OrdinalIgnoreCase) &&
            hasPlanningDimensions;

        object xCoordinateSchema = useCentralStairGrid
            ? new { type = "number", minimum = 0, @enum = new[] { 0.0, planningWidth / 3.0, planningWidth * 2.0 / 3.0 } }
            : new { type = "number", minimum = 0 };
        object yCoordinateSchema = useCentralStairGrid
            ? new { type = "number", minimum = 0, @enum = new[] { 0.0, planningDepth / 3.0, planningDepth * 2.0 / 3.0 } }
            : new { type = "number", minimum = 0 };
        object roomWidthSchema = useCentralStairGrid
            ? new { type = "number", minimum = 900, maximum = planningWidth / 3.0 }
            : new { type = "number", minimum = 900 };
        object roomDepthSchema = useCentralStairGrid
            ? new { type = "number", minimum = 900, maximum = planningDepth / 3.0 }
            : new { type = "number", minimum = 900 };
        object envelopeWidthSchema = useCentralStairGrid
            ? new { type = "number", minimum = planningWidth, maximum = planningWidth }
            : new { type = "number", minimum = 1500, maximum = 100000 };
        object envelopeDepthSchema = useCentralStairGrid
            ? new { type = "number", minimum = planningDepth, maximum = planningDepth }
            : new { type = "number", minimum = 1500, maximum = 100000 };

        var rectSchema = new
        {
            type = "object",
            properties = new
            {
                x_mm = xCoordinateSchema,
                y_mm = yCoordinateSchema,
                width_mm = roomWidthSchema,
                depth_mm = roomDepthSchema
            },
            required = new[] { "x_mm", "y_mm", "width_mm", "depth_mm" },
            additionalProperties = false
        };
        var roomSchema = new
        {
            type = "object",
            properties = new
            {
                id = new { type = "string", minLength = 1 },
                name = new { type = "string", minLength = 1 },
                rect = rectSchema,
                dimension_status = new { type = "string", @enum = new[] { "proposed", "measured" } }
            },
            required = new[] { "id", "name", "rect", "dimension_status" },
            additionalProperties = false
        };
        var floorPlanObjectSchema = new
        {
            type = "object",
            properties = new
            {
                schema_version = new { type = "string", @enum = new[] { "1.0.0" } },
                units = new { type = "string", @enum = new[] { "mm" } },
                envelope = new
                {
                    type = "object",
                    properties = new
                    {
                        width_mm = envelopeWidthSchema,
                        depth_mm = envelopeDepthSchema
                    },
                    required = new[] { "width_mm", "depth_mm" },
                    additionalProperties = false
                },
                wall_height_mm = new { type = "number", minimum = 2000, maximum = 10000 },
                wall_thickness_mm = new { type = "number", minimum = 50, maximum = 1000 },
                rooms = new
                {
                    type = "array",
                    minItems = requestedRoomCount,
                    maxItems = requestedRoomCount,
                    items = roomSchema
                }
            },
            required = new[]
            {
                "schema_version", "units", "envelope", "wall_height_mm",
                "wall_thickness_mm", "rooms"
            },
            additionalProperties = false
        };
        var floorPlanSchema = new
        {
            type = "object",
            properties = new
            {
                message = new { type = "string", minLength = 1 },
                brief_updates = new { type = "object" },
                floor_plan = new
                {
                    anyOf = new object[]
                    {
                        floorPlanObjectSchema,
                        new { type = "null" }
                    }
                }
            },
            required = new[] { "message", "brief_updates", "floor_plan" },
            additionalProperties = false
        };
        var payload = JsonSerializer.Serialize(new
        {
            model = Model,
            messages,
            temperature = 0.1,
            max_tokens = 2600,
            // Keep Qwen3.5's internal reasoning channel from consuming the
            // structured-response budget and leaving message.content empty.
            reasoning_effort = "none",
            response_format = new { type = "json_schema", json_schema = new { name = "nextai_floor_plan", strict = true, schema = floorPlanSchema } },
            stream = false
        });
        using var request = new HttpRequestMessage(HttpMethod.Post, Endpoint);
        request.Content = new StringContent(payload, Encoding.UTF8, "application/json");
        using HttpResponseMessage response = await Http.SendAsync(request);
        string body = await response.Content.ReadAsStringAsync();
        response.EnsureSuccessStatusCode();

        using JsonDocument responseDocument = JsonDocument.Parse(body);
        JsonElement choice = responseDocument.RootElement.GetProperty("choices")[0];
        JsonElement modelMessage = choice.GetProperty("message");
        string? rawContent = modelMessage.TryGetProperty("content", out JsonElement contentElement)
            && contentElement.ValueKind == JsonValueKind.String
                ? contentElement.GetString()
                : null;
        if (string.IsNullOrWhiteSpace(rawContent))
        {
            int reasoningChars = modelMessage.TryGetProperty("reasoning_content", out JsonElement reasoningElement)
                && reasoningElement.ValueKind == JsonValueKind.String
                    ? reasoningElement.GetString()?.Length ?? 0
                    : 0;
            string finishReason = choice.TryGetProperty("finish_reason", out JsonElement finishElement)
                ? finishElement.ToString()
                : "unknown";
            int completionTokens = responseDocument.RootElement.TryGetProperty("usage", out JsonElement usage)
                && usage.TryGetProperty("completion_tokens", out JsonElement tokenElement)
                    ? tokenElement.GetInt32()
                    : 0;
            throw new InvalidOperationException(
                $"The local model produced no final message content (finish_reason={finishReason}, " +
                $"reasoning_content_chars={reasoningChars}, completion_tokens={completionTokens}).");
        }
        string raw = rawContent;
        using JsonDocument answer = JsonDocument.Parse(raw);
        JsonElement root = answer.RootElement;
        string message = root.TryGetProperty("message", out JsonElement messageElement)
            ? messageElement.GetString() ?? "NextAI is ready for your next design requirement."
            : "NextAI is ready for your next design requirement.";

        if (root.TryGetProperty("brief_updates", out JsonElement updates) && updates.ValueKind == JsonValueKind.Object)
        {
            foreach (JsonProperty property in updates.EnumerateObject())
                if (AllowedBriefFields.Contains(property.Name))
                    _brief[property.Name] = property.Value.Clone();
        }

        _history.Add(("user", userMessage));
        _history.Add(("assistant", raw));
        TrimHistory();

        string? missingQuestion = NextRequiredQuestion();
        if (missingQuestion != null)
            return new AgentTurn(message + Environment.NewLine + missingQuestion, null, "");

        if (TryGetStoreyCount(out int storeyCount) && storeyCount > 1)
        {
            return new AgentTurn(
                "The current native floor-plan builder creates one storey/level per approved plan. " +
                $"You specified {storeyCount} storeys. I will not generate only one level and call the whole building complete. " +
                "The multi-storey workflow needs coordinated levels, stairs, vertical circulation and inter-storey checks; that capability is not yet released.",
                null,
                "");
        }

        if (!root.TryGetProperty("floor_plan", out JsonElement floorPlan) || floorPlan.ValueKind != JsonValueKind.Object)
            return new AgentTurn(message, null, "");

        ValidateFloorPlan(floorPlan);
        string normalised = floorPlan.GetRawText();
        string summary = SummariseFloorPlan(floorPlan);
        return new AgentTurn(message, normalised, summary);
    }

    private static double Clamp(double value, double minimum, double maximum)
        => Math.Max(minimum, Math.Min(maximum, value));

    private static readonly HashSet<string> AllowedBriefFields = new(StringComparer.Ordinal)
    {
        "building_type", "building_form", "storeys", "room_program", "scale_mode",
        "site_dimensions_mm", "road_edge", "jurisdiction", "preferred_layout"
    };

    private string? NextRequiredQuestion()
    {
        if (!HasText("building_type"))
            return "First, what type of building is it: a house, apartment, office, shop or another type?";
        if (!HasText("building_form"))
            return "Should it be a bungalow, duplex or another multi-storey form?";
        if (!TryGetStoreyCount(out _))
            return "How many storeys should it have? Please give a whole number.";
        if (!HasNonEmptyArray("room_program"))
            return "How many bedrooms, bathrooms/toilets and other rooms should it contain? Please name any special rooms.";
        if (_brief.TryGetValue("room_program", out JsonElement requestedRooms) &&
            requestedRooms.ValueKind == JsonValueKind.Array && requestedRooms.GetArrayLength() > 40)
            return "The current floor-plan builder supports up to 40 distinct room zones. Please split this request into smaller floor-plan phases.";
        if (!HasText("scale_mode"))
            return "Should the plan be fitted to actual dimensions, or be a clearly marked schematic?";
        string mode = GetText("scale_mode").ToLowerInvariant();
        if (mode is "scaled" or "to_scale" or "site_fitted" or "dimensioned")
        {
            if (!_brief.TryGetValue("site_dimensions_mm", out JsonElement dims) ||
                dims.ValueKind != JsonValueKind.Object ||
                !dims.TryGetProperty("width_mm", out JsonElement w) || !w.TryGetDouble(out _) ||
                !dims.TryGetProperty("depth_mm", out JsonElement d) || !d.TryGetDouble(out _))
                return "What are the actual building footprint dimensions (width × depth) in millimetres?";
        }
        return null;
    }

    private bool TryGetStoreyCount(out int count)
    {
        count = 0;
        if (!_brief.TryGetValue("storeys", out JsonElement value))
            return false;
        if (value.ValueKind == JsonValueKind.Number && value.TryGetInt32(out count))
            return count >= 1 && count <= 100;
        if (value.ValueKind == JsonValueKind.String &&
            int.TryParse(value.GetString(), out count))
            return count >= 1 && count <= 100;
        return false;
    }

    private bool HasText(string key) => _brief.TryGetValue(key, out JsonElement value) &&
        value.ValueKind == JsonValueKind.String && !string.IsNullOrWhiteSpace(value.GetString());
    private bool HasValue(string key) => _brief.TryGetValue(key, out JsonElement value) &&
        value.ValueKind != JsonValueKind.Null && value.ValueKind != JsonValueKind.Undefined;
    private bool HasNonEmptyArray(string key) => _brief.TryGetValue(key, out JsonElement value) &&
        value.ValueKind == JsonValueKind.Array && value.GetArrayLength() > 0;
    private string GetText(string key) => HasText(key) ? _brief[key].GetString()! : "";

    private void ValidateFloorPlan(JsonElement plan)
    {
        if (!plan.TryGetProperty("schema_version", out JsonElement version) || version.GetString() != "1.0.0")
            throw new InvalidOperationException("The proposed floor plan has an unsupported schema version.");
        if (!plan.TryGetProperty("units", out JsonElement units) || units.GetString() != "mm")
            throw new InvalidOperationException("The proposed floor plan must use millimetres.");
        JsonElement envelope = plan.GetProperty("envelope");
        double width = ReadNumber(envelope, "width_mm", 1500, 100000);
        double depth = ReadNumber(envelope, "depth_mm", 1500, 100000);
        _ = ReadNumber(plan, "wall_height_mm", 2000, 10000);
        _ = ReadNumber(plan, "wall_thickness_mm", 50, 1000);
        if (plan.TryGetProperty("openings", out JsonElement openings) &&
            openings.ValueKind == JsonValueKind.Array && openings.GetArrayLength() > 0)
            throw new InvalidOperationException(
                "This first shared AutoCAD/Revit floor-plan slice does not yet place native hosted doors/windows. " +
                "No changes were made; ask NextAI for a walls-and-rooms proposal or wait for the openings capability.");
        JsonElement rooms = plan.GetProperty("rooms");
        if (rooms.ValueKind != JsonValueKind.Array || rooms.GetArrayLength() is < 1 or > 40)
            throw new InvalidOperationException("The proposed plan must contain between 1 and 40 rooms.");
        if (_brief.TryGetValue("room_program", out JsonElement confirmedRoomProgram) &&
            confirmedRoomProgram.ValueKind == JsonValueKind.Array &&
            rooms.GetArrayLength() != confirmedRoomProgram.GetArrayLength())
            throw new InvalidOperationException(
                $"The proposed plan contains {rooms.GetArrayLength()} rooms, but the confirmed brief requires {confirmedRoomProgram.GetArrayLength()}.");

        double validationSiteWidth = 0;
        double validationSiteDepth = 0;
        bool hasValidationSite =
            _brief.TryGetValue("site_dimensions_mm", out JsonElement validationSite) &&
            validationSite.ValueKind == JsonValueKind.Object &&
            validationSite.TryGetProperty("width_mm", out JsonElement validationWidthValue) &&
            validationWidthValue.TryGetDouble(out validationSiteWidth) &&
            validationSite.TryGetProperty("depth_mm", out JsonElement validationDepthValue) &&
            validationDepthValue.TryGetDouble(out validationSiteDepth);
        bool validateCentralStairGrid =
            hasValidationSite && validationSiteWidth >= 3000 && validationSiteDepth >= 3000 &&
            _brief.TryGetValue("room_program", out JsonElement validationProgram) &&
            validationProgram.ValueKind == JsonValueKind.Array &&
            validationProgram.EnumerateArray().Any(item =>
                item.ValueKind == JsonValueKind.String &&
                item.GetString()!.Contains("stair", StringComparison.OrdinalIgnoreCase)) &&
            _brief.TryGetValue("scale_mode", out JsonElement validationScale) &&
            validationScale.ValueKind == JsonValueKind.String &&
            string.Equals(validationScale.GetString(), "scaled", StringComparison.OrdinalIgnoreCase);

        double cellWidth = validateCentralStairGrid ? validationSiteWidth / 3.0 : 0;
        double cellDepth = validateCentralStairGrid ? validationSiteDepth / 3.0 : 0;
        if (validateCentralStairGrid &&
            (Math.Abs(width - validationSiteWidth) > 1e-3 || Math.Abs(depth - validationSiteDepth) > 1e-3))
            throw new InvalidOperationException("The proposed envelope must match the confirmed 3-by-3 planning-grid footprint.");
        var occupiedCells = new HashSet<(int Column, int Row)>();
        var roomIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var roomNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var rectangles = new List<(string Name, double X, double Y, double W, double D)>();
        foreach (JsonElement room in rooms.EnumerateArray())
        {
            string id = room.GetProperty("id").GetString() ?? "";
            string name = room.GetProperty("name").GetString() ?? "";
            if (string.IsNullOrWhiteSpace(id) || !roomIds.Add(id))
                throw new InvalidOperationException($"The proposed plan has an empty or duplicate room ID: '{id}'.");
            if (string.IsNullOrWhiteSpace(name) || !roomNames.Add(name))
                throw new InvalidOperationException($"The proposed plan has an empty or duplicate room name: '{name}'.");
            JsonElement rect = room.GetProperty("rect");
            double x = ReadNumber(rect, "x_mm", 0, width);
            double y = ReadNumber(rect, "y_mm", 0, depth);
            double w = ReadNumber(rect, "width_mm", 900, width);
            double d = ReadNumber(rect, "depth_mm", 900, depth);
            if (x + w > width + 1e-6 || y + d > depth + 1e-6)
                throw new InvalidOperationException($"Room '{name}' falls outside the proposed building envelope.");
            if (validateCentralStairGrid)
            {
                int column = (int)Math.Round(x / cellWidth);
                int row = (int)Math.Round(y / cellDepth);
                if (column is < 0 or > 2 || row is < 0 or > 2 ||
                    Math.Abs(x - column * cellWidth) > 1e-3 ||
                    Math.Abs(y - row * cellDepth) > 1e-3)
                    throw new InvalidOperationException($"Room '{name}' is not anchored to the 3-by-3 planning grid.");
                if (w > cellWidth + 1e-6 || d > cellDepth + 1e-6)
                    throw new InvalidOperationException($"Room '{name}' exceeds its assigned planning-grid cell.");
                if (!occupiedCells.Add((column, row)))
                    throw new InvalidOperationException($"More than one room was assigned to grid cell ({column + 1},{row + 1}).");
                if (name.Contains("stair", StringComparison.OrdinalIgnoreCase) && (column != 1 || row != 1))
                    throw new InvalidOperationException("The Central Staircase must occupy the centre cell of the planning grid.");
            }
            foreach (var other in rectangles)
            {
                double overlapX = Math.Min(x + w, other.X + other.W) - Math.Max(x, other.X);
                double overlapY = Math.Min(y + d, other.Y + other.D) - Math.Max(y, other.Y);
                if (overlapX > 1e-6 && overlapY > 1e-6)
                    throw new InvalidOperationException($"Rooms '{name}' and '{other.Name}' overlap.");
            }
            string dimensionStatus = room.GetProperty("dimension_status").GetString() ?? "";
            if (dimensionStatus is not ("proposed" or "measured"))
                throw new InvalidOperationException($"Room '{name}' has an invalid dimension status.");
            rectangles.Add((name, x, y, w, d));
        }

        if (_brief.TryGetValue("room_program", out JsonElement exactRoomProgram) &&
            exactRoomProgram.ValueKind == JsonValueKind.Array &&
            exactRoomProgram.EnumerateArray().All(item => item.ValueKind == JsonValueKind.String))
        {
            var requiredNames = exactRoomProgram.EnumerateArray()
                .Select(item => item.GetString()!.Trim())
                .ToHashSet(StringComparer.OrdinalIgnoreCase);
            if (!roomNames.SetEquals(requiredNames))
                throw new InvalidOperationException("The plan must contain every requested room name exactly once.");
        }

        if (validateCentralStairGrid &&
            !roomNames.Any(name => name.Contains("stair", StringComparison.OrdinalIgnoreCase)))
            throw new InvalidOperationException("The central staircase is missing from the 3-by-3 planning grid.");
    }

    private static double ReadNumber(JsonElement element, string property, double minimum, double maximum)
    {
        if (!element.TryGetProperty(property, out JsonElement value) || !value.TryGetDouble(out double number) ||
            double.IsNaN(number) || double.IsInfinity(number) || number < minimum || number > maximum)
            throw new InvalidOperationException($"The proposed plan contains an invalid {property}.");
        return number;
    }

    private static string SummariseFloorPlan(JsonElement plan)
    {
        JsonElement envelope = plan.GetProperty("envelope");
        JsonElement rooms = plan.GetProperty("rooms");
        string names = string.Join(", ", rooms.EnumerateArray().Select(room => room.GetProperty("name").GetString()));
        return $"Envelope: {envelope.GetProperty("width_mm").GetDouble():0} × {envelope.GetProperty("depth_mm").GetDouble():0} mm. " +
               $"Rooms: {rooms.GetArrayLength()}. {names}. All proposed dimensions and positions require your approval.";
    }

    private void RenderFloorPlanPreview(string json)
    {
        _preview.Children.Clear();
        if (_preview.ActualWidth <= 80 || _preview.ActualHeight <= 80)
            return;

        using JsonDocument document = JsonDocument.Parse(json);
        JsonElement plan = document.RootElement;
        JsonElement envelope = plan.GetProperty("envelope");
        double buildingWidth = envelope.GetProperty("width_mm").GetDouble();
        double buildingDepth = envelope.GetProperty("depth_mm").GetDouble();
        if (buildingWidth <= 0 || buildingDepth <= 0)
            return;

        const double padding = 18;
        double availableWidth = Math.Max(1, _preview.ActualWidth - padding * 2);
        double availableHeight = Math.Max(1, _preview.ActualHeight - padding * 2 - 20);
        double scale = Math.Min(availableWidth / buildingWidth, availableHeight / buildingDepth);
        double drawnWidth = buildingWidth * scale;
        double drawnHeight = buildingDepth * scale;
        double originX = (_preview.ActualWidth - drawnWidth) / 2;
        double originY = padding + 16 + (availableHeight - drawnHeight) / 2;

        var heading = new TextBlock
        {
            Text = $"SCHEMATIC PREVIEW   •   {buildingWidth:0} × {buildingDepth:0} mm   •   PROPOSED",
            FontSize = 10,
            FontWeight = FontWeights.SemiBold,
            Foreground = Brushes.DimGray
        };
        Canvas.SetLeft(heading, padding);
        Canvas.SetTop(heading, 3);
        _preview.Children.Add(heading);

        var outline = new Rectangle
        {
            Width = drawnWidth,
            Height = drawnHeight,
            Stroke = Brushes.Black,
            StrokeThickness = 2,
            Fill = Brushes.White
        };
        Canvas.SetLeft(outline, originX);
        Canvas.SetTop(outline, originY);
        _preview.Children.Add(outline);

        foreach (JsonElement room in plan.GetProperty("rooms").EnumerateArray())
        {
            JsonElement rect = room.GetProperty("rect");
            double x = rect.GetProperty("x_mm").GetDouble();
            double y = rect.GetProperty("y_mm").GetDouble();
            double width = rect.GetProperty("width_mm").GetDouble();
            double depth = rect.GetProperty("depth_mm").GetDouble();
            double left = originX + x * scale;
            double top = originY + (buildingDepth - y - depth) * scale;
            double roomWidth = width * scale;
            double roomHeight = depth * scale;

            var roomShape = new Rectangle
            {
                Width = roomWidth,
                Height = roomHeight,
                Stroke = Brushes.SteelBlue,
                StrokeThickness = 1.2,
                Fill = new SolidColorBrush(Color.FromArgb(30, 70, 130, 180))
            };
            Canvas.SetLeft(roomShape, left);
            Canvas.SetTop(roomShape, top);
            _preview.Children.Add(roomShape);

            string name = room.GetProperty("name").GetString() ?? "Room";
            var label = new TextBlock
            {
                Text = $"{name}\n{width / 1000:0.0} × {depth / 1000:0.0} m",
                FontSize = Clamp(Math.Min(roomWidth, roomHeight) / 11, 7, 11),
                TextAlignment = TextAlignment.Center,
                TextWrapping = TextWrapping.Wrap,
                Foreground = Brushes.DarkSlateGray,
                MaxWidth = Math.Max(18, roomWidth - 4),
                MaxHeight = Math.Max(16, roomHeight - 4)
            };
            label.Measure(new Size(label.MaxWidth, label.MaxHeight));
            Canvas.SetLeft(label, left + Math.Max(2, (roomWidth - label.DesiredSize.Width) / 2));
            Canvas.SetTop(label, top + Math.Max(2, (roomHeight - label.DesiredSize.Height) / 2));
            _preview.Children.Add(label);
        }
    }

    private void ApprovePlan()
    {
        if (_pendingFloorPlan == null) return;
        MessageBoxResult answer = MessageBox.Show(
            "Generate these native objects in the open " + _hostId + " project? This is a proposed layout, not planning approval.",
            "Approve NextAI floor plan", MessageBoxButton.YesNo, MessageBoxImage.Question);
        if (answer != MessageBoxResult.Yes)
        {
            _pendingFloorPlan = null;
            _approve.IsEnabled = false;
            _preview.Visibility = Visibility.Collapsed;
            _preview.Children.Clear();
            ReportProgress("Plan declined. No native model changes were made.");
            return;
        }
        string approved = _pendingFloorPlan;
        _pendingFloorPlan = null;
        _approve.IsEnabled = false;
        SetBusy(true);
        ReportProgress("Approved. Queuing native " + _hostId + " objects in the active project…");
        PlanApproved?.Invoke(this, new FloorPlanApprovedEventArgs(approved));
    }

    private void Append(string role, string message)
    {
        _transcript.AppendText(role + Environment.NewLine + message + Environment.NewLine + Environment.NewLine);
        _transcript.ScrollToEnd();
    }

    private void TrimHistory()
    {
        while (_history.Count > 16) _history.RemoveAt(0);
    }

    private sealed class AgentTurn
    {
        public string Message { get; }
        public string? FloorPlanJson { get; }
        public string Summary { get; }
        public AgentTurn(string message, string? floorPlanJson, string summary)
        {
            Message = message;
            FloorPlanJson = floorPlanJson;
            Summary = summary;
        }
    }
}
