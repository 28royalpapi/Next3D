using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Functional specialist space programme for stadiums and other sports venues.
/// It provides no statutory area/width/fixture numbers and does not claim a
/// complete venue design pack.
/// </summary>
internal static class SportsVenueSpaceProgramCatalog
{
    private const string ResourceName = "NextAI.McpServer.sports-venue-space-programme.v1.json";

    private static JsonDocument Load()
    {
        using Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(ResourceName)
            ?? throw new FileNotFoundException("NextAI sports-venue space programme resource is missing.");
        return JsonDocument.Parse(stream);
    }

    public static object GetCatalogue()
    {
        using JsonDocument document = Load();
        JsonElement root = document.RootElement;
        return new
        {
            catalogue = root.Clone(),
            profile_count = root.GetProperty("profiles").GetArrayLength(),
            catalogue_status = root.GetProperty("catalogue_status").GetString(),
            selection_policy = "Select only the venue spaces actually requested by the project. Preserve public, athlete, officials, media, staff and service access distinctions. Resolve required project inputs before spatial planning.",
            numeric_policy = "No room-area minima, exit/aisle widths, seat pitches, riser heights, fixture counts or accessibility quotas are supplied. Use explicit user inputs and source-verified project code requirements only."
        };
    }

    public static object GetProfile(string profileId)
    {
        string key = (profileId ?? string.Empty).Trim();
        if (key.Length == 0)
            throw new InvalidDataException("sports venue profile_id is required.");
        using JsonDocument document = Load();
        foreach (JsonElement profile in document.RootElement.GetProperty("profiles").EnumerateArray())
        {
            if (string.Equals(profile.GetProperty("profile_id").GetString(), key,
                StringComparison.OrdinalIgnoreCase))
            {
                return new
                {
                    status = "PROFILE_FOUND",
                    profile = profile.Clone(),
                    statutory = false,
                    implementation_status = "functional_programme_profile_only",
                    area_and_dimension_policy = profile.GetProperty("area_and_dimension_policy").GetString()
                };
            }
        }
        throw new InvalidDataException("Unknown sports-venue space profile: " + key);
    }
}
