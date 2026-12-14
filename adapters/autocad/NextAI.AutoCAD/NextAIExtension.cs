using System.Net.Http;
using System.Text;
using System.Text.Json;
using Autodesk.AutoCAD.Runtime;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using Autodesk.AutoCAD.Windows;
using System.Windows.Forms.Integration;
using NextAI.DotNetWorkspace;
using AcApp = Autodesk.AutoCAD.ApplicationServices.Core.Application;

[assembly: ExtensionApplication(typeof(NextAI.AutoCAD.NextAIExtension))]
[assembly: CommandClass(typeof(NextAI.AutoCAD.NextAICommands))]

namespace NextAI.AutoCAD;

public sealed class NextAIExtension : IExtensionApplication
{
    internal static PaletteSet? Palette;
    public void Initialize()
    {
        Environment.SetEnvironmentVariable("NEXTAI_HOST_ID", "autocad");
        AcApp.DocumentManager.DocumentCreated += (_, _) => UpdatePanel();
        AcApp.DocumentManager.DocumentActivated += (_, _) => UpdatePanel();
    }

    public void Terminate() { }

    [CommandMethod("NEXTAI", CommandFlags.Session)]
    public static void ShowWorkspace()
    {
        Palette ??= BuildPalette();
        Palette.Visible = true;
        UpdatePanel();
    }

    private static PaletteSet BuildPalette()
    {
        var palette = new PaletteSet("NextAI Engineering Workspace",
            new Guid("A4CEFA7D-4E47-4CE3-9DD4-2B2D6B29A7E1"))
        {
            Style = PaletteSetStyles.ShowAutoHideButton | PaletteSetStyles.ShowCloseButton,
            MinimumSize = new System.Drawing.Size(300, 220),
            Size = new System.Drawing.Size(360, 420)
        };
        palette.Add("NextAI", new NextAIWorkspaceControl());
        return palette;
    }

    internal static void UpdatePanel()
    {
        if (Palette is null) return;
        Palette.Text = $"NextAI — AutoCAD {HostInfo.Version()}";
    }
}

internal static class HostInfo
{
    internal static string Version()
    {
        try { return Convert.ToString(AcApp.GetSystemVariable("ACADVER")) ?? "unknown"; }
        catch { return "unknown"; }
    }

    internal static string Product()
    {
        try { return Convert.ToString(AcApp.GetSystemVariable("PRODUCT")) ?? "AutoCAD"; }
        catch { return "AutoCAD"; }
    }
}

internal sealed class NextAIWorkspaceControl : System.Windows.Forms.UserControl
{
    private readonly System.Windows.Forms.Label _status = new()
    {
        Dock = System.Windows.Forms.DockStyle.Top,
        Height = 70,
        Text = "Detected host: AutoCAD",
        AutoSize = false
    };

    public NextAIWorkspaceControl()
    {
        var layout = new System.Windows.Forms.FlowLayoutPanel
        {
            Dock = System.Windows.Forms.DockStyle.Fill,
            FlowDirection = System.Windows.Forms.FlowDirection.TopDown,
            Padding = new System.Windows.Forms.Padding(12),
            WrapContents = false,
            AutoScroll = true
        };
        var connect = new System.Windows.Forms.Button { Text = "Connect to local NextAI", AutoSize = true };
        var inspect = new System.Windows.Forms.Button { Text = "Inspect active drawing", AutoSize = true };
        var create = new System.Windows.Forms.Button { Text = "Create sample line (current drawing units)", AutoSize = true };
        var designer = new NextAIDesignerControl("autocad", HostInfo.Version(), CurrentDrawingContext);
        designer.PlanApproved += (_, args) =>
        {
            NextAICommands.PendingFloorPlanJson = args.FloorPlanJson;
            AcApp.DocumentManager.MdiActiveDocument?.SendStringToExecute("NEXTAIBUILDFLOORPLAN ", true, false, false);
        };
        var designerHost = new ElementHost
        {
            Child = designer,
            Width = 680,
            Height = 560,
            AutoSize = false
        };
        connect.Click += async (_, _) =>
        {
            try
            {
                await BrokerRegistration.RegisterAsync();
                _status.Text = $"Connected to local NextAI\nAutoCAD {HostInfo.Version()}";
            }
            catch (Exception ex) { _status.Text = "NextAI broker unavailable: " + ex.Message; }
        };
        inspect.Click += (_, _) => AcApp.DocumentManager.MdiActiveDocument?.SendStringToExecute("NEXTAIINSPECT ", true, false, false);
        create.Click += (_, _) => AcApp.DocumentManager.MdiActiveDocument?.SendStringToExecute("NEXTAICREATELINE ", true, false, false);
        layout.Controls.Add(_status);
        layout.Controls.Add(connect);
        layout.Controls.Add(inspect);
        layout.Controls.Add(create);
        layout.Controls.Add(designerHost);
        Controls.Add(layout);
    }

    private static string CurrentDrawingContext()
    {
        var doc = AcApp.DocumentManager.MdiActiveDocument;
        if (doc is null) return "No drawing is currently open.";
        return $"Drawing: {doc.Name}; host version: {HostInfo.Version()}; drawing units enum: {doc.Database.Insunits}. " +
               "The current model-space geometry is the source of truth. Inspect before modifying existing geometry.";
    }
}

internal static class BrokerRegistration
{
    private static readonly HttpClient Http = new() { Timeout = TimeSpan.FromSeconds(2) };

    internal static async Task RegisterAsync()
    {
        var tokenPath = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "NextAI", "broker.token");
        if (!File.Exists(tokenPath)) throw new FileNotFoundException("Install NextAI and its local broker token first.");
        var token = (await File.ReadAllTextAsync(tokenPath)).Trim();
        if (token.Length < 32) throw new InvalidOperationException("NextAI broker token is invalid.");
        var payload = new
        {
            host = new
            {
                host_id = "autocad",
                product_name = HostInfo.Product(),
                application_version = HostInfo.Version(),
                adapter_id = "autocad-managed-dotnet",
                adapter_version = "0.1.0",
                api_version = HostInfo.Version(),
                operating_system = "windows",
                capability_profile = "general-cad"
            },
            capabilities = new[]
            {
                new { id = "autocad.inspect_drawing", access = "observe", status = "implemented" },
                new { id = "autocad.create_line", access = "create", status = "implemented" },
                new { id = "autocad.create_layer", access = "create", status = "implemented" }
            }
        };
        using var request = new HttpRequestMessage(HttpMethod.Post, "http://127.0.0.1:8020/v1/hosts/register");
        request.Headers.Authorization = new System.Net.Http.Headers.AuthenticationHeaderValue("Bearer", token);
        request.Content = new StringContent(JsonSerializer.Serialize(payload), Encoding.UTF8, "application/json");
        using var response = await Http.SendAsync(request);
        response.EnsureSuccessStatusCode();
    }
}

public sealed class NextAICommands
{
    internal static string? PendingFloorPlanJson;

    [CommandMethod("NEXTAIBUILDFLOORPLAN")]
    public void BuildApprovedFloorPlan()
    {
        var doc = AcApp.DocumentManager.MdiActiveDocument;
        if (doc is null) return;
        string? json = PendingFloorPlanJson;
        PendingFloorPlanJson = null;
        if (string.IsNullOrWhiteSpace(json))
        {
            AcApp.ShowAlertDialog("No approved NextAI floor-plan proposal is queued.");
            return;
        }
        try
        {
            var spec = FloorPlanBuilder.FromContractJson(json);
            var receipt = FloorPlanBuilder.Build(doc, spec, userApproved: true);
            AcApp.ShowAlertDialog(
                $"NextAI generated the native AutoCAD floor-plan drawing.\\n" +
                $"Rooms: {receipt["room_count"]}; entities created: {receipt["created_object_count"]}.\\n" +
                "This is an editable DWG drafting plan, not a semantic BIM model. Save the drawing to keep it.");
        }
        catch (Exception ex)
        {
            AcApp.ShowAlertDialog("NextAI did not complete the floor plan. The DWG transaction was rolled back.\\n" + ex.Message);
        }
    }

    [CommandMethod("NEXTAIINSPECT")]
    public void InspectDrawing()
    {
        var doc = AcApp.DocumentManager.MdiActiveDocument;
        if (doc is null) return;
        using var tr = doc.Database.TransactionManager.StartTransaction();
        var blockTable = (BlockTable)tr.GetObject(doc.Database.BlockTableId, OpenMode.ForRead);
        var modelSpace = (BlockTableRecord)tr.GetObject(blockTable[BlockTableRecord.ModelSpace], OpenMode.ForRead);
        var count = modelSpace.Cast<ObjectId>()
            .Count(id => tr.GetObject(id, OpenMode.ForRead, false) is Entity);
        tr.Commit();
        AcApp.ShowAlertDialog($"NextAI inspected {HostInfo.Product()} {HostInfo.Version()}\nDrawing: {doc.Name}\nModel-space entities: {count}");
    }

    [CommandMethod("NEXTAICREATELINE")]
    public void CreateLine()
    {
        var doc = AcApp.DocumentManager.MdiActiveDocument;
        if (doc is null) return;
        var answer = System.Windows.Forms.MessageBox.Show(
            "Create a 1000-unit line on layer NEXTAI-ASSISTANT in model space?",
            "Confirm NextAI drawing change",
            System.Windows.Forms.MessageBoxButtons.YesNo,
            System.Windows.Forms.MessageBoxIcon.Question);
        if (answer != System.Windows.Forms.DialogResult.Yes) return;

        using (doc.LockDocument())
        using (var tr = doc.Database.TransactionManager.StartTransaction())
        {
            var db = doc.Database;
            var layers = (LayerTable)tr.GetObject(db.LayerTableId, OpenMode.ForRead);
            const string layerName = "NEXTAI-ASSISTANT";
            ObjectId layerId;
            if (layers.Has(layerName)) layerId = layers[layerName];
            else
            {
                layers.UpgradeOpen();
                var layer = new LayerTableRecord { Name = layerName };
                layerId = layers.Add(layer);
                tr.AddNewlyCreatedDBObject(layer, true);
            }
            var blockTable = (BlockTable)tr.GetObject(db.BlockTableId, OpenMode.ForRead);
            var modelSpace = (BlockTableRecord)tr.GetObject(blockTable[BlockTableRecord.ModelSpace], OpenMode.ForWrite);
            var line = new Line(new Point3d(0, 0, 0), new Point3d(1000, 0, 0)) { LayerId = layerId };
            modelSpace.AppendEntity(line);
            tr.AddNewlyCreatedDBObject(line, true);
            tr.Commit();
        }
        AcApp.ShowAlertDialog("NextAI created one native AutoCAD line. Use UNDO to reverse the change.");
    }
}
