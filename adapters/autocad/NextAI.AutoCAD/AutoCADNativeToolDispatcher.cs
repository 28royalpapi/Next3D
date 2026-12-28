using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using Autodesk.AutoCAD.Runtime;
using NextAI.DotNetWorkspace;
using Exception = System.Exception;
using AcApp = Autodesk.AutoCAD.ApplicationServices.Core.Application;

namespace NextAI.AutoCAD;

/// <summary>
/// Live, host-owned AutoCAD tool schemas and transactional execution for typed NextAI actions.
/// Toolbar observations are deliberately kept separate from these executable API capabilities.
/// </summary>
internal static class AutoCADNativeToolDispatcher
{
    internal const string SchemaVersion = "autocad-native-api-1.0.0";
    internal static readonly string SessionId = Guid.NewGuid().ToString("N");

    internal static IReadOnlyList<object> BuildLiveTools()
    {
        using JsonDocument lineSchema = JsonDocument.Parse("""
        {
          "type":"object",
          "properties":{
            "start":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
            "end":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
            "units":{"type":"string","enum":["mm","cm","m","in","ft"]},
            "coordinate_system":{"type":"string","enum":["world"]},
            "layer":{"type":"string","minLength":1,"maxLength":120}
          },
          "required":["start","end","units","coordinate_system"],
          "additionalProperties":false
        }
        """);
        using JsonDocument polylineSchema = JsonDocument.Parse("""
        {"type":"object","properties":{
          "vertices":{"type":"array","items":{"type":"array","items":{"type":"number"},"minItems":2,"maxItems":2},"minItems":2,"maxItems":1000},
          "closed":{"type":"boolean"},"elevation":{"type":"number"},
          "units":{"type":"string","enum":["mm","cm","m","in","ft"]},
          "coordinate_system":{"type":"string","enum":["world"]},
          "layer":{"type":"string","minLength":1,"maxLength":120}
        },"required":["vertices","closed","elevation","units","coordinate_system"],"additionalProperties":false}
        """);
        using JsonDocument circleSchema = JsonDocument.Parse("""
        {"type":"object","properties":{
          "center":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
          "radius":{"type":"number","exclusiveMinimum":0},
          "units":{"type":"string","enum":["mm","cm","m","in","ft"]},
          "coordinate_system":{"type":"string","enum":["world"]},
          "layer":{"type":"string","minLength":1,"maxLength":120}
        },"required":["center","radius","units","coordinate_system"],"additionalProperties":false}
        """);
        using JsonDocument arcSchema = JsonDocument.Parse("""
        {"type":"object","properties":{
          "center":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
          "radius":{"type":"number","exclusiveMinimum":0},
          "start_angle_degrees":{"type":"number","minimum":-360,"maximum":360},
          "end_angle_degrees":{"type":"number","minimum":-360,"maximum":360},
          "units":{"type":"string","enum":["mm","cm","m","in","ft"]},
          "coordinate_system":{"type":"string","enum":["world"]},
          "layer":{"type":"string","minLength":1,"maxLength":120}
        },"required":["center","radius","start_angle_degrees","end_angle_degrees","units","coordinate_system"],"additionalProperties":false}
        """);
        using JsonDocument modifyLineSchema = JsonDocument.Parse("""
        {"type":"object","properties":{
          "object_handle":{"type":"string","minLength":1,"maxLength":32,"pattern":"^[0-9A-Fa-f]+$"},
          "start":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
          "end":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
          "units":{"type":"string","enum":["mm","cm","m","in","ft"]},
          "coordinate_system":{"type":"string","enum":["world"]}
        },"required":["object_handle","start","end","units","coordinate_system"],"additionalProperties":false}
        """);
        using JsonDocument floorPlanSchema = JsonDocument.Parse("""
        {"type":"object","properties":{"floor_plan_json":{"type":"string","minLength":10,"maxLength":1000000}},
         "required":["floor_plan_json"],"additionalProperties":false}
        """);
        using JsonDocument mepSchema = JsonDocument.Parse("""
        {"type":"object","properties":{"mep_drawing_json":{"type":"string","minLength":10,"maxLength":1000000}},
         "required":["mep_drawing_json"],"additionalProperties":false}
        """);
        using JsonDocument undoSchema = JsonDocument.Parse("""
        {"type":"object","properties":{"target_request_id":{"type":"string","minLength":32,"maxLength":32,"pattern":"^[0-9a-f]{32}$"}},
         "required":["target_request_id"],"additionalProperties":false}
        """);
        using JsonDocument inspectSchema = JsonDocument.Parse("""
        {"type":"object","properties":{},"additionalProperties":false}
        """);
        return new object[]
        {
            DescribeTool("autocad.create_line", lineSchema.RootElement, false),
            DescribeTool("autocad.create_polyline", polylineSchema.RootElement, false),
            DescribeTool("autocad.create_circle", circleSchema.RootElement, false),
            DescribeTool("autocad.create_arc", arcSchema.RootElement, false),
            DescribeTool("autocad.modify_line", modifyLineSchema.RootElement, false),
            DescribeTool("autocad.create_floor_plan", floorPlanSchema.RootElement, false),
            DescribeTool("autocad.create_mep_schematic", mepSchema.RootElement, false),
            DescribeTool("autocad.undo_native_action", undoSchema.RootElement, false),
            DescribeTool("autocad.inspect_drawing", inspectSchema.RootElement, true)
        };
    }

    private static object DescribeTool(string id, JsonElement schema, bool readOnly) => new
    {
        host = "autocad",
        tool_id = id,
        schema_version = SchemaVersion,
        schema = JsonSerializer.Deserialize<object>(schema.GetRawText()),
        schema_sha256 = HostHandoffStore.ComputeSchemaHash(schema),
        read_only = readOnly
    };

    internal static string ActiveDocumentId(Document? document) =>
        document is null ? string.Empty : document.Name;

    internal static string Execute(Document document, JsonElement action)
    {
        string requestId = ReadString(action, "request_id");
        string operationId = ReadString(action, "operation_id");
        string documentId = ReadString(action, "document_id");
        string toolId = ReadString(action, "tool_id");
        if (!string.Equals(document.Name, documentId, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("The active AutoCAD drawing changed after the action was approved. Refresh the host context.");
        JsonElement arguments = action.GetProperty("arguments");

        return toolId switch
        {
            "autocad.create_line" => CreateLine(document, requestId, operationId, arguments),
            "autocad.create_polyline" => CreatePolyline(document, requestId, operationId, arguments),
            "autocad.create_circle" => CreateCircle(document, requestId, operationId, arguments),
            "autocad.create_arc" => CreateArc(document, requestId, operationId, arguments),
            "autocad.modify_line" => ModifyLine(document, requestId, operationId, arguments),
            "autocad.create_floor_plan" => CreateFloorPlan(document, requestId, operationId, arguments),
            "autocad.create_mep_schematic" => CreateMepSchematic(document, requestId, operationId, arguments),
            "autocad.undo_native_action" => UndoNativeAction(document, requestId, operationId, arguments),
            "autocad.inspect_drawing" => Inspect(document, requestId, operationId),
            _ => throw new InvalidOperationException("AutoCAD does not implement the requested live tool: " + toolId)
        };
    }

    private static string UndoNativeAction(Document document, string requestId, string operationId, JsonElement arguments)
    {
        string targetRequestId = ReadString(arguments, "target_request_id");
        using JsonDocument target = HostHandoffStore.ReadNativeActionResult(targetRequestId)
            ?? throw new InvalidOperationException("The target AutoCAD native action receipt was not found.");
        JsonElement envelope = target.RootElement.GetProperty("request");
        JsonElement result = target.RootElement.GetProperty("result");
        if (ReadString(envelope, "host_id") != "autocad" ||
            ReadString(result, "host_id") != "autocad" ||
            ReadString(result, "document_id") != document.Name ||
            ReadString(result, "status") != "succeeded" ||
            result.GetProperty("verified").ValueKind != JsonValueKind.True)
            throw new InvalidOperationException("Only a verified successful action in the active AutoCAD drawing can be undone.");
        string targetTool = ReadString(result, "tool_id");
        string[] handles = result.GetProperty("native_object_ids").EnumerateArray()
            .Select(item => item.ToString()).Distinct(StringComparer.OrdinalIgnoreCase).ToArray();
        if (handles.Length == 0)
            throw new InvalidOperationException("The target receipt contains no native AutoCAD object handles.");

        if (targetTool == "autocad.modify_line")
        {
            if (handles.Length != 1 || !result.TryGetProperty("previous_geometry", out JsonElement previous))
                throw new InvalidOperationException("The target AutoCAD edit receipt has no reversible previous geometry.");
            string handleText = handles[0];
            if (!long.TryParse(handleText, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out long rawHandle))
                throw new InvalidDataException("The target AutoCAD object handle is invalid.");
            ObjectId objectId = document.Database.GetObjectId(false, new Handle(rawHandle), 0);
            Point3d start = ReadPoint(previous.GetProperty("start_drawing_units"), 1.0);
            Point3d end = ReadPoint(previous.GetProperty("end_drawing_units"), 1.0);
            using (document.LockDocument())
            using (Transaction transaction = document.Database.TransactionManager.StartTransaction())
            {
                if (transaction.GetObject(objectId, OpenMode.ForWrite, false) is not Line line)
                    throw new InvalidOperationException("The target AutoCAD LINE no longer exists.");
                line.StartPoint = start;
                line.EndPoint = end;
                transaction.Commit();
            }
            using Transaction verify = document.Database.TransactionManager.StartTransaction();
            if (verify.GetObject(objectId, OpenMode.ForRead, false) is not Line restored ||
                restored.StartPoint.DistanceTo(start) > 1e-8 || restored.EndPoint.DistanceTo(end) > 1e-8)
                throw new InvalidOperationException("AutoCAD could not verify restoration of the original LINE geometry.");
            verify.Commit();
        }
        else if (targetTool is "autocad.create_line" or "autocad.create_polyline" or "autocad.create_circle" or
                 "autocad.create_arc" or "autocad.create_floor_plan" or "autocad.create_mep_schematic")
        {
            var ids = new List<ObjectId>();
            foreach (string handleText in handles)
            {
                if (!long.TryParse(handleText, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out long rawHandle))
                    throw new InvalidDataException("The target AutoCAD object handle is invalid: " + handleText);
                ids.Add(document.Database.GetObjectId(false, new Handle(rawHandle), 0));
            }
            using (document.LockDocument())
            using (Transaction transaction = document.Database.TransactionManager.StartTransaction())
            {
                foreach (ObjectId id in ids)
                {
                    if (id.IsErased) continue;
                    if (transaction.GetObject(id, OpenMode.ForWrite, false) is not Entity entity)
                        throw new InvalidOperationException("An object from the target action is no longer present in the drawing.");
                    entity.Erase();
                }
                transaction.Commit();
            }
            if (ids.Any(id => !id.IsErased))
                throw new InvalidOperationException("AutoCAD did not erase every object created by the target action.");
        }
        else
        {
            throw new InvalidOperationException("Undo is not implemented for target AutoCAD action type " + targetTool + ".");
        }

        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId, host_id = "autocad",
            host_version = HostInfo.Version(), document_id = document.Name,
            tool_id = "autocad.undo_native_action", status = "succeeded", verified = true,
            native_operation = "AutoCAD native transaction reversing a previously verified NextAI action",
            native_object_ids = handles, undo_of_request_id = targetRequestId,
            verification = new { target_action_reversed = true, affected_native_handles = handles.Length },
            saved = false, save_reopen = "not_performed"
        });
    }

    // .NET Framework 4.8 (AutoCAD 2021–2024) does not expose double.IsFinite.
    // Keep the exact finite-number guard compatible with both net48 and modern .NET.
    private static bool IsFinite(double value) => !double.IsNaN(value) && !double.IsInfinity(value);

    private static double UnitScaleToDrawing(Database database, string units)
    {
        double inputToMillimetres = units switch
        {
            "mm" => 1.0, "cm" => 10.0, "m" => 1000.0, "in" => 25.4, "ft" => 304.8,
            _ => throw new InvalidOperationException("Unsupported AutoCAD input unit: " + units)
        };
        double drawingUnitToMillimetres = database.Insunits switch
        {
            UnitsValue.Millimeters => 1.0, UnitsValue.Centimeters => 10.0, UnitsValue.Meters => 1000.0,
            UnitsValue.Inches => 25.4, UnitsValue.Feet => 304.8,
            _ => throw new InvalidOperationException("The active DWG has unitless or unsupported INSUNITS.")
        };
        return inputToMillimetres / drawingUnitToMillimetres;
    }

    private static ObjectId AppendNativeEntity(Document document, Entity entity, string layerName)
    {
        Database database = document.Database;
        ObjectId entityId;
        using (document.LockDocument())
        using (Transaction transaction = database.TransactionManager.StartTransaction())
        {
            LayerTable layers = (LayerTable)transaction.GetObject(database.LayerTableId, OpenMode.ForRead);
            ObjectId layerId;
            if (layers.Has(layerName)) layerId = layers[layerName];
            else
            {
                layers.UpgradeOpen();
                var layer = new LayerTableRecord { Name = layerName };
                layerId = layers.Add(layer);
                transaction.AddNewlyCreatedDBObject(layer, true);
            }
            entity.LayerId = layerId;
            BlockTable table = (BlockTable)transaction.GetObject(database.BlockTableId, OpenMode.ForRead);
            BlockTableRecord modelSpace = (BlockTableRecord)transaction.GetObject(
                table[BlockTableRecord.ModelSpace], OpenMode.ForWrite);
            entityId = modelSpace.AppendEntity(entity);
            transaction.AddNewlyCreatedDBObject(entity, true);
            transaction.Commit();
        }
        return entityId;
    }

    private static string CreatePolyline(Document document, string requestId, string operationId, JsonElement arguments)
    {
        if (ReadString(arguments, "coordinate_system") != "world")
            throw new InvalidOperationException("AutoCAD polylines accept world coordinate system coordinates.");
        JsonElement vertices = arguments.GetProperty("vertices");
        bool closed = arguments.GetProperty("closed").GetBoolean();
        if (vertices.GetArrayLength() < (closed ? 3 : 2))
            throw new InvalidDataException("A closed polyline requires at least three vertices; an open polyline requires two.");
        double scale = UnitScaleToDrawing(document.Database, ReadString(arguments, "units"));
        double elevation = arguments.GetProperty("elevation").GetDouble() * scale;
        var polyline = new Polyline();
        int index = 0;
        foreach (JsonElement vertex in vertices.EnumerateArray())
        {
            if (vertex.GetArrayLength() != 2)
                throw new InvalidDataException("AutoCAD lightweight polyline vertices must be two-dimensional X/Y pairs.");
            double x = vertex[0].GetDouble() * scale;
            double y = vertex[1].GetDouble() * scale;
            if (double.IsNaN(x) || double.IsInfinity(x) || double.IsNaN(y) || double.IsInfinity(y))
                throw new InvalidDataException("Polyline coordinates must be finite numbers.");
            polyline.AddVertexAt(index++, new Point2d(x, y), 0, 0, 0);
        }
        polyline.Closed = closed;
        polyline.Elevation = elevation;
        string layer = ReadString(arguments, "layer");
        if (string.IsNullOrWhiteSpace(layer)) layer = "NEXTAI-ASSISTANT";
        ObjectId id = AppendNativeEntity(document, polyline, layer);
        double measured;
        using (Transaction verify = document.Database.TransactionManager.StartTransaction())
        {
            if (verify.GetObject(id, OpenMode.ForRead, false) is not Polyline created)
                throw new InvalidOperationException("AutoCAD could not read back the created native Polyline.");
            measured = created.Length;
            if (created.NumberOfVertices != vertices.GetArrayLength() || created.Closed != closed)
                throw new InvalidOperationException("AutoCAD polyline verification failed.");
            verify.Commit();
        }
        double drawingToMm = 1.0 / UnitScaleToDrawing(document.Database, "mm");
        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId, host_id = "autocad",
            host_version = HostInfo.Version(), document_id = document.Name, tool_id = "autocad.create_polyline",
            status = "succeeded", verified = true,
            native_operation = "Autodesk.AutoCAD.DatabaseServices.Polyline appended to active DWG model space",
            native_object_ids = new[] { id.Handle.ToString() },
            geometry = new { vertex_count = vertices.GetArrayLength(), closed, length_mm = measured * drawingToMm, layer },
            verification = new { object_read_back = true, vertex_count_matches = true, closed_state_matches = true },
            saved = false, save_reopen = "not_performed"
        });
    }

    private static string CreateCircle(Document document, string requestId, string operationId, JsonElement arguments)
    {
        if (ReadString(arguments, "coordinate_system") != "world")
            throw new InvalidOperationException("AutoCAD circles accept world coordinate system coordinates.");
        double scale = UnitScaleToDrawing(document.Database, ReadString(arguments, "units"));
        Point3d center = ReadPoint(arguments.GetProperty("center"), scale);
        double radius = arguments.GetProperty("radius").GetDouble() * scale;
        if (!IsFinite(radius) || radius <= 0)
            throw new InvalidDataException("Circle radius must be a positive finite number.");
        var circle = new Circle(center, Vector3d.ZAxis, radius);
        string layer = ReadString(arguments, "layer");
        if (string.IsNullOrWhiteSpace(layer)) layer = "NEXTAI-ASSISTANT";
        ObjectId id = AppendNativeEntity(document, circle, layer);
        double measuredRadius;
        using (Transaction verify = document.Database.TransactionManager.StartTransaction())
        {
            if (verify.GetObject(id, OpenMode.ForRead, false) is not Circle created)
                throw new InvalidOperationException("AutoCAD could not read back the created native Circle.");
            measuredRadius = created.Radius;
            if (Math.Abs(measuredRadius - radius) > Math.Max(1e-8, radius * 1e-9))
                throw new InvalidOperationException("AutoCAD Circle radius verification failed.");
            verify.Commit();
        }
        double drawingToMm = 1.0 / UnitScaleToDrawing(document.Database, "mm");
        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId, host_id = "autocad",
            host_version = HostInfo.Version(), document_id = document.Name, tool_id = "autocad.create_circle",
            status = "succeeded", verified = true,
            native_operation = "Autodesk.AutoCAD.DatabaseServices.Circle appended to active DWG model space",
            native_object_ids = new[] { id.Handle.ToString() },
            geometry = new { center = new[] { center.X, center.Y, center.Z }, radius_mm = measuredRadius * drawingToMm, layer },
            verification = new { object_read_back = true, radius_matches = true },
            saved = false, save_reopen = "not_performed"
        });
    }

    private static string CreateArc(Document document, string requestId, string operationId, JsonElement arguments)
    {
        if (ReadString(arguments, "coordinate_system") != "world")
            throw new InvalidOperationException("AutoCAD arcs accept world coordinate system coordinates.");
        double scale = UnitScaleToDrawing(document.Database, ReadString(arguments, "units"));
        Point3d center = ReadPoint(arguments.GetProperty("center"), scale);
        double radius = arguments.GetProperty("radius").GetDouble() * scale;
        double startDegrees = arguments.GetProperty("start_angle_degrees").GetDouble();
        double endDegrees = arguments.GetProperty("end_angle_degrees").GetDouble();
        if (!IsFinite(radius) || radius <= 0 ||
            !IsFinite(startDegrees) || !IsFinite(endDegrees) ||
            endDegrees <= startDegrees || endDegrees - startDegrees > 360)
            throw new InvalidDataException("Arc radius must be positive and its end angle must follow its start angle by no more than 360 degrees.");
        var arc = new Arc(center, radius, startDegrees * Math.PI / 180.0, endDegrees * Math.PI / 180.0);
        string layer = ReadString(arguments, "layer");
        if (string.IsNullOrWhiteSpace(layer)) layer = "NEXTAI-ASSISTANT";
        ObjectId id = AppendNativeEntity(document, arc, layer);
        double measured;
        using (Transaction verify = document.Database.TransactionManager.StartTransaction())
        {
            if (verify.GetObject(id, OpenMode.ForRead, false) is not Arc created)
                throw new InvalidOperationException("AutoCAD could not read back the created native Arc.");
            measured = created.Length;
            verify.Commit();
        }
        double drawingToMm = 1.0 / UnitScaleToDrawing(document.Database, "mm");
        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId, host_id = "autocad",
            host_version = HostInfo.Version(), document_id = document.Name, tool_id = "autocad.create_arc",
            status = "succeeded", verified = true,
            native_operation = "Autodesk.AutoCAD.DatabaseServices.Arc appended to active DWG model space",
            native_object_ids = new[] { id.Handle.ToString() },
            geometry = new { center = new[] { center.X, center.Y, center.Z }, radius_mm = radius * drawingToMm,
                start_angle_degrees = startDegrees, end_angle_degrees = endDegrees, arc_length_mm = measured * drawingToMm, layer },
            verification = new { object_read_back = true, arc_length_measured = true },
            saved = false, save_reopen = "not_performed"
        });
    }

    private static string ModifyLine(Document document, string requestId, string operationId, JsonElement arguments)
    {
        Database database = document.Database;
        string handleText = ReadString(arguments, "object_handle");
        if (!long.TryParse(handleText, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out long rawHandle))
            throw new InvalidDataException("AutoCAD object_handle must be a hexadecimal DWG handle.");
        string units = ReadString(arguments, "units");
        if (ReadString(arguments, "coordinate_system") != "world")
            throw new InvalidOperationException("AutoCAD line modification accepts only world coordinate system coordinates.");
        double inputToMillimetres = units switch
        {
            "mm" => 1.0, "cm" => 10.0, "m" => 1000.0, "in" => 25.4, "ft" => 304.8,
            _ => throw new InvalidOperationException("Unsupported line input unit: " + units)
        };
        double drawingUnitToMillimetres = database.Insunits switch
        {
            UnitsValue.Millimeters => 1.0, UnitsValue.Centimeters => 10.0, UnitsValue.Meters => 1000.0,
            UnitsValue.Inches => 25.4, UnitsValue.Feet => 304.8,
            _ => throw new InvalidOperationException("The active DWG has unitless or unsupported INSUNITS.")
        };
        double scale = inputToMillimetres / drawingUnitToMillimetres;
        Point3d start = ReadPoint(arguments.GetProperty("start"), scale);
        Point3d end = ReadPoint(arguments.GetProperty("end"), scale);
        if (start.DistanceTo(end) <= 1e-9)
            throw new InvalidOperationException("A native AutoCAD line must have non-zero length.");

        ObjectId objectId = database.GetObjectId(false, new Handle(rawHandle), 0);
        string layer;
        Point3d previousStart;
        Point3d previousEnd;
        using (document.LockDocument())
        using (Transaction transaction = database.TransactionManager.StartTransaction())
        {
            if (transaction.GetObject(objectId, OpenMode.ForWrite, false) is not Line line)
                throw new InvalidOperationException("AutoCAD object handle does not identify a native LINE entity.");
            previousStart = line.StartPoint;
            previousEnd = line.EndPoint;
            line.StartPoint = start;
            line.EndPoint = end;
            layer = line.Layer;
            transaction.Commit();
        }

        double measured;
        using (Transaction verification = database.TransactionManager.StartTransaction())
        {
            if (verification.GetObject(objectId, OpenMode.ForRead, false) is not Line updated)
                throw new InvalidOperationException("AutoCAD could not read back the modified native LINE.");
            measured = updated.Length * drawingUnitToMillimetres;
            if (updated.StartPoint.DistanceTo(start) > 1e-8 || updated.EndPoint.DistanceTo(end) > 1e-8)
                throw new InvalidOperationException("AutoCAD modified LINE endpoints do not match the requested coordinates.");
            verification.Commit();
        }
        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId,
            host_id = "autocad", host_version = HostInfo.Version(), document_id = document.Name,
            tool_id = "autocad.modify_line", status = "succeeded", verified = true,
            native_operation = "Autodesk.AutoCAD.DatabaseServices.Line endpoint edit in committed DWG transaction",
            native_object_ids = new[] { objectId.Handle.ToString() },
            previous_geometry = new {
                start_drawing_units = new[] { previousStart.X, previousStart.Y, previousStart.Z },
                end_drawing_units = new[] { previousEnd.X, previousEnd.Y, previousEnd.Z } },
            geometry = new { start_drawing_units = new[] { start.X, start.Y, start.Z },
                end_drawing_units = new[] { end.X, end.Y, end.Z }, length_mm = measured, layer },
            verification = new { object_read_back = true, endpoints_match = true },
            saved = false, save_reopen = "not_performed"
        });
    }

    private static string CreateMepSchematic(Document document, string requestId, string operationId, JsonElement arguments)
    {
        string json = ReadString(arguments, "mep_drawing_json");
        if (string.IsNullOrWhiteSpace(json))
            throw new InvalidDataException("The approved AutoCAD MEP drawing contract is empty.");
        var spec = MEPDrawingBuilder.FromContractJson(json);
        IReadOnlyDictionary<string, object> receipt = MEPDrawingBuilder.Build(document, spec, userApproved: true);
        string[] nativeIds = CollectObjectIds(JsonSerializer.Serialize(receipt));
        if (nativeIds.Length == 0)
            throw new InvalidOperationException("AutoCAD MEP builder returned no native DWG entity handles.");
        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId, host_id = "autocad",
            host_version = HostInfo.Version(), document_id = document.Name,
            tool_id = "autocad.create_mep_schematic", status = "succeeded", verified = true,
            native_operation = "NextAI.AutoCAD.MEPDrawingBuilder native DWG transaction",
            native_object_ids = nativeIds, builder_receipt = receipt,
            verification = new { dwg_entity_handles_returned = nativeIds.Length, builder_committed = true,
                engineering_validation = "not_performed" },
            saved = false, save_reopen = "not_performed",
            limitations = new[] { "This is an editable MEP schematic overlay; engineering sizing, coordination and code compliance are not performed by this builder." }
        });
    }

    private static string CreateFloorPlan(Document document, string requestId, string operationId, JsonElement arguments)
    {
        string json = ReadString(arguments, "floor_plan_json");
        if (string.IsNullOrWhiteSpace(json))
            throw new InvalidDataException("The approved AutoCAD floor-plan contract is empty.");
        using JsonDocument parsed = JsonDocument.Parse(json);
        IReadOnlyDictionary<string, object> receipt;
        if (parsed.RootElement.TryGetProperty("levels", out JsonElement levels) &&
            levels.ValueKind == JsonValueKind.Array && levels.GetArrayLength() > 1)
            receipt = FloorPlanBuilder.BuildMultiStorey(document, json, userApproved: true);
        else
            receipt = FloorPlanBuilder.Build(document, FloorPlanBuilder.FromContractJson(json), userApproved: true);
        string[] nativeIds = CollectObjectIds(JsonSerializer.Serialize(receipt));
        if (nativeIds.Length == 0)
            throw new InvalidOperationException("AutoCAD floor-plan builder returned no native DWG object handles.");
        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId, host_id = "autocad",
            host_version = HostInfo.Version(), document_id = document.Name,
            tool_id = "autocad.create_floor_plan", status = "succeeded", verified = true,
            native_operation = "NextAI.AutoCAD.FloorPlanBuilder native DWG database transaction",
            native_object_ids = nativeIds, builder_receipt = receipt,
            verification = new { object_handles_returned = nativeIds.Length, builder_transaction_committed = true },
            saved = false, save_reopen = "not_performed"
        });
    }

    private static string[] CollectObjectIds(string json)
    {
        using JsonDocument receipt = JsonDocument.Parse(json);
        var ids = new HashSet<string>(StringComparer.Ordinal);
        void Visit(JsonElement value, string key)
        {
            if (value.ValueKind == JsonValueKind.Object)
                foreach (JsonProperty property in value.EnumerateObject()) Visit(property.Value, property.Name);
            else if (value.ValueKind == JsonValueKind.Array &&
                     (key.EndsWith("_ids", StringComparison.OrdinalIgnoreCase) ||
                      key.EndsWith("_object_ids", StringComparison.OrdinalIgnoreCase)))
                foreach (JsonElement idItem in value.EnumerateArray())
                    if (idItem.ValueKind is JsonValueKind.String or JsonValueKind.Number) ids.Add(idItem.ToString());
            else if (value.ValueKind == JsonValueKind.Array)
                foreach (JsonElement childItem in value.EnumerateArray()) Visit(childItem, key);
        }
        Visit(receipt.RootElement, "");
        return ids.OrderBy(value => value, StringComparer.Ordinal).ToArray();
    }

    private static string CreateLine(Document document, string requestId, string operationId, JsonElement arguments)
    {
        Database database = document.Database;
        string units = ReadString(arguments, "units");
        if (ReadString(arguments, "coordinate_system") != "world")
            throw new InvalidOperationException("AutoCAD line creation currently accepts only world coordinate system coordinates.");
        double inputToMillimetres = units switch
        {
            "mm" => 1.0,
            "cm" => 10.0,
            "m" => 1000.0,
            "in" => 25.4,
            "ft" => 304.8,
            _ => throw new InvalidOperationException("Unsupported line input unit: " + units)
        };
        double drawingUnitToMillimetres = database.Insunits switch
        {
            UnitsValue.Millimeters => 1.0,
            UnitsValue.Centimeters => 10.0,
            UnitsValue.Meters => 1000.0,
            UnitsValue.Inches => 25.4,
            UnitsValue.Feet => 304.8,
            _ => throw new InvalidOperationException(
                "The active DWG has unitless or unsupported INSUNITS. Set drawing units explicitly before native coordinate conversion.")
        };
        double scale = inputToMillimetres / drawingUnitToMillimetres;
        Point3d start = ReadPoint(arguments.GetProperty("start"), scale);
        Point3d end = ReadPoint(arguments.GetProperty("end"), scale);
        if (start.DistanceTo(end) <= 1e-9)
            throw new InvalidOperationException("A native AutoCAD line must have non-zero length.");

        string layerName = arguments.TryGetProperty("layer", out JsonElement layerValue) &&
            layerValue.ValueKind == JsonValueKind.String
            ? (layerValue.GetString() ?? "NEXTAI-ASSISTANT").Trim()
            : "NEXTAI-ASSISTANT";
        if (string.IsNullOrWhiteSpace(layerName) || layerName.Length > 120)
            throw new InvalidOperationException("The requested AutoCAD layer name is invalid.");

        ObjectId lineId;
        using (document.LockDocument())
        using (Transaction transaction = database.TransactionManager.StartTransaction())
        {
            LayerTable layers = (LayerTable)transaction.GetObject(database.LayerTableId, OpenMode.ForRead);
            ObjectId layerId;
            if (layers.Has(layerName))
            {
                layerId = layers[layerName];
            }
            else
            {
                layers.UpgradeOpen();
                var layer = new LayerTableRecord { Name = layerName };
                layerId = layers.Add(layer);
                transaction.AddNewlyCreatedDBObject(layer, true);
            }

            BlockTable blockTable = (BlockTable)transaction.GetObject(database.BlockTableId, OpenMode.ForRead);
            BlockTableRecord modelSpace = (BlockTableRecord)transaction.GetObject(
                blockTable[BlockTableRecord.ModelSpace], OpenMode.ForWrite);
            var line = new Line(start, end) { LayerId = layerId };
            lineId = modelSpace.AppendEntity(line);
            transaction.AddNewlyCreatedDBObject(line, true);
            transaction.Commit();
        }

        double expectedLength = ReadPoint(arguments.GetProperty("start"), inputToMillimetres).DistanceTo(
            ReadPoint(arguments.GetProperty("end"), inputToMillimetres));
        double actualLength;
        Point3d actualStart;
        Point3d actualEnd;
        using (Transaction verify = database.TransactionManager.StartTransaction())
        {
            var created = verify.GetObject(lineId, OpenMode.ForRead, false) as Line
                ?? throw new InvalidOperationException("AutoCAD committed the line but could not read its native object back.");
            actualStart = created.StartPoint;
            actualEnd = created.EndPoint;
            actualLength = created.Length * drawingUnitToMillimetres;
            if (Math.Abs(actualLength - expectedLength) > Math.Max(1e-6, expectedLength * 1e-9))
                throw new InvalidOperationException("AutoCAD line length did not match the requested native geometry.");
            verify.Commit();
        }

        return JsonSerializer.Serialize(new
        {
            request_id = requestId,
            operation_id = operationId,
            host_id = "autocad",
            host_version = HostInfo.Version(),
            document_id = document.Name,
            tool_id = "autocad.create_line",
            status = "succeeded",
            verified = true,
            native_operation = "Autodesk.AutoCAD.DatabaseServices.Line appended to active DWG model space in a committed database transaction",
            native_object_ids = new[] { lineId.Handle.ToString() },
            transaction = new { committed = true, transaction_model = "AutoCAD Database Transaction" },
            geometry = new
            {
                start_drawing_units = new[] { actualStart.X, actualStart.Y, actualStart.Z },
                end_drawing_units = new[] { actualEnd.X, actualEnd.Y, actualEnd.Z },
                length_mm = actualLength,
                drawing_units = database.Insunits.ToString(),
                input_units = units,
                layer = layerName
            },
            verification = new { object_read_back = true, measured_length_matches = true },
            saved = false,
            save_reopen = "not_performed"
        });
    }

    private static string Inspect(Document document, string requestId, string operationId)
    {
        Database database = document.Database;
        int entityCount;
        using (Transaction transaction = database.TransactionManager.StartTransaction())
        {
            BlockTable table = (BlockTable)transaction.GetObject(database.BlockTableId, OpenMode.ForRead);
            BlockTableRecord modelSpace = (BlockTableRecord)transaction.GetObject(
                table[BlockTableRecord.ModelSpace], OpenMode.ForRead);
            entityCount = modelSpace.Cast<ObjectId>()
                .Count(id => transaction.GetObject(id, OpenMode.ForRead, false) is Entity);
            transaction.Commit();
        }
        return JsonSerializer.Serialize(new
        {
            request_id = requestId,
            operation_id = operationId,
            host_id = "autocad",
            host_version = HostInfo.Version(),
            document_id = document.Name,
            tool_id = "autocad.inspect_drawing",
            status = "succeeded",
            verified = true,
            native_operation = "AutoCAD DatabaseServices model-space inspection",
            native_object_ids = Array.Empty<string>(),
            document = new { name = document.Name, entity_count = entityCount, units = database.Insunits.ToString() },
            saved = false,
            save_reopen = "not_performed"
        });
    }

    private static Point3d ReadPoint(JsonElement value, double scale)
    {
        if (value.ValueKind != JsonValueKind.Array || value.GetArrayLength() != 3)
            throw new InvalidDataException("AutoCAD points must contain exactly three coordinates.");
        double[] coordinates = value.EnumerateArray().Select(item => item.GetDouble() * scale).ToArray();
        if (coordinates.Any(item => double.IsNaN(item) || double.IsInfinity(item)))
            throw new InvalidDataException("AutoCAD coordinates must be finite numbers.");
        return new Point3d(coordinates[0], coordinates[1], coordinates[2]);
    }

    private static string ReadString(JsonElement value, string property) =>
        value.TryGetProperty(property, out JsonElement item) && item.ValueKind == JsonValueKind.String
            ? item.GetString() ?? string.Empty : string.Empty;
}

/// <summary>AutoCAD command-context entry point for queued typed native actions.</summary>
public sealed class NextAINativeActionCommands
{
    internal static (JsonDocument Envelope, string ProcessingPath)? PendingAction;

    [CommandMethod("NEXTAIPROCESSNATIVEACTION")]
    public void ProcessNativeAction()
    {
        var document = AcApp.DocumentManager.MdiActiveDocument;
        var pending = PendingAction;
        PendingAction = null;
        if (pending is null || document is null)
        {
            NextAIExtension.NativeActionFinished();
            return;
        }

        JsonDocument envelope = pending.Value.Envelope;
        string processingPath = pending.Value.ProcessingPath;
        string requestId = envelope.RootElement.GetProperty("request_id").GetString() ?? string.Empty;
        try
        {
            string result = AutoCADNativeToolDispatcher.Execute(document, envelope.RootElement);
            HostHandoffStore.CompleteNativeAction(requestId, "autocad", processingPath, result);
            NextAIWorkspaceControl.ActiveDesigner?.ReportProgress("AutoCAD verified the native operation. Object receipt recorded.");
        }
        catch (Exception ex)
        {
            string failed = JsonSerializer.Serialize(new
            {
                request_id = requestId,
                operation_id = envelope.RootElement.GetProperty("operation_id").GetString() ?? "",
                host_id = "autocad",
                status = "failed",
                verified = false,
                error = ex.Message,
                native_operation = "not_completed",
                native_object_ids = Array.Empty<string>(),
                saved = false,
                save_reopen = "not_performed"
            });
            HostHandoffStore.CompleteNativeAction(requestId, "autocad", processingPath, failed);
            NextAIWorkspaceControl.ActiveDesigner?.ReportProgress("AutoCAD native action failed: " + ex.Message);
            AcApp.ShowAlertDialog("NextAI did not complete the native AutoCAD action.\\n" + ex.Message);
        }
        finally
        {
            envelope.Dispose();
            NextAIExtension.NativeActionFinished();
        }
    }
}
