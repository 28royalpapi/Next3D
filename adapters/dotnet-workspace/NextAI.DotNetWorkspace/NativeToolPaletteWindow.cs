using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using Button = System.Windows.Controls.Button;

namespace NextAI.DotNetWorkspace;

/// <summary>
/// One canonical place to inspect the active host's typed tools and observed
/// ribbon/toolbar controls. Observed controls are informational only; all writes
/// still pass through the assistant's live schema validation and approval path.
/// </summary>
public sealed class NativeToolPaletteWindow : Window
{
    private sealed class ToolEntry
    {
        public string HostId { get; set; } = "";
        public string ToolId { get; set; } = "";
        public string SchemaVersion { get; set; } = "";
        public string SchemaHash { get; set; } = "";
        public bool ReadOnly { get; set; }
        public string Category { get; set; } = "";
        public string Description { get; set; } = "";
        public string SearchTerms { get; set; } = "";
    }

    private sealed class SurfaceEntry
    {
        public string HostId { get; set; } = "";
        public string Category { get; set; } = "";
        public string Label { get; set; } = "";
        public string Location { get; set; } = "";
        public string CommandId { get; set; } = "";
        public bool Visible { get; set; }
        public bool Enabled { get; set; }
        public string Kind { get; set; } = "";
    }

    private readonly string _hostId;
    private readonly string _hostVersion;
    private readonly Action<string, string> _askNextAI;
    private readonly List<ToolEntry> _tools = new();
    private readonly List<SurfaceEntry> _surfaces = new();
    private readonly System.Windows.Controls.TextBox _search = new();
    private readonly StackPanel _toolItems = new();
    private readonly StackPanel _surfaceItems = new();
    private readonly TextBlock _toolSummary = new();
    private readonly TextBlock _hostSummary = new();
    private readonly List<string> _hostStatuses = new();
    private readonly TextBlock _surfaceSummary = new();

    public NativeToolPaletteWindow(
        string hostId,
        string hostVersion,
        string hostContextJson,
        Action<string, string> askNextAI)
    {
        _hostId = hostId ?? "";
        _hostVersion = hostVersion ?? "unknown";
        _askNextAI = askNextAI ?? throw new ArgumentNullException(nameof(askNextAI));

        Title = "NextAI — Native Tool Palette";
        Width = 760;
        Height = 720;
        MinWidth = 560;
        MinHeight = 440;
        MaxHeight = 1000;
        WindowStartupLocation = WindowStartupLocation.CenterOwner;
        Background = new SolidColorBrush(System.Windows.Media.Color.FromRgb(246, 248, 251));

        ReadContext(hostContextJson);

        var root = new Grid { Margin = new Thickness(16) };
        root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        root.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });

        var header = new StackPanel { Margin = new Thickness(0, 0, 0, 12) };
        header.Children.Add(new TextBlock
        {
            Text = "NextAI Native Tool Palette",
            FontSize = 22,
            FontWeight = FontWeights.Bold,
            Foreground = new SolidColorBrush(System.Windows.Media.Color.FromRgb(16, 36, 58))
        });
        header.Children.Add(new TextBlock
        {
            Text = "Designed by Yakub Muhammed Olajuwon",
            FontSize = 10,
            Foreground = new SolidColorBrush(System.Windows.Media.Color.FromRgb(92, 113, 132)),
            Margin = new Thickness(0, 2, 0, 0)
        });
        header.Children.Add(new TextBlock
        {
            Text = _hostId.ToUpperInvariant() + "  •  " + _hostVersion,
            FontSize = 11,
            FontWeight = FontWeights.SemiBold,
            Foreground = new SolidColorBrush(System.Windows.Media.Color.FromRgb(25, 91, 125)),
            Margin = new Thickness(0, 6, 0, 0)
        });
        _hostSummary.FontSize = 10;
        _hostSummary.Foreground = new SolidColorBrush(System.Windows.Media.Color.FromRgb(85, 105, 123));
        _hostSummary.TextWrapping = TextWrapping.Wrap;
        _hostSummary.Margin = new Thickness(0, 5, 0, 0);
        header.Children.Add(_hostSummary);
        Grid.SetRow(header, 0);
        root.Children.Add(header);

        _search.Margin = new Thickness(0, 0, 0, 10);
        _search.Height = 34;
        _search.Padding = new Thickness(8, 5, 8, 5);
        _search.FontSize = 12;
        _search.ToolTip = "Filter by tool, toolbar button, ribbon panel or native command.";
        _search.TextChanged += (_, _) => RenderItems();
        Grid.SetRow(_search, 1);
        root.Children.Add(_search);

        var tabs = new System.Windows.Controls.TabControl();
        var toolTab = new TabItem { Header = "Executable host tools" };
        var toolPanel = new DockPanel { LastChildFill = true };
        _toolSummary.Margin = new Thickness(0, 0, 0, 8);
        _toolSummary.FontSize = 11;
        _toolSummary.Foreground = System.Windows.Media.Brushes.DimGray;
        DockPanel.SetDock(_toolSummary, Dock.Top);
        toolPanel.Children.Add(_toolSummary);
        var toolScroll = new ScrollViewer
        {
            VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
            HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled,
            Content = _toolItems
        };
        toolPanel.Children.Add(toolScroll);
        toolTab.Content = toolPanel;

        var surfaceTab = new TabItem { Header = "Observed ribbon / toolbar" };
        var surfacePanel = new DockPanel { LastChildFill = true };
        _surfaceSummary.Margin = new Thickness(0, 0, 0, 8);
        _surfaceSummary.FontSize = 11;
        _surfaceSummary.Foreground = System.Windows.Media.Brushes.DimGray;
        DockPanel.SetDock(_surfaceSummary, Dock.Top);
        surfacePanel.Children.Add(_surfaceSummary);
        var surfaceScroll = new ScrollViewer
        {
            VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
            HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled,
            Content = _surfaceItems
        };
        surfacePanel.Children.Add(surfaceScroll);
        surfaceTab.Content = surfacePanel;

        tabs.Items.Add(toolTab);
        tabs.Items.Add(surfaceTab);
        Grid.SetRow(tabs, 2);
        root.Children.Add(tabs);
        Content = root;

        RenderItems();
    }

    private void ReadContext(string contextJson)
    {
        if (string.IsNullOrWhiteSpace(contextJson)) return;
        try
        {
            using JsonDocument document = JsonDocument.Parse(contextJson);
            JsonElement root = document.RootElement;
            if (root.ValueKind != JsonValueKind.Object) return;
            if (root.TryGetProperty("host_contexts", out JsonElement contexts) &&
                contexts.ValueKind == JsonValueKind.Array)
            {
                foreach (JsonElement context in contexts.EnumerateArray())
                    ReadOneHostContext(context);
            }
            else ReadOneHostContext(root);
        }
        catch (JsonException)
        {
            // Unavailable context must never be represented as a live tool/UI inventory.
        }
        _tools.Sort((a, b) =>
        {
            int category = string.Compare(a.Category, b.Category, StringComparison.Ordinal);
            if (category != 0) return category;
            int host = string.Compare(a.HostId, b.HostId, StringComparison.Ordinal);
            return host != 0 ? host : string.Compare(a.ToolId, b.ToolId, StringComparison.Ordinal);
        });
        _surfaces.Sort((a, b) =>
        {
            int category = string.Compare(a.Category, b.Category, StringComparison.Ordinal);
            if (category != 0) return category;
            int host = string.Compare(a.HostId, b.HostId, StringComparison.Ordinal);
            if (host != 0) return host;
            int location = string.Compare(a.Location, b.Location, StringComparison.Ordinal);
            return location != 0 ? location : string.Compare(a.Label, b.Label, StringComparison.Ordinal);
        });
    }

    private void ReadOneHostContext(JsonElement root)
    {
        if (root.ValueKind != JsonValueKind.Object) return;
        string hostId = ReadString(root, "host_id", _hostId);
        if (hostId.Length == 0) return;
        string connection = ReadString(root, "connection", "unknown connection state");
        string product = ReadString(root, "product", ReadString(root, "product_name", hostId));
        string applicationVersionText = ReadString(root, "application_version", "unknown version");
        _hostStatuses.Add(hostId.ToUpperInvariant() + ": " + connection + " • " + product + " " + applicationVersionText);
        if (root.TryGetProperty("available_native_tools", out JsonElement tools) &&
            tools.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement item in tools.EnumerateArray())
            {
                string host = ReadString(item, "host");
                string id = ReadString(item, "tool_id");
                string schemaVersion = ReadString(item, "schema_version");
                string hash = ReadString(item, "schema_sha256");
                string description = ReadString(item, "description");
                if (!string.Equals(host, hostId, StringComparison.Ordinal) ||
                    !id.StartsWith(hostId + ".", StringComparison.Ordinal) ||
                    schemaVersion.Length == 0 || hash.Length != 64 ||
                    !item.TryGetProperty("schema", out JsonElement schema) ||
                    schema.ValueKind != JsonValueKind.Object)
                    continue;
                string schemaTerms = schema.GetRawText();
                string category = Categorise(id + " " + description + " " + schemaTerms);
                _tools.Add(new ToolEntry
                {
                    HostId = hostId,
                    ToolId = id,
                    SchemaVersion = schemaVersion,
                    SchemaHash = hash,
                    ReadOnly = item.TryGetProperty("read_only", out JsonElement ro) &&
                        ro.ValueKind == JsonValueKind.True,
                    Category = category,
                    Description = description,
                    SearchTerms = BuildToolSearchTerms(hostId, id, category, description, schemaTerms)
                });
            }
        }
        if (root.TryGetProperty("native_ui_catalog", out JsonElement catalog) &&
            catalog.ValueKind == JsonValueKind.Object)
            ReadCatalog(catalog, hostId);
    }

    private void ReadCatalog(JsonElement catalog, string hostId)
    {
        if (catalog.TryGetProperty("observed_controls", out JsonElement observed) &&
            observed.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement item in observed.EnumerateArray())
            {
                AddSurface(
                    ReadString(item, "text", ReadString(item, "label", ReadString(item, "id"))),
                    ReadString(item, "surface", ReadString(item, "ribbon_tab", ReadString(item, "active_workbench"))),
                    ReadString(item, "panel", ReadString(item, "toolbar")),
                    ReadString(item, "command", ReadString(item, "native_command_identifier")),
                    ReadBool(item, "is_visible", ReadBool(item, "visible")),
                    ReadBool(item, "is_enabled", ReadBool(item, "enabled")),
                    "Live UI control", hostId);
            }
        }

        if (catalog.TryGetProperty("tabs", out JsonElement tabs) && tabs.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement tab in tabs.EnumerateArray())
            {
                string tabName = ReadString(tab, "title", ReadString(tab, "id", "Ribbon"));
                if (!tab.TryGetProperty("panels", out JsonElement panels) || panels.ValueKind != JsonValueKind.Array)
                    continue;
                foreach (JsonElement panel in panels.EnumerateArray())
                {
                    string panelName = ReadString(panel, "title", ReadString(panel, "id", "Panel"));
                    if (!panel.TryGetProperty("items", out JsonElement items) || items.ValueKind != JsonValueKind.Array)
                        continue;
                    foreach (JsonElement item in items.EnumerateArray())
                        ReadAutodeskItem(item, tabName, panelName, 0, hostId);
                }
            }
        }

        if (catalog.TryGetProperty("toolbars", out JsonElement toolbars) && toolbars.ValueKind == JsonValueKind.Array)
        {
            string workbench = ReadString(catalog, "active_workbench", "FreeCAD");
            foreach (JsonElement toolbar in toolbars.EnumerateArray())
            {
                string toolbarName = ReadString(toolbar, "title", ReadString(toolbar, "object_name", "Toolbar"));
                if (!toolbar.TryGetProperty("actions", out JsonElement actions) || actions.ValueKind != JsonValueKind.Array)
                    continue;
                foreach (JsonElement action in actions.EnumerateArray())
                {
                    AddSurface(
                        ReadString(action, "text", ReadString(action, "tooltip", ReadString(action, "object_name"))),
                        workbench,
                        toolbarName,
                        ReadString(action, "command_data"),
                        ReadBool(action, "visible"),
                        ReadBool(action, "enabled"),
                        "FreeCAD QAction", hostId);
                }
            }
        }

        if (catalog.TryGetProperty("registered_commands", out JsonElement commands) &&
            commands.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement command in commands.EnumerateArray())
            {
                if (command.ValueKind != JsonValueKind.String) continue;
                string id = command.GetString() ?? "";
                if (id.Length > 0)
                    AddSurface(id, ReadString(catalog, "active_workbench", "FreeCAD"),
                        "Registered FreeCAD command", id, false, false, "Registered command ID", hostId);
            }
        }

        if (catalog.TryGetProperty("selected_registered_commands", out JsonElement selectedCommands) &&
            selectedCommands.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement command in selectedCommands.EnumerateArray())
            {
                if (command.ValueKind == JsonValueKind.String)
                {
                    string id = command.GetString() ?? "";
                    if (id.Length > 0)
                        AddSurface(id, "FreeCAD", "Registered command", id, false, false, "Registered command ID", hostId);
                }
            }
        }

        if (catalog.TryGetProperty("mcp_tools", out JsonElement mcpTools) && mcpTools.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement tool in mcpTools.EnumerateArray())
            {
                string id = ReadString(tool, "name");
                if (id.Length > 0)
                    AddSurface(id, "BIMCraft live MCP", "tools/list",
                        id, true, true, "Live MCP tool", hostId);
            }
        }

        if (catalog.TryGetProperty("native_command_catalog", out JsonElement nativeCommands))
        {
            JsonElement commandItems = nativeCommands;
            if (nativeCommands.ValueKind == JsonValueKind.Object)
            {
                if (nativeCommands.TryGetProperty("commands", out JsonElement nested)) commandItems = nested;
                else if (nativeCommands.TryGetProperty("items", out nested)) commandItems = nested;
            }
            if (commandItems.ValueKind == JsonValueKind.Array)
            {
                foreach (JsonElement command in commandItems.EnumerateArray())
                {
                    string id = ReadString(command, "id", ReadString(command, "name"));
                    if (id.Length > 0)
                        AddSurface(ReadString(command, "label", id), "BIMCraft live command catalogue",
                            ReadString(command, "menu", "Command"), id,
                            ReadBool(command, "visible", false), ReadBool(command, "enabled", false),
                            "Native command ID", hostId);
                }
            }
        }
    }

    private void ReadAutodeskItem(JsonElement item, string tab, string panel, int depth, string hostId)
    {
        if (depth > 4 || item.ValueKind != JsonValueKind.Object) return;
        string id = ReadString(item, "id");
        string label = ReadString(item, "text", ReadString(item, "tooltip", id));
        string command = ReadString(item, "command_parameter", ReadString(item, "command"));
        if (id.Length > 0 || label.Length > 0 || command.Length > 0)
            AddSurface(label, tab, panel, command,
                ReadBool(item, "is_visible"), ReadBool(item, "is_enabled"), "Autodesk ribbon control", hostId);
        if (item.TryGetProperty("children", out JsonElement children) && children.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement child in children.EnumerateArray())
                ReadAutodeskItem(child, tab, panel + " / " + (label.Length > 0 ? label : id), depth + 1, hostId);
        }
    }

    private void AddSurface(string label, string location, string panel, string command,
        bool visible, bool enabled, string kind, string hostId)
    {
        if (string.IsNullOrWhiteSpace(label) && string.IsNullOrWhiteSpace(command)) return;
        if (_surfaces.Count >= 3000) return;
        string cleanLabel = string.IsNullOrWhiteSpace(label) ? command : label;
        string cleanLocation = (location + " / " + panel).Trim(' ', '/');
        if (_surfaces.Any(item =>
            string.Equals(item.HostId, hostId, StringComparison.Ordinal) &&
            string.Equals(item.Label, cleanLabel, StringComparison.OrdinalIgnoreCase) &&
            string.Equals(item.Location, cleanLocation, StringComparison.OrdinalIgnoreCase) &&
            string.Equals(item.CommandId, command, StringComparison.OrdinalIgnoreCase)))
            return;
        _surfaces.Add(new SurfaceEntry
        {
            HostId = hostId,
            Category = Categorise(command + " " + cleanLabel),
            Label = cleanLabel,
            Location = cleanLocation,
            CommandId = command,
            Visible = visible,
            Enabled = enabled,
            Kind = kind
        });
    }

    private void RenderItems()
    {
        _hostSummary.Text = string.Join("   |   ", _hostStatuses.Distinct(StringComparer.Ordinal));
        string filter = (_search.Text ?? "").Trim();
        _toolItems.Children.Clear();
        var tools = _tools.Where(item =>
            filter.Length == 0 ||
            item.SearchTerms.IndexOf(filter, StringComparison.OrdinalIgnoreCase) >= 0).ToArray();

        _toolSummary.Text = _tools.Count == 0
            ? "No live typed tools were published by this connected host. Connect or refresh the native adapter; documentation and button labels are not executable permissions."
            : _tools.Count + " live typed tools. Mutating actions still require review, explicit approval and a native execution receipt.";
        if (tools.Length == 0)
            _toolItems.Children.Add(EmptyState("No executable tool matches this search."));
        foreach (ToolEntry tool in tools)
        {
            string friendly = tool.ToolId.Substring(tool.HostId.Length + 1).Replace('_', ' ');
            var card = MakeCard(
                tool.HostId.ToUpperInvariant() + "  •  " + tool.Category,
                friendly,
                string.IsNullOrWhiteSpace(tool.Description) ? tool.ToolId : tool.Description,
                tool.SchemaVersion + " • " + (tool.ReadOnly ? "read-only" : "approval required"));
            var ask = new Button
            {
                Content = "Ask NextAI to use this",
                Padding = new Thickness(10, 5, 10, 5),
                HorizontalAlignment = System.Windows.HorizontalAlignment.Left,
                Margin = new Thickness(0, 8, 0, 0)
            };
            ask.Click += (_, _) =>
            {
                _askNextAI(tool.HostId, "Use the active " + tool.HostId + " host's exact live native tool " + tool.ToolId +
                    " (schema version " + tool.SchemaVersion + ") for this task. Check the active document and required arguments, ask only for missing information, then present the native action for approval. Do not execute until I approve it.");
                Close();
            };
            ((StackPanel)card.Child).Children.Add(ask);
            _toolItems.Children.Add(card);
        }

        _surfaceItems.Children.Clear();
        var surfaces = _surfaces.Where(item =>
            filter.Length == 0 ||
            item.Category.IndexOf(filter, StringComparison.OrdinalIgnoreCase) >= 0 ||
            item.Label.IndexOf(filter, StringComparison.OrdinalIgnoreCase) >= 0 ||
            item.HostId.IndexOf(filter, StringComparison.OrdinalIgnoreCase) >= 0 ||
            item.Location.IndexOf(filter, StringComparison.OrdinalIgnoreCase) >= 0 ||
            item.CommandId.IndexOf(filter, StringComparison.OrdinalIgnoreCase) >= 0).ToArray();

        _surfaceSummary.Text = _surfaces.Count == 0
            ? "No live ribbon/toolbar capture is present in the current host context. This pane will not invent toolbar buttons."
            : _surfaces.Count + " observed controls/command IDs. This is a read-only inventory; a visible control is not an executable NextAI action.";
        if (surfaces.Length == 0)
            _surfaceItems.Children.Add(EmptyState("No observed control matches this search."));
        foreach (SurfaceEntry surface in surfaces)
        {
            string status = surface.Kind + " • " +
                (surface.Visible ? "visible" : "visibility not confirmed") + " • " +
                (surface.Enabled ? "enabled" : "not enabled / not confirmed");
            var card = MakeCard(surface.Category + "  •  " + surface.HostId.ToUpperInvariant() + " / " + surface.Location, surface.Label,
                surface.CommandId.Length > 0 ? surface.CommandId : "No command identifier exposed",
                status);
            var ask = new Button
            {
                Content = "Ask about this control",
                Padding = new Thickness(10, 5, 10, 5),
                HorizontalAlignment = System.Windows.HorizontalAlignment.Left,
                Margin = new Thickness(0, 8, 0, 0)
            };
            ask.Click += (_, _) =>
            {
                _askNextAI(surface.HostId, "In the current " + surface.HostId + " application, explain the observed control " +
                    surface.Label + " in " + surface.Location + " (command ID: " +
                    (surface.CommandId.Length > 0 ? surface.CommandId : "not exposed") +
                    "). Check whether a matching live typed native tool exists. If it does not, do not simulate a click or claim execution; explain the missing adapter capability.");
                Close();
            };
            ((StackPanel)card.Child).Children.Add(ask);
            _surfaceItems.Children.Add(card);
        }
    }

    private static Border MakeCard(string category, string title, string detail, string status)
    {
        var body = new StackPanel();
        body.Children.Add(new TextBlock
        {
            Text = category,
            FontSize = 9,
            FontWeight = FontWeights.SemiBold,
            Foreground = new SolidColorBrush(System.Windows.Media.Color.FromRgb(23, 109, 141))
        });
        body.Children.Add(new TextBlock
        {
            Text = title,
            FontSize = 14,
            FontWeight = FontWeights.SemiBold,
            Foreground = new SolidColorBrush(System.Windows.Media.Color.FromRgb(22, 38, 56)),
            Margin = new Thickness(0, 3, 0, 0)
        });
        body.Children.Add(new TextBlock
        {
            Text = detail,
            FontSize = 10,
            Foreground = System.Windows.Media.Brushes.DimGray,
            TextWrapping = TextWrapping.Wrap,
            Margin = new Thickness(0, 2, 0, 0)
        });
        body.Children.Add(new TextBlock
        {
            Text = status,
            FontSize = 10,
            Foreground = new SolidColorBrush(System.Windows.Media.Color.FromRgb(75, 89, 104)),
            Margin = new Thickness(0, 3, 0, 0)
        });
        return new Border
        {
            Background = System.Windows.Media.Brushes.White,
            BorderBrush = new SolidColorBrush(System.Windows.Media.Color.FromRgb(218, 226, 234)),
            BorderThickness = new Thickness(1),
            CornerRadius = new CornerRadius(8),
            Padding = new Thickness(10),
            Margin = new Thickness(0, 0, 0, 8),
            Child = body
        };
    }

    private static UIElement EmptyState(string text)
    {
        return new Border
        {
            Background = System.Windows.Media.Brushes.White,
            BorderBrush = new SolidColorBrush(System.Windows.Media.Color.FromRgb(225, 231, 238)),
            BorderThickness = new Thickness(1),
            CornerRadius = new CornerRadius(8),
            Padding = new Thickness(14),
            Child = new TextBlock { Text = text, TextWrapping = TextWrapping.Wrap, Foreground = System.Windows.Media.Brushes.DimGray }
        };
    }

    private static string BuildToolSearchTerms(
        string hostId,
        string toolId,
        string category,
        string description,
        string schemaTerms)
    {
        string synonyms = category switch
        {
            "Inspect workspace" =>
                "inspect inspection observe view model document query select selection measure dimension properties status context",
            "Edit and recovery" =>
                "undo redo rollback recover restore revert delete remove repair edit correction history",
            "MEP / building services" =>
                "mep building services electrical power lighting socket outlet cable conduit plumbing pipe water drainage sanitary fixture hvac heating cooling ventilation duct air conditioning sprinkler fire protection",
            "Architecture / BIM" =>
                "architecture architectural house home bungalow duplex apartment mansion residential floor plan floorplan room bedroom bathroom kitchen living dining wall partition door window opening stair stairs staircase dog leg landing ramp railing roof slab level storey story elevation section grid space building",
            "Sketch constraints" =>
                "sketch constraint coincident horizontal vertical perpendicular parallel tangent equal radius diameter lock fix dimension",
            "2D drawing / sketch" =>
                "2d drafting draw line segment polyline pline circle arc rectangle polygon ellipse spline wire point hatch outline profile",
            "Modify geometry" =>
                "modify edit move copy rotate mirror align join split array stretch scale trim extend offset fillet chamfer pattern erase delete geometry",
            "Dimensions / annotation / sheets" =>
                "dimension dimensions annotate annotation text label tag note leader layer detail sheet title block schedule callout",
            "3D solids / mechanical" =>
                "3d solid solids mechanical part component assembly bracket shaft hole slot pad pocket extrude revolve sweep loft fuse boolean fillet chamfer feature body",
            "Views / sheets" =>
                "view views section elevation camera render zoom projection drawing sheet visualization",
            "Project / file" =>
                "project file document save open close reopen import export publish",
            _ => "native host operation tool"
        };

        return string.Join(" ", new[]
        {
            hostId, toolId, category, description, schemaTerms.Replace('_', ' '), synonyms
        });
    }

    private static string Categorise(string id)
    {
        string value = id.ToLowerInvariant();

        // Shared semantic groups intentionally describe user intent, not API equivalence.
        // A tool remains bound to its originating host ID and exact live schema.
        if (ContainsAny(value, "inspect", "query", "context", "select", "measure", "properties"))
            return "Inspect workspace";
        if (ContainsAny(value, "undo", "redo", "recover", "rollback"))
            return "Edit and recovery";
        if (ContainsAny(value, "mep", "pipe", "duct", "conduit", "cable", "electrical",
                "plumbing", "hvac", "device", "terminal", "sprinkler"))
            return "MEP / building services";
        if (ContainsAny(value, "floor_plan", "wall", "room", "door", "window", "roof",
                "stair", "level", "slab", "beam", "column", "grid", "floor", "space",
                "building", "architecture", "ramp", "railing"))
            return "Architecture / BIM";
        if (ContainsAny(value, "coincident", "horizontal", "vertical", "tangent",
                "constrain", "constraint", "equal", "radius", "sketcher"))
            return "Sketch constraints";
        if (ContainsAny(value, "line", "polyline", "pline", "circle", "arc", "rectangle",
                "spline", "wire", "polygon", "ellipse", "point", "hatch"))
            return "2D drawing / sketch";
        if (ContainsAny(value, "trim", "extend", "offset", "move", "copy", "rotate",
                "mirror", "align", "join", "split", "array", "stretch", "scale",
                "fillet", "chamfer", "pattern", "delete", "modify", "edit"))
            return "Modify geometry";
        if (ContainsAny(value, "dimension", "annotate", "annotation", "text", "label",
                "tag", "note", "leader", "layer", "detail", "schedule", "title_block"))
            return "Dimensions / annotation / sheets";
        if (ContainsAny(value, "extrude", "revolve", "pad", "pocket", "part", "body",
                "solid", "sweep", "loft", "fuse", "boolean", "common", "hole",
                "shaft", "bracket", "mechanical", "feature"))
            return "3D solids / mechanical";
        if (ContainsAny(value, "view", "section", "elevation", "camera", "render",
                "sheet", "projection", "zoom", "visualization"))
            return "Views / sheets";
        if (ContainsAny(value, "save", "open", "new_project", "export", "import",
                "publish", "close", "document"))
            return "Project / file";
        return "Host-specific tools";
    }

    private static bool ContainsAny(string value, params string[] tokens)
    {
        foreach (string token in tokens)
            if (value.IndexOf(token, StringComparison.Ordinal) >= 0)
                return true;
        return false;
    }

    private static string ReadString(JsonElement value, string key, string fallback = "")
    {
        return value.ValueKind == JsonValueKind.Object &&
            value.TryGetProperty(key, out JsonElement node) &&
            node.ValueKind == JsonValueKind.String
                ? node.GetString() ?? fallback
                : fallback;
    }

    private static bool ReadBool(JsonElement value, string key, bool fallback = false)
    {
        return value.ValueKind == JsonValueKind.Object &&
            value.TryGetProperty(key, out JsonElement node) &&
            node.ValueKind is JsonValueKind.True or JsonValueKind.False
                ? node.GetBoolean()
                : fallback;
    }
}
