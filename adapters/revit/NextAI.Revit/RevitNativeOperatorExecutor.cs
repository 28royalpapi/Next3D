using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Structure;
using Autodesk.Revit.UI;
using NextAI.DotNetWorkspace;

namespace NextAI.Revit;

/// <summary>
/// Executes an approved plan against the exact active Revit document.
/// All model writes run inside one Revit Transaction on the ExternalEvent thread.
/// </summary>
internal static class RevitNativeOperatorExecutor
{
    internal static IReadOnlyDictionary<string, object> Execute(
        UIApplication uiapp, string planJson, string expectedVersion)
    {
        using JsonDocument plan = JsonDocument.Parse(planJson);
        JsonElement root = plan.RootElement;
        if (root.GetProperty("schema_version").GetString() != "nextai-native-operator-plan/1.0" ||
            root.GetProperty("host_id").GetString() != "revit")
            throw new InvalidOperationException("The approved plan is not a supported Revit operator plan.");
        if (!string.Equals(root.GetProperty("application_version").GetString(), expectedVersion, StringComparison.Ordinal) ||
            !string.Equals(uiapp.Application.VersionNumber, expectedVersion, StringComparison.Ordinal))
            throw new InvalidOperationException("The active Revit API version differs from the version used to prepare the operation.");
        UIDocument uidoc = uiapp.ActiveUIDocument ?? throw new InvalidOperationException("No active Revit project is open.");
        Document doc = uidoc.Document;
        string documentId = string.IsNullOrWhiteSpace(doc.PathName) ? doc.Title : doc.PathName;
        if (!string.Equals(root.GetProperty("document_id").GetString(), documentId, StringComparison.Ordinal))
            throw new InvalidOperationException("The active Revit document changed after the plan was prepared.");

        if (!RevitWorkspaceObserver.PublishCurrentNow(uiapp, expectedVersion))
            throw new InvalidOperationException("NextAI could not refresh the active Revit project immediately before execution.");
        string? latestWorkspaceJson = LiveWorkspaceClient.ReadWorkspaceJsonAsync("revit", expectedVersion).GetAwaiter().GetResult();
        if (string.IsNullOrWhiteSpace(latestWorkspaceJson))
            throw new InvalidOperationException("NextAI cannot verify the current Revit workspace revision. No operations were executed.");
        using JsonDocument latestWorkspace = JsonDocument.Parse(latestWorkspaceJson);
        JsonElement latest = latestWorkspace.RootElement;
        if (latest.GetProperty("host_id").GetString() != "revit" ||
            latest.GetProperty("observation_is_live").ValueKind != JsonValueKind.True ||
            latest.GetProperty("application_version").GetString() != expectedVersion ||
            latest.GetProperty("document").GetProperty("id").GetString() != documentId)
            throw new InvalidOperationException("The current Revit workspace identity no longer matches the approved plan.");
        int approvedSequence = root.GetProperty("workspace_sequence").GetInt32();
        int currentSequence = latest.GetProperty("sequence").GetInt32();
        string expectedRevision = root.TryGetProperty("model_revision_hash", out JsonElement rev) ? rev.GetString() ?? "" : "";
        string latestRevision = latest.TryGetProperty("revision_hash", out JsonElement currentRevision)
            ? currentRevision.GetString() ?? "" : "";
        if (approvedSequence != currentSequence || string.IsNullOrWhiteSpace(expectedRevision) ||
            !string.Equals(expectedRevision, latestRevision, StringComparison.Ordinal))
            throw new InvalidOperationException("The Revit model changed after approval. NextAI refreshed the model; review a new plan before editing.");

        JsonElement actions = root.GetProperty("actions");
        if (actions.ValueKind != JsonValueKind.Array || actions.GetArrayLength() is < 1 or > 40)
            throw new InvalidOperationException("The approved Revit plan must contain between one and forty operations.");

        var createdIds = new List<string>();
        var modifiedIds = new List<string>();
        var deletedIds = new List<string>();
        var operationNames = new List<string>();
        using Transaction transaction = new(doc, "NextAI approved native operator plan");
        if (transaction.Start() != TransactionStatus.Started)
            throw new InvalidOperationException("Revit did not start the native operator transaction.");
        try
        {
            foreach (JsonElement action in actions.EnumerateArray())
            {
                string tool = action.GetProperty("tool").GetString() ?? "";
                JsonElement args = action.GetProperty("arguments");
                operationNames.Add(tool);
                switch (tool)
                {
                    case "revit.create_wall":
                    {
                        XYZ start = new(ToInternal(args.GetProperty("start_mm")[0].GetDouble()),
                            ToInternal(args.GetProperty("start_mm")[1].GetDouble()), 0);
                        XYZ end = new(ToInternal(args.GetProperty("end_mm")[0].GetDouble()),
                            ToInternal(args.GetProperty("end_mm")[1].GetDouble()), 0);
                        if (start.DistanceTo(end) < ToInternal(10))
                            throw new InvalidOperationException("A Revit wall needs a baseline at least 10 mm long.");
                        Level level = doc.GetElement(args.GetProperty("level_unique_id").GetString()!) as Level
                            ?? throw new InvalidOperationException("The selected Revit Level no longer exists.");
                        WallType wallType = doc.GetElement(args.GetProperty("wall_type_unique_id").GetString()!) as WallType
                            ?? throw new InvalidOperationException("The selected Revit WallType no longer exists.");
                        if (wallType.Kind != WallKind.Basic)
                            throw new InvalidOperationException("The selected Revit wall type is not a basic wall.");
                        start = new XYZ(start.X, start.Y, level.Elevation);
                        end = new XYZ(end.X, end.Y, level.Elevation);
                        double height = ToInternal(args.GetProperty("height_mm").GetDouble());
                        Wall wall = Wall.Create(doc, Line.CreateBound(start, end), wallType.Id, level.Id, height, 0, false, false);
                        doc.Regenerate();
                        if (wall.Location is not LocationCurve location ||
                            Math.Abs(location.Curve.Length - start.DistanceTo(end)) > ToInternal(1))
                            throw new InvalidOperationException("The created Revit wall failed baseline geometry validation.");
                        createdIds.Add(wall.UniqueId);
                        break;
                    }
                    case "revit.move_element":
                    {
                        string uniqueId = args.GetProperty("unique_id").GetString()!;
                        Element element = doc.GetElement(uniqueId)
                            ?? throw new InvalidOperationException("The Revit element no longer exists: " + uniqueId);
                        JsonElement delta = args.GetProperty("displacement_mm");
                        XYZ move = new(ToInternal(delta[0].GetDouble()), ToInternal(delta[1].GetDouble()), ToInternal(delta[2].GetDouble()));
                        ElementTransformUtils.MoveElement(doc, element.Id, move);
                        modifiedIds.Add(uniqueId);
                        break;
                    }
                    case "revit.delete_element":
                    {
                        string uniqueId = args.GetProperty("unique_id").GetString()!;
                        Element element = doc.GetElement(uniqueId)
                            ?? throw new InvalidOperationException("The Revit element no longer exists: " + uniqueId);
                        doc.Delete(element.Id);
                        deletedIds.Add(uniqueId);
                        break;
                    }
                    case "revit.place_door":
                    case "revit.place_window":
                    {
                        string symbolId = args.GetProperty("family_symbol_unique_id").GetString()!;
                        string wallId = args.GetProperty("host_wall_unique_id").GetString()!;
                        FamilySymbol symbol = doc.GetElement(symbolId) as FamilySymbol
                            ?? throw new InvalidOperationException("The selected Revit family type is no longer loaded.");
                        Wall host = doc.GetElement(wallId) as Wall
                            ?? throw new InvalidOperationException("The requested host is no longer a Revit Wall.");
                        bool isDoor = tool == "revit.place_door";
                        int expectedCategory = (int)(isDoor ? BuiltInCategory.OST_Doors : BuiltInCategory.OST_Windows);
                        if (symbol.Category == null || symbol.Category.Id.IntegerValue != expectedCategory)
                            throw new InvalidOperationException("The selected FamilySymbol is not in the required native " + (isDoor ? "door" : "window") + " category.");
                        if (host.Location is not LocationCurve hostLocation)
                            throw new InvalidOperationException("The selected host wall has no editable location curve.");
                        double length = hostLocation.Curve.Length;
                        double offset = ToInternal(args.GetProperty("offset_mm").GetDouble());
                        if (offset < 0 || offset > length)
                            throw new InvalidOperationException("The requested opening offset lies outside the host wall.");
                        double normalized = length <= 1e-9 ? 0 : offset / length;
                        XYZ insert = hostLocation.Curve.Evaluate(normalized, true);
                        if (!isDoor)
                        {
                            double sillMm = args.TryGetProperty("sill_height_mm", out JsonElement sill) ? sill.GetDouble() : 900;
                            insert = insert + XYZ.BasisZ * ToInternal(sillMm);
                        }
                        if (!symbol.IsActive)
                        {
                            symbol.Activate();
                            doc.Regenerate();
                        }
                        FamilyInstance instance = doc.Create.NewFamilyInstance(insert, symbol, host, StructuralType.NonStructural);
                        doc.Regenerate();
                        if (instance.Host == null || instance.Host.Id != host.Id)
                            throw new InvalidOperationException("Revit created the family instance without preserving the requested wall host.");
                        createdIds.Add(instance.UniqueId);
                        break;
                    }
                    default:
                        throw new InvalidOperationException("Revit does not implement the requested typed action: " + tool);
                }
            }

            doc.Regenerate();
            foreach (string id in createdIds)
            {
                Element? element = doc.GetElement(id);
                if (element is null)
                    throw new InvalidOperationException("A newly created Revit element could not be re-read from the active project: " + id);
                if (element is FamilyInstance family && family.Host is null)
                    throw new InvalidOperationException("A newly placed Revit family instance lost its required host: " + id);
            }
            if (transaction.Commit() != TransactionStatus.Committed)
                throw new InvalidOperationException("Revit did not commit the approved native operator transaction.");
        }
        catch
        {
            if (transaction.GetStatus() == TransactionStatus.Started)
                transaction.RollBack();
            throw;
        }
        try { RevitWorkspaceObserver.PublishAsync(uiapp, expectedVersion, force: true).GetAwaiter().GetResult(); } catch { }
        return new Dictionary<string, object>
        {
            ["status"] = "executed",
            ["host_id"] = "revit",
            ["document_id"] = documentId,
            ["goal"] = root.GetProperty("goal").GetString() ?? "",
            ["executed_tools"] = operationNames,
            ["created_unique_ids"] = createdIds,
            ["modified_unique_ids"] = modifiedIds,
            ["deleted_unique_ids"] = deletedIds,
            ["transaction"] = "committed",
            ["save_reopen"] = "not_performed",
            ["model_revision_hash_before_execution"] = expectedRevision
        };
    }

    private static double ToInternal(double millimetres) =>
        UnitUtils.ConvertToInternalUnits(millimetres, UnitTypeId.Millimeters);
}
