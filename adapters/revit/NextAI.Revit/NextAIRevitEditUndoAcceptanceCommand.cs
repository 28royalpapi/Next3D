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
/// Undo through PostCommand, verifies the original geometry, then saves,
/// closes, reopens and verifies the persisted model.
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
        if (doc is null || doc.IsFamilyDocument ||
            !string.Equals(Path.GetFileName(doc.PathName),
                "nextai-revit-native-acceptance.rvt", StringComparison.OrdinalIgnoreCase))
        {
            TaskDialog.Show("NextAI Revit edit/undo",
                "Run the Native Test first. This command only edits the isolated nextai-revit-native-acceptance.rvt copy.");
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
                candidate.Location is LocationCurve location && location.Curve is Line);
        if (wall is null)
        {
            TaskDialog.Show("NextAI Revit edit/undo", "No straight native Revit Wall was found in the acceptance copy.");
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

            doc.Save();
            doc.Close(false);
            UIDocument reopenedUi = uiapp.OpenAndActivateDocument(path);
            Document reopened = reopenedUi.Document;
            Wall? reopenedWall = _wallUniqueId is null ? null : reopened.GetElement(_wallUniqueId) as Wall;
            if (reopenedWall?.Location is not LocationCurve reopenedLocation ||
                reopenedLocation.Curve is not Line reopenedLine)
                throw new InvalidOperationException("The wall was not found after closing and reopening the RVT.");

            XYZ reopenedStart = reopenedLine.GetEndPoint(0);
            XYZ reopenedEnd = reopenedLine.GetEndPoint(1);
            if (!Near(reopenedStart, _originalStart!) || !Near(reopenedEnd, _originalEnd!))
                throw new InvalidOperationException("The reopened RVT does not preserve the post-UNDO wall geometry.");

            WriteReceipt(new Dictionary<string, object?>
            {
                ["status"] = "PASS",
                ["host"] = "revit",
                ["host_version"] = uiapp.Application.VersionNumber,
                ["project_path"] = path,
                ["wall_unique_id"] = _wallUniqueId,
                ["edit_status"] = "PASS",
                ["undo_status"] = "PASS",
                ["undo_command"] = "UIApplication.PostCommand(PostableCommand.Undo)",
                ["save_status"] = "PASS",
                ["close_reopen_status"] = "PASS",
                ["original_start_internal"] = Point(_originalStart!),
                ["original_end_internal"] = Point(_originalEnd!),
                ["reopened_start_internal"] = Point(reopenedStart),
                ["reopened_end_internal"] = Point(reopenedEnd),
                ["completed_utc"] = DateTimeOffset.UtcNow
            });
            TaskDialog.Show("NextAI Revit edit/undo",
                "Native Revit edit: PASS\nNative Revit Undo: PASS\nSave: PASS\nClose and reopen: PASS\n\nReceipt: " +
                receiptPath);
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