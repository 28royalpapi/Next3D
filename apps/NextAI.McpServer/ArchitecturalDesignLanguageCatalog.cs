using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Source-backed, open-world design-language reference lexicon. Profiles aid
/// brief interpretation only; they are not building rules, compliance rules or
/// executable geometry defaults.
/// </summary>
internal static class ArchitecturalDesignLanguageCatalog
{
    private const string ResourceName = "NextAI.McpServer.architectural-design-language-catalogue.v1.json";

    private static JsonDocument Load()
    {
        using Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(ResourceName)
            ?? throw new FileNotFoundException("NextAI architectural design-language catalogue resource is missing.");
        return JsonDocument.Parse(stream);
    }

    public static object GetCatalogue()
    {
        using JsonDocument document = Load();
        JsonElement root = document.RootElement;
        return new
        {
            catalogue = root.Clone(),
            profile_count = root.GetProperty("profile_count").GetInt32(),
            catalogue_status = root.GetProperty("catalogue_status").GetString(),
            open_world_policy = root.GetProperty("open_world_policy").GetString(),
            location_policy = root.GetProperty("location_policy").GetString(),
            performance_policy = root.GetProperty("performance_policy").GetString(),
            profile_use = "Reference cues only. Ask for exact precedents and project context; do not treat a country, religion or climate label as a style or a compliance basis."
        };
    }

    public static object GetProfile(string designLanguageId)
    {
        string key = (designLanguageId ?? string.Empty).Trim();
        if (key.Length == 0)
            throw new InvalidDataException("design_language_id is required.");
        using JsonDocument document = Load();
        foreach (JsonElement profile in document.RootElement.GetProperty("profiles").EnumerateArray())
        {
            if (string.Equals(profile.GetProperty("design_language_id").GetString(), key,
                StringComparison.OrdinalIgnoreCase))
            {
                return new
                {
                    status = "PROFILE_FOUND",
                    profile = profile.Clone(),
                    profile_status = "reference_lexicon_only_not_validated_design_or_code_rule",
                    source_count = profile.GetProperty("sources").GetArrayLength()
                };
            }
        }
        throw new InvalidDataException("Unknown architectural design-language profile: " + key +
            ". Use the open-world user-defined route; do not substitute a different style.");
    }
}
