from __future__ import annotations

import json
import unittest
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
CATALOGUE_PATH = ROOT / "architecture" / "design-languages" / "catalogue.v1.json"
SCHEMA_PATH = ROOT / "schemas" / "nextai-architectural-design-language-catalogue.v1.schema.json"
SERVICE_PATH = ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalDesignLanguageCatalog.cs"
PROGRAM_PATH = ROOT / "apps" / "NextAI.McpServer" / "Program.cs"
PROJECT_PATH = ROOT / "apps" / "NextAI.McpServer" / "NextAI.McpServer.csproj"


class ArchitecturalDesignLanguageCatalogueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogue = json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"))
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.service = SERVICE_PATH.read_text(encoding="utf-8")
        cls.program = PROGRAM_PATH.read_text(encoding="utf-8")
        cls.project = PROJECT_PATH.read_text(encoding="utf-8")

    def test_catalogue_is_versioned_open_world_and_schema_aligned(self):
        self.assertEqual(self.catalogue["schema_version"], "nextai.architectural-design-language-catalogue.v1")
        self.assertEqual(self.schema["$id"], self.catalogue["schema_version"])
        self.assertEqual(self.catalogue["catalogue_status"],
                         "source_backed_starter_lexicon_open_world_not_exhaustive")
        self.assertEqual(self.catalogue["profile_count"], 20)
        self.assertEqual(len(self.catalogue["profiles"]), 20)
        self.assertEqual(len({p["design_language_id"] for p in self.catalogue["profiles"]}), 12)
        self.assertIn("Any user-defined or hybrid language is valid",
                      self.catalogue["open_world_policy"])
        self.assertIn("A country is not an architectural style",
                      self.catalogue["location_policy"])

    def test_catalogue_has_global_and_user_defined_coverage(self):
        ids = {p["design_language_id"] for p in self.catalogue["profiles"]}
        self.assertTrue({
            "european_gothic",
            "european_baroque",
            "neoclassical",
            "islamic_regional_traditions",
            "hausa_compound_tradition",
            "yoruba_courtyard_compound",
            "swahili_coastal_traditions",
            "old_havana_colonial_ensemble",
            "cubanacan_tropical_neoexpressionism",
            "tropical_climate_responsive_design",
            "critical_regionalism",
            "open_user_defined_design_language",
            "chinese_classical_gardens",
            "japanese_wooden_architecture_and_gardens",
            "great_zimbabwe_stone_urban_tradition",
            "khmer_angkorian_architecture",
            "mughal_charbagh_architecture",
            "modernist_urbanism_brasilia",
            "bauhaus_modern_design",
            "mumbai_victorian_gothic_art_deco",
        }.issubset(ids))

    def test_profiles_have_cautions_and_citable_sources(self):
        for profile in self.catalogue["profiles"]:
            for field in (
                "geographic_and_temporal_scope",
                "spatial_organisation_cues",
                "form_and_composition_cues",
                "envelope_and_material_cues",
                "design_translation_guidance",
                "contextual_cautions",
            ):
                self.assertGreaterEqual(len(profile[field]), 40, profile["design_language_id"] + ":" + field)
            self.assertEqual(profile["profile_status"],
                             "reference_lexicon_only_not_validated_design_or_code_rule")
            for source in profile["sources"]:
                self.assertTrue(urlparse(source["url"]).scheme in {"http", "https"})
                self.assertTrue(source["publisher"])
                self.assertGreaterEqual(len(source["supports"]), 30)

    def test_catalogue_does_not_conflate_style_location_climate_and_code(self):
        for token in (
            "A country is not an architectural style",
            "not a sufficient climate dataset",
            "No material, span, dimension, code requirement",
        ):
            full_policy = " ".join((
                self.catalogue["open_world_policy"],
                self.catalogue["location_policy"],
                self.catalogue["performance_policy"],
            ))
            self.assertIn(token, full_policy)
        self.assertIn("never infer", " ".join(p["contextual_cautions"].lower()
                                               for p in self.catalogue["profiles"]))

    def test_local_mcp_retrieval_and_model_instructions_are_registered(self):
        self.assertIn("architectural-design-language-catalogue.v1.json", self.project)
        self.assertIn("NextAI.McpServer.architectural-design-language-catalogue.v1.json",
                      self.service)
        self.assertIn('name = "nextai.get_architectural_design_language_catalogue"', self.program)
        self.assertIn('name = "nextai.get_architectural_design_language_profile"', self.program)
        self.assertIn("ArchitecturalDesignLanguageCatalog.GetCatalogue()", self.program)
        self.assertIn("ArchitecturalDesignLanguageCatalog.GetProfile(", self.program)
        self.assertIn("never substitute the nearest catalogue label", self.program)
        self.assertIn("A country is not a style", self.program)


if __name__ == "__main__":
    unittest.main()
