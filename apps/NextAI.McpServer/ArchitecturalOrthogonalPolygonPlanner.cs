using System;
using System.IO;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Deterministic preview planner for orthogonal polygonal floor plates.
/// It places exact-area rectangular room regions inside concave footprints and
/// around declared holes. It does not create walls/openings or claim access,
/// code compliance, native execution or professional approval.
/// </summary>
internal static class ArchitecturalOrthogonalPolygonPlanner
{
    private const string SchemaVersion = "nextai.orthogonal-polygonal-space-plan-request.v1";
    private const double Epsilon = 0.001;
    private const int MaximumRooms = 80;
    private const int MaximumRingPoints = 2000;
    private const int MaximumSearchNodes = 50000;
    private const int MaximumCandidatesPerRoom = 12000;

    private readonly record struct Point2(double X, double Y);
    private sealed record Ring(List<Point2> Points, double Area);
    private sealed record Rectangle(double X, double Y, double Width, double Depth)
    {
        public double Right => X + Width;
        public double Top => Y + Depth;
        public double AreaM2 => Width * Depth / 1_000_000.0;
    }

    private sealed record Space(
        string Id,
        string Name,
        string? ProfileId,
        double AreaM2,
        double AspectRatio,
        double MinimumWidthMm,
        double MinimumDepthMm,
        string[] RequiredAdjacency,
        string[] SeparateFromIds,
        string[] SeparateFromProfiles,
        string? EnsuiteForRoomId);

    public static object Solve(string requestJson)
    {
        if (string.IsNullOrWhiteSpace(requestJson) ||
            System.Text.Encoding.UTF8.GetByteCount(requestJson) > 2 * 1024 * 1024)
            throw new InvalidDataException("Polygonal space-plan request is empty or exceeds 2 MiB.");

        using JsonDocument requestDocument = JsonDocument.Parse(requestJson);
        JsonElement request = requestDocument.RootElement;
        Require(Text(request, "schema_version") == SchemaVersion,
            "Unsupported orthogonal polygonal space-plan request schema.");
        Require(Text(request, "units") == "mm", "Polygonal space planning requires millimetre coordinates.");

        string projectId = RequiredText(request, "project_id");
        string buildingId = RequiredText(request, "building_id");
        string levelId = RequiredText(request, "level_id");
        string buildingUse = RequiredText(request, "building_use");
        JsonElement floorPlate = RequiredObject(request, "floor_plate");
        Ring outer = ReadRing(RequiredArray(floorPlate, "outer_boundary_mm"), "floor_plate.outer_boundary_mm");
        JsonElement holeArray = OptionalArray(floorPlate, "holes");
        var holes = new List<Ring>();
        if (holeArray.ValueKind == JsonValueKind.Array)
        {
            Require(holeArray.GetArrayLength() <= 100, "A floor plate may contain at most 100 holes.");
            int holeIndex = 0;
            foreach (JsonElement hole in holeArray.EnumerateArray())
                holes.Add(ReadRing(hole, "floor_plate.holes[" + holeIndex++ + "]"));
        }

        ValidatePolygonSet(outer, holes);
        double usableArea = outer.Area - holes.Sum(item => item.Area);
        Require(usableArea > Epsilon, "The usable floor-plate area must be positive after subtracting holes.");

        JsonElement roomArray = RequiredArray(request, "rooms");
        Require(roomArray.GetArrayLength() is >= 1 and <= MaximumRooms,
            "The polygonal room programme must contain 1–80 explicitly identified rooms.");
        double? projectMinimumRoomEdge = OptionalPositive(request, "minimum_room_edge_mm");
        if (projectMinimumRoomEdge.HasValue)
            Require(projectMinimumRoomEdge.Value <= 10000,
                "minimum_room_edge_mm is outside the supported planning range.");
        var spaces = ReadSpaces(roomArray, projectMinimumRoomEdge);
        var byId = spaces.ToDictionary(item => item.Id, item => item, StringComparer.Ordinal);
        foreach (Space space in spaces)
        {
            foreach (string target in space.RequiredAdjacency.Concat(space.SeparateFromIds))
                Require(byId.ContainsKey(target), space.Id + " references unknown space '" + target + "'.");
            Require(!space.RequiredAdjacency.Contains(space.Id, StringComparer.Ordinal),
                space.Id + " cannot require adjacency to itself.");
            Require(!space.SeparateFromIds.Contains(space.Id, StringComparer.Ordinal),
                space.Id + " cannot be separated from itself.");
            // A separation rule constrains a matching room when it is present;
            // it does not require the project to contain that room type.
        }

        double totalRoomArea = spaces.Sum(item => item.AreaM2);
        Require(totalRoomArea <= usableArea + Math.Max(0.001, usableArea * 1e-8),
            "The sum of room target areas exceeds the polygonal floor-plate area after holes.");

        using JsonDocument policyDocument = JsonDocument.Parse(JsonSerializer.Serialize(
            ArchitecturalSpaceProgramCatalog.GetCatalogue()));
        JsonElement policyRoot = policyDocument.RootElement.GetProperty("catalogue")
            .GetProperty("solver_access_policy");
        Require(Text(policyRoot, "schema_version") == "nextai.architectural-solver-access-policy.v1" &&
                policyRoot.TryGetProperty("statutory", out JsonElement policyStatutory) &&
                policyStatutory.ValueKind == JsonValueKind.False &&
                policyRoot.TryGetProperty("requires_project_confirmation", out JsonElement policyConfirmation) &&
                policyConfirmation.ValueKind == JsonValueKind.True,
            "The shared Next3D solver access policy is missing, statutory or not confirmation-gated.");
        double minimumSharedWall = OptionalPositive(request, "minimum_shared_wall_mm") ??
            RequiredPositive(policyRoot, "default_minimum_shared_wall_mm");
        Require(minimumSharedWall <= 10000, "minimum_shared_wall_mm is outside the supported planning range.");
        string? entrySpaceId = OptionalText(request, "entry_space_id");
        if (entrySpaceId is not null)
            Require(byId.ContainsKey(entrySpaceId), "entry_space_id does not reference a room in this programme.");
        int requestedBudget = OptionalInt(request, "maximum_search_nodes") ?? 20000;
        Require(requestedBudget is >= 100 and <= MaximumSearchNodes,
            "maximum_search_nodes must be between 100 and 50000.");

        double minX = outer.Points.Min(point => point.X);
        double maxX = outer.Points.Max(point => point.X);
        double minY = outer.Points.Min(point => point.Y);
        double maxY = outer.Points.Max(point => point.Y);

        // Constrained spaces are considered early. The entry room is first so
        // candidate ordering can prefer a genuine boundary-touching location.
        var requiredTargets = new HashSet<string>(
            spaces.SelectMany(item => item.RequiredAdjacency), StringComparer.Ordinal);
        List<Space> ordered = spaces
            .OrderByDescending(item => item.Id == entrySpaceId)
            .ThenByDescending(item => requiredTargets.Contains(item.Id))
            .ThenByDescending(item => item.RequiredAdjacency.Length + item.SeparateFromIds.Length)
            .ThenByDescending(item => item.AreaM2)
            .ThenBy(item => item.Id, StringComparer.Ordinal)
            .ToList();

        var placed = new Dictionary<string, Rectangle>(StringComparer.Ordinal);
        var bestPartial = new Dictionary<string, Rectangle>(StringComparer.Ordinal);
        int searchNodes = 0;
        bool budgetExhausted = false;

        bool Search(int index)
        {
            if (index == ordered.Count)
                return FinalRelationshipsPass();

            if (searchNodes >= requestedBudget)
            {
                budgetExhausted = true;
                return false;
            }

            Space space = ordered[index];
            foreach (Rectangle candidate in CandidateRectangles(
                space, outer, holes, placed, minX, maxX, minY, maxY, entrySpaceId))
            {
                searchNodes++;
                if (!RespectsPlacedRelationships(space, candidate, placed, byId, minimumSharedWall))
                    continue;

                placed[space.Id] = candidate;
                if (placed.Count > bestPartial.Count)
                    bestPartial = new Dictionary<string, Rectangle>(placed, StringComparer.Ordinal);

                if (PlacedRelationshipsRemainPossible(placed, byId, minimumSharedWall) &&
                    Search(index + 1))
                    return true;
                placed.Remove(space.Id);

                if (searchNodes >= requestedBudget)
                {
                    budgetExhausted = true;
                    return false;
                }
            }
            return false;
        }

        bool FinalRelationshipsPass()
        {
            if (entrySpaceId is not null &&
                !TouchesOuterBoundary(placed[entrySpaceId], outer))
                return false;

            foreach (Space space in spaces)
            {
                foreach (string targetId in space.RequiredAdjacency)
                    if (SharedWall(placed[space.Id], placed[targetId]) + Epsilon < minimumSharedWall)
                        return false;
                foreach (string targetId in space.SeparateFromIds)
                    if (SharedWall(placed[space.Id], placed[targetId]) > Epsilon)
                        return false;
                foreach (string profileId in space.SeparateFromProfiles)
                    foreach (Space other in spaces.Where(item => item.ProfileId == profileId))
                        if (other.Id != space.Id && SharedWall(placed[space.Id], placed[other.Id]) > Epsilon)
                            return false;
            }
            return true;
        }

        bool solved = Search(0);
        Dictionary<string, Rectangle> solution = solved
            ? new Dictionary<string, Rectangle>(placed, StringComparer.Ordinal)
            : bestPartial;

        var adjacency = new List<object>();
        var graph = spaces.ToDictionary(item => item.Id, _ => new HashSet<string>(StringComparer.Ordinal),
            StringComparer.Ordinal);
        for (int i = 0; i < spaces.Count; i++)
        {
            for (int j = i + 1; j < spaces.Count; j++)
            {
                Space first = spaces[i], second = spaces[j];
                if (!solution.TryGetValue(first.Id, out Rectangle a) ||
                    !solution.TryGetValue(second.Id, out Rectangle b))
                    continue;
                double shared = SharedWall(a, b);
                if (shared <= Epsilon) continue;
                adjacency.Add(new
                {
                    space_a = first.Id,
                    space_b = second.Id,
                    shared_wall_mm = Round(shared),
                    meets_minimum_access_guideline = shared + Epsilon >= minimumSharedWall,
                    door_or_opening_created = false
                });
                if (shared + Epsilon >= minimumSharedWall)
                {
                    graph[first.Id].Add(second.Id);
                    graph[second.Id].Add(first.Id);
                }
            }
        }

        var requiredChecks = new List<object>();
        var unmet = new List<object>();
        foreach (Space space in spaces)
        {
            foreach (string target in space.RequiredAdjacency)
            {
                double shared = solution.TryGetValue(space.Id, out Rectangle a) &&
                    solution.TryGetValue(target, out Rectangle b) ? SharedWall(a, b) : 0;
                bool satisfied = shared + Epsilon >= minimumSharedWall;
                requiredChecks.Add(new
                {
                    space_id = space.Id,
                    required_space_id = target,
                    shared_wall_mm = Round(shared),
                    required_shared_wall_mm = minimumSharedWall,
                    satisfied
                });
                if (!satisfied)
                    unmet.Add(new { space_id = space.Id, required_space_id = target, reason = "required_shared_boundary_not_found" });
            }
        }

        var reachable = new HashSet<string>(StringComparer.Ordinal);
        if (entrySpaceId is not null && graph.ContainsKey(entrySpaceId))
        {
            var pending = new Stack<string>();
            pending.Push(entrySpaceId);
            while (pending.Count > 0)
            {
                string current = pending.Pop();
                if (!reachable.Add(current)) continue;
                foreach (string next in graph[current]) pending.Push(next);
            }
        }
        string[] unreachable = entrySpaceId is null
            ? Array.Empty<string>()
            : graph.Keys.Where(id => !reachable.Contains(id)).OrderBy(id => id, StringComparer.Ordinal).ToArray();

        var placements = solution.OrderBy(pair => pair.Key, StringComparer.Ordinal).Select(pair =>
        {
            Space space = byId[pair.Key];
            Rectangle rect = pair.Value;
            return new
            {
                id = space.Id,
                name = space.Name,
                profile_id = space.ProfileId,
                target_area_m2 = space.AreaM2,
                minimum_clear_width_mm = space.MinimumWidthMm,
                minimum_clear_depth_mm = space.MinimumDepthMm,
                placement_area_m2 = Round(rect.AreaM2),
                x_mm = Round(rect.X),
                y_mm = Round(rect.Y),
                width_mm = Round(rect.Width),
                depth_mm = Round(rect.Depth),
                actual_aspect_ratio = Round(rect.Width / rect.Depth),
                geometry = new
                {
                    kind = "linear",
                    points = new[]
                    {
                        new[] { Round(rect.X), Round(rect.Y) },
                        new[] { Round(rect.Right), Round(rect.Y) },
                        new[] { Round(rect.Right), Round(rect.Top) },
                        new[] { Round(rect.X), Round(rect.Top) }
                    }
                },
                geometry_role = "rectangular_room_region_inside_polygonal_floor_plate",
                furniture_and_fixture_geometry_created = false,
                wall_and_opening_geometry_created = false
            };
        }).ToArray();

        double placedArea = solution.Values.Sum(item => item.AreaM2);
        bool entryTouches = entrySpaceId is not null &&
            solution.TryGetValue(entrySpaceId, out Rectangle entryRect) &&
            TouchesOuterBoundary(entryRect, outer);
        bool sharedBoundaryGraphConnected = entrySpaceId is not null && unreachable.Length == 0;
        string status = solved && unmet.Count == 0 &&
            (entrySpaceId is null || sharedBoundaryGraphConnected)
            ? "CANDIDATE_LAYOUT_READY_FOR_REVIEW"
            : "CANDIDATE_LAYOUT_REQUIRES_REVIEW";

        return new
        {
            schema_version = "nextai.orthogonal-polygonal-space-plan-result.v1",
            status,
            project_id = projectId,
            building_id = buildingId,
            level_id = levelId,
            building_use = buildingUse,
            units = "mm",
            floor_plate = new
            {
                geometry_kind = "orthogonal_polygon_with_optional_holes",
                outer_boundary_mm = outer.Points.Select(point => new[] { Round(point.X), Round(point.Y) }).ToArray(),
                holes = holes.Select(hole => hole.Points.Select(point => new[] { Round(point.X), Round(point.Y) }).ToArray()).ToArray(),
                gross_area_m2 = Round(outer.Area),
                hole_area_m2 = Round(holes.Sum(item => item.Area)),
                usable_area_m2 = Round(usableArea)
            },
            area_budget = new
            {
                target_room_area_m2 = Round(totalRoomArea),
                placed_room_area_m2 = Round(placedArea),
                unallocated_usable_area_m2 = Round(usableArea - placedArea),
                room_area_fraction = Math.Round(placedArea / usableArea, 6, MidpointRounding.AwayFromZero)
            },
            placements,
            placed_room_count = placements.Length,
            requested_room_count = spaces.Count,
            solver_access_policy = new
            {
                minimum_shared_wall_mm = minimumSharedWall,
                minimum_shared_wall_source = request.TryGetProperty("minimum_shared_wall_mm", out _)
                    ? "user_or_project_override" : "catalogue_legacy_draft_policy_unconfirmed",
                value_status = Text(policyRoot, "value_status"),
                statutory = false,
                requires_project_confirmation = true,
                rooms_require_profile_dimensions_or_explicit_project_minimum = true
            },
            search = new
            {
                nodes_examined = searchNodes,
                maximum_nodes = requestedBudget,
                budget_exhausted = budgetExhausted,
                search_complete = solved
            },
            requested_adjacency_checks = requiredChecks,
            unmet_required_adjacencies = unmet,
            adjacency_graph = adjacency,
            adjacency_graph_connectivity = new
            {
                status = entrySpaceId is null ? "ENTRY_SPACE_NOT_PROVIDED" :
                    unreachable.Length == 0 ? "CONNECTED_BY_SHARED_BOUNDARIES_ONLY" : "DISCONNECTED_OR_INCOMPLETE",
                entry_space_id = entrySpaceId,
                entry_touches_outer_boundary = entryTouches,
                reachable_space_ids = reachable.OrderBy(id => id, StringComparer.Ordinal).ToArray(),
                unreachable_space_ids = unreachable,
                shared_boundary_topology = entrySpaceId is null ? "NOT_ASSESSED_ENTRY_SPACE_NOT_PROVIDED" :
                    sharedBoundaryGraphConnected ? "CONNECTED" : "DISCONNECTED",
                walkable_access_status = "NOT_ASSESSED_DOORS_AND_OPENINGS_NOT_MODELED",
                doors_and_openings_verified = false
            },
            planning_assumptions = new[]
            {
                "Room target areas are explicit project/user values; this solver does not silently adopt draft profile defaults.",
                "The floor plate is a simple orthogonal polygon with optional orthogonal internal holes.",
                "Room regions are axis-aligned rectangles in the supplied coordinate frame.",
                "Shared-boundary adjacency is not proof of a doorway, a usable circulation route or accessibility.",
                "Unallocated area remains unassigned; the planner does not invent corridors, shafts, wall allowances or furniture."
            },
            capability_limits = new[]
            {
                "Sloped or curved floor-plate boundaries are not supported by this planner.",
                "Non-rectangular room regions, rotated room grids and furniture-aware packing are not generated.",
                "Doors, windows, wall assemblies, stair geometry, vertical circulation, daylight, ventilation, fire safety and code compliance are not assessed.",
                "A successful candidate is a review preview only; it is not written to the canonical project or approved for construction."
            },
            code_compliance_status = "NOT_ASSESSED",
            accessibility_status = "NOT_ASSESSED",
            fire_life_safety_status = "NOT_ASSESSED",
            environmental_performance_status = "NOT_ASSESSED",
            native_execution_status = "NOT_EXECUTED",
            mutation_permitted = false,
            requires_user_review = true
        };
    }

    private static List<Space> ReadSpaces(JsonElement array, double? projectMinimumRoomEdge)
    {
        using JsonDocument catalogueDocument = JsonDocument.Parse(JsonSerializer.Serialize(
            ArchitecturalSpaceProgramCatalog.GetCatalogue()));
        JsonElement profileRoot = catalogueDocument.RootElement.GetProperty("catalogue");
        var profiles = new Dictionary<string, JsonElement>(StringComparer.Ordinal);
        var aliases = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (JsonElement profile in profileRoot.GetProperty("profiles").EnumerateArray())
        {
            string id = RequiredText(profile, "profile_id");
            profiles[id] = profile.Clone();
            aliases[id] = id;
            if (profile.TryGetProperty("aliases", out JsonElement profileAliases))
                foreach (JsonElement alias in profileAliases.EnumerateArray())
                {
                    string key = alias.GetString() ?? string.Empty;
                    if (key.Length > 0 && !aliases.ContainsKey(key)) aliases[key] = id;
                }
        }

        var spaces = new List<Space>();
        var ids = new HashSet<string>(StringComparer.Ordinal);
        foreach (JsonElement room in array.EnumerateArray())
        {
            string id = RequiredText(room, "id");
            string name = RequiredText(room, "name");
            Require(ids.Add(id), "Duplicate room ID: " + id);
            string? requestedProfile = OptionalText(room, "profile_id") ?? OptionalText(room, "room_type");
            string? profileId = null;
            JsonElement profile = default;
            if (requestedProfile is not null)
            {
                Require(aliases.TryGetValue(requestedProfile, out profileId),
                    id + " references an unknown room profile '" + requestedProfile + "'. Use a registered profile ID or omit it for a custom room.");
                profile = profiles[profileId!];
            }

            double area = RequiredPositive(room, "target_area_m2");
            double aspect = OptionalPositive(room, "preferred_aspect_ratio") ??
                (profile.ValueKind == JsonValueKind.Object
                    ? RequiredPositive(profile, "preferred_aspect_ratio")
                    : throw new InvalidDataException(id + " is a custom room and must declare preferred_aspect_ratio."));
            JsonElement profileMinimums = profile.ValueKind == JsonValueKind.Object &&
                profile.TryGetProperty("solver_minimum_clear_dimensions_mm", out JsonElement declaredMinimums) &&
                declaredMinimums.ValueKind == JsonValueKind.Object
                    ? declaredMinimums : default;
            double? profileMinimumWidth = profileMinimums.ValueKind == JsonValueKind.Object
                ? RequiredPositive(profileMinimums, "width") : null;
            double? profileMinimumDepth = profileMinimums.ValueKind == JsonValueKind.Object
                ? RequiredPositive(profileMinimums, "depth") : null;
            double minWidth = OptionalPositive(room, "minimum_width_mm") ??
                projectMinimumRoomEdge ?? profileMinimumWidth ??
                throw new InvalidDataException(id + " is custom/unprofiled and must declare minimum_width_mm or use request minimum_room_edge_mm.");
            double minDepth = OptionalPositive(room, "minimum_depth_mm") ??
                projectMinimumRoomEdge ?? profileMinimumDepth ??
                throw new InvalidDataException(id + " is custom/unprofiled and must declare minimum_depth_mm or use request minimum_room_edge_mm.");

            string[] required = ReadStringArray(room, "must_be_adjacent_to");
            string[] separateIds = ReadStringArray(room, "separate_from_space_ids");
            string[] separateProfiles = profile.ValueKind == JsonValueKind.Object &&
                profile.TryGetProperty("relationships", out JsonElement relationships) &&
                relationships.TryGetProperty("separate_from", out JsonElement separated) &&
                separated.ValueKind == JsonValueKind.Array
                    ? separated.EnumerateArray().Select(item => item.GetString() ?? string.Empty).Where(item => item.Length > 0).ToArray()
                    : Array.Empty<string>();

            string? ensuiteFor = OptionalText(room, "ensuite_for_room_id");
            if (profile.ValueKind == JsonValueKind.Object &&
                profile.TryGetProperty("relationships", out JsonElement profileRelationships) &&
                profileRelationships.TryGetProperty("must", out JsonElement must) &&
                must.ValueKind == JsonValueKind.Array &&
                must.EnumerateArray().Any(item => string.Equals(item.GetString(), "served_bedroom", StringComparison.Ordinal)))
            {
                Require(!string.IsNullOrWhiteSpace(ensuiteFor),
                    id + " uses a profile that requires a served-bedroom relationship; supply ensuite_for_room_id.");
                required = required.Append(ensuiteFor!).Distinct(StringComparer.Ordinal).ToArray();
            }

            spaces.Add(new Space(id, name, profileId, area, aspect, minWidth, minDepth,
                required, separateIds, separateProfiles, ensuiteFor));
        }

        var byId = spaces.ToDictionary(item => item.Id, item => item, StringComparer.Ordinal);
        foreach (Space room in spaces.Where(item => item.EnsuiteForRoomId is not null))
        {
            Require(byId.TryGetValue(room.EnsuiteForRoomId!, out Space? served),
                room.Id + " references missing served bedroom '" + room.EnsuiteForRoomId + "'.");
            if (!profileRoot.TryGetProperty("relationship_roles", out JsonElement roleRoot) ||
                !roleRoot.TryGetProperty("served_bedroom", out JsonElement role))
                throw new InvalidDataException(
                    "The room-profile catalogue is missing its served_bedroom relationship role.");
            bool allowed = role.GetProperty("allowed_target_profile_ids").EnumerateArray()
                .Any(item => string.Equals(item.GetString(), served!.ProfileId, StringComparison.Ordinal));
            Require(allowed, room.Id + " must reference a compatible bedroom profile through ensuite_for_room_id.");
        }
        return spaces;
    }

    private static IEnumerable<Rectangle> CandidateRectangles(
        Space space, Ring outer, IReadOnlyList<Ring> holes,
        IReadOnlyDictionary<string, Rectangle> placed,
        double minX, double maxX, double minY, double maxY,
        string? entrySpaceId)
    {
        double areaMm2 = space.AreaM2 * 1_000_000.0;
        double baseWidth = Math.Sqrt(areaMm2 * space.AspectRatio);
        double baseDepth = areaMm2 / baseWidth;
        var orientations = new List<(double Width, double Depth)>();
        if (baseWidth >= space.MinimumWidthMm - Epsilon && baseDepth >= space.MinimumDepthMm - Epsilon)
            orientations.Add((baseWidth, baseDepth));
        if (Math.Abs(baseWidth - baseDepth) > Epsilon &&
            baseDepth >= space.MinimumWidthMm - Epsilon && baseWidth >= space.MinimumDepthMm - Epsilon)
            orientations.Add((baseDepth, baseWidth));

        var seen = new HashSet<string>(StringComparer.Ordinal);
        var candidates = new List<(Rectangle Rect, double Score)>();
        foreach ((double width, double depth) in orientations)
        {
            if (width > maxX - minX + Epsilon || depth > maxY - minY + Epsilon) continue;
            var xs = new SortedSet<double> { minX, maxX - width };
            var ys = new SortedSet<double> { minY, maxY - depth };
            foreach (Point2 point in outer.Points)
            {
                xs.Add(point.X);
                xs.Add(point.X - width);
                ys.Add(point.Y);
                ys.Add(point.Y - depth);
            }
            foreach (Ring hole in holes)
                foreach (Point2 point in hole.Points)
                {
                    xs.Add(point.X);
                    xs.Add(point.X - width);
                    ys.Add(point.Y);
                    ys.Add(point.Y - depth);
                }
            foreach (Rectangle other in placed.Values)
            {
                xs.Add(other.X); xs.Add(other.Right); xs.Add(other.X - width); xs.Add(other.Right - width);
                ys.Add(other.Y); ys.Add(other.Top); ys.Add(other.Y - depth); ys.Add(other.Top - depth);
            }

            foreach (double y in ys)
            foreach (double x in xs)
            {
                if (x < minX - Epsilon || y < minY - Epsilon ||
                    x + width > maxX + Epsilon || y + depth > maxY + Epsilon)
                    continue;
                var rect = new Rectangle(x, y, width, depth);
                if (!FitsInside(rect, outer, holes) ||
                    placed.Values.Any(existing => Overlaps(rect, existing)))
                    continue;
                string key = string.Join("|",
                    x.ToString("R", CultureInfo.InvariantCulture),
                    y.ToString("R", CultureInfo.InvariantCulture),
                    width.ToString("R", CultureInfo.InvariantCulture),
                    depth.ToString("R", CultureInfo.InvariantCulture));
                if (!seen.Add(key)) continue;

                bool touchesBoundary = TouchesOuterBoundary(rect, outer);
                // Prefer an exterior edge for the designated entry, then layouts
                // with the greatest shared boundary to already placed rooms.
                double shared = placed.Values.Sum(other => SharedWall(rect, other));
                double score = (space.Id == entrySpaceId && touchesBoundary ? 1_000_000 : 0) +
                    shared * 10.0 - y * 0.001 - x * 0.000001;
                candidates.Add((rect, score));
                if (candidates.Count >= MaximumCandidatesPerRoom) break;
            }
            if (candidates.Count >= MaximumCandidatesPerRoom) break;
        }

        return candidates.OrderByDescending(item => item.Score)
            .ThenBy(item => item.Rect.Y)
            .ThenBy(item => item.Rect.X)
            .Select(item => item.Rect);
    }

    private static bool RespectsPlacedRelationships(
        Space space, Rectangle candidate, IReadOnlyDictionary<string, Rectangle> placed,
        IReadOnlyDictionary<string, Space> byId, double minimumSharedWall)
    {
        foreach (string targetId in space.RequiredAdjacency)
            if (placed.TryGetValue(targetId, out Rectangle target) &&
                SharedWall(candidate, target) + Epsilon < minimumSharedWall)
                return false;
        foreach (string targetId in space.SeparateFromIds)
            if (placed.TryGetValue(targetId, out Rectangle target) &&
                SharedWall(candidate, target) > Epsilon)
                return false;
        foreach (string profileId in space.SeparateFromProfiles)
            foreach (Space other in byId.Values.Where(item => item.ProfileId == profileId))
                if (placed.TryGetValue(other.Id, out Rectangle target) &&
                    other.Id != space.Id && SharedWall(candidate, target) > Epsilon)
                    return false;
        foreach (Space other in byId.Values.Where(item => item.SeparateFromIds.Contains(space.Id, StringComparer.Ordinal)))
            if (placed.TryGetValue(other.Id, out Rectangle target) &&
                SharedWall(candidate, target) > Epsilon)
                return false;
        return true;
    }

    private static bool PlacedRelationshipsRemainPossible(
        IReadOnlyDictionary<string, Rectangle> placed,
        IReadOnlyDictionary<string, Space> byId,
        double minimumSharedWall)
    {
        foreach (Space space in byId.Values)
        {
            if (!placed.TryGetValue(space.Id, out Rectangle a)) continue;
            foreach (string targetId in space.RequiredAdjacency)
            {
                if (placed.TryGetValue(targetId, out Rectangle b) &&
                    SharedWall(a, b) + Epsilon < minimumSharedWall)
                    return false;
            }
            foreach (string targetId in space.SeparateFromIds)
                if (placed.TryGetValue(targetId, out Rectangle b) && SharedWall(a, b) > Epsilon)
                    return false;
            foreach (string profileId in space.SeparateFromProfiles)
                foreach (Space other in byId.Values.Where(item => item.ProfileId == profileId && item.Id != space.Id))
                    if (placed.TryGetValue(other.Id, out Rectangle b) && SharedWall(a, b) > Epsilon)
                        return false;
        }
        return true;
    }

    private static bool FitsInside(Rectangle rect, Ring outer, IReadOnlyList<Ring> holes)
    {
        Point2[] corners =
        {
            new(rect.X, rect.Y), new(rect.Right, rect.Y),
            new(rect.Right, rect.Top), new(rect.X, rect.Top),
            new((rect.X + rect.Right) / 2, (rect.Y + rect.Top) / 2)
        };
        if (corners.Any(point => PointLocation(point, outer.Points) < 0)) return false;
        if (BoundaryCrossesRectangleInterior(outer, rect)) return false;
        foreach (Ring hole in holes)
        {
            if (corners.Any(point => PointLocation(point, hole.Points) >= 0)) return false;
            if (hole.Points.Any(point => InRectangle(point, rect))) return false;
            if (BoundaryCrossesRectangleInterior(hole, rect)) return false;
        }
        return true;
    }

    private static bool BoundaryCrossesRectangleInterior(Ring ring, Rectangle rect)
    {
        for (int i = 0; i < ring.Points.Count; i++)
        {
            Point2 a = ring.Points[i], b = ring.Points[(i + 1) % ring.Points.Count];
            if (Math.Abs(a.X - b.X) <= Epsilon)
            {
                if (a.X > rect.X + Epsilon && a.X < rect.Right - Epsilon &&
                    Math.Max(Math.Min(a.Y, b.Y), rect.Y) < Math.Min(Math.Max(a.Y, b.Y), rect.Top) - Epsilon)
                    return true;
            }
            else
            {
                if (a.Y > rect.Y + Epsilon && a.Y < rect.Top - Epsilon &&
                    Math.Max(Math.Min(a.X, b.X), rect.X) < Math.Min(Math.Max(a.X, b.X), rect.Right) - Epsilon)
                    return true;
            }
        }
        return false;
    }

    private static bool InRectangle(Point2 point, Rectangle rect) =>
        point.X >= rect.X - Epsilon && point.X <= rect.Right + Epsilon &&
        point.Y >= rect.Y - Epsilon && point.Y <= rect.Top + Epsilon;

    private static bool Overlaps(Rectangle a, Rectangle b) =>
        Math.Min(a.Right, b.Right) - Math.Max(a.X, b.X) > Epsilon &&
        Math.Min(a.Top, b.Top) - Math.Max(a.Y, b.Y) > Epsilon;

    private static double SharedWall(Rectangle a, Rectangle b)
    {
        if (Math.Abs(a.Right - b.X) <= Epsilon || Math.Abs(b.Right - a.X) <= Epsilon)
            return Math.Max(0, Math.Min(a.Top, b.Top) - Math.Max(a.Y, b.Y));
        if (Math.Abs(a.Top - b.Y) <= Epsilon || Math.Abs(b.Top - a.Y) <= Epsilon)
            return Math.Max(0, Math.Min(a.Right, b.Right) - Math.Max(a.X, b.X));
        return 0;
    }

    private static bool TouchesOuterBoundary(Rectangle rect, Ring outer)
    {
        for (int i = 0; i < outer.Points.Count; i++)
        {
            Point2 a = outer.Points[i], b = outer.Points[(i + 1) % outer.Points.Count];
            if (Math.Abs(a.X - b.X) <= Epsilon &&
                (Math.Abs(rect.X - a.X) <= Epsilon || Math.Abs(rect.Right - a.X) <= Epsilon) &&
                Math.Min(rect.Top, Math.Max(a.Y, b.Y)) - Math.Max(rect.Y, Math.Min(a.Y, b.Y)) > Epsilon)
                return true;
            if (Math.Abs(a.Y - b.Y) <= Epsilon &&
                (Math.Abs(rect.Y - a.Y) <= Epsilon || Math.Abs(rect.Top - a.Y) <= Epsilon) &&
                Math.Min(rect.Right, Math.Max(a.X, b.X)) - Math.Max(rect.X, Math.Min(a.X, b.X)) > Epsilon)
                return true;
        }
        return false;
    }

    private static Ring ReadRing(JsonElement array, string label)
    {
        Require(array.ValueKind == JsonValueKind.Array &&
                array.GetArrayLength() is >= 4 and <= MaximumRingPoints,
            label + " must contain 4–2000 orthogonal boundary points.");
        var points = new List<Point2>();
        foreach (JsonElement item in array.EnumerateArray())
        {
            Require(item.ValueKind == JsonValueKind.Array && item.GetArrayLength() == 2,
                label + " points must be [x_mm, y_mm] pairs.");
            var iterator = item.EnumerateArray();
            iterator.MoveNext(); double x = ReadFinite(iterator.Current, label + ".x_mm");
            iterator.MoveNext(); double y = ReadFinite(iterator.Current, label + ".y_mm");
            points.Add(new Point2(x, y));
        }
        if (DistanceSquared(points[0], points[^1]) <= Epsilon * Epsilon)
            points.RemoveAt(points.Count - 1);
        Require(points.Count >= 4, label + " must contain at least four distinct orthogonal corners.");
        for (int i = 0; i < points.Count; i++)
        {
            Point2 a = points[i], b = points[(i + 1) % points.Count];
            Require(DistanceSquared(a, b) > Epsilon * Epsilon, label + " contains a zero-length edge.");
            Require(Math.Abs(a.X - b.X) <= Epsilon || Math.Abs(a.Y - b.Y) <= Epsilon,
                label + " contains a sloped edge. This planner currently supports orthogonal polygons only.");
        }
        for (int i = 0; i < points.Count; i++)
        for (int j = i + 1; j < points.Count; j++)
        {
            if (j == i + 1 || (i == 0 && j == points.Count - 1)) continue;
            Require(!SegmentsIntersect(points[i], points[(i + 1) % points.Count],
                points[j], points[(j + 1) % points.Count]),
                label + " self-intersects or touches itself at non-adjacent edges.");
        }
        // Coordinates are millimetres; all public floor-plate area fields are square metres.
        double area = Math.Abs(SignedArea(points)) / 1_000_000.0;
        Require(area > Epsilon, label + " must enclose a positive area.");
        return new Ring(points, area);
    }

    private static void ValidatePolygonSet(Ring outer, IReadOnlyList<Ring> holes)
    {
        foreach (Ring hole in holes)
        {
            Require(hole.Area < outer.Area, "An internal floor-plate hole cannot be as large as the outer boundary.");
            Require(hole.Points.All(point => PointLocation(point, outer.Points) == 1),
                "Every hole vertex must be strictly inside the outer floor-plate boundary.");
            for (int i = 0; i < hole.Points.Count; i++)
            {
                Point2 a = hole.Points[i], b = hole.Points[(i + 1) % hole.Points.Count];
                Point2 midpoint = new((a.X + b.X) / 2.0, (a.Y + b.Y) / 2.0);
                Require(PointLocation(midpoint, outer.Points) == 1,
                    "Every internal-hole edge must remain strictly inside the outer floor-plate boundary.");
            }
            Require(!RingsIntersect(outer, hole), "A floor-plate hole intersects the outer boundary.");
        }
        for (int i = 0; i < holes.Count; i++)
        for (int j = i + 1; j < holes.Count; j++)
        {
            Require(!RingsIntersect(holes[i], holes[j]) &&
                    PointLocation(holes[i].Points[0], holes[j].Points) < 0 &&
                    PointLocation(holes[j].Points[0], holes[i].Points) < 0,
                "Floor-plate holes must be separate and must not overlap or contain one another.");
        }
    }

    private static bool RingsIntersect(Ring a, Ring b)
    {
        for (int i = 0; i < a.Points.Count; i++)
        for (int j = 0; j < b.Points.Count; j++)
            if (SegmentsIntersect(a.Points[i], a.Points[(i + 1) % a.Points.Count],
                b.Points[j], b.Points[(j + 1) % b.Points.Count]))
                return true;
        return false;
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

    private static bool OnSegment(Point2 p, Point2 a, Point2 b)
    {
        double cross = (p.X - a.X) * (b.Y - a.Y) - (p.Y - a.Y) * (b.X - a.X);
        if (Math.Abs(cross) > Epsilon * Math.Max(1, Math.Sqrt(DistanceSquared(a, b)))) return false;
        return p.X >= Math.Min(a.X, b.X) - Epsilon && p.X <= Math.Max(a.X, b.X) + Epsilon &&
            p.Y >= Math.Min(a.Y, b.Y) - Epsilon && p.Y <= Math.Max(a.Y, b.Y) + Epsilon;
    }

    private static bool SegmentsIntersect(Point2 a, Point2 b, Point2 c, Point2 d)
    {
        int abC = Orientation(a, b, c), abD = Orientation(a, b, d);
        int cdA = Orientation(c, d, a), cdB = Orientation(c, d, b);
        if (abC != abD && cdA != cdB) return true;
        return (abC == 0 && OnSegment(c, a, b)) ||
            (abD == 0 && OnSegment(d, a, b)) ||
            (cdA == 0 && OnSegment(a, c, d)) ||
            (cdB == 0 && OnSegment(b, c, d));
    }

    private static int Orientation(Point2 a, Point2 b, Point2 c)
    {
        double cross = (b.X - a.X) * (c.Y - a.Y) - (b.Y - a.Y) * (c.X - a.X);
        double tolerance = Epsilon * Math.Max(1.0, Math.Sqrt(DistanceSquared(a, b)));
        if (Math.Abs(cross) <= tolerance) return 0;
        return cross > 0 ? 1 : -1;
    }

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

    private static double ReadFinite(JsonElement value, string label)
    {
        Require(value.ValueKind == JsonValueKind.Number && value.TryGetDouble(out double result) &&
            double.IsFinite(result), label + " must be a finite number.");
        return value.GetDouble();
    }

    private static double RequiredPositive(JsonElement value, string key)
    {
        double number = ReadFinite(value.GetProperty(key), key);
        Require(number > 0, key + " must be positive.");
        return number;
    }

    private static double? OptionalPositive(JsonElement value, string key)
    {
        if (!value.TryGetProperty(key, out JsonElement item) || item.ValueKind == JsonValueKind.Null)
            return null;
        double number = ReadFinite(item, key);
        Require(number > 0, key + " must be positive when supplied.");
        return number;
    }

    private static int? OptionalInt(JsonElement value, string key)
    {
        if (!value.TryGetProperty(key, out JsonElement item) || item.ValueKind == JsonValueKind.Null)
            return null;
        Require(item.ValueKind == JsonValueKind.Number && item.TryGetInt32(out int result),
            key + " must be an integer when supplied.");
        return item.GetInt32();
    }

    private static string[] ReadStringArray(JsonElement value, string key)
    {
        if (!value.TryGetProperty(key, out JsonElement item) || item.ValueKind == JsonValueKind.Null)
            return Array.Empty<string>();
        Require(item.ValueKind == JsonValueKind.Array, key + " must be an array of space IDs.");
        string[] values = item.EnumerateArray().Select(value =>
        {
            Require(value.ValueKind == JsonValueKind.String && !string.IsNullOrWhiteSpace(value.GetString()),
                key + " contains a blank or invalid space ID.");
            return value.GetString()!;
        }).Distinct(StringComparer.Ordinal).ToArray();
        return values;
    }

    private static JsonElement RequiredObject(JsonElement value, string key)
    {
        Require(value.ValueKind == JsonValueKind.Object &&
            value.TryGetProperty(key, out JsonElement item) && item.ValueKind == JsonValueKind.Object,
            key + " must be an object.");
        return value.GetProperty(key);
    }

    private static JsonElement RequiredArray(JsonElement value, string key)
    {
        Require(value.ValueKind == JsonValueKind.Object &&
            value.TryGetProperty(key, out JsonElement item) && item.ValueKind == JsonValueKind.Array,
            key + " must be an array.");
        return value.GetProperty(key);
    }

    private static JsonElement OptionalArray(JsonElement value, string key)
    {
        if (value.ValueKind != JsonValueKind.Object || !value.TryGetProperty(key, out JsonElement item) ||
            item.ValueKind == JsonValueKind.Null)
            return default;
        Require(item.ValueKind == JsonValueKind.Array, key + " must be an array when supplied.");
        return item;
    }

    private static string RequiredText(JsonElement value, string key) =>
        OptionalText(value, key) is string result && !string.IsNullOrWhiteSpace(result)
            ? result
            : throw new InvalidDataException(key + " is required.");

    private static string? OptionalText(JsonElement value, string key)
    {
        if (value.ValueKind != JsonValueKind.Object ||
            !value.TryGetProperty(key, out JsonElement item) ||
            item.ValueKind == JsonValueKind.Null)
            return null;
        Require(item.ValueKind == JsonValueKind.String, key + " must be a string or null.");
        return item.GetString();
    }

    private static string Text(JsonElement value, string key) => OptionalText(value, key) ?? string.Empty;

    private static double Round(double value) => Math.Round(value, 3, MidpointRounding.AwayFromZero);

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidDataException(message);
    }
}
