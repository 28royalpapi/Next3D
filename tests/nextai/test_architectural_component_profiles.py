from __future__ import annotations

import json
import unittest
from pathlib import Path
from jsonschema import Draft202012Validator

ROOT=Path(__file__).resolve().parents[2]
CATALOGUE=ROOT/"architecture"/"components"/"architectural-component-profiles.v1.json"
SCHEMA=ROOT/"schemas"/"nextai-architectural-component-profile-catalogue.v1.schema.json"


class ArchitecturalComponentProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogue=json.loads(CATALOGUE.read_text(encoding="utf-8"))
        cls.schema=json.loads(SCHEMA.read_text(encoding="utf-8"))

    def test_component_profiles_conform_to_schema_and_have_unique_ids(self):
        Draft202012Validator.check_schema(self.schema)
        errors=sorted(Draft202012Validator(self.schema).iter_errors(self.catalogue),
                      key=lambda error:list(map(str,error.absolute_path)))
        self.assertEqual(errors,[], "\n".join(
            ".".join(map(str,error.absolute_path))+": "+error.message for error in errors))
        ids=[item["profile_id"] for item in self.catalogue["profiles"]]
        self.assertEqual(len(ids),len(set(ids)))
        self.assertEqual(self.catalogue["profile_count"],len(ids))
        self.assertGreaterEqual(len(ids),30)

    def test_component_categories_cover_architectural_construction(self):
        types={item["component_type"] for item in self.catalogue["profiles"]}
        self.assertEqual(types,{
            "wall_assembly","door","window","stair",
            "floor_build_up","roof","facade_system","ceiling_system",
            "furniture","kitchen_fixture","sanitary_fixture","laundry_fixture"
        })
        for category in types:
            self.assertTrue(any(item["component_type"]==category for item in self.catalogue["profiles"]))

    def test_wall_assemblies_declare_layers_dependencies_and_checks(self):
        walls=[item for item in self.catalogue["profiles"] if item["component_type"]=="wall_assembly"]
        self.assertGreaterEqual(len(walls),6)
        for wall in walls:
            self.assertTrue(wall["geometry"])
            self.assertTrue(wall["parameters"])
            self.assertTrue(wall["dependencies"])
            self.assertTrue(wall["quality_checks"])
            self.assertTrue(wall["unresolved"])
            if "layers" in wall:
                self.assertGreaterEqual(len(wall["layers"]),1)

    def test_door_and_window_profiles_are_hosted_by_stable_wall_and_opening_ids(self):
        for item in self.catalogue["profiles"]:
            if item["component_type"] not in {"door","window"}:
                continue
            parameters=set(item["parameters"])
            self.assertIn("host_wall_id",parameters,item["profile_id"])
            self.assertIn("opening_id",parameters,item["profile_id"])
            self.assertTrue(item["quality_checks"])

    def test_stair_profiles_require_levels_voids_and_geometric_checks(self):
        stairs=[item for item in self.catalogue["profiles"] if item["component_type"]=="stair"]
        self.assertGreaterEqual(len(stairs),4)
        for stair in stairs:
            params=set(stair["parameters"])
            self.assertIn("lower_level_id",params)
            self.assertIn("upper_level_id",params)
            self.assertIn("headroom",params)
            self.assertTrue(any("void" in value.lower() for value in params|set(stair["dependencies"])))
            self.assertTrue(stair["unresolved"])

    def test_profile_declared_clearance_rules_are_typed_and_source_keyed(self):
        profiles = {item["profile_id"]: item for item in self.catalogue["profiles"]}
        self.assertIn("coffee_table", profiles)
        self.assertIn("wardrobe_straight", profiles)
        rules = [
            rule
            for profile in profiles.values()
            for rule in profile.get("clearance_rules", [])
        ]
        self.assertGreaterEqual(len(rules), 2)
        rule_ids = [rule["rule_id"] for rule in rules]
        self.assertEqual(len(rule_ids), len(set(rule_ids)))
        for rule in rules:
            self.assertEqual(rule["relation"], "minimum_edge_to_edge")
            self.assertEqual(rule["guidance_status"], "draft_non_statutory")
            self.assertEqual(rule["missing_target_policy"], "warning_review_required")
            self.assertGreater(rule["minimum_clearance_mm"], 0)
            self.assertTrue(rule["basis_key"].startswith("preferred_access_clearances_mm."))
            self.assertTrue(set(rule["target_component_profile_ids"]).issubset(profiles))
        coffee = profiles["coffee_table"]["clearance_rules"][0]
        self.assertEqual(coffee["minimum_clearance_mm"], profiles["coffee_table"]["preferred_access_clearances_mm"]["sofa_edge"])
        self.assertIn("sofa_three_seater", coffee["target_component_profile_ids"])
        wardrobe = profiles["wardrobe_straight"]["clearance_rules"][0]
        self.assertEqual(wardrobe["minimum_clearance_mm"], profiles["wardrobe_straight"]["preferred_access_clearances_mm"]["operating_zone"])
        self.assertTrue(set(wardrobe["target_component_profile_ids"]).issubset(profiles))

    def test_component_profiles_do_not_invent_statutory_or_structural_values(self):
        for item in self.catalogue["profiles"]:
            self.assertFalse(item["statutory"])
            self.assertTrue(item["requires_project_confirmation"])
            self.assertEqual(item["status"],"draft_design_guideline")
        fire=[item for item in self.catalogue["profiles"] if item["profile_id"] in {"fire_door_set","fire_compartment_partition"}]
        for item in fire:
            self.assertTrue(item["unresolved"])
            self.assertFalse(any("minutes" in value.lower() and any(c.isdigit() for c in value) for value in item["unresolved"]))
        self.assertIn("structural sizing",self.catalogue["policy"].lower())


if __name__=="__main__":
    unittest.main(verbosity=2)
