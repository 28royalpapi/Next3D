using System;
using System.IO;
using System.Text.Json;
using System.Text.Json.Serialization;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Geometry;
using Autodesk.AutoCAD.Runtime;
using AcApp = Autodesk.AutoCAD.ApplicationServices.Core.Application;

namespace NextAI.AutoCAD;

/// <summary>
/// Interactive proof of a native AutoCAD edit, user UNDO, QSAVE and real
/// drawing close/reopen. It only operates on the isolated NextAI acceptance DWG.
/// </summary>
public sealed class NextAINativeUndoAcceptanceCommands
{
    private static ObjectId _editedObjectId = ObjectId.Null;
    private static string? _drawingPath;
    private static ExtentsSnapshot? _baseline;
    private static ExtentsSnapshot? _edited;

    [CommandMethod("NEXTAIEDITUNDO", CommandFlags.Modal)]
    public void EditForNativeUndo()
    {
        Document? doc = AcApp.DocumentManager.MdiActiveDocument;
        if (doc is null) return;
        string expected = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "NextAI", "acceptance", "nextai-autocad-native-acceptance.dwg");
        if (!string.Equals(Path.GetFullPath(doc.Name), Path.GetFullPath(expected),
                StringComparison.OrdinalIgnoreCase))
        {
            AcApp.ShowAlertDialog("Safety stop: run NEXTAIACCEPTANCE first. This test only edits the isolated NextAI acceptance DWG.");
            return;
        }

        var options = new PromptEntityOptions("\nSelect a NextAI-created LINE, ARC or POLYLINE for the edit/undo test: ");
        options.SetRejectMessage("\nSelect a native AutoCAD curve from the isolated acceptance drawing.");
        options.AddAllowedClass(typeof(Curve), false);
        PromptEntityResult picked = doc.Editor.GetEntity(options);
        if (picked.Status != PromptStatus.OK) return;

        try
        {
            string entityType;
            string layer;
            using (var tx = doc.Database.TransactionManager.StartTransaction())
            {
                var entity = tx.GetObject(picked.ObjectId, OpenMode.ForWrite) as Entity
                    ?? throw new InvalidOperationException("Selected object is not a native entity.");
                _baseline = ExtentsSnapshot.From(entity.GeometricExtents);
                entityType = entity.GetType().Name;
                layer = entity.Layer;
                entity.TransformBy(Matrix3d.Displacement(new Vector3d(500, 0, 0)));
                tx.Commit();
            }

            using (var tx = doc.Database.TransactionManager.StartTransaction())
            {
                var entity = (Entity)tx.GetObject(picked.ObjectId, OpenMode.ForRead);
                _edited = ExtentsSnapshot.From(entity.GeometricExtents);
                tx.Commit();
            }
            if (ExtentsSnapshot.Equal(_baseline, _edited))
                throw new InvalidOperationException("AutoCAD did not change the selected geometry.");

            _editedObjectId = picked.ObjectId;
            _drawingPath = Path.GetFullPath(doc.Name);
            WriteReceipt(new EditUndoReceipt
            {
                Status = "EDIT_PASS_UNDO_PENDING",
                Host = "autocad",
                HostVersion = HostInfo.Version(),
                DrawingPath = _drawingPath,
                EntityHandle = picked.ObjectId.Handle.ToString(),
                EntityType = entityType,
                Layer = layer,
                Baseline = _baseline,
                Edited = _edited,
                EditStatus = "PASS",
                UndoStatus = "PENDING_USER_UNDO",
                SaveStatus = "PENDING",
                CloseReopenStatus = "PENDING"
            });
            doc.Editor.WriteMessage(
                "\nNative edit PASS. The entity moved 500 drawing units. Press Ctrl+Z (or type U and Enter) once, then run NEXTAIVERIFYUNDO.");
        }
        catch (System.Exception ex)
        {
            AcApp.ShowAlertDialog("AutoCAD native edit test failed.\n" + ex.Message);
        }
    }

    [CommandMethod("NEXTAIVERIFYUNDO", CommandFlags.Modal)]
    public void VerifyNativeUndo()
    {
        Document? doc = AcApp.DocumentManager.MdiActiveDocument;
        if (doc is null || _baseline is null || _edited is null ||
            _editedObjectId.IsNull || _drawingPath is null)
        {
            AcApp.ShowAlertDialog("No pending edit test. Run NEXTAIEDITUNDO first.");
            return;
        }

        try
        {
            if (!string.Equals(Path.GetFullPath(doc.Name), _drawingPath, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("The active drawing differs from the edited acceptance drawing.");
            ExtentsSnapshot current;
            using (var tx = doc.Database.TransactionManager.StartTransaction())
            {
                var entity = (Entity)tx.GetObject(_editedObjectId, OpenMode.ForRead);
                current = ExtentsSnapshot.From(entity.GeometricExtents);
                tx.Commit();
            }
            if (!ExtentsSnapshot.Equal(current, _baseline))
            {
                string state = ExtentsSnapshot.Equal(current, _edited) ? "still edited" : "unexpected";
                throw new InvalidOperationException("The geometry is " + state +
                    ". Run native AutoCAD UNDO (Ctrl+Z) exactly once, then retry.");
            }

            doc.Editor.Command("_.QSAVE");
            var receipt = ReadReceipt();
            receipt.Status = "UNDO_AND_SAVE_PASS_CLOSE_REOPEN_PENDING";
            receipt.UndoStatus = "PASS";
            receipt.SaveStatus = "PASS";
            receipt.FinalBeforeClose = current;
            receipt.CloseReopenStatus = "PENDING_USER_CLOSE_REOPEN";
            WriteReceipt(receipt);
            AcApp.ShowAlertDialog(
                "Native AutoCAD edit: PASS\nNative UNDO: PASS\nQSAVE: PASS\n\nClose this drawing, reopen the same DWG, then run NEXTAIVERIFYREOPEN.");
        }
        catch (System.Exception ex)
        {
            AcApp.ShowAlertDialog("AutoCAD Undo verification failed.\n" + ex.Message);
        }
    }

    [CommandMethod("NEXTAIVERIFYREOPEN", CommandFlags.Modal)]
    public void VerifyCloseReopen()
    {
        Document? doc = AcApp.DocumentManager.MdiActiveDocument;
        if (doc is null || !File.Exists(ReceiptPath))
        {
            AcApp.ShowAlertDialog("The AutoCAD edit/undo receipt is missing. Complete NEXTAIEDITUNDO and NEXTAIVERIFYUNDO first.");
            return;
        }

        try
        {
            var receipt = ReadReceipt();
            if (receipt.Status != "UNDO_AND_SAVE_PASS_CLOSE_REOPEN_PENDING" ||
                receipt.UndoStatus != "PASS" || receipt.SaveStatus != "PASS")
                throw new InvalidOperationException(
                    "The saved receipt does not prove a completed native Undo and QSAVE. Run NEXTAIVERIFYUNDO before closing the drawing.");
            if (!string.Equals(Path.GetFullPath(doc.Name), Path.GetFullPath(receipt.DrawingPath),
                    StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("Reopened DWG path does not match the acceptance drawing.");

            var handle = new Handle(Convert.ToInt64(receipt.EntityHandle, 16));
            ObjectId id = doc.Database.GetObjectId(false, handle, 0);
            if (id.IsNull || id.IsErased)
                throw new InvalidOperationException("The edited entity handle was not found after reopening.");

            ExtentsSnapshot reopened;
            using (var tx = doc.Database.TransactionManager.StartTransaction())
            {
                var entity = (Entity)tx.GetObject(id, OpenMode.ForRead);
                reopened = ExtentsSnapshot.From(entity.GeometricExtents);
                tx.Commit();
            }
            if (!ExtentsSnapshot.Equal(reopened, receipt.Baseline))
                throw new InvalidOperationException("The reopened DWG did not preserve the post-UNDO geometry.");

            receipt.Status = "PASS";
            receipt.CloseReopenStatus = "PASS";
            receipt.ReopenedExtents = reopened;
            receipt.CompletedUtc = DateTimeOffset.UtcNow;
            WriteReceipt(receipt);
            AcApp.ShowAlertDialog("AutoCAD native edit/undo/save/close/reopen acceptance: PASS\nReceipt: " + ReceiptPath);
        }
        catch (System.Exception ex)
        {
            AcApp.ShowAlertDialog("AutoCAD close/reopen verification failed.\n" + ex.Message);
        }
    }

    private static string ReceiptPath => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "NextAI", "acceptance", "nextai-autocad-edit-undo-acceptance.json");

    private static EditUndoReceipt ReadReceipt() =>
        JsonSerializer.Deserialize<EditUndoReceipt>(File.ReadAllText(ReceiptPath))
        ?? throw new InvalidDataException("Invalid AutoCAD edit/undo receipt.");

    private static void WriteReceipt(EditUndoReceipt receipt) =>
        File.WriteAllText(ReceiptPath,
            JsonSerializer.Serialize(receipt, new JsonSerializerOptions { WriteIndented = true }));

    public sealed class EditUndoReceipt
    {
        [JsonPropertyName("status")]
        public string Status { get; set; } = "FAIL";
        [JsonPropertyName("host")]
        public string Host { get; set; } = "autocad";
        [JsonPropertyName("host_version")]
        public string HostVersion { get; set; } = "";
        [JsonPropertyName("drawing_path")]
        public string DrawingPath { get; set; } = "";
        [JsonPropertyName("entity_handle")]
        public string EntityHandle { get; set; } = "";
        [JsonPropertyName("entity_type")]
        public string EntityType { get; set; } = "";
        [JsonPropertyName("layer")]
        public string Layer { get; set; } = "";
        [JsonPropertyName("baseline")]
        public ExtentsSnapshot Baseline { get; set; } = new();
        [JsonPropertyName("edited")]
        public ExtentsSnapshot Edited { get; set; } = new();
        [JsonPropertyName("final_before_close")]
        public ExtentsSnapshot? FinalBeforeClose { get; set; }
        [JsonPropertyName("reopened_extents")]
        public ExtentsSnapshot? ReopenedExtents { get; set; }
        [JsonPropertyName("edit_status")]
        public string EditStatus { get; set; } = "PENDING";
        [JsonPropertyName("undo_status")]
        public string UndoStatus { get; set; } = "PENDING";
        [JsonPropertyName("save_status")]
        public string SaveStatus { get; set; } = "PENDING";
        [JsonPropertyName("close_reopen_status")]
        public string CloseReopenStatus { get; set; } = "PENDING";
        [JsonPropertyName("completed_utc")]
        public DateTimeOffset? CompletedUtc { get; set; }
    }

    public sealed class ExtentsSnapshot
    {
        [JsonPropertyName("min_x")]
        public double MinX { get; set; }
        [JsonPropertyName("min_y")]
        public double MinY { get; set; }
        [JsonPropertyName("min_z")]
        public double MinZ { get; set; }
        [JsonPropertyName("max_x")]
        public double MaxX { get; set; }
        [JsonPropertyName("max_y")]
        public double MaxY { get; set; }
        [JsonPropertyName("max_z")]
        public double MaxZ { get; set; }

        public static ExtentsSnapshot From(Extents3d value) => new()
        {
            MinX = value.MinPoint.X, MinY = value.MinPoint.Y, MinZ = value.MinPoint.Z,
            MaxX = value.MaxPoint.X, MaxY = value.MaxPoint.Y, MaxZ = value.MaxPoint.Z
        };

        public static bool Equal(ExtentsSnapshot? a, ExtentsSnapshot? b, double tolerance = 1e-6) =>
            a is not null && b is not null &&
            Math.Abs(a.MinX - b.MinX) <= tolerance && Math.Abs(a.MinY - b.MinY) <= tolerance &&
            Math.Abs(a.MinZ - b.MinZ) <= tolerance && Math.Abs(a.MaxX - b.MaxX) <= tolerance &&
            Math.Abs(a.MaxY - b.MaxY) <= tolerance && Math.Abs(a.MaxZ - b.MaxZ) <= tolerance;
    }
}