using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.Colors;
using Color = Autodesk.AutoCAD.Colors.Color;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;

namespace NextAI.AutoCAD;

/// <summary>
/// Creates an editable 2D floor-plan drawing in the current DWG.
/// This is a CAD drawing deliverable, not semantic BIM Rooms.
/// All dimensions are millimetres in the current drawing coordinate space.
/// </summary>
public static class FloorPlanBuilder
{
    public sealed class FloorPlanSpec
    {
        public string BuildingName { get; set; } = "NextAI Residential Plan";
        public double WidthMm { get; set; }
        public double DepthMm { get; set; }
        public double WallHeightMm { get; set; } = 3000;
        public double WallThicknessMm { get; set; } = 200;
        public double TextHeightMm { get; set; } = 220;
        public List<RoomSpec> Rooms { get; set; } = new();
        public List<OpeningSpec> Openings { get; set; } = new();
        public double PlacementOffsetXmm { get; set; }
        public double PlacementOffsetYmm { get; set; }
        public double FloorPlateOriginXmm { get; set; }
        public double FloorPlateOriginYmm { get; set; }
        public string LevelId { get; set; } = "";
        public string LevelName { get; set; } = "";
    }

    public sealed class OpeningSpec
    {
        public string Id { get; set; } = "";
        public string Kind { get; set; } = "";
        public double WidthMm { get; set; }
        public double HeightMm { get; set; }
        public double SillHeightMm { get; set; }
        public string RoomId { get; set; } = "";
        public string? ConnectsTo { get; set; }
        public string Edge { get; set; } = "";
        public string Orientation { get; set; } = "";
        public bool IsExterior { get; set; }
        public double XMm { get; set; }
        public double YMm { get; set; }
    }

    public sealed class RoomSpec
    {
        public string Id { get; set; } = "";
        public string Name { get; set; } = "";
        public double XMm { get; set; }
        public double YMm { get; set; }
        public double WidthMm { get; set; }
        public double DepthMm { get; set; }
    }

    private sealed class Segment
    {
        public Point2d A { get; }
        public Point2d B { get; }
        public string Kind { get; }
        public Segment(Point2d a, Point2d b, string kind) { A = a; B = b; Kind = kind; }
    }

    public static FloorPlanSpec FromContractJson(string json)
    {
        using JsonDocument document = JsonDocument.Parse(json);
        JsonElement root = document.RootElement;
        if (root.TryGetProperty("levels", out JsonElement unsupportedLevels) &&
            unsupportedLevels.ValueKind == JsonValueKind.Array && unsupportedLevels.GetArrayLength() > 1)
            throw new InvalidOperationException("The AutoCAD floor-plan builder supports one level per operation; multi-storey native modelling is not implemented.");
        if (root.TryGetProperty("storeys", out JsonElement requestedStoreys) &&
            requestedStoreys.ValueKind == JsonValueKind.Number && requestedStoreys.TryGetInt32(out int storeyCount) && storeyCount > 1)
            throw new InvalidOperationException("The AutoCAD floor-plan builder rejected a multi-storey request before creating DWG entities.");
        if (root.GetProperty("schema_version").GetString() != "1.0.0" ||
            root.GetProperty("units").GetString() != "mm")
            throw new InvalidOperationException("Unsupported NextAI floor-plan contract or units.");
        JsonElement envelope = root.GetProperty("envelope");
        var spec = new FloorPlanSpec
        {
            BuildingName = root.TryGetProperty("building_name", out JsonElement name) ? name.GetString() ?? "NextAI Residential Plan" : "NextAI Residential Plan",
            WidthMm = envelope.GetProperty("width_mm").GetDouble(),
            DepthMm = envelope.GetProperty("depth_mm").GetDouble(),
            WallHeightMm = root.TryGetProperty("wall_height_mm", out JsonElement wallHeightNode) &&
                wallHeightNode.ValueKind == JsonValueKind.Number ? wallHeightNode.GetDouble() : 3000,
            WallThicknessMm = root.GetProperty("wall_thickness_mm").GetDouble(),
            TextHeightMm = 220
        };
        foreach (JsonElement room in root.GetProperty("rooms").EnumerateArray())
        {
            JsonElement rect = room.GetProperty("rect");
            spec.Rooms.Add(new RoomSpec
            {
                Id = room.GetProperty("id").GetString() ?? Guid.NewGuid().ToString("N"),
                Name = room.GetProperty("name").GetString() ?? "Room",
                XMm = rect.GetProperty("x_mm").GetDouble(),
                YMm = rect.GetProperty("y_mm").GetDouble(),
                WidthMm = rect.GetProperty("width_mm").GetDouble(),
                DepthMm = rect.GetProperty("depth_mm").GetDouble()
            });
        }
        if (root.TryGetProperty("openings", out JsonElement openings) &&
            openings.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement opening in openings.EnumerateArray())
            {
                string id = opening.GetProperty("id").GetString() ?? Guid.NewGuid().ToString("N");
                string kind = opening.GetProperty("kind").GetString() ?? "";
                string roomId = opening.GetProperty("room_id").GetString() ?? "";
                double openingWidth = opening.GetProperty("width_mm").GetDouble();
                double openingHeight = opening.TryGetProperty("height_mm", out JsonElement heightNode) &&
                    heightNode.ValueKind == JsonValueKind.Number ? heightNode.GetDouble() : 0;
                double openingSillHeight = opening.TryGetProperty("sill_height_mm", out JsonElement sillNode) &&
                    sillNode.ValueKind == JsonValueKind.Number ? sillNode.GetDouble() : 0;
                if (double.IsNaN(openingHeight) || double.IsInfinity(openingHeight) || openingHeight < 0 ||
                    double.IsNaN(openingSillHeight) || double.IsInfinity(openingSillHeight) || openingSillHeight < 0)
                    throw new ArgumentException($"Opening '{id}' has invalid height or sill dimensions.");
                string edge;
                string orientation;
                bool isExterior;
                string? connectsTo;
                double x;
                double y;

                if (opening.TryGetProperty("wall", out JsonElement wallNode))
                {
                    // Shared floorplan contract: offset is measured from the
                    // room's lower-left corner along its named wall.
                    edge = wallNode.GetString() ?? "";
                    orientation = edge is "east" or "west" ? "vertical" : "horizontal";
                    RoomSpec room = spec.Rooms.FirstOrDefault(item =>
                        string.Equals(item.Id, roomId, StringComparison.OrdinalIgnoreCase))
                        ?? throw new ArgumentException($"Opening '{id}' references an unknown room.");
                    double offset = opening.GetProperty("offset_mm").GetDouble();
                    if (edge is "north" or "south")
                    {
                        x = room.XMm + offset + openingWidth / 2.0;
                        y = edge == "north" ? room.YMm + room.DepthMm : room.YMm;
                    }
                    else if (edge is "east" or "west")
                    {
                        x = edge == "east" ? room.XMm + room.WidthMm : room.XMm;
                        y = room.YMm + offset + openingWidth / 2.0;
                    }
                    else
                    {
                        throw new ArgumentException($"Opening '{id}' has an invalid wall side.");
                    }

                    isExterior = edge switch
                    {
                        "south" => Math.Abs(y) <= 2.0,
                        "north" => Math.Abs(y - spec.DepthMm) <= 2.0,
                        "west" => Math.Abs(x) <= 2.0,
                        "east" => Math.Abs(x - spec.WidthMm) <= 2.0,
                        _ => false
                    };
                    connectsTo = isExterior ? null : FindConnectingRoom(
                        spec, room, edge, offset, openingWidth)?.Id;
                    if (!isExterior && string.IsNullOrWhiteSpace(connectsTo))
                        throw new ArgumentException(
                            $"Internal opening '{id}' is not on a shared wall with another room.");
                }
                else
                {
                    // Backward compatibility for the older explicit-centre format.
                    JsonElement position = opening.GetProperty("position");
                    edge = opening.GetProperty("edge").GetString() ?? "";
                    orientation = opening.GetProperty("orientation").GetString() ?? "";
                    isExterior = opening.TryGetProperty("is_exterior", out JsonElement exterior) &&
                        exterior.ValueKind == JsonValueKind.True;
                    connectsTo = opening.TryGetProperty("connects_to", out JsonElement connectsToNode) &&
                        connectsToNode.ValueKind == JsonValueKind.String ? connectsToNode.GetString() : null;
                    x = position.GetProperty("x_mm").GetDouble();
                    y = position.GetProperty("y_mm").GetDouble();
                }

                spec.Openings.Add(new OpeningSpec
                {
                    Id = id,
                    Kind = kind,
                    WidthMm = openingWidth,
                    HeightMm = openingHeight,
                    SillHeightMm = openingSillHeight,
                    RoomId = roomId,
                    ConnectsTo = connectsTo,
                    Edge = edge,
                    Orientation = orientation,
                    IsExterior = isExterior,
                    XMm = x,
                    YMm = y
                });
            }
        }
        return spec;
    }

    private static RoomSpec? FindConnectingRoom(
        FloorPlanSpec spec, RoomSpec source, string edge, double offsetMm, double widthMm)
    {
        const double tolerance = 2.0;
        bool horizontal = edge is "north" or "south";
        double start = horizontal ? source.XMm + offsetMm : source.YMm + offsetMm;
        double end = start + widthMm;
        double wallLine = edge switch
        {
            "north" => source.YMm + source.DepthMm,
            "south" => source.YMm,
            "east" => source.XMm + source.WidthMm,
            "west" => source.XMm,
            _ => double.NaN
        };

        foreach (RoomSpec other in spec.Rooms)
        {
            if (ReferenceEquals(source, other) ||
                string.Equals(source.Id, other.Id, StringComparison.OrdinalIgnoreCase))
                continue;

            bool sharesWall = edge switch
            {
                "north" => Math.Abs(other.YMm - wallLine) <= tolerance,
                "south" => Math.Abs(other.YMm + other.DepthMm - wallLine) <= tolerance,
                "east" => Math.Abs(other.XMm - wallLine) <= tolerance,
                "west" => Math.Abs(other.XMm + other.WidthMm - wallLine) <= tolerance,
                _ => false
            };
            if (!sharesWall) continue;

            double otherStart = horizontal ? other.XMm : other.YMm;
            double otherEnd = horizontal ? other.XMm + other.WidthMm : other.YMm + other.DepthMm;
            if (start >= otherStart - tolerance && end <= otherEnd + tolerance)
                return other;
        }
        return null;
    }

    public static IReadOnlyDictionary<string, object> Build(Document document, FloorPlanSpec spec, bool userApproved)
    {
        if (!userApproved)
            throw new InvalidOperationException("The floor-plan layout must be approved before creating DWG entities.");
        if (document == null)
            throw new ArgumentNullException(nameof(document));
        Validate(spec);

        Database db = document.Database;
        var created = new List<ObjectId>();
        using (document.LockDocument())
        using (Transaction tr = db.TransactionManager.StartTransaction())
        {
            try
            {
                ObjectId exteriorLayer = EnsureLayer(db, tr, "NEXTAI-WALL-EXTERIOR", 3);
                ObjectId partitionLayer = EnsureLayer(db, tr, "NEXTAI-WALL-PARTITION", 7);
                ObjectId textLayer = EnsureLayer(db, tr, "NEXTAI-ROOM-LABELS", 2);
                ObjectId dimensionLayer = EnsureLayer(db, tr, "NEXTAI-DIMENSIONS", 4);
                ObjectId doorLayer = EnsureLayer(db, tr, "NEXTAI-DOOR-SWINGS", 1);
                ObjectId windowLayer = EnsureLayer(db, tr, "NEXTAI-WINDOWS", 5);
                ObjectId openingDimensionLayer = EnsureLayer(db, tr, "NEXTAI-OPENING-DIMENSIONS", 4);
                ObjectId openingLabelLayer = EnsureLayer(db, tr, "NEXTAI-OPENING-LABELS", 6);

                BlockTable blockTable = (BlockTable)tr.GetObject(db.BlockTableId, OpenMode.ForRead);
                BlockTableRecord modelSpace = (BlockTableRecord)tr.GetObject(
                    blockTable[BlockTableRecord.ModelSpace], OpenMode.ForWrite);

                foreach (Segment segment in GetSegmentsWithOpenings(spec))
                {
                    double thickness = spec.WallThicknessMm;
                    Polyline wall = MakeWallStrip(segment.A, segment.B, thickness);
                    wall.LayerId = segment.Kind == "exterior" ? exteriorLayer : partitionLayer;
                    Append(modelSpace, tr, wall, created);
                }

                foreach (OpeningSpec opening in spec.Openings)
                    AddOpeningSymbol(db, modelSpace, tr, spec, opening, doorLayer, windowLayer,
                        openingDimensionLayer, openingLabelLayer, created);

                foreach (RoomSpec room in spec.Rooms)
                {
                    // Do not redraw closed room rectangles here; they would bridge across door/window gaps.

                    double cx = room.XMm + room.WidthMm / 2.0;
                    double cy = room.YMm + room.DepthMm / 2.0;
                    MText label = new()
                    {
                        Contents = $"{room.Name}\\P{room.WidthMm / 1000.0:0.00} m × {room.DepthMm / 1000.0:0.00} m",
                        Location = new Point3d(cx, cy, 0),
                        TextHeight = spec.TextHeightMm,
                        Attachment = AttachmentPoint.MiddleCenter,
                        LayerId = textLayer
                    };
                    Append(modelSpace, tr, label, created);

                    AddDimension(db, tr, modelSpace, created,
                        new Point3d(room.XMm, room.YMm, 0),
                        new Point3d(room.XMm + room.WidthMm, room.YMm, 0),
                        new Point3d(cx, room.YMm - 450, 0), dimensionLayer);
                    AddDimension(db, tr, modelSpace, created,
                        new Point3d(room.XMm + room.WidthMm, room.YMm, 0),
                        new Point3d(room.XMm + room.WidthMm, room.YMm + room.DepthMm, 0),
                        new Point3d(room.XMm + room.WidthMm + 450, cy, 0), dimensionLayer);
                }

                MText title = new()
                {
                    Contents = $"{spec.BuildingName}\\PUNITS: mm — proposed layout",
                    Location = new Point3d(0, spec.DepthMm + 1_000, 0),
                    TextHeight = spec.TextHeightMm * 1.25,
                    Attachment = AttachmentPoint.BottomLeft,
                    LayerId = textLayer
                };
                Append(modelSpace, tr, title, created);

                if (Math.Abs(spec.PlacementOffsetXmm) > 1e-9 || Math.Abs(spec.PlacementOffsetYmm) > 1e-9)
                {
                    if (!IsFinite(spec.PlacementOffsetXmm) || !IsFinite(spec.PlacementOffsetYmm))
                        throw new InvalidOperationException("The floor-plan placement offset must be finite.");
                    Matrix3d placement = Matrix3d.Displacement(
                        new Vector3d(spec.PlacementOffsetXmm, spec.PlacementOffsetYmm, 0));
                    foreach (ObjectId id in created)
                    {
                        Entity entity = (Entity)tr.GetObject(id, OpenMode.ForWrite);
                        entity.TransformBy(placement);
                    }
                }
                tr.Commit();
            }
            catch
            {
                tr.Abort();
                throw;
            }
        }

        return new Dictionary<string, object>
        {
            ["status"] = "succeeded",
            ["host"] = "autocad",
            ["document"] = document.Name,
            ["level_id"] = spec.LevelId,
            ["level_name"] = spec.LevelName,
            ["placement_offset_mm"] = new[] { spec.PlacementOffsetXmm, spec.PlacementOffsetYmm },
            ["created_object_count"] = created.Count,
            ["created_object_ids"] = created.Select(id => id.Handle.ToString()).ToArray(),
            ["room_count"] = spec.Rooms.Count,
            ["door_count"] = spec.Openings.Count(opening => opening.Kind == "door"),
            ["window_count"] = spec.Openings.Count(opening => opening.Kind == "window"),
            ["units"] = "mm",
            ["deliverable"] = "editable 2D DWG drafting plan with wall openings and plan symbols; not semantic BIM rooms",
            ["roof_status"] = "not_generated_by_2d_autocad_floor_plan_builder",
            ["elevation_status"] = "not_generated_by_autocad_floor_plan_builder",
            ["building_package_status"] = "architectural_2d_floor_plan_only",
            ["save_reopen"] = "not_performed",
            ["limitations"] = new[] { "No native 3D building/roof solid is generated by this 2D floor-plan operation.", "No whole-building front/rear/left/right elevation sheet is generated by this operation." }
        };
    }


    /// <summary>
    /// Creates an editable native AutoCAD 3D floor slab and wall solids.
    /// Door/window voids are subtracted from each wall using scheduled dimensions.
    /// This is a 3D shell only, not a complete building model.
    /// </summary>
    public static IReadOnlyDictionary<string, object> Build3DWallShell(
        Document document, FloorPlanSpec spec, bool userApproved,
        double baseElevationMm, double slabThicknessMm)
    {
        if (!userApproved)
            throw new InvalidOperationException("The 3D building shell must be approved before creating native solids.");
        if (document == null) throw new ArgumentNullException(nameof(document));
        Validate(spec);
        if (!IsFinite(baseElevationMm) || Math.Abs(baseElevationMm) > 100_000)
            throw new ArgumentOutOfRangeException(nameof(baseElevationMm), "Base elevation must be finite and within ±100,000 mm.");
        if (!IsFinite(slabThicknessMm) || slabThicknessMm < 75 || slabThicknessMm > 600)
            throw new ArgumentOutOfRangeException(nameof(slabThicknessMm), "Slab thickness must be between 75 and 600 mm.");
        if (spec.Openings.Any(opening => opening.HeightMm <= 0))
            throw new InvalidOperationException("3D wall-shell construction requires a positive height for every door and window opening.");

        Database db = document.Database;
        var created = new List<ObjectId>();
        int wallCount = 0;
        int doorVoidCount = 0;
        int windowVoidCount = 0;
        using (document.LockDocument())
        using (Transaction tr = db.TransactionManager.StartTransaction())
        {
            try
            {
                ObjectId slabLayer = EnsureLayer(db, tr, "NEXTAI-3D-SLABS", 8);
                ObjectId exteriorLayer = EnsureLayer(db, tr, "NEXTAI-3D-EXTERIOR-WALLS", 3);
                ObjectId partitionLayer = EnsureLayer(db, tr, "NEXTAI-3D-PARTITION-WALLS", 7);
                BlockTable blockTable = (BlockTable)tr.GetObject(db.BlockTableId, OpenMode.ForRead);
                BlockTableRecord modelSpace = (BlockTableRecord)tr.GetObject(
                    blockTable[BlockTableRecord.ModelSpace], OpenMode.ForWrite);

                Solid3d slab = new();
                slab.SetDatabaseDefaults(db);
                slab.CreateBox(spec.WidthMm, spec.DepthMm, slabThicknessMm);
                slab.TransformBy(Matrix3d.Displacement(new Vector3d(
                    spec.WidthMm / 2.0, spec.DepthMm / 2.0,
                    baseElevationMm - slabThicknessMm / 2.0)));
                slab.LayerId = slabLayer;
                Append(modelSpace, tr, slab, created);

                foreach (Segment segment in GetSegments(spec))
                {
                    double dx = segment.B.X - segment.A.X;
                    double dy = segment.B.Y - segment.A.Y;
                    double length = Math.Sqrt(dx * dx + dy * dy);
                    if (length <= 1)
                        throw new InvalidOperationException("A wall segment is too short to create a native 3D solid.");
                    double angle = Math.Atan2(dy, dx);
                    double centerX = (segment.A.X + segment.B.X) / 2.0;
                    double centerY = (segment.A.Y + segment.B.Y) / 2.0;

                    Solid3d wall = new();
                    wall.SetDatabaseDefaults(db);
                    wall.CreateBox(length, spec.WallThicknessMm, spec.WallHeightMm);
                    wall.TransformBy(Matrix3d.Rotation(angle, Vector3d.ZAxis, Point3d.Origin));
                    wall.TransformBy(Matrix3d.Displacement(new Vector3d(
                        centerX, centerY, baseElevationMm + spec.WallHeightMm / 2.0)));

                    foreach (OpeningSpec opening in spec.Openings)
                    {
                        bool horizontal = Math.Abs(dy) <= 0.001;
                        bool vertical = Math.Abs(dx) <= 0.001;
                        if ((!horizontal && !vertical) ||
                            opening.Orientation != (horizontal ? "horizontal" : "vertical"))
                            continue;
                        double fixedCoordinate = horizontal ? segment.A.Y : segment.A.X;
                        double openingFixed = horizontal ? opening.YMm : opening.XMm;
                        if (Math.Abs(openingFixed - fixedCoordinate) > Math.Max(2, spec.WallThicknessMm / 2.0 + 2))
                            continue;

                        double segmentStart = horizontal
                            ? Math.Min(segment.A.X, segment.B.X)
                            : Math.Min(segment.A.Y, segment.B.Y);
                        double segmentEnd = horizontal
                            ? Math.Max(segment.A.X, segment.B.X)
                            : Math.Max(segment.A.Y, segment.B.Y);
                        double openingCenter = horizontal ? opening.XMm : opening.YMm;
                        double cutStart = Math.Max(segmentStart, openingCenter - opening.WidthMm / 2.0);
                        double cutEnd = Math.Min(segmentEnd, openingCenter + opening.WidthMm / 2.0);
                        double cutWidth = cutEnd - cutStart;
                        if (cutWidth <= 1) continue;

                        Solid3d cutter = new();
                        cutter.SetDatabaseDefaults(db);
                        cutter.CreateBox(cutWidth + 2, spec.WallThicknessMm + 100, opening.HeightMm);
                        double cutCenter = (cutStart + cutEnd) / 2.0;
                        double cutX = horizontal ? cutCenter : opening.XMm;
                        double cutY = horizontal ? opening.YMm : cutCenter;
                        cutter.TransformBy(Matrix3d.Rotation(angle, Vector3d.ZAxis, Point3d.Origin));
                        cutter.TransformBy(Matrix3d.Displacement(new Vector3d(
                            cutX, cutY,
                            baseElevationMm + opening.SillHeightMm + opening.HeightMm / 2.0)));
                        try
                        {
                            wall.BooleanOperation(BooleanOperationType.BoolSubtract, cutter);
                        }
                        finally
                        {
                            cutter.Dispose();
                        }
                        if (opening.Kind == "door") doorVoidCount++;
                        else windowVoidCount++;
                    }

                    wall.LayerId = segment.Kind == "exterior" ? exteriorLayer : partitionLayer;
                    Append(modelSpace, tr, wall, created);
                    wallCount++;
                }

                tr.Commit();
            }
            catch
            {
                tr.Abort();
                throw;
            }
        }

        // Fit the new solids into a useful 3D view immediately after creation.
        double fittedViewHeight = Math.Max(spec.WidthMm, spec.DepthMm) * 1.35 + spec.WallHeightMm;
        using (ViewTableRecord view = document.Editor.GetCurrentView())
        {
            double aspectRatio = view.Height > 1e-9 ? view.Width / view.Height : 1.0;
            if (double.IsNaN(aspectRatio) || double.IsInfinity(aspectRatio) ||
                aspectRatio < 0.1 || aspectRatio > 10.0)
                aspectRatio = 1.0;
            view.Target = new Point3d(
                spec.WidthMm / 2.0,
                spec.DepthMm / 2.0,
                baseElevationMm + spec.WallHeightMm / 2.0);
            view.ViewDirection = new Vector3d(1, -1, 1).GetNormal();
            view.ViewTwist = 0.0;
            view.PerspectiveEnabled = false;
            view.Height = fittedViewHeight;
            view.Width = fittedViewHeight * aspectRatio;
            document.Editor.SetCurrentView(view);
        }

        return new Dictionary<string, object>
        {
            ["status"] = "succeeded",
            ["host"] = "autocad",
            ["document"] = document.Name,
            ["units"] = "mm",
            ["view_changes"] = new[] { "isometric_fit" },
            ["deliverable"] = "native 3D floor slab and wall solids with boolean-subtracted door/window openings",
            ["base_elevation_mm"] = baseElevationMm,
            ["wall_height_mm"] = spec.WallHeightMm,
            ["wall_thickness_mm"] = spec.WallThicknessMm,
            ["slab_thickness_mm"] = slabThicknessMm,
            ["created_object_count"] = created.Count,
            ["created_object_ids"] = created.Select(id => id.Handle.ToString()).ToArray(),
            ["wall_solid_count"] = wallCount,
            ["slab_solid_count"] = 1,
            ["door_void_count"] = doorVoidCount,
            ["window_void_count"] = windowVoidCount,
            ["opening_geometry_verified"] = true,
            ["roof_status"] = "not_generated",
            ["stair_status"] = "not_generated",
            ["elevation_status"] = "not_generated",
            ["save_reopen"] = "not_performed",
            ["complete_building_acceptance"] = false
        };
    }

    public static IReadOnlyDictionary<string, object> BuildMultiStorey(Document document, string json, bool userApproved)
    {
        if (!userApproved)
            throw new InvalidOperationException("The complete multi-storey layout must be approved before creating DWG entities.");
        if (document == null) throw new ArgumentNullException(nameof(document));
        using JsonDocument parsed = JsonDocument.Parse(json);
        JsonElement root = parsed.RootElement;
        if (root.GetProperty("schema_version").GetString() != "1.0.0" || root.GetProperty("units").GetString() != "mm")
            throw new InvalidOperationException("Unsupported NextAI multi-storey contract or units.");
        JsonElement levels = root.GetProperty("levels");
        if (levels.ValueKind != JsonValueKind.Array || levels.GetArrayLength() < 2 || levels.GetArrayLength() > 100)
            throw new InvalidOperationException("A native multi-storey DWG requires 2–100 independently defined levels.");
        string buildingName = root.TryGetProperty("building_name", out JsonElement name) ? name.GetString() ?? "NextAI Multi-Storey Plan" : "NextAI Multi-Storey Plan";
        var specs = new List<FloorPlanSpec>();
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        double offsetX = 0;
        const double gap = 4_000;
        foreach (JsonElement level in levels.EnumerateArray())
        {
            string levelId = level.GetProperty("level_id").GetString() ?? "";
            string levelName = level.GetProperty("level_name").GetString() ?? "";
            if (string.IsNullOrWhiteSpace(levelId) || string.IsNullOrWhiteSpace(levelName) || !seen.Add(levelId))
                throw new InvalidOperationException("Each storey requires a unique level_id and readable level_name.");
            if (!level.TryGetProperty("floor_plan", out JsonElement plan) || plan.ValueKind != JsonValueKind.Object)
                throw new InvalidOperationException("Storey " + levelName + " requires its own independent floor_plan.");
            FloorPlanSpec spec = FromContractJson(plan.GetRawText());
            spec.LevelId = levelId;
            spec.LevelName = levelName;
            spec.BuildingName = buildingName + " — " + levelName;
            if (level.TryGetProperty("floor_plate", out JsonElement plate) && plate.ValueKind == JsonValueKind.Object)
            {
                spec.FloorPlateOriginXmm = plate.GetProperty("x_mm").GetDouble();
                spec.FloorPlateOriginYmm = plate.GetProperty("y_mm").GetDouble();
                if (Math.Abs(spec.WidthMm - plate.GetProperty("width_mm").GetDouble()) > 1.0 ||
                    Math.Abs(spec.DepthMm - plate.GetProperty("depth_mm").GetDouble()) > 1.0)
                    throw new InvalidOperationException("The AutoCAD floor-plan envelope must match its independent floor_plate.");
            }
            spec.PlacementOffsetXmm = offsetX;
            offsetX += spec.WidthMm + gap;
            specs.Add(spec);
        }
        var receipts = new List<IReadOnlyDictionary<string, object>>();
        IReadOnlyList<Dictionary<string, object>> stairReceipts = Array.Empty<Dictionary<string, object>>();
        try
        {
            foreach (FloorPlanSpec spec in specs)
                receipts.Add(Build(document, spec, userApproved: true));
            stairReceipts = CreateMultiStoreyStairDetails(document, specs, levels, root.GetProperty("staircases"));
        }
        catch (Exception buildError)
        {
            try
            {
                EraseCreatedEntities(document, receipts.SelectMany(receipt => (string[])receipt["created_object_ids"]).ToList());
            }
            catch (Exception cleanupError)
            {
                throw new AggregateException("A storey failed during multi-storey DWG creation and rollback of previous storeys also failed.", buildError, cleanupError);
            }
            throw new InvalidOperationException("Multi-storey AutoCAD creation failed. Previously committed NextAI entities were erased. " + buildError.Message, buildError);
        }
        return new Dictionary<string, object>
        {
            ["status"] = "succeeded",
            ["host"] = "autocad",
            ["document"] = document.Name,
            ["level_count"] = receipts.Count,
            ["levels"] = receipts,
            ["created_object_count"] = receipts.Sum(receipt => Convert.ToInt32(receipt["created_object_count"])),
            ["room_count"] = receipts.Sum(receipt => Convert.ToInt32(receipt["room_count"])),
            ["staircase_count"] = stairReceipts.Count,
            ["stair_detail_object_ids"] = stairReceipts.SelectMany(item => (string[])item["object_ids"]).ToArray(),
            ["stair_detail_object_count"] = stairReceipts.Sum(item => Convert.ToInt32(item["object_count"])),
            ["staircases"] = stairReceipts,
            ["stair_status"] = "native_autocad_2d_plan_detail_only_not_a_3d_bim_stair",
            ["roof_status"] = "not_generated_by_2d_autocad_multi_storey_builder",
            ["elevation_status"] = "not_generated_by_autocad_multi_storey_builder",
            ["slab_status"] = "not_generated",
            ["building_package_status"] = "coordinated_2d_storey_plan_set_only",
            ["layout"] = "independent editable 2D storey plans with native stair flights, treads and landings, placed side-by-side in the active DWG",
            ["limitations"] = new[] { "Storey plans are arranged side-by-side for drafting; the builder does not create a 3D coordinated building model.", "Stairs are 2D plan details, not 3D BIM stair objects.", "No slab, 3D roof or combined four-side elevation sheet is generated." },
            ["save_reopen"] = "not_performed"
        };
    }


    private static IReadOnlyList<Dictionary<string, object>> CreateMultiStoreyStairDetails(
        Document document, List<FloorPlanSpec> specs, JsonElement levels, JsonElement staircases)
    {
        if (staircases.ValueKind != JsonValueKind.Array || staircases.GetArrayLength() != specs.Count - 1)
            throw new InvalidOperationException("A multi-storey drawing set requires one stair specification between every adjacent pair of levels.");
        var receipts = new List<Dictionary<string, object>>();
        Database db = document.Database;
        using (document.LockDocument())
        using (Transaction tr = db.TransactionManager.StartTransaction())
        {
            try
            {
                ObjectId stairLayer = EnsureLayer(db, tr, "NEXTAI-STAIRS", 6);
                BlockTable blockTable = (BlockTable)tr.GetObject(db.BlockTableId, OpenMode.ForRead);
                BlockTableRecord modelSpace = (BlockTableRecord)tr.GetObject(
                    blockTable[BlockTableRecord.ModelSpace], OpenMode.ForWrite);
                for (int index = 0; index < staircases.GetArrayLength(); index++)
                {
                    JsonElement stair = staircases[index];
                    string sourceId = stair.GetProperty("source_level_id").GetString() ?? "";
                    string upperId = stair.GetProperty("upper_level_id").GetString() ?? "";
                    FloorPlanSpec source = specs[index];
                    FloorPlanSpec upper = specs[index + 1];
                    if (!source.LevelId.Equals(sourceId, StringComparison.OrdinalIgnoreCase) ||
                        !upper.LevelId.Equals(upperId, StringComparison.OrdinalIgnoreCase))
                        throw new InvalidOperationException("The staircase must connect adjacent storeys in the same order as the DWG plan set.");
                    string type = stair.GetProperty("type").GetString() ?? "";
                    if (type is not ("straight" or "dog_leg" or "half_turn"))
                        throw new InvalidOperationException($"AutoCAD supports straight, dog_leg and half_turn plan details only; '{type}' is not supported.");
                    double clearWidth = stair.GetProperty("clear_width_mm").GetDouble();
                    double treadDepth = stair.GetProperty("tread_depth_mm").GetDouble();
                    double landingDepth = stair.GetProperty("landing_depth_mm").GetDouble();
                    JsonElement rect = stair.GetProperty("stairwell_rect");
                    double gx = rect.GetProperty("x_mm").GetDouble();
                    double gy = rect.GetProperty("y_mm").GetDouble();
                    double w = rect.GetProperty("width_mm").GetDouble();
                    double d = rect.GetProperty("depth_mm").GetDouble();
                    JsonElement sourceLevel = levels.EnumerateArray().FirstOrDefault(item =>
                        string.Equals(item.GetProperty("level_id").GetString(), sourceId, StringComparison.OrdinalIgnoreCase));
                    if (sourceLevel.ValueKind != JsonValueKind.Object)
                        throw new InvalidOperationException("The AutoCAD staircase references an unknown source level.");
                    double floorToFloorMm = sourceLevel.GetProperty("floor_to_floor_height_mm").GetDouble();
                    if (double.IsNaN(floorToFloorMm) || double.IsInfinity(floorToFloorMm) || floorToFloorMm < 2000 || floorToFloorMm > 20000 ||
                        clearWidth < 800 || clearWidth > 3000 ||
                        treadDepth < 230 || treadDepth > 400 ||
                        landingDepth < 800 || landingDepth > 5000)
                        throw new InvalidOperationException("The staircase rise, width, tread or landing dimensions are outside the supported plan-detail range.");
                    var createdForStair = new List<ObjectId>();
                    foreach (FloorPlanSpec level in new[] { source, upper })
                    {
                        double x = gx - level.FloorPlateOriginXmm + level.PlacementOffsetXmm;
                        double y = gy - level.FloorPlateOriginYmm + level.PlacementOffsetYmm;
                        if (x < level.PlacementOffsetXmm - 1e-6 ||
                            y < level.PlacementOffsetYmm - 1e-6 ||
                            x + w > level.PlacementOffsetXmm + level.WidthMm + 1e-6 ||
                            y + d > level.PlacementOffsetYmm + level.DepthMm + 1e-6)
                            throw new InvalidOperationException("The stairwell is outside one of the adjacent storey floor plates.");

                        void AddLine(double x1, double y1, double x2, double y2)
                        {
                            Line line = new(new Point3d(x1, y1, 0), new Point3d(x2, y2, 0))
                            {
                                LayerId = stairLayer
                            };
                            Append(modelSpace, tr, line, createdForStair);
                        }

                        bool alongX = w >= d;
                        double runAvailable = alongX ? w : d;
                        double crossAvailable = alongX ? d : w;
                        int risers = (int)Math.Ceiling(floorToFloorMm / 175.0);
                        double riserHeight = floorToFloorMm / risers;
                        int perFlight = type == "straight" ? risers : (int)Math.Ceiling(risers / 2.0);
                        int treads = Math.Max(1, perFlight - 1);
                        double run = treads * treadDepth;
                        double cross = type == "straight" ? clearWidth : 2 * clearWidth + 100.0;
                        if (riserHeight < 150 || riserHeight > 190 || run + landingDepth > runAvailable + 1e-6 ||
                            cross > crossAvailable + 1e-6)
                            throw new InvalidOperationException("The AutoCAD stairwell cannot contain the requested native stair plan details.");

                        double ax = alongX ? 1 : 0, ay = alongX ? 0 : 1;
                        double cx = alongX ? 0 : 1, cy = alongX ? 1 : 0;
                        void P(double along, double across, out double px, out double py)
                        {
                            px = x + ax * along + cx * across;
                            py = y + ay * along + cy * across;
                        }
                        AddLine(x, y, x + w, y);
                        AddLine(x + w, y, x + w, y + d);
                        AddLine(x + w, y + d, x, y + d);
                        AddLine(x, y + d, x, y);
                        void Flight(double across, bool down)
                        {
                            for (int tread = 1; tread <= treads; tread++)
                            {
                                // The return flight of a dog-leg/half-turn stair runs opposite the first.
                                double station = down ? run - tread * treadDepth : tread * treadDepth;
                                P(station, across, out double x1, out double y1);
                                P(station, across + clearWidth, out double x2, out double y2);
                                AddLine(x1, y1, x2, y2);
                            }
                            P(0, across, out double x1a, out double y1a);
                            P(run, across, out double x2a, out double y2a);
                            P(0, across + clearWidth, out double x1b, out double y1b);
                            P(run, across + clearWidth, out double x2b, out double y2b);
                            AddLine(x1a, y1a, x2a, y2a);
                            AddLine(x1b, y1b, x2b, y2b);
                            double arrowAlong = down ? run * 0.75 : run * 0.25;
                            P(arrowAlong, across + clearWidth / 2, out double sx, out double sy);
                            P(arrowAlong + (down ? -180 : 180), across + clearWidth / 2, out double ex, out double ey);
                            AddLine(sx, sy, ex, ey);
                        }
                        Flight(0, level.LevelId.Equals(upperId, StringComparison.OrdinalIgnoreCase));
                        if (type != "straight")
                        {
                            AddLine(
                                alongX ? x : x + clearWidth,
                                alongX ? y + clearWidth : y,
                                alongX ? x + run : x + clearWidth,
                                alongX ? y + clearWidth : y + run);
                            Flight(clearWidth + 100.0, !level.LevelId.Equals(upperId, StringComparison.OrdinalIgnoreCase));
                        }
                        P(run, 0, out double lx1, out double ly1);
                        P(run + landingDepth, 0, out double lx2, out double ly2);
                        P(run + landingDepth, cross, out double lx3, out double ly3);
                        P(run, cross, out double lx4, out double ly4);
                        AddLine(lx1, ly1, lx2, ly2);
                        AddLine(lx2, ly2, lx3, ly3);
                        AddLine(lx3, ly3, lx4, ly4);
                        AddLine(lx4, ly4, lx1, ly1);
                        DBText label = new()
                        {
                            TextString = level.LevelId.Equals(upperId, StringComparison.OrdinalIgnoreCase) ? "DN" : "UP",
                            Position = new Point3d(x + w / 2, y + d / 2, 0),
                            Height = 220,
                            LayerId = stairLayer
                        };
                        Append(modelSpace, tr, label, createdForStair);
                    }
                    receipts.Add(new Dictionary<string, object>
                    {
                        ["source_level_id"] = sourceId,
                        ["upper_level_id"] = upperId,
                        ["type"] = type,
                        ["object_ids"] = createdForStair.Select(id => id.Handle.ToString()).ToArray(),
                        ["object_count"] = createdForStair.Count,
                        ["representation"] = "native_autocad_2d_stair_plan_detail"
                    });
                }
                tr.Commit();
            }
            catch
            {
                tr.Abort();
                throw;
            }
        }
        return receipts;
    }

    private static void EraseCreatedEntities(Document document, IReadOnlyList<string> handles)
    {
        if (handles.Count == 0) return;
        using (document.LockDocument())
        using (Transaction tr = document.Database.TransactionManager.StartTransaction())
        {
            foreach (string handleText in handles)
            {
                if (!long.TryParse(handleText, System.Globalization.NumberStyles.HexNumber, System.Globalization.CultureInfo.InvariantCulture, out long handleValue))
                    throw new InvalidOperationException("A created AutoCAD entity returned an invalid rollback handle.");
                ObjectId id = document.Database.GetObjectId(false, new Handle(handleValue), 0);
                if (id.IsNull || !id.IsValid) continue;
                DBObject item = tr.GetObject(id, OpenMode.ForWrite, false);
                if (!item.IsErased) item.Erase(true);
            }
            tr.Commit();
        }
    }
    private static void Validate(FloorPlanSpec spec)
    {
        if (spec == null) throw new ArgumentNullException(nameof(spec));
        if (!IsFinite(spec.WidthMm) || !IsFinite(spec.DepthMm) ||
            spec.WidthMm < 1_500 || spec.WidthMm > 100_000 ||
            spec.DepthMm < 1_500 || spec.DepthMm > 100_000)
            throw new ArgumentOutOfRangeException(nameof(spec), "Building width and depth must be finite values between 1,500–100,000 mm.");
        if (!IsFinite(spec.WallHeightMm) || spec.WallHeightMm < 2_000 || spec.WallHeightMm > 10_000)
            throw new ArgumentOutOfRangeException(nameof(spec), "Wall height must be finite and 2,000–10,000 mm.");
        if (!IsFinite(spec.WallThicknessMm) || spec.WallThicknessMm < 50 || spec.WallThicknessMm > 1_000)
            throw new ArgumentOutOfRangeException(nameof(spec), "Wall thickness must be finite and 50–1,000 mm.");
        if (!IsFinite(spec.TextHeightMm) || spec.TextHeightMm < 50 || spec.TextHeightMm > 2_000)
            throw new ArgumentOutOfRangeException(nameof(spec), "Text height must be finite and 50–2,000 mm.");
        if (spec.Rooms == null || spec.Rooms.Count == 0 || spec.Rooms.Count > 500)
            throw new ArgumentException("The plan must contain 1–500 rooms.");
        if (spec.Openings == null || spec.Openings.Count > 500)
            throw new ArgumentException("An opening schedule must contain no more than 500 entries.");
        var ids = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        for (int i = 0; i < spec.Rooms.Count; i++)
        {
            RoomSpec room = spec.Rooms[i];
            if (room == null || string.IsNullOrWhiteSpace(room.Id) || string.IsNullOrWhiteSpace(room.Name) || !ids.Add(room.Id))
                throw new ArgumentException($"Room {i + 1} needs a unique ID and a name.");
            if (!IsFinite(room.XMm) || !IsFinite(room.YMm) ||
                !IsFinite(room.WidthMm) || !IsFinite(room.DepthMm) ||
                room.WidthMm < 900 || room.DepthMm < 900 || room.XMm < 0 || room.YMm < 0 ||
                room.XMm + room.WidthMm > spec.WidthMm || room.YMm + room.DepthMm > spec.DepthMm)
                throw new ArgumentException($"Room '{room.Name}' has non-finite or out-of-envelope geometry, or an edge below 900 mm.");
            foreach (RoomSpec other in spec.Rooms.Take(i))
            {
                double overlapX = Math.Min(room.XMm + room.WidthMm, other.XMm + other.WidthMm) - Math.Max(room.XMm, other.XMm);
                double overlapY = Math.Min(room.YMm + room.DepthMm, other.YMm + other.DepthMm) - Math.Max(room.YMm, other.YMm);
                if (overlapX > 0.001 && overlapY > 0.001)
                    throw new ArgumentException($"Rooms '{room.Name}' and '{other.Name}' overlap.");
            }
        }

        var openingIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        for (int i = 0; i < spec.Openings.Count; i++)
        {
            OpeningSpec opening = spec.Openings[i];
            if (opening == null || string.IsNullOrWhiteSpace(opening.Id) || !openingIds.Add(opening.Id))
                throw new ArgumentException($"Opening {i + 1} needs a unique ID.");
            if (opening.Kind is not ("door" or "window"))
                throw new ArgumentException($"Opening '{opening.Id}' must be a door or window.");
            if (!IsFinite(opening.WidthMm) || opening.WidthMm < 300 || opening.WidthMm > 6000 ||
                !IsFinite(opening.XMm) || !IsFinite(opening.YMm) ||
                !IsFinite(opening.HeightMm) || !IsFinite(opening.SillHeightMm) ||
                opening.HeightMm < 0 || opening.SillHeightMm < 0 ||
                (opening.HeightMm > 0 && opening.SillHeightMm + opening.HeightMm > spec.WallHeightMm + 0.5))
                throw new ArgumentException($"Opening '{opening.Id}' has invalid width/position/height/sill dimensions or extends above the wall head.");
            if (opening.Orientation is not ("horizontal" or "vertical") ||
                opening.Edge is not ("north" or "south" or "east" or "west"))
                throw new ArgumentException($"Opening '{opening.Id}' has invalid wall orientation.");
            if (opening.Orientation != (opening.Edge is "east" or "west" ? "vertical" : "horizontal"))
                throw new ArgumentException($"Opening '{opening.Id}' edge and orientation disagree.");
            RoomSpec? sourceRoom = spec.Rooms.FirstOrDefault(room =>
                string.Equals(room.Id, opening.RoomId, StringComparison.OrdinalIgnoreCase));
            if (sourceRoom == null) throw new ArgumentException($"Opening '{opening.Id}' references an unknown room.");
            ValidateOpeningGeometry(spec, opening, sourceRoom);
        }

        for (int i = 0; i < spec.Openings.Count; i++)
        {
            OpeningSpec a = spec.Openings[i];
            foreach (OpeningSpec b in spec.Openings.Take(i))
            {
                if (a.Orientation != b.Orientation) continue;
                double lineA = a.Orientation == "vertical" ? a.XMm : a.YMm;
                double lineB = b.Orientation == "vertical" ? b.XMm : b.YMm;
                if (Math.Abs(lineA - lineB) > 2) continue;
                double centerA = a.Orientation == "vertical" ? a.YMm : a.XMm;
                double centerB = b.Orientation == "vertical" ? b.YMm : b.XMm;
                if (Math.Abs(centerA - centerB) < (a.WidthMm + b.WidthMm) / 2.0 - 1)
                    throw new ArgumentException($"Openings '{a.Id}' and '{b.Id}' overlap on the same wall.");
            }
        }
    }

    private static void ValidateOpeningGeometry(FloorPlanSpec spec, OpeningSpec opening, RoomSpec room)
    {
        const double tolerance = 2.0;
        double half = opening.WidthMm / 2.0;
        if (opening.IsExterior)
        {
            if (!string.IsNullOrWhiteSpace(opening.ConnectsTo))
                throw new ArgumentException($"Exterior opening '{opening.Id}' cannot connect to another room.");
            bool valid = opening.Edge switch
            {
                "south" => Math.Abs(opening.YMm) <= tolerance &&
                    Math.Abs(opening.YMm - room.YMm) <= tolerance &&
                    opening.XMm - half >= room.XMm - tolerance &&
                    opening.XMm + half <= room.XMm + room.WidthMm + tolerance,
                "north" => Math.Abs(opening.YMm - spec.DepthMm) <= tolerance &&
                    Math.Abs(opening.YMm - (room.YMm + room.DepthMm)) <= tolerance &&
                    opening.XMm - half >= room.XMm - tolerance &&
                    opening.XMm + half <= room.XMm + room.WidthMm + tolerance,
                "west" => Math.Abs(opening.XMm) <= tolerance &&
                    Math.Abs(opening.XMm - room.XMm) <= tolerance &&
                    opening.YMm - half >= room.YMm - tolerance &&
                    opening.YMm + half <= room.YMm + room.DepthMm + tolerance,
                "east" => Math.Abs(opening.XMm - spec.WidthMm) <= tolerance &&
                    Math.Abs(opening.XMm - (room.XMm + room.WidthMm)) <= tolerance &&
                    opening.YMm - half >= room.YMm - tolerance &&
                    opening.YMm + half <= room.YMm + room.DepthMm + tolerance,
                _ => false
            };
            if (!valid) throw new ArgumentException($"Exterior opening '{opening.Id}' is not fully contained on its stated building edge.");
            return;
        }

        if (string.IsNullOrWhiteSpace(opening.ConnectsTo))
            throw new ArgumentException($"Internal opening '{opening.Id}' must name the room it connects to.");
        RoomSpec? other = spec.Rooms.FirstOrDefault(item =>
            string.Equals(item.Id, opening.ConnectsTo, StringComparison.OrdinalIgnoreCase));
        if (other == null) throw new ArgumentException($"Opening '{opening.Id}' connects to an unknown room.");

        double overlapX = Math.Min(room.XMm + room.WidthMm, other.XMm + other.WidthMm) - Math.Max(room.XMm, other.XMm);
        double overlapY = Math.Min(room.YMm + room.DepthMm, other.YMm + other.DepthMm) - Math.Max(room.YMm, other.YMm);
        bool verticalShared = opening.Orientation == "vertical" &&
            (Math.Abs(room.XMm + room.WidthMm - other.XMm) <= tolerance ||
             Math.Abs(room.XMm - (other.XMm + other.WidthMm)) <= tolerance) &&
            overlapY >= opening.WidthMm &&
            opening.YMm - half >= Math.Max(room.YMm, other.YMm) - tolerance &&
            opening.YMm + half <= Math.Min(room.YMm + room.DepthMm, other.YMm + other.DepthMm) + tolerance &&
            Math.Abs(opening.XMm - (Math.Abs(room.XMm + room.WidthMm - other.XMm) <= tolerance
                ? (room.XMm + room.WidthMm + other.XMm) / 2.0
                : (room.XMm + other.XMm + other.WidthMm) / 2.0)) <= tolerance;
        bool horizontalShared = opening.Orientation == "horizontal" &&
            (Math.Abs(room.YMm + room.DepthMm - other.YMm) <= tolerance ||
             Math.Abs(room.YMm - (other.YMm + other.DepthMm)) <= tolerance) &&
            overlapX >= opening.WidthMm &&
            opening.XMm - half >= Math.Max(room.XMm, other.XMm) - tolerance &&
            opening.XMm + half <= Math.Min(room.XMm + room.WidthMm, other.XMm + other.WidthMm) + tolerance &&
            Math.Abs(opening.YMm - (Math.Abs(room.YMm + room.DepthMm - other.YMm) <= tolerance
                ? (room.YMm + room.DepthMm + other.YMm) / 2.0
                : (room.YMm + other.YMm + other.DepthMm) / 2.0)) <= tolerance;
        if (!verticalShared && !horizontalShared)
            throw new ArgumentException($"Opening '{opening.Id}' is not located on a shared wall with enough width.");
    }

    private static bool IsFinite(double value) =>
        !double.IsNaN(value) && !double.IsInfinity(value);

    private static IEnumerable<Segment> GetSegments(FloorPlanSpec spec)
    {
        var raw = new List<Segment>
        {
            new(new Point2d(0, 0), new Point2d(spec.WidthMm, 0), "exterior"),
            new(new Point2d(spec.WidthMm, 0), new Point2d(spec.WidthMm, spec.DepthMm), "exterior"),
            new(new Point2d(spec.WidthMm, spec.DepthMm), new Point2d(0, spec.DepthMm), "exterior"),
            new(new Point2d(0, spec.DepthMm), new Point2d(0, 0), "exterior")
        };
        foreach (RoomSpec r in spec.Rooms)
        {
            AddIfInterior(raw, new Point2d(r.XMm, r.YMm), new Point2d(r.XMm + r.WidthMm, r.YMm), spec, "partition");
            AddIfInterior(raw, new Point2d(r.XMm + r.WidthMm, r.YMm), new Point2d(r.XMm + r.WidthMm, r.YMm + r.DepthMm), spec, "partition");
            AddIfInterior(raw, new Point2d(r.XMm + r.WidthMm, r.YMm + r.DepthMm), new Point2d(r.XMm, r.YMm + r.DepthMm), spec, "partition");
            AddIfInterior(raw, new Point2d(r.XMm, r.YMm + r.DepthMm), new Point2d(r.XMm, r.YMm), spec, "partition");
        }
        // Convert partially overlapping/T-junction room edges into a single
        // non-overlapping set of collinear wall segments. Splitting at every
        // endpoint prevents duplicate wall strips and lets an opening span
        // the shared portion of a longer wall without leaving overlaps.
        var groups = raw.GroupBy(segment =>
        {
            bool horizontal = Math.Abs(segment.A.Y - segment.B.Y) <= 0.001;
            if (!horizontal && Math.Abs(segment.A.X - segment.B.X) > 0.001)
                throw new InvalidOperationException("The floor-plan wall generator supports axis-aligned room edges only.");
            double coordinate = horizontal ? segment.A.Y : segment.A.X;
            return (Orientation: horizontal ? "horizontal" : "vertical",
                Coordinate: Math.Round(coordinate, 3), segment.Kind);
        });

        foreach (var group in groups)
        {
            bool horizontal = group.Key.Orientation == "horizontal";
            var intervals = group.Select(segment => horizontal
                ? (Start: Math.Min(segment.A.X, segment.B.X), End: Math.Max(segment.A.X, segment.B.X))
                : (Start: Math.Min(segment.A.Y, segment.B.Y), End: Math.Max(segment.A.Y, segment.B.Y)))
                .Where(interval => interval.End - interval.Start > 0.001)
                .ToList();
            double[] points = intervals.SelectMany(interval => new[] { interval.Start, interval.End })
                .Distinct().OrderBy(value => value).ToArray();

            for (int index = 0; index < points.Length - 1; index++)
            {
                double start = points[index];
                double end = points[index + 1];
                if (end - start <= 0.001) continue;
                double midpoint = (start + end) / 2.0;
                if (!intervals.Any(interval => midpoint > interval.Start - 0.001 &&
                    midpoint < interval.End + 0.001)) continue;

                Point2d a = horizontal
                    ? new Point2d(start, group.Key.Coordinate)
                    : new Point2d(group.Key.Coordinate, start);
                Point2d b = horizontal
                    ? new Point2d(end, group.Key.Coordinate)
                    : new Point2d(group.Key.Coordinate, end);
                yield return new Segment(a, b, group.Key.Kind);
            }
        }
    }

    private static IEnumerable<Segment> GetSegmentsWithOpenings(FloorPlanSpec spec)
    {
        foreach (Segment segment in GetSegments(spec))
        {
            bool horizontal = Math.Abs(segment.A.Y - segment.B.Y) <= 0.001;
            bool vertical = Math.Abs(segment.A.X - segment.B.X) <= 0.001;
            if (!horizontal && !vertical)
            {
                yield return segment;
                continue;
            }

            string orientation = horizontal ? "horizontal" : "vertical";
            double fixedCoordinate = horizontal ? segment.A.Y : segment.A.X;
            double start = horizontal ? Math.Min(segment.A.X, segment.B.X) : Math.Min(segment.A.Y, segment.B.Y);
            double end = horizontal ? Math.Max(segment.A.X, segment.B.X) : Math.Max(segment.A.Y, segment.B.Y);
            double tolerance = Math.Max(2, spec.WallThicknessMm / 2.0 + 2);
            var cuts = spec.Openings
                .Where(opening => opening.Orientation == orientation)
                .Where(opening => Math.Abs((horizontal ? opening.YMm : opening.XMm) - fixedCoordinate) <= tolerance)
                .Select(opening =>
                {
                    double center = horizontal ? opening.XMm : opening.YMm;
                    return (Start: center - opening.WidthMm / 2.0, End: center + opening.WidthMm / 2.0);
                })
                .Where(cut => cut.End > start + 0.001 && cut.Start < end - 0.001)
                .OrderBy(cut => cut.Start)
                .ToList();

            double cursor = start;
            foreach (var cut in cuts)
            {
                double cutStart = Math.Max(start, cut.Start);
                double cutEnd = Math.Min(end, cut.End);
                if (cutStart > cursor + 1)
                    yield return new Segment(
                        PointOnWall(segment, horizontal, cursor),
                        PointOnWall(segment, horizontal, cutStart), segment.Kind);
                cursor = Math.Max(cursor, cutEnd);
            }
            if (end > cursor + 1)
                yield return new Segment(
                    PointOnWall(segment, horizontal, cursor),
                    PointOnWall(segment, horizontal, end), segment.Kind);
        }
    }

    private static Point2d PointOnWall(Segment segment, bool horizontal, double along)
    {
        return horizontal ? new Point2d(along, segment.A.Y) : new Point2d(segment.A.X, along);
    }

    private static void AddOpeningSymbol(Database db, BlockTableRecord modelSpace, Transaction tr,
        FloorPlanSpec spec, OpeningSpec opening, ObjectId doorLayer, ObjectId windowLayer,
        ObjectId openingDimensionLayer, ObjectId openingLabelLayer, List<ObjectId> created)
    {
        RoomSpec room = spec.Rooms.First(item =>
            string.Equals(item.Id, opening.RoomId, StringComparison.OrdinalIgnoreCase));
        bool vertical = opening.Orientation == "vertical";
        double half = opening.WidthMm / 2.0;
        double x = opening.XMm;
        double y = opening.YMm;

        if (opening.Kind == "window")
        {
            double offset = spec.WallThicknessMm / 4.0;
            if (vertical)
            {
                AddLine(modelSpace, tr, created, new Point3d(x - offset, y - half, 0), new Point3d(x - offset, y + half, 0), windowLayer);
                AddLine(modelSpace, tr, created, new Point3d(x + offset, y - half, 0), new Point3d(x + offset, y + half, 0), windowLayer);
                AddLine(modelSpace, tr, created, new Point3d(x - spec.WallThicknessMm / 2.0, y - half, 0), new Point3d(x + spec.WallThicknessMm / 2.0, y - half, 0), windowLayer);
                AddLine(modelSpace, tr, created, new Point3d(x - spec.WallThicknessMm / 2.0, y + half, 0), new Point3d(x + spec.WallThicknessMm / 2.0, y + half, 0), windowLayer);
            }
            else
            {
                AddLine(modelSpace, tr, created, new Point3d(x - half, y - offset, 0), new Point3d(x + half, y - offset, 0), windowLayer);
                AddLine(modelSpace, tr, created, new Point3d(x - half, y + offset, 0), new Point3d(x + half, y + offset, 0), windowLayer);
                AddLine(modelSpace, tr, created, new Point3d(x - half, y - spec.WallThicknessMm / 2.0, 0), new Point3d(x - half, y + spec.WallThicknessMm / 2.0, 0), windowLayer);
                AddLine(modelSpace, tr, created, new Point3d(x + half, y - spec.WallThicknessMm / 2.0, 0), new Point3d(x + half, y + spec.WallThicknessMm / 2.0, 0), windowLayer);
            }
            AddOpeningAnnotations(db, tr, modelSpace, spec, opening,
                openingDimensionLayer, openingLabelLayer, created);
            return;
        }

        double side = vertical
            ? ((room.XMm + room.WidthMm / 2.0) >= x ? 1.0 : -1.0)
            : ((room.YMm + room.DepthMm / 2.0) >= y ? 1.0 : -1.0);
        Point3d hinge;
        Point3d leafEnd;
        double arcStart;
        double arcEnd;
        if (vertical)
        {
            hinge = new Point3d(x, y - half, 0);
            leafEnd = new Point3d(x + side * opening.WidthMm, y - half, 0);
            if (side > 0) { arcStart = 0; arcEnd = Math.PI / 2.0; }
            else { arcStart = Math.PI / 2.0; arcEnd = Math.PI; }
        }
        else
        {
            hinge = new Point3d(x - half, y, 0);
            leafEnd = new Point3d(x - half, y + side * opening.WidthMm, 0);
            if (side > 0) { arcStart = 0; arcEnd = Math.PI / 2.0; }
            else { arcStart = 3.0 * Math.PI / 2.0; arcEnd = 2.0 * Math.PI; }
        }
        AddLine(modelSpace, tr, created, hinge, leafEnd, doorLayer);
        var swing = new Arc(hinge, opening.WidthMm, arcStart, arcEnd) { LayerId = doorLayer };
        Append(modelSpace, tr, swing, created);
        AddOpeningAnnotations(db: modelSpace.Database, tr, modelSpace, spec, opening,
            openingDimensionLayer, openingLabelLayer, created);
    }

    private static void AddOpeningAnnotations(
        Database db,
        Transaction tr,
        BlockTableRecord modelSpace,
        FloorPlanSpec spec,
        OpeningSpec opening,
        ObjectId dimensionLayer,
        ObjectId labelLayer,
        List<ObjectId> created)
    {
        bool vertical = opening.Orientation == "vertical";
        double half = opening.WidthMm / 2.0;
        double wallOffset = spec.WallThicknessMm / 2.0;
        Point3d measuredStart;
        Point3d measuredEnd;
        Point3d dimensionPoint;
        Point3d labelPoint;

        if (vertical)
        {
            double side = string.Equals(opening.Edge, "east", StringComparison.OrdinalIgnoreCase) ? 1.0 : -1.0;
            measuredStart = new Point3d(opening.XMm, opening.YMm - half, 0);
            measuredEnd = new Point3d(opening.XMm, opening.YMm + half, 0);
            dimensionPoint = new Point3d(opening.XMm + side * (wallOffset + 300), opening.YMm, 0);
            labelPoint = new Point3d(opening.XMm + side * (wallOffset + 650), opening.YMm, 0);
        }
        else
        {
            double side = string.Equals(opening.Edge, "north", StringComparison.OrdinalIgnoreCase) ? 1.0 : -1.0;
            measuredStart = new Point3d(opening.XMm - half, opening.YMm, 0);
            measuredEnd = new Point3d(opening.XMm + half, opening.YMm, 0);
            dimensionPoint = new Point3d(opening.XMm, opening.YMm + side * (wallOffset + 300), 0);
            labelPoint = new Point3d(opening.XMm, opening.YMm + side * (wallOffset + 650), 0);
        }

        AddDimension(db, tr, modelSpace, created, measuredStart, measuredEnd, dimensionPoint, dimensionLayer);
        string openingKind = string.Equals(opening.Kind, "door", StringComparison.OrdinalIgnoreCase) ? "DOOR" : "WINDOW";
        string size = opening.HeightMm > 0
            ? $"{opening.WidthMm:0} × {opening.HeightMm:0} mm"
            : $"{opening.WidthMm:0} mm wide";
        if (openingKind == "WINDOW" && opening.SillHeightMm > 0)
            size += $"  |  SILL {opening.SillHeightMm:0} mm";

        var label = new MText
        {
            Contents = $"{openingKind} {opening.Id}\\P{size}",
            Location = labelPoint,
            TextHeight = Math.Max(70, spec.TextHeightMm * 0.55),
            Attachment = AttachmentPoint.MiddleCenter,
            LayerId = labelLayer
        };
        Append(modelSpace, tr, label, created);
    }

    private static void AddLine(BlockTableRecord modelSpace, Transaction tr, List<ObjectId> created,
        Point3d start, Point3d end, ObjectId layer)
    {
        var line = new Line(start, end) { LayerId = layer };
        Append(modelSpace, tr, line, created);
    }

    private static void AddIfInterior(List<Segment> list, Point2d a, Point2d b, FloorPlanSpec spec, string kind)
    {
        bool perimeter = (Math.Abs(a.Y) < 0.001 && Math.Abs(b.Y) < 0.001) ||
                         (Math.Abs(a.Y - spec.DepthMm) < 0.001 && Math.Abs(b.Y - spec.DepthMm) < 0.001) ||
                         (Math.Abs(a.X) < 0.001 && Math.Abs(b.X) < 0.001) ||
                         (Math.Abs(a.X - spec.WidthMm) < 0.001 && Math.Abs(b.X - spec.WidthMm) < 0.001);
        if (!perimeter) list.Add(new Segment(a, b, kind));
    }

    private static Polyline MakeWallStrip(Point2d a, Point2d b, double thickness)
    {
        Vector2d direction = b - a;
        if (direction.Length <= 0.001) throw new InvalidOperationException("A wall segment cannot have zero length.");
        Vector2d normal = direction.GetNormal().RotateBy(Math.PI / 2.0) * (thickness / 2.0);
        Point2d p1 = a + normal;
        Point2d p2 = b + normal;
        Point2d p3 = b - normal;
        Point2d p4 = a - normal;
        var poly = new Polyline();
        poly.AddVertexAt(0, p1, 0, 0, 0);
        poly.AddVertexAt(1, p2, 0, 0, 0);
        poly.AddVertexAt(2, p3, 0, 0, 0);
        poly.AddVertexAt(3, p4, 0, 0, 0);
        poly.Closed = true;
        return poly;
    }

    private static ObjectId EnsureLayer(Database db, Transaction tr, string name, short colour)
    {
        LayerTable table = (LayerTable)tr.GetObject(db.LayerTableId, OpenMode.ForRead);
        if (table.Has(name)) return table[name];
        table.UpgradeOpen();
        using (var record = new LayerTableRecord { Name = name, Color = Color.FromColorIndex(ColorMethod.ByAci, colour) })
        {
            ObjectId id = table.Add(record);
            tr.AddNewlyCreatedDBObject(record, true);
            return id;
        }
    }

    private static void Append(BlockTableRecord modelSpace, Transaction tr, Entity entity, List<ObjectId> ids)
    {
        modelSpace.AppendEntity(entity);
        tr.AddNewlyCreatedDBObject(entity, true);
        ids.Add(entity.ObjectId);
    }

    private static void AddDimension(Database db, Transaction tr, BlockTableRecord modelSpace,
        List<ObjectId> ids, Point3d a, Point3d b, Point3d dimensionPoint, ObjectId layer)
    {
        var dimension = new AlignedDimension(a, b, dimensionPoint, "", db.Dimstyle) { LayerId = layer };
        Append(modelSpace, tr, dimension, ids);
    }
}
