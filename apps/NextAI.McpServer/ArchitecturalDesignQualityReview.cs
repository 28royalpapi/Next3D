using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Preliminary architectural design-quality screening for the internal Next3D model.
/// It is deliberately separate from geometry validation and statutory compliance.
/// It reports explicit gaps and review prompts; it never produces a compensating score.
/// </summary>
internal static class ArchitecturalDesignQualityReview
{
    public static object Review(string modelJson)
    {
        if (string.IsNullOrWhiteSpace(modelJson) || modelJson.Length > 1_000_000)
            throw new InvalidDataException("Architectural design-quality review requires a non-empty model of at most 1 MB.");

        JsonDocument modelDocument;
        try
        {
            modelDocument = JsonDocument.Parse(modelJson);
        }
        catch (JsonException ex)
        {
            return Failure("MODEL_JSON_INVALID", ex.Message);
        }

        using (modelDocument)
        {
            JsonElement model = modelDocument.RootElement;
            JsonDocument validationDocument = JsonDocument.Parse(
                JsonSerializer.Serialize(ArchitecturalBuildingModelV2Validator.Validate(modelJson)));
            using (validationDocument)
            {
                JsonElement validation = validationDocument.RootElement;
                if (Text(validation, "validation_status") != "PASS_GEOMETRY_AND_SEMANTIC_CONTRACT")
                {
                    string detail = validation.TryGetProperty("errors", out JsonElement errors) &&
                        errors.ValueKind == JsonValueKind.Array
                        ? string.Join(" | ", errors.EnumerateArray().Select(item => item.ToString()))
                        : "The canonical geometry/semantic validator did not pass.";
                    return Failure("GEOMETRY_SEMANTIC_GATE_FAILED", detail);
                }

                var findings = new List<object>();
                var gateStatuses = new Dictionary<string, string>(StringComparer.Ordinal);
                int blockingCount = 0, majorCount = 0, reviewCount = 0, informationCount = 0;

                void Add(string id, string category, string severity, string subjectType,
                    string subjectId, string title, string message, string basis, string resolution)
                {
                    findings.Add(new
                    {
                        finding_id = id,
                        category,
                        severity,
                        subject_type = subjectType,
                        subject_id = subjectId,
                        title,
                        message,
                        basis,
                        recommended_resolution = resolution
                    });
                    switch (severity)
                    {
                        case "blocker": blockingCount++; break;
                        case "major": majorCount++; break;
                        case "review": reviewCount++; break;
                        default: informationCount++; break;
                    }
                }

                JsonElement project = model.GetProperty("project");
                bool jurisdictionConfirmed = Text(project, "jurisdiction_status") == "confirmed" &&
                    !string.IsNullOrWhiteSpace(Text(project, "jurisdiction"));
                bool authorityRecorded = !string.IsNullOrWhiteSpace(Text(project, "authority"));
                bool codeBasisRecorded = !string.IsNullOrWhiteSpace(Text(project, "code_basis_id"));
                bool codeEditionRecorded = !string.IsNullOrWhiteSpace(Text(project, "code_edition"));
                string amendmentsStatus = Text(project, "code_amendments_status");
                bool amendmentIdsPresent = project.TryGetProperty("code_amendment_ids", out JsonElement amendmentIds) &&
                    amendmentIds.ValueKind == JsonValueKind.Array && amendmentIds.GetArrayLength() > 0;
                bool amendmentsResolved = amendmentsStatus is "confirmed_none" or "not_applicable" ||
                    (amendmentsStatus == "listed" && amendmentIdsPresent);
                if (!jurisdictionConfirmed || !authorityRecorded || !codeBasisRecorded ||
                    !codeEditionRecorded || !amendmentsResolved)
                {
                    var missing = new List<string>();
                    if (!jurisdictionConfirmed) missing.Add("confirmed project jurisdiction");
                    if (!authorityRecorded) missing.Add("approving authority");
                    if (!codeBasisRecorded) missing.Add("selected code/standard basis identifier");
                    if (!codeEditionRecorded) missing.Add("exact code/standard edition");
                    if (!amendmentsResolved) missing.Add("confirmed amendment disposition and exact amendment identifiers, if applicable");
                    Add("PROJECT_DESIGN_BASIS_INCOMPLETE", "project_basis", "blocker", "project",
                        Text(project, "id"), "Project design basis is incomplete",
                        "A code-aware architectural review cannot be selected until the following are recorded: " +
                        string.Join(", ", missing) + ".",
                        "Project-level information supplied in the semantic model.",
                        "Record and confirm the jurisdiction, approving authority, exact code/standard edition, and whether jurisdictional amendments apply before regulatory checks.");
                    gateStatuses["project_code_basis"] = "BLOCKED";
                }
                else gateStatuses["project_code_basis"] = "RECORDED_NOT_YET_VERIFIED";

                using JsonDocument catalogueDocument = JsonDocument.Parse(
                    JsonSerializer.Serialize(ArchitecturalSpaceProgramCatalog.GetCatalogue()));
                JsonElement catalogue = catalogueDocument.RootElement.GetProperty("catalogue");
                var profiles = new Dictionary<string, JsonElement>(StringComparer.Ordinal);
                var aliases = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                foreach (JsonElement profile in catalogue.GetProperty("profiles").EnumerateArray())
                {
                    string profileId = Text(profile, "profile_id");
                    if (profileId.Length == 0) continue;
                    profiles[profileId] = profile.Clone();
                    aliases[profileId] = profileId;
                    if (profile.TryGetProperty("aliases", out JsonElement profileAliases) &&
                        profileAliases.ValueKind == JsonValueKind.Array)
                    {
                        foreach (JsonElement alias in profileAliases.EnumerateArray())
                        {
                            string key = alias.GetString() ?? string.Empty;
                            if (key.Length > 0 && !aliases.ContainsKey(key))
                                aliases[key] = profileId;
                        }
                    }
                }

                JsonElement buildings = model.GetProperty("buildings");
                int spaceCount = 0, openingCount = 0, wallCount = 0, multiLevelBuildingCount = 0;
                int wallsWithoutLayerStack = 0;
                int roomsRequiringDaylight = 0, roomsWithModeledDaylightOpening = 0;
                int roomsWithoutModeledDaylightOpening = 0, roomsOutsideAreaGuideline = 0, roomsWithoutNetArea = 0;
                int roomsWithProfile = 0, roomsWithoutProfile = 0;
                int roomsWithoutUsageZone = 0, roomsWithProfileUseConflict = 0, usageZonesWithoutConfirmedOccupancy = 0;
                int doorsWithoutClearWidth = 0, doorsWithoutSwingEnvelope = 0, doorsWithUnconfirmedSwingEnvelope = 0;
                int windowsWithUnconfirmedDimensions = 0;
                int levelsWithoutCirculationOrigin = 0, levelsWithDisconnectedAccess = 0, levelsWithConnectedModeledAccess = 0;
                foreach (JsonElement building in buildings.EnumerateArray())
                {
                    JsonElement levels = building.GetProperty("levels");
                    JsonElement usageZones = building.TryGetProperty("usage_zones", out JsonElement usageZoneNode) &&
                        usageZoneNode.ValueKind == JsonValueKind.Array
                            ? usageZoneNode : default;
                    var usageZonesById = usageZones.ValueKind == JsonValueKind.Array
                        ? usageZones.EnumerateArray().ToDictionary(
                            zone => Text(zone, "id"), zone => zone, StringComparer.Ordinal)
                        : new Dictionary<string, JsonElement>(StringComparer.Ordinal);
                    if (levels.GetArrayLength() > 1) multiLevelBuildingCount++;
                    if (usageZones.ValueKind != JsonValueKind.Array || usageZones.GetArrayLength() == 0)
                    {
                        Add("BUILDING_USAGE_ZONES_MISSING", "room_programme", "blocker", "building",
                            Text(building, "id"), "Building use and occupancy zones are not classified",
                            "No explicit building usage zones are recorded, so room-profile applicability and occupancy-specific architectural checks cannot be selected.",
                            "Canonical building semantic model usage_zones collection.",
                            "Classify the building into explicit use/occupancy zones and assign each space to its zone before code-aware architectural review.");
                    }
                    else
                    {
                        foreach (JsonElement zone in usageZones.EnumerateArray())
                        {
                            if (Text(zone, "occupancy_status") != "confirmed" ||
                                string.IsNullOrWhiteSpace(Text(zone, "occupancy_class")))
                                usageZonesWithoutConfirmedOccupancy++;
                        }
                    }
                    foreach (JsonElement level in levels.EnumerateArray())
                    {
                        JsonElement spaces = level.GetProperty("spaces");
                        JsonElement walls = level.GetProperty("walls");
                        JsonElement openings = level.GetProperty("openings");
                        openingCount += openings.GetArrayLength();
                        wallCount += walls.GetArrayLength();
                        var wallsById = walls.EnumerateArray().ToDictionary(
                            wall => Text(wall, "id"), wall => wall, StringComparer.Ordinal);
                        var areaBySpace = ReadAreas(validation, Text(level, "id"));

                        foreach (JsonElement space in spaces.EnumerateArray())
                        {
                            spaceCount++;
                            string spaceId = Text(space, "id");
                            string spaceName = Text(space, "name");
                            string rawType = Text(space, "space_type");
                            string? profileId = aliases.TryGetValue(rawType, out string resolved) ? resolved : null;
                            if (profileId is null)
                            {
                                roomsWithoutProfile++;
                                Add("SPACE_PROFILE_UNMATCHED", "room_programme", "information", "space",
                                    spaceId, "No matching Next3D room profile",
                                    $"Space '{spaceName}' uses type '{rawType}', which has no exact or documented alias in the current room-profile catalogue.",
                                    "Versioned Next3D architectural room-profile catalogue.",
                                    "Confirm the space function and add or select the correct versioned room profile; do not silently substitute another room type.");
                            }
                            else
                            {
                                roomsWithProfile++;
                                JsonElement profile = profiles[profileId];

                                JsonElement assignedUsageZone = default;
                                bool usageZoneResolved = false;
                                string requestedUsageZoneId = Text(space, "usage_zone_id");
                                if (requestedUsageZoneId.Length > 0)
                                {
                                    usageZoneResolved = usageZonesById.TryGetValue(requestedUsageZoneId, out assignedUsageZone);
                                }
                                else if (usageZonesById.Count == 1)
                                {
                                    // One building-wide usage zone is an unambiguous project classification.
                                    // Mixed-use buildings must identify the room's exact zone.
                                    assignedUsageZone = usageZonesById.Values.Single();
                                    usageZoneResolved = true;
                                }

                                if (!usageZoneResolved)
                                {
                                    roomsWithoutUsageZone++;
                                    Add("SPACE_USAGE_ZONE_UNASSIGNED", "room_programme", usageZonesById.Count > 1 ? "blocker" : "blocker",
                                        "space", spaceId, "Space is not assigned to a building use zone",
                                        $"Space '{spaceName}' has no valid usage_zone_id. The room's applicable building use cannot be determined without a declared usage-zone relationship.",
                                        "Explicit semantic space.usage_zone_id and building.usage_zones relationships.",
                                        "Assign the space to one exact building usage zone; do not infer mixed-use zone membership from its name.");
                                }
                                else
                                {
                                    string buildingUse = Text(assignedUsageZone, "building_use");
                                    bool confirmedOccupancy = Text(assignedUsageZone, "occupancy_status") == "confirmed" &&
                                        !string.IsNullOrWhiteSpace(Text(assignedUsageZone, "occupancy_class"));
                                    if (!confirmedOccupancy)
                                    {
                                        Add("SPACE_USAGE_ZONE_OCCUPANCY_UNCONFIRMED", "room_programme", "blocker",
                                            "space", spaceId, "Space use-zone occupancy is not confirmed",
                                            $"Space '{spaceName}' belongs to usage zone '{Text(assignedUsageZone, "id")}', but the zone's occupancy classification is not confirmed.",
                                            "Building usage-zone occupancy_status and occupancy_class fields.",
                                            "Confirm the occupancy class with the project brief and applicable authority before applying occupancy-specific architectural rules.");
                                    }
                                    string[] allowedUses = profile.TryGetProperty("applicable_building_uses", out JsonElement useArray) &&
                                        useArray.ValueKind == JsonValueKind.Array
                                        ? useArray.EnumerateArray().Select(item => item.GetString() ?? string.Empty)
                                            .Where(value => value.Length > 0).ToArray()
                                        : Array.Empty<string>();
                                    if (buildingUse == "mixed_use" || buildingUse.Length == 0)
                                    {
                                        Add("SPACE_USAGE_ZONE_USE_UNRESOLVED", "room_programme", "blocker",
                                            "space", spaceId, "Space usage zone is too broad for profile applicability",
                                            $"Space '{spaceName}' is assigned to usage zone '{Text(assignedUsageZone, "id")}' with building_use '{buildingUse}', which is not a specific room functional use.",
                                            "Explicit building usage-zone building_use value.",
                                            "Assign the space to a more specific use zone such as residential, office, education or healthcare.");
                                    }
                                    else if (allowedUses.Length == 0)
                                    {
                                        Add("SPACE_PROFILE_APPLICABILITY_UNDECLARED", "room_programme", "review",
                                            "space", spaceId, "Room profile applicability is not declared",
                                            $"Profile '{profileId}' has no applicable_building_uses declaration.",
                                            "Versioned Next3D room-profile catalogue.",
                                            "Review and register the profile's supported building uses before relying on its defaults.");
                                    }
                                    else if (!allowedUses.Contains(buildingUse, StringComparer.OrdinalIgnoreCase))
                                    {
                                        roomsWithProfileUseConflict++;
                                        Add("SPACE_PROFILE_NOT_APPLICABLE_TO_BUILDING_USE", "room_programme", "blocker",
                                            "space", spaceId, "Room profile does not match the declared building use",
                                            $"Space '{spaceName}' uses profile '{profileId}', whose declared applicable uses are [{string.Join(", ", allowedUses)}], but its assigned usage zone is '{buildingUse}'.",
                                            "Room profile applicable_building_uses compared with the assigned building usage zone.",
                                            "Choose a room profile compatible with this usage zone or correct the confirmed building/space use classification.");
                                    }
                                }

                                if (areaBySpace.TryGetValue(spaceId, out double actualArea))
                                {
                                    if (profile.TryGetProperty("recommended_area_range_m2", out JsonElement band) &&
                                        band.ValueKind == JsonValueKind.Array && band.GetArrayLength() == 2)
                                    {
                                        double min = band[0].GetDouble(), max = band[1].GetDouble();
                                        if (actualArea < min || actualArea > max)
                                        {
                                            roomsOutsideAreaGuideline++;
                                            Add("SPACE_AREA_OUTSIDE_GUIDELINE", "room_programme", "review", "space",
                                                spaceId, "Room area is outside the profile guideline",
                                                $"Measured net area is {actualArea.ToString("0.##", CultureInfo.InvariantCulture)} m²; the draft Next3D guideline band for '{profileId}' is {min.ToString("0.##", CultureInfo.InvariantCulture)}–{max.ToString("0.##", CultureInfo.InvariantCulture)} m².",
                                                "Draft non-statutory room-profile guideline; not a building-code limit.",
                                                "Review the client's brief, occupancy, furniture layout and usable clear dimensions. Keep the explicit project target unless the user approves a change.");
                                        }
                                    }
                                }
                                else
                                {
                                    roomsWithoutNetArea++;
                                    Add("SPACE_NET_AREA_UNAVAILABLE", "room_programme", "review", "space",
                                        spaceId, "Net room area is unavailable to the review",
                                        "The geometry validator did not return a net area for this space.",
                                        "Canonical geometry validator output.",
                                        "Resolve the area measurement issue before judging room suitability.");
                                }

                                if (profile.TryGetProperty("opening_guidance", out JsonElement openingGuidance) &&
                                    GetBoolean(openingGuidance, "daylight"))
                                {
                                    roomsRequiringDaylight++;
                                    bool hasWindow = false;
                                    bool operableWindow = false;
                                    bool windowRelationshipUnresolved = false;
                                    foreach (JsonElement opening in openings.EnumerateArray())
                                    {
                                        if (Text(opening, "kind") != "window") continue;
                                        string hostWallId = Text(opening, "host_wall_id");
                                        if (!wallsById.TryGetValue(hostWallId, out JsonElement hostWall))
                                        {
                                            windowRelationshipUnresolved = true;
                                            continue;
                                        }
                                        bool hostMatches = ContainsString(hostWall, "host_space_ids", spaceId) ||
                                            ContainsString(space, "boundary_wall_ids", hostWallId);
                                        if (!hostMatches) continue;
                                        hasWindow = true;
                                        string operable = Text(opening, "operable_type");
                                        if (operable.Length > 0 && operable != "fixed") operableWindow = true;
                                    }
                                    if (hasWindow)
                                    {
                                        roomsWithModeledDaylightOpening++;
                                        if (GetBoolean(openingGuidance, "operable_window_preferred") && !operableWindow)
                                            Add("OPERABLE_WINDOW_PREFERENCE_UNRESOLVED", "openings_daylight", "review", "space",
                                                spaceId, "Operable window provision is not demonstrated",
                                                $"The room profile for '{profileId}' prefers an operable window, but no linked operable window is declared.",
                                                "Draft non-statutory room-profile opening guidance.",
                                                "Confirm the ventilation strategy and model the appropriate operable opening or an alternative verified ventilation approach.");
                                    }
                                    else
                                    {
                                        roomsWithoutModeledDaylightOpening++;
                                        Add("DAYLIGHT_OPENING_NOT_MODELLED", "openings_daylight", "review", "space",
                                            spaceId, "Daylight provision is not demonstrated in the model",
                                            windowRelationshipUnresolved
                                                ? $"A window/host relationship for '{spaceName}' could not be resolved."
                                                : $"The profile for '{profileId}' recommends daylight, but no window hosted by a wall serving '{spaceName}' is modelled.",
                                            "Draft non-statutory room-profile opening guidance. This screen does not calculate daylight factor, illuminance, sun exposure or compliance.",
                                            "Model the actual window/skylight/daylight strategy and carry out project-specific daylight assessment. A window count alone is not proof of adequate daylight.");
                                    }
                                }
                            }
                        }

                        foreach (JsonElement opening in openings.EnumerateArray())
                        {
                            string kind = Text(opening, "kind");
                            string openingId = Text(opening, "id");
                            string dimensionStatus = Text(opening, "dimension_status");
                            if (kind == "door")
                            {
                                if (!opening.TryGetProperty("clear_opening_width_mm", out JsonElement clearWidth) ||
                                    clearWidth.ValueKind != JsonValueKind.Number)
                                {
                                    doorsWithoutClearWidth++;
                                    Add("DOOR_CLEAR_WIDTH_NOT_DECLARED", "circulation_access", "review", "opening",
                                        openingId, "Door clear opening width is not declared",
                                        "The model contains a geometric door width but no separate clear opening width.",
                                        "Door opening semantic data; no universal numeric threshold is inferred.",
                                        "Record the manufacturer's or project-confirmed clear opening width and assess it against the selected occupancy and accessibility rules.");
                                }
                                string swing = Text(opening, "swing");
                                bool hinged = swing is "inward" or "outward";
                                bool hasSwingEnvelope = opening.TryGetProperty("swing_space_id", out JsonElement swingSpace) &&
                                    swingSpace.ValueKind == JsonValueKind.String &&
                                    opening.TryGetProperty("swing_clearance_geometry", out JsonElement swingGeometry) &&
                                    swingGeometry.ValueKind == JsonValueKind.Object;
                                if (hinged && !hasSwingEnvelope)
                                {
                                    doorsWithoutSwingEnvelope++;
                                    Add("DOOR_SWING_ENVELOPE_MISSING", "circulation_access", "review", "opening",
                                        openingId, "Door swing envelope is not modelled",
                                        $"Door '{openingId}' declares a hinged swing but has no explicit room-side swept-area polygon. The renderer and validator will not guess its hinge side.",
                                        "Door swing geometry is optional in the schema but required to assess the declared swing side and its collisions.",
                                        "Add the explicit swing space and swept-area polygon; then review its overlap with active furniture and circulation.");
                                }
                                else if (hasSwingEnvelope && Text(opening, "swing_geometry_status") != "confirmed")
                                {
                                    doorsWithUnconfirmedSwingEnvelope++;
                                    Add("DOOR_SWING_ENVELOPE_UNCONFIRMED", "circulation_access", "review", "opening",
                                        openingId, "Door swing geometry needs confirmation",
                                        $"Door '{openingId}' swing envelope is marked '{Text(opening, "swing_geometry_status")}'.",
                                        "Swing-geometry provenance field in the semantic model.",
                                        "Confirm hinge location, handing, room-side reference and swept-area geometry.");
                                }
                            }
                            else if (kind == "window" && dimensionStatus is not ("confirmed" or "measured"))
                            {
                                windowsWithUnconfirmedDimensions++;
                                Add("WINDOW_DIMENSIONS_UNCONFIRMED", "openings_daylight", "review", "opening",
                                    openingId, "Window dimensions are not confirmed",
                                    $"Window '{openingId}' is marked '{dimensionStatus}'.",
                                    "Opening dimension provenance in the semantic model.",
                                    "Confirm window width, height and sill/head levels from the brief or source drawing.");
                            }
                        }

                        foreach (JsonElement wall in walls.EnumerateArray())
                        {
                            string wallType = Text(wall, "wall_type");
                            if (wallType is "external" or "party" or "compartment" or "retaining_interface")
                            {
                                JsonElement layers = wall.TryGetProperty("layer_stack", out JsonElement layerNode)
                                    ? layerNode : default;
                                if (layers.ValueKind != JsonValueKind.Array || layers.GetArrayLength() == 0)
                                {
                                    wallsWithoutLayerStack++;
                                    Add("WALL_ASSEMBLY_NOT_DEFINED", "material_assemblies", "review", "wall",
                                        Text(wall, "id"), "Wall build-up is not defined",
                                        $"The {wallType} wall has thickness and geometry but no explicit layer stack.",
                                        "Semantic wall layer-stack data; this does not infer thermal, acoustic, fire or moisture performance.",
                                        "Define the wall's component layers, materials, thicknesses and separately verified performance requirements.");
                                }
                            }
                        }
                    }
                }

                JsonElement levelAccessReports = validation.TryGetProperty("level_access_connectivity", out JsonElement accessNode) &&
                    accessNode.ValueKind == JsonValueKind.Array ? accessNode : default;
                if (levelAccessReports.ValueKind == JsonValueKind.Array)
                {
                    foreach (JsonElement access in levelAccessReports.EnumerateArray())
                    {
                        string levelId = Text(access, "level_id");
                        string accessStatus = Text(access, "status");
                        string originId = Text(access, "origin_space_id");
                        if (accessStatus == "ORIGIN_NOT_DECLARED")
                        {
                            levelsWithoutCirculationOrigin++;
                            Add("LEVEL_CIRCULATION_ORIGIN_NOT_DECLARED", "circulation_access", "review", "level",
                                levelId, "Level circulation origin is not declared",
                                $"Level '{levelId}' has no user-confirmed circulation_origin_space_id. NextAI cannot determine whether all rooms connect to the entry or arrival point.",
                                "Explicit level.circulation_origin_space_id in the canonical v2 semantic model.",
                                "Confirm the entrance lobby/foyer on the entry level, and the stair/lift arrival lobby on each upper level. Do not infer it from the room name.");
                        }
                        else if (accessStatus == "DISCONNECTED_OR_INCOMPLETE")
                        {
                            levelsWithDisconnectedAccess++;
                            JsonElement unreachableIds = access.TryGetProperty("unreachable_space_ids", out JsonElement idsNode) &&
                                idsNode.ValueKind == JsonValueKind.Array ? idsNode : default;
                            string unreachable = unreachableIds.ValueKind == JsonValueKind.Array
                                ? string.Join(", ", unreachableIds.EnumerateArray().Select(item => item.GetString() ?? string.Empty))
                                : string.Empty;
                            Add("LEVEL_ROOM_ACCESS_NETWORK_DISCONNECTED", "circulation_access", "review", "level",
                                levelId, "Some rooms are not connected to the declared circulation origin",
                                $"Level '{levelId}' origin '{originId}' cannot reach: {unreachable}. The graph considers only explicit doors and open_connections.",
                                "Validated shared room boundaries plus modeled door host-space relationships and explicit open_connections.",
                                "Review the floor plan and add real door/open-passage geometry or revise the room arrangement. Do not fabricate corridors or access links.");
                        }
                        else if (accessStatus == "CONNECTED_BY_MODELED_DOORS_AND_OPEN_PASSAGES")
                        {
                            levelsWithConnectedModeledAccess++;
                        }
                    }
                }

                foreach (JsonElement warning in validation.GetProperty("warnings").EnumerateArray())
                {
                    string message = warning.GetString() ?? string.Empty;
                    if (message.Contains("overlap", StringComparison.OrdinalIgnoreCase) ||
                        message.Contains("clearance", StringComparison.OrdinalIgnoreCase))
                        Add("GEOMETRIC_FIT_WARNING", "furniture_and_clearance", "review", "model", "",
                            "Furniture or clearance interaction needs review", message,
                            "Canonical model geometry validator warning.",
                            "Inspect the affected furniture, fixture, door swing and room layout; confirm whether the overlap is intentional.");
                }

                gateStatuses["geometry_semantic_integrity"] = "PASS";
                gateStatuses["space_usage_zone_alignment"] =
                    roomsWithoutUsageZone > 0 || roomsWithProfileUseConflict > 0
                        ? "BLOCKED" : usageZonesWithoutConfirmedOccupancy > 0
                            ? "REVIEW" : "USAGE_ZONE_PROFILE_ALIGNMENT_RECORDED";
                gateStatuses["room_programme_alignment"] =
                    roomsWithoutProfile > 0 || roomsOutsideAreaGuideline > 0 || roomsWithoutNetArea > 0
                        ? "REVIEW" : "PROFILE_MATCHED_WITHIN_DRAFT_AREA_GUIDANCE";
                gateStatuses["openings_and_daylight"] =
                    roomsWithoutModeledDaylightOpening > 0 || windowsWithUnconfirmedDimensions > 0
                        ? "REVIEW" : roomsRequiringDaylight > 0
                            ? "WINDOWS_MODELLED_NOT_DAYLIGHT_SIMULATED" : "NO_DAYLIGHT_PROFILE_REQUIRING_OPENING";
                gateStatuses["door_openings_and_clearances"] =
                    doorsWithoutClearWidth > 0 || doorsWithoutSwingEnvelope > 0 || doorsWithUnconfirmedSwingEnvelope > 0
                        ? "REVIEW" : "OPENING_DATA_RECORDED_NOT_ACCESSIBILITY_VERIFIED";
                gateStatuses["room_circulation_connectivity"] =
                    levelsWithDisconnectedAccess > 0 ? "REVIEW_DISCONNECTED" :
                    levelsWithoutCirculationOrigin > 0 ? "REVIEW_ORIGIN_NOT_DECLARED" :
                    levelsWithConnectedModeledAccess > 0 ? "MODELED_CONNECTIONS_CONNECTED_NOT_CLEARANCE_VERIFIED" :
                    "NOT_ASSESSED";
                gateStatuses["wall_assemblies"] = wallsWithoutLayerStack > 0
                    ? "REVIEW_LAYER_STACK_MISSING"
                    : wallCount > 0 ? "LAYER_STACKS_DEFINED_NOT_PERFORMANCE_VERIFIED" : "NO_WALLS_IN_MODEL";
                gateStatuses["life_safety_accessibility_and_code_compliance"] = "NOT_ASSESSED";
                gateStatuses["professional_approval"] = "NOT_PROVIDED";

                string status = blockingCount > 0 ? "BLOCKED_PENDING_PROJECT_BASIS" :
                    majorCount > 0 ? "REQUIRES_MAJOR_ARCHITECTURAL_REVIEW" :
                    reviewCount > 0 ? "REQUIRES_ARCHITECTURAL_REVIEW" :
                    "PRELIMINARY_REVIEW_ONLY";
                return new
                {
                    schema_version = "nextai.architectural-design-quality-review.v1",
                    review_scope = "preliminary_model_based_architectural_design_quality_screening",
                    review_status = status,
                    score = (double?)null,
                    score_policy = "No compensating aggregate score is calculated. A good room area cannot offset a missing life-safety basis, and no result from this screen is a regulatory or professional approval.",
                    geometry_semantic_validation = "PASS",
                    gates = gateStatuses.Select(pair => new { gate_id = pair.Key, status = pair.Value }).ToArray(),
                    summary = new
                    {
                        building_count = buildings.GetArrayLength(),
                        multi_level_building_count = multiLevelBuildingCount,
                        space_count = spaceCount,
                        rooms_with_registered_profile = roomsWithProfile,
                        rooms_without_registered_profile = roomsWithoutProfile,
                        rooms_without_usage_zone = roomsWithoutUsageZone,
                        rooms_with_profile_use_conflict = roomsWithProfileUseConflict,
                        usage_zones_without_confirmed_occupancy = usageZonesWithoutConfirmedOccupancy,
                        rooms_requiring_daylight_guidance = roomsRequiringDaylight,
                        rooms_with_modelled_daylight_openings = roomsWithModeledDaylightOpening,
                        rooms_without_modelled_daylight_opening = roomsWithoutModeledDaylightOpening,
                        rooms_outside_draft_area_guideline = roomsOutsideAreaGuideline,
                        rooms_without_net_area = roomsWithoutNetArea,
                        doors_without_clear_opening_width = doorsWithoutClearWidth,
                        doors_without_swing_envelope = doorsWithoutSwingEnvelope,
                        doors_with_unconfirmed_swing_envelope = doorsWithUnconfirmedSwingEnvelope,
                        windows_with_unconfirmed_dimensions = windowsWithUnconfirmedDimensions,
                        levels_without_circulation_origin = levelsWithoutCirculationOrigin,
                        levels_with_disconnected_access = levelsWithDisconnectedAccess,
                        levels_with_connected_modeled_access = levelsWithConnectedModeledAccess,
                        walls_reviewed = wallCount,
                        walls_without_defined_layer_stack = wallsWithoutLayerStack,
                        openings_reviewed = openingCount,
                        blocking_findings = blockingCount,
                        major_findings = majorCount,
                        review_findings = reviewCount,
                        information_findings = informationCount
                    },
                    findings,
                    checks_not_performed = new[]
                    {
                        "jurisdiction-specific statutory compliance and planning permission",
                        "fire strategy, escape-distance and occupant-load calculations",
                        "cross-level stair/lift landing connectivity and verified accessible route widths",
                        "accessible route, turning-circle and sanitary-facility compliance",
                        "calculated daylight factor, illuminance, solar gain and natural-ventilation rates",
                        "thermal, acoustic, moisture and whole-life performance",
                        "structural adequacy, foundation design and cantilever verification",
                        "professional review, authority approval and native CAD/BIM export round-trip"
                    },
                    code_compliance_status = "NOT_ASSESSED",
                    fire_life_safety_status = "NOT_ASSESSED",
                    accessibility_status = "NOT_ASSESSED",
                    environmental_performance_status = "NOT_ASSESSED",
                    structural_adequacy_status = "NOT_IN_SCOPE",
                    native_execution_status = "NOT_EXECUTED",
                    mutation_permitted = false,
                    professional_approval = "NOT_PROVIDED"
                };
            }
        }
    }

    private static object Failure(string id, string message) => new
    {
        schema_version = "nextai.architectural-design-quality-review.v1",
        review_scope = "preliminary_model_based_architectural_design_quality_screening",
        review_status = "BLOCKED_GEOMETRY_OR_MODEL",
        score = (double?)null,
        score_policy = "No aggregate score can compensate for a failed geometry/semantic gate.",
        geometry_semantic_validation = "FAIL",
        gates = new[] { new { gate_id = "geometry_semantic_integrity", status = "FAIL" } },
        summary = new { blocking_findings = 1, major_findings = 0, review_findings = 0, information_findings = 0 },
        findings = new[]
        {
            new { finding_id = id, category = "geometry_semantics", severity = "blocker",
                subject_type = "model", subject_id = "", title = "Geometry/semantic gate failed",
                message, basis = "Canonical Next3D architectural building-model v2 validator.",
                recommended_resolution = "Correct the model and obtain a geometry/semantic PASS before proceeding." }
        },
        code_compliance_status = "NOT_ASSESSED",
        native_execution_status = "NOT_EXECUTED",
        mutation_permitted = false,
        professional_approval = "NOT_PROVIDED"
    };

    private static Dictionary<string, double> ReadAreas(JsonElement validation, string levelId)
    {
        var result = new Dictionary<string, double>(StringComparer.Ordinal);
        if (!validation.TryGetProperty("space_areas_m2", out JsonElement areas) ||
            areas.ValueKind != JsonValueKind.Array) return result;
        foreach (JsonElement item in areas.EnumerateArray())
        {
            if (Text(item, "building_level_id") != levelId ||
                !item.TryGetProperty("space_id", out JsonElement id) ||
                !item.TryGetProperty("area_m2", out JsonElement area) ||
                area.ValueKind != JsonValueKind.Number) continue;
            result[ id.GetString() ?? string.Empty ] = area.GetDouble();
        }
        return result;
    }

    private static bool ContainsString(JsonElement owner, string property, string value)
    {
        return owner.ValueKind == JsonValueKind.Object &&
            owner.TryGetProperty(property, out JsonElement items) &&
            items.ValueKind == JsonValueKind.Array &&
            items.EnumerateArray().Any(item =>
                item.ValueKind == JsonValueKind.String &&
                string.Equals(item.GetString(), value, StringComparison.Ordinal));
    }

    private static bool GetBoolean(JsonElement owner, string property) =>
        owner.ValueKind == JsonValueKind.Object &&
        owner.TryGetProperty(property, out JsonElement value) &&
        value.ValueKind == JsonValueKind.True;

    private static string Text(JsonElement owner, string property) =>
        owner.ValueKind == JsonValueKind.Object &&
        owner.TryGetProperty(property, out JsonElement value) &&
        value.ValueKind == JsonValueKind.String
            ? value.GetString() ?? string.Empty : string.Empty;
}
