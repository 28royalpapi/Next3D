using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Read-only continuous oval-bowl stadium concept planner. The bowl is an
/// analytic, concentric elliptical-ring system; sampled curves are used only
/// for bounded site-envelope checks. It is not a sightline, egress, code or
/// structural design engine and never publishes the canonical building model.
/// </summary>
internal static class StadiumOvalBowlPlanner
{
    private const string SchemaVersion = "nextai.stadium-oval-bowl-request.v1";
    private const double Epsilon = 0.001;
    private const int MaximumTiers = 4;
    private const int MaximumRowsPerTier = 120;
    private const int MaximumRowsTotal = 480;
    private const int MaximumCurveSegments = 8192;

    private readonly record struct Point2(double X, double Y);
    private sealed record Ring(List<Point2> Points, double AreaM2);
    private sealed record Tier(
        string Id, int RowCount, double FrontOffsetMm, double RowDepthMm,
        double RiserHeightMm, double SeatPitchMm, double BaseElevationMm,
        int AisleCount, double AisleWidthMm);

    public static object Plan(string requestJson)
    {
        if (string.IsNullOrWhiteSpace(requestJson) ||
            System.Text.Encoding.UTF8.GetByteCount(requestJson) > 2 * 1024 * 1024)
            throw new InvalidDataException("Oval-bowl stadium request is empty or exceeds 2 MiB.");

        using JsonDocument document = JsonDocument.Parse(requestJson);
        JsonElement root = document.RootElement;
        Require(Text(root, "schema_version") == SchemaVersion,
            "schema_version must be " + SchemaVersion + ".");
        Require(Text(root, "units") == "mm",
            "Oval-bowl dimensions and coordinates must use millimetres.");

        string projectId = RequiredText(root, "project_id");
        string buildingId = RequiredText(root, "building_id");
        string levelId = RequiredText(root, "level_id");
        string venueName = RequiredText(root, "venue_name");
        string sportId = RequiredText(root, "sport_id");
        int targetCapacity = RequiredInt(root, "target_spectator_capacity");
        Require(targetCapacity is >= 1 and <= 250000,
            "target_spectator_capacity must be between 1 and 250000.");

        JsonElement site = RequiredObject(root, "site");
        Ring siteBoundary = ReadRing(RequiredArray(site, "boundary_mm"), "site.boundary_mm");
        JsonElement pitch = RequiredObject(root, "field_of_play");
        double pitchLength = RequiredPositive(pitch, "length_mm", 250000);
        double pitchWidth = RequiredPositive(pitch, "width_mm", 150000);
        Point2 centre = ReadPoint(RequiredArray(pitch, "centre_mm"), "field_of_play.centre_mm");
        double pitchOrientation = OptionalFinite(pitch, "orientation_degrees") ?? 0;
        double bowlOrientation = RequiredFinite(root, "bowl_orientation_degrees");
        double innerA = RequiredPositive(root, "inner_semimajor_axis_mm", 250000);
        double innerB = RequiredPositive(root, "inner_semiminor_axis_mm", 200000);
        Require(innerA >= innerB, "inner_semimajor_axis_mm must be greater than or equal to inner_semiminor_axis_mm.");
        double concourseDepth = RequiredPositive(root, "concourse_depth_mm", 50000);
        double curveTolerance = RequiredPositive(root, "curve_tolerance_mm", 250);
        Require(curveTolerance >= 10,
            "curve_tolerance_mm must be between 10 and 250 mm for bounded site-envelope sampling.");

        double bowlRadians = bowlOrientation * Math.PI / 180.0;
        double pitchRadians = pitchOrientation * Math.PI / 180.0;
        double cb = Math.Cos(bowlRadians), sb = Math.Sin(bowlRadians);
        double cp = Math.Cos(pitchRadians), sp = Math.Sin(pitchRadians);

        Point2 ToBowlLocal(Point2 world)
        {
            double dx = world.X - centre.X, dy = world.Y - centre.Y;
            return new Point2(dx * cb + dy * sb, -dx * sb + dy * cb);
        }
        Point2 ToWorld(double x, double y)
        {
            return new Point2(
                centre.X + x * cb - y * sb,
                centre.Y + x * sb + y * cb);
        }

        Point2[] pitchCorners =
        {
            new Point2(-pitchLength / 2, -pitchWidth / 2),
            new Point2(pitchLength / 2, -pitchWidth / 2),
            new Point2(pitchLength / 2, pitchWidth / 2),
            new Point2(-pitchLength / 2, pitchWidth / 2)
        };
        var pitchWorld = pitchCorners.Select(p => new Point2(
            centre.X + p.X * cp - p.Y * sp,
            centre.Y + p.X * sp + p.Y * cp)).ToArray();

        double pitchEnvelopeRatio = pitchWorld
            .Select(ToBowlLocal)
            .Max(local => (local.X * local.X) / (innerA * innerA) +
                          (local.Y * local.Y) / (innerB * innerB));
        Require(pitchEnvelopeRatio < 1.0 - Epsilon,
            "The supplied inner elliptical bowl opening does not fully contain the rotated field of play. Increase the inner semi-axes or revise the field/bowl orientation.");

        JsonElement tierArray = RequiredArray(root, "tiers");
        Require(tierArray.GetArrayLength() is >= 1 and <= MaximumTiers,
            "tiers must contain between one and four seating tiers.");

        var tiers = new List<Tier>();
        var tierIds = new HashSet<string>(StringComparer.Ordinal);
        int totalRowsRequested = 0;
        double previousBackOffset = 0;
        foreach (JsonElement item in tierArray.EnumerateArray())
        {
            string id = RequiredText(item, "tier_id");
            Require(tierIds.Add(id), "Duplicate tier_id: " + id);
            int rows = RequiredInt(item, "row_count");
            Require(rows is >= 1 and <= MaximumRowsPerTier,
                id + " row_count must be between 1 and " + MaximumRowsPerTier + ".");
            double front = RequiredPositive(item, "front_offset_mm", 100000);
            double rowDepth = RequiredPositive(item, "row_depth_mm", 3000);
            double riser = RequiredPositive(item, "riser_height_mm", 1500);
            double seatPitch = RequiredPositive(item, "seat_pitch_mm", 2000);
            double baseElevation = OptionalFinite(item, "base_elevation_mm") ?? 0;
            Require(baseElevation >= 0 && baseElevation <= 100000,
                id + " base_elevation_mm is outside the supported geometric range.");
            int aisleCount = OptionalInt(item, "aisle_count") ?? 0;
            Require(aisleCount is >= 0 and <= 100, id + " aisle_count must be between 0 and 100.");
            double aisleWidth = aisleCount == 0 ? 0 : RequiredPositive(item, "aisle_width_mm", 10000);

            if (tiers.Count == 0)
                Require(front > 0, id + " must start outside the inner bowl opening.");
            else
                Require(front + Epsilon >= previousBackOffset,
                    id + " overlaps the preceding tier in plan. Set front_offset_mm at or beyond the preceding tier's back edge.");

            previousBackOffset = front + rows * rowDepth;
            totalRowsRequested += rows;
            tiers.Add(new Tier(id, rows, front, rowDepth, riser, seatPitch,
                baseElevation, aisleCount, aisleWidth));
        }
        Require(totalRowsRequested <= MaximumRowsTotal,
            "Total oval-bowl seating rows exceed the bounded output limit of " + MaximumRowsTotal + ".");

        var rowResults = new List<object>();
        var tierResults = new List<object>();
        double totalSeatCount = 0;
        double totalSeatingArea = 0;
        double frontTransitionArea = 0;
        double interTierLandingArea = 0;
        double previousTierBack = 0;
        object? frontOfBowlTransition = null;
        var landingResults = new List<object>();
        int tierOrdinal = 0;

        foreach (Tier tier in tiers)
        {
            double tierInnerOffset = tier.FrontOffsetMm;
            double tierOuterOffset = tier.FrontOffsetMm + tier.RowCount * tier.RowDepthMm;
            if (tierInnerOffset > previousTierBack + Epsilon)
            {
                double bandArea = EllipseAnnulusArea(
                    innerA + previousTierBack, innerB + previousTierBack,
                    innerA + tierInnerOffset, innerB + tierInnerOffset);
                if (tierOrdinal == 0)
                {
                    frontTransitionArea = bandArea;
                    frontOfBowlTransition = BuildBand(
                        "front-of-bowl-transition",
                        innerA + previousTierBack, innerB + previousTierBack,
                        innerA + tierInnerOffset, innerB + tierInnerOffset,
                        centre, bowlOrientation, "front_of_bowl_spectator_distribution_and_clearance_ring");
                }
                else
                {
                    interTierLandingArea += bandArea;
                    landingResults.Add(BuildBand(
                        "inter-tier-landing-" + tier.Id,
                        innerA + previousTierBack, innerB + previousTierBack,
                        innerA + tierInnerOffset, innerB + tierInnerOffset,
                        centre, bowlOrientation, "inter_tier_landing_and_distribution_ring"));
                }
            }

            var rows = new List<object>();
            double tierSeatCount = 0;
            double tierArea = 0;
            for (int index = 0; index < tier.RowCount; index++)
            {
                double rowInnerOffset = tier.FrontOffsetMm + index * tier.RowDepthMm;
                double rowOuterOffset = rowInnerOffset + tier.RowDepthMm;
                double midOffset = (rowInnerOffset + rowOuterOffset) / 2.0;
                double midA = innerA + midOffset;
                double midB = innerB + midOffset;
                double circumference = EllipseCircumference(midA, midB);
                double usableCircumference = circumference - tier.AisleCount * tier.AisleWidthMm;
                int bayCount = tier.AisleCount + 1;
                double bayArcLength = usableCircumference / bayCount;
                Require(usableCircumference > 0 && bayArcLength >= tier.SeatPitchMm,
                    tier.Id + " aisle widths leave insufficient circumference for at least one seat per bay.");
                double rawSeatsPerBay = Math.Floor((bayArcLength + Epsilon) / tier.SeatPitchMm);
                Require(rawSeatsPerBay is >= 1 and <= 250000,
                    tier.Id + " produces an invalid or unbounded number of seats per bay.");
                int seatsPerBay = (int)rawSeatsPerBay;
                int rowSeats = checked(seatsPerBay * bayCount);
                // The footprint is the complete ellipse annulus between the
                // row's inner and outer boundaries, not a half-depth band.
                double seatArea = EllipseAnnulusArea(
                    innerA + rowInnerOffset, innerB + rowInnerOffset,
                    innerA + rowOuterOffset, innerB + rowOuterOffset);
                string rowId = tier.Id + "/row-" + (index + 1).ToString("D3", System.Globalization.CultureInfo.InvariantCulture);
                var row = new
                {
                    row_id = rowId,
                    tier_id = tier.Id,
                    row_number = index + 1,
                    seat_elevation_mm = Round(tier.BaseElevationMm + index * tier.RiserHeightMm),
                    front_offset_mm = Round(rowInnerOffset),
                    row_depth_mm = Round(tier.RowDepthMm),
                    seat_count = rowSeats,
                    seats_per_bay = seatsPerBay,
                    bay_count = bayCount,
                    aisle_count = tier.AisleCount,
                    aisle_width_mm = Round(tier.AisleWidthMm),
                    seat_pitch_mm = Round(tier.SeatPitchMm),
                    seat_blocks = BuildSeatBlocks(
                        tier, rowId, seatsPerBay, circumference, usableCircumference, bayArcLength),
                    geometry = EllipseBandGeometry(
                        innerA + rowInnerOffset, innerB + rowInnerOffset,
                        innerA + rowOuterOffset, innerB + rowOuterOffset,
                        centre, bowlOrientation)
                };
                rows.Add(row);
                rowResults.Add(row);
                tierSeatCount += rowSeats;
                Require(totalSeatCount + tierSeatCount <= 1000000,
                    "Generated stadium capacity exceeds the bounded result limit of 1,000,000 seat positions.");
                tierArea += seatArea;
            }

            totalSeatCount += tierSeatCount;
            totalSeatingArea += tierArea;
            tierResults.Add(new
            {
                tier_id = tier.Id,
                row_count = tier.RowCount,
                base_elevation_mm = tier.BaseElevationMm,
                front_offset_mm = tier.FrontOffsetMm,
                row_depth_mm = tier.RowDepthMm,
                riser_height_mm = tier.RiserHeightMm,
                seat_pitch_mm = tier.SeatPitchMm,
                aisle_count = tier.AisleCount,
                aisle_width_mm = tier.AisleWidthMm,
                seat_count = checked((int)tierSeatCount),
                seating_row_area_m2 = Round(tierArea),
                plan_geometry = new
                {
                    kind = "ellipse_annulus_band_stack",
                    parameterisation = "concentric_ellipses_with_axis_expansion",
                    centre_mm = ToArray(centre),
                    orientation_degrees = bowlOrientation,
                    inner_semi_major_axis_mm = Round(innerA + tier.FrontOffsetMm),
                    inner_semi_minor_axis_mm = Round(innerB + tier.FrontOffsetMm),
                    outer_semi_major_axis_mm = Round(innerA + tierOuterOffset),
                    outer_semi_minor_axis_mm = Round(innerB + tierOuterOffset)
                },
                rows
            });
            previousTierBack = tierOuterOffset;
            tierOrdinal++;
        }

        double finalStandOffset = previousTierBack;
        double concourseInnerA = innerA + finalStandOffset;
        double concourseInnerB = innerB + finalStandOffset;
        double concourseOuterA = concourseInnerA + concourseDepth;
        double concourseOuterB = concourseInnerB + concourseDepth;
        double concourseArea = Math.PI * (concourseOuterA * concourseOuterB -
            concourseInnerA * concourseInnerB) / 1_000_000.0;
        var concourse = BuildBand("oval-bowl-back-concourse",
            concourseInnerA, concourseInnerB, concourseOuterA, concourseOuterB,
            centre, bowlOrientation, "back_of_bowl_spectator_circulation_ring");

        double totalCapacity = totalSeatCount;
        int generatedCapacity = checked((int)totalCapacity);
        bool capacityMet = generatedCapacity >= targetCapacity;
        double outerEnvelopeA = concourseOuterA + curveTolerance;
        double outerEnvelopeB = concourseOuterB + curveTolerance;
        int sampleCount = EllipseSampleCount(outerEnvelopeA, outerEnvelopeB, curveTolerance);
        Require((long)sampleCount * siteBoundary.Points.Count <= 5000000,
            "The site boundary and requested curve tolerance exceed the bounded geometry-validation workload. Simplify the site boundary or choose a coarser permitted curve tolerance.");
        Point2[] outerEnvelope = SampleEllipse(centre, outerEnvelopeA, outerEnvelopeB, bowlOrientation, sampleCount);
        bool siteFit = PolygonInsideSite(outerEnvelope, siteBoundary);
        string status = !siteFit
            ? "CANDIDATE_BLOCKED_BY_SITE_ENVELOPE"
            : !capacityMet
                ? "CANDIDATE_REQUIRES_CAPACITY_REDESIGN"
                : "CANDIDATE_LAYOUT_READY_FOR_REVIEW";

        double pitchArea = pitchLength * pitchWidth / 1_000_000.0;
        return new
        {
            schema_version = "nextai.stadium-oval-bowl-plan.v1",
            status,
            project_id = projectId,
            building_id = buildingId,
            level_id = levelId,
            venue_name = venueName,
            sport_id = sportId,
            units = "mm",
            layout_configuration = "continuous_elliptical_bowl",
            field_of_play = new
            {
                centre_mm = ToArray(centre),
                length_mm = pitchLength,
                width_mm = pitchWidth,
                orientation_degrees = pitchOrientation,
                playing_area_m2 = Round(pitchArea),
                geometry = new { kind = "rotated_rectangle", coordinate_space = "site_mm", points_mm = pitchWorld.Select(ToArray).ToArray() }
            },
            bowl = new
            {
                centre_mm = ToArray(centre),
                orientation_degrees = bowlOrientation,
                inner_semimajor_axis_mm = innerA,
                inner_semiminor_axis_mm = innerB,
                inner_boundary_contains_entire_pitch = true,
                geometry = new
                {
                    kind = "ellipse",
                    centre_mm = ToArray(centre),
                    orientation_degrees = bowlOrientation,
                    semi_major_axis_mm = innerA,
                    semi_minor_axis_mm = innerB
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
                site_fit = siteFit,
                conservative_curve_tolerance_mm = curveTolerance,
                curve_sample_count = sampleCount,
                outer_envelope_inflated_by_tolerance = true,
                outer_envelope_inside_site = siteFit,
                outer_concourse_semi_major_axis_mm = Round(concourseOuterA),
                outer_concourse_semi_minor_axis_mm = Round(concourseOuterB)
            },
            area_budget = new
            {
                field_of_play_m2 = Round(pitchArea),
                front_of_bowl_transition_area_m2 = Round(frontTransitionArea),
                seating_row_footprint_area_m2 = Round(totalSeatingArea),
                inter_tier_landing_area_m2 = Round(interTierLandingArea),
                back_of_bowl_concourse_area_m2 = Round(concourseArea),
                grand_total_reported_zone_area_m2 = Round(
                    pitchArea + frontTransitionArea + totalSeatingArea +
                    interTierLandingArea + concourseArea)
            },
            tiers = tierResults,
            front_of_bowl_transition = frontOfBowlTransition,
            inter_tier_landings = landingResults,
            seating_row_count = rowResults.Count,
            seating_rows = rowResults,
            concourse,
            architectural_scope = new
            {
                analytic_elliptical_bowl_geometry_generated = true,
                seating_rows_are_parametric_ring_bands = true,
                seat_instances_are_parametric_arrays = true,
                individual_chair_solids_created = false,
                roof_geometry_created = false,
                public_facility_rooms_created = false,
                structural_design_performed = false
            },
            capability_limits = new[]
            {
                "This v1 creates a concentric analytic elliptical bowl only; it does not create asymmetric, multi-centre, freeform, horseshoe or open-ended bowls.",
                "Row footprint geometry is an analytic ellipse-annulus parameterisation; sampled curves are used conservatively for site-envelope checking.",
                "Seat capacity uses the Ramanujan ellipse-circumference approximation and supplied seat pitch; it is a planning estimate, not an approved seating schedule.",
                "Sightlines, C-values, eye-point geometry, vomitory locations, egress capacity, crowd-flow simulation, accessible seating quotas and statutory compliance are not assessed.",
                "Roof/canopy, corners, facilities, facade, transport arrival, landscape, lighting, broadcast and wayfinding systems are not generated by this tool.",
                "Row depth, riser, seat pitch, aisle width, tier offsets and concourse depth are supplied assumptions, not statutory defaults.",
                "The result is review-only and is not published to the canonical project model or executed in a CAD/BIM host."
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
        Tier tier, string rowId, int seatsPerBay,
        double circumference, double usableCircumference, double bayArcLength)
    {
        int bayCount = tier.AisleCount + 1;
        double aisleArc = tier.AisleCount == 0 ? 0 :
            (circumference - usableCircumference) / tier.AisleCount;
        var result = new List<object>();
        double arcCursor = 0;
        for (int bay = 0; bay < bayCount; bay++)
        {
            double occupied = seatsPerBay * tier.SeatPitchMm;
            double spare = Math.Max(0, bayArcLength - occupied);
            double start = arcCursor + spare / 2.0;
            result.Add(new
            {
                bay_index = bay + 1,
                seat_count = seatsPerBay,
                seat_pitch_mm = Round(tier.SeatPitchMm),
                arc_start_mm = Round(start),
                arc_end_mm = Round(start + occupied),
                placement_contract = "repeat_seat_instances_at_supplied_arc_pitch_on_each_elliptical_row_centreline"
            });
            arcCursor += bayArcLength + aisleArc;
        }
        return result.ToArray();
    }

    private static object BuildBand(
        string id, double innerA, double innerB, double outerA, double outerB,
        Point2 centre, double orientation, string role) => new
    {
        zone_id = id,
        role,
        area_m2 = Round(EllipseAnnulusArea(innerA, innerB, outerA, outerB)),
        geometry = EllipseBandGeometry(innerA, innerB, outerA, outerB, centre, orientation)
    };

    private static double EllipseAnnulusArea(
        double innerA, double innerB, double outerA, double outerB) =>
        Math.PI * (outerA * outerB - innerA * innerB) / 1_000_000.0;

    private static object EllipseBandGeometry(
        double innerA, double innerB, double outerA, double outerB,
        Point2 centre, double orientation) => new
    {
        kind = "ellipse_annulus_band",
        coordinate_space = "site_mm",
        parameterisation = "concentric_ellipses_with_axis_expansion",
        centre_mm = ToArray(centre),
        orientation_degrees = orientation,
        inner_semi_major_axis_mm = Round(innerA),
        inner_semi_minor_axis_mm = Round(innerB),
        outer_semi_major_axis_mm = Round(outerA),
        outer_semi_minor_axis_mm = Round(outerB),
        exact_parametric_geometry = true
    };

    private static double EllipseCircumference(double a, double b)
    {
        double h = Math.Pow(a - b, 2) / Math.Pow(a + b, 2);
        return Math.PI * (a + b) * (1 + 3 * h / (10 + Math.Sqrt(4 - 3 * h)));
    }

    private static int EllipseSampleCount(double a, double b, double tolerance)
    {
        double circumference = EllipseCircumference(a, b);
        int count = (int)Math.Ceiling(circumference / Math.Max(10, tolerance));
        count = Math.Clamp(count, 128, MaximumCurveSegments);
        // A power-of-two count makes the sampled boundary deterministic.
        int power = 128;
        while (power < count && power < MaximumCurveSegments) power *= 2;
        return Math.Min(power, MaximumCurveSegments);
    }

    private static Point2[] SampleEllipse(
        Point2 centre, double a, double b, double orientationDegrees, int count)
    {
        double rotation = orientationDegrees * Math.PI / 180.0;
        double cos = Math.Cos(rotation), sin = Math.Sin(rotation);
        var result = new Point2[count];
        for (int i = 0; i < count; i++)
        {
            double angle = 2 * Math.PI * i / count;
            double x = a * Math.Cos(angle), y = b * Math.Sin(angle);
            result[i] = new Point2(
                centre.X + x * cos - y * sin,
                centre.Y + x * sin + y * cos);
        }
        return result;
    }

    private static bool PolygonInsideSite(Point2[] envelope, Ring boundary)
    {
        for (int i = 0; i < envelope.Length; i++)
        {
            Point2 a = envelope[i], b = envelope[(i + 1) % envelope.Length];
            if (PointLocation(a, boundary.Points) != 1) return false;
            Point2 midpoint = new((a.X + b.X) / 2.0, (a.Y + b.Y) / 2.0);
            if (PointLocation(midpoint, boundary.Points) != 1) return false;
            for (int j = 0; j < boundary.Points.Count; j++)
            {
                Point2 c = boundary.Points[j], d = boundary.Points[(j + 1) % boundary.Points.Count];
                if (SegmentsIntersect(a, b, c, d)) return false;
            }
        }
        return PointLocation(new Point2(envelope.Average(p => p.X), envelope.Average(p => p.Y)),
            boundary.Points) == 1;
    }

    private static Ring ReadRing(JsonElement array, string label)
    {
        Require(array.ValueKind == JsonValueKind.Array && array.GetArrayLength() is >= 4 and <= 10000,
            label + " must contain 4–10000 boundary points.");
        var points = array.EnumerateArray().Select(point => ReadPoint(point, label + " point")).ToList();
        if (DistanceSquared(points[0], points[^1]) <= Epsilon * Epsilon) points.RemoveAt(points.Count - 1);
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
        if (o1 * o2 < 0 && o3 * o4 < 0) return true;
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
        double area = 0;
        for (int i = 0; i < points.Count; i++)
        {
            Point2 a = points[i], b = points[(i + 1) % points.Count];
            area += a.X * b.Y - b.X * a.Y;
        }
        return area / 2.0;
    }

    private static double DistanceSquared(Point2 a, Point2 b) =>
        (a.X - b.X) * (a.X - b.X) + (a.Y - b.Y) * (a.Y - b.Y);

    private static Point2 ReadPoint(JsonElement array, string label)
    {
        Require(array.ValueKind == JsonValueKind.Array && array.GetArrayLength() == 2,
            label + " must be [x_mm, y_mm].");
        return new Point2(ReadFinite(array[0], label + ".x"), ReadFinite(array[1], label + ".y"));
    }

    private static string RequiredText(JsonElement value, string key) =>
        Text(value, key) is string text && !string.IsNullOrWhiteSpace(text)
            ? text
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

    private static double RequiredPositive(JsonElement value, string key, double maximum)
    {
        Require(value.ValueKind == JsonValueKind.Object && value.TryGetProperty(key, out JsonElement item),
            key + " is required.");
        double number = ReadFinite(value.GetProperty(key), key);
        Require(number > 0 && number <= maximum, key + " must be positive and no greater than " + maximum + ".");
        return number;
    }

    private static double RequiredFinite(JsonElement value, string key)
    {
        Require(value.ValueKind == JsonValueKind.Object && value.TryGetProperty(key, out JsonElement item),
            key + " is required.");
        return ReadFinite(value.GetProperty(key), key);
    }

    private static double? OptionalFinite(JsonElement value, string key)
    {
        if (value.ValueKind != JsonValueKind.Object || !value.TryGetProperty(key, out JsonElement item) ||
            item.ValueKind == JsonValueKind.Null) return null;
        return ReadFinite(item, key);
    }

    private static int RequiredInt(JsonElement value, string key)
    {
        Require(value.ValueKind == JsonValueKind.Object && value.TryGetProperty(key, out JsonElement item) &&
            item.ValueKind == JsonValueKind.Number && item.TryGetInt32(out _), key + " must be an integer.");
        return value.GetProperty(key).GetInt32();
    }

    private static int? OptionalInt(JsonElement value, string key)
    {
        if (value.ValueKind != JsonValueKind.Object || !value.TryGetProperty(key, out JsonElement item) ||
            item.ValueKind == JsonValueKind.Null) return null;
        Require(item.ValueKind == JsonValueKind.Number && item.TryGetInt32(out _),
            key + " must be an integer when supplied.");
        return item.GetInt32();
    }

    private static double ReadFinite(JsonElement value, string label)
    {
        Require(value.ValueKind == JsonValueKind.Number && value.TryGetDouble(out double number) &&
            double.IsFinite(number), label + " must be a finite number.");
        return value.GetDouble();
    }

    private static double[] ToArray(Point2 point) => new[] { Round(point.X), Round(point.Y) };
    private static double Round(double value) => Math.Round(value, 3, MidpointRounding.AwayFromZero);

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidDataException(message);
    }
}
