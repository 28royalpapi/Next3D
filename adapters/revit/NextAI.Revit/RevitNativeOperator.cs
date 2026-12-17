using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Structure;
using Autodesk.Revit.UI;

namespace NextAI.Revit;

/// <summary>
/// Executes reviewed, typed edits against the active Revit document.
/// It never executes model-generated source code or arbitrary Revit commands.
/// </summary>
internal static class RevitNativeOperator
{
    private const int MaximumSteps = 20;

    internal static IReadOnlyDictionary<string, object> Execute(
        UIApplication uiapp,
        string planJson,
        bool userApproved)
    {
        if (!userApproved)
            throw new InvalidOperationException("The Revit action plan requires explicit user approval.");
        if (uiapp?.ActiveUIDocument?.Document is not Document doc)
            throw new InvalidOperationException("Open a Revit project before requesting native edits.");
        if (string.IsNullOrWhiteSpace(planJson))
            throw new ArgumentException("The Revit native operation plan is empty.", nameof(planJson));

        using JsonDocument parsed = JsonDocument.Parse(planJson);
        JsonElement root = parsed.RootElement;
        if (root.ValueKind != JsonValueKind.Object ||
            ReadString(root, "schema_version") != "1.0.0" ||
            ReadString(root, "host_id") != "revit")
            throw new InvalidOperationException("The action plan is not a supported Revit native-operation plan.");

        string expectedVersion = ReadString(root, "application_version");
        string actualVersion = uiapp.Application.VersionNumber;
        if (!string.IsNullOrWhiteSpace(expectedVersion) && expectedVersion != actualVersion)
            throw new InvalidOperationException(
                "The plan targets Revit " + expectedVersion + " but the active host is Revit " + actualVersion + ".");

        if (!root.TryGetProperty("steps", out JsonElement steps) ||
            steps.ValueKind != JsonValueKind.Array ||
            steps.GetArrayLength() < 1 || steps.GetArrayLength() > MaximumSteps)
            throw new InvalidOperationException("A Revit action plan must contain between 1 and 20 typed steps.");

        var created = new List<string>();
        var modified = new List<string>();
        var deleted = new List<string>();
        var receipts = new List<Dictionary<string, object>>();

        using (Transaction transaction = new(doc, "NextAI: approved native editing plan"))
        {
            transaction.Start();
            try
            {
                int index = 0;
                foreach (JsonElement step in steps.EnumerateArray())
                {
                    index++;
                    if (step.ValueKind != JsonValueKind.Object ||
                        step.EnumerateObject().Count() != 2 ||
                        !step.TryGetProperty("tool", out JsonElement toolNode) ||
                        !step.TryGetProperty("args", out JsonElement args) ||
                        args.ValueKind != JsonValueKind.Object)
                        throw new InvalidOperationException($"Revit step {index} must contain exactly 'tool' and 'args'.");

                    string tool = toolNode.GetString() ?? "";
                    Dictionary<string, object> receipt = ExecuteStep(
                        doc, transaction, tool, args, created, modified, deleted);
                    doc.Regenerate();
                    receipt["step"] = index;
                    receipt["tool"] = tool;
                    receipts.Add(receipt);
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

        return new Dictionary<string, object>
        {
            ["status"] = "succeeded",
            ["host"] = "Autodesk Revit",
            ["application_version"] = actualVersion,
            ["document"] = doc.Title,
            ["operation_count"] = receipts.Count,
            ["created_unique_ids"] = created,
            ["modified_unique_ids"] = modified.Distinct(StringComparer.Ordinal).ToArray(),
            ["deleted_unique_ids"] = deleted,
            ["operations"] = receipts,
            ["native_transaction"] = "committed",
            ["save_reopen"] = "not_performed"
        };
    }

    private static Dictionary<string, object> ExecuteStep(
        Document doc,
        Transaction transaction,
        string tool,
        JsonElement args,
        List<string> created,
        List<string> modified,
        List<string> deleted)
    {
        switch (tool)
        {
            case "create_wall":
            {
                RequireProperties(args,
                    new[] { "start_mm", "end_mm", "base_level_id", "height_mm", "wall_type_id" },
                    new[] { "start_mm", "end_mm", "base_level_id", "height_mm" });
                XYZ start = ReadMillimetrePoint(args.GetProperty("start_mm"), "start_mm");
                XYZ end = ReadMillimetrePoint(args.GetProperty("end_mm"), "end_mm");
                if (start.DistanceTo(end) <= 1e-9)
                    throw new InvalidOperationException("A Revit wall requires distinct start and end points.");
                Level level = ResolveElement<Level>(doc, ReadRequiredString(args, "base_level_id"), "base level");
                double heightMm = ReadPositiveNumber(args, "height_mm");
                WallType wallType = args.TryGetProperty("wall_type_id", out JsonElement wallTypeId) &&
                    wallTypeId.ValueKind == JsonValueKind.String && !string.IsNullOrWhiteSpace(wallTypeId.GetString())
                    ? ResolveElement<WallType>(doc, wallTypeId.GetString()!, "wall type")
                    : new FilteredElementCollector(doc).OfClass(typeof(WallType)).Cast<WallType>()
                        .FirstOrDefault(item => item.Kind == WallKind.Basic)
                        ?? throw new InvalidOperationException("The Revit project has no basic Wall Type.");
                if (wallType.Kind != WallKind.Basic)
                    throw new InvalidOperationException("Only a basic Revit Wall Type can be used by create_wall.");
                Wall wall = Wall.Create(doc, Line.CreateBound(start, end), wallType.Id, level.Id,
                    ToInternal(heightMm), 0, false, false);
                doc.Regenerate();
                if (wall?.Location is not LocationCurve location ||
                    Math.Abs(location.Curve.Length - start.DistanceTo(end)) > ToInternal(1.0))
                    throw new InvalidOperationException("Revit did not create the requested wall geometry.");
                string id = wall.UniqueId;
                created.Add(id);
                return new Dictionary<string, object>
                {
                    ["unique_id"] = id,
                    ["element_id"] = wall.Id.IntegerValue,
                    ["length_mm"] = UnitUtils.ConvertFromInternalUnits(location.Curve.Length, UnitTypeId.Millimeters),
                    ["height_mm"] = heightMm,
                    ["level"] = level.Name,
                    ["wall_type"] = wallType.Name
                };
            }
            case "move_element":
            {
                RequireProperties(args, new[] { "element_id", "delta_mm" }, new[] { "element_id", "delta_mm" });
                Element element = ResolveElement<Element>(doc, ReadRequiredString(args, "element_id"), "element");
                string id = element.UniqueId;
                XYZ delta = ReadMillimetrePoint(args.GetProperty("delta_mm"), "delta_mm");
                ElementTransformUtils.MoveElement(doc, element.Id, delta);
                modified.Add(id);
                return new Dictionary<string, object> { ["unique_id"] = id, ["element_id"] = element.Id.IntegerValue, ["translated_mm"] = ReadTriple(args.GetProperty("delta_mm"), "delta_mm") };
            }
            case "copy_element":
            {
                RequireProperties(args, new[] { "element_id", "delta_mm" }, new[] { "element_id", "delta_mm" });
                Element source = ResolveElement<Element>(doc, ReadRequiredString(args, "element_id"), "element");
                XYZ delta = ReadMillimetrePoint(args.GetProperty("delta_mm"), "delta_mm");
                ICollection<ElementId> ids = ElementTransformUtils.CopyElement(doc, source.Id, delta);
                if (ids.Count == 0)
                    throw new InvalidOperationException("Revit returned no element IDs for the requested copy.");
                var copies = ids.Select(id => doc.GetElement(id)).Where(item => item != null).ToArray();
                if (copies.Length != ids.Count)
                    throw new InvalidOperationException("Revit could not resolve every copied element after the copy operation.");
                foreach (Element copy in copies) created.Add(copy.UniqueId);
                return new Dictionary<string, object>
                {
                    ["source_unique_id"] = source.UniqueId,
                    ["copied_unique_ids"] = copies.Select(item => item.UniqueId).ToArray(),
                    ["copied_count"] = copies.Length
                };
            }
            case "delete_element":
            {
                RequireProperties(args, new[] { "element_id" }, new[] { "element_id" });
                Element element = ResolveElement<Element>(doc, ReadRequiredString(args, "element_id"), "element");
                string id = element.UniqueId;
                ICollection<ElementId> removed = doc.Delete(element.Id);
                if (removed.Count == 0 || removed.All(item => item != element.Id))
                    throw new InvalidOperationException("Revit did not confirm deletion of the requested element.");
                deleted.Add(id);
                return new Dictionary<string, object>
                {
                    ["unique_id"] = id,
                    ["deleted_count_including_dependants"] = removed.Count
                };
            }
            case "set_parameter":
            {
                RequireProperties(args, new[] { "element_id", "parameter_name", "value_text" },
                    new[] { "element_id", "parameter_name", "value_text" });
                Element element = ResolveElement<Element>(doc, ReadRequiredString(args, "element_id"), "element");
                string id = element.UniqueId;
                string parameterName = ReadRequiredString(args, "parameter_name");
                if (element is ElementType)
                    throw new InvalidOperationException("set_parameter edits instance parameters only; do not silently change a whole Revit type.");
                IList<Parameter> matches = element.GetParameters(parameterName);
                if (matches.Count != 1)
                    throw new InvalidOperationException(
                        matches.Count == 0
                            ? "The selected Revit element has no parameter named '" + parameterName + "'."
                            : "The parameter name '" + parameterName + "' is ambiguous on this element. Use a unique shared/built-in parameter identity.");
                Parameter parameter = matches[0];
                if (parameter.IsReadOnly)
                    throw new InvalidOperationException("The requested Revit parameter is read-only.");
                string valueText = ReadRequiredString(args, "value_text");
                bool success;
                switch (parameter.StorageType)
                {
                    case StorageType.String:
                        success = parameter.Set(valueText);
                        break;
                    case StorageType.Integer:
                        if (!int.TryParse(valueText, NumberStyles.Integer, CultureInfo.InvariantCulture, out int integer))
                            throw new InvalidOperationException("The Revit integer parameter requires a whole-number value.");
                        success = parameter.Set(integer);
                        break;
                    case StorageType.Double:
                        success = parameter.SetValueString(valueText);
                        break;
                    case StorageType.ElementId:
                        Element referenced = ResolveElement<Element>(doc, valueText, "referenced element");
                        success = parameter.Set(referenced.Id);
                        break;
                    default:
                        throw new InvalidOperationException("The selected Revit parameter has an unsupported storage type.");
                }
                if (!success)
                    throw new InvalidOperationException("Revit rejected the value for parameter '" + parameterName + "'.");
                modified.Add(id);
                return new Dictionary<string, object>
                {
                    ["unique_id"] = id,
                    ["parameter_name"] = parameterName,
                    ["value"] = parameter.StorageType == StorageType.Double
                        ? parameter.AsValueString() ?? valueText
                        : valueText,
                    ["storage_type"] = parameter.StorageType.ToString()
                };
            }
            case "place_hosted_door_window":
            {
                RequireProperties(args,
                    new[] { "host_wall_id", "family_symbol_id", "offset_along_wall_mm", "sill_height_mm" },
                    new[] { "host_wall_id", "family_symbol_id", "offset_along_wall_mm", "sill_height_mm" });
                Wall wall = ResolveElement<Wall>(doc, ReadRequiredString(args, "host_wall_id"), "host wall");
                FamilySymbol symbol = ResolveElement<FamilySymbol>(doc, ReadRequiredString(args, "family_symbol_id"), "loaded family type");
                if (symbol.Category == null ||
                    (symbol.Category.Id.IntegerValue != (int)BuiltInCategory.OST_Doors &&
                     symbol.Category.Id.IntegerValue != (int)BuiltInCategory.OST_Windows))
                    throw new InvalidOperationException("The selected family type is not a native Revit Door or Window category.");
                if (wall.Location is not LocationCurve wallLocation || wallLocation.Curve is not Line axis)
                    throw new InvalidOperationException("This hosted-opening operation currently requires a straight Revit wall.");
                double offsetMm = ReadNonNegativeNumber(args, "offset_along_wall_mm");
                double sillMm = ReadNonNegativeNumber(args, "sill_height_mm");
                if (symbol.Category.Id.IntegerValue == (int)BuiltInCategory.OST_Doors && sillMm > 1e-7)
                    throw new InvalidOperationException("A hosted Revit door must use a zero sill height.");
                double offset = ToInternal(offsetMm);
                if (offset <= 0 || offset >= axis.Length)
                    throw new InvalidOperationException("The opening offset must lie strictly inside its host wall.");
                Level level = doc.GetElement(wall.LevelId) as Level
                    ?? throw new InvalidOperationException("The wall's base Level could not be resolved.");
                if (!symbol.IsActive) symbol.Activate();
                doc.Regenerate();

                XYZ point = axis.GetEndPoint(0) + axis.Direction.Multiply(offset);
                point = new XYZ(point.X, point.Y, point.Z + ToInternal(sillMm));
                FamilyInstance instance = doc.Create.NewFamilyInstance(
                    point, symbol, wall, level, StructuralType.NonStructural);
                if (instance == null || instance.Host == null || instance.Host.Id != wall.Id)
                    throw new InvalidOperationException("Revit did not confirm the requested Door/Window host relationship.");
                string instanceId = instance.UniqueId;
                created.Add(instanceId);
                return new Dictionary<string, object>
                {
                    ["unique_id"] = instanceId,
                    ["element_id"] = instance.Id.IntegerValue,
                    ["host_wall_unique_id"] = wall.UniqueId,
                    ["family"] = symbol.FamilyName,
                    ["type"] = symbol.Name,
                    ["offset_along_wall_mm"] = offsetMm,
                    ["sill_height_mm"] = sillMm,
                    ["host_relationship_verified"] = instance.Host.Id == wall.Id
                };
            }
            default:
                throw new InvalidOperationException("Unsupported Revit native tool: " + tool);
        }
    }

    private static T ResolveElement<T>(Document doc, string identity, string description) where T : Element
    {
        Element? element = doc.GetElement(identity);
        if (element == null && int.TryParse(identity, NumberStyles.Integer, CultureInfo.InvariantCulture, out int elementId))
            element = doc.GetElement(new ElementId(elementId));
        if (element is not T typed)
            throw new InvalidOperationException("The requested Revit " + description + " could not be resolved: " + identity);
        return typed;
    }

    private static XYZ ReadMillimetrePoint(JsonElement node, string name)
    {
        double[] values = ReadTriple(node, name);
        return new XYZ(ToInternal(values[0]), ToInternal(values[1]), ToInternal(values[2]));
    }

    private static double[] ReadTriple(JsonElement node, string name)
    {
        if (node.ValueKind != JsonValueKind.Array || node.GetArrayLength() != 3)
            throw new InvalidOperationException(name + " must contain exactly three coordinates in millimetres.");
        return node.EnumerateArray().Select(value =>
        {
            if (value.ValueKind != JsonValueKind.Number || !value.TryGetDouble(out double number) ||
                double.IsNaN(number) || double.IsInfinity(number))
                throw new InvalidOperationException(name + " contains a non-finite coordinate.");
            return number;
        }).ToArray();
    }

    private static double ToInternal(double millimetres) =>
        UnitUtils.ConvertToInternalUnits(millimetres, UnitTypeId.Millimeters);

    private static string ReadString(JsonElement node, string name) =>
        node.TryGetProperty(name, out JsonElement value) && value.ValueKind == JsonValueKind.String
            ? value.GetString() ?? "" : "";

    private static string ReadRequiredString(JsonElement node, string name)
    {
        string value = ReadString(node, name).Trim();
        if (value.Length == 0 || value.Length > 512)
            throw new InvalidOperationException("A valid " + name + " is required.");
        return value;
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

    private static double ReadNonNegativeNumber(JsonElement node, string name)
    {
        double value = ReadNumber(node, name);
        if (value < 0) throw new InvalidOperationException(name + " cannot be negative.");
        return value;
    }

    private static void RequireProperties(JsonElement args, IEnumerable<string> allowed, IEnumerable<string> required)
    {
        var allow = new HashSet<string>(allowed, StringComparer.Ordinal);
        foreach (JsonProperty property in args.EnumerateObject())
            if (!allow.Contains(property.Name))
                throw new InvalidOperationException("Unsupported Revit action argument: " + property.Name);
        foreach (string name in required)
            if (!args.TryGetProperty(name, out _))
                throw new InvalidOperationException("Missing required Revit action argument: " + name);
    }
}
