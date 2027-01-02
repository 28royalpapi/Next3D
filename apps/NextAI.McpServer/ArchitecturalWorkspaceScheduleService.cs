using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Produces deterministic, read-only architectural schedules from a saved
/// Next3D semantic model and its geometry-validated net room areas.
/// Schedules report source status and omissions; they do not infer approvals,
/// statutory compliance, product certification or construction readiness.
/// </summary>
internal static class ArchitecturalWorkspaceScheduleService
{
    public static object GetSchedules(string projectId, int revision = 0)
    {
        if (string.IsNullOrWhiteSpace(projectId))
            throw new InvalidDataException("project_id is required.");

        object loaded = ArchitecturalWorkspaceProjectStore.GetProject(projectId, revision);
        using JsonDocument loadedDocument = JsonDocument.Parse(JsonSerializer.Serialize(loaded));
        JsonElement root = loadedDocument.RootElement;
        JsonElement model = root.GetProperty("model");
        JsonElement validation = root.GetProperty("geometry_validation");
        string modelHash = Text(root, "model_sha256");
        int selectedRevision = root.GetProperty("revision").GetInt32();
        Require(Text(validation, "validation_status") == "PASS_GEOMETRY_AND_SEMANTIC_CONTRACT",
            "Architectural schedules require a saved model whose geometry/semantic validation passed.");

        var areaByRoom = new Dictionary<string, double>(StringComparer.Ordinal);
        foreach (JsonElement area in Items(validation, "space_areas_m2"))
        {
            string key = Text(area, "building_level_id") + "::" + Text(area, "space_id");
            if (Text(area, "area_basis") != "validated_net_polygon_area_after_holes")
                continue;
            if (area.TryGetProperty("area_m2", out JsonElement netArea) &&
                netArea.ValueKind == JsonValueKind.Number)
                areaByRoom[key] = netArea.GetDouble();
        }

        var levelRows = new List<object>();
        var roomRows = new List<object>();
        var wallRows = new List<object>();
        var openingRows = new List<object>();
        var fixtureRows = new List<object>();
        var verticalRouteRows = new List<object>();
        var levelComponentRows = new List<object>();
        var roofRows = new List<object>();
        var facadeRows = new List<object>();
        var gridAxisRows = new List<object>();
        var usageZoneRows = new List<object>();
        var levelAccessRows = Items(validation, "level_access_connectivity").Select(item => item.Clone()).ToArray();
        var unresolved = new List<string>();
        foreach (JsonElement access in levelAccessRows)
        {
            string levelId = Text(access, "level_id");
            string status = Text(access, "status");
            if (status == "ORIGIN_NOT_DECLARED")
                unresolved.Add($"{levelId}: circulation origin is not declared; room access cannot be assessed.");
            else if (status == "DISCONNECTED_OR_INCOMPLETE")
            {
                JsonElement unreachable = access.TryGetProperty("unreachable_space_ids", out JsonElement ids) &&
                    ids.ValueKind == JsonValueKind.Array ? ids : default;
                string roomIds = unreachable.ValueKind == JsonValueKind.Array
                    ? string.Join(", ", unreachable.EnumerateArray().Select(item => item.GetString() ?? string.Empty))
                    : string.Empty;
                unresolved.Add($"{levelId}: rooms are not connected to the declared circulation origin: {roomIds}.");
            }
        }

        int buildingCount = 0;
        int levelCount = 0;
        int unmatchedProfileCount = 0;
        foreach (JsonElement building in Items(model, "buildings"))
        {
            buildingCount++;
            string buildingId = Text(building, "id");

            foreach (JsonElement zone in Items(building, "usage_zones"))
            {
                string zoneId = Text(zone, "id");
                string occupancyStatus = Text(zone, "occupancy_status");
                string? occupancyClass = OptionalText(zone, "occupancy_class");
                if (occupancyStatus != "confirmed" || string.IsNullOrWhiteSpace(occupancyClass))
                    unresolved.Add($"{buildingId}/{zoneId}: usage zone occupancy classification is not confirmed.");
                usageZoneRows.Add(new
                {
                    building_id = buildingId,
                    usage_zone_id = zoneId,
                    building_use = Text(zone, "building_use"),
                    occupancy_class = occupancyClass,
                    occupancy_status = occupancyStatus,
                    area_geometry = zone.TryGetProperty("area_geometry", out JsonElement zoneGeometry) &&
                        zoneGeometry.ValueKind == JsonValueKind.Object ? zoneGeometry.Clone() : (JsonElement?)null,
                    source_status = occupancyStatus == "confirmed" && !string.IsNullOrWhiteSpace(occupancyClass)
                        ? "PROJECT_OCCUPANCY_CONFIRMED"
                        : "OCCUPANCY_CLASSIFICATION_UNCONFIRMED"
                });
            }

            foreach (JsonElement grid in Items(building, "grids"))
            {
                string gridId = Text(grid, "id");
                foreach (JsonElement axis in Items(grid, "axes"))
                {
                    gridAxisRows.Add(new
                    {
                        building_id = buildingId,
                        grid_id = gridId,
                        grid_kind = Text(grid, "kind"),
                        coordinate_frame_id = Text(grid, "coordinate_frame_id"),
                        origin_mm = grid.TryGetProperty("origin_mm", out JsonElement origin) && origin.ValueKind == JsonValueKind.Array
                            ? origin.Clone() : (JsonElement?)null,
                        x_axis_vector = grid.TryGetProperty("x_axis_vector", out JsonElement xAxis) && xAxis.ValueKind == JsonValueKind.Array
                            ? xAxis.Clone() : (JsonElement?)null,
                        y_axis_vector = grid.TryGetProperty("y_axis_vector", out JsonElement yAxis) && yAxis.ValueKind == JsonValueKind.Array
                            ? yAxis.Clone() : (JsonElement?)null,
                        axis_id = Text(axis, "id"),
                        axis_kind = Text(axis, "axis_kind"),
                        coordinate = OptionalNumber(axis, "coordinate"),
                        angle_degrees = OptionalNumber(axis, "angle_degrees"),
                        radius_mm = OptionalNumber(axis, "radius_mm"),
                        label = OptionalText(axis, "label")
                    });
                }
            }

            foreach (JsonElement level in Items(building, "levels"))
            {
                levelCount++;
                string levelId = Text(level, "id");
                string levelName = Text(level, "name");
                var levelAreaKeys = areaByRoom.Keys
                    .Where(key => key.StartsWith(levelId + "::", StringComparison.Ordinal))
                    .ToArray();
                double levelNetRoomArea = levelAreaKeys.Sum(key => areaByRoom[key]);

                int roomCount = 0;
                string circulationOrigin = OptionalText(level, "circulation_origin_space_id") ?? string.Empty;
                foreach (JsonElement space in Items(level, "spaces"))
                {
                    roomCount++;
                    string spaceId = Text(space, "id");
                    string spaceName = Text(space, "name");
                    string spaceType = Text(space, "space_type");
                    string areaKey = levelId + "::" + spaceId;
                    bool hasMeasuredNetArea = areaByRoom.TryGetValue(areaKey, out double measuredNetArea);
                    double? targetArea = OptionalNumber(space, "target_area_m2");
                    bool profileRegistered = ArchitecturalSpaceProgramCatalog.ContainsProfile(spaceType);
                    if (!hasMeasuredNetArea)
                        unresolved.Add($"{buildingId}/{levelId}/{spaceId}: validated net room area is unavailable.");
                    if (!profileRegistered)
                    {
                        unmatchedProfileCount++;
                        unresolved.Add($"{buildingId}/{levelId}/{spaceId}: space type '{spaceType}' does not exactly match a registered profile ID; confirm its custom-room function.");
                    }

                    double? deviation = hasMeasuredNetArea && targetArea.HasValue
                        ? measuredNetArea - targetArea.Value : null;
                    roomRows.Add(new
                    {
                        building_id = buildingId,
                        level_id = levelId,
                        level_name = levelName,
                        space_id = spaceId,
                        name = spaceName,
                        space_type = spaceType,
                        usage_zone_id = OptionalText(space, "usage_zone_id"),
                        room_profile_status = profileRegistered ? "REGISTERED_PROFILE_ID_OR_ALIAS" : "CUSTOM_OR_UNMATCHED_PROFILE",
                        net_area_m2 = hasMeasuredNetArea ? measuredNetArea : (double?)null,
                        area_basis = hasMeasuredNetArea ? "validated_net_polygon_area_after_holes" : "NOT_AVAILABLE",
                        target_area_m2 = targetArea,
                        minimum_area_m2 = OptionalNumber(space, "minimum_area_m2"),
                        maximum_area_m2 = OptionalNumber(space, "maximum_area_m2"),
                        target_deviation_m2 = deviation,
                        area_dimension_status = Text(space, "dimension_status"),
                        occupancy = OptionalInteger(space, "occupancy"),
                        adjacent_to = CloneArray(space, "adjacent_to"),
                        separated_from = CloneArray(space, "separated_from"),
                        boundary_wall_ids = CloneArray(space, "boundary_wall_ids"),
                        furniture_fixture_count = Items(space, "furniture_and_fixtures").Count(),
                        source_status = Text(space, "dimension_status") is "confirmed" or "measured"
                            ? "SOURCE_DIMENSION_CONFIRMED_OR_MEASURED"
                            : "DRAFT_OR_UNCONFIRMED_SOURCE"
                    });

                    foreach (JsonElement fixture in Items(space, "furniture_and_fixtures"))
                    {
                        fixtureRows.Add(new
                        {
                            building_id = buildingId,
                            level_id = levelId,
                            space_id = spaceId,
                            space_name = spaceName,
                            component_id = Text(fixture, "id"),
                            component_profile_id = Text(fixture, "component_profile_id"),
                            component_type = Text(fixture, "component_type"),
                            status = Text(fixture, "status"),
                            dimension_status = Text(fixture, "dimension_status"),
                            approval_status = Text(fixture, "approval_status"),
                            geometry = fixture.TryGetProperty("geometry", out JsonElement geometry)
                                ? geometry.Clone() : (JsonElement?)null,
                            parameters = fixture.TryGetProperty("parameters", out JsonElement parameters)
                                ? parameters.Clone() : (JsonElement?)null
                        });
                    }
                }

                foreach (JsonElement wall in Items(level, "walls"))
                {
                    string wallType = Text(wall, "wall_type");
                    JsonElement layerStack = wall.TryGetProperty("layer_stack", out JsonElement layers)
                        ? layers : default;
                    int layerCount = layerStack.ValueKind == JsonValueKind.Array ? layerStack.GetArrayLength() : 0;
                    bool assemblyDefined = layerCount > 0;
                    if (!assemblyDefined && wallType is "external" or "party" or "compartment" or "retaining_interface")
                        unresolved.Add($"{buildingId}/{levelId}/{Text(wall, "id")}: {wallType} wall has no defined layer stack.");
                    wallRows.Add(new
                    {
                        building_id = buildingId,
                        level_id = levelId,
                        wall_id = Text(wall, "id"),
                        wall_type = wallType,
                        thickness_mm = OptionalNumber(wall, "thickness_mm"),
                        height_mm = OptionalNumber(wall, "height_mm"),
                        base_z_mm = OptionalNumber(wall, "base_z_mm"),
                        component_profile_id = Text(wall, "component_profile_id"),
                        material_assembly_id = OptionalText(wall, "material_assembly_id"),
                        assembly_status = assemblyDefined ? "LAYER_STACK_DEFINED_PER_MODEL" : "LAYER_STACK_MISSING",
                        layer_count = layerCount,
                        layer_stack = layerCount > 0 ? layerStack.Clone() : (JsonElement?)null,
                        host_space_ids = CloneArray(wall, "host_space_ids"),
                        geometry = wall.TryGetProperty("geometry", out JsonElement wallGeometry)
                            ? wallGeometry.Clone() : (JsonElement?)null
                    });
                }

                foreach (JsonElement opening in Items(level, "openings"))
                {
                    string kind = Text(opening, "kind");
                    string openingId = Text(opening, "id");
                    double? clearWidth = OptionalNumber(opening, "clear_opening_width_mm");
                    string swing = Text(opening, "swing");
                    bool hinged = kind == "door" && swing is "inward" or "outward";
                    bool hasSwingEnvelope = opening.TryGetProperty("swing_clearance_geometry", out JsonElement swingGeometry) &&
                        swingGeometry.ValueKind == JsonValueKind.Object;
                    if (kind == "door" && !clearWidth.HasValue)
                        unresolved.Add($"{buildingId}/{levelId}/{openingId}: door clear opening width is not declared.");
                    if (hinged && !hasSwingEnvelope)
                        unresolved.Add($"{buildingId}/{levelId}/{openingId}: hinged door has no explicit swept-area geometry.");
                    openingRows.Add(new
                    {
                        building_id = buildingId,
                        level_id = levelId,
                        opening_id = openingId,
                        kind,
                        host_wall_id = Text(opening, "host_wall_id"),
                        station_mm = OptionalNumber(opening, "station_mm"),
                        width_mm = OptionalNumber(opening, "width_mm"),
                        clear_opening_width_mm = clearWidth,
                        height_mm = OptionalNumber(opening, "height_mm"),
                        sill_height_mm = OptionalNumber(opening, "sill_height_mm"),
                        head_height_mm = OptionalNumber(opening, "head_height_mm"),
                        component_profile_id = Text(opening, "component_profile_id"),
                        dimension_status = Text(opening, "dimension_status"),
                        swing,
                        handing = Text(opening, "handing"),
                        swing_space_id = OptionalText(opening, "swing_space_id"),
                        swing_geometry_status = OptionalText(opening, "swing_geometry_status"),
                        swing_envelope_present = hasSwingEnvelope,
                        operable_type = OptionalText(opening, "operable_type"),
                        opening_state = OptionalText(opening, "opening_state"),
                        fire_rating = OptionalText(opening, "fire_rating"),
                        glazing_specification_id = OptionalText(opening, "glazing_specification_id")
                    });
                }

                foreach (JsonElement route in Items(level, "vertical_routes"))
                {
                    verticalRouteRows.Add(new
                    {
                        building_id = buildingId,
                        level_id = levelId,
                        route_id = Text(route, "id"),
                        route_type = Text(route, "route_type"),
                        from_level_id = OptionalText(route, "from_level_id"),
                        to_level_id = OptionalText(route, "to_level_id"),
                        component_profile_id = OptionalText(route, "component_profile_id"),
                        dimension_status = OptionalText(route, "dimension_status"),
                        geometry = route.TryGetProperty("geometry", out JsonElement routeGeometry)
                            ? routeGeometry.Clone() : (JsonElement?)null,
                        parameters = route.TryGetProperty("parameters", out JsonElement routeParameters)
                            ? routeParameters.Clone() : (JsonElement?)null
                    });
                }

                foreach (string collection in new[] { "floor_build_ups", "ceiling_systems", "component_instances" })
                {
                    foreach (JsonElement component in Items(level, collection))
                    {
                        levelComponentRows.Add(new
                        {
                            building_id = buildingId,
                            level_id = levelId,
                            collection,
                            component_id = Text(component, "id"),
                            component_profile_id = Text(component, "component_profile_id"),
                            component_type = Text(component, "component_type"),
                            dimension_status = Text(component, "dimension_status"),
                            approval_status = Text(component, "approval_status"),
                            parameters = component.TryGetProperty("parameters", out JsonElement parameters)
                                ? parameters.Clone() : (JsonElement?)null
                        });
                    }
                }

                levelRows.Add(new
                {
                    building_id = buildingId,
                    level_id = levelId,
                    name = levelName,
                    elevation_mm = OptionalNumber(level, "elevation_mm"),
                    circulation_origin_space_id = circulationOrigin.Length == 0 ? null : circulationOrigin,
                    open_connection_count = Items(level, "open_connections").Count(),
                    room_count = roomCount,
                    net_room_area_total_m2 = levelNetRoomArea,
                    floor_to_floor_height_mm = OptionalNumber(level, "floor_to_floor_height_mm"),
                    clear_ceiling_height_mm = OptionalNumber(level, "clear_ceiling_height_mm"),
                    slab_thickness_mm = OptionalNumber(level, "slab_thickness_mm")
                });
            }

            foreach (string collection in new[] { "roof_forms", "facade_components" })
            {
                foreach (JsonElement component in Items(building, collection))
                {
                    var row = new
                    {
                        building_id = buildingId,
                        collection,
                        component_id = Text(component, "id"),
                        component_profile_id = Text(component, "component_profile_id"),
                        component_type = Text(component, "component_type"),
                        dimension_status = Text(component, "dimension_status"),
                        approval_status = Text(component, "approval_status"),
                        parameters = component.TryGetProperty("parameters", out JsonElement parameters)
                            ? parameters.Clone() : (JsonElement?)null
                    };
                    if (collection == "roof_forms") roofRows.Add(row);
                    else facadeRows.Add(row);
                }
            }
        }

        return new
        {
            schema_version = "nextai.architectural-workspace-schedules.v1",
            schedule_status = "DRAFT_SCHEDULES_FROM_CANONICAL_MODEL",
            source = new
            {
                workspace = Text(root, "workspace"),
                project_id = Text(root.GetProperty("manifest"), "project_id"),
                revision = selectedRevision,
                model_sha256 = modelHash,
                geometry_semantic_validation = Text(validation, "validation_status"),
                source_of_net_areas = "canonical_v2_validator_validated_net_polygon_area_after_holes"
            },
            summary = new
            {
                building_count = buildingCount,
                level_count = levelCount,
                room_count = roomRows.Count,
                wall_count = wallRows.Count,
                opening_count = openingRows.Count,
                furniture_fixture_count = fixtureRows.Count,
                vertical_route_count = verticalRouteRows.Count,
                floor_ceiling_component_count = levelComponentRows.Count,
                roof_count = roofRows.Count,
                facade_component_count = facadeRows.Count,
                grid_axis_count = gridAxisRows.Count,
                usage_zone_count = usageZoneRows.Count,
                levels_with_circulation_origin = levelAccessRows.Count(item => Text(item, "origin_space_id").Length > 0),
                levels_with_disconnected_access = levelAccessRows.Count(item => Text(item, "status") == "DISCONNECTED_OR_INCOMPLETE"),
                rooms_with_unmatched_profile = unmatchedProfileCount,
                unresolved_item_count = unresolved.Count
            },
            level_schedule = levelRows,
            room_schedule = roomRows,
            wall_schedule = wallRows,
            door_window_schedule = openingRows,
            furniture_fixture_schedule = fixtureRows,
            vertical_circulation_schedule = verticalRouteRows,
            floor_ceiling_component_schedule = levelComponentRows,
            roof_schedule = roofRows,
            facade_schedule = facadeRows,
            grid_schedule = gridAxisRows,
            usage_zone_schedule = usageZoneRows,
            level_access_connectivity = levelAccessRows,
            unresolved_items = unresolved,
            code_compliance_status = "NOT_ASSESSED",
            fire_life_safety_status = "NOT_ASSESSED",
            accessibility_status = "NOT_ASSESSED",
            environmental_performance_status = "NOT_ASSESSED",
            structural_adequacy_status = "NOT_IN_SCOPE",
            native_application_commands_used = false,
            native_host_execution_status = "NOT_EXECUTED",
            export_status = "NOT_REQUESTED",
            mutation_permitted = false,
            professional_approval = "NOT_PROVIDED",
            acceptance_note = "Schedules are an indexed read-only extraction of the saved semantic model. They do not verify statutory compliance, fire/acoustic/thermal performance, product certifications, structural design, construction readiness or professional approval."
        };
    }

    private static IEnumerable<JsonElement> Items(JsonElement owner, string property)
    {
        if (owner.ValueKind == JsonValueKind.Object &&
            owner.TryGetProperty(property, out JsonElement value) &&
            value.ValueKind == JsonValueKind.Array)
            return value.EnumerateArray().Select(item => item.Clone()).ToArray();
        return System.Array.Empty<JsonElement>();
    }

    private static JsonElement CloneArray(JsonElement owner, string property)
    {
        if (owner.ValueKind == JsonValueKind.Object &&
            owner.TryGetProperty(property, out JsonElement value) &&
            value.ValueKind == JsonValueKind.Array)
            return value.Clone();
        using JsonDocument empty = JsonDocument.Parse("[]");
        return empty.RootElement.Clone();
    }

    private static string Text(JsonElement owner, string property) =>
        owner.ValueKind == JsonValueKind.Object &&
        owner.TryGetProperty(property, out JsonElement value) &&
        value.ValueKind == JsonValueKind.String
            ? value.GetString() ?? string.Empty : string.Empty;

    private static string? OptionalText(JsonElement owner, string property)
    {
        string value = Text(owner, property);
        return value.Length == 0 ? null : value;
    }

    private static double? OptionalNumber(JsonElement owner, string property) =>
        owner.ValueKind == JsonValueKind.Object &&
        owner.TryGetProperty(property, out JsonElement value) &&
        value.ValueKind == JsonValueKind.Number
            ? value.GetDouble() : null;

    private static int? OptionalInteger(JsonElement owner, string property) =>
        owner.ValueKind == JsonValueKind.Object &&
        owner.TryGetProperty(property, out JsonElement value) &&
        value.TryGetInt32(out int result)
            ? result : null;

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidDataException(message);
    }
}
