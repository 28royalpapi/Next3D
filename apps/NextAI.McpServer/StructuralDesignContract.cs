using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// NextAI structural design workflow gate for external structural reasoning and native drawing intent.
/// This validates completeness and provenance; it is not a structural solver.
/// </summary>
internal static class StructuralDesignContract
{
    private static readonly HashSet<string> Hosts = new(StringComparer.Ordinal)
        { "nextai_workspace", "autocad", "revit", "freecad", "bimcraft" };
    private static readonly HashSet<string> BuildingTypes = new(StringComparer.Ordinal)
        { "bungalow", "multi_storey_residential", "mansion_or_large_residence", "commercial", "industrial", "mixed_use", "other" };
    private static readonly HashSet<string> Scopes = new(StringComparer.Ordinal)
        { "global_frame", "foundation", "column", "beam", "slab", "stair", "retaining_wall", "connection" };
    private static readonly HashSet<string> CrewRoles = new(StringComparer.Ordinal)
        { "SURV", "ENG-STR", "ENG-SITE", "FOREMAN", "MASON", "CARP", "STEEL-FIX", "CONC", "PLANT-OP", "QA-QC", "HSE", "ELECT", "PLUMB" };

    private sealed record Pattern(
        string[] Inputs, string[] Effects, (string Face, string Direction)[] Bars,
        string[] Checks, string[] Sheets);

    private sealed record SlabPanelClassification(
        string Status,
        string Behaviour,
        string? MainSpanDirection,
        double? LongToShortSpanRatio,
        string[] RequiredMomentComponents,
        (string Face, string Direction)[] RequiredReinforcementGroups,
        string[] RequiredChecks,
        string[] Errors,
        string MethodId,
        string ClassificationSha256);

    private sealed record ColumnActionClassificationRow(
        string CombinationId,
        string SectionId,
        string StationId,
        double PositionMm,
        double NEdKN,
        double MxEdKNm,
        double MyEdKNm,
        string Classification,
        bool AxialActive,
        bool MxActive,
        bool MyActive);

    private sealed record BeamActionClassificationRow(
        string CombinationId, string SpanId, string SectionId, string StationId, string StationRole,
        double PositionMm, double MEdKNm, double VEdKN, double TEdKNm, double NEdKN, double DeflectionMm,
        string MomentZone, string IndicativeTensionFace, bool ShearActive, bool TorsionActive, bool DeflectionResponseActive);

    private static readonly Dictionary<string, Pattern> Patterns = new(StringComparer.Ordinal)
    {
        ["global_frame"] = new(
            new[] { "building_grid", "level_stack", "lateral_resisting_system", "load_cases", "diaphragm", "support_conditions", "load_path" },
            new[] { "global_stability", "storey_drift", "base_shear", "torsional_response" },
            Array.Empty<(string, string)>(),
            new[] { "global_stability", "load_path_continuity", "storey_drift", "robustness" },
            new[] { "global_analysis_report", "structural_framing_plans" }),
        ["slab"] = new(
            new[] { "panel_id", "slab_system_type", "thickness", "loads", "materials" },
            new[] { "shear_x", "shear_y", "deflection" },
            Array.Empty<(string, string)>(),
            new[] { "shear", "deflection", "crack_control" },
            new[] { "slab_reinforcement_plan", "slab_sections", "slab_bar_schedule" }),
        ["beam"] = new(
            new[] { "member_id", "grid_start_end", "clear_span", "support_conditions", "section", "loads", "materials", "continuity" },
            new[] { "n_ed", "my_ed", "mz_ed", "vy_ed", "vz_ed", "torsion_ed", "deflection" },
            new[] { ("top", "longitudinal"), ("bottom", "longitudinal"), ("links", "closed_link") },
            new[] { "flexure", "shear", "torsion", "anchorage", "deflection", "crack_control" },
            new[] { "beam_layout", "beam_schedule", "beam_reinforcement_details" }),
        ["column"] = new(
            new[] { "member_id", "level_stack", "grid_location", "section", "effective_lengths", "restraints", "loads", "materials" },
            new[] { "n_ed", "mx_ed", "my_ed", "slenderness_x", "slenderness_y", "second_order_effects" },
            new[] { ("longitudinal", "longitudinal"), ("ties", "closed_link") },
            new[] { "axial_bending_interaction", "slenderness", "second_order", "shear", "confinement", "lap_and_anchorage" },
            new[] { "column_layout_by_level", "column_schedule", "column_reinforcement_details" }),
        ["foundation"] = new(
            new[] { "support_reactions", "ground_model", "groundwater", "foundation_level", "foundation_type", "settlement_criteria", "loads", "materials" },
            new[] { "bearing_pressure", "settlement", "sliding", "overturning", "uplift", "punching_shear" },
            new[] { ("bottom", "x"), ("bottom", "y"), ("top", "x"), ("top", "y") },
            new[] { "bearing", "total_settlement", "differential_settlement", "sliding", "overturning", "punching_shear", "flexure", "shear" },
            new[] { "foundation_layout", "foundation_sections", "foundation_schedule", "foundation_reinforcement_details" }),
        ["stair"] = new(
            new[] { "flight_geometry", "landing_geometry", "levels", "support_conditions", "loads", "materials", "clearances" },
            new[] { "flight_moment", "landing_moment", "shear", "deflection" },
            new[] { ("bottom", "longitudinal"), ("top", "longitudinal"), ("distribution", "transverse") },
            new[] { "flexure", "shear", "anchorage", "deflection", "geometry_and_headroom" },
            new[] { "stair_plan", "stair_sections", "stair_reinforcement_details" }),
        ["retaining_wall"] = new(
            new[] { "wall_geometry", "retained_levels", "ground_model", "groundwater", "surcharge", "drainage", "loads", "materials" },
            new[] { "earth_pressure", "base_pressure", "sliding", "overturning", "global_stability" },
            new[] { ("vertical", "longitudinal"), ("horizontal", "transverse"), ("base", "x") },
            new[] { "sliding", "overturning", "bearing", "global_stability", "stem_flexure", "stem_shear", "base_flexure" },
            new[] { "retaining_wall_layout", "retaining_wall_sections", "retaining_wall_details" }),
        ["connection"] = new(
            new[] { "connected_member_refs", "connection_forces", "connection_type", "material_grades", "bolt_or_weld_specification" },
            new[] { "connection_resistance", "bolt_or_weld_check", "block_shear", "serviceability" },
            Array.Empty<(string, string)>(),
            new[] { "connection_resistance", "bolt_or_weld_check", "block_shear", "serviceability" },
            new[] { "connection_details", "connection_schedule" })
    };

    private static JsonElement Child(JsonElement node, string name) =>
        node.ValueKind == JsonValueKind.Object && node.TryGetProperty(name, out var value) ? value : default;

    private static string Text(JsonElement node, string name)
    {
        var value = Child(node, name);
        return value.ValueKind == JsonValueKind.String ? value.GetString() ?? "" : "";
    }

    private static JsonElement? CloneOptional(JsonElement value) =>
        value.ValueKind == JsonValueKind.Undefined ? null : value.Clone();

    private static bool Number(JsonElement node, string name, out double value)
    {
        value = 0;
        var item = Child(node, name);
        return item.ValueKind == JsonValueKind.Number && item.TryGetDouble(out value) && double.IsFinite(value);
    }

    private static string Hash(string value) =>
        Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(value))).ToLowerInvariant();

    private static string RawJson(JsonElement value) =>
        value.ValueKind == JsonValueKind.Undefined ? "null" : value.GetRawText();

    private static bool IsHash(string value) =>
        value.Length == 64 && value.All(Uri.IsHexDigit) && value == value.ToLowerInvariant();

    private sealed record MethodPackRegistrySnapshot(
        string Status,
        string? Error,
        JsonElement[] VerifiedPacks);

    private static MethodPackRegistrySnapshot LoadMethodPackRegistry()
    {
        try
        {
            using var stream = typeof(StructuralDesignContract).Assembly.GetManifestResourceStream(
                "NextAI.McpServer.structural_calculation_method_library.v1.json");
            if (stream is null)
                return new MethodPackRegistrySnapshot("registry_missing", "Embedded structural method library resource is missing.", Array.Empty<JsonElement>());

            using var document = JsonDocument.Parse(stream);
            var root = document.RootElement;
            var status = Text(root, "status");
            var packs = Child(root, "method_packs");
            if (packs.ValueKind != JsonValueKind.Array)
                return new MethodPackRegistrySnapshot("registry_invalid", "method_packs must be an array.", Array.Empty<JsonElement>());

            var verified = packs.EnumerateArray()
                .Where(pack => Text(pack, "admission_status") == "verified")
                .Select(pack => pack.Clone())
                .ToArray();
            if (verified.Length == 0 && string.IsNullOrWhiteSpace(status))
                status = "registry_empty_or_unclassified";
            return new MethodPackRegistrySnapshot(status, null, verified);
        }
        catch (Exception error) when (error is JsonException or IOException or InvalidOperationException)
        {
            return new MethodPackRegistrySnapshot(
                "registry_unavailable",
                "Could not load the embedded structural method library: " + error.Message,
                Array.Empty<JsonElement>());
        }
    }

    private static object MethodLibrarySummary()
    {
        var registry = LoadMethodPackRegistry();
        return new
        {
            status = registry.Status,
            error = registry.Error,
            verified_method_pack_count = registry.VerifiedPacks.Length,
            numerical_design_permission = "requires_exact_project_code_profile_standard_edition_national_annex_id_and_edition_member_family_and_pack_sha256_lookup",
            unspecified_project_numerical_design_permitted = false,
            method_pack_selection_requires_exact_profile_title_edition_national_annex_family_and_hash = true,
            verified_method_packs = registry.VerifiedPacks.Select(pack => new
            {
                method_pack_id = Text(pack, "method_pack_id"),
                method_pack_sha256 = Hash(pack.GetRawText()),
                member_family = Text(pack, "member_family"),
                code_profile_id = Text(Child(pack, "code_basis"), "code_profile_id"),
                standard_title = Text(Child(pack, "code_basis"), "standard_title"),
                edition = Text(Child(pack, "code_basis"), "edition"),
                national_annex_id = Text(Child(pack, "code_basis"), "national_annex_id"),
                national_annex_edition = Text(Child(pack, "code_basis"), "national_annex_edition")
            }).ToArray()
        };
    }

    private static string ResolveMethodFamily(JsonElement member)
    {
        var type = Text(member, "member_type");
        if (type != "slab") return type;
        return Text(Child(member, "member_design_inputs"), "slab_system_type") switch
        {
            "solid" => "solid_slab",
            "flat" => "flat_slab",
            "waffle" => "waffle_slab",
            "ribbed" => "ribbed_slab",
            _ => ""
        };
    }

    private static JsonElement FindAdmittedMethodPack(
        MethodPackRegistrySnapshot registry,
        string methodPackId,
        string methodPackSha256,
        string memberFamily,
        JsonElement designBasis)
    {
        if (string.IsNullOrWhiteSpace(methodPackId) || !IsHash(methodPackSha256))
            return default;

        foreach (var pack in registry.VerifiedPacks)
        {
            var basis = Child(pack, "code_basis");
            if (Text(pack, "method_pack_id") != methodPackId ||
                Text(pack, "member_family") != memberFamily ||
                !string.Equals(Hash(pack.GetRawText()), methodPackSha256, StringComparison.Ordinal) ||
                Text(basis, "code_profile_id") != Text(designBasis, "concrete_code_profile") ||
                Text(basis, "standard_title") != Text(designBasis, "standard_title") ||
                Text(basis, "edition") != Text(designBasis, "edition") ||
                Text(basis, "national_annex_id") != Text(designBasis, "national_annex_id") ||
                Text(basis, "national_annex_edition") != Text(designBasis, "national_annex_edition"))
                continue;
            return pack;
        }
        return default;
    }

    private static bool MethodCheckResolvesToPack(
        JsonElement check,
        JsonElement pack,
        out string reason)
    {
        reason = "";
        var referenceId = Text(check, "method_reference_id");
        var clauseReference = Text(check, "method_clause_reference");
        var sourceReference = Text(check, "method_source_reference");
        var sourceSha = Text(check, "method_source_sha256");
        if (string.IsNullOrWhiteSpace(referenceId) || string.IsNullOrWhiteSpace(clauseReference) ||
            string.IsNullOrWhiteSpace(sourceReference) || !IsHash(sourceSha))
        {
            reason = "reported PASS must include method_reference_id, exact method_clause_reference, method_source_reference and method_source_sha256.";
            return false;
        }

        var refs = Child(pack, "method_references");
        if (refs.ValueKind != JsonValueKind.Array)
        {
            reason = "admitted method pack has no method_references array.";
            return false;
        }

        foreach (var reference in refs.EnumerateArray())
        {
            if (Text(reference, "method_reference_id") != referenceId)
                continue;
            var clause = Text(reference, "clause");
            var subclause = Text(reference, "subclause");
            var expectedClause = string.IsNullOrWhiteSpace(subclause) ? clause : clause + "." + subclause;
            if (clauseReference != clause && clauseReference != expectedClause)
                continue;

            var sourceId = Text(reference, "source_document_id");
            var sourceDocs = Child(pack, "source_documents");
            if (sourceDocs.ValueKind != JsonValueKind.Array)
                break;
            foreach (var source in sourceDocs.EnumerateArray())
            {
                if (Text(source, "source_document_id") != sourceId)
                    continue;
                if (Text(source, "source_reference") == sourceReference &&
                    Text(source, "source_sha256") == sourceSha)
                    return true;
                reason = "reported PASS source reference/hash does not match the source document bound to its exact method clause.";
                return false;
            }
        }
        reason = "reported PASS clause/reference ID does not resolve inside the selected admitted method pack.";
        return false;
    }

    private static void ValidateMemberMethodPack(
        JsonElement member,
        JsonElement designBasis,
        MethodPackRegistrySnapshot registry,
        List<string> errors)
    {
        var family = ResolveMethodFamily(member);
        if (string.IsNullOrWhiteSpace(family))
        {
            errors.Add(Text(member, "member_id") + ": member family has no verified structural method-pack route.");
            return;
        }

        if (registry.Error is not null)
        {
            errors.Add(Text(member, "member_id") + ": " + registry.Error + " Numerical design and drawing intent are blocked.");
            return;
        }

        var checks = Child(member, "reported_checks");
        JsonElement? matchedPack = null;
        if (checks.ValueKind == JsonValueKind.Object)
        {
            foreach (var property in checks.EnumerateObject())
            {
                var check = property.Value;
                if (Text(check, "status") != "reported_pass")
                    continue;
                var pack = FindAdmittedMethodPack(
                    registry,
                    Text(check, "method_pack_id"),
                    Text(check, "method_pack_sha256"),
                    family,
                    designBasis);
                if (pack.ValueKind == JsonValueKind.Object)
                {
                    matchedPack = pack;
                    break;
                }
            }
        }

        if (matchedPack is null)
        {
            errors.Add(Text(member, "member_id") + ": no admitted verified normative method pack matches the selected project code profile, exact edition, National Annex and member family '" + family + "'. Numerical design checks and structural drawing intent are blocked.");
            return;
        }

        foreach (var property in checks.EnumerateObject())
        {
            var check = property.Value;
            if (Text(check, "status") != "reported_pass")
                continue;
            if (Text(check, "method_pack_id") != Text(matchedPack.Value, "method_pack_id") ||
                Text(check, "method_pack_sha256") != Hash(matchedPack.Value.GetRawText()))
            {
                errors.Add(Text(member, "member_id") + ": reported PASS check " + property.Name + " is not bound to the exact admitted method pack.");
                continue;
            }
            if (!MethodCheckResolvesToPack(check, matchedPack.Value, out var reason))
                errors.Add(Text(member, "member_id") + ": reported PASS check " + property.Name + ": " + reason);
        }
    }

    private static bool JsonEquivalent(JsonElement left, JsonElement right)
    {
        if (left.ValueKind != right.ValueKind) return false;
        switch (left.ValueKind)
        {
            case JsonValueKind.Object:
            {
                var leftProperties = left.EnumerateObject().ToArray();
                var rightProperties = right.EnumerateObject().ToArray();
                if (leftProperties.Length != rightProperties.Length) return false;
                foreach (var property in leftProperties)
                {
                    if (!right.TryGetProperty(property.Name, out var other) ||
                        !JsonEquivalent(property.Value, other))
                        return false;
                }
                return true;
            }
            case JsonValueKind.Array:
            {
                if (left.GetArrayLength() != right.GetArrayLength()) return false;
                for (int i = 0; i < left.GetArrayLength(); i++)
                    if (!JsonEquivalent(left[i], right[i])) return false;
                return true;
            }
            case JsonValueKind.String:
                return left.GetString() == right.GetString();
            case JsonValueKind.Number:
                return left.TryGetDouble(out var leftNumber) &&
                       right.TryGetDouble(out var rightNumber) &&
                       double.IsFinite(leftNumber) && double.IsFinite(rightNumber) &&
                       Math.Abs(leftNumber - rightNumber) <= 1e-9 * Math.Max(1.0, Math.Max(Math.Abs(leftNumber), Math.Abs(rightNumber)));
            case JsonValueKind.True:
            case JsonValueKind.False:
                return left.GetBoolean() == right.GetBoolean();
            case JsonValueKind.Null:
            case JsonValueKind.Undefined:
                return true;
            default:
                return left.GetRawText() == right.GetRawText();
        }
    }

    private static JsonElement FindProjectStructuralMember(JsonElement brief, string memberId)
    {
        var members = Child(Child(brief, "project"), "structural_members");
        if (members.ValueKind != JsonValueKind.Array) return default;
        foreach (var member in members.EnumerateArray())
            if (Text(member, "member_id") == memberId) return member;
        return default;
    }

    private static SlabPanelClassification ClassifySlabPanel(JsonElement panel)
    {
        var errors = new List<string>();
        string status = "classified";
        string behaviour = "unknown";
        string? mainDirection = null;
        double? ratio = null;
        string methodId = "";
        string slabRole = Text(panel, "slab_role");
        string levelId = Text(panel, "level_id");
        var moments = Array.Empty<string>();
        var bars = Array.Empty<(string Face, string Direction)>();
        var checks = Array.Empty<string>();

        if (string.IsNullOrWhiteSpace(Text(panel, "panel_id")))
            errors.Add("slab_panel.panel_id is required.");
        if (slabRole is not ("ground_bearing_slab" or "suspended_floor_slab" or "roof_slab"))
            errors.Add("slab_panel.slab_role must be ground_bearing_slab, suspended_floor_slab or roof_slab.");
        if (string.IsNullOrWhiteSpace(levelId))
            errors.Add("slab_panel.level_id must identify the source-backed native level.");

        var source = Child(panel, "source_evidence");
        if (!IsHash(Text(source, "drawing_sha256")))
            errors.Add("slab_panel.source_evidence.drawing_sha256 must be a source-file SHA-256.");
        foreach (var key in new[] { "sheet_id", "location" })
            if (string.IsNullOrWhiteSpace(Text(source, key)))
                errors.Add("slab_panel.source_evidence." + key + " is required.");

        if (slabRole == "ground_bearing_slab")
        {
            errors.Add("Ground-bearing slab design requires a dedicated ground/subgrade support method; do not apply suspended-panel edge rules.");
            return new(errors.Count == 1 ? "separate_method_required" : "blocked_missing_or_invalid_inputs",
                "ground_bearing", null, null, moments, bars, checks, errors.ToArray(), methodId, Hash(RawJson(panel)));
        }

        if (Text(panel, "panel_shape") != "regular_rectangular")
            errors.Add("Only a source-confirmed regular rectangular slab panel is covered by this classifier; refer irregular panels for engineer-led analysis.");

        bool hasX = Number(panel, "clear_span_x_mm", out double spanX) && spanX > 0;
        bool hasY = Number(panel, "clear_span_y_mm", out double spanY) && spanY > 0;
        if (!hasX || !hasY)
            errors.Add("Both measured, positive clear_span_x_mm and clear_span_y_mm are required.");

        var basis = Child(panel, "code_basis");
        if (Child(basis, "selected_for_project").ValueKind != JsonValueKind.True)
            errors.Add("The slab code basis must be explicitly selected for this project.");
        foreach (var key in new[] { "code_profile_id", "standard_title", "edition", "national_annex_or_local_adoption" })
            if (string.IsNullOrWhiteSpace(Text(basis, key)))
                errors.Add("slab_panel.code_basis." + key + " is required.");
        var method = Child(basis, "classification_method");
        methodId = Text(method, "method_id");
        foreach (var key in new[] { "method_id", "clause_reference", "source_reference" })
            if (string.IsNullOrWhiteSpace(Text(method, key)))
                errors.Add("slab_panel.code_basis.classification_method." + key + " is required.");
        if (!IsHash(Text(method, "source_sha256")))
            errors.Add("The slab classification method must bind to a source SHA-256.");
        if (Text(method, "review_status") != "engineer_reviewed")
            errors.Add("The slab classification method must have engineer_reviewed source status.");

        var edgeNames = new[] { "north", "east", "south", "west" };
        var edgeConditions = new Dictionary<string, string>(StringComparer.Ordinal);
        var edgeNodes = Child(panel, "support_edges");
        bool unresolvedEdge = false;
        if (edgeNodes.ValueKind != JsonValueKind.Object)
            errors.Add("slab_panel.support_edges must define all four panel edges.");
        else
        {
            foreach (var edgeName in edgeNames)
            {
                var edge = Child(edgeNodes, edgeName);
                var condition = Text(edge, "condition");
                if (condition is not ("free" or "simply_supported" or "continuous" or "fixed" or "unknown"))
                {
                    errors.Add("support_edges." + edgeName + ".condition must be free, simply_supported, continuous, fixed or unknown.");
                    continue;
                }
                edgeConditions[edgeName] = condition;
                if (string.IsNullOrWhiteSpace(Text(edge, "source_reference")))
                    errors.Add("support_edges." + edgeName + ".source_reference is required.");
                if (condition == "unknown")
                {
                    unresolvedEdge = true;
                    errors.Add("support_edges." + edgeName +
                        " is unknown; confirm the physical support condition from source evidence before slab behaviour classification.");
                    continue;
                }
                if (condition == "free")
                {
                    if (!string.IsNullOrWhiteSpace(Text(edge, "support_member_id")))
                        errors.Add("A free edge cannot name a supporting member.");
                }
                else
                {
                    if (string.IsNullOrWhiteSpace(Text(edge, "support_member_id")))
                        errors.Add("Every supported edge must identify its actual supporting member.");
                }
            }
        }

        var openings = Child(panel, "openings");
        if (openings.ValueKind != JsonValueKind.Array)
            errors.Add("slab_panel.openings must be an explicit array, including an empty array when no openings exist.");
        else if (openings.GetArrayLength() > 0)
        {
            status = "unsupported_topology";
            errors.Add("Slab panels with openings are blocked from this regular-panel classifier until opening trimming and local plate effects are represented.");
        }

        if (errors.Count > 0)
        {
            if (status != "unsupported_topology")
                status = unresolvedEdge ? "requires_clarification" : "blocked_missing_or_invalid_inputs";
            return new(status, behaviour, mainDirection, ratio, moments, bars, checks, errors.ToArray(), methodId, Hash(RawJson(panel)));
        }

        int supportedCount = edgeConditions.Count(pair => pair.Value != "free");
        if (supportedCount == 1 &&
            edgeConditions.Count(pair => pair.Value == "fixed") == 1 &&
            edgeConditions.Count(pair => pair.Value == "free") == 3)
        {
            var root = edgeConditions.Single(pair => pair.Value == "fixed").Key;
            var cantilever = Child(panel, "cantilever_data");
            if (!Number(cantilever, "projection_length_mm", out double projection) || projection <= 0 ||
                !Number(cantilever, "backspan_length_mm", out double backspan) || backspan <= 0 ||
                string.IsNullOrWhiteSpace(Text(cantilever, "source_reference")))
            {
                status = "requires_clarification";
                errors.Add("A cantilever requires source-confirmed positive projection and backspan lengths plus a source reference.");
            }
            else
            {
                behaviour = "cantilever";
                mainDirection = root is "north" or "south" ? "y" : "x";
                moments = new[] { "m_cantilever_root_negative" };
                bars = new[] { ("top", "main"), ("bottom", "distribution") };
                checks = new[] { "flexure_cantilever", "anchorage" };
            }
        }
        else if (supportedCount == 2 &&
                 ((edgeConditions["north"] != "free" && edgeConditions["south"] != "free" &&
                   edgeConditions["east"] == "free" && edgeConditions["west"] == "free") ||
                  (edgeConditions["east"] != "free" && edgeConditions["west"] != "free" &&
                   edgeConditions["north"] == "free" && edgeConditions["south"] == "free")))
        {
            bool northSouth = edgeConditions["north"] != "free";
            mainDirection = northSouth ? "y" : "x";
            bool continuous = edgeConditions.Values.Any(value => value is "continuous" or "fixed");
            behaviour = "one_way";
            moments = continuous
                ? new[] { "m_main_positive", "m_main_negative" }
                : new[] { "m_main_positive" };
            bars = continuous
                ? new[] { ("bottom", "main"), ("bottom", "distribution"), ("top", "main") }
                : new[] { ("bottom", "main"), ("bottom", "distribution") };
            checks = new[] { "flexure_main" };
        }
        else if (supportedCount == 4)
        {
            if (!Number(method, "two_way_span_ratio_limit", out double ratioLimit) || ratioLimit <= 1.0)
            {
                status = "blocked_missing_or_invalid_inputs";
                errors.Add("Four-edge-supported panels require a source-reviewed, code-specific two_way_span_ratio_limit; no universal ratio is assumed.");
            }
            else
            {
                ratio = Math.Max(spanX, spanY) / Math.Min(spanX, spanY);
                if (ratio <= ratioLimit)
                {
                    behaviour = "two_way";
                    moments = new[] { "mx_positive", "mx_negative", "my_positive", "my_negative" };
                    bars = new[] { ("bottom", "x"), ("bottom", "y"), ("top", "x"), ("top", "y") };
                    checks = new[] { "flexure_x", "flexure_y" };
                }
                else
                {
                    behaviour = "one_way";
                    mainDirection = spanX <= spanY ? "x" : "y";
                    bool continuous = edgeConditions.Values.Any(value => value is "continuous" or "fixed");
                    moments = continuous
                        ? new[] { "m_main_positive", "m_main_negative" }
                        : new[] { "m_main_positive" };
                    bars = continuous
                        ? new[] { ("bottom", "main"), ("bottom", "distribution"), ("top", "main") }
                        : new[] { ("bottom", "main"), ("bottom", "distribution") };
                    checks = new[] { "flexure_main" };
                }
            }
        }
        else
        {
            status = "unsupported_topology";
            errors.Add("This support arrangement is not covered by the v1 regular-panel rules (supported edges=" + supportedCount + "). Escalate for a method-specific plate analysis; do not guess one-way/two-way behaviour.");
        }

        if (errors.Count > 0 && status == "classified")
            status = "blocked_missing_or_invalid_inputs";
        if (behaviour == "unknown" && status == "classified")
            status = "unsupported_topology";

        return new(status, behaviour, mainDirection, ratio, moments, bars, checks, errors.ToArray(), methodId, Hash(RawJson(panel)));
    }

    private static void ValidateSlabColumnSupportDefinitions(JsonElement supports, List<string> errors, string prefix)
    {
        if (supports.ValueKind != JsonValueKind.Array || supports.GetArrayLength() < 2)
        {
            errors.Add(prefix + "column_supports must contain at least two source-confirmed support locations.");
            return;
        }
        var ids = new HashSet<string>(StringComparer.Ordinal);
        foreach (var support in supports.EnumerateArray())
        {
            string id = Text(support, "column_id");
            if (string.IsNullOrWhiteSpace(id) || !ids.Add(id))
                errors.Add(prefix + "column/support IDs must be unique and non-empty.");
            if (!Number(support, "x_mm", out _) || !Number(support, "y_mm", out _))
                errors.Add(prefix + id + ": measured finite x_mm and y_mm coordinates are required.");
            foreach (var key in new[] { "width_mm", "depth_mm" })
                if (!Number(support, key, out var size) || size <= 0)
                    errors.Add(prefix + id + ": " + key + " must be positive.");
            if (Text(support, "support_position") is not ("interior" or "edge" or "corner"))
                errors.Add(prefix + id + ": support_position must be interior, edge or corner.");
            if (string.IsNullOrWhiteSpace(Text(support, "source_reference")))
                errors.Add(prefix + id + ": source_reference is required.");
        }
    }

    private static void ValidateRibDefinition(JsonElement rib, double toppingThickness, List<string> errors, string prefix)
    {
        foreach (var key in new[] { "rib_width_mm", "rib_overall_depth_mm", "rib_spacing_mm" })
            if (!Number(rib, key, out var value) || value <= 0)
                errors.Add(prefix + key + " must be a finite positive measured dimension.");
        if (string.IsNullOrWhiteSpace(Text(rib, "source_reference")))
            errors.Add(prefix + "source_reference is required.");
        if (Number(rib, "rib_overall_depth_mm", out var depth) && toppingThickness > 0 && depth <= toppingThickness)
            errors.Add(prefix + "rib_overall_depth_mm must exceed topping_thickness_mm.");
        if (Number(rib, "rib_width_mm", out var width) &&
            Number(rib, "rib_spacing_mm", out var spacing) && spacing <= width)
            errors.Add(prefix + "rib_spacing_mm must exceed rib_width_mm to preserve a positive clear rib gap.");
    }

    private static void ValidateVoidFormerDefinitions(JsonElement voidFormers, List<string> errors, string prefix)
    {
        if (voidFormers.ValueKind != JsonValueKind.Array || voidFormers.GetArrayLength() == 0)
        {
            errors.Add(prefix + "void_formers must describe source-confirmed former geometry and extents.");
            return;
        }
        int index = 0;
        foreach (var former in voidFormers.EnumerateArray())
        {
            foreach (var key in new[] { "width_mm", "depth_mm", "length_mm" })
                if (!Number(former, key, out var value) || value <= 0)
                    errors.Add(prefix + "void_formers[" + index + "]." + key + " must be positive.");
            if (string.IsNullOrWhiteSpace(Text(former, "source_reference")))
                errors.Add(prefix + "void_formers[" + index + "].source_reference is required.");
            index++;
        }
    }

    private static void ValidateSolidSupportZones(JsonElement zones, List<string> errors, string prefix)
    {
        if (zones.ValueKind != JsonValueKind.Array || zones.GetArrayLength() == 0)
        {
            errors.Add(prefix + "solid_support_zones must explicitly locate solid zones around supports/edges.");
            return;
        }
        var ids = new HashSet<string>(StringComparer.Ordinal);
        foreach (var zone in zones.EnumerateArray())
        {
            string id = Text(zone, "zone_id");
            if (string.IsNullOrWhiteSpace(id) || !ids.Add(id))
                errors.Add(prefix + "solid support zone IDs must be unique and non-empty.");
            if (string.IsNullOrWhiteSpace(Text(zone, "source_reference")))
                errors.Add(prefix + id + ": solid support zone source_reference is required.");
        }
    }

    private static SlabPanelClassification ClassifySlabPanelDesignSystem(JsonElement panel)
    {
        string system = Text(panel, "slab_system_type");
        if (string.IsNullOrWhiteSpace(system) || system == "solid")
            return ClassifySlabPanel(panel);
        if (system is not ("flat" or "waffle" or "ribbed"))
        {
            return new("unsupported_topology", "unknown", null, null, Array.Empty<string>(),
                Array.Empty<(string, string)>(), Array.Empty<string>(),
                new[] { "slab_system_type must be solid, flat, waffle or ribbed." },
                "", Hash(RawJson(panel)));
        }

        var errors = new List<string>();
        string role = Text(panel, "slab_role");
        if (role is not ("suspended_floor_slab" or "roof_slab"))
            errors.Add("Flat/waffle/ribbed design routes require a suspended_floor_slab or roof_slab; ground-bearing needs a separate subgrade method.");
        if (Text(panel, "panel_shape") != "regular_rectangular")
            errors.Add(system + " slab v1 requires source-confirmed regular rectangular panel geometry.");
        if (!Number(panel, "clear_span_x_mm", out var spanX) || spanX <= 0 ||
            !Number(panel, "clear_span_y_mm", out var spanY) || spanY <= 0)
            errors.Add(system + " slab requires positive source-measured clear spans in both directions.");
        var openings = Child(panel, "openings");
        if (openings.ValueKind != JsonValueKind.Array || openings.GetArrayLength() != 0)
            errors.Add(system + " slab v1 requires an explicit empty openings array; opening effects are not yet validated.");

        var basis = Child(panel, "code_basis");
        if (Child(basis, "selected_for_project").ValueKind != JsonValueKind.True)
            errors.Add(system + " slab code basis must be explicitly selected for this project.");
        foreach (var key in new[] { "code_profile_id", "standard_title", "edition", "national_annex_or_local_adoption" })
            if (string.IsNullOrWhiteSpace(Text(basis, key)))
                errors.Add(system + " slab code_basis." + key + " is required.");
        var method = Child(basis, "classification_method");
        string methodId = Text(method, "method_id");
        foreach (var key in new[] { "method_id", "clause_reference", "source_reference" })
            if (string.IsNullOrWhiteSpace(Text(method, key)))
                errors.Add(system + " slab classification method " + key + " is required.");
        if (!IsHash(Text(method, "source_sha256")))
            errors.Add(system + " slab classification method requires a lowercase SHA-256 source hash.");
        if (Text(method, "review_status") != "engineer_reviewed")
            errors.Add(system + " slab classification method must be engineer_reviewed.");

        var definition = Child(panel, "system_definition");
        var moments = Array.Empty<string>();
        var bars = Array.Empty<(string Face, string Direction)>();
        var checks = Array.Empty<string>();
        string? mainDirection = null;

        if (system == "flat")
        {
            if (Text(definition, "analysis_method") is not ("direct_design_method" or "equivalent_frame_method" or "source_selected_plate_analysis"))
                errors.Add("Flat slab requires an explicit direct-design, equivalent-frame or source-selected plate analysis method.");
            ValidateSlabColumnSupportDefinitions(Child(definition, "column_supports"), errors, "flat_slab.system_definition.");
            var drops = Child(definition, "drop_panels");
            if (drops.ValueKind != JsonValueKind.Array)
                errors.Add("Flat slab must explicitly list drop_panels, including an empty array when none exist.");
            else foreach (var drop in drops.EnumerateArray())
            {
                foreach (var key in new[] { "width_mm", "depth_mm", "thickness_mm" })
                    if (!Number(drop, key, out var dimension) || dimension <= 0)
                        errors.Add("Flat-slab drop-panel " + key + " must be a positive measured dimension.");
                if (string.IsNullOrWhiteSpace(Text(drop, "source_reference")))
                    errors.Add("Flat-slab drop-panel source_reference is required.");
            }
            moments = new[]
            {
                "m_column_strip_x_positive", "m_column_strip_x_negative",
                "m_middle_strip_x_positive", "m_middle_strip_x_negative",
                "m_column_strip_y_positive", "m_column_strip_y_negative",
                "m_middle_strip_y_positive", "m_middle_strip_y_negative"
            };
            bars = new[] { ("top", "x"), ("bottom", "x"), ("top", "y"), ("bottom", "y") };
            checks = new[] { "column_strip_flexure", "middle_strip_flexure", "punching_shear", "one_way_shear", "deflection", "crack_control", "slab_column_integrity" };
        }
        else if (system == "waffle")
        {
            if (!Number(definition, "topping_thickness_mm", out var topping) || topping <= 0)
                errors.Add("Waffle slab topping_thickness_mm must be positive and source-confirmed.");
            else
            {
                ValidateRibDefinition(Child(definition, "rib_layout_x"), topping, errors, "waffle.rib_layout_x.");
                ValidateRibDefinition(Child(definition, "rib_layout_y"), topping, errors, "waffle.rib_layout_y.");
            }
            ValidateVoidFormerDefinitions(Child(definition, "void_formers"), errors, "waffle.");
            ValidateSolidSupportZones(Child(definition, "solid_support_zones"), errors, "waffle.");
            ValidateSlabColumnSupportDefinitions(Child(definition, "column_supports"), errors, "waffle.");
            moments = new[]
            {
                "m_rib_x_positive", "m_rib_x_negative", "m_rib_y_positive", "m_rib_y_negative",
                "m_topping_x", "m_topping_y"
            };
            bars = new[] { ("top", "x"), ("bottom", "x"), ("top", "y"), ("bottom", "y") };
            checks = new[] { "topping_flexure", "rib_flexure_x", "rib_flexure_y", "rib_shear_x", "rib_shear_y", "punching_shear", "deflection", "crack_control", "rib_topping_interface" };
        }
        else
        {
            string direction = Text(definition, "primary_rib_direction");
            if (direction is not ("x" or "y"))
                errors.Add("Ribbed slab primary_rib_direction must be x or y.");
            else
                mainDirection = direction;
            if (!Number(definition, "topping_thickness_mm", out var topping) || topping <= 0)
                errors.Add("Ribbed slab topping_thickness_mm must be positive and source-confirmed.");
            else
                ValidateRibDefinition(Child(definition, direction == "y" ? "rib_layout_y" : "rib_layout_x"),
                    topping, errors, "ribbed.primary_rib_layout.");
            ValidateVoidFormerDefinitions(Child(definition, "void_formers"), errors, "ribbed.");
            ValidateSolidSupportZones(Child(definition, "solid_support_zones"), errors, "ribbed.");
            moments = new[] { "m_rib_main_positive", "m_rib_main_negative", "m_topping_distribution" };
            string distributionDirection = direction == "x" ? "y" : "x";
            bars = new[] { ("bottom", direction), ("top", direction), ("bottom", distributionDirection), ("top", distributionDirection) };
            checks = new[] { "rib_flexure", "rib_shear", "topping_flexure", "deflection", "crack_control", "support_zone_detailing" };
        }

        string status = errors.Count == 0 ? "classified" : "blocked_missing_or_invalid_inputs";
        return new(status, system + "_slab", mainDirection,
            Number(panel, "clear_span_x_mm", out var sx) && Number(panel, "clear_span_y_mm", out var sy) && Math.Min(sx, sy) > 0
                ? Math.Max(sx, sy) / Math.Min(sx, sy) : null,
            moments, bars, checks, errors.ToArray(), methodId, Hash(RawJson(panel)));
    }

    /// <summary>
    /// Separates source-reviewed global bracing state from code-bound short/slender
    /// classification. No structural stability state is inferred from an architectural
    /// drawing. Slenderness is computed only with a verified exact-edition method pack.
    /// </summary>
    public static object ClassifyColumnStability(string json)
    {
        using var doc = JsonDocument.Parse(json);
        var root = doc.RootElement;
        var errors = new List<string>();
        if (Text(root, "schema_version") != "nextai.column-stability-assessment.v1")
            errors.Add("schema_version must be nextai.column-stability-assessment.v1.");

        string memberId = Text(root, "member_id");
        string nativeElementId = Text(root, "native_element_id");
        string levelId = Text(root, "level_id");
        foreach (var pair in new[] { ("member_id", memberId), ("native_element_id", nativeElementId), ("level_id", levelId) })
            if (string.IsNullOrWhiteSpace(pair.Item2)) errors.Add(pair.Item1 + " is required.");

        var source = Child(root, "source_evidence");
        if (!IsHash(Text(source, "drawing_sha256")))
            errors.Add("source_evidence.drawing_sha256 must be a lowercase SHA-256.");
        if (Text(source, "native_element_id") != nativeElementId)
            errors.Add("source_evidence.native_element_id must match the requested native column.");
        foreach (var key in new[] { "sheet_id", "location" })
            if (string.IsNullOrWhiteSpace(Text(source, key)))
                errors.Add("source_evidence." + key + " is required.");

        var basis = Child(root, "project_code_basis");
        errors.AddRange(EngineeringPlaybookCatalog.ValidateStructuralCodeBasis(basis));
        if (Child(basis, "profile_selected_by_user").ValueKind != JsonValueKind.True)
            errors.Add("The exact project code edition must be selected by the user/authority.");
        string profileId = Text(basis, "concrete_code_profile");
        string edition = Text(basis, "edition");
        string annexId = Text(basis, "national_annex_id");
        string annexEdition = Text(basis, "national_annex_edition");

        var section = Child(root, "section");
        if (Text(section, "shape") != "rectangular")
            errors.Add("Column stability v1 requires source-confirmed rectangular section geometry.");
        bool hasWidth = Number(section, "width_mm", out double width) && width > 0;
        bool hasDepth = Number(section, "depth_mm", out double depth) && depth > 0;
        if (!hasWidth || !hasDepth)
            errors.Add("Positive source-measured section.width_mm and section.depth_mm are required.");
        var axes = Child(root, "axis_convention");
        if (Text(axes, "coordinate_system") != "member_local_principal_axes" ||
            string.IsNullOrWhiteSpace(Text(axes, "x_axis_definition")) ||
            string.IsNullOrWhiteSpace(Text(axes, "y_axis_definition")))
            errors.Add("axis_convention must explicitly define the column's local principal X and Y axes.");

        var lengths = Child(root, "unbraced_lengths_mm");
        bool hasLengthX = Number(lengths, "x", out double unbracedX) && unbracedX > 0;
        bool hasLengthY = Number(lengths, "y", out double unbracedY) && unbracedY > 0;
        if (!hasLengthX || !hasLengthY)
            errors.Add("Positive source-backed unbraced_lengths_mm.x and .y are required.");

        var restraints = Child(root, "end_restraints");
        foreach (var axis in new[] { "x", "y" })
        {
            var end = Child(restraints, axis);
            if (string.IsNullOrWhiteSpace(Text(end, "top")) ||
                string.IsNullOrWhiteSpace(Text(end, "bottom")) ||
                string.IsNullOrWhiteSpace(Text(end, "restraint_class_id")))
                errors.Add("end_restraints." + axis + " requires top, bottom and method-mappable restraint_class_id.");
        }

        var frame = Child(root, "global_frame_stability");
        string globalReview = Text(frame, "review_status");
        if (globalReview != "engineer_reviewed")
            errors.Add("braced/unbraced classification requires an engineer-reviewed global frame stability analysis.");
        foreach (var key in new[] { "analysis_run_id", "solver_or_calculation_engine", "version", "result_reference", "reviewer_reference" })
            if (string.IsNullOrWhiteSpace(Text(frame, key)))
                errors.Add("global_frame_stability." + key + " is required.");
        foreach (var key in new[] { "result_sha256", "source_sha256", "review_artifact_sha256" })
            if (!IsHash(Text(frame, key)))
                errors.Add("global_frame_stability." + key + " must be a lowercase SHA-256.");
        var frameX = Child(frame, "axis_x");
        var frameY = Child(frame, "axis_y");
        string braceX = Text(frameX, "classification");
        string braceY = Text(frameY, "classification");
        if (braceX is not ("braced" or "unbraced") || braceY is not ("braced" or "unbraced"))
            errors.Add("global_frame_stability must provide separate braced/unbraced classifications for both principal axes.");
        foreach (var axis in new[] { ("x", frameX), ("y", frameY) })
        {
            if (string.IsNullOrWhiteSpace(Text(axis.Item2, "source_reference")) ||
                !IsHash(Text(axis.Item2, "source_sha256")))
                errors.Add("global_frame_stability.axis_" + axis.Item1 + " requires source_reference and source_sha256.");
        }

        if (errors.Count > 0)
            return new
            {
                schema_version = "nextai.column-stability-assessment-result.v1",
                status = "requires_clarification",
                member_id = memberId,
                native_element_id = nativeElementId,
                errors,
                short_slender_classification_permitted = false,
                code_verified_calculation_permitted = false,
                native_mutation_permitted = false
            };

        object libraryResponse = EngineeringPlaybookCatalog.GetStructuralCalculationMethodLibrary(
            profileId, edition, annexId, annexEdition, "column");
        using JsonDocument library = JsonDocument.Parse(JsonSerializer.Serialize(libraryResponse));
        var libraryRoot = library.RootElement;
        var packs = Child(libraryRoot, "method_packs");
        int packCount = packs.ValueKind == JsonValueKind.Array ? packs.GetArrayLength() : 0;
        if (Text(libraryRoot, "status") != "verified_methods_available" || packCount == 0)
        {
            return new
            {
                schema_version = "nextai.column-stability-assessment-result.v1",
                status = "requires_verified_method_pack",
                member_id = memberId,
                native_element_id = nativeElementId,
                level_id = levelId,
                frame_stability_classification = new { x = braceX, y = braceY },
                axis_assessments = new[]
                {
                    new { axis = "x", status = "not_calculated_no_verified_method_pack" },
                    new { axis = "y", status = "not_calculated_no_verified_method_pack" }
                },
                method_library_status = Text(libraryRoot, "status"),
                verified_method_pack_count = packCount,
                code_verified_calculation_permitted = false,
                short_slender_classification_permitted = false,
                independent_engineer_review_required = true,
                native_mutation_permitted = false,
                message = "Bracing state is reported only from the reviewed global frame analysis. Short/slender classification is blocked until a verified column method pack for the exact project code edition is admitted."
            };
        }

        string requestedPackId = Text(root, "method_pack_id");
        var matchingPacks = packs.EnumerateArray()
            .Where(pack => string.IsNullOrWhiteSpace(requestedPackId) || Text(pack, "method_pack_id") == requestedPackId)
            .ToArray();
        if (matchingPacks.Length != 1)
        {
            return new
            {
                schema_version = "nextai.column-stability-assessment-result.v1",
                status = "requires_method_pack_selection",
                member_id = memberId,
                native_element_id = nativeElementId,
                frame_stability_classification = new { x = braceX, y = braceY },
                available_method_pack_ids = packs.EnumerateArray().Select(pack => Text(pack, "method_pack_id")).ToArray(),
                errors = new[] { "Select exactly one verified column method pack for the project code edition." },
                short_slender_classification_permitted = false,
                native_mutation_permitted = false
            };
        }

        var selectedPack = matchingPacks[0];
        var stabilityRules = Child(selectedPack, "column_stability_rules");
        var factorRows = Child(stabilityRules, "effective_length_factor_table");
        var limitRows = Child(stabilityRules, "short_column_slenderness_limits");
        if (factorRows.ValueKind != JsonValueKind.Array || limitRows.ValueKind != JsonValueKind.Array)
        {
            return new
            {
                schema_version = "nextai.column-stability-assessment-result.v1",
                status = "verified_pack_missing_column_stability_rules",
                member_id = memberId,
                native_element_id = nativeElementId,
                method_pack_id = Text(selectedPack, "method_pack_id"),
                short_slender_classification_permitted = false,
                native_mutation_permitted = false
            };
        }

        var methodRefs = new HashSet<string>(
            Child(selectedPack, "method_references").EnumerateArray()
                .Select(reference => Text(reference, "method_reference_id")),
            StringComparer.Ordinal);
        var axisResults = new List<object>();
        foreach (var axis in new[] { "x", "y" })
        {
            string bracing = axis == "x" ? braceX : braceY;
            string restraintClass = Text(Child(restraints, axis), "restraint_class_id");
            var factorMatches = factorRows.EnumerateArray().Where(row =>
                Text(row, "axis") == axis &&
                Text(row, "bracing_class") == bracing &&
                Text(row, "restraint_class_id") == restraintClass).ToArray();
            var limitMatches = limitRows.EnumerateArray().Where(row => Text(row, "axis") == axis).ToArray();
            if (factorMatches.Length != 1 || limitMatches.Length != 1)
            {
                errors.Add("The verified column method pack has no unique effective-length factor/short-column limit for axis " + axis + ", bracing " + bracing + " and restraint " + restraintClass + ".");
                continue;
            }
            var factorRow = factorMatches[0];
            var limitRow = limitMatches[0];
            string factorRef = Text(factorRow, "method_reference_id");
            string limitRef = Text(limitRow, "method_reference_id");
            if (!methodRefs.Contains(factorRef) || !methodRefs.Contains(limitRef))
            {
                errors.Add("Column stability factors and limits must resolve to exact admitted method references for axis " + axis + ".");
                continue;
            }
            if (!Number(factorRow, "effective_length_factor", out double factor) || factor <= 0 ||
                !Number(limitRow, "maximum_slenderness", out double maxSlenderness) || maxSlenderness <= 0)
            {
                errors.Add("Column stability factor/limit must be finite and positive for axis " + axis + ".");
                continue;
            }
            double unbracedLength = axis == "x" ? unbracedX : unbracedY;
            double radius = (axis == "x" ? depth : width) / Math.Sqrt(12.0);
            double effectiveLength = factor * unbracedLength;
            double slenderness = effectiveLength / radius;
            axisResults.Add(new
            {
                axis,
                bracing_class = bracing,
                restraint_class_id = restraintClass,
                unbraced_length_mm = unbracedLength,
                effective_length_factor = factor,
                effective_length_mm = effectiveLength,
                radius_of_gyration_mm = radius,
                slenderness_ratio = slenderness,
                short_column_slenderness_limit = maxSlenderness,
                short_or_slender = slenderness <= maxSlenderness ? "short" : "slender",
                effective_length_method_reference_id = factorRef,
                slenderness_limit_method_reference_id = limitRef
            });
        }
        if (errors.Count > 0 || axisResults.Count != 2)
            return new
            {
                schema_version = "nextai.column-stability-assessment-result.v1",
                status = "requires_clarification",
                member_id = memberId,
                native_element_id = nativeElementId,
                frame_stability_classification = new { x = braceX, y = braceY },
                errors = errors.Count > 0 ? errors.ToArray() : new[] { "Both principal axes must be classified." },
                short_slender_classification_permitted = false,
                native_mutation_permitted = false
            };

        return new
        {
            schema_version = "nextai.column-stability-assessment-result.v1",
            status = "classified",
            member_id = memberId,
            native_element_id = nativeElementId,
            level_id = levelId,
            code_profile_id = profileId,
            code_edition = edition,
            national_annex_id = annexId,
            method_pack_id = Text(selectedPack, "method_pack_id"),
            method_pack_sha256 = Hash(RawJson(selectedPack)),
            frame_stability_classification = new { x = braceX, y = braceY },
            axis_assessments = axisResults,
            numerical_resistance_or_reinforcement_generated = false,
            independent_engineer_review_required = true,
            native_mutation_permitted = false
        };
    }

    /// <summary>
    /// Classifies concurrent axial-force and biaxial-moment actions at each actual
    /// analysis section/station. It does not infer actions from pixels and performs
    /// no resistance, slenderness or reinforcement calculation.
    /// </summary>
    public static object ClassifyColumnActionState(string json)
    {
        using var doc = JsonDocument.Parse(json);
        var root = doc.RootElement;
        var errors = new List<string>();

        if (Text(root, "schema_version") != "nextai.column-action-envelope.v1")
            errors.Add("schema_version must be nextai.column-action-envelope.v1.");
        string memberId = Text(root, "member_id");
        string nativeElementId = Text(root, "native_element_id");
        if (string.IsNullOrWhiteSpace(memberId)) errors.Add("member_id is required.");
        if (string.IsNullOrWhiteSpace(nativeElementId)) errors.Add("native_element_id is required.");

        var codeBasis = Child(root, "project_code_basis");
        errors.AddRange(EngineeringPlaybookCatalog.ValidateStructuralCodeBasis(codeBasis));
        if (Child(codeBasis, "profile_selected_by_user").ValueKind != JsonValueKind.True)
            errors.Add("The project structural code basis must be explicitly selected by the user/authority.");

        var source = Child(root, "source_evidence");
        if (!IsHash(Text(source, "drawing_sha256")))
            errors.Add("source_evidence.drawing_sha256 must be a lowercase SHA-256.");
        if (string.IsNullOrWhiteSpace(Text(source, "sheet_id")) ||
            string.IsNullOrWhiteSpace(Text(source, "location")))
            errors.Add("source_evidence.sheet_id and location are required.");
        if (Text(source, "native_element_id") != nativeElementId)
            errors.Add("source_evidence.native_element_id must match the requested native column element.");

        var analysis = Child(root, "analysis");
        foreach (var key in new[] { "analysis_run_id", "solver_or_calculation_engine", "version", "result_reference" })
            if (string.IsNullOrWhiteSpace(Text(analysis, key)))
                errors.Add("analysis." + key + " is required.");
        if (!IsHash(Text(analysis, "result_sha256")))
            errors.Add("analysis.result_sha256 must bind the numerical analysis result bytes.");

        var axes = Child(root, "axis_convention");
        if (Text(axes, "coordinate_system") != "member_local_principal_axes")
            errors.Add("axis_convention.coordinate_system must be member_local_principal_axes.");
        foreach (var key in new[] { "x_axis_definition", "y_axis_definition", "positive_moment_convention", "axial_force_sign_convention" })
            if (string.IsNullOrWhiteSpace(Text(axes, key)))
                errors.Add("axis_convention." + key + " is required.");

        var tolerances = Child(root, "classification_tolerances");
        bool hasNTol = Number(tolerances, "n_ed_kN", out double nTolerance) && nTolerance >= 0;
        bool hasMxTol = Number(tolerances, "mx_ed_kNm", out double mxTolerance) && mxTolerance >= 0;
        bool hasMyTol = Number(tolerances, "my_ed_kNm", out double myTolerance) && myTolerance >= 0;
        if (!hasNTol || !hasMxTol || !hasMyTol)
            errors.Add("Classification tolerances for NEd, MxEd and MyEd must be finite and non-negative.");
        foreach (var key in new[] { "basis", "source_reference" })
            if (string.IsNullOrWhiteSpace(Text(tolerances, key)))
                errors.Add("classification_tolerances." + key + " is required.");
        if (!IsHash(Text(tolerances, "source_sha256")))
            errors.Add("classification_tolerances.source_sha256 must be a lowercase SHA-256.");

        string selectedProfile = Text(codeBasis, "concrete_code_profile");
        string selectedTitle = Text(codeBasis, "standard_title");
        string selectedEdition = Text(codeBasis, "edition");
        string selectedAnnex = Text(codeBasis, "national_annex_id");
        string selectedAnnexEdition = Text(codeBasis, "national_annex_edition");

        var comboSources = Child(root, "load_combination_sources");
        var knownCombinations = new HashSet<string>(StringComparer.Ordinal);
        if (comboSources.ValueKind != JsonValueKind.Array || comboSources.GetArrayLength() == 0)
            errors.Add("load_combination_sources must contain the explicit source-bound combinations represented by the analysis records.");
        else
        {
            foreach (var combo in comboSources.EnumerateArray())
            {
                string comboId = Text(combo, "combination_id");
                if (string.IsNullOrWhiteSpace(comboId) || !knownCombinations.Add(comboId))
                    errors.Add("load-combination source IDs must be unique and non-empty.");
                foreach (var key in new[] { "concrete_code_profile", "standard_title", "edition", "source_reference" })
                    if (string.IsNullOrWhiteSpace(Text(combo, key)))
                        errors.Add("load_combination_sources." + key + " is required.");
                if (Text(combo, "concrete_code_profile") != selectedProfile ||
                    Text(combo, "standard_title") != selectedTitle ||
                    Text(combo, "edition") != selectedEdition ||
                    Text(combo, "national_annex_id") != selectedAnnex ||
                    Text(combo, "national_annex_edition") != selectedAnnexEdition)
                    errors.Add("Load combination " + comboId + " is not from the exact selected project code edition and National Annex.");
                if (!IsHash(Text(combo, "source_sha256")))
                    errors.Add("Load combination " + comboId + " needs a source SHA-256.");
            }
        }

        var records = Child(root, "action_records");
        var outputRecords = new List<ColumnActionClassificationRow>();
        var recordKeys = new HashSet<string>(StringComparer.Ordinal);
        bool anyX = false;
        bool anyY = false;
        int simultaneousBiaxialCount = 0;
        int axialOnlyCount = 0;
        int axialUniaxialXCount = 0;
        int axialUniaxialYCount = 0;
        int inactiveRecordCount = 0;
        bool anyAxial = false;
        if (records.ValueKind != JsonValueKind.Array || records.GetArrayLength() == 0)
            errors.Add("action_records must contain numerical NEd/MxEd/MyEd rows from structural analysis; image-only interpretation is not accepted.");
        else
        {
            foreach (var action in records.EnumerateArray())
            {
                string combinationId = Text(action, "combination_id");
                string sectionId = Text(action, "section_id");
                string stationId = Text(action, "station_id");
                string key = combinationId + "|" + sectionId + "|" + stationId;
                if (string.IsNullOrWhiteSpace(combinationId) || !knownCombinations.Contains(combinationId))
                    errors.Add("Every action record must reference a declared source-bound load combination.");
                if (string.IsNullOrWhiteSpace(sectionId) || string.IsNullOrWhiteSpace(stationId) || !recordKeys.Add(key))
                    errors.Add("Each action record needs a unique combination/section/station identity.");
                if (!Number(action, "position_mm", out double position) || position < 0)
                    errors.Add("action_records.position_mm must be finite and non-negative.");
                bool hasN = Number(action, "n_ed_kN", out double n);
                bool hasMx = Number(action, "mx_ed_kNm", out double mx);
                bool hasMy = Number(action, "my_ed_kNm", out double my);
                if (!hasN || !hasMx || !hasMy)
                {
                    errors.Add("Each action record must provide finite NEd, MxEd and MyEd values, including explicit zeroes.");
                    continue;
                }
                if (!hasNTol || !hasMxTol || !hasMyTol) continue;

                bool axialActive = Math.Abs(n) > nTolerance;
                bool mxActive = Math.Abs(mx) > mxTolerance;
                bool myActive = Math.Abs(my) > myTolerance;
                anyAxial |= axialActive;
                anyX |= mxActive;
                anyY |= myActive;
                string classification;
                if (!axialActive && !mxActive && !myActive)
                {
                    classification = "no_design_action";
                    inactiveRecordCount++;
                }
                else if (mxActive && myActive)
                {
                    classification = axialActive ? "axial_biaxial" : "biaxial_bending_without_axial";
                    simultaneousBiaxialCount++;
                }
                else if (mxActive)
                {
                    classification = axialActive ? "axial_uniaxial_x" : "uniaxial_x_bending_without_axial";
                    if (axialActive) axialUniaxialXCount++;
                }
                else if (myActive)
                {
                    classification = axialActive ? "axial_uniaxial_y" : "uniaxial_y_bending_without_axial";
                    if (axialActive) axialUniaxialYCount++;
                }
                else
                {
                    classification = "axial_only";
                    axialOnlyCount++;
                }
                outputRecords.Add(new(
                    combinationId, sectionId, stationId, position, n, mx, my,
                    classification, axialActive, mxActive, myActive));
            }
        }

        string overall;
        if (simultaneousBiaxialCount > 0)
            overall = "biaxial";
        else if (anyX && anyY)
            overall = "separate_uniaxial_axes_across_combinations_or_stations";
        else if (anyX)
            overall = "uniaxial_x";
        else if (anyY)
            overall = "uniaxial_y";
        else if (anyAxial)
            overall = "axial_only";
        else
            overall = "blocked_zero_action_envelope";

        if (overall == "blocked_zero_action_envelope")
            errors.Add("No non-zero design action remains after applying the source-backed classification tolerances.");

        bool biaxial = overall == "biaxial";
        string status = errors.Count == 0 ? "classified" : "blocked_missing_or_invalid_inputs";
        object? methodLibrary = null;
        if (status == "classified" && !string.IsNullOrWhiteSpace(selectedProfile) && !string.IsNullOrWhiteSpace(selectedEdition))
        {
            methodLibrary = EngineeringPlaybookCatalog.GetStructuralCalculationMethodLibrary(
                selectedProfile, selectedEdition, selectedAnnex, selectedAnnexEdition, "column");
        }

        return new
        {
            schema_version = "nextai.column-action-classification.v1",
            status,
            member_id = memberId,
            native_element_id = nativeElementId,
            action_classification = overall,
            concurrent_biaxial_action_present = biaxial,
            biaxial_interaction_required = biaxial,
            simultaneous_biaxial_record_count = simultaneousBiaxialCount,
            axial_only_record_count = axialOnlyCount,
            axial_uniaxial_x_record_count = axialUniaxialXCount,
            axial_uniaxial_y_record_count = axialUniaxialYCount,
            inactive_record_count = inactiveRecordCount,
            has_axial_force_anywhere = anyAxial,
            has_moment_about_x_anywhere = anyX,
            has_moment_about_y_anywhere = anyY,
            records = outputRecords,
            physical_column_design_count = 1,
            reinforcement_cage_rule = biaxial
                ? "One physical column and one reinforcement cage are checked for the concurrent NEd/MxEd/MyEd action state using the selected code's biaxial interaction method. Do not design two separate columns or add two independent steel quantities."
                : overall == "separate_uniaxial_axes_across_combinations_or_stations"
                    ? "Retain each combination/section/station as a separate action state. The presence of X and Y moments at different states does not by itself prove simultaneous biaxial loading."
                    : "Retain the source-bound combination/section/station action state and use the selected code method; this classifier does not size reinforcement.",
            short_or_slender_status = "not_evaluated_requires_selected_code_method_and_member_stability_inputs",
            braced_or_unbraced_status = "not_evaluated_requires_global_frame_stability_analysis",
            numerical_design_values_generated = false,
            reinforcement_sizing_permitted = false,
            code_verified_calculation_permitted = false,
            selected_column_method_library = methodLibrary,
            errors,
            independent_engineer_review_required = true,
            native_mutation_permitted = false
        };
    }

    /// <summary>Classifies source-bound beam actions; it does not design resistance or reinforcement.</summary>
    public static object ClassifyBeamActionEnvelope(string json)
    {
        using var doc = JsonDocument.Parse(json);
        var root = doc.RootElement;
        var errors = new List<string>();
        if (Text(root, "schema_version") != "nextai.beam-action-envelope.v1")
            errors.Add("schema_version must be nextai.beam-action-envelope.v1.");
        string memberId = Text(root, "member_id");
        string nativeElementId = Text(root, "native_element_id");
        if (string.IsNullOrWhiteSpace(memberId)) errors.Add("member_id is required.");
        if (string.IsNullOrWhiteSpace(nativeElementId)) errors.Add("native_element_id is required.");

        var codeBasis = Child(root, "project_code_basis");
        errors.AddRange(EngineeringPlaybookCatalog.ValidateStructuralCodeBasis(codeBasis));
        if (Child(codeBasis, "profile_selected_by_user").ValueKind != JsonValueKind.True)
            errors.Add("The project structural code basis must be explicitly selected by the user/authority.");

        var source = Child(root, "source_evidence");
        if (!IsHash(Text(source, "drawing_sha256"))) errors.Add("source_evidence.drawing_sha256 must be a lowercase SHA-256.");
        if (string.IsNullOrWhiteSpace(Text(source, "sheet_id")) || string.IsNullOrWhiteSpace(Text(source, "location")))
            errors.Add("source_evidence.sheet_id and location are required.");
        if (Text(source, "native_element_id") != nativeElementId)
            errors.Add("source_evidence.native_element_id must match the requested native beam element.");

        var analysis = Child(root, "analysis");
        foreach (var key in new[] { "analysis_run_id", "solver_or_calculation_engine", "version", "result_reference" })
            if (string.IsNullOrWhiteSpace(Text(analysis, key))) errors.Add("analysis." + key + " is required.");
        if (!IsHash(Text(analysis, "result_sha256"))) errors.Add("analysis.result_sha256 must bind the numerical analysis result bytes.");

        var conventions = Child(root, "action_conventions");
        if (Text(conventions, "moment_sign_convention") != "positive_sagging_negative_hogging")
            errors.Add("action_conventions.moment_sign_convention must be positive_sagging_negative_hogging.");
        foreach (var key in new[] { "shear_sign_convention", "torsion_sign_convention", "deflection_sign_convention" })
            if (string.IsNullOrWhiteSpace(Text(conventions, key))) errors.Add("action_conventions." + key + " is required.");

        var tolerances = Child(root, "classification_tolerances");
        bool hasMTol = Number(tolerances, "m_ed_kNm", out double mTolerance) && mTolerance >= 0;
        bool hasVTol = Number(tolerances, "v_ed_kN", out double vTolerance) && vTolerance >= 0;
        bool hasTTol = Number(tolerances, "t_ed_kNm", out double tTolerance) && tTolerance >= 0;
        bool hasNTol = Number(tolerances, "n_ed_kN", out double nTolerance) && nTolerance >= 0;
        bool hasDTol = Number(tolerances, "deflection_mm", out double dTolerance) && dTolerance >= 0;
        if (!hasMTol || !hasVTol || !hasTTol || !hasNTol || !hasDTol)
            errors.Add("Classification tolerances for MEd, VEd, TEd, NEd and deflection must be finite and non-negative.");
        foreach (var key in new[] { "basis", "source_reference" })
            if (string.IsNullOrWhiteSpace(Text(tolerances, key))) errors.Add("classification_tolerances." + key + " is required.");
        if (!IsHash(Text(tolerances, "source_sha256"))) errors.Add("classification_tolerances.source_sha256 must be a lowercase SHA-256.");

        var config = Child(root, "beam_configuration");
        string supportClass = Text(config, "support_classification");
        string[] supportClasses = { "simply_supported", "continuous", "frame_continuous", "cantilever" };
        if (!supportClasses.Contains(supportClass, StringComparer.Ordinal))
            errors.Add("beam_configuration.support_classification is not a supported explicit classification.");
        var spans = Child(config, "spans");
        int spanCount = spans.ValueKind == JsonValueKind.Array ? spans.GetArrayLength() : 0;
        if (spanCount == 0) errors.Add("beam_configuration.spans must contain source-confirmed span geometry.");
        if (!Number(config, "span_count", out double declaredCount) || declaredCount != spanCount)
            errors.Add("beam_configuration.span_count must equal the number of source-confirmed spans.");
        var spanMap = new Dictionary<string, (double Length, string Start, string End, bool Cantilever, string RootAt)>(StringComparer.Ordinal);
        if (spans.ValueKind == JsonValueKind.Array)
        {
            foreach (var span in spans.EnumerateArray())
            {
                string id = Text(span, "span_id"), start = Text(span, "start_support_id"), end = Text(span, "end_support_id");
                bool cantilever = Child(span, "is_cantilever").ValueKind == JsonValueKind.True;
                string rootAt = Text(span, "cantilever_root_at");
                if (string.IsNullOrWhiteSpace(id) || string.IsNullOrWhiteSpace(start) || string.IsNullOrWhiteSpace(end) || spanMap.ContainsKey(id))
                    errors.Add("Every beam span needs unique IDs and source-confirmed start/end support IDs.");
                if (!Number(span, "clear_span_mm", out double length) || length <= 0)
                    errors.Add("Beam span clear_span_mm must be finite and greater than zero.");
                else if (!spanMap.ContainsKey(id))
                    spanMap[id] = (length, start, end, cantilever, rootAt);
                if (cantilever && rootAt != "start" && rootAt != "end")
                    errors.Add("Cantilever span must identify whether its root support is at start or end.");
                if (!cantilever && !string.IsNullOrWhiteSpace(rootAt))
                    errors.Add("A non-cantilever span must not declare cantilever_root_at.");
            }
        }
        if (supportClass == "simply_supported" && spanCount != 1)
            errors.Add("A simply-supported beam route must identify exactly one span.");
        if ((supportClass == "continuous" || supportClass == "frame_continuous") && spanCount < 2)
            errors.Add("A continuous/frame-continuous beam must contain at least two source-connected spans.");
        if (supportClass == "cantilever" && (spanCount != 1 || !spanMap.Values.Any(x => x.Cantilever)))
            errors.Add("A cantilever beam must identify one span and its cantilever root support.");
        if (supportClass == "continuous" || supportClass == "frame_continuous")
        {
            var ordered = spans.ValueKind == JsonValueKind.Array ? spans.EnumerateArray().ToArray() : Array.Empty<JsonElement>();
            for (int i = 0; i + 1 < ordered.Length; i++)
                if (Text(ordered[i], "end_support_id") != Text(ordered[i + 1], "start_support_id"))
                    errors.Add("Continuous beam spans must share the same physical intermediate support ID.");
            var continuity = Child(config, "continuity_evidence");
            if (string.IsNullOrWhiteSpace(Text(continuity, "source_reference")) ||
                !IsHash(Text(continuity, "source_sha256")) ||
                string.IsNullOrWhiteSpace(Text(continuity, "analysis_treatment")))
                errors.Add("Continuous/frame-continuous beam requires source-bound continuity evidence and analysis treatment.");
        }

        var torsionAssessment = Child(root, "torsion_assessment");
        var requiredValue = Child(torsionAssessment, "required");
        bool torsionRequired = requiredValue.ValueKind == JsonValueKind.True;
        if (requiredValue.ValueKind is not (JsonValueKind.True or JsonValueKind.False))
            errors.Add("torsion_assessment.required must be an explicit boolean.");
        if (string.IsNullOrWhiteSpace(Text(torsionAssessment, "basis")) ||
            string.IsNullOrWhiteSpace(Text(torsionAssessment, "source_reference")) ||
            !IsHash(Text(torsionAssessment, "source_sha256")))
            errors.Add("Torsion required/not-required decision needs source-backed load-path evidence and SHA-256.");

        string profile = Text(codeBasis, "concrete_code_profile");
        string title = Text(codeBasis, "standard_title");
        string edition = Text(codeBasis, "edition");
        string annex = Text(codeBasis, "national_annex_id");
        string annexEdition = Text(codeBasis, "national_annex_edition");
        var combinations = Child(root, "load_combination_sources");
        var knownCombos = new HashSet<string>(StringComparer.Ordinal);
        if (combinations.ValueKind != JsonValueKind.Array || combinations.GetArrayLength() == 0)
            errors.Add("load_combination_sources must contain the explicit source-bound combinations represented by analysis records.");
        else
        {
            foreach (var combo in combinations.EnumerateArray())
            {
                string id = Text(combo, "combination_id");
                if (string.IsNullOrWhiteSpace(id) || !knownCombos.Add(id))
                    errors.Add("Beam load-combination source IDs must be unique and non-empty.");
                foreach (var key in new[] { "concrete_code_profile", "standard_title", "edition", "source_reference" })
                    if (string.IsNullOrWhiteSpace(Text(combo, key))) errors.Add("load_combination_sources." + key + " is required.");
                if (Text(combo, "concrete_code_profile") != profile || Text(combo, "standard_title") != title ||
                    Text(combo, "edition") != edition || Text(combo, "national_annex_id") != annex ||
                    Text(combo, "national_annex_edition") != annexEdition)
                    errors.Add("A beam load combination is not from the exact selected project code edition and National Annex.");
                if (!IsHash(Text(combo, "source_sha256"))) errors.Add("Beam load combination source requires a SHA-256.");
            }
        }

        var records = Child(root, "action_records");
        var output = new List<BeamActionClassificationRow>();
        var recordKeys = new HashSet<string>(StringComparer.Ordinal);
        int sagging = 0, hogging = 0, shearCount = 0, torsionCount = 0, deflectionCount = 0;
        bool anyM = false, anyV = false, anyT = false, anyN = false, anyD = false;
        if (records.ValueKind != JsonValueKind.Array || records.GetArrayLength() == 0)
            errors.Add("action_records must contain source-bound numerical beam analysis results; image-only inference is not accepted.");
        else
        {
            foreach (var action in records.EnumerateArray())
            {
                string combo = Text(action, "combination_id"), spanId = Text(action, "span_id");
                string section = Text(action, "section_id"), station = Text(action, "station_id"), role = Text(action, "station_role");
                string key = combo + "|" + spanId + "|" + section + "|" + station;
                if (!knownCombos.Contains(combo)) errors.Add("Every beam action row must reference a declared load combination.");
                if (string.IsNullOrWhiteSpace(section) || string.IsNullOrWhiteSpace(station) || !recordKeys.Add(key))
                    errors.Add("Each beam action row needs unique combination/span/section/station identity.");
                if (!spanMap.TryGetValue(spanId, out var span))
                {
                    errors.Add("Beam action row references a span absent from source geometry: " + spanId);
                    continue;
                }
                if (!Number(action, "position_mm", out double position) || position < 0 || position > span.Length)
                    errors.Add("Beam action station position must lie within its source-confirmed span.");
                if (!new[] { "start_support", "span", "end_support", "cantilever_root", "cantilever_free_end" }.Contains(role, StringComparer.Ordinal))
                    errors.Add("Beam station_role is not a supported support/span/cantilever location.");
                if (role == "start_support" && (Math.Abs(position) > 1e-6 || Text(action, "support_id") != span.Start))
                    errors.Add("Beam start_support action row must match its source start support and position 0.");
                if (role == "end_support" && (Math.Abs(position - span.Length) > 1e-6 || Text(action, "support_id") != span.End))
                    errors.Add("Beam end_support action row must match its source end support and clear-span end.");
                if (role == "span" && (position <= 1e-6 || position >= span.Length - 1e-6))
                    errors.Add("A span action station must be strictly between the support faces.");
                if (role == "cantilever_root")
                {
                    double rootPosition = span.RootAt == "end" ? span.Length : 0;
                    string rootSupport = span.RootAt == "end" ? span.End : span.Start;
                    if (!span.Cantilever || Math.Abs(position - rootPosition) > 1e-6 || Text(action, "support_id") != rootSupport)
                        errors.Add("A cantilever root action station must match the source-confirmed fixed/root support.");
                }
                if (role == "cantilever_free_end")
                {
                    double freePosition = span.RootAt == "end" ? 0 : span.Length;
                    if (!span.Cantilever || Math.Abs(position - freePosition) > 1e-6)
                        errors.Add("A cantilever free-end action station must match the source-confirmed free end.");
                }

                bool hasM = Number(action, "m_ed_kNm", out double m);
                bool hasV = Number(action, "v_ed_kN", out double v);
                bool hasT = Number(action, "t_ed_kNm", out double t);
                bool hasN = Number(action, "n_ed_kN", out double n);
                bool hasD = Number(action, "deflection_ed_mm", out double d);
                if (!hasM || !hasV || !hasT || !hasN || !hasD)
                {
                    errors.Add("Each beam action row must provide finite MEd, VEd, TEd, NEd and deflection, including explicit zeroes.");
                    continue;
                }
                if (!hasMTol || !hasVTol || !hasTTol || !hasNTol || !hasDTol) continue;
                bool mActive = Math.Abs(m) > mTolerance, vActive = Math.Abs(v) > vTolerance;
                bool tActive = Math.Abs(t) > tTolerance, nActive = Math.Abs(n) > nTolerance;
                bool dActive = Math.Abs(d) > dTolerance;
                anyM |= mActive; anyV |= vActive; anyT |= tActive; anyN |= nActive; anyD |= dActive;
                if (mActive && m > 0) sagging++;
                if (mActive && m < 0) hogging++;
                if (vActive) shearCount++;
                if (tActive) torsionCount++;
                if (dActive) deflectionCount++;
                if (tActive && !torsionRequired)
                    errors.Add("Non-zero TEd is present but the source-backed torsion assessment says torsion is not required.");
                string momentZone = !mActive ? "within_zero_tolerance" : m > 0 ? "sagging" : "hogging";
                string tensionFace = !mActive ? "not_determined" : m > 0 ? "bottom" : "top";
                output.Add(new(combo, spanId, section, station, role, position, m, v, t, n, d,
                    momentZone, tensionFace, vActive, tActive, dActive));
            }
        }
        if (!anyM && !anyV && !anyT && !anyN && !anyD)
            errors.Add("Beam action envelope contains no non-zero design/serviceability response after tolerances.");

        string status = errors.Count == 0 ? "classified" : "blocked_missing_or_invalid_inputs";
        object? methodLibrary = null;
        if (status == "classified" && !string.IsNullOrWhiteSpace(profile) && !string.IsNullOrWhiteSpace(edition))
            methodLibrary = EngineeringPlaybookCatalog.GetStructuralCalculationMethodLibrary(profile, edition, annex, annexEdition, "beam");

        return new
        {
            schema_version = "nextai.beam-action-classification.v1",
            status, member_id = memberId, native_element_id = nativeElementId,
            support_classification = supportClass, span_count = spanCount,
            sagging_station_count = sagging, hogging_station_count = hogging,
            shear_action_station_count = shearCount, torsion_action_station_count = torsionCount,
            deflection_response_station_count = deflectionCount,
            has_moment_response = anyM, has_shear_response = anyV, has_torsion_response = anyT,
            has_axial_response = anyN, has_deflection_response = anyD,
            torsion_assessment_required = torsionRequired, records = output,
            physical_beam_design_count = 1,
            reinforcement_zone_rule = "Positive sagging MEd identifies the bottom tension face; negative hogging MEd identifies the top tension face under the required sign convention. This is zone classification only, not bar quantity or reinforcement sizing.",
            continuity_rule = "Continuous spans retain shared source support identity and exact combination/span/station actions; do not replace support hogging with unrelated single-span maxima.",
            numerical_design_values_generated = false,
            reinforcement_sizing_permitted = false,
            code_verified_calculation_permitted = false,
            selected_beam_method_library = methodLibrary,
            errors, independent_engineer_review_required = true, native_mutation_permitted = false
        };
    }

    public static object ClassifySlabPanelBehaviour(string json)
    {
        using var doc = JsonDocument.Parse(json);
        var panel = doc.RootElement;
        var result = ClassifySlabPanelDesignSystem(panel);
        return new
        {
            schema_version = "nextai.slab-panel-classification.v1",
            panel_id = Text(panel, "panel_id"),
            slab_role = Text(panel, "slab_role"),
            slab_system_type = Text(panel, "slab_system_type").Length == 0 ? "solid" : Text(panel, "slab_system_type"),
            level_id = Text(panel, "level_id"),
            classification_status = result.Status,
            behaviour = result.Behaviour,
            main_span_direction = result.MainSpanDirection,
            distribution_span_direction = result.MainSpanDirection == "x" ? "y" : result.MainSpanDirection == "y" ? "x" : null,
            long_to_short_span_ratio = result.LongToShortSpanRatio,
            required_moment_components = result.RequiredMomentComponents,
            required_reinforcement_groups = result.RequiredReinforcementGroups.Select(group => new { face = group.Face, direction = group.Direction }).ToArray(),
            required_checks = result.RequiredChecks,
            method_id = result.MethodId,
            classification_sha256 = result.ClassificationSha256,
            method_provenance_status = "source_hash_and_review_metadata_present_but_not_yet_resolved_against_a_trusted_code_method_registry",
            errors = result.Errors,
            numerical_design_values_generated = false,
            code_compliance_certified = false,
            engineer_approval = "required",
            native_mutation_permitted = false
        };
    }

    public static object WorkflowContract() => new
    {
        schema_version = "nextai.structural-workflow.v1",
        objective = "The standalone NextAI workspace owns structural design intake, engineering rules, calculation-candidate validation and reviewable structural drawing intent.",
        execution_surface = "nextai_standalone_workspace",
        supported_project_context_hosts = new[] { "nextai_workspace", "autocad", "revit", "freecad", "bimcraft" },
        architectural_native_integrations = new[] { "autocad", "revit", "freecad", "bimcraft" },
        structural_native_host_execution_available = false,
        deferred_native_structural_execution_hosts = new[] { "autocad", "revit", "freecad", "bimcraft" },
        workspace_structural_outputs = new[] { "design_briefs", "candidate_completeness_validation", "reviewable_preliminary_layout_intent", "draft_sheet_registers", "calculation_and_review_reports" },
        method_library = MethodLibrarySummary(),
        building_types = BuildingTypes.OrderBy(x => x, StringComparer.Ordinal).ToArray(),
        supported_structural_systems_v1 = new[] { "reinforced_concrete_frame", "reinforced_concrete_wall" },
        rule = "A bungalow, mansion or commercial label never selects member sizes. Use measured spans, grids, levels, supports, loads, structural system and the user-selected design basis.",
        building_level_contract = new
        {
            storeys_above_ground = "Explicit non-negative integer; do not infer it from a name or visual label.",
            storey_count = "Occupied floor count including ground; must equal storeys_above_ground + 1.",
            occupied_floor_level_ids = "Explicit ordered list of source-backed project/workspace level IDs from ground upward; each must match the project model and measured elevations must increase.",
            additional_native_levels = "The workspace project may contain separate roof, basement or other reference levels; these do not increase occupied storey count unless explicitly listed in occupied_floor_level_ids.",
            bungalow = "One occupied ground level and zero storeys above ground; no intermediate suspended floor slab."
        },
        slab_role_contract = new
        {
            ground_bearing_slab = "Ground/subgrade-supported slab at the ground level; distinct from a suspended floor panel. The current MCP slab calculation route blocks it until a dedicated ground/subgrade method is installed.",
            suspended_floor_slab = "Suspended structural slab assigned to an occupied level above ground; each occupied upper floor requires at least one source-confirmed panel.",
            roof_slab = "Structural roof slab assigned to a separate source-backed roof_level_id above the top occupied floor; never confuse it with a ceiling finish."
        },
        patterns = Patterns.Select(p => new
        {
            member_type = p.Key,
            required_inputs = p.Value.Inputs,
            required_analysis_effects = p.Value.Effects,
            required_reinforcement_groups = p.Value.Bars.Select(x => new { face = x.Face, direction = x.Direction }).ToArray(),
            required_reported_checks = p.Value.Checks,
            drawing_outputs = p.Value.Sheets
        }).ToArray(),
        slab_behaviour_rule = "Classify every source-confirmed regular slab panel through nextai.classify_slab_panel_behaviour before numerical design. Two opposite supported edges may establish one-way action; four-edge panels require an engineer-reviewed, source-bound project-code ratio criterion; a cantilever requires a fixed root, projection and backspan evidence. Unknown or unsupported topologies are blocked, and panels with openings are escalated until local opening effects are modelled. The classifier returns required moment components and reinforcement groups but calculates no design values.",
        two_way_slab_rule = "A classified two-way slab must report Mx+, Mx-, My+, My- and top/bottom reinforcement in X and Y. One-way and cantilever panels receive different required moment regions; do not demand four two-way moments from every slab.",
        code_profiles = EngineeringPlaybookCatalog.GetStructuralCodeProfiles(),
        code_profile_registry = EngineeringPlaybookCatalog.GetStructuralCodeProfileRegistry(),
        geotechnical_rule = "Foundation and retaining-wall scopes require an engineer-reviewed soil report. Each extracted value retains report SHA-256, page, unit and test method.",
        crew_roles = CrewRoles.OrderBy(x => x, StringComparer.Ordinal).ToArray(),
        native_drawing_rule = "Structural member and reinforcement drawing intent is available only when every member has an exact admitted method pack matching the project code profile, edition, National Annex and member family. A source hash or external-model clause string alone is not sufficient. Unsupported native structural/rebar capabilities block native execution; never fall back to decorative generic linework.",
        status = "workflow_contract_only_no_structural_solver_or_native_rebar_generator"
    };

    private static JsonElement FindProjectSlabPanel(JsonElement brief, string panelId)
    {
        var panels = Child(Child(brief, "project"), "slab_panels");
        if (panels.ValueKind != JsonValueKind.Array) return default;
        foreach (var panel in panels.EnumerateArray())
            if (Text(panel, "panel_id") == panelId) return panel;
        return default;
    }

    private static List<string> ValidateBrief(JsonElement root)
    {
        var errors = new List<string>();
        foreach (var key in new[] { "request_id", "project_id" })
            if (string.IsNullOrWhiteSpace(Text(root, key))) errors.Add(key + " is required.");

        var project = Child(root, "project");
        if (!BuildingTypes.Contains(Text(project, "building_type")))
            errors.Add("project.building_type must be explicitly selected.");
        if (!new[] { "reinforced_concrete_frame", "reinforced_concrete_wall" }.Contains(Text(project, "structural_system"), StringComparer.Ordinal))
            errors.Add("NextAI structural design v1 supports reinforced-concrete frame/wall workflows only; other systems are blocked, not approximated.");
        if (string.IsNullOrWhiteSpace(Text(project, "intended_use")))
            errors.Add("project.intended_use/occupancy is required.");

        int storeyCount = 0;
        var storeyNode = Child(project, "storey_count");
        if (storeyNode.ValueKind != JsonValueKind.Number || !storeyNode.TryGetInt32(out storeyCount) || storeyCount < 1)
            errors.Add("project.storey_count must be a positive integer.");

        int storeysAboveGround = 0;
        var aboveGroundNode = Child(project, "storeys_above_ground");
        bool hasStoreysAboveGround = aboveGroundNode.ValueKind == JsonValueKind.Number &&
            aboveGroundNode.TryGetInt32(out storeysAboveGround) && storeysAboveGround >= 0;
        if (!hasStoreysAboveGround)
            errors.Add("project.storeys_above_ground must be an explicit non-negative integer.");
        if (hasStoreysAboveGround && storeyCount > 0 && storeyCount != storeysAboveGround + 1)
            errors.Add("project.storey_count must equal storeys_above_ground + 1 occupied levels.");
        if (Text(project, "building_type") == "bungalow" &&
            (!hasStoreysAboveGround || storeysAboveGround != 0 || storeyCount != 1))
            errors.Add("A bungalow must have exactly one occupied ground level and zero upper storeys.");
        if (Text(project, "building_type") == "multi_storey_residential" &&
            hasStoreysAboveGround && storeysAboveGround < 1)
            errors.Add("A multi-storey residential building must identify at least one occupied storey above ground.");

        var native = Child(project, "native_model");
        if (!Hosts.Contains(Text(native, "host_id"))) errors.Add("native_model.host_id must be nextai_workspace or identify one of the four supported architectural source hosts.");
        foreach (var key in new[] { "host_version", "document_id" })
            if (string.IsNullOrWhiteSpace(Text(native, key))) errors.Add("native_model." + key + " is required.");
        if (!IsHash(Text(native, "document_sha256"))) errors.Add("native_model.document_sha256 must be a lowercase SHA-256.");

        var nativeLevels = Child(native, "levels");
        var nativeLevelIds = new HashSet<string>(StringComparer.Ordinal);
        var nativeLevelElevations = new Dictionary<string, double>(StringComparer.Ordinal);
        if (nativeLevels.ValueKind != JsonValueKind.Array || nativeLevels.GetArrayLength() < storeyCount)
            errors.Add("native_model.levels must contain every occupied level; additional source-backed reference levels such as roof levels may also be present.");
        else
        {
            foreach (var level in nativeLevels.EnumerateArray())
            {
                var id = Text(level, "level_id");
                if (string.IsNullOrWhiteSpace(id) || !nativeLevelIds.Add(id))
                    errors.Add("Native level IDs must be present and unique.");
                if (!Number(level, "elevation_mm", out var elevation))
                    errors.Add("Every native level requires a finite measured elevation_mm.");
                else if (!string.IsNullOrWhiteSpace(id))
                    nativeLevelElevations[id] = elevation;
            }
        }

        var occupiedLevelNode = Child(project, "occupied_floor_level_ids");
        var occupiedLevelIds = new List<string>();
        if (occupiedLevelNode.ValueKind != JsonValueKind.Array)
            errors.Add("project.occupied_floor_level_ids must explicitly list occupied levels from ground upward.");
        else
        {
            var seenOccupiedLevels = new HashSet<string>(StringComparer.Ordinal);
            double? previousElevation = null;
            foreach (var item in occupiedLevelNode.EnumerateArray())
            {
                var id = item.ValueKind == JsonValueKind.String ? item.GetString() ?? "" : "";
                if (string.IsNullOrWhiteSpace(id) || !seenOccupiedLevels.Add(id))
                {
                    errors.Add("project.occupied_floor_level_ids must contain unique, non-empty native level IDs.");
                    continue;
                }
                occupiedLevelIds.Add(id);
                if (!nativeLevelIds.Contains(id))
                    errors.Add("Occupied floor level " + id + " is not present in the live native model levels.");
                if (nativeLevelElevations.TryGetValue(id, out var elevation))
                {
                    if (previousElevation.HasValue && elevation <= previousElevation.Value)
                        errors.Add("project.occupied_floor_level_ids must be ordered by strictly increasing native elevation from ground upward.");
                    previousElevation = elevation;
                }
            }
        }
        if (occupiedLevelIds.Count != storeyCount)
            errors.Add("project.occupied_floor_level_ids count must match project.storey_count.");

        var geometry = Child(project, "geometry_metrics");
        foreach (var key in new[] { "footprint_area_m2", "maximum_clear_span_m" })
            if (!Number(geometry, key, out var v) || v <= 0) errors.Add("project.geometry_metrics." + key + " must be measured and positive.");
        if (!Number(geometry, "grid_regularity_score", out var score) || score < 0 || score > 1)
            errors.Add("project.geometry_metrics.grid_regularity_score must be measured between 0 and 1.");

        var scopes = Child(root, "requested_scopes");
        if (scopes.ValueKind != JsonValueKind.Array || scopes.GetArrayLength() == 0)
            errors.Add("requested_scopes must list structural components.");
        else
        {
            var seen = new HashSet<string>(StringComparer.Ordinal);
            foreach (var item in scopes.EnumerateArray())
            {
                var scope = item.ValueKind == JsonValueKind.String ? item.GetString() ?? "" : "";
                if (!Scopes.Contains(scope) || !seen.Add(scope)) errors.Add("Unsupported or duplicate structural scope: " + scope);
            }
        }

        bool needsColumn = scopes.ValueKind == JsonValueKind.Array &&
            scopes.EnumerateArray().Any(x => x.ValueKind == JsonValueKind.String && x.GetString() == "column");
        bool needsBeam = scopes.ValueKind == JsonValueKind.Array &&
            scopes.EnumerateArray().Any(x => x.ValueKind == JsonValueKind.String && x.GetString() == "beam");
        var structuralMemberInventory = Child(project, "structural_members");
        var structuralMemberIds = new HashSet<string>(StringComparer.Ordinal);
        var structuralNativeIds = new HashSet<string>(StringComparer.Ordinal);
        var structuralTypes = new HashSet<string>(StringComparer.Ordinal);
        if ((needsColumn || needsBeam) &&
            (structuralMemberInventory.ValueKind != JsonValueKind.Array || structuralMemberInventory.GetArrayLength() == 0))
            errors.Add("Column/beam requests require source-confirmed project.structural_members in the original Next3D brief; external candidates may not invent member geometry, supports or loads.");

        if (structuralMemberInventory.ValueKind == JsonValueKind.Array)
        {
            foreach (var sourceMember in structuralMemberInventory.EnumerateArray())
            {
                var memberId = Text(sourceMember, "member_id");
                var memberType = Text(sourceMember, "member_type");
                var nativeElementId = Text(sourceMember, "native_element_id");
                var levelId = Text(sourceMember, "level_id");
                if (string.IsNullOrWhiteSpace(memberId) || !structuralMemberIds.Add(memberId))
                    errors.Add("project.structural_members member IDs must be unique and non-empty.");
                if (memberType is not ("column" or "beam"))
                    errors.Add(memberId + ": source structural member type must be column or beam.");
                else structuralTypes.Add(memberType);
                if (string.IsNullOrWhiteSpace(nativeElementId) || !structuralNativeIds.Add(nativeElementId))
                    errors.Add(memberId + ": source structural native_element_id must be unique and non-empty.");
                if (!nativeLevelIds.Contains(levelId))
                    errors.Add(memberId + ": source structural level_id must match a live native model level.");
                if (Text(sourceMember, "identification_status") != "confirmed_from_source")
                    errors.Add(memberId + ": structural member must be confirmed_from_source before external calculation.");
                var evidence = Child(sourceMember, "source_evidence");
                if (!IsHash(Text(evidence, "drawing_sha256")))
                    errors.Add(memberId + ": source_evidence.drawing_sha256 must be a lowercase SHA-256.");
                foreach (var key in new[] { "sheet_id", "location" })
                    if (string.IsNullOrWhiteSpace(Text(evidence, key)))
                        errors.Add(memberId + ": source_evidence." + key + " is required.");
                var designInputs = Child(sourceMember, "design_inputs");
                if (!Patterns.TryGetValue(memberType, out var sourcePattern))
                {
                    errors.Add(memberId + ": no source input pattern is registered for member type " + memberType + ".");
                    continue;
                }
                foreach (var input in sourcePattern.Inputs)
                    if (Child(designInputs, input).ValueKind is JsonValueKind.Undefined or JsonValueKind.Null)
                        errors.Add(memberId + ": source design_inputs." + input + " is required.");
                if (Text(designInputs, "member_id") != memberId)
                    errors.Add(memberId + ": source design_inputs.member_id must match the inventory member_id.");
            }
        }
        if (needsColumn && !structuralTypes.Contains("column"))
            errors.Add("Column scope has no source-confirmed column in project.structural_members.");
        if (needsBeam && !structuralTypes.Contains("beam"))
            errors.Add("Beam scope has no source-confirmed beam in project.structural_members.");

        var basis = Child(root, "design_basis");
        var code = Text(basis, "concrete_code_profile");
        errors.AddRange(EngineeringPlaybookCatalog.ValidateStructuralCodeBasis(basis));
        if (Child(basis, "profile_selected_by_user").ValueKind != JsonValueKind.True)
            errors.Add("Governing structural code profile must be explicitly selected by the project user/authority.");
        foreach (var key in new[] { "jurisdiction", "edition", "load_standard_id", "load_combination_basis", "unit_system" })
            if (string.IsNullOrWhiteSpace(Text(basis, key))) errors.Add("design_basis." + key + " is required.");
        bool needsSlab = scopes.ValueKind == JsonValueKind.Array &&
            scopes.EnumerateArray().Any(x => x.ValueKind == JsonValueKind.String && x.GetString() == "slab");
        var slabPanels = Child(project, "slab_panels");
        if (needsSlab && (slabPanels.ValueKind != JsonValueKind.Array || slabPanels.GetArrayLength() == 0))
            errors.Add("Slab requests require source-backed project.slab_panels in the original Next3D brief; external candidates may not invent panel geometry/supports.");

        var panelIds = new HashSet<string>(StringComparer.Ordinal);
        var suspendedLevelsWithPanels = new HashSet<string>(StringComparer.Ordinal);
        if (slabPanels.ValueKind == JsonValueKind.Array)
        {
            foreach (var panel in slabPanels.EnumerateArray())
            {
                var panelId = Text(panel, "panel_id");
                if (string.IsNullOrWhiteSpace(panelId) || !panelIds.Add(panelId))
                {
                    errors.Add("project.slab_panels must contain unique, non-empty panel IDs.");
                    continue;
                }

                var role = Text(panel, "slab_role");
                var levelId = Text(panel, "level_id");
                if (role is not ("ground_bearing_slab" or "suspended_floor_slab" or "roof_slab"))
                {
                    errors.Add(panelId + ": slab_role must be ground_bearing_slab, suspended_floor_slab or roof_slab.");
                    continue;
                }
                if (string.IsNullOrWhiteSpace(levelId) || !nativeLevelIds.Contains(levelId))
                    errors.Add(panelId + ": level_id must identify an actual native model level.");

                var sourceEvidence = Child(panel, "source_evidence");
                if (!IsHash(Text(sourceEvidence, "drawing_sha256")))
                    errors.Add(panelId + ": source_evidence.drawing_sha256 must be a source-file SHA-256.");
                foreach (var key in new[] { "sheet_id", "location" })
                    if (string.IsNullOrWhiteSpace(Text(sourceEvidence, key)))
                        errors.Add(panelId + ": source_evidence." + key + " is required.");

                if (string.IsNullOrWhiteSpace(Text(panel, "native_element_id")))
                    errors.Add(panelId + ": native_element_id must bind the source panel to its exact native structural element.");

                if (role == "ground_bearing_slab")
                {
                    if (occupiedLevelIds.Count > 0 && levelId != occupiedLevelIds[0])
                        errors.Add(panelId + ": a ground-bearing slab must be assigned to the source-confirmed ground level.");
                    if (needsSlab)
                        errors.Add(panelId + ": ground-bearing slab calculations require a dedicated ground/subgrade method; the suspended-panel calculation route cannot be used.");
                    continue;
                }

                if (role == "suspended_floor_slab")
                {
                    if (!occupiedLevelIds.Skip(1).Contains(levelId, StringComparer.Ordinal))
                        errors.Add(panelId + ": a suspended floor slab must be assigned to an occupied level above ground.");
                    suspendedLevelsWithPanels.Add(levelId);
                }
                else if (role == "roof_slab")
                {
                    var roofLevelId = Text(project, "roof_level_id");
                    if (string.IsNullOrWhiteSpace(roofLevelId) || !nativeLevelIds.Contains(roofLevelId))
                        errors.Add(panelId + ": roof_slab requires an explicit source-backed project.roof_level_id in the native model.");
                    else
                    {
                        if (occupiedLevelIds.Contains(roofLevelId, StringComparer.Ordinal))
                            errors.Add(panelId + ": project.roof_level_id must be a separate non-occupied native level, not an occupied floor level.");
                        if (levelId != roofLevelId)
                            errors.Add(panelId + ": roof_slab.level_id must match project.roof_level_id.");
                        if (occupiedLevelIds.Count > 0 &&
                            nativeLevelElevations.TryGetValue(occupiedLevelIds[occupiedLevelIds.Count - 1], out var topOccupiedElevation) &&
                            nativeLevelElevations.TryGetValue(roofLevelId, out var roofElevation) &&
                            roofElevation <= topOccupiedElevation)
                            errors.Add(panelId + ": roof_level_id elevation must be above the top occupied floor level.");
                    }
                }

                var slabSystemType = Text(panel, "slab_system_type");
                if (slabSystemType is not ("solid" or "flat" or "waffle" or "ribbed"))
                    errors.Add(panelId + ": slab_system_type must be an explicit solid, flat, waffle or ribbed selection.");
                var panelBasis = Child(panel, "code_basis");
                if (Text(panelBasis, "code_profile_id") != code ||
                    Text(panelBasis, "edition") != Text(basis, "edition"))
                    errors.Add(panelId + ": slab classification code profile/edition must match the selected project design basis.");
                var projectNa = Text(basis, "national_annex_id");
                if (!string.IsNullOrWhiteSpace(projectNa) &&
                    Text(panelBasis, "national_annex_or_local_adoption") != projectNa)
                    errors.Add(panelId + ": slab classification National Annex/local adoption must match the project design basis.");

                var classification = ClassifySlabPanelDesignSystem(panel);
                if (classification.Status != "classified")
                    errors.Add(panelId + ": Next3D slab classification is " + classification.Status + "; " +
                        string.Join(" ", classification.Errors));
            }
        }

        foreach (var upperLevelId in occupiedLevelIds.Skip(1))
            if (!suspendedLevelsWithPanels.Contains(upperLevelId))
                errors.Add("Each occupied floor above ground must have a source-confirmed suspended floor slab at level " + upperLevelId + ".");
        if (storeysAboveGround == 0 && suspendedLevelsWithPanels.Count > 0)
            errors.Add("A bungalow must not invent an intermediate suspended floor slab.");

        var loadBasis = Child(root, "load_basis");
        var loads = Child(loadBasis, "load_cases");
        var actionCaseIds = new HashSet<string>(StringComparer.Ordinal);
        if (loads.ValueKind != JsonValueKind.Array || loads.GetArrayLength() == 0)
            errors.Add("load_basis.load_cases are required.");
        else foreach (var load in loads.EnumerateArray())
        {
            var actionId = Text(load, "id");
            if (string.IsNullOrWhiteSpace(actionId) || !actionCaseIds.Add(actionId))
                errors.Add("Load case IDs must be unique and non-empty.");
            foreach (var key in new[] { "type", "source", "unit" })
                if (string.IsNullOrWhiteSpace(Text(load, key))) errors.Add("Every load case needs " + key + ".");
        }

        var loadCombinations = Child(loadBasis, "load_combinations");
        var combinationIds = new HashSet<string>(StringComparer.Ordinal);
        if (loadCombinations.ValueKind != JsonValueKind.Array || loadCombinations.GetArrayLength() == 0)
            errors.Add("load_basis.load_combinations must contain explicit source-backed combinations; the model may not invent factors.");
        else foreach (var combination in loadCombinations.EnumerateArray())
        {
            var combinationId = Text(combination, "combination_id");
            if (string.IsNullOrWhiteSpace(combinationId) || !combinationIds.Add(combinationId))
                errors.Add("Load-combination IDs must be unique and non-empty.");
            foreach (var key in new[] { "code_profile_id", "standard_title", "edition", "method_clause_reference", "source_reference" })
                if (string.IsNullOrWhiteSpace(Text(combination, key)))
                    errors.Add("Load combination " + combinationId + " requires " + key + ".");
            if (Text(combination, "code_profile_id") != Text(basis, "concrete_code_profile") ||
                Text(combination, "standard_title") != Text(basis, "standard_title") ||
                Text(combination, "edition") != Text(basis, "edition"))
                errors.Add("Load combination " + combinationId + " must match the exact project-selected code profile, title and edition.");
            if (!IsHash(Text(combination, "source_sha256")))
                errors.Add("Load combination " + combinationId + " source_sha256 must be a lowercase SHA-256.");
            if (Text(combination, "provenance_status") is not ("source_confirmed" or "engineer_reviewed"))
                errors.Add("Load combination " + combinationId + " must be source_confirmed or engineer_reviewed.");
            var factors = Child(combination, "factors");
            if (factors.ValueKind != JsonValueKind.Array || factors.GetArrayLength() == 0)
            {
                errors.Add("Load combination " + combinationId + " needs explicit action-case factors.");
                continue;
            }
            var factoredCases = new HashSet<string>(StringComparer.Ordinal);
            foreach (var factor in factors.EnumerateArray())
            {
                var actionId = Text(factor, "action_case_id");
                if (!actionCaseIds.Contains(actionId))
                    errors.Add("Load combination " + combinationId + " references unknown action case " + actionId + ".");
                if (!factoredCases.Add(actionId))
                    errors.Add("Load combination " + combinationId + " repeats action case " + actionId + ".");
                if (!Number(factor, "factor", out _))
                    errors.Add("Load combination " + combinationId + " has a non-finite factor.");
            }
        }

        var materials = Child(root, "materials");
        if (materials.ValueKind != JsonValueKind.Object || !materials.EnumerateObject().Any())
            errors.Add("Materials and grades must be explicit.");

        var external = Child(root, "external_reasoning");
        foreach (var key in new[] { "provider_id", "model_id", "consent_id" })
            if (string.IsNullOrWhiteSpace(Text(external, key))) errors.Add("external_reasoning." + key + " is required.");
        if (Child(external, "user_confirmed_data_sharing").ValueKind != JsonValueKind.True)
            errors.Add("External provider context sharing requires explicit user confirmation.");
        var categories = Child(external, "data_categories");
        var allowed = new HashSet<string>(new[]
            { "native_model_geometry", "dimensions_and_levels", "design_basis", "load_cases", "geotechnical_report", "materials" }, StringComparer.Ordinal);
        if (categories.ValueKind != JsonValueKind.Array || categories.GetArrayLength() == 0)
            errors.Add("External reasoning data_categories must be explicitly scoped.");
        else
        {
            var seen = new HashSet<string>(StringComparer.Ordinal);
            foreach (var item in categories.EnumerateArray())
            {
                var category = item.ValueKind == JsonValueKind.String ? item.GetString() ?? "" : "";
                if (!allowed.Contains(category) || !seen.Add(category))
                    errors.Add("Unsupported or duplicate data-sharing category: " + category);
            }
        }

        bool needsSoil = scopes.ValueKind == JsonValueKind.Array &&
            scopes.EnumerateArray().Any(x => x.ValueKind == JsonValueKind.String &&
                (x.GetString() == "foundation" || x.GetString() == "retaining_wall"));
        if (needsSoil)
        {
            var soil = Child(root, "geotechnical_report");
            var digest = Text(soil, "source_sha256");
            if (Text(soil, "review_status") != "engineer_reviewed") errors.Add("Foundation/retaining work requires engineer-reviewed geotechnical inputs.");
            if (!IsHash(digest)) errors.Add("geotechnical_report.source_sha256 must be valid.");
            var extracted = Child(soil, "extracted_parameters");
            if (extracted.ValueKind != JsonValueKind.Array || extracted.GetArrayLength() == 0)
                errors.Add("Source-linked soil parameters are required.");
            else foreach (var parameter in extracted.EnumerateArray())
            {
                if (!Number(parameter, "value", out _)) errors.Add("Every soil parameter needs a finite value.");
                if (Text(parameter, "source_sha256") != digest) errors.Add("Soil parameter must bind to exact report bytes.");
                var page = Child(parameter, "page");
                if (page.ValueKind != JsonValueKind.Number || !page.TryGetInt32(out var pageNumber) || pageNumber < 1)
                    errors.Add("Soil parameter needs a 1-based source page.");
                foreach (var key in new[] { "name", "unit", "test_method" })
                    if (string.IsNullOrWhiteSpace(Text(parameter, key))) errors.Add("Soil parameter " + key + " is required.");
            }
        }
        return errors;
    }

    public static object ValidateDesignBrief(string json)
    {
        using var doc = JsonDocument.Parse(json);
        var errors = ValidateBrief(doc.RootElement);
        return new
        {
            status = errors.Count == 0 ? "ready_for_external_reasoning" : "blocked_missing_or_invalid_inputs",
            errors,
            brief_sha256 = Hash(doc.RootElement.GetRawText()),
            design_basis_sha256 = Hash(RawJson(Child(doc.RootElement, "design_basis"))),
            external_provider = Text(Child(doc.RootElement, "external_reasoning"), "provider_id"),
            external_model = Text(Child(doc.RootElement, "external_reasoning"), "model_id"),
            design_is_not_approved = true,
            native_mutation_permitted = false
        };
    }

    private static List<string> ValidateRebar(JsonElement member, Pattern pattern)
    {
        var errors = new List<string>();
        var groups = Child(Child(member, "reinforcement"), "bar_groups");
        if (groups.ValueKind != JsonValueKind.Array) return new List<string> { "reinforcement.bar_groups is required" };
        var pairs = new HashSet<string>(StringComparer.Ordinal);
        var marks = new HashSet<string>(StringComparer.Ordinal);
        foreach (var group in groups.EnumerateArray())
        {
            var face = Text(group, "face");
            var direction = Text(group, "direction");
            var mark = Text(group, "bar_mark");
            var pair = face + "|" + direction;
            if (!pairs.Add(pair)) errors.Add("Duplicate reinforcement face/direction group " + pair + ".");
            if (string.IsNullOrWhiteSpace(mark) || !marks.Add(mark)) errors.Add("Bar marks must be non-empty and unique.");
            if (!Number(group, "diameter_mm", out var diameter) || diameter <= 0) errors.Add(mark + ": diameter_mm must be positive.");
            if (!Number(group, "cover_mm", out var cover) || cover <= 0) errors.Add(mark + ": cover_mm must be positive.");
            if (!Number(group, "distribution_length_mm", out var length) || length <= 0) errors.Add(mark + ": distribution_length_mm must be positive.");
            if (!pattern.Bars.Contains((face, direction))) errors.Add(mark + ": unexpected face/direction group " + pair);

            var axis = Child(group, "array_axis_unit_vector");
            if (axis.ValueKind != JsonValueKind.Array || axis.GetArrayLength() != 3 ||
                axis.EnumerateArray().Any(v => v.ValueKind != JsonValueKind.Number || !v.TryGetDouble(out var n) || !double.IsFinite(n)))
                errors.Add(mark + ": array_axis_unit_vector needs three finite values.");
            else
            {
                var norm = Math.Sqrt(axis.EnumerateArray().Sum(v => Math.Pow(v.GetDouble(), 2)));
                if (Math.Abs(norm - 1.0) > 0.001) errors.Add(mark + ": array axis must be normalized.");
            }

            var mode = Text(group, "layout_mode");
            if (mode == "spacing")
            {
                if (!Number(group, "spacing_mm", out var spacing) || spacing <= diameter || spacing > length)
                    errors.Add(mark + ": spacing must exceed bar diameter and fit the distribution length.");
            }
            else if (mode == "count")
            {
                var quantity = Child(group, "quantity");
                if (quantity.ValueKind != JsonValueKind.Number || !quantity.TryGetInt32(out var count) || count < 1)
                    errors.Add(mark + ": quantity must be positive.");
            }
            else errors.Add(mark + ": layout_mode must be spacing or count.");

            var shape = Child(group, "shape");
            var vertices = Child(shape, "vertices");
            if (Text(shape, "representation") != "3d_centerline_mm" ||
                vertices.ValueKind != JsonValueKind.Array || vertices.GetArrayLength() < 2 ||
                vertices.EnumerateArray().Any(v => v.ValueKind != JsonValueKind.Array || v.GetArrayLength() != 3 ||
                    v.EnumerateArray().Any(n => n.ValueKind != JsonValueKind.Number || !n.TryGetDouble(out var d) || !double.IsFinite(d))))
                errors.Add(mark + ": a finite 3D millimetre bar centreline is required.");
            if (Child(group, "anchorage_detail").ValueKind != JsonValueKind.Object)
                errors.Add(mark + ": anchorage detail is required.");
        }
        foreach (var required in pattern.Bars)
            if (!pairs.Contains(required.Face + "|" + required.Direction))
                errors.Add("Missing reinforcement group " + required.Face + "/" + required.Direction + ".");
        return errors;
    }

    public static object ValidateCalculationCandidate(string briefJson, string candidateJson)
    {
        using var briefDoc = JsonDocument.Parse(briefJson);
        using var candidateDoc = JsonDocument.Parse(candidateJson);
        var brief = briefDoc.RootElement;
        var candidate = candidateDoc.RootElement;
        var errors = ValidateBrief(brief);
        var native = Child(Child(brief, "project"), "native_model");
        var external = Child(brief, "external_reasoning");

        if (Text(candidate, "candidate_status") != "draft_unverified") errors.Add("External model output must remain draft_unverified.");
        if (Text(candidate, "request_id") != Text(brief, "request_id")) errors.Add("Candidate request ID mismatch.");
        if (Text(candidate, "document_sha256") != Text(native, "document_sha256")) errors.Add("Candidate is bound to a different native model snapshot.");
        if (Text(candidate, "brief_sha256") != Hash(brief.GetRawText())) errors.Add("Candidate is not bound to the exact brief/context.");
        if (Text(candidate, "design_basis_sha256") != Hash(RawJson(Child(brief, "design_basis")))) errors.Add("Candidate design basis hash mismatch.");
        if (Text(candidate, "provider_id") != Text(external, "provider_id") ||
            Text(candidate, "provider_model_id") != Text(external, "model_id"))
            errors.Add("Candidate provider/model does not match the user-selected provider.");
        if (Child(candidate, "approved_for_construction").ValueKind == JsonValueKind.True ||
            Child(candidate, "professional_certification").ValueKind == JsonValueKind.True)
            errors.Add("An external model cannot self-approve or certify a design.");

        var methodRegistry = LoadMethodPackRegistry();
        if (methodRegistry.Error is not null)
            errors.Add(methodRegistry.Error);
        var analysis = Child(candidate, "analysis");
        foreach (var key in new[] { "method", "solver_or_calculation_engine", "version", "model_sha256" })
            if (string.IsNullOrWhiteSpace(Text(analysis, key))) errors.Add("analysis." + key + " is required.");
        var selectedCombinations = Child(analysis, "load_combination_ids");
        var briefCombinations = Child(Child(brief, "load_basis"), "load_combinations");
        var availableCombinations = new Dictionary<string, JsonElement>(StringComparer.Ordinal);
        if (briefCombinations.ValueKind == JsonValueKind.Array)
            foreach (var combination in briefCombinations.EnumerateArray())
            {
                var combinationId = Text(combination, "combination_id");
                if (!string.IsNullOrWhiteSpace(combinationId) && !availableCombinations.ContainsKey(combinationId))
                    availableCombinations.Add(combinationId, combination);
            }

        var selectedCombinationIds = new HashSet<string>(StringComparer.Ordinal);
        if (selectedCombinations.ValueKind != JsonValueKind.Array || selectedCombinations.GetArrayLength() == 0)
            errors.Add("analysis.load_combination_ids are required.");
        else foreach (var item in selectedCombinations.EnumerateArray())
        {
            var combinationId = item.ValueKind == JsonValueKind.String ? item.GetString() ?? "" : "";
            if (string.IsNullOrWhiteSpace(combinationId) || !selectedCombinationIds.Add(combinationId))
                errors.Add("analysis.load_combination_ids must contain unique non-empty IDs.");
            else if (!availableCombinations.ContainsKey(combinationId))
                errors.Add("Candidate uses a load combination absent from the source-backed project brief: " + combinationId + ".");
        }

        int factorReceiptErrorsBefore = errors.Count;
        var factorReceipts = Child(analysis, "load_combination_factor_receipts");
        var receiptIds = new HashSet<string>(StringComparer.Ordinal);
        if (factorReceipts.ValueKind != JsonValueKind.Array || factorReceipts.GetArrayLength() != selectedCombinationIds.Count)
            errors.Add("analysis.load_combination_factor_receipts must provide the exact factors used for every selected combination.");
        else foreach (var receipt in factorReceipts.EnumerateArray())
        {
            var combinationId = Text(receipt, "combination_id");
            if (!selectedCombinationIds.Contains(combinationId) || !receiptIds.Add(combinationId) ||
                !availableCombinations.TryGetValue(combinationId, out var sourceCombination))
            {
                errors.Add("Candidate load-combination factor receipt is unrequested, duplicated or absent from the brief: " + combinationId + ".");
                continue;
            }
            var expectedFactors = Child(sourceCombination, "factors");
            var actualFactors = Child(receipt, "factors");
            if (expectedFactors.ValueKind != JsonValueKind.Array || actualFactors.ValueKind != JsonValueKind.Array ||
                expectedFactors.GetArrayLength() != actualFactors.GetArrayLength())
            {
                errors.Add("Candidate changed the factor inventory for load combination " + combinationId + ".");
                continue;
            }
            var expectedByAction = expectedFactors.EnumerateArray()
                .ToDictionary(x => Text(x, "action_case_id"), x => Number(x, "factor", out var f) ? f : double.NaN, StringComparer.Ordinal);
            var actualSeen = new HashSet<string>(StringComparer.Ordinal);
            foreach (var actual in actualFactors.EnumerateArray())
            {
                var actionId = Text(actual, "action_case_id");
                if (!actualSeen.Add(actionId) || !expectedByAction.TryGetValue(actionId, out var expectedFactor) ||
                    !Number(actual, "factor", out var actualFactor) ||
                    !double.IsFinite(expectedFactor) || Math.Abs(actualFactor - expectedFactor) > 1e-9)
                    errors.Add("Candidate changed or misreported the factor for " + combinationId + "/" + actionId + ".");
            }
        }
        bool loadCombinationFactorReceiptsMatchBrief = errors.Count == factorReceiptErrorsBefore &&
            receiptIds.SetEquals(selectedCombinationIds);


        var members = Child(candidate, "members");
        if (members.ValueKind != JsonValueKind.Array || members.GetArrayLength() == 0)
            errors.Add("candidate.members must not be empty.");
        var seen = new HashSet<string>(StringComparer.Ordinal);
        if (members.ValueKind == JsonValueKind.Array)
        foreach (var member in members.EnumerateArray())
        {
            var id = Text(member, "member_id");
            var type = Text(member, "member_type");
            if (string.IsNullOrWhiteSpace(id) || !seen.Add(id))
            {
                errors.Add("Member IDs must be unique and non-empty.");
                continue;
            }
            if (!Patterns.TryGetValue(type, out var pattern))
            {
                errors.Add(id + ": unsupported member type " + type);
                continue;
            }
            var inputs = Child(member, "member_design_inputs");
            foreach (var input in pattern.Inputs)
                if (Child(inputs, input).ValueKind is JsonValueKind.Undefined or JsonValueKind.Null)
                    errors.Add(id + ": missing required member input " + input);

            if (type is "column" or "beam")
            {
                var sourceMember = FindProjectStructuralMember(brief, id);
                if (sourceMember.ValueKind != JsonValueKind.Object)
                {
                    errors.Add(id + ": candidate member must reference a source-confirmed member in project.structural_members; model-invented columns/beams are not accepted.");
                }
                else
                {
                    if (Text(sourceMember, "member_type") != type)
                        errors.Add(id + ": candidate member_type differs from the source-confirmed structural inventory.");
                    if (Text(sourceMember, "native_element_id") != Text(member, "native_element_id"))
                        errors.Add(id + ": candidate native_element_id differs from the source-confirmed structural inventory.");
                    if (Text(sourceMember, "level_id") != Text(member, "level_id"))
                        errors.Add(id + ": candidate level_id differs from the source-confirmed structural inventory.");
                    var sourceInputs = Child(sourceMember, "design_inputs");
                    foreach (var input in pattern.Inputs)
                        if (!JsonEquivalent(Child(sourceInputs, input), Child(inputs, input)))
                            errors.Add(id + ": member_design_inputs." + input + " differs from the source-confirmed native project facts; external model cannot alter source geometry, restraints, support or loads.");
                }
            }

            var memberPattern = pattern;
            var requiredChecks = pattern.Checks.ToList();
            SlabPanelClassification? slabClassification = null;
            if (type == "slab")
            {
                var panelId = Text(inputs, "panel_id");
                var sourcePanel = FindProjectSlabPanel(brief, panelId);
                if (sourcePanel.ValueKind != JsonValueKind.Object)
                    errors.Add(id + ": panel_id must reference a source-backed panel in the original Next3D design brief.");
                else
                {
                    if (Text(sourcePanel, "level_id") != Text(member, "level_id"))
                        errors.Add(id + ": candidate slab level_id differs from the source panel level.");
                    if (Text(sourcePanel, "native_element_id") != Text(member, "native_element_id"))
                        errors.Add(id + ": candidate native_element_id differs from the source-confirmed slab panel.");
                    if (Text(inputs, "slab_system_type") != Text(sourcePanel, "slab_system_type"))
                        errors.Add(id + ": candidate slab_system_type differs from the source-confirmed project slab system.");
                    slabClassification = ClassifySlabPanelDesignSystem(sourcePanel);
                    if (slabClassification.Status != "classified")
                        errors.Add(id + ": source slab panel classification is " + slabClassification.Status + "; " +
                            string.Join(" ", slabClassification.Errors));
                    else
                    {
                        requiredChecks.AddRange(slabClassification.RequiredChecks);
                        memberPattern = pattern with { Bars = slabClassification.RequiredReinforcementGroups };
                    }
                }
            }

            ValidateMemberMethodPack(member, Child(brief, "design_basis"), methodRegistry, errors);

            var effects = Child(member, "analysis_effects");
            foreach (var effect in pattern.Effects)
            {
                var item = Child(effects, effect);
                if (!Number(item, "value", out _) || string.IsNullOrWhiteSpace(Text(item, "unit")))
                    errors.Add(id + ": missing unit-bearing analysis effect " + effect);
            }
            var checks = Child(member, "reported_checks");
            foreach (var check in requiredChecks.Distinct(StringComparer.Ordinal))
            {
                var item = Child(checks, check);
                var status = Text(item, "status");
                if (status == "reported_pass")
                {
                    if (string.IsNullOrWhiteSpace(Text(item, "evidence_ref")))
                        errors.Add(id + ": reported PASS requires calculation evidence_ref for " + check);
                    if (Text(item, "code_profile_id") != Text(Child(brief, "design_basis"), "concrete_code_profile") ||
                        Text(item, "standard_title") != Text(Child(brief, "design_basis"), "standard_title") ||
                        Text(item, "code_edition") != Text(Child(brief, "design_basis"), "edition"))
                        errors.Add(id + ": reported PASS code profile/title/edition must match the selected project basis for " + check);
                    foreach (var key in new[] { "method_clause_reference", "method_source_reference", "load_combination_id", "unit" })
                        if (string.IsNullOrWhiteSpace(Text(item, key)))
                            errors.Add(id + ": reported PASS requires " + key + " for " + check);
                    if (!IsHash(Text(item, "method_source_sha256")))
                        errors.Add(id + ": reported PASS requires a lowercase method_source_sha256 for " + check);
                    if (!selectedCombinationIds.Contains(Text(item, "load_combination_id")))
                        errors.Add(id + ": reported PASS uses an unselected load combination for " + check);
                    if (!Number(item, "demand_value", out var demand) || demand < 0 ||
                        !Number(item, "resistance_or_limit_value", out var resistanceOrLimit) || resistanceOrLimit <= 0 ||
                        !Number(item, "utilization_ratio", out var utilization) || utilization < 0)
                    {
                        errors.Add(id + ": reported PASS requires finite non-negative demand, positive resistance/limit and utilization ratio for " + check);
                    }
                    else
                    {
                        double calculatedUtilization = demand / resistanceOrLimit;
                        if (utilization > 1.0001)
                            errors.Add(id + ": reported PASS has utilization above 1.0 for " + check);
                        if (Math.Abs(calculatedUtilization - utilization) > 0.005)
                            errors.Add(id + ": reported PASS utilization does not reconcile to demand/resistance-or-limit for " + check);
                    }
                }
                else if (status == "reported_fail")
                {
                    errors.Add(id + ": required structural check reported FAIL: " + check);
                }
                else if (status == "not_checked")
                {
                    errors.Add(id + ": required structural check is NOT CHECKED: " + check);
                }
                else
                {
                    errors.Add(id + ": missing or invalid check disposition " + check);
                }
            }

            if (type == "slab" && slabClassification?.Status == "classified")
            {
                var moments = Child(member, "slab_moments");
                foreach (var moment in slabClassification.RequiredMomentComponents)
                {
                    var item = Child(moments, moment);
                    if (!Number(item, "value", out _) || string.IsNullOrWhiteSpace(Text(item, "unit")))
                        errors.Add(id + ": classified " + slabClassification.Behaviour +
                            " slab requires unit-bearing moment component " + moment + ".");
                }
                if (moments.ValueKind == JsonValueKind.Object)
                    foreach (var supplied in moments.EnumerateObject())
                        if (!slabClassification.RequiredMomentComponents.Contains(supplied.Name, StringComparer.Ordinal))
                            errors.Add(id + ": moment component " + supplied.Name +
                                " is not applicable to the Next3D-classified " + slabClassification.Behaviour + " panel.");
                errors.AddRange(ValidateRebar(member, memberPattern).Select(e => id + ": " + e));
            }
            else if (type != "slab" && pattern.Bars.Length > 0)
                errors.AddRange(ValidateRebar(member, pattern).Select(e => id + ": " + e));
        }

        var requestedIds = Child(candidate, "requested_member_ids");
        if (requestedIds.ValueKind != JsonValueKind.Array || requestedIds.GetArrayLength() == 0)
            errors.Add("candidate.requested_member_ids must enumerate every member in this calculation.");
        else
        {
            var requested = new HashSet<string>(StringComparer.Ordinal);
            foreach (var item in requestedIds.EnumerateArray())
            {
                var id = item.ValueKind == JsonValueKind.String ? item.GetString() ?? "" : "";
                if (string.IsNullOrWhiteSpace(id) || !requested.Add(id)) errors.Add("Requested member IDs must be unique and non-empty.");
                else if (!seen.Contains(id)) errors.Add("Candidate omitted requested member " + id);
            }
            foreach (var id in seen) if (!requested.Contains(id)) errors.Add("Candidate returned unrequested member " + id);
        }

        var requestedScopes = Child(brief, "requested_scopes");
        if (requestedScopes.ValueKind == JsonValueKind.Array && members.ValueKind == JsonValueKind.Array)
        foreach (var scopeNode in requestedScopes.EnumerateArray())
        {
            var scope = scopeNode.ValueKind == JsonValueKind.String ? scopeNode.GetString() ?? "" : "";
            if (!members.EnumerateArray().Any(m => Text(m, "member_type") == scope))
                errors.Add("Candidate has no member result for requested scope " + scope);
        }

        var panelClassifications = members.ValueKind == JsonValueKind.Array
            ? members.EnumerateArray()
                .Where(m => Text(m, "member_type") == "slab")
                .Select(m =>
                {
                    var panelId = Text(Child(m, "member_design_inputs"), "panel_id");
                    var panel = FindProjectSlabPanel(brief, panelId);
                    var classification = panel.ValueKind == JsonValueKind.Object
                        ? ClassifySlabPanel(panel)
                        : null;
                    return new
                    {
                        member_id = Text(m, "member_id"),
                        panel_id = panelId,
                        behaviour = classification?.Behaviour,
                        classification_sha256 = classification?.ClassificationSha256,
                        required_moment_components = classification?.RequiredMomentComponents ?? Array.Empty<string>()
                    };
                }).ToArray()
            : Array.Empty<object>();

        return new
        {
            status = errors.Count == 0 ? "candidate_structure_valid" : "candidate_blocked",
            errors,
            panel_classifications = panelClassifications,
            validation_level = "STRUCTURE_AND_EVIDENCE_METADATA_NOT_ENGINEERING_VERIFICATION",
            load_combination_factor_receipts_match_brief = loadCombinationFactorReceiptsMatchBrief,
            method_source_provenance_status = errors.Count == 0
                ? "all_reported_pass_checks_resolve_to_exact_admitted_method_pack_clause_and_source_hash"
                : "one_or_more_method_pack_or_source_bindings_missing_or_unresolved",
            method_library_status = methodRegistry.Status,
            verified_method_pack_count = methodRegistry.VerifiedPacks.Length,
            draft_drawing_plan_allowed = errors.Count == 0,
            structural_drawing_intent_permitted = errors.Count == 0,
            issue_for_construction = false,
            engineering_design_approved = false,
            local_native_approval_still_required = true,
            required_disclaimer = "DRAFT — NOT FOR CONSTRUCTION. External-model checks are not independent engineering verification."
        };
    }

    public static object PrepareWorkspaceDrawingIntent(string briefJson, string candidateJson)
    {
        using var briefDoc = JsonDocument.Parse(briefJson);
        using var candidateDoc = JsonDocument.Parse(candidateJson);
        var validation = JsonSerializer.SerializeToElement(ValidateCalculationCandidate(briefJson, candidateJson));
        if (Text(validation, "status") != "candidate_structure_valid")
            return new { status = "blocked", validation, workspace_output_permitted = false, native_mutation_permitted = false };

        var members = new List<object>();
        var bars = new List<object>();
        foreach (var member in Child(candidateDoc.RootElement, "members").EnumerateArray())
        {
            var memberId = Text(member, "member_id");
            members.Add(new
            {
                member_id = memberId,
                member_type = Text(member, "member_type"),
                level_id = Text(member, "level_id"),
                native_element_id = Text(member, "native_element_id"),
                member_design_inputs = Child(member, "member_design_inputs").Clone(),
                analysis_effects = Child(member, "analysis_effects").Clone(),
                reported_checks = Child(member, "reported_checks").Clone()
            });
            var reinforcementGroups = Child(Child(member, "reinforcement"), "bar_groups");
            if (reinforcementGroups.ValueKind == JsonValueKind.Array)
            foreach (var group in reinforcementGroups.EnumerateArray())
                bars.Add(new
                {
                    bar_id = memberId + "/" + Text(group, "bar_mark"),
                    member_id = memberId,
                    face = Text(group, "face"),
                    direction = Text(group, "direction"),
                    bar_mark = Text(group, "bar_mark"),
                    diameter_mm = CloneOptional(Child(group, "diameter_mm")),
                    cover_mm = CloneOptional(Child(group, "cover_mm")),
                    layout_mode = Text(group, "layout_mode"),
                    spacing_mm = CloneOptional(Child(group, "spacing_mm")),
                    quantity = CloneOptional(Child(group, "quantity")),
                    distribution_length_mm = CloneOptional(Child(group, "distribution_length_mm")),
                    array_axis_unit_vector = Child(group, "array_axis_unit_vector").Clone(),
                    shape = Child(group, "shape").Clone(),
                    anchorage_detail = Child(group, "anchorage_detail").Clone()
                });
        }

        return new
        {
            status = "workspace_structural_drawing_intent_prepared",
            schema_version = "nextai.workspace-structural-drawing-intent.v1",
            target_surface = "nextai_standalone_workspace",
            source_candidate_sha256 = Hash(candidateJson),
            source_project_document_sha256 = Text(Child(Child(briefDoc.RootElement, "project"), "native_model"), "document_sha256"),
            structural_members = members,
            reinforcement_bar_paths = bars,
            workspace_review_required = true,
            native_host_execution_available = false,
            deferred_native_structural_execution_hosts = new[] { "autocad", "revit", "freecad", "bimcraft" },
            next_step = "Keep this structured intent in the standalone NextAI workspace for review and workspace-side presentation. Do not compile it into or submit it to any native host action sequence; native structural and rebar integrations are deferred in this release.",
            workspace_output_permitted = true,
            native_mutation_permitted = false,
            engineering_design_approved = false,
            issue_for_construction = false
        };
    }

    public static object BuildSheetRegister(string briefJson)
    {
        using var doc = JsonDocument.Parse(briefJson);
        var brief = doc.RootElement;
        var errors = ValidateBrief(brief);
        if (errors.Count > 0) return new { status = "blocked", errors, sheets = Array.Empty<object>() };

        var levels = Child(Child(Child(brief, "project"), "native_model"), "levels");
        var levelIds = levels.EnumerateArray().Select(x => Text(x, "level_id")).ToArray();
        var sheets = new List<object>
        {
            new { sheet_id = "S-001", sheet_type = "design_basis_and_general_notes", level_id = "" },
            new { sheet_id = "S-002", sheet_type = "structural_grids_and_setting_out", level_id = "" },
            new { sheet_id = "S-003", sheet_type = "global_analysis_and_load_path", level_id = "" }
        };
        var number = 4;
        foreach (var scopeNode in Child(brief, "requested_scopes").EnumerateArray())
        {
            var scope = scopeNode.GetString() ?? "";
            if (!Patterns.TryGetValue(scope, out var pattern)) continue;
            foreach (var sheet in pattern.Sheets)
            {
                bool perLevel = scope is "column" or "beam" or "slab";
                foreach (var level in perLevel ? levelIds : new[] { "" })
                    sheets.Add(new { sheet_id = "S-" + (number++).ToString("000", CultureInfo.InvariantCulture), sheet_type = sheet, level_id = level });
            }
        }
        return new { status = "draft_sheet_register_created", generation_status = "not_generated", issue_for_construction = false, sheets };
    }

    public static object Build4DSchedule(string scheduleJson)
    {
        using var doc = JsonDocument.Parse(scheduleJson);
        var root = doc.RootElement;
        var activities = Child(root, "activities");
        if (activities.ValueKind != JsonValueKind.Array || activities.GetArrayLength() == 0)
            throw new InvalidOperationException("activities must be a non-empty array.");

        var byId = new Dictionary<string, JsonElement>(StringComparer.Ordinal);
        foreach (var activity in activities.EnumerateArray())
        {
            var id = Text(activity, "activity_id");
            if (string.IsNullOrWhiteSpace(id) || !byId.TryAdd(id, activity))
                throw new InvalidOperationException("Activity IDs must be unique and non-empty.");
        }

        var successors = byId.Keys.ToDictionary(x => x, _ => new List<string>(), StringComparer.Ordinal);
        var predecessorsById = new Dictionary<string, List<string>>(StringComparer.Ordinal);
        var indegree = new Dictionary<string, int>(StringComparer.Ordinal);
        foreach (var pair in byId)
        {
            var predecessors = Child(pair.Value, "predecessors");
            if (predecessors.ValueKind != JsonValueKind.Array)
                throw new InvalidOperationException(pair.Key + ": predecessors must be an array.");
            var seenPredecessors = new HashSet<string>(StringComparer.Ordinal);
            var parentIds = new List<string>();
            foreach (var predecessor in predecessors.EnumerateArray())
            {
                if (predecessor.ValueKind != JsonValueKind.String)
                    throw new InvalidOperationException(pair.Key + ": predecessor IDs must be strings.");
                var parent = predecessor.GetString() ?? "";
                if (!byId.ContainsKey(parent))
                    throw new InvalidOperationException("Unknown predecessor " + parent);
                if (parent == pair.Key || !seenPredecessors.Add(parent))
                    throw new InvalidOperationException(pair.Key + ": predecessor IDs must be unique and must not reference the activity itself.");
                parentIds.Add(parent);
                successors[parent].Add(pair.Key);
            }
            predecessorsById[pair.Key] = parentIds;
            indegree[pair.Key] = parentIds.Count;
        }

        var queue = new Queue<string>(indegree.Where(x => x.Value == 0).Select(x => x.Key));
        var order = new List<string>();
        while (queue.Count > 0)
        {
            var current = queue.Dequeue();
            order.Add(current);
            foreach (var child in successors[current])
                if (--indegree[child] == 0) queue.Enqueue(child);
        }
        if (order.Count != byId.Count)
            throw new InvalidOperationException("Construction dependencies contain a cycle.");

        var durations = new Dictionary<string, int>(StringComparer.Ordinal);
        var crewCountsById = new Dictionary<string, Dictionary<string, int>>(StringComparer.Ordinal);
        var equipmentIdsById = new Dictionary<string, List<string>>(StringComparer.Ordinal);
        var nativeElementIdsById = new Dictionary<string, List<string>>(StringComparer.Ordinal);
        var progressById = new Dictionary<string, double>(StringComparer.Ordinal);
        var progressUpdatedById = new Dictionary<string, string>(StringComparer.Ordinal);

        foreach (var pair in byId)
        {
            var activity = pair.Value;
            if (!Number(activity, "quantity", out var quantity) || quantity <= 0)
                throw new InvalidOperationException(pair.Key + ": quantity must be positive.");
            var productionRole = Text(activity, "production_role");
            if (!CrewRoles.Contains(productionRole))
                throw new InvalidOperationException(pair.Key + ": production_role must be a known crew role.");

            var crew = Child(activity, "crew_counts");
            if (crew.ValueKind != JsonValueKind.Object)
                throw new InvalidOperationException(pair.Key + ": crew_counts must be an object.");
            var productivity = Child(activity, "role_productivity_per_person_day");
            var productionCrew = Child(crew, productionRole);
            var rate = Child(productivity, productionRole);
            if (productionCrew.ValueKind != JsonValueKind.Number ||
                !productionCrew.TryGetInt32(out var count) || count < 1)
                throw new InvalidOperationException(pair.Key + ": selected production crew count must be positive.");
            if (rate.ValueKind != JsonValueKind.Number ||
                !rate.TryGetDouble(out var perPerson) || !double.IsFinite(perPerson) || perPerson <= 0)
                throw new InvalidOperationException(pair.Key + ": per-person productivity for production_role is required.");

            var crewCounts = new Dictionary<string, int>(StringComparer.Ordinal);
            foreach (var worker in crew.EnumerateObject())
            {
                if (!CrewRoles.Contains(worker.Name) || worker.Value.ValueKind != JsonValueKind.Number ||
                    !worker.Value.TryGetInt32(out var workerCount) || workerCount < 0)
                    throw new InvalidOperationException(pair.Key + ": invalid support worker role/count.");
                crewCounts[worker.Name] = workerCount;
            }
            crewCountsById[pair.Key] = crewCounts;

            var equipmentNode = Child(activity, "equipment_ids");
            if (equipmentNode.ValueKind != JsonValueKind.Array)
                throw new InvalidOperationException(pair.Key + ": equipment_ids must be an array.");
            var equipmentIds = new List<string>();
            var seenEquipment = new HashSet<string>(StringComparer.Ordinal);
            foreach (var item in equipmentNode.EnumerateArray())
            {
                var equipmentId = item.ValueKind == JsonValueKind.String ? item.GetString() ?? "" : "";
                if (string.IsNullOrWhiteSpace(equipmentId) || !seenEquipment.Add(equipmentId))
                    throw new InvalidOperationException(pair.Key + ": equipment IDs must be unique, non-empty strings.");
                equipmentIds.Add(equipmentId);
            }
            equipmentIdsById[pair.Key] = equipmentIds;

            var nativeNode = Child(activity, "native_element_ids");
            if (nativeNode.ValueKind != JsonValueKind.Array || nativeNode.GetArrayLength() == 0)
                throw new InvalidOperationException(pair.Key + ": at least one native_element_id is required for 4D binding.");
            var nativeIds = new List<string>();
            var seenNative = new HashSet<string>(StringComparer.Ordinal);
            foreach (var item in nativeNode.EnumerateArray())
            {
                var nativeId = item.ValueKind == JsonValueKind.String ? item.GetString() ?? "" : "";
                if (string.IsNullOrWhiteSpace(nativeId) || !seenNative.Add(nativeId))
                    throw new InvalidOperationException(pair.Key + ": native_element_ids must be unique, non-empty strings.");
                nativeIds.Add(nativeId);
            }
            nativeElementIdsById[pair.Key] = nativeIds;

            var progressNode = Child(activity, "progress_percent");
            var progress = 0.0;
            if (progressNode.ValueKind is not JsonValueKind.Undefined and not JsonValueKind.Null)
            {
                if (progressNode.ValueKind != JsonValueKind.Number ||
                    !progressNode.TryGetDouble(out progress) || !double.IsFinite(progress) ||
                    progress < 0 || progress > 100)
                    throw new InvalidOperationException(pair.Key + ": progress_percent must be between 0 and 100.");
            }
            var progressUpdated = Text(activity, "progress_updated_at_utc");
            if (progress > 0 && string.IsNullOrWhiteSpace(progressUpdated))
                throw new InvalidOperationException(pair.Key + ": non-zero progress requires progress_updated_at_utc.");
            if (!string.IsNullOrWhiteSpace(progressUpdated))
            {
                var explicitlyUtc = progressUpdated.EndsWith("Z", StringComparison.OrdinalIgnoreCase) ||
                                    progressUpdated.EndsWith("+00:00", StringComparison.Ordinal);
                if (!explicitlyUtc ||
                    !DateTimeOffset.TryParse(progressUpdated, CultureInfo.InvariantCulture, DateTimeStyles.None, out var parsedProgressTime) ||
                    parsedProgressTime.Offset != TimeSpan.Zero)
                    throw new InvalidOperationException(pair.Key + ": progress_updated_at_utc must be an explicit ISO 8601 UTC timestamp.");
            }
            progressById[pair.Key] = progress;
            progressUpdatedById[pair.Key] = progressUpdated;

            var rawDuration = Math.Ceiling(quantity / (count * perPerson));
            if (!double.IsFinite(rawDuration) || rawDuration < 1 || rawDuration > 100000)
                throw new InvalidOperationException(pair.Key + ": calculated duration must be between 1 and 100000 workdays.");
            durations[pair.Key] = (int)rawDuration;
        }

        var earlyStart = new Dictionary<string, int>(StringComparer.Ordinal);
        var earlyFinish = new Dictionary<string, int>(StringComparer.Ordinal);
        foreach (var id in order)
        {
            var parents = predecessorsById[id];
            var startDay = parents.Count == 0 ? 0 : parents.Max(parent => earlyFinish[parent]);
            earlyStart[id] = startDay;
            earlyFinish[id] = checked(startDay + durations[id]);
        }

        var cpmProjectFinish = earlyFinish.Values.Max();
        var lateStart = new Dictionary<string, int>(StringComparer.Ordinal);
        foreach (var id in order.AsEnumerable().Reverse())
        {
            var latestFinish = successors[id].Count == 0
                ? cpmProjectFinish
                : successors[id].Min(child => lateStart[child]);
            lateStart[id] = latestFinish - durations[id];
        }

        // Resource levelling is opt-in: no crew or plant availability is guessed.
        var availability = Child(root, "resource_availability");
        var resourceLevelingRequested = availability.ValueKind != JsonValueKind.Undefined &&
                                        availability.ValueKind != JsonValueKind.Null;
        var crewCapacities = new Dictionary<string, int>(StringComparer.Ordinal);
        var equipmentCapacities = new Dictionary<string, int>(StringComparer.Ordinal);
        if (resourceLevelingRequested)
        {
            if (availability.ValueKind != JsonValueKind.Object)
                throw new InvalidOperationException("resource_availability must be an object.");
            var crewCapacityNode = Child(availability, "crew_counts");
            var equipmentCapacityNode = Child(availability, "equipment_counts");
            if (crewCapacityNode.ValueKind != JsonValueKind.Object || equipmentCapacityNode.ValueKind != JsonValueKind.Object)
                throw new InvalidOperationException("resource_availability requires crew_counts and equipment_counts objects.");
            foreach (var cap in crewCapacityNode.EnumerateObject())
            {
                if (!CrewRoles.Contains(cap.Name) || cap.Value.ValueKind != JsonValueKind.Number ||
                    !cap.Value.TryGetInt32(out var capacity) || capacity < 0)
                    throw new InvalidOperationException("Invalid available crew capacity for " + cap.Name);
                crewCapacities[cap.Name] = capacity;
            }
            foreach (var cap in equipmentCapacityNode.EnumerateObject())
            {
                if (string.IsNullOrWhiteSpace(cap.Name) || cap.Value.ValueKind != JsonValueKind.Number ||
                    !cap.Value.TryGetInt32(out var capacity) || capacity < 0)
                    throw new InvalidOperationException("Invalid available equipment capacity for " + cap.Name);
                equipmentCapacities[cap.Name] = capacity;
            }

            foreach (var id in order)
            {
                foreach (var requirement in crewCountsById[id].Where(item => item.Value > 0))
                {
                    if (!crewCapacities.TryGetValue(requirement.Key, out var capacity))
                        throw new InvalidOperationException(id + ": no available crew capacity declared for " + requirement.Key);
                    if (requirement.Value > capacity)
                        throw new InvalidOperationException(id + ": requested " + requirement.Value + " " + requirement.Key +
                            " workers, but only " + capacity + " are available.");
                }
                foreach (var equipmentId in equipmentIdsById[id])
                {
                    if (!equipmentCapacities.TryGetValue(equipmentId, out var capacity) || capacity < 1)
                        throw new InvalidOperationException(id + ": equipment " + equipmentId + " has no available capacity.");
                }
            }
        }

        var scheduledStart = new Dictionary<string, int>(StringComparer.Ordinal);
        var scheduledFinish = new Dictionary<string, int>(StringComparer.Ordinal);
        if (!resourceLevelingRequested)
        {
            foreach (var id in order)
            {
                scheduledStart[id] = earlyStart[id];
                scheduledFinish[id] = earlyFinish[id];
            }
        }
        else
        {
            var workerUse = new Dictionary<(string Role, int Day), int>();
            var equipmentUse = new Dictionary<(string Id, int Day), int>();

            bool FitsResources(string activityId, int startDay)
            {
                var finishDay = checked(startDay + durations[activityId]);
                for (var day = startDay; day < finishDay; day++)
                {
                    foreach (var requirement in crewCountsById[activityId])
                    {
                        if (requirement.Value == 0) continue;
                        workerUse.TryGetValue((requirement.Key, day), out var usedCrew);
                        if (usedCrew + requirement.Value > crewCapacities[requirement.Key]) return false;
                    }
                    foreach (var equipmentId in equipmentIdsById[activityId])
                    {
                        equipmentUse.TryGetValue((equipmentId, day), out var usedEquipment);
                        if (usedEquipment + 1 > equipmentCapacities[equipmentId]) return false;
                    }
                }
                return true;
            }

            void ReserveResources(string activityId, int startDay)
            {
                var finishDay = checked(startDay + durations[activityId]);
                for (var day = startDay; day < finishDay; day++)
                {
                    foreach (var requirement in crewCountsById[activityId])
                    {
                        if (requirement.Value == 0) continue;
                        var key = (requirement.Key, day);
                        workerUse.TryGetValue(key, out var usedCrew);
                        workerUse[key] = usedCrew + requirement.Value;
                    }
                    foreach (var equipmentId in equipmentIdsById[activityId])
                    {
                        var key = (equipmentId, day);
                        equipmentUse.TryGetValue(key, out var usedEquipment);
                        equipmentUse[key] = usedEquipment + 1;
                    }
                }
            }

            foreach (var id in order)
            {
                var parents = predecessorsById[id];
                var earliest = parents.Count == 0 ? 0 : parents.Max(parent => scheduledFinish[parent]);
                var startDay = earliest;
                var searchDays = 0;
                while (!FitsResources(id, startDay))
                {
                    startDay = checked(startDay + 1);
                    if (++searchDays > 100000)
                        throw new InvalidOperationException(id + ": resource levelling could not find a feasible start within 100000 workdays.");
                }
                scheduledStart[id] = startDay;
                scheduledFinish[id] = checked(startDay + durations[id]);
                ReserveResources(id, startDay);
            }
        }

        var projectFinish = scheduledFinish.Values.Max();
        var output = order.Select(id => new
        {
            activity_id = id,
            name = Text(byId[id], "name"),
            start_workday = scheduledStart[id],
            finish_workday_exclusive = scheduledFinish[id],
            duration_workdays = durations[id],
            critical = earlyStart[id] == lateStart[id],
            resource_delay_workdays = scheduledStart[id] - earlyStart[id],
            production_role = Text(byId[id], "production_role"),
            crew_counts = Child(byId[id], "crew_counts").Clone(),
            equipment_ids = equipmentIdsById[id],
            native_element_ids = nativeElementIdsById[id],
            progress_percent = progressById[id],
            progress_status = progressById[id] >= 100 ? "complete" : progressById[id] > 0 ? "in_progress" : "not_started",
            progress_updated_at_utc = string.IsNullOrWhiteSpace(progressUpdatedById[id]) ? null : progressUpdatedById[id]
        }).ToArray();

        return new
        {
            status = "draft_cpm_schedule_created",
            workday_zero_based = true,
            project_finish_workday_exclusive = projectFinish,
            cpm_baseline_finish_workday_exclusive = cpmProjectFinish,
            resource_leveling = resourceLevelingRequested ? "capacity_limited_earliest_feasible_start" : "not_requested",
            resource_leveling_method = resourceLevelingRequested ? "topological_order_with_declared_daily_capacities" : "none",
            crew_change_recalculates_schedule = true,
            progress_source = "user_reported_activity_input",
            progress_is_not_inferred_from_planned_dates = true,
            activities = output,
            issue_for_construction = false
        };
    }
}
