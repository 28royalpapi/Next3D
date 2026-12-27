using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using Autodesk.Revit.Attributes;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Architecture;
using Autodesk.Revit.UI;

namespace NextAI.Revit;

/// <summary>
/// Runs a real Revit native multi-storey acceptance in a separate copy of the
/// active project, then opens that saved copy again and checks native elements.
/// It intentionally reports the current Revit 2D stair-plan limitation.
/// </summary>
[Transaction(TransactionMode.Manual)]
public sealed class NextAINativeAcceptanceCommand : IExternalCommand
{
    public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
    {
        UIApplication uiapp = commandData.Application;
        Document source = uiapp.ActiveUIDocument?.Document;
        if (source is null)
        {
            TaskDialog.Show("NextAI acceptance", "Open the official Snowdon Towers Architectural sample RVT (or another saved test project) first.");
            return Result.Failed;
        }
        if (source.IsFamilyDocument || string.IsNullOrWhiteSpace(source.PathName) || !File.Exists(source.PathName))
        {
            TaskDialog.Show("NextAI acceptance",
                "This test requires a saved Revit project document. Open and save a project copy first; family documents and unsaved projects are not accepted.");
            return Result.Cancelled;
        }

        string sourcePath = source.PathName;
        TaskDialog confirm = new("NextAI native Revit acceptance");
        confirm.MainInstruction = "Create a separate test copy and run the native two-storey acceptance?";
        confirm.MainContent =
            "NextAI will save a copy under LocalAppData, create two independent storeys with native walls, Rooms, hosted doors/windows and 2D stair details, then reopen the saved copy and inspect the elements. Your original RVT file will not be overwritten. This test does not create a 3D Revit stair, slabs, roof or elevations.";
        confirm.CommonButtons = TaskDialogCommonButtons.Yes | TaskDialogCommonButtons.No;
        confirm.DefaultButton = TaskDialogResult.No;
        if (confirm.Show() != TaskDialogResult.Yes)
            return Result.Cancelled;

        string outputDirectory = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "NextAI", "acceptance");
        Directory.CreateDirectory(outputDirectory);
        string projectPath = Path.Combine(outputDirectory, "nextai-revit-native-acceptance.rvt");
        string reopenPath = Path.Combine(outputDirectory, "nextai-revit-native-acceptance-reopen.rvt");
        string receiptPath = Path.Combine(outputDirectory, "nextai-revit-native-acceptance.json");

        var report = new Dictionary<string, object>
        {
            ["status"] = "FAIL",
            ["host"] = "revit",
            ["host_version"] = uiapp.Application.VersionNumber,
            ["source_project"] = sourcePath,
            ["acceptance_project"] = projectPath,
            ["save_reopen"] = "not_performed",
            ["scope"] = "native Revit two-storey levels, walls, Rooms, hosted openings, 2D stair details, save and reopen",
            ["roof_status"] = "not_generated_by_current_revit_multi_storey_builder",
            ["slab_status"] = "not_generated",
            ["elevation_status"] = "not_generated",
            ["three_dimensional_stair"] = false
        };

        try
        {
            if (File.Exists(projectPath)) File.Delete(projectPath);
            if (File.Exists(reopenPath)) File.Delete(reopenPath);

            // SaveAs first: all acceptance mutations are applied to this separate copy.
            source.SaveAs(projectPath, new SaveAsOptions { OverwriteExistingFile = true });
            if (!File.Exists(projectPath) || new FileInfo(projectPath).Length <= 0)
                throw new IOException("Revit did not persist the isolated acceptance project copy.");

            const string specification = """
            {
              "schema_version": "1.0.0",
              "units": "mm",
              "building_name": "NextAI Revit Acceptance",
              "plot": { "width_mm": 16000, "depth_mm": 16000 },
              "levels": [
                {
                  "level_id": "ground",
                  "level_name": "NextAI Acceptance Ground",
                  "floor_to_floor_height_mm": 3600,
                  "clear_ceiling_height_mm": 3000,
                  "slab_thickness_mm": 200,
                  "floor_plate": { "x_mm": 0, "y_mm": 0, "width_mm": 12000, "depth_mm": 10000 },
                  "floor_plan": {
                    "schema_version": "1.0.0",
                    "units": "mm",
                    "building_name": "NextAI Revit Acceptance — Ground",
                    "storey_name": "NextAI Acceptance Ground",
                    "envelope": { "width_mm": 12000, "depth_mm": 10000 },
                    "wall_height_mm": 3000,
                    "wall_thickness_mm": 200,
                    "rooms": [
                      { "id": "ground-living", "name": "NextAI Ground Living", "rect": { "x_mm": 0, "y_mm": 0, "width_mm": 6000, "depth_mm": 5000 } },
                      { "id": "ground-kitchen", "name": "NextAI Ground Kitchen", "rect": { "x_mm": 6000, "y_mm": 0, "width_mm": 6000, "depth_mm": 5000 } },
                      { "id": "ground-bedroom", "name": "NextAI Ground Bedroom", "rect": { "x_mm": 0, "y_mm": 5000, "width_mm": 4000, "depth_mm": 5000 } },
                      { "id": "ground-master", "name": "NextAI Ground Master", "rect": { "x_mm": 4000, "y_mm": 5000, "width_mm": 8000, "depth_mm": 5000 } }
                    ],
                    "openings": [
                      { "id": "ground-entry", "kind": "door", "room_id": "ground-living", "wall": "south", "offset_mm": 1000, "width_mm": 900, "height_mm": 2100, "sill_height_mm": 0 },
                      { "id": "ground-kitchen-window", "kind": "window", "room_id": "ground-kitchen", "wall": "east", "offset_mm": 1000, "width_mm": 1400, "height_mm": 1200, "sill_height_mm": 900 }
                    ]
                  }
                },
                {
                  "level_id": "first",
                  "level_name": "NextAI Acceptance First Floor — Setback",
                  "floor_to_floor_height_mm": 3200,
                  "clear_ceiling_height_mm": 2700,
                  "slab_thickness_mm": 200,
                  "floor_plate": { "x_mm": 1000, "y_mm": 1000, "width_mm": 10000, "depth_mm": 9000 },
                  "floor_plan": {
                    "schema_version": "1.0.0",
                    "units": "mm",
                    "building_name": "NextAI Revit Acceptance — First",
                    "storey_name": "NextAI Acceptance First Floor — Setback",
                    "envelope": { "width_mm": 10000, "depth_mm": 9000 },
                    "wall_height_mm": 2700,
                    "wall_thickness_mm": 200,
                    "rooms": [
                      { "id": "first-living", "name": "NextAI First Lounge", "rect": { "x_mm": 0, "y_mm": 0, "width_mm": 5000, "depth_mm": 4500 } },
                      { "id": "first-kitchen", "name": "NextAI First Study", "rect": { "x_mm": 5000, "y_mm": 0, "width_mm": 5000, "depth_mm": 4500 } },
                      { "id": "first-bedroom", "name": "NextAI First Bedroom", "rect": { "x_mm": 0, "y_mm": 4500, "width_mm": 4000, "depth_mm": 4500 } },
                      { "id": "first-master", "name": "NextAI First Master", "rect": { "x_mm": 4000, "y_mm": 4500, "width_mm": 6000, "depth_mm": 4500 } }
                    ],
                    "openings": [
                      { "id": "first-master-door", "kind": "door", "room_id": "first-master", "wall": "west", "offset_mm": 800, "width_mm": 900, "height_mm": 2100, "sill_height_mm": 0 },
                      { "id": "first-master-window", "kind": "window", "room_id": "first-master", "wall": "north", "offset_mm": 1000, "width_mm": 1500, "height_mm": 1200, "sill_height_mm": 900 }
                    ]
                  }
                }
              ],
              "staircases": [
                {
                  "type": "dog_leg",
                  "source_level_id": "ground",
                  "upper_level_id": "first",
                  "clear_width_mm": 900,
                  "tread_depth_mm": 280,
                  "landing_depth_mm": 900,
                  "stairwell_rect": { "x_mm": 6000, "y_mm": 3000, "width_mm": 4500, "depth_mm": 2200 }
                }
              ],
              "voids": [],
              "roof": { "type": "hip", "pitch_degrees": 25, "thickness_mm": 150, "overhang_mm": 300, "ridge_direction": "x" }
            }
            """;

            var nativeReceipt = FloorPlanBuilder.BuildMultiStorey(uiapp, specification, userApproved: true);
            Document created = uiapp.ActiveUIDocument.Document;

            // Add a dedicated, unhosted native wall outside the floor plate.
            // Edit/Undo acceptance must never select a customer's wall or one
            // hosting a generated door/window.
            Level undoFixtureLevel = new FilteredElementCollector(created)
                .OfClass(typeof(Level)).Cast<Level>()
                .First(level => string.Equals(level.Name,
                    "NextAI Acceptance Ground", StringComparison.OrdinalIgnoreCase));
            WallType undoFixtureWallType = new FilteredElementCollector(created)
                .OfClass(typeof(WallType)).Cast<WallType>()
                .First(type => type.Kind == WallKind.Basic);
            double fixtureX = UnitUtils.ConvertToInternalUnits(18000, UnitTypeId.Millimeters);
            double fixtureY = UnitUtils.ConvertToInternalUnits(-6000, UnitTypeId.Millimeters);
            double fixtureLength = UnitUtils.ConvertToInternalUnits(4000, UnitTypeId.Millimeters);
            double fixtureHeight = UnitUtils.ConvertToInternalUnits(3000, UnitTypeId.Millimeters);
            Wall undoFixtureWall;
            using (Transaction fixtureTransaction = new(created, "NextAI: create isolated Undo acceptance wall"))
            {
                fixtureTransaction.Start();
                Line fixtureLine = Line.CreateBound(
                    new XYZ(fixtureX, fixtureY, undoFixtureLevel.Elevation),
                    new XYZ(fixtureX + fixtureLength, fixtureY, undoFixtureLevel.Elevation));
                undoFixtureWall = Wall.Create(
                    created, fixtureLine, undoFixtureWallType.Id, undoFixtureLevel.Id,
                    fixtureHeight, 0, false, false);
                Parameter fixtureComments = undoFixtureWall.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
                    ?? throw new InvalidOperationException("The Revit Undo fixture wall has no writable Comments parameter.");
                if (fixtureComments.IsReadOnly)
                    throw new InvalidOperationException("The Revit Undo fixture wall Comments parameter is read-only.");
                fixtureComments.Set("NextAI native edit undo acceptance fixture");
                fixtureTransaction.Commit();
            }
            created.Regenerate();
            created.Save();
            report["native_receipt"] = nativeReceipt;
            report["undo_fixture_wall_unique_id"] = undoFixtureWall.UniqueId;
            report["undo_fixture_wall_length_mm"] = 4000;
            report["undo_fixture_wall_height_mm"] = 3000;

            File.Copy(projectPath, reopenPath, overwrite: true);
            ModelPath reopenModelPath = ModelPathUtils.ConvertUserVisiblePathToModelPath(reopenPath);
            Document reopened = uiapp.Application.OpenDocumentFile(reopenModelPath, new OpenOptions());
            try
            {
                var levels = new FilteredElementCollector(reopened)
                    .OfClass(typeof(Level)).Cast<Level>().ToDictionary(level => level.Name, StringComparer.OrdinalIgnoreCase);
                string[] expectedLevels = {
                    "NextAI Acceptance Ground",
                    "NextAI Acceptance First Floor — Setback"
                };
                foreach (string name in expectedLevels)
                    if (!levels.ContainsKey(name))
                        throw new InvalidOperationException("Saved/reopened Revit project is missing level: " + name);

                ElementId groundId = levels[expectedLevels[0]].Id;
                ElementId firstId = levels[expectedLevels[1]].Id;
                var rooms = new FilteredElementCollector(reopened)
                    .OfCategory(BuiltInCategory.OST_Rooms)
                    .WhereElementIsNotElementType()
                    .Cast<Room>()
                    .Where(room => (room.LevelId == groundId || room.LevelId == firstId) &&
                                   room.Area > 1e-8 && room.Name.StartsWith("NextAI ", StringComparison.Ordinal))
                    .ToList();
                var walls = new FilteredElementCollector(reopened)
                    .OfClass(typeof(Wall)).Cast<Wall>()
                    .Where(wall => wall.LevelId == groundId || wall.LevelId == firstId)
                    .ToList();
                var hostedOpenings = new FilteredElementCollector(reopened)
                    .OfClass(typeof(FamilyInstance)).Cast<FamilyInstance>()
                    .Where(instance => (instance.LevelId == groundId || instance.LevelId == firstId) &&
                                       instance.Host is Wall)
                    .ToList();
                var stairDetails = new FilteredElementCollector(reopened)
                    .OfClass(typeof(CurveElement)).Cast<CurveElement>()
                    .Where(curve => curve.GetType().Name == "DetailCurve" &&
                        (curve.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)?.AsString() ?? "")
                            .IndexOf("NextAI stair detail", StringComparison.Ordinal) >= 0)
                    .ToList();

                if (rooms.Count < 8)
                    throw new InvalidOperationException($"Only {rooms.Count} bounded NextAI Rooms survived save/reopen; 8 were expected.");
                if (walls.Count < 16)
                    throw new InvalidOperationException($"Only {walls.Count} native Revit Walls survived save/reopen.");
                if (hostedOpenings.Count < 4)
                    throw new InvalidOperationException($"Only {hostedOpenings.Count} wall-hosted opening instances survived save/reopen.");
                if (stairDetails.Count < 20)
                    throw new InvalidOperationException($"Only {stairDetails.Count} native Revit stair detail curves survived save/reopen.");

                report["status"] = "PASS";
                report["save_reopen"] = "PASS";
                report["reopened_level_count"] = expectedLevels.Length;
                report["reopened_room_count"] = rooms.Count;
                report["reopened_wall_count"] = walls.Count;
                report["reopened_hosted_opening_count"] = hostedOpenings.Count;
                report["reopened_stair_detail_curve_count"] = stairDetails.Count;
                report["stair_status"] = "2D_DetailCurve_only_not_a_3D_Revit_Stair";
                report["limitations"] = new[]
                {
                    "No structural floor slab elements were generated.",
                    "No native roof or front/rear/left/right elevation sheet was generated.",
                    "The stair representation is two-dimensional Revit DetailCurve geometry, not a 3D stair element.",
                    "MEP sizing, clash coordination and code compliance are outside this acceptance scenario."
                };
            }
            finally
            {
                reopened.Close(false);
            }

            File.WriteAllText(receiptPath, JsonSerializer.Serialize(report, new JsonSerializerOptions { WriteIndented = true }));
            TaskDialog.Show("NextAI Revit acceptance",
                "Native Revit save/reopen acceptance: PASS\n" +
                "Levels: 2; rooms: " + report["reopened_room_count"] +
                "; walls: " + report["reopened_wall_count"] +
                "; hosted openings: " + report["reopened_hosted_opening_count"] +
                "; stair detail curves: " + report["reopened_stair_detail_curve_count"] +
                "\nSaved test copy: " + projectPath +
                "\nReceipt: " + receiptPath +
                "\n\nThis acceptance does not claim a 3D Revit stair, roof, slabs or elevations.");
            return Result.Succeeded;
        }
        catch (Exception ex)
        {
            report["error"] = ex.ToString();
            try
            {
                File.WriteAllText(receiptPath, JsonSerializer.Serialize(report, new JsonSerializerOptions { WriteIndented = true }));
            }
            catch { /* retain original exception for the Revit dialog */ }
            TaskDialog.Show("NextAI Revit acceptance failed", ex.Message + "\nDiagnostic receipt: " + receiptPath);
            message = ex.Message;
            return Result.Failed;
        }
    }
}
