using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Net;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Architecture;
using Autodesk.Revit.UI;
using Autodesk.Revit.UI.Events;

namespace NextAI.Revit.Legacy
{
    /// <summary>Native startup-loaded NextAI connector for Revit 2014–2020.</summary>
    public sealed class NextAILegacyApplication : IExternalApplication
    {
        internal static readonly Guid PaneGuid = new Guid("8B54B94A-6E19-4E6D-A2C3-7B5A89477F51");
        private static LegacyRevitPage _page;
        private static LegacyRevitEventHandler _handler;
        private static ExternalEvent _externalEvent;
        private static UIControlledApplication _startup;
        private static bool _shown;

        public Result OnStartup(UIControlledApplication application)
        {
            Environment.SetEnvironmentVariable("NEXTAI_HOST_ID", "revit");
            NextAI.DotNetWorkspace.NextAIRuntimeBootstrap.EnsureStarted();
            _handler = new LegacyRevitEventHandler();
            _externalEvent = ExternalEvent.Create(_handler);
            _page = new LegacyRevitPage(_handler, _externalEvent, application.ControlledApplication.VersionNumber);
            application.RegisterDockablePane(
                new DockablePaneId(PaneGuid), "NextAI", new LegacyPaneProvider(_page));
            _startup = application;
            _shown = false;
            application.Idling += ShowOnFirstIdle;
            return Result.Succeeded;
        }

        private static void ShowOnFirstIdle(object sender, IdlingEventArgs args)
        {
            if (_shown || _startup == null) return;
            try
            {
                _startup.GetDockablePane(new DockablePaneId(PaneGuid)).Show();
                _shown = true;
                _startup.Idling -= ShowOnFirstIdle;
                _page.Report("NextAI is open in the native Revit side panel.");
            }
            catch
            {
                // Preserve Revit startup; the panel is still registered and can be shown by a later retry.
            }
        }

        public Result OnShutdown(UIControlledApplication application)
        {
            if (_startup != null) _startup.Idling -= ShowOnFirstIdle;
            _startup = null;
            _externalEvent = null;
            _handler = null;
            _page = null;
            return Result.Succeeded;
        }

        internal static void Report(string message)
        {
            if (_page != null) _page.Report(message);
        }
    }

    internal sealed class LegacyPaneProvider : IDockablePaneProvider
    {
        private readonly FrameworkElement _page;
        public LegacyPaneProvider(FrameworkElement page) { _page = page; }

        public void SetupDockablePane(DockablePaneProviderData data)
        {
            data.FrameworkElement = _page;
            data.InitialState = new DockablePaneState { DockPosition = DockPosition.Right };
        }
    }

    internal sealed class LegacyRevitPage : UserControl
    {
        private readonly LegacyRevitEventHandler _handler;
        private readonly ExternalEvent _externalEvent;
        private readonly System.Windows.Controls.TextBox _prompt;
        private readonly System.Windows.Controls.TextBox _transcript;
        private readonly TextBlock _status;
        private readonly Button _send;
        private readonly Button _approve;
        private Dictionary<string, object> _pendingArgs;

        public LegacyRevitPage(LegacyRevitEventHandler handler, ExternalEvent externalEvent, string hostVersion)
        {
            _handler = handler;
            _externalEvent = externalEvent;
            var root = new DockPanel { LastChildFill = true, Margin = new Thickness(10) };
            var header = new StackPanel { Orientation = Orientation.Vertical, Margin = new Thickness(0, 0, 0, 8) };
            header.Children.Add(new TextBlock
            {
                Text = "NextAI",
                FontSize = 17,
                FontWeight = FontWeights.Bold
            });
            header.Children.Add(new TextBlock
            {
                Text = "Designed by Yakub Muhammed Olajuwon",
                FontSize = 9,
                Foreground = System.Windows.Media.Brushes.SlateGray
            });
            header.Children.Add(new TextBlock
            {
                Text = "Inside Revit · " + (hostVersion ?? "version unavailable"),
                FontSize = 9,
                Foreground = System.Windows.Media.Brushes.SlateGray
            });
            DockPanel.SetDock(header, Dock.Top);
            root.Children.Add(header);

            var footer = new StackPanel { Orientation = Orientation.Vertical, Margin = new Thickness(0, 8, 0, 0) };
            DockPanel.SetDock(footer, Dock.Bottom);
            _status = new TextBlock { Text = "Local model: 127.0.0.1:8001", Margin = new Thickness(0, 0, 0, 6) };
            footer.Children.Add(_status);
            _approve = new Button { Content = "Approve & Create", IsEnabled = false, Height = 32, Margin = new Thickness(0, 4, 0, 0) };
            _approve.Click += OnApprove;
            footer.Children.Add(_approve);
            root.Children.Add(footer);

            _transcript = new System.Windows.Controls.TextBox
            {
                IsReadOnly = true,
                TextWrapping = TextWrapping.Wrap,
                AcceptsReturn = true,
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
                MinHeight = 180
            };
            DockPanel.SetDock(_transcript, Dock.Top);
            root.Children.Add(_transcript);

            var composer = new StackPanel { Orientation = Orientation.Vertical, Margin = new Thickness(0, 8, 0, 8) };
            _prompt = new System.Windows.Controls.TextBox
            {
                Text = "Create a straight Revit wall 5000 mm long and 3000 mm high, 200 mm thick.",
                TextWrapping = TextWrapping.Wrap,
                AcceptsReturn = true,
                MinHeight = 62
            };
            composer.Children.Add(_prompt);
            _send = new Button { Content = "Ask NextAI", Height = 32, Margin = new Thickness(0, 6, 0, 0) };
            _send.Click += OnSend;
            composer.Children.Add(_send);
            DockPanel.SetDock(composer, Dock.Bottom);
            root.Children.Add(composer);

            Content = root;
        }

        private void OnSend(object sender, RoutedEventArgs args)
        {
            if (String.IsNullOrWhiteSpace(_prompt.Text)) return;
            _send.IsEnabled = false;
            _approve.IsEnabled = false;
            _pendingArgs = null;
            _status.Text = "Preparing an operation with the local model…";
            string question = _prompt.Text;
            ThreadPool.QueueUserWorkItem(delegate
            {
                string message = "";
                string error = "";
                Dictionary<string, object> proposal = null;
                try
                {
                    Dictionary<string, object> response = LegacyLocalModel.RequestWall(question);
                    message = Convert.ToString(response["message"]);
                    ArrayList plan = response["plan"] as ArrayList;
                    if (plan != null && plan.Count > 0)
                    {
                        Dictionary<string, object> step = plan[0] as Dictionary<string, object>;
                        if (step == null || Convert.ToString(step["tool"]) != "create_revit_wall")
                            throw new InvalidOperationException("NextAI returned an operation not available in this legacy Revit adapter.");
                        proposal = step["args"] as Dictionary<string, object>;
                        if (proposal == null || !proposal.ContainsKey("length_mm") ||
                            !proposal.ContainsKey("height_mm") || !proposal.ContainsKey("thickness_mm"))
                            throw new InvalidOperationException("NextAI did not provide all required wall dimensions.");
                        double length = Number(proposal["length_mm"]);
                        double height = Number(proposal["height_mm"]);
                        double thickness = Number(proposal["thickness_mm"]);
                        if (length < 300 || length > 100000 || height < 500 || height > 30000 ||
                            thickness < 50 || thickness > 2000)
                            throw new InvalidOperationException("Proposed wall dimensions are outside the safe modelling limits.");
                    }
                }
                catch (Exception ex) { error = ex.Message; }

                Dispatcher.BeginInvoke(new Action(delegate
                {
                    _send.IsEnabled = true;
                    _pendingArgs = proposal;
                    _approve.IsEnabled = proposal != null;
                    _transcript.Text = String.IsNullOrEmpty(error) ? message : "NextAI error: " + error;
                    _status.Text = proposal == null ? "No native operation prepared" : "Wall proposal ready · approval required";
                }));
            });
        }

        private static double Number(object value)
        {
            return Convert.ToDouble(value, CultureInfo.InvariantCulture);
        }

        private void OnApprove(object sender, RoutedEventArgs args)
        {
            if (_pendingArgs == null) return;
            _handler.Queue(_pendingArgs);
            _pendingArgs = null;
            _approve.IsEnabled = false;
            _status.Text = "Approved · creating a native Revit wall…";
            _externalEvent.Raise();
        }

        internal void Report(string text)
        {
            Dispatcher.BeginInvoke(new Action(delegate
            {
                _status.Text = text;
                _transcript.Text += Environment.NewLine + text;
            }));
        }
    }

    internal static class LegacyLocalModel
    {
        internal static Dictionary<string, object> RequestWall(string question)
        {
            var serializer = new JavaScriptSerializer();
            var properties = new Dictionary<string, object>
            {
                { "length_mm", new Dictionary<string, object> { { "type", "number" }, { "exclusiveMinimum", 0 } } },
                { "height_mm", new Dictionary<string, object> { { "type", "number" }, { "exclusiveMinimum", 0 } } },
                { "thickness_mm", new Dictionary<string, object> { { "type", "number" }, { "exclusiveMinimum", 0 } } },
                { "start_x_mm", new Dictionary<string, object> { { "type", "number" } } },
                { "start_y_mm", new Dictionary<string, object> { { "type", "number" } } }
            };
            var argsSchema = new Dictionary<string, object>
            {
                { "type", "object" }, { "properties", properties },
                { "required", new[] { "length_mm", "height_mm", "thickness_mm" } },
                { "additionalProperties", false }
            };
            var itemSchema = new Dictionary<string, object>
            {
                { "type", "object" }, { "required", new[] { "tool", "args" } },
                { "additionalProperties", false },
                { "properties", new Dictionary<string, object>
                    {
                        { "tool", new Dictionary<string, object> { { "type", "string" }, { "enum", new[] { "create_revit_wall" } } } },
                        { "args", argsSchema }
                    }
                }
            };
            var responseSchema = new Dictionary<string, object>
            {
                { "type", "object" }, { "required", new[] { "message", "plan" } },
                { "additionalProperties", false },
                { "properties", new Dictionary<string, object>
                    {
                        { "message", new Dictionary<string, object> { { "type", "string" } } },
                        { "plan", new Dictionary<string, object> { { "type", "array" }, { "minItems", 0 }, { "maxItems", 1 }, { "items", itemSchema } } }
                    }
                }
            };
            var messages = new object[]
            {
                new Dictionary<string, object>
                {
                    { "role", "system" },
                    { "content", "You are NextAI in Revit. Use only create_revit_wall. Length, height and thickness in millimetres are required. Ask one concise question when a required measurement is missing. A user request authorizes a proposal; the Revit host will require explicit approval before commit. Never output code or invent operations." }
                },
                new Dictionary<string, object> { { "role", "user" }, { "content", question } }
            };
            var payload = new Dictionary<string, object>
            {
                { "model", "next3d-nextai" }, { "messages", messages },
                { "temperature", 0.1 }, { "max_tokens", 900 }, { "reasoning_effort", "none" },
                { "response_format", new Dictionary<string, object>
                    {
                        { "type", "json_schema" },
                        { "json_schema", new Dictionary<string, object> { { "name", "nextai_revit_wall" }, { "strict", true }, { "schema", responseSchema } } }
                    }
                },
                { "stream", false }
            };
            using (var client = new WebClient())
            {
                client.Proxy = null;
                client.Encoding = Encoding.UTF8;
                client.Headers[HttpRequestHeader.ContentType] = "application/json";
                string raw = client.UploadString("http://127.0.0.1:8001/v1/chat/completions", serializer.Serialize(payload));
                Dictionary<string, object> envelope = serializer.Deserialize<Dictionary<string, object>>(raw);
                ArrayList choices = envelope["choices"] as ArrayList;
                if (choices == null || choices.Count == 0) throw new InvalidOperationException("The local NextAI runtime returned no response.");
                Dictionary<string, object> choice = choices[0] as Dictionary<string, object>;
                Dictionary<string, object> message = choice["message"] as Dictionary<string, object>;
                string content = Convert.ToString(message["content"]);
                Dictionary<string, object> response = serializer.Deserialize<Dictionary<string, object>>(content);
                if (response == null || !response.ContainsKey("message") || !response.ContainsKey("plan"))
                    throw new InvalidOperationException("The local model response did not match the Revit native plan contract.");
                return response;
            }
        }
    }

    internal sealed class LegacyRevitEventHandler : IExternalEventHandler
    {
        private Dictionary<string, object> _pending;
        private readonly object _gate = new object();

        internal void Queue(Dictionary<string, object> args)
        {
            lock (_gate) { _pending = new Dictionary<string, object>(args); }
        }

        public string GetName() { return "NextAI legacy Revit wall dispatcher"; }

        public void Execute(UIApplication uiapp)
        {
            Dictionary<string, object> args;
            lock (_gate) { args = _pending; _pending = null; }
            if (args == null) return;
            UIDocument uidoc = uiapp.ActiveUIDocument;
            if (uidoc == null) throw new InvalidOperationException("Open a Revit project before approving a wall operation.");
            Document doc = uidoc.Document;
            try
            {
                double lengthMm = Convert.ToDouble(args["length_mm"], CultureInfo.InvariantCulture);
                double heightMm = Convert.ToDouble(args["height_mm"], CultureInfo.InvariantCulture);
                double thicknessMm = Convert.ToDouble(args["thickness_mm"], CultureInfo.InvariantCulture);
                double startX = args.ContainsKey("start_x_mm") ? Convert.ToDouble(args["start_x_mm"], CultureInfo.InvariantCulture) : 0;
                double startY = args.ContainsKey("start_y_mm") ? Convert.ToDouble(args["start_y_mm"], CultureInfo.InvariantCulture) : 0;
                Level level = new FilteredElementCollector(doc).OfClass(typeof(Level)).FirstElement() as Level;
                WallType wallType = null;
                foreach (Element element in new FilteredElementCollector(doc).OfClass(typeof(WallType)))
                {
                    WallType candidate = element as WallType;
                    if (candidate != null && candidate.Kind == WallKind.Basic) { wallType = candidate; break; }
                }
                if (level == null || wallType == null)
                    throw new InvalidOperationException("The active Revit project needs at least one Level and one Basic Wall Type.");
                double toFeet = 1.0 / 304.8;
                XYZ start = new XYZ(startX * toFeet, startY * toFeet, level.Elevation);
                XYZ end = new XYZ((startX + lengthMm) * toFeet, startY * toFeet, level.Elevation);
                Line axis = Line.CreateBound(start, end);
                using (Transaction tx = new Transaction(doc, "NextAI: create native wall"))
                {
                    tx.Start();
                    WallType nextAiWallType = wallType.Duplicate(
                        "NextAI " + thicknessMm.ToString("0.###", CultureInfo.InvariantCulture) +
                        " mm " + Guid.NewGuid().ToString("N").Substring(0, 6)
                    ) as WallType;
                    if (nextAiWallType == null)
                        throw new InvalidOperationException("Revit could not duplicate the selected Basic Wall Type.");
                    Parameter width = nextAiWallType.get_Parameter(BuiltInParameter.WALL_ATTR_WIDTH_PARAM);
                    if (width == null || width.IsReadOnly)
                        throw new InvalidOperationException("The duplicated Revit Wall Type does not expose an editable width parameter.");
                    width.Set(thicknessMm * toFeet);
                    Wall wall = Wall.Create(doc, axis, nextAiWallType.Id, level.Id, heightMm * toFeet, 0, false, false);
                    tx.Commit();
                    // The registered page reports through the static application instance.
                    NextAILegacyApplication.Report("Native Revit wall created. Element ID: " + wall.Id.IntegerValue +
                        "; thickness: " + thicknessMm.ToString("0.###", CultureInfo.InvariantCulture) +
                        " mm. Save the project to persist it.");
                }
            }
            catch (Exception ex)
            {
                NextAILegacyApplication.Report("Native Revit wall operation failed; the transaction was rolled back: " + ex.Message);
            }
        }
    }
}
