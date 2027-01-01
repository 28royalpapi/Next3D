using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Data-driven architectural room/space profiles. Suggested areas and layouts
/// are draft Next3D design guidance, never statutory minima or code values.
/// </summary>
internal static class ArchitecturalSpaceProgramCatalog
{
    private const string ResourceName =
        "NextAI.McpServer.residential-and-workplace-room-profiles.v1.json";

    private static JsonDocument Load()
    {
        using Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(ResourceName)
            ?? throw new FileNotFoundException("Embedded Next3D architectural space-profile catalogue is missing.");
        return JsonDocument.Parse(stream);
    }

    public static object GetCatalogue()
    {
        using JsonDocument document = Load();
        return new
        {
            catalogue = document.RootElement.Clone(),
            selection_policy = "Use profile IDs, not fuzzy room-name guessing. Explicit user/project area targets override profile defaults.",
            area_policy = "All catalogue areas and bands are draft non-statutory design recommendations. They are not code minima, do not establish compliance, and require project/user confirmation.",
            custom_room_policy = "A custom/unlisted room must carry a user-supplied or explicitly proposed area and its function/equipment requirements. Never silently substitute a different room profile."
        };
    }

    public static object GetProfile(string profileId)
    {
        string key = (profileId ?? string.Empty).Trim();
        if (key.Length == 0)
            throw new InvalidDataException("profile_id is required.");
        using JsonDocument document = Load();
        JsonElement profiles = document.RootElement.GetProperty("profiles");
        foreach (JsonElement profile in profiles.EnumerateArray())
        {
            string id = profile.GetProperty("profile_id").GetString() ?? string.Empty;
            bool match = string.Equals(id, key, StringComparison.OrdinalIgnoreCase);
            if (!match && profile.TryGetProperty("aliases", out JsonElement aliases))
                match = aliases.EnumerateArray().Any(alias =>
                    string.Equals(alias.GetString(), key, StringComparison.OrdinalIgnoreCase));
            if (match)
            {
                return new
                {
                    status = "PROFILE_FOUND",
                    profile = profile.Clone(),
                    statutory = false,
                    numeric_review_status = document.RootElement.GetProperty("numeric_review_status").GetString(),
                    selection_policy = "An alias resolves to a stable profile ID. The selected profile remains a design suggestion until confirmed for this project."
                };
            }
        }
        throw new InvalidDataException("Unknown architectural space profile: " + key);
    }

    public static bool ContainsProfile(string profileId)
    {
        if (string.IsNullOrWhiteSpace(profileId)) return false;
        using JsonDocument document = Load();
        return document.RootElement.GetProperty("profiles").EnumerateArray().Any(profile =>
            string.Equals(profile.GetProperty("profile_id").GetString(), profileId, StringComparison.Ordinal));
    }

    public static object ResolveProgram(string requestJson)
    {
        if (string.IsNullOrWhiteSpace(requestJson) ||
            System.Text.Encoding.UTF8.GetByteCount(requestJson) > 2 * 1024 * 1024)
            throw new InvalidDataException("Architectural space-program request is empty or exceeds 2 MiB.");

        using JsonDocument requestDocument = JsonDocument.Parse(requestJson);
        JsonElement request = requestDocument.RootElement;
        Require(Text(request, "schema_version") == "nextai.architectural-space-program-request.v1",
            "Unsupported architectural space-program request schema.");
        string projectId = RequiredText(request, "project_id");
        string buildingId = RequiredText(request, "building_id");
        string levelId = RequiredText(request, "level_id");
        string buildingUse = RequiredText(request, "building_use");
        JsonElement rooms = RequiredArray(request, "rooms");
        Require(rooms.GetArrayLength() is > 0 and <= 500,
            "The room programme must contain 1–500 explicitly identified spaces.");

        using JsonDocument catalogue = Load();
        var profileById = catalogue.RootElement.GetProperty("profiles").EnumerateArray()
            .ToDictionary(item => item.GetProperty("profile_id").GetString()!, item => item.Clone(),
                StringComparer.Ordinal);
        var aliasToId = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (JsonElement profile in profileById.Values)
        {
            string id = profile.GetProperty("profile_id").GetString()!;
            aliasToId[id] = id;
            foreach (JsonElement alias in profile.GetProperty("aliases").EnumerateArray())
            {
                string value = alias.GetString() ?? string.Empty;
                if (value.Length == 0) continue;
                if (aliasToId.TryGetValue(value, out string? prior) && prior != id)
                    throw new InvalidDataException("Ambiguous room-profile alias in catalogue: " + value);
                aliasToId[value] = id;
            }
        }

        var ids = new HashSet<string>(StringComparer.Ordinal);
        var resolved = new List<object>();
        var areaByRoom = new Dictionary<string, double>(StringComparer.Ordinal);
        var unresolved = new List<string>();
        var warnings = new List<string>();
        double totalArea = 0;
        int profileDefaults = 0;
        int profiledRoomCount = 0;

        foreach (JsonElement room in rooms.EnumerateArray())
        {
            string id = RequiredText(room, "id");
            string name = RequiredText(room, "name");
            Require(ids.Add(id), "Duplicate room/space ID: " + id);
            string rawProfile = OptionalText(room, "profile_id") ?? OptionalText(room, "room_type") ?? string.Empty;
            JsonElement profile = default;
            string? profileId = null;
            if (!string.IsNullOrWhiteSpace(rawProfile))
            {
                if (!aliasToId.TryGetValue(rawProfile, out profileId) ||
                    !profileById.TryGetValue(profileId, out profile))
                {
                    unresolved.Add(id + ": unknown room profile '" + rawProfile + "'. Treat as a custom room and request the user's function and area.");
                }
                else
                {
                    profiledRoomCount++;
                }
            }
            /* profile resolution is complete above */
            if (false)
            {
                }
            }

            double area;
            string areaSource;
            if (room.TryGetProperty("target_area_m2", out JsonElement suppliedArea) &&
                suppliedArea.ValueKind == JsonValueKind.Number)
            {
                area = Positive(suppliedArea.GetDouble(), id + ".target_area_m2");
                areaSource = "user_or_project_supplied";
            }
            else if (profile.ValueKind == JsonValueKind.Object &&
                     profile.TryGetProperty("default_target_area_m2", out JsonElement defaultArea) &&
                     defaultArea.ValueKind == JsonValueKind.Number)
            {
                area = Positive(defaultArea.GetDouble(), id + ".profile_default_target_area_m2");
                areaSource = "next3d_draft_profile_suggestion_unconfirmed";
                profileDefaults++;
                unresolved.Add(id + ": confirm the suggested " + area.ToString("0.##", System.Globalization.CultureInfo.InvariantCulture) +
                    " m² profile area or supply the project-specific target.");
            }
            else
            {
                unresolved.Add(id + ": no area was supplied and no profile area is available. Ask the user for a target area or dimensions.");
                area = 0;
                areaSource = "unknown";
            }

            JsonElement? range = null;
            if (profile.ValueKind == JsonValueKind.Object &&
                profile.TryGetProperty("recommended_area_range_m2", out JsonElement rangeValue) &&
                rangeValue.ValueKind == JsonValueKind.Array)
            {
                range = rangeValue.Clone();
                double min = rangeValue[0].GetDouble(), max = rangeValue[1].GetDouble();
                if (area > 0 && (area < min || area > max))
                    warnings.Add(id + ": " + area.ToString("0.##", System.Globalization.CultureInfo.InvariantCulture) +
                        " m² lies outside the draft guideline band " +
                        min.ToString("0.##", System.Globalization.CultureInfo.InvariantCulture) + "–" +
                        max.ToString("0.##", System.Globalization.CultureInfo.InvariantCulture) +
                        " m². This is a design-review warning, not a code failure.");
            }
            if (area > 0)
            {
                totalArea += area;
                areaByRoom[id] = area;
            }

            string? servedBedroom = OptionalText(room, "ensuite_for_room_id");
            if (profileId == "ensuite_bathroom")
            {
                if (string.IsNullOrWhiteSpace(servedBedroom))
                    unresolved.Add(id + ": an en-suite must identify the exact bedroom it serves.");
                else if (!rooms.EnumerateArray().Any(candidate =>
                    string.Equals(OptionalText(candidate, "id"), servedBedroom, StringComparison.Ordinal)))
                    unresolved.Add(id + ": served bedroom '" + servedBedroom + "' is not present in this room programme.");
            }
            if (profileId == "external_access_bathroom" &&
                (!room.TryGetProperty("external_access_confirmed", out JsonElement external) ||
                 external.ValueKind != JsonValueKind.True))
                unresolved.Add(id + ": confirm whether the bathroom is accessed from a protected courtyard/service yard or another external route.");

            object? profileGuidance = null;
            if (profile.ValueKind == JsonValueKind.Object)
            {
                profileGuidance = new
                {
                    profile_id = profileId,
                    label = profile.GetProperty("label").GetString(),
                    zone = profile.GetProperty("zone").GetString(),
                    privacy = profile.GetProperty("privacy").GetString(),
                    recommended_area_range_m2 = range,
                    preferred_aspect_ratio = profile.GetProperty("preferred_aspect_ratio").GetDouble(),
                    preferred_clear_dimensions_mm = profile.GetProperty("preferred_clear_dimensions_mm").Clone(),
                    furniture_equipment = profile.GetProperty("furniture_equipment").Clone(),
                    layout_guidance = profile.GetProperty("layout_guidance").Clone(),
                    clearance_targets = profile.GetProperty("clearance_targets").Clone(),
                    relationships = profile.GetProperty("relationships").Clone(),
                    opening_guidance = profile.GetProperty("opening_guidance").Clone(),
                    service_requirements = profile.GetProperty("service_requirements").Clone(),
                    quality_checks = profile.GetProperty("quality_checks").Clone(),
                    statutory = false,
                    requires_project_confirmation = true
                };
            }

            resolved.Add(new
            {
                id,
                name,
                profile_id = profileId,
                target_area_m2 = area > 0 ? area : (double?)null,
                area_source = areaSource,
                dimension_status = areaSource == "user_or_project_supplied" ? "proposed_until_dimensions_confirmed" : "proposed",
                profile_guidance = profileGuidance,
                ensuite_for_room_id = servedBedroom,
                external_access_confirmed = room.TryGetProperty("external_access_confirmed", out JsonElement ext) &&
                    ext.ValueKind == JsonValueKind.True
            });
        }

        bool clarification = unresolved.Count > 0;
        return new
        {
            schema_version = "nextai.resolved-architectural-space-program.v1",
            project_id = projectId,
            building_id = buildingId,
            level_id = levelId,
            building_use = buildingUse,
            status = clarification ? "REQUIRES_USER_CONFIRMATION" : "PROGRAM_READY_FOR_SPATIAL_PLANNING",
            room_count = rooms.GetArrayLength(),
            profiled_room_count = profiledRoomCount,
            profile_default_area_count = profileDefaults,
            total_target_room_area_m2 = Math.Round(totalArea, 3),
            target_areas_by_room_id = areaByRoom,
            rooms = resolved,
            unresolved_items = unresolved,
            design_guideline_warnings = warnings,
            area_values_are_statutory = false,
            room_profile_catalogue_version = "nextai.architectural-space-program-catalogue.v1",
            solver_may_proceed = !clarification,
            mutation_permitted = false
        };
    }

    private static JsonElement RequiredArray(JsonElement value, string key)
    {
        Require(value.ValueKind == JsonValueKind.Object &&
                value.TryGetProperty(key, out JsonElement item) && item.ValueKind == JsonValueKind.Array,
            key + " must be an array.");
        return value.GetProperty(key);
    }

    private static string RequiredText(JsonElement value, string key) =>
        OptionalText(value, key) is string result && !string.IsNullOrWhiteSpace(result)
            ? result : throw new InvalidDataException(key + " is required.");

    private static string? OptionalText(JsonElement value, string key)
    {
        if (value.ValueKind != JsonValueKind.Object ||
            !value.TryGetProperty(key, out JsonElement item) ||
            item.ValueKind == JsonValueKind.Null)
            return null;
        if (item.ValueKind != JsonValueKind.String)
            throw new InvalidDataException(key + " must be a string or null.");
        return item.GetString();
    }

    private static string Text(JsonElement value, string key) => OptionalText(value, key) ?? string.Empty;

    private static double Positive(double value, string label)
    {
        Require(double.IsFinite(value) && value > 0, label + " must be a positive finite number.");
        return value;
    }

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidDataException(message);
    }
}
