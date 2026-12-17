using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;

namespace NextAI.AutoCAD;

/// <summary>
/// Executes a small, explicitly reviewed set of typed edits in the active DWG.
/// This is deliberately not a generic command-line or script execution bridge.
/// </summary>
internal static class AutoCADNativeOperator
{
    private const int MaximumSteps = 20;
    private const int MaximumPolylineVertices = 500;
    private const string DefaultLayer = "NEXTAI-ASSISTANT";

    internal static IReadOnlyDictionary<string, object> Execute(
        Document document,
        string planJson,
        bool userApproved)
    {
        if (document is null) throw new ArgumentNullException(nameof(document));
        if (!userApproved)
            throw new InvalidOperationException("An explicit user approval is required before changing the active DWG.");
        if (string.IsNullOrWhiteSpace(planJson))
            throw new ArgumentException("The native operation plan is empty.", nameof(planJson));

        using JsonDocument parsed = JsonDocument.Parse(planJson);
        JsonElement root = parsed.RootElement;
        if (root.ValueKind != JsonValueKind.Object ||
            ReadString(root, "schema_version") != "1.0.0" ||
            ReadString(root, "host_id") != "autocad")
            throw new InvalidOperationException("The action plan is not a supported AutoCAD native-operation plan.");

        if (!root.TryGetProperty("steps", out JsonElement steps) ||
            steps.ValueKind != JsonValueKind.Array ||
            steps.GetArrayLength() < 1 || steps.GetArrayLength() > MaximumSteps)
            throw new InvalidOperationException("An AutoCAD action plan must contain between 1 and 20 typed steps.");

        var created = new List<string>();
        var modified = new List<string>();
        var deleted = new List<string>();
        var operationReceipts = new List<Dictionary<string, object>>();

        using (document.LockDocument())
        using (Transaction transaction = document.Database.TransactionManager.StartTransaction())
        {
            Database database = document.Database;
            BlockTableRecord currentSpace = (BlockTableRecord)transaction.GetObject(
                database.CurrentSpaceId, OpenMode.ForWrite);

            int index = 0;
            foreach (JsonElement step in steps.EnumerateArray())
            {
                index++;
                if (step.ValueKind != JsonValueKind.Object ||
                    step.EnumerateObject().Count() != 2 ||
                    !step.TryGetProperty("tool", out JsonElement toolNode) ||
                    !step.TryGetProperty("args", out JsonElement args) ||
                    args.ValueKind != JsonValueKind.Object)
                    throw new InvalidOperationException($"AutoCAD step {index} must contain exactly 'tool' and 'args'.");

                string tool = toolNode.GetString() ?? "";
                Dictionary<string, object> receipt = ExecuteStep(
                    database, transaction, currentSpace, tool, args, created, modified, deleted);
                receipt["step"] = index;
                receipt["tool"] = tool;
                operationReceipts.Add(receipt);
            }

            // All writes are inside one DWG transaction. An exception above aborts
            // every change when the transaction is disposed without Commit().
            transaction.Commit();
        }

        return new Dictionary<string, object>
        {
            ["status"] = "succeeded",
            ["host"] = "AutoCAD",
            ["document"] = document.Name,
            ["operation_count"] = operationReceipts.Count,
            ["created_handles"] = created,
            ["modified_handles"] = modified.Distinct(StringComparer.OrdinalIgnoreCase).ToArray(),
            ["deleted_handles"] = deleted,
            ["operations"] = operationReceipts,
            ["native_transaction"] = "committed",
            ["save_reopen"] = "not_performed"
        };
    }

    private static Dictionary<string, object> ExecuteStep(
        Database database,
        Transaction transaction,
        BlockTableRecord currentSpace,
        string tool,
        JsonElement args,
        List<string> created,
        List<string> modified,
        List<string> deleted)
    {
        switch (tool)
        {
            case "create_line":
            {
                RequireProperties(args, new[] { "start", "end", "layer" }, new[] { "start", "end" });
                Point3d start = ReadPoint(args.GetProperty("start"), "start");
                Point3d end = ReadPoint(args.GetProperty("end"), "end");
                if (start.DistanceTo(end) <= 1e-9)
                    throw new InvalidOperationException("A line requires distinct start and end points.");
                string layer = ReadOptionalString(args, "layer", DefaultLayer);
                ObjectId layerId = EnsureLayer(database, transaction, layer);
                var line = new Line(start, end) { LayerId = layerId };
                Append(currentSpace, transaction, line);
                string handle = line.Handle.ToString();
                created.Add(handle);
                return new Dictionary<string, object> { ["handle"] = handle, ["length"] = line.Length, ["layer"] = layer };
            }
            case "create_circle":
            {
                RequireProperties(args, new[] { "center", "radius", "layer" }, new[] { "center", "radius" });
                Point3d center = ReadPoint(args.GetProperty("center"), "center");
                double radius = ReadPositiveNumber(args, "radius");
                string layer = ReadOptionalString(args, "layer", DefaultLayer);
                ObjectId layerId = EnsureLayer(database, transaction, layer);
                var circle = new Circle(center, Vector3d.ZAxis, radius) { LayerId = layerId };
                Append(currentSpace, transaction, circle);
                string handle = circle.Handle.ToString();
                created.Add(handle);
                return new Dictionary<string, object> { ["handle"] = handle, ["radius"] = circle.Radius, ["layer"] = layer };
            }
            case "create_polyline":
            {
                RequireProperties(args, new[] { "points", "closed", "layer" }, new[] { "points" });
                JsonElement pointsNode = args.GetProperty("points");
                if (pointsNode.ValueKind != JsonValueKind.Array ||
                    pointsNode.GetArrayLength() < 2 ||
                    pointsNode.GetArrayLength() > MaximumPolylineVertices)
                    throw new InvalidOperationException("A polyline requires 2–500 points.");
                var points = pointsNode.EnumerateArray().Select((item, i) => ReadPoint(item, "points[" + i + "]")).ToArray();
                double elevation = points[0].Z;
                if (points.Any(point => Math.Abs(point.Z - elevation) > 1e-7))
                    throw new InvalidOperationException("This 2D polyline tool requires every vertex to share one WCS elevation.");
                string layer = ReadOptionalString(args, "layer", DefaultLayer);
                ObjectId layerId = EnsureLayer(database, transaction, layer);
                bool closed = args.TryGetProperty("closed", out JsonElement closedNode) &&
                    closedNode.ValueKind == JsonValueKind.True;
                var polyline = new Polyline { LayerId = layerId, Elevation = elevation, Closed = closed };
                for (int i = 0; i < points.Length; i++)
                    polyline.AddVertexAt(i, new Autodesk.AutoCAD.Geometry.Point2d(points[i].X, points[i].Y), 0, 0, 0);
                Append(currentSpace, transaction, polyline);
                string handle = polyline.Handle.ToString();
                created.Add(handle);
                return new Dictionary<string, object>
                {
                    ["handle"] = handle, ["vertex_count"] = points.Length,
                    ["closed"] = closed, ["area"] = closed ? polyline.Area : 0.0, ["layer"] = layer
                };
            }
            case "move_entity":
            {
                RequireProperties(args, new[] { "handle", "delta" }, new[] { "handle", "delta" });
                Entity entity = OpenEntity(database, transaction, ReadRequiredString(args, "handle"), OpenMode.ForWrite);
                string handle = entity.Handle.ToString();
                Vector3d delta = ReadVector(args.GetProperty("delta"), "delta");
                entity.TransformBy(Matrix3d.Displacement(delta));
                modified.Add(handle);
                return new Dictionary<string, object> { ["handle"] = handle, ["moved_by"] = new[] { delta.X, delta.Y, delta.Z }, ["entity_type"] = entity.GetType().Name };
            }
            case "copy_entity":
            {
                RequireProperties(args, new[] { "handle", "delta" }, new[] { "handle", "delta" });
                Entity source = OpenEntity(database, transaction, ReadRequiredString(args, "handle"), OpenMode.ForRead);
                Vector3d delta = ReadVector(args.GetProperty("delta"), "delta");
                if (source.Clone() is not Entity copy)
                    throw new InvalidOperationException("The selected object cannot be copied as an AutoCAD entity.");
                copy.TransformBy(Matrix3d.Displacement(delta));
                Append(currentSpace, transaction, copy);
                string handle = copy.Handle.ToString();
                created.Add(handle);
                return new Dictionary<string, object> { ["source_handle"] = source.Handle.ToString(), ["copy_handle"] = handle, ["entity_type"] = copy.GetType().Name };
            }
            case "delete_entity":
            {
                RequireProperties(args, new[] { "handle" }, new[] { "handle" });
                Entity entity = OpenEntity(database, transaction, ReadRequiredString(args, "handle"), OpenMode.ForWrite);
                string handle = entity.Handle.ToString();
                string entityType = entity.GetType().Name;
                entity.Erase();
                deleted.Add(handle);
                return new Dictionary<string, object> { ["handle"] = handle, ["entity_type"] = entityType, ["erased"] = true };
            }
            case "set_entity_layer":
            {
                RequireProperties(args, new[] { "handle", "layer" }, new[] { "handle", "layer" });
                Entity entity = OpenEntity(database, transaction, ReadRequiredString(args, "handle"), OpenMode.ForWrite);
                string handle = entity.Handle.ToString();
                string layer = ReadRequiredString(args, "layer");
                entity.LayerId = EnsureLayer(database, transaction, layer);
                modified.Add(handle);
                return new Dictionary<string, object> { ["handle"] = handle, ["layer"] = entity.Layer, ["entity_type"] = entity.GetType().Name };
            }
            case "rotate_entity":
            {
                RequireProperties(args, new[] { "handle", "angle_degrees", "pivot" }, new[] { "handle", "angle_degrees", "pivot" });
                Entity entity = OpenEntity(database, transaction, ReadRequiredString(args, "handle"), OpenMode.ForWrite);
                string handle = entity.Handle.ToString();
                double degrees = ReadNumber(args, "angle_degrees");
                Point3d pivot = ReadPoint(args.GetProperty("pivot"), "pivot");
                entity.TransformBy(Matrix3d.Rotation(degrees * Math.PI / 180.0, Vector3d.ZAxis, pivot));
                modified.Add(handle);
                return new Dictionary<string, object> { ["handle"] = handle, ["angle_degrees"] = degrees, ["entity_type"] = entity.GetType().Name };
            }
            case "add_text":
            {
                RequireProperties(args, new[] { "text", "position", "height", "layer" }, new[] { "text", "position", "height" });
                string text = ReadRequiredString(args, "text");
                if (text.Length > 2000) throw new InvalidOperationException("Text is limited to 2,000 characters per operation.");
                Point3d position = ReadPoint(args.GetProperty("position"), "position");
                double height = ReadPositiveNumber(args, "height");
                string layer = ReadOptionalString(args, "layer", DefaultLayer);
                var textEntity = new DBText
                {
                    Position = position,
                    TextString = text,
                    Height = height,
                    LayerId = EnsureLayer(database, transaction, layer)
                };
                Append(currentSpace, transaction, textEntity);
                string handle = textEntity.Handle.ToString();
                created.Add(handle);
                return new Dictionary<string, object> { ["handle"] = handle, ["text"] = text, ["height"] = height, ["layer"] = layer };
            }
            default:
                throw new InvalidOperationException("Unsupported AutoCAD native tool: " + tool);
        }
    }

    private static ObjectId EnsureLayer(Database database, Transaction transaction, string name)
    {
        if (string.IsNullOrWhiteSpace(name) || name.Length > 255 || name.IndexOfAny(new[] { '<', '>', '/', '\\', '"', ':', ';', '?', '*', '|', ',' }) >= 0)
            throw new InvalidOperationException("The requested AutoCAD layer name is invalid.");
        var table = (LayerTable)transaction.GetObject(database.LayerTableId, OpenMode.ForRead);
        if (table.Has(name)) return table[name];
        table.UpgradeOpen();
        var record = new LayerTableRecord { Name = name };
        ObjectId id = table.Add(record);
        transaction.AddNewlyCreatedDBObject(record, true);
        return id;
    }

    private static void Append(BlockTableRecord space, Transaction transaction, Entity entity)
    {
        ObjectId id = space.AppendEntity(entity);
        transaction.AddNewlyCreatedDBObject(entity, true);
        if (id.IsNull) throw new InvalidOperationException("AutoCAD did not create a database-resident entity.");
    }

    private static Entity OpenEntity(Database database, Transaction transaction, string handleText, OpenMode mode)
    {
        if (string.IsNullOrWhiteSpace(handleText) || handleText.Length > 16 ||
            !long.TryParse(handleText, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out long value) || value <= 0)
            throw new InvalidOperationException("A valid hexadecimal AutoCAD entity handle is required.");
        ObjectId id = database.GetObjectId(false, new Handle(value), 0);
        if (id.IsNull || !id.IsValid)
            throw new InvalidOperationException("AutoCAD entity handle " + handleText + " was not found in the active drawing.");
        if (transaction.GetObject(id, mode, false) is not Entity entity || entity.IsErased)
            throw new InvalidOperationException("AutoCAD handle " + handleText + " does not identify a live entity.");
        return entity;
    }

    private static void RequireProperties(JsonElement args, IEnumerable<string> allowed, IEnumerable<string> required)
    {
        var allow = new HashSet<string>(allowed, StringComparer.Ordinal);
        foreach (JsonProperty property in args.EnumerateObject())
            if (!allow.Contains(property.Name))
                throw new InvalidOperationException("Unsupported action argument: " + property.Name);
        foreach (string name in required)
            if (!args.TryGetProperty(name, out _))
                throw new InvalidOperationException("Missing required action argument: " + name);
    }

    private static Point3d ReadPoint(JsonElement node, string name)
    {
        double[] values = ReadTriple(node, name);
        return new Point3d(values[0], values[1], values[2]);
    }

    private static Vector3d ReadVector(JsonElement node, string name)
    {
        double[] values = ReadTriple(node, name);
        return new Vector3d(values[0], values[1], values[2]);
    }

    private static double[] ReadTriple(JsonElement node, string name)
    {
        if (node.ValueKind != JsonValueKind.Array || node.GetArrayLength() != 3)
            throw new InvalidOperationException(name + " must be a three-number WCS coordinate.");
        double[] values = node.EnumerateArray().Select(item =>
        {
            if (item.ValueKind != JsonValueKind.Number || !item.TryGetDouble(out double value) ||
                double.IsNaN(value) || double.IsInfinity(value))
                throw new InvalidOperationException(name + " contains a non-finite coordinate.");
            return value;
        }).ToArray();
        return values;
    }

    private static string ReadString(JsonElement node, string name) =>
        node.TryGetProperty(name, out JsonElement value) && value.ValueKind == JsonValueKind.String
            ? value.GetString() ?? "" : "";

    private static string ReadRequiredString(JsonElement node, string name)
    {
        string value = ReadString(node, name).Trim();
        if (value.Length == 0 || value.Length > 2000)
            throw new InvalidOperationException("A valid " + name + " is required.");
        return value;
    }

    private static string ReadOptionalString(JsonElement node, string name, string fallback)
    {
        if (!node.TryGetProperty(name, out JsonElement value) || value.ValueKind == JsonValueKind.Null)
            return fallback;
        return ReadRequiredString(node, name);
    }

    private static double ReadNumber(JsonElement node, string name)
    {
        if (!node.TryGetProperty(name, out JsonElement value) ||
            value.ValueKind != JsonValueKind.Number || !value.TryGetDouble(out double number) ||
            double.IsNaN(number) || double.IsInfinity(number))
            throw new InvalidOperationException("A finite numeric " + name + " is required.");
        return number;
    }

    private static double ReadPositiveNumber(JsonElement node, string name)
    {
        double value = ReadNumber(node, name);
        if (value <= 0) throw new InvalidOperationException(name + " must be greater than zero.");
        return value;
    }
}
