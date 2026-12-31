using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Runtime engineering playbooks shared by every reasoning provider.
/// These are installed Next3D system resources, not model weights.
/// </summary>
internal static class EngineeringPlaybookCatalog
{
    private const string CrossDisciplineResource =
        "NextAI.McpServer.NEXTAI_CROSS_DISCIPLINE_DRAWING_CURRICULUM.v1.json";
    private const string StructuralResource =
        "NextAI.McpServer.NEXTAI_STRUCTURAL_PLANNING_CURRICULUM.v1.json";
    private const string CodeProfilesResource =
        "NextAI.McpServer.engineering_discipline_code_profiles.v1.json";
    private const string StructuralCodeProfilesResource =
        "NextAI.McpServer.structural_code_profiles.v1.json";
    private const string NativeContractsResource =
        "NextAI.McpServer.nested_native_tool_contracts.v1.json";

    private static readonly IReadOnlyDictionary<string, string> CrossDisciplineSections =
        new Dictionary<string, string>(StringComparer.Ordinal)
        {
            ["architecture"] = "architecture",
            ["electrical"] = "electrical",
            ["plumbing"] = "plumbing",
            ["hvac_mep"] = "hvac_mechanical_services",
            ["mechanical"] = "mechanical_components"
        };

    public static object Get(string discipline)
    {
        string key = (discipline ?? string.Empty).Trim().ToLowerInvariant();
        if (key is not ("architecture" or "structural" or "electrical" or "plumbing" or "hvac_mep" or "mechanical" or "all"))
            throw new InvalidDataException(
                "discipline must be architecture, structural, electrical, plumbing, hvac_mep, mechanical or all.");

        using JsonDocument cross = Load(CrossDisciplineResource);
        using JsonDocument structural = Load(StructuralResource);
        using JsonDocument codeProfiles = Load(CodeProfilesResource);
        using JsonDocument structuralCodeProfiles = Load(StructuralCodeProfilesResource);
        using JsonDocument nativeContracts = Load(NativeContractsResource);

        JsonElement crossRoot = cross.RootElement;
        JsonElement common = crossRoot.GetProperty("common_operator_contract").Clone();
        JsonElement verification = crossRoot.GetProperty("shared_verification").Clone();

        object disciplineRules = key switch
        {
            "structural" => structural.RootElement.Clone(),
            "all" => new
            {
                architecture = crossRoot.GetProperty("architecture").Clone(),
                electrical = crossRoot.GetProperty("electrical").Clone(),
                plumbing = crossRoot.GetProperty("plumbing").Clone(),
                hvac_mep = crossRoot.GetProperty("hvac_mechanical_services").Clone(),
                mechanical = crossRoot.GetProperty("mechanical_components").Clone(),
                structural = structural.RootElement.Clone()
            },
            _ => crossRoot.GetProperty(CrossDisciplineSections[key]).Clone()
        };

        return new
        {
            schema_version = "nextai.shared-engineering-playbook.v1",
            discipline = key,
            delivery = "NEXT3D_RUNTIME_RESOURCE",
            reasoning_mode_independent = true,
            requires_nextai_model_weights = false,
            external_model_download_required = false,
            rule = "The playbook is supplied by the installed Next3D operator system to whichever reasoning provider is connected. It is not embedded only in the NextAI student weights.",
            common_operator_contract = common,
            discipline_rules = disciplineRules,
            shared_verification = verification,
            exact_project_selected_code_profiles = codeProfiles.RootElement.Clone(),
            structural_code_profile_registry = structuralCodeProfiles.RootElement.Clone(),
            nested_native_tool_contracts = nativeContracts.RootElement.Clone(),
            structural_boundary = key == "structural" || key == "all"
                ? "NextAI identifies source context, prepares requests and validates result completeness. The selected external calculation model performs numerical design; an independent qualified engineer reviews it. NextAI does not calculate or self-approve."
                : null,
            native_execution_boundary = "This resource is guidance, not execution authority. Discover exact live host tools and schemas, ask for missing critical inputs, obtain local user approval, then verify native read-back and persistence."
        };
    }

    private static JsonDocument Load(string resourceName)
    {
        using Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(resourceName)
            ?? throw new FileNotFoundException("Installed NextAI engineering playbook resource is missing.", resourceName);
        return JsonDocument.Parse(stream);
    }
}
