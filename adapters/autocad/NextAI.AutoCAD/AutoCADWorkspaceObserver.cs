using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Autodesk.AutoCAD.ApplicationServices.Core;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Geometry;
using NextAI.DotNetWorkspace;
using AcApp = Autodesk.AutoCAD.ApplicationServices.Core.Application;

namespace NextAI.AutoCAD;

internal static class AutoCADWorkspaceObserver
{
    private static DateTime _lastPublishUtc = DateTime.MinValue;

    internal static async Task PublishAsync(bool force = false)
    {
        var doc = AcApp.DocumentManager.MdiActiveDocument;
        if (doc is null || (!force && (DateTime.UtcNow - _lastPublishUtc).TotalMilliseconds < 700)) return;
        _lastPublishUtc = DateTime.UtcNow;
        // Read AutoCAD's native database/editor state on its UI thread.
        object snapshot = Capture(doc);
        IntPtr hostWindow = AcApp.MainWindow.Handle;
        try
        {
            // PrintWindow can block; run only the GDI/window capture on a worker.
            var image = await Task.Run(() => NativeViewportCapture.CaptureWindow(
                hostWindow, "AutoCAD main application window")).ConfigureAwait(false);
            snapshot = NativeViewportCapture.AttachViewportImage(snapshot, image);
            await BrokerRegistration.RegisterAsync().ConfigureAwait(false);
            await LiveWorkspaceClient.PublishWorkspaceAsync("autocad", snapshot).ConfigureAwait(false);
        }
        catch { /* Never interrupt an active AutoCAD command for optional observation. */ }
    }

    internal static bool PublishCurrentNow(Autodesk.AutoCAD.ApplicationServices.Document doc)
    {
        if (doc is null) return false;
        // This synchronous command-context refresh is for model revision checks.
        // Leave the potentially blocking window capture to the 1.2 s background timer.
        BrokerRegistration.RegisterAsync().GetAwaiter().GetResult();
        bool published = LiveWorkspaceClient.PublishWorkspaceAsync("autocad", Capture(doc)).GetAwaiter().GetResult();
        if (published) _lastPublishUtc = DateTime.UtcNow;
        return published;
    }


    private static object CaptureCommandAliases()
    {
        var aliases = new List<object>();
        string? sourcePath = null;
        try
        {
            string searchPaths = Convert.ToString(AcApp.GetSystemVariable("ACAD")) ?? "";
            foreach (string directory in searchPaths.Split(new[] { System.IO.Path.PathSeparator }, StringSplitOptions.RemoveEmptyEntries))
            {
                string candidate = System.IO.Path.Combine(directory.Trim(), "acad.pgp");
                if (System.IO.File.Exists(candidate))
                {
                    sourcePath = candidate;
                    break;
                }
            }
            if (sourcePath is not null)
            {
                foreach (string rawLine in System.IO.File.ReadLines(sourcePath))
                {
                    string line = rawLine.Split(';')[0].Trim();
                    if (line.Length == 0) continue;
                    int separator = line.IndexOf(',');
                    if (separator <= 0 || separator == line.Length - 1) continue;
                    string alias = line.Substring(0, separator).Trim();
                    string command = line.Substring(separator + 1).Trim();
                    if (command.StartsWith("*", StringComparison.Ordinal))
                        command = command.Substring(1).Trim();
                    if (alias.Length == 0 || command.Length == 0) continue;
                    aliases.Add(new { alias, command });
                }
            }
        }
        catch
        {
            // Optional PGP inventory must never interrupt drawing observation.
        }
        return new
        {
            source = sourcePath ?? "acad.pgp_not_found_in_current_ACAD_support_paths",
            alias_count = aliases.Count,
            aliases,
            scope_note = "PGP aliases are abbreviations, not the full built-in AutoCAD command list. Full commands and loaded plug-in commands require the release-specific Autodesk command reference and runtime plug-in inspection."
        };
    }

    private static object Capture(Autodesk.AutoCAD.ApplicationServices.Document doc)
    {
        var objects = new List<object>();
        var blockDefinitions = new List<object>();
        int count = 0;
        using (var tr = doc.Database.TransactionManager.StartOpenCloseTransaction())
        {
            var bt = (BlockTable)tr.GetObject(doc.Database.BlockTableId, OpenMode.ForRead);
            var ms = (BlockTableRecord)tr.GetObject(bt[BlockTableRecord.ModelSpace], OpenMode.ForRead);
            foreach (ObjectId blockId in bt)
            {
                if (tr.GetObject(blockId, OpenMode.ForRead, false) is not BlockTableRecord definition)
                    continue;
                if (definition.IsLayout || definition.IsAnonymous ||
                    definition.IsFromExternalReference || definition.IsFromOverlayReference)
                    continue;
                blockDefinitions.Add(new
                {
                    name = definition.Name,
                    handle = definition.Handle.ToString(),
                    is_dynamic = definition.IsDynamicBlock
                });
            }
            foreach (ObjectId id in ms)
            {
                count++;
                if (objects.Count >= 1500) continue;
                if (tr.GetObject(id, OpenMode.ForRead, false) is not Entity entity) continue;
                var item = new Dictionary<string, object?>
                {
                    ["id"] = entity.Handle.ToString(),
                    ["label"] = entity.GetType().Name,
                    ["type"] = entity.GetType().Name,
                    ["layer"] = entity.Layer
                };
                try
                {
                    var bounds = entity.GeometricExtents;
                    item["bounds"] = new {
                        min = new[] { bounds.MinPoint.X, bounds.MinPoint.Y, bounds.MinPoint.Z },
                        max = new[] { bounds.MaxPoint.X, bounds.MaxPoint.Y, bounds.MaxPoint.Z }
                    };
                }
                catch { item["bounds_unavailable"] = true; }
                switch (entity)
                {
                    case Line line:
                        item["start"] = Point(line.StartPoint);
                        item["end"] = Point(line.EndPoint);
                        break;
                    case Circle circle:
                        item["center"] = Point(circle.Center);
                        item["radius"] = circle.Radius;
                        break;
                    case Arc arc:
                        item["center"] = Point(arc.Center);
                        item["radius"] = arc.Radius;
                        break;
                    case Polyline polyline:
                        item["closed"] = polyline.Closed;
                        item["vertices"] = Enumerable.Range(0, Math.Min(polyline.NumberOfVertices, 200))
                            .Select(i => Point(polyline.GetPoint3dAt(i))).ToArray();
                        break;
                    case DBText text:
                        item["text"] = text.TextString;
                        item["position"] = Point(text.Position);
                        break;
                }
                objects.Add(item);
            }
        }

        var selection = new List<object>();
        try
        {
            var selected = doc.Editor.SelectImplied();
            if (selected.Status == PromptStatus.OK && selected.Value is not null)
                foreach (ObjectId id in selected.Value.GetObjectIds().Take(200))
                    selection.Add(new { id = id.Handle.ToString() });
        }
        catch { }

        object viewState;
        try
        {
            using ViewTableRecord view = doc.Editor.GetCurrentView();
            viewState = new {
                name = "Active AutoCAD view",
                direction = Vector(view.ViewDirection),
                target = Point(view.Target),
                width = view.Width,
                height = view.Height,
                twist_radians = view.ViewTwist,
                perspective = view.PerspectiveEnabled
            };
        }
        catch { viewState = new { name = "Active AutoCAD view", status = "unavailable" }; }

        return new {
            application_name = "AutoCAD",
            application_version = Convert.ToString(AcApp.GetSystemVariable("ACADVER")) ?? "unknown",
            document = new {
                id = doc.Database.FingerprintGuid,
                name = doc.Name,
                path = doc.Name,
                dirty = (bool?)null
            },
            units = new { insertion_units = doc.Database.Insunits.ToString(), coordinate_units = "drawing units" },
            coordinate_system = new { name = "WCS" },
            active_view = viewState,
            selection,
            active_command = Convert.ToString(AcApp.GetSystemVariable("CMDNAMES")) ?? "",
            objects,
            native_catalogue = new
            {
                block_definitions = blockDefinitions,
                command_aliases = CaptureCommandAliases(),
                built_in_command_reference = "https://help.autodesk.com/view/ACD/2026/ENU/?page=commands&q=*",
                plug_in_command_scope = "CommandMethod/ARX/LISP commands are release- and installation-specific; they must be discovered from the loaded add-ins and supported runtime registrations, not assumed from the built-in list."
            },
            object_count = count,
            objects_truncated = count > objects.Count,
            viewport_image = NativeViewportCapture.CaptureWindow(
                AcApp.MainWindow.Handle, "AutoCAD main application window"),
            workspace_summary = new { source = "AutoCAD native DWG database observer + native viewport capture" }
        };
    }

    private static double[] Point(Point3d p) => new[] { p.X, p.Y, p.Z };
    private static double[] Vector(Vector3d v) => new[] { v.X, v.Y, v.Z };
}
