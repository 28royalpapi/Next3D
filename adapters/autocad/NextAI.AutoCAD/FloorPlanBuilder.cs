using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.Colors;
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
        public double WallThicknessMm { get; set; } = 200;
        public double TextHeightMm { get; set; } = 220;
        public List<RoomSpec> Rooms { get; set; } = new();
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
        if (root.TryGetProperty("openings", out JsonElement unsupportedOpenings) &&
            unsupportedOpenings.ValueKind == JsonValueKind.Array && unsupportedOpenings.GetArrayLength() > 0)
            throw new InvalidOperationException(
                "This AutoCAD native floor-plan builder does not yet create hosted door/window openings. " +
                "The approved plan was rejected before any DWG/Revit transaction; no geometry was changed.");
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
        return spec;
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
                ObjectId roomLayer = EnsureLayer(db, tr, "NEXTAI-ROOM-OUTLINES", 8);
                ObjectId textLayer = EnsureLayer(db, tr, "NEXTAI-ROOM-LABELS", 2);
                ObjectId dimensionLayer = EnsureLayer(db, tr, "NEXTAI-DIMENSIONS", 4);

                BlockTable blockTable = (BlockTable)tr.GetObject(db.BlockTableId, OpenMode.ForRead);
                BlockTableRecord modelSpace = (BlockTableRecord)tr.GetObject(
                    blockTable[BlockTableRecord.ModelSpace], OpenMode.ForWrite);

                foreach (Segment segment in GetSegments(spec))
                {
                    double thickness = spec.WallThicknessMm;
                    Polyline wall = MakeWallStrip(segment.A, segment.B, thickness);
                    wall.LayerId = segment.Kind == "exterior" ? exteriorLayer : partitionLayer;
                    Append(modelSpace, tr, wall, created);
                }

                foreach (RoomSpec room in spec.Rooms)
                {
                    Polyline outline = MakeRectangle(room.XMm, room.YMm, room.WidthMm, room.DepthMm);
                    outline.LayerId = roomLayer;
                    Append(modelSpace, tr, outline, created);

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
            ["created_object_count"] = created.Count,
            ["created_object_ids"] = created.Select(id => id.Handle.ToString()).ToArray(),
            ["room_count"] = spec.Rooms.Count,
            ["units"] = "mm",
            ["deliverable"] = "editable 2D DWG drafting plan; not semantic BIM rooms"
        };
    }

    private static void Validate(FloorPlanSpec spec)
    {
        if (spec == null) throw new ArgumentNullException(nameof(spec));
        if (spec.WidthMm < 1_500 || spec.WidthMm > 100_000 || spec.DepthMm < 1_500 || spec.DepthMm > 100_000)
            throw new ArgumentOutOfRangeException(nameof(spec), "Building width and depth must be 1,500–100,000 mm.");
        if (spec.WallThicknessMm < 50 || spec.WallThicknessMm > 1_000)
            throw new ArgumentOutOfRangeException(nameof(spec), "Wall thickness must be 50–1,000 mm.");
        if (spec.TextHeightMm < 50 || spec.TextHeightMm > 2_000)
            throw new ArgumentOutOfRangeException(nameof(spec), "Text height must be 50–2,000 mm.");
        if (spec.Rooms == null || spec.Rooms.Count == 0 || spec.Rooms.Count > 100)
            throw new ArgumentException("The plan must contain 1–100 rooms.");
        var ids = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        for (int i = 0; i < spec.Rooms.Count; i++)
        {
            RoomSpec room = spec.Rooms[i];
            if (room == null || string.IsNullOrWhiteSpace(room.Id) || string.IsNullOrWhiteSpace(room.Name) || !ids.Add(room.Id))
                throw new ArgumentException($"Room {i + 1} needs a unique ID and a name.");
            if (room.WidthMm < 900 || room.DepthMm < 900 || room.XMm < 0 || room.YMm < 0 ||
                room.XMm + room.WidthMm > spec.WidthMm || room.YMm + room.DepthMm > spec.DepthMm)
                throw new ArgumentException($"Room '{room.Name}' lies outside the envelope or has an edge below 900 mm.");
            foreach (RoomSpec other in spec.Rooms.Take(i))
            {
                double overlapX = Math.Min(room.XMm + room.WidthMm, other.XMm + other.WidthMm) - Math.Max(room.XMm, other.XMm);
                double overlapY = Math.Min(room.YMm + room.DepthMm, other.YMm + other.DepthMm) - Math.Max(room.YMm, other.YMm);
                if (overlapX > 0.001 && overlapY > 0.001)
                    throw new ArgumentException($"Rooms '{room.Name}' and '{other.Name}' overlap.");
            }
        }
    }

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
        var unique = new Dictionary<string, Segment>(StringComparer.Ordinal);
        foreach (Segment segment in raw)
        {
            Point2d a = segment.A, b = segment.B;
            string p = $"{a.X:0.###},{a.Y:0.###}";
            string q = $"{b.X:0.###},{b.Y:0.###}";
            string key = string.CompareOrdinal(p, q) <= 0 ? p + "|" + q : q + "|" + p;
            if (!unique.ContainsKey(key)) unique[key] = segment;
        }
        return unique.Values;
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

    private static Polyline MakeRectangle(double x, double y, double width, double depth)
    {
        var poly = new Polyline();
        poly.AddVertexAt(0, new Point2d(x, y), 0, 0, 0);
        poly.AddVertexAt(1, new Point2d(x + width, y), 0, 0, 0);
        poly.AddVertexAt(2, new Point2d(x + width, y + depth), 0, 0, 0);
        poly.AddVertexAt(3, new Point2d(x, y + depth), 0, 0, 0);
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
