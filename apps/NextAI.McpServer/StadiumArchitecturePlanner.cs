using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Read-only architectural concept planner for a rectangular four-stand sports
/// venue. It produces parametric seating-row, tier and concourse geometry from
/// explicit project dimensions. It is not a code, sightline, egress or structural
/// design engine and never publishes or mutates the canonical building model.
/// </summary>
internal static class StadiumArchitecturePlanner
{
    private const string SchemaVersion = "nextai.stadium-architecture-request.v1";
    private const double Epsilon = 0.001;
    private const int MaximumStandRows = 150;
    private const int MaximumTiersPerStand = 4;
    private const int MaximumRowsInResult = 2000;

    private readonly record struct Point2(double X, double Y);
    private sealed record Ring(List<Point2> Points, double AreaM2);
    private sealed record Tier(
        string Id,
        int RowCount,
        double FrontOffsetMm,
        double RowDepthMm,
        double RiserHeightMm,
        double SeatPitchMm,
        double BaseElevationMm,
        int AisleCount,
        double AisleWidthMm);
    private sealed record Stand(
        string Id,
        string Side,
        double ConcourseDepthMm,
        Tier[] Tiers);

    public static object Plan(string requestJson)
    {
        if (string.IsNullOrWhiteSpace(requestJson) ||
            System.Text.Encoding.UTF8.GetByteCount(requestJson) > 2 * 1024 * 1024)
            throw new InvalidDataException("Stadium architecture request is empty or exceeds 2 MiB.");

        using JsonDocument document = JsonDocument.Parse(requestJson);
        JsonElement root = document.RootElement;
        Require(Text(root, "schema_version") == SchemaVersion,
            "schema_version must be " + SchemaVersion + ".");
        Require(Text(root, "units") == "mm",
            "Stadium architectural coordinates and dimensions must use millimetres.");

        string projectId = RequiredText(root, "project_id");
        string buildingId = RequiredText(root, "building_id");
        string levelId = RequiredText(root, "level_id");
        string venueName = RequiredText(root, "venue_name");
        string sportId = RequiredText(root, "sport_id");
        string layout = RequiredText(root, "stand_layout");
        Require(layout == "four_independent_stands",
            "This planner currently supports only four_independent_stands. Other bowl forms must not be silently approximated.");

        int targetCapacity = RequiredInt(root, "target_spectator_capacity");
        Require(targetCapacity > 0 && targetCapacity <= 250000,
            "target_spectator_capacity must be between 1 and 250000.");

        JsonElement site = RequiredObject(root, "site");
        Ring siteBoundary = ReadRing(RequiredArray(site, "boundary_mm"), "site.boundary_mm");
        JsonElement pitch = RequiredObject(root, "field_of_play");
        double pitchLength = RequiredPositive(pitch, "length_mm", 250000);
        double pitchWidth = RequiredPositive(pitch, "width_mm", 150000);
        double rotation = OptionalFinite(pitch, "orientation_degrees") ?? 0;
        Point2 centre = ReadPoint(RequiredArray(pitch, "centre_mm"), "field_of_play.centre_mm");
        double radians = rotation * Math.PI / 180.0;
        double cos = Math.Cos(radians), sin = Math.Sin(radians);

        Point2 Transform(Point2 point) => new(
            centre.X + (point.X - centre.X) * cos - (point.Y - centre.Y) * sin,
            centre.Y + (point.X - centre.X) * sin + (point.Y - centre.Y) * cos);

        Point2[] pitchPolygon = TransformRing(new[]
        {
            new Point2(centre.X - pitchLength / 2, centre.Y - pitchWidth / 2),
            new Point2(centre.X + pitchLength / 2, centre.Y - pitchWidth / 2),
            new Point2(centre.X + pitchLength / 2, centre.Y + pitchWidth / 2),
            new Point2(centre.X - pitchLength / 2, centre.Y + pitchWidth / 2)
        }, Transform);

        JsonElement standArray = RequiredArray(root, "stands");
        Require(standArray.GetArrayLength() == 4,
            "four_independent_stands requires exactly four explicitly defined stands.");
        var stands = new List<Stand>();
        var standIds = new HashSet<string>(StringComparer.Ordinal);
        var sides = new HashSet<string>(StringComparer.Ordinal);
        foreach (JsonElement item in standArray.EnumerateArray())
        {
            string id = RequiredText(item, "stand_id");
            string side = RequiredText(item, "side");
            Require(standIds.Add(id), "Duplicate stand_id: " + id);
            Require(side is "north" or "south" or "east" or "west",
                "Stand side must be north, south, east or west.");
            Require(sides.Add(side), "Each of north, south, east and west must be defined exactly once.");
            double concourseDepth = RequiredPositive(item, "concourse_depth_mm", 50000);
            JsonElement tiersJson = RequiredArray(item, "tiers");
            Require(tiersJson.GetArrayLength() is >= 1 and <= MaximumTiersPerStand,
                id + " must define between one and four tiers.");
            var tiers = new List<Tier>();
            foreach (JsonElement tierJson in tiersJson.EnumerateArray())
            {
                string tierId = RequiredText(tierJson, "tier_id");
                int rows = RequiredInt(tierJson, "row_count");
                Require(rows is >= 1 and <= MaximumStandRows,
                    id + "/" + tierId + " row_count must be between 1 and " + MaximumStandRows + ".");
                double front = RequiredPositive(tierJson, "front_offset_mm", 100000);
                double rowDepth = RequiredPositive(tierJson, "row_depth_mm", 3000);
                double riser = RequiredPositive(tierJson, "riser_height_mm", 1500);
                double seatPitch = RequiredPositive(tierJson, "seat_pitch_mm", 2000);
                double baseElevation = OptionalFinite(tierJson, "base_elevation_mm") ?? 0;
                Require(baseElevation >= 0 && baseElevation <= 100000,
                    id + "/" + tierId + " base_elevation_mm is outside the supported geometric range.");
                int aisleCount = OptionalInt(tierJson, "aisle_count") ?? 0;
                Require(aisleCount is >= 0 and <= 50,
                    id + "/" + tierId + " aisle_count must be between 0 and 50.");
                double aisleWidth = aisleCount == 0
                    ? 0
                    : RequiredPositive(tierJson, "aisle_width_mm", 10000);
                if (tiers.Count > 0)
                {
                    Tier previous = tiers[^1];
                    double previousBack = previous.FrontOffsetMm + previous.RowCount * previous.RowDepthMm;
                    Require(front + Epsilon >= previousBack,
                        id + "/" + tierId + " overlaps the preceding tier in plan. Set its front_offset_mm beyond the previous tier's back edge.");
                }
                tiers.Add(new Tier(tierId, rows, front, rowDepth, riser, seatPitch,
                    baseElevation, aisleCount, aisleWidth));
            }
            stands.Add(new Stand(id, side, concourseDepth, tiers.ToArray()));
        }
        Require(sides.SetEquals(new[] { "north", "south", "east", "west" }),
            "The four-stand layout must include north, south, east and west stands.");

        var rowResults = new List<object>();
        var standResults = new List<object>();
        var allFootprints = new List<(string Id, Point2[] Points)>();
        allFootprints.Add(("field-of-play", pitchPolygon));
        double totalSeats = 0;
        double totalSeatingAreaM2 = 0;
        double totalConcourseAreaM2 = 0;
        foreach (Stand stand in stands.OrderBy(item => item.Side, StringComparer.Ordinal))
        {
            double span = stand.Side is "north" or "south" ? pitchLength : pitchWidth;
            double edge = stand.Side is "north" or "south" ? pitchWidth / 2 : pitchLength / 2;
            int standSeatCount = 0;
            double standRowArea = 0;
            var tierResults = new List<object>();
            foreach (Tier tier in stand.Tiers)
            {
                int tierSeats = 0;
                var tierRows = new List<object>();
                for (int rowIndex = 0; rowIndex < tier.RowCount; rowIndex++)
                {
                    if (rowResults.Count >= MaximumRowsInResult)
                        throw new InvalidDataException("Stadium seating layout exceeds the bounded row-output limit.");
                    double inner = edge + tier.FrontOffsetMm + rowIndex * tier.RowDepthMm;
                    double outer = inner + tier.RowDepthMm;
                    double seatZ = tier.BaseElevationMm + rowIndex * tier.RiserHeightMm;
                    Point2[] rowPolygon = BuildRowPolygon(stand.Side, centre, pitchLength,
                        pitchWidth, inner, outer, Transform);
                    string rowId = stand.Id + "/" + tier.Id + "/row-" + (rowIndex + 1).ToString("D3", CultureInfo.InvariantCulture);
                    allFootprints.Add((rowId, rowPolygon));
                    var seatBlocks = BuildSeatBlocks(stand.Side, stand.Id, tier, rowIndex,
                        centre, pitchLength, pitchWidth, span, inner, outer, seatZ, Transform,
                        out int rowSeats);
                    tierSeats += rowSeats;
                    standRowArea += span * tier.RowDepthMm / 1_000_000.0;
                    var row = new
                    {
                        row_id = rowId,
                        stand_id = stand.Id,
                        side = stand.Side,
                        tier_id = tier.Id,
                        row_number = rowIndex + 1,
                        front_offset_from_field_edge_mm = Round(inner - edge),
                        row_depth_mm = tier.RowDepthMm,
                        seat_elevation_mm = Round(seatZ),
                        seat_count = rowSeats,
                        seat_blocks = seatBlocks,
                        geometry = new
                        {
                            kind = "polygon",
                            coordinate_space = "site_mm",
                            points_mm = rowPolygon.Select(ToArray).ToArray()
                        }
                    };
                    tierRows.Add(row);
                    rowResults.Add(row);
                }
                standSeatCount += tierSeats;
                tierResults.Add(new
                {
                    tier_id = tier.Id,
                    row_count = tier.RowCount,
                    base_elevation_mm = tier.BaseElevationMm,
                    row_depth_mm = tier.RowDepthMm,
                    riser_height_mm = tier.RiserHeightMm,
                    front_offset_mm = tier.FrontOffsetMm,
                    aisle_count = tier.AisleCount,
                    aisle_width_mm = tier.AisleWidthMm,
                    seat_count = tierSeats,
                    rows = tierRows
                });
            }

            Tier lastTier = stand.Tiers[^1];
            double concourseInner = edge + lastTier.FrontOffsetMm + lastTier.RowCount * lastTier.RowDepthMm;
            double concourseOuter = concourseInner + stand.ConcourseDepthMm;
            Point2[] concoursePolygon = BuildRowPolygon(stand.Side, centre, pitchLength,
                pitchWidth, concourseInner, concourseOuter, Transform);
            string concourseId = stand.Id + "/back-of-stand-concourse";
            allFootprints.Add((concourseId, concoursePolygon));
            double concourseArea = span * stand.ConcourseDepthMm / 1_000_000.0;
            totalConcourseAreaM2 += concourseArea;
            totalSeats += standSeatCount;
            totalSeatingAreaM2 += standRowArea;
            standResults.Add(new
            {
                stand_id = stand.Id,
                side = stand.Side,
                seat_count = standSeatCount,
                seating_row_area_m2 = Round(standRowArea),
                concourse_area_m2 = Round(concourseArea),
                tiers = tierResults,
                concourse = new
                {
                    zone_id = concourseId,
                    role = "back_of_stand_spectator_circulation_zone",
                    circulation_clear_width_mm = stand.ConcourseDepthMm,
                    geometry = new
                    {
                        kind = "polygon",
                        coordinate_space = "site_mm",
                        points_mm = concoursePolygon.Select(ToArray).ToArray()
                    }
                }
            });
        }

        bool pitchInside = PolygonSamplesInside(pitchPolygon, siteBoundary);
        var failedFootprints = allFootprints
            .Where(item => !PolygonSamplesInside(item.Points, siteBoundary))
            .Select(item => item.Id)
            .Distinct(StringComparer.Ordinal)
            .ToArray();
        var overlapPairs = new List<object>();
        for (int i = 0; i < allFootprints.Count; i++)
        for (int j = i + 1; j < allFootprints.Count; j++)
        {
            if (PolygonInteriorsOverlap(allFootprints[i].Points, allFootprints[j].Points))
                overlapPairs.Add(new
                {
                    geometry_a = allFootprints[i].Id,
                    geometry_b = allFootprints[j].Id
                });
        }
        bool siteFit = pitchInside && failedFootprints.Length == 0;
        bool internalGeometryClear = overlapPairs.Count == 0;
        int generatedCapacity = checked((int)totalSeats);
        bool capacityMet = generatedCapacity >= targetCapacity;
        string status = !siteFit
            ? "CANDIDATE_BLOCKED_BY_SITE_ENVELOPE"
            : !internalGeometryClear
                ? "CANDIDATE_BLOCKED_BY_STAND_OVERLAP"
                : !capacityMet
                    ? "CANDIDATE_REQUIRES_CAPACITY_REDESIGN"
                    : "CANDIDATE_LAYOUT_READY_FOR_REVIEW";

        return new
        {
            schema_version = "nextai.stadium-architecture-plan.v1",
            status,
            project_id = projectId,
            building_id = buildingId,
            level_id = levelId,
            venue_name = venueName,
            sport_id = sportId,
            units = "mm",
            layout_configuration = layout,
            pitch = new
            {
                centre_mm = ToArray(centre),
                length_mm = pitchLength,
                width_mm = pitchWidth,
                orientation_degrees = rotation,
                playing_area_m2 = Round(pitchLength * pitchWidth / 1_000_000.0),
                geometry = new
                {
                    kind = "polygon",
                    coordinate_space = "site_mm",
                    points_mm = pitchPolygon.Select(ToArray).ToArray()
                }
            },
            capacity = new
            {
                target_spectator_capacity = targetCapacity,
                generated_seat_capacity = generatedCapacity,
                capacity_surplus = Math.Max(0, generatedCapacity - targetCapacity),
                capacity_shortfall = Math.Max(0, targetCapacity - generatedCapacity),
                target_met = capacityMet
            },
            site_envelope = new
            {
                boundary_area_m2 = Round(siteBoundary.AreaM2),
                pitch_inside_site = pitchInside,
                all_seating_rows_and_concourses_inside_site = failedFootprints.Length == 0,
                site_fit = siteFit,
                out_of_site_geometry_ids = failedFootprints,
                stand_and_pitch_geometry_interiors_do_not_overlap = internalGeometryClear,
                overlapping_geometry_pairs = overlapPairs
            },
            area_budget = new
            {
                seating_row_footprint_area_m2 = Round(totalSeatingAreaM2),
                back_of_stand_concourse_area_m2 = Round(totalConcourseAreaM2),
                pitch_playing_area_m2 = Round(pitchLength * pitchWidth / 1_000_000.0),
                grand_total_of_reported_zones_m2 = Round(totalSeatingAreaM2 + totalConcourseAreaM2 + pitchLength * pitchWidth / 1_000_000.0)
            },
            stands = standResults,
            seating_row_count = rowResults.Count,
            seating_rows = rowResults,
            architectural_scope = new
            {
                geometry_generated = true,
                seats_are_parametric_arrays = true,
                walls_and_openings_created = false,
                roof_or_canopy_geometry_created = false,
                public_facility_room_program_created = false,
                structural_design_performed = false
            },
            capability_limits = new[]
            {
                "This version generates four independent straight-sided stands; curved continuous bowls, horseshoe stands and corner seating are not generated.",
                "Seat blocks are parametric arrays, not individually authored chair objects.",
                "Sightlines, C-values, spectator eye points, vomitory visibility and camera/broadcast sightlines are not assessed.",
                "Egress capacity, crowd-flow simulation, accessible seating quotas, sanitary fixture counts and jurisdictional code compliance are not assessed.",
                "Roof geometry, facade systems, toilets, concessions, hospitality, player and media facilities require separate architectural programming.",
                "The supplied row depth, riser, seat pitch, offsets and concourse widths are project inputs, not statutory or independently verified design values.",
                "A successful result is a review-only architectural concept; it is not approved for construction and is not written to the canonical project."
            },
            code_compliance_status = "NOT_ASSESSED",
            accessibility_status = "NOT_ASSESSED",
            crowd_movement_status = "NOT_ASSESSED",
            sightline_status = "NOT_ASSESSED",
            native_execution_status = "NOT_EXECUTED",
            mutation_permitted = false,
            requires_user_review = true
        };
    }

    private static object[] BuildSeatBlocks(
        string side, string standId, Tier tier, int rowIndex, Point2 centre,
        double pitchLength, double pitchWidth, double span, double inner, double outer,
        double seatZ, Func<Point2, Point2> transform, out int totalSeats)
    {
        int bayCount = tier.AisleCount + 1;
        double totalAisleWidth = tier.AisleCount * tier.AisleWidthMm;
        double bayWidth = (span - totalAisleWidth) / bayCount;
        Require(bayWidth >= tier.SeatPitchMm,
            standId + "/" + tier.Id + " has an aisle arrangement that leaves no seat pitch in each bay.");
        var blocks = new List<object>();
        totalSeats = 0;
        double spanStart = -span / 2.0;
        double rowMid = (inner + outer) / 2.0;
        for (int bay = 0; bay < bayCount; bay++)
        {
            int seats = (int)Math.Floor((bayWidth + Epsilon) / tier.SeatPitchMm);
            if (seats <= 0) continue;
            double used = seats * tier.SeatPitchMm;
            double firstOffset = spanStart + bay * (bayWidth + tier.AisleWidthMm) +
                (bayWidth - used) / 2.0 + tier.SeatPitchMm / 2.0;
            Point2 local = side switch
            {
                "north" => new Point2(centre.X + firstOffset, centre.Y + rowMid),
                "south" => new Point2(centre.X + firstOffset, centre.Y - rowMid),
                "east" => new Point2(centre.X + rowMid, centre.Y + firstOffset),
                "west" => new Point2(centre.X - rowMid, centre.Y + firstOffset),
                _ => throw new InvalidDataException("Unsupported stand side.")
            };
            Point2 first = transform(local);
            Point2 axisLocal = side is "north" or "south"
                ? new Point2(1, 0)
                : new Point2(0, 1);
            Point2 origin = transform(centre);
            Point2 axisTip = transform(new Point2(centre.X + axisLocal.X, centre.Y + axisLocal.Y));
            blocks.Add(new
            {
                bay_index = bay + 1,
                seat_count = seats,
                seat_pitch_mm = tier.SeatPitchMm,
                first_seat_centre_mm = ToArray(first),
                seat_axis_unit_vector = new[] { Round(axisTip.X - origin.X), Round(axisTip.Y - origin.Y) },
                seat_elevation_mm = Round(seatZ),
                instancing_contract = "repeat_seat_at_seat_pitch_along_axis"
            });
            totalSeats = checked(totalSeats + seats);
        }
        return blocks.ToArray();
    }

    private static Point2[] BuildRowPolygon(
        string side, Point2 centre, double pitchLength, double pitchWidth,
        double inner, double outer, Func<Point2, Point2> transform)
    {
        Point2[] local = side switch
        {
            "north" => new[]
            {
                new Point2(centre.X - pitchLength / 2, centre.Y + inner),
                new Point2(centre.X + pitchLength / 2, centre.Y + inner),
                new Point2(centre.X + pitchLength / 2, centre.Y + outer),
                new Point2(centre.X - pitchLength / 2, centre.Y + outer)
            },
            "south" => new[]
            {
                new Point2(centre.X - pitchLength / 2, centre.Y - outer),
                new Point2(centre.X + pitchLength / 2, centre.Y - outer),
                new Point2(centre.X + pitchLength / 2, centre.Y - inner),
                new Point2(centre.X - pitchLength / 2, centre.Y - inner)
            },
            "east" => new[]
            {
                new Point2(centre.X + inner, centre.Y - pitchWidth / 2),
                new Point2(centre.X + outer, centre.Y - pitchWidth / 2),
                new Point2(centre.X + outer, centre.Y + pitchWidth / 2),
                new Point2(centre.X + inner, centre.Y + pitchWidth / 2)
            },
            "west" => new[]
            {
                new Point2(centre.X - outer, centre.Y - pitchWidth / 2),
                new Point2(centre.X - inner, centre.Y - pitchWidth / 2),
                new Point2(centre.X - inner, centre.Y + pitchWidth / 2),
                new Point2(centre.X - outer, centre.Y + pitchWidth / 2)
            },
            _ => throw new InvalidDataException("Unsupported stand side.")
        };
        return TransformRing(local, transform);
    }

    private static Point2[] TransformRing(IEnumerable<Point2> ring, Func<Point2, Point2> transform) =>
        ring.Select(transform).ToArray();

    private static bool PolygonSamplesInside(Point2[] polygon, Ring boundary)
    {
        // A point-sampling-only check can miss a narrow concave site notch between
        // samples. Require strict interior samples and reject every boundary
        // intersection so the whole connected footprint remains in the site.
        for (int i = 0; i < polygon.Length; i++)
        {
            Point2 a = polygon[i], b = polygon[(i + 1) % polygon.Length];
            if (PointLocation(a, boundary.Points) != 1) return false;
            foreach (double fraction in new[] { 0.25, 0.5, 0.75 })
            {
                Point2 sample = new(a.X + (b.X - a.X) * fraction,
                    a.Y + (b.Y - a.Y) * fraction);
                if (PointLocation(sample, boundary.Points) != 1) return false;
            }
            for (int j = 0; j < boundary.Points.Count; j++)
            {
                Point2 c = boundary.Points[j], d = boundary.Points[(j + 1) % boundary.Points.Count];
                if (SegmentsIntersect(a, b, c, d)) return false;
            }
        }
        Point2 centre = new(polygon.Average(point => point.X), polygon.Average(point => point.Y));
        return PointLocation(centre, boundary.Points) == 1;
    }

    private static bool PolygonInteriorsOverlap(Point2[] first, Point2[] second)
    {
        for (int i = 0; i < first.Length; i++)
        for (int j = 0; j < second.Length; j++)
        {
            Point2 a = first[i], b = first[(i + 1) % first.Length];
            Point2 c = second[j], d = second[(j + 1) % second.Length];
            int o1 = Orientation(a, b, c), o2 = Orientation(a, b, d);
            int o3 = Orientation(c, d, a), o4 = Orientation(c, d, b);
            if (o1 * o2 < 0 && o3 * o4 < 0) return true;
        }

        return InteriorSamples(first).Any(point => PointLocation(point, second) == 1) ||
            InteriorSamples(second).Any(point => PointLocation(point, first) == 1);
    }

    private static IEnumerable<Point2> InteriorSamples(Point2[] polygon)
    {
        yield return new Point2(polygon.Average(point => point.X), polygon.Average(point => point.Y));
        for (int i = 0; i < polygon.Length; i++)
        {
            Point2 a = polygon[i], b = polygon[(i + 1) % polygon.Length];
            yield return new Point2((a.X + b.X) / 2.0, (a.Y + b.Y) / 2.0);
        }
    }

    private static Ring ReadRing(JsonElement array, string label)
    {
        Require(array.ValueKind == JsonValueKind.Array && array.GetArrayLength() is >= 4 and <= 10000,
            label + " must contain 4–10000 boundary points.");
        var points = new List<Point2>();
        foreach (JsonElement item in array.EnumerateArray())
            points.Add(ReadPoint(item, label + " point"));
        if (DistanceSquared(points[0], points[^1]) <= Epsilon * Epsilon)
            points.RemoveAt(points.Count - 1);
        Require(points.Count >= 4, label + " must contain at least four distinct points.");
        for (int i = 0; i < points.Count; i++)
        {
            Point2 a = points[i], b = points[(i + 1) % points.Count];
            Require(DistanceSquared(a, b) > Epsilon * Epsilon, label + " contains a zero-length edge.");
            for (int j = i + 1; j < points.Count; j++)
            {
                if (j == i + 1 || (i == 0 && j == points.Count - 1)) continue;
                Require(!SegmentsIntersect(a, b, points[j], points[(j + 1) % points.Count]),
                    label + " self-intersects.");
            }
        }
        double area = Math.Abs(SignedArea(points)) / 1_000_000.0;
        Require(area > Epsilon, label + " must enclose a positive area.");
        return new Ring(points, area);
    }

    private static Point2 ReadPoint(JsonElement array, string label)
    {
        Require(array.ValueKind == JsonValueKind.Array && array.GetArrayLength() == 2,
            label + " must be [x_mm, y_mm].");
        var values = array.EnumerateArray();
        values.MoveNext();
        double x = ReadFinite(values.Current, label + ".x");
        values.MoveNext();
        double y = ReadFinite(values.Current, label + ".y");
        return new Point2(x, y);
    }

    private static int PointLocation(Point2 point, IReadOnlyList<Point2> ring)
    {
        bool inside = false;
        for (int i = 0, j = ring.Count - 1; i < ring.Count; j = i++)
        {
            Point2 a = ring[j], b = ring[i];
            if (OnSegment(point, a, b)) return 0;
            bool crosses = (a.Y > point.Y) != (b.Y > point.Y) &&
                point.X < (b.X - a.X) * (point.Y - a.Y) / (b.Y - a.Y) + a.X;
            if (crosses) inside = !inside;
        }
        return inside ? 1 : -1;
    }

    private static bool SegmentsIntersect(Point2 a, Point2 b, Point2 c, Point2 d)
    {
        int o1 = Orientation(a, b, c), o2 = Orientation(a, b, d);
        int o3 = Orientation(c, d, a), o4 = Orientation(c, d, b);
        if (o1 != o2 && o3 != o4) return true;
        return (o1 == 0 && OnSegment(c, a, b)) ||
            (o2 == 0 && OnSegment(d, a, b)) ||
            (o3 == 0 && OnSegment(a, c, d)) ||
            (o4 == 0 && OnSegment(b, c, d));
    }

    private static int Orientation(Point2 a, Point2 b, Point2 c)
    {
        double value = (b.X - a.X) * (c.Y - a.Y) - (b.Y - a.Y) * (c.X - a.X);
        return Math.Abs(value) <= Epsilon ? 0 : value > 0 ? 1 : -1;
    }

    private static bool OnSegment(Point2 p, Point2 a, Point2 b) =>
        Math.Abs((p.X - a.X) * (b.Y - a.Y) - (p.Y - a.Y) * (b.X - a.X)) <= Epsilon &&
        p.X >= Math.Min(a.X, b.X) - Epsilon && p.X <= Math.Max(a.X, b.X) + Epsilon &&
        p.Y >= Math.Min(a.Y, b.Y) - Epsilon && p.Y <= Math.Max(a.Y, b.Y) + Epsilon;

    private static double SignedArea(IReadOnlyList<Point2> points)
    {
        double sum = 0;
        for (int i = 0; i < points.Count; i++)
        {
            Point2 a = points[i], b = points[(i + 1) % points.Count];
            sum += a.X * b.Y - b.X * a.Y;
        }
        return sum / 2.0;
    }

    private static double DistanceSquared(Point2 a, Point2 b) =>
        (a.X - b.X) * (a.X - b.X) + (a.Y - b.Y) * (a.Y - b.Y);

    private static double[] ToArray(Point2 point) => new[] { Round(point.X), Round(point.Y) };
    private static double Round(double value) => Math.Round(value, 3, MidpointRounding.AwayFromZero);

    private static double ReadFinite(JsonElement value, string label)
    {
        Require(value.ValueKind == JsonValueKind.Number && value.TryGetDouble(out double result) &&
            double.IsFinite(result), label + " must be a finite number.");
        return value.GetDouble();
    }

    private static double RequiredPositive(JsonElement value, string key, double maximum)
    {
        double result = ReadFinite(value.GetProperty(key), key);
        Require(result > 0 && result <= maximum, key + " must be positive and no greater than " + maximum + ".");
        return result;
    }

    private static double? OptionalFinite(JsonElement value, string key)
    {
        if (!value.TryGetProperty(key, out JsonElement item) || item.ValueKind == JsonValueKind.Null)
            return null;
        return ReadFinite(item, key);
    }

    private static int RequiredInt(JsonElement value, string key)
    {
        Require(value.ValueKind == JsonValueKind.Object && value.TryGetProperty(key, out JsonElement item) &&
            item.ValueKind == JsonValueKind.Number && item.TryGetInt32(out _),
            key + " must be an integer.");
        return value.GetProperty(key).GetInt32();
    }

    private static int? OptionalInt(JsonElement value, string key)
    {
        if (!value.TryGetProperty(key, out JsonElement item) || item.ValueKind == JsonValueKind.Null)
            return null;
        Require(item.ValueKind == JsonValueKind.Number && item.TryGetInt32(out _),
            key + " must be an integer when supplied.");
        return item.GetInt32();
    }

    private static string RequiredText(JsonElement value, string key) =>
        Text(value, key) is string result && !string.IsNullOrWhiteSpace(result)
            ? result
            : throw new InvalidDataException(key + " is required.");

    private static string Text(JsonElement value, string key)
    {
        Require(value.ValueKind == JsonValueKind.Object && value.TryGetProperty(key, out JsonElement item) &&
            item.ValueKind == JsonValueKind.String, key + " must be a string.");
        return value.GetProperty(key).GetString() ?? string.Empty;
    }

    private static JsonElement RequiredObject(JsonElement value, string key)
    {
        Require(value.ValueKind == JsonValueKind.Object && value.TryGetProperty(key, out JsonElement item) &&
            item.ValueKind == JsonValueKind.Object, key + " must be an object.");
        return value.GetProperty(key);
    }

    private static JsonElement RequiredArray(JsonElement value, string key)
    {
        Require(value.ValueKind == JsonValueKind.Object && value.TryGetProperty(key, out JsonElement item) &&
            item.ValueKind == JsonValueKind.Array, key + " must be an array.");
        return value.GetProperty(key);
    }

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidDataException(message);
    }
}
