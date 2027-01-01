using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Model-independent architectural governance resources installed with Next3D.
/// These resources constrain whichever reasoning provider is connected; they are
/// not model weights and do not themselves grant native mutation authority.
/// </summary>
internal static class ArchitecturalGovernanceCatalog
{
    private const string FrameworkResource =
        "NextAI.McpServer.ARCHITECTURAL_GOVERNANCE_AND_RULEBOOK_FRAMEWORK.v1.md";
    private const string RulebookRegistryResource =
        "NextAI.McpServer.architectural-rulebook-registry.v1.json";
    private const string TypologyCatalogueResource =
        "NextAI.McpServer.building-typology-catalogue.v1.json";
    private const string CoreRulesResource =
        "NextAI.McpServer.architectural-core-invariants.v1.json";
    private const string RuleSchemaResource =
        "NextAI.McpServer.nextai-architectural-rule.v1.schema.json";

    private static string ReadText(string resourceName)
    {
        using Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(resourceName)
            ?? throw new FileNotFoundException("Installed Next3D architectural resource is missing: " + resourceName);
        using var reader = new StreamReader(stream);
        return reader.ReadToEnd();
    }

    private static JsonDocument LoadJson(string resourceName) =>
        JsonDocument.Parse(ReadText(resourceName));

    public static object GetGovernance()
    {
        using JsonDocument framework = JsonDocument.Parse("{}");
        using JsonDocument registry = LoadJson(RulebookRegistryResource);
        using JsonDocument typologies = LoadJson(TypologyCatalogueResource);
        using JsonDocument core = LoadJson(CoreRulesResource);

        JsonElement registryRoot = registry.RootElement;
        JsonElement typologyRoot = typologies.RootElement;
        JsonElement coreRoot = core.RootElement;
        JsonElement modules = registryRoot.GetProperty("rulebooks");
        JsonElement types = typologyRoot.GetProperty("types");
        JsonElement rules = coreRoot.GetProperty("rules");

        return new
        {
            schema_version = "nextai.architectural-governance-runtime.v1",
            delivery = "NEXT3D_INSTALLED_RUNTIME_RESOURCE",
            reasoning_mode_independent = true,
            requires_nextai_model_weights = false,
            external_model_download_required = false,
            authority = "Next3D rulebooks and deterministic validators define requirements; the reasoning model proposes and explains; the geometry engine solves; live host adapters execute only after approval.",
            hard_constraint_policy = "Mandatory legal, authority, safety and approved client constraints are non-compensatory. A quality score cannot offset a hard failure.",
            code_source_policy = "A code-derived numeric limit cannot be active without verified jurisdiction, authority, exact edition/amendment, applicability, source reference and technical review.",
            uncertainty_policy = "Unknown, assumed, proposed, derived, measured and user-confirmed values remain distinct. Missing safety-critical inputs block or require clarification.",
            native_tool_policy = "Only exact, fresh, schema-hash-verified host tools advertised in MCP tools/list are callable. A toolbar label or static catalogue entry is not an executable tool.",
            native_approval_policy = "This resource is guidance only. Local user approval and native read-back/receipt are required for mutations.",
            framework_markdown = ReadText(FrameworkResource),
            rule_schema_version = "nextai.architectural-rule.v1",
            rule_schema_resource = RuleSchemaResource,
            rulebook_registry_version = registryRoot.GetProperty("schema_version").GetString(),
            rulebook_registry_status = registryRoot.GetProperty("status").GetString(),
            rulebook_count = modules.GetArrayLength(),
            rulebooks = modules.Clone(),
            typology_catalogue_version = typologyRoot.GetProperty("schema_version").GetString(),
            typology_catalogue_status = typologyRoot.GetProperty("status").GetString(),
            building_type_count = types.GetArrayLength(),
            building_type_ids = types.EnumerateArray()
                .Select(item => item.GetProperty("id").GetString())
                .Where(value => !string.IsNullOrWhiteSpace(value))
                .ToArray(),
            core_invariant_count = rules.GetArrayLength(),
            core_invariant_lifecycle = "draft_not_reviewed_not_active",
            core_invariant_ids = rules.EnumerateArray()
                .Select(item => item.GetProperty("rule_id").GetString())
                .Where(value => !string.IsNullOrWhiteSpace(value))
                .ToArray(),
            activation_policy = "Registry entries and draft invariants are not completed or legally active rules. No rule can produce a compliance PASS until its source/applicability review, implementation, tests and required technical/authority review are complete."
        };
    }

    public static object GetRulebook(string rulebookId, string buildingTypeId = "")
    {
        string requested = (rulebookId ?? string.Empty).Trim().ToUpperInvariant();
        if (requested.Length == 0)
            throw new InvalidDataException("rulebook_id is required (for example AR-08).");

        using JsonDocument registry = LoadJson(RulebookRegistryResource);
        using JsonDocument core = LoadJson(CoreRulesResource);
        JsonElement selected = default;
        foreach (JsonElement entry in registry.RootElement.GetProperty("rulebooks").EnumerateArray())
        {
            if (string.Equals(entry.GetProperty("id").GetString(), requested, StringComparison.Ordinal))
            {
                selected = entry.Clone();
                break;
            }
        }
        if (selected.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("Unknown architectural rulebook ID: " + requested);

        var rules = new List<JsonElement>();
        foreach (JsonElement rule in core.RootElement.GetProperty("rules").EnumerateArray())
        {
            if (string.Equals(rule.GetProperty("rulebook_id").GetString(), requested, StringComparison.Ordinal))
                rules.Add(rule.Clone());
        }

        JsonElement? typology = null;
        if (!string.IsNullOrWhiteSpace(buildingTypeId))
        {
            using JsonDocument typeCatalogue = LoadJson(TypologyCatalogueResource);
            foreach (JsonElement item in typeCatalogue.RootElement.GetProperty("types").EnumerateArray())
            {
                if (string.Equals(item.GetProperty("id").GetString(), buildingTypeId.Trim(), StringComparison.Ordinal))
                {
                    typology = item.Clone();
                    break;
                }
            }
            if (!typology.HasValue)
                throw new InvalidDataException("Unknown building_type_id: " + buildingTypeId);
        }

        return new
        {
            schema_version = "nextai.architectural-rulebook-response.v1",
            reasoning_mode_independent = true,
            rule_schema = RuleSchemaResource,
            rulebook = selected,
            matching_core_rules = rules,
            matching_core_rule_count = rules.Count,
            building_type = typology,
            status = selected.TryGetProperty("status", out JsonElement status) ? status.GetString() : "unknown",
            authority_note = "A registry entry is not a complete rulebook. Returned core rules may be draft/partial; obey each rule's lifecycle and implementation status. Missing active rules remain unresolved, not passed.",
            mutation_permitted = false,
            compliance_certification_permitted = false
        };
    }

    public static object GetBuildingTypology(string buildingTypeId)
    {
        string requested = (buildingTypeId ?? string.Empty).Trim();
        if (requested.Length == 0)
            throw new InvalidDataException("building_type_id is required.");

        using JsonDocument typologies = LoadJson(TypologyCatalogueResource);
        using JsonDocument registry = LoadJson(RulebookRegistryResource);
        JsonElement selected = default;
        foreach (JsonElement item in typologies.RootElement.GetProperty("types").EnumerateArray())
        {
            if (string.Equals(item.GetProperty("id").GetString(), requested, StringComparison.Ordinal))
            {
                selected = item.Clone();
                break;
            }
        }
        if (selected.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("Unknown building_type_id: " + requested);

        var modules = new List<JsonElement>();
        if (selected.TryGetProperty("rulebook_modules", out JsonElement moduleIds) &&
            moduleIds.ValueKind == JsonValueKind.Array)
        {
            var wanted = new HashSet<string>(
                moduleIds.EnumerateArray().Where(x => x.ValueKind == JsonValueKind.String)
                    .Select(x => x.GetString() ?? string.Empty),
                StringComparer.Ordinal);
            foreach (JsonElement item in registry.RootElement.GetProperty("rulebooks").EnumerateArray())
            {
                if (wanted.Contains(item.GetProperty("id").GetString() ?? string.Empty))
                    modules.Add(item.Clone());
            }
        }

        return new
        {
            schema_version = "nextai.building-typology-response.v1",
            reasoning_mode_independent = true,
            typology = selected,
            relevant_rulebooks = modules,
            relevant_rulebook_count = modules.Count,
            status = selected.TryGetProperty("status", out JsonElement status) ? status.GetString() : "unknown",
            authority_note = "This is an initial typology catalogue entry, not a completed specialist code/rule pack. Do not assume unlisted specialist requirements are satisfied.",
            mutation_permitted = false,
            compliance_certification_permitted = false
        };
    }
}
