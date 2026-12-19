using System;
using System.Collections.Generic;
using System.Linq;
using System.Net.Http;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using System.Globalization;
using System.Diagnostics;
using System.IO;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using UserControl = System.Windows.Controls.UserControl;
using TextBox = System.Windows.Controls.TextBox;
using Button = System.Windows.Controls.Button;
using CheckBox = System.Windows.Controls.CheckBox;
using ProgressBar = System.Windows.Controls.ProgressBar;
using Color = System.Windows.Media.Color;
using Brushes = System.Windows.Media.Brushes;
using Orientation = System.Windows.Controls.Orientation;
using Rectangle = System.Windows.Shapes.Rectangle;
using Size = System.Windows.Size;
using MessageBox = System.Windows.MessageBox;
using System.Windows.Media;
using System.Windows.Shapes;

namespace NextAI.DotNetWorkspace;

public sealed class FloorPlanApprovedEventArgs : EventArgs
{
    public string FloorPlanJson { get; }
    public FloorPlanApprovedEventArgs(string floorPlanJson) => FloorPlanJson = floorPlanJson;
}

public sealed class NativeOperatorPlanApprovedEventArgs : EventArgs
{
    public string PlanJson { get; }
    public bool CaptureTrainingEvidence { get; }
    public NativeOperatorPlanApprovedEventArgs(string planJson, bool captureTrainingEvidence = false)
    {
        PlanJson = planJson;
        CaptureTrainingEvidence = captureTrainingEvidence;
    }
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
Work as a careful architectural and engineering design assistant. The application named in HOST_CONTEXT is the active authoring tool.
Your first job is to understand the brief, not to guess room coordinates from a vague sentence. Ask ONE missing requirement question at a time. Preserve every confirmed answer in CONFIRMED_BRIEF and never ask the user to repeat a confirmed value.
Collect building_type and building_form first. Then ask ONE separate storey-intent question: is the building a bungalow (ground floor only), or will it have upper floors? State that several apartments on the ground floor can still be a bungalow. Record storey_intent=single and storeys=1 only when the user confirms bungalow. If the user says it has upper floors, record storey_intent=multi and ask the total storey count in the NEXT turn; do not combine the two questions. Never infer an upper floor or staircase from apartment count. Only after storey intent/count are confirmed, ask whether the user wants space_program_mode guided or custom. Guided mode uses bedroom/unit/office counts. Custom mode bypasses all count templates: accept 1–500 user-named spaces per floor, including rooms, halls, corridors, stair cores, shafts, voids, patios, terraces and services. Never infer a bedroom count in custom mode. Preserve each user name and optional area constraint. For custom grid layouts, require one X/Y grid rectangle per named space, and preserve any user-requested adjacent_to relationships. A requested stair-to-room connection is valid only when the boxes physically share a sufficient boundary.
For residential or mixed-use projects in guided mode only, collect residential_unit_count and residential_unit_mix. For every unit type, record quantity, bedrooms, master_bedrooms, bathrooms, ensuite_bathrooms, separate_toilets, living_areas and kitchens per dwelling. Ask for the master-bedroom and en-suite split explicitly; master_bedrooms cannot exceed bedrooms and ensuite_bathrooms cannot exceed bathrooms. Three two-bedroom apartments means three separate units, six bedrooms in total, and the specified bathrooms and separate WCs for each unit. Do not collapse several apartments into one dwelling.
For commercial or mixed-use projects in guided mode only, collect commercial_office_count, then ask whether all offices are equal size or individually sized. For individually sized offices collect one positive area in square metres for every office. Capture additional_spaces separately.
After confirming the site and building footprint, ask whether the user wants room-by-room dimensions or a site/building grid. For grid allocation, collect labelled X and Y axes with measured coordinates in millimetres, then collect each room's start/end axes as grid_ref. Do not invent grid spacing or coordinates. Resolve each grid reference to an exact room rectangle before preview or host handoff. A room may be described by a rectangle or by a grid_ref, but never silently ignore the user's grid allocation.
Ask whether dimensions are scaled or schematic. A total plot area alone does not define its shape: when only plot_area_m2 is supplied, offer a clearly labelled provisional rectangular boundary, defaulting to a square unless the user supplies a width/depth aspect ratio, and require explicit approval before using that assumed shape; never present it as surveyed geometry. Always collect the building footprint width and depth. For a scaled design, also collect the actual plot width and depth as separate values. For a schematic design, ask for the approximate target footprint and mark derived room dimensions as proposed. Never assume the full plot is buildable or confuse the land boundary with the building footprint. Convert metres or centimetres to the shared millimetre contract; never treat a value expressed in metres as millimetres.
For more than one storey, collect vertical_circulation: staircase and/or elevator. If a staircase is requested, collect its form (straight, Nigerian dog-leg or open-well half-turn for the current Autodesk native plan-detail path), preferred location, clear width and the ground-to-first finished floor-to-floor height. Compare dog-leg and open-well half-turn as separate alternatives; do not use U-shaped as a substitute for both. Then collect level_vertical_dimensions for EVERY storey: unique level_id, floor_to_floor_height_mm, clear_ceiling_height_mm, slab_thickness_mm and ceiling_service_zone_mm. These are separate measurements: floor-to-floor is not clear floor-to-ceiling height. Validate clear height + service zone + slab does not exceed the level's floor-to-floor interval. Collect level_floor_plates for EVERY storey with x_mm/y_mm offsets, width_mm and depth_mm relative to the site/building bounding envelope. Never assume upper-floor footprint equals the ground floor. Ask the user whether the upper-floor layout should be derived-and-edited or independently designed. Each floor requires its own room schedule and grid allocations; double-height spaces must be represented as explicit upper-floor open-to-below voids, not normal rooms. Do not claim the stair connects floors until a native stair, landing and slab opening have been created and verified in the host.
Collect roof_type and services_requested (architectural, electrical, mechanical and plumbing). For a one-storey floor plan, ask how many doors and windows are required; zero is a valid explicit answer. Preserve each requested opening in the opening schedule. If exact positions or sizes were not supplied, propose them on valid room walls, mark dimensions as proposed, and show the schedule in the approval preview. Structural design and structural engineering calculations are outside NextAI's product scope. If electrical, mechanical or plumbing drawings are requested, collect the country/state and applicable building-services standards before discipline-specific calculations. Treat electrical, mechanical and plumbing as three distinct coordinated drawing packages, not one undifferentiated overlay. Preserve room IDs, storey elevations, ceiling/service zones and shaft/riser coordinates from the approved architecture; coordinate routes with doors, windows, stairs, slabs and voids. Electrical reasoning must distinguish lighting, switching, socket/power and distribution; mechanical reasoning must distinguish equipment, supply/return/exhaust routes and terminals; plumbing reasoning must distinguish cold/hot water, soil/waste/vent and drainage. Do not invent circuit loads, protective-device ratings, cable/duct/pipe sizes, gradients, equipment capacity or code compliance. Ask for missing design basis before sizing and label any uncalculated drawing as a schematic.
For one storey, create a floor_plan proposal. For more than one storey, return a building_spec with one independent level entry and one separate floor_plan for EVERY confirmed level_id, using that level's exact floor_plate, vertical dimensions, room schedule and door/window counts. Never copy the ground-floor layout unless the upper_floor_strategy explicitly requests a derived-and-edited version. Preserve every floor's room names, counts and stable level identity. In custom mode, preserve the confirmed named schedule exactly, including space_type, entry marker, optional area constraints and requested adjacency metadata. Name master bedrooms and en-suite bathrooms separately from ordinary bedrooms and shared bathrooms; include each requested sitting room and kitchen. For a residential unit mix, use a distinct unit prefix in every room name, such as Apartment 1 — Bedroom 1 and Apartment 2 — Bedroom 1. For a commercial brief, create the exact office count and preserve the requested individual office areas in the brief.
Use millimetres. Keep every room within the building footprint, with positive dimensions of at least 900 mm, no overlaps, unique ids and unique names. Use sensible room proportions and connected circulation. Do NOT use a fixed 3-by-3 grid, equal-cell packing or a hard-coded central-stair grid. Do not invent unrequested rooms to fill empty space.
All dimensions inferred from a schematic brief are proposed, not surveyed measurements. Do not claim regulatory approval, structural safety or MEP compliance from a room layout alone.
The shared room/wall proposal is not by itself a complete building. Do not claim native multi-storey creation, stair/slab openings, roof geometry, elevations/sections, or electrical/mechanical/plumbing drawing creation unless the corresponding native host operation has returned a successful validation receipt. Structural design is outside product scope. Never represent a room rectangle as a real stair, roof, electrical circuit, duct or pipe.
MODE SELECTION IS MANDATORY: For a NEW building or design brief, interview the user one missing requirement at a time, prepare a validated proposal and wait for explicit Approve; only the native host connector may write after approval. For a DIRECT EDIT to an EXISTING open drawing or BIM project, do not force the new-building interview: inspect the supplied live_workspace and return a typed operator_plan using only the active host's advertised native tools, then wait for explicit approval before the host executes it. In neither mode may you output source code, macros, shell commands or arbitrary scripts.
Return exactly one strict JSON object with these five properties: message (string), brief_updates (object), floor_plan (object or null), building_spec (object or null), and operator_plan (object or null). For an architectural proposal, keep the existing floor_plan/building_spec rules and set operator_plan=null. For a direct edit of the EXISTING open drawing/model, set floor_plan=null and building_spec=null and return a typed operator_plan; do not force the user through the new-building interview. Never place a multi-storey plan in the single-storey floor_plan field. Do not output code, shell, macros, scripts, markdown fences or arbitrary tool names.";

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
For direct edits, use the current live native_catalogue.commands published from NextAI's reviewed FreeCAD tool_registry; only advertised editable and undoable tools may be proposed. The standalone NextAI panel hands approved plans to the FreeCAD GUI-thread dispatcher, which executes them in one native undo transaction and republishes the resulting document. Use parametric Sketcher/PartDesign objects when the task needs constrained CAD; use Part/Draft for appropriate geometry and drawing annotations; use Arch objects for architectural semantics only when the installed workbench exposes them. A generic solid is not automatically an Arch/BIM object. Never use AutoCAD command-line/Database APIs or assume Revit family semantics.",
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
    private readonly CheckBox _captureTrainingEvidence;
    private readonly TextBlock _status;
    private readonly ProgressBar _busyIndicator;
    private readonly Canvas _preview;
    private readonly StackPanel _activity;
    private string? _pendingFloorPlan;
    private string? _pendingOperatorPlan;
    private string? _pendingOperatorPlanSummary;

    public event EventHandler<FloorPlanApprovedEventArgs>? PlanApproved;
    public event EventHandler<NativeOperatorPlanApprovedEventArgs>? OperatorPlanApproved;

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
        _captureTrainingEvidence = new CheckBox
        {
            IsChecked = false,
            Visibility = _hostId is "autocad" or "revit" or "freecad" or "bimcraft"
                ? Visibility.Visible : Visibility.Collapsed,
            Margin = new Thickness(1, 5, 1, 2),
            VerticalContentAlignment = VerticalAlignment.Center,
            ToolTip = "Optional and off by default. Saves the approved task, live workspace snapshot and native result on this computer only. Nothing is uploaded.",
            Content = new TextBlock
            {
                Text = "Save this approved operation locally for NextAI training (optional)",
                TextWrapping = TextWrapping.Wrap,
                FontSize = 9,
                Foreground = new SolidColorBrush(Color.FromRgb(68, 82, 96))
            }
        };
        _send.Click += async (_, _) => await SendAsync();
        _approve.Click += (_, _) => ApprovePlan();
        buttons.Children.Add(_send);
        buttons.Children.Add(_approve);
        footer.Children.Add(_input);
        footer.Children.Add(_captureTrainingEvidence);
        footer.Children.Add(buttons);
        Grid.SetRow(footer, 4);
        root.Children.Add(footer);
        Content = root;
    }

    /// <summary>Append a visible, timestamped step to the compact in-host activity log.</summary>
    public void CompleteNativeOperation(string message, string? receipt = null)
    {
        // A failed/unreported host operation must not leave a one-shot capture
        // consent armed for a later, unrelated operation.
        NativeOperatorTraceRecorder.DiscardPendingOneShotCapture(_hostId);
        SetBusy(false);
        _send.IsEnabled = true;
        ReportProgress(message);
        if (!string.IsNullOrWhiteSpace(receipt))
            Append("Native operation receipt", receipt);
    }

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
        _pendingOperatorPlan = null;
        _pendingOperatorPlanSummary = null;
        _captureTrainingEvidence.IsChecked = false;
        _preview.Visibility = Visibility.Collapsed;
        _preview.Children.Clear();
        Append("You", question);
        ReportProgress("Reading active " + _hostId + " document context…");
        ReportProgress("Sending request to the local NextAI model…");
        try
        {
            AgentTurn turn = await AskLocalModelAsync(question);
            Append("NextAI", turn.Message);
            if (turn.OperatorPlanJson != null)
            {
                _pendingOperatorPlan = turn.OperatorPlanJson;
                _pendingOperatorPlanSummary = turn.Summary;
                _approve.IsEnabled = true;
                ReportProgress("Native operation plan ready. Review and approve before changing the open " + _hostId + " project.");
                Append("Proposed native actions", turn.Summary);
            }
            else if (turn.FloorPlanJson != null)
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

    private static JsonObject BuildBriefUpdatesSchema()
    {
        // A strict allow-list prevents the model from filling brief_updates with
        // invented properties, layers, 500-item checklists or unrelated metadata.
        // Every field here is a confirmed intake field or the one clarification
        // channel consumed by the deterministic interviewer.
        const string schema = """
        {
          "type": "object",
          "properties": {
            "required_clarification": { "type": "string", "minLength": 1, "maxLength": 500 },
            "building_type": { "enum": ["residential", "commercial", "industrial", "mixed_use", "other"] },
            "building_form": { "type": "string", "minLength": 1, "maxLength": 80 },
            "storey_intent": { "enum": ["single", "multi"] },
            "storeys": { "type": "integer", "minimum": 1, "maximum": 100 },
            "space_program_mode": { "enum": ["guided", "custom"] },
            "residential_unit_count": { "type": "integer", "minimum": 1, "maximum": 100 },
            "residential_unit_mix": {
              "type": "array", "minItems": 1, "maxItems": 20,
              "items": {
                "type": "object",
                "properties": {
                  "quantity": { "type": "integer", "minimum": 1, "maximum": 100 },
                  "bedrooms": { "type": "integer", "minimum": 0, "maximum": 20 },
                  "master_bedrooms": { "type": "integer", "minimum": 0, "maximum": 20 },
                  "bathrooms": { "type": "integer", "minimum": 0, "maximum": 20 },
                  "ensuite_bathrooms": { "type": "integer", "minimum": 0, "maximum": 20 },
                  "separate_toilets": { "type": "integer", "minimum": 0, "maximum": 20 },
                  "living_areas": { "type": "integer", "minimum": 0, "maximum": 10 },
                  "kitchens": { "type": "integer", "minimum": 0, "maximum": 10 },
                  "unit_label": { "type": "string", "maxLength": 80 }
                },
                "required": ["quantity", "bedrooms", "master_bedrooms", "bathrooms", "ensuite_bathrooms", "separate_toilets", "living_areas", "kitchens"],
                "additionalProperties": false
              }
            },
            "commercial_office_count": { "type": "integer", "minimum": 1, "maximum": 500 },
            "commercial_office_size_mode": { "enum": ["equal", "individual"] },
            "commercial_office_sizes_m2": { "type": "array", "maxItems": 500, "items": { "type": "number", "exclusiveMinimum": 0, "maximum": 10000 } },
            "additional_spaces": { "type": "array", "maxItems": 500, "items": { "type": "string", "minLength": 1, "maxLength": 100 } },
            "door_count": { "type": "integer", "minimum": 0, "maximum": 120 },
            "window_count": { "type": "integer", "minimum": 0, "maximum": 120 },
            "opening_schedule": {
              "type": "array", "maxItems": 120,
              "items": {
                "type": "object",
                "properties": {
                  "id": { "type": "string", "minLength": 1, "maxLength": 100 },
                  "kind": { "enum": ["door", "window"] },
                  "room_id": { "type": "string", "minLength": 1, "maxLength": 100 },
                  "wall": { "enum": ["north", "south", "east", "west"] },
                  "offset_mm": { "type": "number", "minimum": 0 },
                  "width_mm": { "type": "number", "minimum": 300, "maximum": 4000 },
                  "height_mm": { "type": "number", "minimum": 300, "maximum": 10000 },
                  "sill_height_mm": { "type": "number", "minimum": 0, "maximum": 10000 },
                  "dimension_status": { "enum": ["proposed", "confirmed"] }
                },
                "required": ["id", "kind", "room_id", "wall", "offset_mm", "width_mm", "height_mm", "sill_height_mm"],
                "additionalProperties": false
              }
            },
            "room_program": {
              "type": "array", "minItems": 1, "maxItems": 500,
              "items": {
                "oneOf": [
                  { "type": "string", "minLength": 1, "maxLength": 100 },
                  {
                    "type": "object",
                    "properties": {
                      "id": { "type": "string", "minLength": 1, "maxLength": 100 },
                      "name": { "type": "string", "minLength": 1, "maxLength": 100 },
                      "space_type": { "type": "string", "minLength": 1, "maxLength": 40 },
                      "is_entry": { "type": "boolean" },
                      "adjacent_to": { "type": "array", "uniqueItems": true, "maxItems": 500, "items": { "type": "string", "minLength": 1, "maxLength": 100 } },
                      "target_area_m2": { "type": "number", "exclusiveMinimum": 0, "maximum": 10000 },
                      "min_area_m2": { "type": "number", "exclusiveMinimum": 0, "maximum": 10000 },
                      "max_area_m2": { "type": "number", "exclusiveMinimum": 0, "maximum": 10000 }
                    },
                    "required": ["name"],
                    "additionalProperties": false
                  }
                ]
              }
            },
            "level_room_programs": {
              "type": "array", "minItems": 2, "maxItems": 100,
              "items": {
                "type": "object",
                "properties": {
                  "level_id": { "type": "string", "minLength": 1, "maxLength": 80 },
                  "rooms": {
                    "type": "array", "minItems": 1, "maxItems": 500,
                    "items": {
                      "oneOf": [
                        { "type": "string", "minLength": 1, "maxLength": 100 },
                        {
                          "type": "object",
                          "properties": {
                            "id": { "type": "string", "minLength": 1, "maxLength": 100 },
                            "name": { "type": "string", "minLength": 1, "maxLength": 100 },
                            "space_type": { "type": "string", "minLength": 1, "maxLength": 40 },
                            "adjacent_to": { "type": "array", "uniqueItems": true, "maxItems": 500, "items": { "type": "string", "minLength": 1, "maxLength": 100 } },
                            "target_area_m2": { "type": "number", "exclusiveMinimum": 0, "maximum": 10000 },
                            "min_area_m2": { "type": "number", "exclusiveMinimum": 0, "maximum": 10000 },
                            "max_area_m2": { "type": "number", "exclusiveMinimum": 0, "maximum": 10000 }
                          },
                          "required": ["name"],
                          "additionalProperties": false
                        }
                      ]
                    }
                  }
                },
                "required": ["level_id", "rooms"],
                "additionalProperties": false
              }
            },
            "level_opening_counts": {
              "type": "array", "minItems": 2, "maxItems": 100,
              "items": {
                "type": "object",
                "properties": {
                  "level_id": { "type": "string", "minLength": 1, "maxLength": 80 },
                  "door_count": { "type": "integer", "minimum": 0, "maximum": 120 },
                  "window_count": { "type": "integer", "minimum": 0, "maximum": 120 }
                },
                "required": ["level_id", "door_count", "window_count"],
                "additionalProperties": false
              }
            },
            "scale_mode": { "enum": ["scaled", "schematic"] },
            "plot_dimensions_mm": {
              "type": "object", "properties": {
                "width_mm": { "type": "number", "exclusiveMinimum": 0, "maximum": 100000 },
                "depth_mm": { "type": "number", "exclusiveMinimum": 0, "maximum": 100000 }
              }, "required": ["width_mm", "depth_mm"], "additionalProperties": false
            },
            "site_dimensions_mm": {
              "type": "object", "properties": {
                "width_mm": { "type": "number", "exclusiveMinimum": 0, "maximum": 100000 },
                "depth_mm": { "type": "number", "exclusiveMinimum": 0, "maximum": 100000 }
              }, "required": ["width_mm", "depth_mm"], "additionalProperties": false
            },
            "plot_area_m2": { "type": "number", "exclusiveMinimum": 0, "maximum": 10000000 },
            "plot_aspect_ratio": { "type": "number", "minimum": 0.1, "maximum": 10 },
            "plot_area_shape_approved": { "type": "boolean" },
            "plot_dimensions_status": { "enum": ["confirmed", "proposed_from_area"] },
            "floor_layout_mode": { "enum": ["room_by_room", "dimensions", "freeform", "grid", "grid_based", "site_grid", "grid_allocation"] },
            "grid_definition": {
              "type": "object", "properties": {
                "x_axes": { "type": "array", "minItems": 2, "maxItems": 50, "items": { "type": "object", "properties": { "id": { "type": "string", "minLength": 1, "maxLength": 20 }, "coordinate_mm": { "type": "number", "minimum": 0, "maximum": 100000 } }, "required": ["id", "coordinate_mm"], "additionalProperties": false } },
                "y_axes": { "type": "array", "minItems": 2, "maxItems": 50, "items": { "type": "object", "properties": { "id": { "type": "string", "minLength": 1, "maxLength": 20 }, "coordinate_mm": { "type": "number", "minimum": 0, "maximum": 100000 } }, "required": ["id", "coordinate_mm"], "additionalProperties": false } }
              }, "required": ["x_axes", "y_axes"], "additionalProperties": false
            },
            "grid_room_allocations": {
              "type": "array", "minItems": 1, "maxItems": 500,
              "items": {
                "type": "object",
                "properties": {
                  "room_id": { "type": "string", "minLength": 1, "maxLength": 100 },
                  "room_name": { "type": "string", "minLength": 1, "maxLength": 100 },
                  "name": { "type": "string", "minLength": 1, "maxLength": 100 },
                  "x_start": { "type": "string", "minLength": 1, "maxLength": 20 },
                  "x_end": { "type": "string", "minLength": 1, "maxLength": 20 },
                  "y_start": { "type": "string", "minLength": 1, "maxLength": 20 },
                  "y_end": { "type": "string", "minLength": 1, "maxLength": 20 },
                  "space_type": { "type": "string", "maxLength": 40 },
                  "is_entry": { "type": "boolean" },
                  "adjacent_to": { "type": "array", "uniqueItems": true, "maxItems": 500, "items": { "type": "string", "minLength": 1, "maxLength": 100 } },
                  "target_area_m2": { "type": "number", "exclusiveMinimum": 0, "maximum": 10000 },
                  "min_area_m2": { "type": "number", "exclusiveMinimum": 0, "maximum": 10000 },
                  "max_area_m2": { "type": "number", "exclusiveMinimum": 0, "maximum": 10000 }
                },
                "required": ["room_id", "x_start", "x_end", "y_start", "y_end"],
                "additionalProperties": false
              }
            },
            "vertical_circulation": {
              "type": "object",
              "properties": {
                "stairs": { "type": "boolean" },
                "elevator": { "type": "boolean" },
                "stair_type": { "enum": ["straight", "dog_leg", "half_turn"] },
                "stair_location": { "type": "string", "maxLength": 120 },
                "stair_preference": { "enum": ["straight", "dog_leg", "half_turn"] },
                "stair_width_mm": { "type": "number", "minimum": 800, "maximum": 3000 },
                "elevator_location": { "type": "string", "maxLength": 120 }
              },
              "required": ["stairs", "elevator"],
              "additionalProperties": false
            },
            "floor_to_floor_height_mm": { "type": "number", "minimum": 2000, "maximum": 20000 },
            "level_vertical_dimensions": {
              "type": "array", "minItems": 1, "maxItems": 100,
              "items": {
                "type": "object",
                "properties": {
                  "level_id": { "type": "string", "minLength": 1, "maxLength": 80 },
                  "level_name": { "type": "string", "maxLength": 100 },
                  "floor_to_floor_height_mm": { "type": "number", "minimum": 2000, "maximum": 20000 },
                  "clear_ceiling_height_mm": { "type": "number", "minimum": 1800, "maximum": 15000 },
                  "slab_thickness_mm": { "type": "number", "minimum": 0, "maximum": 1500 },
                  "ceiling_service_zone_mm": { "type": "number", "minimum": 0, "maximum": 3000 }
                },
                "required": ["level_id", "floor_to_floor_height_mm", "clear_ceiling_height_mm", "slab_thickness_mm"],
                "additionalProperties": false
              }
            },
            "level_floor_plates": {
              "type": "array", "minItems": 1, "maxItems": 100,
              "items": {
                "type": "object",
                "properties": {
                  "level_id": { "type": "string", "minLength": 1, "maxLength": 80 },
                  "x_mm": { "type": "number", "minimum": 0, "maximum": 100000 },
                  "y_mm": { "type": "number", "minimum": 0, "maximum": 100000 },
                  "width_mm": { "type": "number", "exclusiveMinimum": 0, "maximum": 100000 },
                  "depth_mm": { "type": "number", "exclusiveMinimum": 0, "maximum": 100000 }
                },
                "required": ["level_id", "x_mm", "y_mm", "width_mm", "depth_mm"],
                "additionalProperties": false
              }
            },
            "upper_floor_strategy": { "enum": ["duplicate_ground_floor_then_edit", "new_layout_same_footprint", "independent_layout"] },
            "upper_floor_envelope_mm": {
              "type": "object", "properties": {
                "width_mm": { "type": "number", "exclusiveMinimum": 0, "maximum": 100000 },
                "depth_mm": { "type": "number", "exclusiveMinimum": 0, "maximum": 100000 }
              }, "required": ["width_mm", "depth_mm"], "additionalProperties": false
            },
            "upper_floor_floor_plate_mm": {
              "type": "object", "properties": {
                "x_mm": { "type": "number", "minimum": 0, "maximum": 100000 },
                "y_mm": { "type": "number", "minimum": 0, "maximum": 100000 },
                "width_mm": { "type": "number", "exclusiveMinimum": 0, "maximum": 100000 },
                "depth_mm": { "type": "number", "exclusiveMinimum": 0, "maximum": 100000 }
              }, "required": ["x_mm", "y_mm", "width_mm", "depth_mm"], "additionalProperties": false
            },
            "upper_floor_voids": {
              "type": "array", "maxItems": 50,
              "items": {
                "type": "object",
                "properties": {
                  "id": { "type": "string", "minLength": 1, "maxLength": 100 },
                  "name": { "type": "string", "maxLength": 120 },
                  "rect": {
                    "type": "object", "properties": {
                      "x_mm": { "type": "number", "minimum": 0 },
                      "y_mm": { "type": "number", "minimum": 0 },
                      "width_mm": { "type": "number", "exclusiveMinimum": 0 },
                      "depth_mm": { "type": "number", "exclusiveMinimum": 0 }
                    },
                    "required": ["x_mm", "y_mm", "width_mm", "depth_mm"],
                    "additionalProperties": false
                  }
                },
                "required": ["id", "rect"],
                "additionalProperties": false
              }
            },
            "upper_floor_voids_confirmed": { "type": "boolean" },
            "floor_to_ceiling_openings": {
              "type": "array", "maxItems": 100,
              "items": {
                "type": "object",
                "properties": {
                  "id": { "type": "string", "minLength": 1 },
                  "storey_id": { "type": "string", "minLength": 1 },
                  "wall_id": { "type": "string", "minLength": 1 },
                  "sill_height_mm": { "type": "number", "minimum": 0, "maximum": 20000 },
                  "height_mm": { "type": "number", "exclusiveMinimum": 0, "maximum": 20000 },
                  "width_mm": { "type": "number", "exclusiveMinimum": 0, "maximum": 50000 },
                  "head_height_mm": { "type": "number", "minimum": 0, "maximum": 25000 },
                  "kind": { "enum": ["window", "glazed_door", "curtain_wall", "clerestory", "other"] }
                },
                "required": ["id", "storey_id", "wall_id", "sill_height_mm", "height_mm"],
                "additionalProperties": false
              }
            },
            "floor_to_ceiling_openings_confirmed": { "type": "boolean" },
            "roof_type": { "enum": ["flat", "gable", "hip", "shed", "mansard", "other"] },
            "services_requested": {
              "type": "array", "uniqueItems": true,
              "items": { "enum": ["architectural", "electrical", "mechanical", "plumbing"] }
            },
            "jurisdiction": { "type": "string", "minLength": 2, "maxLength": 120 },
            "road_edge": { "enum": ["north", "south", "east", "west", "unknown"] },
            "north_rotation_degrees": { "type": "number", "minimum": -360, "maximum": 360 },
            "preferred_layout": { "type": "string", "maxLength": 240 }
          },
          "additionalProperties": false
        }
        """;
        return JsonNode.Parse(schema) as JsonObject
            ?? throw new InvalidOperationException("The strict NextAI brief-updates schema is invalid.");
    }

    private async Task<AgentTurn> AskLocalModelAsync(string question)
    {
        string context = _projectContext?.Invoke() ?? "No active-document summary is available.";
        string? workspaceJson = await LiveWorkspaceClient.ReadWorkspaceJsonAsync(_hostId, _hostVersion);
        JsonElement? liveWorkspace = null;
        string? viewportDataUrl = null;
        object? viewportImageMetadata = null;
        object? liveWorkspaceForPrompt = null;
        if (!string.IsNullOrWhiteSpace(workspaceJson))
        {
            using JsonDocument workspaceDocument = JsonDocument.Parse(workspaceJson);
            liveWorkspace = workspaceDocument.RootElement.Clone();
            var promptWorkspace = new Dictionary<string, object?>();
            foreach (JsonProperty property in liveWorkspace.Value.EnumerateObject())
            {
                if (!string.Equals(property.Name, "viewport_image", StringComparison.Ordinal))
                {
                    promptWorkspace[property.Name] = property.Value.Clone();
                    continue;
                }

                JsonElement image = property.Value;
                string mime = image.TryGetProperty("mime_type", out JsonElement mimeNode)
                    ? mimeNode.GetString() ?? "" : "";
                string imageData = image.TryGetProperty("data_base64", out JsonElement dataNode)
                    ? dataNode.GetString() ?? "" : "";
                int imageWidth = image.TryGetProperty("width", out JsonElement widthNode) && widthNode.TryGetInt32(out int widthValue)
                    ? widthValue : 0;
                int imageHeight = image.TryGetProperty("height", out JsonElement heightNode) && heightNode.TryGetInt32(out int heightValue)
                    ? heightValue : 0;
                bool isJpeg = mime == "image/jpeg" &&
                    imageData.StartsWith("/9j/", StringComparison.Ordinal);
                bool isPng = mime == "image/png" &&
                    imageData.StartsWith("iVBORw0KGgo", StringComparison.Ordinal);
                bool isBoundedViewportImage = (isJpeg || isPng) &&
                    imageData.Length <= 300000 &&
                    imageWidth >= 160 && imageWidth <= 1600 &&
                    imageHeight >= 120 && imageHeight <= 1200;
                if (isBoundedViewportImage)
                    viewportDataUrl = "data:" + mime + ";base64," + imageData;
                viewportImageMetadata = new
                {
                    available = isBoundedViewportImage,
                    mime_type = isBoundedViewportImage ? mime : "",
                    width = isBoundedViewportImage ? imageWidth : 0,
                    height = isBoundedViewportImage ? imageHeight : 0,
                    source = image.TryGetProperty("source", out JsonElement sourceNode) ? sourceNode.GetString() ?? "" : "",
                    captured_at = image.TryGetProperty("captured_at", out JsonElement capturedNode) ? capturedNode.GetString() ?? "" : ""
                };
                promptWorkspace["viewport_image"] = viewportImageMetadata;
            }
            liveWorkspaceForPrompt = promptWorkspace;
        }
        Dictionary<string, JsonElement> explicitDimensions = CaptureKnownDimensions(question);
        var userMessage = JsonSerializer.Serialize(new
        {
            host_context = new { host_id = _hostId, application_version = _hostVersion, project = context },
            live_workspace = liveWorkspaceForPrompt,
            workspace_observation = liveWorkspace.HasValue
                ? (viewportDataUrl is not null
                    ? "A version-matched native workspace snapshot and its current viewport image are attached. Use the image for visible appearance and the structured object identities/geometry for exact targets and dimensions."
                    : "A version-matched structured native workspace snapshot is attached, but no viewport image is available. Do not claim to see screen details that are not in the snapshot.")
                : "No current version-matched native workspace snapshot is available. Do not claim to see or modify objects that are not present in the project summary.",
            viewport_image_available = viewportDataUrl is not null,
            confirmed_brief = _brief.ToDictionary(item => item.Key, item => item.Value),
            user_message = question
        });

        string requestedStoreyIntent = GetText("storey_intent").Trim().ToLowerInvariant();
        int storeyCount = TryGetStoreyCount(out int knownStoreyCount)
            ? knownStoreyCount
            : requestedStoreyIntent is "multi" or "upper_floors" ? 2 : 1;
        bool confirmedGridMode = GetText("floor_layout_mode").Trim().ToLowerInvariant() is
            "grid" or "grid_based" or "site_grid" or "grid_allocation";
        string activeSystemPrompt = SystemPrompt + Environment.NewLine + Environment.NewLine +
            HostOperationProfile(_hostId) + Environment.NewLine + Environment.NewLine +
            "LIVE WORKSPACE OPERATOR CONTRACT: Each user turn includes live_workspace when the active native host has published a version-matched snapshot; otherwise live_workspace is null. " +
            "Use its object IDs, types, dimensions/bounds, selection, active view and recent_changes as observations of what the user has drawn or edited manually. " +
            "When viewport_image_available is true, inspect the attached native viewport image for visible appearance, arrangement, annotations and screen context; use structured objects for exact IDs and dimensions, and do not infer hidden or occluded geometry from pixels. " +
            "When the user asks to modify existing work, first identify the exact observed objects and relationships; never redraw over them or invent missing geometry. " +
            "If the snapshot is absent, stale, truncated, or does not contain the required geometry, say what cannot be observed and request a fresh inspection rather than pretending to see the workspace. " +
            "A live snapshot is read-only evidence, not permission to modify. Native writes still require a validated host operation and explicit approval where destructive or consequential." +
            Environment.NewLine + NativeOperatorInstructions(_hostId);
        if (confirmedGridMode)
        {
            activeSystemPrompt += Environment.NewLine +
                "GRID-ALLOCATION EXECUTION CONTRACT: The host application deterministically expands the confirmed room_program and grid_room_allocations. " +
                "Return floor_plan as null in grid mode; do not repeat the room schedule as hundreds of generated room objects. " +
                "Do not invent rooms, alter room IDs, change axis coordinates, or emit additional properties. " +
                "Because door_count and window_count are confirmed, also provide opening_schedule in brief_updates with exactly those counts. " +
                "Use only confirmed room IDs and wall sides; place each opening wholly on its room wall, use millimetres, door sill 0, and proposed dimensions unless measured values were supplied. " +
                "Only return brief_updates for fields the user explicitly confirmed or opening_schedule derived as a clearly marked proposal.";
        }
        var messages = new List<object>
        {
            new { role = "system", content = activeSystemPrompt }
        };
        foreach (var item in _history.Skip(Math.Max(0, _history.Count - 10)))
            messages.Add(new { role = item.Role, content = item.Content });
        object userContent = userMessage;
        if (viewportDataUrl is not null)
        {
            // llama.cpp's OpenAI-compatible multimodal interface accepts a typed
            // image_url part with a base64 data URI when the Q8 vision projector is loaded.
            userContent = new object[]
            {
                new { type = "text", text = userMessage },
                new { type = "image_url", image_url = new { url = viewportDataUrl } }
            };
        }
        messages.Add(new { role = "user", content = userContent });

        int requestedRoomCount = 1;
        if (_brief.TryGetValue("room_program", out JsonElement currentRoomProgram) &&
            currentRoomProgram.ValueKind == JsonValueKind.Array &&
            currentRoomProgram.GetArrayLength() is >= 1 and <= 500)
            requestedRoomCount = currentRoomProgram.GetArrayLength();

        object xCoordinateSchema = new { type = "number", minimum = 0 };
        object yCoordinateSchema = new { type = "number", minimum = 0 };
        object roomWidthSchema = new { type = "number", minimum = 900 };
        object roomDepthSchema = new { type = "number", minimum = 900 };
        object envelopeWidthSchema = new { type = "number", minimum = 1500, maximum = 100000 };
        object envelopeDepthSchema = new { type = "number", minimum = 1500, maximum = 100000 };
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
        object gridRefSchema = new
        {
            type = "object",
            properties = new
            {
                x_start = new { type = "string", minLength = 1 },
                x_end = new { type = "string", minLength = 1 },
                y_start = new { type = "string", minLength = 1 },
                y_end = new { type = "string", minLength = 1 }
            },
            required = new[] { "x_start", "x_end", "y_start", "y_end" },
            additionalProperties = false
        };
        object nullableRectSchema = new
        {
            anyOf = new object[] { rectSchema, new { type = "null" } }
        };
        object nullableGridRefSchema = new
        {
            anyOf = new object[] { gridRefSchema, new { type = "null" } }
        };
        object gridAxisSchema = new
        {
            type = "object",
            properties = new
            {
                id = new { type = "string", minLength = 1 },
                coordinate_mm = new { type = "number", minimum = 0, maximum = 100000 }
            },
            required = new[] { "id", "coordinate_mm" },
            additionalProperties = false
        };
        object gridSchema = new
        {
            type = "object",
            properties = new
            {
                x_axes = new { type = "array", minItems = 2, items = gridAxisSchema },
                y_axes = new { type = "array", minItems = 2, items = gridAxisSchema }
            },
            required = new[] { "x_axes", "y_axes" },
            additionalProperties = false
        };
        var roomSchema = new
        {
            type = "object",
            properties = new
            {
                id = new { type = "string", minLength = 1 },
                name = new { type = "string", minLength = 1 },
                rect = nullableRectSchema,
                grid_ref = nullableGridRefSchema,
                dimension_status = new { type = "string", @enum = new[] { "proposed" } },
                space_type = new { type = "string", maxLength = 40 },
                adjacent_to = new { type = "array", uniqueItems = true, items = new { type = "string", minLength = 1, maxLength = 100 } },
                is_entry = new { type = "boolean" },
                target_area_m2 = new { type = "number", exclusiveMinimum = 0 },
                min_area_m2 = new { type = "number", exclusiveMinimum = 0 },
                max_area_m2 = new { type = "number", exclusiveMinimum = 0 }
            },
            required = new[] { "id", "name", "rect", "grid_ref", "dimension_status" },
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
                roof = new
                {
                    type = "object",
                    properties = new
                    {
                        type = new { @enum = new[] { "flat", "gable", "hip", "shed", "mansard" } },
                        pitch_degrees = new { type = "number", minimum = 0, maximum = 60 },
                        thickness_mm = new { type = "number", minimum = 50, maximum = 500 },
                        overhang_mm = new { type = "number", minimum = 0, maximum = 1500 },
                        ridge_direction = new { @enum = new[] { "x", "y" } }
                    },
                    required = new[] { "type" },
                    additionalProperties = false
                },
                openings = new
                {
                    type = "array", maxItems = 120,
                    items = new
                    {
                        type = "object",
                        properties = new
                        {
                            id = new { type = "string", minLength = 1, maxLength = 100 },
                            kind = new { @enum = new[] { "door", "window" } },
                            room_id = new { type = "string", minLength = 1, maxLength = 100 },
                            wall = new { @enum = new[] { "north", "south", "east", "west" } },
                            offset_mm = new { type = "number", minimum = 0 },
                            width_mm = new { type = "number", minimum = 300, maximum = 4000 },
                            height_mm = new { type = "number", minimum = 300, maximum = 10000 },
                            sill_height_mm = new { type = "number", minimum = 0, maximum = 10000 },
                            dimension_status = new { @enum = new[] { "proposed", "confirmed" } }
                        },
                        required = new[] { "id", "kind", "room_id", "wall", "offset_mm", "width_mm", "height_mm", "sill_height_mm" },
                        additionalProperties = false
                    }
                },
                grid = new { anyOf = new object[] { gridSchema, new { type = "null" } } },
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
                "wall_thickness_mm", "grid", "rooms", "roof"
            },
            additionalProperties = false
        };
        var multiStoreyFloorPlanSchema = new
        {
            type = "object",
            properties = new
            {
                schema_version = new { type = "string", @enum = new[] { "1.0.0" } },
                units = new { type = "string", @enum = new[] { "mm" } },
                envelope = new
                {
                    type = "object",
                    properties = new { width_mm = envelopeWidthSchema, depth_mm = envelopeDepthSchema },
                    required = new[] { "width_mm", "depth_mm" },
                    additionalProperties = false
                },
                wall_height_mm = new { type = "number", minimum = 1800, maximum = 15000 },
                wall_thickness_mm = new { type = "number", minimum = 50, maximum = 1000 },
                grid = new { anyOf = new object[] { gridSchema, new { type = "null" } } },
                openings = new
                {
                    type = "array", maxItems = 120,
                    items = new
                    {
                        type = "object",
                        properties = new
                        {
                            id = new { type = "string", minLength = 1, maxLength = 100 },
                            kind = new { @enum = new[] { "door", "window" } },
                            room_id = new { type = "string", minLength = 1, maxLength = 100 },
                            wall = new { @enum = new[] { "north", "south", "east", "west" } },
                            offset_mm = new { type = "number", minimum = 0 },
                            width_mm = new { type = "number", minimum = 300, maximum = 4000 },
                            height_mm = new { type = "number", minimum = 300, maximum = 10000 },
                            sill_height_mm = new { type = "number", minimum = 0, maximum = 10000 },
                            dimension_status = new { @enum = new[] { "proposed", "confirmed" } }
                        },
                        required = new[] { "id", "kind", "room_id", "wall", "offset_mm", "width_mm", "height_mm", "sill_height_mm" },
                        additionalProperties = false
                    }
                },
                rooms = new { type = "array", minItems = 1, maxItems = 500, items = roomSchema }
            },
            required = new[] { "schema_version", "units", "envelope", "wall_height_mm", "wall_thickness_mm", "rooms", "openings" },
            additionalProperties = false
        };
        var buildingSpecSchema = new
        {
            type = "object",
            properties = new
            {
                schema_version = new { type = "string", @enum = new[] { "1.0.0" } },
                units = new { type = "string", @enum = new[] { "mm" } },
                building_name = new { type = "string", minLength = 1, maxLength = 120 },
                roof = new
                {
                    type = "object",
                    properties = new
                    {
                        type = new { @enum = new[] { "flat", "gable", "hip", "shed", "mansard" } },
                        pitch_degrees = new { type = "number", minimum = 0, maximum = 60 },
                        thickness_mm = new { type = "number", minimum = 50, maximum = 500 },
                        overhang_mm = new { type = "number", minimum = 0, maximum = 1500 },
                        ridge_direction = new { @enum = new[] { "x", "y" } }
                    },
                    required = new[] { "type" },
                    additionalProperties = false
                },
                plot = new
                {
                    type = "object",
                    properties = new { width_mm = envelopeWidthSchema, depth_mm = envelopeDepthSchema },
                    required = new[] { "width_mm", "depth_mm" },
                    additionalProperties = false
                },
                levels = new
                {
                    type = "array", minItems = storeyCount, maxItems = storeyCount,
                    items = new
                    {
                        type = "object",
                        properties = new
                        {
                            level_id = new { type = "string", minLength = 1, maxLength = 80 },
                            level_name = new { type = "string", minLength = 1, maxLength = 100 },
                            floor_to_floor_height_mm = new { type = "number", minimum = 2000, maximum = 20000 },
                            clear_ceiling_height_mm = new { type = "number", minimum = 1800, maximum = 15000 },
                            slab_thickness_mm = new { type = "number", minimum = 0, maximum = 1500 },
                            ceiling_service_zone_mm = new { type = "number", minimum = 0, maximum = 3000 },
                            floor_plate = new
                            {
                                type = "object",
                                properties = new
                                {
                                    x_mm = new { type = "number", minimum = 0 },
                                    y_mm = new { type = "number", minimum = 0 },
                                    width_mm = envelopeWidthSchema,
                                    depth_mm = envelopeDepthSchema
                                },
                                required = new[] { "x_mm", "y_mm", "width_mm", "depth_mm" },
                                additionalProperties = false
                            },
                            floor_plan = multiStoreyFloorPlanSchema
                        },
                        required = new[] { "level_id", "level_name", "floor_to_floor_height_mm", "clear_ceiling_height_mm", "slab_thickness_mm", "floor_plate", "floor_plan" },
                        additionalProperties = false
                    }
                },
                staircases = new
                {
                    type = "array", minItems = storeyCount - 1, maxItems = storeyCount - 1,
                    items = new
                    {
                        type = "object",
                        properties = new
                        {
                            type = new { @enum = new[] { "straight", "dog_leg", "half_turn" } },
                            source_level_id = new { type = "string", minLength = 1 },
                            upper_level_id = new { type = "string", minLength = 1 },
                            clear_width_mm = new { type = "number", minimum = 800, maximum = 3000 },
                            tread_depth_mm = new { type = "number", minimum = 230, maximum = 400 },
                            landing_depth_mm = new { type = "number", minimum = 800, maximum = 5000 },
                            stairwell_rect = new
                            {
                                type = "object",
                                properties = new
                                {
                                    x_mm = new { type = "number", minimum = 0 },
                                    y_mm = new { type = "number", minimum = 0 },
                                    width_mm = new { type = "number", minimum = 1500, maximum = 15000 },
                                    depth_mm = new { type = "number", minimum = 1500, maximum = 20000 }
                                },
                                required = new[] { "x_mm", "y_mm", "width_mm", "depth_mm" },
                                additionalProperties = false
                            }
                        },
                        required = new[] { "type", "source_level_id", "upper_level_id", "clear_width_mm", "tread_depth_mm", "landing_depth_mm", "stairwell_rect" },
                        additionalProperties = false
                    }
                },
                voids = new
                {
                    type = "array", maxItems = 50,
                    items = new
                    {
                        type = "object",
                        properties = new
                        {
                            id = new { type = "string", minLength = 1 },
                            source_level_id = new { type = "string", minLength = 1 },
                            upper_level_id = new { type = "string", minLength = 1 },
                            rect = new
                            {
                                type = "object",
                                properties = new
                                {
                                    x_mm = new { type = "number", minimum = 0 },
                                    y_mm = new { type = "number", minimum = 0 },
                                    width_mm = new { type = "number", minimum = 1 },
                                    depth_mm = new { type = "number", minimum = 1 }
                                },
                                required = new[] { "x_mm", "y_mm", "width_mm", "depth_mm" },
                                additionalProperties = false
                            }
                        },
                        required = new[] { "id", "source_level_id", "upper_level_id", "rect" },
                        additionalProperties = false
                    }
                }
            },
            required = new[] { "schema_version", "units", "building_name", "plot", "levels", "staircases", "voids", "roof" },
            additionalProperties = false
        };
        string[] operatorTools = OperatorToolsForHost(_hostId, liveWorkspace);
        int maxOperatorActions = string.Equals(_hostId, "freecad", StringComparison.OrdinalIgnoreCase) ? 20 : 40;
        var operatorPlanSchema = new
        {
            type = "object",
            properties = new
            {
                goal = new { type = "string", minLength = 1, maxLength = 500 },
                actions = new
                {
                    type = "array", minItems = 1, maxItems = maxOperatorActions,
                    items = new
                    {
                        type = "object",
                        properties = new
                        {
                            tool = new { type = "string", @enum = operatorTools },
                            arguments_json = new { type = "string", minLength = 2, maxLength = 4000 },
                            purpose = new { type = "string", minLength = 1, maxLength = 300 }
                        },
                        required = new[] { "tool", "arguments_json", "purpose" },
                        additionalProperties = false
                    }
                }
            },
            required = new[] { "goal", "actions" },
            additionalProperties = false
        };
        var floorPlanSchema = new
        {
            type = "object",
            properties = new
            {
                message = new { type = "string", minLength = 1 },
                brief_updates = BuildBriefUpdatesSchema(),
                floor_plan = new
                {
                    anyOf = new object[]
                    {
                        floorPlanObjectSchema,
                        new { type = "null" }
                    }
                },
                building_spec = new
                {
                    anyOf = new object[]
                    {
                        buildingSpecSchema,
                        new { type = "null" }
                    }
                },
                operator_plan = new
                {
                    anyOf = new object[]
                    {
                        operatorPlanSchema,
                        new { type = "null" }
                    }
                }
            },
            required = new[] { "message", "brief_updates", "floor_plan", "building_spec", "operator_plan" },
            additionalProperties = false
        };
        var payload = JsonSerializer.Serialize(new
        {
            model = Model,
            messages,
            temperature = 0.1,
            max_tokens = storeyCount > 1 ? 8192 : 2600,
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

        if (root.TryGetProperty("operator_plan", out JsonElement proposedOperatorPlan) &&
            proposedOperatorPlan.ValueKind == JsonValueKind.Object)
        {
            string approvedPlan = ValidateAndWrapOperatorPlan(proposedOperatorPlan, liveWorkspace);
            _history.Add(("user", userMessage));
            _history.Add(("assistant", raw));
            TrimHistory();
            string operatorPlanSummary = SummariseOperatorPlan(proposedOperatorPlan);
            return new AgentTurn(message, null, operatorPlanSummary, approvedPlan);
        }

        string requiredClarification = "";
        if (root.TryGetProperty("brief_updates", out JsonElement updates) && updates.ValueKind == JsonValueKind.Object)
        {
            if (updates.TryGetProperty("required_clarification", out JsonElement clarification))
            {
                requiredClarification = clarification.ValueKind switch
                {
                    JsonValueKind.String => clarification.GetString() ?? "",
                    JsonValueKind.Array => string.Join("; ", clarification.EnumerateArray()
                        .Where(item => item.ValueKind == JsonValueKind.String)
                        .Select(item => item.GetString())),
                    _ => ""
                };
            }
            foreach (JsonProperty property in updates.EnumerateObject())
                if (AllowedBriefFields.Contains(property.Name))
                    _brief[property.Name] = property.Value.Clone();
        }

        foreach (var item in explicitDimensions)
            _brief[item.Key] = item.Value;

        _history.Add(("user", userMessage));
        _history.Add(("assistant", raw));
        TrimHistory();

        if (!string.IsNullOrWhiteSpace(requiredClarification))
        {
            return new AgentTurn(
                message + Environment.NewLine + Environment.NewLine +
                "Before I prepare the drawing, I need this clarification: " + requiredClarification,
                null,
                "");
        }

        EnsureRoomProgramFromStructuredBrief();
        string? missingQuestion = NextRequiredQuestion();
        if (missingQuestion != null)
            return new AgentTurn(message + Environment.NewLine + missingQuestion, null, "");

        if (storeyCount > 1)
        {
            if (!root.TryGetProperty("building_spec", out JsonElement buildingSpec) ||
                buildingSpec.ValueKind != JsonValueKind.Object)
                return new AgentTurn(message + Environment.NewLine +
                    "The multi-storey proposal did not contain a separate plan for every confirmed level. No native objects were created. Please review the per-level room schedules.",
                    null, "");
            ValidateBuildingSpec(buildingSpec);
            string buildingJson = buildingSpec.GetRawText();
            string buildingSummary = SummariseBuildingSpec(buildingSpec);
            return new AgentTurn(
                message + Environment.NewLine +
                "This is a coordinated multi-level plan package. Stair locations are included in the proposal, but the active host must confirm its native staircase operation in the execution receipt.",
                buildingJson,
                buildingSummary);
        }

        if (confirmedGridMode)
        {
            // Do not make a small local model regenerate a potentially 500-room
            // schedule. The confirmed brief, stable room IDs and floor-local
            // grid rectangles are deterministic source data; expand them here.
            string gridPlanJson = BuildConfirmedGridFloorPlanFromBrief();
            string gridSolverOutput = RunPlanScriptBridge(gridPlanJson);
            using JsonDocument gridDocument = JsonDocument.Parse(gridSolverOutput);
            ValidateFloorPlan(gridDocument.RootElement);
            string gridSummary = SummariseFloorPlan(gridDocument.RootElement);
            return new AgentTurn(message, gridSolverOutput, gridSummary);
        }

        if (!root.TryGetProperty("floor_plan", out JsonElement floorPlan) || floorPlan.ValueKind != JsonValueKind.Object)
            return new AgentTurn(message, null, "");

        string normalised = NormalizeGridRoomCoordinates(floorPlan);
        string solverOutput = RunPlanScriptBridge(normalised);
        using JsonDocument normalisedDocument = JsonDocument.Parse(solverOutput);
        ValidateFloorPlan(normalisedDocument.RootElement);
        string summary = SummariseFloorPlan(normalisedDocument.RootElement);
        return new AgentTurn(message, solverOutput, summary);
    }


    private static string[] OperatorToolsForHost(string hostId, JsonElement? workspace)
    {
        switch (hostId.ToLowerInvariant())
        {
            case "autocad":
                return new[]
                {
                    "autocad.create_3d_wall_shell",
                    "autocad.create_line", "autocad.create_polyline", "autocad.create_circle",
                    "autocad.create_text", "autocad.create_box_solid", "autocad.create_sphere",
                    "autocad.create_torus", "autocad.create_wedge", "autocad.move_entity", "autocad.copy_entity",
                    "autocad.rotate_entity", "autocad.insert_block_reference",
                    "autocad.erase_entity", "autocad.set_entity_layer", "autocad.set_standard_view"
                };
            case "revit":
                return new[]
                {
                    "revit.create_wall", "revit.create_floor", "revit.create_ceiling", "revit.create_roof", "revit.create_stair", "revit.create_room",
                    "revit.create_beam", "revit.create_column", "revit.create_level", "revit.create_grid",
                    "revit.move_element", "revit.copy_element", "revit.delete_element",
                    "revit.set_parameter", "revit.place_door", "revit.place_window"
                };
            case "bimcraft":
            case "freecad":
            {
                string prefix = hostId.Equals("freecad", StringComparison.OrdinalIgnoreCase) ? "freecad." : "bimcraft.";
                string unavailable = prefix + "__no_live_commands__";
                if (!workspace.HasValue ||
                    !workspace.Value.TryGetProperty("native_catalogue", out JsonElement nativeCatalogue) ||
                    !nativeCatalogue.TryGetProperty("commands", out JsonElement commands))
                    return new[] { unavailable };
                var discovered = new HashSet<string>(StringComparer.Ordinal);
                CollectNativeToolIds(commands, prefix, discovered);
                return discovered.Count == 0
                    ? new[] { unavailable }
                    : discovered.OrderBy(value => value, StringComparer.Ordinal).Take(256).ToArray();
            }
            default:
                return Array.Empty<string>();
        }
    }

    private static void CollectNativeToolIds(JsonElement value, string prefix, HashSet<string> discovered)
    {
        if (value.ValueKind == JsonValueKind.Object)
        {
            if (value.TryGetProperty("id", out JsonElement id) && id.ValueKind == JsonValueKind.String)
            {
                bool described = value.TryGetProperty("parameters", out _) ||
                                 value.TryGetProperty("params", out _) ||
                                 value.TryGetProperty("params_doc", out _);
                bool undoable = value.TryGetProperty("undoable", out JsonElement undo) &&
                                undo.ValueKind == JsonValueKind.True;
                bool editable = value.TryGetProperty("registration_kind", out JsonElement kind) &&
                                kind.ValueKind == JsonValueKind.String &&
                                string.Equals(kind.GetString(), "edit", StringComparison.OrdinalIgnoreCase);
                string commandId = id.GetString() ?? "";
                if (described && undoable && editable &&
                    Regex.IsMatch(commandId, @"^[a-zA-Z][a-zA-Z0-9_.-]{0,100}$"))
                    discovered.Add(prefix + commandId);
            }
            foreach (JsonProperty property in value.EnumerateObject())
                CollectNativeToolIds(property.Value, prefix, discovered);
        }
        else if (value.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement item in value.EnumerateArray())
                CollectNativeToolIds(item, prefix, discovered);
        }
    }

    private static string NativeOperatorInstructions(string hostId)
    {
        return hostId.ToLowerInvariant() switch
        {
            "autocad" => @"
EXISTING-DRAWING OPERATOR MODE (AutoCAD):
When the user asks to edit, add, move, label or remove geometry in the open DWG, return operator_plan and skip the architectural brief interview. You have the observed ModelSpace objects, handles, layers, extents, WCS coordinates, units, active view and selection. Refer to existing objects only by their exact observed hexadecimal handle. Never invent a handle.
Allowed typed actions only:
- autocad.create_3d_wall_shell: {""floor_plan"":{""schema_version"":""1.0.0"",""units"":""mm"",""envelope"":{""width_mm"":number,""depth_mm"":number},""wall_height_mm"":number,""wall_thickness_mm"":number,""rooms"":[...],""openings"":[...]}, ""base_elevation_mm"":number, ""slab_thickness_mm"":number}. Creates native 3D floor slab and wall solids, subtracting door/window openings using each opening's width, height and sill height. Requires positive opening heights. This is a 3D shell only; it does not create roof, stairs, elevations, furniture or MEP.
- autocad.create_line arguments_json: {""start"":[x,y,z],""end"":[x,y,z],""layer"":""existing-or-new-layer""}
- autocad.create_polyline: {""points"":[[x,y,z],...],""closed"":true-or-false,""layer"":""name""}
- autocad.create_circle: {""center"":[x,y,z],""radius"":number,""layer"":""name""}
- autocad.create_box_solid: {""origin"":[x,y,z],""length_x"":number,""length_y"":number,""height"":number,""layer"":""name""}. Creates one axis-aligned editable Solid3d massing primitive in current DWG drawing units; this is not a semantic wall, floor or complete building component.
- autocad.create_sphere: {""center"":[x,y,z],""radius"":number,""layer"":""name""}. Creates a native editable Solid3d sphere.
- autocad.create_torus: {""center"":[x,y,z],""major_radius"":number,""minor_radius"":number,""layer"":""name""}. Creates a native editable Solid3d torus; minor_radius must be smaller than major_radius.
- autocad.create_wedge: {""origin"":[x,y,z],""length_x"":number,""length_y"":number,""height"":number,""layer"":""name""}. Creates a native editable Solid3d wedge.
- autocad.create_text: {""text"":""label"",""position"":[x,y,z],""height"":number,""layer"":""name""}
- autocad.move_entity: {""handle"":""observed-handle"",""displacement"":[dx,dy,dz]}
- autocad.copy_entity: {""handle"":""observed-handle"",""displacement"":[dx,dy,dz]}
- autocad.rotate_entity: {""handle"":""observed-handle"",""angle_degrees"":number,""pivot"":[x,y,z]}
- autocad.insert_block_reference: {""block_name"":""exact name in native_catalogue.block_definitions"",""position"":[x,y,z],""scale"":[sx,sy,sz],""rotation_degrees"":number,""layer"":""name""}
- autocad.erase_entity: {""handle"":""observed-handle""}
- autocad.set_entity_layer: {""handle"":""observed-handle"",""layer"":""name""}
- autocad.set_standard_view: {""view_name"":""top|bottom|front|back|left|right|isometric"",""target"":[x,y,z],""view_height"":number}. Changes the active model-space camera to a standard orthographic view centred on the supplied WCS target; view_height is in the active drawing's units.
Block insertion is permitted only for an existing non-xref block definition listed in the live native catalogue. Never invent or import a block. Use the active drawing's units and WCS; do not assume millimetres if the snapshot says otherwise. For create_line/polyline/circle/text, layer creation is permitted. Use only geometry and dimensions that can be derived from the observed drawing or explicitly provided by the user. When placement is ambiguous, return operator_plan=null and ask one precise question. Never call a model-space polyline a semantic BIM wall or room.",
            "revit" => @"
EXISTING-PROJECT OPERATOR MODE (Revit):
For direct edits to the open RVT project, return operator_plan and do not initiate a new-building brief. Use stable Revit UniqueIds and exact type/level IDs from live_workspace.native_catalogue. Lengths in action arguments are millimetres and the native executor converts them to Revit internal units.
Allowed typed actions only:
- revit.create_wall: {""start_mm"":[x,y],""end_mm"":[x,y],""height_mm"":number,""level_unique_id"":""observed-level-UniqueId"",""wall_type_unique_id"":""observed-WallType-UniqueId""}
- revit.create_floor: {""boundary_mm"":[[x,y],...],""level_unique_id"":""observed-level-UniqueId"",""floor_type_unique_id"":""observed-floor-type-UniqueId""}. Creates a native Revit Floor on the selected level, using a closed polygon boundary in millimetres.
- revit.create_ceiling: {""boundary_mm"":[[x,y],...],""level_unique_id"":""observed-level-UniqueId"",""ceiling_type_unique_id"":""observed-CeilingType-UniqueId"",""offset_mm"":number}. Creates a native Revit Ceiling from a closed horizontal boundary.
- revit.create_roof: {""boundary_mm"":[[x,y],...],""level_unique_id"":""observed-level-UniqueId"",""roof_type_unique_id"":""observed-RoofType-UniqueId"",""slope_degrees"":number,""slope_edge_indices"":[0,2]}. Creates a native Revit FootPrintRoof on the selected level. Boundary vertices are ordered and closed automatically; slope_edge_indices are zero-based indexes into the ordered boundary edges. The Revit RoofType and Level must come from the live catalogue.
- revit.create_room: {""level_unique_id"":""observed-level-UniqueId"",""location_mm"":[x,y],""name"":""room name"",""number"":""room number""}. Places a semantic native Room only when the point is enclosed by room-bounding elements.
- revit.create_beam: {""start_mm"":[x,y],""end_mm"":[x,y],""level_unique_id"":""observed-level-UniqueId"",""family_symbol_unique_id"":""observed-StructuralFraming-symbol-UniqueId""}. Creates a native Structural Framing FamilyInstance from a loaded live type.
- revit.create_column: {""location_mm"":[x,y],""level_unique_id"":""observed-base-level-UniqueId"",""top_level_unique_id"":""observed-top-level-UniqueId"",""family_symbol_unique_id"":""observed-StructuralColumns-symbol-UniqueId""}. Creates a native level-constrained structural column from a loaded live type.
- revit.create_stair: {""base_level_unique_id"":""observed-base-Level-UniqueId"",""top_level_unique_id"":""observed-top-Level-UniqueId"",""stair_type_unique_id"":""observed-StairsType-UniqueId"",""path_start_mm"":[x,y],""path_end_mm"":[x,y],""run_width_mm"":number,""desired_risers"":integer}. Creates one native straight StairsRun in a StairsEditScope. Use live stair_types minimum_tread_depth_mm and maximum_riser_height_mm; path length must equal (desired_risers - 1) × minimum_tread_depth_mm. This first stair action is a straight flight only; it does not create a dog-leg/open-well turn, landing, railing or slab opening.
- revit.create_level: {""name"":""new level name"",""elevation_mm"":number}
- revit.create_grid: {""name"":""new grid name"",""start_mm"":[x,y],""end_mm"":[x,y]}
- revit.move_element: {""unique_id"":""observed-UniqueId"",""displacement_mm"":[dx,dy,dz]}
- revit.copy_element: {""unique_id"":""observed-UniqueId"",""displacement_mm"":[dx,dy,dz]}
- revit.delete_element: {""unique_id"":""observed-UniqueId""}
- revit.set_parameter: {""unique_id"":""observed-UniqueId"",""parameter_name"":""exact unique instance parameter name"",""value_text"":""typed value with Revit units where required""}
- revit.place_door: {""family_symbol_unique_id"":""observed-door-symbol-UniqueId"",""host_wall_unique_id"":""observed-wall-UniqueId"",""offset_mm"":number}
- revit.place_window: {""family_symbol_unique_id"":""observed-window-symbol-UniqueId"",""host_wall_unique_id"":""observed-wall-UniqueId"",""offset_mm"":number,""sill_height_mm"":number}
Doors and windows must use an actual loaded matching FamilySymbol and an observed native Wall host. Do not substitute generic geometry for missing families; ask the user to load a compatible family if none is available. Never infer unobserved levels, symbols or host walls. Deletion is destructive and must be shown separately in the approval summary. No arbitrary Revit API source code or macros.",
            "freecad" => @"
EXISTING-PROJECT OPERATOR MODE (FreeCAD / NextCAD):
Use the current FreeCAD native document snapshot and native_catalogue.commands list. For direct edits to the open model, return operator_plan and skip the new-building interview. Each tool ID must be exactly freecad.<id> from the live registry. Use only the documented arguments and stable object names in the observation. FreeCAD executes the approved plan through its typed native dispatcher as one undo transaction; on failure it aborts the transaction. Do not output Python, macros, console commands, arbitrary scripts or guessed tool IDs. The workbench re-inspects and republishes the project afterward. If a target, required workbench or parameter is not present, ask one precise question and make no changes.",
            "bimcraft" => @"
EXISTING-PROJECT OPERATOR MODE (BIMCraft):
Use the current live desktop_context, inspect_model objects and native_catalogue.commands as the source of truth. Return operator_plan only when a stable open document and the command catalogue are present. Each tool must be exactly bimcraft.<id> from that catalogue; the native command ID and parameter descriptor are authoritative. Only use registered edit commands that are undoable. arguments_json must contain only documented parameters and the correct JSON types. No arbitrary scripts, code, terminal commands or Revit/AutoCAD/FreeCAD API calls. BIMCraft will preview the operation with its native MCP dry-run and execute the approved actions as one atomic batch, then inspect the model again. If the required command, element identity, parameter or placement is not advertised by the live BIMCraft project, ask one clear question and make no changes.",
            _ => @"
The shared operator panel does not expose a write API for this host. Continue using the host's own typed tools and do not invent operations."
        };
    }

    private string ValidateAndWrapOperatorPlan(JsonElement plan, JsonElement? liveWorkspace)
    {
        int maxOperatorActions = string.Equals(_hostId, "freecad", StringComparison.OrdinalIgnoreCase) ? 20 : 40;
        if (!liveWorkspace.HasValue || liveWorkspace.Value.ValueKind != JsonValueKind.Object)
            throw new InvalidOperationException("NextAI cannot approve an edit because no live native workspace snapshot is available.");
        JsonElement workspace = liveWorkspace.Value;
        if (!workspace.TryGetProperty("observation_is_live", out JsonElement observed) ||
            observed.ValueKind != JsonValueKind.True)
            throw new InvalidOperationException("The native workspace observation is not marked live; refresh the host observer before editing.");
        if (!workspace.TryGetProperty("host_id", out JsonElement hostNode) ||
            !string.Equals(hostNode.GetString(), _hostId, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("The observed workspace belongs to a different host.");
        if (!workspace.TryGetProperty("application_version", out JsonElement versionNode) ||
            !string.Equals(versionNode.GetString(), _hostVersion, StringComparison.Ordinal))
            throw new InvalidOperationException("The observed workspace version does not match the active application.");
        if (!workspace.TryGetProperty("document", out JsonElement documentNode) ||
            documentNode.ValueKind != JsonValueKind.Object ||
            !documentNode.TryGetProperty("id", out JsonElement documentIdNode) ||
            string.IsNullOrWhiteSpace(documentIdNode.GetString()) ||
            (string.Equals(_hostId, "freecad", StringComparison.OrdinalIgnoreCase) &&
             string.Equals(documentIdNode.GetString(), "no-open-document", StringComparison.OrdinalIgnoreCase)))
            throw new InvalidOperationException("Open a native project before asking NextAI to edit it; no active document identity is available.");
        if (!plan.TryGetProperty("actions", out JsonElement actions) ||
            actions.ValueKind != JsonValueKind.Array || actions.GetArrayLength() < 1 ||
            actions.GetArrayLength() > maxOperatorActions)
            throw new InvalidOperationException("The " + _hostId + " native operator plan exceeds its supported per-transaction action limit of " + maxOperatorActions + ".");

        var tools = new HashSet<string>(OperatorToolsForHost(_hostId, liveWorkspace), StringComparer.Ordinal);
        var observedIds = new HashSet<string>(StringComparer.Ordinal);
        if (workspace.TryGetProperty("objects", out JsonElement objects) && objects.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement item in objects.EnumerateArray())
                if (item.ValueKind == JsonValueKind.Object &&
                    item.TryGetProperty("id", out JsonElement id) &&
                    id.ValueKind == JsonValueKind.String)
                    observedIds.Add(id.GetString() ?? "");
        }
        var summaries = new List<object>();
        foreach (JsonElement action in actions.EnumerateArray())
        {
            if (action.ValueKind != JsonValueKind.Object ||
                !action.TryGetProperty("tool", out JsonElement toolNode) ||
                toolNode.ValueKind != JsonValueKind.String ||
                !tools.Contains(toolNode.GetString() ?? ""))
                throw new InvalidOperationException("The plan contains a tool that is not allowed for the active native host.");
            if (!action.TryGetProperty("arguments_json", out JsonElement argsNode) ||
                argsNode.ValueKind != JsonValueKind.String)
                throw new InvalidOperationException("Each native action must contain an arguments_json object string.");
            using JsonDocument argsDocument = JsonDocument.Parse(argsNode.GetString() ?? "");
            JsonElement args = argsDocument.RootElement;
            if (args.ValueKind != JsonValueKind.Object)
                throw new InvalidOperationException("Native action arguments must be a JSON object.");
            string tool = toolNode.GetString()!;
            ValidateOperatorAction(tool, args, observedIds, workspace);
            summaries.Add(new { tool, purpose = action.GetProperty("purpose").GetString() ?? "" });
        }
        string goal = plan.TryGetProperty("goal", out JsonElement goalNode) ? goalNode.GetString() ?? "" : "";
        var wrapped = new
        {
            schema_version = "nextai-native-operator-plan/1.0",
            host_id = _hostId,
            application_version = _hostVersion,
            document_id = documentIdNode.GetString(),
            workspace_sequence = workspace.TryGetProperty("sequence", out JsonElement sequence) ? sequence.GetInt32() : 0,
            revision_hash = workspace.TryGetProperty("revision_hash", out JsonElement hash) ? hash.GetString() : null,
            model_revision_hash = workspace.TryGetProperty("model_revision_hash", out JsonElement modelHash) ? modelHash.GetString() : null,
            goal,
            actions = actions.EnumerateArray().Select(action => new
            {
                tool = action.GetProperty("tool").GetString(),
                purpose = action.GetProperty("purpose").GetString(),
                arguments = JsonDocument.Parse(action.GetProperty("arguments_json").GetString() ?? "{}").RootElement.Clone()
            }).ToArray()
        };
        return JsonSerializer.Serialize(wrapped);
    }

    private void ValidateOperatorAction(
        string tool,
        JsonElement args,
        HashSet<string> observedIds,
        JsonElement workspace)
    {
        static void NeedString(JsonElement value, string name)
        {
            if (!value.TryGetProperty(name, out JsonElement field) ||
                field.ValueKind != JsonValueKind.String || string.IsNullOrWhiteSpace(field.GetString()))
                throw new InvalidOperationException("Native action requires a non-empty " + name + ".");
        }
        static double NeedNumber(JsonElement value, string name, double min, double max)
        {
            if (!value.TryGetProperty(name, out JsonElement field) || field.ValueKind != JsonValueKind.Number)
                throw new InvalidOperationException("Native action requires numeric " + name + ".");
            double number = field.GetDouble();
            if ((double.IsNaN(number) || double.IsInfinity(number)) || number < min || number > max)
                throw new InvalidOperationException("Native action " + name + " is outside its safe range.");
            return number;
        }
        static void NeedPoint(JsonElement value, string name, int dimensions)
        {
            if (!value.TryGetProperty(name, out JsonElement point) ||
                point.ValueKind != JsonValueKind.Array || point.GetArrayLength() != dimensions)
                throw new InvalidOperationException("Native action requires " + name + " with " + dimensions + " coordinates.");
            foreach (JsonElement coordinate in point.EnumerateArray())
                if (coordinate.ValueKind != JsonValueKind.Number || (double.IsNaN(coordinate.GetDouble()) || double.IsInfinity(coordinate.GetDouble())) ||
                    Math.Abs(coordinate.GetDouble()) > 1_000_000_000)
                    throw new InvalidOperationException("Native action contains an invalid coordinate in " + name + ".");
        }
        void NeedObservedTarget(string key)
        {
            NeedString(args, key);
            string id = args.GetProperty(key).GetString()!;
            if (!observedIds.Contains(id))
                throw new InvalidOperationException("The requested native target is not present in the latest observed document: " + id);
        }

        if (tool == "autocad.create_3d_wall_shell")
        {
            if (!args.TryGetProperty("floor_plan", out JsonElement floorPlan) || floorPlan.ValueKind != JsonValueKind.Object)
                throw new InvalidOperationException("The AutoCAD 3D shell requires a floor_plan object.");
            if (args.TryGetProperty("base_elevation_mm", out JsonElement baseElevation) &&
                (baseElevation.ValueKind != JsonValueKind.Number || double.IsNaN(baseElevation.GetDouble()) ||
                 double.IsInfinity(baseElevation.GetDouble()) || Math.Abs(baseElevation.GetDouble()) > 100_000))
                throw new InvalidOperationException("The AutoCAD 3D shell base elevation must be finite and within ±100,000 mm.");
            if (args.TryGetProperty("slab_thickness_mm", out JsonElement slabThickness) &&
                (slabThickness.ValueKind != JsonValueKind.Number || double.IsNaN(slabThickness.GetDouble()) ||
                 double.IsInfinity(slabThickness.GetDouble()) || slabThickness.GetDouble() < 75 || slabThickness.GetDouble() > 600))
                throw new InvalidOperationException("The AutoCAD 3D shell slab thickness must be between 75 and 600 mm.");
            if (!floorPlan.TryGetProperty("schema_version", out JsonElement floorSchema) ||
                floorSchema.GetString() != "1.0.0" ||
                !floorPlan.TryGetProperty("units", out JsonElement floorUnits) ||
                floorUnits.GetString() != "mm" ||
                !floorPlan.TryGetProperty("envelope", out JsonElement envelope) ||
                envelope.ValueKind != JsonValueKind.Object ||
                !floorPlan.TryGetProperty("rooms", out JsonElement rooms) ||
                rooms.ValueKind != JsonValueKind.Array || rooms.GetArrayLength() == 0)
                throw new InvalidOperationException("The AutoCAD 3D shell requires a v1.0.0 millimetre floor plan with an envelope and rooms.");
            double wallHeight = floorPlan.TryGetProperty("wall_height_mm", out JsonElement wallHeightNode) &&
                wallHeightNode.ValueKind == JsonValueKind.Number ? wallHeightNode.GetDouble() : 3000;
            if (double.IsNaN(wallHeight) || double.IsInfinity(wallHeight) || wallHeight < 2000 || wallHeight > 10000)
                throw new InvalidOperationException("The AutoCAD 3D shell wall height must be between 2,000 and 10,000 mm.");
            if (floorPlan.TryGetProperty("openings", out JsonElement openings))
            {
                if (openings.ValueKind != JsonValueKind.Array)
                    throw new InvalidOperationException("The AutoCAD 3D shell opening schedule must be an array.");
                foreach (JsonElement opening in openings.EnumerateArray())
                {
                    if (!opening.TryGetProperty("height_mm", out JsonElement heightNode) ||
                        heightNode.ValueKind != JsonValueKind.Number ||
                        double.IsNaN(heightNode.GetDouble()) || double.IsInfinity(heightNode.GetDouble()) ||
                        heightNode.GetDouble() <= 0)
                        throw new InvalidOperationException("The AutoCAD 3D shell requires a positive height for every door and window.");
                    double sillHeight = opening.TryGetProperty("sill_height_mm", out JsonElement sillNode) &&
                        sillNode.ValueKind == JsonValueKind.Number ? sillNode.GetDouble() : 0;
                    if (double.IsNaN(sillHeight) || double.IsInfinity(sillHeight) || sillHeight < 0 ||
                        sillHeight + heightNode.GetDouble() > wallHeight + 0.5)
                        throw new InvalidOperationException("An AutoCAD door/window opening has invalid sill or height dimensions above the wall head.");
                }
            }
        }
        else if (tool == "autocad.create_line")
        {
            NeedPoint(args, "start", 3); NeedPoint(args, "end", 3); NeedString(args, "layer");
        }
        else if (tool == "autocad.create_polyline")
        {
            if (!args.TryGetProperty("points", out JsonElement points) || points.ValueKind != JsonValueKind.Array ||
                points.GetArrayLength() is < 2 or > 500)
                throw new InvalidOperationException("AutoCAD polyline requires between two and 500 WCS points.");
            foreach (JsonElement point in points.EnumerateArray())
            {
                if (point.ValueKind != JsonValueKind.Array || point.GetArrayLength() != 3)
                    throw new InvalidOperationException("Every AutoCAD polyline vertex must contain x, y and z.");
                foreach (JsonElement coordinate in point.EnumerateArray())
                    if (coordinate.ValueKind != JsonValueKind.Number ||
                        double.IsNaN(coordinate.GetDouble()) || double.IsInfinity(coordinate.GetDouble()))
                        throw new InvalidOperationException("AutoCAD polyline contains a non-finite coordinate.");
            }
            NeedString(args, "layer");
            if (!args.TryGetProperty("closed", out JsonElement closed) ||
                closed.ValueKind is not (JsonValueKind.True or JsonValueKind.False))
                throw new InvalidOperationException("AutoCAD polyline must explicitly state whether it is closed.");
        }
        else if (tool == "autocad.create_circle")
        {
            NeedPoint(args, "center", 3); NeedNumber(args, "radius", 0.000001, 1_000_000_000); NeedString(args, "layer");
        }
        else if (tool == "autocad.create_box_solid")
        {
            NeedPoint(args, "origin", 3);
            NeedNumber(args, "length_x", 0.001, 1_000_000);
            NeedNumber(args, "length_y", 0.001, 1_000_000);
            NeedNumber(args, "height", 0.001, 1_000_000);
            NeedString(args, "layer");
        }
        else if (tool == "autocad.create_text")
        {
            NeedString(args, "text"); NeedPoint(args, "position", 3); NeedNumber(args, "height", 0.000001, 1_000_000); NeedString(args, "layer");
        }
        else if (tool == "autocad.create_sphere")
        {
            NeedPoint(args, "center", 3); NeedNumber(args, "radius", 0.001, 1_000_000); NeedString(args, "layer");
        }
        else if (tool == "autocad.create_torus")
        {
            NeedPoint(args, "center", 3);
            double majorRadius = NeedNumber(args, "major_radius", 0.001, 1_000_000);
            double minorRadius = NeedNumber(args, "minor_radius", 0.001, 1_000_000);
            if (minorRadius >= majorRadius)
                throw new InvalidOperationException("AutoCAD torus minor_radius must be smaller than major_radius.");
            NeedString(args, "layer");
        }
        else if (tool == "autocad.create_wedge")
        {
            NeedPoint(args, "origin", 3);
            NeedNumber(args, "length_x", 0.001, 1_000_000);
            NeedNumber(args, "length_y", 0.001, 1_000_000);
            NeedNumber(args, "height", 0.001, 1_000_000);
            NeedString(args, "layer");
        }
        else if (tool == "autocad.move_entity")
        {
            NeedObservedTarget("handle"); NeedPoint(args, "displacement", 3);
        }
        else if (tool == "autocad.copy_entity")
        {
            NeedObservedTarget("handle"); NeedPoint(args, "displacement", 3);
        }
        else if (tool == "autocad.rotate_entity")
        {
            NeedObservedTarget("handle"); NeedNumber(args, "angle_degrees", -360000, 360000); NeedPoint(args, "pivot", 3);
        }
        else if (tool == "autocad.insert_block_reference")
        {
            NeedString(args, "block_name"); NeedPoint(args, "position", 3);
            NeedPoint(args, "scale", 3); NeedNumber(args, "rotation_degrees", -360000, 360000); NeedString(args, "layer");
            ValidateAutoCADBlockReference(workspace, args.GetProperty("block_name").GetString()!);
            foreach (JsonElement value in args.GetProperty("scale").EnumerateArray())
                if (value.GetDouble() <= 0) throw new InvalidOperationException("AutoCAD block scale factors must be positive.");
        }
        else if (tool == "autocad.erase_entity")
        {
            NeedObservedTarget("handle");
        }
        else if (tool == "autocad.set_entity_layer")
        {
            NeedObservedTarget("handle"); NeedString(args, "layer");
        }
        else if (tool == "autocad.set_standard_view")
        {
            NeedString(args, "view_name");
            string viewName = args.GetProperty("view_name").GetString()!.Trim().ToLowerInvariant();
            if (viewName is not ("top" or "bottom" or "front" or "back" or "left" or "right" or "isometric"))
                throw new InvalidOperationException("AutoCAD standard view must be top, bottom, front, back, left, right or isometric.");
            NeedPoint(args, "target", 3);
            NeedNumber(args, "view_height", 0.001, 1_000_000_000);
        }
        else if (tool == "revit.move_element")
        {
            NeedObservedTarget("unique_id"); NeedPoint(args, "displacement_mm", 3);
        }
        else if (tool == "revit.create_level")
        {
            NeedString(args, "name"); NeedNumber(args, "elevation_mm", -100000, 100000);
        }
        else if (tool == "revit.create_grid")
        {
            NeedString(args, "name"); NeedPoint(args, "start_mm", 2); NeedPoint(args, "end_mm", 2);
        }
        else if (tool == "revit.copy_element")
        {
            NeedObservedTarget("unique_id"); NeedPoint(args, "displacement_mm", 3);
        }
        else if (tool == "revit.delete_element")
        {
            NeedObservedTarget("unique_id");
        }
        else if (tool == "revit.set_parameter")
        {
            NeedObservedTarget("unique_id"); NeedString(args, "parameter_name"); NeedString(args, "value_text");
        }
        else if (tool == "revit.create_wall")
        {
            NeedPoint(args, "start_mm", 2); NeedPoint(args, "end_mm", 2);
            NeedNumber(args, "height_mm", 100, 100000);
            NeedString(args, "level_unique_id"); NeedString(args, "wall_type_unique_id");
            ValidateRevitCatalogueReference(workspace, "levels", args.GetProperty("level_unique_id").GetString()!);
            ValidateRevitCatalogueReference(workspace, "wall_types", args.GetProperty("wall_type_unique_id").GetString()!);
        }
        else if (tool == "revit.create_floor")
        {
            NeedString(args, "level_unique_id"); NeedString(args, "floor_type_unique_id");
            ValidateRevitCatalogueReference(workspace, "levels", args.GetProperty("level_unique_id").GetString()!);
            ValidateRevitCatalogueReference(workspace, "floor_types", args.GetProperty("floor_type_unique_id").GetString()!);
            if (!args.TryGetProperty("boundary_mm", out JsonElement boundary) ||
                boundary.ValueKind != JsonValueKind.Array || boundary.GetArrayLength() is < 3 or > 200)
                throw new InvalidOperationException("Revit floor boundary must contain between three and 200 millimetre vertices.");
            foreach (JsonElement point in boundary.EnumerateArray())
            {
                if (point.ValueKind != JsonValueKind.Array || point.GetArrayLength() != 2)
                    throw new InvalidOperationException("Every Revit floor boundary vertex must be [x,y] millimetres.");
                foreach (JsonElement coordinate in point.EnumerateArray())
                    if (coordinate.ValueKind != JsonValueKind.Number ||
                        double.IsNaN(coordinate.GetDouble()) || double.IsInfinity(coordinate.GetDouble()) ||
                        Math.Abs(coordinate.GetDouble()) > 100_000_000)
                        throw new InvalidOperationException("Revit floor boundary contains an invalid millimetre coordinate.");
            }
        }
        else if (tool == "revit.create_roof")
        {
            NeedString(args, "level_unique_id"); NeedString(args, "roof_type_unique_id");
            ValidateRevitCatalogueReference(workspace, "levels", args.GetProperty("level_unique_id").GetString()!);
            ValidateRevitCatalogueReference(workspace, "roof_types", args.GetProperty("roof_type_unique_id").GetString()!);
            NeedNumber(args, "slope_degrees", 1.0, 65.0);
            if (!args.TryGetProperty("boundary_mm", out JsonElement roofBoundary) ||
                roofBoundary.ValueKind != JsonValueKind.Array || roofBoundary.GetArrayLength() is < 3 or > 200)
                throw new InvalidOperationException("Revit roof boundary must contain between three and 200 millimetre vertices.");
            foreach (JsonElement point in roofBoundary.EnumerateArray())
            {
                if (point.ValueKind != JsonValueKind.Array || point.GetArrayLength() != 2)
                    throw new InvalidOperationException("Every Revit roof vertex must contain [x,y] millimetre coordinates.");
                foreach (JsonElement coordinate in point.EnumerateArray())
                    if (coordinate.ValueKind != JsonValueKind.Number ||
                        double.IsNaN(coordinate.GetDouble()) || double.IsInfinity(coordinate.GetDouble()) ||
                        Math.Abs(coordinate.GetDouble()) > 100_000_000)
                        throw new InvalidOperationException("Revit roof boundary contains an invalid millimetre coordinate.");
            }
            if (!args.TryGetProperty("slope_edge_indices", out JsonElement roofSlopeEdges) ||
                roofSlopeEdges.ValueKind != JsonValueKind.Array ||
                roofSlopeEdges.GetArrayLength() < 1 ||
                roofSlopeEdges.GetArrayLength() > roofBoundary.GetArrayLength())
                throw new InvalidOperationException("Revit roof requires one or more zero-based slope_edge_indices.");
            var uniqueSlopeEdges = new HashSet<int>();
            foreach (JsonElement edge in roofSlopeEdges.EnumerateArray())
            {
                if (edge.ValueKind != JsonValueKind.Number || !edge.TryGetInt32(out int index) ||
                    index < 0 || index >= roofBoundary.GetArrayLength() || !uniqueSlopeEdges.Add(index))
                    throw new InvalidOperationException("Revit roof slope edge indexes must be unique, zero-based and inside the boundary.");
            }
        }
        else if (tool == "revit.create_ceiling")
        {
            NeedString(args, "level_unique_id"); NeedString(args, "ceiling_type_unique_id");
            ValidateRevitCatalogueReference(workspace, "levels", args.GetProperty("level_unique_id").GetString()!);
            ValidateRevitCatalogueReference(workspace, "ceiling_types", args.GetProperty("ceiling_type_unique_id").GetString()!);
            NeedNumber(args, "offset_mm", -100_000, 100_000);
            if (!args.TryGetProperty("boundary_mm", out JsonElement boundary) ||
                boundary.ValueKind != JsonValueKind.Array || boundary.GetArrayLength() is < 3 or > 200)
                throw new InvalidOperationException("Revit ceiling boundary must contain between three and 200 millimetre vertices.");
            foreach (JsonElement point in boundary.EnumerateArray())
            {
                if (point.ValueKind != JsonValueKind.Array || point.GetArrayLength() != 2)
                    throw new InvalidOperationException("Every Revit ceiling boundary vertex must be [x,y] millimetres.");
                foreach (JsonElement coordinate in point.EnumerateArray())
                    if (coordinate.ValueKind != JsonValueKind.Number ||
                        double.IsNaN(coordinate.GetDouble()) || double.IsInfinity(coordinate.GetDouble()) ||
                        Math.Abs(coordinate.GetDouble()) > 100_000_000)
                        throw new InvalidOperationException("Revit ceiling boundary contains an invalid millimetre coordinate.");
            }
        }
        else if (tool == "revit.create_stair")
        {
            NeedString(args, "base_level_unique_id");
            NeedString(args, "top_level_unique_id");
            NeedString(args, "stair_type_unique_id");
            NeedPoint(args, "path_start_mm", 2);
            NeedPoint(args, "path_end_mm", 2);
            double runWidth = NeedNumber(args, "run_width_mm", 600, 3000);
            if (!args.TryGetProperty("desired_risers", out JsonElement riserNode) ||
                riserNode.ValueKind != JsonValueKind.Number || !riserNode.TryGetInt32(out int desiredRisers) ||
                desiredRisers < 2 || desiredRisers > 100)
                throw new InvalidOperationException("Revit desired_risers must be an integer between 2 and 100.");
            ValidateRevitCatalogueReference(workspace, "levels", args.GetProperty("base_level_unique_id").GetString()!);
            ValidateRevitCatalogueReference(workspace, "levels", args.GetProperty("top_level_unique_id").GetString()!);
            ValidateRevitCatalogueReference(workspace, "stair_types", args.GetProperty("stair_type_unique_id").GetString()!);
            double baseElevation = ReadRevitCatalogueNumber(workspace, "levels", args.GetProperty("base_level_unique_id").GetString()!, "elevation_internal_feet") * 304.8;
            double topElevation = ReadRevitCatalogueNumber(workspace, "levels", args.GetProperty("top_level_unique_id").GetString()!, "elevation_internal_feet") * 304.8;
            double minimumRunWidth = ReadRevitCatalogueNumber(workspace, "stair_types", args.GetProperty("stair_type_unique_id").GetString()!, "minimum_run_width_mm");
            double minimumTreadDepth = ReadRevitCatalogueNumber(workspace, "stair_types", args.GetProperty("stair_type_unique_id").GetString()!, "minimum_tread_depth_mm");
            double maximumRiserHeight = ReadRevitCatalogueNumber(workspace, "stair_types", args.GetProperty("stair_type_unique_id").GetString()!, "maximum_riser_height_mm");
            if (topElevation <= baseElevation + 10)
                throw new InvalidOperationException("The selected Revit top Level must be at least 10 mm above the base Level.");
            if (runWidth + 0.5 < minimumRunWidth || minimumTreadDepth <= 0 || maximumRiserHeight <= 0)
                throw new InvalidOperationException("The requested Revit stair width or selected StairsType dimensions are invalid.");
            if ((topElevation - baseElevation) / desiredRisers > maximumRiserHeight + 0.5)
                throw new InvalidOperationException("The requested Revit riser count exceeds the selected StairsType maximum riser height.");
            double dx = args.GetProperty("path_end_mm")[0].GetDouble() - args.GetProperty("path_start_mm")[0].GetDouble();
            double dy = args.GetProperty("path_end_mm")[1].GetDouble() - args.GetProperty("path_start_mm")[1].GetDouble();
            double pathLength = Math.Sqrt(dx * dx + dy * dy);
            double expectedLength = (desiredRisers - 1) * minimumTreadDepth;
            if (Math.Abs(pathLength - expectedLength) > 2)
                throw new InvalidOperationException("The Revit straight stair path length must equal (desired_risers - 1) × the selected type minimum tread depth.");
        }
        else if (tool == "revit.create_room")
        {
            NeedString(args, "level_unique_id"); NeedString(args, "name"); NeedString(args, "number");
            NeedPoint(args, "location_mm", 2);
            ValidateRevitCatalogueReference(workspace, "levels", args.GetProperty("level_unique_id").GetString()!);
        }
        else if (tool == "revit.create_beam")
        {
            NeedString(args, "level_unique_id"); NeedString(args, "family_symbol_unique_id");
            NeedPoint(args, "start_mm", 2); NeedPoint(args, "end_mm", 2);
            ValidateRevitCatalogueReference(workspace, "levels", args.GetProperty("level_unique_id").GetString()!);
            ValidateRevitCatalogueReference(workspace, "structural_symbols", args.GetProperty("family_symbol_unique_id").GetString()!);
            ValidateRevitStructuralFamilyReference(workspace, args.GetProperty("family_symbol_unique_id").GetString()!, "beam");
        }
        else if (tool == "revit.create_column")
        {
            NeedString(args, "level_unique_id"); NeedString(args, "top_level_unique_id"); NeedString(args, "family_symbol_unique_id");
            NeedPoint(args, "location_mm", 2);
            ValidateRevitCatalogueReference(workspace, "levels", args.GetProperty("level_unique_id").GetString()!);
            ValidateRevitCatalogueReference(workspace, "levels", args.GetProperty("top_level_unique_id").GetString()!);
            ValidateRevitCatalogueReference(workspace, "structural_symbols", args.GetProperty("family_symbol_unique_id").GetString()!);
            ValidateRevitStructuralFamilyReference(workspace, args.GetProperty("family_symbol_unique_id").GetString()!, "column");
        }
        else if (tool is "revit.place_door" or "revit.place_window")
        {
            NeedString(args, "family_symbol_unique_id"); NeedString(args, "host_wall_unique_id");
            NeedNumber(args, "offset_mm", 0, 1_000_000);
            if (tool == "revit.place_window") NeedNumber(args, "sill_height_mm", 0, 20_000);
            NeedObservedObjectCategory(workspace, args.GetProperty("host_wall_unique_id").GetString()!, "wall");
            ValidateRevitFamilyReference(workspace, args.GetProperty("family_symbol_unique_id").GetString()!, tool.EndsWith("door", StringComparison.Ordinal));
        }
        else if (tool.StartsWith("bimcraft.", StringComparison.Ordinal))
        {
            ValidateNativeCatalogueAction(workspace, "bimcraft", tool.Substring("bimcraft.".Length), args);
        }
        else if (tool.StartsWith("freecad.", StringComparison.Ordinal))
        {
            ValidateNativeCatalogueAction(workspace, "freecad", tool.Substring("freecad.".Length), args);
        }
        else throw new InvalidOperationException("The native operation is not supported by this adapter.");
    }

    private static void ValidateNativeCatalogueAction(JsonElement workspace, string hostId, string commandId, JsonElement arguments)
    {
        if (!workspace.TryGetProperty("native_catalogue", out JsonElement nativeCatalogue) ||
            !nativeCatalogue.TryGetProperty("commands", out JsonElement catalogue))
            throw new InvalidOperationException("The live " + hostId + " workspace did not publish its native command catalogue.");
        JsonElement command = FindNativeCommand(catalogue, commandId);
        if (command.ValueKind != JsonValueKind.Object)
            throw new InvalidOperationException("The live '" + hostId + "' catalogue does not advertise native command '" + commandId + "'.");
        if (!command.TryGetProperty("undoable", out JsonElement undoable) || undoable.ValueKind != JsonValueKind.True)
            throw new InvalidOperationException("The " + hostId + " command is not explicitly marked undoable.");
        if (!command.TryGetProperty("registration_kind", out JsonElement kind) ||
            kind.ValueKind != JsonValueKind.String ||
            !string.Equals(kind.GetString(), "edit", StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("The " + hostId + " command is not explicitly registered as a native edit command.");

        JsonElement descriptor = default;
        foreach (string key in new[] { "parameters", "params", "params_doc" })
            if (command.TryGetProperty(key, out descriptor)) break;
        if (descriptor.ValueKind == JsonValueKind.Object)
        {
            JsonElement properties = descriptor.TryGetProperty("properties", out JsonElement props) &&
                                     props.ValueKind == JsonValueKind.Object ? props : descriptor;
            foreach (JsonProperty argument in arguments.EnumerateObject())
            {
                if (!properties.TryGetProperty(argument.Name, out JsonElement propertySchema))
                    throw new InvalidOperationException("Native command '" + commandId + "' does not advertise parameter '" + argument.Name + "'.");
                if (propertySchema.ValueKind == JsonValueKind.Object &&
                    propertySchema.TryGetProperty("type", out JsonElement type) &&
                    type.ValueKind == JsonValueKind.String &&
                    !BimCraftJsonTypeMatches(argument.Value, type.GetString() ?? ""))
                    throw new InvalidOperationException("Native command parameter '" + argument.Name + "' has the wrong JSON type.");
            }
            if (descriptor.TryGetProperty("required", out JsonElement required) && required.ValueKind == JsonValueKind.Array)
                foreach (JsonElement requiredName in required.EnumerateArray())
                    if (requiredName.ValueKind == JsonValueKind.String &&
                        !arguments.TryGetProperty(requiredName.GetString()!, out _))
                        throw new InvalidOperationException("Native command '" + commandId + "' requires parameter '" + requiredName.GetString() + "'.");
        }
        else if (descriptor.ValueKind == JsonValueKind.String)
        {
            Dictionary<string, bool> parameters = ReadBimCraftTextParameters(descriptor.GetString() ?? "");
            foreach (JsonProperty argument in arguments.EnumerateObject())
                if (!parameters.ContainsKey(argument.Name))
                    throw new InvalidOperationException("The live native command descriptor does not define parameter '" + argument.Name + "'.");
            foreach (KeyValuePair<string, bool> parameter in parameters)
                if (!parameter.Value && !arguments.TryGetProperty(parameter.Key, out _))
                    throw new InvalidOperationException("BIMCraft command '" + commandId + "' requires parameter '" + parameter.Key + "'.");
        }
        else if (arguments.EnumerateObject().Any())
        {
            throw new InvalidOperationException("The live BIMCraft command catalogue did not publish a parameter schema for this operation.");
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

    private static bool BimCraftJsonTypeMatches(JsonElement value, string type) =>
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

    private static JsonElement FindNativeCommand(JsonElement value, string commandId)
    {
        if (value.ValueKind == JsonValueKind.Object)
        {
            if (value.TryGetProperty("id", out JsonElement id) && id.ValueKind == JsonValueKind.String &&
                string.Equals(id.GetString(), commandId, StringComparison.Ordinal))
                return value.Clone();
            foreach (JsonProperty property in value.EnumerateObject())
            {
                JsonElement found = FindNativeCommand(property.Value, commandId);
                if (found.ValueKind == JsonValueKind.Object) return found;
            }
        }
        else if (value.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement item in value.EnumerateArray())
            {
                JsonElement found = FindNativeCommand(item, commandId);
                if (found.ValueKind == JsonValueKind.Object) return found;
            }
        }
        return default;
    }

    private static void ValidateAutoCADBlockReference(JsonElement workspace, string blockName)
    {
        if (!workspace.TryGetProperty("native_catalogue", out JsonElement catalogue) ||
            !catalogue.TryGetProperty("block_definitions", out JsonElement items) ||
            items.ValueKind != JsonValueKind.Array ||
            !items.EnumerateArray().Any(item =>
                item.TryGetProperty("name", out JsonElement name) &&
                string.Equals(name.GetString(), blockName, StringComparison.OrdinalIgnoreCase)))
            throw new InvalidOperationException("The requested AutoCAD block is not present in the live drawing's block-definition catalogue.");
    }

    private static void ValidateRevitStructuralFamilyReference(JsonElement workspace, string uniqueId, string expectedKind)
    {
        if (!workspace.TryGetProperty("native_catalogue", out JsonElement catalogue) ||
            !catalogue.TryGetProperty("structural_symbols", out JsonElement symbols) ||
            symbols.ValueKind != JsonValueKind.Array ||
            !symbols.EnumerateArray().Any(item =>
                item.TryGetProperty("unique_id", out JsonElement id) &&
                string.Equals(id.GetString(), uniqueId, StringComparison.Ordinal) &&
                item.TryGetProperty("category_kind", out JsonElement kind) &&
                string.Equals(kind.GetString(), expectedKind, StringComparison.Ordinal)))
            throw new InvalidOperationException("The selected Revit symbol is not an observed " + expectedKind + " structural family type.");
    }

    private static double ReadRevitCatalogueNumber(JsonElement workspace, string catalogueName, string id, string propertyName)
    {
        if (!workspace.TryGetProperty("native_catalogue", out JsonElement catalogue) ||
            !catalogue.TryGetProperty(catalogueName, out JsonElement items) ||
            items.ValueKind != JsonValueKind.Array)
            throw new InvalidOperationException("The live Revit workspace did not publish " + catalogueName + ".");
        foreach (JsonElement item in items.EnumerateArray())
        {
            if (item.TryGetProperty("unique_id", out JsonElement uniqueId) &&
                string.Equals(uniqueId.GetString(), id, StringComparison.Ordinal))
            {
                if (item.TryGetProperty(propertyName, out JsonElement value) &&
                    value.ValueKind == JsonValueKind.Number &&
                    !double.IsNaN(value.GetDouble()) && !double.IsInfinity(value.GetDouble()))
                    return value.GetDouble();
                throw new InvalidOperationException("The live Revit " + catalogueName + " item is missing numeric " + propertyName + ".");
            }
        }
        throw new InvalidOperationException("The requested Revit " + catalogueName + " item is not in the live project catalogue.");
    }

    private static void ValidateRevitCatalogueReference(JsonElement workspace, string catalogueName, string id)
    {
        if (!workspace.TryGetProperty("native_catalogue", out JsonElement catalogue) ||
            !catalogue.TryGetProperty(catalogueName, out JsonElement items) ||
            items.ValueKind != JsonValueKind.Array ||
            !items.EnumerateArray().Any(item =>
                item.TryGetProperty("unique_id", out JsonElement value) && value.GetString() == id))
            throw new InvalidOperationException("The requested Revit " + catalogueName + " item is not available in the live project catalogue.");
    }

    private static void ValidateRevitFamilyReference(JsonElement workspace, string id, bool door)
    {
        if (!workspace.TryGetProperty("native_catalogue", out JsonElement catalogue) ||
            !catalogue.TryGetProperty("family_symbols", out JsonElement items) ||
            items.ValueKind != JsonValueKind.Array)
            throw new InvalidOperationException("The active Revit project did not publish its loaded family types.");
        bool found = items.EnumerateArray().Any(item =>
        {
            if (!item.TryGetProperty("unique_id", out JsonElement value) || value.GetString() != id) return false;
            string categoryKind = item.TryGetProperty("category_kind", out JsonElement kind) ? kind.GetString() ?? "" : "";
            return string.Equals(categoryKind, door ? "door" : "window", StringComparison.OrdinalIgnoreCase);
        });
        if (!found)
            throw new InvalidOperationException("The requested Revit family type is not a loaded " + (door ? "door" : "window") + " type.");
    }

    private static void ValidateObservedTargetCategory(JsonElement item, string expected)
    {
        string type = item.TryGetProperty("type", out JsonElement typeNode) ? typeNode.GetString() ?? "" : "";
        string categoryKind = item.TryGetProperty("category_kind", out JsonElement kindNode) ? kindNode.GetString() ?? "" : "";
        if (type.IndexOf(expected, StringComparison.OrdinalIgnoreCase) < 0 &&
            !string.Equals(categoryKind, expected, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("The observed target is not a " + expected + ".");
    }

    private static void NeedObservedObjectCategory(JsonElement workspace, string id, string expected)
    {
        if (!workspace.TryGetProperty("objects", out JsonElement objects) || objects.ValueKind != JsonValueKind.Array)
            throw new InvalidOperationException("The live native workspace has no object list.");
        foreach (JsonElement item in objects.EnumerateArray())
        {
            if (item.TryGetProperty("id", out JsonElement objectId) && objectId.GetString() == id)
            {
                ValidateObservedTargetCategory(item, expected);
                return;
            }
        }
        throw new InvalidOperationException("The requested " + expected + " host is not in the latest observed project.");
    }

    private static string SummariseOperatorPlan(JsonElement plan)
    {
        var rows = plan.GetProperty("actions").EnumerateArray()
            .Select((action, index) =>
            {
                string tool = action.GetProperty("tool").GetString() ?? "unknown";
                string warning = tool is "autocad.erase_entity" or "revit.delete_element" ? " [DESTRUCTIVE]" : "";
                string purpose = action.GetProperty("purpose").GetString() ?? "";
                string arguments = action.GetProperty("arguments_json").GetString() ?? "{}";
                return $"{index + 1}. {tool}{warning} — {purpose}" + Environment.NewLine + "   Arguments: " + arguments;
            });
        return plan.GetProperty("goal").GetString() + Environment.NewLine + string.Join(Environment.NewLine, rows) +
            Environment.NewLine + "All targets were checked against the live native workspace. No changes have been made yet.";
    }

    private void ValidateRoofSpec(JsonElement roof, string confirmedRoofType)
    {
        if (roof.ValueKind != JsonValueKind.Object ||
            !roof.TryGetProperty("type", out JsonElement typeNode) ||
            typeNode.ValueKind != JsonValueKind.String)
            throw new InvalidOperationException("The approved building proposal must include an explicit roof form.");
        string type = typeNode.GetString() ?? "";
        if (type is not ("flat" or "gable" or "hip" or "shed" or "mansard"))
            throw new InvalidOperationException("Unsupported native roof form. Choose flat, gable, hip, shed or mansard.");
        if (!type.Equals(confirmedRoofType, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("The proposed roof form differs from the roof type confirmed in the brief.");
        if (roof.TryGetProperty("pitch_degrees", out JsonElement pitch))
        {
            if (!pitch.TryGetDouble(out double value) || !IsFiniteNumber(value) || value < 0 || value > 60)
                throw new InvalidOperationException("Roof pitch must be between 0 and 60 degrees.");
        }
        if (roof.TryGetProperty("thickness_mm", out JsonElement thickness))
        {
            if (!thickness.TryGetDouble(out double value) || !IsFiniteNumber(value) || value < 50 || value > 500)
                throw new InvalidOperationException("Roof thickness must be between 50 and 500 mm.");
        }
        if (roof.TryGetProperty("overhang_mm", out JsonElement overhang))
        {
            if (!overhang.TryGetDouble(out double value) || !IsFiniteNumber(value) || value < 0 || value > 1500)
                throw new InvalidOperationException("Roof overhang must be between 0 and 1,500 mm.");
        }
        if (roof.TryGetProperty("ridge_direction", out JsonElement ridge) &&
            (ridge.ValueKind != JsonValueKind.String || ridge.GetString() is not ("x" or "y")))
            throw new InvalidOperationException("Roof ridge direction must be x or y.");
    }

    private void ValidateBuildingSpec(JsonElement building)
    {
        if (building.GetProperty("schema_version").GetString() != "1.0.0" ||
            building.GetProperty("units").GetString() != "mm")
            throw new InvalidOperationException("The multi-storey proposal must use the supported 1.0.0 millimetre contract.");
        if (!TryGetStoreyCount(out int expectedCount))
            throw new InvalidOperationException("The confirmed storey count is missing.");
        JsonElement levels = building.GetProperty("levels");
        if (levels.ValueKind != JsonValueKind.Array || levels.GetArrayLength() != expectedCount)
            throw new InvalidOperationException("The proposal does not contain exactly one independent floor plan per confirmed storey.");

        ValidateRoofSpec(building.GetProperty("roof"), GetText("roof_type"));

        JsonElement vertical = _brief["level_vertical_dimensions"];
        JsonElement plates = _brief["level_floor_plates"];
        JsonElement schedules = _brief["level_room_programs"];
        JsonElement openingCounts = _brief["level_opening_counts"];
        var verticalById = vertical.EnumerateArray().ToDictionary(
            item => item.GetProperty("level_id").GetString()!, item => item, StringComparer.OrdinalIgnoreCase);
        var plateById = plates.EnumerateArray().ToDictionary(
            item => item.GetProperty("level_id").GetString()!, item => item, StringComparer.OrdinalIgnoreCase);
        var roomScheduleById = schedules.EnumerateArray().ToDictionary(
            item => item.GetProperty("level_id").GetString()!, item => item, StringComparer.OrdinalIgnoreCase);
        var openingCountById = openingCounts.EnumerateArray().ToDictionary(
            item => item.GetProperty("level_id").GetString()!, item => item, StringComparer.OrdinalIgnoreCase);

        var seenLevels = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (JsonElement level in levels.EnumerateArray())
        {
            string levelId = level.GetProperty("level_id").GetString() ?? "";
            if (!seenLevels.Add(levelId) ||
                !verticalById.TryGetValue(levelId, out JsonElement verticalInfo) ||
                !plateById.TryGetValue(levelId, out JsonElement plateInfo) ||
                !roomScheduleById.TryGetValue(levelId, out JsonElement roomSchedule) ||
                !openingCountById.TryGetValue(levelId, out JsonElement openingInfo))
                throw new InvalidOperationException("The building proposal contains an unknown, duplicate or unconfirmed level ID.");

            string levelName = level.GetProperty("level_name").GetString() ?? "";
            if (string.IsNullOrWhiteSpace(levelName))
                throw new InvalidOperationException("Every storey requires a readable level name.");
            foreach (string key in new[] { "floor_to_floor_height_mm", "clear_ceiling_height_mm", "slab_thickness_mm" })
            {
                double proposed = ReadNumber(level, key, 0, 20000);
                double confirmed = verticalInfo.GetProperty(key).GetDouble();
                if (Math.Abs(proposed - confirmed) > 1.0)
                    throw new InvalidOperationException($"Storey {levelName} changed the confirmed {key}.");
            }

            JsonElement plate = level.GetProperty("floor_plate");
            foreach (string key in new[] { "x_mm", "y_mm", "width_mm", "depth_mm" })
            {
                double proposed = ReadNumber(plate, key, 0, 100000);
                double confirmed = plateInfo.GetProperty(key).GetDouble();
                if (Math.Abs(proposed - confirmed) > 1.0)
                    throw new InvalidOperationException($"Storey {levelName} changed its confirmed floor-plate {key}.");
            }

            JsonElement plan = level.GetProperty("floor_plan");
            if (plan.GetProperty("schema_version").GetString() != "1.0.0" ||
                plan.GetProperty("units").GetString() != "mm")
                throw new InvalidOperationException($"Storey {levelName} has an unsupported floor-plan contract.");
            JsonElement envelope = plan.GetProperty("envelope");
            if (Math.Abs(ReadNumber(envelope, "width_mm", 1500, 100000) - plateInfo.GetProperty("width_mm").GetDouble()) > 1.0 ||
                Math.Abs(ReadNumber(envelope, "depth_mm", 1500, 100000) - plateInfo.GetProperty("depth_mm").GetDouble()) > 1.0)
                throw new InvalidOperationException($"Storey {levelName} plan envelope does not match its independent floor plate.");

            double wallHeight = ReadNumber(plan, "wall_height_mm", 1800, 15000);
            _ = ReadNumber(plan, "wall_thickness_mm", 50, 1000);
            JsonElement rooms = plan.GetProperty("rooms");
            JsonElement scheduledRooms = roomSchedule.GetProperty("rooms");
            if (rooms.ValueKind != JsonValueKind.Array || rooms.GetArrayLength() != scheduledRooms.GetArrayLength())
                throw new InvalidOperationException($"Storey {levelName} does not contain the exact confirmed room count.");
            var roomIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var roomNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var rectangles = new List<(string Id, string Name, double X, double Y, double W, double D)>();
            for (int i = 0; i < rooms.GetArrayLength(); i++)
            {
                JsonElement room = rooms[i];
                JsonElement scheduled = scheduledRooms[i];
                string scheduledName = scheduled.ValueKind == JsonValueKind.String
                    ? scheduled.GetString() ?? ""
                    : scheduled.GetProperty("name").GetString() ?? "";
                string id = room.GetProperty("id").GetString() ?? "";
                string name = room.GetProperty("name").GetString() ?? "";
                if (!string.Equals(name.Trim(), scheduledName.Trim(), StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException($"Storey {levelName} changed room '{scheduledName}' to '{name}'.");
                if (string.IsNullOrWhiteSpace(id) || !roomIds.Add(id) ||
                    string.IsNullOrWhiteSpace(name) || !roomNames.Add(name))
                    throw new InvalidOperationException($"Storey {levelName} has a duplicate or empty room ID/name.");
                JsonElement rect = room.GetProperty("rect");
                double x = ReadNumber(rect, "x_mm", 0, 100000);
                double y = ReadNumber(rect, "y_mm", 0, 100000);
                double w = ReadNumber(rect, "width_mm", 900, 100000);
                double d = ReadNumber(rect, "depth_mm", 900, 100000);
                if (x + w > plateInfo.GetProperty("width_mm").GetDouble() + 1e-6 ||
                    y + d > plateInfo.GetProperty("depth_mm").GetDouble() + 1e-6)
                    throw new InvalidOperationException($"Room '{name}' on {levelName} lies outside its floor plate.");
                foreach (var previous in rectangles)
                {
                    double overlapX = Math.Min(x + w, previous.X + previous.W) - Math.Max(x, previous.X);
                    double overlapY = Math.Min(y + d, previous.Y + previous.D) - Math.Max(y, previous.Y);
                    if (overlapX > 1e-6 && overlapY > 1e-6)
                        throw new InvalidOperationException($"Rooms '{name}' and '{previous.Name}' overlap on {levelName}.");
                }
                rectangles.Add((id, name, x, y, w, d));
            }

            JsonElement openings = plan.GetProperty("openings");
            int actualDoors = 0, actualWindows = 0;
            var openingIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var openingIntervals = new List<(string RoomId, string Wall, double Start, double End)>();
            foreach (JsonElement opening in openings.EnumerateArray())
            {
                string id = opening.GetProperty("id").GetString() ?? "";
                string kind = opening.GetProperty("kind").GetString() ?? "";
                string roomId = opening.GetProperty("room_id").GetString() ?? "";
                string wall = opening.GetProperty("wall").GetString() ?? "";
                if (string.IsNullOrWhiteSpace(id) || !openingIds.Add(id))
                    throw new InvalidOperationException($"Storey {levelName} has a duplicate or empty opening ID.");
                if (kind == "door") actualDoors++;
                else if (kind == "window") actualWindows++;
                else throw new InvalidOperationException($"Opening '{id}' must be a door or window.");
                var sourceRoom = rectangles.FirstOrDefault(item => item.Id.Equals(roomId, StringComparison.OrdinalIgnoreCase));
                if (sourceRoom.Id == null)
                    throw new InvalidOperationException($"Opening '{id}' references an unknown room on {levelName}.");
                if (wall is not ("north" or "south" or "east" or "west"))
                    throw new InvalidOperationException($"Opening '{id}' has an invalid wall side.");
                double wallLength = wall is "north" or "south" ? sourceRoom.W : sourceRoom.D;
                double offset = ReadNumber(opening, "offset_mm", 0, wallLength);
                double width = ReadNumber(opening, "width_mm", 300, 4000);
                double height = ReadNumber(opening, "height_mm", 300, wallHeight);
                double sill = ReadNumber(opening, "sill_height_mm", 0, wallHeight);
                if (offset + width > wallLength + 1e-6 || sill + height > wallHeight + 1e-6 ||
                    (kind == "door" && sill > 1e-6))
                    throw new InvalidOperationException($"Opening '{id}' does not fit its selected wall on {levelName}.");
                foreach (var previous in openingIntervals)
                    if (previous.RoomId.Equals(roomId, StringComparison.OrdinalIgnoreCase) && previous.Wall == wall &&
                        Math.Min(previous.End, offset + width) - Math.Max(previous.Start, offset) > 1e-6)
                        throw new InvalidOperationException($"Openings '{id}' overlap on the same room wall on {levelName}.");
                openingIntervals.Add((roomId, wall, offset, offset + width));
            }
            if (actualDoors != openingInfo.GetProperty("door_count").GetInt32() ||
                actualWindows != openingInfo.GetProperty("window_count").GetInt32())
                throw new InvalidOperationException($"Storey {levelName} does not meet its confirmed door/window counts.");
        }

        JsonElement stairs = building.GetProperty("staircases");
        if (stairs.ValueKind != JsonValueKind.Array || stairs.GetArrayLength() != expectedCount - 1)
            throw new InvalidOperationException("A multi-storey building requires one staircase transition between each adjacent pair of floors.");
        for (int i = 0; i < stairs.GetArrayLength(); i++)
        {
            JsonElement stair = stairs[i];
            string stairType = stair.GetProperty("type").GetString() ?? "";
            string requestedStairType =
                (_brief.TryGetValue("vertical_circulation", out JsonElement stairBrief) &&
                 stairBrief.ValueKind == JsonValueKind.Object &&
                 stairBrief.TryGetProperty("stair_preference", out JsonElement selectedStair)
                    ? selectedStair.GetString() ?? "" : "");
            if (!stairType.Equals(requestedStairType, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("The proposed staircase form differs from the user's confirmed stair preference.");
            string source = stair.GetProperty("source_level_id").GetString() ?? "";
            string upper = stair.GetProperty("upper_level_id").GetString() ?? "";
            if (!source.Equals(levels[i].GetProperty("level_id").GetString(), StringComparison.OrdinalIgnoreCase) ||
                !upper.Equals(levels[i + 1].GetProperty("level_id").GetString(), StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("Staircase transitions must connect adjacent levels in building order.");
            double width = ReadNumber(stair, "clear_width_mm", 800, 3000);
            _ = ReadNumber(stair, "tread_depth_mm", 230, 400);
            _ = ReadNumber(stair, "landing_depth_mm", 800, 5000);
            JsonElement rect = stair.GetProperty("stairwell_rect");
            double x = ReadNumber(rect, "x_mm", 0, 100000);
            double y = ReadNumber(rect, "y_mm", 0, 100000);
            double w = ReadNumber(rect, "width_mm", 1500, 15000);
            double d = ReadNumber(rect, "depth_mm", 1500, 20000);
            double rise = levels[i].GetProperty("floor_to_floor_height_mm").GetDouble();
            int risers = (int)Math.Ceiling(rise / 175.0);
            double riserHeight = rise / risers;
            double requiredCross = stairType == "straight" ? width : 2 * width + 100.0;
            double treadDepth = ReadNumber(stair, "tread_depth_mm", 230, 400);
            double landingDepth = ReadNumber(stair, "landing_depth_mm", 800, 5000);
            double requiredRun = Math.Max(1, (int)Math.Ceiling(risers / (stairType == "straight" ? 1.0 : 2.0)) - 1)
                * treadDepth + landingDepth;
            if (riserHeight < 150 || riserHeight > 190 ||
                Math.Min(w, d) + 1e-6 < requiredCross ||
                Math.Max(w, d) + 1e-6 < requiredRun)
                throw new InvalidOperationException("The proposed stairwell cannot contain its calculated risers, clear width, tread run and landing.");
            foreach (JsonElement adjacentLevel in new[] { levels[i], levels[i + 1] })
            {
                JsonElement plate = adjacentLevel.GetProperty("floor_plate");
                double px = plate.GetProperty("x_mm").GetDouble();
                double py = plate.GetProperty("y_mm").GetDouble();
                double pw = plate.GetProperty("width_mm").GetDouble();
                double pd = plate.GetProperty("depth_mm").GetDouble();
                if (x < px - 1e-6 || y < py - 1e-6 ||
                    x + w > px + pw + 1e-6 || y + d > py + pd + 1e-6)
                    throw new InvalidOperationException("The staircase well must fit within both adjacent floor plates.");
            }
        }
        if (building.TryGetProperty("voids", out JsonElement voids) && voids.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement voidItem in voids.EnumerateArray())
            {
                string source = voidItem.GetProperty("source_level_id").GetString() ?? "";
                string upper = voidItem.GetProperty("upper_level_id").GetString() ?? "";
                if (!seenLevels.Contains(source) || !seenLevels.Contains(upper) || source.Equals(upper, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException("A void must span two distinct confirmed storeys.");
                JsonElement rect = voidItem.GetProperty("rect");
                _ = ReadNumber(rect, "x_mm", 0, 100000);
                _ = ReadNumber(rect, "y_mm", 0, 100000);
                _ = ReadNumber(rect, "width_mm", 1, 100000);
                _ = ReadNumber(rect, "depth_mm", 1, 100000);
            }
        }
    }

    private string SummariseBuildingSpec(JsonElement building)
    {
        var details = new List<string>();
        foreach (JsonElement level in building.GetProperty("levels").EnumerateArray())
        {
            string name = level.GetProperty("level_name").GetString() ?? "Storey";
            JsonElement plan = level.GetProperty("floor_plan");
            int rooms = plan.GetProperty("rooms").GetArrayLength();
            int doors = plan.GetProperty("openings").EnumerateArray()
                .Count(item => item.GetProperty("kind").GetString() == "door");
            int windows = plan.GetProperty("openings").EnumerateArray()
                .Count(item => item.GetProperty("kind").GetString() == "window");
            details.Add($"{name}: {rooms} rooms, {doors} doors, {windows} windows");
        }
        return $"Multi-storey plan: {details.Count} independent levels. " +
               string.Join("; ", details) +
               $". {building.GetProperty("staircases").GetArrayLength()} staircase transitions specified. " +
               "Each floor has its own room arrangement and floor-plate offset.";
    }

    private bool HasValidGridDefinition()
    {
        if (!_brief.TryGetValue("grid_definition", out JsonElement grid) || grid.ValueKind != JsonValueKind.Object)
            return false;
        return HasGridAxisList(grid, "x_axes") && HasGridAxisList(grid, "y_axes");
    }

    private static bool HasGridAxisList(JsonElement grid, string key)
    {
        if (!grid.TryGetProperty(key, out JsonElement axes) || axes.ValueKind != JsonValueKind.Array || axes.GetArrayLength() < 2)
            return false;
        var ids = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        double previous = double.NegativeInfinity;
        foreach (JsonElement axis in axes.EnumerateArray())
        {
            if (!axis.TryGetProperty("id", out JsonElement idNode) ||
                idNode.ValueKind != JsonValueKind.String || string.IsNullOrWhiteSpace(idNode.GetString()) ||
                !ids.Add(idNode.GetString()!) ||
                !axis.TryGetProperty("coordinate_mm", out JsonElement coordinateNode) ||
                !coordinateNode.TryGetDouble(out double coordinate) ||
                !IsFiniteNumber(coordinate) || coordinate < 0 || coordinate <= previous)
                return false;
            previous = coordinate;
        }
        return true;
    }

    private bool HasValidCustomRoomProgram()
    {
        if (!_brief.TryGetValue("room_program", out JsonElement program) ||
            program.ValueKind != JsonValueKind.Array ||
            program.GetArrayLength() is < 1 or > 500)
            return false;
        var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var ids = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (JsonElement item in program.EnumerateArray())
        {
            string name = item.ValueKind == JsonValueKind.String
                ? item.GetString()?.Trim() ?? ""
                : item.ValueKind == JsonValueKind.Object &&
                  item.TryGetProperty("name", out JsonElement nameNode) &&
                  nameNode.ValueKind == JsonValueKind.String
                    ? nameNode.GetString()?.Trim() ?? ""
                    : "";
            if (name.Length == 0 || name.Length > 100 || !names.Add(name))
                return false;
            if (item.ValueKind != JsonValueKind.Object) continue;
            if (item.TryGetProperty("id", out JsonElement idNode))
            {
                if (idNode.ValueKind != JsonValueKind.String ||
                    string.IsNullOrWhiteSpace(idNode.GetString()) ||
                    !ids.Add(idNode.GetString()!))
                    return false;
            }
            if (item.TryGetProperty("space_type", out JsonElement typeNode) &&
                (typeNode.ValueKind != JsonValueKind.String ||
                 string.IsNullOrWhiteSpace(typeNode.GetString()) || typeNode.GetString()!.Length > 40))
                return false;
            if (item.TryGetProperty("is_entry", out JsonElement entryNode) &&
                entryNode.ValueKind is not (JsonValueKind.True or JsonValueKind.False))
                return false;
            foreach (string key in new[] { "target_area_m2", "min_area_m2", "max_area_m2" })
            {
                if (!item.TryGetProperty(key, out JsonElement areaNode)) continue;
                if (!areaNode.TryGetDouble(out double area) || !IsFiniteNumber(area) || area <= 0)
                    return false;
            }
            if (item.TryGetProperty("min_area_m2", out JsonElement minNode) &&
                item.TryGetProperty("max_area_m2", out JsonElement maxNode) &&
                minNode.TryGetDouble(out double minArea) && maxNode.TryGetDouble(out double maxArea) &&
                minArea > maxArea)
                return false;
        }
        return true;
    }

    private bool HasValidGridRoomAllocations()
    {
        if (!_brief.TryGetValue("grid_room_allocations", out JsonElement allocations) ||
            allocations.ValueKind != JsonValueKind.Array || allocations.GetArrayLength() == 0 ||
            !_brief.TryGetValue("room_program", out JsonElement program) ||
            program.ValueKind != JsonValueKind.Array)
            return false;

        var expected = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var aliases = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        int scheduleIndex = 0;
        foreach (JsonElement item in program.EnumerateArray())
        {
            scheduleIndex++;
            string name = item.ValueKind == JsonValueKind.String
                ? item.GetString()?.Trim() ?? ""
                : item.ValueKind == JsonValueKind.Object &&
                  item.TryGetProperty("name", out JsonElement named) &&
                  named.ValueKind == JsonValueKind.String
                    ? named.GetString()?.Trim() ?? ""
                    : "";
            if (name.Length == 0 || !expected.Add(name)) return false;
            aliases[name] = name;
            if (item.ValueKind == JsonValueKind.Object &&
                item.TryGetProperty("id", out JsonElement id) &&
                id.ValueKind == JsonValueKind.String && !string.IsNullOrWhiteSpace(id.GetString()))
            {
                if (aliases.ContainsKey(id.GetString()!)) return false;
                aliases[id.GetString()!] = name;
            }
            else if (item.ValueKind == JsonValueKind.String)
            {
                aliases["custom-space-" + scheduleIndex] = name;
            }
        }
        if (expected.Count != allocations.GetArrayLength()) return false;

        var supplied = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (JsonElement item in allocations.EnumerateArray())
        {
            if (item.ValueKind != JsonValueKind.Object) return false;
            string rawId = item.TryGetProperty("room_id", out JsonElement roomId) &&
                roomId.ValueKind == JsonValueKind.String ? roomId.GetString()?.Trim() ?? "" :
                item.TryGetProperty("room_name", out JsonElement roomName) &&
                roomName.ValueKind == JsonValueKind.String ? roomName.GetString()?.Trim() ?? "" :
                item.TryGetProperty("name", out JsonElement nameNode) &&
                nameNode.ValueKind == JsonValueKind.String ? nameNode.GetString()?.Trim() ?? "" : "";
            if (rawId.Length == 0 || !aliases.TryGetValue(rawId, out string? canonical) ||
                !supplied.Add(canonical)) return false;
            if (!item.TryGetProperty("x_start", out JsonElement xs) || xs.ValueKind != JsonValueKind.String ||
                !item.TryGetProperty("x_end", out JsonElement xe) || xe.ValueKind != JsonValueKind.String ||
                !item.TryGetProperty("y_start", out JsonElement ys) || ys.ValueKind != JsonValueKind.String ||
                !item.TryGetProperty("y_end", out JsonElement ye) || ye.ValueKind != JsonValueKind.String)
                return false;
            if (item.TryGetProperty("adjacent_to", out JsonElement adjacent))
            {
                if (adjacent.ValueKind != JsonValueKind.Array) return false;
                var unique = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach (JsonElement target in adjacent.EnumerateArray())
                {
                    if (target.ValueKind != JsonValueKind.String ||
                        string.IsNullOrWhiteSpace(target.GetString()) ||
                        !unique.Add(target.GetString()!) ||
                        !aliases.TryGetValue(target.GetString()!, out string? targetCanonical) ||
                        string.Equals(targetCanonical, canonical, StringComparison.OrdinalIgnoreCase))
                        return false;
                }
            }
        }
        return expected.SetEquals(supplied);
    }

    private string BuildConfirmedGridFloorPlanFromBrief()
    {
        if (!HasPositiveDimensions("site_dimensions_mm") ||
            !_brief.TryGetValue("grid_definition", out JsonElement confirmedGrid) ||
            !_brief.TryGetValue("grid_room_allocations", out JsonElement confirmedAllocations) ||
            !_brief.TryGetValue("room_program", out JsonElement confirmedProgram) ||
            confirmedProgram.ValueKind != JsonValueKind.Array)
            throw new InvalidOperationException(
                "A complete confirmed building footprint, room schedule, floor-local grid and one allocation per room are required.");

        double width = _brief["site_dimensions_mm"].GetProperty("width_mm").GetDouble();
        double depth = _brief["site_dimensions_mm"].GetProperty("depth_mm").GetDouble();
        JsonObject gridNode = JsonNode.Parse(confirmedGrid.GetRawText()) as JsonObject
            ?? throw new InvalidOperationException("The confirmed grid definition is invalid.");
        Dictionary<string, double> xAxes = ReadGridAxisMap(gridNode, "x_axes", width);
        Dictionary<string, double> yAxes = ReadGridAxisMap(gridNode, "y_axes", depth);

        var scheduleNames = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        var scheduleByName = new Dictionary<string, JsonElement>(StringComparer.OrdinalIgnoreCase);
        int scheduleIndex = 0;
        foreach (JsonElement scheduled in confirmedProgram.EnumerateArray())
        {
            scheduleIndex++;
            string name = scheduled.ValueKind == JsonValueKind.String
                ? scheduled.GetString()?.Trim() ?? ""
                : scheduled.ValueKind == JsonValueKind.Object &&
                  scheduled.TryGetProperty("name", out JsonElement nameNode) &&
                  nameNode.ValueKind == JsonValueKind.String
                    ? nameNode.GetString()?.Trim() ?? "" : "";
            if (name.Length == 0)
                throw new InvalidOperationException("A confirmed room-program entry has no name.");
            string id = scheduled.ValueKind == JsonValueKind.Object &&
                scheduled.TryGetProperty("id", out JsonElement idNode) &&
                idNode.ValueKind == JsonValueKind.String &&
                !string.IsNullOrWhiteSpace(idNode.GetString())
                    ? idNode.GetString()!.Trim() : "custom-space-" + scheduleIndex;
            if (scheduleNames.ContainsKey(name) || (id != name && scheduleNames.ContainsKey(id)))
                throw new InvalidOperationException("The confirmed room schedule contains duplicate IDs or names.");
            scheduleNames.Add(name, id);
            if (id != name) scheduleNames.Add(id, id);
            scheduleByName.Add(name, scheduled);
        }

        var allocationsByName = new Dictionary<string, JsonElement>(StringComparer.OrdinalIgnoreCase);
        foreach (JsonElement allocation in confirmedAllocations.EnumerateArray())
        {
            string reference = allocation.TryGetProperty("room_id", out JsonElement roomIdNode) &&
                roomIdNode.ValueKind == JsonValueKind.String ? roomIdNode.GetString()?.Trim() ?? "" :
                allocation.TryGetProperty("room_name", out JsonElement roomNameNode) &&
                roomNameNode.ValueKind == JsonValueKind.String ? roomNameNode.GetString()?.Trim() ?? "" :
                allocation.TryGetProperty("name", out JsonElement aliasNode) &&
                aliasNode.ValueKind == JsonValueKind.String ? aliasNode.GetString()?.Trim() ?? "" : "";
            if (reference.Length == 0 || !scheduleNames.TryGetValue(reference, out string? canonicalId))
                throw new InvalidOperationException("A confirmed grid allocation refers to an unknown room ID or name: " + reference);
            string canonicalName = scheduleNames.First(item =>
                string.Equals(item.Value, canonicalId, StringComparison.OrdinalIgnoreCase) &&
                scheduleByName.ContainsKey(item.Key)).Key;
            if (allocationsByName.ContainsKey(canonicalName))
                throw new InvalidOperationException("A named space has more than one grid allocation: " + canonicalName);
            allocationsByName.Add(canonicalName, allocation);
        }
        if (allocationsByName.Count != scheduleByName.Count)
            throw new InvalidOperationException("The grid must allocate every confirmed named space exactly once.");

        var rooms = new JsonArray();
        foreach (var entry in scheduleByName)
        {
            string name = entry.Key;
            JsonElement scheduled = entry.Value;
            JsonElement allocation = allocationsByName[name];
            string id = scheduleNames[name];
            string xs = allocation.GetProperty("x_start").GetString() ?? "";
            string xe = allocation.GetProperty("x_end").GetString() ?? "";
            string ys = allocation.GetProperty("y_start").GetString() ?? "";
            string ye = allocation.GetProperty("y_end").GetString() ?? "";
            if (!xAxes.TryGetValue(xs, out double x1) || !xAxes.TryGetValue(xe, out double x2) ||
                !yAxes.TryGetValue(ys, out double y1) || !yAxes.TryGetValue(ye, out double y2) ||
                x2 <= x1 || y2 <= y1)
                throw new InvalidOperationException("A confirmed room allocation uses unknown or reversed grid axes: " + name);

            JsonElement typeNode = allocation.TryGetProperty("space_type", out JsonElement allocationType)
                ? allocationType
                : scheduled.ValueKind == JsonValueKind.Object &&
                  scheduled.TryGetProperty("space_type", out JsonElement scheduledType)
                    ? scheduledType : default;
            string spaceType = typeNode.ValueKind == JsonValueKind.String
                ? typeNode.GetString()!.Trim() : "room";
            JsonElement adjacency = allocation.TryGetProperty("adjacent_to", out JsonElement allocationAdjacency)
                ? allocationAdjacency
                : scheduled.ValueKind == JsonValueKind.Object &&
                  scheduled.TryGetProperty("adjacent_to", out JsonElement scheduledAdjacency)
                    ? scheduledAdjacency : default;
            JsonArray adjacent = adjacency.ValueKind == JsonValueKind.Array
                ? JsonNode.Parse(adjacency.GetRawText()) as JsonArray ?? new JsonArray()
                : new JsonArray();
            JsonElement entryNode = allocation.TryGetProperty("is_entry", out JsonElement allocationEntry)
                ? allocationEntry
                : scheduled.ValueKind == JsonValueKind.Object &&
                  scheduled.TryGetProperty("is_entry", out JsonElement scheduledEntry)
                    ? scheduledEntry : default;
            bool isEntry = entryNode.ValueKind == JsonValueKind.True;

            var room = new JsonObject
            {
                ["id"] = id,
                ["name"] = name,
                ["space_type"] = spaceType,
                ["is_entry"] = isEntry,
                ["adjacent_to"] = adjacent,
                ["rect"] = new JsonObject
                {
                    ["x_mm"] = x1,
                    ["y_mm"] = y1,
                    ["width_mm"] = x2 - x1,
                    ["depth_mm"] = y2 - y1
                },
                ["grid_ref"] = new JsonObject
                {
                    ["x_start"] = xs,
                    ["x_end"] = xe,
                    ["y_start"] = ys,
                    ["y_end"] = ye
                },
                ["dimension_status"] = "proposed"
            };
            foreach (string areaKey in new[] { "target_area_m2", "min_area_m2", "max_area_m2" })
            {
                JsonElement area = allocation.TryGetProperty(areaKey, out JsonElement allocatedArea)
                    ? allocatedArea
                    : scheduled.ValueKind == JsonValueKind.Object &&
                      scheduled.TryGetProperty(areaKey, out JsonElement scheduledArea)
                        ? scheduledArea : default;
                if (area.ValueKind == JsonValueKind.Number && area.TryGetDouble(out double areaValue))
                    room[areaKey] = areaValue;
            }
            rooms.Add(room);
        }

        var plan = new JsonObject
        {
            ["schema_version"] = "1.0.0",
            ["units"] = "mm",
            ["building_name"] = "NextAI Architectural Plan",
            ["building_type"] = GetText("building_type"),
            ["storey_name"] = "Ground Floor",
            ["envelope"] = new JsonObject { ["width_mm"] = width, ["depth_mm"] = depth },
            ["wall_height_mm"] = 3000,
            ["wall_thickness_mm"] = 200,
            ["roof"] = new JsonObject
            {
                ["type"] = GetText("roof_type"),
                ["pitch_degrees"] = GetText("roof_type").Equals("flat", StringComparison.OrdinalIgnoreCase) ? 0 : 25,
                ["thickness_mm"] = 150,
                ["overhang_mm"] = 300,
                ["ridge_direction"] = "x"
            },
            ["grid"] = gridNode.DeepClone(),
            ["rooms"] = rooms,
            ["openings"] = _brief.TryGetValue("opening_schedule", out JsonElement confirmedOpeningSchedule) &&
                confirmedOpeningSchedule.ValueKind == JsonValueKind.Array
                    ? JsonNode.Parse(confirmedOpeningSchedule.GetRawText()) as JsonArray ?? new JsonArray()
                    : new JsonArray(),
            ["warnings"] = new JsonArray(
                JsonValue.Create("Default wall height 3000 mm and wall thickness 200 mm are proposed assumptions; review them before native authoring.")
            )
        };
        return plan.ToJsonString(new JsonSerializerOptions { WriteIndented = false });
    }

    private string NormalizeGridRoomCoordinates(JsonElement plan)
    {
        JsonObject root = JsonNode.Parse(plan.GetRawText()) as JsonObject
            ?? throw new InvalidOperationException("The model returned an invalid floor-plan object.");
        JsonObject envelope = root["envelope"]?.AsObject()
            ?? throw new InvalidOperationException("The floor-plan envelope is missing.");
        double width = envelope["width_mm"]?.GetValue<double>()
            ?? throw new InvalidOperationException("The floor-plan width is missing.");
        double depth = envelope["depth_mm"]?.GetValue<double>()
            ?? throw new InvalidOperationException("The floor-plan depth is missing.");
        JsonArray rooms = root["rooms"]?.AsArray()
            ?? throw new InvalidOperationException("The floor-plan room list is missing.");
        bool gridMode = GetText("floor_layout_mode").Trim().ToLowerInvariant() is
            "grid" or "grid_based" or "site_grid" or "grid_allocation";
        if (gridMode)
        {
            if (!_brief.TryGetValue("grid_definition", out JsonElement confirmedGrid) ||
                confirmedGrid.ValueKind != JsonValueKind.Object ||
                !_brief.TryGetValue("grid_room_allocations", out JsonElement confirmedAllocations) ||
                confirmedAllocations.ValueKind != JsonValueKind.Array)
                throw new InvalidOperationException("The confirmed grid axes and room allocations are required before creating a grid-based floor plan.");
            JsonObject confirmedGridNode = JsonNode.Parse(confirmedGrid.GetRawText()) as JsonObject
                ?? throw new InvalidOperationException("The confirmed grid definition is invalid.");
            root["grid"] = confirmedGridNode.DeepClone();
            var programMetadataByRoom = new Dictionary<string, JsonElement>(StringComparer.OrdinalIgnoreCase);
            var roomAliasToName = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            if (_brief.TryGetValue("room_program", out JsonElement confirmedProgram) &&
                confirmedProgram.ValueKind == JsonValueKind.Array)
            {
                int scheduleIndex = 0;
                foreach (JsonElement scheduled in confirmedProgram.EnumerateArray())
                {
                    scheduleIndex++;
                    string key = scheduled.ValueKind == JsonValueKind.String
                        ? scheduled.GetString()?.Trim() ?? ""
                        : scheduled.ValueKind == JsonValueKind.Object &&
                          scheduled.TryGetProperty("name", out JsonElement scheduledName) &&
                          scheduledName.ValueKind == JsonValueKind.String
                            ? scheduledName.GetString()?.Trim() ?? "" : "";
                    if (key.Length == 0) continue;
                    roomAliasToName[key] = key;
                    if (scheduled.ValueKind == JsonValueKind.Object)
                        programMetadataByRoom[key] = scheduled;
                    string id = scheduled.ValueKind == JsonValueKind.Object &&
                        scheduled.TryGetProperty("id", out JsonElement scheduledId) &&
                        scheduledId.ValueKind == JsonValueKind.String &&
                        !string.IsNullOrWhiteSpace(scheduledId.GetString())
                            ? scheduledId.GetString()!.Trim()
                            : scheduled.ValueKind == JsonValueKind.String
                                ? "custom-space-" + scheduleIndex : "";
                    if (id.Length > 0)
                    {
                        if (roomAliasToName.ContainsKey(id) &&
                            !string.Equals(roomAliasToName[id], key, StringComparison.OrdinalIgnoreCase))
                            throw new InvalidOperationException("Room schedule contains an ambiguous grid allocation ID: " + id);
                        roomAliasToName[id] = key;
                        if (scheduled.ValueKind == JsonValueKind.Object)
                            programMetadataByRoom[id] = scheduled;
                    }
                }
            }
            var allocationByRoom = new Dictionary<string, JsonElement>(StringComparer.OrdinalIgnoreCase);
            foreach (JsonElement allocation in confirmedAllocations.EnumerateArray())
            {
                string rawId = allocation.TryGetProperty("room_id", out JsonElement roomIdNode) &&
                    roomIdNode.ValueKind == JsonValueKind.String ? roomIdNode.GetString()?.Trim() ?? "" :
                    allocation.TryGetProperty("room_name", out JsonElement nameNode) &&
                    nameNode.ValueKind == JsonValueKind.String ? nameNode.GetString()?.Trim() ?? "" :
                    allocation.TryGetProperty("name", out JsonElement allocationName) &&
                    allocationName.ValueKind == JsonValueKind.String ? allocationName.GetString()?.Trim() ?? "" : "";
                if (rawId.Length == 0)
                    throw new InvalidOperationException("Every grid allocation must identify its room by room_id or room_name.");
                if (!roomAliasToName.TryGetValue(rawId, out string? roomName))
                    throw new InvalidOperationException("Grid allocation refers to an unknown room ID or name: " + rawId);
                if (allocationByRoom.ContainsKey(roomName))
                    throw new InvalidOperationException("A room has more than one grid allocation: " + roomName);
                allocationByRoom.Add(roomName, allocation);
            }
            if (allocationByRoom.Count != rooms.Count)
                throw new InvalidOperationException("Provide one confirmed grid allocation for every requested room, with no omitted or extra rooms.");
            foreach (JsonNode? node in rooms)
            {
                JsonObject room = node?.AsObject()
                    ?? throw new InvalidOperationException("A floor-plan room is not an object.");
                string roomName = room["name"]?.GetValue<string>()?.Trim() ?? "";
                if (!allocationByRoom.TryGetValue(roomName, out JsonElement allocation))
                    throw new InvalidOperationException("No confirmed grid allocation was supplied for room '" + roomName + "'.");
                room["rect"] = null;
                room["grid_ref"] = new JsonObject
                {
                    ["x_start"] = allocation.GetProperty("x_start").GetString(),
                    ["x_end"] = allocation.GetProperty("x_end").GetString(),
                    ["y_start"] = allocation.GetProperty("y_start").GetString(),
                    ["y_end"] = allocation.GetProperty("y_end").GetString()
                };
                programMetadataByRoom.TryGetValue(roomName, out JsonElement confirmedMetadata);
                if (confirmedMetadata.ValueKind == JsonValueKind.Object &&
                    confirmedMetadata.TryGetProperty("id", out JsonElement confirmedId) &&
                    confirmedId.ValueKind == JsonValueKind.String)
                    room["id"] = confirmedId.GetString();
                else if (allocation.TryGetProperty("room_id", out JsonElement allocationRoomId) &&
                    allocationRoomId.ValueKind == JsonValueKind.String &&
                    !string.IsNullOrWhiteSpace(allocationRoomId.GetString()))
                    room["id"] = allocationRoomId.GetString();
                JsonElement effectiveType = allocation.TryGetProperty("space_type", out JsonElement allocationType)
                    ? allocationType
                    : confirmedMetadata.ValueKind == JsonValueKind.Object &&
                      confirmedMetadata.TryGetProperty("space_type", out JsonElement programType)
                        ? programType : default;
                if (effectiveType.ValueKind == JsonValueKind.String)
                    room["space_type"] = effectiveType.GetString();

                JsonElement effectiveAdjacent = allocation.TryGetProperty("adjacent_to", out JsonElement allocationAdjacent)
                    ? allocationAdjacent
                    : confirmedMetadata.ValueKind == JsonValueKind.Object &&
                      confirmedMetadata.TryGetProperty("adjacent_to", out JsonElement programAdjacent)
                        ? programAdjacent : default;
                if (effectiveAdjacent.ValueKind == JsonValueKind.Array)
                    room["adjacent_to"] = JsonNode.Parse(effectiveAdjacent.GetRawText());

                JsonElement effectiveEntry = allocation.TryGetProperty("is_entry", out JsonElement allocationEntry)
                    ? allocationEntry
                    : confirmedMetadata.ValueKind == JsonValueKind.Object &&
                      confirmedMetadata.TryGetProperty("is_entry", out JsonElement programEntry)
                        ? programEntry : default;
                if (effectiveEntry.ValueKind is JsonValueKind.True or JsonValueKind.False)
                    room["is_entry"] = effectiveEntry.GetBoolean();

                foreach (string areaKey in new[] { "target_area_m2", "min_area_m2", "max_area_m2" })
                {
                    JsonElement area = allocation.TryGetProperty(areaKey, out JsonElement allocationArea)
                        ? allocationArea
                        : confirmedMetadata.ValueKind == JsonValueKind.Object &&
                          confirmedMetadata.TryGetProperty(areaKey, out JsonElement programArea)
                            ? programArea : default;
                    if (area.ValueKind == JsonValueKind.Number)
                        room[areaKey] = area.GetDouble();
                }
            }
            root["grid"] = confirmedGridNode.DeepClone();
        }
        else
        {
            root["grid"] = null;
        }
        JsonObject? grid = root["grid"] as JsonObject;
        Dictionary<string, double>? xAxes = null;
        Dictionary<string, double>? yAxes = null;
        if (grid != null)
        {
            xAxes = ReadGridAxisMap(grid, "x_axes", width);
            yAxes = ReadGridAxisMap(grid, "y_axes", depth);
        }
        foreach (JsonNode? node in rooms)
        {
            JsonObject room = node?.AsObject()
                ?? throw new InvalidOperationException("A floor-plan room is not an object.");

            // Model-generated room rectangles are a design proposal, never
            // measured survey data. Only the user can promote them after review.
            room["dimension_status"] = "proposed";

            JsonObject? gridRef = room["grid_ref"] as JsonObject;
            JsonObject? rect = room["rect"] as JsonObject;
            if (gridRef == null)
            {
                if (rect == null)
                    throw new InvalidOperationException("Every room must supply rect geometry or grid_ref axes.");
                continue;
            }
            if (xAxes == null || yAxes == null)
                throw new InvalidOperationException("A room uses grid_ref but the floor plan has no grid definition.");
            string xs = gridRef["x_start"]?.GetValue<string>() ?? "";
            string xe = gridRef["x_end"]?.GetValue<string>() ?? "";
            string ys = gridRef["y_start"]?.GetValue<string>() ?? "";
            string ye = gridRef["y_end"]?.GetValue<string>() ?? "";
            if (!xAxes.TryGetValue(xs, out double x1) || !xAxes.TryGetValue(xe, out double x2) ||
                !yAxes.TryGetValue(ys, out double y1) || !yAxes.TryGetValue(ye, out double y2) ||
                x2 <= x1 || y2 <= y1)
                throw new InvalidOperationException("A room grid_ref uses unknown or reversed grid axes.");
            double resolvedWidth = x2 - x1;
            double resolvedDepth = y2 - y1;
            if (rect != null)
            {
                if (Math.Abs((rect["x_mm"]?.GetValue<double>() ?? double.NaN) - x1) > 1.0 ||
                    Math.Abs((rect["y_mm"]?.GetValue<double>() ?? double.NaN) - y1) > 1.0 ||
                    Math.Abs((rect["width_mm"]?.GetValue<double>() ?? double.NaN) - resolvedWidth) > 1.0 ||
                    Math.Abs((rect["depth_mm"]?.GetValue<double>() ?? double.NaN) - resolvedDepth) > 1.0)
                    throw new InvalidOperationException("A room rectangle conflicts with its stated grid-line allocation.");
            }
            else
            {
                room["rect"] = new JsonObject
                {
                    ["x_mm"] = x1,
                    ["y_mm"] = y1,
                    ["width_mm"] = resolvedWidth,
                    ["depth_mm"] = resolvedDepth
                };
            }
        }
        return root.ToJsonString(new JsonSerializerOptions { WriteIndented = false });
    }

    private string RunPlanScriptBridge(string floorPlanJson)
    {
        string root = LocatePlanScriptRoot();
        string bridgePath = System.IO.Path.Combine(root, "adapters", "universal-host", "planscript_bridge.mjs");
        string nodePath = Environment.GetEnvironmentVariable("NEXTAI_NODE_PATH");
        if (string.IsNullOrWhiteSpace(nodePath))
        {
            string packageRoot = Directory.GetParent(root)?.FullName ?? root;
            string bundledNode = System.IO.Path.Combine(packageRoot, "runtime", "NextAI", "bin", "node.exe");
            nodePath = File.Exists(bundledNode)
                ? bundledNode
                : (Environment.OSVersion.Platform == PlatformID.Win32NT ? "node.exe" : "node");
        }

        var options = new Dictionary<string, object?>
        {
            ["variants"] = 128,
            ["layout_mode"] = GetText("floor_layout_mode"),
            ["building_name"] = GetText("building_name"),
            ["building_type"] = GetText("building_type"),
            ["storey_name"] = "Ground Floor",
        };
        string optionsJson = JsonSerializer.Serialize(options);
        var startInfo = new ProcessStartInfo
        {
            FileName = nodePath,
            Arguments = QuoteProcessArgument(bridgePath) + " " + QuoteProcessArgument(optionsJson),
            WorkingDirectory = root,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
        };

        using var process = new Process { StartInfo = startInfo };
        try
        {
            if (!process.Start())
                throw new InvalidOperationException("The local PlanScript process did not start.");
        }
        catch (Exception ex) when (ex is System.ComponentModel.Win32Exception || ex is InvalidOperationException)
        {
            throw new InvalidOperationException(
                "The local PlanScript solver is required before a floor plan can be approved. " +
                "Install the bundled Node runtime or set NEXTAI_NODE_PATH, and set NEXTAI_ROOT to the Next3D runtime folder. " +
                "No native CAD/BIM changes were made. " + ex.Message, ex);
        }

        Task<string> stdoutTask = process.StandardOutput.ReadToEndAsync();
        Task<string> stderrTask = process.StandardError.ReadToEndAsync();
        process.StandardInput.Write(floorPlanJson);
        process.StandardInput.Close();
        if (!process.WaitForExit(180000))
        {
            try { process.Kill(); } catch { /* process may already have exited */ }
            throw new TimeoutException("The local PlanScript solver exceeded its 180-second design limit. No native changes were made.");
        }
        Task.WaitAll(new Task[] { stdoutTask, stderrTask }, 30000);
        string stdout = stdoutTask.Result;
        string stderr = stderrTask.Result;
        if (process.ExitCode != 0 || string.IsNullOrWhiteSpace(stdout))
        {
            string detail = string.IsNullOrWhiteSpace(stderr) ? "No solver diagnostic was returned." : stderr.Trim();
            throw new InvalidOperationException(
                "PlanScript could not produce a validated, fully reachable room layout. " +
                "The proposal has not been sent to the CAD/BIM host. " + detail);
        }

        JsonObject solved = JsonNode.Parse(stdout) as JsonObject
            ?? throw new InvalidOperationException("PlanScript returned an invalid JSON floor-plan result.");
        JsonObject requested = JsonNode.Parse(floorPlanJson) as JsonObject
            ?? throw new InvalidOperationException("The approved model floor plan is not a valid JSON object.");
        // The geometry solver is responsible for room arrangement only. It must
        // not silently discard the model's explicit, approval-bound opening plan.
        // Never substitute solver-invented opening candidates for the requested schedule.
        JsonArray requestedOpenings = requested["openings"] is JsonArray suppliedOpenings
            ? suppliedOpenings.DeepClone().AsArray()
            : new JsonArray();
        solved["openings"] = requestedOpenings;
        solved["native_openings_status"] = "proposed_for_native_host_validation";
        if (solved["solver_access"] is JsonObject access)
            access["native_doors_created"] = false;
        return solved.ToJsonString(new JsonSerializerOptions { WriteIndented = false });
    }

    private static string LocatePlanScriptRoot()
    {
        var candidates = new List<string>();
        string? configured = Environment.GetEnvironmentVariable("NEXTAI_ROOT");
        if (!string.IsNullOrWhiteSpace(configured))
            candidates.Add(System.IO.Path.GetFullPath(configured));

        DirectoryInfo? current = new DirectoryInfo(AppDomain.CurrentDomain.BaseDirectory);
        for (int depth = 0; current != null && depth < 9; depth++, current = current.Parent)
            candidates.Add(current.FullName);
        current = new DirectoryInfo(Directory.GetCurrentDirectory());
        for (int depth = 0; current != null && depth < 6; depth++, current = current.Parent)
            candidates.Add(current.FullName);

        foreach (string candidate in candidates.Distinct(StringComparer.OrdinalIgnoreCase))
        {
            string[] roots =
            {
                candidate,
                System.IO.Path.Combine(candidate, "solver-root")
            };
            foreach (string solverRoot in roots)
            {
                string bridge = System.IO.Path.Combine(solverRoot, "adapters", "universal-host", "planscript_bridge.mjs");
                string solver = System.IO.Path.Combine(solverRoot, "research", "vendor", "planscript", "dist", "index.js");
                string packageJson = System.IO.Path.Combine(solverRoot, "research", "vendor", "planscript", "package.json");
                if (File.Exists(bridge) && File.Exists(solver) && File.Exists(packageJson))
                    return solverRoot;
            }
        }
        throw new DirectoryNotFoundException(
            "The local PlanScript bundle was not found. Set NEXTAI_ROOT to a runtime folder containing " +
            "adapters/universal-host/planscript_bridge.mjs and research/vendor/planscript/dist/index.js. " +
            "The floor plan was not submitted to the native host.");
    }

    private static string QuoteProcessArgument(string value)
    {
        return "\"" + value.Replace("\\", "\\\\").Replace("\"", "\\\"") + "\"";
    }

    private static Dictionary<string, double> ReadGridAxisMap(JsonObject grid, string key, double limit)
    {
        JsonArray axes = grid[key]?.AsArray()
            ?? throw new InvalidOperationException("Grid definition is missing " + key + ".");
        if (axes.Count < 2)
            throw new InvalidOperationException("Each grid direction needs at least two axes.");
        var result = new Dictionary<string, double>(StringComparer.Ordinal);
        double previous = double.NegativeInfinity;
        foreach (JsonNode? node in axes)
        {
            JsonObject axis = node?.AsObject()
                ?? throw new InvalidOperationException("A grid axis must be an object.");
            string id = axis["id"]?.GetValue<string>()?.Trim() ?? "";
            double coordinate = axis["coordinate_mm"]?.GetValue<double>()
                ?? throw new InvalidOperationException("Grid axis coordinate_mm is required.");
            if (id.Length == 0 || result.ContainsKey(id) ||
                !IsFiniteNumber(coordinate) || coordinate < 0 || coordinate > limit ||
                coordinate <= previous)
                throw new InvalidOperationException("Grid labels must be unique and coordinates strictly increasing within the building envelope.");
            result.Add(id, coordinate);
            previous = coordinate;
        }
        return result;
    }

    private static bool IsFiniteNumber(double value) => !double.IsNaN(value) && !double.IsInfinity(value);

    private static double Clamp(double value, double minimum, double maximum)
        => Math.Max(minimum, Math.Min(maximum, value));

    private static readonly HashSet<string> AllowedBriefFields = new(StringComparer.Ordinal)
    {
        "schema_version", "building_type", "building_form", "storey_intent", "storeys", "space_program_mode",
        "residential_unit_count", "residential_unit_mix",
        "commercial_office_count", "commercial_office_size_mode",
        "commercial_office_sizes_m2", "additional_spaces", "door_count", "window_count", "opening_schedule",
        "room_program", "level_room_programs", "level_opening_counts",
        "scale_mode", "plot_dimensions_mm", "site_dimensions_mm",
        "vertical_circulation", "floor_to_floor_height_mm", "roof_type", "services_requested",
        "road_edge", "north_rotation_degrees", "jurisdiction", "preferred_layout",
        "floor_layout_mode", "grid_definition", "grid_room_allocations",
        "upper_floor_strategy", "upper_floor_envelope_mm", "upper_floor_floor_plate_mm",
        "level_vertical_dimensions", "level_floor_plates",
        "upper_floor_voids", "upper_floor_voids_confirmed",
        "floor_to_ceiling_openings", "floor_to_ceiling_openings_confirmed",
        "opening_placement_mode", "building_floor_plate", "level_grid_layouts",
        "plot_area_m2", "plot_aspect_ratio", "plot_area_shape_approved", "plot_dimensions_status"
    };

    private string? NextRequiredQuestion()
    {
        if (!HasText("building_type"))
            return "Is this a residential, commercial, industrial, mixed-use or another type of building?";
        if (!HasText("building_form"))
            return "What form should it take: detached house, apartment block, office block, shop, warehouse or another form?";
        if (!TryGetStoreyCount(out int storeyCount))
        {
            string storeyIntent = GetText("storey_intent").Trim().ToLowerInvariant();
            if (storeyIntent is "multi" or "upper_floors")
                return "How many storeys should the complete building have in total, including the ground floor? Give a whole number.";
            return "Is this a bungalow (ground floor only), or will it have upper floors? Several separate apartments on the ground floor can still be a bungalow.";
        }

        if (!HasText("space_program_mode"))
            return "Would you prefer guided room counts, or a custom layout where you name every space and assign each one to grid lines? Custom mode supports any mix of rooms, halls, stair cores, voids, offices and service spaces, without a fixed bedroom template. Answer guided or custom.";
        string programMode = GetText("space_program_mode").Trim().ToLowerInvariant();
        if (programMode is not ("guided" or "custom"))
            return "Choose guided room counts or custom named-space/grid layout.";

        string buildingType = GetText("building_type").Trim().ToLowerInvariant();
        if (programMode == "custom")
        {
            if (!HasValidCustomRoomProgram())
                return "List the distinct names of the spaces for this floor. You may include room types and optional target/minimum/maximum areas in square metres. You can name as few or as many as the floor requires (up to 500 per floor).";
        }
        else
        {
            if (buildingType is "residential" or "mixed_use")
            {
                if (!TryGetBriefInt("residential_unit_count", out int unitCount) || unitCount < 1)
                    return "How many separate homes or apartments should this floor contain?";
                if (!HasValidResidentialUnitMix(unitCount))
                    return "For each home type, tell me the quantity, bedrooms per unit, bathrooms per unit and separate guest toilets per unit. For example: three 2-bedroom apartments, each with 2 bathrooms and 1 separate WC.";
                if (!HasValidResidentialRoomBreakdown())
                    return "For each home type, specify how many bedrooms are master bedrooms, how many bathrooms are en-suite, how many sitting/living rooms and how many kitchens each home has. Include zero where none are required.";
            }

            if (buildingType is "commercial" or "mixed_use")
            {
                if (!TryGetBriefInt("commercial_office_count", out int officeCount) || officeCount < 1)
                    return "How many offices should the commercial floor contain?";
                string sizeMode = GetText("commercial_office_size_mode").Trim().ToLowerInvariant();
                if (sizeMode is not ("equal" or "individual"))
                    return "Should all offices be the same size, or should each office have its own specified size?";
                if (sizeMode == "individual" && !HasValidOfficeSizes(officeCount))
                    return $"Give the area in square metres for each of the {officeCount} offices, in order.";
            }
            if (buildingType is "industrial" or "other" && !HasNonEmptyArray("room_program"))
                return "List the principal spaces, work or production areas, support rooms and the quantity of each.";
        }

        if (!HasText("scale_mode"))
            return "Should I design to actual plot/building dimensions, or prepare a clearly marked schematic proposal?";

        string mode = GetText("scale_mode").ToLowerInvariant();
        if (mode is "scaled" or "to_scale" or "site_fitted" or "dimensioned")
        {
            if (!HasPositiveDimensions("plot_dimensions_mm"))
            {
                if (_brief.TryGetValue("plot_area_m2", out JsonElement areaNode) &&
                    areaNode.TryGetDouble(out double plotArea) && IsFiniteNumber(plotArea) && plotArea > 0)
                {
                    double aspect = 1.0;
                    if (_brief.TryGetValue("plot_aspect_ratio", out JsonElement aspectNode))
                    {
                        if (!aspectNode.TryGetDouble(out aspect) || !IsFiniteNumber(aspect) || aspect < 0.1 || aspect > 10)
                            return "Give a valid plot width/depth aspect ratio between 0.1 and 10, or leave it blank for a provisional square plot.";
                    }
                    double proposedWidth = Math.Sqrt(plotArea * aspect) * 1000.0;
                    double proposedDepth = Math.Sqrt(plotArea / aspect) * 1000.0;
                    if (proposedWidth < 1500 || proposedDepth < 1500 || proposedWidth > 100000 || proposedDepth > 100000)
                        return "The area/aspect ratio produces a plot outside the supported dimensions. Please provide measured plot width and depth.";
                    if (!_brief.TryGetValue("plot_area_shape_approved", out JsonElement approval) ||
                        approval.ValueKind != JsonValueKind.True)
                        return $"You supplied {plotArea:0.##} m² but not its shape. I can propose a rectangular boundary of {proposedWidth / 1000.0:0.##} m × {proposedDepth / 1000.0:0.##} m (aspect ratio {aspect:0.##}:1). This is a provisional assumption, not a survey. Approve this provisional shape, give a different aspect ratio, or provide measured width and depth.";
                    _brief["plot_dimensions_mm"] = JsonSerializer.SerializeToElement(new {
                        width_mm = Math.Round(proposedWidth, 3), depth_mm = Math.Round(proposedDepth, 3)
                    });
                    _brief["plot_dimensions_status"] = JsonSerializer.SerializeToElement("proposed_from_area");
                }
                else
                {
                    return "What is the actual land/plot size? You may give measured width × depth in metres or millimetres, or give total plot area in square metres and I will ask you to approve a provisional rectangular shape.";
                }
            }
            if (!HasPositiveDimensions("site_dimensions_mm"))
                return "What building footprint should fit inside that plot (width × depth)? State metres or millimetres; I will keep it separate from the land boundary.";
        }
        else if (!HasPositiveDimensions("site_dimensions_mm"))
        {
            return "What approximate building footprint width × depth should the schematic use? State metres or millimetres; room dimensions will be labelled proposed, not surveyed.";
        }

        string layoutMode = GetText("floor_layout_mode").Trim().ToLowerInvariant();
        if (layoutMode.Length == 0)
            return "How would you like to define room positions: room-by-room dimensions, or by allocating rooms between site/building grid lines (for example X axes A–B and Y axes 1–3)?";
        if (storeyCount > 1 && (layoutMode is "grid" or "grid_based" or "site_grid" or "grid_allocation"))
            return "For this multi-storey Autodesk workflow, use room_by_room for now so each floor can have its own independent room schedule and opening positions. The single-floor grid allocator must not be reused as if every floor had the same layout.";

        if (layoutMode is "grid" or "grid_based" or "site_grid" or "grid_allocation")
        {
            if (!HasValidGridDefinition())
                return "Give labelled X and Y grid axes with coordinates in millimetres measured from the lower-left origin of the approved building floor footprint (X=0, Y=0). Keep these floor-local coordinates separate from plot-boundary coordinates. Example: X: A=0, B=4000, C=8000; Y: 1=0, 2=5000, 3=10000.";
            if (!HasValidGridRoomAllocations())
                return "For every named space, identify its room ID/name, X start/end axes and Y start/end axes. You may give target/minimum/maximum area in m², mark the entrance space, and name spaces that must share a wall (adjacent_to). Example: Central Dog-leg Stair Core: X B–C, Y 2–3, adjacent_to [Family Lounge, Upper Hall]. Include each scheduled space exactly once.";
        }
        else if (layoutMode is not ("room_by_room" or "dimensions" or "freeform"))
            return "Choose room_by_room dimensions or grid_based room allocation.";

        string buildingForm = GetText("building_form").ToLowerInvariant();
        bool multipleUnits =
            (TryGetBriefInt("residential_unit_count", out int circulationUnitCount) && circulationUnitCount > 1) ||
            (TryGetBriefInt("commercial_office_count", out int circulationOfficeCount) && circulationOfficeCount > 1);
        bool needsVerticalCirculationBrief =
            storeyCount > 1 || multipleUnits ||
            buildingForm.IndexOf("apartment", StringComparison.OrdinalIgnoreCase) >= 0 ||
            buildingForm.IndexOf("block", StringComparison.OrdinalIgnoreCase) >= 0 ||
            buildingForm.IndexOf("duplex", StringComparison.OrdinalIgnoreCase) >= 0;
        if (needsVerticalCirculationBrief && !HasVerticalCirculationAnswer())
            return "Should this building have a staircase, a lift, both or neither? For the current AutoCAD/Revit native plan-detail path, choose straight, Nigerian dog-leg or open-well half-turn, and say where it should sit. L-shaped and spiral stair elements are not silently substituted.";

        bool stairsRequested = _brief.TryGetValue("vertical_circulation", out JsonElement circulation) &&
            circulation.ValueKind == JsonValueKind.Object &&
            circulation.TryGetProperty("stairs", out JsonElement hasStairs) &&
            hasStairs.ValueKind == JsonValueKind.True;
        if (storeyCount > 1 && !stairsRequested)
            return "A multi-storey architectural building must include a staircase connecting its levels. A lift can be added as well, but it does not replace the staircase.";
        if (stairsRequested &&
            (!circulation.TryGetProperty("stair_type", out JsonElement stairType) ||
             stairType.ValueKind != JsonValueKind.String || string.IsNullOrWhiteSpace(stairType.GetString())))
            return "Choose straight, Nigerian dog-leg or open-well half-turn for the current AutoCAD/Revit native plan-detail path.";
        if (stairsRequested &&
            (!circulation.TryGetProperty("stair_location", out JsonElement stairLocation) ||
             stairLocation.ValueKind != JsonValueKind.String || string.IsNullOrWhiteSpace(stairLocation.GetString())))
            return "Where should the staircase be located in the floor plan? For example, centrally, along one side or near the entrance.";
        if (stairsRequested &&
            (!circulation.TryGetProperty("stair_preference", out JsonElement stairPreference) ||
             stairPreference.ValueKind != JsonValueKind.String || string.IsNullOrWhiteSpace(stairPreference.GetString())))
            return "After comparing the proposed footprints and landings, choose straight, Nigerian dog-leg or open-well half-turn. Dog-leg and open-well half-turn are separate alternatives.";
        if (stairsRequested &&
            (!circulation.TryGetProperty("stair_width_mm", out JsonElement stairWidth) ||
             !stairWidth.TryGetDouble(out double clearStairWidth) || clearStairWidth < 800 || clearStairWidth > 3000))
            return "What clear staircase width do you require in millimetres? Give a value from 800 to 3,000 mm, or ask me to propose a value for your jurisdiction.";
        if (stairsRequested &&
            (!HasValue("floor_to_floor_height_mm") ||
             !_brief["floor_to_floor_height_mm"].TryGetDouble(out double storeyHeight) ||
             storeyHeight < 2000 || storeyHeight > 8000))
            return "What is the ground-floor-to-first-floor finished-level height in millimetres? This is the floor-to-floor distance for stair riser calculations, not the clear floor-to-ceiling height.";

        if (!HasValidLevelVerticalDimensions(storeyCount))
            return "For every storey, give floor-to-floor height, clear floor-to-ceiling height, slab thickness and any ceiling/services zone separately. For example, ground floor 4,800 mm floor-to-floor with 4,300 mm clear ceiling; first floor 3,300 mm floor-to-floor with 3,000 mm clear ceiling. Include each level by name and do not use one height for every floor.";

        if (storeyCount > 1 && !HasValidLevelFloorPlates(storeyCount))
            return "Define each floor plate separately relative to the building footprint: level name, x/y offset, width and depth. The first floor may be smaller, shifted or set back. Keep the upper stair landing opening inside the upper floor plate.";

        if (storeyCount > 1 && !HasText("upper_floor_strategy"))
            return "Should the upper floor be derived from the approved ground floor and edited, use a new arrangement in the same footprint, or create an independently designed upper floor with its own room schedule and possibly a different/set-back footprint?";
        if (storeyCount > 1 && !HasValidLevelRoomPrograms(storeyCount))
            return "Give a separate room schedule for every level, using the exact level_id values already supplied. List the rooms on Ground Floor, First Floor and every upper floor independently; the upper floor may have fewer rooms, different uses and different areas.";
        if (storeyCount > 1 && !HasValidLevelOpeningCounts(storeyCount))
            return "For every level, state its own door count and window count. Do not give one total for the whole building; include each floor's level_id, door_count and window_count.";
        if (storeyCount == 1 && (!TryGetBriefInt("door_count", out int oneFloorDoors) || oneFloorDoors < 0 || oneFloorDoors > 120))
            return "How many doors should this floor plan contain? Give the total number, including entrance and internal doors.";
        if (storeyCount == 1 && (!TryGetBriefInt("window_count", out int oneFloorWindows) || oneFloorWindows < 0 || oneFloorWindows > 120))
            return "How many windows should this floor plan contain? Give the total number; I will propose wall positions and dimensions for approval unless you provide them.";

        if (!HasText("roof_type"))
            return "What roof form do you want: flat, gable, hip, shed, mansard or another type?";
        if (storeyCount > 1 && !HasConfirmedArray("upper_floor_voids", "upper_floor_voids_confirmed"))
            return "Are there double-height or open-to-below spaces? List each void by the storeys it spans and its position/dimensions. If there are none, explicitly confirm an empty upper_floor_voids list.";
        if (!HasConfirmedArray("floor_to_ceiling_openings", "floor_to_ceiling_openings_confirmed"))
            return "Are any floor-to-ceiling windows, glazed doors or curtain-wall sections required? Specify storey, wall, width, sill height and opening height. If none are required, explicitly confirm an empty floor_to_ceiling_openings list.";
        if (!TryGetBriefInt("door_count", out int requestedDoors) || requestedDoors < 0 || requestedDoors > 120)
            return "How many doors should this floor plan contain? Give the total number, including entrance and internal doors.";
        if (!TryGetBriefInt("window_count", out int requestedWindows) || requestedWindows < 0 || requestedWindows > 120)
            return "How many windows should this floor plan contain? Give the total number; I will propose wall positions and dimensions for approval unless you provide them.";
        if (!HasNonEmptyArray("services_requested"))
            return "Which drawing packages should follow the layout: architectural only, or also electrical, mechanical and plumbing? You can request any combination.";
        if (RequestsEngineeringServices() && !HasText("jurisdiction"))
            return "Which country/state and building-code jurisdiction should govern the electrical, mechanical and plumbing design?";

        return null;
    }


    private static readonly Regex DimensionPairPattern = new(
        @"(?<w>\d+(?:[.,]\d+)?)\s*(?<wu>mm|cm|m(?:etres?|eters?)?)?\s*(?:x|×|by)\s*(?<d>\d+(?:[.,]\d+)?)\s*(?<du>mm|cm|m(?:etres?|eters?)?)?",
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

    private static readonly Regex PlotAreaPattern = new(
        @"\b(?:plot|land|site|property)\s+(?:area|size)?\s*(?:is|of|:)?\s*(?<area>\d+(?:[.,]\d+)?)\s*(?:m2|m²|sqm|square\s+met(?:re|er)s?)\b",
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
    private static readonly Regex PlotAspectRatioPattern = new(
        @"\b(?:plot\s+)?aspect\s+ratio\s*(?:is|of|:)?\s*(?<width>\d+(?:[.,]\d+)?)\s*[:/]\s*(?<depth>\d+(?:[.,]\d+)?)\b",
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

    private Dictionary<string, JsonElement> CaptureKnownDimensions(string message)
    {
        var captured = new Dictionary<string, JsonElement>(StringComparer.Ordinal);

        Match plotAreaMatch = PlotAreaPattern.Match(message);
        if (plotAreaMatch.Success &&
            double.TryParse(plotAreaMatch.Groups["area"].Value.Replace(',', '.'),
                NumberStyles.Float, CultureInfo.InvariantCulture, out double plotArea) &&
            IsFiniteNumber(plotArea) && plotArea > 0)
            captured["plot_area_m2"] = JsonSerializer.SerializeToElement(plotArea);

        Match ratioMatch = PlotAspectRatioPattern.Match(message);
        if (ratioMatch.Success &&
            double.TryParse(ratioMatch.Groups["width"].Value.Replace(',', '.'),
                NumberStyles.Float, CultureInfo.InvariantCulture, out double aspectWidth) &&
            double.TryParse(ratioMatch.Groups["depth"].Value.Replace(',', '.'),
                NumberStyles.Float, CultureInfo.InvariantCulture, out double aspectDepth) &&
            aspectWidth > 0 && aspectDepth > 0 &&
            IsFiniteNumber(aspectWidth) && IsFiniteNumber(aspectDepth))
            captured["plot_aspect_ratio"] = JsonSerializer.SerializeToElement(aspectWidth / aspectDepth);
        foreach (Match match in DimensionPairPattern.Matches(message))
        {
            string firstUnit = match.Groups["wu"].Value;
            string secondUnit = match.Groups["du"].Value;
            string commonUnit = firstUnit.Length > 0 ? firstUnit : secondUnit;
            if (commonUnit.Length == 0)
                continue;
            if (!TryConvertDimension(match.Groups["w"].Value, firstUnit.Length > 0 ? firstUnit : commonUnit, out double widthMm) ||
                !TryConvertDimension(match.Groups["d"].Value, secondUnit.Length > 0 ? secondUnit : commonUnit, out double depthMm))
                continue;
            if (widthMm < 1500 || widthMm > 100000 || depthMm < 1500 || depthMm > 100000)
                continue;

            int beforeStart = Math.Max(0, match.Index - 55);
            int afterEnd = Math.Min(message.Length, match.Index + match.Length + 55);
            string context = message.Substring(beforeStart, match.Index - beforeStart) +
                " " + message.Substring(match.Index + match.Length, afterEnd - match.Index - match.Length);
            string key = "";
            if (Regex.IsMatch(context, @"\b(plot|land|property|site\s+boundary)\b", RegexOptions.IgnoreCase))
                key = "plot_dimensions_mm";
            else if (Regex.IsMatch(context, @"\b(footprint|floor\s*plan|building\s+(size|dimensions)|building\s+should\s+be)\b", RegexOptions.IgnoreCase))
                key = "site_dimensions_mm";
            if (key.Length == 0)
                continue;

            captured[key] = JsonSerializer.SerializeToElement(new { width_mm = widthMm, depth_mm = depthMm });
            if (key == "plot_dimensions_mm")
                captured["plot_dimensions_status"] = JsonSerializer.SerializeToElement("confirmed");
        }
        foreach (var item in captured)
            _brief[item.Key] = item.Value;
        return captured;
    }

    private static bool TryConvertDimension(string raw, string unit, out double millimetres)
    {
        millimetres = 0;
        if (!double.TryParse(raw.Replace(',', '.'), NumberStyles.Float, CultureInfo.InvariantCulture, out double value) ||
            !IsFiniteNumber(value) || value <= 0)
            return false;
        string normalized = unit.Trim().ToLowerInvariant();
        double factor = normalized switch
        {
            "mm" => 1.0,
            "cm" => 10.0,
            "m" or "metre" or "metres" or "meter" or "meters" => 1000.0,
            _ => 0.0
        };
        if (factor <= 0) return false;
        millimetres = value * factor;
        return IsFiniteNumber(millimetres);
    }

    private bool TryGetBriefInt(string key, out int result)
    {
        result = 0;
        if (!_brief.TryGetValue(key, out JsonElement value)) return false;
        if (value.ValueKind == JsonValueKind.Number) return value.TryGetInt32(out result);
        return value.ValueKind == JsonValueKind.String && int.TryParse(value.GetString(), out result);
    }

    private static bool TryReadInt(JsonElement element, string key, out int result)
    {
        result = 0;
        if (!element.TryGetProperty(key, out JsonElement value)) return false;
        if (value.ValueKind == JsonValueKind.Number) return value.TryGetInt32(out result);
        return value.ValueKind == JsonValueKind.String && int.TryParse(value.GetString(), out result);
    }

    private bool HasPositiveDimensions(string key)
    {
        return _brief.TryGetValue(key, out JsonElement dims) &&
            dims.ValueKind == JsonValueKind.Object &&
            dims.TryGetProperty("width_mm", out JsonElement width) && width.TryGetDouble(out double w) && w > 0 &&
            dims.TryGetProperty("depth_mm", out JsonElement depth) && depth.TryGetDouble(out double d) && d > 0;
    }

    private bool HasValidResidentialUnitMix(int expectedCount)
    {
        if (!_brief.TryGetValue("residential_unit_mix", out JsonElement mix) ||
            mix.ValueKind != JsonValueKind.Array || mix.GetArrayLength() == 0)
            return false;
        int total = 0;
        foreach (JsonElement item in mix.EnumerateArray())
        {
            if (item.ValueKind != JsonValueKind.Object ||
                !TryReadInt(item, "quantity", out int quantity) ||
                !TryReadInt(item, "bedrooms", out int bedrooms) ||
                !TryReadInt(item, "bathrooms", out int bathrooms) ||
                !TryReadInt(item, "separate_toilets", out int toilets) ||
                quantity < 1 || bedrooms < 0 || bathrooms < 0 || toilets < 0)
                return false;
            total += quantity;
        }
        return total == expectedCount;
    }

    private bool HasValidResidentialRoomBreakdown()
    {
        if (!_brief.TryGetValue("residential_unit_mix", out JsonElement mix) ||
            mix.ValueKind != JsonValueKind.Array || mix.GetArrayLength() == 0)
            return false;
        foreach (JsonElement item in mix.EnumerateArray())
        {
            if (!TryReadInt(item, "bedrooms", out int bedrooms) ||
                !TryReadInt(item, "bathrooms", out int bathrooms) ||
                !TryReadInt(item, "master_bedrooms", out int masters) ||
                !TryReadInt(item, "ensuite_bathrooms", out int ensuites) ||
                !TryReadInt(item, "living_areas", out int livingAreas) ||
                !TryReadInt(item, "kitchens", out int kitchens))
                return false;
            if (masters < 0 || masters > bedrooms || ensuites < 0 || ensuites > bathrooms ||
                livingAreas < 1 || kitchens < 1)
                return false;
        }
        return true;
    }

    private bool HasValidOfficeSizes(int expectedCount)
    {
        if (!_brief.TryGetValue("commercial_office_sizes_m2", out JsonElement sizes) ||
            sizes.ValueKind != JsonValueKind.Array || sizes.GetArrayLength() != expectedCount)
            return false;
        foreach (JsonElement size in sizes.EnumerateArray())
            if (!size.TryGetDouble(out double area) || !IsFiniteNumber(area) || area <= 0)
                return false;
        return true;
    }


    private bool HasValidLevelVerticalDimensions(int expectedLevels)
    {
        if (!_brief.TryGetValue("level_vertical_dimensions", out JsonElement levels) ||
            levels.ValueKind != JsonValueKind.Array || levels.GetArrayLength() != expectedLevels)
            return false;
        var ids = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        int index = 0;
        foreach (JsonElement level in levels.EnumerateArray())
        {
            index++;
            if (level.ValueKind != JsonValueKind.Object ||
                !level.TryGetProperty("level_id", out JsonElement idNode) ||
                idNode.ValueKind != JsonValueKind.String ||
                string.IsNullOrWhiteSpace(idNode.GetString()) || !ids.Add(idNode.GetString()!))
                return false;
            if (!TryLevelValue(level, "floor_to_floor_height_mm", out double floorToFloor) ||
                !TryLevelValue(level, "clear_ceiling_height_mm", out double clearCeiling) ||
                !TryLevelValue(level, "slab_thickness_mm", out double slab))
                return false;
            double serviceZone = 0;
            if (level.TryGetProperty("ceiling_service_zone_mm", out JsonElement zoneNode) &&
                (!zoneNode.TryGetDouble(out serviceZone) || !IsFiniteNumber(serviceZone)))
                return false;
            if (floorToFloor < 2000 || floorToFloor > 20000 ||
                clearCeiling < 1800 || clearCeiling > 15000 ||
                slab < 0 || slab > 1500 || serviceZone < 0 || serviceZone > 3000 ||
                clearCeiling + slab + serviceZone > floorToFloor + 1e-6)
                return false;
            if (index == 1 && _brief.TryGetValue("floor_to_floor_height_mm", out JsonElement stairHeight) &&
                stairHeight.TryGetDouble(out double firstStoreyHeight) &&
                Math.Abs(firstStoreyHeight - floorToFloor) > 1.0)
                return false;
        }
        return true;
    }

    private static bool TryLevelValue(JsonElement level, string key, out double value)
    {
        value = 0;
        return level.TryGetProperty(key, out JsonElement node) &&
            node.ValueKind == JsonValueKind.Number && node.TryGetDouble(out value) &&
            IsFiniteNumber(value);
    }

    private bool HasValidLevelFloorPlates(int expectedLevels)
    {
        if (!_brief.TryGetValue("level_floor_plates", out JsonElement plates) ||
            plates.ValueKind != JsonValueKind.Array || plates.GetArrayLength() != expectedLevels ||
            !HasPositiveDimensions("site_dimensions_mm"))
            return false;
        double siteWidth = _brief["site_dimensions_mm"].GetProperty("width_mm").GetDouble();
        double siteDepth = _brief["site_dimensions_mm"].GetProperty("depth_mm").GetDouble();
        var ids = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (JsonElement plate in plates.EnumerateArray())
        {
            if (plate.ValueKind != JsonValueKind.Object ||
                !plate.TryGetProperty("level_id", out JsonElement idNode) ||
                idNode.ValueKind != JsonValueKind.String ||
                string.IsNullOrWhiteSpace(idNode.GetString()) || !ids.Add(idNode.GetString()!))
                return false;
            if (!TryLevelValue(plate, "x_mm", out double x) ||
                !TryLevelValue(plate, "y_mm", out double y) ||
                !TryLevelValue(plate, "width_mm", out double width) ||
                !TryLevelValue(plate, "depth_mm", out double depth))
                return false;
            if (x < 0 || y < 0 || width <= 0 || depth <= 0 ||
                x + width > siteWidth + 1e-6 || y + depth > siteDepth + 1e-6)
                return false;
        }
        return true;
    }


    private bool HasValidLevelRoomPrograms(int expectedLevels)
    {
        if (!_brief.TryGetValue("level_room_programs", out JsonElement schedules) ||
            schedules.ValueKind != JsonValueKind.Array || schedules.GetArrayLength() != expectedLevels ||
            !_brief.TryGetValue("level_vertical_dimensions", out JsonElement levels) ||
            levels.ValueKind != JsonValueKind.Array || levels.GetArrayLength() != expectedLevels)
            return false;
        var requiredIds = new HashSet<string>(
            levels.EnumerateArray().Select(level =>
                level.TryGetProperty("level_id", out JsonElement id) ? id.GetString() ?? "" : ""),
            StringComparer.OrdinalIgnoreCase);
        var seenIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (JsonElement schedule in schedules.EnumerateArray())
        {
            if (!schedule.TryGetProperty("level_id", out JsonElement idNode) ||
                idNode.ValueKind != JsonValueKind.String ||
                string.IsNullOrWhiteSpace(idNode.GetString()) ||
                !requiredIds.Contains(idNode.GetString()!) ||
                !seenIds.Add(idNode.GetString()!) ||
                !schedule.TryGetProperty("rooms", out JsonElement rooms) ||
                rooms.ValueKind != JsonValueKind.Array || rooms.GetArrayLength() is < 1 or > 500)
                return false;
            var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (JsonElement room in rooms.EnumerateArray())
            {
                string name = room.ValueKind == JsonValueKind.String
                    ? room.GetString() ?? ""
                    : room.ValueKind == JsonValueKind.Object &&
                      room.TryGetProperty("name", out JsonElement nameNode) &&
                      nameNode.ValueKind == JsonValueKind.String
                        ? nameNode.GetString() ?? ""
                        : "";
                if (string.IsNullOrWhiteSpace(name) || !names.Add(name.Trim()))
                    return false;
            }
        }
        return seenIds.SetEquals(requiredIds);
    }

    private bool HasValidLevelOpeningCounts(int expectedLevels)
    {
        if (!_brief.TryGetValue("level_opening_counts", out JsonElement counts) ||
            counts.ValueKind != JsonValueKind.Array || counts.GetArrayLength() != expectedLevels ||
            !_brief.TryGetValue("level_vertical_dimensions", out JsonElement levels) ||
            levels.ValueKind != JsonValueKind.Array || levels.GetArrayLength() != expectedLevels)
            return false;
        var requiredIds = new HashSet<string>(
            levels.EnumerateArray().Select(level =>
                level.TryGetProperty("level_id", out JsonElement id) ? id.GetString() ?? "" : ""),
            StringComparer.OrdinalIgnoreCase);
        var seenIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (JsonElement item in counts.EnumerateArray())
        {
            if (!item.TryGetProperty("level_id", out JsonElement idNode) ||
                idNode.ValueKind != JsonValueKind.String ||
                string.IsNullOrWhiteSpace(idNode.GetString()) ||
                !requiredIds.Contains(idNode.GetString()!) ||
                !seenIds.Add(idNode.GetString()!) ||
                !TryReadInt(item, "door_count", out int doors) ||
                !TryReadInt(item, "window_count", out int windows) ||
                doors < 0 || doors > 120 || windows < 0 || windows > 120)
                return false;
        }
        return seenIds.SetEquals(requiredIds);
    }

    private bool HasVerticalCirculationAnswer()
    {
        return _brief.TryGetValue("vertical_circulation", out JsonElement circulation) &&
            circulation.ValueKind == JsonValueKind.Object &&
            circulation.TryGetProperty("stairs", out JsonElement stairs) &&
            stairs.ValueKind is JsonValueKind.True or JsonValueKind.False &&
            circulation.TryGetProperty("elevator", out JsonElement elevator) &&
            elevator.ValueKind is JsonValueKind.True or JsonValueKind.False;
    }

    private bool HasValidVerticalCirculation()
    {
        return _brief.TryGetValue("vertical_circulation", out JsonElement circulation) &&
            circulation.ValueKind == JsonValueKind.Object &&
            ((circulation.TryGetProperty("stairs", out JsonElement stairs) && stairs.ValueKind == JsonValueKind.True) ||
             (circulation.TryGetProperty("elevator", out JsonElement elevator) && elevator.ValueKind == JsonValueKind.True));
    }

    private bool RequestsEngineeringServices()
    {
        return _brief.TryGetValue("services_requested", out JsonElement services) &&
            services.ValueKind == JsonValueKind.Array &&
            services.EnumerateArray().Any(item =>
                item.ValueKind == JsonValueKind.String &&
                item.GetString() is string value &&
                value is "electrical" or "mechanical" or "plumbing");
    }

    private void EnsureRoomProgramFromStructuredBrief()
    {
        if (string.Equals(GetText("space_program_mode"), "custom", StringComparison.OrdinalIgnoreCase))
            return;
        bool hasStructuredProgram =
            _brief.TryGetValue("residential_unit_mix", out JsonElement structuredMix) &&
            structuredMix.ValueKind == JsonValueKind.Array ||
            _brief.TryGetValue("commercial_office_count", out JsonElement structuredOffices) &&
            structuredOffices.ValueKind == JsonValueKind.Number;
        if (!hasStructuredProgram && HasNonEmptyArray("room_program")) return;
        var names = new List<string>();
        void Add(string name)
        {
            name = name.Trim();
            if (name.Length > 0 && !names.Contains(name, StringComparer.OrdinalIgnoreCase))
                names.Add(name);
        }

        if (_brief.TryGetValue("residential_unit_mix", out JsonElement mix) &&
            mix.ValueKind == JsonValueKind.Array)
        {
            int unitNumber = 0;
            foreach (JsonElement item in mix.EnumerateArray())
            {
                if (!TryReadInt(item, "quantity", out int quantity) || quantity < 1) continue;
                int bedrooms = TryReadInt(item, "bedrooms", out int b) ? b : 0;
                int masters = TryReadInt(item, "master_bedrooms", out int m) ? m : 0;
                int bathrooms = TryReadInt(item, "bathrooms", out int ba) ? ba : 0;
                int ensuites = TryReadInt(item, "ensuite_bathrooms", out int en) ? en : 0;
                int toilets = TryReadInt(item, "separate_toilets", out int wc) ? wc : 0;
                int livingAreas = TryReadInt(item, "living_areas", out int la) ? la : 1;
                int kitchens = TryReadInt(item, "kitchens", out int k) ? k : 1;
                for (int copy = 0; copy < quantity; copy++)
                {
                    unitNumber++;
                    string prefix = TryGetStoreyCount(out _) && GetText("building_form").IndexOf("detached", StringComparison.OrdinalIgnoreCase) >= 0 &&
                        unitNumber == 1 && quantity == 1 ? "House" : $"Apartment {unitNumber}";
                    if (item.TryGetProperty("unit_label", out JsonElement label) &&
                        label.ValueKind == JsonValueKind.String && !string.IsNullOrWhiteSpace(label.GetString()))
                        prefix = $"{label.GetString()} {unitNumber}";
                    for (int i = 1; i <= masters; i++) Add($"{prefix} — Master Bedroom {i}");
                    for (int i = masters + 1; i <= bedrooms; i++) Add($"{prefix} — Bedroom {i}");
                    for (int i = 1; i <= ensuites; i++) Add($"{prefix} — En-suite Bathroom {i}");
                    for (int i = 1; i <= bathrooms - ensuites; i++) Add($"{prefix} — Shared Bathroom {i}");
                    for (int i = 1; i <= toilets; i++) Add($"{prefix} — Guest WC {i}");
                    for (int i = 1; i <= livingAreas; i++) Add($"{prefix} — Sitting Room {i}");
                    for (int i = 1; i <= kitchens; i++) Add($"{prefix} — Kitchen {i}");
                }
            }
        }

        if (TryGetBriefInt("commercial_office_count", out int offices))
            for (int i = 1; i <= offices; i++) Add($"Office {i}");

        if (_brief.TryGetValue("additional_spaces", out JsonElement extra) &&
            extra.ValueKind == JsonValueKind.Array)
            foreach (JsonElement item in extra.EnumerateArray())
                if (item.ValueKind == JsonValueKind.String) Add(item.GetString() ?? "");

        if (names.Count > 0)
            _brief["room_program"] = JsonSerializer.SerializeToElement(names);
    }

        private bool TryGetStoreyCount(out int count)
    {
        count = 0;
        if (!_brief.TryGetValue("storeys", out JsonElement value))
        {
            // Storey intent is confirmed separately from the total storey count.
            // Apartment count is intentionally never used to infer this value.
            string intent = GetText("storey_intent").Trim().ToLowerInvariant();
            if (intent is "single" or "bungalow")
            {
                count = 1;
                return true;
            }
            if (intent is "multi" or "upper_floors")
                return false;
            string form = GetText("building_form").Trim();
            if (form.IndexOf("bungalow", StringComparison.OrdinalIgnoreCase) >= 0)
            {
                count = 1;
                return true;
            }
            return false;
        }
        bool parsed = value.ValueKind == JsonValueKind.Number && value.TryGetInt32(out count);
        if (!parsed && value.ValueKind == JsonValueKind.String)
            parsed = int.TryParse(value.GetString(), out count);
        if (!parsed || count < 1 || count > 100)
            return false;

        string confirmedIntent = GetText("storey_intent").Trim().ToLowerInvariant();
        if ((confirmedIntent is "single" or "bungalow") && count != 1)
            return false;
        if ((confirmedIntent is "multi" or "upper_floors") && count < 2)
            return false;
        return true;
    }

    private bool HasConfirmedArray(string scheduleKey, string confirmationKey) =>
        _brief.TryGetValue(scheduleKey, out JsonElement schedule) &&
        schedule.ValueKind == JsonValueKind.Array &&
        _brief.TryGetValue(confirmationKey, out JsonElement confirmed) &&
        confirmed.ValueKind == JsonValueKind.True;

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
        if (!HasPositiveDimensions("site_dimensions_mm"))
            throw new InvalidOperationException("A confirmed building footprint is required before a floor plan can be approved.");
        JsonElement confirmedFootprint = _brief["site_dimensions_mm"];
        double confirmedWidth = ReadNumber(confirmedFootprint, "width_mm", 1500, 100000);
        double confirmedDepth = ReadNumber(confirmedFootprint, "depth_mm", 1500, 100000);
        if (Math.Abs(width - confirmedWidth) > 1.0 || Math.Abs(depth - confirmedDepth) > 1.0)
            throw new InvalidOperationException("The model-generated envelope does not match the building footprint you confirmed. No native model changes were made.");
        _ = ReadNumber(plan, "wall_height_mm", 2000, 10000);
        _ = ReadNumber(plan, "wall_thickness_mm", 50, 1000);
        ValidateRoofSpec(plan.GetProperty("roof"), GetText("roof_type"));
        if (HasNonEmptyArray("floor_to_ceiling_openings"))
            throw new InvalidOperationException(
                "This native floor-plan slice does not yet author verified floor-to-ceiling glazing in the active CAD/BIM host. " +
                "The confirmed glazing schedule is preserved, but no drawing will be generated until native window/curtain-wall placement is implemented and validated.");
        if (plan.TryGetProperty("openings", out JsonElement openings) &&
            openings.ValueKind == JsonValueKind.Array && openings.GetArrayLength() > 0 &&
            !string.Equals(_hostId, "autocad", StringComparison.OrdinalIgnoreCase) &&
            !string.Equals(_hostId, "freecad", StringComparison.OrdinalIgnoreCase) &&
            !string.Equals(_hostId, "revit", StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException(
                "This opening operation is currently enabled for AutoCAD 2D plan symbols, FreeCAD Arch hosted objects and Revit hosted family instances. BIMCraft remains gated until its live native door/window command path passes acceptance.");
        JsonElement rooms = plan.GetProperty("rooms");
        if (rooms.ValueKind != JsonValueKind.Array || rooms.GetArrayLength() is < 1 or > 500)
            throw new InvalidOperationException("The proposed plan must contain between 1 and 500 named spaces.");
        if (_brief.TryGetValue("room_program", out JsonElement confirmedRoomProgram) &&
            confirmedRoomProgram.ValueKind == JsonValueKind.Array &&
            rooms.GetArrayLength() != confirmedRoomProgram.GetArrayLength())
            throw new InvalidOperationException(
                $"The proposed plan contains {rooms.GetArrayLength()} rooms, but the confirmed brief requires {confirmedRoomProgram.GetArrayLength()}.");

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
            foreach (var other in rectangles)
            {
                double overlapX = Math.Min(x + w, other.X + other.W) - Math.Max(x, other.X);
                double overlapY = Math.Min(y + d, other.Y + other.D) - Math.Max(y, other.Y);
                if (overlapX > 1e-6 && overlapY > 1e-6)
                    throw new InvalidOperationException($"Rooms '{name}' and '{other.Name}' overlap.");
            }
            string dimensionStatus = room.GetProperty("dimension_status").GetString() ?? "";
            if (dimensionStatus != "proposed")
                throw new InvalidOperationException($"Room '{name}' contains dimensions marked measured without a room-specific user measurement. All inferred room dimensions must be proposed.");
            rectangles.Add((name, x, y, w, d));
        }

        ValidateOpeningSchedule(plan, rooms, ReadNumber(plan, "wall_height_mm", 2000, 10000));

        if (_brief.TryGetValue("room_program", out JsonElement exactRoomProgram) &&
            exactRoomProgram.ValueKind == JsonValueKind.Array)
        {
            var requiredNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (JsonElement requested in exactRoomProgram.EnumerateArray())
            {
                string requestedName = requested.ValueKind == JsonValueKind.String
                    ? requested.GetString()?.Trim() ?? ""
                    : requested.ValueKind == JsonValueKind.Object &&
                      requested.TryGetProperty("name", out JsonElement requestedNameNode) &&
                      requestedNameNode.ValueKind == JsonValueKind.String
                        ? requestedNameNode.GetString()?.Trim() ?? ""
                        : "";
                if (requestedName.Length == 0 || !requiredNames.Add(requestedName))
                    throw new InvalidOperationException("The confirmed room program contains an empty or duplicate name.");
            }
            if (!roomNames.SetEquals(requiredNames))
                throw new InvalidOperationException("The plan must contain every requested custom space name exactly once.");
        }

    }


    private void ValidateOpeningSchedule(JsonElement plan, JsonElement rooms, double wallHeightMm)
    {
        JsonElement openings = plan.TryGetProperty("openings", out JsonElement source) &&
            source.ValueKind == JsonValueKind.Array ? source : default;
        int requestedDoors = _brief.TryGetValue("door_count", out JsonElement doorsNode) &&
            doorsNode.TryGetInt32(out int doors) ? doors : 0;
        int requestedWindows = _brief.TryGetValue("window_count", out JsonElement windowsNode) &&
            windowsNode.TryGetInt32(out int windows) ? windows : 0;
        int actualDoors = 0, actualWindows = 0;
        if (openings.ValueKind == JsonValueKind.Array)
        {
            if (openings.GetArrayLength() > 120)
                throw new InvalidOperationException("The opening schedule exceeds 120 entries.");
            var roomRects = new Dictionary<string, (double Width, double Depth)>(StringComparer.OrdinalIgnoreCase);
            foreach (JsonElement room in rooms.EnumerateArray())
            {
                string roomId = room.GetProperty("id").GetString() ?? "";
                JsonElement rect = room.GetProperty("rect");
                roomRects[roomId] = (
                    ReadNumber(rect, "width_mm", 900, 100000),
                    ReadNumber(rect, "depth_mm", 900, 100000));
            }
            var ids = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var intervals = new List<(string Room, string Wall, double Start, double End, string Id)>();
            foreach (JsonElement opening in openings.EnumerateArray())
            {
                string id = opening.GetProperty("id").GetString() ?? "";
                string kind = opening.GetProperty("kind").GetString() ?? "";
                string roomId = opening.GetProperty("room_id").GetString() ?? "";
                string wall = opening.GetProperty("wall").GetString() ?? "";
                if (string.IsNullOrWhiteSpace(id) || !ids.Add(id))
                    throw new InvalidOperationException("Every door/window needs a unique non-empty ID.");
                if (kind == "door") actualDoors++;
                else if (kind == "window") actualWindows++;
                else throw new InvalidOperationException($"Opening '{id}' must be a door or window.");
                if (!roomRects.TryGetValue(roomId, out var roomSize))
                    throw new InvalidOperationException($"Opening '{id}' references an unknown room ID.");
                if (wall is not ("north" or "south" or "east" or "west"))
                    throw new InvalidOperationException($"Opening '{id}' has an invalid wall side.");
                double wallLength = wall is "north" or "south" ? roomSize.Width : roomSize.Depth;
                double offset = ReadNumber(opening, "offset_mm", 0, wallLength);
                double width = ReadNumber(opening, "width_mm", 300, 4000);
                double height = ReadNumber(opening, "height_mm", 300, wallHeightMm);
                double sill = ReadNumber(opening, "sill_height_mm", 0, wallHeightMm);
                if (offset + width > wallLength + 1e-6 || sill + height > wallHeightMm + 1e-6)
                    throw new InvalidOperationException($"Opening '{id}' does not fit its selected room wall or wall height.");
                if (kind == "door" && sill > 1e-6)
                    throw new InvalidOperationException($"Door '{id}' must have a zero sill height.");
                foreach (var previous in intervals)
                    if (previous.Room.Equals(roomId, StringComparison.OrdinalIgnoreCase) &&
                        previous.Wall == wall &&
                        Math.Min(previous.End, offset + width) - Math.Max(previous.Start, offset) > 1e-6)
                        throw new InvalidOperationException($"Openings '{previous.Id}' and '{id}' overlap on the same room wall.");
                intervals.Add((roomId, wall, offset, offset + width, id));
            }
        }
        if (actualDoors != requestedDoors || actualWindows != requestedWindows)
            throw new InvalidOperationException(
                $"The proposed plan contains {actualDoors} doors and {actualWindows} windows, but the confirmed brief requires {requestedDoors} doors and {requestedWindows} windows.");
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
        JsonElement root = document.RootElement;
        JsonElement plan = root;
        bool isMultiStorey = root.TryGetProperty("levels", out JsonElement levels) &&
            levels.ValueKind == JsonValueKind.Array && levels.GetArrayLength() > 0;
        if (isMultiStorey)
            plan = levels[0].GetProperty("floor_plan");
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
            Text = isMultiStorey
                ? $"GROUND FLOOR PREVIEW   •   {levels.GetArrayLength()} STOREYS   •   {buildingWidth:0} × {buildingDepth:0} mm"
                : $"SCHEMATIC PREVIEW   •   {buildingWidth:0} × {buildingDepth:0} mm   •   PROPOSED",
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
        if (_pendingOperatorPlan != null)
        {
            MessageBoxResult operatorAnswer = MessageBox.Show(
                "Execute the reviewed typed operations in the active " + _hostId + " project?\n\n" +
                (_pendingOperatorPlanSummary ?? _pendingOperatorPlan),
                "Approve native operator actions", MessageBoxButton.YesNo, MessageBoxImage.Warning);
            if (operatorAnswer != MessageBoxResult.Yes)
            {
                _pendingOperatorPlan = null;
                _pendingOperatorPlanSummary = null;
                _approve.IsEnabled = false;
                ReportProgress("Native operator plan declined. No model changes were made.");
                return;
            }
            string approvedOperatorPlan = _pendingOperatorPlan;
            bool captureEvidence = _captureTrainingEvidence.IsChecked == true;
            var approvedArgs = new NativeOperatorPlanApprovedEventArgs(approvedOperatorPlan, captureEvidence);
            _pendingOperatorPlan = null;
            _pendingOperatorPlanSummary = null;
            _captureTrainingEvidence.IsChecked = false;
            _approve.IsEnabled = false;
            SetBusy(true);
            if (captureEvidence)
            {
                NativeOperatorTraceRecorder.ArmForNextApprovedExecution(_hostId);
                ReportProgress("Opt-in native trace capture armed for this approved operation. The trace stays on this computer; nothing is uploaded.");
            }
            ReportProgress("Approved. Dispatching typed native operations to " + _hostId + "…");
            OperatorPlanApproved?.Invoke(this, approvedArgs);
            return;
        }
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
        public string? OperatorPlanJson { get; }
        public AgentTurn(string message, string? floorPlanJson, string summary, string? operatorPlanJson = null)
        {
            Message = message;
            FloorPlanJson = floorPlanJson;
            Summary = summary;
            OperatorPlanJson = operatorPlanJson;
        }
    }
}
