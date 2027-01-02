using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Compiles a successful oval-bowl concept into a review-only Architectural
/// Building Model v2 preview. It does not save, publish or mutate a project.
/// Seat arrays are semantic furniture components hosted by seating-row spaces.
/// All stadium dimensions originate in the supplied brief/planner output.
/// </summary>
internal static class StadiumOvalBowlModelCompiler
{
    private const double ModelGeometryToleranceMm = 10.0;
    private const double QuarterArcWeight = 0.70710678118654752440;

    private readonly record struct Point2(double X, double Y);

    public static object Preview(string requestJson)
    {
        object planObject = StadiumOvalBowlPlanner.Plan(requestJson);
        using JsonDocument planDocument = JsonDocument.Parse(JsonSerializer.Serialize(planObject));
        JsonElement plan = planDocument.RootElement;
        string planStatus = Text(plan, "status");
        if (planStatus != "CANDIDATE_LAYOUT_READY_FOR_REVIEW")
        {
            return new
            {
                compilation_status = "BLOCKED_BY_STADIUM_PLAN",
                plan,
                v2_model = (object?)null,
                validation = (object?)null,
                mutation_permitted = false,
                project_publication_status = "NOT_PUBLISHED",
                message = "The oval-bowl candidate did not pass its site and capacity gates. Resolve the planner's reported issues before compiling a semantic building model."
            };
        }

        using JsonDocument requestDocument = JsonDocument.Parse(requestJson);
        JsonElement request = requestDocument.RootElement;
        string projectId = RequiredIdentifier(request, "project_id");
        string buildingId = RequiredIdentifier(request, "building_id");
        string levelId = RequiredIdentifier(request, "level_id");
        string venueName = RequiredText(request, "venue_name");

        string siteId = buildingId + "-site";
        string siteFrameId = "site-frame";
        string buildingFrameId = "stadium-building-frame";
        string levelFrameId = "stadium-bowl-level-frame";
        Require(siteId.Length <= 120, "Derived stadium site ID exceeds 120 characters.");
        Require(new[] { projectId, buildingId, levelId, siteId, siteFrameId, buildingFrameId, levelFrameId }
            .Distinct(StringComparer.Ordinal).Count() == 7,
            "Project, building, site, level and coordinate-frame IDs must be unique.");

        JsonElement field = plan.GetProperty("field_of_play");
        JsonElement fieldPoints = field.GetProperty("geometry").GetProperty("points_mm");
        object fieldGeometry = PolygonGeometry(ReadPointArray(fieldPoints));
        JsonElement siteBoundary = request.GetProperty("site").GetProperty("boundary_mm");
        object siteGeometry = PolygonGeometry(ReadPointArray(siteBoundary));

        JsonElement bowl = plan.GetProperty("bowl");
        JsonElement concourse = plan.GetProperty("concourse");
        JsonElement concourseGeometry = concourse.GetProperty("geometry");
        double outerA = Number(concourseGeometry, "outer_semi_major_axis_mm");
        double outerB = Number(concourseGeometry, "outer_semi_minor_axis_mm");
        Point2 centre = ReadPoint(bowl.GetProperty("centre_mm"), "bowl.centre_mm");
        double orientation = Number(bowl, "orientation_degrees");
        object bowlFootprint = EllipseGeometry(centre, orientation, outerA, outerB, null, null);

        var spaces = new List<object>();
        var seatingComponents = new List<object>();
        spaces.Add(new
        {
            id = "field-of-play",
            name = "Field of play",
            space_type = "field_of_play",
            geometry = fieldGeometry,
            dimension_status = "confirmed",
            occupancy = (int?)null
        });

        int rowOrdinal = 0;
        foreach (JsonElement row in plan.GetProperty("seating_rows").EnumerateArray())
        {
            rowOrdinal++;
            JsonElement rowGeometry = row.GetProperty("geometry");
            string rowSpaceId = "spectator-seating-row-" + rowOrdinal.ToString("D3", System.Globalization.CultureInfo.InvariantCulture);
            string tierId = Text(row, "tier_id");
            int rowNumber = Integer(row, "row_number");
            int seatCount = Integer(row, "seat_count");
            double seatPitch = Number(row, "seat_pitch_mm");
            double seatElevation = Number(row, "seat_elevation_mm");
            double innerA = Number(rowGeometry, "inner_semi_major_axis_mm");
            double innerB = Number(rowGeometry, "inner_semi_minor_axis_mm");
            double rowOuterA = Number(rowGeometry, "outer_semi_major_axis_mm");
            double rowOuterB = Number(rowGeometry, "outer_semi_minor_axis_mm");
            Point2 rowCentre = ReadPoint(rowGeometry.GetProperty("centre_mm"), "seating row centre");
            double rowOrientation = Number(rowGeometry, "orientation_degrees");
            object geometry = EllipseGeometry(rowCentre, rowOrientation,
                rowOuterA, rowOuterB, innerA, innerB);

            spaces.Add(new
            {
                id = rowSpaceId,
                name = tierId + " seating row " + rowNumber.ToString(System.Globalization.CultureInfo.InvariantCulture),
                space_type = "spectator_seating_row",
                geometry,
                dimension_status = "derived",
                occupancy = (int?)seatCount
            });

            JsonElement firstSeatBlock = row.GetProperty("seat_blocks")[0];
            int bayCount = Integer(row, "bay_count");
            seatingComponents.Add(new
            {
                id = "stadium-seat-array-" + rowOrdinal.ToString("D3", System.Globalization.CultureInfo.InvariantCulture),
                component_profile_id = "stadium_seating_array",
                component_type = "furniture",
                geometry,
                level_id = levelId,
                host_object_id = rowSpaceId,
                depends_on = new[] { rowSpaceId },
                parameters = new
                {
                    tier_id = tierId,
                    row_number = rowNumber,
                    seat_count = seatCount,
                    seat_pitch_mm = seatPitch,
                    seat_elevation_mm = seatElevation,
                    base_elevation_mm = seatElevation,
                    bay_count = bayCount,
                    seats_per_bay = Integer(row, "seats_per_bay"),
                    aisle_count = Integer(row, "aisle_count"),
                    aisle_width_mm = Number(row, "aisle_width_mm"),
                    seat_bay_descriptors = row.GetProperty("seat_blocks").Clone(),
                    placement_contract = "Parametric curved seat array; the renderer repeats the supplied seat pitch within each explicit arc-length bay descriptor. Individual chair solids are not generated."
                },
                dimension_status = "derived",
                approval_status = "proposed",
                status = "proposed"
            });
        }

        JsonElement frontTransition = plan.GetProperty("front_of_bowl_transition");
        string frontTransitionId = "front-of-bowl-transition";
        if (frontTransition.ValueKind == JsonValueKind.Object)
        {
            spaces.Add(new
            {
                id = frontTransitionId,
                name = "Front-of-bowl spectator distribution transition",
                space_type = "spectator_distribution_ring",
                geometry = BandGeometry(frontTransition),
                dimension_status = "derived"
            });
        }

        int landingOrdinal = 0;
        foreach (JsonElement landing in plan.GetProperty("inter_tier_landings").EnumerateArray())
        {
            landingOrdinal++;
            spaces.Add(new
            {
                id = "inter-tier-landing-" + landingOrdinal.ToString("D2", System.Globalization.CultureInfo.InvariantCulture),
                name = "Inter-tier landing and distribution ring " + landingOrdinal.ToString(System.Globalization.CultureInfo.InvariantCulture),
                space_type = "inter_tier_spectator_distribution",
                geometry = BandGeometry(landing),
                dimension_status = "derived"
            });
        }

        spaces.Add(new
        {
            id = "back-of-bowl-concourse",
            name = "Back-of-bowl spectator concourse",
            space_type = "spectator_concourse",
            geometry = BandGeometry(concourse),
            dimension_status = "derived"
        });

        var uncertainties = new[]
        {
            Unknown("project.jurisdiction", "Confirm project city, region, country, authority and applicable code editions before regulatory review."),
            Unknown("stadium.sightlines_and_C_values", "A specialist sightline study and agreed C-value basis are required before seating approval."),
            Unknown("stadium.egress_and_crowd_flow", "Exit, vomitory, gate, aisle and crowd-flow analysis has not been performed."),
            Unknown("stadium.accessibility", "Accessible viewing locations, routes, quotas and assisted evacuation require a selected jurisdiction and user brief."),
            Unknown("stadium.roof_and_weather_protection", "Roof, canopy, facade and weather protection are not generated by this preview."),
            Unknown("stadium.public_facilities_and_services", "Toilets, concessions, hospitality, team, officials, media, medical, plant and service spaces still require an approved functional programme."),
            Unknown("stadium.pitch_surround_and_event_operations", "The zone between the field-of-play and the inner bowl opening is not yet programmed for track, safety margins, officials or event operations.")
        };

        var model = new
        {
            schema_version = "nextai.architectural-building-model.v2",
            units = "mm",
            geometry_tolerance_mm = ModelGeometryToleranceMm,
            project = new
            {
                id = projectId,
                name = venueName,
                design_stage = "concept",
                jurisdiction = (string?)null,
                authority = (string?)null,
                code_basis_id = (string?)null,
                code_edition = (string?)null,
                code_amendments_status = "unknown",
                jurisdiction_status = "unknown"
            },
            site = new
            {
                id = siteId,
                coordinate_frame_id = siteFrameId,
                boundary = siteGeometry
            },
            coordinate_frames = new object[]
            {
                Frame(siteFrameId, "site", null),
                Frame(buildingFrameId, "building", siteFrameId),
                Frame(levelFrameId, "level", buildingFrameId)
            },
            buildings = new[]
            {
                new
                {
                    id = buildingId,
                    name = venueName,
                    site_id = siteId,
                    coordinate_frame_id = buildingFrameId,
                    footprint = bowlFootprint,
                    grids = Array.Empty<object>(),
                    levels = new[]
                    {
                        new
                        {
                            id = levelId,
                            name = "Field of play and spectator bowl",
                            elevation_mm = 0.0,
                            coordinate_frame_id = levelFrameId,
                            floor_plate = bowlFootprint,
                            spaces,
                            walls = Array.Empty<object>(),
                            openings = Array.Empty<object>(),
                            voids = Array.Empty<object>(),
                            vertical_routes = Array.Empty<object>(),
                            component_instances = seatingComponents
                        }
                    }
                }
            },
            uncertainty_register = uncertainties,
            planning_disposition = "actions_proposed",
            mutation_permitted = false
        };

        string modelJson = JsonSerializer.Serialize(model);
        object validationObject = ArchitecturalBuildingModelV2Validator.Validate(modelJson);
        using JsonDocument validationDocument = JsonDocument.Parse(JsonSerializer.Serialize(validationObject));
        JsonElement validation = validationDocument.RootElement.Clone();
        string validationStatus = validation.TryGetProperty("validation_status", out JsonElement status)
            ? status.GetString() ?? "UNKNOWN"
            : "FAILED_VALIDATION";
        bool passed = validationStatus == "PASS_GEOMETRY_AND_SEMANTIC_CONTRACT";
        object? validatedModel = null;
        if (passed)
        {
            using JsonDocument modelDocument = JsonDocument.Parse(modelJson);
            validatedModel = modelDocument.RootElement.Clone();
        }

        return new
        {
            compilation_status = passed
                ? "PREVIEW_MODEL_VALIDATED_READY_FOR_REVIEW"
                : "PREVIEW_MODEL_FAILED_VALIDATION",
            plan,
            v2_model = validatedModel,
            validation,
            model_object_counts = new
            {
                buildings = 1,
                levels = 1,
                spaces = spaces.Count,
                parametric_seating_array_components = seatingComponents.Count
            },
            model_scope = new
            {
                field_of_play_geometry = true,
                curved_seating_row_spaces = rowOrdinal,
                front_of_bowl_transition = frontTransition.ValueKind == JsonValueKind.Object,
                inter_tier_landings = landingOrdinal,
                back_of_bowl_concourse = true,
                parametric_seat_array_descriptors = seatingComponents.Count,
                walls_and_openings_created = false,
                vertical_routes_created = false,
                roof_geometry_created = false,
                public_facilities_created = false,
                structural_design_performed = false
            },
            code_compliance_status = "NOT_ASSESSED",
            sightline_status = "NOT_ASSESSED",
            accessibility_status = "NOT_ASSESSED",
            mutation_permitted = false,
            project_publication_status = "NOT_PUBLISHED",
            requires_user_review = true
        };
    }

    private static object Unknown(string field, string question) => new
    {
        field,
        status = "unknown",
        source = "Not supplied in the stadium architectural brief; not assessed by the oval-bowl concept planner.",
        confidence = 0.0,
        question
    };

    private static object Frame(string id, string kind, string? parent) => new
    {
        id,
        kind,
        origin_mm = new[] { 0.0, 0.0, 0.0 },
        x_axis = new[] { 1.0, 0.0, 0.0 },
        y_axis = new[] { 0.0, 1.0, 0.0 },
        z_axis = new[] { 0.0, 0.0, 1.0 },
        parent_frame_id = parent,
        transform_to_parent = parent is null ? null : IdentityMatrix(),
        units = "mm"
    };

    private static double[] IdentityMatrix() =>
    [
        1, 0, 0, 0,
        0, 1, 0, 0,
        0, 0, 1, 0,
        0, 0, 0, 1
    ];

    private static object BandGeometry(JsonElement band)
    {
        JsonElement geometry = band.GetProperty("geometry");
        double innerA = Number(geometry, "inner_semi_major_axis_mm");
        double innerB = Number(geometry, "inner_semi_minor_axis_mm");
        double outerA = Number(geometry, "outer_semi_major_axis_mm");
        double outerB = Number(geometry, "outer_semi_minor_axis_mm");
        Point2 centre = ReadPoint(geometry.GetProperty("centre_mm"), "band.geometry.centre_mm");
        double orientation = Number(geometry, "orientation_degrees");
        return EllipseGeometry(centre, orientation, outerA, outerB, innerA, innerB);
    }

    private static object EllipseGeometry(
        Point2 centre, double orientation, double outerA, double outerB,
        double? innerA, double? innerB)
    {
        var holes = innerA.HasValue && innerB.HasValue
            ? new object[] { EllipseRing(centre, orientation, innerA.Value, innerB.Value, clockwise: true) }
            : Array.Empty<object>();
        return new
        {
            kind = "polygon",
            components = new[]
            {
                new
                {
                    outer_ring = EllipseRing(centre, orientation, outerA, outerB, clockwise: false),
                    holes
                }
            }
        };
    }

    private static object EllipseRing(
        Point2 centre, double orientation, double a, double b, bool clockwise)
    {
        double rotation = orientation * Math.PI / 180.0;
        double cos = Math.Cos(rotation), sin = Math.Sin(rotation);
        Point2 Transform(Point2 point) => new(
            centre.X + point.X * cos - point.Y * sin,
            centre.Y + point.X * sin + point.Y * cos);

        var segments = new List<object>();
        for (int quadrant = 0; quadrant < 4; quadrant++)
        {
            double startDegrees = (clockwise ? -1.0 : 1.0) * quadrant * 90.0;
            double endDegrees = startDegrees + (clockwise ? -90.0 : 90.0);
            double midDegrees = (startDegrees + endDegrees) / 2.0;
            double start = startDegrees * Math.PI / 180.0;
            double end = endDegrees * Math.PI / 180.0;
            double mid = midDegrees * Math.PI / 180.0;

            Point2 p0 = Transform(new Point2(a * Math.Cos(start), b * Math.Sin(start)));
            Point2 p1 = Transform(new Point2(
                a * Math.Cos(mid) / QuarterArcWeight,
                b * Math.Sin(mid) / QuarterArcWeight));
            Point2 p2 = Transform(new Point2(a * Math.Cos(end), b * Math.Sin(end)));

            segments.Add(new
            {
                kind = "nurbs",
                degree = 2,
                control_points_mm = new[] { ToArray(p0), ToArray(p1), ToArray(p2) },
                knots = new[] { 0.0, 0.0, 0.0, 1.0, 1.0, 1.0 },
                weights = new[] { 1.0, QuarterArcWeight, 1.0 }
            });
        }

        return new { kind = "curve_chain", segments };
    }

    private static object PolygonGeometry(Point2[] points)
    {
        Require(points.Length >= 3, "A polygon requires at least three points.");
        return new
        {
            kind = "polygon",
            components = new[]
            {
                new
                {
                    outer_ring = new { kind = "linear", points = points.Select(ToArray).ToArray() },
                    holes = Array.Empty<object>()
                }
            }
        };
    }

    private static Point2[] ReadPointArray(JsonElement array)
    {
        var points = array.EnumerateArray().Select(item =>
            new Point2(ReadFinite(item[0], "point.x"), ReadFinite(item[1], "point.y"))).ToList();
        if (points.Count > 1 && DistanceSquared(points[0], points[^1]) <= 0.000001)
            points.RemoveAt(points.Count - 1);
        return points.ToArray();
    }

    private static Point2 ReadPoint(JsonElement value, string label) =>
        new(ReadFinite(value[0], label + ".x"), ReadFinite(value[1], label + ".y"));

    private static double[] ToArray(Point2 point) => new[] { point.X, point.Y };
    private static double DistanceSquared(Point2 a, Point2 b) =>
        (a.X - b.X) * (a.X - b.X) + (a.Y - b.Y) * (a.Y - b.Y);

    private static string RequiredIdentifier(JsonElement value, string key)
    {
        string result = RequiredText(value, key);
        Require(result.Length <= 120, key + " must not exceed 120 characters.");
        return result;
    }

    private static string RequiredText(JsonElement value, string key)
    {
        Require(value.ValueKind == JsonValueKind.Object &&
            value.TryGetProperty(key, out JsonElement item) &&
            item.ValueKind == JsonValueKind.String &&
            !string.IsNullOrWhiteSpace(item.GetString()),
            key + " is required.");
        string result = value.GetProperty(key).GetString()!;
        Require(result.Length <= 200, key + " must not exceed 200 characters.");
        return result;
    }

    private static string Text(JsonElement value, string key) =>
        value.TryGetProperty(key, out JsonElement item) &&
        item.ValueKind == JsonValueKind.String
            ? item.GetString() ?? string.Empty
            : string.Empty;

    private static double Number(JsonElement value, string key) =>
        ReadFinite(value.GetProperty(key), key);

    private static int Integer(JsonElement value, string key)
    {
        JsonElement item = value.GetProperty(key);
        Require(item.ValueKind == JsonValueKind.Number && item.TryGetInt32(out _),
            key + " must be a 32-bit integer.");
        return item.GetInt32();
    }

    private static double ReadFinite(JsonElement value, string label)
    {
        Require(value.ValueKind == JsonValueKind.Number &&
            value.TryGetDouble(out double number) && double.IsFinite(number),
            label + " must be a finite number.");
        return value.GetDouble();
    }

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidDataException(message);
    }
}
