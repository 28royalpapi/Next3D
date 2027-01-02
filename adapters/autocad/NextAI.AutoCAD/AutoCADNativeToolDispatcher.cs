using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.RegularExpressions;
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
    internal const string SchemaVersion = "autocad-native-api-1.1.0";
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
        using JsonDocument floorPlanEditSchema = JsonDocument.Parse("""
        {
          "type":"object",
          "properties":{
            "target_request_id":{"type":"string","minLength":32,"maxLength":32,"pattern":"^[0-9a-f]{32}$"},
            "permit_json":{"type":"string","minLength":100,"maxLength":60000}
          },
          "required":["target_request_id","permit_json"],
          "additionalProperties":false
        }
        """);
        using JsonDocument mepSchema = JsonDocument.Parse("""
        {"type":"object","properties":{"mep_drawing_json":{"type":"string","minLength":10,"maxLength":1000000}},
         "required":["mep_drawing_json"],"additionalProperties":false}
        """);
        using JsonDocument mechanicalPartSchema = JsonDocument.Parse("""
        {"type":"object","properties":{"part_spec_json":{"type":"string","minLength":20,"maxLength":100000}},
         "required":["part_spec_json"],"additionalProperties":false}
        """);
        using JsonDocument mepRiserSolidSchema = JsonDocument.Parse("""
        {
          "type":"object",
          "properties":{
            "route_kind":{"type":"string","enum":["pipe","duct","conduit"]},
            "start_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
            "end_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
            "outer_diameter_mm":{"type":"number","minimum":10,"maximum":2000},
            "duct_width_mm":{"type":"number","minimum":50,"maximum":5000},
            "duct_height_mm":{"type":"number","minimum":50,"maximum":5000},
            "wall_thickness_mm":{"type":"number","minimum":0.5,"maximum":100},
            "units":{"type":"string","enum":["mm"]},
            "coordinate_system":{"type":"string","enum":["world"]},
            "label":{"type":"string","minLength":1,"maxLength":120}
          },
          "required":["route_kind","start_mm","end_mm","wall_thickness_mm","units","coordinate_system","label"],
          "allOf":[
            {"if":{"properties":{"route_kind":{"const":"pipe"}},"required":["route_kind"]},"then":{"required":["outer_diameter_mm"]}},
            {"if":{"properties":{"route_kind":{"const":"conduit"}},"required":["route_kind"]},"then":{"required":["outer_diameter_mm"]}},
            {"if":{"properties":{"route_kind":{"const":"duct"}},"required":["route_kind"]},"then":{"required":["duct_width_mm","duct_height_mm"]}}
          ],
          "additionalProperties":false
        }
        """);
        using JsonDocument inspectMepRiserClearanceSchema = JsonDocument.Parse("""
        {"type":"object","properties":{
          "route_id":{"type":"string","minLength":1,"maxLength":120},
          "start_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
          "end_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
          "profile_width_mm":{"type":"number","exclusiveMinimum":0,"maximum":10000},
          "profile_depth_mm":{"type":"number","exclusiveMinimum":0,"maximum":10000},
          "additional_clearance_mm":{"type":"number","minimum":0,"maximum":500},
          "allowed_endpoint_handles":{"type":"array","items":{"type":"string","pattern":"^[0-9A-Fa-f]+$"},"minItems":0,"maxItems":2},
          "units":{"type":"string","enum":["mm"]},
          "coordinate_system":{"type":"string","enum":["world"]}
        },
        "required":["route_id","start_mm","end_mm","profile_width_mm","profile_depth_mm",
                    "additional_clearance_mm","allowed_endpoint_handles","units","coordinate_system"],
        "additionalProperties":false}
        """);
        using JsonDocument stairSchema = JsonDocument.Parse("""
        {
          "type":"object",
          "properties":{
            "shape":{"type":"string","enum":["straight","dog_leg"]},
            "origin_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
            "total_rise_mm":{"type":"number","exclusiveMinimum":0,"maximum":20000},
            "tread_depth_mm":{"type":"number","minimum":220,"maximum":450},
            "stair_width_mm":{"type":"number","minimum":600,"maximum":3000},
            "riser_count":{"type":"integer","minimum":2,"maximum":80},
            "landing_depth_mm":{"type":"number","minimum":600,"maximum":5000},
            "inter_flight_gap_mm":{"type":"number","minimum":0,"maximum":1000},
            "tread_thickness_mm":{"type":"number","minimum":25,"maximum":200},
            "rotation_degrees":{"type":"integer","enum":[0,90,180,270]},
            "units":{"type":"string","enum":["mm"]},
            "coordinate_system":{"type":"string","enum":["world"]},
            "label":{"type":"string","maxLength":120}
          },
          "required":["shape","origin_mm","total_rise_mm","tread_depth_mm","stair_width_mm","riser_count","landing_depth_mm","tread_thickness_mm","rotation_degrees","units","coordinate_system"],
          "additionalProperties":false
        }
        """);
        using JsonDocument solidFeatureSchema = JsonDocument.Parse("""
        {
          "type":"object",
          "properties":{
            "operation":{"type":"string","enum":["boolean_union","boolean_subtract","boolean_intersect"]},
            "input_object_handles":{"type":"array","items":{"type":"string","minLength":1,"maxLength":32,"pattern":"^[0-9A-Fa-f]+$"},"minItems":2,"maxItems":16},
            "units":{"type":"string","enum":["mm"]},
            "coordinate_system":{"type":"string","enum":["world"]},
            "label":{"type":"string","maxLength":120}
          },
          "required":["operation","input_object_handles","units","coordinate_system"],
          "additionalProperties":false
        }
        """);
        using JsonDocument primitiveSolidSchema = JsonDocument.Parse("""
        {
          "type":"object",
          "properties":{
            "primitive":{"type":"string","enum":["box","cylinder","cone","sphere","torus"]},
            "units":{"type":"string","enum":["mm"]},
            "coordinate_system":{"type":"string","enum":["world"]},
            "center_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
            "base_center_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
            "axis_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
            "size_mm":{"type":"array","items":{"type":"number","exclusiveMinimum":0},"minItems":3,"maxItems":3},
            "radius_mm":{"type":"number","exclusiveMinimum":0,"maximum":1000000},
            "height_mm":{"type":"number","exclusiveMinimum":0,"maximum":1000000},
            "base_radius_mm":{"type":"number","exclusiveMinimum":0,"maximum":1000000},
            "top_radius_mm":{"type":"number","minimum":0,"maximum":1000000},
            "major_radius_mm":{"type":"number","exclusiveMinimum":0,"maximum":1000000},
            "minor_radius_mm":{"type":"number","exclusiveMinimum":0,"maximum":1000000},
            "label":{"type":"string","maxLength":120}
          },
          "required":["primitive","units","coordinate_system"],
          "allOf":[
            {"if":{"properties":{"primitive":{"const":"box"}},"required":["primitive"]},"then":{"required":["center_mm","size_mm"]}},
            {"if":{"properties":{"primitive":{"const":"cylinder"}},"required":["primitive"]},"then":{"required":["base_center_mm","axis_mm","radius_mm","height_mm"]}},
            {"if":{"properties":{"primitive":{"const":"cone"}},"required":["primitive"]},"then":{"required":["base_center_mm","axis_mm","base_radius_mm","top_radius_mm","height_mm"]}},
            {"if":{"properties":{"primitive":{"const":"sphere"}},"required":["primitive"]},"then":{"required":["center_mm","radius_mm"]}},
            {"if":{"properties":{"primitive":{"const":"torus"}},"required":["primitive"]},"then":{"required":["center_mm","axis_mm","major_radius_mm","minor_radius_mm"]}}
          ],
          "additionalProperties":false
        }
        """);
        using JsonDocument undoSchema = JsonDocument.Parse("""
        {"type":"object","properties":{"target_request_id":{"type":"string","minLength":32,"maxLength":32,"pattern":"^[0-9a-f]{32}$"}},
         "required":["target_request_id"],"additionalProperties":false}
        """);
        using JsonDocument inspectSchema = JsonDocument.Parse("""
        {"type":"object","properties":{},"additionalProperties":false}
        """);
        using JsonDocument selectObjectSchema = JsonDocument.Parse("""
        {"type":"object","properties":{"object_handle":{"type":"string","minLength":1,"maxLength":32,"pattern":"^[0-9A-Fa-f]+$"}},"required":["object_handle"],"additionalProperties":false}
        """);
        return new object[]
        {
            DescribeTool("autocad.create_line", lineSchema.RootElement, false),
            DescribeTool("autocad.create_polyline", polylineSchema.RootElement, false),
            DescribeTool("autocad.create_circle", circleSchema.RootElement, false),
            DescribeTool("autocad.create_arc", arcSchema.RootElement, false),
            DescribeTool("autocad.modify_line", modifyLineSchema.RootElement, false),
            DescribeTool("autocad.create_floor_plan", floorPlanSchema.RootElement, false),
            DescribeTool("autocad.apply_floor_plan_edit", floorPlanEditSchema.RootElement, false),
            DescribeTool("autocad.create_mep_schematic", mepSchema.RootElement, false),
            DescribeTool("autocad.create_mechanical_part", mechanicalPartSchema.RootElement, false),
            DescribeTool("autocad.create_primitive_solid", primitiveSolidSchema.RootElement, false),
            DescribeTool("autocad.create_mep_riser_solid", mepRiserSolidSchema.RootElement, false),
            DescribeTool("autocad.apply_solid_feature", solidFeatureSchema.RootElement, false),
            DescribeTool("autocad.create_stair", stairSchema.RootElement, false),
            DescribeTool("autocad.undo_native_action", undoSchema.RootElement, false),
            DescribeTool("autocad.inspect_drawing", inspectSchema.RootElement, true),
            DescribeTool("autocad.inspect_mep_riser_clearance", inspectMepRiserClearanceSchema.RootElement, true),
            DescribeTool("autocad.select_object", selectObjectSchema.RootElement, true)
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
            "autocad.apply_floor_plan_edit" => ApplyFloorPlanEdit(document, requestId, operationId, arguments),
            "autocad.create_mep_schematic" => CreateMepSchematic(document, requestId, operationId, arguments),
            "autocad.create_mechanical_part" => CreateMechanicalPart(document, requestId, operationId, arguments),
            "autocad.create_primitive_solid" => CreatePrimitiveSolid(document, requestId, operationId, arguments),
            "autocad.create_mep_riser_solid" => CreateMepRiserSolid(document, requestId, operationId, arguments),
            "autocad.apply_solid_feature" => ApplySolidFeature(document, requestId, operationId, arguments),
            "autocad.create_stair" => CreateStair(document, requestId, operationId, arguments),
            "autocad.undo_native_action" => UndoNativeAction(document, requestId, operationId, arguments),
            "autocad.inspect_drawing" => Inspect(document, requestId, operationId),
            "autocad.inspect_mep_riser_clearance" => InspectMepRiserClearance(document, requestId, operationId, arguments),
            "autocad.select_object" => SelectObject(document, requestId, operationId, arguments),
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
        string[] receiptNativeObjectIds = handles;
        string[] reversedNativeObjectIds = Array.Empty<string>();
        string? undoBeforeRevisionSha256 = null;
        string? undoAfterRevisionSha256 = null;

        if (targetTool == "autocad.apply_floor_plan_edit")
        {
            string[] restoredHandles = result.GetProperty("replaced_native_object_ids")
                .EnumerateArray().Select(item => item.ToString()).Distinct(StringComparer.OrdinalIgnoreCase).ToArray();
            if (handles.Length == 0 || restoredHandles.Length == 0)
                throw new InvalidOperationException("The floor-plan edit receipt does not identify both new and replaced AutoCAD object sets.");

            document.Editor.Regen();
            undoBeforeRevisionSha256 = ComputeModelSpaceRevisionSha256(document);
            string expectedCurrentRevision = ReadString(result, "document_revision_sha256");
            string expectedRestoredRevision = ReadString(result, "before_revision_sha256");
            if (expectedCurrentRevision.Length != 64 || expectedRestoredRevision.Length != 64 ||
                !string.Equals(undoBeforeRevisionSha256, expectedCurrentRevision, StringComparison.Ordinal))
                throw new InvalidOperationException("The AutoCAD drawing changed after the floor-plan edit; undo is blocked to preserve subsequent user edits.");

            var createdIds = handles.Select(handleText =>
            {
                if (!long.TryParse(handleText, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out long raw))
                    throw new InvalidDataException("The edited floor-plan receipt contains an invalid new object handle.");
                return document.Database.GetObjectId(false, new Handle(raw), 0);
            }).ToArray();
            var priorIds = restoredHandles.Select(handleText =>
            {
                if (!long.TryParse(handleText, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out long raw))
                    throw new InvalidDataException("The edited floor-plan receipt contains an invalid prior object handle.");
                return document.Database.GetObjectId(false, new Handle(raw), 0);
            }).ToArray();

            using (document.LockDocument())
            using (Transaction transaction = document.Database.TransactionManager.StartTransaction())
            {
                BlockTable blockTable = (BlockTable)transaction.GetObject(document.Database.BlockTableId, OpenMode.ForRead);
                ObjectId modelSpaceId = blockTable[BlockTableRecord.ModelSpace];
                foreach (ObjectId id in createdIds)
                {
                    if (id.IsNull || id.IsErased ||
                        transaction.GetObject(id, OpenMode.ForWrite, false) is not Entity entity ||
                        entity.OwnerId != modelSpaceId)
                        throw new InvalidOperationException("An edited floor-plan object is missing, erased or no longer owned by model space.");
                    entity.Erase();
                }
                foreach (ObjectId id in priorIds)
                {
                    if (id.IsNull || !id.IsErased ||
                        transaction.GetObject(id, OpenMode.ForWrite, true) is not Entity entity ||
                        entity.OwnerId != modelSpaceId)
                        throw new InvalidOperationException("A replaced floor-plan object cannot be restored from its erased native state.");
                    entity.Erase(false);
                }
                transaction.Commit();
            }
            if (createdIds.Any(id => !id.IsErased) || priorIds.Any(id => id.IsErased))
                throw new InvalidOperationException("AutoCAD did not verify restoration of the previous floor-plan entity set.");
            document.Editor.Regen();
            undoAfterRevisionSha256 = ComputeModelSpaceRevisionSha256(document);
            if (!string.Equals(undoAfterRevisionSha256, expectedRestoredRevision, StringComparison.Ordinal))
                throw new InvalidOperationException("AutoCAD restored the prior entities but the complete model-space revision does not match the pre-edit drawing.");
            receiptNativeObjectIds = restoredHandles;
            reversedNativeObjectIds = handles;
        }
        else if (targetTool == "autocad.modify_line")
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
                 "autocad.create_arc" or "autocad.create_floor_plan" or "autocad.create_mep_schematic" or
                 "autocad.create_mechanical_part" or "autocad.create_primitive_solid" or "autocad.create_mep_riser_solid" or "autocad.apply_solid_feature" or "autocad.create_stair")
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
            native_object_ids = receiptNativeObjectIds,
            reversed_native_object_ids = reversedNativeObjectIds,
            undo_of_request_id = targetRequestId,
            before_revision_sha256 = undoBeforeRevisionSha256,
            after_revision_sha256 = undoAfterRevisionSha256,
            verification = new { target_action_reversed = true, affected_native_handles = handles.Length,
                restored_original_revision = undoAfterRevisionSha256 is not null },
            saved = false, save_reopen = "not_performed"
        });
    }

    private static double ReadSpecNumber(JsonElement parent, string property)
    {
        if (!parent.TryGetProperty(property, out JsonElement value) ||
            value.ValueKind != JsonValueKind.Number || !value.TryGetDouble(out double number) ||
            !IsFinite(number))
            throw new InvalidDataException("Mechanical specification field must be a finite number: " + property);
        return number;
    }

    private static double PositiveSpecNumber(JsonElement parent, string property)
    {
        double value = ReadSpecNumber(parent, property);
        if (value <= 0) throw new InvalidDataException("Mechanical specification field must be positive: " + property);
        return value;
    }

    private static double ReadSpecArrayItem(JsonElement parent, string property, int index)
    {
        if (!parent.TryGetProperty(property, out JsonElement array) ||
            array.ValueKind != JsonValueKind.Array || array.GetArrayLength() <= index)
            throw new InvalidDataException("Mechanical specification array is missing " + property + "[" + index + "].");
        JsonElement item = array[index];
        if (item.ValueKind != JsonValueKind.Number || !item.TryGetDouble(out double number) || !IsFinite(number))
            throw new InvalidDataException("Mechanical specification array item is not finite: " + property);
        return number;
    }

    private static Solid3d CreateMechanicalBox(
        double lengthX, double lengthY, double lengthZ,
        double centerX, double centerY, double centerZ, double scale)
    {
        var box = new Solid3d();
        box.CreateBox(lengthX * scale, lengthY * scale, lengthZ * scale);
        box.TransformBy(Matrix3d.Displacement(new Vector3d(centerX * scale, centerY * scale, centerZ * scale)));
        return box;
    }

    private static Solid3d CreateMechanicalCylinder(
        double length, double radius, Point3d centerPoint, Vector3d rotateAxis,
        double rotateRadians, double scale)
    {
        var cylinder = new Solid3d();
        cylinder.CreateFrustum(length * scale, radius * scale, radius * scale, radius * scale);
        if (Math.Abs(rotateRadians) > 1e-12)
            cylinder.TransformBy(Matrix3d.Rotation(rotateRadians, rotateAxis, Point3d.Origin));
        cylinder.TransformBy(Matrix3d.Displacement(new Vector3d(
            centerPoint.X * scale, centerPoint.Y * scale, centerPoint.Z * scale)));
        return cylinder;
    }

    private static Solid3d BuildControlledMechanicalSeed(JsonElement spec, double scale, out double[] expectedExtents, out string label, out string? threadNote, out double expectedVolumeMm3)
    {
        string drawingId = ReadString(spec, "drawing_id");
        if (!spec.TryGetProperty("geometry", out JsonElement geometry) || geometry.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("Mechanical part geometry object is required.");
        threadNote = null;
        expectedVolumeMm3 = 0;

        if (drawingId == "MCH-001")
        {
            double x = PositiveSpecNumber(geometry, "overall_x");
            double y = PositiveSpecNumber(geometry, "overall_y");
            double z = PositiveSpecNumber(geometry, "overall_z");
            double baseT = PositiveSpecNumber(geometry, "base_thickness");
            double webT = PositiveSpecNumber(geometry, "web_thickness");
            double webH = PositiveSpecNumber(geometry, "web_height_above_base");
            if (Math.Abs(baseT + webH - z) > 1e-6 || webT >= y)
                throw new InvalidDataException("Bracket overall height/web thickness is inconsistent.");
            JsonElement holes = geometry.GetProperty("web_holes");
            JsonElement slots = geometry.GetProperty("base_slots");
            if (ReadString(holes, "type") != "through" || ReadString(holes, "axis") != "Y" ||
                holes.GetProperty("count").GetInt32() != 2)
                throw new InvalidDataException("Only the controlled two-hole transverse web pattern is supported.");
            if (ReadString(slots, "type") != "obround_through" || ReadString(slots, "axis") != "Z" ||
                ReadString(slots, "orientation") != "X" || slots.GetProperty("count").GetInt32() != 2)
                throw new InvalidDataException("Only the controlled two-slot through-base pattern is supported.");
            double holeD = PositiveSpecNumber(holes, "diameter");
            double holeZ = PositiveSpecNumber(holes, "centre_z_from_underside");
            double slotLength = PositiveSpecNumber(slots, "overall_length");
            double slotWidth = PositiveSpecNumber(slots, "width");
            double slotY = PositiveSpecNumber(slots, "centre_y_from_front");
            if (slotWidth >= slotLength || slotY - slotWidth / 2 < 0 || slotY + slotWidth / 2 > y)
                throw new InvalidDataException("Bracket obround slot dimensions lie outside the base plate.");
            expectedExtents = new[] { x, y, z };
            expectedVolumeMm3 =
                x * y * baseT + x * webT * webH
                - 2 * Math.PI * Math.Pow(holeD / 2, 2) * webT
                - 2 * (((slotLength - slotWidth) * slotWidth + Math.PI * Math.Pow(slotWidth / 2, 2)) * baseT);
            label = "MCH-001 L-shaped mounting bracket";

            Solid3d shape = CreateMechanicalBox(x, y, baseT, x / 2, y / 2, baseT / 2, scale);
            try
            {
                using (Solid3d web = CreateMechanicalBox(x, webT, webH, x / 2, webT / 2, baseT + webH / 2, scale))
                    shape.BooleanOperation(BooleanOperationType.BoolUnite, web);

                double[] holeXs = { ReadSpecArrayItem(holes, "centres_x_from_left", 0), ReadSpecArrayItem(holes, "centres_x_from_left", 1) };
                foreach (double cx in holeXs)
                {
                    if (cx - holeD / 2 < 0 || cx + holeD / 2 > x || holeZ - holeD / 2 < baseT || holeZ + holeD / 2 > z)
                        throw new InvalidDataException("A web hole lies outside the web envelope.");
                    using (Solid3d cutter = CreateMechanicalCylinder(webT + 2, holeD / 2,
                        new Point3d(cx, webT / 2, holeZ), Vector3d.XAxis, -Math.PI / 2, scale))
                        shape.BooleanOperation(BooleanOperationType.BoolSubtract, cutter);
                }

                double spacing = slotLength - slotWidth;
                double radius = slotWidth / 2;
                double[] slotXs = { ReadSpecArrayItem(slots, "centres_x_from_left", 0), ReadSpecArrayItem(slots, "centres_x_from_left", 1) };
                foreach (double cx in slotXs)
                {
                    if (cx - slotLength / 2 < 0 || cx + slotLength / 2 > x)
                        throw new InvalidDataException("An obround slot lies outside the base plate.");
                    using (Solid3d box = CreateMechanicalBox(spacing, slotWidth, baseT + 2,
                        cx, slotY, baseT / 2, scale))
                        shape.BooleanOperation(BooleanOperationType.BoolSubtract, box);
                    using (Solid3d left = CreateMechanicalCylinder(baseT + 2, radius,
                        new Point3d(cx - spacing / 2, slotY, baseT / 2), Vector3d.XAxis, 0, scale))
                        shape.BooleanOperation(BooleanOperationType.BoolSubtract, left);
                    using (Solid3d right = CreateMechanicalCylinder(baseT + 2, radius,
                        new Point3d(cx + spacing / 2, slotY, baseT / 2), Vector3d.XAxis, 0, scale))
                        shape.BooleanOperation(BooleanOperationType.BoolSubtract, right);
                }
                return shape;
            }
            catch { shape.Dispose(); throw; }
        }

        if (drawingId == "MCH-002")
        {
            double total = PositiveSpecNumber(geometry, "overall_length");
            JsonElement segments = geometry.GetProperty("segments_from_left");
            if (segments.ValueKind != JsonValueKind.Array || segments.GetArrayLength() != 4)
                throw new InvalidDataException("The controlled shaft requires exactly four axial segments.");
            double cursor = 0;
            double maxDiameter = 0;
            double keyStart = 0, keyLengthBody = 0, keyBodyDiameter = 0;
            Solid3d? shape = null;
            try
            {
                foreach (JsonElement segment in segments.EnumerateArray())
                {
                    double length = PositiveSpecNumber(segment, "length");
                    double diameter = PositiveSpecNumber(segment, "diameter");
                    using (Solid3d cylinder = CreateMechanicalCylinder(length, diameter / 2,
                        new Point3d(cursor + length / 2, 0, 0), Vector3d.YAxis, Math.PI / 2, scale))
                    {
                        if (shape is null) shape = (Solid3d)cylinder.Clone();
                        else shape.BooleanOperation(BooleanOperationType.BoolUnite, cylinder);
                    }
                    if (ReadString(segment, "feature") == "central_body_with_keyway")
                    {
                        keyStart = cursor; keyLengthBody = length; keyBodyDiameter = diameter;
                    }
                    cursor += length;
                    maxDiameter = Math.Max(maxDiameter, diameter);
                }
                if (Math.Abs(cursor - total) > 1e-6 || keyLengthBody <= 0 || shape is null)
                    throw new InvalidDataException("Shaft segments must sum to overall_length and identify the keyway body.");

                JsonElement keyway = geometry.GetProperty("keyway");
                double keyWidth = PositiveSpecNumber(keyway, "width");
                double keyLength = PositiveSpecNumber(keyway, "length");
                double keyDepth = PositiveSpecNumber(keyway, "depth");
                if (keyLength > keyLengthBody || keyWidth >= keyBodyDiameter || keyDepth >= keyBodyDiameter / 2)
                    throw new InvalidDataException("The specified keyway does not fit the central shaft body.");
                double keyX = keyStart + (keyLengthBody - keyLength) / 2;
                double keyCenterZ = keyBodyDiameter / 2 - keyDepth / 2 + 0.05;
                double shaftVolume = segments.EnumerateArray().Sum(segment =>
                    Math.PI * Math.Pow(PositiveSpecNumber(segment, "diameter") / 2, 2) *
                    PositiveSpecNumber(segment, "length"));
                double keyHalfWidth = keyWidth / 2;
                double keyRadius = keyBodyDiameter / 2;
                double keyRemovedVolume = keyLength * (
                    keyHalfWidth * Math.Sqrt(keyRadius * keyRadius - keyHalfWidth * keyHalfWidth)
                    + keyRadius * keyRadius * Math.Asin(keyHalfWidth / keyRadius)
                    - keyWidth * (keyRadius - keyDepth));
                expectedVolumeMm3 = shaftVolume - keyRemovedVolume;
                using (Solid3d cutter = CreateMechanicalBox(keyLength, keyWidth, keyDepth + 0.1,
                    keyX + keyLength / 2, 0, keyCenterZ, scale))
                    shape.BooleanOperation(BooleanOperationType.BoolSubtract, cutter);

                if (geometry.TryGetProperty("thread", out JsonElement thread) &&
                    thread.ValueKind == JsonValueKind.Object && thread.TryGetProperty("designation", out JsonElement designation))
                    threadNote = designation.GetString();
                expectedExtents = new[] { total, maxDiameter, maxDiameter };
                label = "MCH-002 stepped shaft with keyway";
                return shape;
            }
            catch { shape?.Dispose(); throw; }
        }

        throw new InvalidDataException("Unsupported controlled mechanical drawing_id. Supported seeds are MCH-001 and MCH-002.");
    }

    private static string CreateStair(Document document, string requestId, string operationId, JsonElement arguments)
    {
        if (ReadString(arguments, "units") != "mm" || ReadString(arguments, "coordinate_system") != "world")
            throw new InvalidDataException("AutoCAD native 3D stair coordinates must use millimetres in the world coordinate system.");
        string shape = ReadString(arguments, "shape");
        if (shape is not ("straight" or "dog_leg"))
            throw new InvalidDataException("AutoCAD 3D stair shape must be straight or dog_leg.");
        Point3d origin = ReadPoint(arguments.GetProperty("origin_mm"), UnitScaleToDrawing(document.Database, "mm"));
        double scale = UnitScaleToDrawing(document.Database, "mm");
        double totalRiseMm = PositiveSpecNumber(arguments, "total_rise_mm");
        double treadDepthMm = PositiveSpecNumber(arguments, "tread_depth_mm");
        double stairWidthMm = PositiveSpecNumber(arguments, "stair_width_mm");
        double landingDepthMm = PositiveSpecNumber(arguments, "landing_depth_mm");
        double treadThicknessMm = PositiveSpecNumber(arguments, "tread_thickness_mm");
        double interFlightGapMm = arguments.TryGetProperty("inter_flight_gap_mm", out JsonElement gapNode)
            ? ReadSpecNumber(arguments, "inter_flight_gap_mm") : 0;
        if (interFlightGapMm < 0 || interFlightGapMm > 1000)
            throw new InvalidDataException("The AutoCAD dog-leg inter-flight gap must be between 0 and 1000 mm.");
        int riserCount = arguments.GetProperty("riser_count").GetInt32();
        if (riserCount < 2 || riserCount > 80)
            throw new InvalidDataException("AutoCAD stair riser_count must be between 2 and 80.");
        int rotationDegrees = arguments.GetProperty("rotation_degrees").GetInt32();
        if (rotationDegrees is not (0 or 90 or 180 or 270))
            throw new InvalidDataException("AutoCAD stair rotation_degrees must be 0, 90, 180 or 270.");
        if (landingDepthMm < stairWidthMm)
            throw new InvalidDataException("Stair landing depth must not be smaller than the stair width.");
        if (shape == "dog_leg" && (riserCount < 4 || riserCount % 2 != 0))
            throw new InvalidDataException("A dog-leg AutoCAD stair requires an even riser count of at least four.");

        double riserHeightMm = totalRiseMm / riserCount;
        if (riserHeightMm < 100 || riserHeightMm > 250)
            throw new InvalidDataException(
                $"The specified total rise produces {riserHeightMm:F1} mm risers. Adjust the confirmed riser count; this geometric check is not a building-code compliance assessment.");
        if (treadThicknessMm >= riserHeightMm)
            throw new InvalidDataException("AutoCAD stair tread thickness must be smaller than the riser height.");

        int halfRisers = riserCount / 2;
        int treadCount = shape == "straight" ? riserCount - 1 : 2 * (halfRisers - 1);
        double flightRunMm = (shape == "straight" ? riserCount - 1 : halfRisers - 1) * treadDepthMm;
        double footprintLengthMm = flightRunMm + landingDepthMm;
        double footprintWidthMm = shape == "straight" ? stairWidthMm : 2 * stairWidthMm + interFlightGapMm;
        if (!IsFinite(footprintLengthMm) || !IsFinite(footprintWidthMm) ||
            footprintLengthMm > 100000 || footprintWidthMm > 100000)
            throw new InvalidDataException("The computed AutoCAD stair footprint exceeds the 100,000 mm safety limit.");

        double rotationRadians = rotationDegrees * Math.PI / 180.0;
        var createdIds = new List<ObjectId>();
        var expectedVolumesMm3 = new List<double>();
        var sourceDescriptions = new List<object>();
        void AddTreadOrLanding(double centerXmm, double centerYmm, double centerZmm,
            double lengthXmm, double lengthYmm, double heightMm, string partName)
        {
            Solid3d solid = new Solid3d();
            bool appended = false;
            try
            {
                solid.CreateBox(lengthXmm * scale, lengthYmm * scale, heightMm * scale);
                solid.TransformBy(Matrix3d.Displacement(new Vector3d(
                    centerXmm * scale, centerYmm * scale, centerZmm * scale)));
                if (Math.Abs(rotationRadians) > 1e-12)
                    solid.TransformBy(Matrix3d.Rotation(rotationRadians, Vector3d.ZAxis, Point3d.Origin));
                solid.TransformBy(Matrix3d.Displacement(new Vector3d(origin.X, origin.Y, origin.Z)));
                double expectedVolume = lengthXmm * lengthYmm * heightMm;
                double actualVolume = solid.MassProperties.Volume / Math.Pow(scale, 3);
                if (!IsFinite(actualVolume) || Math.Abs(actualVolume - expectedVolume) >
                    Math.Max(0.01, expectedVolume * 1e-5))
                    throw new InvalidOperationException("AutoCAD in-memory stair component failed its analytic volume check: " + partName);
                Extents3d extents = solid.GeometricExtents;
                if (!IsFinite(extents.MinPoint.X) || !IsFinite(extents.MinPoint.Y) ||
                    !IsFinite(extents.MinPoint.Z) || !IsFinite(extents.MaxPoint.X) ||
                    !IsFinite(extents.MaxPoint.Y) || !IsFinite(extents.MaxPoint.Z))
                    throw new InvalidOperationException("AutoCAD stair component returned non-finite extents: " + partName);
                ObjectId id = AppendNativeEntity(document, solid, "NEXTAI-3D-STAIR");
                appended = true;
                createdIds.Add(id);
                expectedVolumesMm3.Add(expectedVolume);
                sourceDescriptions.Add(new { part = partName, expected_volume_mm3 = expectedVolume });
            }
            catch
            {
                if (!appended) solid.Dispose();
                throw;
            }
        }

        try
        {
            if (shape == "straight")
            {
                for (int index = 0; index < riserCount - 1; index++)
                {
                    double top = (index + 1) * riserHeightMm;
                    AddTreadOrLanding(
                        index * treadDepthMm + treadDepthMm / 2.0,
                        stairWidthMm / 2.0,
                        top - treadThicknessMm / 2.0,
                        treadDepthMm, stairWidthMm, treadThicknessMm,
                        "straight_tread_" + (index + 1).ToString(CultureInfo.InvariantCulture));
                }
                AddTreadOrLanding(
                    flightRunMm + landingDepthMm / 2.0,
                    stairWidthMm / 2.0,
                    totalRiseMm - treadThicknessMm / 2.0,
                    landingDepthMm, stairWidthMm, treadThicknessMm, "top_landing");
            }
            else
            {
                for (int index = 0; index < halfRisers - 1; index++)
                {
                    double top = (index + 1) * riserHeightMm;
                    AddTreadOrLanding(
                        index * treadDepthMm + treadDepthMm / 2.0,
                        stairWidthMm / 2.0,
                        top - treadThicknessMm / 2.0,
                        treadDepthMm, stairWidthMm, treadThicknessMm,
                        "lower_flight_tread_" + (index + 1).ToString(CultureInfo.InvariantCulture));
                }
                double midRise = halfRisers * riserHeightMm;
                AddTreadOrLanding(
                    flightRunMm + landingDepthMm / 2.0,
                    footprintWidthMm / 2.0,
                    midRise - treadThicknessMm / 2.0,
                    landingDepthMm, footprintWidthMm, treadThicknessMm, "half_turn_landing");
                for (int index = 0; index < halfRisers - 1; index++)
                {
                    int step = halfRisers + index + 1;
                    double top = step * riserHeightMm;
                    double centerX = flightRunMm + landingDepthMm -
                        (index + 1) * treadDepthMm + treadDepthMm / 2.0;
                    AddTreadOrLanding(
                        centerX,
                        stairWidthMm + interFlightGapMm + stairWidthMm / 2.0,
                        top - treadThicknessMm / 2.0,
                        treadDepthMm, stairWidthMm, treadThicknessMm,
                        "upper_flight_tread_" + (index + 1).ToString(CultureInfo.InvariantCulture));
                }
                AddTreadOrLanding(
                    landingDepthMm / 2.0,
                    stairWidthMm + interFlightGapMm + stairWidthMm / 2.0,
                    totalRiseMm - treadThicknessMm / 2.0,
                    landingDepthMm, stairWidthMm, treadThicknessMm, "top_landing");
            }

            if (createdIds.Count != treadCount + (shape == "straight" ? 1 : 2))
                throw new InvalidOperationException("AutoCAD stair generator did not create its complete planned tread/landing count.");

            var persistedHandles = new List<string>();
            var actualVolumes = new List<double>();
            var actualExtents = new List<double[]>();
            using (Transaction verify = document.Database.TransactionManager.StartTransaction())
            {
                for (int index = 0; index < createdIds.Count; index++)
                {
                    if (verify.GetObject(createdIds[index], OpenMode.ForRead, false) is not Solid3d persisted)
                        throw new InvalidOperationException("AutoCAD stair component failed native 3DSOLID read-back.");
                    double actual = persisted.MassProperties.Volume / Math.Pow(scale, 3);
                    if (!IsFinite(actual) || Math.Abs(actual - expectedVolumesMm3[index]) >
                        Math.Max(0.01, expectedVolumesMm3[index] * 1e-5))
                        throw new InvalidOperationException("Persisted AutoCAD stair component volume differs from its analytic box dimensions.");
                    Extents3d bounds = persisted.GeometricExtents;
                    double factor = 1.0 / scale;
                    actualExtents.Add(new[]
                    {
                        (bounds.MaxPoint.X - bounds.MinPoint.X) * factor,
                        (bounds.MaxPoint.Y - bounds.MinPoint.Y) * factor,
                        (bounds.MaxPoint.Z - bounds.MinPoint.Z) * factor
                    });
                    actualVolumes.Add(actual);
                    persistedHandles.Add(persisted.Handle.ToString());
                }
                verify.Commit();
            }

            if (actualExtents.SelectMany(bounds => bounds).Any(value => !IsFinite(value) || value <= 0))
                throw new InvalidOperationException("AutoCAD stair contains a persisted component with invalid geometric extents.");

            return JsonSerializer.Serialize(new
            {
                request_id = requestId, operation_id = operationId, host_id = "autocad",
                host_version = HostInfo.Version(), document_id = document.Name,
                tool_id = "autocad.create_stair", status = "succeeded", verified = true,
                native_operation = "AutoCAD native 3DSOLID treads and landing components created in DWG ModelSpace",
                native_object_ids = persistedHandles,
                geometry = new
                {
                    shape, units = "mm", rotation_degrees = rotationDegrees,
                    origin_mm = new { x = ReadPoint(arguments.GetProperty("origin_mm"), 1.0).X,
                        y = ReadPoint(arguments.GetProperty("origin_mm"), 1.0).Y,
                        z = ReadPoint(arguments.GetProperty("origin_mm"), 1.0).Z },
                    riser_count = riserCount, riser_height_mm = riserHeightMm,
                    tread_count = treadCount, landing_count = shape == "straight" ? 1 : 2,
                    tread_depth_mm = treadDepthMm, stair_width_mm = stairWidthMm,
                    tread_thickness_mm = treadThicknessMm, landing_depth_mm = landingDepthMm,
                    inter_flight_gap_mm = shape == "dog_leg" ? interFlightGapMm : 0,
                    footprint_mm = new { length_x = footprintLengthMm, width_y = footprintWidthMm },
                    component_volume_mm3 = actualVolumes
                },
                components = sourceDescriptions,
                verification = new
                {
                    native_component_count = persistedHandles.Count,
                    all_components_are_native_3dsolids = true,
                    persisted_component_volume_matches_analytic = true,
                    positive_component_extents = true
                },
                limitations = new[]
                {
                    "This creates separate native 3DSOLID tread and landing components, not a parametric AutoCAD stair object or a monolithic stair solid.",
                    "Stair geometry and riser range are checked; structural design, handrails, nosings, headroom, accessibility and building-code compliance are not certified.",
                    "The stair has not been saved, closed and reopened in this action."
                },
                saved = false, save_reopen = "not_performed"
            });
        }
        catch
        {
            // A failed multi-object stair build is rolled back so no partial unreceipted staircase remains.
            try
            {
                using (document.LockDocument())
                using (Transaction cleanup = document.Database.TransactionManager.StartTransaction())
                {
                    foreach (ObjectId id in createdIds)
                    {
                        if (cleanup.GetObject(id, OpenMode.ForWrite, false) is Entity entity && !entity.IsErased)
                            entity.Erase();
                    }
                    cleanup.Commit();
                }
            }
            catch { }
            throw;
        }
    }

    private static string ApplySolidFeature(Document document, string requestId, string operationId, JsonElement arguments)
    {
        string operation = ReadString(arguments, "operation");
        if (ReadString(arguments, "units") != "mm" || ReadString(arguments, "coordinate_system") != "world")
            throw new InvalidDataException("AutoCAD solid features require millimetres in the world coordinate system.");
        if (operation is not ("boolean_union" or "boolean_subtract" or "boolean_intersect"))
            throw new InvalidDataException("Unsupported AutoCAD native solid feature operation: " + operation);
        if (!arguments.TryGetProperty("input_object_handles", out JsonElement rawHandles) ||
            rawHandles.ValueKind != JsonValueKind.Array || rawHandles.GetArrayLength() < 2 ||
            rawHandles.GetArrayLength() > 16)
            throw new InvalidDataException("A solid feature requires 2 to 16 existing native 3DSOLID handles.");
        if (operation != "boolean_union" && rawHandles.GetArrayLength() != 2)
            throw new InvalidDataException(operation + " currently requires exactly two input 3DSOLID handles.");

        string[] handles = rawHandles.EnumerateArray().Select(item => item.GetString() ?? "").ToArray();
        if (handles.Any(handle => string.IsNullOrEmpty(handle) || !handle.All(Uri.IsHexDigit)) ||
            handles.Distinct(StringComparer.OrdinalIgnoreCase).Count() != handles.Length)
            throw new InvalidDataException("Solid feature input handles must be unique hexadecimal AutoCAD handles.");

        var objectIds = handles.Select(handle =>
        {
            if (!long.TryParse(handle, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out long rawHandle))
                throw new InvalidDataException("Invalid AutoCAD native object handle: " + handle);
            return document.Database.GetObjectId(false, new Handle(rawHandle), 0);
        }).ToArray();

        var clones = new List<Solid3d>();
        Solid3d? result = null;
        ObjectId newId = ObjectId.Null;
        bool appended = false;
        try
        {
            using (Transaction read = document.Database.TransactionManager.StartTransaction())
            {
                foreach (ObjectId objectId in objectIds)
                {
                    if (read.GetObject(objectId, OpenMode.ForRead, false) is not Solid3d source)
                        throw new InvalidOperationException("The selected AutoCAD input is not a native 3DSOLID: " + objectId.Handle);
                    Solid3d? clone = source.Clone() as Solid3d;
                    if (clone is null)
                        throw new InvalidOperationException("AutoCAD could not clone native 3DSOLID " + objectId.Handle + ".");
                    clones.Add(clone);
                }
                read.Commit();
            }

            result = clones[0];
            for (int index = 1; index < clones.Count; index++)
            {
                Solid3d operand = clones[index];
                BooleanOperationType operationType = operation switch
                {
                    "boolean_union" => BooleanOperationType.BoolUnite,
                    "boolean_subtract" => BooleanOperationType.BoolSubtract,
                    "boolean_intersect" => BooleanOperationType.BoolIntersect,
                    _ => throw new InvalidDataException("Unsupported solid feature operation.")
                };
                result.BooleanOperation(operationType, operand);
                // BooleanOperation consumes the operand's ShapeManager on success.
                operand.Dispose();
                clones[index] = null!;
            }

            double measuredSourceVolume = result.MassProperties.Volume;
            if (measuredSourceVolume <= 0 || !IsFinite(measuredSourceVolume))
                throw new InvalidOperationException("AutoCAD Boolean feature returned an empty or invalid solid.");
            double sourceVolume = measuredSourceVolume;
            Extents3d sourceExtents = result.GeometricExtents;
            double unitToMm = 1.0 / UnitScaleToDrawing(document.Database, "mm");
            double[] sourceBounds =
            {
                (sourceExtents.MaxPoint.X - sourceExtents.MinPoint.X) * unitToMm,
                (sourceExtents.MaxPoint.Y - sourceExtents.MinPoint.Y) * unitToMm,
                (sourceExtents.MaxPoint.Z - sourceExtents.MinPoint.Z) * unitToMm
            };
            if (sourceBounds.Any(value => !IsFinite(value) || value <= 0))
                throw new InvalidOperationException("AutoCAD Boolean feature produced non-positive geometric extents.");

            newId = AppendNativeEntity(document, result, "NEXTAI-3D-FEATURE");
            appended = true;
            double persistedVolume;
            double[] persistedBounds;
            using (Transaction verify = document.Database.TransactionManager.StartTransaction())
            {
                if (verify.GetObject(newId, OpenMode.ForRead, false) is not Solid3d persisted)
                    throw new InvalidOperationException("AutoCAD could not read back the committed Boolean 3DSOLID.");
                persistedVolume = persisted.MassProperties.Volume;
                Extents3d extents = persisted.GeometricExtents;
                persistedBounds = new[]
                {
                    (extents.MaxPoint.X - extents.MinPoint.X) * unitToMm,
                    (extents.MaxPoint.Y - extents.MinPoint.Y) * unitToMm,
                    (extents.MaxPoint.Z - extents.MinPoint.Z) * unitToMm
                };
                verify.Commit();
            }
            if (!IsFinite(persistedVolume) || persistedVolume <= 0 ||
                Math.Abs(persistedVolume - sourceVolume) > Math.Max(1e-8, sourceVolume * 1e-5) ||
                persistedBounds.Any(value => !IsFinite(value) || value <= 0))
                throw new InvalidOperationException("Persisted AutoCAD Boolean solid did not match its measured in-memory geometry.");

            return JsonSerializer.Serialize(new
            {
                request_id = requestId, operation_id = operationId, host_id = "autocad",
                host_version = HostInfo.Version(), document_id = document.Name,
                tool_id = "autocad.apply_solid_feature", status = "succeeded", verified = true,
                native_operation = "AutoCAD Solid3d.BooleanOperation " + operation + " on cloned native 3DSOLIDs",
                native_object_ids = new[] { newId.Handle.ToString() },
                source_native_object_ids = handles,
                geometry = new
                {
                    operation, units = "mm",
                    bounding_box_mm = new { x = persistedBounds[0], y = persistedBounds[1], z = persistedBounds[2] },
                    volume_mm3 = persistedVolume / Math.Pow(UnitScaleToDrawing(document.Database, "mm"), 3),
                    input_count = handles.Length
                },
                verification = new
                {
                    input_solids_cloned = true,
                    original_input_objects_preserved = true,
                    native_solid_read_back = true,
                    persisted_volume_matches_memory = true,
                    persisted_extents_positive = true
                },
                saved = false, save_reopen = "not_performed"
            });
        }
        catch
        {
            if (appended)
            {
                try
                {
                    using (document.LockDocument())
                    using (Transaction cleanup = document.Database.TransactionManager.StartTransaction())
                    {
                        if (cleanup.GetObject(newId, OpenMode.ForWrite, false) is Entity entity && !entity.IsErased)
                            entity.Erase();
                        cleanup.Commit();
                    }
                }
                catch { }
            }
            throw;
        }
        finally
        {
            foreach (Solid3d? clone in clones)
            {
                if (clone is null || ReferenceEquals(clone, result)) continue;
                try { clone.Dispose(); } catch { }
            }
            if (result is not null && !appended)
            {
                try { result.Dispose(); } catch { }
            }
        }
    }

    private static double ReadFinite(JsonElement arguments, string name, double minimum, double maximum)
    {
        if (!arguments.TryGetProperty(name, out JsonElement node) || node.ValueKind != JsonValueKind.Number ||
            !node.TryGetDouble(out double value) || !IsFinite(value) || value < minimum || value > maximum)
            throw new InvalidDataException($"{name} must be finite and between {minimum} and {maximum}.");
        return value;
    }

    private static string InspectMepRiserClearance(
        Document document, string requestId, string operationId, JsonElement arguments)
    {
        if (ReadString(arguments, "units") != "mm" || ReadString(arguments, "coordinate_system") != "world")
            throw new InvalidDataException("AutoCAD MEP clearance inspection requires millimetres in world coordinates.");
        string routeId = ReadString(arguments, "route_id");
        if (string.IsNullOrWhiteSpace(routeId) || routeId.Length > 120)
            throw new InvalidDataException("AutoCAD MEP clearance inspection requires a stable route_id.");
        double scale = UnitScaleToDrawing(document.Database, "mm");
        if (!IsFinite(scale) || scale <= 0)
            throw new InvalidOperationException("The active AutoCAD drawing has no valid millimetre conversion.");
        Point3d start = ReadPoint(arguments.GetProperty("start_mm"), scale);
        Point3d end = ReadPoint(arguments.GetProperty("end_mm"), scale);
        double startX = arguments.GetProperty("start_mm")[0].GetDouble();
        double startY = arguments.GetProperty("start_mm")[1].GetDouble();
        double startZ = arguments.GetProperty("start_mm")[2].GetDouble();
        double endX = arguments.GetProperty("end_mm")[0].GetDouble();
        double endY = arguments.GetProperty("end_mm")[1].GetDouble();
        double endZ = arguments.GetProperty("end_mm")[2].GetDouble();
        if (Math.Abs(startX - endX) > 0.1 || Math.Abs(startY - endY) > 0.1 || endZ <= startZ + 0.1)
            throw new InvalidDataException("AutoCAD route clearance requires ascending, vertically aligned risers.");

        double widthMm = ReadFinite(arguments, "profile_width_mm", 0.001, 10000);
        double depthMm = ReadFinite(arguments, "profile_depth_mm", 0.001, 10000);
        double clearanceMm = ReadFinite(arguments, "additional_clearance_mm", 0, 500);
        if (!arguments.TryGetProperty("allowed_endpoint_handles", out JsonElement rawAllowed) ||
            rawAllowed.ValueKind != JsonValueKind.Array || rawAllowed.GetArrayLength() > 2)
            throw new InvalidDataException("AutoCAD MEP clearance requires zero to two exact endpoint handles.");
        var allowedHandles = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (JsonElement raw in rawAllowed.EnumerateArray())
        {
            string handle = raw.GetString() ?? string.Empty;
            if (string.IsNullOrWhiteSpace(handle) || handle.Any(character => !Uri.IsHexDigit(character)) ||
                !allowedHandles.Add(handle))
                throw new InvalidDataException("AutoCAD endpoint handles must be unique hexadecimal entity handles.");
        }

        double halfWidth = scale * (widthMm / 2.0 + clearanceMm);
        double halfDepth = scale * (depthMm / 2.0 + clearanceMm);
        using Solid3d envelope = new Solid3d();
        envelope.CreateBox(2.0 * halfWidth, 2.0 * halfDepth, (endZ - startZ) * scale);
        envelope.TransformBy(Matrix3d.Displacement(
            new Point3d(start.X - halfWidth, start.Y - halfDepth, start.Z) - Point3d.Origin));
        Extents3d envelopeBounds = envelope.GeometricExtents;

        const int scanLimit = 10000;
        const double boundsTolerance = 1e-8;
        var obstructions = new List<object>();
        var inspectionErrors = new List<object>();
        var unresolvedBlocks = new List<object>();
        int solidCount = 0;
        int inspectedEntityCount = 0;
        bool truncated = false;
        using (Transaction transaction = document.Database.TransactionManager.StartTransaction())
        {
            BlockTable table = (BlockTable)transaction.GetObject(document.Database.BlockTableId, OpenMode.ForRead);
            BlockTableRecord modelSpace = (BlockTableRecord)transaction.GetObject(
                table[BlockTableRecord.ModelSpace], OpenMode.ForRead);
            foreach (ObjectId id in modelSpace)
            {
                if (++inspectedEntityCount > scanLimit) { truncated = true; break; }
                Entity? entity;
                try { entity = transaction.GetObject(id, OpenMode.ForRead, false) as Entity; }
                catch (Exception exception)
                {
                    inspectionErrors.Add(new { handle = id.Handle.ToString(), error = exception.Message });
                    continue;
                }
                if (entity is null) continue;
                string handleText = entity.Handle.ToString();
                if (allowedHandles.Contains(handleText)) continue;
                Extents3d bounds;
                try { bounds = entity.GeometricExtents; }
                catch (Exception exception)
                {
                    inspectionErrors.Add(new { handle = handleText, class_name = entity.GetType().Name,
                        error = "Native entity extents unavailable: " + exception.Message });
                    continue;
                }
                bool overlap =
                    bounds.MinPoint.X <= envelopeBounds.MaxPoint.X + boundsTolerance &&
                    bounds.MaxPoint.X >= envelopeBounds.MinPoint.X - boundsTolerance &&
                    bounds.MinPoint.Y <= envelopeBounds.MaxPoint.Y + boundsTolerance &&
                    bounds.MaxPoint.Y >= envelopeBounds.MinPoint.Y - boundsTolerance &&
                    bounds.MinPoint.Z <= envelopeBounds.MaxPoint.Z + boundsTolerance &&
                    bounds.MaxPoint.Z >= envelopeBounds.MinPoint.Z - boundsTolerance;
                if (!overlap) continue;
                if (entity is Solid3d solid)
                {
                    solidCount++;
                    try
                    {
                        if (solid.CheckInterference(envelope))
                            obstructions.Add(new { handle = handleText, layer = entity.Layer,
                                class_name = entity.GetType().Name, interference_detected = true });
                    }
                    catch (Exception exception)
                    {
                        inspectionErrors.Add(new { handle = handleText, layer = entity.Layer,
                            class_name = entity.GetType().Name,
                            error = "Solid3d.CheckInterference failed: " + exception.Message });
                    }
                }
                else if (entity is BlockReference)
                {
                    unresolvedBlocks.Add(new { handle = handleText, layer = entity.Layer,
                        class_name = entity.GetType().Name,
                        error = "Overlapping BlockReference geometry is not expanded and verified by this inspector." });
                }
                else if (bounds.MaxPoint.Z - bounds.MinPoint.Z > boundsTolerance)
                {
                    inspectionErrors.Add(new { handle = handleText, layer = entity.Layer,
                        class_name = entity.GetType().Name,
                        error = "Potential 3D geometry overlaps the riser envelope but is not a Solid3d." });
                }
            }
            transaction.Commit();
        }

        bool clear = obstructions.Count == 0 && inspectionErrors.Count == 0 &&
            unresolvedBlocks.Count == 0 && !truncated;
        return JsonSerializer.Serialize(new
        {
            schema_version = "nextai.autocad-mep-route-clearance.v1",
            request_id = requestId, operation_id = operationId,
            host_id = "autocad", host_version = HostInfo.Version(), document_id = document.Name,
            tool_id = "autocad.inspect_mep_riser_clearance",
            read_only = true, status = clear ? "clear" : "obstructed_or_incomplete", verified = clear,
            inspection_method = "AutoCAD Solid3d.CheckInterference against a conservative vertical route envelope",
            route_id = routeId, start_mm = new[] { startX, startY, startZ }, end_mm = new[] { endX, endY, endZ },
            profile_width_mm = widthMm, profile_depth_mm = depthMm, additional_clearance_mm = clearanceMm,
            allowed_endpoint_handles = allowedHandles.ToArray(), allowed_endpoint_object_names = Array.Empty<string>(),
            obstruction_count = obstructions.Count, obstructions,
            inspection_error_count = inspectionErrors.Count + unresolvedBlocks.Count,
            inspection_errors = inspectionErrors,
            unresolved_block_reference_count = unresolvedBlocks.Count,
            linked_object_count = unresolvedBlocks.Count,
            solid_count_inspected = solidCount, entity_inventory_count = inspectedEntityCount,
            scan_limit = scanLimit, object_inventory_truncated = truncated,
            full_building_clash_detection_performed = false,
            limitations = new[] {
                "Only model-space native 3DSOLID entities are interference-tested. Overlapping block references and other 3D entities fail closed.",
                "Nested block contents, Xrefs, surfaces, meshes, paper space and linked BIM geometry are not fully inspected.",
                "This is one vertical-riser envelope check, not full-building coordination, MEP sizing or code compliance."
            },
            saved = false, save_reopen = "not_performed"
        });
    }

    private static string CreateMepRiserSolid(Document document, string requestId, string operationId, JsonElement arguments)
    {
        if (ReadString(arguments, "units") != "mm" || ReadString(arguments, "coordinate_system") != "world")
            throw new InvalidDataException("AutoCAD native MEP riser solids require millimetres in world coordinates.");
        string routeKind = ReadString(arguments, "route_kind");
        if (routeKind is not ("pipe" or "duct" or "conduit"))
            throw new InvalidDataException("AutoCAD MEP riser solid supports pipe, duct or conduit geometry only.");
        double scale = UnitScaleToDrawing(document.Database, "mm");
        if (!IsFinite(scale) || scale <= 0)
            throw new InvalidOperationException("The active AutoCAD drawing has no valid millimetre conversion.");

        Point3d start = ReadPoint(arguments.GetProperty("start_mm"), scale);
        Point3d end = ReadPoint(arguments.GetProperty("end_mm"), scale);
        double startX = arguments.GetProperty("start_mm")[0].GetDouble();
        double startY = arguments.GetProperty("start_mm")[1].GetDouble();
        double endX = arguments.GetProperty("end_mm")[0].GetDouble();
        double endY = arguments.GetProperty("end_mm")[1].GetDouble();
        double heightMm = arguments.GetProperty("end_mm")[2].GetDouble() -
            arguments.GetProperty("start_mm")[2].GetDouble();
        if (!IsFinite(heightMm) || heightMm <= 10 ||
            Math.Abs(startX - endX) > 0.1 || Math.Abs(startY - endY) > 0.1)
            throw new InvalidDataException("AutoCAD MEP riser solids currently require an ascending vertical route longer than 10 mm.");

        double wall = PositiveSpecNumber(arguments, "wall_thickness_mm");
        if (wall < 0.5 || wall > 100)
            throw new InvalidDataException("AutoCAD MEP riser wall thickness must be between 0.5 and 100 mm.");
        double expectedVolumeMm3;
        double outerWidthMm;
        double outerDepthMm;
        double innerWidthMm;
        double innerDepthMm;
        if (routeKind is "pipe" or "conduit")
        {
            double outerDiameter = PositiveSpecNumber(arguments, "outer_diameter_mm");
            if (outerDiameter < 10 || outerDiameter > 2000)
                throw new InvalidDataException("AutoCAD pipe/conduit outer diameter must be between 10 and 2000 mm.");
            double innerDiameter = outerDiameter - 2 * wall;
            if (innerDiameter <= 0)
                throw new InvalidDataException("AutoCAD pipe/conduit wall thickness leaves no positive internal diameter.");
            outerWidthMm = outerDepthMm = outerDiameter;
            innerWidthMm = innerDepthMm = innerDiameter;
            expectedVolumeMm3 = Math.PI * (outerDiameter * outerDiameter - innerDiameter * innerDiameter) *
                heightMm / 4.0;
        }
        else
        {
            outerWidthMm = PositiveSpecNumber(arguments, "duct_width_mm");
            outerDepthMm = PositiveSpecNumber(arguments, "duct_height_mm");
            if (outerWidthMm < 50 || outerWidthMm > 5000 ||
                outerDepthMm < 50 || outerDepthMm > 5000)
                throw new InvalidDataException("AutoCAD duct width and height must each be between 50 and 5000 mm.");
            innerWidthMm = outerWidthMm - 2 * wall;
            innerDepthMm = outerDepthMm - 2 * wall;
            if (innerWidthMm <= 0 || innerDepthMm <= 0)
                throw new InvalidDataException("AutoCAD duct wall thickness leaves no positive internal opening.");
            expectedVolumeMm3 = (outerWidthMm * outerDepthMm - innerWidthMm * innerDepthMm) * heightMm;
        }

        const double throughExtensionMm = 2.0;
        Point3d centre = start + Vector3d.ZAxis * (heightMm * scale / 2.0);
        Solid3d outer = new Solid3d();
        using Solid3d inner = new Solid3d();
        bool appended = false;
        try
        {
            if (routeKind is "pipe" or "conduit")
            {
                outer.CreateFrustum(heightMm * scale,
                    outerWidthMm * scale / 2.0, outerWidthMm * scale / 2.0, outerWidthMm * scale / 2.0);
                inner.CreateFrustum((heightMm + 2 * throughExtensionMm) * scale,
                    innerWidthMm * scale / 2.0, innerWidthMm * scale / 2.0, innerWidthMm * scale / 2.0);
                OrientSolidAlongAxis(outer, Vector3d.ZAxis);
                OrientSolidAlongAxis(inner, Vector3d.ZAxis);
            }
            else
            {
                outer.CreateBox(outerWidthMm * scale, outerDepthMm * scale, heightMm * scale);
                inner.CreateBox(innerWidthMm * scale, innerDepthMm * scale,
                    (heightMm + 2 * throughExtensionMm) * scale);
                Point3d outerBase = new(
                    start.X - outerWidthMm * scale / 2.0,
                    start.Y - outerDepthMm * scale / 2.0,
                    start.Z);
                Point3d innerBase = new(
                    start.X - innerWidthMm * scale / 2.0,
                    start.Y - innerDepthMm * scale / 2.0,
                    start.Z - throughExtensionMm * scale);
                outer.TransformBy(Matrix3d.Displacement(outerBase - Point3d.Origin));
                inner.TransformBy(Matrix3d.Displacement(innerBase - Point3d.Origin));
            }
            if (routeKind is "pipe" or "conduit")
            {
                outer.TransformBy(Matrix3d.Displacement(centre - Point3d.Origin));
                inner.TransformBy(Matrix3d.Displacement(centre - Point3d.Origin));
            }
            outer.BooleanOperation(BooleanOperationType.BoolSubtract, inner);
            double inMemoryVolumeMm3 = outer.MassProperties.Volume / Math.Pow(scale, 3);
            if (!IsFinite(inMemoryVolumeMm3) ||
                Math.Abs(inMemoryVolumeMm3 - expectedVolumeMm3) > Math.Max(0.01, expectedVolumeMm3 * 1e-5))
                throw new InvalidOperationException("AutoCAD hollow MEP riser in-memory volume failed its analytic check.");

            Extents3d inMemoryExtents = outer.GeometricExtents;
            if (inMemoryExtents.MaxPoint.Z <= inMemoryExtents.MinPoint.Z)
                throw new InvalidOperationException("AutoCAD hollow MEP riser returned non-positive vertical extents.");

            ObjectId id = AppendNativeEntity(document, outer, "NEXTAI-MEP-RISER");
            appended = true;
            try
            {
                double persistedVolumeMm3;
                Extents3d persistedExtents;
                using (Transaction verify = document.Database.TransactionManager.StartTransaction())
                {
                    if (verify.GetObject(id, OpenMode.ForRead, false) is not Solid3d persisted)
                        throw new InvalidOperationException("AutoCAD could not read back the hollow MEP riser 3DSOLID.");
                    persistedVolumeMm3 = persisted.MassProperties.Volume / Math.Pow(scale, 3);
                    persistedExtents = persisted.GeometricExtents;
                    verify.Commit();
                }
                if (!IsFinite(persistedVolumeMm3) ||
                    Math.Abs(persistedVolumeMm3 - expectedVolumeMm3) > Math.Max(0.01, expectedVolumeMm3 * 1e-5))
                    throw new InvalidOperationException("Persisted AutoCAD hollow MEP riser volume failed its analytic check.");
                double[] boundsMm = {
                    (persistedExtents.MaxPoint.X - persistedExtents.MinPoint.X) / scale,
                    (persistedExtents.MaxPoint.Y - persistedExtents.MinPoint.Y) / scale,
                    (persistedExtents.MaxPoint.Z - persistedExtents.MinPoint.Z) / scale
                };
                if (boundsMm.Any(value => !IsFinite(value) || value <= 0))
                    throw new InvalidOperationException("Persisted AutoCAD hollow MEP riser has invalid bounds.");
                return JsonSerializer.Serialize(new
                {
                    request_id = requestId, operation_id = operationId,
                    host_id = "autocad", host_version = HostInfo.Version(),
                    document_id = document.Name, tool_id = "autocad.create_mep_riser_solid",
                    status = "succeeded", verified = true,
                    native_operation = "AutoCAD DatabaseServices.Solid3d outer primitive plus BooleanOperation BoolSubtract inner core",
                    native_object_ids = new[] { id.Handle.ToString() },
                    geometry = new {
                        route_kind = routeKind, units = "mm",
                        start_mm = new[] { startX, startY, start.Z / scale },
                        end_mm = new[] { endX, endY, end.Z / scale },
                        outer_profile_mm = new[] { outerWidthMm, outerDepthMm },
                        inner_profile_mm = new[] { innerWidthMm, innerDepthMm },
                        wall_thickness_mm = wall, volume_mm3 = persistedVolumeMm3,
                        bounding_box_mm = new { x = boundsMm[0], y = boundsMm[1], z = boundsMm[2] }
                    },
                    verification = new {
                        native_solid_read_back = true, hollow_profile_boolean_verified = true,
                        analytic_volume_match = true, persisted_positive_extents = true
                    },
                    network_connectivity_verified = false,
                    clash_detection_verified = false,
                    limitations = new[] {
                        "This is one editable hollow AutoCAD 3DSOLID, not an AutoCAD MEP system object with native connectors.",
                        "It does not create tees, elbows, branches, cross-host connections, hangers or equipment.",
                        "It does not perform service sizing, cross-discipline clearance, clash detection or code compliance."
                    },
                    saved = false, save_reopen = "not_performed"
                });
            }
            catch
            {
                using Transaction cleanup = document.Database.TransactionManager.StartTransaction();
                DBObject? failed = cleanup.GetObject(id, OpenMode.ForWrite, false);
                failed?.Erase();
                cleanup.Commit();
                throw;
            }
        }
        catch
        {
            throw;
        }
        finally
        {
            if (!appended) outer.Dispose();
        }
    }

    private static string CreatePrimitiveSolid(Document document, string requestId, string operationId, JsonElement arguments)
    {
        if (ReadString(arguments, "units") != "mm" || ReadString(arguments, "coordinate_system") != "world")
            throw new InvalidDataException("Primitive solids require millimetres in the AutoCAD world coordinate system.");
        string primitive = ReadString(arguments, "primitive");
        double scale = UnitScaleToDrawing(document.Database, "mm");
        if (!IsFinite(scale) || scale <= 0)
            throw new InvalidOperationException("The active drawing has no valid millimetre conversion.");

        Solid3d solid = new Solid3d();
        double expectedVolumeMm3;
        string label = ReadString(arguments, "label");
        try
        {
            switch (primitive)
            {
                case "box":
                {
                    Point3d center = ReadPoint(arguments.GetProperty("center_mm"), scale);
                    Point3d size = ReadPoint(arguments.GetProperty("size_mm"), scale);
                    if (size.X <= 0 || size.Y <= 0 || size.Z <= 0)
                        throw new InvalidDataException("Box dimensions must all be positive.");
                    solid.CreateBox(size.X, size.Y, size.Z);
                    solid.TransformBy(Matrix3d.Displacement(center - Point3d.Origin));
                    expectedVolumeMm3 = (size.X / scale) * (size.Y / scale) * (size.Z / scale);
                    break;
                }
                case "cylinder":
                {
                    double radiusMm = PositiveSpecNumber(arguments, "radius_mm");
                    double heightMm = PositiveSpecNumber(arguments, "height_mm");
                    Vector3d axis = ReadPrimitiveAxis(arguments, "axis_mm");
                    Point3d baseCenter = ReadPoint(arguments.GetProperty("base_center_mm"), scale);
                    solid.CreateFrustum(heightMm * scale, radiusMm * scale, radiusMm * scale, radiusMm * scale);
                    OrientSolidAlongAxis(solid, axis);
                    Point3d center = baseCenter + axis * (heightMm * scale / 2.0);
                    solid.TransformBy(Matrix3d.Displacement(center - Point3d.Origin));
                    expectedVolumeMm3 = Math.PI * radiusMm * radiusMm * heightMm;
                    break;
                }
                case "cone":
                {
                    double baseRadiusMm = PositiveSpecNumber(arguments, "base_radius_mm");
                    double topRadiusMm = ReadSpecNumber(arguments, "top_radius_mm");
                    double heightMm = PositiveSpecNumber(arguments, "height_mm");
                    if (topRadiusMm < 0 || topRadiusMm >= baseRadiusMm)
                        throw new InvalidDataException("Cone top radius must be non-negative and smaller than its base radius.");
                    Vector3d axis = ReadPrimitiveAxis(arguments, "axis_mm");
                    Point3d baseCenter = ReadPoint(arguments.GetProperty("base_center_mm"), scale);
                    solid.CreateFrustum(heightMm * scale, baseRadiusMm * scale, baseRadiusMm * scale, topRadiusMm * scale);
                    OrientSolidAlongAxis(solid, axis);
                    Point3d center = baseCenter + axis * (heightMm * scale / 2.0);
                    solid.TransformBy(Matrix3d.Displacement(center - Point3d.Origin));
                    expectedVolumeMm3 = Math.PI * heightMm *
                        (baseRadiusMm * baseRadiusMm + baseRadiusMm * topRadiusMm + topRadiusMm * topRadiusMm) / 3.0;
                    break;
                }
                case "sphere":
                {
                    double radiusMm = PositiveSpecNumber(arguments, "radius_mm");
                    Point3d center = ReadPoint(arguments.GetProperty("center_mm"), scale);
                    solid.CreateSphere(radiusMm * scale);
                    solid.TransformBy(Matrix3d.Displacement(center - Point3d.Origin));
                    expectedVolumeMm3 = 4.0 * Math.PI * Math.Pow(radiusMm, 3) / 3.0;
                    break;
                }
                case "torus":
                {
                    double majorRadiusMm = PositiveSpecNumber(arguments, "major_radius_mm");
                    double minorRadiusMm = PositiveSpecNumber(arguments, "minor_radius_mm");
                    if (minorRadiusMm >= majorRadiusMm)
                        throw new InvalidDataException("A torus tube radius must be smaller than its major radius.");
                    Vector3d axis = ReadPrimitiveAxis(arguments, "axis_mm");
                    Point3d center = ReadPoint(arguments.GetProperty("center_mm"), scale);
                    solid.CreateTorus(majorRadiusMm * scale, minorRadiusMm * scale);
                    OrientSolidAlongAxis(solid, axis);
                    solid.TransformBy(Matrix3d.Displacement(center - Point3d.Origin));
                    expectedVolumeMm3 = 2.0 * Math.PI * Math.PI *
                        majorRadiusMm * minorRadiusMm * minorRadiusMm;
                    break;
                }
                default:
                    throw new InvalidDataException("Unsupported AutoCAD 3D solid primitive: " + primitive);
            }

            Extents3d sourceExtents = solid.GeometricExtents;
            double actualVolumeMm3 = solid.MassProperties.Volume / Math.Pow(scale, 3);
            if (!IsFinite(actualVolumeMm3) || actualVolumeMm3 <= 0 ||
                Math.Abs(actualVolumeMm3 - expectedVolumeMm3) > Math.Max(0.01, expectedVolumeMm3 * 1e-5))
                throw new InvalidOperationException("AutoCAD in-memory 3DSOLID volume failed its analytic geometry check: " +
                    JsonSerializer.Serialize(new { primitive, expectedVolumeMm3, actualVolumeMm3 }));
            if (!IsFinite(sourceExtents.MinPoint.X) || !IsFinite(sourceExtents.MinPoint.Y) ||
                !IsFinite(sourceExtents.MinPoint.Z) || !IsFinite(sourceExtents.MaxPoint.X) ||
                !IsFinite(sourceExtents.MaxPoint.Y) || !IsFinite(sourceExtents.MaxPoint.Z) ||
                sourceExtents.MaxPoint.X <= sourceExtents.MinPoint.X ||
                sourceExtents.MaxPoint.Y <= sourceExtents.MinPoint.Y ||
                sourceExtents.MaxPoint.Z <= sourceExtents.MinPoint.Z)
                throw new InvalidOperationException("AutoCAD in-memory 3DSOLID returned invalid geometric extents.");

            ObjectId id = ObjectId.Null;
            bool appended = false;
            try
            {
                id = AppendNativeEntity(document, solid, "NEXTAI-3D-SOLID");
                appended = true;
                Extents3d persistedExtents;
                double persistedVolumeMm3;
                using (Transaction verify = document.Database.TransactionManager.StartTransaction())
                {
                    if (verify.GetObject(id, OpenMode.ForRead, false) is not Solid3d created)
                        throw new InvalidOperationException("AutoCAD could not read back the native 3DSOLID object.");
                    persistedExtents = created.GeometricExtents;
                    persistedVolumeMm3 = created.MassProperties.Volume / Math.Pow(scale, 3);
                    verify.Commit();
                }
                if (!IsFinite(persistedVolumeMm3) ||
                    Math.Abs(persistedVolumeMm3 - expectedVolumeMm3) > Math.Max(0.01, expectedVolumeMm3 * 1e-5))
                    throw new InvalidOperationException("Persisted AutoCAD 3DSOLID volume did not match its analytic dimensions.");
                double unitToMm = 1.0 / scale;
                double[] bounds =
                {
                    (persistedExtents.MaxPoint.X - persistedExtents.MinPoint.X) * unitToMm,
                    (persistedExtents.MaxPoint.Y - persistedExtents.MinPoint.Y) * unitToMm,
                    (persistedExtents.MaxPoint.Z - persistedExtents.MinPoint.Z) * unitToMm
                };
                if (bounds.Any(value => !IsFinite(value) || value <= 0))
                    throw new InvalidOperationException("Persisted AutoCAD 3DSOLID has invalid millimetre extents.");

                return JsonSerializer.Serialize(new
                {
                    request_id = requestId, operation_id = operationId, host_id = "autocad",
                    host_version = HostInfo.Version(), document_id = document.Name,
                    tool_id = "autocad.create_primitive_solid", status = "succeeded", verified = true,
                    native_operation = "AutoCAD DatabaseServices.Solid3d primitive creation in committed DWG ModelSpace",
                    native_object_ids = new[] { id.Handle.ToString() },
                    geometry = new
                    {
                        primitive, units = "mm", bounding_box_mm = new { x = bounds[0], y = bounds[1], z = bounds[2] },
                        volume_mm3 = persistedVolumeMm3, expected_volume_mm3 = expectedVolumeMm3, label
                    },
                    verification = new
                    {
                        native_solid_read_back = true,
                        in_memory_analytic_volume_match = true,
                        persisted_analytic_volume_match = true,
                        persisted_positive_extents = true
                    },
                    limitations = new[]
                    {
                        "This tool creates one primitive 3DSOLID; it does not infer design intent, combine features or certify engineering suitability.",
                        "Multiple solids and subsequent operations must use separate schema-validated native action steps."
                    },
                    saved = false, save_reopen = "not_performed"
                });
            }
            catch
            {
                if (appended)
                {
                    try
                    {
                        using (document.LockDocument())
                        using (Transaction cleanup = document.Database.TransactionManager.StartTransaction())
                        {
                            if (cleanup.GetObject(id, OpenMode.ForWrite, false) is Entity entity && !entity.IsErased)
                                entity.Erase();
                            cleanup.Commit();
                        }
                    }
                    catch { }
                }
                throw;
            }
        }
        catch
        {
            solid.Dispose();
            throw;
        }
    }

    private static Vector3d ReadPrimitiveAxis(JsonElement arguments, string property)
    {
        if (!arguments.TryGetProperty(property, out JsonElement array) ||
            array.ValueKind != JsonValueKind.Array || array.GetArrayLength() != 3)
            throw new InvalidDataException(property + " must be a finite three-component axis.");
        double[] values = array.EnumerateArray().Select(item => item.GetDouble()).ToArray();
        if (values.Any(value => !IsFinite(value)))
            throw new InvalidDataException(property + " contains a non-finite value.");
        Vector3d axis = new Vector3d(values[0], values[1], values[2]);
        if (axis.Length < 1e-9)
            throw new InvalidDataException(property + " cannot be the zero vector.");
        return axis.GetNormal();
    }

    private static void OrientSolidAlongAxis(Solid3d solid, Vector3d targetAxis)
    {
        Vector3d sourceAxis = new Vector3d(0, 0, 1);
        double dot = Math.Max(-1.0, Math.Min(1.0,
            sourceAxis.X * targetAxis.X + sourceAxis.Y * targetAxis.Y + sourceAxis.Z * targetAxis.Z));
        Vector3d rotationAxis = sourceAxis.CrossProduct(targetAxis);
        if (rotationAxis.Length < 1e-10)
        {
            if (dot < 0)
                solid.TransformBy(Matrix3d.Rotation(Math.PI, new Vector3d(1, 0, 0), Point3d.Origin));
            return;
        }
        solid.TransformBy(Matrix3d.Rotation(
            Math.Acos(dot), rotationAxis.GetNormal(), Point3d.Origin));
    }

    private static string CreateMechanicalPart(Document document, string requestId, string operationId, JsonElement arguments)
    {
        string rawSpec = ReadString(arguments, "part_spec_json");
        if (string.IsNullOrWhiteSpace(rawSpec) || rawSpec.Length < 20)
            throw new InvalidDataException("part_spec_json must contain a controlled dimensioned mechanical-part specification.");
        using JsonDocument spec = JsonDocument.Parse(rawSpec);
        double scale = UnitScaleToDrawing(document.Database, "mm");
        Solid3d solid = BuildControlledMechanicalSeed(spec.RootElement, scale,
            out double[] expected, out string label, out string? threadNote, out double expectedVolumeMm3);
        ObjectId id = ObjectId.Null;
        bool appended = false;
        try
        {
            // Validate the in-memory solid before committing it to model space.
            Extents3d sourceExtents = solid.GeometricExtents;
            double sourceVolumeMm3 = solid.MassProperties.Volume / Math.Pow(scale, 3);
            double sourceUnitToMm = 1.0 / scale;
            double[] sourceActual =
            {
                (sourceExtents.MaxPoint.X - sourceExtents.MinPoint.X) * sourceUnitToMm,
                (sourceExtents.MaxPoint.Y - sourceExtents.MinPoint.Y) * sourceUnitToMm,
                (sourceExtents.MaxPoint.Z - sourceExtents.MinPoint.Z) * sourceUnitToMm
            };
            if (sourceActual.Where((value, index) =>
                Math.Abs(value - expected[index]) > Math.Max(1e-5, expected[index] * 1e-8)).Any())
                throw new InvalidOperationException("AutoCAD in-memory 3DSOLID extents do not match the controlled part specification: " +
                    JsonSerializer.Serialize(new { expected_mm = expected, actual_mm = sourceActual }));
            if (Math.Abs(sourceVolumeMm3 - expectedVolumeMm3) > Math.Max(0.01, expectedVolumeMm3 * 1e-5))
                throw new InvalidOperationException("AutoCAD in-memory 3DSOLID volume does not match the controlled feature specification: " +
                    JsonSerializer.Serialize(new { expected_mm3 = expectedVolumeMm3, actual_mm3 = sourceVolumeMm3 }));

            id = AppendNativeEntity(document, solid, "NEXTAI-MECHANICAL");
            appended = true;

            double actualVolumeMm3;
            Extents3d extents;
            using (Transaction verify = document.Database.TransactionManager.StartTransaction())
            {
                if (verify.GetObject(id, OpenMode.ForRead, false) is not Solid3d created)
                    throw new InvalidOperationException("AutoCAD could not read back its native 3DSOLID object.");
                extents = created.GeometricExtents;
                actualVolumeMm3 = created.MassProperties.Volume / Math.Pow(scale, 3);
                verify.Commit();
            }
            if (Math.Abs(actualVolumeMm3 - expectedVolumeMm3) > Math.Max(0.01, expectedVolumeMm3 * 1e-5))
                throw new InvalidOperationException("AutoCAD persisted 3DSOLID volume does not match the controlled feature specification: " +
                    JsonSerializer.Serialize(new { expected_mm3 = expectedVolumeMm3, actual_mm3 = actualVolumeMm3 }));

            double unitToMm = 1.0 / scale;
            double[] actual =
            {
                (extents.MaxPoint.X - extents.MinPoint.X) * unitToMm,
                (extents.MaxPoint.Y - extents.MinPoint.Y) * unitToMm,
                (extents.MaxPoint.Z - extents.MinPoint.Z) * unitToMm
            };
            if (actual.Where((value, index) =>
                Math.Abs(value - expected[index]) > Math.Max(1e-5, expected[index] * 1e-8)).Any())
                throw new InvalidOperationException("AutoCAD persisted 3DSOLID bounding extents do not match the controlled part specification: " +
                    JsonSerializer.Serialize(new { expected_mm = expected, actual_mm = actual }));

            return JsonSerializer.Serialize(new
            {
                request_id = requestId, operation_id = operationId, host_id = "autocad",
                host_version = HostInfo.Version(), document_id = document.Name, tool_id = "autocad.create_mechanical_part",
                status = "succeeded", verified = true,
                native_operation = "AutoCAD DatabaseServices.Solid3d creation, Boolean unite/subtract and committed DWG transaction",
                native_object_ids = new[] { id.Handle.ToString() },
                geometry = new { drawing_id = ReadString(spec.RootElement, "drawing_id"), units = "mm",
                    bounding_box_mm = new { x = actual[0], y = actual[1], z = actual[2] },
                    volume_mm3 = actualVolumeMm3,
                    thread_designation = threadNote, thread_geometry = threadNote is null ? "not_applicable" : "not_generated" },
                verification = new { native_solid_read_back = true, bounding_extents_match_spec = true,
                    volume_matches_feature_specification = true, precommit_geometry_validated = true },
                limitations = new[] { "Controlled seed geometry only; not load-rated or release-for-manufacture.",
                    "Material, fits, tolerances, finish and manufacturing process are not inferred.",
                    "Thread designation is metadata; helical thread geometry is not generated." },
                saved = false, save_reopen = "not_performed"
            });
        }
        catch
        {
            if (appended)
            {
                // A failed post-append read-back must not leave an unreceipted native solid behind.
                try
                {
                    using (document.LockDocument())
                    using (Transaction cleanup = document.Database.TransactionManager.StartTransaction())
                    {
                        if (cleanup.GetObject(id, OpenMode.ForWrite, false) is Entity entity && !entity.IsErased)
                            entity.Erase();
                        cleanup.Commit();
                    }
                }
                catch
                {
                    // Preserve the original failure; the connector acceptance test must detect any residue.
                }
            }
            else
            {
                solid.Dispose();
            }
            throw;
        }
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
        document.Editor.Regen();
        string documentRevision = ComputeModelSpaceRevisionSha256(document);
        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId, host_id = "autocad",
            host_version = HostInfo.Version(), document_id = document.Name,
            tool_id = "autocad.create_floor_plan", status = "succeeded", verified = true,
            native_operation = "NextAI.AutoCAD.FloorPlanBuilder native DWG database transaction",
            native_object_ids = nativeIds, builder_receipt = receipt,
            document_revision_sha256 = documentRevision,
            document_revision_scope = "active_model_space_entity_inventory_and_supported_geometry",
            verification = new { object_handles_returned = nativeIds.Length, builder_transaction_committed = true },
            saved = false, save_reopen = "not_performed"
        });
    }

    private static string ApplyFloorPlanEdit(Document document, string requestId, string operationId, JsonElement arguments)
    {
        string targetRequestId = ReadString(arguments, "target_request_id").ToLowerInvariant();
        string permitJson = ReadString(arguments, "permit_json");
        if (targetRequestId.Length != 32 || targetRequestId.Any(character => !Uri.IsHexDigit(character)))
            throw new InvalidDataException("target_request_id must be a 32-character native floor-plan receipt ID.");
        if (string.IsNullOrWhiteSpace(permitJson) || permitJson.Length > 60_000)
            throw new InvalidDataException("The approved floor-plan edit permit is empty or exceeds the 60 KB native-action limit.");

        using JsonDocument permitDocument = JsonDocument.Parse(permitJson);
        JsonElement permit = permitDocument.RootElement;
        string permitHash = ReadString(permit, "permit_sha256").ToLowerInvariant();
        string previewId = ReadString(permit, "preview_id").ToLowerInvariant();
        string hostId = ReadString(permit, "host_id");
        string documentId = ReadString(permit, "document_id");
        string baseRevision = ReadString(permit, "base_revision_sha256").ToLowerInvariant();
        string beforePlanHash = ReadString(permit, "before_plan_sha256").ToLowerInvariant();
        string afterPlanHash = ReadString(permit, "after_plan_sha256").ToLowerInvariant();
        string afterPlanDeflateBase64 = ReadString(permit, "after_plan_deflate_base64");
        if (hostId != "autocad" || !string.Equals(documentId, document.Name, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("The approved edit permit belongs to a different host or active DWG.");
        if (!GetBool(permit, "explicit_user_approval") ||
            !GetBool(permit, "native_apply_permitted") ||
            !GetBool(permit, "single_use") ||
            !GetBool(permit, "transaction_required"))
            throw new InvalidOperationException("The AutoCAD floor-plan edit requires an explicit, single-use, transaction-bound approval permit.");
        foreach (string hash in new[] { permitHash, previewId, baseRevision, beforePlanHash, afterPlanHash })
            if (!Regex.IsMatch(hash, "^[0-9a-f]{64}$", RegexOptions.CultureInvariant))
                throw new InvalidDataException("The floor-plan edit permit contains an invalid SHA-256 value.");
        if (afterPlanDeflateBase64.Length is < 8 or > 58_000)
            throw new InvalidDataException("The compressed approved replacement plan is outside the permitted size range.");

        var permitPayload = new Dictionary<string, object?>
        {
            ["preview_id"] = previewId,
            ["host_id"] = hostId,
            ["document_id"] = documentId,
            ["base_revision_sha256"] = baseRevision,
            ["before_plan_sha256"] = beforePlanHash,
            ["after_plan_sha256"] = afterPlanHash,
            ["after_plan_deflate_base64"] = afterPlanDeflateBase64,
            ["explicit_user_approval"] = true
        };
        using JsonDocument payloadDocument = JsonDocument.Parse(JsonSerializer.Serialize(permitPayload));
        if (!string.Equals(CanonicalJsonSha256(payloadDocument.RootElement), permitHash, StringComparison.Ordinal))
            throw new InvalidOperationException("The floor-plan edit permit hash does not match its approved fields.");

        using JsonDocument targetReceipt = HostHandoffStore.ReadNativeActionResult(targetRequestId)
            ?? throw new InvalidOperationException("The target floor-plan native execution receipt was not found.");
        JsonElement targetRequest = targetReceipt.RootElement.GetProperty("request");
        JsonElement targetResult = targetReceipt.RootElement.GetProperty("result");
        string targetTool = ReadString(targetResult, "tool_id");
        if (ReadString(targetRequest, "host_id") != "autocad" ||
            ReadString(targetResult, "host_id") != "autocad" ||
            !string.Equals(ReadString(targetRequest, "document_id"), document.Name, StringComparison.OrdinalIgnoreCase) ||
            !string.Equals(ReadString(targetResult, "document_id"), document.Name, StringComparison.OrdinalIgnoreCase) ||
            ReadString(targetResult, "status") != "succeeded" ||
            targetResult.GetProperty("verified").ValueKind != JsonValueKind.True ||
            targetTool is not ("autocad.create_floor_plan" or "autocad.apply_floor_plan_edit"))
            throw new InvalidOperationException("The edit target must be a verified prior NextAI floor-plan creation/edit in this DWG.");

        string originalPlanJson;
        if (targetTool == "autocad.create_floor_plan")
            originalPlanJson = ReadString(targetRequest.GetProperty("arguments"), "floor_plan_json");
        else
            originalPlanJson = ReadString(targetResult, "floor_plan_canonical_json");
        if (string.IsNullOrWhiteSpace(originalPlanJson))
            throw new InvalidOperationException("The prior native floor-plan receipt does not retain its source plan.");
        using JsonDocument originalPlan = JsonDocument.Parse(originalPlanJson);
        if (!string.Equals(CanonicalJsonSha256(originalPlan.RootElement), beforePlanHash, StringComparison.Ordinal))
            throw new InvalidOperationException("The approved before-plan hash does not match the source plan in the selected native receipt.");
        string afterPlanJson = DecompressDeflateBase64(afterPlanDeflateBase64, maximumOutputBytes: 4_000_000);
        if (!string.Equals(Sha256Utf8(afterPlanJson), afterPlanHash, StringComparison.Ordinal))
            throw new InvalidOperationException("The decompressed approved replacement does not match its after-plan SHA-256.");
        using JsonDocument approvedAfterPlan = JsonDocument.Parse(afterPlanJson);
        if (originalPlan.RootElement.TryGetProperty("levels", out JsonElement sourceLevels) &&
            sourceLevels.ValueKind == JsonValueKind.Array && sourceLevels.GetArrayLength() > 1)
            throw new InvalidOperationException("This first AutoCAD edit transaction supports a single-storey floor-plan receipt only.");
        if (approvedAfterPlan.RootElement.TryGetProperty("levels", out JsonElement afterLevels) &&
            afterLevels.ValueKind == JsonValueKind.Array && afterLevels.GetArrayLength() > 1)
            throw new InvalidOperationException("A single-storey AutoCAD edit transaction cannot replace a multi-storey package.");

        string[] oldIds = targetResult.GetProperty("native_object_ids")
            .EnumerateArray().Select(item => item.ToString()).Distinct(StringComparer.OrdinalIgnoreCase).ToArray();
        if (oldIds.Length == 0)
            throw new InvalidOperationException("The target receipt contains no managed native floor-plan objects.");
        document.Editor.Regen();
        string currentRevision = ComputeModelSpaceRevisionSha256(document);
        if (!string.Equals(currentRevision, baseRevision, StringComparison.Ordinal))
            throw new InvalidOperationException("The AutoCAD model-space drawing changed after the floor-plan edit preview. Generate a fresh preview.");
        string targetRevision = ReadString(targetResult, "document_revision_sha256");
        if (targetRevision.Length > 0 && !string.Equals(targetRevision, currentRevision, StringComparison.Ordinal))
            throw new InvalidOperationException("The target native floor-plan receipt is no longer the current model-space revision.");

        FloorPlanBuilder.FloorPlanSpec spec = FloorPlanBuilder.FromContractJson(afterPlanJson);
        string permitPath = ConsumeFloorPlanEditPermit(permitHash, permitJson);
        try
        {
            IReadOnlyDictionary<string, object> builderReceipt = FloorPlanBuilder.Build(
                document, spec, userApproved: true, replaceObjectHandles: oldIds);
            string builderJson = JsonSerializer.Serialize(builderReceipt);
            using JsonDocument builderDocument = JsonDocument.Parse(builderJson);
            string[] newIds = builderDocument.RootElement.GetProperty("created_object_ids")
                .EnumerateArray().Select(item => item.ToString()).ToArray();
            string[] replacedIds = builderDocument.RootElement.GetProperty("replaced_object_ids")
                .EnumerateArray().Select(item => item.ToString()).ToArray();
            string afterRevision = ReadString(builderDocument.RootElement, "document_revision_sha256");
            string transactionId = operationId.Length > 0 ? operationId : Guid.NewGuid().ToString("N");
            return JsonSerializer.Serialize(new
            {
                request_id = requestId,
                operation_id = operationId,
                host_id = "autocad",
                host_version = HostInfo.Version(),
                document_id = document.Name,
                tool_id = "autocad.apply_floor_plan_edit",
                status = "succeeded",
                verified = true,
                native_operation = "One AutoCAD Database Transaction erased the prior receipt-bound floor-plan objects and created the approved replacement plan.",
                native_object_ids = newIds,
                replaced_native_object_ids = oldIds,
                builder_receipt = builderReceipt,
                preview_id = previewId,
                permit_sha256 = permitHash,
                before_plan_sha256 = beforePlanHash,
                resulting_plan_sha256 = afterPlanHash,
                floor_plan_canonical_json = afterPlanJson,
                before_revision_sha256 = currentRevision,
                after_revision_sha256 = afterRevision,
                document_revision_sha256 = afterRevision,
                document_revision_scope = "active_model_space_entity_inventory_and_supported_geometry",
                transaction_id = transactionId,
                transaction_status = "committed",
                rollback_performed = false,
                verification = new
                {
                    target_receipt_verified = true,
                    before_and_after_plan_hashes_verified = true,
                    prior_object_count_replaced = oldIds.Length,
                    new_object_count_created = newIds.Length,
                    model_space_revision_changed = !string.Equals(currentRevision, afterRevision, StringComparison.Ordinal)
                },
                saved = false,
                save_reopen = "not_performed"
            });
        }
        catch
        {
            ReleaseFloorPlanEditPermit(permitPath);
            throw;
        }
    }

    private static string DecompressDeflateBase64(string encoded, int maximumOutputBytes)
    {
        byte[] compressed;
        try { compressed = Convert.FromBase64String(encoded); }
        catch (FormatException exception)
        {
            throw new InvalidDataException("The compressed approved floor plan is not valid Base64.", exception);
        }
        using var input = new MemoryStream(compressed, writable: false);
        using var deflate = new DeflateStream(input, CompressionMode.Decompress, leaveOpen: false);
        using var output = new MemoryStream();
        byte[] buffer = new byte[81920];
        int read;
        while ((read = deflate.Read(buffer, 0, buffer.Length)) > 0)
        {
            if (output.Length + read > maximumOutputBytes)
                throw new InvalidDataException("The decompressed floor plan exceeds the 4 MB safety limit.");
            output.Write(buffer, 0, read);
        }
        return new UTF8Encoding(encoderShouldEmitUTF8Identifier: false, throwOnInvalidBytes: true)
            .GetString(output.ToArray());
    }

    private static string Sha256Utf8(string value)
    {
        using SHA256 algorithm = SHA256.Create();
        byte[] hash = algorithm.ComputeHash(Encoding.UTF8.GetBytes(value));
        return BitConverter.ToString(hash).Replace("-", string.Empty).ToLowerInvariant();
    }

    private static string CanonicalJsonSha256(JsonElement value)
    {
        using var stream = new MemoryStream();
        using (var writer = new Utf8JsonWriter(stream,
            new JsonWriterOptions { Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping }))
        {
            WriteCanonicalJson(writer, value);
        }
        using SHA256 algorithm = SHA256.Create();
        byte[] hash = algorithm.ComputeHash(stream.ToArray());
        return BitConverter.ToString(hash).Replace("-", string.Empty).ToLowerInvariant();
    }

    private static void WriteCanonicalJson(Utf8JsonWriter writer, JsonElement value)
    {
        switch (value.ValueKind)
        {
            case JsonValueKind.Object:
                writer.WriteStartObject();
                foreach (JsonProperty property in value.EnumerateObject().OrderBy(item => item.Name, StringComparer.Ordinal))
                {
                    writer.WritePropertyName(property.Name);
                    WriteCanonicalJson(writer, property.Value);
                }
                writer.WriteEndObject();
                break;
            case JsonValueKind.Array:
                writer.WriteStartArray();
                foreach (JsonElement item in value.EnumerateArray()) WriteCanonicalJson(writer, item);
                writer.WriteEndArray();
                break;
            case JsonValueKind.String:
                writer.WriteStringValue(value.GetString());
                break;
            case JsonValueKind.Number:
                string rawNumber = value.GetRawText();
                if (rawNumber.IndexOfAny(new[] { '.', 'e', 'E' }) >= 0)
                {
                    double numericValue = value.GetDouble();
                    if (double.IsNaN(numericValue) || double.IsInfinity(numericValue))
                        throw new InvalidDataException("The canonical floor-plan JSON contains a non-finite number.");
                    string canonicalNumber = numericValue.ToString("R", CultureInfo.InvariantCulture).ToLowerInvariant();
                    if (canonicalNumber.IndexOfAny(new[] { '.', 'e' }) < 0)
                        canonicalNumber += ".0";
                    writer.WriteRawValue(canonicalNumber, skipInputValidation: false);
                }
                else
                {
                    writer.WriteRawValue(rawNumber, skipInputValidation: false);
                }
                break;
            case JsonValueKind.True:
                writer.WriteBooleanValue(true);
                break;
            case JsonValueKind.False:
                writer.WriteBooleanValue(false);
                break;
            case JsonValueKind.Null:
                writer.WriteNullValue();
                break;
            default:
                throw new InvalidDataException("The floor-plan edit permit contains an unsupported JSON token.");
        }
    }

    private static bool JsonSemanticallyEqual(JsonElement first, JsonElement second)
    {
        if (first.ValueKind == JsonValueKind.Number && second.ValueKind == JsonValueKind.Number)
            return first.TryGetDouble(out double firstNumber) && second.TryGetDouble(out double secondNumber) &&
                   IsFinite(firstNumber) && IsFinite(secondNumber) && firstNumber.Equals(secondNumber);
        if (first.ValueKind != second.ValueKind) return false;
        switch (first.ValueKind)
        {
            case JsonValueKind.Object:
                JsonProperty[] firstProperties = first.EnumerateObject().ToArray();
                JsonProperty[] secondProperties = second.EnumerateObject().ToArray();
                if (firstProperties.Length != secondProperties.Length) return false;
                foreach (JsonProperty property in firstProperties)
                {
                    if (!second.TryGetProperty(property.Name, out JsonElement matching) ||
                        !JsonSemanticallyEqual(property.Value, matching)) return false;
                }
                return true;
            case JsonValueKind.Array:
                JsonElement[] firstItems = first.EnumerateArray().ToArray();
                JsonElement[] secondItems = second.EnumerateArray().ToArray();
                return firstItems.Length == secondItems.Length &&
                    firstItems.Zip(secondItems, JsonSemanticallyEqual).All(equal => equal);
            case JsonValueKind.String:
                return string.Equals(first.GetString(), second.GetString(), StringComparison.Ordinal);
            case JsonValueKind.True:
            case JsonValueKind.False:
            case JsonValueKind.Null:
                return first.ToString() == second.ToString();
            default:
                return false;
        }
    }

    private static string ComputeModelSpaceRevisionSha256(Document document)
    {
        using Transaction transaction = document.Database.TransactionManager.StartTransaction();
        string revision = ComputeModelSpaceRevisionSha256(document, transaction);
        transaction.Commit();
        return revision;
    }

    internal static string ComputeModelSpaceRevisionSha256(Document document, Transaction transaction)
    {
        Database database = document.Database;
        var records = new List<(string Handle, Dictionary<string, object?> Record)>();
        BlockTable blockTable = (BlockTable)transaction.GetObject(database.BlockTableId, OpenMode.ForRead);
        BlockTableRecord modelSpace = (BlockTableRecord)transaction.GetObject(
            blockTable[BlockTableRecord.ModelSpace], OpenMode.ForRead);
        foreach (ObjectId id in modelSpace)
            {
            if (transaction.GetObject(id, OpenMode.ForRead, false) is not Entity entity || entity.IsErased)
                    continue;
            Extents3d extents = entity.GeometricExtents;
            var record = new Dictionary<string, object?>
                {
                    ["handle"] = entity.Handle.ToString(),
                    ["dxf_name"] = entity.GetRXClass()?.DxfName ?? entity.GetType().FullName ?? "unknown",
                    ["layer"] = entity.Layer,
                    ["extents"] = new[]
                    {
                        Math.Round(extents.MinPoint.X, 9), Math.Round(extents.MinPoint.Y, 9), Math.Round(extents.MinPoint.Z, 9),
                        Math.Round(extents.MaxPoint.X, 9), Math.Round(extents.MaxPoint.Y, 9), Math.Round(extents.MaxPoint.Z, 9)
                    }
                };
            switch (entity)
                {
                    case Line line:
                        record["geometry"] = new[]
                        {
                            Math.Round(line.StartPoint.X, 9), Math.Round(line.StartPoint.Y, 9), Math.Round(line.StartPoint.Z, 9),
                            Math.Round(line.EndPoint.X, 9), Math.Round(line.EndPoint.Y, 9), Math.Round(line.EndPoint.Z, 9)
                        };
                        break;
                    case Polyline polyline:
                        record["geometry"] = Enumerable.Range(0, polyline.NumberOfVertices)
                            .Select(index =>
                            {
                                Point2d point = polyline.GetPoint2dAt(index);
                                return new[]
                                {
                                    Math.Round(point.X, 9), Math.Round(point.Y, 9),
                                    Math.Round(polyline.GetBulgeAt(index), 9),
                                    Math.Round(polyline.GetStartWidthAt(index), 9),
                                    Math.Round(polyline.GetEndWidthAt(index), 9)
                                };
                            }).ToArray();
                        record["closed"] = polyline.Closed;
                        break;
                    case MText mtext:
                        record["contents"] = mtext.Contents;
                        record["location"] = new[] { Math.Round(mtext.Location.X, 9), Math.Round(mtext.Location.Y, 9), Math.Round(mtext.Location.Z, 9) };
                        record["text_height"] = Math.Round(mtext.TextHeight, 9);
                        record["text_width"] = Math.Round(mtext.Width, 9);
                        record["rotation"] = Math.Round(mtext.Rotation, 9);
                        break;
                    case DBText text:
                        record["contents"] = text.TextString;
                        record["location"] = new[] { Math.Round(text.Position.X, 9), Math.Round(text.Position.Y, 9), Math.Round(text.Position.Z, 9) };
                        record["text_height"] = Math.Round(text.Height, 9);
                        record["rotation"] = Math.Round(text.Rotation, 9);
                        break;
                    case AlignedDimension dimension:
                        record["dimension"] = new[]
                        {
                            Math.Round(dimension.XLine1Point.X, 9), Math.Round(dimension.XLine1Point.Y, 9),
                            Math.Round(dimension.XLine2Point.X, 9), Math.Round(dimension.XLine2Point.Y, 9),
                            Math.Round(dimension.DimLinePoint.X, 9), Math.Round(dimension.DimLinePoint.Y, 9),
                            Math.Round(dimension.Measurement, 9)
                        };
                        record["dimension_text"] = dimension.DimensionText;
                        break;
                    case Circle circle:
                        record["circle"] = new[]
                        {
                            Math.Round(circle.Center.X, 9), Math.Round(circle.Center.Y, 9), Math.Round(circle.Center.Z, 9),
                            Math.Round(circle.Radius, 9)
                        };
                        break;
                    case Arc arc:
                        record["arc"] = new[]
                        {
                            Math.Round(arc.Center.X, 9), Math.Round(arc.Center.Y, 9), Math.Round(arc.Center.Z, 9),
                            Math.Round(arc.Radius, 9), Math.Round(arc.StartAngle, 9), Math.Round(arc.EndAngle, 9)
                        };
                        break;
                }
            records.Add((entity.Handle.ToString(), record));
        }

        var snapshot = new
        {
            units = database.Insunits.ToString(),
            entities = records.OrderBy(item => item.Handle, StringComparer.Ordinal)
                .Select(item => item.Record).ToArray()
        };
        return Sha256Utf8(JsonSerializer.Serialize(snapshot));
    }

    private static string ConsumeFloorPlanEditPermit(string permitHash, string permitJson)
    {
        string root = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if (string.IsNullOrWhiteSpace(root))
            throw new InvalidOperationException("Windows LocalApplicationData is unavailable; the single-use edit permit cannot be recorded.");
        string directory = Path.Combine(root, "NextAI", "floorplan-edit-permits");
        Directory.CreateDirectory(directory);
        string path = Path.Combine(directory, permitHash + ".json");
        try
        {
            using FileStream file = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None);
            byte[] bytes = Encoding.UTF8.GetBytes(permitJson);
            file.Write(bytes, 0, bytes.Length);
            file.Flush(true);
            return path;
        }
        catch (IOException exception)
        {
            throw new InvalidOperationException("This AutoCAD floor-plan edit permit has already been consumed.", exception);
        }
    }

    private static void ReleaseFloorPlanEditPermit(string path)
    {
        try { if (File.Exists(path)) File.Delete(path); }
        catch { /* A leftover permit remains consumed; fail closed. */ }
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

    internal static void PublishGeometrySnapshot(Document document)
    {
        Database database = document.Database;
        double? millimetersPerUnit = database.Insunits switch
        {
            UnitsValue.Millimeters => 1.0,
            UnitsValue.Centimeters => 10.0,
            UnitsValue.Meters => 1000.0,
            UnitsValue.Inches => 25.4,
            UnitsValue.Feet => 304.8,
            _ => null
        };
        // Unknown/unitless drawings are not assigned an invented scale.
        if (!millimetersPerUnit.HasValue) return;

        var objects = new List<object>();
        Extents3d? overall = null;
        using (Transaction transaction = database.TransactionManager.StartTransaction())
        {
            BlockTable table = (BlockTable)transaction.GetObject(database.BlockTableId, OpenMode.ForRead);
            BlockTableRecord modelSpace = (BlockTableRecord)transaction.GetObject(
                table[BlockTableRecord.ModelSpace], OpenMode.ForRead);
            foreach (ObjectId id in modelSpace)
            {
                if (transaction.GetObject(id, OpenMode.ForRead, false) is not Entity entity || entity.IsErased)
                    continue;
                try
                {
                    Extents3d extents = entity.GeometricExtents;
                    overall = overall.HasValue ? Union(overall.Value, extents) : extents;
                    object geometry;
                    if (entity is Line line)
                    {
                        geometry = new
                        {
                            type = "polyline",
                            closed = false,
                            points = new[]
                            {
                                new[] { line.StartPoint.X, line.StartPoint.Y, line.StartPoint.Z },
                                new[] { line.EndPoint.X, line.EndPoint.Y, line.EndPoint.Z }
                            }
                        };
                    }
                    else if (entity is Polyline polyline)
                    {
                        var points = new List<double[]>();
                        for (int i = 0; i < polyline.NumberOfVertices; i++)
                        {
                            Point3d point = polyline.GetPoint3dAt(i);
                            points.Add(new[] { point.X, point.Y, point.Z });
                        }
                        if (points.Count < 2) continue;
                        geometry = new { type = "polyline", closed = polyline.Closed, points };
                    }
                    else if (entity is Circle circle)
                    {
                        geometry = new
                        {
                            type = "circle",
                            center = new[] { circle.Center.X, circle.Center.Y, circle.Center.Z },
                            radius = circle.Radius
                        };
                    }
                    else
                    {
                        geometry = new
                        {
                            type = "bounds",
                            min = new[] { extents.MinPoint.X, extents.MinPoint.Y, extents.MinPoint.Z },
                            max = new[] { extents.MaxPoint.X, extents.MaxPoint.Y, extents.MaxPoint.Z }
                        };
                    }

                    objects.Add(new
                    {
                        native_object_id = entity.Handle.ToString(),
                        native_type = entity.GetType().Name,
                        label = entity is DBText dbText ? dbText.TextString :
                            entity is MText mText ? mText.Contents : entity.GetType().Name,
                        category = entity.GetType().Name,
                        layer_or_level = entity.Layer,
                        visible = entity.Visible,
                        bounds = new
                        {
                            min = new[] { extents.MinPoint.X, extents.MinPoint.Y, extents.MinPoint.Z },
                            max = new[] { extents.MaxPoint.X, extents.MaxPoint.Y, extents.MaxPoint.Z }
                        },
                        geometry
                    });
                }
                catch (Autodesk.AutoCAD.Runtime.Exception)
                {
                    // Proxy/custom entities without a readable geometric extent are skipped,
                    // rather than represented as invented geometry.
                }
            }
            transaction.Commit();
        }

        object? bounds = overall.HasValue ? new
        {
            min = new[] { overall.Value.MinPoint.X, overall.Value.MinPoint.Y, overall.Value.MinPoint.Z },
            max = new[] { overall.Value.MaxPoint.X, overall.Value.MaxPoint.Y, overall.Value.MaxPoint.Z }
        } : null;
        NativeGeometrySnapshotStore.Write(
            "autocad", HostInfo.Version(), SessionId, document.Name,
            millimetersPerUnit.Value, "model_world", objects.ToArray(), bounds);
    }

    private static Extents3d Union(Extents3d left, Extents3d right)
    {
        var result = left;
        result.AddExtents(right);
        return result;
    }

    private static string SelectObject(Document document, string requestId, string operationId, JsonElement arguments)
    {
        string handleText = ReadString(arguments, "object_handle");
        if (string.IsNullOrWhiteSpace(handleText) ||
            !handleText.All(Uri.IsHexDigit))
            throw new InvalidDataException("AutoCAD object selection requires an exact native hexadecimal handle.");
        if (!long.TryParse(handleText, NumberStyles.HexNumber,
                CultureInfo.InvariantCulture, out long numericHandle))
            throw new InvalidDataException("AutoCAD object handle is outside the supported native handle range.");
        ObjectId objectId = document.Database.GetObjectId(false, new Handle(numericHandle), 0);
        using (Transaction transaction = document.Database.TransactionManager.StartTransaction())
        {
            if (!objectId.IsValid || objectId.IsNull ||
                transaction.GetObject(objectId, OpenMode.ForRead, false) is not Entity entity ||
                entity.IsErased)
                throw new InvalidOperationException("The requested AutoCAD native object handle no longer exists in this drawing.");
            transaction.Commit();
        }

        document.Editor.SetImpliedSelection(new[] { objectId });
        return JsonSerializer.Serialize(new
        {
            request_id = requestId,
            operation_id = operationId,
            host_id = "autocad",
            host_version = HostInfo.Version(),
            document_id = document.Name,
            tool_id = "autocad.select_object",
            status = "succeeded",
            verified = true,
            native_operation = "AutoCAD Editor.SetImpliedSelection on the verified native entity",
            native_object_ids = new[] { handleText.ToUpperInvariant() },
            selection_only = true,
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

    private static bool GetBool(JsonElement value, string property) =>
        value.TryGetProperty(property, out JsonElement item) && item.ValueKind == JsonValueKind.True;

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
