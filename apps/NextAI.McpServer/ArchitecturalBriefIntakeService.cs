using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Deterministic architectural brief-completeness gate for model-independent
/// reasoning providers. It identifies what must be asked before concept planning
/// and what remains open before source-based regulatory review. It never designs,
/// fills in missing values or mutates a project.
/// </summary>
internal static class ArchitecturalBriefIntakeService
{
    private sealed record Question(
        string QuestionId,
        string Category,
        string Priority,
        string Prompt,
        string Reason,
        string[] AnswerFields,
        string[] AcceptedInput,
        bool BlocksConceptPlanning,
        bool BlocksCodeAwareReview);

    private static readonly HashSet<string> KnownConceptUses = new(StringComparer.OrdinalIgnoreCase)
    {
        "residential", "mixed_use", "office", "workplace", "commercial", "retail",
        "education", "school", "healthcare", "hospital", "clinic", "hospitality",
        "hotel", "restaurant", "industrial", "manufacturing", "warehouse", "logistics",
        "assembly", "public_building", "institutional", "research", "transport",
        "sports_recreation", "agriculture_rural", "special_unclassified"
    };

    public static object Assess(string briefJson)
    {
        if (string.IsNullOrWhiteSpace(briefJson) ||
            System.Text.Encoding.UTF8.GetByteCount(briefJson) > 2 * 1024 * 1024)
            throw new ArgumentException("Architectural brief is empty or exceeds the 2 MiB limit.", nameof(briefJson));

        using JsonDocument document = JsonDocument.Parse(briefJson);
        JsonElement root = document.RootElement;
        Require(root.ValueKind == JsonValueKind.Object, "Architectural brief must be a JSON object.");
        Require(Text(root, "schema_version") == "nextai.architectural-design-brief.v1",
            "schema_version must be nextai.architectural-design-brief.v1.");

        var questions = new List<Question>();
        var warnings = new List<string>();
        var facts = new Dictionary<string, object?>(StringComparer.Ordinal);

        string buildingUse = Text(root, "building_use");
        bool mixedUse = string.Equals(buildingUse, "mixed_use", StringComparison.OrdinalIgnoreCase);
        if (string.IsNullOrWhiteSpace(buildingUse))
        {
            Add(questions, "BUILDING_USE", "project_definition", "blocking",
                "What is the primary use of this building?",
                "Room requirements, occupancy, spatial relationships and specialist rulebooks depend on the intended use.",
                new[] { "building_use" },
                new[] { "A specific building use such as residential, office, education, healthcare, hospitality, industrial or mixed_use." },
                true, false);
        }
        else if (!KnownConceptUses.Contains(buildingUse))
        {
            Add(questions, "BUILDING_USE_CLASSIFICATION", "project_definition", "blocking",
                "Please describe the building's function and confirm the closest building-use classification.",
                "The supplied use is not one of NextAI's current concept-planning classifications. A custom/special use must be explicitly identified rather than silently mapped to another type.",
                new[] { "building_use", "building_use_description" },
                new[] { "A recognised building-use classification plus a short functional description." },
                true, false);
        }
        facts["building_use"] = string.IsNullOrWhiteSpace(buildingUse) ? null : buildingUse;

        if (string.Equals(buildingUse, "sports_recreation", StringComparison.OrdinalIgnoreCase))
        {
            JsonElement venue = Object(root, "venue");
            string venueType = Text(venue, "venue_type");
            JsonElement sportIds = Array(venue, "sport_ids");
            string[] confirmedSports = sportIds.ValueKind == JsonValueKind.Array
                ? sportIds.EnumerateArray()
                    .Where(item => item.ValueKind == JsonValueKind.String)
                    .Select(item => item.GetString() ?? string.Empty)
                    .Where(item => !string.IsNullOrWhiteSpace(item))
                    .Distinct(StringComparer.OrdinalIgnoreCase)
                    .ToArray()
                : System.Array.Empty<string>();

            if (string.IsNullOrWhiteSpace(venueType) || confirmedSports.Length == 0)
            {
                Add(questions, "SPORTS_VENUE_TYPE_AND_ACTIVITY", "specialist_venue_definition", "blocking",
                    "What kind of sports or recreation facility is this, and which sports or activities must it support?",
                    "Sports/recreation covers very different buildings: football or athletics stadiums, indoor arenas, gyms, pools, courts and multi-sport facilities have different field dimensions, user groups, support spaces and circulation. NextAI must not assume that every sports project is a football stadium.",
                    new[] { "venue.venue_type", "venue.sport_ids", "venue.primary_activity_description" },
                    new[] { "A precise venue type (for example stadium, indoor arena, gymnasium, swimming centre or multi-sport hall), the sports/activities, and the primary event or operating mode." },
                    true, false);
            }

            facts["venue_type"] = string.IsNullOrWhiteSpace(venueType) ? null : venueType;
            facts["sport_ids"] = confirmedSports;

            bool isStadium = venueType.Contains("stadium", StringComparison.OrdinalIgnoreCase);
            if (isStadium)
            {
                JsonElement field = Object(venue, "field_of_play");
                bool fieldDimensionsReady =
                    IsPositiveNumber(Property(field, "length_mm")) &&
                    IsPositiveNumber(Property(field, "width_mm"));
                JsonElement centre = Property(field, "centre_mm");
                bool centreReady = centre.ValueKind == JsonValueKind.Array &&
                    centre.GetArrayLength() == 2 &&
                    centre.EnumerateArray().All(IsFiniteNumber);
                bool orientationReady = IsFiniteNumber(Property(field, "orientation_degrees"));
                bool capacityReady = IsPositiveNumber(Property(venue, "target_spectator_capacity"));
                string standConfiguration = Text(venue, "stand_configuration");
                if (!fieldDimensionsReady || !centreReady || !orientationReady ||
                    !capacityReady || string.IsNullOrWhiteSpace(standConfiguration))
                {
                    var missingVenueFacts = new List<string>();
                    if (!fieldDimensionsReady) missingVenueFacts.Add("confirmed field-of-play length and width in millimetres");
                    if (!centreReady) missingVenueFacts.Add("the field centre in the declared site coordinate frame");
                    if (!orientationReady) missingVenueFacts.Add("the field orientation relative to site north");
                    if (!capacityReady) missingVenueFacts.Add("target spectator capacity");
                    if (string.IsNullOrWhiteSpace(standConfiguration)) missingVenueFacts.Add("the intended stand/bowl configuration");
                    Add(questions, "STADIUM_FIELD_AND_SPECTATOR_BRIEF", "specialist_venue_definition", "blocking",
                        "Please define the stadium's field of play and spectator brief before seating geometry is generated.",
                        "The pitch/track size, orientation, target capacity and stand arrangement control the complete stadium footprint. A generic rectangle or guessed 10,000-seat bowl would be misleading.",
                        new[] { "venue.field_of_play.length_mm", "venue.field_of_play.width_mm", "venue.field_of_play.centre_mm", "venue.field_of_play.orientation_degrees", "venue.target_spectator_capacity", "venue.stand_configuration", "venue.tiers", "venue.concourse_requirements" },
                        new[] { "Confirm " + string.Join("; ", missingVenueFacts) + ". Also state tier count, row depth, seat pitch, aisle strategy, vomitory positions and concourse requirements, or explicitly mark any item not yet decided." },
                        true, false);
                }

                bool continuousOval = standConfiguration.Contains("oval", StringComparison.OrdinalIgnoreCase) ||
                    standConfiguration.Contains("elliptical", StringComparison.OrdinalIgnoreCase) ||
                    standConfiguration.Contains("continuous", StringComparison.OrdinalIgnoreCase);
                if (continuousOval)
                {
                    var missingOvalFacts = new List<string>();
                    if (!IsFiniteNumber(Property(venue, "bowl_orientation_degrees")))
                        missingOvalFacts.Add("bowl orientation relative to the site coordinate frame");
                    JsonElement semiMajor = Property(venue, "inner_semimajor_axis_mm");
                    JsonElement semiMinor = Property(venue, "inner_semiminor_axis_mm");
                    if (!IsPositiveNumber(semiMajor) || !IsPositiveNumber(semiMinor) ||
                        (IsPositiveNumber(semiMajor) && IsPositiveNumber(semiMinor) &&
                         semiMajor.GetDouble() < semiMinor.GetDouble()))
                        missingOvalFacts.Add("both inner elliptical bowl semi-axes, with semi-major axis not smaller than semi-minor axis");
                    if (!IsPositiveNumber(Property(venue, "concourse_depth_mm")))
                        missingOvalFacts.Add("back-of-bowl concourse depth");
                    JsonElement curveTolerance = Property(venue, "curve_tolerance_mm");
                    if (!IsPositiveNumber(curveTolerance) ||
                        (IsPositiveNumber(curveTolerance) &&
                         (curveTolerance.GetDouble() < 10 || curveTolerance.GetDouble() > 250)))
                        missingOvalFacts.Add("a curve-sampling tolerance from 10 mm to 250 mm for the site-envelope check");

                    JsonElement ovalTiers = Array(venue, "tiers");
                    if (ovalTiers.ValueKind != JsonValueKind.Array || ovalTiers.GetArrayLength() is < 1 or > 4)
                    {
                        missingOvalFacts.Add("between one and four explicitly defined seating tiers");
                    }
                    else
                    {
                        int tierIndex = 0;
                        foreach (JsonElement tier in ovalTiers.EnumerateArray())
                        {
                            tierIndex++;
                            string tierId = Text(tier, "tier_id");
                            string label = string.IsNullOrWhiteSpace(tierId) ? "tier " + tierIndex : tierId;
                            if (string.IsNullOrWhiteSpace(tierId)) missingOvalFacts.Add(label + " stable tier ID");
                            JsonElement rowCount = Property(tier, "row_count");
                            if (rowCount.ValueKind != JsonValueKind.Number ||
                                !rowCount.TryGetInt32(out int rows) || rows < 1 || rows > 120)
                                missingOvalFacts.Add(label + " integer row count from 1 to 120");
                            JsonElement frontOffset = Property(tier, "front_offset_mm");
                            if (!IsPositiveNumber(frontOffset) ||
                                (IsPositiveNumber(frontOffset) && frontOffset.GetDouble() > 100000))
                                missingOvalFacts.Add(label + " front offset within the supported range");
                            JsonElement rowDepth = Property(tier, "row_depth_mm");
                            if (!IsPositiveNumber(rowDepth) ||
                                (IsPositiveNumber(rowDepth) && rowDepth.GetDouble() > 3000))
                                missingOvalFacts.Add(label + " row depth within the supported range");
                            JsonElement riser = Property(tier, "riser_height_mm");
                            if (!IsPositiveNumber(riser) ||
                                (IsPositiveNumber(riser) && riser.GetDouble() > 1500))
                                missingOvalFacts.Add(label + " riser height within the supported range");
                            JsonElement seatPitch = Property(tier, "seat_pitch_mm");
                            if (!IsPositiveNumber(seatPitch) ||
                                (IsPositiveNumber(seatPitch) && seatPitch.GetDouble() > 2000))
                                missingOvalFacts.Add(label + " seat pitch within the supported range");
                            JsonElement aisleCount = Property(tier, "aisle_count");
                            if (aisleCount.ValueKind != JsonValueKind.Undefined &&
                                aisleCount.ValueKind != JsonValueKind.Null &&
                                (aisleCount.ValueKind != JsonValueKind.Number ||
                                 !aisleCount.TryGetInt32(out int aisles) || aisles < 0 || aisles > 100))
                                missingOvalFacts.Add(label + " integer aisle count from 0 to 100");
                            else if (aisleCount.ValueKind == JsonValueKind.Number &&
                                aisleCount.TryGetInt32(out int aisleNumber) && aisleNumber > 0)
                            {
                                JsonElement aisleWidth = Property(tier, "aisle_width_mm");
                                if (!IsPositiveNumber(aisleWidth) ||
                                    (IsPositiveNumber(aisleWidth) && aisleWidth.GetDouble() > 10000))
                                    missingOvalFacts.Add(label + " aisle width for the stated aisle count");
                            }
                        }
                    }

                    if (missingOvalFacts.Count > 0)
                    {
                        Add(questions, "STADIUM_OVAL_BOWL_GEOMETRY_AND_SEATING_BRIEF", "specialist_venue_definition", "blocking",
                            "Please complete the continuous oval-bowl geometry and seating-tier brief before NextAI generates the stadium.",
                            "A concentric oval bowl needs explicit inner ellipse axes, orientation, tier/row dimensions, aisles and concourse depth. NextAI must not choose these dimensions, silently replace an oval with four straight stands, or imply that a capacity estimate proves sightline, access or code compliance.",
                            new[] { "venue.bowl_orientation_degrees", "venue.inner_semimajor_axis_mm", "venue.inner_semiminor_axis_mm", "venue.tiers", "venue.concourse_depth_mm", "venue.curve_tolerance_mm" },
                            new[] { "Confirm " + string.Join("; ", missingOvalFacts) + ". For each tier provide row count, front offset, row depth, riser, seat pitch and any aisle count/width. Mark any unresolved item explicitly rather than guessing." },
                            true, false);
                    }
                }
            }
        }

        JsonElement site = Object(root, "site");
        JsonElement boundary = site.ValueKind == JsonValueKind.Object ? Property(site, "boundary_mm") : default;
        bool validBoundary = ValidateBoundary(boundary, out double siteAreaM2, out string boundaryIssue);
        if (!validBoundary)
        {
            Add(questions, "SITE_BOUNDARY", "site_and_context", "blocking",
                "What is the exact site or building-plot boundary, with its dimensions and units?",
                string.IsNullOrWhiteSpace(boundaryIssue)
                    ? "The spatial engine needs a measured boundary; an assumed rectangle would change the usable site and building arrangement."
                    : boundaryIssue,
                new[] { "site.boundary_mm" },
                new[] { "An ordered polygon of [x_mm, y_mm] points in a declared site coordinate frame. Include irregular corners and existing exclusions; do not provide only an estimated area." },
                true, false);
        }
        else
        {
            facts["site_boundary_area_m2"] = Math.Round(siteAreaM2, 3);
            facts["site_boundary_vertex_count"] = boundary.GetArrayLength();
        }

        string northReference = Text(site, "north_reference");
        if (string.IsNullOrWhiteSpace(northReference) &&
            !(site.ValueKind == JsonValueKind.Object &&
              site.TryGetProperty("north_reference_degrees", out JsonElement northDegrees) &&
              northDegrees.ValueKind == JsonValueKind.Number))
        {
            Add(questions, "SITE_ORIENTATION", "site_and_context", "important",
                "Which direction is true north on the site plan, or what is the north-reference angle?",
                "Orientation affects daylight, solar exposure, room placement, facade decisions and environmental review. NextAI must not infer north from the drawing page.",
                new[] { "site.north_reference", "site.north_reference_degrees" },
                new[] { "A stated compass direction or an angle in degrees in the site coordinate frame." },
                false, false);
        }

        JsonElement levels = Array(root, "levels");
        if (levels.ValueKind != JsonValueKind.Array || levels.GetArrayLength() == 0)
        {
            Add(questions, "STOREY_AND_LEVEL_SCHEDULE", "building_configuration", "blocking",
                "How many storeys or building levels do you want, and what are their names and floor elevations?",
                "The model must know the actual vertical arrangement before it can coordinate stairs, floor plates, voids and room distribution.",
                new[] { "levels" },
                new[] { "An ordered level list with stable IDs, names, elevation_mm and floor_to_floor_height_mm. Include basements, mezzanines and roof-access levels when required." },
                true, false);
        }
        else
        {
            var levelIds = new HashSet<string>(StringComparer.Ordinal);
            var incomplete = new List<string>();
            foreach (JsonElement level in levels.EnumerateArray())
            {
                string id = Text(level, "id");
                string name = Text(level, "name");
                if (string.IsNullOrWhiteSpace(id) || string.IsNullOrWhiteSpace(name) || !levelIds.Add(id))
                {
                    incomplete.Add(string.IsNullOrWhiteSpace(id) ? "(missing level ID)" : id);
                    continue;
                }
                if (!IsFiniteNumber(Property(level, "elevation_mm")) ||
                    !IsPositiveNumber(Property(level, "floor_to_floor_height_mm")))
                    incomplete.Add(id);
            }
            facts["level_count"] = levels.GetArrayLength();
            if (incomplete.Count > 0)
            {
                Add(questions, "LEVEL_ELEVATIONS", "building_configuration", "blocking",
                    "Please confirm the elevation and floor-to-floor height for each listed level.",
                    "Missing or invalid vertical dimensions would force NextAI to guess the building section and multi-storey coordination.",
                    new[] { "levels[].elevation_mm", "levels[].floor_to_floor_height_mm" },
                    new[] { "Positive floor-to-floor heights and explicit millimetre elevations for: " + string.Join(", ", incomplete.Distinct(StringComparer.Ordinal)) },
                    true, false);
            }
        }

        JsonElement rooms = Array(root, "rooms");
        if (rooms.ValueKind != JsonValueKind.Array || rooms.GetArrayLength() == 0)
        {
            Add(questions, "ROOM_SCHEDULE", "space_programme", "blocking",
                "Which rooms and spaces must the building contain, and what does each space need to do?",
                "A building cannot be sensibly planned from a building-use label alone. The room programme must come from the user's requirements.",
                new[] { "rooms[]" },
                new[] { "A room list with a unique ID, room name/function, exact profile ID when applicable, level assignment and any special equipment or service needs." },
                true, false);
        }
        else
        {
            facts["room_count"] = rooms.GetArrayLength();
            var missingNames = new List<string>();
            var missingAreas = new List<string>();
            var missingProfiles = new List<string>();
            var unresolvedLevels = new List<string>();
            foreach (JsonElement room in rooms.EnumerateArray())
            {
                string id = Text(room, "id");
                string name = Text(room, "name");
                string label = string.IsNullOrWhiteSpace(name) ? (string.IsNullOrWhiteSpace(id) ? "unnamed room" : id) : name;
                if (string.IsNullOrWhiteSpace(name)) missingNames.Add(label);
                if (string.IsNullOrWhiteSpace(Text(room, "profile_id")) &&
                    string.IsNullOrWhiteSpace(Text(room, "functional_use")))
                    missingProfiles.Add(label);
                if (!HasExplicitAreaOrDimensions(room)) missingAreas.Add(label);
                if (levels.ValueKind == JsonValueKind.Array && levels.GetArrayLength() > 1 &&
                    string.IsNullOrWhiteSpace(Text(room, "level_id")))
                    unresolvedLevels.Add(label);
            }
            if (missingNames.Count > 0 || missingProfiles.Count > 0)
            {
                Add(questions, "ROOM_FUNCTIONS", "space_programme", "blocking",
                    "Please confirm the function of each unnamed or unclassified space.",
                    "NextAI must not guess a room's function from an approximate label because that affects equipment, privacy, clearances and relationships.",
                    new[] { "rooms[].name", "rooms[].profile_id", "rooms[].functional_use" },
                    new[] { "For each affected room, provide its name, intended activity and exact registered profile ID or explicitly mark it as a custom room." },
                    true, false);
            }
            if (missingAreas.Count > 0)
            {
                Add(questions, "ROOM_AREAS", "space_programme", "blocking",
                    "What target area or clear internal dimensions do you want for each room?",
                    "NextAI may show a draft room-profile suggestion, but it must not silently turn that suggestion into your requirement.",
                    new[] { "rooms[].target_area_m2", "rooms[].clear_dimensions_mm" },
                    new[] { "A confirmed target_area_m2, or user-confirmed clear width/depth in millimetres, for: " + string.Join(", ", missingAreas.Distinct(StringComparer.Ordinal)) },
                    true, false);
            }
            if (unresolvedLevels.Count > 0)
            {
                Add(questions, "ROOM_LEVEL_ASSIGNMENTS", "building_configuration", "blocking",
                    "Which floor should each room belong to?",
                    "A multi-storey room schedule must explicitly assign each space to a level. The model must not distribute rooms arbitrarily.",
                    new[] { "rooms[].level_id" },
                    new[] { "A valid level ID for: " + string.Join(", ", unresolvedLevels.Distinct(StringComparer.Ordinal)) },
                    true, false);
            }
        }

        if (mixedUse)
        {
            JsonElement zones = Array(root, "usage_zones");
            var missingZoneRooms = new List<string>();
            IEnumerable<JsonElement> roomItems = rooms.ValueKind == JsonValueKind.Array
                ? rooms.EnumerateArray().ToArray()
                : Enumerable.Empty<JsonElement>();
            foreach (JsonElement room in roomItems)
            {
                if (string.IsNullOrWhiteSpace(Text(room, "usage_zone_id")) &&
                    string.IsNullOrWhiteSpace(Text(room, "functional_use")))
                    missingZoneRooms.Add(Text(room, "name").Length == 0 ? Text(room, "id") : Text(room, "name"));
            }
            bool zonesValid = zones.ValueKind == JsonValueKind.Array && zones.GetArrayLength() >= 2 &&
                zones.EnumerateArray().All(zone =>
                    !string.IsNullOrWhiteSpace(Text(zone, "id")) &&
                    !string.IsNullOrWhiteSpace(Text(zone, "building_use")));
            if (!zonesValid || missingZoneRooms.Count > 0)
            {
                Add(questions, "MIXED_USE_ZONING", "occupancy_and_zoning", "blocking",
                    "How should the different uses be divided into explicit building zones, and which zone contains each room?",
                    "Mixed-use projects need typed usage zones. A room's functional use or zone cannot be guessed from its name, and the wrong assignment can apply the wrong specialist rules.",
                    new[] { "usage_zones[]", "rooms[].usage_zone_id", "rooms[].functional_use" },
                    new[] { "Give each use zone an ID and building_use; assign every room to a valid usage_zone_id or explicitly state its functional_use." },
                    true, false);
            }
        }

        JsonElement entry = Object(root, "entry");
        string entryLevel = Text(entry, "level_id");
        string entrySide = Text(entry, "side");
        string entrySpaceId = Text(entry, "space_id");
        bool hasEntryPoint = Property(entry, "point_mm").ValueKind == JsonValueKind.Array;
        bool entrySpaceAssigned = rooms.ValueKind == JsonValueKind.Array &&
            rooms.EnumerateArray().Any(room =>
                string.Equals(Text(room, "id"), entrySpaceId, StringComparison.Ordinal) &&
                string.Equals(Text(room, "level_id"), entryLevel, StringComparison.Ordinal));
        if (entry.ValueKind != JsonValueKind.Object ||
            (string.IsNullOrWhiteSpace(entryLevel) && !hasEntryPoint) ||
            (string.IsNullOrWhiteSpace(entrySide) && !hasEntryPoint) ||
            !entrySpaceAssigned)
        {
            Add(questions, "ENTRY_AND_APPROACH", "circulation_and_access", "blocking",
                "Where should the main entrance be, which room does it enter first, and how does a person approach it from the site?",
                "The building needs a user-confirmed entrance position and an explicitly identified room that acts as the circulation origin. A side/point alone does not identify which room is served.",
                new[] { "entry.level_id", "entry.side", "entry.point_mm", "entry.space_id", "entry.approach" },
                new[] { "A level ID, a side or exact point in millimetres, the ID of the room directly served by the entrance, and a short description of the external approach." },
                true, false);
        }

        if (levels.ValueKind == JsonValueKind.Array && levels.GetArrayLength() > 1)
        {
            var missingArrivalSpaces = new List<string>();
            foreach (JsonElement level in levels.EnumerateArray())
            {
                string levelId = Text(level, "id");
                string arrivalSpaceId = Text(level, "circulation_origin_space_id");
                if (string.IsNullOrWhiteSpace(arrivalSpaceId) ||
                    rooms.ValueKind != JsonValueKind.Array ||
                    !rooms.EnumerateArray().Any(room =>
                        string.Equals(Text(room, "id"), arrivalSpaceId, StringComparison.Ordinal) &&
                        string.Equals(Text(room, "level_id"), levelId, StringComparison.Ordinal)))
                    missingArrivalSpaces.Add(string.IsNullOrWhiteSpace(levelId) ? "(unnamed level)" : levelId);
            }
            if (missingArrivalSpaces.Count > 0)
            {
                Add(questions, "LEVEL_CIRCULATION_ORIGINS", "circulation_and_access", "blocking",
                    "For each floor, which room or landing is the arrival point from the stairs/lift and the start of that level's circulation?",
                    "A multi-storey building needs an explicit arrival space on every level. NextAI must not choose a bedroom, corridor or stair landing by guessing from the room name.",
                    new[] { "levels[].circulation_origin_space_id", "rooms[].level_id" },
                    new[] { "Provide a real room/landing ID already assigned to each level: " + string.Join(", ", missingArrivalSpaces.Distinct(StringComparer.Ordinal)) },
                    true, false);
            }
        }

        JsonElement preferences = Object(root, "design_preferences");
        string architecturalCharacter = Text(preferences, "architectural_character");
        if (preferences.ValueKind != JsonValueKind.Object ||
            (string.IsNullOrWhiteSpace(architecturalCharacter) &&
             Array(preferences, "form_preferences").ValueKind != JsonValueKind.Array))
        {
            Add(questions, "ARCHITECTURAL_CHARACTER", "design_intent", "optional",
                "What architectural character, regional tradition, historic period or contemporary design language do you want?",
                "You may name any style or hybrid, from Gothic or Neoclassical to Hausa or Yoruba compound traditions, Swahili coastal precedents, Old Havana, Modernism or a language of your own. You may request regular polygons, radial forms, courtyards, wings, curves, freeform geometry or a combination. A country is not a style. State the spatial and formal qualities you value; the model must not replace an unlisted language with a generic preset.",
                new[] { "design_preferences.architectural_character", "design_preferences.form_preferences", "design_preferences.design_reference_precedents", "design_preferences.design_fidelity", "design_preferences.regional_cultural_context", "design_preferences.material_craft_preferences" },
                new[] { "Describe the desired architectural language and form, named precedents or reference images, and the qualities that should be preserved. You may request a faithful interpretation, loose reinterpretation, hybrid or contemporary response; no geometry is generated from this answer alone." },
                false, false);
        }

        bool hasStyleIntent = !string.IsNullOrWhiteSpace(architecturalCharacter);
        JsonElement precedentList = Array(preferences, "design_reference_precedents");
        bool hasPrecedents = precedentList.ValueKind == JsonValueKind.Array && precedentList.GetArrayLength() > 0;
        string designFidelity = Text(preferences, "design_fidelity");
        string regionalContext = Text(preferences, "regional_cultural_context");
        if (hasStyleIntent && (!hasPrecedents || string.IsNullOrWhiteSpace(designFidelity) ||
            string.IsNullOrWhiteSpace(regionalContext)))
        {
            var missingDesignContext = new List<string>();
            if (!hasPrecedents) missingDesignContext.Add("one or more named or visual design precedents");
            if (string.IsNullOrWhiteSpace(designFidelity)) missingDesignContext.Add("whether the design should be faithful, interpretive, hybrid or contemporary");
            if (string.IsNullOrWhiteSpace(regionalContext)) missingDesignContext.Add("the relevant local cultural and use context, without assuming it from the country");
            Add(questions, "ARCHITECTURAL_PRECEDENTS_AND_FIDELITY", "design_intent", "important",
                "Which specific references and interpretation approach should guide this architectural language?",
                "Style names cover multiple periods and regional variants. A named precedent and an explicit fidelity choice let NextAI translate actual spatial, massing, facade, roof, material, craft and landscape cues instead of applying generic motifs.",
                new[] { "design_preferences.design_reference_precedents", "design_preferences.design_fidelity", "design_preferences.regional_cultural_context", "design_preferences.material_craft_preferences" },
                new[] { "Confirm " + string.Join("; ", missingDesignContext) + ". State what to preserve, reinterpret, avoid and leave unresolved." },
                false, false);
        }

        JsonElement environment = Object(root, "environmental_context");
        if (environment.ValueKind != JsonValueKind.Object ||
            (string.IsNullOrWhiteSpace(Text(environment, "climate_context")) &&
             string.IsNullOrWhiteSpace(Text(environment, "prevailing_wind")) &&
             string.IsNullOrWhiteSpace(Text(environment, "site_constraints"))))
        {
            Add(questions, "SITE_ENVIRONMENT", "site_and_context", "important",
                "Where is the project located, and what site and climate conditions should influence the design?",
                "Country alone is not a style or a sufficient climate description. Confirm the actual city/region and site data, then assess sun path, prevailing wind, humidity, rainfall, flood exposure, views, noise, neighbours and shading. Do not infer climate or site measurements from a country label.",
                new[] { "site.location", "site.city", "site.region", "site.country", "environmental_context" },
                new[] { "Provide the actual city/region/country and known site facts, a survey or explicit 'unknown/not yet surveyed' entries. Climate and environmental measurements must be sourced or marked unresolved." },
                false, false);
        }

        JsonElement accessNeeds = Object(root, "accessibility_needs");
        if (accessNeeds.ValueKind != JsonValueKind.Object ||
            !accessNeeds.TryGetProperty("user_requirements", out JsonElement accessReq) ||
            accessReq.ValueKind != JsonValueKind.Array)
        {
            Add(questions, "ACCESSIBILITY_NEEDS", "occupancy_and_accessibility", "important",
                "Are there any user-specific accessibility needs or mobility requirements that the design must accommodate?",
                "These needs must be captured explicitly and checked separately against the selected jurisdiction and occupancy rules.",
                new[] { "accessibility_needs.user_requirements", "accessibility_needs.known_constraints" },
                new[] { "Specific user requirements or an explicit statement that no special user needs have been identified yet. This is not a waiver of statutory accessibility obligations." },
                false, false);
        }

        JsonElement project = Object(root, "project");
        bool jurisdictionReady = string.Equals(Text(project, "jurisdiction_status"), "confirmed", StringComparison.OrdinalIgnoreCase) &&
            !string.IsNullOrWhiteSpace(Text(project, "jurisdiction"));
        bool authorityReady = !string.IsNullOrWhiteSpace(Text(project, "authority"));
        bool codeReady = !string.IsNullOrWhiteSpace(Text(project, "code_basis_id")) &&
            !string.IsNullOrWhiteSpace(Text(project, "code_edition"));
        string amendments = Text(project, "code_amendments_status");
        bool amendmentsReady = amendments is "confirmed_none" or "listed" or "not_applicable";
        if (!jurisdictionReady || !authorityReady || !codeReady || !amendmentsReady)
        {
            var missing = new List<string>();
            if (!jurisdictionReady) missing.Add("confirmed jurisdiction");
            if (!authorityReady) missing.Add("approving authority");
            if (!codeReady) missing.Add("selected code/standard and exact edition");
            if (!amendmentsReady) missing.Add("exact amendment list or confirmed absence/not-applicable status");
            Add(questions, "REGULATORY_BASIS", "regulatory_basis", "regulatory",
                "Which jurisdiction, approving authority and exact building-code/standard editions govern this project, including amendments?",
                "This information is not required to sketch an early concept, but it is mandatory before code-aware assessment. NextAI must not invent clauses, editions or statutory limits.",
                new[] { "project.jurisdiction", "project.authority", "project.code_basis_id", "project.code_edition", "project.code_amendments_status", "project.code_amendment_ids" },
                new[] { "The exact jurisdiction, approving authority, standard/code ID, edition, and either exact amendment IDs or confirmed_none/not_applicable." },
                false, true);
        }

        bool hasBlockingQuestions = questions.Any(item => item.BlocksConceptPlanning);
        bool hasRegulatoryQuestions = questions.Any(item => item.BlocksCodeAwareReview);
        var nextQuestions = questions
            .OrderBy(item => PriorityRank(item.Priority))
            .ThenBy(item => item.QuestionId, StringComparer.Ordinal)
            .Take(3)
            .Select(ToObject)
            .ToArray();

        return new
        {
            schema_version = "nextai.architectural-design-brief-assessment.v1",
            status = hasBlockingQuestions ? "BRIEF_REQUIRES_USER_INPUT" : "READY_FOR_CONCEPT_PLANNING",
            concept_planning_status = hasBlockingQuestions ? "BLOCKED_PENDING_USER_ANSWERS" : "READY_FOR_CONCEPT_PLANNING",
            can_begin_concept_planning = !hasBlockingQuestions,
            code_aware_review_status = hasRegulatoryQuestions ? "BLOCKED_PENDING_REGULATORY_BASIS" : "READY_FOR_SOURCE_BASED_REVIEW",
            can_begin_code_aware_review = !hasRegulatoryQuestions && !hasBlockingQuestions,
            question_count = questions.Count,
            blocking_question_count = questions.Count(item => item.BlocksConceptPlanning),
            important_question_count = questions.Count(item => item.Priority == "important"),
            optional_question_count = questions.Count(item => item.Priority == "optional"),
            regulatory_question_count = questions.Count(item => item.BlocksCodeAwareReview),
            next_questions = nextQuestions,
            questions = questions.Select(ToObject).ToArray(),
            resolved_facts = facts,
            warnings,
            geometry_created = false,
            project_mutated = false,
            mutation_permitted = false,
            code_compliance_status = "NOT_ASSESSED",
            professional_approval = "NOT_PROVIDED",
            operating_policy = "Ask the highest-priority questions conversationally, no more than three at a time. Preserve every answer as user-supplied project data and rerun this assessment before geometric synthesis. Optional preferences may remain open, but no blocking field may be guessed."
        };
    }

    private static void Add(
        List<Question> questions, string id, string category, string priority,
        string prompt, string reason, string[] fields, string[] accepted,
        bool blocksConcept, bool blocksRegulatory)
    {
        if (questions.Any(item => item.QuestionId == id)) return;
        questions.Add(new Question(id, category, priority, prompt, reason, fields, accepted,
            blocksConcept, blocksRegulatory));
    }

    private static object ToObject(Question item) => new
    {
        question_id = item.QuestionId,
        category = item.Category,
        priority = item.Priority,
        prompt = item.Prompt,
        why_it_matters = item.Reason,
        answer_fields = item.AnswerFields,
        accepted_input = item.AcceptedInput,
        blocks_concept_planning = item.BlocksConceptPlanning,
        blocks_code_aware_review = item.BlocksCodeAwareReview
    };

    private static int PriorityRank(string priority) => priority switch
    {
        "blocking" => 0,
        "important" => 1,
        "regulatory" => 2,
        _ => 3
    };

    private static bool HasExplicitAreaOrDimensions(JsonElement room)
    {
        JsonElement area = Property(room, "target_area_m2");
        if (IsPositiveNumber(area)) return true;
        JsonElement dimensions = Object(room, "clear_dimensions_mm");
        return dimensions.ValueKind == JsonValueKind.Object &&
            IsPositiveNumber(Property(dimensions, "width")) &&
            IsPositiveNumber(Property(dimensions, "depth"));
    }

    private static bool ValidateBoundary(JsonElement boundary, out double areaM2, out string issue)
    {
        areaM2 = 0;
        issue = string.Empty;
        if (boundary.ValueKind != JsonValueKind.Array || boundary.GetArrayLength() < 3)
        {
            issue = "No ordered site.boundary_mm polygon is provided. A site area estimate alone is not a boundary.";
            return false;
        }

        var points = new List<(double X, double Y)>();
        foreach (JsonElement point in boundary.EnumerateArray())
        {
            if (point.ValueKind != JsonValueKind.Array || point.GetArrayLength() != 2 ||
                !IsFiniteNumber(point[0]) || !IsFiniteNumber(point[1]))
            {
                issue = "The site boundary contains an invalid point. Each point must be [x_mm, y_mm] with finite numeric coordinates.";
                return false;
            }
            points.Add((point[0].GetDouble(), point[1].GetDouble()));
        }

        double twiceArea = 0;
        for (int i = 0; i < points.Count; i++)
        {
            var a = points[i];
            var b = points[(i + 1) % points.Count];
            twiceArea += a.X * b.Y - b.X * a.Y;
        }
        double area = Math.Abs(twiceArea) / 2.0;
        if (!double.IsFinite(area) || area <= 1.0)
        {
            issue = "The supplied site boundary has zero or invalid plan area. Confirm the polygon order and millimetre units.";
            return false;
        }
        areaM2 = area / 1_000_000.0;
        return true;
    }

    private static bool IsPositiveNumber(JsonElement value) =>
        value.ValueKind == JsonValueKind.Number && value.TryGetDouble(out double number) &&
        double.IsFinite(number) && number > 0;

    private static bool IsFiniteNumber(JsonElement value) =>
        value.ValueKind == JsonValueKind.Number && value.TryGetDouble(out double number) &&
        double.IsFinite(number);

    private static JsonElement Object(JsonElement parent, string name)
    {
        JsonElement value = Property(parent, name);
        return value.ValueKind == JsonValueKind.Object ? value : default;
    }

    private static JsonElement Array(JsonElement parent, string name)
    {
        JsonElement value = Property(parent, name);
        return value.ValueKind == JsonValueKind.Array ? value : default;
    }

    private static JsonElement Property(JsonElement parent, string name) =>
        parent.ValueKind == JsonValueKind.Object && parent.TryGetProperty(name, out JsonElement value)
            ? value : default;

    private static string Text(JsonElement parent, string name)
    {
        JsonElement value = Property(parent, name);
        return value.ValueKind == JsonValueKind.String ? value.GetString() ?? string.Empty : string.Empty;
    }

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new ArgumentException(message);
    }
}
