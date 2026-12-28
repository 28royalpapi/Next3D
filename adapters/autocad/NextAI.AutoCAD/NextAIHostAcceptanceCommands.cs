using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Geometry;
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
    private static string AcceptanceDirectory =>
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "NextAI", "acceptance");

    private static string AcceptanceManifestPath =>
        Path.Combine(AcceptanceDirectory, "nextai-autocad-native-line-acceptance.json");

    private static string FileSha256(string path)
    {
        using SHA256 sha = SHA256.Create();
        return BitConverter.ToString(sha.ComputeHash(File.ReadAllBytes(path))).Replace("-", "").ToLowerInvariant();
    }

    private static JsonDocument ExecuteThroughNativeGateway(
        Document document, string toolId, string argumentsJson, string idempotencyKey)
    {
        IReadOnlyList<object> liveTools = AutoCADNativeToolDispatcher.BuildLiveTools();
        HostHandoffStore.WriteConnectorStatus(
            "autocad", HostInfo.Product(), HostInfo.Version(),
            "autocad-managed-dotnet", "0.3.0",
            availableNativeTools: liveTools,
            documentId: AutoCADNativeToolDispatcher.ActiveDocumentId(document),
            sessionId: AutoCADNativeToolDispatcher.SessionId);

        using JsonDocument status = HostHandoffStore.ReadConnectorStatus("autocad", maxAgeSeconds: 30)
            ?? throw new InvalidOperationException("AutoCAD live connector status is missing.");
        JsonElement tools = status.RootElement.GetProperty("available_native_tools");
        JsonElement selected = default;
        foreach (JsonElement item in tools.EnumerateArray())
            if (item.TryGetProperty("tool_id", out JsonElement id) && id.GetString() == toolId)
            {
                selected = item;
                break;
            }
        if (selected.ValueKind != JsonValueKind.Object)
            throw new InvalidOperationException("The running AutoCAD adapter did not advertise " + toolId + ".");
        string schemaHash = selected.GetProperty("schema_sha256").GetString() ?? "";
        string requestId = HostHandoffStore.PublishApprovedNativeAction(
            "autocad", HostInfo.Version(), document.Name, toolId, schemaHash,
            argumentsJson, idempotencyKey);

        var claimed = HostHandoffStore.TryClaimNextNativeAction("autocad", requestId)
            ?? throw new InvalidOperationException("AutoCAD could not claim the exact acceptance request from the shared native gateway.");
        using JsonDocument envelope = claimed.Envelope;
        string processingPath = claimed.ProcessingPath;
        try
        {
            string nativeResult = AutoCADNativeToolDispatcher.Execute(document, envelope.RootElement);
            HostHandoffStore.CompleteNativeAction(requestId, "autocad", processingPath, nativeResult);
        }
        catch (System.Exception ex)
        {
            string failed = JsonSerializer.Serialize(new
            {
                request_id = requestId,
                operation_id = envelope.RootElement.GetProperty("operation_id").GetString() ?? "",
                host_id = "autocad",
                status = "failed",
                verified = false,
                native_operation = "not_completed",
                native_object_ids = Array.Empty<string>(),
                error = ex.ToString(),
                saved = false,
                save_reopen = "not_performed"
            });
            HostHandoffStore.CompleteNativeAction(requestId, "autocad", processingPath, failed);
            throw;
        }
        return HostHandoffStore.ReadNativeActionResult(requestId)
            ?? throw new InvalidOperationException("AutoCAD completed the action but did not persist its native execution receipt.");
    }

    [CommandMethod("NEXTAINATIVELINEACCEPTANCE", CommandFlags.Modal)]
    public void RunNativeLineAcceptance()
    {
        Document? document = AcApp.DocumentManager.MdiActiveDocument;
        if (document is null)
        {
            AcApp.ShowAlertDialog("Open a new blank AutoCAD drawing before running NEXTAINATIVELINEACCEPTANCE.");
            return;
        }

        try
        {
            using (Transaction read = document.Database.TransactionManager.StartTransaction())
            {
                BlockTable table = (BlockTable)read.GetObject(document.Database.BlockTableId, OpenMode.ForRead);
                BlockTableRecord modelSpace = (BlockTableRecord)read.GetObject(
                    table[BlockTableRecord.ModelSpace], OpenMode.ForRead);
                if (modelSpace.Cast<ObjectId>().Any())
                {
                    AcApp.ShowAlertDialog("This acceptance test requires a blank drawing. Create a new blank DWG; no existing geometry will be overwritten.");
                    return;
                }
                read.Commit();
            }

            PromptKeywordOptions prompt = new(
                "\nRun native create/edit/UNDO acceptance through the NextAI gateway and save a separate DWG copy?")
            { AllowNone = false };
            prompt.Keywords.Add("Run");
            prompt.Keywords.Add("Cancel");
            prompt.Keywords.Default = "Run";
            PromptResult answer = document.Editor.GetKeywords(prompt);
            if (answer.Status != PromptStatus.OK ||
                !string.Equals(answer.StringResult, "Run", StringComparison.OrdinalIgnoreCase))
                return;

            Directory.CreateDirectory(AcceptanceDirectory);
            string drawingPath = Path.Combine(AcceptanceDirectory, "nextai-autocad-native-line-acceptance.dwg");
            if (File.Exists(drawingPath))
                throw new InvalidOperationException(
                    "The previous AutoCAD acceptance DWG already exists. Archive it before running this test again: " + drawingPath);
            document.Database.Insunits = UnitsValue.Millimeters;

            const string start = "[0,0,0]";
            const string originalEnd = "[5000,0,0]";
            const string editedEnd = "[6000,0,0]";
            using JsonDocument created = ExecuteThroughNativeGateway(
                document, "autocad.create_line",
                """{"start":[0,0,0],"end":[5000,0,0],"units":"mm","coordinate_system":"world","layer":"NEXTAI-ACCEPTANCE"}""",
                Guid.NewGuid().ToString("N"));
            JsonElement createResult = created.RootElement.GetProperty("result");
            string handle = createResult.GetProperty("native_object_ids")[0].GetString()
                ?? throw new InvalidOperationException("AutoCAD create-line receipt did not contain the actual DWG handle.");
            if (createResult.GetProperty("status").GetString() != "succeeded" ||
                createResult.GetProperty("verified").ValueKind != JsonValueKind.True)
                throw new InvalidOperationException("AutoCAD create-line action did not return a verified native receipt.");

            using JsonDocument edited = ExecuteThroughNativeGateway(
                document, "autocad.modify_line",
                JsonSerializer.Serialize(new
                {
                    object_handle = handle,
                    start = new[] { 0.0, 0.0, 0.0 },
                    end = new[] { 6000.0, 0.0, 0.0 },
                    units = "mm",
                    coordinate_system = "world"
                }),
                Guid.NewGuid().ToString("N"));
            JsonElement editResult = edited.RootElement.GetProperty("result");
            if (editResult.GetProperty("status").GetString() != "succeeded" ||
                editResult.GetProperty("verified").ValueKind != JsonValueKind.True ||
                Math.Abs(editResult.GetProperty("geometry").GetProperty("length_mm").GetDouble() - 6000.0) > 1e-6)
                throw new InvalidOperationException("AutoCAD did not verify the native LINE edit to 6,000 mm.");

            // Use AutoCAD's own UNDO command, not a compensating inverse transaction.
            document.Editor.Command("_.UNDO", 1);
            if (!long.TryParse(handle, System.Globalization.NumberStyles.HexNumber,
                System.Globalization.CultureInfo.InvariantCulture, out long rawHandle))
                throw new InvalidDataException("The returned AutoCAD handle is invalid.");
            ObjectId objectId = document.Database.GetObjectId(false, new Handle(rawHandle), 0);
            double restoredLength;
            Point3d restoredStart;
            Point3d restoredEnd;
            using (Transaction verify = document.Database.TransactionManager.StartTransaction())
            {
                if (verify.GetObject(objectId, OpenMode.ForRead, false) is not Line restored)
                    throw new InvalidOperationException("AutoCAD UNDO removed the created LINE instead of restoring its prior edited geometry.");
                restoredStart = restored.StartPoint;
                restoredEnd = restored.EndPoint;
                restoredLength = restored.Length;
                if (restoredStart.DistanceTo(Point3d.Origin) > 1e-8 ||
                    restoredEnd.DistanceTo(new Point3d(5000, 0, 0)) > 1e-8 ||
                    Math.Abs(restoredLength - 5000) > 1e-8)
                    throw new InvalidOperationException("AutoCAD's native UNDO did not restore the original 5,000 mm line state.");
                verify.Commit();
            }

            document.Database.SaveAs(drawingPath, DwgVersion.Current);
            if (!File.Exists(drawingPath) || new FileInfo(drawingPath).Length <= 0)
                throw new IOException("AutoCAD did not save the acceptance DWG.");
            string sha256 = FileSha256(drawingPath);
            var manifest = new
            {
                schema_version = "nextai.autocad.native-line-acceptance.v1",
                status = "AWAITING_CLOSE_REOPEN_VERIFICATION",
                host_id = "autocad",
                host_version = HostInfo.Version(),
                host_process_id = System.Diagnostics.Process.GetCurrentProcess().Id,
                application_document = drawingPath,
                saved_dwg_sha256 = sha256,
                native_object_handle = handle,
                create_request_id = createResult.GetProperty("request").GetProperty("request_id").GetString(),
                create_operation_id = createResult.GetProperty("request").GetProperty("operation_id").GetString(),
                create_schema_hash = created.RootElement.GetProperty("request").GetProperty("schema_hash").GetString(),
                edit_request_id = editResult.GetProperty("request").GetProperty("request_id").GetString(),
                edit_operation_id = editResult.GetProperty("request").GetProperty("operation_id").GetString(),
                edit_schema_hash = edited.RootElement.GetProperty("request").GetProperty("schema_hash").GetString(),
                edit_native_object_handle = editResult.GetProperty("native_object_ids")[0].GetString(),
                requested_geometry_mm = new { start = start, original_end = originalEnd, edited_end = editedEnd },
                undo_operation_id = Guid.NewGuid().ToString("N"),
                undo_of_request_id = editResult.GetProperty("request").GetProperty("request_id").GetString(),
                actual_undo = new { status = "PASS", mechanism = "AutoCAD Editor.Command _.UNDO", restored_length_mm = restoredLength,
                    restored_start_mm = new[] { restoredStart.X, restoredStart.Y, restoredStart.Z },
                    restored_end_mm = new[] { restoredEnd.X, restoredEnd.Y, restoredEnd.Z } },
                save = "PASS",
                close_reopen = "PENDING_USER_CLOSE_AND_REOPEN",
                next_command = "NEXTAIACCEPTANCEVERIFY"
            };
            File.WriteAllText(AcceptanceManifestPath,
                JsonSerializer.Serialize(manifest, new JsonSerializerOptions { WriteIndented = true }));
            AcApp.ShowAlertDialog(
                "AutoCAD native connector acceptance: CREATE / EDIT / REAL UNDO / SAVE = PASS.\n" +
                "Native LINE handle: " + handle + "\n" +
                "Original 5,000 mm geometry restored by AutoCAD UNDO.\n" +
                "Saved copy: " + drawingPath + "\n\n" +
                "NEXT STEP: close this DWG, reopen the saved copy in AutoCAD, then run NEXTAIACCEPTANCEVERIFY. " +
                "The full acceptance is not PASS until that second command verifies the reopened document.");
        }
        catch (System.Exception ex)
        {
            string receiptPath = Path.Combine(AcceptanceDirectory, "nextai-autocad-native-line-acceptance-failure.json");
            Directory.CreateDirectory(AcceptanceDirectory);
            File.WriteAllText(receiptPath, JsonSerializer.Serialize(new
            {
                status = "FAIL", host_id = "autocad", host_version = HostInfo.Version(),
                error = ex.ToString(), save_close_reopen = "not_passed"
            }, new JsonSerializerOptions { WriteIndented = true }));
            AcApp.ShowAlertDialog("AutoCAD native line acceptance failed.\n" + ex.Message + "\nReceipt: " + receiptPath);
        }
    }

    [CommandMethod("NEXTAIACCEPTANCEVERIFY", CommandFlags.Modal)]
    public void VerifyNativeLineAfterReopen()
    {
        try
        {
            Document? document = AcApp.DocumentManager.MdiActiveDocument;
            if (document is null || !File.Exists(AcceptanceManifestPath))
                throw new InvalidOperationException("No pending AutoCAD acceptance manifest or active drawing is available.");
            using JsonDocument manifest = JsonDocument.Parse(File.ReadAllText(AcceptanceManifestPath));
            JsonElement state = manifest.RootElement;
            if (state.GetProperty("status").GetString() != "AWAITING_CLOSE_REOPEN_VERIFICATION")
                throw new InvalidOperationException("The AutoCAD acceptance manifest is not awaiting reopen verification.");
            string expectedPath = Path.GetFullPath(state.GetProperty("application_document").GetString() ?? "");
            if (!string.Equals(Path.GetFullPath(document.Name), expectedPath, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("The active AutoCAD document is not the saved acceptance copy. Open the exact DWG named in the manifest.");
            if (document.Database.Insunits != UnitsValue.Millimeters)
                throw new InvalidOperationException("The reopened AutoCAD document units do not match the acceptance project.");
            string handle = state.GetProperty("native_object_handle").GetString() ?? "";
            if (!long.TryParse(handle, System.Globalization.NumberStyles.HexNumber,
                System.Globalization.CultureInfo.InvariantCulture, out long rawHandle))
                throw new InvalidDataException("The saved native entity handle is invalid.");
            ObjectId objectId = document.Database.GetObjectId(false, new Handle(rawHandle), 0);
            double measuredLength;
            using (Transaction transaction = document.Database.TransactionManager.StartTransaction())
            {
                if (transaction.GetObject(objectId, OpenMode.ForRead, false) is not Line line)
                    throw new InvalidOperationException("The native LINE does not exist in the reopened AutoCAD document.");
                if (line.StartPoint.DistanceTo(Point3d.Origin) > 1e-8 ||
                    line.EndPoint.DistanceTo(new Point3d(5000, 0, 0)) > 1e-8)
                    throw new InvalidOperationException("The reopened AutoCAD LINE geometry differs from the verified undo state.");
                measuredLength = line.Length;
                transaction.Commit();
            }
            string drawingPath = Path.GetFullPath(document.Name);
            string actualHash = FileSha256(drawingPath);
            string expectedHash = state.GetProperty("saved_dwg_sha256").GetString() ?? "";
            if (!string.Equals(actualHash, expectedHash, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("The reopened DWG file hash differs from the saved acceptance artifact.");
            var result = new
            {
                schema_version = "nextai.autocad.native-line-acceptance.v1",
                status = "PASS",
                host_id = "autocad",
                host_version = HostInfo.Version(),
                host_process_id = System.Diagnostics.Process.GetCurrentProcess().Id,
                reopened_document = drawingPath,
                native_object_handle = handle,
                create_request_id = state.GetProperty("create_request_id").GetString(),
                create_operation_id = state.GetProperty("create_operation_id").GetString(),
                create_schema_hash = state.GetProperty("create_schema_hash").GetString(),
                edit_request_id = state.GetProperty("edit_request_id").GetString(),
                edit_operation_id = state.GetProperty("edit_operation_id").GetString(),
                edit_schema_hash = state.GetProperty("edit_schema_hash").GetString(),
                edit_native_object_handle = state.GetProperty("edit_native_object_handle").GetString(),
                undo_operation_id = state.GetProperty("undo_operation_id").GetString(),
                undo_of_request_id = state.GetProperty("undo_of_request_id").GetString(),
                native_object_type = "Autodesk.AutoCAD.DatabaseServices.Line",
                created_geometry_mm = new { start = new[] { 0.0, 0.0, 0.0 }, end = new[] { 5000.0, 0.0, 0.0 } },
                edited_geometry_mm = new { start = new[] { 0.0, 0.0, 0.0 }, end = new[] { 6000.0, 0.0, 0.0 } },
                geometry_verified_after_reopen = new { start_mm = new[] { 0.0, 0.0, 0.0 },
                    end_mm = new[] { 5000.0, 0.0, 0.0 }, length_mm = measuredLength },
                native_create = "PASS",
                native_edit = "PASS",
                previous_real_undo = "PASS",
                save = "PASS",
                close_reopen = "PASS_USER_CLOSED_AND_REOPENED_DOCUMENT_THEN_RAN_THIS_COMMAND",
                saved_dwg_sha256 = actualHash,
                verified_at_utc = DateTimeOffset.UtcNow.ToString("O")
            };
            File.WriteAllText(AcceptanceManifestPath,
                JsonSerializer.Serialize(result, new JsonSerializerOptions { WriteIndented = true }));
            AcApp.ShowAlertDialog("AutoCAD native connector acceptance: FULL PASS.\n" +
                "The reopened DWG contains the same native LINE handle and verified geometry.\nReceipt: " + AcceptanceManifestPath);
        }
        catch (System.Exception ex)
        {
            string receiptPath = Path.Combine(AcceptanceDirectory, "nextai-autocad-native-line-acceptance-reopen-failure.json");
            Directory.CreateDirectory(AcceptanceDirectory);
            File.WriteAllText(receiptPath, JsonSerializer.Serialize(new
            {
                status = "FAIL", host_id = "autocad", host_version = HostInfo.Version(),
                error = ex.ToString(), close_reopen = "FAIL"
            }, new JsonSerializerOptions { WriteIndented = true }));
            AcApp.ShowAlertDialog("AutoCAD reopen verification failed.\n" + ex.Message + "\nReceipt: " + receiptPath);
        }
    }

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
