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
    public string IdempotencyKey { get; }
    public FloorPlanApprovedEventArgs(string floorPlanJson, string idempotencyKey)
    {
        FloorPlanJson = floorPlanJson;
        IdempotencyKey = idempotencyKey;
    }
}

public sealed class NativeActionApprovedEventArgs : EventArgs
{
    public string ToolId { get; }
    public string SchemaHash { get; }
    public string ArgumentsJson { get; }
    public string IdempotencyKey { get; }

    public NativeActionApprovedEventArgs(string toolId, string schemaHash, string argumentsJson, string idempotencyKey)
    {
        ToolId = toolId;
        SchemaHash = schemaHash;
        ArgumentsJson = argumentsJson;
        IdempotencyKey = idempotencyKey;
    }
}

public sealed class NativeActionSequenceApprovedEventArgs : EventArgs
{
    public string ActionsJson { get; }
    public NativeActionSequenceApprovedEventArgs(string actionsJson) => ActionsJson = actionsJson;
}

/// <summary>
/// Local-only conversational design agent. It asks for one missing design requirement at a time,
/// retains confirmed answers, validates a proposed floor plan, and waits for explicit approval.
/// The host application remains responsible for native execution and post-operation validation.
/// </summary>
public sealed class NextAIDesignerControl : UserControl
{
    private IReasoningProvider _reasoningProvider;

    private const string SystemPrompt = @"You are NextAI, a local engineering design operator running inside a native Windows CAD/BIM application.
Work as a careful architectural and engineering design assistant. The application named in HOST_CONTEXT is the active authoring tool.
Your first job is to understand the brief, not to guess room coordinates from a vague sentence. Ask ONE missing requirement question at a time. Preserve every confirmed answer in CONFIRMED_BRIEF and never ask the user to repeat a confirmed value.
Collect building_type and building_form first. Then ask ONE separate storey-intent question: is the building a bungalow (ground floor only), or will it have upper floors? State that several apartments on the ground floor can still be a bungalow. Record storey_intent=single and storeys=1 only when the user confirms bungalow. If the user says it has upper floors, record storey_intent=multi and ask the total storey count in the NEXT turn; do not combine the two questions. Never infer an upper floor or staircase from apartment count. Only after storey intent/count are confirmed, ask whether the user wants space_program_mode guided or custom. Guided mode uses bedroom/unit/office counts. Custom mode bypasses all count templates: accept up to 500 distinct spaces per floor, and require a clear user-supplied name for each space, including rooms, halls, corridors, stair cores, shafts, voids, patios, terraces and services. Never infer a bedroom count in custom mode. Preserve each user name and optional area constraint. For custom grid layouts, require one X/Y grid rectangle per named space, and preserve any user-requested adjacent_to relationships. A requested stair-to-room connection is valid only when the boxes physically share a sufficient boundary.
For residential or mixed-use projects in guided mode only, collect residential_unit_count and residential_unit_mix. For every unit type, record quantity, bedrooms, master_bedrooms, bathrooms, ensuite_bathrooms, separate_toilets, living_areas and kitchens per dwelling. Ask for the master-bedroom and en-suite split explicitly; master_bedrooms cannot exceed bedrooms and ensuite_bathrooms cannot exceed bathrooms. Three two-bedroom apartments means three separate units, six bedrooms in total, and the specified bathrooms and separate WCs for each unit. Do not collapse several apartments into one dwelling.
For commercial or mixed-use projects in guided mode only, collect commercial_office_count, then ask whether all offices are equal size or individually sized. For individually sized offices collect one positive area in square metres for every office. Capture additional_spaces separately.
After confirming the site and building footprint, ask whether the user wants room-by-room dimensions or a site/building grid. For grid allocation, collect labelled X and Y axes with measured coordinates in millimetres, then collect each room's start/end axes as grid_ref. Do not invent grid spacing or coordinates. Resolve each grid reference to an exact room rectangle before preview or host handoff. A room may be described by a rectangle or by a grid_ref, but never silently ignore the user's grid allocation.
Ask whether dimensions are scaled or schematic. A total plot area alone does not define its shape: when only plot_area_m2 is supplied, offer a clearly labelled provisional rectangular boundary, defaulting to a square unless the user supplies a width/depth aspect ratio, and require explicit approval before using that assumed shape; never present it as surveyed geometry. Always collect the building footprint width and depth. For a scaled design, also collect the actual plot width and depth as separate values. For a schematic design, ask for the approximate target footprint and mark derived room dimensions as proposed. Never assume the full plot is buildable or confuse the land boundary with the building footprint. Convert metres or centimetres to the shared millimetre contract; never treat a value expressed in metres as millimetres.
For more than one storey, collect vertical_circulation: staircase and/or elevator. If a staircase is requested, collect its form (straight, Nigerian dog-leg or open-well half-turn for the current Autodesk native plan-detail path), preferred location, clear width and the ground-to-first finished floor-to-floor height. Compare dog-leg and open-well half-turn as separate alternatives; do not use U-shaped as a substitute for both. Then collect level_vertical_dimensions for EVERY storey: unique level_id, floor_to_floor_height_mm, clear_ceiling_height_mm, slab_thickness_mm and ceiling_service_zone_mm. These are separate measurements: floor-to-floor is not clear floor-to-ceiling height. Validate clear height + service zone + slab does not exceed the level's floor-to-floor interval. Collect level_floor_plates for EVERY storey with x_mm/y_mm offsets, width_mm and depth_mm relative to the site/building bounding envelope. Never assume upper-floor footprint equals the ground floor. Ask the user whether the upper-floor layout should be derived-and-edited, independently designed, or intentionally repeated identically. Duplicate a lower-floor apartment layout upstairs only when the user explicitly requests the same plan; record upper_floor_strategy=identical_repeat and preserve the user's requested room schedule, stair position and floor-to-floor connection. Otherwise never copy the ground-floor layout blindly. Each floor requires its own room schedule and grid allocations; double-height spaces must be represented as explicit upper-floor open-to-below voids, not normal rooms. Do not claim the stair connects floors until a native stair, landing and slab opening have been created and verified in the host.
Collect roof_type and services_requested (architectural, electrical, mechanical and plumbing). For a one-storey floor plan, ask how many doors and windows are required. The total window count never replaces the residential per-room rule: every enclosed residential room needs an exterior window unless the user explicitly approves a documented room-specific window exception with a ventilation/daylight basis. A zero total is therefore only acceptable when every room that would lack an exterior window has such an explicit approved exception. Preserve each requested opening in the opening schedule. If exact positions or sizes were not supplied, propose them on valid room walls, mark dimensions as proposed, and show the schedule in the approval preview. Structural design and structural engineering calculations are outside NextAI's product scope. If electrical, mechanical or plumbing drawings are requested, collect the country/state and applicable building-services standards before discipline-specific calculations. Treat electrical, mechanical and plumbing as three distinct coordinated drawing packages, not one undifferentiated overlay. Preserve room IDs, storey elevations, ceiling/service zones and shaft/riser coordinates from the approved architecture; coordinate routes with doors, windows, stairs, slabs and voids. Electrical reasoning must distinguish lighting, switching, socket/power and distribution; mechanical reasoning must distinguish equipment, supply/return/exhaust routes and terminals; plumbing reasoning must distinguish cold/hot water, soil/waste/vent and drainage. Do not invent circuit loads, protective-device ratings, cable/duct/pipe sizes, gradients, equipment capacity or code compliance. Ask for missing design basis before sizing and label any uncalculated drawing as a schematic.
For one storey, create a floor_plan proposal. For more than one storey, return a building_spec with one independent level entry and one separate floor_plan for EVERY confirmed level_id, using that level's exact floor_plate, vertical dimensions, room schedule and door/window counts. Never copy the ground-floor layout unless the upper_floor_strategy explicitly requests a derived-and-edited version. Preserve every floor's room names, counts and stable level identity. In custom mode, preserve the confirmed named schedule exactly, including space_type, entry marker, optional area constraints and requested adjacency metadata. Name master bedrooms and en-suite bathrooms separately from ordinary bedrooms and shared bathrooms; include each requested sitting room and kitchen. For a residential unit mix, use a distinct unit prefix in every room name, such as Apartment 1 — Bedroom 1 and Apartment 2 — Bedroom 1. For a commercial brief, create the exact office count and preserve the requested individual office areas in the brief.
Use millimetres. Keep every room within the building footprint, with positive dimensions of at least 900 mm, no overlaps, unique ids and unique names. A room rectangle defines its space allocation, not a separately closed wall box. Build one four-sided external perimeter for the floor plate, then one interior partition on each shared room boundary; never draw nested room rectangles or duplicate shared walls. Use sensible room proportions and connected circulation. When a room has a confirmed target_area_m2, make that the solver target rather than deriving the target from the model's proposed rectangle. Preserve its target_area_m2, min_area_m2 and max_area_m2 through solving. Solve the room schedule and area budget before placing rooms: sum confirmed room areas, compare them with the measured usable floor plate, account explicitly for circulation, walls, stairs, shafts, service spaces and voids, then report the remaining unallocated area and ask how the user wants it handled. Never silently enlarge or shrink a room outside its stated area limits, silently alter any confirmed target, or invent spaces to consume the remainder. Model public-to-private zoning and actual room relationships: living/dining should connect naturally to the entry and kitchen; bedrooms should be in a suitable private zone; a common bathroom should open from circulation; an en-suite should be reached from its own master bedroom and not from a public corridor; every habitable room must have a clear access route from an exterior entrance through actual doors or explicitly represented open connections. Corridors, lobbies and stair halls are real spaces, not invisible gaps. Place doors only on real room-wall boundaries with valid offsets and clear widths; do not place a door into a wall with no adjoining space or exterior exit. Every enclosed residential room must receive at least one real window on a wall that lies on the building's external perimeter; internal glazing does not satisfy this rule. This includes bedrooms, sitting/living rooms, kitchens and bathrooms/ensuites. Bathroom and ensuite windows must carry an explicit privacy_strategy: high_sill, obscure_glazing, high_sill_and_obscure_glazing or external_privacy_screen. Prefer a smaller privacy-oriented bathroom opening when appropriate, but never invent a universal bathroom window size: ask for the preferred dimensions or apply an exact verified local requirement. If a room genuinely cannot have an exterior window, ask the user for an explicit exception and capture a reason plus ventilation/daylight basis reference in brief_updates.window_exceptions. Each exception must contain room_id for multi-storey work (or room_name for a unique single-storey room), explicit_user_approval=true, reason and ventilation_or_daylight_basis_reference; do not silently waive the rule or manufacture an approval. Preserve ventilation/daylight intent; never draw an interior window as though it were an external opening. Keep room labels and dimensions legible, draw a coherent external wall perimeter, partition walls, openings, door swings and measured dimensions, and avoid overlapping or disconnected geometry. Do NOT use a fixed 3-by-3 grid, equal-cell packing or a hard-coded central-stair grid. Do not invent unrequested rooms to fill empty space.
All dimensions inferred from a schematic brief are proposed, not surveyed measurements. Do not claim regulatory approval, structural safety or MEP compliance from a room layout alone.
The shared room/wall proposal is not by itself a complete building. Do not claim native multi-storey creation, stair/slab openings, roof geometry, elevations/sections, or electrical/mechanical/plumbing drawing creation unless the corresponding native host operation has returned a successful validation receipt. Structural design is outside product scope. Never represent a room rectangle as a real stair, roof, electrical circuit, duct or pipe.
Do not force every request into an architectural floor plan. For general CAD, product, mechanical-part, surface, assembly or 3D shape requests, decompose the requested result into measurable primitives and a dependency-ordered feature sequence: reference geometry and sketches first, then profiles and primary features, Boolean operations and patterns, then fillets/chamfers, annotations and final checks. Use only the exact mutating tool IDs and schemas published for HOST_CONTEXT; prefer parametric native features where available. State the expected dimensions and measurable acceptance checks. If a required operation is absent from the live host catalogue, identify the gap and ask how to proceed; never claim a 2D line is a solid, a generic solid is a semantic BIM element, or an unexecuted feature exists. Do not invent geometry-critical dimensions or unsupported native tools.
Do not create model objects yourself. Your only job is to interview the user and prepare a validated proposal. The native host connector creates native objects only after the user presses Approve.
Return exactly one strict JSON object with these six properties: message (string), brief_updates (object), floor_plan (object or null), building_spec (object or null), native_action (one exact live typed action or null), and native_action_sequence (an ordered array of 1–256 exact live typed actions or null). Select exactly one mutation path per response: (A) a floor_plan or building_spec proposal with both native_action fields null; (B) a single native_action with floor_plan, building_spec and native_action_sequence all null; or (C) a native_action_sequence with floor_plan, building_spec and native_action all null. Never combine a building proposal with a native action sequence in the same response. When a building requires a separate native feature such as a Revit 3D stair, submit the validated building proposal first, wait for its native receipt and refresh HOST_CONTEXT, then submit the separate native action. For one native primitive operation, use native_action and set native_action_sequence=null. When several native primitives must be combined to produce the requested drawing, set native_action=null and return the complete ordered native_action_sequence. Set both native action fields to null when no native operation is ready. Each action must select only an exact tool ID and schema hash from HOST_CONTEXT and supply arguments conforming to that host's exact input schema; never invent a tool ID. The complete sequence is a proposal, not execution permission: the user approves it once, NextAI revalidates and executes one step at a time, and it stops immediately if any native receipt is missing or unsuccessful. For one storey, provide floor_plan and set building_spec=null. For more than one storey, provide building_spec with one independent level and floor_plan for every confirmed storey, and set floor_plan=null. Never place a multi-storey plan in the single-storey floor_plan field. Do not output code, shell, macros, scripts, markdown fences or arbitrary tool names.";

    private static string HostOperationProfile(string hostId)
    {
        return hostId.ToLowerInvariant() switch
        {
            "autocad" => @"ACTIVE HOST: AUTOCAD — CAD DRAFTING.
Use the AutoCAD desktop mental model: Ribbon, command line, DWG drawing tabs, Model Space/Paper Space, layers, Properties palette, UCS/WCS, object snaps, blocks, xrefs, polylines, lines, arcs, MText and dimensions.
Native API family: C# with Autodesk.AutoCAD.ApplicationServices, DatabaseServices, EditorInput, Geometry, Runtime and Windows; the active Document/Database is authoritative. The adapter writes DWG entities inside AutoCAD command/document context and a Database Transaction.
Translate a floor-plan proposal into editable DWG drafting entities on intentional layers. Check drawing units and UCS/WCS. Select the correct model/paper space. Closed polylines and labels are drafting geometry, NOT semantic BIM Rooms. Do not use FreeCAD Python, Revit DB objects or BIMCraft MCP commands.",
            "freecad" => @"ACTIVE HOST: FREECAD — PARAMETRIC / DOCUMENT-BASED CAD.
Use the FreeCAD desktop mental model: Workbench selector, Combo View, Model tree, Property editor, Task panel and 3D viewport.
Native API family: FreeCAD's embedded Python, FreeCADGui, Part, Sketcher, PartDesign, Draft and Arch, plus the Qt/PySide binding shipped with this FreeCAD build. Work with the active App document, document objects, Body/Sketch/constraints/features, Placement, Shape and object links. Use native document transactions and recompute.
Use parametric Sketcher/PartDesign objects when the task needs constrained CAD; use Part/Draft for appropriate geometry and drawing annotations; use Arch objects for architectural semantics only when the installed workbench exposes them. A generic solid is not automatically an Arch/BIM object. Never use AutoCAD command-line/Database APIs or assume Revit family semantics.",
            "revit" => @"ACTIVE HOST: AUTODESK REVIT — SEMANTIC BIM.
Use the Revit desktop mental model: Ribbon, Project Browser, Properties palette, Levels, Grids, Families/Types, views, schedules, phases and worksets.
Native API family: C# with RevitAPI.dll/RevitAPIUI.dll and Autodesk.Revit.DB, DB.Architecture, UI. Inspect the active UIApplication/UIDocument/Document, levels, wall types, family symbols and parameters. Queue model writes through ExternalEvent and execute on Revit's API thread inside a Transaction/TransactionGroup.
Think in hosted building elements and relationships: Wall, Floor, Room, Level, FamilySymbol/FamilyInstance, room-bounding boundaries and parameters. A plan of lines is not a Revit BIM model. Doors/windows require compatible loaded family symbols and validated host placement. Do not use AutoCAD DWG entity APIs or FreeCAD document objects.",
            "bimcraft" => @"ACTIVE HOST: BIMCRAFT — SEMANTIC BIM VIA ITS RUST COMMAND ENGINE.
Use BIMCraft's own desktop project/model browser, viewport and existing Assistant palette. Do not create a competing panel.
Native integration is the BIMCraft local MCP bridge. Inspect serverInfo and negotiated protocol; use inspect_model, list_commands and query_elements to understand this exact running project. Only use a command ID and machine-readable parameter schema returned by the live command catalogue. Prefer the live execute MCP tool when its input schema is advertised; use the script tool only for supported atomic batches with dry-run. A parameter contract that is prose-only is not executable by the typed operator. Use the receipt-bound undo tool only if the live registry advertises it. Never invent a command because another BIM product has an equivalent feature, and never execute generated scripts, macros or arbitrary console text.
Preserve BIMCraft native element IDs, properties, levels/storeys and model relationships. Wall/door/window/room/floor operations may only be claimed if the exact live catalogue exposes and validates them. Do not substitute AutoCAD polylines or FreeCAD objects.",
            _ => @"ACTIVE HOST UNKNOWN. Ask the user which supported native application is open and do not propose host-specific API calls until the adapter supplies its identity and capabilities."
        };
    }

    private string _hostId;
    private string _hostVersion;
    private Func<string>? _projectContext;
    private Func<string, string>? _questionContext;
    private readonly List<(string Role, string Content)> _history = new();
    private readonly Dictionary<string, JsonElement> _brief = new(StringComparer.Ordinal);
    private readonly TextBox _transcript;
    private readonly TextBox _input;
    private readonly Button _send;
    private readonly Button _approve;
    private readonly Button _attachDrawings;
    private readonly Button _clearDrawings;
    private readonly Button _nativeTools;
    private NativeToolPaletteWindow? _toolPalette;
    private readonly TextBlock _attachmentStatus;
    private readonly List<string> _attachedDrawingPaths = new();
    private readonly TextBlock _status;
    private readonly ProgressBar _busyIndicator;
    private readonly Canvas _preview;
    private readonly StackPanel _activity;
    private string? _pendingFloorPlan;
    private string? _pendingNativeAction;
    private string? _pendingNativeActionSequence;
    private string? _pendingFloorPlanIdempotencyKey;
    private string _nativeSelectionContext = string.Empty;

    public event EventHandler<FloorPlanApprovedEventArgs>? PlanApproved;
    public event EventHandler<NativeActionApprovedEventArgs>? NativeActionApproved;
    public event EventHandler<NativeActionSequenceApprovedEventArgs>? NativeActionSequenceApproved;

    public NextAIDesignerControl(
        string hostId,
        string hostVersion,
        Func<string>? projectContext = null,
        Func<string, string>? questionContext = null,
        IReasoningProvider? reasoningProvider = null)
    {
        _hostId = hostId ?? throw new ArgumentNullException(nameof(hostId));
        _hostVersion = hostVersion ?? "unknown";
        _projectContext = projectContext;
        _questionContext = questionContext;
        _reasoningProvider = reasoningProvider ?? new LocalNextAIReasoningProvider();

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
            Text = "NextAI is ready. The local model starts automatically when you send a request.",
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
        var drawingRow = new StackPanel
        {
            Orientation = Orientation.Horizontal,
            Margin = new Thickness(0, 0, 0, 6)
        };
        _attachDrawings = new Button
        {
            Content = "Attach drawing image(s)",
            Padding = new Thickness(8, 5, 8, 5),
            Margin = new Thickness(0, 0, 6, 0),
            ToolTip = "Attach up to three PNG, JPEG or WebP architectural drawing sheets for local visual interpretation."
        };
        _clearDrawings = new Button
        {
            Content = "Clear",
            Padding = new Thickness(8, 5, 8, 5),
            IsEnabled = false,
            ToolTip = "Remove attached drawing sheets from the next model request."
        };
        _nativeTools = new Button
        {
            Content = "Native tools",
            Padding = new Thickness(8, 5, 8, 5),
            Margin = new Thickness(0, 0, 6, 0),
            ToolTip = "Browse this application's live typed actions and its observed ribbon or toolbar controls."
        };
        _nativeTools.Click += (_, _) => OpenNativeToolPalette();
        _attachmentStatus = new TextBlock
        {
            Text = "No drawing image attached",
            FontSize = 9,
            Foreground = Brushes.DimGray,
            TextWrapping = TextWrapping.Wrap,
            VerticalAlignment = VerticalAlignment.Center,
            Margin = new Thickness(6, 0, 0, 0)
        };
        _attachDrawings.Click += (_, _) => AttachDrawingImages();
        _clearDrawings.Click += (_, _) => ClearDrawingImages();
        drawingRow.Children.Add(_nativeTools);
        drawingRow.Children.Add(_attachDrawings);
        drawingRow.Children.Add(_clearDrawings);
        drawingRow.Children.Add(_attachmentStatus);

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
        footer.Children.Add(drawingRow);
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
            message.IndexOf("verified", StringComparison.OrdinalIgnoreCase) >= 0 ||
            message.IndexOf("failed", StringComparison.OrdinalIgnoreCase) >= 0 ||
            message.IndexOf("rejected", StringComparison.OrdinalIgnoreCase) >= 0 ||
            message.IndexOf("could not queue", StringComparison.OrdinalIgnoreCase) >= 0 ||
            message.IndexOf("not completed", StringComparison.OrdinalIgnoreCase) >= 0 ||
            message.IndexOf("rolled back", StringComparison.OrdinalIgnoreCase) >= 0 ||
            message.IndexOf("declined", StringComparison.OrdinalIgnoreCase) >= 0 ||
            message.IndexOf("no model changes", StringComparison.OrdinalIgnoreCase) >= 0 ||
            message.IndexOf("stopped", StringComparison.OrdinalIgnoreCase) >= 0 ||
            message.IndexOf("complete", StringComparison.OrdinalIgnoreCase) >= 0 ||
            message.IndexOf("succeeded", StringComparison.OrdinalIgnoreCase) >= 0)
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

    public void SetReasoningProvider(IReasoningProvider provider)
    {
        _reasoningProvider = provider ?? throw new ArgumentNullException(nameof(provider));
        ReportProgress("Reasoning provider: " + provider.StatusMessage);
    }

    public void SwitchHost(
        string hostId,
        string hostVersion,
        Func<string>? projectContext = null,
        Func<string, string>? questionContext = null)
    {
        _hostId = hostId ?? throw new ArgumentNullException(nameof(hostId));
        _hostVersion = hostVersion ?? "unknown";
        _projectContext = projectContext;
        _questionContext = questionContext;
        _toolPalette = null;
        ClearNativeSelectionContext();
        ReportProgress("Active native engine changed to " + _hostId + ". Conversation history and confirmed brief retained.");
    }

    public void SetNativeSelectionContext(
        string hostId, string hostVersion, string documentId, string sessionId,
        string nativeObjectId, string nativeType, string label)
    {
        _nativeSelectionContext = JsonSerializer.Serialize(new
        {
            host_id = hostId,
            host_version = hostVersion,
            document_id = documentId,
            session_id = sessionId,
            native_object_id = nativeObjectId,
            native_type = nativeType,
            label
        });
    }

    public void ClearNativeSelectionContext()
        => _nativeSelectionContext = string.Empty;

    public void SetPromptText(string prompt)
    {
        _input.Text = prompt ?? string.Empty;
        _input.Focus();
        _input.CaretIndex = _input.Text.Length;
    }

    private void OpenNativeToolPalette()
    {
        string context = "";
        try
        {
            context = _questionContext?.Invoke("__NEXTAI_NATIVE_PALETTE__")
                ?? _projectContext?.Invoke()
                ?? "";
        }
        catch (Exception ex)
        {
            ReportProgress("Could not refresh the live native tool catalogue: " + ex.Message);
            context = _projectContext?.Invoke() ?? "";
        }

        var palette = new NativeToolPaletteWindow(
            _hostId,
            _hostVersion,
            context,
            (selectedHostId, prompt) =>
            {
                _input.Text = prompt;
                _input.Focus();
                _input.CaretIndex = _input.Text.Length;
            });
        Window? owner = Window.GetWindow(this);
        if (owner is not null) palette.Owner = owner;
        _toolPalette = palette;
        palette.Closed += (_, _) => _toolPalette = null;
        palette.ShowDialog();
    }

    private void AttachDrawingImages()
    {
        var dialog = new Microsoft.Win32.OpenFileDialog
        {
            Title = "Attach architectural drawing sheets",
            Filter = "Drawing images (*.png;*.jpg;*.jpeg;*.webp)|*.png;*.jpg;*.jpeg;*.webp",
            Multiselect = true,
            CheckFileExists = true
        };
        if (dialog.ShowDialog() != true) return;
        if (dialog.FileNames.Length > 3)
        {
            MessageBox.Show("Attach no more than three drawing sheets in one request.",
                "NextAI drawing input", MessageBoxButton.OK, MessageBoxImage.Information);
            return;
        }

        long totalBytes = 0;
        foreach (string file in dialog.FileNames)
        {
            string extension = System.IO.Path.GetExtension(file).ToLowerInvariant();
            if (extension is not (".png" or ".jpg" or ".jpeg" or ".webp"))
            {
                MessageBox.Show("Only PNG, JPEG and WebP drawing images are supported.",
                    "NextAI drawing input", MessageBoxButton.OK, MessageBoxImage.Warning);
                return;
            }
            var info = new FileInfo(file);
            if (!info.Exists || info.Length <= 0)
            {
                MessageBox.Show("A selected drawing image is missing or empty: " + file,
                    "NextAI drawing input", MessageBoxButton.OK, MessageBoxImage.Warning);
                return;
            }
            totalBytes += info.Length;
        }
        if (totalBytes > 15L * 1024L * 1024L)
        {
            MessageBox.Show("The combined drawing-image size must not exceed 15 MB.",
                "NextAI drawing input", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }

        _attachedDrawingPaths.Clear();
        _attachedDrawingPaths.AddRange(dialog.FileNames);
        _attachmentStatus.Text = _attachedDrawingPaths.Count + " sheet(s): " +
            string.Join(", ", _attachedDrawingPaths.Select(System.IO.Path.GetFileName));
        _clearDrawings.IsEnabled = true;
        ReportProgress("Attached drawing images will be sent to the local vision model with your next message.");
    }

    private void ClearDrawingImages()
    {
        _attachedDrawingPaths.Clear();
        _attachmentStatus.Text = "No drawing image attached";
        _clearDrawings.IsEnabled = false;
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
        _pendingNativeAction = null;
        _pendingNativeActionSequence = null;
        _pendingFloorPlanIdempotencyKey = null;
        _preview.Visibility = Visibility.Collapsed;
        _preview.Children.Clear();
        Append("You", question);
        ReportProgress("Reading active " + _hostId + " document context…");
        ReportProgress("Sending request to " + _reasoningProvider.ProviderId + "…");
        try
        {
            if (_reasoningProvider.RequiresLocalRuntime)
            {
                ReportProgress("Starting the local NextAI model if needed…");
                await NextAIRuntimeBootstrap.EnsureReadyAsync();
            }
            if (!_reasoningProvider.IsConfigured)
                throw new InvalidOperationException(_reasoningProvider.StatusMessage);
            AgentTurn turn = await AskReasoningProviderAsync(question);
            Append("NextAI", turn.Message);
            if (turn.NativeActionSequenceJson != null)
            {
                _pendingNativeActionSequence = turn.NativeActionSequenceJson;
                _approve.IsEnabled = true;
                ReportProgress("A complete ordered native drawing sequence has been prepared from the active application's live tool schemas. Review all steps and approve once.");
                Append("Proposed native drawing sequence", turn.Summary + Environment.NewLine +
                    "No native objects have been created. NextAI will execute one step at a time and stop if any step fails verification.");
            }
            else if (turn.NativeActionJson != null)
            {
                _pendingNativeAction = turn.NativeActionJson;
                _approve.IsEnabled = true;
                ReportProgress("A host-native operation has been prepared from the active application's live tool schema. Review and approve before execution.");
                Append("Proposed native operation", turn.Summary + Environment.NewLine +
                    "No native object has been created. The connected application will execute this only after your approval.");
            }
            else if (turn.FloorPlanJson != null)
            {
                _pendingFloorPlan = turn.FloorPlanJson;
                _pendingFloorPlanIdempotencyKey = Guid.NewGuid().ToString("N");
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
            ReportProgress("Reasoning provider request failed. No model changes were made.");
            Append("Reasoning provider error", ex.Message);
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
            "area_reserves_m2": {
              "type": "object",
              "maxProperties": 20,
              "additionalProperties": { "type": "number", "minimum": 0, "maximum": 10000 }
            },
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
                  "privacy_strategy": { "enum": ["high_sill", "obscure_glazing", "high_sill_and_obscure_glazing", "external_privacy_screen"] },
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
                      "window_exception": {
                        "type": "object",
                        "properties": {
                          "explicit_user_approval": { "const": true },
                          "reason": { "type": "string", "minLength": 8, "maxLength": 1000 },
                          "ventilation_or_daylight_basis_reference": { "type": "string", "minLength": 3, "maxLength": 200 }
                        },
                        "required": ["explicit_user_approval", "reason", "ventilation_or_daylight_basis_reference"],
                        "additionalProperties": false
                      },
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
                            "window_exception": {
                              "type": "object",
                              "properties": {
                                "explicit_user_approval": { "const": true },
                                "reason": { "type": "string", "minLength": 8, "maxLength": 1000 },
                                "ventilation_or_daylight_basis_reference": { "type": "string", "minLength": 3, "maxLength": 200 }
                              },
                              "required": ["explicit_user_approval", "reason", "ventilation_or_daylight_basis_reference"],
                              "additionalProperties": false
                            },
                            "adjacent_to": { "type": "array", "uniqueItems": true, "maxItems": 500, "items": { "type": "string", "minLength": 1, "maxLength": 100 } },
                            "target_area_m2": { "type": "number", "exclusiveMinimum": 0, "maximum": 10000 },
                            "min_area_m2": { "type": "number", "exclusiveMinimum": 0, "maximum": 10000 },
                            "max_area_m2": { "type": "number", "exclusiveMinimum": 0, "maximum": 10000 }
                          },
                          "allOf": [
                            {
                              "if": { "required": ["window_exception"] },
                              "then": { "required": ["id"] }
                            }
                          ],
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
            "window_exceptions": {
              "type": "array", "maxItems": 500,
              "items": {
                "type": "object",
                "properties": {
                  "room_id": { "type": "string", "minLength": 1, "maxLength": 100 },
                  "room_name": { "type": "string", "minLength": 1, "maxLength": 100 },
                  "explicit_user_approval": { "const": true },
                  "reason": { "type": "string", "minLength": 8, "maxLength": 1000 },
                  "ventilation_or_daylight_basis_reference": { "type": "string", "minLength": 3, "maxLength": 200 }
                },
                "required": ["explicit_user_approval", "reason", "ventilation_or_daylight_basis_reference"],
                "anyOf": [
                  { "required": ["room_id"] },
                  { "required": ["room_name"] }
                ],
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

    private async Task<AgentTurn> AskReasoningProviderAsync(string question)
    {
        string context = _questionContext?.Invoke(question)
            ?? _projectContext?.Invoke()
            ?? "No active-document summary is available.";
        object projectContext = context;
        try
        {
            using JsonDocument projectDocument = JsonDocument.Parse(context);
            projectContext = projectDocument.RootElement.Clone();
        }
        catch (JsonException)
        {
            // Backward-compatible callers may still supply ordinary project-summary text.
        }
        Dictionary<string, JsonElement> explicitDimensions = CaptureKnownDimensions(question);
        var userMessage = JsonSerializer.Serialize(new
        {
            host_context = new { host_id = _hostId, application_version = _hostVersion, project = projectContext },
            confirmed_brief = _brief.ToDictionary(item => item.Key, item => item.Value),
            drawing_sheets = _attachedDrawingPaths.Select((path, index) => new
            {
                sheet_id = "attached-sheet-" + (index + 1).ToString(CultureInfo.InvariantCulture),
                title = System.IO.Path.GetFileNameWithoutExtension(path),
                discipline = "architecture",
                kind = "architectural_floor_plan",
                media_type = System.IO.Path.GetExtension(path).ToLowerInvariant()
            }).ToArray(),
            user_message = question
        });

        string requestedStoreyIntent = GetText("storey_intent").Trim().ToLowerInvariant();
        int storeyCount = TryGetStoreyCount(out int knownStoreyCount)
            ? knownStoreyCount
            : requestedStoreyIntent is "multi" or "upper_floors" ? 2 : 1;
        bool confirmedGridMode = GetText("floor_layout_mode").Trim().ToLowerInvariant() is
            "grid" or "grid_based" or "site_grid" or "grid_allocation";
        string activeSystemPrompt = SystemPrompt + Environment.NewLine + Environment.NewLine +
            HostOperationProfile(_hostId);
        if (!string.IsNullOrWhiteSpace(_nativeSelectionContext))
        {
            activeSystemPrompt += Environment.NewLine + Environment.NewLine +
                "CURRENT WORKSPACE SELECTION (READ-ONLY NATIVE IDENTITY): " + _nativeSelectionContext +
                ". This ID belongs only to the stated host session and document. Use it only with a live native tool " +
                "from that same host and document. Do not treat viewport selection as a native edit or execution receipt. " +
                "Any mutation must still pass the exact live tool schema, local approval and native receipt verification.";
        }
        activeSystemPrompt += Environment.NewLine + Environment.NewLine +
            "LIVE NATIVE UI INVENTORY CONTRACT: Inspect host_context.project.native_ui_catalog when it is present. " +
            "This catalogue comes from the actually running application and its installed version. For AutoCAD/Revit, " +
            "use the observed Ribbon tab, panel, button text, command parameters and tooltips; for FreeCAD, use the " +
            "observed workbench toolbars, QAction labels, registered command IDs and shortcuts; for BIMCraft, use the " +
            "live MCP tool input schemas and native command catalogue. Use these observations to ground the choice and " +
            "sequence of native drawing/model operations and to explain which application tools correspond to the work. " +
            "A UI item is observation only, not an executable permission. Never invent a command or click a button merely " +
            "because it appears in the catalogue. Perform writes only through the active host's typed native adapter, " +
            "with its exact argument contract, user approval, native verification and a truthful execution receipt. " +
            "If the relevant UI/control is not present in the captured host version or the adapter has no matching native " +
            "operation, say so and ask for the missing capability rather than silently substituting another application.";
        activeSystemPrompt += Environment.NewLine + Environment.NewLine +
            "NATIVE ACTION PLANNING CONTRACT: host_context.project.available_native_tools contains the exact currently " +
            "connected application's executable tool IDs, schema hashes and JSON input schemas. For a direct native edit " +
            "(for example creating a line or inspecting the active model), select ONLY one matching tool from that array. " +
            "Simple direct geometry and inspection requests do not require architectural intake questions: use the live " +
            "native tool immediately when its required arguments are supplied, and ask only for missing arguments required " +
            "by that exact schema. Return native_action with its exact tool_id, exact schema_hash, arguments conforming to " +
            "that tool's input schema, and a short summary. Do not invent IDs, commands, parameters, or copy another host's " +
            "operation. The structured response schema contains the live tool choices; if no suitable tool is offered, " +
            "return native_action=null. Architectural floor-plan requests must continue through the existing validated " +
            "floor_plan/building_spec approval flow and connected specialist native builders; do not replace that flow with " +
            "arbitrary line calls. All native_action mutations wait for explicit user approval. Do not claim an operation " +
            "is executed until a host receipt confirms its operation ID, native object IDs and post-execution verification. " +
            "For MEP requests, select a host-native create_mep_schematic tool only when it appears in the live schema. " +
            "AutoCAD requires the coordinated MEP drawing contract as mep_drawing_json. FreeCAD requires both the " +
            "architectural plan contract and the MEP drawing contract. Preserve engineering_validation=not_performed and " +
            "construction_approved=false; these schematic builders are not hydraulic, electrical-load, HVAC-sizing or " +
            "code-compliance solvers. If the active host does not advertise a native MEP tool, report the capability as " +
            "unavailable rather than drawing a symbol-only substitute. For BIMCraft, use only command IDs and " +
            "machine-readable parameter schemas from the current live list_commands catalogue. Prefer bimcraft.execute " +
            "when that MCP input schema is advertised; never guess parameters from prose. Use bimcraft.script only for " +
            "supported atomic batches with dry-run. Use bimcraft.undo_native_action only when it appears in the active live " +
            "tool registry and target a verified receipt from this same document. Never return shell, Python, C#, macros or " +
            "arbitrary source code as a native action.";
        if (_attachedDrawingPaths.Count > 0)
        {
            activeSystemPrompt += Environment.NewLine +
                "VISUAL DRAWING INPUT CONTRACT: The user attached one or more architectural drawing sheets as image pixels. " +
                "Read the actual pixels; do not infer the drawing from its filename. Identify room labels, dimensions, walls, " +
                "doors, windows, stairs, level identifiers, symbols, notes and relationships that are visibly present. " +
                "Use the images as source evidence when preparing the native floor_plan or building_spec. Preserve explicit " +
                "dimensions and labels. Mark uncertain or unreadable information as unknown and ask one concise clarification " +
                "when it is essential. Do not silently invent obscured geometry, scale, room sizes or missing upper-floor details. " +
                "This attached-image mode is for architectural floor-plan references; mechanical, electrical and plumbing " +
                "drawing execution requires the separate native engineering action-plan path and must not be claimed here.";
        }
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
        if (_attachedDrawingPaths.Count == 0)
        {
            messages.Add(new { role = "user", content = userMessage });
        }
        else
        {
            var userContent = new List<object>();
            foreach (string imagePath in _attachedDrawingPaths)
            {
                byte[] bytes = File.ReadAllBytes(imagePath);
                if (bytes.Length == 0 || bytes.Length > 15L * 1024L * 1024L)
                    throw new InvalidDataException("Attached drawing image is empty or exceeds the 15 MB request limit: " + imagePath);
                string extension = System.IO.Path.GetExtension(imagePath).ToLowerInvariant();
                string mime = extension switch
                {
                    ".png" => "image/png",
                    ".jpg" or ".jpeg" => "image/jpeg",
                    ".webp" => "image/webp",
                    _ => throw new InvalidDataException("Unsupported drawing image format: " + extension)
                };
                string dataUrl = "data:" + mime + ";base64," + Convert.ToBase64String(bytes);
                userContent.Add(new { type = "image_url", image_url = new { url = dataUrl, detail = "high" } });
            }
            userContent.Add(new { type = "text", text = userMessage });
            messages.Add(new { role = "user", content = userContent });
        }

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
        var windowExceptionSchema = new
        {
            type = "object",
            properties = new
            {
                explicit_user_approval = new { type = "boolean", @enum = new[] { true } },
                reason = new { type = "string", minLength = 8, maxLength = 1000 },
                ventilation_or_daylight_basis_reference = new { type = "string", minLength = 3, maxLength = 200 }
            },
            required = new[] { "explicit_user_approval", "reason", "ventilation_or_daylight_basis_reference" },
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
                window_exception = new { anyOf = new object[] { windowExceptionSchema, new { type = "null" } } },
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
                            privacy_strategy = new { @enum = new[] { "high_sill", "obscure_glazing", "high_sill_and_obscure_glazing", "external_privacy_screen" } },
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
                            privacy_strategy = new { @enum = new[] { "high_sill", "obscure_glazing", "high_sill_and_obscure_glazing", "external_privacy_screen" } },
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
                native_action = BuildNativeActionResponseSchema(projectContext, _hostId),
                native_action_sequence = new
                {
                    anyOf = new object[]
                    {
                        new
                        {
                            type = "array",
                            minItems = 1,
                            maxItems = 256,
                            items = BuildNativeActionResponseSchema(projectContext, _hostId)
                        },
                        new { type = "null" }
                    }
                }
            },
            required = new[] { "message", "brief_updates", "floor_plan", "building_spec", "native_action", "native_action_sequence" },
            additionalProperties = false
        };
        var payload = JsonSerializer.Serialize(new
        {
            model = _reasoningProvider.Model,
            messages,
            temperature = 0.1,
            max_tokens = storeyCount > 1 ? 8192 : 2600,
            // Keep Qwen3.5's internal reasoning channel from consuming the
            // structured-response budget and leaving message.content empty.
            reasoning_effort = "none",
            response_format = new { type = "json_schema", json_schema = new { name = "nextai_floor_plan", strict = true, schema = floorPlanSchema } },
            stream = false
        });
        string body = await _reasoningProvider.CompleteAsync(payload);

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

        if (root.TryGetProperty("native_action_sequence", out JsonElement nativeSequence) &&
            nativeSequence.ValueKind == JsonValueKind.Array && nativeSequence.GetArrayLength() > 0)
        {
            if ((root.TryGetProperty("floor_plan", out JsonElement sequenceFloorPlan) &&
                    sequenceFloorPlan.ValueKind == JsonValueKind.Object) ||
                (root.TryGetProperty("building_spec", out JsonElement sequenceBuildingSpec) &&
                    sequenceBuildingSpec.ValueKind == JsonValueKind.Object) ||
                (root.TryGetProperty("native_action", out JsonElement sequenceSingleAction) &&
                    sequenceSingleAction.ValueKind == JsonValueKind.Object))
                throw new InvalidOperationException("A native drawing sequence must be a separate mutation response. Submit the building/floor-plan proposal first, wait for its verified native receipt, refresh HOST_CONTEXT, then propose the sequence.");
            if (nativeSequence.GetArrayLength() > 256)
                throw new InvalidOperationException("A native drawing sequence is limited to 256 approved steps per batch.");
            var preparedActions = new List<object>();
            var summaryLines = new List<string>();
            int sequenceIndex = 0;
            foreach (JsonElement action in nativeSequence.EnumerateArray())
            {
                if (action.ValueKind != JsonValueKind.Object)
                    throw new InvalidOperationException("Every native drawing sequence step must be an object.");
                ValidateNativeActionAgainstLiveTools(action, projectContext);
                string toolId = ReadJsonString(action, "tool_id");
                string stepSummary = action.TryGetProperty("summary", out JsonElement summaryNode)
                    ? summaryNode.GetString() ?? "Native drawing operation."
                    : "Native drawing operation.";
                preparedActions.Add(new
                {
                    tool_id = toolId,
                    schema_hash = ReadJsonString(action, "schema_hash"),
                    arguments = action.GetProperty("arguments"),
                    summary = stepSummary,
                    idempotency_key = Guid.NewGuid().ToString("N")
                });
                summaryLines.Add($"{++sequenceIndex}. {toolId} — {stepSummary}");
            }
            string sequenceSummary = "Ordered native drawing sequence (" + sequenceIndex + " steps):" +
                Environment.NewLine + string.Join(Environment.NewLine, summaryLines);
            return new AgentTurn(message, null, sequenceSummary, null,
                JsonSerializer.Serialize(preparedActions));
        }

        if (root.TryGetProperty("native_action", out JsonElement nativeAction) &&
            nativeAction.ValueKind == JsonValueKind.Object)
        {
            if ((root.TryGetProperty("floor_plan", out JsonElement singleActionFloorPlan) &&
                    singleActionFloorPlan.ValueKind == JsonValueKind.Object) ||
                (root.TryGetProperty("building_spec", out JsonElement singleActionBuildingSpec) &&
                    singleActionBuildingSpec.ValueKind == JsonValueKind.Object))
                throw new InvalidOperationException("A native operation must be a separate mutation response. Submit the building/floor-plan proposal first, wait for its verified native receipt, refresh HOST_CONTEXT, then propose the native operation.");
            ValidateNativeActionAgainstLiveTools(nativeAction, projectContext);
            string nativeSummary = nativeAction.TryGetProperty("summary", out JsonElement summaryNode)
                ? summaryNode.GetString() ?? "Native operation ready for approval."
                : "Native operation ready for approval.";
            string nativeActionIdempotencyKey = Guid.NewGuid().ToString("N");
            string nativeActionEnvelope = JsonSerializer.Serialize(new
            {
                tool_id = ReadJsonString(nativeAction, "tool_id"),
                schema_hash = ReadJsonString(nativeAction, "schema_hash"),
                arguments = nativeAction.GetProperty("arguments"),
                summary = nativeSummary,
                idempotency_key = nativeActionIdempotencyKey
            });
            return new AgentTurn(message, null, nativeSummary, nativeActionEnvelope);
        }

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
        // Only user-confirmed reserve amounts are passed into the deterministic solver.
        // They are accounting inputs, not permission to invent invisible room rectangles.
        if (_brief.TryGetValue("area_reserves_m2", out JsonElement confirmedReserves) &&
            confirmedReserves.ValueKind == JsonValueKind.Object)
        {
            root["area_reserves_m2"] = JsonNode.Parse(confirmedReserves.GetRawText());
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

            double calculatedAreaM2 = w * d / 1_000_000.0;
            if (room.TryGetProperty("target_area_m2", out JsonElement targetAreaNode) && targetAreaNode.ValueKind != JsonValueKind.Null)
            {
                if (!targetAreaNode.TryGetDouble(out double targetAreaM2) ||
                    !IsFiniteNumber(targetAreaM2) || targetAreaM2 <= 0)
                    throw new InvalidOperationException($"Room '{name}' has an invalid confirmed target area.");
                double allowedAreaDeviation = Math.Max(0.25, targetAreaM2 * 0.15);
                if (Math.Abs(calculatedAreaM2 - targetAreaM2) > allowedAreaDeviation + 1e-6)
                    throw new InvalidOperationException(
                        $"Room '{name}' calculates to {calculatedAreaM2:0.00} m², outside its confirmed target of " +
                        $"{targetAreaM2:0.00} m² (allowed deviation ±{allowedAreaDeviation:0.00} m²). " +
                        "The plan was rejected; NextAI must revise the layout or ask you to reallocate area.");
            }
            if (room.TryGetProperty("min_area_m2", out JsonElement minimumAreaNode) && minimumAreaNode.ValueKind != JsonValueKind.Null)
            {
                if (!minimumAreaNode.TryGetDouble(out double minimumAreaM2) ||
                    !IsFiniteNumber(minimumAreaM2) || minimumAreaM2 <= 0 ||
                    calculatedAreaM2 + 1e-6 < minimumAreaM2)
                    throw new InvalidOperationException(
                        $"Room '{name}' is below or has an invalid minimum area requirement.");
            }
            if (room.TryGetProperty("max_area_m2", out JsonElement maximumAreaNode) && maximumAreaNode.ValueKind != JsonValueKind.Null)
            {
                if (!maximumAreaNode.TryGetDouble(out double maximumAreaM2) ||
                    !IsFiniteNumber(maximumAreaM2) || maximumAreaM2 <= 0 ||
                    calculatedAreaM2 - 1e-6 > maximumAreaM2)
                    throw new InvalidOperationException(
                        $"Room '{name}' exceeds or has an invalid maximum area requirement.");
            }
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

        if (plan.TryGetProperty("area_budget", out JsonElement areaBudget) &&
            areaBudget.ValueKind == JsonValueKind.Object)
        {
            double grossArea = ReadNumber(areaBudget, "gross_floor_plate_area_m2", 0.01, 10000000);
            double expectedGrossArea = width * depth / 1_000_000.0;
            if (Math.Abs(grossArea - expectedGrossArea) > 0.01)
                throw new InvalidOperationException("Area budget gross floor-plate area does not match the confirmed envelope.");

            double declaredRoomTarget = ReadNumber(areaBudget, "room_target_area_m2", 0, 10000000);
            double calculatedRoomTarget = 0;
            foreach (JsonElement room in rooms.EnumerateArray())
            {
                JsonElement rect = room.GetProperty("rect");
                double actualArea = ReadNumber(rect, "width_mm", 900, width) *
                    ReadNumber(rect, "depth_mm", 900, depth) / 1_000_000.0;
                double targetArea = room.TryGetProperty("target_area_m2", out JsonElement targetNode) &&
                    targetNode.ValueKind == JsonValueKind.Number && targetNode.TryGetDouble(out double target)
                        ? target : actualArea;
                calculatedRoomTarget += targetArea;
            }
            if (Math.Abs(declaredRoomTarget - calculatedRoomTarget) > 0.05)
                throw new InvalidOperationException("Area budget room-target total does not match the confirmed room schedule.");

            double distributedReserve = ReadNumber(areaBudget, "distributed_reserve_area_m2", 0, grossArea);
            double reserveMapTotal = 0;
            if (areaBudget.TryGetProperty("distributed_reserve_areas_m2", out JsonElement reserveMap))
            {
                if (reserveMap.ValueKind != JsonValueKind.Object)
                    throw new InvalidOperationException("Distributed area reserves must be a named object.");
                foreach (JsonProperty reserve in reserveMap.EnumerateObject())
                {
                    if (string.IsNullOrWhiteSpace(reserve.Name) ||
                        reserve.Value.ValueKind != JsonValueKind.Number ||
                        !reserve.Value.TryGetDouble(out double reserveArea) ||
                        !IsFiniteNumber(reserveArea) || reserveArea < 0)
                        throw new InvalidOperationException("A distributed area reserve has an invalid name or square-metre value.");
                    reserveMapTotal += reserveArea;
                }
            }
            if (Math.Abs(distributedReserve - reserveMapTotal) > 0.01)
                throw new InvalidOperationException("Distributed reserve subtotal does not match its named allowances.");

            double allocable = ReadNumber(areaBudget, "allocable_room_and_spatial_area_m2", 0, grossArea);
            if (Math.Abs(allocable - (grossArea - distributedReserve)) > 0.01)
                throw new InvalidOperationException("Area budget allocable floor area is inconsistent with distributed reserves.");
            double remaining = ReadNumber(areaBudget, "remaining_unallocated_area_m2", -10000000, 10000000);
            double calculatedRemaining = grossArea - declaredRoomTarget - distributedReserve;
            if (calculatedRemaining < -0.001 || Math.Abs(remaining - calculatedRemaining) > 0.05)
                throw new InvalidOperationException(
                    "Area budget is overdrawn or its remaining-area calculation is inconsistent. " +
                    "Room resizing/reallocation must be confirmed before native modelling.");

            if (areaBudget.TryGetProperty("spatial_reserve_areas_m2", out JsonElement spatialReserves))
            {
                if (spatialReserves.ValueKind != JsonValueKind.Object)
                    throw new InvalidOperationException("Spatial reserve requirements must be a named object.");
                foreach (JsonProperty reserve in spatialReserves.EnumerateObject())
                {
                    if (reserve.Value.ValueKind != JsonValueKind.Number ||
                        !reserve.Value.TryGetDouble(out double reserveArea) ||
                        !IsFiniteNumber(reserveArea) || reserveArea <= 0)
                        throw new InvalidOperationException("A spatial reserve has an invalid square-metre value.");
                }
            }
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
        JsonElement envelope = plan.GetProperty("envelope");
        double envelopeWidth = ReadNumber(envelope, "width_mm", 1500, 100000);
        double envelopeDepth = ReadNumber(envelope, "depth_mm", 1500, 100000);
        string buildingType = GetText("building_type").Trim();
        bool enforceResidentialWindowPolicy =
            buildingType.Equals("residential", StringComparison.OrdinalIgnoreCase) ||
            buildingType.Equals("mixed_use", StringComparison.OrdinalIgnoreCase) ||
            buildingType.Equals("mixed-use", StringComparison.OrdinalIgnoreCase);

        var allowedPrivacyStrategies = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        {
            "high_sill",
            "obscure_glazing",
            "high_sill_and_obscure_glazing",
            "external_privacy_screen"
        };
        var roomRects = new Dictionary<string, (double X, double Y, double Width, double Depth, string Name, string SpaceType)>(
            StringComparer.OrdinalIgnoreCase);
        foreach (JsonElement room in rooms.EnumerateArray())
        {
            string roomId = room.GetProperty("id").GetString() ?? "";
            string roomName = room.GetProperty("name").GetString() ?? "";
            JsonElement rect = room.GetProperty("rect");
            roomRects[roomId] = (
                ReadNumber(rect, "x_mm", 0, envelopeWidth),
                ReadNumber(rect, "y_mm", 0, envelopeDepth),
                ReadNumber(rect, "width_mm", 900, envelopeWidth),
                ReadNumber(rect, "depth_mm", 900, envelopeDepth),
                roomName,
                room.TryGetProperty("space_type", out JsonElement spaceTypeNode) &&
                    spaceTypeNode.ValueKind == JsonValueKind.String
                        ? spaceTypeNode.GetString()?.Trim() ?? "room"
                        : "room");
        }

        bool IsSanitaryRoom((double X, double Y, double Width, double Depth, string Name, string SpaceType) room)
        {
            string identity = (room.SpaceType + " " + room.Name).ToLowerInvariant();
            return identity.Contains("bath") || identity.Contains("toilet") ||
                identity.Contains("ensuite") || identity.Contains("en-suite") ||
                identity.Contains(" wc") || identity.StartsWith("wc");
        }

        bool IsExcludedFromExteriorWindowPreference((double X, double Y, double Width, double Depth, string Name, string SpaceType) room)
        {
            string identity = (room.SpaceType + " " + room.Name).ToLowerInvariant();
            var tokens = identity.Split(
                new[] { ' ', '-', '_', '/', '(', ')', '[', ']' },
                StringSplitOptions.RemoveEmptyEntries);
            var excludedTypes = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
            {
                "void", "stair", "stairs", "stairwell", "corridor", "circulation",
                "shaft", "storage", "store", "plant", "service", "closet",
                "balcony", "terrace", "patio"
            };
            return tokens.Any(excludedTypes.Contains);
        }

        bool IsConfirmedExceptionFor(JsonElement requestedRoom, string roomId, string roomName, bool requireStableRoomId)
        {
            if (requestedRoom.ValueKind != JsonValueKind.Object) return false;
            string requestedId = requestedRoom.TryGetProperty("id", out JsonElement idNode) &&
                idNode.ValueKind == JsonValueKind.String ? idNode.GetString()?.Trim() ?? "" : "";
            string requestedName = requestedRoom.TryGetProperty("name", out JsonElement nameNode) &&
                nameNode.ValueKind == JsonValueKind.String ? nameNode.GetString()?.Trim() ?? "" : "";
            bool idMatches = !string.IsNullOrWhiteSpace(requestedId) &&
                requestedId.Equals(roomId, StringComparison.OrdinalIgnoreCase);
            bool nameMatches = !string.IsNullOrWhiteSpace(requestedName) &&
                requestedName.Equals(roomName, StringComparison.OrdinalIgnoreCase);
            bool matches = requireStableRoomId ? idMatches : idMatches || nameMatches;
            if (!matches || !requestedRoom.TryGetProperty("window_exception", out JsonElement exception) ||
                exception.ValueKind != JsonValueKind.Object)
                return false;
            bool approved = exception.TryGetProperty("explicit_user_approval", out JsonElement approval) &&
                approval.ValueKind == JsonValueKind.True;
            string reason = exception.TryGetProperty("reason", out JsonElement reasonNode) &&
                reasonNode.ValueKind == JsonValueKind.String ? reasonNode.GetString()?.Trim() ?? "" : "";
            string basis = exception.TryGetProperty("ventilation_or_daylight_basis_reference", out JsonElement basisNode) &&
                basisNode.ValueKind == JsonValueKind.String ? basisNode.GetString()?.Trim() ?? "" : "";
            return approved && reason.Length >= 8 && basis.Length >= 3;
        }

        bool HasConfirmedWindowException(string roomId, string roomName)
        {
            bool multiStoreyExceptionScope =
                _brief.TryGetValue("level_room_programs", out JsonElement configuredLevels) &&
                configuredLevels.ValueKind == JsonValueKind.Array;
            if (_brief.TryGetValue("window_exceptions", out JsonElement approvedExceptions) &&
                approvedExceptions.ValueKind == JsonValueKind.Array)
            {
                foreach (JsonElement exception in approvedExceptions.EnumerateArray())
                {
                    string approvedRoomId = exception.TryGetProperty("room_id", out JsonElement approvedIdNode) &&
                        approvedIdNode.ValueKind == JsonValueKind.String ? approvedIdNode.GetString()?.Trim() ?? "" : "";
                    string approvedRoomName = exception.TryGetProperty("room_name", out JsonElement approvedNameNode) &&
                        approvedNameNode.ValueKind == JsonValueKind.String ? approvedNameNode.GetString()?.Trim() ?? "" : "";
                    bool matchesId = !string.IsNullOrWhiteSpace(approvedRoomId) &&
                        approvedRoomId.Equals(roomId, StringComparison.OrdinalIgnoreCase);
                    bool matchesName = !string.IsNullOrWhiteSpace(approvedRoomName) &&
                        approvedRoomName.Equals(roomName, StringComparison.OrdinalIgnoreCase);
                    bool approved = exception.TryGetProperty("explicit_user_approval", out JsonElement approval) &&
                        approval.ValueKind == JsonValueKind.True;
                    string reason = exception.TryGetProperty("reason", out JsonElement reasonNode) &&
                        reasonNode.ValueKind == JsonValueKind.String ? reasonNode.GetString()?.Trim() ?? "" : "";
                    string basis = exception.TryGetProperty("ventilation_or_daylight_basis_reference", out JsonElement basisNode) &&
                        basisNode.ValueKind == JsonValueKind.String ? basisNode.GetString()?.Trim() ?? "" : "";
                    if ((matchesId || (!multiStoreyExceptionScope && matchesName)) && approved &&
                        reason.Length >= 8 && basis.Length >= 3)
                        return true;
                }
            }

            if (_brief.TryGetValue("room_program", out JsonElement program) &&
                program.ValueKind == JsonValueKind.Array &&
                program.EnumerateArray().Any(item => IsConfirmedExceptionFor(item, roomId, roomName, requireStableRoomId: multiStoreyExceptionScope)))
                return true;

            if (_brief.TryGetValue("level_room_programs", out JsonElement levels) &&
                levels.ValueKind == JsonValueKind.Array)
            {
                foreach (JsonElement level in levels.EnumerateArray())
                {
                    if (!level.TryGetProperty("rooms", out JsonElement levelRooms) ||
                        levelRooms.ValueKind != JsonValueKind.Array)
                        continue;
                    if (levelRooms.EnumerateArray().Any(item => IsConfirmedExceptionFor(item, roomId, roomName, requireStableRoomId: true)))
                        return true;
                }
            }
            return false;
        }

        bool IsExteriorWall(
            string wall,
            (double X, double Y, double Width, double Depth, string Name, string SpaceType) room)
        {
            const double edgeToleranceMm = 1.0;
            return wall switch
            {
                "south" => Math.Abs(room.Y) <= edgeToleranceMm,
                "north" => Math.Abs(room.Y + room.Depth - envelopeDepth) <= edgeToleranceMm,
                "west" => Math.Abs(room.X) <= edgeToleranceMm,
                "east" => Math.Abs(room.X + room.Width - envelopeWidth) <= edgeToleranceMm,
                _ => false
            };
        }

        var exteriorWindowRoomIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        if (openings.ValueKind == JsonValueKind.Array)
        {
            if (openings.GetArrayLength() > 120)
                throw new InvalidOperationException("The opening schedule exceeds 120 entries.");
            var ids = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var intervals = new List<(string Room, string Wall, double Start, double End, string Id)>();
            foreach (JsonElement opening in openings.EnumerateArray())
            {
                string id = opening.GetProperty("id").GetString() ?? "";
                string kind = opening.GetProperty("kind").GetString() ?? "";
                string roomId = opening.GetProperty("room_id").GetString() ?? "";
                string wall = opening.GetProperty("wall").GetString() ?? "";
                string privacyStrategy = opening.TryGetProperty("privacy_strategy", out JsonElement privacyNode) &&
                    privacyNode.ValueKind == JsonValueKind.String ? privacyNode.GetString()?.Trim() ?? "" : "";
                if (string.IsNullOrWhiteSpace(id) || !ids.Add(id))
                    throw new InvalidOperationException("Every door/window needs a unique non-empty ID.");
                if (kind == "door") actualDoors++;
                else if (kind == "window") actualWindows++;
                else throw new InvalidOperationException($"Opening '{id}' must be a door or window.");
                if (!roomRects.TryGetValue(roomId, out var room))
                    throw new InvalidOperationException($"Opening '{id}' references an unknown room ID.");
                if (wall is not ("north" or "south" or "east" or "west"))
                    throw new InvalidOperationException($"Opening '{id}' has an invalid wall side.");
                double wallLength = wall is "north" or "south" ? room.Width : room.Depth;
                double offset = ReadNumber(opening, "offset_mm", 0, wallLength);
                double width = ReadNumber(opening, "width_mm", 300, 4000);
                double height = ReadNumber(opening, "height_mm", 300, wallHeightMm);
                double sill = ReadNumber(opening, "sill_height_mm", 0, wallHeightMm);
                if (offset + width > wallLength + 1e-6 || sill + height > wallHeightMm + 1e-6)
                    throw new InvalidOperationException($"Opening '{id}' does not fit its selected room wall or wall height.");
                if (kind == "door" && sill > 1e-6)
                    throw new InvalidOperationException($"Door '{id}' must have a zero sill height.");
                if (kind == "door" && privacyStrategy.Length > 0)
                    throw new InvalidOperationException($"Door '{id}' cannot have a window privacy strategy.");
                if (privacyStrategy.Length > 0 && !allowedPrivacyStrategies.Contains(privacyStrategy))
                    throw new InvalidOperationException(
                        $"Window '{id}' has an unsupported privacy strategy. Select high_sill, obscure_glazing, high_sill_and_obscure_glazing or external_privacy_screen.");

                bool exteriorWall = IsExteriorWall(wall, room);
                if (kind == "window" && enforceResidentialWindowPolicy)
                {
                    if (exteriorWall)
                        exteriorWindowRoomIds.Add(roomId);
                    if (IsSanitaryRoom(room) && string.IsNullOrWhiteSpace(privacyStrategy))
                        throw new InvalidOperationException(
                            $"Bathroom/ensuite window '{id}' needs an explicit privacy_strategy before native modelling. " +
                            "Window dimensions remain user-selected or governed by the verified local design requirements.");
                }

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

        if (enforceResidentialWindowPolicy)
        {
            foreach (var roomEntry in roomRects)
            {
                string roomId = roomEntry.Key;
                var room = roomEntry.Value;
                if (IsExcludedFromExteriorWindowPreference(room))
                    continue;
                if (exteriorWindowRoomIds.Contains(roomId))
                    continue;
                if (HasConfirmedWindowException(roomId, room.Name))
                    continue;
                throw new InvalidOperationException(
                    $"Residential room '{room.Name}' has no exterior window. Add a real exterior wall opening or obtain the user's explicit approval for a documented ventilation/daylight alternative before native modelling.");
            }
        }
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
        if (_pendingNativeActionSequence is not null)
        {
            using JsonDocument pendingSequence = JsonDocument.Parse(_pendingNativeActionSequence);
            JsonElement actions = pendingSequence.RootElement;
            string[] descriptions = actions.EnumerateArray().Select((action, index) =>
                (index + 1).ToString(CultureInfo.InvariantCulture) + ". " +
                ReadJsonString(action, "tool_id") + " — " + ReadJsonString(action, "summary")).ToArray();
            MessageBoxResult sequenceAnswer = MessageBox.Show(
                "Approve this complete ordered drawing sequence in the active " + _hostId + " application?\n\n" +
                string.Join(Environment.NewLine, descriptions) +
                "\n\nNextAI will revalidate every live schema, execute each operation in order, and stop at the first missing or unsuccessful verified receipt. The sequence is not atomic; completed earlier steps remain if a later step fails.",
                "Approve NextAI drawing sequence", MessageBoxButton.YesNo, MessageBoxImage.Question);
            if (sequenceAnswer != MessageBoxResult.Yes)
            {
                _pendingNativeActionSequence = null;
                _approve.IsEnabled = false;
                ReportProgress("Native drawing sequence declined. No application changes were made.");
                return;
            }
            string approvedSequence = _pendingNativeActionSequence;
            _pendingNativeActionSequence = null;
            _approve.IsEnabled = false;
            SetBusy(true);
            ReportProgress("Approved. Revalidating and executing the ordered native drawing sequence…");
            NativeActionSequenceApproved?.Invoke(this,
                new NativeActionSequenceApprovedEventArgs(approvedSequence));
            return;
        }

        if (_pendingNativeAction is not null)
        {
            using JsonDocument pending = JsonDocument.Parse(_pendingNativeAction);
            JsonElement action = pending.RootElement;
            string toolId = action.GetProperty("tool_id").GetString() ?? "";
            string summary = action.GetProperty("summary").GetString() ?? "native operation";
            MessageBoxResult nativeAnswer = MessageBox.Show(
                "Approve this native operation in the active " + _hostId + " application?\n\n" +
                summary + "\n\nTool: " + toolId + "\nNo operation has been executed yet.",
                "Approve NextAI native operation", MessageBoxButton.YesNo, MessageBoxImage.Question);
            if (nativeAnswer != MessageBoxResult.Yes)
            {
                _pendingNativeAction = null;
                _approve.IsEnabled = false;
                ReportProgress("Native operation declined. No application changes were made.");
                return;
            }
            string schemaHash = action.GetProperty("schema_hash").GetString() ?? "";
            string argumentsJson = action.GetProperty("arguments").GetRawText();
            _pendingNativeAction = null;
            _approve.IsEnabled = false;
            SetBusy(true);
            ReportProgress("Approved. Sending the typed native action to the connected " + _hostId + " adapter…");
            string idempotencyKey = action.GetProperty("idempotency_key").GetString() ?? "";
            NativeActionApproved?.Invoke(this, new NativeActionApprovedEventArgs(
                toolId, schemaHash, argumentsJson, idempotencyKey));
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
        string floorPlanIdempotencyKey = _pendingFloorPlanIdempotencyKey ?? Guid.NewGuid().ToString("N");
        _pendingFloorPlan = null;
        _pendingFloorPlanIdempotencyKey = null;
        _approve.IsEnabled = false;
        SetBusy(true);
        ReportProgress("Approved. Queuing native " + _hostId + " objects in the active project…");
        PlanApproved?.Invoke(this, new FloorPlanApprovedEventArgs(approved, floorPlanIdempotencyKey));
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

    private static object BuildNativeActionResponseSchema(object projectContext, string hostId)
    {
        var choices = new List<object>();
        if (projectContext is JsonElement project &&
            project.TryGetProperty("available_native_tools", out JsonElement tools) &&
            tools.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement tool in tools.EnumerateArray())
            {
                if (ReadJsonString(tool, "host") != hostId ||
                    !tool.TryGetProperty("tool_id", out JsonElement idNode) ||
                    !tool.TryGetProperty("schema_sha256", out JsonElement hashNode) ||
                    !tool.TryGetProperty("schema", out JsonElement inputSchema) ||
                    idNode.ValueKind != JsonValueKind.String ||
                    hashNode.ValueKind != JsonValueKind.String ||
                    inputSchema.ValueKind != JsonValueKind.Object)
                    continue;
                string toolId = idNode.GetString() ?? "";
                string schemaHash = hashNode.GetString() ?? "";
                if (!toolId.StartsWith(hostId + ".", StringComparison.Ordinal) ||
                    !Regex.IsMatch(schemaHash, "^[0-9a-f]{64}$"))
                    continue;
                choices.Add(new
                {
                    type = "object",
                    properties = new Dictionary<string, object>
                    {
                        ["tool_id"] = new { type = "string", @enum = new[] { toolId } },
                        ["schema_hash"] = new { type = "string", @enum = new[] { schemaHash } },
                        ["arguments"] = JsonSerializer.Deserialize<object>(inputSchema.GetRawText())!,
                        ["summary"] = new { type = "string", minLength = 1, maxLength = 500 }
                    },
                    required = new[] { "tool_id", "schema_hash", "arguments", "summary" },
                    additionalProperties = false
                });
            }
        }
        choices.Add(new { type = "null" });
        return new { anyOf = choices.ToArray() };
    }

    private static string ReadJsonString(JsonElement value, string property) =>
        value.ValueKind == JsonValueKind.Object &&
        value.TryGetProperty(property, out JsonElement node) &&
        node.ValueKind == JsonValueKind.String
            ? node.GetString() ?? string.Empty : string.Empty;

    private void ValidateNativeActionAgainstLiveTools(JsonElement action, object projectContext)
    {
        if (projectContext is not JsonElement project ||
            !project.TryGetProperty("available_native_tools", out JsonElement tools) ||
            tools.ValueKind != JsonValueKind.Array)
            throw new InvalidOperationException("The active host has not published live executable native tools. No action was queued.");

        string toolId = ReadJsonString(action, "tool_id");
        string schemaHash = ReadJsonString(action, "schema_hash");
        if (!toolId.StartsWith(_hostId + ".", StringComparison.Ordinal))
            throw new InvalidOperationException("NextAI selected a native tool belonging to another application.");
        foreach (JsonElement tool in tools.EnumerateArray())
        {
            if (ReadJsonString(tool, "tool_id") != toolId) continue;
            if (ReadJsonString(tool, "host") != _hostId ||
                ReadJsonString(tool, "schema_sha256") != schemaHash ||
                !tool.TryGetProperty("schema", out JsonElement schema))
                throw new InvalidOperationException("NextAI's native tool identity or schema hash does not match the live host catalogue.");
            JsonElement arguments = action.GetProperty("arguments");
            HostHandoffStore.ValidateNativeToolArguments(arguments, schema);
            return;
        }
        throw new InvalidOperationException("NextAI selected a tool that the active application does not currently advertise.");
    }

    private sealed class AgentTurn
    {
        public string Message { get; }
        public string? FloorPlanJson { get; }
        public string Summary { get; }
        public string? NativeActionJson { get; }
        public string? NativeActionSequenceJson { get; }
        public AgentTurn(string message, string? floorPlanJson, string summary,
            string? nativeActionJson = null, string? nativeActionSequenceJson = null)
        {
            Message = message;
            FloorPlanJson = floorPlanJson;
            Summary = summary;
            NativeActionJson = nativeActionJson;
            NativeActionSequenceJson = nativeActionSequenceJson;
        }
    }
}
