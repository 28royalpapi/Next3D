using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;
using Autodesk.Revit.Attributes;
using Autodesk.Revit.DB;
using Autodesk.Revit.UI;
using NextAI.DotNetWorkspace;

namespace NextAI.Revit;

internal static class RevitNativeLineAcceptance
{
    internal static string AcceptanceDirectory =>
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "NextAI", "acceptance");

    internal static string ManifestPath =>
        Path.Combine(AcceptanceDirectory, "nextai-revit-native-line-acceptance.json");

    internal static string FileSha256(string path)
    {
        using SHA256 sha = SHA256.Create();
        return BitConverter.ToString(sha.ComputeHash(File.ReadAllBytes(path))).Replace("-", "").ToLowerInvariant();
    }

    internal static JsonDocument ExecuteThroughNativeGateway(
        UIApplication uiapp, Document document, string toolId, string argumentsJson, string idempotencyKey)
    {
        IReadOnlyList<object> liveTools = RevitNativeToolDispatcher.BuildLiveTools();
        string documentId = RevitNativeToolDispatcher.ActiveDocumentId(document);
        HostHandoffStore.WriteConnectorStatus(
            "revit", "Autodesk Revit", uiapp.Application.VersionNumber,
            "revit-dotnet", "0.3.0",
            availableNativeTools: liveTools,
            documentId: documentId,
            sessionId: RevitNativeToolDispatcher.SessionId);

        JsonDocument? status = HostHandoffStore.ReadConnectorStatus("revit", maxAgeSeconds: 30);
        using (status ?? throw new InvalidOperationException("Revit live connector status is missing."))
        {
            JsonElement tools = status.RootElement.GetProperty("available_native_tools");
            JsonElement selected = default;
            foreach (JsonElement item in tools.EnumerateArray())
                if (item.TryGetProperty("tool_id", out JsonElement id) && id.GetString() == toolId)
                {
                    selected = item;
                    break;
                }
            if (selected.ValueKind != JsonValueKind.Object)
                throw new InvalidOperationException("The running Revit adapter did not advertise " + toolId + ".");
            string schemaHash = selected.GetProperty("schema_sha256").GetString() ?? "";
            string requestId = HostHandoffStore.PublishApprovedNativeAction(
                "revit", uiapp.Application.VersionNumber, documentId, toolId,
                schemaHash, argumentsJson, idempotencyKey);

            var claimed = HostHandoffStore.TryClaimNextNativeAction("revit", requestId)
                ?? throw new InvalidOperationException("Revit could not claim the exact acceptance request from the shared native gateway.");
            using JsonDocument envelope = claimed.Envelope;
            string processingPath = claimed.ProcessingPath;
            try
            {
                string result = RevitNativeToolDispatcher.Execute(uiapp, envelope.RootElement);
                HostHandoffStore.CompleteNativeAction(requestId, "revit", processingPath, result);
            }
            catch (Exception ex)
            {
                string failed = JsonSerializer.Serialize(new
                {
                    request_id = requestId,
                    operation_id = envelope.RootElement.GetProperty("operation_id").GetString() ?? "",
                    host_id = "revit",
                    status = "failed",
                    verified = false,
                    native_operation = "not_completed",
                    native_object_ids = Array.Empty<string>(),
                    error = ex.ToString(),
                    saved = false,
                    save_reopen = "not_performed"
                });
                HostHandoffStore.CompleteNativeAction(requestId, "revit", processingPath, failed);
                throw;
            }
            return HostHandoffStore.ReadNativeActionResult(requestId)
                ?? throw new InvalidOperationException("Revit completed the action but did not persist its native execution receipt.");
        }
    }

    internal static (ModelCurve Curve, double LengthMm) ReadAndVerifyCurve(
        Document document, string elementIdText, double expectedLengthMm)
    {
        if (!long.TryParse(elementIdText, NumberStyles.None, CultureInfo.InvariantCulture, out long numericId))
            throw new InvalidDataException("The acceptance receipt contains an invalid Revit ElementId.");
        ElementId id = RevitNativeToolDispatcher.CreateElementId(numericId);
        if (document.GetElement(id) is not ModelCurve curve ||
            curve.Location is not LocationCurve location)
            throw new InvalidOperationException("The expected native Revit ModelCurve is missing.");
        Curve geometry = location.Curve;
        XYZ start = geometry.GetEndPoint(0);
        XYZ end = geometry.GetEndPoint(1);
        double lengthMm = UnitUtils.ConvertFromInternalUnits(geometry.Length, UnitTypeId.Millimeters);
        if (Math.Abs(lengthMm - expectedLengthMm) > 1e-5 ||
            UnitUtils.ConvertFromInternalUnits(start.X, UnitTypeId.Millimeters) is double x0 && Math.Abs(x0) > 1e-5 ||
            UnitUtils.ConvertFromInternalUnits(start.Y, UnitTypeId.Millimeters) is double y0 && Math.Abs(y0) > 1e-5 ||
            UnitUtils.ConvertFromInternalUnits(start.Z, UnitTypeId.Millimeters) is double z0 && Math.Abs(z0) > 1e-5 ||
            Math.Abs(UnitUtils.ConvertFromInternalUnits(end.X, UnitTypeId.Millimeters) - expectedLengthMm) > 1e-5 ||
            Math.Abs(UnitUtils.ConvertFromInternalUnits(end.Y, UnitTypeId.Millimeters)) > 1e-5 ||
            Math.Abs(UnitUtils.ConvertFromInternalUnits(end.Z, UnitTypeId.Millimeters)) > 1e-5)
            throw new InvalidOperationException("Revit ModelCurve geometry does not match the expected acceptance coordinates.");
        return (curve, lengthMm);
    }
}

[Transaction(TransactionMode.Manual)]
public sealed class NextAIRevitNativeLineAcceptanceCommand : IExternalCommand
{
    public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
    {
        UIApplication uiapp = commandData.Application;
        Document document = uiapp.ActiveUIDocument?.Document;
        if (document is null || document.IsFamilyDocument || string.IsNullOrWhiteSpace(document.PathName) ||
            !File.Exists(document.PathName))
        {
            TaskDialog.Show("NextAI Revit line acceptance",
                "Open a saved Revit project first. NextAI will create a separate acceptance copy and will not overwrite your source.");
            return Result.Cancelled;
        }

        TaskDialog confirm = new("NextAI Revit native line acceptance");
        confirm.MainInstruction = "Create and edit a native Revit ModelCurve, then test Revit's actual Undo command?";
        confirm.MainContent =
            "A separate RVT acceptance copy will be saved. NextAI will create a native ModelCurve through the shared typed gateway, edit it, then post Revit's own Undo command. You will verify the undo state and later close/reopen the copy for persistence verification.";
        confirm.CommonButtons = TaskDialogCommonButtons.Yes | TaskDialogCommonButtons.No;
        confirm.DefaultButton = TaskDialogResult.No;
        if (confirm.Show() != TaskDialogResult.Yes) return Result.Cancelled;

        try
        {
            Directory.CreateDirectory(RevitNativeLineAcceptance.AcceptanceDirectory);
            string projectPath = Path.Combine(
                RevitNativeLineAcceptance.AcceptanceDirectory, "nextai-revit-native-line-acceptance.rvt");
            if (File.Exists(projectPath))
                throw new InvalidOperationException(
                    "The previous Revit acceptance RVT already exists. Archive it before running this test again: " + projectPath);
            document.SaveAs(projectPath, new SaveAsOptions { OverwriteExistingFile = false });

            using JsonDocument createReceipt = RevitNativeLineAcceptance.ExecuteThroughNativeGateway(
                uiapp, document, "revit.create_model_curve",
                """{"start":[0,0,0],"end":[5000,0,0],"units":"mm","coordinate_system":"project_internal_origin"}""",
                Guid.NewGuid().ToString("N"));
            JsonElement createResult = createReceipt.RootElement.GetProperty("result");
            if (createResult.GetProperty("status").GetString() != "succeeded" ||
                createResult.GetProperty("verified").ValueKind != JsonValueKind.True)
                throw new InvalidOperationException("Revit native model-curve creation did not return a verified receipt.");
            string elementId = createResult.GetProperty("native_object_ids")[0].GetString()
                ?? throw new InvalidOperationException("The Revit create receipt did not contain an ElementId.");

            using JsonDocument editReceipt = RevitNativeLineAcceptance.ExecuteThroughNativeGateway(
                uiapp, document, "revit.modify_model_curve",
                JsonSerializer.Serialize(new
                {
                    element_id = elementId,
                    start = new[] { 0.0, 0.0, 0.0 },
                    end = new[] { 6000.0, 0.0, 0.0 },
                    units = "mm",
                    coordinate_system = "project_internal_origin"
                }),
                Guid.NewGuid().ToString("N"));
            JsonElement editResult = editReceipt.RootElement.GetProperty("result");
            if (editResult.GetProperty("status").GetString() != "succeeded" ||
                editResult.GetProperty("verified").ValueKind != JsonValueKind.True)
                throw new InvalidOperationException("Revit native model-curve editing did not return a verified receipt.");
            RevitNativeLineAcceptance.ReadAndVerifyCurve(document, elementId, 6000);

            var manifest = new
            {
                schema_version = "nextai.revit.native-line-acceptance.v1",
                status = "WAITING_FOR_REAL_REVIT_UNDO",
                host_id = "revit",
                host_version = uiapp.Application.VersionNumber,
                host_process_id = System.Diagnostics.Process.GetCurrentProcess().Id,
                acceptance_project = projectPath,
                document_id = RevitNativeToolDispatcher.ActiveDocumentId(document),
                native_element_id = elementId,
                create_request_id = createResult.GetProperty("request").GetProperty("request_id").GetString(),
                create_operation_id = createResult.GetProperty("request").GetProperty("operation_id").GetString(),
                create_schema_hash = createReceipt.RootElement.GetProperty("request").GetProperty("schema_hash").GetString(),
                edit_request_id = editResult.GetProperty("request").GetProperty("request_id").GetString(),
                edit_operation_id = editResult.GetProperty("request").GetProperty("operation_id").GetString(),
                edit_schema_hash = editReceipt.RootElement.GetProperty("request").GetProperty("schema_hash").GetString(),
                edit_native_element_id = editResult.GetProperty("native_object_ids")[0].GetString(),
                undo_operation_id = Guid.NewGuid().ToString("N"),
                undo_of_request_id = editResult.GetProperty("request").GetProperty("request_id").GetString(),
                created_length_mm = 5000,
                edited_length_mm = 6000,
                native_undo_status = "PENDING",
                close_reopen_status = "PENDING"
            };
            File.WriteAllText(RevitNativeLineAcceptance.ManifestPath,
                JsonSerializer.Serialize(manifest, new JsonSerializerOptions { WriteIndented = true }));

            RevitCommandId undo = RevitCommandId.LookupPostableCommandId(PostableCommand.Undo);
            uiapp.PostCommand(undo);
            TaskDialog.Show("NextAI Revit acceptance",
                "The native ModelCurve was created and edited through the typed gateway. Revit's own Undo command has now been posted.\n\n" +
                "After Revit completes Undo, click the NextAI ribbon button 'Verify Undo'. The test is not yet PASS.");
            return Result.Succeeded;
        }
        catch (Exception ex)
        {
            TaskDialog.Show("NextAI Revit line acceptance failed", ex.Message);
            message = ex.Message;
            return Result.Failed;
        }
    }
}

[Transaction(TransactionMode.Manual)]
public sealed class NextAIRevitVerifyNativeUndoCommand : IExternalCommand
{
    public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
    {
        try
        {
            UIApplication uiapp = commandData.Application;
            Document document = uiapp.ActiveUIDocument?.Document
                ?? throw new InvalidOperationException("Open the saved Revit acceptance copy.");
            using JsonDocument manifest = JsonDocument.Parse(File.ReadAllText(RevitNativeLineAcceptance.ManifestPath));
            JsonElement state = manifest.RootElement;
            string path = Path.GetFullPath(state.GetProperty("acceptance_project").GetString() ?? "");
            if (!string.Equals(Path.GetFullPath(document.PathName), path, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("The active Revit project is not the exact NextAI acceptance copy.");
            if (state.GetProperty("status").GetString() != "WAITING_FOR_REAL_REVIT_UNDO")
                throw new InvalidOperationException("The Revit acceptance is not waiting for Undo verification.");
            string elementId = state.GetProperty("native_element_id").GetString() ?? "";
            var restored = RevitNativeLineAcceptance.ReadAndVerifyCurve(document, elementId, 5000);
            document.Save();
            string savedHash = RevitNativeLineAcceptance.FileSha256(path);
            var next = new
            {
                schema_version = "nextai.revit.native-line-acceptance.v1",
                status = "AWAITING_CLOSE_REOPEN_VERIFICATION",
                host_id = "revit",
                host_version = uiapp.Application.VersionNumber,
                host_process_id = System.Diagnostics.Process.GetCurrentProcess().Id,
                acceptance_project = path,
                document_id = RevitNativeToolDispatcher.ActiveDocumentId(document),
                native_element_id = elementId,
                create_request_id = state.GetProperty("create_request_id").GetString(),
                create_operation_id = state.GetProperty("create_operation_id").GetString(),
                create_schema_hash = state.GetProperty("create_schema_hash").GetString(),
                edit_request_id = state.GetProperty("edit_request_id").GetString(),
                edit_operation_id = state.GetProperty("edit_operation_id").GetString(),
                edit_schema_hash = state.GetProperty("edit_schema_hash").GetString(),
                edit_native_element_id = state.GetProperty("edit_native_element_id").GetString(),
                undo_operation_id = state.GetProperty("undo_operation_id").GetString(),
                undo_of_request_id = state.GetProperty("undo_of_request_id").GetString(),
                created_geometry_mm = new { length = 5000.0 },
                edited_geometry_mm = new { length = 6000.0 },
                restored_geometry = new { element_type = restored.Curve.GetType().FullName, length_mm = restored.LengthMm },
                native_undo = "PASS_REAL_REVIT_POSTABLECOMMAND_UNDO",
                save = "PASS",
                saved_rvt_sha256 = savedHash,
                close_reopen = "PENDING_USER_CLOSE_AND_REOPEN"
            };
            File.WriteAllText(RevitNativeLineAcceptance.ManifestPath,
                JsonSerializer.Serialize(next, new JsonSerializerOptions { WriteIndented = true }));
            TaskDialog.Show("NextAI Revit Undo verification",
                "PASS: Revit's actual Undo restored the native 5,000 mm ModelCurve. The acceptance copy has been saved.\n\n" +
                "Now close this RVT, reopen the exact same saved file, and click 'Verify Reopen'.");
            return Result.Succeeded;
        }
        catch (Exception ex)
        {
            TaskDialog.Show("NextAI Revit Undo verification failed", ex.Message);
            message = ex.Message;
            return Result.Failed;
        }
    }
}

[Transaction(TransactionMode.Manual)]
public sealed class NextAIRevitVerifyNativeReopenCommand : IExternalCommand
{
    public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
    {
        try
        {
            UIApplication uiapp = commandData.Application;
            Document document = uiapp.ActiveUIDocument?.Document
                ?? throw new InvalidOperationException("Open the saved Revit acceptance copy.");
            using JsonDocument manifest = JsonDocument.Parse(File.ReadAllText(RevitNativeLineAcceptance.ManifestPath));
            JsonElement state = manifest.RootElement;
            string path = Path.GetFullPath(state.GetProperty("acceptance_project").GetString() ?? "");
            if (!string.Equals(Path.GetFullPath(document.PathName), path, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("The active Revit project is not the exact acceptance copy.");
            if (state.GetProperty("status").GetString() != "AWAITING_CLOSE_REOPEN_VERIFICATION")
                throw new InvalidOperationException("Run the native Undo verification first; this project is not awaiting reopen verification.");
            string elementId = state.GetProperty("native_element_id").GetString() ?? "";
            var reopened = RevitNativeLineAcceptance.ReadAndVerifyCurve(document, elementId, 5000);
            string currentHash = RevitNativeLineAcceptance.FileSha256(path);
            string savedHash = state.GetProperty("saved_rvt_sha256").GetString() ?? "";
            if (!string.Equals(currentHash, savedHash, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("Reopened RVT file hash does not match the saved post-undo acceptance project.");
            var result = new
            {
                schema_version = "nextai.revit.native-line-acceptance.v1",
                status = "PASS",
                host_id = "revit",
                host_version = uiapp.Application.VersionNumber,
                host_process_id = System.Diagnostics.Process.GetCurrentProcess().Id,
                reopened_project = path,
                native_element_id = elementId,
                create_request_id = state.GetProperty("create_request_id").GetString(),
                create_operation_id = state.GetProperty("create_operation_id").GetString(),
                create_schema_hash = state.GetProperty("create_schema_hash").GetString(),
                edit_request_id = state.GetProperty("edit_request_id").GetString(),
                edit_operation_id = state.GetProperty("edit_operation_id").GetString(),
                edit_schema_hash = state.GetProperty("edit_schema_hash").GetString(),
                edit_native_element_id = state.GetProperty("edit_native_element_id").GetString(),
                undo_operation_id = state.GetProperty("undo_operation_id").GetString(),
                undo_of_request_id = state.GetProperty("undo_of_request_id").GetString(),
                created_geometry_mm = new { length = 5000.0 },
                edited_geometry_mm = new { length = 6000.0 },
                restored_geometry = state.GetProperty("restored_geometry").Clone(),
                native_object_type = "Autodesk.Revit.DB.ModelCurve",
                geometry_after_reopen = new { length_mm = reopened.LengthMm },
                native_undo = "PASS_REAL_REVIT_POSTABLECOMMAND_UNDO",
                save = "PASS",
                close_reopen = "PASS_USER_CLOSED_AND_REOPENED_DOCUMENT_THEN_RAN_THIS_COMMAND",
                saved_rvt_sha256 = currentHash,
                verified_at_utc = DateTimeOffset.UtcNow.ToString("O")
            };
            File.WriteAllText(RevitNativeLineAcceptance.ManifestPath,
                JsonSerializer.Serialize(result, new JsonSerializerOptions { WriteIndented = true }));
            TaskDialog.Show("NextAI Revit acceptance", "FULL PASS: native create, edit, real Revit Undo, save, close, reopen and ElementId/geometry verification succeeded.\nReceipt: " + RevitNativeLineAcceptance.ManifestPath);
            return Result.Succeeded;
        }
        catch (Exception ex)
        {
            TaskDialog.Show("NextAI Revit reopen verification failed", ex.Message);
            message = ex.Message;
            return Result.Failed;
        }
    }
}
