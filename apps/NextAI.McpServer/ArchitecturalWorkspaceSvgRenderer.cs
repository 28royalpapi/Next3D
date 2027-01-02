using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Produces an internal, review-only 2D floor-plan drawing from the canonical
/// Next3D semantic model. It does not author or mutate the model.
/// </summary>
internal static class ArchitecturalWorkspaceSvgRenderer
{
    private const int MaximumSvgCharacters = 8 * 1024 * 1024;

    private readonly record struct Point(double X, double Y)
    {
        public static Point operator +(Point a, Point b) => new(a.X + b.X, a.Y + b.Y);
        public static Point operator -(Point a, Point b) => new(a.X - b.X, a.Y - b.Y);
        public static Point operator *(Point a, double scale) => new(a.X * scale, a.Y * scale);
    }
    private sealed record Polygon(Point[] Outer, List<Point[]> Holes);
    private sealed record Bounds(double MinX, double MinY, double MaxX, double MaxY)
    {
        public double Width => MaxX - MinX;
        public double Height => MaxY - MinY;
    }
    private sealed record WallPath(string Id, string Type, double Thickness, Point[] Points);

    public static object RenderPlanView(JsonElement model, string buildingId, string levelId)
    {
        Require(model.ValueKind == JsonValueKind.Object &&
                Text(model, "schema_version") == "nextai.architectural-building-model.v2",
            "The internal plan renderer requires a validated architectural building-model v2.");
        Require(!string.IsNullOrWhiteSpace(buildingId) && !string.IsNullOrWhiteSpace(levelId),
            "building_id and level_id are required.");

        JsonElement building = FindById(model.GetProperty("buildings"), buildingId, "building");
        JsonElement level = FindById(building.GetProperty("levels"), levelId, "level");
        double tolerance = Number(model, "geometry_tolerance_mm", 2.0);

        List<Polygon> floorPlate = ReadPolygons(level.GetProperty("floor_plate"), tolerance, "floor_plate");
        Bounds bounds = BoundsOf(floorPlate);
        double margin = Math.Max(750.0, Math.Max(bounds.Width, bounds.Height) * 0.055);
        Bounds viewBounds = new(bounds.MinX - margin, bounds.MinY - margin,
            bounds.MaxX + margin, bounds.MaxY + margin);
        double fontSize = Math.Clamp(Math.Min(bounds.Width, bounds.Height) * 0.022, 90, 260);
        var warnings = new List<string>();
        var wallPaths = new Dictionary<string, WallPath>(StringComparer.Ordinal);
        var svg = new StringBuilder(Math.Min(256_000, MaximumSvgCharacters));

        svg.Append("<?xml version=\"1.0\" encoding=\"UTF-8\"?>");
        svg.Append("<svg xmlns=\"http://www.w3.org/2000/svg\" version=\"1.1\" ");
        svg.Append("role=\"img\" aria-label=\"Next3D internal floor plan: ");
        svg.Append(Xml(Text(level, "name")));
        svg.Append("\" viewBox=\"");
        svg.Append(F(viewBounds.MinX)).Append(' ').Append(F(-viewBounds.MaxY)).Append(' ')
            .Append(F(viewBounds.Width)).Append(' ').Append(F(viewBounds.Height)).Append("\">");
        svg.Append("<title>Next3D internal floor plan — ").Append(Xml(Text(level, "name"))).Append("</title>");
        svg.Append("<defs><pattern id=\"void-hatch\" width=\"180\" height=\"180\" patternUnits=\"userSpaceOnUse\">");
        svg.Append("<path d=\"M0 180 L180 0\" stroke=\"#94a3b8\" stroke-width=\"16\"/>");
        svg.Append("</pattern></defs>");
        svg.Append("<rect x=\"").Append(F(viewBounds.MinX)).Append("\" y=\"").Append(F(-viewBounds.MaxY))
            .Append("\" width=\"").Append(F(viewBounds.Width)).Append("\" height=\"")
            .Append(F(viewBounds.Height)).Append("\" fill=\"#ffffff\"/>");

        // Floor plate: multi-component boundaries and holes use even-odd fill.
        svg.Append("<g id=\"floor-plate\" data-object-type=\"floor_plate\">");
        AppendPolygon(svg, floorPlate, "#f8fafc", "#94a3b8", Math.Max(24, fontSize * 0.08));
        svg.Append("</g>");

        // Room surfaces and labels are measured from the same adaptive curves
        // used by the canonical validator; labelled areas are geometry-derived.
        int roomCount = 0;
        int furnitureFixtureCount = 0;
        var roomDimensionRows = new List<object>();
        JsonElement spaces = level.GetProperty("spaces");
        foreach (JsonElement space in spaces.EnumerateArray())
        {
            string id = Text(space, "id");
            string name = Text(space, "name");
            List<Polygon> polygons = ReadPolygons(space.GetProperty("geometry"), tolerance, "space[" + id + "]");
            double area = PolygonArea(polygons) / 1_000_000.0;
            Point centroid = PolygonCentroid(polygons);
            Bounds roomBounds = BoundsOf(polygons);
            roomDimensionRows.Add(new
            {
                space_id = id,
                name,
                bounding_box_width_mm = roomBounds.Width,
                bounding_box_depth_mm = roomBounds.Height,
                measurement_basis = "axis_aligned_geometry_bounding_box_not_internal_clear_dimensions",
                geometry_kind = "geometry_derived_room_extents"
            });
            string fill = SpaceFill(Text(space, "space_type"));
            svg.Append("<g id=\"space-").Append(XmlId(id)).Append("\" data-object-id=\"")
                .Append(Xml(id)).Append("\" data-object-type=\"space\" data-space-type=\"")
                .Append(Xml(Text(space, "space_type"))).Append("\">");
            AppendPolygon(svg, polygons, fill, "#64748b", Math.Max(16, fontSize * 0.055));
            svg.Append("<text transform=\"translate(").Append(F(centroid.X)).Append(',')
                .Append(F(-centroid.Y)).Append(") scale(1,-1)\" text-anchor=\"middle\" ")
                .Append("font-family=\"Arial, sans-serif\" font-size=\"").Append(F(fontSize))
                .Append("\" font-weight=\"600\" fill=\"#0f172a\">")
                .Append(Xml(name)).Append("</text>");
            svg.Append("<text transform=\"translate(").Append(F(centroid.X)).Append(',')
                .Append(F(-centroid.Y - fontSize * 1.15)).Append(") scale(1,-1)\" text-anchor=\"middle\" ")
                .Append("font-family=\"Arial, sans-serif\" font-size=\"").Append(F(fontSize * 0.72))
                .Append("\" fill=\"#475569\">").Append(F(area)).Append(" m² geom.</text>");
            svg.Append("<text transform=\"translate(").Append(F(centroid.X)).Append(',')
                .Append(F(-centroid.Y - fontSize * 2.05)).Append(") scale(1,-1)\" text-anchor=\"middle\" ")
                .Append("font-family=\"Arial, sans-serif\" font-size=\"").Append(F(fontSize * 0.53))
                .Append("\" fill=\"#64748b\">bbox ")
                .Append(F(roomBounds.Width / 1000.0)).Append(" × ")
                .Append(F(roomBounds.Height / 1000.0)).Append(" m</text>");
            if (space.TryGetProperty("furniture_and_fixtures", out JsonElement furniture) &&
                furniture.ValueKind == JsonValueKind.Array)
            {
                foreach (JsonElement component in furniture.EnumerateArray())
                {
                    if (Text(component, "status") == "removed") continue;
                    string componentId = Text(component, "id");
                    string componentType = Text(component, "component_type");
                    string profileId = Text(component, "component_profile_id");
                    List<Polygon> componentGeometry = ReadPolygons(
                        component.GetProperty("geometry"), tolerance,
                        "space_component[" + componentId + "]");
                    svg.Append("<g id=\"space-component-").Append(XmlId(componentId))
                        .Append("\" data-object-id=\"").Append(Xml(componentId))
                        .Append("\" data-object-type=\"space_component\" data-component-type=\"")
                        .Append(Xml(componentType)).Append("\" data-component-profile-id=\"")
                        .Append(Xml(profileId)).Append("\" data-space-id=\"").Append(Xml(id)).Append("\">");
                    AppendPolygon(svg, componentGeometry, ComponentFill(componentType), "#475569",
                        Math.Max(12, fontSize * 0.045));
                    svg.Append("<title>").Append(Xml(profileId)).Append(" · ")
                        .Append(Xml(componentId)).Append(" · ").Append(Xml(name)).Append("</title></g>");
                    furnitureFixtureCount++;
                }
            }
            svg.Append("</g>");
            roomCount++;
        }

        // Voids are differentiated from occupied spaces.
        int voidCount = 0;
        JsonElement voids = level.GetProperty("voids");
        foreach (JsonElement item in voids.EnumerateArray())
        {
            string id = Text(item, "id");
            List<Polygon> geometry = ReadPolygons(item.GetProperty("geometry"), tolerance, "void[" + id + "]");
            svg.Append("<g id=\"void-").Append(XmlId(id)).Append("\" data-object-id=\"").Append(Xml(id))
                .Append("\" data-object-type=\"void\">");
            AppendPolygon(svg, geometry, "url(#void-hatch)", "#64748b", Math.Max(20, fontSize * 0.07));
            Point center = PolygonCentroid(geometry);
            svg.Append("<text transform=\"translate(").Append(F(center.X)).Append(',')
                .Append(F(-center.Y)).Append(") scale(1,-1)\" text-anchor=\"middle\" ")
                .Append("font-family=\"Arial, sans-serif\" font-size=\"").Append(F(fontSize * 0.72))
                .Append("\" fill=\"#334155\">VOID</text></g>");
            voidCount++;
        }

        // Walls are drawn from their real line/arc/Bezier/NURBS centreline paths.
        // Thickness is represented as an SVG stroke; exact joined wall-solid
        // offsets and build-up construction remain a later geometry operation.
        int wallCount = 0;
        JsonElement walls = level.GetProperty("walls");
        foreach (JsonElement wall in walls.EnumerateArray())
        {
            string id = Text(wall, "id");
            JsonElement segments = wall.GetProperty("geometry").GetProperty("segments");
            Point[] points = Points(ArchitecturalBuildingModelV2Validator.FlattenPathForWorkspaceView(segments, tolerance));
            if (points.Length < 2)
            {
                warnings.Add("Wall '" + id + "' had no renderable path.");
                continue;
            }
            double thickness = Number(wall, "thickness_mm", 200);
            wallPaths[id] = new WallPath(id, Text(wall, "wall_type"), thickness, points);
            svg.Append("<g id=\"wall-").Append(XmlId(id)).Append("\" data-object-id=\"").Append(Xml(id))
                .Append("\" data-object-type=\"wall\" data-wall-type=\"").Append(Xml(Text(wall, "wall_type"))).Append("\">");
            svg.Append("<path d=\"").Append(PolylinePath(points)).Append("\" fill=\"none\" stroke=\"#1e293b\" ")
                .Append("stroke-width=\"").Append(F(thickness)).Append("\" stroke-linecap=\"square\" ")
                .Append("stroke-linejoin=\"miter\"><title>").Append(Xml(id)).Append(" · ")
                .Append(F(thickness)).Append(" mm wall centreline stroke</title></path></g>");
            wallCount++;
        }

        // Opening intervals are cut out of their host wall strokes. A door
        // swing is drawn only from its explicit semantic room-side polygon;
        // unknown hinge/swing geometry is not inferred from wall orientation.
        int openingCount = 0;
        JsonElement openings = level.GetProperty("openings");
        foreach (JsonElement opening in openings.EnumerateArray())
        {
            string id = Text(opening, "id");
            string hostId = Text(opening, "host_wall_id");
            if (!wallPaths.TryGetValue(hostId, out WallPath? wall))
            {
                warnings.Add("Opening '" + id + "' references a wall that the renderer could not draw.");
                continue;
            }
            double station = Number(opening, "station_mm", 0);
            double width = Number(opening, "width_mm", 0);
            List<Point> slice = Slice(wall.Points, station, station + width);
            if (slice.Count < 2)
            {
                warnings.Add("Opening '" + id + "' could not be positioned on its rendered host wall.");
                continue;
            }
            string kind = Text(opening, "kind");
            svg.Append("<g id=\"opening-").Append(XmlId(id)).Append("\" data-object-id=\"")
                .Append(Xml(id)).Append("\" data-object-type=\"opening\" data-opening-kind=\"")
                .Append(Xml(kind)).Append("\">");
            svg.Append("<path d=\"").Append(PolylinePath(slice)).Append("\" fill=\"none\" stroke=\"#ffffff\" ")
                .Append("stroke-width=\"").Append(F(wall.Thickness + Math.Max(80, wall.Thickness * 0.18)))
                .Append("\" stroke-linecap=\"butt\"/>");
            Point start = slice[0], end = slice[^1];
            Point tangent = Unit(end - start);
            Point normal = new(-tangent.Y, tangent.X);
            if (kind == "door")
            {
                // The wall opening is known, but an absolute hinge side and swept
                // area are not inferred from wall-normal direction or handing.
                // Render only the supplied swing envelope when it exists.
                bool hasSwingGeometry = opening.TryGetProperty("swing_clearance_geometry", out JsonElement swingGeometryNode) &&
                    swingGeometryNode.ValueKind == JsonValueKind.Object;
                string swingSpaceId = Text(opening, "swing_space_id");
                string swingGeometryStatus = Text(opening, "swing_geometry_status");
                string swingType = Text(opening, "swing");
                if (hasSwingGeometry)
                {
                    List<Polygon> swingGeometry = ReadPolygons(
                        swingGeometryNode, tolerance, "door[" + id + "].swing_clearance_geometry");
                    svg.Append("<g id=\"door-swing-zone-").Append(XmlId(id))
                        .Append("\" data-object-id=\"").Append(Xml(id))
                        .Append("\" data-object-type=\"door_swing_zone\" data-space-id=\"")
                        .Append(Xml(swingSpaceId)).Append("\" data-geometry-status=\"")
                        .Append(Xml(swingGeometryStatus)).Append("\" opacity=\"0.78\">");
                    AppendPolygon(svg, swingGeometry, "#f4c889", "#c0843d", Math.Max(18, fontSize * 0.055));
                    svg.Append("</g>");
                }
                else if (swingType is "inward" or "outward")
                {
                    warnings.Add("Door '" + id + "' declares a " + swingType +
                        " swing but has no explicit room-side swing polygon; no swing arc was inferred.");
                }

                // Show the leaf in its opening line only. This does not imply a
                // hinge side, handing direction or swept-area clearance.
                svg.Append("<path d=\"").Append(PolylinePath(slice))
                    .Append("\" fill=\"none\" stroke=\"#334155\" stroke-width=\"28\"/>");
                Point label = (start + end) * 0.5;
                svg.Append("<text transform=\"translate(").Append(F(label.X)).Append(',')
                    .Append(F(-label.Y)).Append(") scale(1,-1)\" text-anchor=\"middle\" ")
                    .Append("font-family=\"Arial, sans-serif\" font-size=\"").Append(F(fontSize * 0.62))
                    .Append("\" fill=\"#0f172a\">D</text>");
            }
            else if (kind == "window")
            {
                double offset = Math.Max(24, wall.Thickness * 0.22);
                svg.Append("<path d=\"").Append(OffsetPolylinePath(slice, normal, offset)).Append("\" fill=\"none\" ")
                    .Append("stroke=\"#0f766e\" stroke-width=\"32\"/>");
                svg.Append("<path d=\"").Append(OffsetPolylinePath(slice, normal, -offset)).Append("\" fill=\"none\" ")
                    .Append("stroke=\"#0f766e\" stroke-width=\"32\"/>");
            }
            else
            {
                warnings.Add("Opening '" + id + "' has unsupported plan symbol kind '" + kind + "'.");
            }
            svg.Append("</g>");
            openingCount++;
        }

        // Grid axes are shown when they are defined in this level's coordinate
        // frame. We do not silently overlay grids from a different frame.
        int gridAxisCount = 0;
        JsonElement grids = building.GetProperty("grids");
        foreach (JsonElement grid in grids.EnumerateArray())
        {
            string gridId = Text(grid, "id");
            if (!string.Equals(Text(grid, "coordinate_frame_id"), Text(level, "coordinate_frame_id"), StringComparison.Ordinal))
            {
                warnings.Add("Grid '" + gridId + "' uses a different coordinate frame from level '" + levelId + "'; it was not overlaid.");
                continue;
            }
            string gridKind = Text(grid, "kind");
            if (gridKind is not ("orthogonal" or "rotated" or "skewed"))
            {
                warnings.Add("Grid '" + gridId + "' uses '" + gridKind + "' geometry; radial/freeform grid rendering is not yet available.");
                continue;
            }
            Point origin = PointFromJson(grid.GetProperty("origin_mm"));
            Point xVector = Unit(PointFromJson(grid.GetProperty("x_axis_vector")));
            Point yVector = Unit(PointFromJson(grid.GetProperty("y_axis_vector")));
            double extent = Math.Sqrt(bounds.Width * bounds.Width + bounds.Height * bounds.Height) * 2.5 + margin;
            foreach (JsonElement axis in grid.GetProperty("axes").EnumerateArray())
            {
                string axisId = Text(axis, "id");
                string axisKind = Text(axis, "axis_kind");
                double coordinate = Number(axis, "coordinate", 0);
                Point start;
                Point direction;
                if (axisKind == "x")
                {
                    start = origin + xVector * coordinate;
                    direction = yVector;
                }
                else if (axisKind == "y")
                {
                    start = origin + yVector * coordinate;
                    direction = xVector;
                }
                else
                {
                    warnings.Add("Grid axis '" + gridId + "/" + axisId + "' is not an x/y straight axis and was not overlaid.");
                    continue;
                }
                Point a = start - direction * extent;
                Point b = start + direction * extent;
                svg.Append("<g id=\"grid-").Append(XmlId(gridId + "-" + axisId)).Append("\" data-object-type=\"grid-axis\">");
                svg.Append("<path d=\"M").Append(F(a.X)).Append(' ').Append(F(-a.Y)).Append(" L")
                    .Append(F(b.X)).Append(' ').Append(F(-b.Y))
                    .Append("\" fill=\"none\" stroke=\"#94a3b8\" stroke-width=\"18\" stroke-dasharray=\"120 90\"/>");
                Point label = b;
                svg.Append("<text transform=\"translate(").Append(F(label.X)).Append(',')
                    .Append(F(-label.Y)).Append(") scale(1,-1)\" text-anchor=\"middle\" ")
                    .Append("font-family=\"Arial, sans-serif\" font-size=\"").Append(F(fontSize * 0.7))
                    .Append("\" fill=\"#64748b\">").Append(Xml(axisId)).Append("</text></g>");
                gridAxisCount++;
            }
        }

        // Overall dimensions are axis-aligned floor-plate extents. These
        // are bounding dimensions, not internal clear dimensions or statutory
        // circulation/accessibility clearances.
        double overallWidth = bounds.Width;
        double overallDepth = bounds.Height;
        double dimensionLineOffset = Math.Max(220.0, margin * 0.34);
        AppendHorizontalDimension(svg, "overall-width", bounds.MinX, bounds.MaxX,
            bounds.MinY, bounds.MinY - dimensionLineOffset,
            (overallWidth / 1000.0).ToString("0.00", CultureInfo.InvariantCulture) + " m overall extents",
            fontSize * 0.60);
        AppendVerticalDimension(svg, "overall-depth", bounds.MinY, bounds.MaxY,
            bounds.MinX, bounds.MinX - dimensionLineOffset,
            (overallDepth / 1000.0).ToString("0.00", CultureInfo.InvariantCulture) + " m overall extents",
            fontSize * 0.60);

        // Explicit view metadata prevents this 2D drawing from being mistaken
        // for a full BIM viewport or construction-documentation approval.
        svg.Append("<text x=\"").Append(F(viewBounds.MinX + margin * 0.2)).Append("\" y=\"")
            .Append(F(-viewBounds.MaxY + margin * 0.8)).Append("\" font-family=\"Arial, sans-serif\" ")
            .Append("font-size=\"").Append(F(fontSize * 0.5)).Append("\" fill=\"#64748b\">")
            .Append(Xml(Text(building, "name"))).Append(" · ").Append(Xml(Text(level, "name")))
            .Append(" · REVIEW PLAN · NOT FOR CONSTRUCTION</text>");
        svg.Append("</svg>");

        Require(svg.Length <= MaximumSvgCharacters,
            "Rendered plan exceeds the 8 MiB SVG output limit.");

        string renderStatus = warnings.Count == 0 ? "RENDERED" : "RENDERED_WITH_LIMITATIONS";
        return new
        {
            schema_version = "nextai.architectural-workspace-svg-plan.v1",
            status = renderStatus,
            workspace = "Next3D_internal_architectural_workspace",
            renderer_id = "next3d.internal.svg_floor_plan.v1",
            view_type = "floor_plan",
            building_id = buildingId,
            level_id = levelId,
            level_name = Text(level, "name"),
            units = "mm",
            curve_sampling_tolerance_mm = tolerance,
            svg_media_type = "image/svg+xml",
            svg = svg.ToString(),
            object_counts = new
            {
                space_count = roomCount,
                furniture_fixture_count = furnitureFixtureCount,
                wall_count = wallCount,
                opening_count = openingCount,
                void_count = voidCount,
                grid_axis_count = gridAxisCount,
                overall_dimension_count = 2,
                room_bounding_extent_annotation_count = roomDimensionRows.Count
            },
            dimension_annotations = new
            {
                overall_floor_plate_width_mm = overallWidth,
                overall_floor_plate_depth_mm = overallDepth,
                overall_measurement_basis = "axis_aligned_floor_plate_geometry_bounds",
                clear_dimensions_claimed = false,
                room_bounding_extents = roomDimensionRows,
                room_measurement_basis = "axis_aligned_geometry_bounding_box_not_internal_clear_dimensions",
                statutory_or_accessibility_clearance_claimed = false
            },
            geometry_representation = new
            {
                room_boundaries = "adaptive polygon paths, including holes and multipolygon components",
                curved_boundaries = "sampled using the same tolerance-based curve evaluator as v2 validation",
                wall_representation = "thick centreline strokes; exact wall-solid offsets, junction unions and construction layers are not rendered",
                openings = "host-wall station intervals with schematic door swing and window symbols",
                room_furniture_and_fixtures = "explicit profile-bound component footprints rendered inside their validated parent spaces; not 3D equipment symbols or fabrication detail",
                floor_area_labels = "geometry-derived polygon area after holes; not a statutory or measured room schedule"
            },
            not_yet_rendered = new[]
            {
                "interactive selection and editing in the WPF viewport",
                "3D orbit/perspective model view",
                "elevations and building sections",
                "reflected ceiling and roof plans",
                "detailed 3D furniture and fixture symbols, equipment clearances and fabrication details",
                "stair flight and landing graphics",
                "radial/freeform grid graphics",
                "exact wall offsets, wall junction unions and fabrication details",
                "dimensions, annotation styles, schedules and construction sheets"
            },
            warnings,
            mutation_permitted = false,
            native_application_commands_used = false,
            export_status = "NOT_REQUESTED",
            professional_approval = "NOT_PROVIDED"
        };
    }

    private static void AppendHorizontalDimension(StringBuilder svg, string id,
        double x1, double x2, double witnessY, double dimensionY, string label, double fontSize)
    {
        Require(x2 > x1, "A horizontal dimension requires a positive measured extent.");
        double tick = Math.Max(55, fontSize * 0.36);
        double extensionGap = Math.Max(45, fontSize * 0.26);
        svg.Append("<g id=\"dimension-").Append(XmlId(id))
            .Append("\" data-object-type=\"dimension\" data-measurement-basis=\"axis_aligned_geometry_extent\">");
        svg.Append("<path d=\"M").Append(F(x1)).Append(' ').Append(F(-witnessY))
            .Append(" L").Append(F(x1)).Append(' ').Append(F(-dimensionY - extensionGap))
            .Append(" M").Append(F(x2)).Append(' ').Append(F(-witnessY))
            .Append(" L").Append(F(x2)).Append(' ').Append(F(-dimensionY - extensionGap))
            .Append(" M").Append(F(x1)).Append(' ').Append(F(-dimensionY))
            .Append(" L").Append(F(x2)).Append(' ').Append(F(-dimensionY))
            .Append(" M").Append(F(x1 - tick * 0.5)).Append(' ').Append(F(-dimensionY - tick * 0.5))
            .Append(" L").Append(F(x1 + tick * 0.5)).Append(' ').Append(F(-dimensionY + tick * 0.5))
            .Append(" M").Append(F(x2 - tick * 0.5)).Append(' ').Append(F(-dimensionY - tick * 0.5))
            .Append(" L").Append(F(x2 + tick * 0.5)).Append(' ').Append(F(-dimensionY + tick * 0.5))
            .Append("\" fill=\"none\" stroke=\"#475569\" stroke-width=\"22\"/>");
        svg.Append("<text transform=\"translate(").Append(F((x1 + x2) * 0.5)).Append(',')
            .Append(F(-dimensionY + fontSize * 0.95)).Append(") scale(1,-1)\" ")
            .Append("text-anchor=\"middle\" font-family=\"Arial, sans-serif\" font-size=\"")
            .Append(F(fontSize)).Append("\" fill=\"#475569\">").Append(Xml(label)).Append("</text></g>");
    }

    private static void AppendVerticalDimension(StringBuilder svg, string id,
        double y1, double y2, double witnessX, double dimensionX, string label, double fontSize)
    {
        Require(y2 > y1, "A vertical dimension requires a positive measured extent.");
        double tick = Math.Max(55, fontSize * 0.36);
        double extensionGap = Math.Max(45, fontSize * 0.26);
        double midY = (y1 + y2) * 0.5;
        svg.Append("<g id=\"dimension-").Append(XmlId(id))
            .Append("\" data-object-type=\"dimension\" data-measurement-basis=\"axis_aligned_geometry_extent\">");
        svg.Append("<path d=\"M").Append(F(witnessX)).Append(' ').Append(F(-y1))
            .Append(" L").Append(F(dimensionX + extensionGap)).Append(' ').Append(F(-y1))
            .Append(" M").Append(F(witnessX)).Append(' ').Append(F(-y2))
            .Append(" L").Append(F(dimensionX + extensionGap)).Append(' ').Append(F(-y2))
            .Append(" M").Append(F(dimensionX)).Append(' ').Append(F(-y1))
            .Append(" L").Append(F(dimensionX)).Append(' ').Append(F(-y2))
            .Append(" M").Append(F(dimensionX - tick * 0.5)).Append(' ').Append(F(-y1 - tick * 0.5))
            .Append(" L").Append(F(dimensionX + tick * 0.5)).Append(' ').Append(F(-y1 + tick * 0.5))
            .Append(" M").Append(F(dimensionX - tick * 0.5)).Append(' ').Append(F(-y2 - tick * 0.5))
            .Append(" L").Append(F(dimensionX + tick * 0.5)).Append(' ').Append(F(-y2 + tick * 0.5))
            .Append("\" fill=\"none\" stroke=\"#475569\" stroke-width=\"22\"/>");
        svg.Append("<text x=\"").Append(F(dimensionX - fontSize * 0.5)).Append("\" y=\"")
            .Append(F(-midY + fontSize * 0.25)).Append("\" text-anchor=\"end\" ")
            .Append("font-family=\"Arial, sans-serif\" font-size=\"").Append(F(fontSize))
            .Append("\" fill=\"#475569\">").Append(Xml(label)).Append("</text></g>");
    }

    private static JsonElement FindById(JsonElement array, string id, string kind)
    {
        Require(array.ValueKind == JsonValueKind.Array, kind + " collection is invalid.");
        foreach (JsonElement item in array.EnumerateArray())
            if (string.Equals(Text(item, "id"), id, StringComparison.Ordinal))
                return item;
        throw new InvalidDataException("Unknown " + kind + " ID '" + id + "'.");
    }

    private static List<Polygon> ReadPolygons(JsonElement geometry, double tolerance, string label)
    {
        if (geometry.ValueKind != JsonValueKind.Object ||
            !geometry.TryGetProperty("components", out JsonElement components) ||
            components.ValueKind != JsonValueKind.Array)
            throw new InvalidDataException(label + " has no polygon components.");
        var result = new List<Polygon>();
        foreach (JsonElement component in components.EnumerateArray())
        {
            Point[] outer = Points(ArchitecturalBuildingModelV2Validator.FlattenRingForWorkspaceView(
                component.GetProperty("outer_ring"), tolerance));
            var holes = new List<Point[]>();
            foreach (JsonElement hole in component.GetProperty("holes").EnumerateArray())
                holes.Add(Points(ArchitecturalBuildingModelV2Validator.FlattenRingForWorkspaceView(hole, tolerance)));
            result.Add(new Polygon(outer, holes));
        }
        Require(result.Count > 0, label + " has no renderable polygon components.");
        return result;
    }

    private static void AppendPolygon(StringBuilder svg, List<Polygon> polygons, string fill, string stroke, double strokeWidth)
    {
        svg.Append("<path d=\"");
        foreach (Polygon polygon in polygons)
        {
            AppendRingPath(svg, polygon.Outer);
            foreach (Point[] hole in polygon.Holes) AppendRingPath(svg, hole);
        }
        svg.Append("\" fill=\"").Append(fill).Append("\" fill-rule=\"evenodd\" stroke=\"")
            .Append(stroke).Append("\" stroke-width=\"").Append(F(strokeWidth))
            .Append("\" stroke-linejoin=\"round\"/>");
    }

    private static void AppendRingPath(StringBuilder svg, Point[] points)
    {
        if (points.Length < 3) return;
        svg.Append('M').Append(F(points[0].X)).Append(' ').Append(F(-points[0].Y));
        for (int i = 1; i < points.Length; i++)
            svg.Append(" L").Append(F(points[i].X)).Append(' ').Append(F(-points[i].Y));
        svg.Append(" Z ");
    }

    private static string PolylinePath(IReadOnlyList<Point> points)
    {
        if (points.Count == 0) return string.Empty;
        var result = new StringBuilder();
        result.Append('M').Append(F(points[0].X)).Append(' ').Append(F(-points[0].Y));
        for (int i = 1; i < points.Count; i++)
            result.Append(" L").Append(F(points[i].X)).Append(' ').Append(F(-points[i].Y));
        return result.ToString();
    }

    private static string OffsetPolylinePath(IReadOnlyList<Point> points, Point fallbackNormal, double offset)
    {
        if (points.Count == 0) return string.Empty;
        var shifted = new List<Point>(points.Count);
        for (int i = 0; i < points.Count; i++)
        {
            Point before = i == 0 ? points[0] : points[i - 1];
            Point after = i == points.Count - 1 ? points[^1] : points[i + 1];
            Point tangent = Unit(after - before);
            Point normal = Length(after - before) < 1e-8 ? fallbackNormal : new Point(-tangent.Y, tangent.X);
            shifted.Add(points[i] + normal * offset);
        }
        return PolylinePath(shifted);
    }

    private static List<Point> Slice(IReadOnlyList<Point> points, double startDistance, double endDistance)
    {
        var result = new List<Point>();
        if (points.Count < 2 || startDistance < 0 || endDistance <= startDistance) return result;
        double distance = 0;
        double total = points.Zip(points.Skip(1), (a, b) => Length(b - a)).Sum();
        if (endDistance > total + 1e-6) return result;
        for (int i = 0; i < points.Count - 1; i++)
        {
            Point a = points[i], b = points[i + 1];
            double length = Length(b - a);
            if (length <= 1e-8) continue;
            double segmentStart = distance;
            double segmentEnd = distance + length;
            if (segmentEnd >= startDistance && segmentStart <= endDistance)
            {
                double from = Math.Max(startDistance, segmentStart);
                double to = Math.Min(endDistance, segmentEnd);
                if (to >= from)
                {
                    Point p0 = a + (b - a) * ((from - segmentStart) / length);
                    Point p1 = a + (b - a) * ((to - segmentStart) / length);
                    AddDistinct(result, p0);
                    AddDistinct(result, p1);
                }
            }
            distance = segmentEnd;
            if (distance >= endDistance) break;
        }
        return result;
    }

    private static void AddDistinct(List<Point> points, Point value)
    {
        if (points.Count == 0 || Length(points[^1] - value) > 1e-6)
            points.Add(value);
    }

    private static Bounds BoundsOf(List<Polygon> polygons)
    {
        Point[] all = polygons.SelectMany(p => p.Outer.Concat(p.Holes.SelectMany(h => h))).ToArray();
        Require(all.Length >= 3, "Floor plate has insufficient boundary points for a view.");
        return new Bounds(all.Min(p => p.X), all.Min(p => p.Y), all.Max(p => p.X), all.Max(p => p.Y));
    }

    private static double PolygonArea(List<Polygon> polygons)
    {
        return polygons.Sum(p => Math.Abs(RingArea(p.Outer)) - p.Holes.Sum(h => Math.Abs(RingArea(h))));
    }

    private static Point PolygonCentroid(List<Polygon> polygons)
    {
        double weightedX = 0, weightedY = 0, totalArea = 0;
        foreach (Polygon polygon in polygons)
        {
            AddRing(polygon.Outer, 1);
            foreach (Point[] hole in polygon.Holes) AddRing(hole, -1);
        }
        if (Math.Abs(totalArea) > 1e-8) return new Point(weightedX / totalArea, weightedY / totalArea);
        Point[] points = polygons.SelectMany(p => p.Outer).ToArray();
        return new Point(points.Average(p => p.X), points.Average(p => p.Y));

        void AddRing(Point[] ring, double sign)
        {
            double crossSum = 0, cx = 0, cy = 0;
            for (int i = 0; i < ring.Length - 1; i++)
            {
                double cross = ring[i].X * ring[i + 1].Y - ring[i + 1].X * ring[i].Y;
                crossSum += cross;
                cx += (ring[i].X + ring[i + 1].X) * cross;
                cy += (ring[i].Y + ring[i + 1].Y) * cross;
            }
            double area = Math.Abs(crossSum / 2.0);
            if (area <= 1e-8) return;
            double signedDenominator = 3.0 * crossSum;
            double centerX = Math.Abs(signedDenominator) <= 1e-8 ? ring.Average(p => p.X) : cx / signedDenominator;
            double centerY = Math.Abs(signedDenominator) <= 1e-8 ? ring.Average(p => p.Y) : cy / signedDenominator;
            weightedX += centerX * area * sign;
            weightedY += centerY * area * sign;
            totalArea += area * sign;
        }
    }

    private static double RingArea(Point[] ring)
    {
        double sum = 0;
        for (int i = 0; i < ring.Length - 1; i++)
            sum += ring[i].X * ring[i + 1].Y - ring[i + 1].X * ring[i].Y;
        return sum / 2.0;
    }

    private static string ComponentFill(string componentType) => componentType switch
    {
        "furniture" => "#e0e7ff",
        "kitchen_fixture" => "#fef3c7",
        "sanitary_fixture" => "#cffafe",
        "laundry_fixture" => "#d1fae5",
        _ => "#f1f5f9"
    };

    private static string SpaceFill(string type) => type switch
    {
        "living_room" or "formal_sitting_room" or "family_lounge" => "#f1f5f9",
        "bedroom" or "master_bedroom" or "bedroom_standard" or "guest_bedroom" or "child_bedroom" => "#eff6ff",
        "kitchen" or "pantry" or "laundry" or "utility" => "#fefce8",
        "bathroom" or "ensuite_bathroom" or "shared_bathroom" or "guest_wc" or "external_access_bathroom" => "#ecfeff",
        "corridor" or "foyer" or "stairwell" => "#f8fafc",
        _ => "#f8fafc"
    };

    private static Point[] Points(double[][] values) => values.Select(p => new Point(p[0], p[1])).ToArray();
    private static Point PointFromJson(JsonElement value) => new(value[0].GetDouble(), value[1].GetDouble());
    private static double Length(Point value) => Math.Sqrt(value.X * value.X + value.Y * value.Y);
    private static Point Unit(Point value)
    {
        double length = Length(value);
        Require(length > 1e-8, "A rendered direction vector must be non-zero.");
        return value * (1.0 / length);
    }
    private static double Number(JsonElement value, string property, double fallback)
    {
        return value.ValueKind == JsonValueKind.Object &&
               value.TryGetProperty(property, out JsonElement item) &&
               item.ValueKind == JsonValueKind.Number
            ? item.GetDouble() : fallback;
    }
    private static string Text(JsonElement value, string property)
    {
        return value.ValueKind == JsonValueKind.Object &&
               value.TryGetProperty(property, out JsonElement item) &&
               item.ValueKind == JsonValueKind.String
            ? item.GetString() ?? string.Empty : string.Empty;
    }
    private static string F(double value) => value.ToString("0.###", CultureInfo.InvariantCulture);
    private static string Xml(string value) => value.Replace("&", "&amp;", StringComparison.Ordinal)
        .Replace("<", "&lt;", StringComparison.Ordinal)
        .Replace(">", "&gt;", StringComparison.Ordinal)
        .Replace("\"", "&quot;", StringComparison.Ordinal)
        .Replace("'", "&apos;", StringComparison.Ordinal);
    private static string XmlId(string value) => new string(value.Select(c =>
        char.IsLetterOrDigit(c) || c is '-' or '_' ? c : '-').ToArray());
    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidDataException(message);
    }
}
