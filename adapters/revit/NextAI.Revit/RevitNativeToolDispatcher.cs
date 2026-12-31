using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Architecture;
using Autodesk.Revit.DB.Electrical;
using Autodesk.Revit.DB.Mechanical;
using Autodesk.Revit.DB.Plumbing;
using Autodesk.Revit.UI;
using NextAI.DotNetWorkspace;

namespace NextAI.Revit;

/// <summary>Live Revit API tools for the active document; no UI catalogue entry is treated as executable.</summary>
internal static class RevitNativeToolDispatcher
{
    internal const string SchemaVersion = "revit-native-api-1.0.0";
    internal static readonly string SessionId = Guid.NewGuid().ToString("N");

    // Revit 2021 requires an explicit IFailuresPreprocessor for EditScope.Commit.
    // Fail closed: any host failure message (including a warning) rolls the edit scope back.
    // No warning is deleted, downgraded or silently accepted.
    private sealed class RollBackOnFailureStairPreprocessor : IFailuresPreprocessor
    {
        public FailureProcessingResult PreprocessFailures(FailuresAccessor failuresAccessor)
        {
            IList<FailureMessageAccessor> failureMessages = failuresAccessor.GetFailureMessages();
            return failureMessages.Count > 0
                ? FailureProcessingResult.ProceedWithRollBack
                : FailureProcessingResult.Continue;
        }
    }

    // Revit 2021–2024 exposes ElementId(int); Revit 2025+ uses 64-bit IDs.
    // Select the API-correct constructor at compile time for each pinned target runtime.
    internal static ElementId CreateElementId(long value)
    {
#if NET8_0_OR_GREATER
        return new ElementId(value);
#else
        if (value < int.MinValue || value > int.MaxValue)
            throw new InvalidDataException("The Revit 2021–2024 ElementId value exceeds the 32-bit API range.");
        return new ElementId((int)value);
#endif
    }

    internal static string ActiveDocumentId(Document? document)
    {
        if (document is null) return string.Empty;
        return string.IsNullOrWhiteSpace(document.PathName)
            ? document.Title + "|unsaved"
            : Path.GetFullPath(document.PathName);
    }

    internal static IReadOnlyList<object> BuildLiveTools()
    {
        using JsonDocument curveSchema = JsonDocument.Parse("""
        {
          "type":"object",
          "properties":{
            "start":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
            "end":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
            "units":{"type":"string","enum":["mm"]},
            "coordinate_system":{"type":"string","enum":["project_internal_origin"]}
          },
          "required":["start","end","units","coordinate_system"],
          "additionalProperties":false
        }
        """);
        using JsonDocument detailCurveSchema = JsonDocument.Parse(
            """{"type":"object","properties":{"start":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},"end":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},"units":{"type":"string","enum":["mm"]},"coordinate_system":{"type":"string","enum":["active_view_plane"]}},"required":["start","end","units","coordinate_system"],"additionalProperties":false}""");
        using JsonDocument modifyCurveSchema = JsonDocument.Parse(
            """{"type":"object","properties":{"element_id":{"type":"string","minLength":1,"maxLength":32,"pattern":"^[0-9]+$"},"start":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},"end":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},"units":{"type":"string","enum":["mm"]},"coordinate_system":{"type":"string","enum":["project_internal_origin"]}},"required":["element_id","start","end","units","coordinate_system"],"additionalProperties":false}""");
        using JsonDocument floorPlanSchema = JsonDocument.Parse(
            """{"type":"object","properties":{"floor_plan_json":{"type":"string","minLength":10,"maxLength":1000000}},"required":["floor_plan_json"],"additionalProperties":false}""");
        using JsonDocument mepSchema = JsonDocument.Parse(
            """{"type":"object","properties":{"mep_drawing_json":{"type":"string","minLength":10,"maxLength":1000000}},"required":["mep_drawing_json"],"additionalProperties":false}""");
        using JsonDocument mepSegmentSchema = JsonDocument.Parse("""
        {
          "type":"object",
          "properties":{
            "route_kind":{"type":"string","enum":["pipe","duct","conduit","cable_tray"]},
            "system_type_id":{"type":"string","minLength":1,"maxLength":32,"pattern":"^[0-9]+$"},
            "curve_type_id":{"type":"string","minLength":1,"maxLength":32,"pattern":"^[0-9]+$"},
            "level_id":{"type":"string","minLength":1,"maxLength":32,"pattern":"^[0-9]+$"},
            "start_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
            "end_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
            "diameter_mm":{"type":"number","minimum":6,"maximum":2000},
            "width_mm":{"type":"number","minimum":50,"maximum":5000},
            "height_mm":{"type":"number","minimum":50,"maximum":5000},
            "units":{"type":"string","enum":["mm"]},
            "coordinate_system":{"type":"string","enum":["project_internal_origin"]},
            "label":{"type":"string","maxLength":120}
          },
          "required":["route_kind","curve_type_id","level_id","start_mm","end_mm","units","coordinate_system"],
          "allOf":[
            {"if":{"properties":{"route_kind":{"const":"pipe"}},"required":["route_kind"]},"then":{"required":["system_type_id","diameter_mm"]}},
            {"if":{"properties":{"route_kind":{"const":"duct"}},"required":["route_kind"]},"then":{"required":["system_type_id","width_mm","height_mm"]}},
            {"if":{"properties":{"route_kind":{"const":"conduit"}},"required":["route_kind"]},"then":{"required":["diameter_mm"]}},
            {"if":{"properties":{"route_kind":{"const":"cable_tray"}},"required":["route_kind"]},"then":{"required":["width_mm","height_mm"]}}
          ],
          "additionalProperties":false
        }
        """);
        using JsonDocument mepRouteSchema = JsonDocument.Parse("""
        {
          "type":"object",
          "properties":{
            "route_kind":{"type":"string","enum":["pipe","duct","conduit","cable_tray"]},
            "system_type_id":{"type":"string","minLength":1,"maxLength":32,"pattern":"^[0-9]+$"},
            "curve_type_id":{"type":"string","minLength":1,"maxLength":32,"pattern":"^[0-9]+$"},
            "level_id":{"type":"string","minLength":1,"maxLength":32,"pattern":"^[0-9]+$"},
            "segment_level_ids":{"type":"array","items":{"type":"string","minLength":1,"maxLength":32,"pattern":"^[0-9]+$"},"minItems":1,"maxItems":49},
            "points_mm":{"type":"array","items":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},"minItems":2,"maxItems":50},
            "start_connection":{"type":"object","properties":{"element_id":{"type":"string","minLength":1,"maxLength":32,"pattern":"^[0-9]+$"},"element_unique_id":{"type":"string","minLength":1,"maxLength":512},"connector_id":{"type":"integer","minimum":0,"maximum":2147483647},"expected_origin_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},"expected_basis_z":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3}},"required":["element_id","element_unique_id","connector_id","expected_origin_mm","expected_basis_z"],"additionalProperties":false},
            "end_connection":{"type":"object","properties":{"element_id":{"type":"string","minLength":1,"maxLength":32,"pattern":"^[0-9]+$"},"element_unique_id":{"type":"string","minLength":1,"maxLength":512},"connector_id":{"type":"integer","minimum":0,"maximum":2147483647},"expected_origin_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},"expected_basis_z":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3}},"required":["element_id","element_unique_id","connector_id","expected_origin_mm","expected_basis_z"],"additionalProperties":false},
            "diameter_mm":{"type":"number","minimum":6,"maximum":2000},
            "width_mm":{"type":"number","minimum":50,"maximum":5000},
            "height_mm":{"type":"number","minimum":50,"maximum":5000},
            "units":{"type":"string","enum":["mm"]},
            "coordinate_system":{"type":"string","enum":["project_internal_origin"]},
            "label":{"type":"string","maxLength":120}
          },
          "required":["route_kind","curve_type_id","level_id","points_mm","units","coordinate_system"],
          "allOf":[
            {"if":{"properties":{"route_kind":{"const":"pipe"}},"required":["route_kind"]},"then":{"required":["system_type_id","diameter_mm"]}},
            {"if":{"properties":{"route_kind":{"const":"duct"}},"required":["route_kind"]},"then":{"required":["system_type_id","width_mm","height_mm"]}},
            {"if":{"properties":{"route_kind":{"const":"conduit"}},"required":["route_kind"]},"then":{"required":["diameter_mm"]}},
            {"if":{"properties":{"route_kind":{"const":"cable_tray"}},"required":["route_kind"]},"then":{"required":["width_mm","height_mm"]}}
          ],
          "additionalProperties":false
        }
        """);
        using JsonDocument undoSchema = JsonDocument.Parse(
            """{"type":"object","properties":{"target_request_id":{"type":"string","minLength":32,"maxLength":32,"pattern":"^[0-9a-f]{32}$"}},"required":["target_request_id"],"additionalProperties":false}""");
        using JsonDocument inspectSchema = JsonDocument.Parse(
            """{"type":"object","properties":{},"additionalProperties":false}""");
        using JsonDocument inspectMepOpeningsSchema = JsonDocument.Parse(
            """{"type":"object","properties":{},"additionalProperties":false}""");

        using JsonDocument mepTeeSchema = JsonDocument.Parse("""
        {
          "type":"object",
          "properties":{
            "route_kind":{"type":"string","enum":["pipe","duct"]},
            "run_start":{"type":"object","properties":{
              "element_id":{"type":"string","pattern":"^[0-9]+$"},
              "element_unique_id":{"type":"string","minLength":1,"maxLength":512},
              "connector_id":{"type":"integer","minimum":0},
              "expected_origin_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
              "expected_basis_z":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3}
            },"required":["element_id","element_unique_id","connector_id","expected_origin_mm","expected_basis_z"],"additionalProperties":false},
            "run_end":{"type":"object","properties":{
              "element_id":{"type":"string","pattern":"^[0-9]+$"},
              "element_unique_id":{"type":"string","minLength":1,"maxLength":512},
              "connector_id":{"type":"integer","minimum":0},
              "expected_origin_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
              "expected_basis_z":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3}
            },"required":["element_id","element_unique_id","connector_id","expected_origin_mm","expected_basis_z"],"additionalProperties":false},
            "branch":{"type":"object","properties":{
              "element_id":{"type":"string","pattern":"^[0-9]+$"},
              "element_unique_id":{"type":"string","minLength":1,"maxLength":512},
              "connector_id":{"type":"integer","minimum":0},
              "expected_origin_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
              "expected_basis_z":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3}
            },"required":["element_id","element_unique_id","connector_id","expected_origin_mm","expected_basis_z"],"additionalProperties":false},
            "units":{"type":"string","enum":["mm"]}
          },
          "required":["route_kind","run_start","run_end","branch","units"],
          "additionalProperties":false
        }
        """);
        using JsonDocument inspectMepNetworkSchema = JsonDocument.Parse("""
        {
          "type":"object",
          "properties":{
            "seed_element_ids":{"type":"array","items":{"type":"string","pattern":"^[0-9]+$"},"minItems":1,"maxItems":100},
            "expected_component_element_ids":{"type":"array","items":{"type":"string","pattern":"^[0-9]+$"},"minItems":1,"maxItems":5000},
            "permitted_open_end_connectors":{"type":"array","items":{
              "type":"object",
              "properties":{
                "element_id":{"type":"string","pattern":"^[0-9]+$"},
                "element_unique_id":{"type":"string","minLength":1,"maxLength":512},
                "connector_id":{"type":"integer","minimum":0}
              },
              "required":["element_id","element_unique_id","connector_id"],
              "additionalProperties":false
            },"maxItems":500}
          },
          "required":["seed_element_ids","expected_component_element_ids","permitted_open_end_connectors"],
          "additionalProperties":false
        }
        """);
        using JsonDocument inspectMepRouteClearanceSchema = JsonDocument.Parse("""
        {
          "type":"object",
          "properties":{
            "routes":{"type":"array","items":{
              "type":"object",
              "properties":{
                "route_id":{"type":"string","minLength":1,"maxLength":120},
                "start_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
                "end_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
                "profile_width_mm":{"type":"number","minimum":1,"maximum":10000},
                "profile_depth_mm":{"type":"number","minimum":1,"maximum":10000},
                "additional_clearance_mm":{"type":"number","minimum":0,"maximum":500},
                "allowed_endpoint_elements":{"type":"array","items":{
                  "type":"object",
                  "properties":{
                    "element_id":{"type":"string","pattern":"^[0-9]+$"},
                    "element_unique_id":{"type":"string","minLength":1,"maxLength":512}
                  },
                  "required":["element_id","element_unique_id"],
                  "additionalProperties":false
                },"minItems":0,"maxItems":2}
              },
              "required":["route_id","start_mm","end_mm","profile_width_mm","profile_depth_mm","additional_clearance_mm","allowed_endpoint_elements"],
              "additionalProperties":false
            },"minItems":1,"maxItems":50}
          },
          "required":["routes"],
          "additionalProperties":false
        }
        """);
        using JsonDocument selectSchema = JsonDocument.Parse(
            """{"type":"object","properties":{"element_ids":{"type":"array","items":{"type":"string","minLength":1,"maxLength":32,"pattern":"^[0-9]+$"},"minItems":1,"maxItems":500}},"required":["element_ids"],"additionalProperties":false}""");
        using JsonDocument solidFeatureSchema = JsonDocument.Parse("""
        {
          "type":"object",
          "properties":{
            "operation":{"type":"string","enum":["boolean_union","boolean_subtract","boolean_intersect"]},
            "input_element_ids":{"type":"array","items":{"type":"string","minLength":1,"maxLength":32,"pattern":"^[0-9]+$"},"minItems":2,"maxItems":16},
            "units":{"type":"string","enum":["mm"]},
            "coordinate_system":{"type":"string","enum":["project_internal_origin"]},
            "label":{"type":"string","maxLength":120}
          },
          "required":["operation","input_element_ids","units","coordinate_system"],
          "additionalProperties":false
        }
        """);
        using JsonDocument primitiveSolidSchema = JsonDocument.Parse("""
        {
          "type":"object",
          "properties":{
            "primitive":{"type":"string","enum":["box","cylinder"]},
            "units":{"type":"string","enum":["mm"]},
            "coordinate_system":{"type":"string","enum":["project_internal_origin"]},
            "center_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
            "size_mm":{"type":"array","items":{"type":"number","exclusiveMinimum":0},"minItems":3,"maxItems":3},
            "base_center_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
            "axis_mm":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},
            "radius_mm":{"type":"number","exclusiveMinimum":0,"maximum":1000000},
            "height_mm":{"type":"number","exclusiveMinimum":0,"maximum":1000000},
            "label":{"type":"string","maxLength":120}
          },
          "required":["primitive","units","coordinate_system"],
          "allOf":[
            {"if":{"properties":{"primitive":{"const":"box"}},"required":["primitive"]},"then":{"required":["center_mm","size_mm"]}},
            {"if":{"properties":{"primitive":{"const":"cylinder"}},"required":["primitive"]},"then":{"required":["base_center_mm","axis_mm","radius_mm","height_mm"]}}
          ],
          "additionalProperties":false
        }
        """);
        using JsonDocument stairSchema = JsonDocument.Parse(
            """{"type":"object","properties":{"base_level_id":{"type":"string","minLength":1,"maxLength":32,"pattern":"^[0-9]+$"},"top_level_id":{"type":"string","minLength":1,"maxLength":32,"pattern":"^[0-9]+$"},"shape":{"type":"string","enum":["straight","dog_leg"]},"footprint_mm":{"type":"object","properties":{"x_mm":{"type":"number"},"y_mm":{"type":"number"},"width_mm":{"type":"number","minimum":1000,"maximum":30000},"depth_mm":{"type":"number","minimum":700,"maximum":30000}},"required":["x_mm","y_mm","width_mm","depth_mm"],"additionalProperties":false},"run_width_mm":{"type":"number","minimum":600,"maximum":3000},"tread_depth_mm":{"type":"number","minimum":220,"maximum":450},"riser_count":{"type":"integer","minimum":2,"maximum":80},"landing_gap_mm":{"type":"number","minimum":0,"maximum":1000},"rotation_degrees":{"type":"integer","enum":[0,90]},"coordinate_system":{"type":"string","enum":["project_internal_origin"]}},"required":["base_level_id","top_level_id","shape","footprint_mm","run_width_mm","tread_depth_mm","riser_count","coordinate_system"],"additionalProperties":false}""");
        return new object[]
        {
            DescribeTool("revit.create_model_curve", curveSchema.RootElement, false),
            DescribeTool("revit.create_detail_curve", detailCurveSchema.RootElement, false),
            DescribeTool("revit.modify_model_curve", modifyCurveSchema.RootElement, false),
            DescribeTool("revit.create_floor_plan", floorPlanSchema.RootElement, false),
            DescribeTool("revit.create_primitive_solid", primitiveSolidSchema.RootElement, false),
            DescribeTool("revit.apply_solid_feature", solidFeatureSchema.RootElement, false),
            DescribeTool("revit.create_stair", stairSchema.RootElement, false),
            DescribeTool("revit.create_mep_segment", mepSegmentSchema.RootElement, false),
            DescribeTool("revit.create_mep_route", mepRouteSchema.RootElement, false),
            DescribeTool("revit.inspect_mep_types", inspectSchema.RootElement, true),
            DescribeTool("revit.inspect_mep_openings", inspectMepOpeningsSchema.RootElement, true),
            DescribeTool("revit.inspect_mep_route_clearance", inspectMepRouteClearanceSchema.RootElement, true),
            DescribeTool("revit.create_mep_tee", mepTeeSchema.RootElement, false),
            DescribeTool("revit.inspect_mep_network", inspectMepNetworkSchema.RootElement, true),
            DescribeTool("revit.create_mep_schematic", mepSchema.RootElement, false),
            DescribeTool("revit.undo_native_action", undoSchema.RootElement, false),
            DescribeTool("revit.inspect_project", inspectSchema.RootElement, true),
            DescribeTool("revit.select_elements", selectSchema.RootElement, true)
        };
    }

    private static object DescribeTool(string id, JsonElement schema, bool readOnly) => new
    {
        host = "revit",
        tool_id = id,
        schema_version = SchemaVersion,
        schema = JsonSerializer.Deserialize<object>(schema.GetRawText()),
        schema_sha256 = HostHandoffStore.ComputeSchemaHash(schema),
        read_only = readOnly
    };

    internal static string Execute(UIApplication uiapp, JsonElement action)
    {
        Document document = uiapp.ActiveUIDocument?.Document
            ?? throw new InvalidOperationException("Open a Revit project before executing a native action.");
        string documentId = ReadString(action, "document_id");
        if (!string.Equals(ActiveDocumentId(document), documentId, StringComparison.Ordinal))
            throw new InvalidOperationException("The active Revit project changed after this action was approved. Refresh the host context.");
        string requestId = ReadString(action, "request_id");
        string operationId = ReadString(action, "operation_id");
        JsonElement arguments = action.GetProperty("arguments");
        string toolId = ReadString(action, "tool_id");

        return toolId switch
        {
            "revit.create_model_curve" => CreateModelCurve(uiapp, document, requestId, operationId, arguments),
            "revit.create_detail_curve" => CreateDetailCurve(uiapp, document, requestId, operationId, arguments),
            "revit.modify_model_curve" => ModifyModelCurve(uiapp, document, requestId, operationId, arguments),
            "revit.create_floor_plan" => CreateFloorPlan(uiapp, document, requestId, operationId, arguments),
            "revit.create_primitive_solid" => CreatePrimitiveSolid(uiapp, document, requestId, operationId, arguments),
            "revit.apply_solid_feature" => ApplySolidFeature(uiapp, document, requestId, operationId, arguments),
            "revit.create_stair" => CreateStair(uiapp, document, requestId, operationId, arguments),
            "revit.create_mep_segment" => CreateMepSegment(uiapp, document, requestId, operationId, arguments),
            "revit.create_mep_route" => CreateMepRoute(uiapp, document, requestId, operationId, arguments),
            "revit.inspect_mep_types" => InspectMepTypes(uiapp, document, requestId, operationId),
            "revit.inspect_mep_openings" => InspectMepOpenings(uiapp, document, requestId, operationId),
            "revit.inspect_mep_route_clearance" => InspectMepRouteClearance(uiapp, document, requestId, operationId, arguments),
            "revit.create_mep_tee" => CreateMepTee(uiapp, document, requestId, operationId, arguments),
            "revit.inspect_mep_network" => InspectMepNetwork(uiapp, document, requestId, operationId, arguments),
            "revit.create_mep_schematic" => CreateMepSchematic(uiapp, document, requestId, operationId, arguments),
            "revit.undo_native_action" => UndoNativeAction(uiapp, document, requestId, operationId, arguments),
            "revit.inspect_project" => InspectProject(uiapp, document, requestId, operationId),
            "revit.select_elements" => SelectElements(uiapp, document, requestId, operationId, arguments),
            _ => throw new InvalidOperationException("Revit does not implement the requested live tool: " + toolId)
        };
    }

    private static string CreateFloorPlan(UIApplication uiapp, Document document, string requestId, string operationId, JsonElement arguments)
    {
        string json = ReadString(arguments, "floor_plan_json");
        if (string.IsNullOrWhiteSpace(json))
            throw new InvalidDataException("The approved Revit floor-plan contract is empty.");
        using JsonDocument parsed = JsonDocument.Parse(json);
        IReadOnlyDictionary<string, object> receipt;
        if (parsed.RootElement.TryGetProperty("levels", out JsonElement levels) &&
            levels.ValueKind == JsonValueKind.Array && levels.GetArrayLength() > 1)
            receipt = FloorPlanBuilder.BuildMultiStorey(
                uiapp, json, userApproved: true, parentRequestId: requestId, parentOperationId: operationId);
        else
            receipt = FloorPlanBuilder.Build(uiapp, FloorPlanBuilder.FromContractJson(json), userApproved: true);
        string[] nativeIds = CollectElementIds(JsonSerializer.Serialize(receipt));
        if (nativeIds.Length == 0)
            throw new InvalidOperationException("Revit floor-plan builder returned no native ElementIds.");
        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId, host_id = "revit",
            host_version = uiapp.Application.VersionNumber, document_id = ActiveDocumentId(document),
            tool_id = "revit.create_floor_plan", status = "succeeded", verified = true,
            native_operation = "NextAI.Revit.FloorPlanBuilder native Revit Transaction/TransactionGroup",
            native_object_ids = nativeIds, builder_receipt = receipt,
            verification = new { element_ids_returned = nativeIds.Length, builder_transaction_committed = true },
            saved = document.IsModified == false, save_reopen = "not_performed"
        });
    }

    private static string ApplySolidFeature(UIApplication uiapp, Document document,
        string requestId, string operationId, JsonElement arguments)
    {
        if (ReadString(arguments, "units") != "mm" ||
            ReadString(arguments, "coordinate_system") != "project_internal_origin")
            throw new InvalidDataException("Revit solid features require millimetres in the project internal coordinate frame.");
        string operation = ReadString(arguments, "operation");
        if (operation is not ("boolean_union" or "boolean_subtract" or "boolean_intersect"))
            throw new InvalidDataException("Unsupported Revit solid feature operation: " + operation);
        if (!arguments.TryGetProperty("input_element_ids", out JsonElement rawIds) ||
            rawIds.ValueKind != JsonValueKind.Array ||
            rawIds.GetArrayLength() < 2 || rawIds.GetArrayLength() > 16)
            throw new InvalidDataException("Revit solid features require 2 to 16 existing DirectShape ElementIds.");
        if (operation != "boolean_union" && rawIds.GetArrayLength() != 2)
            throw new InvalidDataException(operation + " currently requires exactly two DirectShape inputs.");

        string[] inputIds = rawIds.EnumerateArray().Select(item => item.GetString() ?? "").ToArray();
        if (inputIds.Any(id => !long.TryParse(id, System.Globalization.NumberStyles.None,
                System.Globalization.CultureInfo.InvariantCulture, out _)) ||
            inputIds.Distinct(StringComparer.Ordinal).Count() != inputIds.Length)
            throw new InvalidDataException("Revit solid feature inputs must be unique decimal native ElementIds.");

        var sourceSolids = new List<Solid>();
        var sourceVolumesMm3 = new List<double>();
        foreach (string textId in inputIds)
        {
            long numericId = long.Parse(textId, System.Globalization.CultureInfo.InvariantCulture);
            Element element = document.GetElement(CreateElementId(numericId))
                ?? throw new InvalidOperationException("Revit solid feature input no longer exists: " + textId);
            if (element is not DirectShape)
                throw new InvalidOperationException("Revit general Boolean features currently accept only verified NextAI DirectShape inputs; semantic Walls/Floors/Families are not silently converted.");
            GeometryElement geometry = element.get_Geometry(new Options());
            Solid[] solids = geometry.OfType<Solid>()
                .Where(solid => solid.Faces.Size > 0 && solid.Volume > 0).ToArray();
            if (solids.Length != 1)
                throw new InvalidOperationException("Revit DirectShape input must contain exactly one positive-volume solid: " + textId);
            sourceSolids.Add(solids[0]);
            sourceVolumesMm3.Add(UnitUtils.ConvertFromInternalUnits(solids[0].Volume, UnitTypeId.CubicMillimeters));
        }

        Solid resultSolid = sourceSolids[0];
        for (int index = 1; index < sourceSolids.Count; index++)
        {
            BooleanOperationsType booleanType = operation switch
            {
                "boolean_union" => BooleanOperationsType.Union,
                "boolean_subtract" => BooleanOperationsType.Difference,
                "boolean_intersect" => BooleanOperationsType.Intersect,
                _ => throw new InvalidDataException("Unsupported Revit Boolean operation.")
            };
            resultSolid = BooleanOperationsUtils.ExecuteBooleanOperation(
                resultSolid, sourceSolids[index], booleanType);
            if (resultSolid is null || resultSolid.Faces.Size == 0 || resultSolid.Volume <= 0)
                throw new InvalidOperationException("Revit Boolean operation returned an empty result: " + operation);
        }
        double sourceResultVolumeMm3 = UnitUtils.ConvertFromInternalUnits(
            resultSolid.Volume, UnitTypeId.CubicMillimeters);
        if (!IsFinite(sourceResultVolumeMm3) || sourceResultVolumeMm3 <= 0)
            throw new InvalidOperationException("Revit Boolean result volume is not finite and positive.");
        if (operation == "boolean_subtract" &&
            Math.Abs(sourceResultVolumeMm3 - sourceVolumesMm3[0]) <= Math.Max(0.01, sourceVolumesMm3[0] * 1e-7))
            throw new InvalidOperationException("Revit subtraction did not change the base solid volume; the two inputs may not intersect.");

        ElementId resultId;
        string resultUniqueId;
        double persistedVolumeMm3;
        double[] boundsMm;
        using (Transaction transaction = new Transaction(document, "NextAI: create native Revit Boolean DirectShape"))
        {
            transaction.Start();
            DirectShape result = DirectShape.CreateElement(
                document, new ElementId(BuiltInCategory.OST_GenericModel));
            result.ApplicationId = "NextAI";
            result.ApplicationDataId = requestId;
            string label = ReadString(arguments, "label");
            result.SetName(label.Length > 0 ? label : "NextAI " + operation.Replace("_", " "));
            result.SetShape(new List<GeometryObject> { resultSolid });
            document.Regenerate();

            if (document.GetElement(result.Id) is not DirectShape persisted)
                throw new InvalidOperationException("Revit could not read back the Boolean DirectShape.");
            Solid[] readBack = persisted.get_Geometry(new Options()).OfType<Solid>()
                .Where(solid => solid.Faces.Size > 0 && solid.Volume > 0).ToArray();
            if (readBack.Length != 1)
                throw new InvalidOperationException("Revit Boolean DirectShape did not retain exactly one solid.");
            persistedVolumeMm3 = UnitUtils.ConvertFromInternalUnits(readBack[0].Volume, UnitTypeId.CubicMillimeters);
            if (!IsFinite(persistedVolumeMm3) ||
                Math.Abs(persistedVolumeMm3 - sourceResultVolumeMm3) > Math.Max(0.01, sourceResultVolumeMm3 * 1e-7))
                throw new InvalidOperationException("Persisted Revit Boolean geometry volume differs from its source solid.");
            BoundingBoxXYZ? box = persisted.get_BoundingBox(null);
            if (box is null)
                throw new InvalidOperationException("Revit Boolean DirectShape has no persisted bounding box.");
            boundsMm = new[]
            {
                UnitUtils.ConvertFromInternalUnits(box.Max.X - box.Min.X, UnitTypeId.Millimeters),
                UnitUtils.ConvertFromInternalUnits(box.Max.Y - box.Min.Y, UnitTypeId.Millimeters),
                UnitUtils.ConvertFromInternalUnits(box.Max.Z - box.Min.Z, UnitTypeId.Millimeters)
            };
            if (boundsMm.Any(value => !IsFinite(value) || value <= 0))
                throw new InvalidOperationException("Revit Boolean DirectShape has invalid persisted extents.");
            resultId = persisted.Id;
            resultUniqueId = persisted.UniqueId;
            transaction.Commit();
        }

        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId, host_id = "revit",
            host_version = uiapp.Application.VersionNumber, document_id = ActiveDocumentId(document),
            tool_id = "revit.apply_solid_feature", status = "succeeded", verified = true,
            native_operation = "Autodesk.Revit.DB.BooleanOperationsUtils.ExecuteBooleanOperation on native DirectShape geometry",
            native_object_ids = new[] { resultId.ToString() },
            native_unique_ids = new[] { resultUniqueId },
            source_native_object_ids = inputIds,
            geometry = new
            {
                operation, units = "mm",
                bounding_box_mm = new { x = boundsMm[0], y = boundsMm[1], z = boundsMm[2] },
                volume_mm3 = persistedVolumeMm3, input_count = inputIds.Length,
                category = "OST_GenericModel", semantic_family_instance = false
            },
            verification = new
            {
                native_boolean_result_read_back = true,
                source_shapes_preserved = true,
                persisted_volume_matches_memory = true,
                positive_bounding_box = true
            },
            limitations = new[]
            {
                "Inputs must be DirectShape objects; semantic Revit Walls/Floors/Families and connected MEP systems are not implicitly converted.",
                "The result is a Generic Model DirectShape, not a parametric family or certified design."
            },
            saved = document.IsModified == false, save_reopen = "not_performed"
        });
    }

    private static string CreatePrimitiveSolid(UIApplication uiapp, Document document,
        string requestId, string operationId, JsonElement arguments)
    {
        if (ReadString(arguments, "units") != "mm" ||
            ReadString(arguments, "coordinate_system") != "project_internal_origin")
            throw new InvalidDataException("Revit primitive solid coordinates must be millimetres from the project internal origin.");
        string primitive = ReadString(arguments, "primitive");
        string label = ReadString(arguments, "label");
        Solid nativeSolid;
        double expectedVolumeMm3;
        if (primitive == "box")
        {
            XYZ center = ToInternal(ReadPoint(arguments.GetProperty("center_mm")));
            XYZ sizeMm = ReadPoint(arguments.GetProperty("size_mm"));
            if (sizeMm.X <= 0 || sizeMm.Y <= 0 || sizeMm.Z <= 0)
                throw new InvalidDataException("Revit box dimensions must all be positive.");
            double x = UnitUtils.ConvertToInternalUnits(sizeMm.X, UnitTypeId.Millimeters);
            double y = UnitUtils.ConvertToInternalUnits(sizeMm.Y, UnitTypeId.Millimeters);
            double z = UnitUtils.ConvertToInternalUnits(sizeMm.Z, UnitTypeId.Millimeters);
            double halfX = x / 2.0, halfY = y / 2.0;
            double baseZ = center.Z - z / 2.0;
            XYZ p1 = new(center.X - halfX, center.Y - halfY, baseZ);
            XYZ p2 = new(center.X + halfX, center.Y - halfY, baseZ);
            XYZ p3 = new(center.X + halfX, center.Y + halfY, baseZ);
            XYZ p4 = new(center.X - halfX, center.Y + halfY, baseZ);
            var loop = new CurveLoop();
            loop.Append(Autodesk.Revit.DB.Line.CreateBound(p1, p2));
            loop.Append(Autodesk.Revit.DB.Line.CreateBound(p2, p3));
            loop.Append(Autodesk.Revit.DB.Line.CreateBound(p3, p4));
            loop.Append(Autodesk.Revit.DB.Line.CreateBound(p4, p1));
            nativeSolid = GeometryCreationUtilities.CreateExtrusionGeometry(
                new List<CurveLoop> { loop }, XYZ.BasisZ, z);
            expectedVolumeMm3 = sizeMm.X * sizeMm.Y * sizeMm.Z;
        }
        else if (primitive == "cylinder")
        {
            XYZ baseCenter = ToInternal(ReadPoint(arguments.GetProperty("base_center_mm")));
            XYZ axisMm = ReadPoint(arguments.GetProperty("axis_mm"));
            if (axisMm.GetLength() <= 1e-9)
                throw new InvalidDataException("Revit cylinder axis cannot be the zero vector.");
            XYZ axis = axisMm.Normalize();
            double radiusMm = RequiredFinite(arguments, "radius_mm", 0.001, 1000000);
            double heightMm = RequiredFinite(arguments, "height_mm", 0.001, 1000000);
            double radius = UnitUtils.ConvertToInternalUnits(radiusMm, UnitTypeId.Millimeters);
            double height = UnitUtils.ConvertToInternalUnits(heightMm, UnitTypeId.Millimeters);
            XYZ reference = Math.Abs(axis.DotProduct(XYZ.BasisZ)) < 0.95 ? XYZ.BasisZ : XYZ.BasisX;
            XYZ xAxis = axis.CrossProduct(reference).Normalize();
            XYZ yAxis = axis.CrossProduct(xAxis).Normalize();
            var loop = new CurveLoop();
            loop.Append(Arc.Create(baseCenter, radius, 0, Math.PI, xAxis, yAxis));
            loop.Append(Arc.Create(baseCenter, radius, Math.PI, 2 * Math.PI, xAxis, yAxis));
            nativeSolid = GeometryCreationUtilities.CreateExtrusionGeometry(
                new List<CurveLoop> { loop }, axis, height);
            expectedVolumeMm3 = Math.PI * radiusMm * radiusMm * heightMm;
        }
        else
        {
            throw new InvalidDataException("Revit DirectShape primitive supports box and cylinder. Use semantic Revit families or another live native tool for other geometry.");
        }

        if (nativeSolid is null || nativeSolid.Faces.Size == 0 || nativeSolid.Volume <= 0 ||
            double.IsNaN(nativeSolid.Volume) || double.IsInfinity(nativeSolid.Volume))
            throw new InvalidOperationException("Revit geometry kernel did not create one valid positive-volume primitive solid.");
        double sourceVolumeMm3 = UnitUtils.ConvertFromInternalUnits(
            nativeSolid.Volume, UnitTypeId.CubicMillimeters);
        if (Math.Abs(sourceVolumeMm3 - expectedVolumeMm3) > Math.Max(0.01, expectedVolumeMm3 * 1e-5))
            throw new InvalidOperationException("Revit in-memory primitive volume differs from its analytic dimensions: " +
                JsonSerializer.Serialize(new { primitive, expectedVolumeMm3, sourceVolumeMm3 }));

        ElementId nativeId;
        string uniqueId;
        double persistedVolumeMm3;
        double[] boundsMm;
        using (Transaction transaction = new Transaction(document, "NextAI: create native Revit DirectShape primitive"))
        {
            transaction.Start();
            DirectShape directShape = DirectShape.CreateElement(
                document, new ElementId(BuiltInCategory.OST_GenericModel));
            directShape.ApplicationId = "NextAI";
            directShape.ApplicationDataId = requestId;
            directShape.SetName(string.IsNullOrWhiteSpace(label) ? "NextAI " + primitive : label);
            directShape.SetShape(new List<GeometryObject> { nativeSolid });
            document.Regenerate();

            Element? persisted = document.GetElement(directShape.Id);
            if (persisted is not DirectShape persistedShape)
                throw new InvalidOperationException("Revit could not read back the native DirectShape primitive.");
            GeometryElement geometry = persistedShape.get_Geometry(new Options());
            Solid[] readBackSolids = geometry.OfType<Solid>()
                .Where(solid => solid.Faces.Size > 0 && solid.Volume > 0).ToArray();
            if (readBackSolids.Length != 1)
                throw new InvalidOperationException("Revit DirectShape read-back did not contain exactly one positive-volume native solid.");
            persistedVolumeMm3 = UnitUtils.ConvertFromInternalUnits(
                readBackSolids[0].Volume, UnitTypeId.CubicMillimeters);
            if (Math.Abs(persistedVolumeMm3 - expectedVolumeMm3) > Math.Max(0.01, expectedVolumeMm3 * 1e-5))
                throw new InvalidOperationException("Persisted Revit DirectShape volume differs from its analytic primitive dimensions.");
            BoundingBoxXYZ? box = persistedShape.get_BoundingBox(null);
            if (box is null)
                throw new InvalidOperationException("Revit DirectShape did not return a persisted bounding box.");
            boundsMm = new[]
            {
                UnitUtils.ConvertFromInternalUnits(box.Max.X - box.Min.X, UnitTypeId.Millimeters),
                UnitUtils.ConvertFromInternalUnits(box.Max.Y - box.Min.Y, UnitTypeId.Millimeters),
                UnitUtils.ConvertFromInternalUnits(box.Max.Z - box.Min.Z, UnitTypeId.Millimeters)
            };
            if (boundsMm.Any(value => double.IsNaN(value) || double.IsInfinity(value) || value <= 0))
                throw new InvalidOperationException("Persisted Revit DirectShape returned invalid geometric extents.");
            nativeId = persistedShape.Id;
            uniqueId = persistedShape.UniqueId;
            transaction.Commit();
        }

        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId, host_id = "revit",
            host_version = uiapp.Application.VersionNumber, document_id = ActiveDocumentId(document),
            tool_id = "revit.create_primitive_solid", status = "succeeded", verified = true,
            native_operation = "Autodesk.Revit.DB.DirectShape Generic Model with GeometryCreationUtilities native solid",
            native_object_ids = new[] { nativeId.ToString() },
            native_unique_ids = new[] { uniqueId },
            geometry = new
            {
                primitive, units = "mm",
                bounding_box_mm = new { x = boundsMm[0], y = boundsMm[1], z = boundsMm[2] },
                volume_mm3 = persistedVolumeMm3, expected_volume_mm3 = expectedVolumeMm3,
                category = "OST_GenericModel", semantic_family_instance = false
            },
            verification = new
            {
                direct_shape_read_back = true, one_native_solid = true,
                persisted_analytic_volume_match = true, positive_bounding_box = true
            },
            limitations = new[]
            {
                "This operation creates a native Revit DirectShape in the Generic Models category, not a parametric family or semantic wall/floor/MEP element.",
                "Supported shapes in this action are box and cylinder; other Revit geometry must use exact live native tools or semantic builders."
            },
            saved = document.IsModified == false, save_reopen = "not_performed"
        });
    }

    internal static string CreateApprovedMultiStoreyStair(
        UIApplication uiapp, Document document, string requestId, string operationId, JsonElement arguments)
        => CreateStair(uiapp, document, requestId, operationId, arguments);

    private static string CreateStair(UIApplication uiapp, Document document,
        string requestId, string operationId, JsonElement arguments)
    {
        if (ReadString(arguments, "coordinate_system") != "project_internal_origin")
            throw new InvalidDataException("Revit stair footprint coordinates must be millimetres from the project internal origin.");
        string baseLevelText = ReadString(arguments, "base_level_id");
        string topLevelText = ReadString(arguments, "top_level_id");
        if (!long.TryParse(baseLevelText, System.Globalization.NumberStyles.None,
                System.Globalization.CultureInfo.InvariantCulture, out long baseLevelValue) ||
            !long.TryParse(topLevelText, System.Globalization.NumberStyles.None,
                System.Globalization.CultureInfo.InvariantCulture, out long topLevelValue))
            throw new InvalidDataException("Revit stair level IDs must be exact decimal native ElementIds.");

        Level baseLevel = document.GetElement(CreateElementId(baseLevelValue)) as Level
            ?? throw new InvalidOperationException("The requested Revit base level no longer exists.");
        Level topLevel = document.GetElement(CreateElementId(topLevelValue)) as Level
            ?? throw new InvalidOperationException("The requested Revit top level no longer exists.");
        if (topLevel.Elevation <= baseLevel.Elevation + 1e-6)
            throw new InvalidDataException("The Revit stair top level must be above its base level.");

        string shape = ReadString(arguments, "shape");
        if (shape is not ("straight" or "dog_leg"))
            throw new InvalidDataException("Only straight and dog-leg native Revit stair layouts are supported by this action.");

        JsonElement footprint = arguments.GetProperty("footprint_mm");
        double xMm = RequiredFinite(footprint, "x_mm", -1000000, 1000000);
        double yMm = RequiredFinite(footprint, "y_mm", -1000000, 1000000);
        double footprintWidthMm = RequiredFinite(footprint, "width_mm", 1000, 30000);
        double footprintDepthMm = RequiredFinite(footprint, "depth_mm", 700, 30000);
        double runWidthMm = RequiredFinite(arguments, "run_width_mm", 600, 3000);
        double treadDepthMm = RequiredFinite(arguments, "tread_depth_mm", 220, 450);
        int riserCount = arguments.GetProperty("riser_count").GetInt32();
        if (riserCount < 2 || riserCount > 80)
            throw new InvalidDataException("Revit stair riser_count must be between 2 and 80.");
        double landingGapMm = arguments.TryGetProperty("landing_gap_mm", out JsonElement gapNode)
            ? gapNode.GetDouble() : 0;
        if (double.IsNaN(landingGapMm) || double.IsInfinity(landingGapMm) ||
            landingGapMm < 0 || landingGapMm > 1000)
            throw new InvalidDataException("The dog-leg centre gap must be a finite value from 0 to 1000 mm.");

        if (shape == "dog_leg" && (riserCount < 4 || riserCount % 2 != 0))
            throw new InvalidDataException("A dog-leg Revit stair requires an even riser count of at least four so both flights can be balanced.");

        double riseMm = UnitUtils.ConvertFromInternalUnits(
            topLevel.Elevation - baseLevel.Elevation, UnitTypeId.Millimeters);
        double riserHeightMm = riseMm / riserCount;
        if (riserHeightMm < 100 || riserHeightMm > 250)
            throw new InvalidDataException(
                $"The requested level rise gives {riserHeightMm:F1} mm per riser. Adjust the confirmed riser count; this geometric range check is not a building-code compliance assessment.");

        int risersPerRun = shape == "dog_leg" ? riserCount / 2 : riserCount;
        double runLengthMm = Math.Max(0, risersPerRun - 1) * treadDepthMm;
        int rotationDegrees = arguments.TryGetProperty("rotation_degrees", out JsonElement rotationNode)
            ? rotationNode.GetInt32() : 0;
        if (rotationDegrees is not (0 or 90))
            throw new InvalidDataException("Revit native stair rotation_degrees must be 0 or 90.");
        bool runAlongX = rotationDegrees == 0;
        double requiredWidthMm = runAlongX
            ? runLengthMm + runWidthMm
            : (shape == "dog_leg" ? 2 * runWidthMm + landingGapMm : runWidthMm);
        double requiredDepthMm = runAlongX
            ? (shape == "dog_leg" ? 2 * runWidthMm + landingGapMm : runWidthMm)
            : runLengthMm + runWidthMm;
        if (footprintWidthMm + 1e-6 < requiredWidthMm ||
            footprintDepthMm + 1e-6 < requiredDepthMm)
            throw new InvalidDataException(
                $"The stairwell footprint is too small for the requested native {shape} stair at {rotationDegrees} degrees. Required minimum: {requiredWidthMm:F0} × {requiredDepthMm:F0} mm; supplied: {footprintWidthMm:F0} × {footprintDepthMm:F0} mm.");

        double internalRunWidth = UnitUtils.ConvertToInternalUnits(runWidthMm, UnitTypeId.Millimeters);
        double internalTreadDepth = UnitUtils.ConvertToInternalUnits(treadDepthMm, UnitTypeId.Millimeters);
        double internalX = UnitUtils.ConvertToInternalUnits(xMm, UnitTypeId.Millimeters);
        double internalY = UnitUtils.ConvertToInternalUnits(yMm, UnitTypeId.Millimeters);
        double internalRunLength = UnitUtils.ConvertToInternalUnits(runLengthMm, UnitTypeId.Millimeters);

        ElementId stairsId;
        string[] runIds;
        string[] landingIds;
        string[] runUniqueIds;
        string[] landingUniqueIds;
        double actualRiserHeight;
        double actualTreadDepth;
        int actualRisers;
        using (StairsEditScope stairsScope = new StairsEditScope(document, "NextAI: create native 3D Revit stair"))
        {
            try
            {
                stairsId = stairsScope.Start(baseLevel.Id, topLevel.Id);
                if (document.GetElement(stairsId) is not Stairs stairs)
                    throw new InvalidOperationException("Revit did not create a native Stairs parent element.");

                using (Transaction transaction = new Transaction(document, "NextAI: add native Revit stair runs and landing"))
                {
                    transaction.Start();
                    try
                    {
                        stairs.DesiredRisersNumber = riserCount;
                        stairs.ActualTreadDepth = internalTreadDepth;
                        double axisX = runAlongX ? 1.0 : 0.0;
                        double axisY = runAlongX ? 0.0 : 1.0;
                        double crossX = runAlongX ? 0.0 : 1.0;
                        double crossY = runAlongX ? 1.0 : 0.0;
                        XYZ firstStart = new(
                            internalX + crossX * internalRunWidth / 2,
                            internalY + crossY * internalRunWidth / 2,
                            baseLevel.Elevation);
                        XYZ firstEnd = new(
                            firstStart.X + axisX * internalRunLength,
                            firstStart.Y + axisY * internalRunLength,
                            baseLevel.Elevation);
                        StairsRun firstRun = StairsRun.CreateStraightRun(
                            document, stairsId, Autodesk.Revit.DB.Line.CreateBound(firstStart, firstEnd),
                            StairsRunJustification.Center);
                        firstRun.ActualRunWidth = internalRunWidth;
                        document.Regenerate();

                        var runElements = new List<StairsRun> { firstRun };
                        var landingElements = new List<ElementId>();
                        if (shape == "dog_leg")
                        {
                            double flightOffset = internalRunWidth +
                                UnitUtils.ConvertToInternalUnits(landingGapMm, UnitTypeId.Millimeters);
                            XYZ secondStart = new(
                                firstEnd.X + crossX * flightOffset,
                                firstEnd.Y + crossY * flightOffset,
                                firstRun.TopElevation);
                            XYZ secondEnd = new(
                                firstStart.X + crossX * flightOffset,
                                firstStart.Y + crossY * flightOffset,
                                firstRun.TopElevation);
                            StairsRun secondRun = StairsRun.CreateStraightRun(
                                document, stairsId, Autodesk.Revit.DB.Line.CreateBound(secondStart, secondEnd),
                                StairsRunJustification.Center);
                            secondRun.ActualRunWidth = internalRunWidth;
                            document.Regenerate();

                            if (!StairsLanding.CanCreateAutomaticLanding(document, firstRun.Id, secondRun.Id))
                                throw new InvalidOperationException("Revit cannot create a native half-turn landing between the proposed dog-leg runs. The stair was cancelled; revise the flight position or footprint.");
                            landingElements.AddRange(StairsLanding.CreateAutomaticLanding(
                                document, firstRun.Id, secondRun.Id));
                            if (landingElements.Count == 0)
                                throw new InvalidOperationException("Revit returned no automatic landing for the dog-leg stair.");
                            runElements.Add(secondRun);
                        }

                        document.Regenerate();
                        actualRisers = stairs.ActualRisersNumber;
                        if (actualRisers != riserCount)
                            throw new InvalidOperationException(
                                $"Revit generated {actualRisers} risers, not the requested {riserCount}. The stair edit scope was cancelled to avoid leaving incomplete geometry.");
                        if (runElements.Sum(run => run.ActualRisersNumber) < riserCount)
                            throw new InvalidOperationException("Revit stair runs do not contain the complete requested riser count.");

                        runIds = runElements.Select(run => run.Id.ToString()).ToArray();
                        landingIds = landingElements.Select(id => id.ToString()).ToArray();
                        runUniqueIds = runElements.Select(run => run.UniqueId).ToArray();
                        landingUniqueIds = landingElements.Select(id => document.GetElement(id)?.UniqueId ?? string.Empty).ToArray();
                        actualRiserHeight = stairs.ActualRiserHeight;
                        actualTreadDepth = stairs.ActualTreadDepth;
                        transaction.Commit();
                    }
                    catch
                    {
                        if (transaction.GetStatus() == TransactionStatus.Started)
                            transaction.RollBack();
                        throw;
                    }
                }
                stairsScope.Commit(new RollBackOnFailureStairPreprocessor());
            }
            catch
            {
                if (stairsScope.IsActive)
                    stairsScope.Cancel();
                throw;
            }
        }

        Stairs persistedStairs;
        string[] persistedRunIds;
        string[] persistedLandingIds;
        string[] persistedRunUniqueIds;
        string[] persistedLandingUniqueIds;
        object[] runReadBack;
        object[] landingReadBack;

        void DeleteUnverifiedStair()
        {
            var componentIds = new HashSet<ElementId> { stairsId };
            foreach (string value in runIds.Concat(landingIds))
            {
                if (!long.TryParse(value, System.Globalization.NumberStyles.None,
                    System.Globalization.CultureInfo.InvariantCulture, out long numeric))
                    throw new InvalidDataException("A Revit stair component ID is invalid during cleanup: " + value);
                componentIds.Add(CreateElementId(numeric));
            }

            using (Transaction cleanup = new Transaction(document, "NextAI: remove stair after failed verification"))
            {
                cleanup.Start();
                if (document.GetElement(stairsId) is not null)
                    document.Delete(stairsId);
                ElementId[] orphanedComponents = componentIds
                    .Where(id => id != stairsId && document.GetElement(id) is not null)
                    .ToArray();
                if (orphanedComponents.Length > 0)
                    document.Delete(orphanedComponents);
                document.Regenerate();
                cleanup.Commit();
            }

            ElementId[] remaining = componentIds.Where(id => document.GetElement(id) is not null).ToArray();
            if (remaining.Length > 0)
                throw new InvalidOperationException(
                    "Revit failed to remove every unverified stair parent/run/landing element: " +
                    string.Join(", ", remaining.Select(id => id.ToString())));
        }

        try
        {
            persistedStairs = document.GetElement(stairsId) as Stairs
                ?? throw new InvalidOperationException("The Revit Stairs parent was not retained after the native stair edit scope committed.");
            persistedRunIds = persistedStairs.GetStairsRuns().Select(id => id.ToString()).ToArray();
            persistedLandingIds = persistedStairs.GetStairsLandings().Select(id => id.ToString()).ToArray();

            if (persistedRunIds.Length != runIds.Length ||
                !new HashSet<string>(persistedRunIds, StringComparer.Ordinal)
                    .SetEquals(runIds) ||
                persistedLandingIds.Length != landingIds.Length ||
                !new HashSet<string>(persistedLandingIds, StringComparer.Ordinal)
                    .SetEquals(landingIds) ||
                persistedStairs.ActualRisersNumber != riserCount)
                throw new InvalidOperationException(
                    "The committed Revit Stairs element did not retain the exact run/landing IDs and requested parent riser count.");

            var persistedRuns = new List<StairsRun>();
            foreach (string value in persistedRunIds)
            {
                if (!long.TryParse(value, System.Globalization.NumberStyles.None,
                    System.Globalization.CultureInfo.InvariantCulture, out long numeric))
                    throw new InvalidDataException("A persisted Revit stair run ID is invalid: " + value);
                StairsRun run = document.GetElement(CreateElementId(numeric)) as StairsRun
                    ?? throw new InvalidOperationException("Revit did not retain stair run component " + value + ".");
                double actualWidthMm = UnitUtils.ConvertFromInternalUnits(
                    run.ActualRunWidth, UnitTypeId.Millimeters);
                double baseElevationMm = UnitUtils.ConvertFromInternalUnits(
                    run.BaseElevation, UnitTypeId.Millimeters);
                double topElevationMm = UnitUtils.ConvertFromInternalUnits(
                    run.TopElevation, UnitTypeId.Millimeters);
                if (run.ActualRisersNumber <= 0 || run.ActualTreadsNumber <= 0 ||
                    double.IsNaN(actualWidthMm) || double.IsInfinity(actualWidthMm) ||
                    Math.Abs(actualWidthMm - runWidthMm) > 1.0 ||
                    double.IsNaN(baseElevationMm) || double.IsInfinity(baseElevationMm) ||
                    double.IsNaN(topElevationMm) || double.IsInfinity(topElevationMm) ||
                    topElevationMm <= baseElevationMm)
                    throw new InvalidOperationException(
                        "Revit stair run " + value + " failed post-commit width/riser/tread/elevation read-back.");
                persistedRuns.Add(run);
            }

            persistedRunUniqueIds = persistedRuns.Select(run => run.UniqueId).ToArray();
            if (!new HashSet<string>(persistedRunUniqueIds, StringComparer.Ordinal)
                .SetEquals(runUniqueIds))
                throw new InvalidOperationException("Revit stair run UniqueIds changed between the committed edit scope and read-back.");

            int verifiedRunRisers = persistedRuns.Sum(run => run.ActualRisersNumber);
            if (verifiedRunRisers < riserCount ||
                (shape == "dog_leg" && persistedRuns.Count != 2))
                throw new InvalidOperationException(
                    "Revit stair run read-back does not cover the requested risers or the two-flight dog-leg structure.");

            var persistedLandings = new List<StairsLanding>();
            foreach (string value in persistedLandingIds)
            {
                if (!long.TryParse(value, System.Globalization.NumberStyles.None,
                    System.Globalization.CultureInfo.InvariantCulture, out long numeric))
                    throw new InvalidDataException("A persisted Revit stair landing ID is invalid: " + value);
                StairsLanding landing = document.GetElement(CreateElementId(numeric)) as StairsLanding
                    ?? throw new InvalidOperationException("Revit did not retain stair landing component " + value + ".");
                double thicknessMm = UnitUtils.ConvertFromInternalUnits(
                    landing.Thickness, UnitTypeId.Millimeters);
                double baseElevationMm = UnitUtils.ConvertFromInternalUnits(
                    landing.BaseElevation, UnitTypeId.Millimeters);
                Stairs? landingParent = landing.GetStairs();
                if (landingParent is null || !landingParent.Id.Equals(persistedStairs.Id) ||
                    !IsFinite(thicknessMm) || thicknessMm <= 0 ||
                    !IsFinite(baseElevationMm) ||
                    (shape == "dog_leg" && !landing.IsAutomaticLanding))
                    throw new InvalidOperationException(
                        "Revit stair landing " + value + " failed parent/automatic-landing/thickness read-back.");
                persistedLandings.Add(landing);
            }

            if (shape == "dog_leg" && persistedLandings.Count == 0)
                throw new InvalidOperationException("The committed Revit dog-leg stair has no read-back landing component.");

            persistedLandingUniqueIds = persistedLandings.Select(landing => landing.UniqueId).ToArray();
            if (!new HashSet<string>(persistedLandingUniqueIds, StringComparer.Ordinal)
                .SetEquals(landingUniqueIds))
                throw new InvalidOperationException("Revit stair landing UniqueIds changed between the committed edit scope and read-back.");

            runReadBack = persistedRuns.Select(run => (object)new
            {
                element_id = run.Id.ToString(),
                unique_id = run.UniqueId,
                actual_risers = run.ActualRisersNumber,
                actual_treads = run.ActualTreadsNumber,
                actual_run_width_mm = UnitUtils.ConvertFromInternalUnits(
                    run.ActualRunWidth, UnitTypeId.Millimeters),
                base_elevation_relative_to_stairs_mm = UnitUtils.ConvertFromInternalUnits(
                    run.BaseElevation, UnitTypeId.Millimeters),
                top_elevation_relative_to_stairs_mm = UnitUtils.ConvertFromInternalUnits(
                    run.TopElevation, UnitTypeId.Millimeters)
            }).ToArray();
            landingReadBack = persistedLandings.Select(landing => (object)new
            {
                element_id = landing.Id.ToString(),
                unique_id = landing.UniqueId,
                is_automatic = landing.IsAutomaticLanding,
                thickness_mm = UnitUtils.ConvertFromInternalUnits(
                    landing.Thickness, UnitTypeId.Millimeters),
                base_elevation_relative_to_stairs_mm = UnitUtils.ConvertFromInternalUnits(
                    landing.BaseElevation, UnitTypeId.Millimeters),
                parent_stairs_element_id = landing.GetStairs().Id.ToString()
            }).ToArray();
        }
        catch (Exception verificationError)
        {
            try
            {
                DeleteUnverifiedStair();
            }
            catch (Exception cleanupError)
            {
                throw new AggregateException(
                    "Revit stair read-back failed and cleanup could not prove removal of every generated component.",
                    verificationError, cleanupError);
            }
            throw new InvalidOperationException(
                "Revit stair read-back failed; the generated stair was removed instead of returning an unverified success receipt.",
                verificationError);
        }

        return JsonSerializer.Serialize(new
        {
            request_id = requestId,
            operation_id = operationId,
            host_id = "revit",
            host_version = uiapp.Application.VersionNumber,
            document_id = ActiveDocumentId(document),
            tool_id = "revit.create_stair",
            status = "succeeded",
            verified = true,
            native_operation = "Autodesk.Revit.DB.Architecture.Stairs built with StairsEditScope, native StairsRun components and automatic StairsLanding",
            native_object_ids = new[] { persistedStairs.Id.ToString() },
            native_unique_ids = new[] { persistedStairs.UniqueId },
            run_element_ids = persistedRunIds,
            run_unique_ids = persistedRunUniqueIds,
            landing_element_ids = persistedLandingIds,
            landing_unique_ids = persistedLandingUniqueIds,
            run_components = runReadBack,
            landing_components = landingReadBack,
            shape,
            levels = new { base_level_id = baseLevel.Id.ToString(), top_level_id = topLevel.Id.ToString() },
            geometry = new
            {
                footprint_mm = new { x_mm = xMm, y_mm = yMm, width_mm = footprintWidthMm, depth_mm = footprintDepthMm },
                rotation_degrees = rotationDegrees,
                run_width_mm = UnitUtils.ConvertFromInternalUnits(internalRunWidth, UnitTypeId.Millimeters),
                tread_depth_mm = UnitUtils.ConvertFromInternalUnits(actualTreadDepth, UnitTypeId.Millimeters),
                riser_count = actualRisers,
                actual_riser_height_mm = UnitUtils.ConvertFromInternalUnits(actualRiserHeight, UnitTypeId.Millimeters),
                floor_to_floor_rise_mm = riseMm
            },
            verification = new
            {
                stairs_parent_read_back = true,
                run_component_ids_match_scope_receipt = true,
                run_geometry_read_back = true,
                run_width_matches_request = true,
                total_run_risers_cover_parent = true,
                native_run_count = persistedRunIds.Length,
                landing_component_ids_match_scope_receipt = true,
                landing_parent_relationships_read_back = true,
                landing_geometry_read_back = true,
                native_landing_count = persistedLandingIds.Length,
                requested_riser_count_matches = actualRisers == riserCount,
                dog_leg_has_two_native_runs = shape != "dog_leg" || persistedRunIds.Length == 2,
                dog_leg_has_automatic_native_landing = shape != "dog_leg" || landingReadBack.Length > 0
            },
            saved = false,
            save_reopen = "not_performed"
        });
    }

    private static bool IsFinite(double value) =>
        !double.IsNaN(value) && !double.IsInfinity(value);

    private static double RequiredFinite(JsonElement value, string property, double minimum, double maximum)
    {
        if (value.ValueKind != JsonValueKind.Object ||
            !value.TryGetProperty(property, out JsonElement node) ||
            node.ValueKind != JsonValueKind.Number ||
            !node.TryGetDouble(out double result) ||
            double.IsNaN(result) || double.IsInfinity(result) ||
            result < minimum || result > maximum)
            throw new InvalidDataException($"{property} must be a finite number between {minimum:g} and {maximum:g}.");
        return result;
    }

    private static string InspectMepTypes(UIApplication uiapp, Document document, string requestId, string operationId)
    {
        var levels = new FilteredElementCollector(document)
            .OfClass(typeof(Level)).Cast<Level>()
            .OrderBy(level => level.Elevation)
            .Select(level => new
            {
                id = level.Id.ToString(),
                unique_id = level.UniqueId,
                name = level.Name,
                elevation_mm = UnitUtils.ConvertFromInternalUnits(level.Elevation, UnitTypeId.Millimeters)
            }).ToArray();
        var pipeTypes = new FilteredElementCollector(document)
            .OfClass(typeof(PipeType)).Cast<PipeType>()
            .OrderBy(type => type.Name, StringComparer.OrdinalIgnoreCase)
            .Select(type => new { id = type.Id.ToString(), unique_id = type.UniqueId, name = type.Name }).ToArray();
        var ductTypes = new FilteredElementCollector(document)
            .OfClass(typeof(DuctType)).Cast<DuctType>()
            .OrderBy(type => type.Name, StringComparer.OrdinalIgnoreCase)
            .Select(type => new { id = type.Id.ToString(), unique_id = type.UniqueId, name = type.Name }).ToArray();
        var conduitTypes = new FilteredElementCollector(document)
            .OfClass(typeof(ConduitType)).Cast<ConduitType>()
            .OrderBy(type => type.Name, StringComparer.OrdinalIgnoreCase)
            .Select(type => new
            {
                id = type.Id.ToString(), unique_id = type.UniqueId, name = type.Name,
                is_with_fitting = type.IsWithFitting
            }).ToArray();
        var cableTrayTypes = new FilteredElementCollector(document)
            .OfClass(typeof(CableTrayType)).Cast<CableTrayType>()
            .OrderBy(type => type.Name, StringComparer.OrdinalIgnoreCase)
            .Select(type => new
            {
                id = type.Id.ToString(), unique_id = type.UniqueId, name = type.Name,
                is_with_fitting = type.IsWithFitting
            }).ToArray();
        var pipeSystems = new FilteredElementCollector(document)
            .OfClass(typeof(PipingSystemType)).Cast<PipingSystemType>()
            .OrderBy(type => type.Name, StringComparer.OrdinalIgnoreCase)
            .Select(type => new { id = type.Id.ToString(), unique_id = type.UniqueId, name = type.Name }).ToArray();
        var ductSystems = new FilteredElementCollector(document)
            .OfClass(typeof(MechanicalSystemType)).Cast<MechanicalSystemType>()
            .OrderBy(type => type.Name, StringComparer.OrdinalIgnoreCase)
            .Select(type => new { id = type.Id.ToString(), unique_id = type.UniqueId, name = type.Name }).ToArray();

        // Expose only physical end connectors on native curves and MEP family
        // instances. The IDs and coordinate frame are read from this active
        // document; consumers must echo them back rather than infer endpoints.
        const int connectorInventoryLimit = 2000;
        var mepConnectorInventory = new List<object>();
        bool connectorInventoryTruncated = false;
        IEnumerable<Element> connectorOwners = new FilteredElementCollector(document)
            .OfClass(typeof(MEPCurve)).Cast<Element>()
            .Concat(new FilteredElementCollector(document)
                .OfClass(typeof(FamilyInstance)).Cast<Element>())
            .OrderBy(owner => owner.Id.ToString(), StringComparer.Ordinal);
        foreach (Element owner in connectorOwners)
        {
            ConnectorManager? manager = GetMepConnectorManager(owner);
            if (manager is null) continue;
            foreach (Connector connector in manager.Connectors.Cast<Connector>()
                .Where(item => item.ConnectorType == ConnectorType.End)
                .Where(item => item.Domain is Domain.DomainPiping or Domain.DomainHvac or Domain.DomainCableTrayConduit)
                .OrderBy(item => item.Id))
            {
                if (mepConnectorInventory.Count >= connectorInventoryLimit)
                {
                    connectorInventoryTruncated = true;
                    break;
                }
                XYZ originMm = new XYZ(
                    UnitUtils.ConvertFromInternalUnits(connector.Origin.X, UnitTypeId.Millimeters),
                    UnitUtils.ConvertFromInternalUnits(connector.Origin.Y, UnitTypeId.Millimeters),
                    UnitUtils.ConvertFromInternalUnits(connector.Origin.Z, UnitTypeId.Millimeters));
                XYZ basisZ = connector.CoordinateSystem.BasisZ.Normalize();
                mepConnectorInventory.Add(new
                {
                    owner_element_id = owner.Id.ToString(),
                    owner_unique_id = owner.UniqueId,
                    owner_category = owner.Category?.Name ?? string.Empty,
                    owner_name = owner.Name,
                    connector_id = connector.Id,
                    connector_type = connector.ConnectorType.ToString(),
                    domain = connector.Domain.ToString(),
                    shape = connector.Shape.ToString(),
                    is_connected = connector.IsConnected,
                    origin_mm = new[] { originMm.X, originMm.Y, originMm.Z },
                    expected_basis_z = new[] { basisZ.X, basisZ.Y, basisZ.Z }
                });
            }
            if (connectorInventoryTruncated) break;
        }

        return JsonSerializer.Serialize(new
        {
            schema_version = "nextai.revit-mep-type-catalog.v1",
            request_id = requestId,
            operation_id = operationId,
            host_id = "revit",
            host_version = uiapp.Application.VersionNumber,
            document_id = ActiveDocumentId(document),
            read_only = true,
            levels,
            pipe_system_types = pipeSystems,
            pipe_types = pipeTypes,
            mechanical_system_types = ductSystems,
            duct_types = ductTypes,
            conduit_types = conduitTypes,
            cable_tray_types = cableTrayTypes,
            mep_connector_inventory = mepConnectorInventory,
            mep_connector_inventory_count = mepConnectorInventory.Count,
            mep_connector_inventory_truncated = connectorInventoryTruncated,
            mep_connector_inventory_limit = connectorInventoryLimit,
            electrical_route_note = "Conduit and CableTray use their own native type IDs and do not require PipingSystemType or MechanicalSystemType IDs.",
            note = "Only IDs from this active project catalogue may be supplied to revit.create_mep_segment or revit.create_mep_route. Connector references must echo the exact element UniqueId, connector ID, origin and basis-Z from this read-only inventory. Catalogue presence does not prove sizing, circuit connectivity, equipment compatibility or code compliance."
        });
    }

    private static string InspectMepOpenings(
        UIApplication uiapp, Document document, string requestId, string operationId)
    {
        const int inventoryLimit = 5000;

        static double ToMillimetres(double value) =>
            UnitUtils.ConvertFromInternalUnits(value, UnitTypeId.Millimeters);

        static object? BoundingBoxMillimetres(Element element)
        {
            BoundingBoxXYZ? box = element.get_BoundingBox(null);
            if (box is null) return null;
            XYZ[] localCorners =
            {
                new(box.Min.X, box.Min.Y, box.Min.Z), new(box.Min.X, box.Min.Y, box.Max.Z),
                new(box.Min.X, box.Max.Y, box.Min.Z), new(box.Min.X, box.Max.Y, box.Max.Z),
                new(box.Max.X, box.Min.Y, box.Min.Z), new(box.Max.X, box.Min.Y, box.Max.Z),
                new(box.Max.X, box.Max.Y, box.Min.Z), new(box.Max.X, box.Max.Y, box.Max.Z)
            };
            XYZ[] worldCorners = localCorners.Select(box.Transform.OfPoint).ToArray();
            return new
            {
                min_mm = new[] {
                    ToMillimetres(worldCorners.Min(point => point.X)),
                    ToMillimetres(worldCorners.Min(point => point.Y)),
                    ToMillimetres(worldCorners.Min(point => point.Z))
                },
                max_mm = new[] {
                    ToMillimetres(worldCorners.Max(point => point.X)),
                    ToMillimetres(worldCorners.Max(point => point.Y)),
                    ToMillimetres(worldCorners.Max(point => point.Z))
                }
            };
        }

        static object BoundaryPointsMillimetres(Opening opening)
        {
            var points = new List<XYZ>();
            if (opening.IsRectBoundary)
            {
                IList<XYZ>? rectangle = opening.BoundaryRect;
                if (rectangle is not null && rectangle.Count >= 2)
                {
                    XYZ first = rectangle[0];
                    XYZ second = rectangle[1];
                    double minX = Math.Min(first.X, second.X);
                    double maxX = Math.Max(first.X, second.X);
                    double minY = Math.Min(first.Y, second.Y);
                    double maxY = Math.Max(first.Y, second.Y);
                    points.Add(new XYZ(minX, minY, first.Z));
                    points.Add(new XYZ(maxX, minY, first.Z));
                    points.Add(new XYZ(maxX, maxY, first.Z));
                    points.Add(new XYZ(minX, maxY, first.Z));
                }
            }
            else
            {
                CurveArray? curves = opening.BoundaryCurves;
                if (curves is not null)
                {
                    foreach (Curve curve in curves.Cast<Curve>())
                    {
                        foreach (XYZ point in curve.Tessellate())
                        {
                            if (points.Count == 0 || points[points.Count - 1].DistanceTo(point) >
                                UnitUtils.ConvertToInternalUnits(0.01, UnitTypeId.Millimeters))
                                points.Add(point);
                        }
                    }
                }
            }
            return points.Select(point => new[]
            {
                ToMillimetres(point.X), ToMillimetres(point.Y)
            }).ToArray();
        }

        var openingRows = new FilteredElementCollector(document)
            .OfClass(typeof(Opening)).Cast<Opening>()
            .OrderBy(item => item.Id.ToString(), StringComparer.Ordinal)
            .Take(inventoryLimit + 1).ToList();
        bool openingsTruncated = openingRows.Count > inventoryLimit;
        var openings = openingRows.Take(inventoryLimit).Select(opening =>
        {
            Element? host = null;
            try { host = opening.Host; } catch { }
            return new
            {
                element_id = opening.Id.ToString(),
                unique_id = opening.UniqueId,
                name = opening.Name,
                level_id = opening.LevelId.ToString(),
                host_element_id = host?.Id.ToString() ?? string.Empty,
                host_unique_id = host?.UniqueId ?? string.Empty,
                host_category = host?.Category?.Name ?? string.Empty,
                bounding_box_mm = BoundingBoxMillimetres(opening),
                boundary_points_mm = BoundaryPointsMillimetres(opening)
            };
        }).ToArray();

        var floorRows = new FilteredElementCollector(document)
            .OfClass(typeof(Floor)).Cast<Floor>()
            .OrderBy(item => item.Id.ToString(), StringComparer.Ordinal)
            .Take(inventoryLimit + 1).ToList();
        bool floorsTruncated = floorRows.Count > inventoryLimit;
        var floors = floorRows.Take(inventoryLimit).Select(floor => new
        {
            element_id = floor.Id.ToString(),
            unique_id = floor.UniqueId,
            name = floor.Name,
            level_id = floor.LevelId.ToString(),
            bounding_box_mm = BoundingBoxMillimetres(floor)
        }).ToArray();

        int linkedModelCount = new FilteredElementCollector(document)
            .OfClass(typeof(RevitLinkInstance)).GetElementCount();

        return JsonSerializer.Serialize(new
        {
            schema_version = "nextai.revit-mep-opening-inventory.v1",
            request_id = requestId,
            operation_id = operationId,
            host_id = "revit",
            host_version = uiapp.Application.VersionNumber,
            document_id = ActiveDocumentId(document),
            read_only = true,
            openings,
            floors,
            openings_truncated = openingsTruncated,
            floors_truncated = floorsTruncated,
            inventory_limit = inventoryLimit,
            linked_model_count = linkedModelCount,
            linked_model_geometry_inspected = false,
            note = "Opening boundaries, host identities, floor bounds and link count are read from the active Revit document. A caller must prove each intersected slab has its own exact hosted Opening; a bounding box alone is not clearance evidence. Linked-model geometry is not transformed or inspected by this tool."
        });
    }

    private static string InspectMepRouteClearance(
        UIApplication uiapp, Document document, string requestId, string operationId, JsonElement arguments)
    {
        if (!arguments.TryGetProperty("routes", out JsonElement rawRoutes) ||
            rawRoutes.ValueKind != JsonValueKind.Array || rawRoutes.GetArrayLength() is < 1 or > 50)
            throw new InvalidDataException("Revit MEP clearance inspection requires 1 to 50 explicit vertical route envelopes.");

        int linkedModelCount = new FilteredElementCollector(document)
            .OfClass(typeof(RevitLinkInstance)).GetElementCount();
        var routeResults = new List<object>();
        bool everyRouteClear = linkedModelCount == 0;
        foreach (JsonElement rawRoute in rawRoutes.EnumerateArray())
        {
            string routeId = ReadString(rawRoute, "route_id");
            if (string.IsNullOrWhiteSpace(routeId))
                throw new InvalidDataException("Every MEP clearance route requires a non-empty route_id.");
            XYZ startMm = ReadPoint(rawRoute.GetProperty("start_mm"));
            XYZ endMm = ReadPoint(rawRoute.GetProperty("end_mm"));
            if (Math.Abs(startMm.X - endMm.X) > 0.1 ||
                Math.Abs(startMm.Y - endMm.Y) > 0.1 ||
                endMm.Z <= startMm.Z + 0.1)
                throw new InvalidDataException("Revit clearance envelopes currently require ascending, vertically aligned risers.");
            double widthMm = RequiredFinite(rawRoute, "profile_width_mm", 1, 10000);
            double depthMm = RequiredFinite(rawRoute, "profile_depth_mm", 1, 10000);
            double clearanceMm = RequiredFinite(rawRoute, "additional_clearance_mm", 0, 500);
            double halfWidth = UnitUtils.ConvertToInternalUnits(widthMm / 2.0 + clearanceMm, UnitTypeId.Millimeters);
            double halfDepth = UnitUtils.ConvertToInternalUnits(depthMm / 2.0 + clearanceMm, UnitTypeId.Millimeters);
            XYZ start = ToInternal(startMm);
            XYZ end = ToInternal(endMm);

            var loop = new CurveLoop();
            XYZ p1 = new(start.X - halfWidth, start.Y - halfDepth, start.Z);
            XYZ p2 = new(start.X + halfWidth, start.Y - halfDepth, start.Z);
            XYZ p3 = new(start.X + halfWidth, start.Y + halfDepth, start.Z);
            XYZ p4 = new(start.X - halfWidth, start.Y + halfDepth, start.Z);
            loop.Append(Line.CreateBound(p1, p2));
            loop.Append(Line.CreateBound(p2, p3));
            loop.Append(Line.CreateBound(p3, p4));
            loop.Append(Line.CreateBound(p4, p1));
            Solid envelope = GeometryCreationUtilities.CreateExtrusionGeometry(
                new List<CurveLoop> { loop }, XYZ.BasisZ, end.Z - start.Z);
            if (envelope is null || envelope.Faces.Size == 0 || envelope.Volume <= 0)
                throw new InvalidOperationException("Revit could not construct the conservative MEP clearance envelope.");

            var allowedEndpointIds = new HashSet<ElementId>();
            var allowedEndpointReceipts = new List<string>();
            if (!rawRoute.TryGetProperty("allowed_endpoint_elements", out JsonElement rawAllowed) ||
                rawAllowed.ValueKind != JsonValueKind.Array)
                throw new InvalidDataException("A clearance route must explicitly list its exact allowed endpoint elements.");
            foreach (JsonElement endpoint in rawAllowed.EnumerateArray())
            {
                string elementIdText = ReadString(endpoint, "element_id");
                string uniqueId = ReadString(endpoint, "element_unique_id");
                if (!long.TryParse(elementIdText, NumberStyles.None, CultureInfo.InvariantCulture, out long numericId) ||
                    string.IsNullOrWhiteSpace(uniqueId))
                    throw new InvalidDataException("Allowed endpoint elements require exact active-project ElementId and UniqueId values.");
                ElementId elementId = CreateElementId(numericId);
                Element owner = document.GetElement(elementId)
                    ?? throw new InvalidOperationException("An allowed MEP endpoint owner is absent from the active Revit document.");
                if (!string.Equals(owner.UniqueId, uniqueId, StringComparison.Ordinal))
                    throw new InvalidOperationException("An allowed MEP endpoint owner's UniqueId changed; refresh the live inventory.");
                if (!allowedEndpointIds.Add(elementId))
                    throw new InvalidDataException("Allowed MEP endpoint elements must be unique.");
                allowedEndpointReceipts.Add(owner.Id.ToString());
            }

            const int obstructionLimit = 500;
            List<Element> intersecting = new FilteredElementCollector(document)
                .WhereElementIsNotElementType()
                .WherePasses(new ElementIntersectsSolidFilter(envelope))
                .OrderBy(item => item.Id.ToString(), StringComparer.Ordinal)
                .Take(obstructionLimit + 1).ToList();
            bool truncated = intersecting.Count > obstructionLimit;
            var obstacles = intersecting.Take(obstructionLimit)
                .Where(item => !allowedEndpointIds.Contains(item.Id))
                .Select(item =>
                {
                    BoundingBoxXYZ? box = item.get_BoundingBox(null);
                    return new
                    {
                        element_id = item.Id.ToString(),
                        unique_id = item.UniqueId,
                        category = item.Category?.Name ?? string.Empty,
                        name = item.Name,
                        bounding_box_mm = box is null ? null : new
                        {
                            min_mm = new[] {
                                UnitUtils.ConvertFromInternalUnits(box.Min.X, UnitTypeId.Millimeters),
                                UnitUtils.ConvertFromInternalUnits(box.Min.Y, UnitTypeId.Millimeters),
                                UnitUtils.ConvertFromInternalUnits(box.Min.Z, UnitTypeId.Millimeters)
                            },
                            max_mm = new[] {
                                UnitUtils.ConvertFromInternalUnits(box.Max.X, UnitTypeId.Millimeters),
                                UnitUtils.ConvertFromInternalUnits(box.Max.Y, UnitTypeId.Millimeters),
                                UnitUtils.ConvertFromInternalUnits(box.Max.Z, UnitTypeId.Millimeters)
                            }
                        }
                    };
                }).ToArray();
            bool routeClear = obstacles.Length == 0 && !truncated && linkedModelCount == 0;
            everyRouteClear = everyRouteClear && routeClear;
            routeResults.Add(new
            {
                route_id = routeId,
                start_mm = new[] { startMm.X, startMm.Y, startMm.Z },
                end_mm = new[] { endMm.X, endMm.Y, endMm.Z },
                profile_width_mm = widthMm,
                profile_depth_mm = depthMm,
                additional_clearance_mm = clearanceMm,
                status = routeClear ? "clear" : "obstructed_or_incomplete",
                obstruction_count = obstacles.Length,
                obstruction_inventory_truncated = truncated,
                obstacles,
                ignored_endpoint_element_ids = allowedEndpointReceipts
            });
        }

        return JsonSerializer.Serialize(new
        {
            schema_version = "nextai.revit-mep-route-clearance.v1",
            request_id = requestId,
            operation_id = operationId,
            host_id = "revit",
            host_version = uiapp.Application.VersionNumber,
            document_id = ActiveDocumentId(document),
            read_only = true,
            inspection_method = "Autodesk.Revit.DB.ElementIntersectsSolidFilter against conservative vertical route envelope solids",
            status = everyRouteClear ? "clear" : "obstructed_or_incomplete",
            route_count = routeResults.Count,
            routes = routeResults,
            linked_model_count = linkedModelCount,
            linked_model_geometry_inspected = false,
            full_building_clash_detection_performed = false,
            note = "This checks solid intersections in the active Revit document only. Only the two exact connector-owner elements for each route may be excluded. Linked models, non-solid clearance rules, fire separation, access/maintenance zones, hydraulic/airflow design and code compliance are not covered."
        });
    }

    private static ConnectorManager? GetMepConnectorManager(Element owner)
    {
        if (owner is MEPCurve curve) return curve.ConnectorManager;
        if (owner is FamilyInstance family) return family.MEPModel?.ConnectorManager;
        return null;
    }

    private static Domain RequiredMepConnectorDomain(string routeKind) => routeKind switch
    {
        "pipe" => Domain.DomainPiping,
        "duct" => Domain.DomainHvac,
        "conduit" or "cable_tray" => Domain.DomainCableTrayConduit,
        _ => throw new InvalidDataException("Unsupported Revit MEP connector route kind.")
    };

    private static Connector ResolveMepEndpointConnector(
        Document document, JsonElement descriptor, string routeKind,
        XYZ routeEndpoint, XYZ routeInterior, bool requireUnconnected)
    {
        string elementText = ReadString(descriptor, "element_id");
        string expectedUniqueId = ReadString(descriptor, "element_unique_id");
        if (!long.TryParse(elementText, System.Globalization.NumberStyles.None,
                System.Globalization.CultureInfo.InvariantCulture, out long numericId) ||
            string.IsNullOrWhiteSpace(expectedUniqueId))
            throw new InvalidDataException("MEP endpoint connector requires an exact active-project element ID and UniqueId.");
        Element owner = document.GetElement(CreateElementId(numericId))
            ?? throw new InvalidOperationException("The referenced MEP endpoint owner no longer exists in the active project.");
        if (!string.Equals(owner.UniqueId, expectedUniqueId, StringComparison.Ordinal))
            throw new InvalidOperationException("The MEP endpoint owner UniqueId changed; refresh the live connector inventory before routing.");
        if (!descriptor.TryGetProperty("connector_id", out JsonElement connectorIdNode) ||
            connectorIdNode.ValueKind != JsonValueKind.Number ||
            !connectorIdNode.TryGetInt32(out int requestedConnectorId) || requestedConnectorId < 0)
            throw new InvalidDataException("MEP endpoint connector_id must be an exact non-negative integer from the live connector inventory.");

        ConnectorManager manager = GetMepConnectorManager(owner)
            ?? throw new InvalidOperationException("The referenced element has no supported native MEP ConnectorManager.");
        Connector connector = manager.Connectors.Cast<Connector>()
            .FirstOrDefault(item => item.Id == requestedConnectorId)
            ?? throw new InvalidOperationException("The referenced connector ID is no longer present on the selected MEP element.");
        if (connector.ConnectorType != ConnectorType.End ||
            connector.Domain != RequiredMepConnectorDomain(routeKind))
            throw new InvalidOperationException("The selected endpoint is not a physical end connector in the requested MEP domain.");
        if (requireUnconnected && connector.IsConnected)
            throw new InvalidOperationException("The selected MEP endpoint connector is already connected; a tee/branch operation must be used instead.");
        if (!requireUnconnected && !connector.IsConnected)
            throw new InvalidOperationException("The committed external MEP endpoint is no longer connected.");

        XYZ expectedOrigin = ToInternal(ReadPoint(descriptor.GetProperty("expected_origin_mm")));
        XYZ expectedBasisZ = ReadPoint(descriptor.GetProperty("expected_basis_z"));
        if (expectedBasisZ.GetLength() < 0.999 || expectedBasisZ.GetLength() > 1.001)
            throw new InvalidDataException("expected_basis_z must be a finite unit vector from the live connector inventory.");
        expectedBasisZ = expectedBasisZ.Normalize();
        XYZ actualBasisZ = connector.CoordinateSystem.BasisZ.Normalize();
        double tolerance = UnitUtils.ConvertToInternalUnits(2.0, UnitTypeId.Millimeters);
        if (connector.Origin.DistanceTo(expectedOrigin) > tolerance)
            throw new InvalidOperationException("The selected MEP connector origin changed by more than 2 mm; refresh the live connector inventory.");
        if (actualBasisZ.DotProduct(expectedBasisZ) < 0.999)
            throw new InvalidOperationException("The selected MEP connector orientation changed; refresh the live connector inventory.");
        XYZ routeDirection = (routeInterior - routeEndpoint).Normalize();
        if (actualBasisZ.DotProduct(routeDirection) < 0.98)
            throw new InvalidOperationException("The MEP route endpoint direction does not align with the selected equipment connector's outward axis.");
        return connector;
    }

    private static Connector ResolveMepTeeConnector(
        Document document, JsonElement descriptor, string routeKind, bool requireUnconnected)
    {
        string elementText = ReadString(descriptor, "element_id");
        string expectedUniqueId = ReadString(descriptor, "element_unique_id");
        if (!long.TryParse(elementText, NumberStyles.None, CultureInfo.InvariantCulture, out long numericId) ||
            string.IsNullOrWhiteSpace(expectedUniqueId))
            throw new InvalidDataException("A Revit tee connector requires exact ElementId and UniqueId values.");
        Element owner = document.GetElement(CreateElementId(numericId))
            ?? throw new InvalidOperationException("A Revit tee connector owner no longer exists.");
        if (!string.Equals(owner.UniqueId, expectedUniqueId, StringComparison.Ordinal))
            throw new InvalidOperationException("A Revit tee connector owner UniqueId changed; refresh the live connector catalogue.");
        if (routeKind == "pipe" && owner is not Pipe || routeKind == "duct" && owner is not Duct)
            throw new InvalidDataException("A Revit native tee accepts only the requested Pipe or Duct curve owners.");
        ConnectorManager manager = GetMepConnectorManager(owner)
            ?? throw new InvalidOperationException("The selected Revit tee owner has no MEP ConnectorManager.");
        if (!descriptor.TryGetProperty("connector_id", out JsonElement connectorNode) ||
            connectorNode.ValueKind != JsonValueKind.Number || !connectorNode.TryGetInt32(out int connectorId) || connectorId < 0)
            throw new InvalidDataException("A Revit tee connector_id must be an exact non-negative connector ID.");
        Connector connector = manager.Connectors.Cast<Connector>()
            .FirstOrDefault(item => item.Id == connectorId)
            ?? throw new InvalidOperationException("The selected Revit tee connector ID is no longer present.");
        if (connector.ConnectorType != ConnectorType.End ||
            connector.Domain != RequiredMepConnectorDomain(routeKind))
            throw new InvalidOperationException("A Revit tee requires a physical end connector in the selected Pipe/Duct domain.");
        if (requireUnconnected && connector.IsConnected)
            throw new InvalidOperationException("A Revit tee input connector is already connected; it cannot be reused.");
        if (!requireUnconnected && !connector.IsConnected)
            throw new InvalidOperationException("A committed Revit tee connector is no longer connected.");
        XYZ expectedOrigin = ToInternal(ReadPoint(descriptor.GetProperty("expected_origin_mm")));
        XYZ expectedBasis = ReadPoint(descriptor.GetProperty("expected_basis_z"));
        if (expectedBasis.GetLength() < 0.999 || expectedBasis.GetLength() > 1.001)
            throw new InvalidDataException("A Revit tee expected_basis_z must be a unit vector.");
        expectedBasis = expectedBasis.Normalize();
        if (connector.Origin.DistanceTo(expectedOrigin) >
            UnitUtils.ConvertToInternalUnits(2.0, UnitTypeId.Millimeters) ||
            connector.CoordinateSystem.BasisZ.Normalize().DotProduct(expectedBasis) < 0.999)
            throw new InvalidOperationException("A Revit tee connector origin/orientation changed since the live inventory was inspected.");
        return connector;
    }

    private static bool HasReciprocalMepConnectorReference(
        Connector connector, ElementId expectedOwnerId, int expectedConnectorId)
        => connector.AllRefs.Cast<Connector>().Any(reference =>
            reference.Owner.Id.Equals(expectedOwnerId) && reference.Id == expectedConnectorId);

    private static string CreateMepRoute(UIApplication uiapp, Document document,
        string requestId, string operationId, JsonElement arguments)
    {
        if (ReadString(arguments, "units") != "mm" ||
            ReadString(arguments, "coordinate_system") != "project_internal_origin")
            throw new InvalidDataException("Revit native MEP routes require millimetres from the project internal origin.");
        string routeKind = ReadString(arguments, "route_kind");
        if (routeKind is not ("pipe" or "duct" or "conduit" or "cable_tray"))
            throw new InvalidDataException("Revit native MEP route_kind must be pipe, duct, conduit, or cable_tray.");

        static ElementId ResolveProjectElement(Document document, JsonElement args, string property)
        {
            string text = ReadString(args, property);
            if (!long.TryParse(text, System.Globalization.NumberStyles.None,
                    System.Globalization.CultureInfo.InvariantCulture, out long numeric))
                throw new InvalidDataException(property + " must be a decimal ElementId from the active project.");
            ElementId id = CreateElementId(numeric);
            if (document.GetElement(id) is null)
                throw new InvalidOperationException(property + " does not resolve in the active Revit project.");
            return id;
        }

        ElementId? systemTypeId = null;
        if (routeKind == "pipe")
        {
            ElementId systemId = ResolveProjectElement(document, arguments, "system_type_id");
            systemTypeId = systemId;
            if (document.GetElement(systemId) is not PipingSystemType)
                throw new InvalidDataException("A pipe route requires a loaded PipingSystemType.");
        }
        else if (routeKind == "duct")
        {
            ElementId systemId = ResolveProjectElement(document, arguments, "system_type_id");
            systemTypeId = systemId;
            if (document.GetElement(systemId) is not MechanicalSystemType)
                throw new InvalidDataException("A duct route requires a loaded MechanicalSystemType.");
        }

        ElementId curveTypeId = ResolveProjectElement(document, arguments, "curve_type_id");
        ElementId levelId = ResolveProjectElement(document, arguments, "level_id");
        if (document.GetElement(levelId) is not Level)
            throw new InvalidDataException("level_id must identify a native Revit Level.");
        if (routeKind == "pipe" && document.GetElement(curveTypeId) is not PipeType)
            throw new InvalidDataException("A pipe route requires a loaded PipeType.");
        if (routeKind == "duct" && document.GetElement(curveTypeId) is not DuctType)
            throw new InvalidDataException("A duct route requires a loaded DuctType.");
        bool electricalRouteTypeSupportsFittings = true;
        if (routeKind == "conduit")
        {
            if (document.GetElement(curveTypeId) is not ConduitType conduitType)
                throw new InvalidDataException("A conduit route requires a loaded ConduitType.");
            electricalRouteTypeSupportsFittings = conduitType.IsWithFitting;
        }
        if (routeKind == "cable_tray")
        {
            if (document.GetElement(curveTypeId) is not CableTrayType cableTrayType)
                throw new InvalidDataException("A cable tray route requires a loaded CableTrayType.");
            electricalRouteTypeSupportsFittings = cableTrayType.IsWithFitting;
        }

        if (!arguments.TryGetProperty("points_mm", out JsonElement rawPoints) ||
            rawPoints.ValueKind != JsonValueKind.Array ||
            rawPoints.GetArrayLength() is < 2 or > 50)
            throw new InvalidDataException("A Revit MEP route requires 2 to 50 explicit 3D points.");

        var pointsMm = new List<XYZ>();
        foreach (JsonElement point in rawPoints.EnumerateArray())
        {
            XYZ value = ReadPoint(point);
            if (pointsMm.Count > 0 && pointsMm[pointsMm.Count - 1].DistanceTo(value) < 0.1)
                throw new InvalidDataException("A Revit MEP route cannot contain duplicate or near-duplicate consecutive points.");
            pointsMm.Add(value);
        }

        bool hasStartConnection = arguments.TryGetProperty("start_connection", out JsonElement startConnectionDescriptor);
        bool hasEndConnection = arguments.TryGetProperty("end_connection", out JsonElement endConnectionDescriptor);
        if (hasStartConnection != hasEndConnection)
            throw new InvalidDataException("A connected Revit MEP route requires both start_connection and end_connection; partial endpoint attachment is not accepted.");
        int externalEndpointConnectionCount = 0;
        object? startConnectionReceipt = null;
        object? endConnectionReceipt = null;

        int segmentCount = pointsMm.Count - 1;
        var segmentLevelIds = new List<ElementId>(segmentCount);
        if (arguments.TryGetProperty("segment_level_ids", out JsonElement rawSegmentLevelIds))
        {
            if (rawSegmentLevelIds.ValueKind != JsonValueKind.Array ||
                rawSegmentLevelIds.GetArrayLength() != segmentCount)
                throw new InvalidDataException(
                    "segment_level_ids must contain exactly one active-project Level ElementId for every route segment.");
            foreach (JsonElement rawLevelId in rawSegmentLevelIds.EnumerateArray())
            {
                if (rawLevelId.ValueKind != JsonValueKind.String ||
                    !long.TryParse(rawLevelId.GetString(), System.Globalization.NumberStyles.None,
                        System.Globalization.CultureInfo.InvariantCulture, out long numericLevelId))
                    throw new InvalidDataException("Every segment_level_ids entry must be a decimal Revit ElementId string.");
                ElementId segmentLevelId = CreateElementId(numericLevelId);
                if (document.GetElement(segmentLevelId) is not Level)
                    throw new InvalidDataException(
                        "segment_level_ids contains an ID that does not resolve to a native Level in the active Revit project.");
                segmentLevelIds.Add(segmentLevelId);
            }
        }
        else
        {
            for (int index = 0; index < segmentCount; index++)
                segmentLevelIds.Add(levelId);
        }

        if (pointsMm.Count > 2 &&
            (routeKind is "conduit" or "cable_tray") &&
            !electricalRouteTypeSupportsFittings)
            throw new InvalidDataException(
                "A bent Revit " + routeKind + " route requires a loaded type whose IsWithFitting flag is true. " +
                "A straight two-point route may use a no-fitting type; no automatic elbow is attempted for it.");

        var internalPoints = pointsMm.Select(ToInternal).ToList();
        if (hasStartConnection)
        {
            _ = ResolveMepEndpointConnector(
                document, startConnectionDescriptor, routeKind,
                internalPoints[0], internalPoints[1], requireUnconnected: true);
            _ = ResolveMepEndpointConnector(
                document, endConnectionDescriptor, routeKind,
                internalPoints[internalPoints.Count - 1],
                internalPoints[internalPoints.Count - 2], requireUnconnected: true);
        }
        var segmentLengthsMm = new List<double>();
        double intendedCenterlineLengthMm = 0;
        for (int index = 0; index < pointsMm.Count - 1; index++)
        {
            double lengthMm = pointsMm[index].DistanceTo(pointsMm[index + 1]);
            if (double.IsNaN(lengthMm) || double.IsInfinity(lengthMm) ||
                lengthMm < 2.6 || lengthMm > 1000000)
                throw new InvalidDataException("Each Revit MEP route segment must be 2.6 to 1,000,000 mm long.");
            segmentLengthsMm.Add(lengthMm);
            intendedCenterlineLengthMm += lengthMm;
        }

        // The initial routed-network tool deliberately handles 90-degree turns only.
        // Revit's loaded elbow family and its native connector logic remain authoritative.
        for (int index = 1; index < pointsMm.Count - 1; index++)
        {
            XYZ incoming = pointsMm[index] - pointsMm[index - 1];
            XYZ outgoing = pointsMm[index + 1] - pointsMm[index];
            double cosine = incoming.Normalize().DotProduct(outgoing.Normalize());
            if (Math.Abs(cosine) > 0.01)
                throw new InvalidDataException(
                    "Revit native routed MEP currently supports orthogonal 90-degree bends only. " +
                    "Straight intermediate points and non-90-degree bends must be simplified or explicitly modelled with a separately supported fitting operation.");
        }

        double requestedDiameterMm = routeKind is "pipe" or "conduit"
            ? RequiredFinite(arguments, "diameter_mm", 6, 2000) : 0;
        double requestedWidthMm = routeKind is "duct" or "cable_tray"
            ? RequiredFinite(arguments, "width_mm", 50, 5000) : 0;
        double requestedHeightMm = routeKind is "duct" or "cable_tray"
            ? RequiredFinite(arguments, "height_mm", 50, 5000) : 0;
        string label = ReadString(arguments, "label");

        var routeElementIds = new List<ElementId>();
        var fittingElementIds = new List<ElementId>();
        var actualSegmentLengthsMm = new List<double>();
        int totalConnectorCount = 0;
        int connectedConnectorCount = 0;

        Connector FindEndConnector(MEPCurve curve, XYZ target)
        {
            Connector? connector = curve.ConnectorManager.Connectors
                .Cast<Connector>()
                .Where(item => item.ConnectorType == ConnectorType.End)
                .OrderBy(item => item.Origin.DistanceTo(target))
                .FirstOrDefault();
            if (connector is null ||
                connector.Origin.DistanceTo(target) >
                    UnitUtils.ConvertToInternalUnits(2.0, UnitTypeId.Millimeters))
                throw new InvalidOperationException("Revit could not resolve the expected MEP end connector within 2 mm.");
            return connector;
        }

        MEPCurve CreateRouteSegment(XYZ start, XYZ end, int index)
        {
            MEPCurve created;
            ElementId segmentLevelId = segmentLevelIds[index];
            if (routeKind == "pipe")
            {
                Pipe pipe = Pipe.Create(document, systemTypeId!, curveTypeId, segmentLevelId, start, end);
                Parameter diameter = pipe.get_Parameter(BuiltInParameter.RBS_PIPE_DIAMETER_PARAM)
                    ?? throw new InvalidOperationException("Revit Pipe has no diameter parameter.");
                if (diameter.IsReadOnly)
                    throw new InvalidOperationException("The loaded PipeType does not permit diameter changes.");
                diameter.Set(UnitUtils.ConvertToInternalUnits(requestedDiameterMm, UnitTypeId.Millimeters));
                created = pipe;
            }
            else if (routeKind == "duct")
            {
                Duct duct = Duct.Create(document, systemTypeId!, curveTypeId, segmentLevelId, start, end);
                Parameter width = duct.get_Parameter(BuiltInParameter.RBS_CURVE_WIDTH_PARAM)
                    ?? throw new InvalidOperationException("Revit Duct has no width parameter.");
                Parameter height = duct.get_Parameter(BuiltInParameter.RBS_CURVE_HEIGHT_PARAM)
                    ?? throw new InvalidOperationException("Revit Duct has no height parameter.");
                if (width.IsReadOnly || height.IsReadOnly)
                    throw new InvalidOperationException("The loaded DuctType does not permit width/height changes.");
                width.Set(UnitUtils.ConvertToInternalUnits(requestedWidthMm, UnitTypeId.Millimeters));
                height.Set(UnitUtils.ConvertToInternalUnits(requestedHeightMm, UnitTypeId.Millimeters));
                created = duct;
            }
            else if (routeKind == "conduit")
            {
                Conduit conduit = Conduit.Create(document, curveTypeId, start, end, segmentLevelId);
                Parameter diameter = conduit.get_Parameter(BuiltInParameter.RBS_CONDUIT_DIAMETER_PARAM)
                    ?? throw new InvalidOperationException("Revit Conduit has no diameter parameter.");
                if (diameter.IsReadOnly)
                    throw new InvalidOperationException("The loaded ConduitType does not permit diameter changes.");
                diameter.Set(UnitUtils.ConvertToInternalUnits(requestedDiameterMm, UnitTypeId.Millimeters));
                created = conduit;
            }
            else
            {
                CableTray tray = CableTray.Create(document, curveTypeId, start, end, segmentLevelId);
                Parameter width = tray.get_Parameter(BuiltInParameter.RBS_CABLETRAY_WIDTH_PARAM)
                    ?? throw new InvalidOperationException("Revit CableTray has no width parameter.");
                Parameter height = tray.get_Parameter(BuiltInParameter.RBS_CABLETRAY_HEIGHT_PARAM)
                    ?? throw new InvalidOperationException("Revit CableTray has no height parameter.");
                if (width.IsReadOnly || height.IsReadOnly)
                    throw new InvalidOperationException("The loaded CableTrayType does not permit width/height changes.");
                width.Set(UnitUtils.ConvertToInternalUnits(requestedWidthMm, UnitTypeId.Millimeters));
                height.Set(UnitUtils.ConvertToInternalUnits(requestedHeightMm, UnitTypeId.Millimeters));
                created = tray;
            }
            if (label.Length > 0)
            {
                Parameter? mark = created.get_Parameter(BuiltInParameter.ALL_MODEL_MARK);
                if (mark is not null && !mark.IsReadOnly)
                    mark.Set(label + "-" + (index + 1).ToString(CultureInfo.InvariantCulture));
            }
            document.Regenerate();
            if (created.ReferenceLevel is not Level createdReferenceLevel ||
                !createdReferenceLevel.Id.Equals(segmentLevelId))
                throw new InvalidOperationException(
                    "Revit created route segment " + index.ToString(CultureInfo.InvariantCulture) +
                    " on an unexpected reference level.");
            return created;
        }

        using (Transaction transaction = new Transaction(document, "NextAI: create connected native Revit " + routeKind + " route"))
        {
            transaction.Start();
            try
            {
                var segments = new List<MEPCurve>();
                for (int index = 0; index < internalPoints.Count - 1; index++)
                {
                    MEPCurve curve = CreateRouteSegment(internalPoints[index], internalPoints[index + 1], index);
                    segments.Add(curve);
                    routeElementIds.Add(curve.Id);
                }

                document.Regenerate();
                for (int index = 1; index < segments.Count; index++)
                {
                    XYZ junction = internalPoints[index];
                    Connector previous = FindEndConnector(segments[index - 1], junction);
                    Connector next = FindEndConnector(segments[index], junction);
                    FamilyInstance fitting = document.Create.NewElbowFitting(previous, next);
                    if (fitting is null)
                        throw new InvalidOperationException("Revit did not create the native elbow fitting at route junction " + index + ".");
                    fittingElementIds.Add(fitting.Id);
                    document.Regenerate();
                    if (!previous.IsConnected || !next.IsConnected)
                        throw new InvalidOperationException("The native elbow fitting did not connect both route end connectors.");
                }

                if (hasStartConnection)
                {
                    Connector hostStart = ResolveMepEndpointConnector(
                        document, startConnectionDescriptor, routeKind,
                        internalPoints[0], internalPoints[1], requireUnconnected: true);
                    Connector routeStart = FindEndConnector(segments[0], internalPoints[0]);
                    routeStart.ConnectTo(hostStart);
                    document.Regenerate();
                    if (!routeStart.IsConnected || !hostStart.IsConnected ||
                        !HasReciprocalMepConnectorReference(routeStart, hostStart.Owner.Id, hostStart.Id) ||
                        !HasReciprocalMepConnectorReference(hostStart, routeStart.Owner.Id, routeStart.Id))
                        throw new InvalidOperationException("The native Revit route start did not establish a reciprocal connector connection to the exact approved project element.");
                    
                    Connector hostEnd = ResolveMepEndpointConnector(
                        document, endConnectionDescriptor, routeKind,
                        internalPoints[internalPoints.Count - 1],
                        internalPoints[internalPoints.Count - 2], requireUnconnected: true);
                    Connector routeEnd = FindEndConnector(segments[segments.Count - 1], internalPoints[internalPoints.Count - 1]);
                    routeEnd.ConnectTo(hostEnd);
                    document.Regenerate();
                    if (!routeEnd.IsConnected || !hostEnd.IsConnected ||
                        !HasReciprocalMepConnectorReference(routeEnd, hostEnd.Owner.Id, hostEnd.Id) ||
                        !HasReciprocalMepConnectorReference(hostEnd, routeEnd.Owner.Id, routeEnd.Id))
                        throw new InvalidOperationException("The native Revit route end did not establish a reciprocal connector connection to the exact approved project element.");
                }

                document.Regenerate();
                totalConnectorCount = 0;
                connectedConnectorCount = 0;
                for (int index = 0; index < segments.Count; index++)
                {
                    MEPCurve segment = segments[index];
                    totalConnectorCount += segment.ConnectorManager.Connectors.Size;
                    connectedConnectorCount += segment.ConnectorManager.Connectors
                        .Cast<Connector>().Count(connector => connector.IsConnected);
                    if (segment.ConnectorManager.Connectors.Size != 2)
                        throw new InvalidOperationException("Every Revit route segment must expose exactly two native end connectors.");
                    LocationCurve location = segment.Location as LocationCurve
                        ?? throw new InvalidOperationException("A Revit route segment has no native LocationCurve.");
                    double actualLength = UnitUtils.ConvertFromInternalUnits(
                        location.Curve.Length, UnitTypeId.Millimeters);
                    if (double.IsNaN(actualLength) || double.IsInfinity(actualLength) || actualLength <= 0)
                        throw new InvalidOperationException("A Revit route segment has invalid native geometry.");
                    actualSegmentLengthsMm.Add(actualLength);
                }
                int expectedConnected = Math.Max(0, (segments.Count - 1) * 2) +
                    (hasStartConnection ? 1 : 0) + (hasEndConnection ? 1 : 0);
                if (connectedConnectorCount != expectedConnected ||
                    totalConnectorCount != segments.Count * 2)
                    throw new InvalidOperationException(
                        "The Revit route connector graph is incomplete. Expected " +
                        expectedConnected.ToString(CultureInfo.InvariantCulture) + " connected internal connectors; found " +
                        connectedConnectorCount.ToString(CultureInfo.InvariantCulture) + ".");

                if (fittingElementIds.Count != segments.Count - 1)
                    throw new InvalidOperationException("Revit route did not create exactly one elbow at every internal 90-degree junction.");

                transaction.Commit();
            }
            catch
            {
                if (transaction.GetStatus() == TransactionStatus.Started)
                    transaction.RollBack();
                throw;
            }
        }

        try
        {
            int reopenedConnectedCount = 0;
            var persistedLengths = new List<double>();
            var persistedDiametersMm = new List<double>();
            var persistedWidthsMm = new List<double>();
            var persistedHeightsMm = new List<double>();
            for (int segmentIndex = 0; segmentIndex < routeElementIds.Count; segmentIndex++)
            {
                ElementId id = routeElementIds[segmentIndex];
                if (document.GetElement(id) is not MEPCurve persisted ||
                    persisted.Location is not LocationCurve location)
                    throw new InvalidOperationException("A committed Revit route segment could not be read back.");
                if (persisted.ReferenceLevel is not Level persistedReferenceLevel ||
                    !persistedReferenceLevel.Id.Equals(segmentLevelIds[segmentIndex]))
                    throw new InvalidOperationException(
                        "A committed Revit route segment was not retained on its requested reference Level.");
                if (routeKind == "pipe" && persisted is not Pipe ||
                    routeKind == "duct" && persisted is not Duct ||
                    routeKind == "conduit" && persisted is not Conduit ||
                    routeKind == "cable_tray" && persisted is not CableTray)
                    throw new InvalidOperationException("A committed Revit route segment does not match the requested native element class.");
                double length = UnitUtils.ConvertFromInternalUnits(
                    location.Curve.Length, UnitTypeId.Millimeters);
                if (double.IsNaN(length) || double.IsInfinity(length) || length <= 0)
                    throw new InvalidOperationException("A committed Revit MEP route segment has invalid length.");
                persistedLengths.Add(length);

                if (routeKind is "pipe" or "conduit")
                {
                    BuiltInParameter diameterParameter = routeKind == "pipe"
                        ? BuiltInParameter.RBS_PIPE_DIAMETER_PARAM
                        : BuiltInParameter.RBS_CONDUIT_DIAMETER_PARAM;
                    Parameter? diameter = persisted.get_Parameter(diameterParameter);
                    if (diameter is null)
                        throw new InvalidOperationException("A committed Revit " + routeKind + " route segment has no diameter parameter.");
                    double actualDiameter = UnitUtils.ConvertFromInternalUnits(
                        diameter.AsDouble(), UnitTypeId.Millimeters);
                    if (double.IsNaN(actualDiameter) || double.IsInfinity(actualDiameter) ||
                        Math.Abs(actualDiameter - requestedDiameterMm) > 0.1)
                        throw new InvalidOperationException("A committed Revit " + routeKind + " route segment failed diameter read-back.");
                    persistedDiametersMm.Add(actualDiameter);
                }
                else
                {
                    BuiltInParameter widthParameter = routeKind == "duct"
                        ? BuiltInParameter.RBS_CURVE_WIDTH_PARAM
                        : BuiltInParameter.RBS_CABLETRAY_WIDTH_PARAM;
                    BuiltInParameter heightParameter = routeKind == "duct"
                        ? BuiltInParameter.RBS_CURVE_HEIGHT_PARAM
                        : BuiltInParameter.RBS_CABLETRAY_HEIGHT_PARAM;
                    Parameter? width = persisted.get_Parameter(widthParameter);
                    Parameter? height = persisted.get_Parameter(heightParameter);
                    if (width is null || height is null)
                        throw new InvalidOperationException("A committed Revit " + routeKind + " route segment has no width/height parameters.");
                    double actualWidth = UnitUtils.ConvertFromInternalUnits(
                        width.AsDouble(), UnitTypeId.Millimeters);
                    double actualHeight = UnitUtils.ConvertFromInternalUnits(
                        height.AsDouble(), UnitTypeId.Millimeters);
                    if (double.IsNaN(actualWidth) || double.IsInfinity(actualWidth) ||
                        double.IsNaN(actualHeight) || double.IsInfinity(actualHeight) ||
                        Math.Abs(actualWidth - requestedWidthMm) > 0.1 ||
                        Math.Abs(actualHeight - requestedHeightMm) > 0.1)
                        throw new InvalidOperationException("A committed Revit " + routeKind + " route segment failed width/height read-back.");
                    persistedWidthsMm.Add(actualWidth);
                    persistedHeightsMm.Add(actualHeight);
                }

                reopenedConnectedCount += persisted.ConnectorManager.Connectors
                    .Cast<Connector>().Count(connector => connector.IsConnected);
            }
            if (reopenedConnectedCount != connectedConnectorCount)
                throw new InvalidOperationException("Committed Revit MEP route connector connectivity changed after transaction commit.");

            if (hasStartConnection)
            {
                MEPCurve persistedFirst = document.GetElement(routeElementIds[0]) as MEPCurve
                    ?? throw new InvalidOperationException("Committed Revit route start segment is missing.");
                MEPCurve persistedLast = document.GetElement(routeElementIds[routeElementIds.Count - 1]) as MEPCurve
                    ?? throw new InvalidOperationException("Committed Revit route end segment is missing.");
                Connector persistedHostStart = ResolveMepEndpointConnector(
                    document, startConnectionDescriptor, routeKind,
                    internalPoints[0], internalPoints[1], requireUnconnected: false);
                Connector persistedRouteStart = FindEndConnector(persistedFirst, internalPoints[0]);
                Connector persistedHostEnd = ResolveMepEndpointConnector(
                    document, endConnectionDescriptor, routeKind,
                    internalPoints[internalPoints.Count - 1],
                    internalPoints[internalPoints.Count - 2], requireUnconnected: false);
                Connector persistedRouteEnd = FindEndConnector(persistedLast, internalPoints[internalPoints.Count - 1]);
                if (!persistedHostStart.IsConnected || !persistedRouteStart.IsConnected ||
                    !HasReciprocalMepConnectorReference(persistedHostStart, persistedRouteStart.Owner.Id, persistedRouteStart.Id) ||
                    !HasReciprocalMepConnectorReference(persistedRouteStart, persistedHostStart.Owner.Id, persistedHostStart.Id) ||
                    !persistedHostEnd.IsConnected || !persistedRouteEnd.IsConnected ||
                    !HasReciprocalMepConnectorReference(persistedHostEnd, persistedRouteEnd.Owner.Id, persistedRouteEnd.Id) ||
                    !HasReciprocalMepConnectorReference(persistedRouteEnd, persistedHostEnd.Owner.Id, persistedHostEnd.Id))
                    throw new InvalidOperationException("Committed Revit MEP route endpoint connections failed exact reciprocal connector read-back.");
                externalEndpointConnectionCount = 2;
                startConnectionReceipt = new
                {
                    owner_element_id = persistedHostStart.Owner.Id.ToString(),
                    owner_unique_id = persistedHostStart.Owner.UniqueId,
                    connector_id = persistedHostStart.Id,
                    domain = persistedHostStart.Domain.ToString(),
                    origin_mm = new[]
                    {
                        UnitUtils.ConvertFromInternalUnits(persistedHostStart.Origin.X, UnitTypeId.Feet) * 304.8,
                        UnitUtils.ConvertFromInternalUnits(persistedHostStart.Origin.Y, UnitTypeId.Feet) * 304.8,
                        UnitUtils.ConvertFromInternalUnits(persistedHostStart.Origin.Z, UnitTypeId.Feet) * 304.8
                    }
                };
                endConnectionReceipt = new
                {
                    owner_element_id = persistedHostEnd.Owner.Id.ToString(),
                    owner_unique_id = persistedHostEnd.Owner.UniqueId,
                    connector_id = persistedHostEnd.Id,
                    domain = persistedHostEnd.Domain.ToString(),
                    origin_mm = new[]
                    {
                        UnitUtils.ConvertFromInternalUnits(persistedHostEnd.Origin.X, UnitTypeId.Feet) * 304.8,
                        UnitUtils.ConvertFromInternalUnits(persistedHostEnd.Origin.Y, UnitTypeId.Feet) * 304.8,
                        UnitUtils.ConvertFromInternalUnits(persistedHostEnd.Origin.Z, UnitTypeId.Feet) * 304.8
                    }
                };
            }

            foreach (ElementId id in fittingElementIds)
            {
                if (document.GetElement(id) is not FamilyInstance fitting ||
                    fitting.MEPModel?.ConnectorManager.Connectors.Size != 2 ||
                    fitting.MEPModel.ConnectorManager.Connectors
                        .Cast<Connector>().Count(connector => connector.IsConnected) != 2)
                    throw new InvalidOperationException("A committed Revit elbow fitting failed native two-connector read-back.");
            }

            return JsonSerializer.Serialize(new
            {
                request_id = requestId, operation_id = operationId, host_id = "revit",
                host_version = uiapp.Application.VersionNumber, document_id = ActiveDocumentId(document),
                tool_id = "revit.create_mep_route", status = "succeeded", verified = true,
                native_operation = routeKind switch
                {
                    "pipe" => "Native Revit Pipe elements connected by Document.NewElbowFitting",
                    "duct" => "Native Revit Duct elements connected by Document.NewElbowFitting",
                    "conduit" => "Native Revit Conduit elements connected by Document.NewElbowFitting",
                    _ => "Native Revit CableTray elements connected by Document.NewElbowFitting"
                },
                native_object_ids = routeElementIds.Select(id => id.ToString())
                    .Concat(fittingElementIds.Select(id => id.ToString())).ToArray(),
                native_route_element_ids = routeElementIds.Select(id => id.ToString()).ToArray(),
                native_fitting_element_ids = fittingElementIds.Select(id => id.ToString()).ToArray(),
                geometry = new
                {
                    route_kind = routeKind, units = "mm",
                    system_type_id = systemTypeId?.ToString(),
                    curve_type_id = curveTypeId.ToString(),
                    level_id = segmentLevelIds.Distinct().Count() == 1
                        ? segmentLevelIds[0].ToString() : (string?)null,
                    segment_level_ids = segmentLevelIds.Select(id => id.ToString()).ToArray(),
                    unique_segment_level_count = segmentLevelIds.Distinct().Count(),
                    cross_level_segments = segmentLevelIds.Distinct().Count() > 1,
                    point_count = pointsMm.Count,
                    segment_count = routeElementIds.Count,
                    requested_segment_lengths_mm = segmentLengthsMm,
                    actual_segment_lengths_after_fittings_mm = persistedLengths,
                    actual_segment_diameters_mm = persistedDiametersMm,
                    actual_segment_widths_mm = persistedWidthsMm,
                    actual_segment_heights_mm = persistedHeightsMm,
                    intended_centerline_length_mm = intendedCenterlineLengthMm,
                    requested_diameter_mm = routeKind is "pipe" or "conduit" ? requestedDiameterMm : (double?)null,
                    requested_width_mm = routeKind is "duct" or "cable_tray" ? requestedWidthMm : (double?)null,
                    requested_height_mm = routeKind is "duct" or "cable_tray" ? requestedHeightMm : (double?)null,
                    electrical_route_type_supports_fittings = (routeKind is "conduit" or "cable_tray")
                        ? electricalRouteTypeSupportsFittings : (bool?)null
                },
                connectivity = new
                {
                    route_connectors = totalConnectorCount,
                    connected_route_connectors = reopenedConnectedCount,
                    expected_internal_connected_connectors = Math.Max(0, (routeElementIds.Count - 1) * 2),
                    native_elbow_fitting_count = fittingElementIds.Count,
                    connected_within_submitted_route = true,
                    external_endpoint_connection_count = externalEndpointConnectionCount,
                    connected_to_two_external_project_connectors = externalEndpointConnectionCount == 2,
                    external_endpoint_connections_read_back = externalEndpointConnectionCount == 2,
                    full_building_network_graph_verified = false
                },
                endpoint_connections = new
                {
                    start = startConnectionReceipt,
                    end = endConnectionReceipt
                },
                verification = new
                {
                    native_mep_segments_read_back = true,
                    exact_requested_element_class_read_back = true,
                    persisted_segment_sizes_match_request = true,
                    every_internal_turn_has_native_elbow = true,
                    every_internal_connector_is_connected = true,
                    persisted_route_connectivity_matches_transaction = true,
                    both_external_endpoint_connectors_read_back = externalEndpointConnectionCount == 2
                },
                limitations = externalEndpointConnectionCount == 2
                    ? new[]
                    {
                        "Both route ends are connected to the exact supplied, previously unconnected physical MEP connectors in the active project and passed reciprocal connector read-back; this does not assert that either owner is an equipment instance.",
                        "This verifies the submitted route and its two endpoint attachments only; the wider building system graph, all branches and connected equipment schedules are not verified.",
                        "Only 90-degree internal bends are supported; tees, crosses, reducers, transitions, valves, accessories and hangers are not created.",
                        "Hydraulic/airflow sizing, pressure loss, electrical calculations, clash analysis and code compliance are not performed.",
                        "The route has not been independently saved, closed and reopened by this action."
                    }
                    : new[]
                    {
                        "This creates a connected, self-contained polyline route using native Revit Pipe, Duct, Conduit or CableTray elements and native 90-degree elbow fittings. It does not connect the route to equipment or a wider building network unless both explicit endpoint references are supplied.",
                        "Only 90-degree bends are supported; tees, crosses, reducers, transitions, valves, accessories, hangers and equipment connections are not created without explicit endpoint references.",
                        "Hydraulic/airflow sizing, pressure loss, electrical calculations, clash analysis and code compliance are not performed.",
                        "The route has not been independently saved, closed and reopened by this action."
                    },
                saved = false, save_reopen = "not_performed"
            });
        }
        catch (Exception verificationError)
        {
            try
            {
                ElementId[] generatedIds = routeElementIds.Concat(fittingElementIds).Distinct().ToArray();
                using Transaction cleanup = new Transaction(document, "NextAI: remove unverified native MEP route");
                cleanup.Start();
                foreach (ElementId id in generatedIds)
                    if (document.GetElement(id) is not null) document.Delete(id);
                cleanup.Commit();
                ElementId[] remainingIds = generatedIds
                    .Where(id => document.GetElement(id) is not null).ToArray();
                if (remainingIds.Length > 0)
                    throw new InvalidOperationException(
                        "Revit retained unverified MEP route or fitting elements after cleanup: " +
                        string.Join(", ", remainingIds.Select(id => id.ToString())));
                // A failed post-commit receipt must not leave equipment attached
                // to deleted route geometry. The endpoint connectors were proven
                // unconnected before mutation, so both must be open again.
                if (hasStartConnection)
                {
                    _ = ResolveMepEndpointConnector(
                        document, startConnectionDescriptor, routeKind,
                        internalPoints[0], internalPoints[1], requireUnconnected: true);
                    _ = ResolveMepEndpointConnector(
                        document, endConnectionDescriptor, routeKind,
                        internalPoints[internalPoints.Count - 1],
                        internalPoints[internalPoints.Count - 2], requireUnconnected: true);
                }
            }
            catch (Exception cleanupError)
            {
                throw new AggregateException(
                    "Revit MEP route read-back failed and cleanup could not prove removal of every generated segment/fitting.",
                    verificationError, cleanupError);
            }
            throw new InvalidOperationException(
                "Revit MEP route read-back failed; the generated route was removed instead of returning an unverified success receipt.",
                verificationError);
        }
    }

    private static string CreateMepTee(
        UIApplication uiapp, Document document, string requestId, string operationId, JsonElement arguments)
    {
        if (ReadString(arguments, "units") != "mm")
            throw new InvalidDataException("Revit MEP tee connector coordinates must use millimetres.");
        string routeKind = ReadString(arguments, "route_kind");
        if (routeKind is not ("pipe" or "duct"))
            throw new InvalidDataException("Revit native tee fittings currently support Pipe or Duct connectors only.");

        Connector Resolve(string name) =>
            ResolveMepTeeConnector(document, arguments.GetProperty(name), routeKind, requireUnconnected: true);

        Connector runStart = Resolve("run_start");
        Connector runEnd = Resolve("run_end");
        Connector branch = Resolve("branch");
        var sourceOwners = new[] { runStart.Owner.Id, runEnd.Owner.Id, branch.Owner.Id };
        if (sourceOwners.Distinct().Count() != 3)
            throw new InvalidDataException("A Revit native tee requires three distinct Pipe/Duct owner elements.");
        double originTolerance = UnitUtils.ConvertToInternalUnits(2.0, UnitTypeId.Millimeters);
        if (runStart.Origin.DistanceTo(runEnd.Origin) > originTolerance ||
            runStart.Origin.DistanceTo(branch.Origin) > originTolerance ||
            runEnd.Origin.DistanceTo(branch.Origin) > originTolerance)
            throw new InvalidDataException("The three Revit tee connector origins must converge within 2 mm.");
        XYZ runAxis = runStart.CoordinateSystem.BasisZ.Normalize();
        XYZ oppositeRunAxis = runEnd.CoordinateSystem.BasisZ.Normalize();
        XYZ branchAxis = branch.CoordinateSystem.BasisZ.Normalize();
        if (runAxis.DotProduct(oppositeRunAxis) > -0.90 ||
            Math.Abs(runAxis.DotProduct(branchAxis)) > 0.98)
            throw new InvalidDataException("Revit tee inputs must provide opposed main-run directions and a distinct branch direction.");

        ElementId fittingId;
        string fittingUniqueId;
        using (Transaction transaction = new Transaction(document, "NextAI: create native Revit MEP tee fitting"))
        {
            transaction.Start();
            try
            {
                FamilyInstance fitting = document.Create.NewTeeFitting(runStart, runEnd, branch);
                if (fitting is null)
                    throw new InvalidOperationException("Revit did not create the native tee fitting.");
                document.Regenerate();
                fittingId = fitting.Id;
                fittingUniqueId = fitting.UniqueId;
                ConnectorManager? fittingManager = fitting.MEPModel?.ConnectorManager;
                if (fittingManager is null || fittingManager.Connectors.Size != 3 ||
                    fittingManager.Connectors.Cast<Connector>().Count(item => item.IsConnected) != 3)
                    throw new InvalidOperationException("The newly created Revit tee must expose three connected physical fitting connectors.");
                foreach (Connector input in new[] { runStart, runEnd, branch })
                {
                    bool reciprocal = fittingManager.Connectors.Cast<Connector>().Any(fittingConnector =>
                        fittingConnector.AllRefs.Cast<Connector>().Any(reference =>
                            reference.Owner.Id.Equals(input.Owner.Id) && reference.Id == input.Id));
                    if (!input.IsConnected || !reciprocal)
                        throw new InvalidOperationException("The Revit tee did not establish reciprocal links to all three exact source connectors.");
                }
                transaction.Commit();
            }
            catch
            {
                if (transaction.GetStatus() == TransactionStatus.Started)
                    transaction.RollBack();
                throw;
            }
        }

        try
        {
            Element persistedElement = document.GetElement(fittingId)
                ?? throw new InvalidOperationException("The committed Revit tee fitting is missing.");
            if (!string.Equals(persistedElement.UniqueId, fittingUniqueId, StringComparison.Ordinal) ||
                persistedElement is not FamilyInstance persistedFitting ||
                persistedFitting.MEPModel?.ConnectorManager.Connectors.Size != 3)
                throw new InvalidOperationException("The committed Revit tee fitting failed exact native identity/read-back.");
            Connector persistedStart = ResolveMepTeeConnector(
                document, arguments.GetProperty("run_start"), routeKind, requireUnconnected: false);
            Connector persistedEnd = ResolveMepTeeConnector(
                document, arguments.GetProperty("run_end"), routeKind, requireUnconnected: false);
            Connector persistedBranch = ResolveMepTeeConnector(
                document, arguments.GetProperty("branch"), routeKind, requireUnconnected: false);
            Connector[] inputs = { persistedStart, persistedEnd, persistedBranch };
            Connector[] fittingConnectors = persistedFitting.MEPModel!.ConnectorManager.Connectors
                .Cast<Connector>().ToArray();
            foreach (Connector input in inputs)
            {
                if (!input.IsConnected || !fittingConnectors.Any(fittingConnector =>
                    fittingConnector.AllRefs.Cast<Connector>().Any(reference =>
                        reference.Owner.Id.Equals(input.Owner.Id) && reference.Id == input.Id)))
                    throw new InvalidOperationException("The committed Revit tee connector graph failed reciprocal post-commit verification.");
            }
            return JsonSerializer.Serialize(new
            {
                request_id = requestId, operation_id = operationId,
                host_id = "revit", host_version = uiapp.Application.VersionNumber,
                document_id = ActiveDocumentId(document), tool_id = "revit.create_mep_tee",
                status = "succeeded", verified = true,
                native_operation = "Autodesk.Revit.Creation.Document.NewTeeFitting with three physical Pipe/Duct connectors",
                native_object_ids = new[] { fittingId.ToString() },
                native_fitting_element_ids = new[] { fittingId.ToString() },
                native_unique_ids = new[] { fittingUniqueId },
                connectivity = new
                {
                    route_kind = routeKind,
                    source_connector_count = 3,
                    fitting_connector_count = 3,
                    all_source_connectors_connected = true,
                    reciprocal_connector_references_read_back = true,
                    native_fitting_identity_read_back = true,
                    whole_network_graph_verified = false
                },
                verification = new
                {
                    fitting_is_native_family_instance = true,
                    fitting_has_three_connectors = true,
                    all_three_source_connectors_connected = true,
                    all_three_reciprocal_references_present = true
                },
                limitations = new[] {
                    "This verifies one native tee and its three exact connector links, not the complete connected building system graph.",
                    "Only Revit Pipe and Duct tee fittings are supported by this action. Electrical cable-tray/conduit branches require distinct host-supported fittings.",
                    "Fitting family availability and connector compatibility remain Revit-project dependent.",
                    "Hydraulic/airflow sizing, pressure loss, clash analysis, access zones, code compliance and save/close/reopen are not performed."
                },
                saved = false, save_reopen = "not_performed"
            });
        }
        catch (Exception verificationError)
        {
            try
            {
                using Transaction cleanup = new Transaction(document, "NextAI: remove unverified Revit MEP tee fitting");
                cleanup.Start();
                if (document.GetElement(fittingId) is not null) document.Delete(fittingId);
                cleanup.Commit();
                if (document.GetElement(fittingId) is not null)
                    throw new InvalidOperationException("The unverified Revit tee fitting could not be removed.");
            }
            catch (Exception cleanupError)
            {
                throw new InvalidOperationException(
                    "Revit tee verification failed and native cleanup could not be confirmed: " +
                    verificationError.Message + " / " + cleanupError.Message, verificationError);
            }
            throw new InvalidOperationException(
                "Revit tee verification failed; the newly created fitting was removed: " + verificationError.Message,
                verificationError);
        }
    }

    private static string InspectMepNetwork(
        UIApplication uiapp, Document document, string requestId, string operationId, JsonElement arguments)
    {
        JsonElement seedNodes = arguments.GetProperty("seed_element_ids");
        JsonElement expectedNodes = arguments.GetProperty("expected_component_element_ids");
        JsonElement permittedOpenNodes = arguments.GetProperty("permitted_open_end_connectors");
        var seeds = new HashSet<ElementId>();
        var expected = new HashSet<ElementId>();
        foreach (JsonElement value in seedNodes.EnumerateArray())
        {
            if (!long.TryParse(value.GetString(), NumberStyles.None, CultureInfo.InvariantCulture, out long raw))
                throw new InvalidDataException("Network seed element IDs must be decimal Revit ElementIds.");
            ElementId id = CreateElementId(raw);
            if (document.GetElement(id) is null || !seeds.Add(id))
                throw new InvalidOperationException("Network seed IDs must resolve uniquely in the active Revit project.");
        }
        foreach (JsonElement value in expectedNodes.EnumerateArray())
        {
            if (!long.TryParse(value.GetString(), NumberStyles.None, CultureInfo.InvariantCulture, out long raw))
                throw new InvalidDataException("Expected network element IDs must be decimal Revit ElementIds.");
            ElementId id = CreateElementId(raw);
            if (document.GetElement(id) is null || !expected.Add(id))
                throw new InvalidOperationException("Expected network element IDs must resolve uniquely in the active Revit project.");
        }
        if (!seeds.IsSubsetOf(expected))
            throw new InvalidDataException("Every Revit network seed must belong to the expected connected component.");

        var permittedOpen = new HashSet<string>(StringComparer.Ordinal);
        foreach (JsonElement value in permittedOpenNodes.EnumerateArray())
        {
            string elementId = ReadString(value, "element_id");
            string uniqueId = ReadString(value, "element_unique_id");
            if (!int.TryParse(ReadString(value, "connector_id"), NumberStyles.None,
                    CultureInfo.InvariantCulture, out int connectorId))
            {
                if (!value.TryGetProperty("connector_id", out JsonElement connectorNode) ||
                    !connectorNode.TryGetInt32(out connectorId) || connectorId < 0)
                    throw new InvalidDataException("Permitted open-end connector IDs must be exact non-negative integers.");
            }
            Element owner = document.GetElement(CreateElementId(
                long.Parse(elementId, CultureInfo.InvariantCulture)))
                ?? throw new InvalidOperationException("A permitted open connector owner is missing.");
            if (!string.Equals(owner.UniqueId, uniqueId, StringComparison.Ordinal))
                throw new InvalidOperationException("A permitted open connector owner UniqueId changed.");
            string key = elementId + "|" + uniqueId + "|" + connectorId.ToString(CultureInfo.InvariantCulture);
            if (!permittedOpen.Add(key))
                throw new InvalidDataException("Permitted open-end connector identities must be unique.");
        }

        const int elementLimit = 2000;
        const int connectorLimit = 10000;
        var queue = new Queue<ElementId>(seeds);
        var discovered = new HashSet<ElementId>();
        var elementRows = new List<object>();
        var edges = new HashSet<string>(StringComparer.Ordinal);
        var edgeRows = new List<object>();
        var openConnectors = new List<string>();
        var unexpectedOpenConnectors = new List<string>();
        int inspectedConnectorCount = 0;
        bool truncated = false;
        while (queue.Count > 0)
        {
            ElementId currentId = queue.Dequeue();
            if (!discovered.Add(currentId)) continue;
            if (discovered.Count > elementLimit)
            {
                truncated = true;
                break;
            }
            Element owner = document.GetElement(currentId)
                ?? throw new InvalidOperationException("A connected Revit MEP element disappeared during graph inspection.");
            ConnectorManager? manager = GetMepConnectorManager(owner);
            if (manager is null)
                throw new InvalidOperationException("A connected network element has no supported MEP ConnectorManager.");
            int total = 0, connected = 0;
            foreach (Connector connector in manager.Connectors.Cast<Connector>()
                .Where(item => item.ConnectorType == ConnectorType.End)
                .Where(item => item.Domain is Domain.DomainPiping or Domain.DomainHvac or Domain.DomainCableTrayConduit))
            {
                inspectedConnectorCount++;
                if (inspectedConnectorCount > connectorLimit)
                {
                    truncated = true;
                    break;
                }
                total++;
                string connectorKey = owner.Id.ToString() + "|" + owner.UniqueId + "|" +
                    connector.Id.ToString(CultureInfo.InvariantCulture);
                if (!connector.IsConnected)
                {
                    openConnectors.Add(connectorKey);
                    if (!permittedOpen.Contains(connectorKey)) unexpectedOpenConnectors.Add(connectorKey);
                    continue;
                }
                connected++;
                foreach (Connector reference in connector.AllRefs.Cast<Connector>()
                    .Where(item => item.ConnectorType == ConnectorType.End &&
                        item.Domain == connector.Domain && !item.Owner.Id.Equals(owner.Id)))
                {
                    string otherKey = reference.Owner.Id.ToString() + "|" + reference.Id.ToString(CultureInfo.InvariantCulture);
                    string edgeKey = string.CompareOrdinal(connectorKey, otherKey) <= 0
                        ? connectorKey + "<->" + otherKey : otherKey + "<->" + connectorKey;
                    if (edges.Add(edgeKey))
                    {
                        edgeRows.Add(new
                        {
                            from_element_id = owner.Id.ToString(),
                            from_element_unique_id = owner.UniqueId,
                            from_connector_id = connector.Id,
                            to_element_id = reference.Owner.Id.ToString(),
                            to_element_unique_id = reference.Owner.UniqueId,
                            to_connector_id = reference.Id
                        });
                    }
                    if (!discovered.Contains(reference.Owner.Id))
                        queue.Enqueue(reference.Owner.Id);
                }
            }
            if (truncated) break;
            elementRows.Add(new
            {
                element_id = owner.Id.ToString(),
                unique_id = owner.UniqueId,
                category = owner.Category?.Name ?? string.Empty,
                name = owner.Name,
                physical_end_connector_count = total,
                connected_physical_end_connector_count = connected
            });
        }

        bool expectedMatches = !truncated && discovered.SetEquals(expected);
        bool everyOpenIsPermitted = unexpectedOpenConnectors.Count == 0 &&
            openConnectors.All(permittedOpen.Contains) &&
            permittedOpen.All(key => openConnectors.Contains(key, StringComparer.Ordinal));
        bool graphVerified = expectedMatches && everyOpenIsPermitted && edges.Count > 0;
        return JsonSerializer.Serialize(new
        {
            schema_version = "nextai.revit-mep-network-audit.v1",
            request_id = requestId, operation_id = operationId,
            host_id = "revit", host_version = uiapp.Application.VersionNumber,
            document_id = ActiveDocumentId(document), tool_id = "revit.inspect_mep_network",
            status = graphVerified ? "connected_component_verified" : "connected_component_incomplete",
            verified = graphVerified, read_only = true,
            seed_element_ids = seeds.Select(id => id.ToString()).ToArray(),
            expected_component_element_ids = expected.Select(id => id.ToString()).ToArray(),
            discovered_component_element_ids = discovered.Select(id => id.ToString()).ToArray(),
            elements = elementRows, edges = edgeRows,
            open_end_connectors = openConnectors,
            unexpected_open_end_connectors = unexpectedOpenConnectors,
            permitted_open_end_connectors = permittedOpen.ToArray(),
            connector_count_inspected = inspectedConnectorCount,
            connected_edge_count = edges.Count,
            inventory_truncated = truncated,
            verification = new
            {
                expected_component_identity_matches = expectedMatches,
                no_unapproved_open_physical_end_connectors = everyOpenIsPermitted,
                connected_edges_present = edges.Count > 0,
                traversal_within_limits = !truncated
            },
            limitations = new[] {
                "This verifies the connected physical MEP component reachable from the supplied seeds in the active Revit document only.",
                "The caller must supply the complete expected element ID set and explicitly enumerate legitimate open terminal connectors.",
                "Linked-model systems, electrical logical circuit graphs, equipment schedules, hydraulic/airflow sizing, code compliance and save/close/reopen are not verified."
            }
        });
    }

    private static string CreateMepSegment(UIApplication uiapp, Document document,
        string requestId, string operationId, JsonElement arguments)
    {
        if (ReadString(arguments, "units") != "mm" ||
            ReadString(arguments, "coordinate_system") != "project_internal_origin")
            throw new InvalidDataException("Revit native MEP segments require millimetres from the project internal origin.");
        string routeKind = ReadString(arguments, "route_kind");
        if (routeKind is not ("pipe" or "duct" or "conduit" or "cable_tray"))
            throw new InvalidDataException("Revit native MEP segment route_kind must be pipe, duct, conduit, or cable_tray.");

        static ElementId ReadNumericElementId(Document document, JsonElement args, string property)
        {
            string text = ReadString(args, property);
            if (!long.TryParse(text, System.Globalization.NumberStyles.None,
                    System.Globalization.CultureInfo.InvariantCulture, out long numeric))
                throw new InvalidDataException(property + " must be a decimal ElementId from the active project.");
            ElementId id = CreateElementId(numeric);
            if (document.GetElement(id) is null)
                throw new InvalidOperationException(property + " does not resolve to an element in the active Revit project.");
            return id;
        }

        ElementId? systemTypeId = null;
        if (routeKind == "pipe")
        {
            ElementId systemId = ReadNumericElementId(document, arguments, "system_type_id");
            systemTypeId = systemId;
            if (document.GetElement(systemId) is not PipingSystemType)
                throw new InvalidDataException("system_type_id must identify a loaded Revit PipingSystemType for a pipe.");
        }
        else if (routeKind == "duct")
        {
            ElementId systemId = ReadNumericElementId(document, arguments, "system_type_id");
            systemTypeId = systemId;
            if (document.GetElement(systemId) is not MechanicalSystemType)
                throw new InvalidDataException("system_type_id must identify a loaded Revit MechanicalSystemType for a duct.");
        }

        ElementId curveTypeId = ReadNumericElementId(document, arguments, "curve_type_id");
        ElementId levelId = ReadNumericElementId(document, arguments, "level_id");
        if (document.GetElement(levelId) is not Level)
            throw new InvalidDataException("level_id must identify a native Revit Level.");
        if (routeKind == "pipe" && document.GetElement(curveTypeId) is not PipeType)
            throw new InvalidDataException("curve_type_id must identify a loaded Revit PipeType.");
        if (routeKind == "duct" && document.GetElement(curveTypeId) is not DuctType)
            throw new InvalidDataException("curve_type_id must identify a loaded Revit DuctType.");
        if (routeKind == "conduit" && document.GetElement(curveTypeId) is not ConduitType)
            throw new InvalidDataException("curve_type_id must identify a loaded Revit ConduitType.");
        if (routeKind == "cable_tray" && document.GetElement(curveTypeId) is not CableTrayType)
            throw new InvalidDataException("curve_type_id must identify a loaded Revit CableTrayType.");

        XYZ startMm = ReadPoint(arguments.GetProperty("start_mm"));
        XYZ endMm = ReadPoint(arguments.GetProperty("end_mm"));
        XYZ start = ToInternal(startMm);
        XYZ end = ToInternal(endMm);
        double lengthMm = startMm.DistanceTo(endMm);
        if (double.IsNaN(lengthMm) || double.IsInfinity(lengthMm) || lengthMm < 2.6 || lengthMm > 1000000)
            throw new InvalidDataException("Revit MEP straight segment length must be at least 2.6 mm and no more than 1,000,000 mm.");

        double requestedDiameterMm = routeKind is "pipe" or "conduit"
            ? RequiredFinite(arguments, "diameter_mm", 6, 2000) : 0;
        double requestedWidthMm = routeKind is "duct" or "cable_tray"
            ? RequiredFinite(arguments, "width_mm", 50, 5000) : 0;
        double requestedHeightMm = routeKind is "duct" or "cable_tray"
            ? RequiredFinite(arguments, "height_mm", 50, 5000) : 0;
        string label = ReadString(arguments, "label");
        ElementId resultId;
        string resultUniqueId;
        double actualLengthMm;
        double actualDiameterMm = 0;
        double actualWidthMm = 0;
        double actualHeightMm = 0;
        int connectorCount;
        int connectedConnectorCount;
        using (Transaction transaction = new Transaction(document, "NextAI: create native Revit " + routeKind))
        {
            transaction.Start();
            MEPCurve created;
            if (routeKind == "pipe")
            {
                Pipe pipe = Pipe.Create(document, systemTypeId!, curveTypeId, levelId, start, end);
                Parameter diameter = pipe.get_Parameter(BuiltInParameter.RBS_PIPE_DIAMETER_PARAM)
                    ?? throw new InvalidOperationException("Revit Pipe has no writable diameter parameter.");
                if (diameter.IsReadOnly)
                    throw new InvalidOperationException("The loaded Revit PipeType does not permit diameter changes for this pipe.");
                diameter.Set(UnitUtils.ConvertToInternalUnits(requestedDiameterMm, UnitTypeId.Millimeters));
                created = pipe;
            }
            else if (routeKind == "duct")
            {
                Duct duct = Duct.Create(document, systemTypeId!, curveTypeId, levelId, start, end);
                Parameter width = duct.get_Parameter(BuiltInParameter.RBS_CURVE_WIDTH_PARAM)
                    ?? throw new InvalidOperationException("Revit Duct has no writable width parameter.");
                Parameter height = duct.get_Parameter(BuiltInParameter.RBS_CURVE_HEIGHT_PARAM)
                    ?? throw new InvalidOperationException("Revit Duct has no writable height parameter.");
                if (width.IsReadOnly || height.IsReadOnly)
                    throw new InvalidOperationException("The loaded Revit DuctType does not permit width/height changes for this duct.");
                width.Set(UnitUtils.ConvertToInternalUnits(requestedWidthMm, UnitTypeId.Millimeters));
                height.Set(UnitUtils.ConvertToInternalUnits(requestedHeightMm, UnitTypeId.Millimeters));
                created = duct;
            }
            else if (routeKind == "conduit")
            {
                Conduit conduit = Conduit.Create(document, curveTypeId, start, end, levelId);
                Parameter diameter = conduit.get_Parameter(BuiltInParameter.RBS_CONDUIT_DIAMETER_PARAM)
                    ?? throw new InvalidOperationException("Revit Conduit has no writable diameter parameter.");
                if (diameter.IsReadOnly)
                    throw new InvalidOperationException("The loaded Revit ConduitType does not permit diameter changes.");
                diameter.Set(UnitUtils.ConvertToInternalUnits(requestedDiameterMm, UnitTypeId.Millimeters));
                created = conduit;
            }
            else
            {
                CableTray tray = CableTray.Create(document, curveTypeId, start, end, levelId);
                Parameter width = tray.get_Parameter(BuiltInParameter.RBS_CABLETRAY_WIDTH_PARAM)
                    ?? throw new InvalidOperationException("Revit CableTray has no width parameter.");
                Parameter height = tray.get_Parameter(BuiltInParameter.RBS_CABLETRAY_HEIGHT_PARAM)
                    ?? throw new InvalidOperationException("Revit CableTray has no height parameter.");
                if (width.IsReadOnly || height.IsReadOnly)
                    throw new InvalidOperationException("The loaded Revit CableTrayType does not permit width/height changes.");
                width.Set(UnitUtils.ConvertToInternalUnits(requestedWidthMm, UnitTypeId.Millimeters));
                height.Set(UnitUtils.ConvertToInternalUnits(requestedHeightMm, UnitTypeId.Millimeters));
                created = tray;
            }

            if (label.Length > 0)
            {
                Parameter? mark = created.get_Parameter(BuiltInParameter.ALL_MODEL_MARK);
                if (mark is not null && !mark.IsReadOnly) mark.Set(label);
            }
            document.Regenerate();

            if (created.Location is not LocationCurve location)
                throw new InvalidOperationException("The new Revit MEP element has no native LocationCurve.");
            XYZ actualStart = location.Curve.GetEndPoint(0);
            XYZ actualEnd = location.Curve.GetEndPoint(1);
            double endpointTolerance = UnitUtils.ConvertToInternalUnits(1.0, UnitTypeId.Millimeters);
            if (actualStart.DistanceTo(start) > endpointTolerance || actualEnd.DistanceTo(end) > endpointTolerance)
                throw new InvalidOperationException("Revit changed the approved MEP segment endpoints beyond 1 mm.");

            actualLengthMm = UnitUtils.ConvertFromInternalUnits(
                location.Curve.Length, UnitTypeId.Millimeters);
            if (Math.Abs(actualLengthMm - lengthMm) > 1.0)
                throw new InvalidOperationException("Revit native MEP segment length does not match the requested geometry.");
            if (routeKind is "pipe" or "conduit")
            {
                BuiltInParameter diameterParameter = routeKind == "pipe"
                    ? BuiltInParameter.RBS_PIPE_DIAMETER_PARAM
                    : BuiltInParameter.RBS_CONDUIT_DIAMETER_PARAM;
                Parameter? diameter = created.get_Parameter(diameterParameter);
                if (diameter is null)
                    throw new InvalidOperationException("Created Revit " + routeKind + " has no diameter parameter.");
                actualDiameterMm = UnitUtils.ConvertFromInternalUnits(
                    diameter.AsDouble(), UnitTypeId.Millimeters);
                if (Math.Abs(actualDiameterMm - requestedDiameterMm) > 0.1)
                    throw new InvalidOperationException("Created Revit " + routeKind + " diameter differs from the request.");
            }
            else
            {
                BuiltInParameter widthParameter = routeKind == "duct"
                    ? BuiltInParameter.RBS_CURVE_WIDTH_PARAM
                    : BuiltInParameter.RBS_CABLETRAY_WIDTH_PARAM;
                BuiltInParameter heightParameter = routeKind == "duct"
                    ? BuiltInParameter.RBS_CURVE_HEIGHT_PARAM
                    : BuiltInParameter.RBS_CABLETRAY_HEIGHT_PARAM;
                Parameter? width = created.get_Parameter(widthParameter);
                Parameter? height = created.get_Parameter(heightParameter);
                if (width is null || height is null)
                    throw new InvalidOperationException("Created Revit " + routeKind + " has no width/height parameters.");
                actualWidthMm = UnitUtils.ConvertFromInternalUnits(
                    width.AsDouble(), UnitTypeId.Millimeters);
                actualHeightMm = UnitUtils.ConvertFromInternalUnits(
                    height.AsDouble(), UnitTypeId.Millimeters);
                if (Math.Abs(actualWidthMm - requestedWidthMm) > 0.1 ||
                    Math.Abs(actualHeightMm - requestedHeightMm) > 0.1)
                    throw new InvalidOperationException("Created Revit " + routeKind + " size differs from the requested width/height.");
            }

            connectorCount = created.ConnectorManager.Connectors.Size;
            connectedConnectorCount = created.ConnectorManager.Connectors
                .Cast<Connector>().Count(connector => connector.IsConnected);
            if (connectorCount != 2)
                throw new InvalidOperationException("The native Revit MEP straight element did not return exactly two end connectors.");
            resultId = created.Id;
            resultUniqueId = created.UniqueId;
            transaction.Commit();
        }

        double persistedLengthMm;
        try
        {
            if (document.GetElement(resultId) is not MEPCurve persistedCurve ||
                persistedCurve.Location is not LocationCurve persistedLocation)
                throw new InvalidOperationException("Revit could not read back the committed native MEP curve.");
            persistedLengthMm = UnitUtils.ConvertFromInternalUnits(
                persistedLocation.Curve.Length, UnitTypeId.Millimeters);
            if (Math.Abs(persistedLengthMm - lengthMm) > 1.0)
                throw new InvalidOperationException("Committed Revit MEP curve geometry failed post-transaction read-back.");

            if (routeKind == "pipe")
            {
                Parameter? persistedDiameter = persistedCurve.get_Parameter(BuiltInParameter.RBS_PIPE_DIAMETER_PARAM);
                if (persistedDiameter is null)
                    throw new InvalidOperationException("Persisted Revit pipe has no diameter parameter.");
                actualDiameterMm = UnitUtils.ConvertFromInternalUnits(
                    persistedDiameter.AsDouble(), UnitTypeId.Millimeters);
                if (Math.Abs(actualDiameterMm - requestedDiameterMm) > 0.1)
                    throw new InvalidOperationException("Persisted Revit pipe diameter changed after transaction commit.");
            }
            else if (routeKind == "duct")
            {
                Parameter? persistedWidth = persistedCurve.get_Parameter(BuiltInParameter.RBS_CURVE_WIDTH_PARAM);
                Parameter? persistedHeight = persistedCurve.get_Parameter(BuiltInParameter.RBS_CURVE_HEIGHT_PARAM);
                if (persistedWidth is null || persistedHeight is null)
                    throw new InvalidOperationException("Persisted Revit duct has no width/height parameters.");
                actualWidthMm = UnitUtils.ConvertFromInternalUnits(
                    persistedWidth.AsDouble(), UnitTypeId.Millimeters);
                actualHeightMm = UnitUtils.ConvertFromInternalUnits(
                    persistedHeight.AsDouble(), UnitTypeId.Millimeters);
                if (Math.Abs(actualWidthMm - requestedWidthMm) > 0.1 ||
                    Math.Abs(actualHeightMm - requestedHeightMm) > 0.1)
                    throw new InvalidOperationException("Persisted Revit duct width/height changed after transaction commit.");
            }
            else if (routeKind == "conduit")
            {
                Parameter? persistedDiameter = persistedCurve.get_Parameter(BuiltInParameter.RBS_CONDUIT_DIAMETER_PARAM);
                if (persistedDiameter is null)
                    throw new InvalidOperationException("Persisted Revit conduit has no diameter parameter.");
                actualDiameterMm = UnitUtils.ConvertFromInternalUnits(
                    persistedDiameter.AsDouble(), UnitTypeId.Millimeters);
                if (Math.Abs(actualDiameterMm - requestedDiameterMm) > 0.1)
                    throw new InvalidOperationException("Persisted Revit conduit diameter changed after transaction commit.");
            }
            else
            {
                Parameter? persistedWidth = persistedCurve.get_Parameter(BuiltInParameter.RBS_CABLETRAY_WIDTH_PARAM);
                Parameter? persistedHeight = persistedCurve.get_Parameter(BuiltInParameter.RBS_CABLETRAY_HEIGHT_PARAM);
                if (persistedWidth is null || persistedHeight is null)
                    throw new InvalidOperationException("Persisted Revit cable tray has no width/height parameters.");
                actualWidthMm = UnitUtils.ConvertFromInternalUnits(
                    persistedWidth.AsDouble(), UnitTypeId.Millimeters);
                actualHeightMm = UnitUtils.ConvertFromInternalUnits(
                    persistedHeight.AsDouble(), UnitTypeId.Millimeters);
                if (Math.Abs(actualWidthMm - requestedWidthMm) > 0.1 ||
                    Math.Abs(actualHeightMm - requestedHeightMm) > 0.1)
                    throw new InvalidOperationException("Persisted Revit cable tray width/height changed after transaction commit.");
            }
            connectorCount = persistedCurve.ConnectorManager.Connectors.Size;
            connectedConnectorCount = persistedCurve.ConnectorManager.Connectors
                .Cast<Connector>().Count(connector => connector.IsConnected);
            if (connectorCount != 2)
                throw new InvalidOperationException("Persisted Revit MEP curve does not expose two end connectors.");
        }
        catch (Exception verificationError)
        {
            try
            {
                using Transaction cleanup = new Transaction(document, "NextAI: remove unverified MEP element");
                cleanup.Start();
                if (document.GetElement(resultId) is not null)
                    document.Delete(resultId);
                cleanup.Commit();
                if (document.GetElement(resultId) is not null)
                    throw new InvalidOperationException("Revit retained the unverified native MEP element after cleanup.");
            }
            catch (Exception cleanupError)
            {
                throw new AggregateException(
                    "Revit MEP segment read-back failed and cleanup could not prove the generated element was removed.",
                    verificationError, cleanupError);
            }
            throw new InvalidOperationException(
                "Revit MEP segment read-back failed; the generated element was removed instead of returning an unverified success receipt.",
                verificationError);
        }

        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId, host_id = "revit",
            host_version = uiapp.Application.VersionNumber, document_id = ActiveDocumentId(document),
            tool_id = "revit.create_mep_segment", status = "succeeded", verified = true,
            native_operation = routeKind switch
            {
                "pipe" => "Autodesk.Revit.DB.Plumbing.Pipe.Create native piping-system element",
                "duct" => "Autodesk.Revit.DB.Mechanical.Duct.Create native mechanical-system element",
                "conduit" => "Autodesk.Revit.DB.Electrical.Conduit.Create native electrical conduit element",
                _ => "Autodesk.Revit.DB.Electrical.CableTray.Create native electrical cable tray element"
            },
            native_object_ids = new[] { resultId.ToString() },
            native_unique_ids = new[] { resultUniqueId },
            geometry = new
            {
                route_kind = routeKind, units = "mm",
                system_type_id = systemTypeId?.ToString(), curve_type_id = curveTypeId.ToString(),
                level_id = levelId.ToString(), start_mm = new[] { startMm.X, startMm.Y, startMm.Z },
                end_mm = new[] { endMm.X, endMm.Y, endMm.Z }, length_mm = persistedLengthMm,
                diameter_mm = routeKind is "pipe" or "conduit" ? actualDiameterMm : (double?)null,
                width_mm = routeKind is "duct" or "cable_tray" ? actualWidthMm : (double?)null,
                height_mm = routeKind is "duct" or "cable_tray" ? actualHeightMm : (double?)null
            },
            connectivity = new
            {
                native_end_connector_count = connectorCount,
                connected_end_connector_count = connectedConnectorCount,
                connected_to_other_native_element = false,
                network_graph_verified = false
            },
            verification = new
            {
                native_mep_element_read_back = true,
                persisted_length_matches = true,
                persisted_size_matches = true,
                exact_live_project_types_used = true
            },
            limitations = new[]
            {
                "Creates one straight native Revit Pipe, Duct, Conduit or CableTray. This does not create elbows, tees, transitions, valves, accessories, equipment or a multi-segment network.",
                "Hydraulic/airflow sizing, pressure loss, circuit calculations, clash analysis and building-code compliance are not performed.",
                "The native element is not yet saved, closed and reopened by this action."
            },
            saved = false, save_reopen = "not_performed"
        });
    }

    private static string CreateMepSchematic(UIApplication uiapp, Document document,
        string requestId, string operationId, JsonElement arguments)
    {
        string json = ReadString(arguments, "mep_drawing_json");
        if (string.IsNullOrWhiteSpace(json))
            throw new InvalidDataException("The approved Revit MEP schematic contract is empty.");
        IReadOnlyDictionary<string, object> receipt =
            RevitMEPDrawingBuilder.Build(uiapp, json, userApproved: true);
        string[] nativeIds = CollectElementIds(JsonSerializer.Serialize(receipt));
        if (nativeIds.Length == 0)
            throw new InvalidOperationException("Revit MEP schematic builder returned no native ElementIds.");
        return JsonSerializer.Serialize(new
        {
            request_id = requestId,
            operation_id = operationId,
            host_id = "revit",
            host_version = uiapp.Application.VersionNumber,
            document_id = ActiveDocumentId(document),
            tool_id = "revit.create_mep_schematic",
            status = "succeeded",
            verified = true,
            native_operation = "NextAI.Revit.RevitMEPDrawingBuilder native Revit Transaction creating DetailCurve and TextNote elements",
            native_object_ids = nativeIds,
            builder_receipt = receipt,
            verification = new
            {
                element_ids_returned = nativeIds.Length,
                builder_transaction_committed = true,
                active_view_and_level_verified = true,
                engineering_validation = "not_performed"
            },
            saved = document.IsModified == false,
            save_reopen = "not_performed",
            limitations = new[]
            {
                "This is an editable native 2D Revit MEP schematic overlay, not connected Pipe/Duct/CableTray/Conduit systems.",
                "Engineering sizing, calculations, code compliance and clash validation remain outside this tool."
            }
        });
    }

    private static string[] CollectElementIds(string json)
    {
        using JsonDocument receipt = JsonDocument.Parse(json);
        var ids = new HashSet<string>(StringComparer.Ordinal);
        void Visit(JsonElement value, string key)
        {
            if (value.ValueKind == JsonValueKind.Object)
                foreach (JsonProperty property in value.EnumerateObject()) Visit(property.Value, property.Name);
            else if (value.ValueKind == JsonValueKind.Array &&
                     key.EndsWith("_ids", StringComparison.OrdinalIgnoreCase))
                foreach (JsonElement idItem in value.EnumerateArray())
                    if (idItem.ValueKind is JsonValueKind.String or JsonValueKind.Number) ids.Add(idItem.ToString());
            else if (value.ValueKind == JsonValueKind.Array)
                foreach (JsonElement childItem in value.EnumerateArray()) Visit(childItem, key);
        }
        Visit(receipt.RootElement, "");
        return ids.OrderBy(value => value, StringComparer.Ordinal).ToArray();
    }

    private static string CreateDetailCurve(UIApplication uiapp, Document document,
        string requestId, string operationId, JsonElement arguments)
    {
        if (ReadString(arguments, "units") != "mm" ||
            ReadString(arguments, "coordinate_system") != "active_view_plane")
            throw new InvalidOperationException("Revit detail curves must use millimetres on the active view plane.");
        View view = uiapp.ActiveUIDocument.ActiveView;
        if (view is null || view.IsTemplate || view is View3D)
            throw new InvalidOperationException("Revit DetailCurve requires an active, non-template 2D view.");
        XYZ startInput = ReadPoint(arguments.GetProperty("start"));
        XYZ endInput = ReadPoint(arguments.GetProperty("end"));
        XYZ start = ToInternal(startInput);
        XYZ end = ToInternal(endInput);
        if (start.DistanceTo(end) <= 1e-9)
            throw new InvalidOperationException("A Revit DetailCurve must have non-zero length.");
        XYZ normal = view.ViewDirection.Normalize();
        double startDistance = Math.Abs(normal.DotProduct(start - view.Origin));
        double endDistance = Math.Abs(normal.DotProduct(end - view.Origin));
        if (startDistance > 1e-6 || endDistance > 1e-6)
            throw new InvalidOperationException("Both detail-curve endpoints must lie on the active Revit view plane.");

        ElementId detailId;
        using (Transaction transaction = new Transaction(document, "NextAI: create native Revit detail curve"))
        {
            transaction.Start();
            try
            {
                Autodesk.Revit.DB.Line line = Autodesk.Revit.DB.Line.CreateBound(start, end);
                DetailCurve detail = document.Create.NewDetailCurve(view, line);
                document.Regenerate();
                if (document.GetElement(detail.Id) is not DetailCurve created ||
                    created.OwnerViewId != view.Id ||
                    created.GeometryCurve is null)
                    throw new InvalidOperationException("Revit did not retain a native DetailCurve in the requested view.");
                if (created.GeometryCurve.GetEndPoint(0).DistanceTo(start) > 1e-7 ||
                    created.GeometryCurve.GetEndPoint(1).DistanceTo(end) > 1e-7)
                    throw new InvalidOperationException("Revit DetailCurve endpoint verification failed.");
                detailId = detail.Id;
                transaction.Commit();
            }
            catch
            {
                if (transaction.GetStatus() == TransactionStatus.Started) transaction.RollBack();
                throw;
            }
        }

        if (document.GetElement(detailId) is not DetailCurve persisted ||
            persisted.OwnerViewId != view.Id || persisted.GeometryCurve is null)
            throw new InvalidOperationException("Revit could not read back the native DetailCurve after commit.");
        double lengthMm = UnitUtils.ConvertFromInternalUnits(
            persisted.GeometryCurve.Length, UnitTypeId.Millimeters);
        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId, host_id = "revit",
            host_version = uiapp.Application.VersionNumber, document_id = ActiveDocumentId(document),
            tool_id = "revit.create_detail_curve", status = "succeeded", verified = true,
            native_operation = "Autodesk.Revit.DB.Document.Create.NewDetailCurve in the active 2D view and a committed Revit Transaction",
            native_object_ids = new[] { persisted.Id.ToString() },
            native_unique_ids = new[] { persisted.UniqueId },
            view = new { id = view.Id.ToString(), name = view.Name, view_type = view.ViewType.ToString() },
            geometry = new { start_mm = new[] { startInput.X, startInput.Y, startInput.Z },
                end_mm = new[] { endInput.X, endInput.Y, endInput.Z }, length_mm = lengthMm },
            verification = new { detail_curve_read_back = true, owner_view_matches = true, endpoints_match = true },
            saved = false, save_reopen = "not_performed"
        });
    }

    private static string ModifyModelCurve(UIApplication uiapp, Document document, string requestId,
        string operationId, JsonElement arguments)
    {
        if (ReadString(arguments, "units") != "mm" ||
            ReadString(arguments, "coordinate_system") != "project_internal_origin")
            throw new InvalidOperationException("Revit model-curve modification accepts millimetres from the project internal origin.");
        if (!long.TryParse(ReadString(arguments, "element_id"), System.Globalization.NumberStyles.None,
            System.Globalization.CultureInfo.InvariantCulture, out long elementValue))
            throw new InvalidDataException("Revit element_id must be a numeric native ElementId.");
        ElementId elementId = CreateElementId(elementValue);
        if (document.GetElement(elementId) is not ModelCurve modelCurve ||
            modelCurve.Location is not LocationCurve location)
            throw new InvalidOperationException("The requested Revit ElementId is not a native ModelCurve.");
        XYZ startInput = ReadPoint(arguments.GetProperty("start"));
        XYZ endInput = ReadPoint(arguments.GetProperty("end"));
        XYZ start = ToInternal(startInput);
        XYZ end = ToInternal(endInput);
        if (start.DistanceTo(end) <= 1e-9)
            throw new InvalidOperationException("A native Revit ModelCurve must have non-zero length.");

        SketchPlane sketchPlane = modelCurve.SketchPlane;
        Plane plane = sketchPlane.GetPlane();
        double startDistance = Math.Abs(plane.Normal.DotProduct(start - plane.Origin));
        double endDistance = Math.Abs(plane.Normal.DotProduct(end - plane.Origin));
        if (startDistance > 1e-7 || endDistance > 1e-7)
            throw new InvalidOperationException("The requested endpoints do not lie on the existing Revit ModelCurve sketch plane.");

        XYZ previousStart = location.Curve.GetEndPoint(0);
        XYZ previousEnd = location.Curve.GetEndPoint(1);
        using (Transaction transaction = new Transaction(document, "NextAI: modify native model curve"))
        {
            transaction.Start();
            try
            {
                if (document.GetElement(elementId) is not ModelCurve writable ||
                    writable.Location is not LocationCurve writableLocation)
                    throw new InvalidOperationException("The target Revit ModelCurve is no longer available.");
                writableLocation.Curve = Autodesk.Revit.DB.Line.CreateBound(start, end);
                document.Regenerate();
                transaction.Commit();
            }
            catch
            {
                if (transaction.GetStatus() == TransactionStatus.Started) transaction.RollBack();
                throw;
            }
        }

        if (document.GetElement(elementId) is not ModelCurve persisted ||
            persisted.Location is not LocationCurve persistedLocation)
            throw new InvalidOperationException("Revit could not read back the modified native ModelCurve.");
        Curve actual = persistedLocation.Curve;
        if (actual.GetEndPoint(0).DistanceTo(start) > 1e-7 ||
            actual.GetEndPoint(1).DistanceTo(end) > 1e-7)
            throw new InvalidOperationException("Revit ModelCurve endpoints do not match the requested geometry.");
        double lengthMm = UnitUtils.ConvertFromInternalUnits(actual.Length, UnitTypeId.Millimeters);
        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId,
            host_id = "revit", host_version = uiapp.Application.VersionNumber,
            document_id = ActiveDocumentId(document), tool_id = "revit.modify_model_curve",
            status = "succeeded", verified = true,
            native_operation = "Autodesk.Revit.DB.ModelCurve LocationCurve edit inside a committed Revit Transaction",
            native_object_ids = new[] { persisted.Id.ToString() },
            native_unique_ids = new[] { persisted.UniqueId },
            previous_geometry = new {
                start_mm = new[] { UnitUtils.ConvertFromInternalUnits(previousStart.X, UnitTypeId.Millimeters),
                    UnitUtils.ConvertFromInternalUnits(previousStart.Y, UnitTypeId.Millimeters),
                    UnitUtils.ConvertFromInternalUnits(previousStart.Z, UnitTypeId.Millimeters) },
                end_mm = new[] { UnitUtils.ConvertFromInternalUnits(previousEnd.X, UnitTypeId.Millimeters),
                    UnitUtils.ConvertFromInternalUnits(previousEnd.Y, UnitTypeId.Millimeters),
                    UnitUtils.ConvertFromInternalUnits(previousEnd.Z, UnitTypeId.Millimeters) } },
            geometry = new { start_mm = new[] { arguments.GetProperty("start")[0].GetDouble(),
                arguments.GetProperty("start")[1].GetDouble(), arguments.GetProperty("start")[2].GetDouble() },
                end_mm = new[] { arguments.GetProperty("end")[0].GetDouble(),
                arguments.GetProperty("end")[1].GetDouble(), arguments.GetProperty("end")[2].GetDouble() },
                length_mm = lengthMm },
            verification = new { object_read_back = true, endpoints_match = true,
                existing_sketch_plane_preserved = true },
            saved = document.IsModified == false,
            save_reopen = "not_performed"
        });
    }

    private static string UndoNativeAction(UIApplication uiapp, Document document, string requestId,
        string operationId, JsonElement arguments)
    {
        string targetRequestId = ReadString(arguments, "target_request_id");
        using JsonDocument target = HostHandoffStore.ReadNativeActionResult(targetRequestId)
            ?? throw new InvalidOperationException("The target Revit native action receipt was not found.");
        JsonElement envelope = target.RootElement.GetProperty("request");
        JsonElement result = target.RootElement.GetProperty("result");
        if (ReadString(envelope, "host_id") != "revit" ||
            ReadString(result, "host_id") != "revit" ||
            ReadString(result, "document_id") != ActiveDocumentId(document) ||
            ReadString(result, "status") != "succeeded" ||
            result.GetProperty("verified").ValueKind != JsonValueKind.True)
            throw new InvalidOperationException("Only a verified successful action in the active Revit project can be undone.");
        string targetTool = ReadString(result, "tool_id");
        string[] ids = result.GetProperty("native_object_ids").EnumerateArray()
            .Select(item => item.ToString()).Distinct(StringComparer.Ordinal).ToArray();
        if (ids.Length == 0)
            throw new InvalidOperationException("The target Revit receipt contains no native ElementIds.");

        if (targetTool == "revit.modify_model_curve")
        {
            if (ids.Length != 1 || !result.TryGetProperty("previous_geometry", out JsonElement previous))
                throw new InvalidOperationException("The target Revit edit receipt has no reversible previous geometry.");
            if (!long.TryParse(ids[0], System.Globalization.NumberStyles.None,
                System.Globalization.CultureInfo.InvariantCulture, out long value))
                throw new InvalidDataException("The target Revit ElementId is invalid.");
            ElementId id = CreateElementId(value);
            XYZ start = ToInternal(ReadPoint(previous.GetProperty("start_mm")));
            XYZ end = ToInternal(ReadPoint(previous.GetProperty("end_mm")));
            if (document.GetElement(id) is not ModelCurve existing ||
                existing.Location is not LocationCurve existingLocation)
                throw new InvalidOperationException("The target Revit ModelCurve no longer exists.");
            Plane plane = existing.SketchPlane.GetPlane();
            if (Math.Abs(plane.Normal.DotProduct(start - plane.Origin)) > 1e-7 ||
                Math.Abs(plane.Normal.DotProduct(end - plane.Origin)) > 1e-7)
                throw new InvalidOperationException("The original endpoints do not lie on the target Revit sketch plane.");
            using (Transaction transaction = new Transaction(document, "NextAI: undo native ModelCurve edit"))
            {
                transaction.Start();
                existingLocation.Curve = Autodesk.Revit.DB.Line.CreateBound(start, end);
                document.Regenerate();
                transaction.Commit();
            }
            if (document.GetElement(id) is not ModelCurve restored ||
                restored.Location is not LocationCurve restoredLocation ||
                restoredLocation.Curve.GetEndPoint(0).DistanceTo(start) > 1e-7 ||
                restoredLocation.Curve.GetEndPoint(1).DistanceTo(end) > 1e-7)
                throw new InvalidOperationException("Revit could not verify restoration of the original ModelCurve geometry.");
        }
        else if (targetTool is "revit.create_model_curve" or "revit.create_floor_plan" or "revit.create_mep_schematic" or "revit.create_stair" or "revit.create_primitive_solid" or "revit.apply_solid_feature" or "revit.create_mep_segment" or "revit.create_mep_route" or "revit.create_mep_tee")
        {
            var elementIds = new List<ElementId>();
            foreach (string value in ids)
            {
                if (!long.TryParse(value, System.Globalization.NumberStyles.None,
                    System.Globalization.CultureInfo.InvariantCulture, out long numeric))
                    throw new InvalidDataException("The target Revit ElementId is invalid: " + value);
                ElementId id = CreateElementId(numeric);
                if (document.GetElement(id) is not null) elementIds.Add(id);
            }
            if (elementIds.Count == 0)
                throw new InvalidOperationException("None of the target native Revit elements still exist.");
            using (Transaction transaction = new Transaction(document, "NextAI: undo native creation"))
            {
                transaction.Start();
                document.Delete(elementIds);
                document.Regenerate();
                transaction.Commit();
            }
            if (elementIds.Any(id => document.GetElement(id) is not null))
                throw new InvalidOperationException("Revit did not delete every native object from the target action.");
            if (targetTool == "revit.create_stair")
            {
                foreach (string componentKey in new[] { "run_element_ids", "landing_element_ids" })
                {
                    if (!result.TryGetProperty(componentKey, out JsonElement componentIds) ||
                        componentIds.ValueKind != JsonValueKind.Array)
                        throw new InvalidDataException("The Revit stair receipt is missing native component IDs: " + componentKey);
                    if (componentIds.EnumerateArray().Any(item =>
                        long.TryParse(item.ToString(), System.Globalization.NumberStyles.None,
                            System.Globalization.CultureInfo.InvariantCulture, out long componentValue) &&
                        document.GetElement(CreateElementId(componentValue)) is not null))
                        throw new InvalidOperationException("Revit retained a native stair run or landing component after deleting the stair parent.");
                }
            }
        }
        else
        {
            throw new InvalidOperationException("Undo is not implemented for target Revit action type " + targetTool + ".");
        }

        return JsonSerializer.Serialize(new
        {
            request_id = requestId, operation_id = operationId, host_id = "revit",
            host_version = uiapp.Application.VersionNumber, document_id = ActiveDocumentId(document),
            tool_id = "revit.undo_native_action", status = "succeeded", verified = true,
            native_operation = "Revit native transaction reversing a previously verified NextAI action",
            native_object_ids = ids, undo_of_request_id = targetRequestId,
            verification = new { target_action_reversed = true, affected_element_ids = ids.Length },
            saved = false, save_reopen = "not_performed"
        });
    }

    private static string CreateModelCurve(UIApplication uiapp, Document document, string requestId, string operationId, JsonElement arguments)
    {
        if (ReadString(arguments, "units") != "mm" ||
            ReadString(arguments, "coordinate_system") != "project_internal_origin")
            throw new InvalidOperationException("Revit model-curve coordinates must be millimetres from the project internal origin.");

        XYZ start = ReadPoint(arguments.GetProperty("start"));
        XYZ end = ReadPoint(arguments.GetProperty("end"));
        if (start.DistanceTo(end) <= 1e-6)
            throw new InvalidOperationException("A native Revit model curve must have non-zero length.");

        XYZ startFeet = ToInternal(start);
        XYZ endFeet = ToInternal(end);
        XYZ direction = (endFeet - startFeet).Normalize();
        XYZ reference = Math.Abs(direction.DotProduct(XYZ.BasisZ)) < 0.95 ? XYZ.BasisZ : XYZ.BasisX;
        XYZ normal = direction.CrossProduct(reference).Normalize();
        Plane plane = Plane.CreateByNormalAndOrigin(normal, startFeet);

        ElementId sketchPlaneId;
        ElementId curveId;
        using (Transaction transaction = new Transaction(document, "NextAI: create native model curve"))
        {
            transaction.Start();
            try
            {
                SketchPlane sketchPlane = SketchPlane.Create(document, plane);
                Autodesk.Revit.DB.Line line = Autodesk.Revit.DB.Line.CreateBound(startFeet, endFeet);
                ModelCurve modelCurve = document.Create.NewModelCurve(line, sketchPlane);
                document.Regenerate();

                if (document.GetElement(modelCurve.Id) is not ModelCurve created ||
                    created.Location is not LocationCurve location)
                    throw new InvalidOperationException("Revit did not retain the newly created ModelCurve.");
                Curve actual = location.Curve;
                if (actual.GetEndPoint(0).DistanceTo(startFeet) > 1e-7 ||
                    actual.GetEndPoint(1).DistanceTo(endFeet) > 1e-7)
                    throw new InvalidOperationException("The Revit model curve geometry differs from the requested endpoints.");

                sketchPlaneId = sketchPlane.Id;
                curveId = modelCurve.Id;
                transaction.Commit();
            }
            catch
            {
                if (transaction.GetStatus() == TransactionStatus.Started)
                    transaction.RollBack();
                throw;
            }
        }

        if (document.GetElement(curveId) is not ModelCurve persisted ||
            persisted.Location is not LocationCurve persistedLocation)
            throw new InvalidOperationException("Revit committed the operation but its native ModelCurve cannot be read back.");
        double measuredMm = UnitUtils.ConvertFromInternalUnits(
            persistedLocation.Curve.Length, UnitTypeId.Millimeters);
        double expectedMm = start.DistanceTo(end);
        if (Math.Abs(measuredMm - expectedMm) > Math.Max(1e-5, expectedMm * 1e-8))
            throw new InvalidOperationException("Revit model-curve length verification failed.");

        return JsonSerializer.Serialize(new
        {
            request_id = requestId,
            operation_id = operationId,
            host_id = "revit",
            host_version = uiapp.Application.VersionNumber,
            document_id = ActiveDocumentId(document),
            tool_id = "revit.create_model_curve",
            status = "succeeded",
            verified = true,
            native_operation = "Autodesk.Revit.DB.Document.Create.NewModelCurve inside a committed Revit Transaction",
            native_object_ids = new[] { curveId.ToString(), sketchPlaneId.ToString() },
            native_unique_ids = new[] { persisted.UniqueId, document.GetElement(sketchPlaneId)?.UniqueId ?? string.Empty },
            transaction = new { committed = true, transaction_name = "NextAI: create native model curve" },
            geometry = new
            {
                start_mm = new[] { start.X, start.Y, start.Z },
                end_mm = new[] { end.X, end.Y, end.Z },
                length_mm = measuredMm,
                element_type = persisted.GetType().FullName
            },
            verification = new { curve_read_back = true, endpoints_match = true, measured_length_matches = true },
            saved = false,
            save_reopen = "not_performed"
        });
    }

    internal static void PublishGeometrySnapshot(Document document, string hostVersion)
    {
        var objects = new List<object>();
        XYZ? overallMin = null;
        XYZ? overallMax = null;
        var elements = new FilteredElementCollector(document)
            .WhereElementIsNotElementType()
            .WhereElementIsViewIndependent()
            .ToElements();

        foreach (Element element in elements.Take(100000))
        {
            BoundingBoxXYZ? box = null;
            try { box = element.get_BoundingBox(null); } catch { }
            if (box is not null)
            {
                XYZ min = box.Min, max = box.Max;
                overallMin = overallMin is null ? min : new XYZ(
                    Math.Min(overallMin.X, min.X), Math.Min(overallMin.Y, min.Y), Math.Min(overallMin.Z, min.Z));
                overallMax = overallMax is null ? max : new XYZ(
                    Math.Max(overallMax.X, max.X), Math.Max(overallMax.Y, max.Y), Math.Max(overallMax.Z, max.Z));
            }

            object geometry;
            object? mesh = null;
            try { mesh = TryBuildTessellatedMesh(element); } catch { }
            if (mesh is not null)
            {
                geometry = mesh;
            }
            else if (element.Location is LocationCurve locationCurve)
            {
                IList<XYZ> tessellated = locationCurve.Curve.Tessellate();
                var points = tessellated.Select(point => new[] { point.X, point.Y, point.Z }).ToArray();
                if (points.Length >= 2)
                    geometry = new { type = "polyline", closed = false, points };
                else if (box is not null)
                    geometry = new { type = "bounds", min = new[] { box.Min.X, box.Min.Y, box.Min.Z }, max = new[] { box.Max.X, box.Max.Y, box.Max.Z } };
                else
                    continue;
            }
            else if (box is not null)
            {
                geometry = new
                {
                    type = "bounds",
                    min = new[] { box.Min.X, box.Min.Y, box.Min.Z },
                    max = new[] { box.Max.X, box.Max.Y, box.Max.Z }
                };
            }
            else
            {
                continue;
            }

            string id;
#if NET8_0_OR_GREATER
            id = element.Id.Value.ToString(System.Globalization.CultureInfo.InvariantCulture);
#else
            id = element.Id.IntegerValue.ToString(System.Globalization.CultureInfo.InvariantCulture);
#endif
            string levelName = "";
            try
            {
                ElementId levelId = element.LevelId;
                if (levelId != ElementId.InvalidElementId)
                    levelName = document.GetElement(levelId)?.Name ?? "";
            }
            catch { }

            objects.Add(new
            {
                native_object_id = id,
                native_type = element.GetType().Name,
                label = element.Name,
                category = element.Category?.Name ?? "Uncategorized",
                layer_or_level = levelName,
                visible = true,
                bounds = box is null ? null : new
                {
                    min = new[] { box.Min.X, box.Min.Y, box.Min.Z },
                    max = new[] { box.Max.X, box.Max.Y, box.Max.Z }
                },
                geometry
            });
        }

        object? bounds = overallMin is null || overallMax is null ? null : new
        {
            min = new[] { overallMin.X, overallMin.Y, overallMin.Z },
            max = new[] { overallMax.X, overallMax.Y, overallMax.Z }
        };
        NativeGeometrySnapshotStore.Write(
            "revit", hostVersion, SessionId, ActiveDocumentId(document),
            304.8, "project_internal", objects.ToArray(), bounds);
    }

    private static object? TryBuildTessellatedMesh(Element element)
    {
        GeometryElement? geometry = element.get_Geometry(new Options
        {
            ComputeReferences = false,
            DetailLevel = ViewDetailLevel.Fine
        });
        if (geometry is null) return null;

        const int maximumVertices = 50000;
        const int maximumTriangles = 100000;
        var vertices = new List<double[]>();
        var triangles = new List<int[]>();
        var vertexIndex = new Dictionary<string, int>(StringComparer.Ordinal);
        bool truncated = false;

        int GetVertexIndex(XYZ point)
        {
            if (double.IsNaN(point.X) || double.IsInfinity(point.X) ||
                double.IsNaN(point.Y) || double.IsInfinity(point.Y) ||
                double.IsNaN(point.Z) || double.IsInfinity(point.Z))
                return -1;
            string key = point.X.ToString("R", System.Globalization.CultureInfo.InvariantCulture) + "|" +
                point.Y.ToString("R", System.Globalization.CultureInfo.InvariantCulture) + "|" +
                point.Z.ToString("R", System.Globalization.CultureInfo.InvariantCulture);
            if (vertexIndex.TryGetValue(key, out int existing)) return existing;
            if (vertices.Count >= maximumVertices)
            {
                truncated = true;
                return -1;
            }
            int index = vertices.Count;
            vertices.Add(new[] { point.X, point.Y, point.Z });
            vertexIndex[key] = index;
            return index;
        }

        void AddGeometry(GeometryElement items, int depth)
        {
            if (depth > 8)
            {
                truncated = true;
                return;
            }
            if (triangles.Count >= maximumTriangles || vertices.Count >= maximumVertices)
            {
                truncated = true;
                return;
            }
            foreach (GeometryObject item in items)
            {
                if (triangles.Count >= maximumTriangles || vertices.Count >= maximumVertices) break;
                if (item is Solid solid && solid.Faces.Size > 0)
                {
                    foreach (Face face in solid.Faces)
                    {
                        Mesh faceMesh;
                        try { faceMesh = face.Triangulate(); }
                        catch { continue; }
                        for (int index = 0; index < faceMesh.NumTriangles; index++)
                        {
                            if (triangles.Count >= maximumTriangles)
                            {
                                truncated = true;
                                break;
                            }
                            MeshTriangle triangle = faceMesh.get_Triangle(index);
                            int a = GetVertexIndex(triangle.get_Vertex(0));
                            int b = GetVertexIndex(triangle.get_Vertex(1));
                            int d = GetVertexIndex(triangle.get_Vertex(2));
                            if (a < 0 || b < 0 || d < 0 || a == b || b == d || d == a)
                                continue;
                            triangles.Add(new[] { a, b, d });
                        }
                    }
                }
                else if (item is GeometryInstance instance)
                {
                    try { AddGeometry(instance.GetInstanceGeometry(), depth + 1); }
                    catch { truncated = true; }
                }
            }
        }

        AddGeometry(geometry, 0);
        if (truncated || vertices.Count < 3 || triangles.Count == 0) return null;
        return new { type = "mesh", vertices, triangles };
    }

    private static string SelectElements(
        UIApplication uiapp, Document document, string requestId, string operationId, JsonElement arguments)
    {
        if (!arguments.TryGetProperty("element_ids", out JsonElement ids) ||
            ids.ValueKind != JsonValueKind.Array || ids.GetArrayLength() is < 1 or > 500)
            throw new InvalidDataException("Revit selection requires 1 to 500 exact native ElementId values.");

        var selected = new List<ElementId>();
        foreach (JsonElement item in ids.EnumerateArray())
        {
            if (item.ValueKind != JsonValueKind.String ||
                !long.TryParse(item.GetString(), System.Globalization.NumberStyles.None,
                    System.Globalization.CultureInfo.InvariantCulture, out long rawId) || rawId < 0)
                throw new InvalidDataException("Revit native element IDs must be non-negative decimal strings.");
            ElementId id = CreateElementId(rawId);
            if (document.GetElement(id) is null)
                throw new InvalidOperationException("Revit element " + rawId + " no longer exists in the active project.");
            selected.Add(id);
        }

        UIDocument? uidoc = uiapp.ActiveUIDocument;
        if (uidoc is null)
            throw new InvalidOperationException("Revit has no active UI document for native selection.");
        uidoc.Selection.SetElementIds(selected);
        return JsonSerializer.Serialize(new
        {
            request_id = requestId,
            operation_id = operationId,
            host_id = "revit",
            host_version = uiapp.Application.VersionNumber,
            document_id = ActiveDocumentId(document),
            tool_id = "revit.select_elements",
            status = "succeeded",
            verified = true,
            native_operation = "Autodesk.Revit.UI.Selection.SetElementIds on the verified native project elements",
            native_object_ids = selected.Select(id =>
#if NET8_0_OR_GREATER
                id.Value.ToString(System.Globalization.CultureInfo.InvariantCulture)
#else
                id.IntegerValue.ToString(System.Globalization.CultureInfo.InvariantCulture)
#endif
            ).ToArray(),
            selection_only = true,
            saved = document.IsModified == false,
            save_reopen = "not_performed"
        });
    }

    private static string InspectProject(UIApplication uiapp, Document document, string requestId, string operationId)
    {
        int elements = new FilteredElementCollector(document)
            .WhereElementIsNotElementType().GetElementCount();
        string[] levels = new FilteredElementCollector(document)
            .OfClass(typeof(Level)).Cast<Level>()
            .OrderBy(level => level.Elevation).Select(level => level.Name).ToArray();
        return JsonSerializer.Serialize(new
        {
            request_id = requestId,
            operation_id = operationId,
            host_id = "revit",
            host_version = uiapp.Application.VersionNumber,
            document_id = ActiveDocumentId(document),
            tool_id = "revit.inspect_project",
            status = "succeeded",
            verified = true,
            native_operation = "Autodesk.Revit.DB FilteredElementCollector project inspection",
            native_object_ids = Array.Empty<string>(),
            document = new { title = document.Title, model_element_count = elements, levels },
            saved = document.IsModified == false,
            save_reopen = "not_performed"
        });
    }

    private static XYZ ReadPoint(JsonElement value)
    {
        if (value.ValueKind != JsonValueKind.Array || value.GetArrayLength() != 3)
            throw new InvalidDataException("Revit points must contain exactly three coordinates in millimetres.");
        double[] values = value.EnumerateArray().Select(item => item.GetDouble()).ToArray();
        if (values.Any(item => double.IsNaN(item) || double.IsInfinity(item)))
            throw new InvalidDataException("Revit coordinates must be finite numbers.");
        return new XYZ(values[0], values[1], values[2]);
    }

    private static XYZ ToInternal(XYZ millimetres) => new(
        UnitUtils.ConvertToInternalUnits(millimetres.X, UnitTypeId.Millimeters),
        UnitUtils.ConvertToInternalUnits(millimetres.Y, UnitTypeId.Millimeters),
        UnitUtils.ConvertToInternalUnits(millimetres.Z, UnitTypeId.Millimeters));

    private static string ReadString(JsonElement value, string property) =>
        value.TryGetProperty(property, out JsonElement item) && item.ValueKind == JsonValueKind.String
            ? item.GetString() ?? string.Empty : string.Empty;
}
