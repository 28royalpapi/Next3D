using System.Net.Http;
using System.Text;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using Autodesk.Revit.Attributes;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Architecture;
using Autodesk.Revit.DB.Structure;
using Autodesk.Revit.UI;

namespace NextAI.Revit;

public sealed class NextAIApplication : IExternalApplication
{
    internal static readonly Guid PaneGuid = new("A0D8FAE3-A93B-4764-B024-E9A1C1D641C0");
    private static NextAIPage? _page;
    private static NextAIEventHandler? _handler;
    private static ExternalEvent? _externalEvent;

    public Result OnStartup(UIControlledApplication application)
    {
        Environment.SetEnvironmentVariable("NEXTAI_HOST_ID", "revit");
        _handler = new NextAIEventHandler();
        _externalEvent = ExternalEvent.Create(_handler);
        _page = new NextAIPage(_handler, _externalEvent);
        application.RegisterDockablePane(new DockablePaneId(PaneGuid), "NextAI Engineering Workspace", new NextAIPaneProvider(_page));
        application.ControlledApplication.ApplicationInitialized += async (_, _) =>
        {
            try { await BrokerRegistration.RegisterAsync(application.ControlledApplication.VersionNumber); }
            catch { /* Revit startup must remain usable when the optional local broker is absent. */ }
        };
        return Result.Succeeded;
    }

    public Result OnShutdown(UIControlledApplication application)
    {
        _externalEvent?.Dispose();
        _externalEvent = null;
        _handler = null;
        _page = null;
        return Result.Succeeded;
    }
}

internal sealed class NextAIPaneProvider : IDockablePaneProvider
{
    private readonly FrameworkElement _page;
    internal NextAIPaneProvider(FrameworkElement page) => _page = page;

    public void SetupDockablePane(DockablePaneProviderData data)
    {
        data.FrameworkElement = _page;
        data.InitialState = new DockablePaneState { DockPosition = DockPosition.Right };
    }
}

internal enum RequestKind { None, InspectProject, CreateSampleWall }

internal sealed class NextAIEventHandler : IExternalEventHandler
{
    private readonly object _gate = new();
    private RequestKind _request;

    internal void Queue(RequestKind request)
    {
        lock (_gate) _request = request;
    }

    public string GetName() => "NextAI native Revit operation dispatcher";

    public void Execute(UIApplication uiapp)
    {
        RequestKind request;
        lock (_gate) { request = _request; _request = RequestKind.None; }
        var doc = uiapp.ActiveUIDocument?.Document;
        if (doc is null) { TaskDialog.Show("NextAI", "Open a Revit project first."); return; }

        if (request == RequestKind.InspectProject)
        {
            var levels = new FilteredElementCollector(doc).OfClass(typeof(Level)).Cast<Level>()
                .OrderBy(level => level.Elevation).Select(level => level.Name).ToArray();
            var elements = new FilteredElementCollector(doc).WhereElementIsNotElementType().GetElementCount();
            TaskDialog.Show("NextAI project inspection",
                $"Host: Revit {uiapp.Application.VersionNumber}\nProject: {doc.Title}\nLevels: {levels.Length}\nModel instances: {elements}\n" +
                string.Join(", ", levels));
            return;
        }

        if (request == RequestKind.CreateSampleWall)
        {
            var level = new FilteredElementCollector(doc).OfClass(typeof(Level)).Cast<Level>()
                .OrderBy(item => item.Elevation).FirstOrDefault();
            var wallType = new FilteredElementCollector(doc).OfClass(typeof(WallType)).Cast<WallType>()
                .FirstOrDefault(item => item.Kind == WallKind.Basic);
            if (level is null || wallType is null)
            {
                TaskDialog.Show("NextAI", "A level and basic wall type are required. No changes were made.");
                return;
            }

            var mm = UnitTypeId.Millimeters;
            var start = new XYZ(0, 0, level.Elevation);
            var end = new XYZ(UnitUtils.ConvertToInternalUnits(5000, mm), 0, level.Elevation);
            var height = UnitUtils.ConvertToInternalUnits(3000, mm);
            using var transaction = new Transaction(doc, "NextAI: create sample native wall");
            transaction.Start();
            try
            {
                var wall = Wall.Create(doc, Line.CreateBound(start, end), wallType.Id, level.Id, height, 0, false, false);
                doc.Regenerate();
                if (wall is null || wall.Location is not LocationCurve curve ||
                    Math.Abs(curve.Curve.Length - UnitUtils.ConvertToInternalUnits(5000, mm)) > 0.01)
                    throw new InvalidOperationException("Revit wall geometry validation failed.");
                transaction.Commit();
                TaskDialog.Show("NextAI", $"Created native Revit wall. Element ID: {wall.Id.Value}\nLength: 5000 mm\nHeight: 3000 mm.");
            }
            catch (Exception ex)
            {
                transaction.RollBack();
                TaskDialog.Show("NextAI operation failed", ex.Message);
            }
        }
    }
}

internal sealed class NextAIPage : UserControl
{
    internal NextAIPage(NextAIEventHandler handler, ExternalEvent externalEvent)
    {
        var panel = new StackPanel { Margin = new Thickness(12) };
        panel.Children.Add(new TextBlock
        {
            Text = "NextAI Engineering Workspace\nDetected host: Autodesk Revit",
            FontSize = 16, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 0, 0, 12)
        });
        var inspect = new Button { Content = "Inspect active BIM project", Margin = new Thickness(0, 0, 0, 8), Padding = new Thickness(8) };
        inspect.Click += (_, _) => { handler.Queue(RequestKind.InspectProject); externalEvent.Raise(); };
        var create = new Button { Content = "Create sample 5 m × 3 m wall", Margin = new Thickness(0, 0, 0, 8), Padding = new Thickness(8) };
        create.Click += (_, _) =>
        {
            var answer = MessageBox.Show(
                "Create a native 5,000 mm long × 3,000 mm high wall at the first project level?",
                "Confirm NextAI BIM change", MessageBoxButton.YesNo, MessageBoxImage.Question);
            if (answer != MessageBoxResult.Yes) return;
            handler.Queue(RequestKind.CreateSampleWall);
            externalEvent.Raise();
        };
        panel.Children.Add(inspect);
        panel.Children.Add(create);
        Content = panel;
    }
}

internal static class BrokerRegistration
{
    private static readonly HttpClient Http = new() { Timeout = TimeSpan.FromSeconds(2) };

    internal static async Task RegisterAsync(string version)
    {
        var tokenPath = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "NextAI", "broker.token");
        if (!File.Exists(tokenPath)) return;
        var token = (await File.ReadAllTextAsync(tokenPath)).Trim();
        if (token.Length < 32) return;
        var payload = new
        {
            host = new
            {
                host_id = "revit",
                product_name = "Autodesk Revit",
                application_version = version,
                adapter_id = "revit-dotnet",
                adapter_version = "0.1.0",
                api_version = version,
                operating_system = "windows",
                capability_profile = "building-bim"
            },
            capabilities = new[]
            {
                new { id = "revit.inspect_project", access = "observe", status = "implemented" },
                new { id = "revit.create_wall", access = "create", status = "implemented" }
            }
        };
        using var request = new HttpRequestMessage(HttpMethod.Post, "http://127.0.0.1:8020/v1/hosts/register");
        request.Headers.Authorization = new System.Net.Http.Headers.AuthenticationHeaderValue("Bearer", token);
        request.Content = new StringContent(JsonSerializer.Serialize(payload), Encoding.UTF8, "application/json");
        using var response = await Http.SendAsync(request);
        response.EnsureSuccessStatusCode();
    }
}
