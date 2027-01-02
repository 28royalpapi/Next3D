using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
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
    private const string StructuralMemberRoutesResource =
        "NextAI.McpServer.structural_member_design_routes.v1.json";
    private const string StructuralCalculationMethodLibraryResource =
        "NextAI.McpServer.structural_calculation_method_library.v1.json";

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
        using JsonDocument memberRoutes = Load(StructuralMemberRoutesResource);
        using JsonDocument methodLibrary = Load(StructuralCalculationMethodLibraryResource);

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
            structural_member_design_routes = memberRoutes.RootElement.Clone(),
            structural_calculation_method_library = methodLibrary.RootElement.Clone(),
            nested_native_tool_contracts = nativeContracts.RootElement.Clone(),
            structural_boundary = key == "structural" || key == "all"
                ? "NextAI identifies source context, prepares requests and validates result completeness. The selected external calculation model performs numerical design; an independent qualified engineer reviews it. NextAI does not calculate or self-approve."
                : null,
            native_execution_boundary = "This resource is guidance, not execution authority. Discover exact live host tools and schemas, ask for missing critical inputs, obtain local user approval, then verify native read-back and persistence."
        };
    }

    public static object GetStructuralMemberDesignRoute(string memberType, string slabSystemType)
    {
        string member = (memberType ?? string.Empty).Trim().ToLowerInvariant();
        string slabSystem = (slabSystemType ?? string.Empty).Trim().ToLowerInvariant();
        using JsonDocument registry = Load(StructuralMemberRoutesResource);
        JsonElement routes = registry.RootElement.GetProperty("routes");
        JsonElement selected;
        if (member == "slab")
        {
            if (slabSystem is not ("solid" or "flat" or "waffle" or "ribbed"))
                throw new InvalidDataException("slab_system_type must be solid, flat, waffle or ribbed.");
            selected = routes.GetProperty("slab").GetProperty("systems").GetProperty(slabSystem);
        }
        else if (member is "column" or "beam")
        {
            if (!string.IsNullOrWhiteSpace(slabSystem))
                throw new InvalidDataException("slab_system_type is only allowed for member_type slab.");
            selected = routes.GetProperty(member);
        }
        else throw new InvalidDataException("member_type must be column, beam or slab.");

        return new
        {
            schema_version = "nextai.structural-member-design-route.v1",
            member_type = member,
            slab_system_type = member == "slab" ? slabSystem : null,
            registry_policy = registry.RootElement.GetProperty("policy").Clone(),
            load_combination_rule = registry.RootElement.GetProperty("load_combination_rule").Clone(),
            required_method_evidence = registry.RootElement.GetProperty("required_method_evidence").Clone(),
            selected_route = selected.Clone(),
            numerical_design_values_generated = false,
            code_compliance_certified = false,
            engineer_review_required = true,
            native_mutation_permitted = false
        };
    }

    public static object GetStructuralCalculationMethodLibrary(
        string codeProfileId,
        string edition,
        string nationalAnnexId,
        string nationalAnnexEdition,
        string memberFamily,
        string standardTitle = "")
    {
        string profileId = (codeProfileId ?? string.Empty).Trim();
        string selectedEdition = (edition ?? string.Empty).Trim();
        string annexId = (nationalAnnexId ?? string.Empty).Trim();
        string annexEdition = (nationalAnnexEdition ?? string.Empty).Trim();
        string family = (memberFamily ?? string.Empty).Trim().ToLowerInvariant();
        string requestedStandardTitle = (standardTitle ?? string.Empty).Trim();

        using JsonDocument profiles = Load(StructuralCodeProfilesResource);
        JsonElement selectedProfile = default;
        foreach (JsonElement profile in profiles.RootElement.GetProperty("profiles").EnumerateArray())
        {
            if (ReadString(profile, "id") == profileId)
            {
                selectedProfile = profile;
                break;
            }
        }

        using JsonDocument library = Load(StructuralCalculationMethodLibraryResource);
        if (selectedProfile.ValueKind != JsonValueKind.Object)
        {
            return new
            {
                status = "code_profile_not_registered",
                code_profile_id = profileId,
                edition = selectedEdition,
                verified_method_pack_count = 0,
                method_packs = Array.Empty<JsonElement>(),
                code_verified_calculation_permitted = false,
                errors = new[] { "Select a code profile installed in the Next3D structural code registry." }
            };
        }

        var errors = new List<string>();
        string registeredEdition = ReadString(selectedProfile, "edition");
        bool projectSelectedEdition = registeredEdition.Contains("exact ", StringComparison.OrdinalIgnoreCase);
        if (string.IsNullOrWhiteSpace(selectedEdition) ||
            selectedEdition.Contains("exact ", StringComparison.OrdinalIgnoreCase) ||
            (!projectSelectedEdition && selectedEdition != registeredEdition))
            errors.Add(projectSelectedEdition
                ? "This project-selected code profile requires a concrete exact edition from the project authority; registry placeholder text is not an edition."
                : "The requested edition must exactly match the concrete edition registered for this code profile.");

        string registeredTitle = ReadString(selectedProfile, "standard_title");
        bool projectSelectedTitle =
            registeredTitle.Contains("Project-selected", StringComparison.OrdinalIgnoreCase) ||
            registeredTitle.Contains("National implementation", StringComparison.OrdinalIgnoreCase) ||
            registeredTitle.Contains("Project/authority-selected", StringComparison.OrdinalIgnoreCase);
        if (projectSelectedTitle)
        {
            if (string.IsNullOrWhiteSpace(requestedStandardTitle) ||
                requestedStandardTitle.Contains("exact ", StringComparison.OrdinalIgnoreCase) ||
                requestedStandardTitle.Contains("Project-selected", StringComparison.OrdinalIgnoreCase))
                errors.Add("This generic code profile requires the concrete project/authority-selected standard title.");
        }
        else
        {
            if (string.IsNullOrWhiteSpace(requestedStandardTitle))
                requestedStandardTitle = registeredTitle;
            else if (requestedStandardTitle != registeredTitle)
                errors.Add("standard_title must match the exact standard registered for this code profile.");
        }

        bool annexRequired = Child(selectedProfile, "national_annex_required").ValueKind == JsonValueKind.True;
        if (annexRequired && (string.IsNullOrWhiteSpace(annexId) || string.IsNullOrWhiteSpace(annexEdition)))
            errors.Add("This code profile requires the exact project-selected National Annex/local adoption ID and edition.");

        string registeredAnnexEdition = ReadString(selectedProfile, "national_annex_edition");
        if (!string.IsNullOrWhiteSpace(registeredAnnexEdition) && annexEdition != registeredAnnexEdition)
            errors.Add("The National Annex edition does not match the selected registered code profile.");

        string[] allowedFamilies = { "column", "beam", "solid_slab", "flat_slab", "waffle_slab", "ribbed_slab" };
        if (!string.IsNullOrWhiteSpace(family) && !allowedFamilies.Contains(family, StringComparer.Ordinal))
            errors.Add("member_family must be column, beam, solid_slab, flat_slab, waffle_slab or ribbed_slab.");

        var matching = new List<JsonElement>();
        JsonElement packs = Child(library.RootElement, "method_packs");
        if (errors.Count == 0 && packs.ValueKind == JsonValueKind.Array)
        {
            foreach (JsonElement pack in packs.EnumerateArray())
            {
                JsonElement basis = Child(pack, "code_basis");
                if (ReadString(pack, "admission_status") == "verified" &&
                    ReadString(basis, "code_profile_id") == profileId &&
                    ReadString(basis, "standard_title") == requestedStandardTitle &&
                    ReadString(basis, "edition") == selectedEdition &&
                    ReadString(basis, "national_annex_id") == annexId &&
                    ReadString(basis, "national_annex_edition") == annexEdition &&
                    (string.IsNullOrWhiteSpace(family) || ReadString(pack, "member_family") == family))
                    matching.Add(pack.Clone());
            }
        }

        return new
        {
            schema_version = "nextai.structural-calculation-method-library-response.v1",
            status = errors.Count > 0 ? "blocked_code_basis_mismatch" :
                matching.Count > 0 ? "verified_methods_available" : "no_verified_method_pack_installed",
            library_status = ReadString(library.RootElement, "status"),
            code_profile_id = profileId,
            standard_title = requestedStandardTitle,
            edition = selectedEdition,
            national_annex_id = annexId,
            national_annex_edition = annexEdition,
            member_family = family,
            verified_method_pack_count = matching.Count,
            method_packs = matching,
            method_pack_hashes = matching.Select(pack => new
            {
                method_pack_id = ReadString(pack, "method_pack_id"),
                method_pack_sha256 = Convert.ToHexString(
                    SHA256.HashData(Encoding.UTF8.GetBytes(pack.GetRawText()))).ToLowerInvariant()
            }).ToArray(),
            code_verified_calculation_permitted = errors.Count == 0 && matching.Count > 0,
            external_calculation_submission_authorized = false,
            engineer_review_required = true,
            errors
        };
    }

    public static JsonElement GetStructuralCodeProfiles()
    {
        using JsonDocument registry = Load(StructuralCodeProfilesResource);
        return registry.RootElement.GetProperty("profiles").Clone();
    }

    public static JsonElement GetStructuralCodeProfileRegistry()
    {
        using JsonDocument registry = Load(StructuralCodeProfilesResource);
        return registry.RootElement.Clone();
    }

    public static List<string> ValidateStructuralCodeBasis(JsonElement basis)
    {
        var errors = new List<string>();
        string profileId = ReadString(basis, "concrete_code_profile");
        string edition = ReadString(basis, "edition");
        string standardTitle = ReadString(basis, "standard_title");
        string jurisdiction = ReadString(basis, "jurisdiction");

        using JsonDocument registry = Load(StructuralCodeProfilesResource);
        JsonElement profiles = registry.RootElement.GetProperty("profiles");
        JsonElement selected = default;
        if (profiles.ValueKind == JsonValueKind.Array)
        {
            foreach (var candidate in profiles.EnumerateArray())
                if (ReadString(candidate, "id") == profileId)
                {
                    selected = candidate;
                    break;
                }
        }

        if (selected.ValueKind != JsonValueKind.Object)
            errors.Add("design_basis.concrete_code_profile is not present in the installed Next3D structural code-profile registry.");
        else
        {
            string expectedEdition = ReadString(selected, "edition");
            if (!string.IsNullOrWhiteSpace(expectedEdition) &&
                !expectedEdition.Contains("exact ", StringComparison.OrdinalIgnoreCase) &&
                edition != expectedEdition)
                errors.Add("design_basis.edition does not match the exact edition registered for " + profileId + ".");
            if (string.IsNullOrWhiteSpace(edition) ||
                edition.Contains("exact ", StringComparison.OrdinalIgnoreCase))
                errors.Add("design_basis.edition must be a concrete, exact edition, not a registry placeholder.");

            string expectedTitle = ReadString(selected, "standard_title");
            if (!string.IsNullOrWhiteSpace(expectedTitle) &&
                !expectedTitle.Contains("Project-selected", StringComparison.OrdinalIgnoreCase) &&
                !expectedTitle.Contains("National implementation", StringComparison.OrdinalIgnoreCase) &&
                !expectedTitle.Contains("Project/authority-selected", StringComparison.OrdinalIgnoreCase) &&
                standardTitle != expectedTitle)
                errors.Add("design_basis.standard_title must match the selected Next3D code profile.");
            if (string.IsNullOrWhiteSpace(standardTitle))
                errors.Add("design_basis.standard_title is required.");

            var jurisdictions = Child(selected, "jurisdiction");
            if (jurisdictions.ValueKind == JsonValueKind.Array &&
                !jurisdictions.EnumerateArray().Any(x => x.ValueKind == JsonValueKind.String &&
                    (x.GetString() == "Any" || x.GetString() == jurisdiction ||
                     x.GetString() == "Project jurisdiction in a Eurocode-adopting country")))
                errors.Add("design_basis.jurisdiction is outside the selected code profile's registered jurisdiction.");

            if (Child(selected, "national_annex_required").ValueKind == JsonValueKind.True)
            {
                if (string.IsNullOrWhiteSpace(ReadString(basis, "national_annex_id")))
                    errors.Add("The selected structural code profile requires a project-selected National Annex/local adoption ID.");
                if (string.IsNullOrWhiteSpace(ReadString(basis, "national_annex_edition")))
                    errors.Add("The selected structural code profile requires the exact National Annex/local adoption edition.");
                string registeredAnnexEdition = ReadString(selected, "national_annex_edition");
                if (!string.IsNullOrWhiteSpace(registeredAnnexEdition) &&
                    ReadString(basis, "national_annex_edition") != registeredAnnexEdition)
                    errors.Add("design_basis.national_annex_edition does not match the registered selected code profile.");
            }

            if (Child(selected, "legacy_only").ValueKind == JsonValueKind.True &&
                string.IsNullOrWhiteSpace(ReadString(basis, "legacy_use_justification")))
                errors.Add("Withdrawn legacy structural code profiles require a recorded project justification.");
            if (Child(selected, "required_project_authority_reference").ValueKind == JsonValueKind.True &&
                string.IsNullOrWhiteSpace(ReadString(basis, "project_authority_reference")))
                errors.Add("The selected code profile requires a named project authority/reference.");
        }

        if (string.IsNullOrWhiteSpace(ReadString(basis, "code_source_reference")))
            errors.Add("design_basis.code_source_reference is required.");
        string sourceHash = ReadString(basis, "code_source_sha256");
        if (sourceHash.Length != 64 || sourceHash.Any(c => !Uri.IsHexDigit(c)) || sourceHash != sourceHash.ToLowerInvariant())
            errors.Add("design_basis.code_source_sha256 must be a lowercase SHA-256.");
        return errors;
    }

    private static JsonElement Child(JsonElement parent, string property)
    {
        return parent.ValueKind == JsonValueKind.Object && parent.TryGetProperty(property, out var value)
            ? value
            : default;
    }

    private static string ReadString(JsonElement parent, string property)
    {
        var value = Child(parent, property);
        return value.ValueKind == JsonValueKind.String ? value.GetString() ?? "" : "";
    }

    private static JsonDocument Load(string resourceName)
    {
        using Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(resourceName)
            ?? throw new FileNotFoundException("Installed NextAI engineering playbook resource is missing.", resourceName);
        return JsonDocument.Parse(stream);
    }
}
