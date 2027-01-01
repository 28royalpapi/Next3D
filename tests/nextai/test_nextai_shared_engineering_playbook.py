from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHASE3 = ROOT / "training" / "nextai" / "operator_phase3"
MCP_PROGRAM = ROOT / "apps" / "NextAI.McpServer" / "Program.cs"
MCP_PROJECT = ROOT / "apps" / "NextAI.McpServer" / "NextAI.McpServer.csproj"
CATALOG = ROOT / "apps" / "NextAI.McpServer" / "EngineeringPlaybookCatalog.cs"


class SharedEngineeringPlaybookTests(unittest.TestCase):
    def test_every_discipline_playbook_is_installed_as_a_system_resource(self):
        cross = json.loads((PHASE3 / "NEXTAI_CROSS_DISCIPLINE_DRAWING_CURRICULUM.v1.json").read_text(encoding="utf-8"))
        structural = json.loads((PHASE3 / "NEXTAI_STRUCTURAL_PLANNING_CURRICULUM.v1.json").read_text(encoding="utf-8"))
        codes = json.loads((PHASE3 / "engineering_discipline_code_profiles.v1.json").read_text(encoding="utf-8"))
        native = json.loads((PHASE3 / "nested_native_tool_contracts.v1.json").read_text(encoding="utf-8"))

        self.assertIn("architecture", cross)
        self.assertIn("electrical", cross)
        self.assertIn("plumbing", cross)
        self.assertIn("hvac_mechanical_services", cross)
        self.assertIn("mechanical_components", cross)
        self.assertIn("shared_verification", cross)
        self.assertIn("local_model_responsibilities", structural)
        self.assertIn("external_model_responsibilities", structural)
        self.assertIn("supported_disciplines", codes)
        self.assertIn("contracts", native)
        self.assertIn("structural_code_profile_registry", CATALOG.read_text(encoding="utf-8"))
        structural_codes = json.loads((PHASE3 / "structural_code_profiles.v1.json").read_text(encoding="utf-8"))
        self.assertTrue(structural_codes["selection_policy"]["exact_edition_required"])
        method_library = json.loads((PHASE3 / "structural_calculation_method_library.v1.json").read_text(encoding="utf-8"))
        self.assertEqual(method_library["status"], "registry_initialized_no_verified_normative_method_packs")
        self.assertEqual(method_library["method_packs"], [])
        self.assertTrue(method_library["policy"]["no_method_pack_means_no_code_verified_calculation_claim"])
        method_schema = json.loads((PHASE3 / "structural_calculation_method_pack.v1.schema.json").read_text(encoding="utf-8"))
        self.assertIn("method_references", method_schema["required"])
        self.assertIn("equations", method_schema["required"])
        self.assertIn("tables", method_schema["required"])
        self.assertIn("applicability", method_schema["required"])
        self.assertIn("inputs", method_schema["required"])
        self.assertIn("load_combinations", method_schema["required"])
        self.assertIn("calculation_steps", method_schema["required"])
        self.assertIn("verification_examples", method_schema["required"])
        self.assertIn("reinforcement_outputs", method_schema["required"])
        self.assertIn("drawing_outputs", method_schema["required"])
        self.assertTrue(structural_codes["selection_policy"]["national_annex_required_when_applicable"])

    def test_mcp_resource_is_independent_of_model_weights_and_exposed_to_any_reasoner(self):
        source = CATALOG.read_text(encoding="utf-8")
        program = MCP_PROGRAM.read_text(encoding="utf-8")
        project = MCP_PROJECT.read_text(encoding="utf-8")
        self.assertIn("requires_nextai_model_weights = false", source)
        self.assertIn("reasoning_mode_independent = true", source)
        self.assertIn('"nextai.get_engineering_playbook" => EngineeringPlaybookCatalog.Get', program)
        self.assertIn('name = "nextai.get_engineering_playbook"', program)
        self.assertIn("external model", program.lower())
        for resource in (
            "NEXTAI_CROSS_DISCIPLINE_DRAWING_CURRICULUM.v1.json",
            "NEXTAI_STRUCTURAL_PLANNING_CURRICULUM.v1.json",
            "engineering_discipline_code_profiles.v1.json",
            "structural_code_profiles.v1.json",
            "nested_native_tool_contracts.v1.json",
        ):
            self.assertIn(resource, project)
            self.assertIn(resource, source)

    def test_slab_panel_behaviour_contract_is_next3d_owned_and_model_independent(self):
        program = MCP_PROGRAM.read_text(encoding="utf-8")
        contract = (ROOT / "apps" / "NextAI.McpServer" / "StructuralDesignContract.cs").read_text(encoding="utf-8")
        readme = (ROOT / "apps" / "NextAI.McpServer" / "README.md").read_text(encoding="utf-8")
        curriculum = json.loads((PHASE3 / "NEXTAI_STRUCTURAL_PLANNING_CURRICULUM.v1.json").read_text(encoding="utf-8"))
        self.assertIn('name = "nextai.classify_slab_panel_behaviour"', program)
        self.assertIn('"nextai.classify_slab_panel_behaviour" => StructuralDesignContract.ClassifySlabPanelBehaviour', program)
        self.assertIn('m_cantilever_root_negative', contract)
        self.assertIn('unsupported_topology', contract)
        self.assertIn('nextai.classify_slab_panel_behaviour', readme)
        self.assertTrue(any("classify each source-confirmed regular rectangular slab panel" in item
                            for item in curriculum["local_model_responsibilities"]))
        self.assertTrue(any("calculate only the moment regions" in item
                            for item in curriculum["external_model_responsibilities"]))
        self.assertIn("full code-method registry", curriculum["slab_panel_behaviour_classification"]["status"])
        structural_contract = (ROOT / "apps" / "NextAI.McpServer" / "StructuralDesignContract.cs").read_text(encoding="utf-8")
        self.assertIn("EngineeringPlaybookCatalog.ValidateStructuralCodeBasis(basis)", structural_contract)
        self.assertIn("ValidateStructuralCodeBasis", CATALOG.read_text(encoding="utf-8"))
        self.assertIn("code_source_sha256", CATALOG.read_text(encoding="utf-8"))

    def test_solid_flat_waffle_and_ribbed_slab_systems_have_separate_source_rules(self):
        contract = (ROOT / "apps" / "NextAI.McpServer" / "StructuralDesignContract.cs").read_text(encoding="utf-8")
        self.assertIn("ClassifySlabPanelDesignSystem", contract)
        self.assertIn("slab_system_type must be an explicit solid, flat, waffle or ribbed selection", contract)
        self.assertIn("column_strip_flexure", contract)
        self.assertIn("punching_shear", contract)
        self.assertIn("rib_layout_x", contract)
        self.assertIn("rib_layout_y", contract)
        self.assertIn("void_formers", contract)
        self.assertIn("primary_rib_direction", contract)
        self.assertIn("candidate slab_system_type differs from the source-confirmed project slab system", contract)

    def test_mcp_structural_brief_enforces_bungalow_and_upper_floor_slab_roles(self):
        contract = (ROOT / "apps" / "NextAI.McpServer" / "StructuralDesignContract.cs").read_text(encoding="utf-8")
        self.assertIn("storeys_above_ground", contract)
        self.assertIn("occupied_floor_level_ids", contract)
        self.assertIn("ground_bearing_slab", contract)
        self.assertIn("suspended_floor_slab", contract)
        self.assertIn("roof_slab", contract)
        self.assertIn("A bungalow must not invent an intermediate suspended floor slab.", contract)
        self.assertIn("Each occupied floor above ground must have a source-confirmed suspended floor slab", contract)
        self.assertIn("ground-bearing slab calculations require a dedicated ground/subgrade method", contract)
        self.assertIn("additional source-backed reference levels such as roof levels may also be present", contract)
        self.assertIn("roof_level_id must be a separate non-occupied native level", contract)
        self.assertIn("building_level_contract", contract)
        self.assertIn("slab_role_contract", contract)

    def test_structural_workflow_contract_uses_the_complete_installed_code_registry(self):
        contract = (ROOT / "apps" / "NextAI.McpServer" / "StructuralDesignContract.cs").read_text(encoding="utf-8")
        catalog = (ROOT / "apps" / "NextAI.McpServer" / "EngineeringPlaybookCatalog.cs").read_text(encoding="utf-8")
        registry = json.loads((PHASE3 / "structural_code_profiles.v1.json").read_text(encoding="utf-8"))
        self.assertIn("GetStructuralCodeProfileRegistry()", catalog)
        self.assertIn("GetStructuralCodeProfiles()", catalog)
        self.assertIn("EngineeringPlaybookCatalog.GetStructuralCodeProfiles()", contract)
        self.assertIn("code_profile_registry = EngineeringPlaybookCatalog.GetStructuralCodeProfileRegistry()", contract)
        self.assertNotIn('id = "eurocode2-2023"', contract)
        profile_ids = {item["id"] for item in registry["profiles"]}
        self.assertIn("uk-eurocode2-second-generation", profile_ids)
        self.assertIn("nigeria-project-selected-standard", profile_ids)
        self.assertIn("uk-bs8110-legacy", profile_ids)

    def test_member_design_route_registry_covers_column_beam_and_four_slab_systems(self):
        routes = json.loads((PHASE3 / "structural_member_design_routes.v1.json").read_text(encoding="utf-8"))
        column = routes["routes"]["column"]
        beam = routes["routes"]["beam"]
        slabs = routes["routes"]["slab"]["systems"]
        self.assertTrue(any("short or slender" in x for x in column["required_classifications"]))
        self.assertTrue(any("braced or unbraced" in x for x in column["required_classifications"]))
        self.assertTrue(any("uniaxial" in x or "biaxial" in x for x in column["required_classifications"]))
        self.assertTrue(any("sagging" in x for x in beam["required_classifications"]))
        self.assertTrue(any("hogging" in x for x in beam["required_classifications"]))
        self.assertTrue(any("torsion" in x for x in beam["required_analysis_effects"]))
        self.assertTrue(any("column strips and middle strips" in x for x in slabs["flat"]["required_classifications"]))
        self.assertTrue(any("punching" in x.lower() for x in slabs["flat"]["required_analysis_effects"]))
        self.assertTrue(any("topping" in x.lower() for x in slabs["waffle"]["required_source_inputs"]))
        self.assertTrue(any("rib" in x.lower() for x in slabs["waffle"]["required_analysis_effects"]))
        self.assertTrue(routes["policy"]["never_generate_or_assume_load_combination_factors"])

    def test_structural_member_candidates_are_bound_to_source_confirmed_native_inventory(self):
        contract = (ROOT / "apps" / "NextAI.McpServer" / "StructuralDesignContract.cs").read_text(encoding="utf-8")
        self.assertIn("project.structural_members", contract)
        self.assertIn("FindProjectStructuralMember", contract)
        self.assertIn("JsonEquivalent", contract)
        self.assertIn("model-invented columns/beams are not accepted", contract)
        self.assertIn("differs from the source-confirmed native project facts", contract)
        self.assertIn("candidate slab level_id differs from the source panel level", contract)

    def test_structural_method_library_lookup_binds_national_annex_edition_and_pack_hash(self):
        catalog = (ROOT / "apps" / "NextAI.McpServer" / "EngineeringPlaybookCatalog.cs").read_text(encoding="utf-8")
        start = catalog.index("public static object GetStructuralCalculationMethodLibrary")
        end = catalog.index("public static JsonElement GetStructuralCodeProfiles", start)
        lookup = catalog[start:end]
        self.assertIn('ReadString(basis, "standard_title") == ReadString(selectedProfile, "standard_title")', lookup)
        self.assertIn('ReadString(basis, "national_annex_edition") == annexEdition', lookup)
        self.assertIn("method_packs = matching", lookup)
        self.assertIn("method_pack_hashes = matching.Select(pack => new", lookup)
        self.assertIn("method_pack_sha256 = Convert.ToHexString", lookup)
        self.assertIn("SHA256.HashData(Encoding.UTF8.GetBytes(pack.GetRawText()))", lookup)

    def test_project_selected_code_profiles_require_concrete_title_edition_and_exact_pack_binding(self):
        catalog = (ROOT / "apps" / "NextAI.McpServer" / "EngineeringPlaybookCatalog.cs").read_text(encoding="utf-8")
        start = catalog.index("public static object GetStructuralCalculationMethodLibrary")
        end = catalog.index("public static JsonElement GetStructuralCodeProfiles", start)
        lookup = catalog[start:end]
        self.assertIn('bool projectSelectedEdition = registeredEdition.Contains("exact "', lookup)
        self.assertIn('bool projectSelectedTitle =', lookup)
        self.assertIn("concrete project/authority-selected standard title", lookup)
        self.assertIn('ReadString(basis, "standard_title") == requestedStandardTitle', lookup)
        self.assertIn('ReadString(basis, "national_annex_edition") == annexEdition', lookup)
        program = (ROOT / "apps" / "NextAI.McpServer" / "Program.cs").read_text(encoding="utf-8")
        self.assertIn('standard_title = new { type = "string", minLength = 1 }', program)
        self.assertIn('GetString(arguments, "standard_title")', program)

    def test_structural_candidate_gate_requires_clause_linked_check_and_factor_receipts(self):
        contract = (ROOT / "apps" / "NextAI.McpServer" / "StructuralDesignContract.cs").read_text(encoding="utf-8")
        self.assertIn("load_combination_factor_receipts", contract)
        self.assertIn("method_clause_reference", contract)
        self.assertIn("method_source_sha256", contract)
        self.assertIn("resistance_or_limit_value", contract)
        self.assertIn("utilization does not reconcile", contract)
        self.assertIn("FindAdmittedMethodPack", contract)
        self.assertIn("MethodCheckResolvesToPack", contract)
        self.assertIn("method_pack_sha256", contract)
        self.assertIn("method_reference_id", contract)
        self.assertIn("reported PASS source reference/hash does not match", contract)
        self.assertIn("no admitted verified normative method pack matches", contract)

    def test_column_action_classifier_is_next3d_owned_and_separates_concurrent_biaxial_from_uniaxial_envelopes(self):
        program = MCP_PROGRAM.read_text(encoding="utf-8")
        contract = (ROOT / "apps" / "NextAI.McpServer" / "StructuralDesignContract.cs").read_text(encoding="utf-8")
        route = json.loads((PHASE3 / "structural_member_design_routes.v1.json").read_text(encoding="utf-8"))
        self.assertIn('name = "nextai.classify_column_action_state"', program)
        self.assertIn('"nextai.classify_column_action_state" => StructuralDesignContract.ClassifyColumnActionState', program)
        self.assertIn("name = \"nextai.get_structural_calculation_method_library\"", program)
        self.assertIn("GetStructuralCalculationMethodLibrary", program)
        self.assertIn("simultaneousBiaxialCount", contract)
        self.assertIn("combination/section/station", contract)
        self.assertIn("One physical column and one reinforcement cage", contract)
        self.assertIn("selected-edition biaxial N-Mx-My interaction", " ".join(route["routes"]["column"]["required_design_checks"]))
        self.assertIn("global_frame_stability_analysis", contract)
        self.assertFalse("reinforcement_sizing_permitted = true" in contract)

    def test_beam_action_envelope_classifier_covers_continuity_sagging_hogging_shear_and_torsion(self):
        program = MCP_PROGRAM.read_text(encoding="utf-8")
        contract = (ROOT / "apps" / "NextAI.McpServer" / "StructuralDesignContract.cs").read_text(encoding="utf-8")
        route = json.loads((PHASE3 / "structural_member_design_routes.v1.json").read_text(encoding="utf-8"))
        self.assertIn('name = "nextai.classify_beam_action_envelope"', program)
        self.assertIn('"nextai.classify_beam_action_envelope" => StructuralDesignContract.ClassifyBeamActionEnvelope', program)
        for marker in ("sagging", "hogging", "shearCount", "torsionCount", "deflectionCount"):
            self.assertIn(marker, contract)
        self.assertIn("positive_sagging_negative_hogging", contract)
        self.assertIn("Continuous beam spans must share the same physical intermediate support ID", contract)
        groups = " ".join(route["routes"]["beam"]["required_reinforcement_groups"])
        self.assertIn("bottom longitudinal span reinforcement", groups)
        self.assertIn("top longitudinal support/hogging reinforcement", groups)
        self.assertFalse("reinforcement_sizing_permitted = true" in contract)

    def test_member_design_route_tool_is_exposed_and_read_only(self):
        program = MCP_PROGRAM.read_text(encoding="utf-8")
        catalog = CATALOG.read_text(encoding="utf-8")
        project = MCP_PROJECT.read_text(encoding="utf-8")
        self.assertIn('name = "nextai.get_structural_member_design_route"', program)
        self.assertIn("GetStructuralMemberDesignRoute", program)
        self.assertIn("GetStructuralMemberDesignRoute", catalog)
        self.assertIn("structural_member_design_routes.v1.json", project)
        self.assertIn("structural_calculation_method_library.v1.json", project)
        self.assertIn("StructuralCalculationMethodLibraryResource", catalog)
        self.assertIn("GetStructuralCalculationMethodLibrary", catalog)
        self.assertIn('name = "nextai.get_structural_calculation_method_library"', program)
        self.assertIn('"nextai.get_structural_calculation_method_library" =>', program)
        self.assertIn("structural_calculation_method_library", catalog)

    def test_structural_playbook_keeps_calculation_and_approval_with_external_roles(self):
        structural = json.loads((PHASE3 / "NEXTAI_STRUCTURAL_PLANNING_CURRICULUM.v1.json").read_text(encoding="utf-8"))
        local = " ".join(structural["local_model_responsibilities"]).lower()
        external = " ".join(structural["external_model_responsibilities"]).lower()
        self.assertIn("external calculation requests", local)
        self.assertIn("independent engineering review", local)
        self.assertIn("perform requested structural analysis/calculation", external)
        self.assertIn("never self-approve", external)
        self.assertIn("do not train it to calculate", structural["training_role"].lower())

    def test_architectural_playbook_preserves_hosted_opening_and_edit_invariants(self):
        cross = json.loads((PHASE3 / "NEXTAI_CROSS_DISCIPLINE_DRAWING_CURRICULUM.v1.json").read_text(encoding="utf-8"))
        architecture = cross["architecture"]
        self.assertIn("hosted openings remain attached to the intended wall", architecture["topology_invariants"])
        self.assertIn("resize_existing_window", architecture["editing_tasks"])
        self.assertIn("multiple independent source and native cues", architecture["recognition"]["rule"])


if __name__ == "__main__":
    unittest.main()
