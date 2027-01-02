using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Shapes;

namespace NextAI.Desktop;

/// <summary>
/// First internal architectural renderer for the canonical Next3D workspace model.
/// It renders plans from semantic polygons/walls/openings/voids and an axonometric
/// wireframe from the same level geometry. It never reads or commands an external host.
/// </summary>
internal static class ArchitecturalWorkspaceViewportRenderer
{
    private readonly record struct P3(double X, double Y, double Z)
    {
        public static P3 operator +(P3 a, P3 b) => new(a.X + b.X, a.Y + b.Y, a.Z + b.Z);
        public static P3 operator -(P3 a, P3 b) => new(a.X - b.X, a.Y - b.Y, a.Z - b.Z);
        public static P3 operator *(P3 a, double scale) => new(a.X * scale, a.Y * scale, a.Z * scale);
    }

    private sealed record PolygonShape(
        List<P3> Outer, List<List<P3>> Holes, string Id, string Label, string SelectionKey);
    private sealed record WallShape(
        string Id, string Type, double Thickness, double Height, List<P3> Path, string SelectionKey);
    private sealed record OpeningShape(
        string Id, string Kind, string HostWallId, double Station, double Width,
        double Height, double Sill, double ClearWidth, int LeafCount,
        string Swing, string Handing, string OperableType,
        string OpeningState, string DimensionStatus, string SwingSpaceId,
        string SwingGeometryStatus, List<PolygonShape> SwingClearanceGeometry, string SelectionKey);
    private sealed record GridAxisShape(
        string GridId, string AxisId, string GridKind, P3 Point, P3 Direction, string SelectionKey);
    private sealed record FurnitureFixtureShape(
        string Id, string ProfileId, string ComponentType, List<PolygonShape> Geometries,
        double HeightMm, double BaseOffsetMm, string HeightStatus);
    private sealed record LevelPanel(
        string BuildingId,
        string BuildingName,
        string LevelId,
        string LevelName,
        double Elevation,
        List<PolygonShape> FloorPlates,
        List<PolygonShape> Spaces,
        List<WallShape> Walls,
        List<OpeningShape> Openings,
        List<PolygonShape> Voids,
        List<PolygonShape> Stairs,
        List<FurnitureFixtureShape> FurnitureFixtures,
        List<GridAxisShape> GridAxes,
        List<string> GridWarnings);

    private sealed record Frame(string Id, string? Parent, double[]? Transform);

    public static string Render(
        Canvas canvas,
        JsonDocument projectDocument,
        bool isometric,
        double yawRadians,
        double pitchRadians,
        double zoom,
        double panX,
        double panY,
        string? selectedObjectId = null,
        string? selectedObjectType = null,
        Action<string, string>? onObjectSelected = null)
    {
        if (canvas.ActualWidth < 100 || canvas.ActualHeight < 100) return string.Empty;
        JsonElement root = projectDocument.RootElement;
        JsonElement manifest = root.GetProperty("manifest");
        JsonElement model = root.GetProperty("model");
        string projectId = ReadString(manifest, "project_id");
        string projectName = ReadString(manifest, "project_name");
        int revision = ReadInt(manifest, "current_revision");
        string modelHash = ReadString(root, "model_sha256");

        var frames = ReadFrames(model.GetProperty("coordinate_frames"));
        string siteFrameId = ReadString(model.GetProperty("site"), "coordinate_frame_id");
        Dictionary<string, double> validatedSpaceAreas = ReadValidatedSpaceAreas(root);
        var panels = ReadPanels(model, frames, siteFrameId, validatedSpaceAreas);

        canvas.Children.Clear();
        if (panels.Count == 0)
        {
            AddNotice(canvas, "ARCHITECTURAL WORKSPACE PROJECT STORED\n\n" +
                "The project has no renderable building levels. NextAI will not invent a footprint, room plan or wall geometry.\n\n" +
                "Add a building with at least one floor plate to the canonical project model.");
            return RenderKey(projectId, revision, modelHash, isometric, yawRadians, pitchRadians, zoom, panX, panY,
            canvas, selectedObjectId, selectedObjectType);
        }

        if (isometric)
            RenderAxonometric(canvas, panels, yawRadians, pitchRadians, zoom, panX, panY);
        else
            RenderFloorPlans(canvas, panels, zoom, panX, panY, selectedObjectId, onObjectSelected);

        int buildingCount = model.GetProperty("buildings").GetArrayLength();
        int levelCount = panels.Count;
        int roomCount = panels.Sum(item => item.Spaces.Count);
        int wallCount = panels.Sum(item => item.Walls.Count);
        int openingCount = panels.Sum(item => item.Openings.Count);
        int voidCount = panels.Sum(item => item.Voids.Count);
        int stairCount = panels.Sum(item => item.Stairs.Count);
        int furnitureFixtureCount = panels.Sum(item => item.FurnitureFixtures.Count);

        AddOverlay(canvas,
            "NEXT3D WORKSPACE  ·  " + projectName + "  ·  REV " + revision.ToString(CultureInfo.InvariantCulture) +
            "  ·  " + (isometric ? "3D AXONOMETRIC" : "LEVEL FLOOR PLANS"));
        AddFooter(canvas,
            buildingCount.ToString(CultureInfo.InvariantCulture) + " BUILDINGS  ·  " +
            levelCount.ToString(CultureInfo.InvariantCulture) + " LEVELS  ·  " +
            roomCount.ToString(CultureInfo.InvariantCulture) + " SPACES  ·  " +
            wallCount.ToString(CultureInfo.InvariantCulture) + " WALL PATHS  ·  " +
            openingCount.ToString(CultureInfo.InvariantCulture) + " HOSTED OPENINGS  ·  " +
            voidCount.ToString(CultureInfo.InvariantCulture) + " VOIDS  ·  " +
            stairCount.ToString(CultureInfo.InvariantCulture) + " VERTICAL ROUTES  ·  " +
            furnitureFixtureCount.ToString(CultureInfo.InvariantCulture) + " ROOM FIXTURES  ·  " +
            panels.Sum(item => item.GridAxes.Count).ToString(CultureInfo.InvariantCulture) + " GRID AXES  ·  INTERNAL GEOMETRY PREVIEW — REVIEW REQUIRED");
        foreach (string warning in panels.SelectMany(item => item.GridWarnings).Distinct(StringComparer.Ordinal))
            AddGridWarning(canvas, warning);
        if (!string.IsNullOrWhiteSpace(selectedObjectId))
            AddSelectionOverlay(canvas, selectedObjectId, selectedObjectType ?? "semantic_object", isometric);

        return RenderKey(projectId, revision, modelHash, isometric, yawRadians, pitchRadians, zoom, panX, panY, canvas);
    }

    private static Dictionary<string, double> ReadValidatedSpaceAreas(JsonElement project)
    {
        var result = new Dictionary<string, double>(StringComparer.Ordinal);
        if (!project.TryGetProperty("geometry_validation", out JsonElement validation) ||
            !validation.TryGetProperty("space_areas_m2", out JsonElement areas) ||
            areas.ValueKind != JsonValueKind.Array)
            return result;
        foreach (JsonElement item in areas.EnumerateArray())
        {
            string levelId = ReadString(item, "building_level_id");
            string spaceId = ReadString(item, "space_id");
            if (levelId.Length == 0 || spaceId.Length == 0 ||
                !item.TryGetProperty("area_m2", out JsonElement area) ||
                area.ValueKind != JsonValueKind.Number)
                continue;
            result[levelId + "|" + spaceId] = area.GetDouble();
        }
        return result;
    }

    private static string MakeSelectionKey(string buildingId, string levelId, string objectType, string objectId) =>
        string.Join("::", buildingId, levelId, objectType, objectId);

    private static List<LevelPanel> ReadPanels(JsonElement model, Dictionary<string, Frame> frames, string siteFrameId,
        Dictionary<string, double> validatedSpaceAreas)
    {
        var result = new List<LevelPanel>();
        int buildingsSeen = 0;
        foreach (JsonElement building in model.GetProperty("buildings").EnumerateArray())
        {
            buildingsSeen++;
            string buildingId = ReadString(building, "id");
            string buildingName = ReadString(building, "name");
            foreach (JsonElement level in building.GetProperty("levels").EnumerateArray())
            {
                string levelId = ReadString(level, "id");
                string levelName = ReadString(level, "name");
                string frameId = ReadString(level, "coordinate_frame_id");
                double elevation = ReadDouble(level, "elevation_mm");

                var floorPlates = ReadPolygons(level.GetProperty("floor_plate"), "floor-plate", "Floor plate",
                    frames, frameId, siteFrameId, "");
                var spaces = new List<PolygonShape>();
                var furnitureFixtures = new List<FurnitureFixtureShape>();
                foreach (JsonElement space in level.GetProperty("spaces").EnumerateArray())
                {
                    string id = ReadString(space, "id");
                    string name = ReadString(space, "name");
                    string areaLabel = name;
                    string areaKey = levelId + "|" + id;
                    if (validatedSpaceAreas.TryGetValue(areaKey, out double netArea))
                        areaLabel += "\\n" + netArea.ToString("0.0", CultureInfo.InvariantCulture) + " m² net";
                    else
                        areaLabel += "\\nNet area unresolved";
                    spaces.AddRange(ReadPolygons(space.GetProperty("geometry"), id, areaLabel,
                        frames, frameId, siteFrameId, MakeSelectionKey(buildingId, levelId, "space", id)));
                    if (space.TryGetProperty("furniture_and_fixtures", out JsonElement components) &&
                        components.ValueKind == JsonValueKind.Array)
                    {
                        foreach (JsonElement component in components.EnumerateArray())
                        {
                            if (ReadString(component, "status") == "removed") continue;
                            string componentId = ReadString(component, "id");
                            string profileId = ReadString(component, "component_profile_id");
                            string componentType = ReadString(component, "component_type");
                            var componentGeometry = ReadPolygons(component.GetProperty("geometry"),
                                componentId, profileId, frames, frameId, siteFrameId,
                                MakeSelectionKey(buildingId, levelId, "space_component", componentId));
                            JsonElement componentParameters = component.TryGetProperty("parameters", out JsonElement parameters)
                                && parameters.ValueKind == JsonValueKind.Object ? parameters : default;
                            double heightMm = ReadDouble(componentParameters, "height_mm");
                            double baseOffsetMm = ReadDouble(componentParameters, "base_elevation_mm");
                            string heightStatus = ReadString(componentParameters, "height_status");
                            furnitureFixtures.Add(new FurnitureFixtureShape(
                                componentId, profileId, componentType, componentGeometry,
                                heightMm, baseOffsetMm, heightStatus));
                        }
                    }
                }

                var walls = new List<WallShape>();
                foreach (JsonElement wall in level.GetProperty("walls").EnumerateArray())
                {
                    string id = ReadString(wall, "id");
                    string type = ReadString(wall, "wall_type");
                    double thickness = ReadDouble(wall, "thickness_mm");
                    double height = ReadDouble(wall, "height_mm");
                    List<P3> local = FlattenPath(wall.GetProperty("geometry"));
                    List<P3> points = local.Select(point => TransformToSite(point, frames, frameId, siteFrameId)).ToList();
                    if (points.Count >= 2)
                        walls.Add(new WallShape(id, type, thickness, height, points,
                            MakeSelectionKey(buildingId, levelId, "wall", id)));
                }

                var openings = new List<OpeningShape>();
                foreach (JsonElement opening in level.GetProperty("openings").EnumerateArray())
                {
                    string openingId = ReadString(opening, "id");
                    List<PolygonShape> swingClearance = opening.TryGetProperty("swing_clearance_geometry", out JsonElement swingGeometry) &&
                        swingGeometry.ValueKind == JsonValueKind.Object
                        ? ReadPolygons(swingGeometry, openingId + "-swing", "door swing clearance", frames,
                            frameId, siteFrameId, MakeSelectionKey(buildingId, levelId, "door", openingId))
                        : new List<PolygonShape>();
                    openings.Add(new OpeningShape(
                        openingId,
                        ReadString(opening, "kind"),
                        ReadString(opening, "host_wall_id"),
                        ReadDouble(opening, "station_mm"),
                        ReadDouble(opening, "width_mm"),
                        ReadDouble(opening, "height_mm"),
                        opening.TryGetProperty("sill_height_mm", out JsonElement sill) && sill.ValueKind == JsonValueKind.Number
                            ? sill.GetDouble() : 0,
                        opening.TryGetProperty("clear_opening_width_mm", out JsonElement clearWidth) &&
                            clearWidth.ValueKind == JsonValueKind.Number ? clearWidth.GetDouble() : 0,
                        Math.Max(1, ReadInt(opening, "leaf_count")),
                        ReadString(opening, "swing"),
                        ReadString(opening, "handing"),
                        ReadString(opening, "operable_type"),
                        ReadString(opening, "opening_state"),
                        ReadString(opening, "dimension_status"),
                        ReadString(opening, "swing_space_id"),
                        ReadString(opening, "swing_geometry_status"),
                        swingClearance,
                        MakeSelectionKey(buildingId, levelId, ReadString(opening, "kind"), openingId)));
                }

                var voids = new List<PolygonShape>();
                foreach (JsonElement item in level.GetProperty("voids").EnumerateArray())
                {
                    string id = ReadString(item, "id");
                    string kind = ReadString(item, "kind");
                    voids.AddRange(ReadPolygons(item.GetProperty("geometry"), id, kind,
                        frames, frameId, siteFrameId, MakeSelectionKey(buildingId, levelId, "void", id)));
                }

                var stairs = new List<PolygonShape>();
                foreach (JsonElement route in level.GetProperty("vertical_routes").EnumerateArray())
                {
                    string id = ReadString(route, "id");
                    string kind = ReadString(route, "kind");
                    stairs.AddRange(ReadPolygons(route.GetProperty("footprint"), id,
                        kind + " · " + ReadString(route, "stair_shape"), frames, frameId, siteFrameId,
                        MakeSelectionKey(buildingId, levelId, "vertical_route", id)));
                }

                var gridAxes = new List<GridAxisShape>();
                var gridWarnings = new List<string>();
                foreach (JsonElement grid in building.GetProperty("grids").EnumerateArray())
                {
                    string gridId = ReadString(grid, "id");
                    string gridKind = ReadString(grid, "kind");
                    string gridFrameId = ReadString(grid, "coordinate_frame_id");
                    if (gridKind is not ("orthogonal" or "rotated" or "skewed"))
                    {
                        gridWarnings.Add("Grid '" + gridId + "' uses " + gridKind +
                            " geometry; its radial/freeform axes are not yet displayed in the plan view.");
                        continue;
                    }
                    if (!frames.ContainsKey(gridFrameId))
                    {
                        gridWarnings.Add("Grid '" + gridId + "' references an unavailable coordinate frame.");
                        continue;
                    }
                    if (!grid.TryGetProperty("origin_mm", out JsonElement originNode) ||
                        !TryPoint(originNode, out P3 localOrigin) ||
                        !grid.TryGetProperty("x_axis_vector", out JsonElement xNode) ||
                        !TryPoint(xNode, out P3 localX) ||
                        !grid.TryGetProperty("y_axis_vector", out JsonElement yNode) ||
                        !TryPoint(yNode, out P3 localY) ||
                        !grid.TryGetProperty("axes", out JsonElement axes) ||
                        axes.ValueKind != JsonValueKind.Array)
                    {
                        gridWarnings.Add("Grid '" + gridId + "' has incomplete axis geometry and was not displayed.");
                        continue;
                    }

                    P3 siteOrigin = TransformToSite(localOrigin, frames, gridFrameId, siteFrameId);
                    P3 siteX = TransformToSite(localOrigin + localX, frames, gridFrameId, siteFrameId) - siteOrigin;
                    P3 siteY = TransformToSite(localOrigin + localY, frames, gridFrameId, siteFrameId) - siteOrigin;
                    foreach (JsonElement axis in axes.EnumerateArray())
                    {
                        string axisId = ReadString(axis, "id");
                        string axisKind = ReadString(axis, "axis_kind");
                        double coordinate = ReadDouble(axis, "coordinate");
                        P3 point;
                        P3 direction;
                        if (axisKind == "x")
                        {
                            point = siteOrigin + siteX * coordinate;
                            direction = siteY;
                        }
                        else if (axisKind == "y")
                        {
                            point = siteOrigin + siteY * coordinate;
                            direction = siteX;
                        }
                        else
                        {
                            gridWarnings.Add("Grid axis '" + gridId + "/" + axisId +
                                "' is radial or freeform and is not drawn as a straight axis.");
                            continue;
                        }
                        double directionLength = Math.Sqrt(direction.X * direction.X + direction.Y * direction.Y);
                        if (directionLength <= 1e-8)
                        {
                            gridWarnings.Add("Grid axis '" + gridId + "/" + axisId + "' has a zero direction.");
                            continue;
                        }
                        gridAxes.Add(new GridAxisShape(gridId, axisId, gridKind,
                            point, new P3(direction.X / directionLength, direction.Y / directionLength, 0),
                            MakeSelectionKey(buildingId, levelId, "grid_axis", gridId + "/" + axisId)));
                    }
                }

                result.Add(new LevelPanel(buildingId, buildingName, levelId, levelName, elevation,
                    floorPlates, spaces, walls, openings, voids, stairs, furnitureFixtures, gridAxes, gridWarnings));
            }
        }
        return result;
    }

    private static void RenderFloorPlans(Canvas canvas, List<LevelPanel> panels, double zoom, double panX, double panY,
        string? selectedObjectId, Action<string, string>? onObjectSelected)
    {
        var bounds = panels.Select(GetPlanBounds).ToArray();
        double maxPanelWidth = bounds.Max(b => Math.Max(1, b.MaxX - b.MinX));
        const double panelGap = 5000;
        var all = new List<P3>();
        for (int i = 0; i < panels.Count; i++)
        {
            double shift = i * (maxPanelWidth + panelGap);
            all.AddRange(GetPanelPoints(panels[i]).Select(point => new P3(point.X + shift, point.Y, 0)));
        }
        if (all.Count == 0)
        {
            AddNotice(canvas, "No explicit floor-plate geometry is stored in this Next3D project.");
            return;
        }

        double minX = all.Min(p => p.X), minY = all.Min(p => p.Y);
        double maxX = all.Max(p => p.X), maxY = all.Max(p => p.Y);
        var map = BuildTransform(canvas, all, zoom, panX, panY, false, 0, 0);
        double scale = map.Scale;

        for (int i = 0; i < panels.Count; i++)
        {
            LevelPanel panel = panels[i];
            double shift = i * (maxPanelWidth + panelGap);
            Point ToCanvas(P3 p) => map.Project(new P3(p.X + shift, p.Y, 0));
            DrawPolygons(canvas, panel.FloorPlates, ToCanvas, new SolidColorBrush(Color.FromArgb(10, 125, 166, 194)),
                new SolidColorBrush(Color.FromRgb(139, 165, 185)), 1.6, false);

            // Display actual project grid geometry in site coordinates. Axis
            // identity remains bound to the model grid/axis IDs for selection
            // and future editing; radial/freeform axes are reported, not faked.
            foreach (GridAxisShape axis in panel.GridAxes)
            {
                if (!TryClipGridAxisToBounds(axis.Point, axis.Direction, bounds[i],
                    out P3 start, out P3 end))
                    continue;
                var gridLine = new Polyline
                {
                    Points = new PointCollection(new[] { ToCanvas(start), ToCanvas(end) }),
                    Stroke = axis.SelectionKey == selectedObjectId
                        ? new SolidColorBrush(Color.FromRgb(255, 194, 93))
                        : new SolidColorBrush(Color.FromArgb(150, 106, 144, 171)),
                    StrokeThickness = axis.SelectionKey == selectedObjectId ? 2.8 : 1.0,
                    StrokeDashArray = new DoubleCollection { 4, 4 },
                    ToolTip = "Grid " + axis.GridId + " · " + axis.AxisId + " · " + axis.GridKind,
                    IsHitTestVisible = true,
                    Tag = axis.SelectionKey,
                    Cursor = System.Windows.Input.Cursors.Hand
                };
                gridLine.MouseLeftButtonDown += (_, e) =>
                {
                    onObjectSelected?.Invoke(axis.SelectionKey, "grid_axis");
                    e.Handled = true;
                };
                canvas.Children.Add(gridLine);

                Point labelPoint = ToCanvas(end);
                var gridLabel = new TextBlock
                {
                    Text = axis.AxisId,
                    Foreground = new SolidColorBrush(Color.FromRgb(190, 211, 226)),
                    Background = new SolidColorBrush(Color.FromArgb(225, 14, 27, 39)),
                    FontSize = 9,
                    FontWeight = FontWeights.SemiBold,
                    Padding = new Thickness(4, 2, 4, 2),
                    ToolTip = "Grid " + axis.GridId + " · " + axis.AxisId
                };
                Canvas.SetLeft(gridLabel, labelPoint.X - 5);
                Canvas.SetTop(gridLabel, labelPoint.Y - 9);
                canvas.Children.Add(gridLabel);
            }

            DrawPolygons(canvas, panel.Spaces, ToCanvas, new SolidColorBrush(Color.FromArgb(48, 54, 139, 173)),
                new SolidColorBrush(Color.FromRgb(97, 165, 199)), 1.1, true,
                selectedObjectId, onObjectSelected, "space");

            foreach (FurnitureFixtureShape component in panel.FurnitureFixtures)
            {
                DrawPolygons(canvas, component.Geometries, ToCanvas,
                    FurnitureFixtureBrush(component.ComponentType),
                    new SolidColorBrush(Color.FromRgb(174, 190, 207)),
                    1.0, true, selectedObjectId, onObjectSelected, "space_component");
            }

            foreach (WallShape wall in panel.Walls)
            {
                var path = new Polyline
                {
                    Points = new PointCollection(wall.Path.Select(ToCanvas)),
                    Stroke = wall.SelectionKey == selectedObjectId
                        ? new SolidColorBrush(Color.FromRgb(255, 194, 93))
                        : wall.Type == "external" ? new SolidColorBrush(Color.FromRgb(222, 232, 240)) :
                            new SolidColorBrush(Color.FromRgb(139, 173, 195)),
                    StrokeThickness = wall.SelectionKey == selectedObjectId
                        ? Math.Max(3.8, wall.Thickness * scale * 1.25)
                        : Math.Max(2.2, wall.Thickness * scale),
                    StrokeLineJoin = PenLineJoin.Round,
                    Fill = Brushes.Transparent,
                    ToolTip = wall.Type + " wall · " + wall.Id + " · " +
                        wall.Thickness.ToString("0", CultureInfo.InvariantCulture) + " mm thick",
                    Tag = wall.SelectionKey,
                    Cursor = System.Windows.Input.Cursors.Hand
                };
                path.MouseLeftButtonDown += (_, e) =>
                {
                    onObjectSelected?.Invoke(wall.SelectionKey, "wall");
                    e.Handled = true;
                };
                canvas.Children.Add(path);
            }

            foreach (OpeningShape opening in panel.Openings.Where(item => item.SwingClearanceGeometry.Count > 0))
            {
                DrawPolygons(canvas, opening.SwingClearanceGeometry, ToCanvas,
                    new SolidColorBrush(Color.FromArgb(24, 242, 187, 103)),
                    new SolidColorBrush(Color.FromRgb(208, 150, 75)), 1.2, true,
                    selectedObjectId, onObjectSelected, "door", dashed: true);
            }

            foreach (OpeningShape opening in panel.Openings)
            {
                WallShape? wall = panel.Walls.FirstOrDefault(item => item.Id == opening.HostWallId);
                if (wall is null) continue;
                List<P3> segment = SlicePath(wall.Path, opening.Station, opening.Width);
                if (segment.Count < 2) continue;
                // Cut the host wall's drawn centreline stroke over the full opening
                // interval before placing the actual plan symbol.
                double wallStroke = Math.Max(2.2, wall.Thickness * scale);
                var wallCut = new Polyline
                {
                    Points = new PointCollection(segment.Select(ToCanvas)),
                    Stroke = new SolidColorBrush(Color.FromRgb(3, 6, 9)),
                    StrokeThickness = wallStroke + 2.0,
                    StrokeLineJoin = PenLineJoin.Round,
                    IsHitTestVisible = false
                };
                canvas.Children.Add(wallCut);

                Point startPoint = ToCanvas(segment[0]);
                Point endPoint = ToCanvas(segment[^1]);
                Vector tangent = endPoint - startPoint;
                if (tangent.Length <= 1e-6) continue;
                tangent.Normalize();
                Vector normal = new(-tangent.Y, tangent.X);
                bool selectedOpening = opening.SelectionKey == selectedObjectId;
                Brush openingBrush = selectedOpening
                    ? new SolidColorBrush(Color.FromRgb(255, 194, 93))
                    : opening.Kind == "door"
                        ? new SolidColorBrush(Color.FromRgb(242, 187, 103))
                        : new SolidColorBrush(Color.FromRgb(119, 214, 223));

                string openingTooltip = opening.Kind + " · " + opening.Id +
                    " · host " + opening.HostWallId +
                    " · " + opening.Width.ToString("0", CultureInfo.InvariantCulture) + " mm nominal" +
                    (opening.ClearWidth > 0 ? " · " + opening.ClearWidth.ToString("0", CultureInfo.InvariantCulture) + " mm clear" : "") +
                    " · " + opening.Height.ToString("0", CultureInfo.InvariantCulture) + " mm high" +
                    " · sill " + opening.Sill.ToString("0", CultureInfo.InvariantCulture) + " mm" +
                    " · state " + (opening.OpeningState.Length > 0 ? opening.OpeningState : "unspecified") +
                    " · operability " + (opening.OperableType.Length > 0 ? opening.OperableType : "unspecified") +
                    " · dimensions " + (opening.DimensionStatus.Length > 0 ? opening.DimensionStatus : "unspecified") +
                    (opening.SwingClearanceGeometry.Count > 0
                        ? " · swing envelope in " + opening.SwingSpaceId + " · geometry " + opening.SwingGeometryStatus
                        : " · swing envelope not supplied");

                if (opening.Kind == "window")
                {
                    // Window frame lines sit inside the host wall thickness.
                    double frameOffset = Math.Max(1.0, wallStroke * 0.30);
                    AddPlanLine(canvas, startPoint + normal * frameOffset, endPoint + normal * frameOffset,
                        openingBrush, selectedOpening ? 2.6 : 1.5, openingTooltip, opening.SelectionKey, onObjectSelected, "window");
                    AddPlanLine(canvas, startPoint - normal * frameOffset, endPoint - normal * frameOffset,
                        openingBrush, selectedOpening ? 2.6 : 1.5, openingTooltip, opening.Id, onObjectSelected, "window");
                    AddPlanLine(canvas, startPoint - normal * (frameOffset * 1.6), startPoint + normal * (frameOffset * 1.6),
                        openingBrush, selectedOpening ? 2.6 : 1.3, openingTooltip, opening.Id, onObjectSelected, "window");
                    AddPlanLine(canvas, endPoint - normal * (frameOffset * 1.6), endPoint + normal * (frameOffset * 1.6),
                        openingBrush, selectedOpening ? 2.6 : 1.3, openingTooltip, opening.Id, onObjectSelected, "window");
                }
                else if (opening.Kind == "door")
                {
                    // The closed leaf and jambs are drawn from the measured opening
                    // width. Swing/handing are preserved in the tooltip; the model
                    // has no explicit room-side vector, so no absolute swing arc is guessed.
                    AddPlanLine(canvas, startPoint, endPoint, openingBrush,
                        selectedOpening ? 3.0 : 1.8, openingTooltip +
                        " · swing " + (opening.Swing.Length > 0 ? opening.Swing : "unspecified") +
                        " · handing " + (opening.Handing.Length > 0 ? opening.Handing : "unspecified") +
                        " · leaf count " + opening.LeafCount.ToString(CultureInfo.InvariantCulture) +
                        (opening.SwingClearanceGeometry.Count > 0
                            ? " · explicit swing clearance polygon rendered"
                            : " · absolute swing side not projected without an explicit room-side reference"),
                        opening.SelectionKey, onObjectSelected, "door");
                    AddPlanLine(canvas, startPoint - normal * (wallStroke * 0.45), startPoint + normal * (wallStroke * 0.45),
                        openingBrush, selectedOpening ? 2.8 : 1.5, openingTooltip, opening.Id, onObjectSelected, "door");
                    AddPlanLine(canvas, endPoint - normal * (wallStroke * 0.45), endPoint + normal * (wallStroke * 0.45),
                        openingBrush, selectedOpening ? 2.8 : 1.5, openingTooltip, opening.Id, onObjectSelected, "door");
                }
                else
                {
                    AddPlanLine(canvas, startPoint, endPoint, openingBrush,
                        selectedOpening ? 3.0 : 1.5, openingTooltip + " · generic opening symbol",
                        opening.SelectionKey, onObjectSelected, "opening");
                }
            }

            DrawPolygons(canvas, panel.Voids, ToCanvas, Brushes.Transparent,
                new SolidColorBrush(Color.FromRgb(218, 154, 88)), 1.5, true,
                selectedObjectId, onObjectSelected, "void", dashed: true);
            DrawPolygons(canvas, panel.Stairs, ToCanvas, Brushes.Transparent,
                new SolidColorBrush(Color.FromRgb(211, 165, 107)), 2.0, true,
                selectedObjectId, onObjectSelected, "vertical_route");

            foreach (PolygonShape space in panel.Spaces)
            {
                if (space.Outer.Count < 3) continue;
                P3 centroid = PolygonCentroid(space.Outer);
                Point position = ToCanvas(centroid);
                var label = new TextBlock
                {
                    Text = space.Label,
                    Foreground = new SolidColorBrush(Color.FromRgb(231, 240, 247)),
                    FontSize = 10,
                    Background = new SolidColorBrush(Color.FromArgb(220, 8, 17, 26)),
                    Padding = new Thickness(4, 2, 4, 2),
                    IsHitTestVisible = false,
                    ToolTip = "Space " + space.Id
                };
                Canvas.SetLeft(label, position.X + 4);
                Canvas.SetTop(label, position.Y - 8);
                canvas.Children.Add(label);
            }

            P3 centre = GetPanelCentre(panel);
            Point titlePoint = ToCanvas(new P3(centre.X, bounds[i].MaxY + Math.Max(1000, (bounds[i].MaxY - bounds[i].MinY) * 0.08), 0));
            AddPanelTitle(canvas, titlePoint, panel.BuildingName + " · " + panel.LevelName + " (" +
                panel.Elevation.ToString("0", CultureInfo.InvariantCulture) + " mm)");
        }
    }

    private static void RenderAxonometric(Canvas canvas, List<LevelPanel> panels,
        double yaw, double pitch, double zoom, double panX, double panY)
    {
        var all = new List<P3>();
        foreach (LevelPanel panel in panels)
        {
            foreach (PolygonShape floor in panel.FloorPlates)
                all.AddRange(floor.Outer);
            foreach (WallShape wall in panel.Walls)
            {
                foreach (P3 point in wall.Path)
                {
                    all.Add(point);
                    all.Add(new P3(point.X, point.Y, point.Z + wall.Height));
                    P3 normal = WallNormalAt(wall.Path, point) * (wall.Thickness / 2.0);
                    all.Add(new P3(point.X + normal.X, point.Y + normal.Y, point.Z + wall.Height));
                    all.Add(new P3(point.X - normal.X, point.Y - normal.Y, point.Z + wall.Height));
                }
            }
        }
        if (all.Count == 0)
        {
            AddNotice(canvas, "The Next3D model contains no geometry that can be rendered in 3D yet.");
            return;
        }

        var map = BuildTransform(canvas, all, zoom, panX, panY, true, yaw, pitch);
        foreach (LevelPanel panel in panels)
        {
            foreach (PolygonShape floor in panel.FloorPlates)
                DrawPath3D(canvas, floor.Outer, map.Project, new SolidColorBrush(Color.FromRgb(111, 145, 166)), 1.2, true);

            foreach (WallShape wall in panel.Walls)
            {
                DrawExtrudedWall(canvas, wall,
                    panel.Openings.Where(opening => opening.HostWallId == wall.Id).ToList(), map.Project);
            }

            foreach (PolygonShape stair in panel.Stairs)
                DrawPath3D(canvas, stair.Outer, map.Project, new SolidColorBrush(Color.FromRgb(211, 165, 107)), 2, true);
            // Room-owned furniture/fixture geometry is currently a 2D footprint only.
            // Do not invent equipment heights or extrude unverified solids in the 3D view.
            foreach (FurnitureFixtureShape component in panel.FurnitureFixtures)
            foreach (PolygonShape geometry in component.Geometries)
            {
                Brush fixtureStroke = FurnitureFixtureBrush(component.ComponentType);
                bool proposedHeight = component.HeightStatus != "confirmed";
                if (component.HeightMm > 0)
                    DrawExtrudedFurnitureFootprint(canvas, geometry, map.Project, fixtureStroke,
                        component.HeightMm, component.BaseOffsetMm, proposedHeight);
                else
                    DrawPath3D(canvas, geometry.Outer, map.Project, fixtureStroke, 1.0, true);
            }
            foreach (PolygonShape hole in panel.Voids)
                DrawPath3D(canvas, hole.Outer, map.Project, new SolidColorBrush(Color.FromRgb(218, 154, 88)), 1.5, true, dashed: true);
        }
    }

    private sealed record ViewMap(double Scale, Func<P3, Point> Project);

    private static ViewMap BuildTransform(Canvas canvas, List<P3> points,
        double zoom, double panX, double panY, bool isometric, double yaw, double pitch)
    {
        Point ProjectRaw(P3 point)
        {
            if (!isometric) return new Point(point.X, point.Y);
            double horizontal = point.X * Math.Cos(yaw) + point.Y * Math.Sin(yaw);
            double depth = -point.X * Math.Sin(yaw) + point.Y * Math.Cos(yaw);
            double vertical = depth * Math.Cos(pitch) - point.Z * Math.Sin(pitch);
            return new Point(horizontal, vertical);
        }
        Point[] projected = points.Select(ProjectRaw).ToArray();
        double minX = projected.Min(p => p.X), maxX = projected.Max(p => p.X);
        double minY = projected.Min(p => p.Y), maxY = projected.Max(p => p.Y);
        const double padding = 54;
        double rangeX = Math.Max(1, maxX - minX), rangeY = Math.Max(1, maxY - minY);
        double fit = Math.Min((canvas.ActualWidth - padding * 2) / rangeX,
                              (canvas.ActualHeight - padding * 2) / rangeY);
        double scale = Math.Max(0.00001, fit * zoom);
        double drawnWidth = rangeX * scale, drawnHeight = rangeY * scale;
        double offsetX = (canvas.ActualWidth - drawnWidth) / 2 + panX;
        double offsetY = (canvas.ActualHeight - drawnHeight) / 2 - panY;
        return new ViewMap(scale, point =>
        {
            Point raw = ProjectRaw(point);
            return new Point(offsetX + (raw.X - minX) * scale,
                canvas.ActualHeight - offsetY - (raw.Y - minY) * scale);
        });
    }

    private static void AddPlanLine(Canvas canvas, Point start, Point end, Brush stroke,
        double thickness, string tooltip, string objectId,
        Action<string, string>? onObjectSelected, string objectType)
    {
        var line = new Polyline
        {
            Points = new PointCollection(new[] { start, end }),
            Stroke = stroke,
            StrokeThickness = thickness,
            StrokeLineJoin = PenLineJoin.Round,
            ToolTip = tooltip,
            Tag = objectId,
            Cursor = System.Windows.Input.Cursors.Hand
        };
        line.MouseLeftButtonDown += (_, e) =>
        {
            onObjectSelected?.Invoke(objectId, objectType);
            e.Handled = true;
        };
        canvas.Children.Add(line);
    }

    private static void DrawExtrudedFurnitureFootprint(Canvas canvas, PolygonShape geometry,
        Func<P3, Point> toCanvas, Brush stroke, double heightMm, double baseOffsetMm, bool dashed)
    {
        // Transparent review envelope from explicit stored footprint and height.
        // It is not a product-solid or fabrication model.
        DrawRing(geometry.Outer);
        foreach (List<P3> hole in geometry.Holes) DrawRing(hole);

        void DrawRing(List<P3> ring)
        {
            if (ring.Count < 3) return;
            List<P3> baseRing = ring.Select(point => point + new P3(0, 0, baseOffsetMm)).ToList();
            List<P3> topRing = baseRing.Select(point => point + new P3(0, 0, heightMm)).ToList();
            DrawPath3D(canvas, baseRing, toCanvas, stroke, 1.1, true, dashed);
            DrawPath3D(canvas, topRing, toCanvas, stroke, 1.3, true, dashed);
            for (int i = 0; i < baseRing.Count - 1; i++)
                DrawPath3D(canvas, new List<P3> { baseRing[i], topRing[i] }, toCanvas,
                    stroke, 0.9, false, dashed);
        }
    }

    private static Brush FurnitureFixtureBrush(string componentType) => componentType switch
    {
        "furniture" => new SolidColorBrush(Color.FromRgb(91, 105, 181)),
        "kitchen_fixture" => new SolidColorBrush(Color.FromRgb(189, 148, 64)),
        "sanitary_fixture" => new SolidColorBrush(Color.FromRgb(63, 157, 173)),
        "laundry_fixture" => new SolidColorBrush(Color.FromRgb(76, 153, 116)),
        _ => new SolidColorBrush(Color.FromRgb(143, 153, 166))
    };

    private static void DrawPolygons(Canvas canvas, IEnumerable<PolygonShape> polygons,
        Func<P3, Point> toCanvas, Brush fill, Brush stroke, double strokeWidth,
        bool addHoles, string? selectedObjectId = null,
        Action<string, string>? onObjectSelected = null, string objectType = "space",
        bool dashed = false)
    {
        foreach (PolygonShape polygon in polygons)
        {
            bool selected = string.Equals(polygon.SelectionKey, selectedObjectId, StringComparison.Ordinal);
            Brush objectStroke = selected ? new SolidColorBrush(Color.FromRgb(255, 194, 93)) : stroke;
            DrawPolygonPath(canvas, polygon.Outer, toCanvas, fill, objectStroke,
                selected ? Math.Max(2.8, strokeWidth * 2.2) : strokeWidth, dashed,
                polygon.Label + " · " + polygon.Id, polygon.SelectionKey, objectType, onObjectSelected);
            if (addHoles)
                foreach (List<P3> hole in polygon.Holes)
                {
                    // Paint the void with the workspace canvas background before
                    // outlining it, so the filled room does not cover the hole.
                    DrawPolygonFill(canvas, hole, toCanvas,
                        new SolidColorBrush(Color.FromRgb(3, 6, 9)));
                    DrawPolygonPath(canvas, hole, toCanvas, Brushes.Transparent, objectStroke,
                        Math.Max(1, strokeWidth), true, "Internal void · " + polygon.Id,
                        polygon.SelectionKey, objectType, onObjectSelected);
                }
        }
    }

    private static void DrawPolygonFill(Canvas canvas, List<P3> points, Func<P3, Point> toCanvas, Brush fill)
    {
        if (points.Count < 3) return;
        canvas.Children.Add(new System.Windows.Shapes.Polygon
        {
            Points = new PointCollection(points.Select(toCanvas)),
            Stroke = Brushes.Transparent,
            Fill = fill,
            IsHitTestVisible = false
        });
    }

    private static void DrawPolygonPath(Canvas canvas, List<P3> points, Func<P3, Point> toCanvas,
        Brush fill, Brush stroke, double strokeWidth, bool dashed, string tooltip,
        string? objectId = null, string objectType = "space",
        Action<string, string>? onObjectSelected = null)
    {
        if (points.Count < 3) return;
        var shape = new Polyline
        {
            Points = new PointCollection(points.Select(toCanvas).Append(toCanvas(points[0]))),
            Stroke = stroke,
            StrokeThickness = strokeWidth,
            StrokeLineJoin = PenLineJoin.Round,
            StrokeDashArray = dashed ? new DoubleCollection { 5, 3 } : null,
            Fill = Brushes.Transparent,
            ToolTip = tooltip,
            Tag = objectId,
            Cursor = objectId is null ? System.Windows.Input.Cursors.Arrow : System.Windows.Input.Cursors.Hand
        };
        if (objectId is not null)
            shape.MouseLeftButtonDown += (_, e) =>
            {
                onObjectSelected?.Invoke(objectId, objectType);
                e.Handled = true;
            };
        canvas.Children.Add(shape);
        if (fill != Brushes.Transparent)
        {
            var polygon = new System.Windows.Shapes.Polygon
            {
                Points = new PointCollection(points.Select(toCanvas)),
                Stroke = Brushes.Transparent,
                Fill = fill,
                IsHitTestVisible = false
            };
            canvas.Children.Insert(Math.Max(0, canvas.Children.Count - 1), polygon);
        }
    }

    private static void DrawPath3D(Canvas canvas, List<P3> points, Func<P3, Point> toCanvas,
        Brush stroke, double thickness, bool closed, bool dashed = false)
    {
        if (points.Count < 2) return;
        var projected = points.Select(toCanvas).ToList();
        if (closed) projected.Add(projected[0]);
        canvas.Children.Add(new Polyline
        {
            Points = new PointCollection(projected),
            Stroke = stroke,
            StrokeThickness = thickness,
            StrokeDashArray = dashed ? new DoubleCollection { 5, 3 } : null,
            StrokeLineJoin = PenLineJoin.Round,
            Fill = Brushes.Transparent,
            IsHitTestVisible = false
        });
    }

    private static void DrawExtrudedWall(Canvas canvas, WallShape wall,
        List<OpeningShape> openings, Func<P3, Point> toCanvas)
    {
        if (wall.Path.Count < 2 || wall.Height <= 0 || wall.Thickness <= 0) return;
        double totalLength = PathLength(wall.Path);
        if (totalLength <= 1e-6) return;

        // Split the wall at every hosted opening station. Solid wall surfaces are
        // omitted through the actual opening height, while lower sills and upper
        // lintel zones remain. This is a geometric cut, not a painted-on symbol.
        var stations = new SortedSet<double> { 0, totalLength };
        foreach (OpeningShape opening in openings)
        {
            if (opening.Width <= 0 || opening.Station < 0 ||
                opening.Station >= totalLength || opening.Station + opening.Width <= 0)
                continue;
            stations.Add(Math.Clamp(opening.Station, 0, totalLength));
            stations.Add(Math.Clamp(opening.Station + opening.Width, 0, totalLength));
        }

        double[] breaks = stations.ToArray();
        for (int i = 0; i < breaks.Length - 1; i++)
        {
            double start = breaks[i], end = breaks[i + 1];
            if (end - start <= 1e-6) continue;
            P3 a = PointAtStation(wall.Path, start), b = PointAtStation(wall.Path, end);
            double mid = (start + end) / 2.0;
            OpeningShape? opening = openings.FirstOrDefault(item =>
                mid > item.Station - 1e-6 && mid < item.Station + item.Width + 1e-6);
            if (opening is null)
            {
                DrawWallPrism(canvas, wall, a, b, 0, wall.Height, toCanvas);
                continue;
            }

            double openingBottom = Math.Clamp(opening.Sill, 0, wall.Height);
            double openingTop = Math.Clamp(opening.Sill + opening.Height, openingBottom, wall.Height);
            if (openingBottom > 1e-6)
                DrawWallPrism(canvas, wall, a, b, 0, openingBottom, toCanvas);
            if (openingTop < wall.Height - 1e-6)
                DrawWallPrism(canvas, wall, a, b, openingTop, wall.Height, toCanvas);
            DrawOpeningReveal(canvas, wall, a, b, openingBottom, openingTop, toCanvas);
        }
    }

    private static void DrawWallPrism(Canvas canvas, WallShape wall, P3 a, P3 b,
        double bottomOffset, double topOffset, Func<P3, Point> toCanvas)
    {
        if (topOffset <= bottomOffset + 1e-6) return;
        P3 direction = b - a;
        double length = Math.Sqrt(direction.X * direction.X + direction.Y * direction.Y);
        if (length <= 1e-6) return;
        P3 normal = new(-direction.Y / length * wall.Thickness / 2.0,
                         direction.X / length * wall.Thickness / 2.0, 0);

        P3 aPlusBottom = new(a.X + normal.X, a.Y + normal.Y, a.Z + bottomOffset);
        P3 bPlusBottom = new(b.X + normal.X, b.Y + normal.Y, b.Z + bottomOffset);
        P3 aMinusBottom = new(a.X - normal.X, a.Y - normal.Y, a.Z + bottomOffset);
        P3 bMinusBottom = new(b.X - normal.X, b.Y - normal.Y, b.Z + bottomOffset);
        P3 aPlusTop = new(aPlusBottom.X, aPlusBottom.Y, a.Z + topOffset);
        P3 bPlusTop = new(bPlusBottom.X, bPlusBottom.Y, b.Z + topOffset);
        P3 aMinusTop = new(aMinusBottom.X, aMinusBottom.Y, a.Z + topOffset);
        P3 bMinusTop = new(bMinusBottom.X, bMinusBottom.Y, b.Z + topOffset);

        Color faceColor = wall.Type == "external"
            ? Color.FromArgb(148, 151, 179, 198)
            : Color.FromArgb(125, 91, 131, 153);
        Brush fill = new SolidColorBrush(faceColor);
        Brush edge = wall.Type == "external"
            ? new SolidColorBrush(Color.FromRgb(205, 222, 235))
            : new SolidColorBrush(Color.FromRgb(141, 177, 199));

        AddFace(canvas, new[] { aPlusBottom, bPlusBottom, bPlusTop, aPlusTop }, toCanvas, fill, edge, 1.2);
        AddFace(canvas, new[] { aMinusBottom, aMinusTop, bMinusTop, bMinusBottom }, toCanvas, fill, edge, 1.2);
        AddFace(canvas, new[] { aPlusTop, bPlusTop, bMinusTop, aMinusTop }, toCanvas, fill, edge, 0.9);
        AddFace(canvas, new[] { aPlusBottom, aMinusBottom, bMinusBottom, bPlusBottom }, toCanvas, fill, edge, 0.6);
        AddFace(canvas, new[] { aPlusBottom, aPlusTop, aMinusTop, aMinusBottom }, toCanvas, fill, edge, 0.9);
        AddFace(canvas, new[] { bPlusBottom, bMinusBottom, bMinusTop, bPlusTop }, toCanvas, fill, edge, 0.9);
    }

    private static void DrawOpeningReveal(Canvas canvas, WallShape wall, P3 a, P3 b,
        double bottomOffset, double topOffset, Func<P3, Point> toCanvas)
    {
        P3 direction = b - a;
        double length = Math.Sqrt(direction.X * direction.X + direction.Y * direction.Y);
        if (length <= 1e-6 || topOffset <= bottomOffset + 1e-6) return;
        P3 normal = new(-direction.Y / length * wall.Thickness / 2.0,
                         direction.X / length * wall.Thickness / 2.0, 0);
        P3 aFront = a + normal, aBack = a - normal;
        P3 bFront = b + normal, bBack = b - normal;
        P3 aFrontBottom = new(aFront.X, aFront.Y, a.Z + bottomOffset);
        P3 aBackBottom = new(aBack.X, aBack.Y, a.Z + bottomOffset);
        P3 bFrontBottom = new(bFront.X, bFront.Y, b.Z + bottomOffset);
        P3 bBackBottom = new(bBack.X, bBack.Y, b.Z + bottomOffset);
        P3 aFrontTop = new(aFront.X, aFront.Y, a.Z + topOffset);
        P3 aBackTop = new(aBack.X, aBack.Y, a.Z + topOffset);
        P3 bFrontTop = new(bFront.X, bFront.Y, b.Z + topOffset);
        P3 bBackTop = new(bBack.X, bBack.Y, b.Z + topOffset);
        Brush reveal = new SolidColorBrush(Color.FromRgb(232, 177, 102));
        DrawPath3D(canvas, new List<P3> { aFrontBottom, aFrontTop }, toCanvas, reveal, 1.4, false);
        DrawPath3D(canvas, new List<P3> { aBackBottom, aBackTop }, toCanvas, reveal, 1.2, false);
        DrawPath3D(canvas, new List<P3> { bFrontBottom, bFrontTop }, toCanvas, reveal, 1.4, false);
        DrawPath3D(canvas, new List<P3> { bBackBottom, bBackTop }, toCanvas, reveal, 1.2, false);
        DrawPath3D(canvas, new List<P3> { aFrontTop, bFrontTop }, toCanvas, reveal, 1.5, false);
        DrawPath3D(canvas, new List<P3> { aBackTop, bBackTop }, toCanvas, reveal, 1.2, false);
        if (bottomOffset > 1e-6)
        {
            DrawPath3D(canvas, new List<P3> { aFrontBottom, bFrontBottom }, toCanvas, reveal, 1.1, false);
            DrawPath3D(canvas, new List<P3> { aBackBottom, bBackBottom }, toCanvas, reveal, 1.1, false);
        }
    }

    private static P3 PointAtStation(List<P3> path, double station)
    {
        if (path.Count == 0) return new P3(0, 0, 0);
        double remaining = Math.Max(0, station);
        for (int i = 0; i < path.Count - 1; i++)
        {
            P3 a = path[i], b = path[i + 1];
            double segmentLength = Distance(a, b);
            if (segmentLength <= 1e-9) continue;
            if (remaining <= segmentLength)
                return Lerp(a, b, remaining / segmentLength);
            remaining -= segmentLength;
        }
        return path[^1];
    }

    private static double PathLength(List<P3> path)
    {
        double length = 0;
        for (int i = 0; i < path.Count - 1; i++) length += Distance(path[i], path[i + 1]);
        return length;
    }

    private static void AddFace(Canvas canvas, IEnumerable<P3> vertices, Func<P3, Point> toCanvas,
        Brush fill, Brush stroke, double strokeWidth)
    {
        var points = new PointCollection(vertices.Select(toCanvas));
        if (points.Count < 3) return;
        canvas.Children.Add(new System.Windows.Shapes.Polygon
        {
            Points = points,
            Fill = fill,
            Stroke = stroke,
            StrokeThickness = strokeWidth,
            StrokeLineJoin = PenLineJoin.Round,
            IsHitTestVisible = false
        });
    }

    private static List<PolygonShape> ReadPolygons(JsonElement geometry, string id, string label,
        Dictionary<string, Frame> frames, string frameId, string siteFrameId, string selectionKey)
    {
        var output = new List<PolygonShape>();
        if (geometry.ValueKind != JsonValueKind.Object ||
            !geometry.TryGetProperty("components", out JsonElement components) ||
            components.ValueKind != JsonValueKind.Array) return output;
        int index = 0;
        foreach (JsonElement component in components.EnumerateArray())
        {
            if (!component.TryGetProperty("outer_ring", out JsonElement outerRing)) continue;
            List<P3> outer = FlattenRing(outerRing);
            if (outer.Count < 3) continue;
            var holes = new List<List<P3>>();
            if (component.TryGetProperty("holes", out JsonElement holeArray) &&
                holeArray.ValueKind == JsonValueKind.Array)
            {
                foreach (JsonElement hole in holeArray.EnumerateArray())
                {
                    List<P3> points = FlattenRing(hole);
                    if (points.Count >= 3) holes.Add(points.Select(point =>
                        TransformToSite(point, frames, frameId, siteFrameId)).ToList());
                }
            }
            output.Add(new PolygonShape(
                outer.Select(point => TransformToSite(point, frames, frameId, siteFrameId)).ToList(),
                holes, id + (index == 0 ? "" : "-" + index.ToString(CultureInfo.InvariantCulture)),
                label, selectionKey));
            index++;
        }
        return output;
    }

    private static List<P3> FlattenRing(JsonElement ring)
    {
        var points = new List<P3>();
        if (ReadString(ring, "kind") == "linear")
        {
            if (ring.TryGetProperty("points", out JsonElement items) && items.ValueKind == JsonValueKind.Array)
                foreach (JsonElement item in items.EnumerateArray())
                    if (TryPoint(item, out P3 point)) points.Add(point);
        }
        else if (ReadString(ring, "kind") == "curve_chain" &&
                 ring.TryGetProperty("segments", out JsonElement segments) &&
                 segments.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement segment in segments.EnumerateArray())
            {
                List<P3> part = FlattenSegment(segment);
                if (part.Count < 2) continue;
                if (points.Count == 0) points.AddRange(part);
                else if (Distance(points[^1], part[0]) < 5.0) points.AddRange(part.Skip(1));
                else points.AddRange(part);
            }
        }
        if (points.Count >= 3 && Distance(points[0], points[^1]) > 1e-6)
            points.Add(points[0]);
        if (points.Count > 1 && Distance(points[0], points[^1]) <= 1e-6)
            points.RemoveAt(points.Count - 1);
        return points;
    }

    private static List<P3> FlattenPath(JsonElement path)
    {
        var points = new List<P3>();
        if (!path.TryGetProperty("segments", out JsonElement segments) ||
            segments.ValueKind != JsonValueKind.Array) return points;
        foreach (JsonElement segment in segments.EnumerateArray())
        {
            List<P3> part = FlattenSegment(segment);
            if (part.Count < 2) continue;
            if (points.Count == 0) points.AddRange(part);
            else if (Distance(points[^1], part[0]) < 5.0) points.AddRange(part.Skip(1));
            else points.AddRange(part);
        }
        return points;
    }

    private static List<P3> FlattenSegment(JsonElement segment)
    {
        string kind = ReadString(segment, "kind");
        if (kind == "line" && TryPoint(segment.GetProperty("start_mm"), out P3 start) &&
            TryPoint(segment.GetProperty("end_mm"), out P3 end))
            return new List<P3> { start, end };

        if (kind == "arc")
        {
            if (!TryPoint(segment.GetProperty("center_mm"), out P3 centre)) return new();
            double radius = ReadDouble(segment, "radius_mm");
            double startAngle = ReadDouble(segment, "start_angle_degrees") * Math.PI / 180.0;
            double sweep = ReadDouble(segment, "sweep_angle_degrees") * Math.PI / 180.0;
            if (radius <= 0 || Math.Abs(sweep) <= 1e-8) return new();
            int count = Math.Max(8, Math.Min(512, (int)Math.Ceiling(Math.Abs(sweep) / (Math.PI / 36))));
            return Enumerable.Range(0, count + 1).Select(i =>
            {
                double angle = startAngle + sweep * i / count;
                return new P3(centre.X + radius * Math.Cos(angle), centre.Y + radius * Math.Sin(angle), 0);
            }).ToList();
        }

        if (kind == "cubic_bezier" &&
            segment.TryGetProperty("control_points_mm", out JsonElement controls) &&
            controls.ValueKind == JsonValueKind.Array && controls.GetArrayLength() == 4 &&
            TryPoint(controls[0], out P3 p0) && TryPoint(controls[1], out P3 p1) &&
            TryPoint(controls[2], out P3 p2) && TryPoint(controls[3], out P3 p3))
        {
            return Enumerable.Range(0, 33).Select(i =>
            {
                double t = i / 32.0, u = 1 - t;
                return new P3(
                    u * u * u * p0.X + 3 * u * u * t * p1.X + 3 * u * t * t * p2.X + t * t * t * p3.X,
                    u * u * u * p0.Y + 3 * u * u * t * p1.Y + 3 * u * t * t * p2.Y + t * t * t * p3.Y,
                    0);
            }).ToList();
        }

        if (kind == "nurbs")
            return FlattenNurbs(segment);
        return new List<P3>();
    }

    private static List<P3> FlattenNurbs(JsonElement segment)
    {
        if (!segment.TryGetProperty("degree", out JsonElement degreeNode) || !degreeNode.TryGetInt32(out int degree) ||
            !segment.TryGetProperty("control_points_mm", out JsonElement cp) || cp.ValueKind != JsonValueKind.Array ||
            !segment.TryGetProperty("knots", out JsonElement knotNode) || knotNode.ValueKind != JsonValueKind.Array)
            return new();
        var controls = cp.EnumerateArray().Select(item => TryPoint(item, out P3 point) ? point : new P3(double.NaN, double.NaN, 0)).ToArray();
        if (degree < 1 || degree > 15 || controls.Length < degree + 1 ||
            controls.Any(item => !double.IsFinite(item.X) || !double.IsFinite(item.Y))) return new();
        var knots = knotNode.EnumerateArray().Select(item => item.ValueKind == JsonValueKind.Number ? item.GetDouble() : double.NaN).ToArray();
        if (knots.Length != controls.Length + degree + 1 || knots.Any(item => !double.IsFinite(item)) ||
            knots.Zip(knots.Skip(1), (a,b) => a <= b).Any(ok => !ok)) return new();
        var weights = segment.TryGetProperty("weights", out JsonElement weightsNode) &&
                      weightsNode.ValueKind == JsonValueKind.Array
            ? weightsNode.EnumerateArray().Select(item => item.GetDouble()).ToArray()
            : Enumerable.Repeat(1.0, controls.Length).ToArray();
        if (weights.Length != controls.Length || weights.Any(item => !double.IsFinite(item) || item <= 0)) return new();
        double start = knots[degree], end = knots[controls.Length];
        if (end <= start) return new();
        return Enumerable.Range(0, 49).Select(i =>
        {
            double u = start + (end - start) * i / 48.0;
            int span = FindKnotSpan(u, degree, controls.Length - 1, knots);
            var work = new (double X, double Y, double W)[degree + 1];
            for (int j = 0; j <= degree; j++)
            {
                int idx = span - degree + j;
                work[j] = (controls[idx].X * weights[idx], controls[idx].Y * weights[idx], weights[idx]);
            }
            for (int r = 1; r <= degree; r++)
                for (int j = degree; j >= r; j--)
                {
                    int idx = span - degree + j;
                    double denom = knots[idx + degree + 1 - r] - knots[idx];
                    double alpha = Math.Abs(denom) < 1e-12 ? 0 : (u - knots[idx]) / denom;
                    var a = work[j - 1]; var b = work[j];
                    work[j] = ((1-alpha)*a.X+alpha*b.X,(1-alpha)*a.Y+alpha*b.Y,(1-alpha)*a.W+alpha*b.W);
                }
            var v = work[degree];
            return v.W <= 1e-12 ? new P3(double.NaN,double.NaN,0) : new P3(v.X/v.W,v.Y/v.W,0);
        }).Where(p => double.IsFinite(p.X) && double.IsFinite(p.Y)).ToList();
    }

    private static int FindKnotSpan(double u, int degree, int n, double[] knots)
    {
        if (u >= knots[n + 1]) return n;
        if (u <= knots[degree]) return degree;
        int low = degree, high = n + 1, mid = (low + high) / 2;
        while (u < knots[mid] || u >= knots[mid + 1])
        {
            if (u < knots[mid]) high = mid;
            else low = mid;
            mid = (low + high) / 2;
        }
        return mid;
    }

    private static Dictionary<string, Frame> ReadFrames(JsonElement array)
    {
        var result = new Dictionary<string, Frame>(StringComparer.Ordinal);
        foreach (JsonElement item in array.EnumerateArray())
        {
            string id = ReadString(item, "id");
            string? parent = item.TryGetProperty("parent_frame_id", out JsonElement parentValue) &&
                parentValue.ValueKind == JsonValueKind.String ? parentValue.GetString() : null;
            double[]? transform = item.TryGetProperty("transform_to_parent", out JsonElement matrix) &&
                matrix.ValueKind == JsonValueKind.Array ? matrix.EnumerateArray().Select(x => x.GetDouble()).ToArray() : null;
            result[id] = new Frame(id, parent, transform);
        }
        return result;
    }

    private static P3 TransformToSite(P3 point, Dictionary<string, Frame> frames, string frameId, string siteFrameId)
    {
        string current = frameId;
        P3 value = point;
        var seen = new HashSet<string>(StringComparer.Ordinal);
        while (!string.Equals(current, siteFrameId, StringComparison.Ordinal))
        {
            if (!seen.Add(current) || !frames.TryGetValue(current, out Frame? frame) ||
                frame.Parent is null || frame.Transform is null || frame.Transform.Length != 16)
                break;
            double[] m = frame.Transform;
            value = new P3(
                m[0] * value.X + m[1] * value.Y + m[2] * value.Z + m[3],
                m[4] * value.X + m[5] * value.Y + m[6] * value.Z + m[7],
                m[8] * value.X + m[9] * value.Y + m[10] * value.Z + m[11]);
            current = frame.Parent;
        }
        return value;
    }

    private static List<P3> SlicePath(List<P3> path, double start, double width)
    {
        var result = new List<P3>();
        if (path.Count < 2 || start < 0 || width <= 0) return result;
        double position = 0, end = start + width;
        P3? startPoint = null, endPoint = null;
        for (int i = 0; i < path.Count - 1; i++)
        {
            P3 a = path[i], b = path[i + 1];
            double length = Distance(a, b);
            if (length <= 1e-9) continue;
            double segmentStart = position, segmentEnd = position + length;
            if (startPoint is null && start <= segmentEnd)
                startPoint = Lerp(a, b, Math.Max(0, Math.Min(1, (start - segmentStart) / length)));
            if (startPoint is not null && segmentStart <= end)
            {
                if (result.Count == 0) result.Add(startPoint.Value);
                if (segmentEnd <= end) result.Add(b);
                else
                {
                    endPoint = Lerp(a, b, Math.Max(0, Math.Min(1, (end - segmentStart) / length)));
                    result.Add(endPoint.Value);
                    break;
                }
            }
            position = segmentEnd;
        }
        return result;
    }

    private static (double MinX, double MinY, double MaxX, double MaxY) GetPlanBounds(LevelPanel panel)
    {
        List<P3> points = GetPanelPoints(panel).ToList();
        if (points.Count == 0) return (0, 0, 1, 1);
        return (points.Min(p => p.X), points.Min(p => p.Y), points.Max(p => p.X), points.Max(p => p.Y));
    }

    private static IEnumerable<P3> GetPanelPoints(LevelPanel panel)
    {
        foreach (PolygonShape shape in panel.FloorPlates.Concat(panel.Spaces).Concat(panel.Voids).Concat(panel.Stairs))
        {
            foreach (P3 p in shape.Outer) yield return p;
            foreach (var hole in shape.Holes)
                foreach (P3 p in hole) yield return p;
        }
        foreach (OpeningShape opening in panel.Openings)
        foreach (PolygonShape swing in opening.SwingClearanceGeometry)
        {
            foreach (P3 point in swing.Outer) yield return point;
            foreach (List<P3> hole in swing.Holes)
                foreach (P3 point in hole) yield return point;
        }
        foreach (FurnitureFixtureShape component in panel.FurnitureFixtures)
        foreach (PolygonShape geometry in component.Geometries)
        {
            foreach (P3 point in geometry.Outer)
            {
                P3 basePoint = point + new P3(0, 0, component.BaseOffsetMm);
                yield return basePoint;
                if (component.HeightMm > 0)
                    yield return basePoint + new P3(0, 0, component.HeightMm);
            }
            foreach (List<P3> hole in geometry.Holes)
                foreach (P3 point in hole)
                {
                    P3 basePoint = point + new P3(0, 0, component.BaseOffsetMm);
                    yield return basePoint;
                    if (component.HeightMm > 0)
                        yield return basePoint + new P3(0, 0, component.HeightMm);
                }
        }
        foreach (WallShape wall in panel.Walls)
            foreach (P3 point in wall.Path) yield return point;
    }

    private static P3 GetPanelCentre(LevelPanel panel)
    {
        List<P3> points = GetPanelPoints(panel).ToList();
        if (points.Count == 0) return new P3(0, 0, 0);
        return new P3(points.Average(p => p.X), points.Average(p => p.Y), 0);
    }

    private static P3 PolygonCentroid(List<P3> points) =>
        new(points.Take(Math.Max(1, points.Count)).Average(p => p.X),
            points.Take(Math.Max(1, points.Count)).Average(p => p.Y), 0);

    private static P3 WallNormalAt(List<P3> path, P3 point)
    {
        if (path.Count < 2) return new P3(0, 0, 0);
        P3 direction = path[^1] - path[0];
        double length = Math.Sqrt(direction.X * direction.X + direction.Y * direction.Y);
        return length <= 1e-8 ? new P3(0, 0, 0) :
            new P3(-direction.Y / length, direction.X / length, 0);
    }

    private static double Distance(P3 a, P3 b)
    {
        double dx = a.X - b.X, dy = a.Y - b.Y, dz = a.Z - b.Z;
        return Math.Sqrt(dx * dx + dy * dy + dz * dz);
    }

    private static P3 Lerp(P3 a, P3 b, double t) => a + (b - a) * t;

    private static string ReadString(JsonElement item, string property)
        => item.ValueKind == JsonValueKind.Object && item.TryGetProperty(property, out JsonElement value) &&
           value.ValueKind == JsonValueKind.String ? value.GetString() ?? "" : "";

    private static double ReadDouble(JsonElement item, string property)
        => item.ValueKind == JsonValueKind.Object && item.TryGetProperty(property, out JsonElement value) &&
           value.ValueKind == JsonValueKind.Number ? value.GetDouble() : 0;

    private static int ReadInt(JsonElement item, string property)
        => item.ValueKind == JsonValueKind.Object && item.TryGetProperty(property, out JsonElement value) &&
           value.TryGetInt32(out int result) ? result : 0;

    private static bool TryPoint(JsonElement item, out P3 point)
    {
        if (item.ValueKind == JsonValueKind.Array && item.GetArrayLength() is 2 or 3)
        {
            double z = item.GetArrayLength() == 3 ? item[2].GetDouble() : 0;
            point = new P3(item[0].GetDouble(), item[1].GetDouble(), z);
            return double.IsFinite(point.X) && double.IsFinite(point.Y) && double.IsFinite(point.Z);
        }
        point = new P3(0, 0, 0);
        return false;
    }

    private static double[]? ReadVector(JsonElement array)
    {
        if (array.ValueKind != JsonValueKind.Array) return null;
        return array.EnumerateArray().Select(item => item.GetDouble()).ToArray();
    }

    private static bool TryClipGridAxisToBounds(P3 point, P3 direction,
        (double MinX, double MinY, double MaxX, double MaxY) bounds,
        out P3 start, out P3 end)
    {
        // Liang-Barsky/slab clipping keeps the grid axis and its label within the
        // rendered level bounds. It works for rotated and skewed line directions.
        double minimum = double.NegativeInfinity;
        double maximum = double.PositiveInfinity;
        if (!ClipAxis(point.X, direction.X, bounds.MinX, bounds.MaxX, ref minimum, ref maximum) ||
            !ClipAxis(point.Y, direction.Y, bounds.MinY, bounds.MaxY, ref minimum, ref maximum) ||
            !double.IsFinite(minimum) || !double.IsFinite(maximum) || maximum <= minimum)
        {
            start = new P3(0, 0, 0);
            end = new P3(0, 0, 0);
            return false;
        }

        start = point + direction * minimum;
        end = point + direction * maximum;
        return true;
    }

    private static bool ClipAxis(double origin, double direction, double minimumBound, double maximumBound,
        ref double minimum, ref double maximum)
    {
        if (Math.Abs(direction) <= 1e-10)
            return origin >= minimumBound && origin <= maximumBound;
        double first = (minimumBound - origin) / direction;
        double second = (maximumBound - origin) / direction;
        if (first > second) (first, second) = (second, first);
        minimum = Math.Max(minimum, first);
        maximum = Math.Min(maximum, second);
        return maximum >= minimum;
    }

    private static void AddSelectionOverlay(Canvas canvas, string objectId, string objectType, bool isometric)
    {
        var label = new TextBlock
        {
            Text = "NEXT3D SELECTION  ·  " + objectType.ToUpperInvariant() + "  ·  " + objectId +
                (isometric ? "  ·  switch to PLAN VIEW for semantic selection" : "  ·  selected in internal model only"),
            Foreground = new SolidColorBrush(Color.FromRgb(255, 222, 166)),
            FontSize = 10,
            Background = new SolidColorBrush(Color.FromArgb(230, 52, 39, 22)),
            Padding = new Thickness(8, 5, 8, 5),
            IsHitTestVisible = false
        };
        Canvas.SetLeft(label, 10);
        Canvas.SetTop(label, 44);
        canvas.Children.Add(label);
    }

    private static void AddGridWarning(Canvas canvas, string text)
    {
        var label = new TextBlock
        {
            Text = "GRID VIEW LIMITATION · " + text,
            Foreground = new SolidColorBrush(Color.FromRgb(224, 187, 133)),
            FontSize = 9,
            Background = new SolidColorBrush(Color.FromArgb(225, 38, 29, 20)),
            Padding = new Thickness(6, 3, 6, 3),
            TextWrapping = TextWrapping.Wrap,
            MaxWidth = Math.Max(280, canvas.ActualWidth - 32),
            IsHitTestVisible = false
        };
        Canvas.SetLeft(label, 10);
        Canvas.SetTop(label, 42 + canvas.Children.OfType<TextBlock>().Count(item =>
            item.Text.StartsWith("GRID VIEW LIMITATION · ", StringComparison.Ordinal)) * 28);
        canvas.Children.Add(label);
    }

    private static void AddNotice(Canvas canvas, string text)
    {
        canvas.Children.Clear();
        canvas.Children.Add(new TextBlock
        {
            Text = text,
            Foreground = new SolidColorBrush(Color.FromRgb(145, 165, 183)),
            FontSize = 13,
            TextWrapping = TextWrapping.Wrap,
            MaxWidth = Math.Max(300, canvas.ActualWidth - 96),
            Margin = new Thickness(30, 72, 30, 30)
        });
    }

    private static void AddOverlay(Canvas canvas, string text)
    {
        var label = new TextBlock
        {
            Text = text,
            Foreground = new SolidColorBrush(Color.FromRgb(150, 174, 193)),
            FontSize = 10,
            Background = new SolidColorBrush(Color.FromArgb(220, 8, 15, 23)),
            Padding = new Thickness(8, 5, 8, 5),
            IsHitTestVisible = false
        };
        Canvas.SetLeft(label, 10);
        Canvas.SetTop(label, 10);
        canvas.Children.Add(label);
    }

    private static void AddFooter(Canvas canvas, string text)
    {
        var label = new TextBlock
        {
            Text = text,
            Foreground = new SolidColorBrush(Color.FromRgb(144, 170, 190)),
            FontSize = 9,
            Background = new SolidColorBrush(Color.FromArgb(220, 8, 15, 23)),
            Padding = new Thickness(8, 5, 8, 5),
            IsHitTestVisible = false,
            TextWrapping = TextWrapping.Wrap,
            MaxWidth = Math.Max(300, canvas.ActualWidth - 24)
        };
        Canvas.SetLeft(label, 10);
        Canvas.SetBottom(label, 10);
        canvas.Children.Add(label);
    }

    private static void AddPanelTitle(Canvas canvas, Point position, string text)
    {
        var label = new TextBlock
        {
            Text = text,
            Foreground = new SolidColorBrush(Color.FromRgb(205, 220, 233)),
            FontSize = 10,
            Background = new SolidColorBrush(Color.FromArgb(220, 8, 15, 23)),
            Padding = new Thickness(5, 3, 5, 3),
            IsHitTestVisible = false
        };
        Canvas.SetLeft(label, position.X + 8);
        Canvas.SetTop(label, position.Y - 24);
        canvas.Children.Add(label);
    }

    private static string RenderKey(string projectId, int revision, string hash,
        bool isometric, double yaw, double pitch, double zoom, double panX, double panY, Canvas canvas,
        string? selectedObjectId = null, string? selectedObjectType = null) =>
        string.Join("|", "architecture", projectId, revision, hash, isometric ? "iso" : "plan",
            yaw.ToString("0.0000", CultureInfo.InvariantCulture),
            pitch.ToString("0.0000", CultureInfo.InvariantCulture),
            zoom.ToString("0.0000", CultureInfo.InvariantCulture),
            panX.ToString("0.0", CultureInfo.InvariantCulture),
            panY.ToString("0.0", CultureInfo.InvariantCulture),
            selectedObjectId ?? "",
            selectedObjectType ?? "",
            canvas.ActualWidth.ToString("0.0", CultureInfo.InvariantCulture),
            canvas.ActualHeight.ToString("0.0", CultureInfo.InvariantCulture));


}
