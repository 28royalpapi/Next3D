using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Architecture;
using Autodesk.Revit.UI;
using Autodesk.Revit.DB.Structure;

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
        public double OffsetXMm { get; set; }
        public double OffsetYMm { get; set; }
        public List<RoomSpec> Rooms { get; set; } = new();
        public List<OpeningSpec> Openings { get; set; } = new();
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

    public sealed class OpeningSpec
    {
        public string Id { get; set; } = "";
        public string Kind { get; set; } = "";
        public string RoomId { get; set; } = "";
        public string Wall { get; set; } = "";
        public double OffsetMm { get; set; }
        public double WidthMm { get; set; }
        public double HeightMm { get; set; }
        public double SillHeightMm { get; set; }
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
        if (root.TryGetProperty("openings", out JsonElement openings) &&
            openings.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement opening in openings.EnumerateArray())
            {
                spec.Openings.Add(new OpeningSpec
                {
                    Id = opening.GetProperty("id").GetString() ?? "",
                    Kind = opening.GetProperty("kind").GetString() ?? "",
                    RoomId = opening.GetProperty("room_id").GetString() ?? "",
                    Wall = opening.GetProperty("wall").GetString() ?? "",
                    OffsetMm = opening.GetProperty("offset_mm").GetDouble(),
                    WidthMm = opening.GetProperty("width_mm").GetDouble(),
                    HeightMm = opening.GetProperty("height_mm").GetDouble(),
                    SillHeightMm = opening.GetProperty("sill_height_mm").GetDouble()
                });
            }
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
        foreach (string kind in spec.Openings.Select(item => item.Kind).Distinct(StringComparer.OrdinalIgnoreCase))
        {
            BuiltInCategory category = string.Equals(kind, "door", StringComparison.OrdinalIgnoreCase)
                ? BuiltInCategory.OST_Doors : BuiltInCategory.OST_Windows;
            if (!new FilteredElementCollector(doc).OfClass(typeof(FamilySymbol))
                .OfCategory(category).WhereElementIsElementType().Any())
                throw new InvalidOperationException(
                    $"The Revit project has no loaded {kind} family type. Load a compatible native {kind} family before asking NextAI to place it; no project geometry has been changed.");
        }

        var createdWallIds = new List<string>();
        var createdOpeningIds = new List<string>();
        var roomIds = new List<string>();
        var wallSegments = new List<(Segment Segment, Wall Wall)>();
        var createdRooms = new List<KeyValuePair<RoomSpec, Room>>();
        var roomAreas = new Dictionary<string, double>(StringComparer.Ordinal);
        var roomAreasById = new Dictionary<string, double>(StringComparer.Ordinal);
        var roomAreaMeasurements = new List<Dictionary<string, object>>();
        var roomTagIds = new List<string>();
        var roomAreaAnnotationIds = new List<string>();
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
                    wallSegments.Add((segment, wall));
                }

                doc.Regenerate();
                foreach (RoomSpec roomSpec in spec.Rooms)
                {
                    double cx = ToInternal(spec.OffsetXMm + roomSpec.XMm + roomSpec.WidthMm / 2.0);
                    double cy = ToInternal(spec.OffsetYMm + roomSpec.YMm + roomSpec.DepthMm / 2.0);
                    Room room = doc.Create.NewRoom(level, new UV(cx, cy));
                    if (room == null)
                        throw new InvalidOperationException($"Revit could not create room '{roomSpec.Name}'.");
                    room.Name = roomSpec.Name;
                    doc.Regenerate();
                    if (room.Area <= 1e-8)
                        throw new InvalidOperationException(
                            $"Room '{roomSpec.Name}' has no valid closed room boundary in Revit. The transaction will be rolled back.");

                    // Read the host-computed Room.Area only after Revit has
                    // regenerated its actual spatial boundary. Keep it separate
                    // from the rectangular room-program allocation area.
                    IList<IList<BoundarySegment>> boundaryLoops =
                        room.GetBoundarySegments(new SpatialElementBoundaryOptions());
                    if (boundaryLoops == null || boundaryLoops.Count == 0 ||
                        boundaryLoops.Any(loop => loop == null || loop.Count < 3))
                        throw new InvalidOperationException(
                            $"Room '{roomSpec.Name}' has no readable closed native boundary loops. The transaction will be rolled back.");

                    double nativeAreaM2 = UnitUtils.ConvertFromInternalUnits(room.Area, UnitTypeId.SquareMeters);
                    double allocatedAreaM2 = roomSpec.WidthMm * roomSpec.DepthMm / 1_000_000.0;
                    string roomElementId = room.Id.ToString();
                    string measuredAreaText = nativeAreaM2.ToString("0.000", System.Globalization.CultureInfo.InvariantCulture);
                    string allocatedAreaText = allocatedAreaM2.ToString("0.000", System.Globalization.CultureInfo.InvariantCulture);
                    string measurementReference = "Revit Room.Area after Regenerate with closed SpatialElementBoundaryOptions loops";
                    var boundaryElementIds = boundaryLoops
                        .SelectMany(loop => loop)
                        .Select(segment => segment.ElementId.ToString())
                        .Distinct(StringComparer.Ordinal)
                        .ToArray();

                    roomIds.Add(roomElementId);
                    roomAreas[roomSpec.Name] = Math.Round(nativeAreaM2, 3);
                    roomAreasById[roomSpec.Id] = Math.Round(nativeAreaM2, 3);
                    roomAreaMeasurements.Add(new Dictionary<string, object>
                    {
                        ["host_id"] = "revit",
                        ["room_id"] = roomSpec.Id,
                        ["native_element_id"] = roomElementId,
                        ["native_boundary_references"] = boundaryElementIds,
                        ["allocated_rectangle_area_m2"] = Math.Round(allocatedAreaM2, 3),
                        ["native_net_area_m2"] = Math.Round(nativeAreaM2, 3),
                        ["native_net_area_status"] = "verified_from_native_host",
                        ["measurement_basis"] = "native_revit_room_area_from_closed_room_boundaries",
                        ["boundary_loop_count"] = boundaryLoops.Count,
                        ["boundary_segment_count"] = boundaryLoops.Sum(loop => loop.Count),
                        ["boundary_element_ids"] = boundaryElementIds,
                        ["measurement_reference"] = measurementReference,
                        ["native_area_value"] = measuredAreaText,
                        ["allocated_area_value"] = allocatedAreaText
                    });
                    createdRooms.Add(new KeyValuePair<RoomSpec, Room>(roomSpec, room));
                }


                foreach (OpeningSpec opening in spec.Openings)
                {
                    RoomSpec room = spec.Rooms.First(item =>
                        string.Equals(item.Id, opening.RoomId, StringComparison.OrdinalIgnoreCase));
                    Wall host = FindOpeningHost(wallSegments, spec, room, opening);
                    FamilySymbol symbol = CreateOpeningFamilySymbol(
                        doc, opening.Kind, opening.WidthMm, opening.HeightMm);
                    if (!symbol.IsActive)
                        symbol.Activate();
                    doc.Regenerate();
                    double xMm = spec.OffsetXMm + room.XMm;
                    double yMm = spec.OffsetYMm + room.YMm;
                    if (opening.Wall is "north" or "south")
                    {
                        xMm += opening.OffsetMm + opening.WidthMm / 2.0;
                        yMm += opening.Wall == "north" ? room.DepthMm : 0.0;
                    }
                    else
                    {
                        xMm += opening.Wall == "east" ? room.WidthMm : 0.0;
                        yMm += opening.OffsetMm + opening.WidthMm / 2.0;
                    }
                    double zMm = level.Elevation * 304.8 + opening.SillHeightMm;
                    XYZ position = new(ToInternal(xMm), ToInternal(yMm), ToInternal(zMm));
                    FamilyInstance instance = doc.Create.NewFamilyInstance(
                        position, symbol, host, level, StructuralType.NonStructural);
                    if (instance == null || instance.Host == null || instance.Host.Id != host.Id)
                        throw new InvalidOperationException(
                            $"Revit did not create hosted {opening.Kind} '{opening.Id}' on its validated wall.");
                    createdOpeningIds.Add(instance.Id.ToString());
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
                        double cx = ToInternal(spec.OffsetXMm + roomSpec.XMm + roomSpec.WidthMm / 2.0);
                        double cy = ToInternal(spec.OffsetYMm + roomSpec.YMm + roomSpec.DepthMm / 2.0);
                        RoomTag tag = doc.Create.NewRoomTag(new LinkElementId(room.Id), new UV(cx, cy), planView.Id);
                        if (tag == null)
                            throw new InvalidOperationException($"Revit could not place a tag for room '{roomSpec.Name}'.");
                        roomTagIds.Add(tag.Id.ToString());
                    }
                }

                // Room Tag families are project-configurable and may omit an Area label.
                // Create an explicit view-specific note from the bounded native Room.Area
                // so every room visibly reports its measured square metres.
                TextNoteType areaNoteType = new FilteredElementCollector(doc)
                    .OfClass(typeof(TextNoteType))
                    .Cast<TextNoteType>()
                    .FirstOrDefault();
                if (areaNoteType == null)
                    throw new InvalidOperationException("Revit has no TextNoteType available for explicit room-area labels.");
                foreach (KeyValuePair<RoomSpec, Room> createdRoom in createdRooms)
                {
                    RoomSpec roomSpec = createdRoom.Key;
                    Room room = createdRoom.Value;
                    double areaM2 = UnitUtils.ConvertFromInternalUnits(room.Area, UnitTypeId.SquareMeters);
                    string areaText = areaM2.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture);
                    string noteText = hasRoomTagType
                        ? $"AREA: {areaText} m²"
                        : $"{roomSpec.Name} — AREA: {areaText} m²";
                    double cx = ToInternal(spec.OffsetXMm + roomSpec.XMm + roomSpec.WidthMm / 2.0);
                    double cy = ToInternal(spec.OffsetYMm + roomSpec.YMm + roomSpec.DepthMm / 2.0);
                    double offsetMm = Math.Min(250.0, Math.Max(100.0, roomSpec.DepthMm * 0.12));
                    XYZ annotationPosition = new(cx, cy - ToInternal(offsetMm), level.Elevation);
                    TextNote areaNote = TextNote.Create(doc, planView.Id, annotationPosition, noteText, areaNoteType.Id);
                    areaNote.Width = ToInternal(Math.Max(450.0, Math.Min(1200.0, roomSpec.WidthMm - 100.0)));
                    roomAreaAnnotationIds.Add(areaNote.Id.ToString());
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
            ["opening_element_ids"] = createdOpeningIds,
            ["door_count"] = spec.Openings.Count(item => string.Equals(item.Kind, "door", StringComparison.OrdinalIgnoreCase)),
            ["window_count"] = spec.Openings.Count(item => string.Equals(item.Kind, "window", StringComparison.OrdinalIgnoreCase)),
            ["room_element_ids"] = roomIds,
            ["room_tag_element_ids"] = roomTagIds,
            ["room_area_annotation_element_ids"] = roomAreaAnnotationIds,
            ["room_areas_m2"] = roomAreas,
            ["allocated_room_areas_m2"] = spec.Rooms.ToDictionary(
                room => room.Id,
                room => Math.Round(room.WidthMm * room.DepthMm / 1_000_000.0, 3),
                StringComparer.Ordinal),
            ["room_areas_m2_by_room_id"] = roomAreasById,
            ["room_area_measurements"] = roomAreaMeasurements,
            ["room_area_measurement_basis"] = "native_revit_room_area_from_closed_room_boundaries",
            ["room_area_measurement_status"] = "verified_from_native_host",
            ["host_id"] = "revit",
            ["room_count"] = roomIds.Count,
            ["warnings"] = warnings,
            ["wall_type"] = wallType.Name,
            ["requested_wall_thickness_mm"] = spec.WallThicknessMm,
            ["units"] = "mm",
            ["deliverable"] = "native Revit walls, bounded Rooms, Room Tags and hosted opening families",
            ["roof_status"] = "not_generated_by_current_revit_floor_plan_builder",
            ["elevation_status"] = "not_generated_by_current_revit_floor_plan_builder",
            ["building_package_status"] = "native_architectural_floor_plan_only",
            ["save_reopen"] = "not_performed",
            ["limitations"] = new[] { "The current Revit floor-plan operation does not create roof geometry or elevation sheets." }
        };
    }

    public static IReadOnlyDictionary<string, object> BuildMultiStorey(
        UIApplication uiapp, string json, bool userApproved,
        string parentRequestId = "", string parentOperationId = "")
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
        var plans = new List<(string Id, string Name, double ElevationMm, double SlabThicknessMm, FloorPlanSpec Spec)>();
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
            if (item.TryGetProperty("floor_plate", out JsonElement levelPlate) && levelPlate.ValueKind == JsonValueKind.Object)
            {
                spec.OffsetXMm = levelPlate.GetProperty("x_mm").GetDouble();
                spec.OffsetYMm = levelPlate.GetProperty("y_mm").GetDouble();
            }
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
            double slabThickness = item.TryGetProperty("slab_thickness_mm", out JsonElement slabNode) && slabNode.ValueKind == JsonValueKind.Number
                ? slabNode.GetDouble() : 150.0;
            if (double.IsNaN(slabThickness) || double.IsInfinity(slabThickness) || slabThickness < 100 || slabThickness > 1500)
                throw new InvalidOperationException("Revit storey " + levelName + " slab thickness must be 100–1,500 mm.");
            plans.Add((levelId, levelName, elevation, slabThickness, spec));
            cumulativeElevation = elevation + floorToFloor;
        }
        var receipts = new List<IReadOnlyDictionary<string, object>>();
        var stairReceipts = new List<Dictionary<string, object>>();
        // Keep final receipt state outside the TransactionGroup try block so it
        // remains in scope after successful assimilation and before serialization.
        var slabReceipts = new List<Dictionary<string, object>>();
        var roofReceipt = new Dictionary<string, object>();
        JsonElement designIntent = root.TryGetProperty("three_dimensional_intent", out JsonElement designNode)
            ? designNode : default;
        string designMode = designIntent.ValueKind == JsonValueKind.Object &&
            designIntent.TryGetProperty("mode", out JsonElement modeNode)
            ? modeNode.GetString() ?? "two_dimensional_drawing" : "two_dimensional_drawing";
        bool createThreeDimensionalShell = designMode == "three_dimensional_massing";
        bool createNativeThreeDimensionalStairs =
            (designMode is "three_dimensional_massing" or "native_parametric_model") &&
            designIntent.TryGetProperty("objects", out JsonElement requestedThreeDimensionalObjects) &&
            requestedThreeDimensionalObjects.ValueKind == JsonValueKind.Array &&
            requestedThreeDimensionalObjects.EnumerateArray().Any(item => item.GetString() == "stairs");
        JsonElement staircases = root.GetProperty("staircases");
        if (staircases.ValueKind != JsonValueKind.Array)
            throw new InvalidOperationException("Revit multi-storey staircases must be an array.");
        if (createNativeThreeDimensionalStairs)
        {
            if (staircases.GetArrayLength() == 0)
                throw new InvalidOperationException("Native 3D stair intent requires at least one explicit staircase route.");
            foreach (JsonElement stair in staircases.EnumerateArray())
            {
                if (!stair.TryGetProperty("riser_count", out JsonElement riserCountNode) ||
                    riserCountNode.ValueKind != JsonValueKind.Number ||
                    !riserCountNode.TryGetInt32(out int requestedRiserCount) ||
                    requestedRiserCount < 2 || requestedRiserCount > 80)
                    throw new InvalidOperationException(
                        "Native 3D Revit stairs require an explicitly reviewed integer riser_count (2–80); no riser count is guessed.");
                string stairType = stair.TryGetProperty("type", out JsonElement typeNode) ? typeNode.GetString() ?? "" : "";
                if (stairType is not ("straight" or "dog_leg" or "half_turn"))
                    throw new InvalidOperationException(
                        "Native 3D Revit stairs currently support straight, dog_leg or half_turn; unsupported stair shapes must be clarified rather than approximated.");
                if (stairType is "dog_leg" or "half_turn")
                {
                    if (requestedRiserCount < 4 || requestedRiserCount % 2 != 0)
                        throw new InvalidOperationException(
                            "A native Revit half-turn/dog-leg stair requires an explicitly reviewed even riser_count of at least four.");
                    if (!stair.TryGetProperty("landing_gap_mm", out JsonElement gapNode) ||
                        gapNode.ValueKind != JsonValueKind.Number)
                        throw new InvalidOperationException(
                            "Native Revit dog-leg/half-turn stairs require an explicit landing_gap_mm; no gap is assumed.");
                }
                if (!stair.TryGetProperty("stairwell_rect", out JsonElement footprintNode) ||
                    footprintNode.ValueKind != JsonValueKind.Object ||
                    !stair.TryGetProperty("clear_width_mm", out JsonElement clearWidthNode) ||
                    clearWidthNode.ValueKind != JsonValueKind.Number ||
                    !stair.TryGetProperty("tread_depth_mm", out JsonElement treadDepthNode) ||
                    treadDepthNode.ValueKind != JsonValueKind.Number)
                    throw new InvalidOperationException(
                        "Native 3D Revit stairs require explicit stairwell_rect, clear_width_mm and tread_depth_mm dimensions.");
                if (!stair.TryGetProperty("source_level_id", out _) ||
                    !stair.TryGetProperty("upper_level_id", out _))
                    throw new InvalidOperationException(
                        "Native 3D Revit stairs require exact source_level_id and upper_level_id references.");
            }
        }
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

            if (createThreeDimensionalShell)
            {
                using (Transaction shellTransaction = new(doc, "NextAI: create Revit floor slabs, openings and roof"))
                {
                    shellTransaction.Start();
                    try
                    {
                        foreach (var plan in plans)
                        {
                            Level level = ResolveLevel(doc, plan.Name);
                            FloorType slabType = CreateFloorType(doc, plan.SlabThicknessMm);
                            Floor slab = CreateNativeFloorSlab(doc, level, slabType, plan.Spec);
                            var openingIds = new List<string>();

                            if (root.TryGetProperty("voids", out JsonElement globalVoids) &&
                                globalVoids.ValueKind == JsonValueKind.Array)
                            {
                                foreach (JsonElement voidItem in globalVoids.EnumerateArray())
                                {
                                    if (!string.Equals(voidItem.GetProperty("upper_level_id").GetString(), plan.Id,
                                        StringComparison.OrdinalIgnoreCase))
                                        continue;
                                    JsonElement rect = voidItem.GetProperty("rect");
                                    openingIds.Add(CreateFloorSlabOpening(doc, slab, level, rect,
                                        plan.Spec.OffsetXMm, plan.Spec.OffsetYMm, plan.Spec.WidthMm, plan.Spec.DepthMm));
                                }
                            }
                            if (root.TryGetProperty("staircases", out JsonElement stairOpenings) &&
                                stairOpenings.ValueKind == JsonValueKind.Array)
                            {
                                foreach (JsonElement stair in stairOpenings.EnumerateArray())
                                {
                                    if (!string.Equals(stair.GetProperty("upper_level_id").GetString(), plan.Id,
                                        StringComparison.OrdinalIgnoreCase))
                                        continue;
                                    JsonElement rect = stair.GetProperty("slab_opening_rect");
                                    openingIds.Add(CreateFloorSlabOpening(doc, slab, level, rect,
                                        plan.Spec.OffsetXMm, plan.Spec.OffsetYMm, plan.Spec.WidthMm, plan.Spec.DepthMm));
                                }
                            }

                            doc.Regenerate();
                            if (doc.GetElement(slab.Id) is not Floor persistedSlab ||
                                persistedSlab.get_BoundingBox(null) is null)
                                throw new InvalidOperationException("Revit did not retain the native floor slab for " + plan.Name + ".");
                            slabReceipts.Add(new Dictionary<string, object>
                            {
                                ["level_id"] = plan.Id,
                                ["level_name"] = plan.Name,
                                ["floor_element_id"] = slab.Id.ToString(),
                                ["floor_type"] = slabType.Name,
                                ["slab_thickness_mm"] = plan.SlabThicknessMm,
                                ["opening_element_ids"] = openingIds,
                                ["native_slab_read_back"] = true,
                                ["native_openings_created"] = openingIds.Count
                            });
                        }

                        JsonElement roofSpec = root.TryGetProperty("roof", out JsonElement roofNode)
                            ? roofNode : default;
                        if (roofSpec.ValueKind == JsonValueKind.Object &&
                            designIntent.ValueKind == JsonValueKind.Object &&
                            designIntent.TryGetProperty("objects", out JsonElement requestedObjects) &&
                            requestedObjects.ValueKind == JsonValueKind.Array &&
                            requestedObjects.EnumerateArray().Any(item => item.GetString() == "roof"))
                        {
                            var top = plans.OrderBy(plan => plan.ElevationMm).Last();
                            Level topLevel = ResolveLevel(doc, top.Name);
                            roofReceipt = CreateNativeFootprintRoof(doc, topLevel, top.Spec, roofSpec);
                        }
                        doc.Regenerate();
                        shellTransaction.Commit();
                    }
                    catch
                    {
                        if (shellTransaction.GetStatus() == TransactionStatus.Started)
                            shellTransaction.RollBack();
                        throw;
                    }
                }
            }

            foreach (JsonElement stair in staircases.EnumerateArray())
            {
                string sourceId = stair.GetProperty("source_level_id").GetString() ?? "";
                string upperId = stair.GetProperty("upper_level_id").GetString() ?? "";
                JsonElement sourceLevelData = levels.EnumerateArray().First(item =>
                    string.Equals(item.GetProperty("level_id").GetString(), sourceId, StringComparison.OrdinalIgnoreCase));
                JsonElement upperLevelData = levels.EnumerateArray().First(item =>
                    string.Equals(item.GetProperty("level_id").GetString(), upperId, StringComparison.OrdinalIgnoreCase));
                double riseMm = sourceLevelData.GetProperty("floor_to_floor_height_mm").GetDouble();
                string sourceLevelName = sourceLevelData.GetProperty("level_name").GetString() ?? "";
                string upperLevelName = upperLevelData.GetProperty("level_name").GetString() ?? "";
                Level sourceLevel = ResolveLevel(doc, sourceLevelName);
                Level upperLevel = ResolveLevel(doc, upperLevelName);
                if (upperLevel.Elevation <= sourceLevel.Elevation + 1e-6)
                    throw new InvalidOperationException("A Revit staircase upper level must be above its source level.");

                JsonElement nativeStairReceipt = default;
                string nativeStairElementId = "";
                string nativeStairUniqueId = "";
                if (createNativeThreeDimensionalStairs)
                {
                    JsonElement rect = stair.GetProperty("stairwell_rect");
                    double width = rect.GetProperty("width_mm").GetDouble();
                    double depth = rect.GetProperty("depth_mm").GetDouble();
                    int rotationDegrees = width >= depth ? 0 : 90;
                    string requestedType = stair.GetProperty("type").GetString() ?? "";
                    string nativeShape = requestedType == "half_turn" ? "dog_leg" : requestedType;
                    double landingGap = stair.TryGetProperty("landing_gap_mm", out JsonElement gapNode)
                        ? gapNode.GetDouble() : 0;
                    string argumentsJson = JsonSerializer.Serialize(new
                    {
                        base_level_id = sourceLevel.Id.ToString(),
                        top_level_id = upperLevel.Id.ToString(),
                        shape = nativeShape,
                        footprint_mm = new
                        {
                            x_mm = rect.GetProperty("x_mm").GetDouble(),
                            y_mm = rect.GetProperty("y_mm").GetDouble(),
                            width_mm = width,
                            depth_mm = depth
                        },
                        run_width_mm = stair.GetProperty("clear_width_mm").GetDouble(),
                        tread_depth_mm = stair.GetProperty("tread_depth_mm").GetDouble(),
                        riser_count = stair.GetProperty("riser_count").GetInt32(),
                        landing_gap_mm = landingGap,
                        rotation_degrees = rotationDegrees,
                        coordinate_system = "project_internal_origin"
                    });
                    using JsonDocument nativeArguments = JsonDocument.Parse(argumentsJson);
                    string nativeRequestId = Guid.NewGuid().ToString("N");
                    string nativeOperationId = Guid.NewGuid().ToString("N");
                    string nativeReceiptJson = RevitNativeToolDispatcher.CreateApprovedMultiStoreyStair(
                        uiapp, doc, nativeRequestId, nativeOperationId, nativeArguments.RootElement);
                    using JsonDocument parsedNativeReceipt = JsonDocument.Parse(nativeReceiptJson);
                    JsonElement nativeRoot = parsedNativeReceipt.RootElement;
                    if (!nativeRoot.TryGetProperty("status", out JsonElement nativeStatus) ||
                        nativeStatus.GetString() != "succeeded" ||
                        !nativeRoot.TryGetProperty("verified", out JsonElement nativeVerified) ||
                        nativeVerified.ValueKind != JsonValueKind.True ||
                        !nativeRoot.TryGetProperty("native_object_ids", out JsonElement nativeIds) ||
                        nativeIds.ValueKind != JsonValueKind.Array || nativeIds.GetArrayLength() != 1 ||
                        !nativeRoot.TryGetProperty("native_unique_ids", out JsonElement nativeUniqueIds) ||
                        nativeUniqueIds.ValueKind != JsonValueKind.Array || nativeUniqueIds.GetArrayLength() != 1)
                        throw new InvalidOperationException(
                            "The native Revit stair builder did not return one verified parent stair and stable identity; the whole multi-storey group will roll back.");
                    nativeStairElementId = nativeIds[0].GetString() ?? "";
                    nativeStairUniqueId = nativeUniqueIds[0].GetString() ?? "";
                    nativeStairReceipt = nativeRoot.Clone();
                }

                var idsByLevel = new Dictionary<string, List<string>>(StringComparer.OrdinalIgnoreCase);
                using (Transaction stairDetailTransaction = new(doc, "NextAI: create coordinated stair plan details"))
                {
                    stairDetailTransaction.Start();
                    try
                    {
                        foreach (bool upper in new[] { false, true })
                        {
                            Level level = upper ? upperLevel : sourceLevel;
                            ViewPlan view = ResolvePlanView(doc, level);
                            List<string> ids = CreateStairPlanDetails(doc, view, level, stair, riseMm, upper);
                            idsByLevel[level.Name] = ids;
                        }
                        doc.Regenerate();
                        stairDetailTransaction.Commit();
                    }
                    catch
                    {
                        if (stairDetailTransaction.GetStatus() == TransactionStatus.Started)
                            stairDetailTransaction.RollBack();
                        throw;
                    }
                }

                stairReceipts.Add(new Dictionary<string, object>
                {
                    ["source_level_id"] = sourceId,
                    ["upper_level_id"] = upperId,
                    ["type"] = stair.GetProperty("type").GetString() ?? "",
                    ["detail_element_ids_by_level"] = idsByLevel,
                    ["detail_element_count"] = idsByLevel.Values.Sum(items => items.Count),
                    ["representation"] = createNativeThreeDimensionalStairs
                        ? "native_revit_parametric_stairs_runs_landings_plus_2d_plan_details"
                        : "native_revit_2d_detail_curves_on_both_connected_floor_plans",
                    ["three_dimensional_stair_element"] = createNativeThreeDimensionalStairs,
                    ["native_stair_element_id"] = nativeStairElementId,
                    ["native_stair_unique_id"] = nativeStairUniqueId,
                    ["native_stair_parent_request_id"] = parentRequestId,
                    ["native_stair_parent_operation_id"] = parentOperationId,
                    ["native_stair_receipt"] = nativeStairReceipt.ValueKind == JsonValueKind.Object
                        ? (object)nativeStairReceipt : null
                });
            }
            doc.Regenerate();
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
            ["opening_count"] = receipts.Sum(receipt => ((List<string>)receipt["opening_element_ids"]).Count),
            ["staircase_count"] = stairReceipts.Count,
            ["stair_detail_element_count"] = stairReceipts.Sum(item => Convert.ToInt32(item["detail_element_count"])),
            ["staircases"] = stairReceipts,
            ["stair_status"] = createNativeThreeDimensionalStairs
                ? "native_revit_parametric_stairs_runs_landings_and_2d_plan_details_created_and_read_back"
                : "native_2d_plan_detail_only_not_a_3d_revit_stair_element",
            ["slab_status"] = createThreeDimensionalShell
                ? "native_floor_slabs_created_and_read_back"
                : designMode == "two_dimensional_drawing"
                    ? "not_requested_in_two_dimensional_drawing_mode"
                    : "not_generated_in_native_parametric_mode",
            ["slabs"] = slabReceipts,
            ["roof_status"] = roofReceipt.Count > 0
                ? "native_footprint_roof_created_and_read_back"
                : createThreeDimensionalShell ? "not_requested_or_not_present" : "not_generated_in_current_mode",
            ["roof"] = roofReceipt,
            ["elevation_status"] = "not_generated_by_current_revit_multi_storey_builder",
            ["building_package_status"] = createThreeDimensionalShell
                ? (createNativeThreeDimensionalStairs
                    ? "native_levels_walls_rooms_openings_floor_slabs_slab_voids_roof_parametric_revit_stairs_and_2d_stair_details"
                    : "native_levels_walls_rooms_openings_floor_slabs_slab_voids_roof_and_2d_stair_details")
                : createNativeThreeDimensionalStairs
                    ? "native_levels_walls_rooms_openings_parametric_revit_stairs_without_floor_slab_roof_shell"
                    : "native_levels_walls_rooms_openings_and_2d_stair_details_only",
            ["layout"] = createThreeDimensionalShell && createNativeThreeDimensionalStairs
                ? "native Revit levels, walls, bounded rooms, hosted door/window family instances, floor slabs, slab openings, footprint roof, parametric stair runs/landings and coordinated 2D stair plan details"
                : createThreeDimensionalShell
                    ? "native Revit levels, walls, bounded rooms, hosted door/window family instances, floor slabs, slab openings, footprint roof and coordinated 2D stair plan details"
                    : createNativeThreeDimensionalStairs
                        ? "native Revit levels, walls, bounded rooms, hosted door/window family instances, parametric stair runs/landings and coordinated 2D stair plan details; no 3D floor-slab or roof shell is generated in native_parametric_model mode"
                        : "native Revit levels, walls, bounded rooms, hosted door/window family instances and coordinated 2D stair plan details; no 3D floor-slab or roof shell is generated",
            ["limitations"] = createNativeThreeDimensionalStairs
                ? (createThreeDimensionalShell
                    ? new[] { "Revit creates native parametric Stairs, StairsRun and StairsLanding elements; riser count and dog-leg landing gap are explicitly supplied, while Revit-generated landing geometry remains subject to the returned read-back.", "Building-code stair compliance is not certified by geometry creation.", "Combined front/rear/left/right elevation sheets are not generated by this builder." }
                    : new[] { "Revit creates native parametric Stairs, StairsRun and StairsLanding elements; riser count and dog-leg landing gap are explicitly supplied, while Revit-generated landing geometry remains subject to the returned read-back.", "This native_parametric_model path does not generate floor slabs, slab openings or roof shell geometry.", "Building-code stair compliance is not certified by geometry creation.", "Combined front/rear/left/right elevation sheets are not generated by this builder." })
                : new[] { "Stairs are native 2D detail curves on both connected floor plans, not a 3D Revit Stair element.", "Combined front/rear/left/right elevation sheets are not generated by this builder." },
            ["save_reopen"] = "not_performed"
        };
    }

    private static void Validate(FloorPlanSpec spec)
    {
        if (spec == null) throw new ArgumentNullException(nameof(spec));
        if (double.IsNaN(spec.OffsetXMm) || double.IsInfinity(spec.OffsetXMm) ||
            double.IsNaN(spec.OffsetYMm) || double.IsInfinity(spec.OffsetYMm) ||
            spec.OffsetXMm < 0 || spec.OffsetYMm < 0)
            throw new ArgumentOutOfRangeException(nameof(spec), "Revit floor-plate offsets must be finite non-negative millimetres.");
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
        var openingIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var openingIntervals = new List<(string RoomId, string Wall, double Start, double End, string Id)>();
        foreach (OpeningSpec opening in spec.Openings)
        {
            if (opening == null || string.IsNullOrWhiteSpace(opening.Id) || !openingIds.Add(opening.Id))
                throw new ArgumentException("Every Revit door/window must have a unique non-empty ID.");
            if (opening.Kind is not ("door" or "window"))
                throw new ArgumentException($"Opening '{opening.Id}' must be a door or window.");
            RoomSpec room = spec.Rooms.FirstOrDefault(item =>
                string.Equals(item.Id, opening.RoomId, StringComparison.OrdinalIgnoreCase))
                ?? throw new ArgumentException($"Opening '{opening.Id}' references an unknown room ID.");
            if (opening.Wall is not ("north" or "south" or "east" or "west"))
                throw new ArgumentException($"Opening '{opening.Id}' has an invalid room wall side.");
            double wallLength = opening.Wall is "north" or "south" ? room.WidthMm : room.DepthMm;
            if (double.IsNaN(opening.OffsetMm) || double.IsInfinity(opening.OffsetMm) ||
                double.IsNaN(opening.WidthMm) || double.IsInfinity(opening.WidthMm) ||
                double.IsNaN(opening.HeightMm) || double.IsInfinity(opening.HeightMm) ||
                double.IsNaN(opening.SillHeightMm) || double.IsInfinity(opening.SillHeightMm) ||
                opening.OffsetMm < 0 || opening.WidthMm < 300 || opening.WidthMm > 4000 ||
                opening.HeightMm < 300 || opening.HeightMm > 10000 ||
                opening.SillHeightMm < 0 || opening.OffsetMm + opening.WidthMm > wallLength + 1e-6 ||
                opening.SillHeightMm + opening.HeightMm > spec.WallHeightMm + 1e-6 ||
                (opening.Kind == "door" && Math.Abs(opening.SillHeightMm) > 1e-6))
                throw new ArgumentException($"Opening '{opening.Id}' does not fit its selected room wall or wall height.");
            foreach (var previous in openingIntervals)
            {
                if (previous.RoomId.Equals(opening.RoomId, StringComparison.OrdinalIgnoreCase) &&
                    previous.Wall == opening.Wall &&
                    Math.Min(previous.End, opening.OffsetMm + opening.WidthMm) -
                    Math.Max(previous.Start, opening.OffsetMm) > 1e-6)
                    throw new ArgumentException(
                        $"Revit openings '{previous.Id}' and '{opening.Id}' overlap on the same room wall.");
            }
            openingIntervals.Add((opening.RoomId, opening.Wall, opening.OffsetMm,
                opening.OffsetMm + opening.WidthMm, opening.Id));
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


    private static List<string> CreateStairPlanDetails(
        Document doc, ViewPlan view, Level level, JsonElement stair, double floorToFloorMm, bool upper)
    {
        string type = stair.GetProperty("type").GetString() ?? "";
        if (type is not ("straight" or "dog_leg" or "half_turn"))
            throw new InvalidOperationException(
                $"Revit currently creates native 2D plan details only for straight, dog_leg and half_turn stairs; '{type}' is not supported.");
        JsonElement rect = stair.GetProperty("stairwell_rect");
        double x = rect.GetProperty("x_mm").GetDouble();
        double y = rect.GetProperty("y_mm").GetDouble();
        double width = rect.GetProperty("width_mm").GetDouble();
        double depth = rect.GetProperty("depth_mm").GetDouble();
        double clearWidth = stair.GetProperty("clear_width_mm").GetDouble();
        double treadDepth = stair.GetProperty("tread_depth_mm").GetDouble();
        double landingDepth = stair.GetProperty("landing_depth_mm").GetDouble();
        if (floorToFloorMm < 2000 || floorToFloorMm > 20000 ||
            clearWidth < 800 || clearWidth > 3000 ||
            treadDepth < 230 || treadDepth > 400 ||
            landingDepth < 800 || landingDepth > 5000)
            throw new InvalidOperationException("The Revit staircase has invalid rise, width, tread or landing dimensions.");

        int risers = (int)Math.Ceiling(floorToFloorMm / 175.0);
        double riserHeight = floorToFloorMm / risers;
        if (riserHeight < 150 || riserHeight > 190)
            throw new InvalidOperationException(
                $"The requested floor-to-floor rise gives a {riserHeight:0.0} mm stair riser, outside the current 150–190 mm plan-design range.");
        int risersPerFlight = type == "straight" ? risers : (int)Math.Ceiling(risers / 2.0);
        int treadsPerFlight = Math.Max(1, risersPerFlight - 1);
        double run = treadsPerFlight * treadDepth;

        bool runAlongX = width >= depth;
        double runAvailable = runAlongX ? width : depth;
        double crossAvailable = runAlongX ? depth : width;
        double requiredCross = type == "straight" ? clearWidth : (2 * clearWidth + 100.0);
        if (run + landingDepth > runAvailable + 1e-6 || requiredCross > crossAvailable + 1e-6)
            throw new InvalidOperationException(
                $"The stairwell rectangle is too small for {type}: required run+landing {run + landingDepth:0} mm and cross width {requiredCross:0} mm, supplied {runAvailable:0} × {crossAvailable:0} mm.");

        double z = level.Elevation;
        var ids = new List<string>();
        void AddLine(double x1, double y1, double x2, double y2, string role)
        {
            XYZ a = new(ToInternal(x1), ToInternal(y1), z);
            XYZ b = new(ToInternal(x2), ToInternal(y2), z);
            DetailCurve curve = doc.Create.NewDetailCurve(view, Line.CreateBound(a, b));
            Parameter comments = curve.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS);
            if (comments != null && !comments.IsReadOnly)
                comments.Set($"NextAI stair detail | {type} | {(upper ? "upper" : "lower")} | {role}");
            ids.Add(curve.Id.ToString());
        }

        double runStartX = x, runStartY = y;
        double alongX = runAlongX ? 1.0 : 0.0;
        double alongY = runAlongX ? 0.0 : 1.0;
        double crossX = runAlongX ? 0.0 : 1.0;
        double crossY = runAlongX ? 1.0 : 0.0;
        double totalCross = type == "straight" ? clearWidth : 2 * clearWidth + 100.0;
        double runEnd = run;
        double stairWidthEnd = totalCross;

        // Native outline and the landing edge.
        AddLine(x, y, x + width, y, "well_boundary");
        AddLine(x + width, y, x + width, y + depth, "well_boundary");
        AddLine(x + width, y + depth, x, y + depth, "well_boundary");
        AddLine(x, y + depth, x, y, "well_boundary");

        void Point(double along, double cross, out double px, out double py)
        {
            px = runStartX + alongX * along + crossX * cross;
            py = runStartY + alongY * along + crossY * cross;
        }
        void AddFlight(double crossOffset, bool reverse, string flightName)
        {
            for (int i = 1; i <= treadsPerFlight; i++)
            {
                // A dog-leg/half-turn second flight returns in the opposite direction.
                double station = reverse ? run - i * treadDepth : i * treadDepth;
                Point(station, crossOffset, out double ax, out double ay);
                Point(station, crossOffset + clearWidth, out double bx, out double by);
                AddLine(ax, ay, bx, by, flightName + "_tread");
            }
            Point(0, crossOffset, out double fx1, out double fy1);
            Point(run, crossOffset, out double fx2, out double fy2);
            Point(0, crossOffset + clearWidth, out double sx1, out double sy1);
            Point(run, crossOffset + clearWidth, out double sx2, out double sy2);
            AddLine(fx1, fy1, fx2, fy2, flightName + "_edge");
            AddLine(sx1, sy1, sx2, sy2, flightName + "_edge");
            // Direction marker: a short centreline and two arrowhead strokes.
            Point(reverse ? run * 0.75 : run * 0.25, crossOffset + clearWidth / 2.0, out double cx, out double cy);
            double direction = reverse ? -1.0 : 1.0;
            Point(reverse ? run * 0.75 - 180 : run * 0.25 + 180, crossOffset + clearWidth / 2.0, out double tx, out double ty);
            AddLine(cx, cy, tx, ty, flightName + "_direction");
            Point((reverse ? run * 0.75 - 180 : run * 0.25 + 180) - direction * 70,
                crossOffset + clearWidth / 2.0 - 70, out double hx1, out double hy1);
            Point((reverse ? run * 0.75 - 180 : run * 0.25 + 180) - direction * 70,
                crossOffset + clearWidth / 2.0 + 70, out double hx2, out double hy2);
            AddLine(tx, ty, hx1, hy1, flightName + "_arrowhead");
            AddLine(tx, ty, hx2, hy2, flightName + "_arrowhead");
        }

        AddFlight(0, upper, "flight_1");
        if (type != "straight")
        {
            AddLine(
                runAlongX ? x : x,
                runAlongX ? y + clearWidth : y + clearWidth,
                runAlongX ? x + run : x + clearWidth,
                runAlongX ? y + clearWidth : y + run,
                "dog_leg_newel_or_flight_separator");
            AddFlight(clearWidth + 100.0, !upper, "flight_2");
            // The landing spans both parallel flights at the turnaround end.
            Point(run, 0, out double lx1, out double ly1);
            Point(run + landingDepth, 0, out double lx2, out double ly2);
            Point(run + landingDepth, totalCross, out double lx3, out double ly3);
            Point(run, totalCross, out double lx4, out double ly4);
            AddLine(lx1, ly1, lx2, ly2, "landing");
            AddLine(lx2, ly2, lx3, ly3, "landing");
            AddLine(lx3, ly3, lx4, ly4, "landing");
            AddLine(lx4, ly4, lx1, ly1, "landing");
        }
        else
        {
            Point(run, 0, out double lx1, out double ly1);
            Point(run + landingDepth, 0, out double lx2, out double ly2);
            Point(run + landingDepth, clearWidth, out double lx3, out double ly3);
            Point(run, clearWidth, out double lx4, out double ly4);
            AddLine(lx1, ly1, lx2, ly2, "landing");
            AddLine(lx2, ly2, lx3, ly3, "landing");
            AddLine(lx3, ly3, lx4, ly4, "landing");
        }
        return ids;
    }

    private static FloorType CreateFloorType(Document doc, double requestedThicknessMm)
    {
        FloorType source = new FilteredElementCollector(doc).OfClass(typeof(FloorType))
            .Cast<FloorType>()
            .Where(item => item.GetCompoundStructure() != null)
            .OrderBy(item => Math.Abs(item.GetCompoundStructure().GetWidth() - ToInternal(requestedThicknessMm)))
            .FirstOrDefault()
            ?? throw new InvalidOperationException("The Revit project has no floor type with an editable compound structure.");

        CompoundStructure structure = source.GetCompoundStructure();
        if (structure == null || structure.LayerCount == 0 || structure.IsVerticallyCompound)
            throw new InvalidOperationException("The selected Revit floor type has no editable horizontal compound structure.");
        double originalWidth = structure.GetWidth();
        if (originalWidth <= 1e-9)
            throw new InvalidOperationException("The selected Revit floor type has zero total layer thickness.");

        string typeName = "NextAI Floor " +
            requestedThicknessMm.ToString("0.##", System.Globalization.CultureInfo.InvariantCulture) +
            " mm " + Guid.NewGuid().ToString("N").Substring(0, 6);
        FloorType duplicate = (FloorType)source.Duplicate(typeName);
        double target = ToInternal(requestedThicknessMm);
        for (int i = 0; i < structure.LayerCount; i++)
        {
            double width = structure.GetLayerWidth(i);
            if (width > 1e-9)
                structure.SetLayerWidth(i, target * width / originalWidth);
        }
        duplicate.SetCompoundStructure(structure);
        double actual = duplicate.GetCompoundStructure().GetWidth();
        if (Math.Abs(actual - target) > ToInternal(1.0))
            throw new InvalidOperationException("Revit could not create the requested floor slab thickness within 1 mm.");
        return duplicate;
    }

    private static CurveArray CreateRectangleCurveArray(
        Autodesk.Revit.ApplicationServices.Application application,
        double xMm, double yMm, double widthMm, double depthMm, double elevationFeet)
    {
        if (widthMm < 900 || depthMm < 900 ||
            double.IsNaN(xMm) || double.IsInfinity(xMm) ||
            double.IsNaN(yMm) || double.IsInfinity(yMm) ||
            double.IsNaN(widthMm) || double.IsInfinity(widthMm) ||
            double.IsNaN(depthMm) || double.IsInfinity(depthMm))
            throw new InvalidOperationException("A Revit slab/roof rectangle must be finite and at least 900 mm in both directions.");

        double x0 = ToInternal(xMm);
        double y0 = ToInternal(yMm);
        double x1 = ToInternal(xMm + widthMm);
        double y1 = ToInternal(yMm + depthMm);
        CurveArray profile = application.Create.NewCurveArray();
        XYZ p0 = new(x0, y0, elevationFeet);
        XYZ p1 = new(x1, y0, elevationFeet);
        XYZ p2 = new(x1, y1, elevationFeet);
        XYZ p3 = new(x0, y1, elevationFeet);
        profile.Append(Line.CreateBound(p0, p1));
        profile.Append(Line.CreateBound(p1, p2));
        profile.Append(Line.CreateBound(p2, p3));
        profile.Append(Line.CreateBound(p3, p0));
        return profile;
    }

    private static Floor CreateNativeFloorSlab(
        Document doc, Level level, FloorType floorType, FloorPlanSpec spec)
    {
        CurveArray boundary = CreateRectangleCurveArray(
            doc.Application, spec.OffsetXMm, spec.OffsetYMm,
            spec.WidthMm, spec.DepthMm, level.Elevation);
        Floor floor;
#if REVIT_2021
        floor = doc.Create.NewFloor(boundary, floorType, level, false);
#else
        var loop = new CurveLoop();
        foreach (Curve curve in boundary)
            loop.Append(curve);
        floor = Floor.Create(doc, new List<CurveLoop> { loop }, floorType.Id, level.Id);
#endif
        Parameter structuralFlag = floor.get_Parameter(BuiltInParameter.FLOOR_PARAM_IS_STRUCTURAL)
            ?? throw new InvalidOperationException("Revit floor has no structural classification parameter; refusing an unclassified native floor.");
        if (structuralFlag.IsReadOnly)
            throw new InvalidOperationException("Revit floor structural classification is read-only; refusing to claim an architectural-only floor.");
        if (structuralFlag.AsInteger() != 0)
            structuralFlag.Set(0);
        doc.Regenerate();
        if (doc.GetElement(floor.Id) is not Floor persisted ||
            persisted.LevelId != level.Id ||
            persisted.get_BoundingBox(null) is null ||
            persisted.get_Parameter(BuiltInParameter.FLOOR_PARAM_IS_STRUCTURAL)?.AsInteger() != 0)
            throw new InvalidOperationException("Revit did not retain the expected non-structural native floor slab on level " + level.Name + ".");
        return floor;
    }

    private static string CreateFloorSlabOpening(
        Document doc, Floor floor, Level level, JsonElement rectangle,
        double plateX, double plateY, double plateWidth, double plateDepth)
    {
        double x = rectangle.GetProperty("x_mm").GetDouble();
        double y = rectangle.GetProperty("y_mm").GetDouble();
        double width = rectangle.GetProperty("width_mm").GetDouble();
        double depth = rectangle.GetProperty("depth_mm").GetDouble();
        if (double.IsNaN(x) || double.IsInfinity(x) || double.IsNaN(y) || double.IsInfinity(y) ||
            double.IsNaN(width) || double.IsInfinity(width) || double.IsNaN(depth) || double.IsInfinity(depth) ||
            width < 900 || depth < 900 ||
            x < plateX - 1.0 || y < plateY - 1.0 ||
            x + width > plateX + plateWidth + 1.0 ||
            y + depth > plateY + plateDepth + 1.0)
            throw new InvalidOperationException("A Revit stair/void opening lies outside its confirmed upper floor plate.");

        CurveArray profile = CreateRectangleCurveArray(
            doc.Application, x, y, width, depth, level.Elevation);
        Opening opening = doc.Create.NewOpening(floor, profile, false);
        doc.Regenerate();
        if (doc.GetElement(opening.Id) is not Opening persisted ||
            persisted.get_BoundingBox(null) is null)
            throw new InvalidOperationException("Revit did not retain a native Opening that cuts the upper floor slab.");
        return opening.Id.ToString();
    }

    private static Dictionary<string, object> CreateNativeFootprintRoof(
        Document doc, Level topLevel, FloorPlanSpec topFloor, JsonElement roofSpec)
    {
        string roofKind = roofSpec.TryGetProperty("type", out JsonElement typeNode)
            ? typeNode.GetString() ?? "" : "";
        if (roofKind is not ("flat" or "gable"))
            throw new InvalidOperationException("The current Revit footprint-roof builder supports confirmed flat and gable roofs only.");

        double overhang = roofSpec.TryGetProperty("overhang_mm", out JsonElement overhangNode)
            ? overhangNode.GetDouble() : 0.0;
        if (double.IsNaN(overhang) || double.IsInfinity(overhang) || overhang < 0 || overhang > 1500)
            throw new InvalidOperationException("Revit roof overhang must be a confirmed value between 0 and 1,500 mm.");

        string ridge = roofSpec.TryGetProperty("ridge_direction", out JsonElement ridgeNode)
            ? ridgeNode.GetString() ?? "x" : "x";
        if (ridge is not ("x" or "y"))
            throw new InvalidOperationException("Revit gable roof ridge_direction must be x or y.");

        double heightMm = roofSpec.TryGetProperty("height_mm", out JsonElement heightNode)
            ? heightNode.GetDouble() : 0.0;
        if (double.IsNaN(heightMm) || double.IsInfinity(heightMm) || heightMm < 0 || heightMm > 30000)
            throw new InvalidOperationException("Revit roof rise must be a confirmed non-negative value up to 30,000 mm.");

        double pitchDegrees;
        if (roofSpec.TryGetProperty("pitch_degrees", out JsonElement pitchNode))
            pitchDegrees = pitchNode.GetDouble();
        else if (roofKind == "flat")
            pitchDegrees = 0.0;
        else
        {
            double run = (ridge == "x" ? topFloor.DepthMm : topFloor.WidthMm) / 2.0;
            if (run <= 0 || heightMm <= 0)
                throw new InvalidOperationException("A gable Revit roof requires a positive confirmed rise and roof run or pitch.");
            pitchDegrees = Math.Atan(heightMm / run) * 180.0 / Math.PI;
        }
        if (double.IsNaN(pitchDegrees) || double.IsInfinity(pitchDegrees) ||
            (roofKind == "flat" ? pitchDegrees != 0.0 : pitchDegrees < 1.0 || pitchDegrees > 60.0))
            throw new InvalidOperationException("Revit roof pitch is outside the supported flat or 1–60 degree gable range.");

        RoofType roofType = new FilteredElementCollector(doc).OfClass(typeof(RoofType))
            .Cast<RoofType>().FirstOrDefault()
            ?? throw new InvalidOperationException("The active Revit project has no RoofType loaded. Load a native roof type before requesting a roof.");

        CurveArray footprint = CreateRectangleCurveArray(
            doc.Application,
            topFloor.OffsetXMm - overhang,
            topFloor.OffsetYMm - overhang,
            topFloor.WidthMm + 2.0 * overhang,
            topFloor.DepthMm + 2.0 * overhang,
            topLevel.Elevation);
        ModelCurveArray mapping = new ModelCurveArray();
        FootPrintRoof roof = doc.Create.NewFootPrintRoof(footprint, topLevel, roofType, out mapping);
        Parameter levelOffset = roof.get_Parameter(BuiltInParameter.ROOF_LEVEL_OFFSET_PARAM);
        if (levelOffset != null && !levelOffset.IsReadOnly)
            levelOffset.Set(ToInternal(topFloor.WallHeightMm));

        var slopeCurveIds = new List<string>();
        int index = 0;
        ModelCurveArrayIterator iterator = mapping.ForwardIterator();
        iterator.Reset();
        while (iterator.MoveNext())
        {
            if (iterator.Current is not ModelCurve modelCurve)
                throw new InvalidOperationException("Revit footprint roof did not return its native boundary ModelCurve mapping.");
            bool definesSlope = roofKind == "gable" &&
                (ridge == "x" ? index == 0 || index == 2 : index == 1 || index == 3);
            roof.set_DefinesSlope(modelCurve, definesSlope);
            if (definesSlope)
            {
                roof.set_SlopeAngle(modelCurve, Math.Tan(pitchDegrees * Math.PI / 180.0));
                slopeCurveIds.Add(modelCurve.Id.ToString());
            }
            index++;
        }
        if (roofKind == "gable" && slopeCurveIds.Count != 2)
            throw new InvalidOperationException("Revit did not create both required native gable eave slope definitions.");

        doc.Regenerate();
        if (doc.GetElement(roof.Id) is not FootPrintRoof persisted ||
            persisted.get_BoundingBox(null) is null)
            throw new InvalidOperationException("Revit did not retain the native footprint roof after creation.");

        var persistedSlopeCurveIds = new List<string>();
        iterator.Reset();
        while (iterator.MoveNext())
        {
            if (iterator.Current is not ModelCurve modelCurve)
                throw new InvalidOperationException("Revit footprint roof lost a boundary ModelCurve during slope read-back.");
            // Match slope membership by the IDs selected during creation, not by
            // collection ordering, which the Revit API does not promise.
            bool expectedSlopeForCurve = slopeCurveIds.Contains(modelCurve.Id.ToString(), StringComparer.Ordinal);
            bool actualDefinesSlope = persisted.get_DefinesSlope(modelCurve);
            if (actualDefinesSlope != expectedSlopeForCurve)
                throw new InvalidOperationException("Revit footprint roof did not retain the approved slope definition for boundary curve " + modelCurve.Id + ".");
            if (actualDefinesSlope)
            {
                double actualSlope = persisted.get_SlopeAngle(modelCurve);
                double expectedSlope = Math.Tan(pitchDegrees * Math.PI / 180.0);
                if (double.IsNaN(actualSlope) || double.IsInfinity(actualSlope) ||
                    Math.Abs(actualSlope - expectedSlope) > 1e-8)
                    throw new InvalidOperationException("Revit footprint roof slope angle failed native read-back for boundary curve " + modelCurve.Id + ".");
                persistedSlopeCurveIds.Add(modelCurve.Id.ToString());
            }
        }
        if (persistedSlopeCurveIds.Count != slopeCurveIds.Count ||
            (roofKind == "gable" && persistedSlopeCurveIds.Count != 2))
            throw new InvalidOperationException("Revit footprint roof did not retain the expected number of native slope definitions.");

        return new Dictionary<string, object>
        {
            ["roof_element_id"] = roof.Id.ToString(),
            ["roof_type_id"] = roofType.Id.ToString(),
            ["roof_kind"] = roofKind,
            ["ridge_direction"] = ridge,
            ["pitch_degrees"] = pitchDegrees,
            ["overhang_mm"] = overhang,
            ["slope_model_curve_ids"] = persistedSlopeCurveIds,
            ["native_roof_read_back"] = true,
            ["elevation_views_created"] = false
        };
    }

    private static Wall FindOpeningHost(
        List<(Segment Segment, Wall Wall)> walls,
        FloorPlanSpec spec,
        RoomSpec room,
        OpeningSpec opening)
    {
        bool horizontal = opening.Wall is "north" or "south";
        double lineXorY = horizontal
            ? ToInternal(spec.OffsetYMm + room.YMm + (opening.Wall == "north" ? room.DepthMm : 0.0))
            : ToInternal(spec.OffsetXMm + room.XMm + (opening.Wall == "east" ? room.WidthMm : 0.0));
        double start = horizontal
            ? ToInternal(spec.OffsetXMm + room.XMm + opening.OffsetMm)
            : ToInternal(spec.OffsetYMm + room.YMm + opening.OffsetMm);
        double end = start + ToInternal(opening.WidthMm);
        double tolerance = ToInternal(2.0);
        foreach (var item in walls)
        {
            XYZ a = item.Segment.A, b = item.Segment.B;
            bool matchingAxis = horizontal
                ? Math.Abs(a.Y - b.Y) <= tolerance && Math.Abs(a.Y - lineXorY) <= tolerance
                : Math.Abs(a.X - b.X) <= tolerance && Math.Abs(a.X - lineXorY) <= tolerance;
            if (!matchingAxis) continue;
            double low = horizontal ? Math.Min(a.X, b.X) : Math.Min(a.Y, b.Y);
            double high = horizontal ? Math.Max(a.X, b.X) : Math.Max(a.Y, b.Y);
            if (start >= low - tolerance && end <= high + tolerance)
                return item.Wall;
        }
        throw new InvalidOperationException(
            $"Opening '{opening.Id}' does not lie on a native Revit wall segment in its selected room.");
    }

    private static FamilySymbol CreateOpeningFamilySymbol(
        Document doc, string kind, double widthMm, double heightMm)
    {
        BuiltInCategory category = string.Equals(kind, "door", StringComparison.OrdinalIgnoreCase)
            ? BuiltInCategory.OST_Doors : BuiltInCategory.OST_Windows;
        FamilySymbol source = new FilteredElementCollector(doc)
            .OfClass(typeof(FamilySymbol))
            .OfCategory(category)
            .Cast<FamilySymbol>()
            .FirstOrDefault()
            ?? throw new InvalidOperationException(
                $"No native Revit {kind} family type is loaded in the active project.");
        string typeName = $"NextAI {kind} {widthMm:0}x{heightMm:0}mm {Guid.NewGuid().ToString("N").Substring(0, 6)}";
        FamilySymbol symbol = source.Duplicate(typeName) as FamilySymbol
            ?? throw new InvalidOperationException($"Revit could not duplicate the selected {kind} family type.");
        SetFamilyTypeDimension(symbol, BuiltInParameter.FAMILY_WIDTH_PARAM, "Width", widthMm, kind);
        SetFamilyTypeDimension(symbol, BuiltInParameter.FAMILY_HEIGHT_PARAM, "Height", heightMm, kind);
        return symbol;
    }

    private static void SetFamilyTypeDimension(
        FamilySymbol symbol, BuiltInParameter builtIn, string fallbackName, double millimetres, string kind)
    {
        Parameter parameter = symbol.get_Parameter(builtIn) ?? symbol.LookupParameter(fallbackName);
        if (parameter == null || parameter.IsReadOnly || parameter.StorageType != StorageType.Double)
            throw new InvalidOperationException(
                $"The selected Revit {kind} family does not expose an editable length-based {fallbackName} type parameter.");
        double target = ToInternal(millimetres);
        if (!parameter.Set(target) || Math.Abs(parameter.AsDouble() - target) > ToInternal(1.0))
            throw new InvalidOperationException(
                $"The selected Revit {kind} family could not accept the requested {fallbackName} within 1 mm.");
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
        // Room-box edges are not separate closed wall boxes. Add the single
        // external perimeter once, then merge every collinear interior boundary
        // interval so shared/T-junction partitions do not create duplicate walls.
        var raw = new List<(bool Horizontal, double Coordinate, double Start, double End)>();
        void Add(double x1, double y1, double x2, double y2)
        {
            if (Math.Abs(x1 - x2) < 0.001 && Math.Abs(y1 - y2) < 0.001) return;
            bool horizontal = Math.Abs(y1 - y2) <= 0.001;
            bool vertical = Math.Abs(x1 - x2) <= 0.001;
            if (!horizontal && !vertical)
                throw new InvalidOperationException("The Revit floor-plan wall generator supports axis-aligned room edges only.");

            if (horizontal)
                raw.Add((true, Math.Round((y1 + y2) / 2.0, 3),
                    Math.Min(x1, x2), Math.Max(x1, x2)));
            else
                raw.Add((false, Math.Round((x1 + x2) / 2.0, 3),
                    Math.Min(y1, y2), Math.Max(y1, y2)));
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
        return MergeCollinearIntervals(raw, spec, z);
    }

    private static IEnumerable<Segment> MergeCollinearIntervals(
        List<(bool Horizontal, double Coordinate, double Start, double End)> raw,
        FloorPlanSpec spec,
        double z)
    {
        var result = new List<Segment>();
        var groups = raw.GroupBy(item => (item.Horizontal, item.Coordinate));
        foreach (var group in groups)
        {
            var intervals = group
                .Select(item => (Start: item.Start, End: item.End))
                .OrderBy(item => item.Start)
                .ThenBy(item => item.End)
                .ToList();
            var mergedIntervals = new List<(double Start, double End)>();
            foreach (var interval in intervals)
            {
                if (mergedIntervals.Count == 0 ||
                    interval.Start > mergedIntervals[mergedIntervals.Count - 1].End + 0.001)
                {
                    mergedIntervals.Add((interval.Start, interval.End));
                }
                else
                {
                    var previous = mergedIntervals[mergedIntervals.Count - 1];
                    mergedIntervals[mergedIntervals.Count - 1] =
                        (previous.Start, Math.Max(previous.End, interval.End));
                }
            }

            foreach (var interval in mergedIntervals)
            {
                XYZ a = group.Key.Horizontal
                    ? new XYZ(ToInternal(interval.Start + spec.OffsetXMm),
                        ToInternal(group.Key.Coordinate + spec.OffsetYMm), z)
                    : new XYZ(ToInternal(group.Key.Coordinate + spec.OffsetXMm),
                        ToInternal(interval.Start + spec.OffsetYMm), z);
                XYZ b = group.Key.Horizontal
                    ? new XYZ(ToInternal(interval.End + spec.OffsetXMm),
                        ToInternal(group.Key.Coordinate + spec.OffsetYMm), z)
                    : new XYZ(ToInternal(group.Key.Coordinate + spec.OffsetXMm),
                        ToInternal(interval.End + spec.OffsetYMm), z);
                result.Add(new Segment(a, b));
            }
        }
        return result;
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
