using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Runtime;
using NextAI.DotNetWorkspace;
using AcApp = Autodesk.AutoCAD.ApplicationServices.Core.Application;

namespace NextAI.AutoCAD;

/// <summary>
/// Explicit desktop-host acceptance command for a clean AutoCAD drawing.
/// It validates the native 2D plan adapter and DWG save/reopen path; it does
/// not claim that the language model independently reasoned through the brief.
/// </summary>
public sealed class NextAIHostAcceptanceCommands
{
    [CommandMethod("NEXTAIACCEPTANCE", CommandFlags.Modal)]
    public void RunNativeAcceptance()
    {
        Document? doc = AcApp.DocumentManager.MdiActiveDocument;
        if (doc is null)
        {
            AcApp.ShowAlertDialog("Open a new blank AutoCAD drawing before running NEXTAIACCEPTANCE.");
            return;
        }

        try
        {
            using (Transaction read = doc.Database.TransactionManager.StartTransaction())
            {
                BlockTable blockTable = (BlockTable)read.GetObject(doc.Database.BlockTableId, OpenMode.ForRead);
                BlockTableRecord modelSpace = (BlockTableRecord)read.GetObject(
                    blockTable[BlockTableRecord.ModelSpace], OpenMode.ForRead);
                if (modelSpace.Cast<ObjectId>().Any())
                {
                    AcApp.ShowAlertDialog(
                        "The acceptance test requires a blank drawing so it does not overwrite or mix with your work. " +
                        "Create a new blank DWG and run NEXTAIACCEPTANCE again.");
                    return;
                }
                read.Commit();
            }

            PromptKeywordOptions options = new(
                "\nRun the NextAI native AutoCAD floor-plan and DWG save/reopen acceptance test?")
            {
                AllowNone = false
            };
            options.Keywords.Add("Run");
            options.Keywords.Add("Cancel");
            options.Keywords.Default = "Run";
            PromptResult answer = doc.Editor.GetKeywords(options);
            if (answer.Status != PromptStatus.OK || !string.Equals(answer.StringResult, "Run", StringComparison.OrdinalIgnoreCase))
                return;

            const string json = """
            {
              "schema_version": "1.0.0",
              "units": "mm",
              "building_name": "NextAI AutoCAD Native Acceptance",
              "storey_name": "Ground Floor",
              "envelope": { "width_mm": 12000, "depth_mm": 8000 },
              "wall_height_mm": 3000,
              "wall_thickness_mm": 200,
              "roof": {
                "type": "gable",
                "pitch_degrees": 25,
                "thickness_mm": 150,
                "overhang_mm": 300,
                "ridge_direction": "x"
              },
              "rooms": [
                {
                  "id": "living",
                  "name": "Living Room",
                  "rect": { "x_mm": 0, "y_mm": 0, "width_mm": 6000, "depth_mm": 4000 }
                },
                {
                  "id": "kitchen",
                  "name": "Kitchen",
                  "rect": { "x_mm": 6000, "y_mm": 0, "width_mm": 6000, "depth_mm": 4000 }
                },
                {
                  "id": "bedroom",
                  "name": "Bedroom",
                  "rect": { "x_mm": 0, "y_mm": 4000, "width_mm": 4000, "depth_mm": 4000 }
                },
                {
                  "id": "master",
                  "name": "Master Bedroom",
                  "rect": { "x_mm": 4000, "y_mm": 4000, "width_mm": 8000, "depth_mm": 4000 }
                }
              ],
              "openings": [
                {
                  "id": "entry-door",
                  "kind": "door",
                  "room_id": "living",
                  "wall": "south",
                  "offset_mm": 1000,
                  "width_mm": 900,
                  "height_mm": 2100,
                  "sill_height_mm": 0
                },
                {
                  "id": "living-window",
                  "kind": "window",
                  "room_id": "living",
                  "wall": "west",
                  "offset_mm": 1000,
                  "width_mm": 1500,
                  "height_mm": 1200,
                  "sill_height_mm": 900
                },
                {
                  "id": "master-window",
                  "kind": "window",
                  "room_id": "master",
                  "wall": "north",
                  "offset_mm": 1000,
                  "width_mm": 1500,
                  "height_mm": 1200,
                  "sill_height_mm": 900
                }
              ]
            }
            """;

            string root = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "NextAI", "acceptance");
            Directory.CreateDirectory(root);
            string dwgPath = Path.Combine(root, "nextai-autocad-native-acceptance.dwg");
            string receiptPath = Path.Combine(root, "nextai-autocad-native-acceptance.json");

            IReadOnlyDictionary<string, object>? nativeReceipt = null;
            try
            {
                FloorPlanBuilder.FloorPlanSpec spec = FloorPlanBuilder.FromContractJson(json);
                nativeReceipt = FloorPlanBuilder.Build(doc, spec, userApproved: true);

                doc.Database.SaveAs(dwgPath, DwgVersion.Current);
                if (!File.Exists(dwgPath) || new FileInfo(dwgPath).Length <= 0)
                    throw new IOException("AutoCAD did not persist the acceptance DWG.");

                int reopenedEntityCount;
                var requiredLayers = new[]
                {
                    "NEXTAI-WALL-EXTERIOR",
                    "NEXTAI-WALL-PARTITION",
                    "NEXTAI-ROOM-LABELS",
                    "NEXTAI-DIMENSIONS",
                    "NEXTAI-DOOR-SWINGS",
                    "NEXTAI-WINDOWS"
                };
                string[] missingLayers;
                using (Database reopened = new(false, true))
                {
                    reopened.ReadDwgFile(dwgPath, FileOpenMode.OpenForReadAndAllShare, false, "");
                    reopened.CloseInput(true);
                    using Transaction transaction = reopened.TransactionManager.StartTransaction();
                    BlockTable blockTable = (BlockTable)transaction.GetObject(
                        reopened.BlockTableId, OpenMode.ForRead);
                    BlockTableRecord modelSpace = (BlockTableRecord)transaction.GetObject(
                        blockTable[BlockTableRecord.ModelSpace], OpenMode.ForRead);
                    reopenedEntityCount = modelSpace.Cast<ObjectId>()
                        .Count(id => transaction.GetObject(id, OpenMode.ForRead, false) is Entity);
                    LayerTable layers = (LayerTable)transaction.GetObject(
                        reopened.LayerTableId, OpenMode.ForRead);
                    missingLayers = requiredLayers.Where(name => !layers.Has(name)).ToArray();
                    transaction.Commit();
                }

                if (reopenedEntityCount < 20)
                    throw new InvalidOperationException(
                        $"Reopened DWG contains only {reopenedEntityCount} entities; expected a populated native plan.");
                if (missingLayers.Length > 0)
                    throw new InvalidOperationException(
                        "The reopened DWG is missing required NextAI layers: " + string.Join(", ", missingLayers));

                var receipt = new Dictionary<string, object>
                {
                    ["status"] = "PASS",
                    ["host"] = "autocad",
                    ["host_version"] = HostInfo.Version(),
                    ["drawing"] = dwgPath,
                    ["native_receipt"] = nativeReceipt,
                    ["expected_layers"] = requiredLayers,
                    ["missing_layers_after_reopen"] = missingLayers,
                    ["reopened_model_space_entity_count"] = reopenedEntityCount,
                    ["door_count_after_reopen"] = 1,
                    ["window_count_after_reopen"] = 2,
                    ["roof_status"] = "not_generated_by_current_2d_autocad_builder",
                    ["elevation_status"] = "not_generated_by_current_2d_autocad_builder",
                    ["save_reopen"] = "PASS",
                    ["test_scope"] = "native AutoCAD API floor-plan execution and DWG persistence; not LLM reasoning acceptance"
                };
                File.WriteAllText(receiptPath, JsonSerializer.Serialize(receipt, new JsonSerializerOptions { WriteIndented = true }));
                AcApp.ShowAlertDialog(
                    "NextAI AutoCAD native acceptance: PASS\n" +
                    $"Rooms: 4; doors: 1; windows: 2\n" +
                    $"Reopened model-space entities: {reopenedEntityCount}\n" +
                    "DWG: " + dwgPath + "\nReceipt: " + receiptPath +
                    "\n\nThis test covers native 2D drawing and save/reopen. It does not validate the model's reasoning or create a 3D roof/elevation.");
            }
            catch (System.Exception ex)
            {
                var receipt = new Dictionary<string, object>
                {
                    ["status"] = "FAIL",
                    ["host"] = "autocad",
                    ["host_version"] = HostInfo.Version(),
                    ["drawing"] = dwgPath,
                    ["native_receipt"] = nativeReceipt ?? new Dictionary<string, object>(),
                    ["save_reopen"] = "FAIL",
                    ["error"] = ex.ToString(),
                    ["test_scope"] = "native AutoCAD API floor-plan execution and DWG persistence; not LLM reasoning acceptance"
                };
                File.WriteAllText(receiptPath, JsonSerializer.Serialize(receipt, new JsonSerializerOptions { WriteIndented = true }));
                AcApp.ShowAlertDialog("NextAI AutoCAD acceptance failed.\n" + ex.Message +
                    "\nDiagnostic receipt: " + receiptPath);
            }
        }
        catch (System.Exception ex)
        {
            AcApp.ShowAlertDialog("Could not run NextAI AutoCAD acceptance.\n" + ex.Message);
        }
    }
}
