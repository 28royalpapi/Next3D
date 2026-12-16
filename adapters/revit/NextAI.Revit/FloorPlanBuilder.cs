using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Architecture;
using Autodesk.Revit.UI;

namespace NextAI.Revit;

/// <summary>
/// Creates native Revit Wall, Room and RoomTag elements.
/// Must be called from a valid Revit API context, normally the registered ExternalEvent handler.
/// </summary>
public static class FloorPlanBuilder
{
    public sealed class FloorPlanSpec
    {
        public string BuildingName { get; set; } = "NextAI Residential Plan";
        public double WidthMm { get; set; }
        public double DepthMm { get; set; }
        public double WallThicknessMm { get; set; } = 200;
        public double WallHeightMm { get; set; } = 3000;
        public string LevelName { get; set; } = "";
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
        public XYZ A { get; }
        public XYZ B { get; }
        public Segment(XYZ a, XYZ b) { A = a; B = b; }
    }

    public static FloorPlanSpec FromContractJson(string json)
    {
        using JsonDocument document = JsonDocument.Parse(json);
        JsonElement root = document.RootElement;
        if (root.TryGetProperty("openings", out JsonElement unsupportedOpenings) &&
            unsupportedOpenings.ValueKind == JsonValueKind.Array && unsupportedOpenings.GetArrayLength() > 0)
            throw new InvalidOperationException(
                "This Revit native floor-plan builder does not yet create hosted door/window openings. " +
                "The approved plan was rejected before any DWG/Revit transaction; no geometry was changed.");
        if (root.TryGetProperty("levels", out JsonElement unsupportedLevels) &&
            unsupportedLevels.ValueKind == JsonValueKind.Array && unsupportedLevels.GetArrayLength() > 1)
            throw new InvalidOperationException("The Revit floor-plan builder supports one level per operation; multi-storey native modelling is not implemented.");
        if (root.TryGetProperty("storeys", out JsonElement requestedStoreys) &&
            requestedStoreys.ValueKind == JsonValueKind.Number && requestedStoreys.TryGetInt32(out int storeyCount) && storeyCount > 1)
            throw new InvalidOperationException("The Revit floor-plan builder rejected a multi-storey request before opening a transaction.");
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
            WallHeightMm = root.GetProperty("wall_height_mm").GetDouble(),
            LevelName = root.TryGetProperty("storey_name", out JsonElement storey) ? storey.GetString() ?? "" : ""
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

    public static IReadOnlyDictionary<string, object> Build(UIApplication uiapp, FloorPlanSpec spec, bool userApproved)
    {
        if (!userApproved)
            throw new InvalidOperationException("The proposed floor-plan layout needs explicit approval before Revit changes.");
        if (uiapp?.ActiveUIDocument?.Document == null)
            throw new InvalidOperationException("Open a Revit project before generating a floor plan.");
        Validate(spec);

        Document doc = uiapp.ActiveUIDocument.Document;
        Level level = ResolveLevel(doc, spec.LevelName);
        WallType wallType;

        var createdWallIds = new List<string>();
        var roomIds = new List<string>();
        var createdRooms = new List<KeyValuePair<RoomSpec, Room>>();
        var roomAreas = new Dictionary<string, double>(StringComparer.Ordinal);
        var roomTagIds = new List<string>();
        var warnings = new List<string>();
        using (Transaction transaction = new(doc, "NextAI: generate residential floor plan"))
        {
            transaction.Start();
            try
            {
                // Revit type duplication and compound-structure changes require an active transaction.
                wallType = CreateWallType(doc, spec.WallThicknessMm);
                double baseZ = level.Elevation;
                double height = ToInternal(spec.WallHeightMm);
                foreach (Segment segment in GetSegments(spec, baseZ))
                {
                    Line axis = Line.CreateBound(segment.A, segment.B);
                    Wall wall = Wall.Create(doc, axis, wallType.Id, level.Id, height, 0, false, false);
                    createdWallIds.Add(wall.Id.ToString());
                }

                doc.Regenerate();
                foreach (RoomSpec roomSpec in spec.Rooms)
                {
                    double cx = ToInternal(roomSpec.XMm + roomSpec.WidthMm / 2.0);
                    double cy = ToInternal(roomSpec.YMm + roomSpec.DepthMm / 2.0);
                    Room room = doc.Create.NewRoom(level, new UV(cx, cy));
                    if (room == null)
                        throw new InvalidOperationException($"Revit could not create room '{roomSpec.Name}'.");
                    room.Name = roomSpec.Name;
                    doc.Regenerate();
                    if (room.Area <= 1e-8)
                        throw new InvalidOperationException(
                            $"Room '{roomSpec.Name}' has no valid closed room boundary in Revit. The transaction will be rolled back.");
                    roomIds.Add(room.Id.ToString());
                    roomAreas[roomSpec.Name] = Math.Round(UnitUtils.ConvertFromInternalUnits(room.Area, UnitTypeId.SquareMeters), 3);
                    createdRooms.Add(new KeyValuePair<RoomSpec, Room>(roomSpec, room));
                }

                ViewPlan planView = ResolvePlanView(doc, level);
                bool hasRoomTagType = new FilteredElementCollector(doc)
                    .OfCategory(BuiltInCategory.OST_RoomTags)
                    .WhereElementIsElementType()
                    .GetElementCount() > 0;
                if (!hasRoomTagType)
                {
                    warnings.Add("No Room Tag family type is loaded. Native Room elements were created, but no Room Tags were placed.");
                }
                else
                {
                    foreach (KeyValuePair<RoomSpec, Room> createdRoom in createdRooms)
                    {
                        RoomSpec roomSpec = createdRoom.Key;
                        Room room = createdRoom.Value;
                        double cx = ToInternal(roomSpec.XMm + roomSpec.WidthMm / 2.0);
                        double cy = ToInternal(roomSpec.YMm + roomSpec.DepthMm / 2.0);
                        RoomTag tag = doc.Create.NewRoomTag(new LinkElementId(room.Id), new UV(cx, cy), planView.Id);
                        if (tag == null)
                            throw new InvalidOperationException($"Revit could not place a tag for room '{roomSpec.Name}'.");
                        roomTagIds.Add(tag.Id.ToString());
                    }
                }

                doc.Regenerate();
                transaction.Commit();
            }
            catch
            {
                transaction.RollBack();
                throw;
            }
        }

        return new Dictionary<string, object>
        {
            ["status"] = "succeeded",
            ["host"] = "revit",
            ["document"] = doc.Title,
            ["level"] = level.Name,
            ["wall_element_ids"] = createdWallIds,
            ["room_element_ids"] = roomIds,
            ["room_tag_element_ids"] = roomTagIds,
            ["room_areas_m2"] = roomAreas,
            ["room_count"] = roomIds.Count,
            ["warnings"] = warnings,
            ["wall_type"] = wallType.Name,
            ["requested_wall_thickness_mm"] = spec.WallThicknessMm,
            ["units"] = "mm",
            ["deliverable"] = "native Revit walls, bounded Rooms and Room Tags"
        };
    }

    public static IReadOnlyDictionary<string, object> BuildMultiStorey(UIApplication uiapp, string json, bool userApproved)
    {
        if (!userApproved)
            throw new InvalidOperationException("The complete multi-storey proposal must be approved before Revit changes.");
        Document doc = uiapp?.ActiveUIDocument?.Document
            ?? throw new InvalidOperationException("Open a Revit project before generating a multi-storey floor plan.");
        using JsonDocument parsed = JsonDocument.Parse(json);
        JsonElement root = parsed.RootElement;
        if (root.GetProperty("schema_version").GetString() != "1.0.0" || root.GetProperty("units").GetString() != "mm")
            throw new InvalidOperationException("Unsupported NextAI multi-storey contract or units.");
        JsonElement levels = root.GetProperty("levels");
        if (levels.ValueKind != JsonValueKind.Array || levels.GetArrayLength() < 2 || levels.GetArrayLength() > 100)
            throw new InvalidOperationException("A Revit multi-storey handoff requires 2–100 independently defined levels.");
        string buildingName = root.TryGetProperty("building_name", out JsonElement building) ? building.GetString() ?? "NextAI Building" : "NextAI Building";
        var plans = new List<(string Id, string Name, double ElevationMm, FloorPlanSpec Spec)>();
        var levelIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var levelNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        double cumulativeElevation = 0;
        foreach (JsonElement item in levels.EnumerateArray())
        {
            string levelId = item.GetProperty("level_id").GetString() ?? "";
            string levelName = item.GetProperty("level_name").GetString() ?? "";
            if (string.IsNullOrWhiteSpace(levelId) || string.IsNullOrWhiteSpace(levelName) || !levelIds.Add(levelId) || !levelNames.Add(levelName))
                throw new InvalidOperationException("Every Revit storey must have a unique level_id and level_name.");
            if (!item.TryGetProperty("floor_plan", out JsonElement planJson) || planJson.ValueKind != JsonValueKind.Object)
                throw new InvalidOperationException("Storey " + levelName + " requires its own floor_plan object.");
            FloorPlanSpec spec = FromContractJson(planJson.GetRawText());
            spec.LevelName = levelName;
            spec.BuildingName = buildingName + " — " + levelName;
            if (item.TryGetProperty("clear_ceiling_height_mm", out JsonElement clear) && clear.ValueKind == JsonValueKind.Number)
                spec.WallHeightMm = clear.GetDouble();
            double elevation = item.TryGetProperty("finished_floor_elevation_mm", out JsonElement datum) && datum.ValueKind == JsonValueKind.Number
                ? datum.GetDouble() : cumulativeElevation;
            if (item.TryGetProperty("floor_plate", out JsonElement plate) && plate.ValueKind == JsonValueKind.Object)
            {
                double plateWidth = plate.GetProperty("width_mm").GetDouble();
                double plateDepth = plate.GetProperty("depth_mm").GetDouble();
                if (Math.Abs(spec.WidthMm - plateWidth) > 1.0 || Math.Abs(spec.DepthMm - plateDepth) > 1.0)
                    throw new InvalidOperationException("Revit storey " + levelName + " floor_plan envelope must match its independent floor_plate.");
            }
            double floorToFloor = item.TryGetProperty("floor_to_floor_height_mm", out JsonElement f2f) && f2f.ValueKind == JsonValueKind.Number
                ? f2f.GetDouble() : spec.WallHeightMm + 300;
            if (double.IsNaN(elevation) || double.IsInfinity(elevation) || double.IsNaN(floorToFloor) || double.IsInfinity(floorToFloor) || floorToFloor < 2000)
                throw new InvalidOperationException("Revit storey elevations and floor-to-floor heights must be finite and valid.");
            plans.Add((levelId, levelName, elevation, spec));
            cumulativeElevation = elevation + floorToFloor;
        }
        var receipts = new List<IReadOnlyDictionary<string, object>>();
        using TransactionGroup group = new(doc, "NextAI: create coordinated multi-storey building plans");
        group.Start();
        try
        {
            using (Transaction createLevels = new(doc, "NextAI: create missing building levels"))
            {
                createLevels.Start();
                foreach (var plan in plans)
                {
                    Level existing = new FilteredElementCollector(doc).OfClass(typeof(Level)).Cast<Level>()
                        .FirstOrDefault(level => string.Equals(level.Name, plan.Name, StringComparison.OrdinalIgnoreCase));
                    double target = ToInternal(plan.ElevationMm);
                    if (existing != null)
                    {
                        if (Math.Abs(existing.Elevation - target) > ToInternal(1.0))
                            throw new InvalidOperationException("Existing Revit level " + plan.Name + " is not at the requested finished-floor elevation.");
                    }
                    else
                    {
                        Level createdLevel = Level.Create(doc, target);
                        createdLevel.Name = plan.Name;
                    }
                }
                createLevels.Commit();
            }
            foreach (var plan in plans)
                receipts.Add(Build(uiapp, plan.Spec, userApproved: true));
            group.Assimilate();
        }
        catch
        {
            if (group.GetStatus() == TransactionStatus.Started) group.RollBack();
            throw;
        }
        return new Dictionary<string, object>
        {
            ["status"] = "succeeded",
            ["host"] = "revit",
            ["document"] = doc.Title,
            ["level_count"] = receipts.Count,
            ["levels"] = receipts,
            ["wall_count"] = receipts.Sum(receipt => ((List<string>)receipt["wall_element_ids"]).Count),
            ["room_count"] = receipts.Sum(receipt => Convert.ToInt32(receipt["room_count"])),
            ["layout"] = "native Revit walls and bounded rooms on independent project levels with one plan view per level",
            ["save_reopen"] = "not_performed"
        };
    }

    private static void Validate(FloorPlanSpec spec)
    {
        if (spec == null) throw new ArgumentNullException(nameof(spec));
        if (spec.WidthMm < 1_500 || spec.WidthMm > 100_000 || spec.DepthMm < 1_500 || spec.DepthMm > 100_000)
            throw new ArgumentOutOfRangeException(nameof(spec), "Building width and depth must be 1,500–100,000 mm.");
        if (spec.WallThicknessMm < 50 || spec.WallThicknessMm > 1_000 || spec.WallHeightMm < 2_000 || spec.WallHeightMm > 10_000)
            throw new ArgumentOutOfRangeException(nameof(spec), "Wall dimensions are outside the allowed ranges.");
        if (spec.Rooms == null || spec.Rooms.Count == 0 || spec.Rooms.Count > 500)
            throw new ArgumentException("The plan must contain 1–500 rooms.");
        var ids = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        for (int i = 0; i < spec.Rooms.Count; i++)
        {
            RoomSpec room = spec.Rooms[i];
            if (room == null || string.IsNullOrWhiteSpace(room.Id) || string.IsNullOrWhiteSpace(room.Name) || !ids.Add(room.Id))
                throw new ArgumentException($"Room {i + 1} needs a unique ID and name.");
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

    private static WallType CreateWallType(Document doc, double requestedThicknessMm)
    {
        WallType source = new FilteredElementCollector(doc).OfClass(typeof(WallType)).Cast<WallType>()
            .Where(item => item.Kind == WallKind.Basic)
            .OrderBy(item => Math.Abs(UnitUtils.ConvertFromInternalUnits(item.Width, UnitTypeId.Millimeters) - requestedThicknessMm))
            .FirstOrDefault()
            ?? throw new InvalidOperationException("No basic Revit wall type is loaded in this project.");

        double requestedWidth = ToInternal(requestedThicknessMm);
        CompoundStructure structure = source.GetCompoundStructure();
        if (structure == null || structure.LayerCount == 0 || structure.IsVerticallyCompound)
            throw new InvalidOperationException("The selected Revit wall type has no editable, non-vertically-compound layer structure.");

        double existingWidth = structure.GetWidth();
        if (existingWidth <= 0)
            throw new InvalidOperationException("The selected Revit wall type has zero total layer width.");

        WallType duplicate = (WallType)source.Duplicate(
            "NextAI " + requestedThicknessMm.ToString("0.##", System.Globalization.CultureInfo.InvariantCulture) +
            " mm " + Guid.NewGuid().ToString("N").Substring(0, 6));
        for (int layerIndex = 0; layerIndex < structure.LayerCount; layerIndex++)
        {
            double layerWidth = structure.GetLayerWidth(layerIndex);
            if (layerWidth > 1e-9)
                structure.SetLayerWidth(layerIndex, requestedWidth * layerWidth / existingWidth);
        }
        duplicate.SetCompoundStructure(structure);
        if (Math.Abs(duplicate.Width - requestedWidth) > ToInternal(1.0))
            throw new InvalidOperationException("Revit could not produce the requested wall thickness within 1 mm.");
        return duplicate;
    }

    private static double ToInternal(double millimetres) =>
        UnitUtils.ConvertToInternalUnits(millimetres, UnitTypeId.Millimeters);

    private static Level ResolveLevel(Document doc, string requested)
    {
        IEnumerable<Level> levels = new FilteredElementCollector(doc).OfClass(typeof(Level)).Cast<Level>();
        if (!string.IsNullOrWhiteSpace(requested))
        {
            Level match = levels.FirstOrDefault(level => string.Equals(level.Name, requested, StringComparison.OrdinalIgnoreCase));
            if (match != null) return match;
        }
        return levels.OrderBy(level => level.Elevation).FirstOrDefault()
            ?? throw new InvalidOperationException("The Revit project has no Level. Create a level before generating a floor plan.");
    }

    private static ViewPlan ResolvePlanView(Document doc, Level level)
    {
        ViewPlan existing = new FilteredElementCollector(doc).OfClass(typeof(ViewPlan)).Cast<ViewPlan>()
            .FirstOrDefault(view => !view.IsTemplate && view.GenLevel?.Id == level.Id);
        if (existing != null) return existing;
        ViewFamilyType type = new FilteredElementCollector(doc).OfClass(typeof(ViewFamilyType)).Cast<ViewFamilyType>()
            .FirstOrDefault(item => item.ViewFamily == ViewFamily.FloorPlan)
            ?? throw new InvalidOperationException("The Revit project has no Floor Plan view type.");
        return ViewPlan.Create(doc, type.Id, level.Id);
    }

    private static IEnumerable<Segment> GetSegments(FloorPlanSpec spec, double z)
    {
        var raw = new Dictionary<string, Segment>(StringComparer.Ordinal);
        void Add(double x1, double y1, double x2, double y2)
        {
            if (Math.Abs(x1 - x2) < 0.001 && Math.Abs(y1 - y2) < 0.001) return;
            string a = $"{x1:0.###},{y1:0.###}";
            string b = $"{x2:0.###},{y2:0.###}";
            string key = string.CompareOrdinal(a, b) <= 0 ? a + "|" + b : b + "|" + a;
            if (!raw.ContainsKey(key))
                raw[key] = new Segment(new XYZ(ToInternal(x1), ToInternal(y1), z),
                                       new XYZ(ToInternal(x2), ToInternal(y2), z));
        }

        Add(0, 0, spec.WidthMm, 0);
        Add(spec.WidthMm, 0, spec.WidthMm, spec.DepthMm);
        Add(spec.WidthMm, spec.DepthMm, 0, spec.DepthMm);
        Add(0, spec.DepthMm, 0, 0);
        foreach (RoomSpec room in spec.Rooms)
        {
            AddInterior(room.XMm, room.YMm, room.XMm + room.WidthMm, room.YMm, spec, Add);
            AddInterior(room.XMm + room.WidthMm, room.YMm, room.XMm + room.WidthMm, room.YMm + room.DepthMm, spec, Add);
            AddInterior(room.XMm + room.WidthMm, room.YMm + room.DepthMm, room.XMm, room.YMm + room.DepthMm, spec, Add);
            AddInterior(room.XMm, room.YMm + room.DepthMm, room.XMm, room.YMm, spec, Add);
        }
        return raw.Values;
    }

    private static void AddInterior(double x1, double y1, double x2, double y2, FloorPlanSpec spec, Action<double, double, double, double> add)
    {
        bool perimeter = (Math.Abs(y1) < 0.001 && Math.Abs(y2) < 0.001) ||
                         (Math.Abs(y1 - spec.DepthMm) < 0.001 && Math.Abs(y2 - spec.DepthMm) < 0.001) ||
                         (Math.Abs(x1) < 0.001 && Math.Abs(x2) < 0.001) ||
                         (Math.Abs(x1 - spec.WidthMm) < 0.001 && Math.Abs(x2 - spec.WidthMm) < 0.001);
        if (!perimeter) add(x1, y1, x2, y2);
    }
}
