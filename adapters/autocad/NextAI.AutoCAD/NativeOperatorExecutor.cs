using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using NextAI.DotNetWorkspace;

namespace NextAI.AutoCAD;

/// <summary>
/// Executes a deliberately small, typed set of native DWG operations.
/// The model cannot supply code or command-line text. All references are
/// resolved against the active drawing and all writes share one transaction.
/// </summary>
internal static class NativeOperatorExecutor
{
    internal static IReadOnlyDictionary<string, object> Execute(Document document, string planJson)
    {
        using JsonDocument plan = JsonDocument.Parse(planJson);
        JsonElement root = plan.RootElement;
        if (root.GetProperty("schema_version").GetString() != "nextai-native-operator-plan/1.0")
            throw new InvalidOperationException("Unsupported NextAI native operator-plan version.");
        if (root.GetProperty("host_id").GetString() != "autocad")
            throw new InvalidOperationException("The approved plan is not addressed to AutoCAD.");
        if (root.GetProperty("application_version").GetString() != HostInfo.Version())
            throw new InvalidOperationException("AutoCAD has changed version since the plan was prepared.");
        string currentDocumentId = document.Database.FingerprintGuid.ToString("D");
        if (!string.Equals(root.GetProperty("document_id").GetString(), currentDocumentId, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("The active DWG is not the document that NextAI observed when it prepared this plan.");

        if (!AutoCADWorkspaceObserver.PublishCurrentNow(document))
            throw new InvalidOperationException("NextAI could not refresh the active DWG immediately before execution.");
        string? latestWorkspaceJson = LiveWorkspaceClient.ReadWorkspaceJsonAsync("autocad", HostInfo.Version()).GetAwaiter().GetResult();
        if (string.IsNullOrWhiteSpace(latestWorkspaceJson))
            throw new InvalidOperationException("The latest AutoCAD workspace snapshot is unavailable. No operations were executed.");
        using JsonDocument latestWorkspace = JsonDocument.Parse(latestWorkspaceJson);
        JsonElement latest = latestWorkspace.RootElement;
        if (latest.GetProperty("host_id").GetString() != "autocad" ||
            latest.GetProperty("observation_is_live").ValueKind != JsonValueKind.True ||
            latest.GetProperty("application_version").GetString() != HostInfo.Version() ||
            latest.GetProperty("document").GetProperty("id").GetString() != currentDocumentId)
            throw new InvalidOperationException("The current AutoCAD workspace identity no longer matches the approved plan.");
        int approvedSequence = root.GetProperty("workspace_sequence").GetInt32();
        int currentSequence = latest.GetProperty("sequence").GetInt32();
        string approvedRevision = root.GetProperty("revision_hash").GetString() ?? "";
        string currentRevision = latest.GetProperty("revision_hash").GetString() ?? "";
        if (approvedSequence != currentSequence || string.IsNullOrWhiteSpace(approvedRevision) ||
            !string.Equals(approvedRevision, currentRevision, StringComparison.Ordinal))
            throw new InvalidOperationException("The DWG changed after approval. NextAI refreshed the drawing; review a new plan before editing.");
        string approvedModelRevision = root.GetProperty("model_revision_hash").GetString() ?? "";
        string currentModelRevision = latest.GetProperty("model_revision_hash").GetString() ?? "";
        if (string.IsNullOrWhiteSpace(approvedModelRevision) ||
            !string.Equals(approvedModelRevision, currentModelRevision, StringComparison.Ordinal))
            throw new InvalidOperationException("The AutoCAD model geometry changed after approval. Review a fresh operation plan before editing.");

        JsonElement actions = root.GetProperty("actions");
        if (actions.ValueKind != JsonValueKind.Array || actions.GetArrayLength() is < 1 or > 40)
            throw new InvalidOperationException("The approved plan must contain between one and forty native actions.");

        JsonElement firstAction = actions[0];
        string firstTool = firstAction.GetProperty("tool").GetString() ?? "";

        if (firstTool == "autocad.create_3d_wall_shell")
        {
            if (actions.GetArrayLength() != 1)
                throw new InvalidOperationException("3D building shell construction is one atomic native operation.");
            JsonElement shellArguments = firstAction.GetProperty("arguments");
            if (shellArguments.ValueKind != JsonValueKind.Object ||
                !shellArguments.TryGetProperty("floor_plan", out JsonElement shellFloorPlan) ||
                shellFloorPlan.ValueKind != JsonValueKind.Object)
                throw new InvalidOperationException("autocad.create_3d_wall_shell requires a floor_plan object in millimetres.");
            double baseElevation = shellArguments.TryGetProperty("base_elevation_mm", out JsonElement baseNode)
                ? baseNode.GetDouble() : 0;
            double slabThickness = shellArguments.TryGetProperty("slab_thickness_mm", out JsonElement slabNode)
                ? slabNode.GetDouble() : 150;
            FloorPlanBuilder.FloorPlanSpec shellSpec = FloorPlanBuilder.FromContractJson(shellFloorPlan.GetRawText());
            IReadOnlyDictionary<string, object> shellReceipt = FloorPlanBuilder.Build3DWallShell(
                document, shellSpec, userApproved: true, baseElevation, slabThickness);
            var shellOperationReceipt = new Dictionary<string, object>
            {
                ["status"] = "executed",
                ["host_id"] = "autocad",
                ["document_id"] = currentDocumentId,
                ["goal"] = root.GetProperty("goal").GetString() ?? "Create native 3D architectural wall shell.",
                ["executed_tools"] = new[] { firstTool },
                ["created_handles"] = shellReceipt["created_object_ids"],
                ["modified_or_erased_handles"] = Array.Empty<string>(),
                ["view_changes"] = shellReceipt.TryGetValue("view_changes", out object? viewChanges) && viewChanges is not null
                    ? viewChanges : new[] { "isometric_fit" },
                ["transaction"] = "committed",
                ["save_reopen"] = "not_performed",
                ["model_revision_hash_before_execution"] = approvedModelRevision,
                ["native_3d_shell_receipt"] = shellReceipt
            };
            string? afterShellWorkspace = LiveWorkspaceClient.ReadWorkspaceJsonAsync("autocad", HostInfo.Version())
                .GetAwaiter().GetResult();
            if (!string.IsNullOrWhiteSpace(afterShellWorkspace))
            {
                string? traceId = NativeOperatorTraceRecorder.TryRecordSuccessfulExecution(
                    "autocad", HostInfo.Version(), currentDocumentId, planJson,
                    latestWorkspaceJson, shellOperationReceipt, afterShellWorkspace);
                if (!string.IsNullOrWhiteSpace(traceId))
                    shellOperationReceipt["training_trace_capture_id"] = traceId;
                else
                    shellOperationReceipt["training_trace_capture_status"] = "not_captured_post_action_observation_or_validation_unavailable";
            }
            else
            {
                NativeOperatorTraceRecorder.DiscardPendingOneShotCapture("autocad");
                shellOperationReceipt["training_trace_capture_status"] = "not_captured_post_action_workspace_unavailable";
            }
            return shellOperationReceipt;
        }

        if (firstTool == "autocad.create_dimensioned_floor_plan")
        {
            if (actions.GetArrayLength() != 1)
                throw new InvalidOperationException("A dimensioned architectural floor plan is one atomic native operation; do not mix it with primitive actions.");
            JsonElement floorPlanArguments = firstAction.GetProperty("arguments");
            if (floorPlanArguments.ValueKind != JsonValueKind.Object ||
                !floorPlanArguments.TryGetProperty("floor_plan", out JsonElement floorPlan) ||
                floorPlan.ValueKind != JsonValueKind.Object)
                throw new InvalidOperationException("autocad.create_dimensioned_floor_plan requires a validated floor_plan object in millimetres.");

            var floorPlanSpec = FloorPlanBuilder.FromContractJson(floorPlan.GetRawText());
            IReadOnlyDictionary<string, object> floorPlanReceipt =
                FloorPlanBuilder.Build(document, floorPlanSpec, userApproved: true);
            object createdIds = floorPlanReceipt.TryGetValue("created_object_ids", out object? ids) && ids is not null
                ? ids : Array.Empty<string>();
            var architecturalReceipt = new Dictionary<string, object>
            {
                ["status"] = "executed",
                ["host_id"] = "autocad",
                ["document_id"] = currentDocumentId,
                ["goal"] = root.GetProperty("goal").GetString() ?? "Create a dimensioned architectural floor plan.",
                ["executed_tools"] = new[] { firstTool },
                ["created_handles"] = createdIds,
                ["modified_or_erased_handles"] = Array.Empty<string>(),
                ["view_changes"] = Array.Empty<string>(),
                ["transaction"] = "committed",
                ["save_reopen"] = "not_performed",
                ["model_revision_hash_before_execution"] = approvedModelRevision,
                ["native_floor_plan_receipt"] = floorPlanReceipt
            };
            string? afterFloorPlanWorkspace = LiveWorkspaceClient.ReadWorkspaceJsonAsync("autocad", HostInfo.Version())
                .GetAwaiter().GetResult();
            if (!string.IsNullOrWhiteSpace(afterFloorPlanWorkspace))
            {
                string? traceId = NativeOperatorTraceRecorder.TryRecordSuccessfulExecution(
                    "autocad", HostInfo.Version(), currentDocumentId, planJson,
                    latestWorkspaceJson, architecturalReceipt, afterFloorPlanWorkspace);
                if (!string.IsNullOrWhiteSpace(traceId))
                    architecturalReceipt["training_trace_capture_id"] = traceId;
                else
                    architecturalReceipt["training_trace_capture_status"] = "not_captured_post_action_observation_or_validation_unavailable";
            }
            else
            {
                NativeOperatorTraceRecorder.DiscardPendingOneShotCapture("autocad");
                architecturalReceipt["training_trace_capture_status"] = "not_captured_post_action_workspace_unavailable";
            }
            return architecturalReceipt;
        }

        if (actions.EnumerateArray().Any(action =>
            string.Equals(action.GetProperty("tool").GetString(), "autocad.create_dimensioned_floor_plan", StringComparison.Ordinal)))
            throw new InvalidOperationException("A dimensioned architectural floor plan must be the only action in its approved operation plan.");

        var createdHandles = new List<string>();
        var changedHandles = new List<string>();
        var changedViews = new List<string>();
        var executedTools = new List<string>();
        using (document.LockDocument())
        using (Transaction transaction = document.Database.TransactionManager.StartTransaction())
        {
            Database database = document.Database;
            BlockTable blockTable = (BlockTable)transaction.GetObject(database.BlockTableId, OpenMode.ForRead);
            BlockTableRecord modelSpace = (BlockTableRecord)transaction.GetObject(
                blockTable[BlockTableRecord.ModelSpace], OpenMode.ForWrite);

            foreach (JsonElement action in actions.EnumerateArray())
            {
                string tool = action.GetProperty("tool").GetString() ?? "";
                JsonElement args = action.GetProperty("arguments");
                if (args.ValueKind != JsonValueKind.Object)
                    throw new InvalidOperationException("The AutoCAD action arguments are not an object.");
                executedTools.Add(tool);
                switch (tool)
                {
                    case "autocad.create_arc":
                    {
                        Point3d center = Point(args.GetProperty("center"));
                        double radius = args.GetProperty("radius").GetDouble();
                        double startAngle = args.GetProperty("start_angle_rad").GetDouble();
                        double endAngle = args.GetProperty("end_angle_rad").GetDouble();
                        if (double.IsNaN(radius) || double.IsInfinity(radius) || radius < 1e-3 || radius > 1_000_000 ||
                            double.IsNaN(startAngle) || double.IsInfinity(startAngle) ||
                            double.IsNaN(endAngle) || double.IsInfinity(endAngle) ||
                            Math.Abs(endAngle - startAngle) <= 1e-8 ||
                            Math.Abs(endAngle - startAngle) > (2.0 * Math.PI + 1e-8))
                            throw new InvalidOperationException("An AutoCAD arc requires a finite positive radius and distinct finite start/end angles no more than one revolution apart.");
                        var arc = new Arc(center, Vector3d.ZAxis, radius, startAngle, endAngle)
                        {
                            LayerId = EnsureLayer(database, transaction, args.GetProperty("layer").GetString()!)
                        };
                        Append(modelSpace, transaction, arc, createdHandles);
                        break;
                    }
                    case "autocad.create_aligned_dimension":
                    {
                        Point3d start = Point(args.GetProperty("start"));
                        Point3d end = Point(args.GetProperty("end"));
                        Point3d dimensionLinePoint = Point(args.GetProperty("dimension_line_point"));
                        if (start.DistanceTo(end) <= 1e-8)
                            throw new InvalidOperationException("An aligned dimension requires two distinct measured points.");
                        var dimension = new AlignedDimension(
                            start, end, dimensionLinePoint, "", database.Dimstyle)
                        {
                            LayerId = EnsureLayer(database, transaction, args.GetProperty("layer").GetString()!)
                        };
                        Append(modelSpace, transaction, dimension, createdHandles);
                        break;
                    }
                    case "autocad.create_line":
                    {
                        Point3d start = Point(args.GetProperty("start"));
                        Point3d end = Point(args.GetProperty("end"));
                        if (start.DistanceTo(end) <= 1e-8)
                            throw new InvalidOperationException("A line must have distinct start and end points.");
                        var line = new Line(start, end) { LayerId = EnsureLayer(database, transaction, args.GetProperty("layer").GetString()!) };
                        Append(modelSpace, transaction, line, createdHandles);
                        break;
                    }
                    case "autocad.create_polyline":
                    {
                        JsonElement points = args.GetProperty("points");
                        var coordinates = points.EnumerateArray().Select(Point).ToArray();
                        double elevation = coordinates[0].Z;
                        if (coordinates.Any(point => Math.Abs(point.Z - elevation) > 1e-6))
                            throw new InvalidOperationException("This first AutoCAD polyline operation accepts planar WCS vertices only; use create_line for non-planar geometry.");
                        var polyline = new Polyline();
                        polyline.Elevation = elevation;
                        for (int index = 0; index < coordinates.Length; index++)
                            polyline.AddVertexAt(index, new Point2d(coordinates[index].X, coordinates[index].Y), 0, 0, 0);
                        polyline.Closed = args.GetProperty("closed").GetBoolean();
                        polyline.LayerId = EnsureLayer(database, transaction, args.GetProperty("layer").GetString()!);
                        Append(modelSpace, transaction, polyline, createdHandles);
                        break;
                    }
                    case "autocad.create_circle":
                    {
                        Point3d center = Point(args.GetProperty("center"));
                        double radius = args.GetProperty("radius").GetDouble();
                        var circle = new Circle(center, Vector3d.ZAxis, radius)
                        {
                            LayerId = EnsureLayer(database, transaction, args.GetProperty("layer").GetString()!)
                        };
                        Append(modelSpace, transaction, circle, createdHandles);
                        break;
                    }
                    case "autocad.create_box_solid":
                    {
                        Point3d origin = Point(args.GetProperty("origin"));
                        double lengthX = args.GetProperty("length_x").GetDouble();
                        double lengthY = args.GetProperty("length_y").GetDouble();
                        double height = args.GetProperty("height").GetDouble();
                        if (new[] { lengthX, lengthY, height }.Any(value =>
                            double.IsNaN(value) || double.IsInfinity(value) || value < 1e-3 || value > 1_000_000))
                            throw new InvalidOperationException("A 3D box solid needs finite positive dimensions within 1,000,000 drawing units.");
                        var solid = new Solid3d();
                        solid.CreateBox(lengthX, lengthY, height);
                        solid.TransformBy(Matrix3d.Displacement(
                            new Vector3d(origin.X, origin.Y, origin.Z)));
                        solid.LayerId = EnsureLayer(database, transaction, args.GetProperty("layer").GetString()!);
                        Append(modelSpace, transaction, solid, createdHandles);
                        break;
                    }
                    case "autocad.create_sphere":
                    {
                        Point3d center = Point(args.GetProperty("center"));
                        double radius = args.GetProperty("radius").GetDouble();
                        if (double.IsNaN(radius) || double.IsInfinity(radius) || radius < 0.001 || radius > 1_000_000)
                            throw new InvalidOperationException("A sphere radius must be finite and between 0.001 and 1,000,000 drawing units.");
                        var solid = new Solid3d();
                        solid.CreateSphere(radius);
                        solid.TransformBy(Matrix3d.Displacement(new Vector3d(center.X, center.Y, center.Z)));
                        solid.LayerId = EnsureLayer(database, transaction, args.GetProperty("layer").GetString()!);
                        Append(modelSpace, transaction, solid, createdHandles);
                        break;
                    }
                    case "autocad.create_torus":
                    {
                        Point3d center = Point(args.GetProperty("center"));
                        double majorRadius = args.GetProperty("major_radius").GetDouble();
                        double minorRadius = args.GetProperty("minor_radius").GetDouble();
                        if (new[] { majorRadius, minorRadius }.Any(value =>
                            double.IsNaN(value) || double.IsInfinity(value) || value < 0.001 || value > 1_000_000) ||
                            minorRadius >= majorRadius)
                            throw new InvalidOperationException("A torus requires finite positive radii with minor_radius smaller than major_radius.");
                        var solid = new Solid3d();
                        solid.CreateTorus(majorRadius, minorRadius);
                        solid.TransformBy(Matrix3d.Displacement(new Vector3d(center.X, center.Y, center.Z)));
                        solid.LayerId = EnsureLayer(database, transaction, args.GetProperty("layer").GetString()!);
                        Append(modelSpace, transaction, solid, createdHandles);
                        break;
                    }
                    case "autocad.create_wedge":
                    {
                        Point3d origin = Point(args.GetProperty("origin"));
                        double lengthX = args.GetProperty("length_x").GetDouble();
                        double lengthY = args.GetProperty("length_y").GetDouble();
                        double height = args.GetProperty("height").GetDouble();
                        if (new[] { lengthX, lengthY, height }.Any(value =>
                            double.IsNaN(value) || double.IsInfinity(value) || value < 0.001 || value > 1_000_000))
                            throw new InvalidOperationException("A wedge requires finite positive dimensions within 1,000,000 drawing units.");
                        var solid = new Solid3d();
                        solid.CreateWedge(lengthX, lengthY, height);
                        solid.TransformBy(Matrix3d.Displacement(new Vector3d(origin.X, origin.Y, origin.Z)));
                        solid.LayerId = EnsureLayer(database, transaction, args.GetProperty("layer").GetString()!);
                        Append(modelSpace, transaction, solid, createdHandles);
                        break;
                    }
                    case "autocad.create_text":
                    {
                        var text = new DBText
                        {
                            TextString = args.GetProperty("text").GetString()!,
                            Position = Point(args.GetProperty("position")),
                            Height = args.GetProperty("height").GetDouble(),
                            LayerId = EnsureLayer(database, transaction, args.GetProperty("layer").GetString()!)
                        };
                        if (string.IsNullOrWhiteSpace(text.TextString) || text.TextString.Length > 1000)
                            throw new InvalidOperationException("Text labels must contain between one and 1000 characters.");
                        Append(modelSpace, transaction, text, createdHandles);
                        break;
                    }
                    case "autocad.move_entity":
                    {
                        Entity entity = ResolveEntity(database, transaction, args.GetProperty("handle").GetString()!);
                        Point3d displacement = Point(args.GetProperty("displacement"));
                        entity.TransformBy(Matrix3d.Displacement(new Vector3d(displacement.X, displacement.Y, displacement.Z)));
                        changedHandles.Add(entity.Handle.ToString());
                        break;
                    }
                    case "autocad.copy_entity":
                    {
                        Entity source = ResolveEntity(database, transaction, args.GetProperty("handle").GetString()!);
                        Point3d displacement = Point(args.GetProperty("displacement"));
                        if (source.Clone() is not Entity copy)
                            throw new InvalidOperationException("The selected AutoCAD entity cannot be copied.");
                        copy.TransformBy(Matrix3d.Displacement(new Vector3d(displacement.X, displacement.Y, displacement.Z)));
                        Append(modelSpace, transaction, copy, createdHandles);
                        break;
                    }
                    case "autocad.rotate_entity":
                    {
                        Entity entity = ResolveEntity(database, transaction, args.GetProperty("handle").GetString()!);
                        double angle = args.GetProperty("angle_degrees").GetDouble();
                        Point3d pivot = Point(args.GetProperty("pivot"));
                        if ((double.IsNaN(angle) || double.IsInfinity(angle)) || Math.Abs(angle) > 360000)
                            throw new InvalidOperationException("The AutoCAD rotation angle is outside the supported range.");
                        entity.TransformBy(Matrix3d.Rotation(angle * Math.PI / 180.0, Vector3d.ZAxis, pivot));
                        changedHandles.Add(entity.Handle.ToString());
                        break;
                    }
                    case "autocad.insert_block_reference":
                    {
                        string name = args.GetProperty("block_name").GetString() ?? "";
                        if (!blockTable.Has(name))
                            throw new InvalidOperationException("The requested block definition is not present in the active DWG: " + name);
                        ObjectId definitionId = blockTable[name];
                        BlockTableRecord definition = (BlockTableRecord)transaction.GetObject(definitionId, OpenMode.ForRead);
                        if (definition.IsLayout || definition.IsAnonymous ||
                            definition.IsFromExternalReference || definition.IsFromOverlayReference)
                            throw new InvalidOperationException("Only an existing, named local block definition can be inserted.");
                        Point3d position = Point(args.GetProperty("position"));
                        JsonElement scaleNode = args.GetProperty("scale");
                        if (scaleNode.ValueKind != JsonValueKind.Array || scaleNode.GetArrayLength() != 3)
                            throw new InvalidOperationException("Block scale must contain three positive factors.");
                        double[] scale = scaleNode.EnumerateArray().Select(value => value.GetDouble()).ToArray();
                        if (scale.Any(value => (double.IsNaN(value) || double.IsInfinity(value)) || value <= 0 || value > 100000))
                            throw new InvalidOperationException("Block scale factors must be finite, positive and bounded.");
                        double rotation = args.GetProperty("rotation_degrees").GetDouble();
                        if ((double.IsNaN(rotation) || double.IsInfinity(rotation)) || Math.Abs(rotation) > 360000)
                            throw new InvalidOperationException("The block rotation angle is outside the supported range.");
                        var reference = new BlockReference(position, definitionId)
                        {
                            ScaleFactors = new Scale3d(scale[0], scale[1], scale[2]),
                            Rotation = rotation * Math.PI / 180.0,
                            LayerId = EnsureLayer(database, transaction, args.GetProperty("layer").GetString()!)
                        };
                        Append(modelSpace, transaction, reference, createdHandles);
                        break;
                    }
                    case "autocad.erase_entity":
                    {
                        Entity entity = ResolveEntity(database, transaction, args.GetProperty("handle").GetString()!);
                        string handle = entity.Handle.ToString();
                        entity.Erase();
                        changedHandles.Add(handle);
                        break;
                    }
                    case "autocad.set_entity_layer":
                    {
                        Entity entity = ResolveEntity(database, transaction, args.GetProperty("handle").GetString()!);
                        entity.LayerId = EnsureLayer(database, transaction, args.GetProperty("layer").GetString()!);
                        changedHandles.Add(entity.Handle.ToString());
                        break;
                    }
                    case "autocad.set_standard_view":
                    {
                        string viewName = args.GetProperty("view_name").GetString()?.Trim().ToLowerInvariant() ?? "";
                        Vector3d direction = viewName switch
                        {
                            "top" => Vector3d.ZAxis,
                            "bottom" => -Vector3d.ZAxis,
                            "front" => new Vector3d(0, -1, 0),
                            "back" => new Vector3d(0, 1, 0),
                            "left" => new Vector3d(-1, 0, 0),
                            "right" => new Vector3d(1, 0, 0),
                            "isometric" => new Vector3d(1, -1, 1).GetNormal(),
                            _ => throw new InvalidOperationException(
                                "AutoCAD standard view must be top, bottom, front, back, left, right or isometric.")
                        };
                        Point3d target = Point(args.GetProperty("target"));
                        double viewHeight = args.GetProperty("view_height").GetDouble();
                        if (double.IsNaN(viewHeight) || double.IsInfinity(viewHeight) ||
                            viewHeight < 0.001 || viewHeight > 1_000_000_000)
                            throw new InvalidOperationException("AutoCAD view_height must be finite and between 0.001 and 1,000,000,000 drawing units.");

                        using (ViewTableRecord view = document.Editor.GetCurrentView())
                        {
                            double aspectRatio = view.Height > 1e-9 ? view.Width / view.Height : 1.0;
                            if (double.IsNaN(aspectRatio) || double.IsInfinity(aspectRatio) ||
                                aspectRatio < 0.1 || aspectRatio > 10.0)
                                aspectRatio = 1.0;
                            view.Target = target;
                            view.ViewDirection = direction;
                            view.ViewTwist = 0.0;
                            view.PerspectiveEnabled = false;
                            view.Height = viewHeight;
                            view.Width = viewHeight * aspectRatio;
                            document.Editor.SetCurrentView(view);
                        }
                        changedViews.Add(viewName);
                        break;
                    }
                    default:
                        throw new InvalidOperationException("AutoCAD does not implement the requested typed action: " + tool);
                }
            }

            transaction.Commit();
        }

        // Re-observe the committed DWG so later turns see the changed native handles and geometry.
        try { AutoCADWorkspaceObserver.PublishCurrentNow(document); } catch { }
        var receipt = new Dictionary<string, object>
        {
            ["status"] = "executed",
            ["host_id"] = "autocad",
            ["document_id"] = currentDocumentId,
            ["goal"] = root.GetProperty("goal").GetString() ?? "",
            ["executed_tools"] = executedTools,
            ["created_handles"] = createdHandles,
            ["modified_or_erased_handles"] = changedHandles,
            ["view_changes"] = changedViews,
            ["transaction"] = "committed",
            ["save_reopen"] = "not_performed",
            ["model_revision_hash_before_execution"] = approvedModelRevision
        };
        try
        {
            string? afterWorkspaceJson = LiveWorkspaceClient.ReadWorkspaceJsonAsync("autocad", HostInfo.Version())
                .GetAwaiter().GetResult();
            if (!string.IsNullOrWhiteSpace(afterWorkspaceJson))
            {
                string? traceId = NativeOperatorTraceRecorder.TryRecordSuccessfulExecution(
                    "autocad", HostInfo.Version(), currentDocumentId, planJson,
                    latestWorkspaceJson, receipt, afterWorkspaceJson);
                if (!string.IsNullOrWhiteSpace(traceId))
                    receipt["training_trace_capture_id"] = traceId;
                else
                    receipt["training_trace_capture_status"] = "not_captured_post_action_observation_or_validation_unavailable";
            }
            else
            {
                NativeOperatorTraceRecorder.DiscardPendingOneShotCapture("autocad");
                receipt["training_trace_capture_status"] = "not_captured_post_action_workspace_unavailable";
            }
        }
        catch { /* Optional local training capture must never break AutoCAD. */ }
        return receipt;
    }

    private static void Append(BlockTableRecord modelSpace, Transaction transaction, Entity entity, List<string> handles)
    {
        modelSpace.AppendEntity(entity);
        transaction.AddNewlyCreatedDBObject(entity, true);
        handles.Add(entity.Handle.ToString());
    }

    private static Entity ResolveEntity(Database database, Transaction transaction, string handleText)
    {
        if (!long.TryParse(handleText, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out long handleValue))
            throw new InvalidOperationException("The supplied AutoCAD handle is not valid hexadecimal text.");
        ObjectId id = database.GetObjectId(false, new Handle(handleValue), 0);
        if (id.IsNull || id.IsErased)
            throw new InvalidOperationException("The observed AutoCAD entity no longer exists: " + handleText);
        return transaction.GetObject(id, OpenMode.ForWrite, false) as Entity
            ?? throw new InvalidOperationException("The observed AutoCAD handle no longer refers to an editable entity: " + handleText);
    }

    private static ObjectId EnsureLayer(Database database, Transaction transaction, string name)
    {
        if (string.IsNullOrWhiteSpace(name) || name.Length > 255 ||
            name.IndexOfAny(new[] { '<', '>', '/', '\\', '"', ':', ';', '?', '*', '|', '=', ',' }) >= 0)
            throw new InvalidOperationException("The requested AutoCAD layer name contains invalid characters.");
        LayerTable layers = (LayerTable)transaction.GetObject(database.LayerTableId, OpenMode.ForRead);
        if (layers.Has(name)) return layers[name];
        layers.UpgradeOpen();
        var record = new LayerTableRecord { Name = name };
        ObjectId id = layers.Add(record);
        transaction.AddNewlyCreatedDBObject(record, true);
        return id;
    }

    private static Point3d Point(JsonElement value)
    {
        if (value.ValueKind != JsonValueKind.Array || value.GetArrayLength() != 3)
            throw new InvalidOperationException("An AutoCAD point must contain exactly three WCS coordinates.");
        double[] coordinates = value.EnumerateArray().Select(item => item.GetDouble()).ToArray();
        if (coordinates.Any(item => (double.IsNaN(item) || double.IsInfinity(item)) || Math.Abs(item) > 1_000_000_000))
            throw new InvalidOperationException("An AutoCAD point contains a non-finite or unbounded coordinate.");
        return new Point3d(coordinates[0], coordinates[1], coordinates[2]);
    }
}
