using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Net;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using Autodesk.AutoCAD.Runtime;
using Autodesk.AutoCAD.Windows;
using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

[assembly: ExtensionApplication(typeof(NextAI.AutoCAD.Legacy.NextAILegacyExtension))]
[assembly: CommandClass(typeof(NextAI.AutoCAD.Legacy.NextAILegacyCommands))]

namespace NextAI.AutoCAD.Legacy
{
    /// <summary>
    /// Framework-compatible AutoCAD connector for releases 2014–2020.
    /// It deliberately uses only the legacy-supported .NET Framework APIs.
    /// </summary>
    public sealed class NextAILegacyExtension : IExtensionApplication
    {
        internal static PaletteSet Palette;
        internal static LegacyWorkspaceControl Workspace;

        public void Initialize()
        {
            Environment.SetEnvironmentVariable("NEXTAI_HOST_ID", "autocad");
            NextAI.DotNetWorkspace.NextAIRuntimeBootstrap.EnsureStarted();
            ShowWorkspace();
            AcApp.DocumentManager.DocumentActivated += OnDocumentActivated;
        }

        public void Terminate()
        {
            AcApp.DocumentManager.DocumentActivated -= OnDocumentActivated;
            try
            {
                if (Palette != null) Palette.Visible = false;
            }
            catch { }
        }

        private static void OnDocumentActivated(object sender, Autodesk.AutoCAD.ApplicationServices.DocumentCollectionEventArgs e)
        {
            ShowWorkspace();
        }

        internal static void ShowWorkspace()
        {
            try
            {
                if (Palette == null)
                {
                    Palette = new PaletteSet("NextAI", new Guid("4B56EAA4-2B95-4E09-8CF5-A34E12AC3C51"));
                    Palette.Style = PaletteSetStyles.ShowAutoHideButton | PaletteSetStyles.ShowCloseButton;
                    Palette.MinimumSize = new System.Drawing.Size(330, 420);
                    Palette.Size = new System.Drawing.Size(360, 520);
                    Palette.DockEnabled = DockSides.Left | DockSides.Right;
                    Workspace = new LegacyWorkspaceControl();
                    Palette.Add("NextAI", Workspace);
                }
                Palette.Visible = true;
            }
            catch
            {
                // Keep AutoCAD usable if a palette cannot be created in a transient startup state.
            }
        }
    }

    public sealed class NextAILegacyCommands
    {
        [CommandMethod("NEXTAI", CommandFlags.Session)]
        public void OpenNextAI()
        {
            NextAILegacyExtension.ShowWorkspace();
        }
    }

    internal sealed class LegacyWorkspaceControl : UserControl
    {
        private readonly TextBox _prompt;
        private readonly TextBox _transcript;
        private readonly Button _send;
        private readonly Button _approve;
        private readonly Label _status;
        private double _length;
        private double[] _start;
        private double _angle;
        private string _label;
        private bool _planReady;

        public LegacyWorkspaceControl()
        {
            Dock = DockStyle.Fill;
            BackColor = System.Drawing.Color.White;
            var layout = new TableLayoutPanel();
            layout.Dock = DockStyle.Fill;
            layout.Padding = new Padding(10);
            layout.ColumnCount = 1;
            layout.RowCount = 5;
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 62));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 76));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 34));
            layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 38));
            Controls.Add(layout);

            var header = new Panel();
            header.Dock = DockStyle.Fill;
            var title = new Label();
            title.Text = "NextAI";
            title.Dock = DockStyle.Top;
            title.Height = 24;
            title.Font = new System.Drawing.Font("Segoe UI", 12, System.Drawing.FontStyle.Bold);
            header.Controls.Add(title);
            var designer = new Label();
            designer.Text = "Designed by Yakub Muhammed Olajuwon";
            designer.Dock = DockStyle.Top;
            designer.Height = 18;
            designer.Font = new System.Drawing.Font("Segoe UI", 8, System.Drawing.FontStyle.Regular);
            designer.ForeColor = System.Drawing.Color.FromArgb(80, 100, 120);
            header.Controls.Add(designer);
            var host = new Label();
            host.Text = "Inside AutoCAD · " + Convert.ToString(AcApp.GetSystemVariable("ACADVER"));
            host.Dock = DockStyle.Top;
            host.Height = 18;
            host.Font = new System.Drawing.Font("Segoe UI", 8, System.Drawing.FontStyle.Regular);
            host.ForeColor = System.Drawing.Color.FromArgb(80, 100, 120);
            header.Controls.Add(host);
            layout.Controls.Add(header, 0, 0);

            _prompt = new TextBox();
            _prompt.Multiline = true;
            _prompt.Dock = DockStyle.Fill;
            _prompt.Text = "Create a straight line 500 mm long from the origin.";
            layout.Controls.Add(_prompt, 0, 1);

            _send = new Button();
            _send.Text = "Ask NextAI";
            _send.Dock = DockStyle.Fill;
            _send.Click += OnSend;
            layout.Controls.Add(_send, 0, 2);

            _transcript = new TextBox();
            _transcript.Multiline = true;
            _transcript.ReadOnly = true;
            _transcript.ScrollBars = ScrollBars.Vertical;
            _transcript.Dock = DockStyle.Fill;
            layout.Controls.Add(_transcript, 0, 3);

            var bottom = new TableLayoutPanel();
            bottom.Dock = DockStyle.Fill;
            bottom.ColumnCount = 2;
            bottom.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 62));
            bottom.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 38));
            _status = new Label();
            _status.Text = "Local model: 127.0.0.1:8001";
            _status.Dock = DockStyle.Fill;
            _status.TextAlign = System.Drawing.ContentAlignment.MiddleLeft;
            bottom.Controls.Add(_status, 0, 0);
            _approve = new Button();
            _approve.Text = "Approve & Create";
            _approve.Dock = DockStyle.Fill;
            _approve.Enabled = false;
            _approve.Click += OnApprove;
            bottom.Controls.Add(_approve, 1, 0);
            layout.Controls.Add(bottom, 0, 4);
        }

        private void OnSend(object sender, EventArgs e)
        {
            if (String.IsNullOrWhiteSpace(_prompt.Text)) return;
            _send.Enabled = false;
            _approve.Enabled = false;
            _planReady = false;
            _status.Text = "NextAI is thinking locally…";
            string question = _prompt.Text;
            System.Threading.ThreadPool.QueueUserWorkItem(delegate
            {
                string message = "";
                bool ready = false;
                string error = "";
                try
                {
                    Dictionary<string, object> response = RequestLocalPlan(question);
                    message = Convert.ToString(response["message"]);
                    ArrayList plan = response["plan"] as ArrayList;
                    if (plan != null && plan.Count > 0)
                    {
                        Dictionary<string, object> step = plan[0] as Dictionary<string, object>;
                        if (step == null || Convert.ToString(step["tool"]) != "create_draft_line_by_length")
                            throw new InvalidOperationException("This legacy AutoCAD adapter currently accepts only a typed native line operation.");
                        Dictionary<string, object> args = step["args"] as Dictionary<string, object>;
                        if (args == null || !args.ContainsKey("length"))
                            throw new InvalidOperationException("NextAI returned a line plan without its required length.");
                        _length = Convert.ToDouble(args["length"], CultureInfo.InvariantCulture);
                        _start = args.ContainsKey("start") ? ToVector(args["start"]) : new double[] { 0, 0, 0 };
                        _angle = args.ContainsKey("angle_degrees") ? Convert.ToDouble(args["angle_degrees"], CultureInfo.InvariantCulture) : 0;
                        _label = args.ContainsKey("label") ? Convert.ToString(args["label"]) : "NextAI Line";
                        if (_length <= 0 || _length > 1000000) throw new InvalidOperationException("Line length is outside the allowed range.");
                        ready = true;
                    }
                }
                catch (System.Exception ex) { error = ex.Message; }

                BeginInvoke((MethodInvoker)delegate
                {
                    _send.Enabled = true;
                    _planReady = ready;
                    _approve.Enabled = ready;
                    _transcript.Text = String.IsNullOrEmpty(error) ? message : "NextAI could not prepare a safe native operation: " + error;
                    _status.Text = ready ? "Plan ready · user approval required" : "No approved native operation";
                });
            });
        }

        private static Dictionary<string, object> RequestLocalPlan(string question)
        {
            var serializer = new JavaScriptSerializer();
            var toolArgs = new Dictionary<string, object>();
            toolArgs["type"] = "object";
            toolArgs["properties"] = new Dictionary<string, object>
            {
                { "length", new Dictionary<string, object> { { "type", "number" }, { "exclusiveMinimum", 0 } } },
                { "start", new Dictionary<string, object> { { "type", "array" }, { "items", new Dictionary<string, object> { { "type", "number" } } } } },
                { "angle_degrees", new Dictionary<string, object> { { "type", "number" } } },
                { "label", new Dictionary<string, object> { { "type", "string" } } }
            };
            toolArgs["required"] = new[] { "length" };
            toolArgs["additionalProperties"] = false;
            var item = new Dictionary<string, object>
            {
                { "type", "object" },
                { "required", new[] { "tool", "args" } },
                { "additionalProperties", false },
                { "properties", new Dictionary<string, object>
                    {
                        { "tool", new Dictionary<string, object> { { "type", "string" }, { "enum", new[] { "create_draft_line_by_length" } } } },
                        { "args", toolArgs }
                    }
                }
            };
            var schema = new Dictionary<string, object>
            {
                { "type", "object" },
                { "required", new[] { "message", "plan" } },
                { "additionalProperties", false },
                { "properties", new Dictionary<string, object>
                    {
                        { "message", new Dictionary<string, object> { { "type", "string" } } },
                        { "plan", new Dictionary<string, object> { { "type", "array" }, { "maxItems", 1 }, { "items", item } } }
                    }
                }
            };
            var messages = new object[]
            {
                new Dictionary<string, object> {
                    { "role", "system" },
                    { "content", "You are NextAI in AutoCAD. Use the exact supplied typed tool and return JSON with message and plan. For a line, use create_draft_line_by_length. Length is required; origin defaults to [0,0,0], angle_degrees defaults to 0. Ask one concise question when length is missing. Never output code or claim an operation exists before native execution." }
                },
                new Dictionary<string, object> { { "role", "user" }, { "content", question } }
            };
            var payload = new Dictionary<string, object>
            {
                { "model", "next3d-nextai" },
                { "messages", messages },
                { "temperature", 0.1 },
                { "max_tokens", 800 },
                { "reasoning_effort", "none" },
                { "response_format", new Dictionary<string, object>
                    {
                        { "type", "json_schema" },
                        { "json_schema", new Dictionary<string, object> { { "name", "nextai_native_plan" }, { "strict", true }, { "schema", schema } } }
                    }
                },
                { "stream", false }
            };
            using (var client = new WebClient())
            {
                client.Headers[HttpRequestHeader.ContentType] = "application/json";
                client.Encoding = Encoding.UTF8;
                string raw = client.UploadString("http://127.0.0.1:8001/v1/chat/completions", serializer.Serialize(payload));
                Dictionary<string, object> envelope = serializer.Deserialize<Dictionary<string, object>>(raw);
                ArrayList choices = envelope["choices"] as ArrayList;
                if (choices == null || choices.Count == 0) throw new InvalidOperationException("Local NextAI returned no model response.");
                Dictionary<string, object> choice = choices[0] as Dictionary<string, object>;
                Dictionary<string, object> message = choice["message"] as Dictionary<string, object>;
                string content = Convert.ToString(message["content"]);
                Dictionary<string, object> result = serializer.Deserialize<Dictionary<string, object>>(content);
                if (result == null || !result.ContainsKey("message") || !result.ContainsKey("plan"))
                    throw new InvalidOperationException("Local NextAI returned an invalid structured response.");
                return result;
            }
        }

        private static double[] ToVector(object value)
        {
            ArrayList items = value as ArrayList;
            if (items == null || items.Count != 3) throw new InvalidOperationException("Native line origin must contain X, Y and Z.");
            return new[] {
                Convert.ToDouble(items[0], CultureInfo.InvariantCulture),
                Convert.ToDouble(items[1], CultureInfo.InvariantCulture),
                Convert.ToDouble(items[2], CultureInfo.InvariantCulture)
            };
        }

        private void OnApprove(object sender, EventArgs e)
        {
            if (!_planReady) return;
            try
            {
                var doc = AcApp.DocumentManager.MdiActiveDocument;
                if (doc == null) throw new InvalidOperationException("Open a drawing before creating a native line.");
                double radians = _angle * Math.PI / 180.0;
                var start = new Point3d(_start[0], _start[1], _start[2]);
                var end = new Point3d(
                    _start[0] + _length * Math.Cos(radians),
                    _start[1] + _length * Math.Sin(radians),
                    _start[2]
                );
                using (doc.LockDocument())
                using (Transaction transaction = doc.Database.TransactionManager.StartTransaction())
                {
                    BlockTable table = (BlockTable)transaction.GetObject(doc.Database.BlockTableId, OpenMode.ForRead);
                    BlockTableRecord modelSpace = (BlockTableRecord)transaction.GetObject(
                        table[BlockTableRecord.ModelSpace], OpenMode.ForWrite);
                    var line = new Line(start, end);
                    line.SetDatabaseDefaults(doc.Database);
                    modelSpace.AppendEntity(line);
                    transaction.AddNewlyCreatedDBObject(line, true);
                    transaction.Commit();
                }
                _planReady = false;
                _approve.Enabled = false;
                _status.Text = "Native AutoCAD line created. Save the DWG to persist it.";
                _transcript.Text += Environment.NewLine + "Native operation committed. " + _label + ". Length: " +
                    _length.ToString("0.###", CultureInfo.InvariantCulture) + " mm.";
            }
            catch (System.Exception ex)
            {
                _status.Text = "Native operation failed · transaction rolled back";
                _transcript.Text += Environment.NewLine + ex.Message;
            }
        }
    }
}
