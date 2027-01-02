using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.IO;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Runtime, host-independent validation for architectural building-model v2.
/// It validates geometry and semantic relationships only. It does not prove
/// statutory compliance, architectural quality, structural adequacy or host
/// compilation. Every result keeps native mutation disabled.
/// </summary>
internal static class ArchitecturalBuildingModelV2Validator
{
    private const string SchemaVersion = "nextai.architectural-building-model.v2";
    private const double Eps = 1e-8;
    private const int MaxCurveSegments = 10000;
    private const int MaxFlattenedPoints = 20000;
    private const int MaxObjectsPerCollection = 100000;

    private readonly record struct P2(double X, double Y)
    {
        public static P2 operator +(P2 a, P2 b) => new(a.X + b.X, a.Y + b.Y);
        public static P2 operator -(P2 a, P2 b) => new(a.X - b.X, a.Y - b.Y);
        public static P2 operator *(P2 a, double s) => new(a.X * s, a.Y * s);
    }

    private sealed record PolygonComponent(List<P2> Outer, List<List<P2>> Holes, double Area);
    private sealed record GridGeometry(string Id, string Kind, List<JsonElement> Axes);
    private sealed record WallGeometry(string Id, double Height, double Length, List<P2> Path, HashSet<string> HostSpaces);
    private sealed record LevelGeometry(string Id, double Elevation, List<PolygonComponent> Plate, Dictionary<string, PolygonComponent[]> Spaces, Dictionary<string, WallGeometry> Walls);
    private sealed record Frame(string Id, string? Parent, double[]? Matrix);

    private sealed class ValidationContext
    {
        public double Tolerance { get; init; }
        public string SiteId { get; set; } = "";
        public string SiteFrameId { get; set; } = "";
        public Dictionary<string, Frame> Frames { get; } = new(StringComparer.Ordinal);
        public HashSet<string> ObjectIds { get; } = new(StringComparer.Ordinal);
        public List<string> Warnings { get; } = new();
        public List<string> UnresolvedRequirements { get; } = new();
        public List<object> SpaceAreaReports { get; } = new();
        public List<object> LevelAccessReports { get; } = new();
        public int PolygonCount { get; set;}
        public int SpaceCount { get; set; }
        public int FurnitureFixtureCount { get; set; }
        public int RemovedFurnitureFixtureCount { get; set; }
        public int WallCount { get; set; }
        public int OpeningCount { get; set; }
        public int VoidCount { get; set; }
        public int GridCount { get; set; }
    }

    public static object Validate(string rawJson)
    {
        var errors = new List<string>();
        try
        {
            using JsonDocument document = JsonDocument.Parse(rawJson);
            JsonElement root = document.RootElement;
            var context = ValidateRoot(root);
            var summary = BuildSummary(root, context);
            return new
            {
                schema_version = SchemaVersion,
                validation_status = "PASS_GEOMETRY_AND_SEMANTIC_CONTRACT",
                validation_scope = "runtime_geometry_and_semantic_relationships",
                project_id = summary.ProjectId,
                site_id = summary.SiteId,
                building_count = summary.BuildingCount,
                level_count = summary.LevelCount,
                space_count = context.SpaceCount,
                furniture_fixture_count = context.FurnitureFixtureCount,
                removed_furniture_fixture_count = context.RemovedFurnitureFixtureCount,
                wall_count = context.WallCount,
                opening_count = context.OpeningCount,
                void_count = context.VoidCount,
                grid_count = context.GridCount,
                polygon_component_count = context.PolygonCount,
                geometry_tolerance_mm = context.Tolerance,
                space_areas_m2 = context.SpaceAreaReports,
                level_access_connectivity = context.LevelAccessReports,
                unresolved_requirements = context.UnresolvedRequirements,
                architectural_review_status = context.UnresolvedRequirements.Count > 0
                    ? "REQUIRES_FURTHER_REVIEW"
                    : "GEOMETRY_REVIEW_ONLY",
                warnings = context.Warnings,
                code_compliance_status = "NOT_ASSESSED",
                planning_permission_status = "NOT_ASSESSED",
                accessibility_status = "NOT_ASSESSED",
                fire_life_safety_status = "NOT_ASSESSED",
                environmental_performance_status = "NOT_ASSESSED",
                structural_adequacy_status = "NOT_IN_SCOPE",
                native_execution_status = "NOT_EXECUTED",
                mutation_permitted = false,
                professional_approval = "NOT_PROVIDED",
                acceptance_note = "A geometry/semantic PASS is not architectural quality approval, code compliance, professional certification or proof of native CAD/BIM execution."
            };
        }
        catch (Exception ex) when (ex is InvalidDataException or InvalidOperationException or FormatException or ArgumentException or OverflowException or JsonException)
        {
            errors.Add(ex.Message);
            return new
            {
                schema_version = SchemaVersion,
                validation_status = "FAIL",
                validation_scope = "runtime_geometry_and_semantic_relationships",
                errors,
                code_compliance_status = "NOT_ASSESSED",
                native_execution_status = "NOT_EXECUTED",
                mutation_permitted = false
            };
        }
    }

    private static ValidationContext ValidateRoot(JsonElement root)
    {
        Require(root.ValueKind == JsonValueKind.Object, "The v2 model root must be an object.");
        Require(GetString(root, "schema_version") == SchemaVersion, $"schema_version must be {SchemaVersion}.");
        Require(GetString(root, "units") == "mm", "v2 coordinates must use millimetres.");
        Require(root.TryGetProperty("mutation_permitted", out JsonElement mutation) &&
                mutation.ValueKind == JsonValueKind.False,
            "Architectural design intent must set mutation_permitted=false.");
        JsonElement project = RequiredObject(root, "project");
        NonEmpty(project, "id", "project.id");
        NonEmpty(project, "name", "project.name");
        string jurisdictionStatus = GetString(project, "jurisdiction_status");
        Require(jurisdictionStatus is "confirmed" or "proposed" or "unknown",
            "project.jurisdiction_status must be confirmed, proposed or unknown.");
        double tolerance = Number(root, "geometry_tolerance_mm", positive: true);
        var context = new ValidationContext { Tolerance = tolerance };
        string? jurisdiction = OptionalString(project, "jurisdiction");
        string? authority = OptionalString(project, "authority");
        string? codeBasis = OptionalString(project, "code_basis_id");
        string? codeEdition = OptionalString(project, "code_edition");
        string amendmentsStatus = OptionalString(project, "code_amendments_status") ?? "unknown";
        Require(amendmentsStatus is "confirmed_none" or "listed" or "unknown" or "not_applicable",
            "project.code_amendments_status must be confirmed_none, listed, unknown or not_applicable when supplied.");
        bool amendmentIdsPresent = false;
        if (project.TryGetProperty("code_amendment_ids", out JsonElement amendmentIds))
        {
            Require(amendmentIds.ValueKind == JsonValueKind.Array,
                "project.code_amendment_ids must be an array when supplied.");
            amendmentIdsPresent = amendmentIds.GetArrayLength() > 0;
            foreach (JsonElement amendmentId in amendmentIds.EnumerateArray())
                Require(amendmentId.ValueKind == JsonValueKind.String &&
                        !string.IsNullOrWhiteSpace(amendmentId.GetString()),
                    "project.code_amendment_ids must contain non-empty exact amendment identifiers.");
        }
        if (amendmentsStatus == "listed")
            Require(amendmentIdsPresent,
                "project.code_amendments_status=listed requires one or more exact code_amendment_ids.");
        if (amendmentsStatus is "confirmed_none" or "not_applicable")
            Require(!amendmentIdsPresent,
                "project.code_amendment_ids must be empty when code amendments are confirmed absent or not applicable.");
        if (jurisdictionStatus != "confirmed" || string.IsNullOrWhiteSpace(jurisdiction))
            context.UnresolvedRequirements.Add("Project jurisdiction is not confirmed; code applicability cannot be assessed.");
        if (string.IsNullOrWhiteSpace(authority))
            context.UnresolvedRequirements.Add("Approving authority is not recorded.");
        if (string.IsNullOrWhiteSpace(codeBasis))
            context.UnresolvedRequirements.Add("Selected building-code/standard basis is not recorded.");
        if (string.IsNullOrWhiteSpace(codeEdition))
            context.UnresolvedRequirements.Add("Exact edition of the selected building-code/standard basis is not recorded.");
        if (amendmentsStatus is not ("confirmed_none" or "listed" or "not_applicable"))
            context.UnresolvedRequirements.Add("Jurisdictional amendment status is unknown; record the exact amendments or confirm that none apply.");
        if (context.UnresolvedRequirements.Count > 0)
            context.Warnings.Add("Geometry validation is independent of code compliance. Resolve the listed project-basis items before any regulatory review.");

        JsonElement site = RequiredObject(root, "site");
        context.SiteId = NonEmpty(site, "id", "site.id");
        AddId(context, context.SiteId, "site.id");
        context.SiteFrameId = NonEmpty(site, "coordinate_frame_id", "site.coordinate_frame_id");

        JsonElement frameArray = RequiredArray(root, "coordinate_frames");
        Require(frameArray.GetArrayLength() > 0, "coordinate_frames must contain a site frame.");
        foreach (JsonElement item in frameArray.EnumerateArray())
        {
            string id = NonEmpty(item, "id", "coordinate_frame.id");
            Require(!context.Frames.ContainsKey(id), $"Duplicate coordinate frame ID '{id}'.");
            double[]? matrix = null;
            string? parent = null;
            if (item.TryGetProperty("parent_frame_id", out JsonElement parentValue) &&
                parentValue.ValueKind == JsonValueKind.String)
            {
                parent = parentValue.GetString();
            }
            if (item.TryGetProperty("transform_to_parent", out JsonElement transform) &&
                transform.ValueKind == JsonValueKind.Array)
            {
                matrix = ReadNumbers(transform, 16, "coordinate_frame.transform_to_parent");
                ValidateRigidMatrix(matrix, $"coordinate_frame[{id}].transform_to_parent");
            }
            ValidateFrameAxes(item, id);
            context.Frames.Add(id, new Frame(id, parent, matrix));
        }

        Require(context.Frames.ContainsKey(context.SiteFrameId),
            "site.coordinate_frame_id must reference a declared frame.");
        Frame siteFrame = context.Frames[context.SiteFrameId];
        Require(siteFrame.Parent is null && siteFrame.Matrix is null,
            "The site coordinate frame must be the root frame and must not have a parent transform.");
        foreach (string frameId in context.Frames.Keys)
            _ = FrameChain(context, frameId);

        List<PolygonComponent> siteGeometry = GeometryToSite(
            RequiredObject(site, "boundary"), context, context.SiteFrameId, "site.boundary");

        JsonElement buildings = RequiredArray(root, "buildings");
        Require(buildings.GetArrayLength() > 0, "At least one building is required.");
        Require(buildings.GetArrayLength() <= 1000, "The building count exceeds the v2 runtime limit.");
        foreach (JsonElement building in buildings.EnumerateArray())
            ValidateBuilding(building, siteGeometry, context);

        ValidateUncertainty(root);
        return context;
    }

    private static void ValidateBuilding(
        JsonElement building,
        List<PolygonComponent> siteGeometry,
        ValidationContext context)
    {
        string buildingId = NonEmpty(building, "id", "building.id");
        AddId(context, buildingId, "building.id");
        NonEmpty(building, "name", "building.name");
        Require(GetString(building, "site_id") == context.SiteId,
            $"Building '{buildingId}' references an unknown site.");
        ValidateUsageZones(building, context, buildingId);
        ValidateSpaceUsageZoneReferences(building, context, buildingId);
        string buildingFrame = NonEmpty(building, "coordinate_frame_id", "building.coordinate_frame_id");
        List<PolygonComponent> footprint = GeometryToSite(
            RequiredObject(building, "footprint"), context, buildingFrame, $"building[{buildingId}].footprint");
        Require(ContainedBy(siteGeometry, footprint, context.Tolerance),
            $"Building '{buildingId}' footprint is outside the site boundary.");

        ValidateGrids(building, context, buildingId);
        JsonElement levels = RequiredArray(building, "levels");
        Require(levels.GetArrayLength() > 0, $"Building '{buildingId}' requires at least one level.");
        Require(levels.GetArrayLength() <= 1000, $"Building '{buildingId}' has too many levels.");

        var levelLookup = new Dictionary<string, JsonElement>(StringComparer.Ordinal);
        var levelStates = new Dictionary<string, LevelGeometry>(StringComparer.Ordinal);
        var previousElevations = new List<double>();

        foreach (JsonElement level in levels.EnumerateArray())
        {
            string levelId = NonEmpty(level, "id", "level.id");
            AddId(context, levelId, "level.id");
            Require(!levelLookup.ContainsKey(levelId), $"Building '{buildingId}' has duplicate level '{levelId}'.");
            double elevation = Number(level, "elevation_mm");
            if (previousElevations.Count > 0)
                Require(elevation > previousElevations[^1] + context.Tolerance,
                    $"Building '{buildingId}' levels must be strictly ordered by increasing elevation.");
            previousElevations.Add(elevation);
            levelLookup.Add(levelId, level);
            string frameId = NonEmpty(level, "coordinate_frame_id", "level.coordinate_frame_id");
            List<PolygonComponent> plate = GeometryToSite(
                RequiredObject(level, "floor_plate"), context, frameId, $"level[{levelId}].floor_plate");
            Require(ContainedBy(footprint, plate, context.Tolerance),
                $"Level '{levelId}' floor plate is outside the building footprint.");
            levelStates.Add(levelId, new LevelGeometry(levelId, elevation, plate,
                new Dictionary<string, PolygonComponent[]>(StringComparer.Ordinal),
                new Dictionary<string, WallGeometry>(StringComparer.Ordinal)));
        }

        // First pass creates all level semantics and wall IDs.
        foreach (JsonElement level in levels.EnumerateArray())
            ValidateLevel(level, levelStates[GetString(level, "id")], context);

        // Second pass validates cross-level route/void references after every level is known.
        var buildingVoidIds = new HashSet<string>(StringComparer.Ordinal);
        foreach (JsonElement level in levels.EnumerateArray())
        {
            foreach (JsonElement item in RequiredArray(level, "voids").EnumerateArray())
                buildingVoidIds.Add(GetString(item, "id"));
        }
        foreach (JsonElement level in levels.EnumerateArray())
        {
            string levelId = GetString(level, "id");
            foreach (JsonElement route in RequiredArray(level, "vertical_routes").EnumerateArray())
            {
                string routeId = NonEmpty(route, "id", "vertical_route.id");
                AddId(context, routeId, "vertical_route.id");
                string lowerId = NonEmpty(route, "lower_level_id", "vertical_route.lower_level_id");
                string upperId = NonEmpty(route, "upper_level_id", "vertical_route.upper_level_id");
                Require(levelLookup.ContainsKey(lowerId) && levelLookup.ContainsKey(upperId),
                    $"Vertical route '{routeId}' must reference two levels in its building.");
                Require(levelStates[lowerId].Elevation < levelStates[upperId].Elevation,
                    $"Vertical route '{routeId}' lower level must be below its upper level.");
                string? voidId = OptionalString(route, "stairwell_void_id");
                if (voidId is not null)
                    Require(buildingVoidIds.Contains(voidId),
                        $"Vertical route '{routeId}' references a void that is not present in its building.");
                string routeFrame = GetString(levelLookup[lowerId], "coordinate_frame_id");
                List<PolygonComponent> routeFootprint = GeometryToSite(
                    RequiredObject(route, "footprint"), context, routeFrame, $"vertical_route[{routeId}].footprint");
                Require(ContainedBy(levelStates[lowerId].Plate, routeFootprint, context.Tolerance),
                    $"Vertical route '{routeId}' footprint is outside its lower level.");
                Require(ContainedBy(levelStates[upperId].Plate, routeFootprint, context.Tolerance),
                    $"Vertical route '{routeId}' footprint is outside its upper level.");
                if (GetString(route, "kind") == "stair")
                {
                    ValidateOptionalComponentProfile(route, "component_profile_id", "stair", $"stair[{routeId}]");
                    if (route.TryGetProperty("riser_count", out JsonElement risers) && risers.ValueKind == JsonValueKind.Number)
                        Require(risers.GetInt32() > 0, $"Stair '{routeId}' riser_count must be positive.");
                    if (route.TryGetProperty("riser_height_mm", out JsonElement riserHeight) && riserHeight.ValueKind == JsonValueKind.Number)
                        _ = Number(route, "riser_height_mm", positive: true);
                    if (route.TryGetProperty("going_mm", out JsonElement going) && going.ValueKind == JsonValueKind.Number)
                        _ = Number(route, "going_mm", positive: true);
                    if (route.TryGetProperty("flight_count", out JsonElement flights) && flights.ValueKind == JsonValueKind.Number)
                        Require(flights.GetInt32() > 0, $"Stair '{routeId}' flight_count must be positive.");
                    if (route.TryGetProperty("clear_headroom_mm", out JsonElement headroom) && headroom.ValueKind == JsonValueKind.Number)
                        _ = Number(route, "clear_headroom_mm", positive: true);
                }
                _ = Number(route, "clear_width_mm", positive: true);
            }
        }

        // Register every semantic component identity before validating dependencies.
        // This allows roofs/facades/floor build-ups to refer to level objects and
        // to one another without depending on JSON declaration order.
        RegisterComponentInstanceIds(building, "roof_forms", context, buildingId);
        RegisterComponentInstanceIds(building, "facade_components", context, buildingId);
        foreach (JsonElement level in levels.EnumerateArray())
        {
            string levelId = GetString(level, "id");
            foreach (JsonElement space in RequiredArray(level, "spaces").EnumerateArray())
                RegisterComponentInstanceIds(space, "furniture_and_fixtures", context,
                    "space[" + GetString(space, "id") + "]");
            RegisterComponentInstanceIds(level, "floor_build_ups", context, levelId);
            RegisterComponentInstanceIds(level, "ceiling_systems", context, levelId);
            RegisterComponentInstanceIds(level, "facade_components", context, levelId);
            RegisterComponentInstanceIds(level, "component_instances", context, levelId);
        }

        ValidateComponentInstances(building, "roof_forms", "roof", buildingFrame, siteGeometry, context, buildingId);
        ValidateComponentInstances(building, "facade_components", "facade_system", buildingFrame, footprint, context, buildingId);
        foreach (JsonElement level in levels.EnumerateArray())
        {
            string levelId = GetString(level, "id");
            string levelFrame = GetString(level, "coordinate_frame_id");
            LevelGeometry state = levelStates[levelId];
            ValidateComponentInstances(level, "floor_build_ups", "floor_build_up", levelFrame, state.Plate, context, levelId);
            ValidateComponentInstances(level, "ceiling_systems", "ceiling_system", levelFrame, state.Plate, context, levelId);
            ValidateComponentInstances(level, "facade_components", "facade_system", levelFrame, state.Plate, context, levelId);
            ValidateComponentInstances(level, "component_instances", null, levelFrame, state.Plate, context, levelId);
            foreach (JsonElement space in RequiredArray(level, "spaces").EnumerateArray())
            {
                string spaceId = GetString(space, "id");
                ValidateSpaceFurnitureAndFixtures(space, levelFrame, state.Spaces[spaceId].ToList(),
                    context, buildingId, levelId);
            }
        }
    }

    private static void ValidateSpaceFurnitureAndFixtures(
        JsonElement space, string frameId, List<PolygonComponent> parentGeometry,
        ValidationContext context, string buildingId, string levelId)
    {
        if (!space.TryGetProperty("furniture_and_fixtures", out JsonElement components) ||
            components.ValueKind == JsonValueKind.Null)
            return;
        string spaceId = GetString(space, "id");
        Require(components.ValueKind == JsonValueKind.Array,
            $"Space '{spaceId}'.furniture_and_fixtures must be an array.");
        CheckArrayLimit(components, $"space[{spaceId}].furniture_and_fixtures");
        var placed = new List<(string Id, string ProfileId, string Type, List<PolygonComponent> Geometry, string Status)>();
        foreach (JsonElement component in components.EnumerateArray())
        {
            string id = NonEmpty(component, "id", $"space[{spaceId}].furniture_and_fixtures.id");
            Require(context.ObjectIds.Contains(id),
                $"Furniture/fixture '{id}' was not registered in the project object identity set.");
            string profileId = NonEmpty(component, "component_profile_id", $"furniture/fixture[{id}].component_profile_id");
            string componentType = GetString(component, "component_type");
            string actualType = ArchitecturalComponentProfileCatalog.GetComponentType(profileId);
            Require(componentType == actualType,
                $"Furniture/fixture '{id}' declares type '{componentType}' but profile '{profileId}' is '{actualType}'.");
            Require(componentType is "furniture" or "kitchen_fixture" or "sanitary_fixture" or "laundry_fixture",
                $"Space '{spaceId}' furniture_and_fixtures only accepts furniture and fixture component types; '{componentType}' is not valid.");

            string dimensionStatus = NonEmpty(component, "dimension_status", $"furniture/fixture[{id}].dimension_status");
            Require(dimensionStatus is "confirmed" or "measured" or "derived" or "proposed" or "assumed" or "unknown",
                $"Furniture/fixture '{id}' has an invalid dimension_status.");
            if (component.TryGetProperty("approval_status", out JsonElement approval) && approval.ValueKind != JsonValueKind.Null)
            {
                string value = approval.GetString() ?? string.Empty;
                Require(value is "draft" or "proposed" or "reviewed" or "approved" or "rejected",
                    $"Furniture/fixture '{id}' has an invalid approval_status.");
            }
            if (component.TryGetProperty("status", out JsonElement status) && status.ValueKind != JsonValueKind.Null)
            {
                string value = status.GetString() ?? string.Empty;
                Require(value is "present" or "proposed" or "removed" or "unknown",
                    $"Furniture/fixture '{id}' has an invalid status.");
            }
            string placementStatus = OptionalString(component, "status") ?? "present";
            if (component.TryGetProperty("parameters", out JsonElement parameters) && parameters.ValueKind != JsonValueKind.Null)
            {
                Require(parameters.ValueKind == JsonValueKind.Object,
                    $"Furniture/fixture '{id}'.parameters must be an object.");
                if (parameters.TryGetProperty("height_mm", out JsonElement height) && height.ValueKind != JsonValueKind.Null)
                    Require(Finite(height, $"furniture/fixture[{id}].parameters.height_mm") > 0,
                        $"Furniture/fixture '{id}' height_mm must be positive when supplied.");
                if (parameters.TryGetProperty("base_elevation_mm", out JsonElement baseElevation) && baseElevation.ValueKind != JsonValueKind.Null)
                    _ = Finite(baseElevation, $"furniture/fixture[{id}].parameters.base_elevation_mm");
                if (parameters.TryGetProperty("height_status", out JsonElement heightStatus) && heightStatus.ValueKind != JsonValueKind.Null)
                {
                    Require(heightStatus.ValueKind == JsonValueKind.String &&
                            heightStatus.GetString() is "confirmed" or "proposed" or "assumed" or "unknown",
                        $"Furniture/fixture '{id}' height_status must be confirmed, proposed, assumed or unknown.");
                    Require(parameters.TryGetProperty("height_mm", out JsonElement suppliedHeight) &&
                            suppliedHeight.ValueKind == JsonValueKind.Number,
                        $"Furniture/fixture '{id}' cannot declare height_status without height_mm.");
                }
            }

            List<PolygonComponent> geometry = GeometryToSite(
                RequiredObject(component, "geometry"), context, frameId,
                $"space[{spaceId}].furniture_and_fixtures[{id}].geometry");
            Require(ContainedBy(parentGeometry, geometry, context.Tolerance),
                $"Furniture/fixture '{id}' extends outside parent space '{spaceId}' on level '{levelId}'.");
            if (placementStatus != "removed")
            {
                foreach (var existing in placed.Where(item => item.Status != "removed"))
                {
                    if (Overlaps(existing.Geometry, geometry, context.Tolerance))
                        context.Warnings.Add(
                            $"Furniture/fixture footprints '{existing.Id}' ({existing.ProfileId}) and '{id}' ({profileId}) overlap in space '{spaceId}'. Review fit, clearances and intended built-in/overlapping assemblies.");
                }
            }
            foreach (string dependency in ReadStringArray(component, "depends_on"))
                Require(context.ObjectIds.Contains(dependency),
                    $"Furniture/fixture '{id}' depends on unknown/unconstructed object '{dependency}'.");
            string? host = OptionalString(component, "host_object_id");
            if (host is not null)
                Require(context.ObjectIds.Contains(host),
                    $"Furniture/fixture '{id}' references unknown host object '{host}'.");
            placed.Add((id, profileId, componentType, geometry, placementStatus));
            if (placementStatus == "removed") context.RemovedFurnitureFixtureCount++;
            else context.FurnitureFixtureCount++;
        }

        // Component-specific clearance checks are declared in the versioned
        // profile catalogue. These are draft design-review recommendations,
        // not statutory limits. Unknown/missing placement relationships remain
        // visible as warnings rather than being silently assumed satisfied.
        foreach (var component in placed)
        {
            if (component.Status == "removed") continue;
            JsonElement profile = ArchitecturalComponentProfileCatalog.GetProfileDefinition(component.ProfileId);
            if (!profile.TryGetProperty("clearance_rules", out JsonElement clearanceRules) ||
                clearanceRules.ValueKind == JsonValueKind.Null)
                continue;
            Require(clearanceRules.ValueKind == JsonValueKind.Array,
                $"Component profile '{component.ProfileId}'.clearance_rules must be an array.");
            foreach (JsonElement rule in clearanceRules.EnumerateArray())
            {
                string ruleId = NonEmpty(rule, "rule_id", $"component_profile[{component.ProfileId}].clearance_rule.rule_id");
                Require(GetString(rule, "relation") == "minimum_edge_to_edge",
                    $"Clearance rule '{ruleId}' uses an unsupported geometric relation.");
                Require(GetString(rule, "guidance_status") == "draft_non_statutory",
                    $"Clearance rule '{ruleId}' must explicitly remain draft non-statutory guidance.");
                _ = NonEmpty(rule, "basis_key", $"clearance_rule[{ruleId}].basis_key");
                Require(GetString(rule, "missing_target_policy") == "warning_review_required",
                    $"Clearance rule '{ruleId}' must keep missing targets visible for review.");
                double minimum = Number(rule, "minimum_clearance_mm", positive: true);
                JsonElement targetProfiles = RequiredArray(rule, "target_component_profile_ids");
                var allowedProfiles = targetProfiles.EnumerateArray()
                    .Select(item => item.ValueKind == JsonValueKind.String ? item.GetString() ?? string.Empty : string.Empty)
                    .Where(value => value.Length > 0).ToHashSet(StringComparer.Ordinal);
                Require(allowedProfiles.Count > 0 && allowedProfiles.Count == targetProfiles.GetArrayLength(),
                    $"Clearance rule '{ruleId}' must declare one or more exact target component profile IDs.");
                var targets = placed.Where(other => other.Status != "removed" && other.Id != component.Id &&
                    allowedProfiles.Contains(other.ProfileId)).ToArray();
                if (targets.Length == 0)
                {
                    context.Warnings.Add(
                        $"Furniture/fixture '{component.Id}' ({component.ProfileId}) has clearance rule '{ruleId}' but no target component from the declared profile set is present in room '{spaceId}'. The relationship remains unverified.");
                    continue;
                }
                foreach (var target in targets)
                {
                    double actual = MinimumBoundaryDistance(component.Geometry, target.Geometry, context.Tolerance);
                    if (actual + context.Tolerance < minimum)
                    {
                        string basis = OptionalString(rule, "basis_key") ?? "profile_clearance_guideline";
                        context.Warnings.Add(
                            $"Draft placement clearance '{ruleId}' between '{component.Id}' ({component.ProfileId}) and '{target.Id}' ({target.ProfileId}) is {actual:0.##} mm; profile guidance is at least {minimum:0.##} mm ({basis}). This is a design-review warning, not a code failure.");
                    }
                }
            }
        }
    }

    private static double MinimumBoundaryDistance(
        IReadOnlyList<PolygonComponent> first, IReadOnlyList<PolygonComponent> second, double tolerance)
    {
        double minimum = double.PositiveInfinity;
        foreach (PolygonComponent a in first)
        foreach (PolygonComponent b in second)
        {
            IEnumerable<List<P2>> ringsA = new[] { a.Outer }.Concat(a.Holes);
            IEnumerable<List<P2>> ringsB = new[] { b.Outer }.Concat(b.Holes);
            foreach (List<P2> ringA in ringsA)
            foreach (List<P2> ringB in ringsB)
            for (int i = 0; i < ringA.Count - 1; i++)
            for (int j = 0; j < ringB.Count - 1; j++)
            {
                P2 a0 = ringA[i], a1 = ringA[i + 1];
                P2 b0 = ringB[j], b1 = ringB[j + 1];
                if (SegmentsIntersect(a0, a1, b0, b1, tolerance)) return 0;
                minimum = Math.Min(minimum, Math.Min(
                    Math.Min(PointLineDistance(a0, b0, b1), PointLineDistance(a1, b0, b1)),
                    Math.Min(PointLineDistance(b0, a0, a1), PointLineDistance(b1, a0, a1))));
            }
        }
        return double.IsFinite(minimum) ? minimum : 0;
    }

    private static void ValidateLevel(JsonElement level, LevelGeometry state, ValidationContext context)
    {
        string levelId = state.Id;
        string frameId = GetString(level, "coordinate_frame_id");
        JsonElement spaces = RequiredArray(level, "spaces");
        JsonElement walls = RequiredArray(level, "walls");
        JsonElement openings = RequiredArray(level, "openings");
        JsonElement voids = RequiredArray(level, "voids");
        JsonElement routes = RequiredArray(level, "vertical_routes");
        CheckArrayLimit(spaces, "spaces");
        CheckArrayLimit(walls, "walls");
        CheckArrayLimit(openings, "openings");
        CheckArrayLimit(voids, "voids");
        CheckArrayLimit(routes, "vertical_routes");

        foreach (JsonElement space in spaces.EnumerateArray())
        {
            string id = NonEmpty(space, "id", "space.id");
            AddId(context, id, "space.id");
            List<PolygonComponent> geometry = GeometryToSite(
                RequiredObject(space, "geometry"), context, frameId, $"space[{id}].geometry");
            Require(ContainedBy(state.Plate, geometry, context.Tolerance),
                $"Space '{id}' is outside level '{levelId}'.");
            foreach (var existing in state.Spaces)
                Require(!Overlaps(existing.Value, geometry, context.Tolerance),
                    $"Spaces '{existing.Key}' and '{id}' overlap on level '{levelId}'.");
            double areaM2 = geometry.Sum(component => component.Area) / 1_000_000.0;
            context.SpaceAreaReports.Add(new
            {
                building_level_id = levelId,
                space_id = id,
                space_name = GetString(space, "name"),
                area_m2 = Math.Round(areaM2, 6),
                area_basis = "validated_net_polygon_area_after_holes",
                curve_tolerance_mm = context.Tolerance
            });
            if (space.TryGetProperty("minimum_area_m2", out JsonElement minimum) && minimum.ValueKind == JsonValueKind.Number)
                Require(areaM2 + 1e-7 >= minimum.GetDouble(), $"Space '{id}' is below its minimum area.");
            if (space.TryGetProperty("maximum_area_m2", out JsonElement maximum) && maximum.ValueKind == JsonValueKind.Number)
                Require(areaM2 - 1e-7 <= maximum.GetDouble(), $"Space '{id}' exceeds its maximum area.");
            if (space.TryGetProperty("target_area_m2", out JsonElement target) && target.ValueKind == JsonValueKind.Number)
            {
                double desired = target.GetDouble();
                Require(desired > 0 && Math.Abs(areaM2 - desired) <= Math.Max(0.05, desired * 0.05),
                    $"Space '{id}' is outside its target-area tolerance.");
            }
            state.Spaces.Add(id, geometry.ToArray());
            context.SpaceCount++;
        }

        foreach (JsonElement wall in walls.EnumerateArray())
        {
            string id = NonEmpty(wall, "id", "wall.id");
            AddId(context, id, "wall.id");
            List<P2> path = FlattenPath(RequiredObject(wall, "geometry"), context.Tolerance, $"wall[{id}].geometry");
            List<P2> pathSite = path.Select(point => TransformToSite(context, frameId, point)).ToList();
            foreach (P2 point in pathSite)
                Require(PointInGeometry(point, state.Plate, context.Tolerance),
                    $"Wall '{id}' extends outside level '{levelId}'.");
            JsonElement hostSpacesElement = wall.TryGetProperty("host_space_ids", out JsonElement hs) ? hs : default;
            var hostSpaces = new HashSet<string>(StringComparer.Ordinal);
            if (hostSpacesElement.ValueKind == JsonValueKind.Array)
            {
                foreach (JsonElement item in hostSpacesElement.EnumerateArray())
                {
                    string host = item.GetString() ?? "";
                    Require(state.Spaces.ContainsKey(host), $"Wall '{id}' references an unknown host space '{host}'.");
                    hostSpaces.Add(host);
                }
            }
            ValidateOptionalComponentProfile(wall, "component_profile_id", "wall_assembly", $"wall[{id}]");
            double wallThickness = Number(wall, "thickness_mm", positive: true);
            ValidateWallLayerStack(wall, wallThickness, context.Tolerance, id);
            state.Walls.Add(id, new WallGeometry(
                id, Number(wall, "height_mm", positive: true), PathLength(pathSite), pathSite, hostSpaces));
            context.WallCount++;
        }

        // Verify room boundary wall references and actual adjacency/separation.
        foreach (JsonElement space in spaces.EnumerateArray())
        {
            string id = GetString(space, "id");
            foreach (string wallId in ReadStringArray(space, "boundary_wall_ids"))
                Require(state.Walls.ContainsKey(wallId),
                    $"Space '{id}' references unknown boundary wall '{wallId}'.");
            foreach (string adjacent in ReadStringArray(space, "adjacent_to"))
            {
                Require(state.Spaces.ContainsKey(adjacent), $"Space '{id}' references unknown adjacent space '{adjacent}'.");
                Require(SharedBoundaryLength(state.Spaces[id], state.Spaces[adjacent], context.Tolerance) > context.Tolerance,
                    $"Space '{id}' declares adjacency to '{adjacent}' without a shared physical boundary.");
            }
            foreach (string separated in ReadStringArray(space, "separated_from"))
            {
                Require(state.Spaces.ContainsKey(separated), $"Space '{id}' references unknown separated space '{separated}'.");
                Require(SharedBoundaryLength(state.Spaces[id], state.Spaces[separated], context.Tolerance) <= context.Tolerance,
                    $"Space '{id}' declares separation from '{separated}' but shares a physical boundary.");
            }
        }

        // Reciprocal relation declarations.
        foreach (JsonElement space in spaces.EnumerateArray())
        {
            string id = GetString(space, "id");
            foreach (string adjacent in ReadStringArray(space, "adjacent_to"))
                Require(ReadStringArray(spaces.EnumerateArray().First(x => GetString(x, "id") == adjacent), "adjacent_to").Contains(id),
                    $"Adjacency '{id}' -> '{adjacent}' must be reciprocal.");
            foreach (string separated in ReadStringArray(space, "separated_from"))
                Require(ReadStringArray(spaces.EnumerateArray().First(x => GetString(x, "id") == separated), "separated_from").Contains(id),
                    $"Separation '{id}' -> '{separated}' must be reciprocal.");
        }

        var openingIntervals = new Dictionary<string, List<(double Start, double End, string Id)>>(StringComparer.Ordinal);
        foreach (JsonElement opening in openings.EnumerateArray())
        {
            string id = NonEmpty(opening, "id", "opening.id");
            AddId(context, id, "opening.id");
            string hostId = NonEmpty(opening, "host_wall_id", "opening.host_wall_id");
            Require(state.Walls.TryGetValue(hostId, out WallGeometry? wall),
                $"Opening '{id}' references an unknown host wall '{hostId}' on level '{levelId}'.");
            double station = Number(opening, "station_mm", minimum: 0);
            double width = Number(opening, "width_mm", positive: true);
            Require(station + width <= wall!.Length + context.Tolerance,
                $"Opening '{id}' extends beyond its host wall.");
            if (!openingIntervals.TryGetValue(hostId, out var intervals))
                openingIntervals[hostId] = intervals = new List<(double, double, string)>();
            intervals.Add((station, station + width, id));
            double height = Number(opening, "height_mm", positive: true);
            double sill = opening.TryGetProperty("sill_height_mm", out JsonElement sillValue) &&
                          sillValue.ValueKind == JsonValueKind.Number
                ? Number(opening, "sill_height_mm", minimum: 0) : 0;
            Require(sill + height <= wall.Height + context.Tolerance,
                $"Opening '{id}' exceeds its host wall height.");
            if (opening.TryGetProperty("head_height_mm", out JsonElement headValue) &&
                headValue.ValueKind == JsonValueKind.Number)
            {
                double head = Number(opening, "head_height_mm", positive: true);
                Require(Math.Abs(head - (sill + height)) <= context.Tolerance,
                    $"Opening '{id}' head_height_mm does not match sill_height_mm + height_mm.");
                Require(head <= wall.Height + context.Tolerance,
                    $"Opening '{id}' head is above its host wall.");
            }
            string expectedOpeningProfile = GetString(opening, "kind") == "door" ? "door" :
                GetString(opening, "kind") == "window" ? "window" : string.Empty;
            if (expectedOpeningProfile.Length > 0)
                ValidateOptionalComponentProfile(opening, "component_profile_id", expectedOpeningProfile, $"opening[{id}]");
            if (opening.TryGetProperty("clear_opening_width_mm", out JsonElement clearWidth) &&
                clearWidth.ValueKind == JsonValueKind.Number)
                Require(clearWidth.GetDouble() <= width + context.Tolerance,
                    $"Opening '{id}' clear width exceeds its geometric width.");

            bool hasSwingSpace = opening.TryGetProperty("swing_space_id", out JsonElement swingSpaceNode) &&
                swingSpaceNode.ValueKind == JsonValueKind.String && !string.IsNullOrWhiteSpace(swingSpaceNode.GetString());
            bool hasSwingGeometry = opening.TryGetProperty("swing_clearance_geometry", out JsonElement swingGeometryNode) &&
                swingGeometryNode.ValueKind != JsonValueKind.Null;
            string swingType = GetString(opening, "swing");
            bool hingedSwing = GetString(opening, "kind") == "door" && (swingType is "inward" or "outward");
            Require(hasSwingSpace == hasSwingGeometry,
                $"Door '{id}' must provide both swing_space_id and swing_clearance_geometry when declaring a swing envelope.");
            if (hasSwingSpace && hasSwingGeometry)
            {
                string swingSpaceId = swingSpaceNode.GetString()!;
                Require(state.Spaces.TryGetValue(swingSpaceId, out PolygonComponent[]? swingParent),
                    $"Door '{id}' swing_space_id '{swingSpaceId}' does not identify a space on level '{levelId}'.");
                if (wall.HostSpaces.Count > 0)
                    Require(wall.HostSpaces.Contains(swingSpaceId),
                        $"Door '{id}' swings into '{swingSpaceId}', but that space is not registered against host wall '{hostId}'.");
                else
                    context.Warnings.Add($"Door '{id}' swing side could not be cross-checked against host wall '{hostId}' because the wall has no host_space_ids.");
                List<PolygonComponent> swingGeometry = GeometryToSite(
                    swingGeometryNode, context, frameId, $"opening[{id}].swing_clearance_geometry");
                Require(ContainedBy(swingParent!.ToList(), swingGeometry, context.Tolerance),
                    $"Door '{id}' swing clearance envelope extends outside declared swing space '{swingSpaceId}'.");
                JsonElement swingSpace = spaces.EnumerateArray().Single(item => GetString(item, "id") == swingSpaceId);
                if (swingSpace.TryGetProperty("furniture_and_fixtures", out JsonElement swingFurniture) &&
                    swingFurniture.ValueKind == JsonValueKind.Array)
                {
                    foreach (JsonElement component in swingFurniture.EnumerateArray())
                    {
                        if (GetString(component, "status") == "removed") continue;
                        string componentId = GetString(component, "id");
                        List<PolygonComponent> componentGeometry = GeometryToSite(
                            RequiredObject(component, "geometry"), context, frameId,
                            $"space[{swingSpaceId}].furniture_and_fixtures[{componentId}].geometry");
                        if (Overlaps(swingGeometry, componentGeometry, context.Tolerance))
                            context.Warnings.Add(
                                $"Door '{id}' swing clearance envelope overlaps active furniture/fixture '{componentId}' in room '{swingSpaceId}'. Review the door approach and furniture layout.");
                    }
                }
                string swingStatus = GetString(opening, "swing_geometry_status");
                Require(swingStatus is "confirmed" or "proposed" or "assumed" or "unknown",
                    $"Door '{id}' swing_geometry_status must be confirmed, proposed, assumed or unknown.");
                if (swingStatus != "confirmed")
                    context.Warnings.Add($"Door '{id}' has an explicit swing envelope with status '{swingStatus}'; confirm the hinge side and swept-area geometry.");
            }
            else if (hingedSwing)
            {
                context.Warnings.Add(
                    $"Door '{id}' is marked '{swingType}' but has no explicit room-side swing clearance geometry. The renderer will not guess its swing side and furniture clearance is not assessed.");
            }
            context.OpeningCount++;
        }
        foreach (var entry in openingIntervals)
        {
            var ordered = entry.Value.OrderBy(x => x.Start).ToArray();
            for (int i = 1; i < ordered.Length; i++)
                Require(ordered[i].Start >= ordered[i - 1].End - context.Tolerance,
                    $"Openings '{ordered[i - 1].Id}' and '{ordered[i].Id}' overlap on wall '{entry.Key}'.");
        }

        ValidateLevelAccessConnectivity(level, openings, state, context, levelId);

        foreach (JsonElement item in voids.EnumerateArray())
        {
            string id = NonEmpty(item, "id", "void.id");
            AddId(context, id, "void.id");
            List<PolygonComponent> geometry = GeometryToSite(
                RequiredObject(item, "geometry"), context, frameId, $"void[{id}].geometry");
            Require(ContainedBy(state.Plate, geometry, context.Tolerance), $"Void '{id}' is outside level '{levelId}'.");
            foreach (var space in state.Spaces)
                Require(!Overlaps(geometry, space.Value, context.Tolerance),
                    $"Void '{id}' overlaps occupied space '{space.Key}'.");
            context.VoidCount++;
        }

        foreach (JsonElement route in routes.EnumerateArray())
            _ = Number(route, "clear_width_mm", positive: true);
    }


    /// <summary>
    /// Builds a review-grade per-level access graph exclusively from explicit
    /// modeled doors and explicit open passages. Geometric adjacency alone is
    /// not treated as a usable route, and this check is not accessibility approval.
    /// </summary>
    private static void ValidateLevelAccessConnectivity(
        JsonElement level,
        JsonElement openings,
        LevelGeometry state,
        ValidationContext context,
        string levelId)
    {
        var graph = state.Spaces.Keys.ToDictionary(
            id => id, _ => new HashSet<string>(StringComparer.Ordinal), StringComparer.Ordinal);
        var connectionKinds = new Dictionary<string, HashSet<string>>(StringComparer.Ordinal);

        void AddConnection(string a, string b, string kind, string sourceId, bool requireSharedBoundary)
        {
            Require(graph.ContainsKey(a), $"Level '{levelId}' access connection '{sourceId}' references unknown space '{a}'.");
            Require(graph.ContainsKey(b), $"Level '{levelId}' access connection '{sourceId}' references unknown space '{b}'.");
            Require(!string.Equals(a, b, StringComparison.Ordinal),
                $"Level '{levelId}' access connection '{sourceId}' cannot connect a space to itself.");
            double shared = SharedBoundaryLength(state.Spaces[a], state.Spaces[b], context.Tolerance);
            if (requireSharedBoundary)
                Require(shared > context.Tolerance,
                    $"Level '{levelId}' open connection '{sourceId}' has no shared physical boundary between '{a}' and '{b}'.");
            if (shared <= context.Tolerance) return;

            graph[a].Add(b);
            graph[b].Add(a);
            string key = string.CompareOrdinal(a, b) < 0 ? a + "::" + b : b + "::" + a;
            if (!connectionKinds.TryGetValue(key, out HashSet<string>? kinds))
                connectionKinds[key] = kinds = new HashSet<string>(StringComparer.Ordinal);
            kinds.Add(kind);
        }

        // A modeled door connects room-side spaces explicitly declared on its host wall.
        // An external door with one host space does not invent an internal destination.
        foreach (JsonElement opening in openings.EnumerateArray())
        {
            if (!string.Equals(GetString(opening, "kind"), "door", StringComparison.Ordinal))
                continue;
            string openingId = GetString(opening, "id");
            string wallId = GetString(opening, "host_wall_id");
            if (!state.Walls.TryGetValue(wallId, out WallGeometry? hostWall) || hostWall.HostSpaces.Count < 2)
                continue;

            string[] hosts = hostWall.HostSpaces.OrderBy(value => value, StringComparer.Ordinal).ToArray();
            for (int i = 0; i < hosts.Length; i++)
                for (int j = i + 1; j < hosts.Length; j++)
                    AddConnection(hosts[i], hosts[j], "modeled_door", openingId, requireSharedBoundary: false);
        }

        // Open/unpartitioned passages must be explicitly declared and have
        // a real shared boundary between the referenced semantic room polygons.
        JsonElement openConnections = level.TryGetProperty("open_connections", out JsonElement connectionsNode) &&
            connectionsNode.ValueKind == JsonValueKind.Array ? connectionsNode : default;
        if (openConnections.ValueKind == JsonValueKind.Array)
        {
            CheckArrayLimit(openConnections, $"level[{levelId}].open_connections");
            foreach (JsonElement connection in openConnections.EnumerateArray())
            {
                string id = NonEmpty(connection, "id", "open_connection.id");
                AddId(context, id, "open_connection.id");
                string a = NonEmpty(connection, "space_a_id", $"open_connection[{id}].space_a_id");
                string b = NonEmpty(connection, "space_b_id", $"open_connection[{id}].space_b_id");
                string kind = NonEmpty(connection, "connection_type", $"open_connection[{id}].connection_type");
                Require(kind is "open_passage" or "unpartitioned" or "other",
                    $"Open connection '{id}' has an unsupported connection_type.");
                AddConnection(a, b, "open_" + kind, id, requireSharedBoundary: true);
            }
        }

        string originId = OptionalString(level, "circulation_origin_space_id") ?? string.Empty;
        var reachable = new HashSet<string>(StringComparer.Ordinal);
        if (!string.IsNullOrWhiteSpace(originId))
        {
            Require(graph.ContainsKey(originId),
                $"Level '{levelId}' circulation_origin_space_id '{originId}' does not identify a space on this level.");
            var pending = new Queue<string>();
            pending.Enqueue(originId);
            while (pending.Count > 0)
            {
                string current = pending.Dequeue();
                if (!reachable.Add(current)) continue;
                foreach (string next in graph[current])
                    if (!reachable.Contains(next)) pending.Enqueue(next);
            }
        }

        string[] unreachable = string.IsNullOrWhiteSpace(originId)
            ? Array.Empty<string>()
            : graph.Keys.Where(id => !reachable.Contains(id))
                .OrderBy(id => id, StringComparer.Ordinal).ToArray();
        string status = string.IsNullOrWhiteSpace(originId)
            ? "ORIGIN_NOT_DECLARED"
            : unreachable.Length == 0
                ? "CONNECTED_BY_MODELED_DOORS_AND_OPEN_PASSAGES"
                : "DISCONNECTED_OR_INCOMPLETE";

        if (status == "ORIGIN_NOT_DECLARED")
            context.Warnings.Add(
                $"Level '{levelId}' has no circulation_origin_space_id. Internal room access connectivity cannot be assessed until the user confirms the entry/arrival space.");
        else if (status == "DISCONNECTED_OR_INCOMPLETE")
            context.Warnings.Add(
                $"Level '{levelId}' has spaces not connected to circulation origin '{originId}' through modeled doors or explicit open passages: {string.Join(", ", unreachable)}.");

        context.LevelAccessReports.Add(new
        {
            level_id = levelId,
            origin_space_id = string.IsNullOrWhiteSpace(originId) ? null : originId,
            status,
            space_count = graph.Count,
            modeled_connection_count = connectionKinds.Count,
            modeled_door_connection_count = connectionKinds.Values.Count(kinds => kinds.Contains("modeled_door")),
            explicit_open_passage_connection_count = connectionKinds.Values.Count(kinds =>
                kinds.Any(kind => kind.StartsWith("open_", StringComparison.Ordinal))),
            reachable_space_ids = reachable.OrderBy(id => id, StringComparer.Ordinal).ToArray(),
            unreachable_space_ids = unreachable,
            modeled_connection_types = connectionKinds
                .OrderBy(pair => pair.Key, StringComparer.Ordinal)
                .Select(pair => new { space_pair = pair.Key, connection_types = pair.Value.OrderBy(value => value, StringComparer.Ordinal).ToArray() })
                .ToArray(),
            vertical_route_connectivity = "NOT_ASSESSED_CROSS_LEVEL_LANDING_LINKS_NOT_MODELED_BY_THIS_CHECK",
            physical_route_clearances = "NOT_ASSESSED",
            accessibility_compliance = "NOT_ASSESSED",
            fire_escape_compliance = "NOT_ASSESSED",
            basis = "Only explicit door host-space relationships and user-declared open_connections are considered. Geometric adjacency without a modeled opening is not treated as access."
        });
    }

    private static void ValidateOptionalComponentProfile(
        JsonElement owner, string property, string expectedType, string label)
    {
        if (!owner.TryGetProperty(property, out JsonElement profileNode) ||
            profileNode.ValueKind == JsonValueKind.Null ||
            (profileNode.ValueKind == JsonValueKind.String && string.IsNullOrWhiteSpace(profileNode.GetString())))
            return;
        Require(profileNode.ValueKind == JsonValueKind.String, $"{label}.{property} must be a stable component profile ID.");
        string profileId = profileNode.GetString() ?? string.Empty;
        string actualType = ArchitecturalComponentProfileCatalog.GetComponentType(profileId);
        Require(string.Equals(actualType, expectedType, StringComparison.Ordinal),
            $"{label} references component profile '{profileId}' of type '{actualType}', expected '{expectedType}'.");
    }

    private static void ValidateWallLayerStack(JsonElement wall, double wallThickness, double tolerance, string wallId)
    {
        if (!wall.TryGetProperty("layer_stack", out JsonElement layers) || layers.ValueKind == JsonValueKind.Null)
            return;
        Require(layers.ValueKind == JsonValueKind.Array && layers.GetArrayLength() > 0,
            $"Wall '{wallId}' layer_stack must be a non-empty array when provided.");
        double sum = 0;
        bool complete = true;
        foreach (JsonElement layer in layers.EnumerateArray())
        {
            if (!layer.TryGetProperty("nominal_thickness_mm", out JsonElement thickness) ||
                thickness.ValueKind == JsonValueKind.Null)
            {
                complete = false;
                continue;
            }
            double value = Number(layer, "nominal_thickness_mm", positive: true);
            sum += value;
        }
        if (complete)
            Require(Math.Abs(sum - wallThickness) <= Math.Max(tolerance, 0.5),
                $"Wall '{wallId}' layer thickness sum {sum:g} mm does not match declared wall thickness {wallThickness:g} mm.");
    }

    private static void RegisterComponentInstanceIds(
        JsonElement owner, string property, ValidationContext context, string ownerId)
    {
        if (!owner.TryGetProperty(property, out JsonElement components) ||
            components.ValueKind == JsonValueKind.Null)
            return;
        Require(components.ValueKind == JsonValueKind.Array,
            $"{ownerId}.{property} must be an array.");
        CheckArrayLimit(components, ownerId + "." + property);
        foreach (JsonElement component in components.EnumerateArray())
        {
            string id = NonEmpty(component, "id", ownerId + "." + property + ".id");
            AddId(context, id, ownerId + "." + property + ".id");
        }
    }

    private static void ValidateComponentInstances(
        JsonElement owner, string property, string? expectedType, string frameId,
        List<PolygonComponent> parentGeometry, ValidationContext context, string ownerId)
    {
        if (!owner.TryGetProperty(property, out JsonElement components) ||
            components.ValueKind == JsonValueKind.Null)
            return;
        Require(components.ValueKind == JsonValueKind.Array,
            $"{ownerId}.{property} must be an array.");
        CheckArrayLimit(components, ownerId + "." + property);
        foreach (JsonElement component in components.EnumerateArray())
        {
            string id = NonEmpty(component, "id", ownerId + "." + property + ".id");
            Require(context.ObjectIds.Contains(id),
                $"Component '{id}' was not registered in the project object identity set.");
            string profileId = NonEmpty(component, "component_profile_id", ownerId + "." + property + ".component_profile_id");
            string componentType = GetString(component, "component_type");
            string actualType = ArchitecturalComponentProfileCatalog.GetComponentType(profileId);
            Require(componentType == actualType,
                $"Component '{id}' declares type '{componentType}' but profile '{profileId}' is '{actualType}'.");
            if (expectedType is not null)
                Require(componentType == expectedType,
                    $"Component '{id}' must use component_type '{expectedType}', not '{componentType}'.");
            if (component.TryGetProperty("geometry", out JsonElement geometry) &&
                geometry.ValueKind == JsonValueKind.Object)
            {
                List<PolygonComponent> geometrySite = GeometryToSite(
                    geometry, context, frameId, ownerId + "." + property + "[" + id + "].geometry");
                Require(ContainedBy(parentGeometry, geometrySite, context.Tolerance),
                    $"Component '{id}' geometry extends outside its parent building/level footprint.");
            }
            foreach (string dependency in ReadStringArray(component, "depends_on"))
                Require(context.ObjectIds.Contains(dependency),
                    $"Component '{id}' depends on unknown/unconstructed object '{dependency}'.");
            string? host = OptionalString(component, "host_object_id");
            if (host is not null)
                Require(context.ObjectIds.Contains(host),
                    $"Component '{id}' references unknown host object '{host}'.");
        }
    }

    private static void ValidateSpaceUsageZoneReferences(
        JsonElement building, ValidationContext context, string buildingId)
    {
        if (!building.TryGetProperty("usage_zones", out JsonElement zones) ||
            zones.ValueKind != JsonValueKind.Array || zones.GetArrayLength() == 0)
            return;

        var zoneIds = zones.EnumerateArray()
            .Select(zone => GetString(zone, "id"))
            .Where(id => id.Length > 0)
            .ToHashSet(StringComparer.Ordinal);
        JsonElement levels = RequiredArray(building, "levels");
        foreach (JsonElement level in levels.EnumerateArray())
        {
            foreach (JsonElement space in RequiredArray(level, "spaces").EnumerateArray())
            {
                string spaceId = GetString(space, "id");
                string? zoneId = OptionalString(space, "usage_zone_id");
                if (zoneId is not null)
                {
                    Require(zoneIds.Contains(zoneId),
                        $"Space '{spaceId}' references unknown building usage zone '{zoneId}'.");
                }
                else if (zoneIds.Count > 1)
                {
                    context.UnresolvedRequirements.Add(
                        $"Space '{spaceId}' in building '{buildingId}' is not assigned to a usage zone. Mixed-use room-profile applicability cannot be checked until usage_zone_id is recorded.");
                }
            }
        }
    }

    private static void ValidateUsageZones(JsonElement building, ValidationContext context, string buildingId)
    {
        if (!building.TryGetProperty("usage_zones", out JsonElement zones) ||
            zones.ValueKind != JsonValueKind.Array || zones.GetArrayLength() == 0)
        {
            context.UnresolvedRequirements.Add(
                $"Building '{buildingId}' has no classified use/occupancy zones; specialist typology and occupancy rules remain unresolved.");
            return;
        }

        var ids = new HashSet<string>(StringComparer.Ordinal);
        foreach (JsonElement zone in zones.EnumerateArray())
        {
            string id = NonEmpty(zone, "id", "usage_zone.id");
            AddId(context, id, "usage_zone.id");
            Require(ids.Add(id), $"Building '{buildingId}' contains duplicate usage-zone ID '{id}'.");
            string use = NonEmpty(zone, "building_use", "usage_zone.building_use");
            string status = GetString(zone, "occupancy_status");
            Require(status is "confirmed" or "proposed" or "unknown",
                $"Usage zone '{id}' has an invalid occupancy_status.");
            string? occupancy = OptionalString(zone, "occupancy_class");
            if (status != "confirmed" || string.IsNullOrWhiteSpace(occupancy))
            {
                context.UnresolvedRequirements.Add(
                    $"Usage zone '{id}' ({use}) does not have a confirmed occupancy classification.");
            }
        }
    }

    private static void ValidateGrids(JsonElement building, ValidationContext context, string buildingId)
    {
        JsonElement grids = RequiredArray(building, "grids");
        foreach (JsonElement grid in grids.EnumerateArray())
        {
            string id = NonEmpty(grid, "id", "grid.id");
            string kind = GetString(grid, "kind");
            string frameId = NonEmpty(grid, "coordinate_frame_id", "grid.coordinate_frame_id");
            Require(context.Frames.ContainsKey(frameId), $"Grid '{id}' references an unknown coordinate frame.");
            _ = ReadPoint(RequiredProperty(grid, "origin_mm"), $"grid[{id}].origin_mm");
            JsonElement axes = RequiredArray(grid, "axes");
            var axisIds = new HashSet<string>(StringComparer.Ordinal);
            var kinds = new HashSet<string>(StringComparer.Ordinal);
            foreach (JsonElement axis in axes.EnumerateArray())
            {
                string axisId = NonEmpty(axis, "id", "grid.axis.id");
                Require(axisIds.Add(axisId), $"Grid '{id}' contains duplicate axis '{axisId}'.");
                string axisKind = GetString(axis, "axis_kind");
                kinds.Add(axisKind);
                _ = Number(axis, "coordinate");
            }
            if (kind == "radial")
                Require(kinds.Contains("radial_angle") && kinds.Contains("radial_radius"),
                    $"Radial grid '{id}' must define both angular and radial axes.");
            if (kind is "orthogonal" or "rotated" or "skewed")
            {
                P2 x = ReadPoint(RequiredProperty(grid, "x_axis_vector"), $"grid[{id}].x_axis_vector");
                P2 y = ReadPoint(RequiredProperty(grid, "y_axis_vector"), $"grid[{id}].y_axis_vector");
                Require(Length(x) > Eps && Length(y) > Eps, $"Grid '{id}' axes must be non-zero.");
                double cross = x.X * y.Y - x.Y * y.X;
                Require(Math.Abs(cross) > Eps, $"Grid '{id}' axes must not be parallel.");
                if (kind is "orthogonal" or "rotated")
                    Require(Math.Abs(Dot(x, y)) <= 1e-6 * Length(x) * Length(y),
                        $"Grid '{id}' requires perpendicular axes.");
            }
            context.GridCount++;
        }
    }

    private static List<PolygonComponent> GeometryToSite(
        JsonElement geometry, ValidationContext context, string frameId, string label)
    {
        Require(context.Frames.ContainsKey(frameId), $"{label} references unknown coordinate frame '{frameId}'.");
        List<PolygonComponent> local = ParseGeometry(geometry, context.Tolerance, label);
        context.PolygonCount += local.Count;
        return local.Select(component => new PolygonComponent(
            component.Outer.Select(p => TransformToSite(context, frameId, p)).ToList(),
            component.Holes.Select(h => h.Select(p => TransformToSite(context, frameId, p)).ToList()).ToList(),
            0)).Select(component => component with
            {
                Area = Math.Abs(SignedArea(component.Outer)) -
                    component.Holes.Sum(h => Math.Abs(SignedArea(h)))
            }).ToList();
    }

    private static List<PolygonComponent> ParseGeometry(JsonElement geometry, double tolerance, string label)
    {
        Require(geometry.ValueKind == JsonValueKind.Object, $"{label} must be a geometry object.");
        string kind = GetString(geometry, "kind");
        JsonElement components = RequiredArray(geometry, "components");
        Require(components.GetArrayLength() > 0, $"{label} requires at least one polygon component.");
        Require(kind == "multipolygon" || (kind == "polygon" && components.GetArrayLength() == 1),
            $"{label}.kind must be polygon (one component) or multipolygon.");
        var result = new List<PolygonComponent>();
        foreach (JsonElement item in components.EnumerateArray())
        {
            List<P2> outer = FlattenRing(RequiredObject(item, "outer_ring"), tolerance, label + ".outer_ring");
            JsonElement holesArray = RequiredArray(item, "holes");
            var holes = new List<List<P2>>();
            foreach (JsonElement holeJson in holesArray.EnumerateArray())
            {
                List<P2> hole = FlattenRing(holeJson, tolerance, label + ".hole");
                Require(!RingsIntersect(outer, hole, tolerance) && PointLocation(hole[0], outer, tolerance) == 1,
                    $"{label} contains a hole outside or touching its outer boundary.");
                foreach (List<P2> previous in holes)
                    Require(!RingsIntersect(previous, hole, tolerance) &&
                            PointLocation(previous[0], hole, tolerance) < 0 &&
                            PointLocation(hole[0], previous, tolerance) < 0,
                        $"{label} contains overlapping or nested holes.");
                holes.Add(hole);
            }
            double area = Math.Abs(SignedArea(outer)) - holes.Sum(h => Math.Abs(SignedArea(h)));
            Require(area > tolerance * tolerance, $"{label} has no positive net area.");
            result.Add(new PolygonComponent(outer, holes, area));
        }
        for (int i = 0; i < result.Count; i++)
        for (int j = i + 1; j < result.Count; j++)
        {
            Require(!Overlaps(new[] { result[i] }, new[] { result[j] }, tolerance),
                $"{label} has overlapping polygon components.");
        }
        return result;
    }

    // Shared geometry sampling for internal workspace renderers. These methods use the
    // same adaptive curve logic and tolerance as the canonical v2 validator.
    public static double[][] FlattenRingForWorkspaceView(JsonElement ring, double toleranceMm)
    {
        Require(double.IsFinite(toleranceMm) && toleranceMm > 0,
            "Workspace view curve tolerance must be a positive finite value.");
        return FlattenRing(ring, toleranceMm, "workspace_view.ring")
            .Select(point => new[] { point.X, point.Y }).ToArray();
    }

    public static double[][] FlattenPathForWorkspaceView(JsonElement segments, double toleranceMm)
    {
        Require(double.IsFinite(toleranceMm) && toleranceMm > 0,
            "Workspace view curve tolerance must be a positive finite value.");
        Require(segments.ValueKind == JsonValueKind.Array,
            "Workspace view path segments must be an array.");
        return FlattenSegmentSequence(segments, toleranceMm, "workspace_view.path")
            .Select(point => new[] { point.X, point.Y }).ToArray();
    }

    private static List<P2> FlattenRing(JsonElement ring, double tolerance, string label)
    {
        string kind = GetString(ring, "kind");
        List<P2> points;
        if (kind == "linear")
        {
            JsonElement raw = RequiredArray(ring, "points");
            Require(raw.GetArrayLength() >= 3 && raw.GetArrayLength() <= MaxFlattenedPoints,
                $"{label}.points must have 3 to {MaxFlattenedPoints} points.");
            points = raw.EnumerateArray().Select(x => ReadPoint(x, label + ".point")).ToList();
        }
        else if (kind == "curve_chain")
        {
            JsonElement segments = RequiredArray(ring, "segments");
            Require(segments.GetArrayLength() > 0 && segments.GetArrayLength() <= MaxCurveSegments,
                $"{label}.segments count is invalid.");
            points = FlattenSegments(segments, tolerance, label);
        }
        else
            throw new InvalidDataException($"{label}.kind must be linear or curve_chain.");

        if (Distance(points[0], points[^1]) > tolerance)
            points.Add(points[0]);
        else
            points[^1] = points[0];
        Require(points.Count >= 4, $"{label} requires at least three distinct vertices.");
        for (int i = 1; i < points.Count; i++)
            Require(Distance(points[i - 1], points[i]) > Eps, $"{label} contains a zero-length edge.");
        Require(!SelfIntersects(points, tolerance), $"{label} self-intersects.");
        return points;
    }

    private static List<P2> FlattenSegments(JsonElement segments, double tolerance, string label)
    {
        List<P2> output = FlattenSegmentSequence(segments, tolerance, label);
        Require(Distance(output[0], output[^1]) <= tolerance, $"{label} curve chain must close.");
        output[^1] = output[0];
        return output;
    }

    private static List<P2> FlattenSegmentSequence(JsonElement segments, double tolerance, string label)
    {
        var output = new List<P2>();
        foreach (JsonElement segment in segments.EnumerateArray())
        {
            List<P2> part = FlattenSegment(segment, tolerance, label + ".segment");
            if (output.Count > 0)
            {
                Require(Distance(output[^1], part[0]) <= tolerance, $"{label} curve segments are disconnected.");
                output.AddRange(part.Skip(1));
            }
            else output.AddRange(part);
            Require(output.Count <= MaxFlattenedPoints, $"{label} exceeds the flattened point limit.");
        }
        Require(output.Count >= 2, $"{label} requires at least two points.");
        return output;
    }

    private static List<P2> FlattenSegment(JsonElement segment, double tolerance, string label)
    {
        string kind = GetString(segment, "kind");
        if (kind == "line")
        {
            P2 a = ReadPoint(RequiredProperty(segment, "start_mm"), label + ".start_mm");
            P2 b = ReadPoint(RequiredProperty(segment, "end_mm"), label + ".end_mm");
            Require(Distance(a, b) > Eps, $"{label} is a zero-length line.");
            return new List<P2> { a, b };
        }
        if (kind == "arc")
        {
            P2 center = ReadPoint(RequiredProperty(segment, "center_mm"), label + ".center_mm");
            double radius = Number(segment, "radius_mm", positive: true);
            double start = DegreesToRadians(Number(segment, "start_angle_degrees"));
            double sweep = DegreesToRadians(Number(segment, "sweep_angle_degrees"));
            Require(Math.Abs(sweep) > Eps && Math.Abs(sweep) <= 2 * Math.PI + Eps,
                $"{label} arc sweep must be non-zero and at most 360 degrees.");
            double maxStep = tolerance >= 2 * radius
                ? Math.PI
                : 2 * Math.Acos(Math.Clamp(1 - tolerance / radius, -1, 1));
            Require(maxStep > Eps, $"{label} arc tolerance is too small for the runtime sampler.");
            int count = Math.Max(1, (int)Math.Ceiling(Math.Abs(sweep) / maxStep));
            Require(count <= MaxFlattenedPoints, $"{label} arc requires too many samples.");
            return Enumerable.Range(0, count + 1)
                .Select(i =>
                {
                    double angle = start + sweep * i / count;
                    return new P2(center.X + radius * Math.Cos(angle), center.Y + radius * Math.Sin(angle));
                }).ToList();
        }
        if (kind == "cubic_bezier")
        {
            JsonElement cp = RequiredArray(segment, "control_points_mm");
            Require(cp.GetArrayLength() == 4, $"{label} Bezier requires four control points.");
            P2[] points = cp.EnumerateArray().Select(x => ReadPoint(x, label + ".control_point")).ToArray();
            var result = new List<P2> { points[0] };
            FlattenBezier(points[0], points[1], points[2], points[3], tolerance, result, 0);
            return result;
        }
        if (kind == "nurbs")
            return FlattenNurbs(segment, tolerance, label);
        throw new InvalidDataException($"{label} curve type '{kind}' is not supported.");
    }

    private static void FlattenBezier(P2 p0, P2 p1, P2 p2, P2 p3, double tolerance, List<P2> output, int depth)
    {
        double flatness = Math.Max(PointLineDistance(p1, p0, p3), PointLineDistance(p2, p0, p3));
        if (flatness <= tolerance || depth >= 22)
        {
            output.Add(p3);
            return;
        }
        P2 p01 = Mid(p0, p1), p12 = Mid(p1, p2), p23 = Mid(p2, p3);
        P2 p012 = Mid(p01, p12), p123 = Mid(p12, p23), mid = Mid(p012, p123);
        FlattenBezier(p0, p01, p012, mid, tolerance, output, depth + 1);
        FlattenBezier(mid, p123, p23, p3, tolerance, output, depth + 1);
    }

    private static List<P2> FlattenNurbs(JsonElement segment, double tolerance, string label)
    {
        int degree = (int)Number(segment, "degree", minimum: 1, maximum: 15);
        JsonElement cp = RequiredArray(segment, "control_points_mm");
        var controls = cp.EnumerateArray().Select(x => ReadPoint(x, label + ".control_point")).ToArray();
        Require(controls.Length >= degree + 1, $"{label} NURBS needs at least degree+1 control points.");
        double[] knots = ReadNumbers(RequiredArray(segment, "knots"), controls.Length + degree + 1, label + ".knots");
        for (int i = 1; i < knots.Length; i++)
            Require(knots[i] >= knots[i - 1], $"{label} NURBS knots must be non-decreasing.");
        double[] weights;
        if (segment.TryGetProperty("weights", out JsonElement weightArray) && weightArray.ValueKind == JsonValueKind.Array)
            weights = ReadNumbers(weightArray, controls.Length, label + ".weights");
        else weights = Enumerable.Repeat(1.0, controls.Length).ToArray();
        Require(weights.All(w => w > 0 && double.IsFinite(w)), $"{label} NURBS weights must be positive.");
        double start = knots[degree], end = knots[controls.Length];
        Require(end > start, $"{label} NURBS domain is empty.");
        double EvalParameter(double u, out P2 p) => NURBSEvaluate(u, degree, controls, knots, weights, out p);
        var breaks = knots.Skip(degree + 1).Take(controls.Length - degree - 1)
            .Where(k => k > start && k < end).Append(start).Append(end).Distinct().OrderBy(x => x).ToArray();
        var output = new List<P2>();
        P2 first; EvalParameter(breaks[0], out first); output.Add(first);
        for (int i = 0; i < breaks.Length - 1; i++)
        {
            P2 a, b; EvalParameter(breaks[i], out a); EvalParameter(breaks[i + 1], out b);
            Require(Distance(output[^1], a) <= tolerance, $"{label} NURBS knot spans are disconnected.");
            SubdivideNurbs(breaks[i], a, breaks[i + 1], b, degree, controls, knots, weights, tolerance, output, 0);
        }
        return output;
    }

    private static void SubdivideNurbs(double u0, P2 p0, double u1, P2 p1, int degree,
        P2[] controls, double[] knots, double[] weights, double tolerance, List<P2> output, int depth)
    {
        P2 q1, mid, q3;
        NURBSEvaluate(u0 + (u1 - u0) * 0.25, degree, controls, knots, weights, out q1);
        NURBSEvaluate((u0 + u1) * 0.5, degree, controls, knots, weights, out mid);
        NURBSEvaluate(u0 + (u1 - u0) * 0.75, degree, controls, knots, weights, out q3);
        double flatness = Math.Max(PointLineDistance(q1, p0, p1),
            Math.Max(PointLineDistance(mid, p0, p1), PointLineDistance(q3, p0, p1)));
        if (flatness <= tolerance || depth >= 22)
        {
            output.Add(p1);
            return;
        }
        SubdivideNurbs(u0, p0, (u0 + u1) * 0.5, mid, degree, controls, knots, weights, tolerance, output, depth + 1);
        SubdivideNurbs((u0 + u1) * 0.5, mid, u1, p1, degree, controls, knots, weights, tolerance, output, depth + 1);
    }

    private static double NURBSEvaluate(double u, int degree, P2[] points, double[] knots, double[] weights, out P2 result)
    {
        int n = points.Length - 1;
        int span;
        if (u >= knots[n + 1]) span = n;
        else if (u <= knots[degree]) span = degree;
        else
        {
            int low = degree, high = n + 1;
            span = (low + high) / 2;
            while (u < knots[span] || u >= knots[span + 1])
            {
                if (u < knots[span]) high = span;
                else low = span;
                span = (low + high) / 2;
            }
        }
        var work = new (double X, double Y, double W)[degree + 1];
        for (int j = 0; j <= degree; j++)
        {
            int index = span - degree + j;
            work[j] = (points[index].X * weights[index], points[index].Y * weights[index], weights[index]);
        }
        for (int r = 1; r <= degree; r++)
        {
            for (int j = degree; j >= r; j--)
            {
                int i = span - degree + j;
                double denominator = knots[i + degree + 1 - r] - knots[i];
                double alpha = Math.Abs(denominator) <= Eps ? 0 : (u - knots[i]) / denominator;
                var previous = work[j - 1];
                var current = work[j];
                work[j] = (
                    (1 - alpha) * previous.X + alpha * current.X,
                    (1 - alpha) * previous.Y + alpha * current.Y,
                    (1 - alpha) * previous.W + alpha * current.W
                );
            }
        }
        var value = work[degree];
        Require(value.W > Eps, "NURBS evaluation produced zero rational weight.");
        result = new P2(value.X / value.W, value.Y / value.W);
        return value.W;
    }

    private static List<P2> FlattenPath(JsonElement path, double tolerance, string label)
    {
        JsonElement segments = RequiredArray(path, "segments");
        // Wall/path centre-lines may be open. Polygon ring chains use
        // FlattenSegments, which intentionally requires a closed boundary.
        List<P2> points = FlattenSegmentSequence(segments, tolerance, label);
        bool closed = GetBoolean(path, "closed");
        if (closed)
        {
            Require(Distance(points[0], points[^1]) <= tolerance, $"{label} is marked closed but is open.");
            points[^1] = points[0];
            Require(!SelfIntersects(points, tolerance), $"{label} self-intersects.");
        }
        else
        {
            Require(Distance(points[0], points[^1]) > tolerance, $"{label} is marked open but is closed.");
        }
        return points;
    }

    private static bool ContainedBy(List<PolygonComponent> outer, List<PolygonComponent> inner, double tolerance)
    {
        foreach (PolygonComponent part in inner)
        {
            bool found = false;
            foreach (PolygonComponent parent in outer)
            {
                bool vertices = part.Outer.Take(part.Outer.Count - 1).All(p => PointLocation(p, parent.Outer, tolerance) >= 0);
                bool edges = part.Outer.Zip(part.Outer.Skip(1), (a, b) => Mid(a, b))
                    .All(p => PointLocation(p, parent.Outer, tolerance) >= 0);
                bool noCross = !RingsProperlyCross(part.Outer, parent.Outer, tolerance);
                bool holes = parent.Holes.All(h => part.Outer.Take(part.Outer.Count - 1).All(p => PointLocation(p, h, tolerance) == -1) && !RingsIntersect(part.Outer, h, tolerance));
                if (vertices && edges && noCross && holes) { found = true; break; }
            }
            if (!found) return false;
        }
        return true;
    }

    private static bool PointInGeometry(P2 point, List<PolygonComponent> components, double tolerance) =>
        components.Any(p => PointLocation(point, p.Outer, tolerance) >= 0 &&
            p.Holes.All(h => PointLocation(point, h, tolerance) < 0));

    private static bool PointInComponent(P2 point, PolygonComponent component, double tolerance) =>
        PointLocation(point, component.Outer, tolerance) == 1 &&
        component.Holes.All(hole => PointLocation(point, hole, tolerance) < 0);

    private static bool Overlaps(IReadOnlyList<PolygonComponent> a, IReadOnlyList<PolygonComponent> b, double tolerance)
    {
        foreach (PolygonComponent x in a)
        foreach (PolygonComponent y in b)
        {
            if (RingsProperlyCross(x.Outer, y.Outer, tolerance)) return true;

            // Samples must belong to the source component as well as the target.
            // Without the source-hole test, a ring centroid inside its own void
            // can be mistaken for occupied floor area (e.g. a pitch inside an oval bowl).
            if (InteriorSamples(x.Outer).Any(p =>
                PointInComponent(p, x, tolerance) && PointInComponent(p, y, tolerance))) return true;
            if (InteriorSamples(y.Outer).Any(p =>
                PointInComponent(p, y, tolerance) && PointInComponent(p, x, tolerance))) return true;
        }
        return false;
    }

    private static IEnumerable<P2> InteriorSamples(List<P2> ring)
    {
        double x = ring.Take(ring.Count - 1).Average(p => p.X);
        double y = ring.Take(ring.Count - 1).Average(p => p.Y);
        yield return new P2(x, y);
        for (int i = 0; i < ring.Count - 1; i++)
            yield return Mid(ring[i], ring[i + 1]) * 0.999999 + new P2(x, y) * 0.000001;
    }

    private static double SharedBoundaryLength(IReadOnlyList<PolygonComponent> a, IReadOnlyList<PolygonComponent> b, double tolerance)
    {
        double total = 0;
        foreach (PolygonComponent x in a)
        foreach (PolygonComponent y in b)
        for (int i = 0; i < x.Outer.Count - 1; i++)
        for (int j = 0; j < y.Outer.Count - 1; j++)
        {
            P2 p = x.Outer[i], q = x.Outer[i + 1], r = y.Outer[j], s = y.Outer[j + 1];
            P2 d = q - p;
            double length = Length(d);
            if (length <= tolerance || Math.Abs(Cross(d, r - p)) > tolerance * length ||
                Math.Abs(Cross(d, s - p)) > tolerance * length) continue;
            P2 unit = d * (1.0 / length);
            double r0 = Dot(r - p, unit), s0 = Dot(s - p, unit);
            double overlap = Math.Min(length, Math.Max(r0, s0)) - Math.Max(0, Math.Min(r0, s0));
            if (overlap > tolerance) total += overlap;
        }
        return total;
    }

    private static double PathLength(List<P2> path) =>
        path.Zip(path.Skip(1), (a, b) => Distance(a, b)).Sum();

    private static IEnumerable<(int I, int J, P2 A, P2 B, P2 C, P2 D)> CandidateSegmentPairs(
        List<P2> a, List<P2> b, double tolerance)
    {
        var indexedB = Enumerable.Range(0, b.Count - 1)
            .Select(j =>
            {
                P2 c = b[j], d = b[j + 1];
                return (MinX: Math.Min(c.X, d.X), MaxX: Math.Max(c.X, d.X),
                    MinY: Math.Min(c.Y, d.Y), MaxY: Math.Max(c.Y, d.Y),
                    J: j, C: c, D: d);
            })
            .OrderBy(item => item.MinX)
            .ToArray();
        foreach (int i in Enumerable.Range(0, a.Count - 1))
        {
            P2 p = a[i], q = a[i + 1];
            double minX = Math.Min(p.X, q.X), maxX = Math.Max(p.X, q.X);
            double minY = Math.Min(p.Y, q.Y), maxY = Math.Max(p.Y, q.Y);
            foreach (var item in indexedB)
            {
                if (item.MinX > maxX + tolerance) break;
                if (item.MaxX < minX - tolerance ||
                    item.MaxY < minY - tolerance ||
                    item.MinY > maxY + tolerance) continue;
                yield return (i, item.J, p, q, item.C, item.D);
            }
        }
    }

    private static bool SelfIntersects(List<P2> ring, double tolerance)
    {
        foreach (var pair in CandidateSegmentPairs(ring, ring, tolerance))
        {
            if (pair.J <= pair.I || pair.J == pair.I + 1 ||
                (pair.I == 0 && pair.J == ring.Count - 2)) continue;
            if (SegmentsIntersect(pair.A, pair.B, pair.C, pair.D, tolerance))
                return true;
        }
        return false;
    }

    private static bool RingsIntersect(List<P2> a, List<P2> b, double tolerance) =>
        CandidateSegmentPairs(a, b, tolerance)
            .Any(pair => SegmentsIntersect(pair.A, pair.B, pair.C, pair.D, tolerance));

    private static bool RingsProperlyCross(List<P2> a, List<P2> b, double tolerance) =>
        CandidateSegmentPairs(a, b, tolerance)
            .Any(pair => ProperSegmentsCross(pair.A, pair.B, pair.C, pair.D, tolerance));

    private static bool SegmentsIntersect(P2 a, P2 b, P2 c, P2 d, double tolerance)
    {
        double o1 = Cross(b - a, c - a), o2 = Cross(b - a, d - a);
        double o3 = Cross(d - c, a - c), o4 = Cross(d - c, b - c);
        double threshold = tolerance * Math.Max(1, Math.Max(Distance(a, b), Distance(c, d)));
        bool proper = ((o1 > threshold && o2 < -threshold) || (o1 < -threshold && o2 > threshold)) &&
                      ((o3 > threshold && o4 < -threshold) || (o3 < -threshold && o4 > threshold));
        return proper || (Math.Abs(o1) <= threshold && OnSegment(c, a, b, tolerance)) ||
               (Math.Abs(o2) <= threshold && OnSegment(d, a, b, tolerance)) ||
               (Math.Abs(o3) <= threshold && OnSegment(a, c, d, tolerance)) ||
               (Math.Abs(o4) <= threshold && OnSegment(b, c, d, tolerance));
    }

    private static bool ProperSegmentsCross(P2 a, P2 b, P2 c, P2 d, double tolerance)
    {
        double o1 = Cross(b - a, c - a), o2 = Cross(b - a, d - a);
        double o3 = Cross(d - c, a - c), o4 = Cross(d - c, b - c);
        double threshold = tolerance * Math.Max(1, Math.Max(Distance(a, b), Distance(c, d)));
        return ((o1 > threshold && o2 < -threshold) || (o1 < -threshold && o2 > threshold)) &&
               ((o3 > threshold && o4 < -threshold) || (o3 < -threshold && o4 > threshold));
    }

    private static bool OnSegment(P2 p, P2 a, P2 b, double tolerance)
    {
        P2 d = b - a;
        return p.X >= Math.Min(a.X, b.X) - tolerance && p.X <= Math.Max(a.X, b.X) + tolerance &&
               p.Y >= Math.Min(a.Y, b.Y) - tolerance && p.Y <= Math.Max(a.Y, b.Y) + tolerance &&
               Math.Abs(Cross(d, p - a)) <= tolerance * Math.Max(1, Length(d));
    }

    // 1=inside, 0=boundary, -1=outside.
    private static int PointLocation(P2 p, List<P2> ring, double tolerance)
    {
        bool inside = false;
        for (int i = 0; i < ring.Count - 1; i++)
        {
            P2 a = ring[i], b = ring[i + 1];
            if (OnSegment(p, a, b, tolerance)) return 0;
            if ((a.Y > p.Y) != (b.Y > p.Y))
            {
                double x = (b.X - a.X) * (p.Y - a.Y) / (b.Y - a.Y) + a.X;
                if (p.X < x) inside = !inside;
            }
        }
        return inside ? 1 : -1;
    }

    private static double SignedArea(List<P2> points)
    {
        double area = 0;
        for (int i = 0; i < points.Count - 1; i++)
            area += points[i].X * points[i + 1].Y - points[i + 1].X * points[i].Y;
        return area / 2.0;
    }

    private static List<double[]> FrameChain(ValidationContext context, string frameId)
    {
        var chain = new List<double[]>();
        var visited = new HashSet<string>(StringComparer.Ordinal);
        string current = frameId;
        while (current != context.SiteFrameId)
        {
            Require(visited.Add(current), $"Coordinate-frame parent cycle at '{current}'.");
            Require(context.Frames.TryGetValue(current, out Frame? frame),
                $"Unknown coordinate frame '{current}'.");
            Require(frame!.Parent is not null && frame.Matrix is not null,
                $"Coordinate frame '{current}' does not connect to the site frame.");
            chain.Add(frame!.Matrix!);
            current = frame.Parent!;
        }
        return chain;
    }

    private static P2 TransformToSite(ValidationContext context, string frameId, P2 point)
    {
        double x = point.X, y = point.Y, z = 0;
        foreach (double[] m in FrameChain(context, frameId))
        {
            double nx = m[0] * x + m[1] * y + m[2] * z + m[3];
            double ny = m[4] * x + m[5] * y + m[6] * z + m[7];
            double nz = m[8] * x + m[9] * y + m[10] * z + m[11];
            x = nx; y = ny; z = nz;
        }
        return new P2(x, y);
    }

    private static void ValidateFrameAxes(JsonElement frame, string id)
    {
        var axes = new List<double[]>();
        foreach (string name in new[] { "x_axis", "y_axis", "z_axis" })
        {
            double[] axis = ReadNumbers(RequiredArray(frame, name), 3, $"coordinate_frame[{id}].{name}");
            Require(Math.Abs(Math.Sqrt(axis.Sum(v => v * v)) - 1) <= 1e-6,
                $"Coordinate frame '{id}' axes must be unit vectors.");
            axes.Add(axis);
        }
        for (int i = 0; i < 3; i++)
        for (int j = i + 1; j < 3; j++)
            Require(Math.Abs(Enumerable.Range(0, 3).Sum(k => axes[i][k] * axes[j][k])) <= 1e-6,
                $"Coordinate frame '{id}' axes must be orthogonal.");
    }

    private static void ValidateRigidMatrix(double[] m, string label)
    {
        Require(m.Length == 16 && Math.Abs(m[12]) <= 1e-8 && Math.Abs(m[13]) <= 1e-8 &&
                Math.Abs(m[14]) <= 1e-8 && Math.Abs(m[15] - 1) <= 1e-8,
            $"{label} must be a 4x4 affine homogeneous transform.");
        // v2 plan-space rings are 2D. Until tilted/sloped plane geometry has
        // a full 3D surface contract, reject tilt rather than project it into
        // XY and silently report a distorted area.
        Require(Math.Abs(m[2]) <= 1e-8 && Math.Abs(m[6]) <= 1e-8 &&
                Math.Abs(m[8]) <= 1e-8 && Math.Abs(m[9]) <= 1e-8 &&
                Math.Abs(m[10] - 1.0) <= 1e-8,
            $"{label} must preserve horizontal plan planes; tilted frames require a future 3D surface contract.");
        var columns = new[]
        {
            new[] { m[0], m[4], m[8] },
            new[] { m[1], m[5], m[9] },
            new[] { m[2], m[6], m[10] }
        };
        for (int i = 0; i < 3; i++)
        {
            Require(Math.Abs(Math.Sqrt(columns[i].Sum(v => v * v)) - 1) <= 1e-6,
                $"{label} must not scale coordinates.");
            for (int j = i + 1; j < 3; j++)
                Require(Math.Abs(Enumerable.Range(0, 3).Sum(k => columns[i][k] * columns[j][k])) <= 1e-6,
                    $"{label} must not shear coordinates.");
        }
    }

    private static void ValidateUncertainty(JsonElement root)
    {
        JsonElement items = RequiredArray(root, "uncertainty_register");
        bool unresolved = items.EnumerateArray().Any(item =>
        {
            string status = GetString(item, "status");
            return status is "unknown" or "assumed";
        });
        string disposition = GetString(root, "planning_disposition");
        Require(unresolved ? disposition == "requires_clarification" : disposition == "actions_proposed",
            "Unknown/assumed inputs must produce requires_clarification; a proposal requires a resolved uncertainty register.");
    }

    private sealed record Summary(string ProjectId, string SiteId, int BuildingCount, int LevelCount);

    private static Summary BuildSummary(JsonElement root, ValidationContext context)
    {
        int levels = RequiredArray(root, "buildings").EnumerateArray()
            .Sum(building => RequiredArray(building, "levels").GetArrayLength());
        return new Summary(GetString(RequiredObject(root, "project"), "id"), context.SiteId,
            RequiredArray(root, "buildings").GetArrayLength(), levels);
    }

    private static P2 ReadPoint(JsonElement point, string label)
    {
        Require(point.ValueKind == JsonValueKind.Array && point.GetArrayLength() == 2, $"{label} must be a 2D point.");
        return new P2(Finite(point[0], label + "[0]"), Finite(point[1], label + "[1]"));
    }

    private static double[] ReadNumbers(JsonElement array, int count, string label)
    {
        Require(array.ValueKind == JsonValueKind.Array && array.GetArrayLength() == count,
            $"{label} must contain {count} numbers.");
        return array.EnumerateArray().Select((item, index) => Finite(item, $"{label}[{index}]")).ToArray();
    }

    private static JsonElement RequiredObject(JsonElement value, string key)
    {
        Require(value.ValueKind == JsonValueKind.Object &&
                value.TryGetProperty(key, out JsonElement item) && item.ValueKind == JsonValueKind.Object,
            $"{key} must be an object.");
        return value.GetProperty(key);
    }

    private static JsonElement RequiredArray(JsonElement value, string key)
    {
        Require(value.ValueKind == JsonValueKind.Object &&
                value.TryGetProperty(key, out JsonElement item) && item.ValueKind == JsonValueKind.Array,
            $"{key} must be an array.");
        return value.GetProperty(key);
    }

    private static JsonElement RequiredProperty(JsonElement value, string key)
    {
        Require(value.ValueKind == JsonValueKind.Object && value.TryGetProperty(key, out _),
            $"{key} is required.");
        return value.GetProperty(key);
    }

    private static string NonEmpty(JsonElement value, string key, string label)
    {
        string result = GetString(value, key);
        Require(!string.IsNullOrWhiteSpace(result), $"{label} must be non-empty.");
        return result;
    }

    private static string GetString(JsonElement value, string key)
    {
        Require(value.ValueKind == JsonValueKind.Object && value.TryGetProperty(key, out JsonElement item) &&
                item.ValueKind == JsonValueKind.String, $"{key} must be a string.");
        return value.GetProperty(key).GetString() ?? "";
    }

    private static string? OptionalString(JsonElement value, string key)
    {
        if (!value.TryGetProperty(key, out JsonElement item) || item.ValueKind == JsonValueKind.Null)
            return null;
        Require(item.ValueKind == JsonValueKind.String, $"{key} must be a string or null.");
        return item.GetString();
    }

    private static bool GetBoolean(JsonElement value, string key)
    {
        Require(value.ValueKind == JsonValueKind.Object && value.TryGetProperty(key, out JsonElement item) &&
                (item.ValueKind == JsonValueKind.True || item.ValueKind == JsonValueKind.False),
            $"{key} must be boolean.");
        return value.GetProperty(key).GetBoolean();
    }

    private static double Number(JsonElement value, string key, bool positive = false,
        double? minimum = null, double? maximum = null)
    {
        double result = Finite(RequiredProperty(value, key), key);
        Require(!positive || result > 0, $"{key} must be positive.");
        if (minimum.HasValue && result < minimum.Value)
            throw new InvalidDataException($"{key} must be at least {minimum.Value}.");
        if (maximum.HasValue && result > maximum.Value)
            throw new InvalidDataException($"{key} must be at most {maximum.Value}.");
        return result;
    }

    private static double Finite(JsonElement value, string label)
    {
        Require(value.ValueKind == JsonValueKind.Number && value.TryGetDouble(out double number) &&
                double.IsFinite(number), $"{label} must be a finite number.");
        return value.GetDouble();
    }

    private static List<string> ReadStringArray(JsonElement value, string key)
    {
        if (!value.TryGetProperty(key, out JsonElement array) || array.ValueKind == JsonValueKind.Null)
            return new List<string>();
        Require(array.ValueKind == JsonValueKind.Array, $"{key} must be an array.");
        return array.EnumerateArray().Select(item =>
        {
            Require(item.ValueKind == JsonValueKind.String, $"{key} entries must be strings.");
            return item.GetString() ?? "";
        }).ToList();
    }

    private static void CheckArrayLimit(JsonElement array, string name) =>
        Require(array.GetArrayLength() <= MaxObjectsPerCollection, $"{name} exceeds the runtime object limit.");

    private static void AddId(ValidationContext context, string id, string label) =>
        Require(context.ObjectIds.Add(id), $"{label} duplicates stable object ID '{id}'.");

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidDataException(message);
    }

    private static P2 Mid(P2 a, P2 b) => (a + b) * 0.5;
    private static double Distance(P2 a, P2 b) => Length(a - b);
    private static double Length(P2 a) => Math.Sqrt(a.X * a.X + a.Y * a.Y);
    private static double Dot(P2 a, P2 b) => a.X * b.X + a.Y * b.Y;
    private static double Cross(P2 a, P2 b) => a.X * b.Y - a.Y * b.X;
    private static double DegreesToRadians(double value) => value * Math.PI / 180.0;

    private static double PointLineDistance(P2 point, P2 a, P2 b)
    {
        P2 d = b - a;
        double length2 = Dot(d, d);
        if (length2 <= Eps) return Distance(point, a);
        double t = Math.Clamp(Dot(point - a, d) / length2, 0, 1);
        return Distance(point, a + d * t);
    }
}
