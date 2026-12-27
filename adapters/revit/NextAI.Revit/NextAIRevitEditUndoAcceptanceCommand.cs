using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using Autodesk.Revit.Attributes;
using Autodesk.Revit.DB;
using Autodesk.Revit.UI;
using Autodesk.Revit.UI.Events;

namespace NextAI.Revit;

/// <summary>
/// Moves a wall in the isolated NextAI acceptance RVT, invokes Revit's native
/// Undo through PostCommand, verifies the original geometry, then saves.
/// The tester closes/reopens the RVT and runs the separate verification command.
/// </summary>
[Transaction(TransactionMode.Manual)]
public sealed class NextAIRevitEditUndoAcceptanceCommand : IExternalCommand
{
    private static UIApplication? _pendingApplication;
    private static string? _projectPath;
    private static string? _wallUniqueId;
    private static string? _receiptPath;
    private static XYZ? _originalStart;
    private static XYZ? _originalEnd;
    private static XYZ? _editedStart;
    private static XYZ? _editedEnd;
    private static DateTime _deadlineUtc;

    public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
    {
        UIApplication uiapp = commandData.Application;
        Document? doc = uiapp.ActiveUIDocument?.Document;
        string expectedAcceptancePath = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "NextAI", "acceptance", "nextai-revit-native-acceptance.rvt");
        if (doc is null || doc.IsFamilyDocument || string.IsNullOrWhiteSpace(doc.PathName) ||
            !string.Equals(Path.GetFullPath(doc.PathName), Path.GetFullPath(expectedAcceptancePath),
                StringComparison.OrdinalIgnoreCase))
        {
            TaskDialog.Show("NextAI Revit edit/undo",
                "Run the Native Test first and keep the exact isolated acceptance RVT active. This command will not edit another project.");
            return Result.Cancelled;
        }
        if (_pendingApplication is not null)
        {
            TaskDialog.Show("NextAI Revit edit/undo", "A previous native Undo check is still pending.");
            return Result.Cancelled;
        }

        Wall? wall = new FilteredElementCollector(doc)
            .OfClass(typeof(Wall)).Cast<Wall>()
            .FirstOrDefault(candidate =>
                string.Equals(
                    candidate.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)?.AsString(),
                    "NextAI native edit undo acceptance fixture",
                    StringComparison.Ordinal));
        if (wall?.Location is not LocationCurve { Curve: Line })
        {
            TaskDialog.Show("NextAI Revit edit/undo",
                "The dedicated NextAI Undo acceptance wall is missing. Rerun Native Test to recreate the isolated fixture.");
            return Result.Failed;
        }

        RevitCommandId undo = RevitCommandId.LookupPostableCommandId(PostableCommand.Undo);
        if (!uiapp.CanPostCommand(undo))
        {
            TaskDialog.Show("NextAI Revit edit/undo", "Revit's native Undo command is unavailable.");
            return Result.Failed;
        }

        try
        {
            Line original = (Line)((LocationCurve)wall.Location).Curve;
            XYZ beforeStart = original.GetEndPoint(0);
            XYZ beforeEnd = original.GetEndPoint(1);
            double moveBy = UnitUtils.ConvertToInternalUnits(500, UnitTypeId.Millimeters);
            Curve translated = original.CreateTransformed(
                Transform.CreateTranslation(new XYZ(moveBy, 0, 0)));

            using (Transaction tx = new(doc, "NextAI native wall edit — Undo acceptance"))
            {
                tx.Start();
                Wall editable = (Wall)doc.GetElement(wall.Id);
                ((LocationCurve)editable.Location).Curve = translated;
                tx.Commit();
            }
            doc.Regenerate();

            Wall editedWall = (Wall)doc.GetElement(wall.Id);
            Line editedLine = (Line)((LocationCurve)editedWall.Location).Curve;
            XYZ afterStart = editedLine.GetEndPoint(0);
            XYZ afterEnd = editedLine.GetEndPoint(1);
            if (Near(beforeStart, afterStart) && Near(beforeEnd, afterEnd))
                throw new InvalidOperationException("The committed wall edit did not change its geometry.");

            _pendingApplication = uiapp;
            _projectPath = Path.GetFullPath(doc.PathName);
            _wallUniqueId = wall.UniqueId;
            _originalStart = beforeStart;
            _originalEnd = beforeEnd;
            _editedStart = afterStart;
            _editedEnd = afterEnd;
            _receiptPath = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "NextAI", "acceptance", "nextai-revit-edit-undo-acceptance.json");
            Directory.CreateDirectory(Path.GetDirectoryName(_receiptPath)!);
            _deadlineUtc = DateTime.UtcNow.AddSeconds(20);

            WriteReceipt(new Dictionary<string, object?>
            {
                ["status"] = "EDIT_PASS_UNDO_PENDING",
                ["host"] = "revit",
                ["host_version"] = uiapp.Application.VersionNumber,
                ["project_path"] = _projectPath,
                ["wall_unique_id"] = _wallUniqueId,
                ["edit_status"] = "PASS",
                ["transaction_name"] = "NextAI native wall edit — Undo acceptance",
                ["undo_status"] = "PENDING_NATIVE_UNDO",
                ["save_status"] = "PENDING",
                ["close_reopen_status"] = "PENDING",
                ["original_start_internal"] = Point(beforeStart),
                ["original_end_internal"] = Point(beforeEnd),
                ["edited_start_internal"] = Point(afterStart),
                ["edited_end_internal"] = Point(afterEnd)
            });

            uiapp.Idling += VerifyPostedUndo;
            uiapp.PostCommand(undo);
            return Result.Succeeded;
        }
        catch (Exception ex)
        {
            if (_pendingApplication is not null)
                _pendingApplication.Idling -= VerifyPostedUndo;
            ClearPending();
            message = ex.Message;
            TaskDialog.Show("NextAI Revit edit/undo failed", ex.Message);
            return Result.Failed;
        }
    }

    private static void VerifyPostedUndo(object? sender, IdlingEventArgs args)
    {
        UIApplication? uiapp = _pendingApplication;
        if (uiapp is null) return;

        try
        {
            if (DateTime.UtcNow > _deadlineUtc)
                throw new TimeoutException("Revit's native Undo did not restore the wall within 20 seconds.");

            Document? doc = uiapp.ActiveUIDocument?.Document;
            if (doc is null || !string.Equals(Path.GetFullPath(doc.PathName), _projectPath,
                    StringComparison.OrdinalIgnoreCase))
                return;

            Wall? wall = _wallUniqueId is null ? null : doc.GetElement(_wallUniqueId) as Wall;
            if (wall?.Location is not LocationCurve location || location.Curve is not Line line)
                throw new InvalidOperationException("The acceptance wall could not be read after Undo.");

            XYZ currentStart = line.GetEndPoint(0);
            XYZ currentEnd = line.GetEndPoint(1);

            // Revit may raise Idling before dispatching a posted command.
            // Wait while the edited geometry is still present.
            if (Near(currentStart, _editedStart!) && Near(currentEnd, _editedEnd!))
                return;
            if (!Near(currentStart, _originalStart!) || !Near(currentEnd, _originalEnd!))
                throw new InvalidOperationException("The wall matches neither its original nor edited geometry.");

            uiapp.Idling -= VerifyPostedUndo;
            string path = _projectPath ?? throw new InvalidOperationException("Acceptance project path was lost.");
            string receiptPath = _receiptPath ?? throw new InvalidOperationException("Receipt path was lost.");

            // Save now. The tester performs a visible close/reopen in Revit;
            // verification is a separate external command, not an
            // OpenAndActivateDocument call inside this Idling event.
            doc.Save();
            WriteReceipt(new Dictionary<string, object?>
            {
                ["status"] = "UNDO_AND_SAVE_PASS_CLOSE_REOPEN_PENDING",
                ["host"] = "revit",
                ["host_version"] = uiapp.Application.VersionNumber,
                ["project_path"] = path,
                ["wall_unique_id"] = _wallUniqueId,
                ["edit_status"] = "PASS",
                ["undo_status"] = "PASS",
                ["undo_command"] = "UIApplication.PostCommand(PostableCommand.Undo)",
                ["save_status"] = "PASS",
                ["close_reopen_status"] = "PENDING_USER_CLOSE_REOPEN",
                ["original_start_internal"] = Point(_originalStart!),
                ["original_end_internal"] = Point(_originalEnd!),
                ["completed_utc"] = DateTimeOffset.UtcNow
            });
            TaskDialog.Show("NextAI Revit edit/undo",
                "Native Revit edit: PASS\nNative Revit Undo: PASS\nSave: PASS\n\n" +
                "Close this acceptance RVT, reopen the same file, and click NextAI > Engineering Assistant > Verify Reopen. " +
                "That final command checks the wall after a real close/reopen.\n\nReceipt: " + receiptPath);
            ClearPending();
        }
        catch (Exception ex)
        {
            if (_pendingApplication is not null)
                _pendingApplication.Idling -= VerifyPostedUndo;
            try
            {
                if (_receiptPath is not null)
                    WriteReceipt(new Dictionary<string, object?>
                    {
                        ["status"] = "FAIL",
                        ["host"] = "revit",
                        ["project_path"] = _projectPath,
                        ["wall_unique_id"] = _wallUniqueId,
                        ["error"] = ex.ToString()
                    });
            }
            catch { /* retain the originating failure */ }
            TaskDialog.Show("NextAI Revit edit/undo verification failed", ex.Message);
            ClearPending();
        }
    }

    private static bool Near(XYZ a, XYZ b, double tolerance = 1e-6) =>
        a.DistanceTo(b) <= tolerance;

    private static double[] Point(XYZ p) => new[] { p.X, p.Y, p.Z };

    private static void WriteReceipt(object receipt)
    {
        if (_receiptPath is null) throw new InvalidOperationException("Revit receipt path is not initialised.");
        File.WriteAllText(_receiptPath,
            JsonSerializer.Serialize(receipt, new JsonSerializerOptions { WriteIndented = true }));
    }

    private static void ClearPending()
    {
        _pendingApplication = null;
        _projectPath = null;
        _wallUniqueId = null;
        _receiptPath = null;
        _originalStart = null;
        _originalEnd = null;
        _editedStart = null;
        _editedEnd = null;
    }
}

/// <summary>
/// Final check after a tester closes and reopens the isolated acceptance RVT.
/// Reads the persisted receipt, finds the same wall UniqueId, and compares its
/// endpoints with the pre-edit baseline.
/// </summary>
[Transaction(TransactionMode.Manual)]
public sealed class NextAIRevitVerifyReopenAcceptanceCommand : IExternalCommand
{
    public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
    {
        Document? doc = commandData.Application.ActiveUIDocument?.Document;
        string root = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "NextAI", "acceptance");
        string expectedPath = Path.Combine(root, "nextai-revit-native-acceptance.rvt");
        string receiptPath = Path.Combine(root, "nextai-revit-edit-undo-acceptance.json");

        try
        {
            if (doc is null || doc.IsFamilyDocument || string.IsNullOrWhiteSpace(doc.PathName) ||
                !string.Equals(Path.GetFullPath(doc.PathName), Path.GetFullPath(expectedPath),
                    StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException(
                    "Open the exact NextAI acceptance RVT after closing it. This command will not verify an arbitrary project.");

            if (!File.Exists(receiptPath))
                throw new FileNotFoundException("The saved edit/undo receipt is missing.", receiptPath);

            using JsonDocument receipt = JsonDocument.Parse(File.ReadAllText(receiptPath));
            JsonElement rootElement = receipt.RootElement;
            if (rootElement.GetProperty("status").GetString() != "UNDO_AND_SAVE_PASS_CLOSE_REOPEN_PENDING" ||
                rootElement.GetProperty("undo_status").GetString() != "PASS" ||
                rootElement.GetProperty("save_status").GetString() != "PASS")
                throw new InvalidOperationException("The saved receipt does not show a completed edit, native Undo and save.");

            string uniqueId = rootElement.GetProperty("wall_unique_id").GetString()
                ?? throw new InvalidDataException("The receipt has no wall UniqueId.");
            Wall? wall = doc.GetElement(uniqueId) as Wall;
            if (wall?.Location is not LocationCurve location || location.Curve is not Line line)
                throw new InvalidOperationException("The test wall was not found in the reopened project.");

            XYZ start = line.GetEndPoint(0);
            XYZ end = line.GetEndPoint(1);
            XYZ expectedStart = ReadPoint(rootElement.GetProperty("original_start_internal"));
            XYZ expectedEnd = ReadPoint(rootElement.GetProperty("original_end_internal"));
            if (start.DistanceTo(expectedStart) > 1e-6 || end.DistanceTo(expectedEnd) > 1e-6)
                throw new InvalidOperationException("The reopened wall does not match the pre-edit baseline.");

            var finalReceipt = new Dictionary<string, object?>
            {
                ["status"] = "PASS",
                ["host"] = "revit",
                ["host_version"] = commandData.Application.Application.VersionNumber,
                ["project_path"] = expectedPath,
                ["wall_unique_id"] = uniqueId,
                ["edit_status"] = "PASS",
                ["undo_status"] = "PASS",
                ["save_status"] = "PASS",
                ["close_reopen_status"] = "PASS",
                ["original_start_internal"] = Point(expectedStart),
                ["original_end_internal"] = Point(expectedEnd),
                ["reopened_start_internal"] = Point(start),
                ["reopened_end_internal"] = Point(end),
                ["completed_utc"] = DateTimeOffset.UtcNow
            };
            File.WriteAllText(receiptPath, JsonSerializer.Serialize(finalReceipt,
                new JsonSerializerOptions { WriteIndented = true }));
            TaskDialog.Show("NextAI Revit verification",
                "Native edit: PASS\nNative Undo: PASS\nSave: PASS\nActual close/reopen: PASS\n\nReceipt: " + receiptPath);
            return Result.Succeeded;
        }
        catch (Exception ex)
        {
            message = ex.Message;
            TaskDialog.Show("NextAI Revit reopen verification failed", ex.Message);
            return Result.Failed;
        }
    }

    private static XYZ ReadPoint(JsonElement value) =>
        new(value[0].GetDouble(), value[1].GetDouble(), value[2].GetDouble());

    private static double[] Point(XYZ value) => new[] { value.X, value.Y, value.Z };
}
