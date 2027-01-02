using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Data-driven internal Next3D architectural component profiles. These profiles
/// describe semantic geometry and coordination intent, not native CAD commands.
/// </summary>
internal static class ArchitecturalComponentProfileCatalog
{
    private const string ResourceName =
        "NextAI.McpServer.architectural-component-profiles.v1.json";

    private static JsonDocument Load()
    {
        using Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(ResourceName)
            ?? throw new FileNotFoundException("Embedded Next3D architectural component-profile catalogue is missing.");
        return JsonDocument.Parse(stream);
    }

    public static object GetCatalogue()
    {
        using JsonDocument document = Load();
        return new
        {
            catalogue = document.RootElement.Clone(),
            construction_workspace = "Next3D_internal_architectural_workspace",
            authority = "Profiles are draft semantic construction guidance for the Next3D geometry engine. They are not external application commands.",
            numeric_policy = "All numeric preferences are non-statutory draft starting guidance. Project-confirmed values and verified applicable code/rulebook values take precedence.",
            safety_policy = "Fire ratings, acoustic ratings, structural sizing, stair compliance, tested product performance and life-safety requirements must never be invented from a profile."
        };
    }

    public static object GetProfile(string profileId)
    {
        string requested = (profileId ?? string.Empty).Trim();
        if (requested.Length == 0)
            throw new InvalidDataException("component_profile_id is required.");

        using JsonDocument document = Load();
        JsonElement profiles = document.RootElement.GetProperty("profiles");
        JsonElement? match = null;
        foreach (JsonElement profile in profiles.EnumerateArray())
        {
            string id = profile.GetProperty("profile_id").GetString() ?? string.Empty;
            bool found = string.Equals(id, requested, StringComparison.OrdinalIgnoreCase);
            if (!found && profile.TryGetProperty("aliases", out JsonElement aliases))
            {
                found = aliases.EnumerateArray().Any(alias =>
                    string.Equals(alias.GetString(), requested, StringComparison.OrdinalIgnoreCase));
            }
            if (!found) continue;
            if (match.HasValue)
                throw new InvalidDataException("Ambiguous component profile alias: " + requested);
            match = profile.Clone();
        }

        if (!match.HasValue)
            throw new InvalidDataException("Unknown Next3D architectural component profile: " + requested);

        return new
        {
            status = "COMPONENT_PROFILE_FOUND",
            component_profile = match.Value,
            construction_workspace = "Next3D_internal_architectural_workspace",
            statutory = false,
            requires_project_confirmation = true,
            external_cad_bim_commands_required = false
        };
    }

    public static object GetProfilesByType(string componentType)
    {
        string requested = (componentType ?? string.Empty).Trim();
        using JsonDocument document = Load();
        JsonElement profiles = document.RootElement.GetProperty("profiles");
        var selected = profiles.EnumerateArray()
            .Where(profile => string.IsNullOrWhiteSpace(requested) ||
                string.Equals(profile.GetProperty("component_type").GetString(), requested,
                    StringComparison.OrdinalIgnoreCase))
            .Select(profile => profile.Clone())
            .ToArray();
        if (!string.IsNullOrWhiteSpace(requested) && selected.Length == 0)
            throw new InvalidDataException("No Next3D architectural component profiles exist for type: " + requested);

        return new
        {
            status = "COMPONENT_PROFILES_FOUND",
            component_type = string.IsNullOrWhiteSpace(requested) ? null : requested,
            profile_count = selected.Length,
            profiles = selected,
            statutory = false,
            requires_project_confirmation = true
        };
    }

    public static JsonElement GetProfileDefinition(string profileId)
    {
        string requested = (profileId ?? string.Empty).Trim();
        if (requested.Length == 0)
            throw new InvalidDataException("component_profile_id is required.");
        using JsonDocument document = Load();
        foreach (JsonElement profile in document.RootElement.GetProperty("profiles").EnumerateArray())
        {
            if (string.Equals(profile.GetProperty("profile_id").GetString(), requested,
                StringComparison.Ordinal))
                return profile.Clone();
        }
        throw new InvalidDataException("Unknown Next3D component profile ID: " + requested);
    }

    public static string GetComponentType(string profileId)
    {
        string requested = (profileId ?? string.Empty).Trim();
        if (requested.Length == 0)
            throw new InvalidDataException("component_profile_id is required.");
        using JsonDocument document = Load();
        foreach (JsonElement profile in document.RootElement.GetProperty("profiles").EnumerateArray())
        {
            if (string.Equals(profile.GetProperty("profile_id").GetString(), requested,
                StringComparison.Ordinal))
                return profile.GetProperty("component_type").GetString() ?? string.Empty;
        }
        throw new InvalidDataException("Unknown Next3D component profile ID: " + requested);
    }

    public static bool ContainsProfile(string profileId)
    {
        if (string.IsNullOrWhiteSpace(profileId)) return false;
        using JsonDocument document = Load();
        return document.RootElement.GetProperty("profiles").EnumerateArray().Any(profile =>
            string.Equals(profile.GetProperty("profile_id").GetString(), profileId,
                StringComparison.Ordinal));
    }
}
