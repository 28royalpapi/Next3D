from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
UNIVERSAL = ROOT / "adapters" / "universal-host"
if str(UNIVERSAL) not in sys.path:
    sys.path.insert(0, str(UNIVERSAL))

from area_aware_floorplan_solver import FloorplanSolveError, solve_floorplan  # noqa: E402


CATALOGUE = ROOT / "architecture" / "space-program" / "residential-and-workplace-room-profiles.v1.json"
SCHEMA = ROOT / "schemas" / "nextai-architectural-space-profile-catalogue.v1.schema.json"


class ArchitecturalSpaceProgramCatalogueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8"))
        cls.schema = json.loads(SCHEMA.read_text(encoding="utf-8"))

    def test_profile_catalogue_conforms_to_schema_and_has_unique_ids(self):
        Draft202012Validator.check_schema(self.schema)
        errors = sorted(Draft202012Validator(self.schema).iter_errors(self.catalogue),
                        key=lambda error: list(map(str, error.absolute_path)))
        self.assertEqual(errors, [], "\n".join(error.message for error in errors))
        profiles = self.catalogue["profiles"]
        self.assertEqual(self.catalogue["profile_count"], len(profiles))
        ids = [profile["profile_id"] for profile in profiles]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(profiles), 20)

    def test_suggested_areas_are_draft_non_statutory_and_confirmation_required(self):
        self.assertIn("not statutory", self.catalogue["area_values_policy"].lower())
        for profile in self.catalogue["profiles"]:
            self.assertFalse(profile["statutory"])
            self.assertTrue(profile["requires_project_confirmation"])
            self.assertEqual(profile["status"], "draft_design_guideline")
            area = profile["default_target_area_m2"]
            band = profile["recommended_area_range_m2"]
            if area is not None:
                self.assertGreater(area, 0)
                self.assertIsNotNone(band)
                self.assertLessEqual(band[0], area)
                self.assertGreaterEqual(band[1], area)

    def test_runtime_resolver_implementation_enforces_area_and_adjacency_constraints(self):
        source = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalSpaceProgramCatalog.cs").read_text(encoding="utf-8")
        self.assertIn("requestedMinimum", source)
        self.assertIn("requestedMaximum", source)
        self.assertIn("requested adjacent space", source)
        self.assertIn("RECIPROCAL_ADJACENCY_REQUESTED", source)
        self.assertIn("must be separated from", source)
        self.assertIn("requested_relationship_checks", source)

    def test_required_relationship_roles_are_typed_and_resolve_to_allowed_profiles(self):
        profiles = {profile["profile_id"] for profile in self.catalogue["profiles"]}
        roles = self.catalogue["relationship_roles"]
        self.assertIn("served_bedroom", roles)
        role = roles["served_bedroom"]
        self.assertEqual(role["relationship_type"], "serves")
        self.assertEqual(role["source_reference_property"], "ensuite_for_room_id")
        self.assertTrue(set(role["allowed_target_profile_ids"]).issubset(profiles))
        ensuite = next(profile for profile in self.catalogue["profiles"]
                       if profile["profile_id"] == "ensuite_bathroom")
        self.assertIn("served_bedroom", ensuite["relationships"]["must"])
        source = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalSpaceProgramCatalog.cs").read_text(encoding="utf-8")
        self.assertIn("relationshipRoles.TryGetProperty", source)
        self.assertIn("INCOMPATIBLE_TARGET_PROFILE", source)
        self.assertIn("REQUIRED_RELATIONSHIP_RESOLVED", source)

    def test_fitness_room_profile_and_typed_reserve_catalogue_are_data_driven(self):
        fitness = next(profile for profile in self.catalogue["profiles"]
                       if profile["profile_id"] == "fitness_room")
        self.assertIn("gym", fitness["aliases"])
        self.assertTrue(any("manufacturer" in item.lower() for item in fitness["layout_guidance"]))
        self.assertTrue(any("structural" in item.lower() for item in fitness["layout_guidance"]))
        reserve_profiles = {item["profile_id"]: item for item in self.catalogue["reserve_profiles"]}
        self.assertIn("vertical_circulation_core", reserve_profiles)
        self.assertIn("circulation_zone", reserve_profiles)
        self.assertIn("service_and_shaft_zone", reserve_profiles)
        distributed = {item["category_id"]: item for item in self.catalogue["distributed_reserve_categories"]}
        self.assertIn("wall_partition_allowance", distributed)
        self.assertIn("structural_coordination_allowance", distributed)
        self.assertIn("walls_and_structure", distributed["wall_and_structure_allowance"]["aliases"])

    def test_profile_catalogue_has_unique_ids_and_resolvable_relationship_targets(self):
        profiles = self.catalogue["profiles"]
        ids = {profile["profile_id"] for profile in profiles}
        self.assertEqual(self.catalogue["profile_count"], len(profiles))
        self.assertEqual(len(ids), len(profiles))
        aliases = [alias.casefold() for profile in profiles for alias in profile["aliases"]]
        self.assertEqual(len(aliases), len(set(aliases)))
        relationship_roles = set(self.catalogue.get("relationship_roles", {}))
        for profile in profiles:
            relationships = profile["relationships"]
            for relationship_name in ("must", "preferred", "separate_from"):
                for target_profile_id in relationships.get(relationship_name, []):
                    allowed_targets = ids | relationship_roles if relationship_name == "must" else ids
                    self.assertIn(target_profile_id, allowed_targets,
                                  f"{profile['profile_id']} references unknown {relationship_name} profile/role {target_profile_id}")
            self.assertEqual(profile["status"], "draft_design_guideline")
            self.assertFalse(profile["statutory"])
            self.assertTrue(profile["requires_project_confirmation"])

    def test_room_solver_has_no_generic_room_or_reserve_aspect_fallbacks(self):
        source = (UNIVERSAL / "area_aware_floorplan_solver.py").read_text(encoding="utf-8")
        self.assertNotIn("SPATIAL_RESERVE_ASPECTS", source)
        self.assertNotIn("DISTRIBUTED_RESERVE_TOKENS", source)
        self.assertIn("_resolve_reserve_definition", source)
        self.assertIn("no generic default is invented", source)
        self.assertIn("no registered Next3D reserve profile/category", source)

    def test_master_bedroom_profile_supplies_rich_guidance_and_proposed_area(self):
        result = solve_floorplan({
            "floor_plate": {"width_mm": 10000, "depth_mm": 10000},
            "entry_room_id": "master",
            "entry_side": "south",
            "room_program": [
                {"id": "master", "name": "Master Bedroom", "profile_id": "master_bedroom"}
            ],
        })
        self.assertEqual(result["room_profile_catalogue_version"],
                         "nextai.architectural-space-program-catalogue.v1")
        room = next(item for item in result["placements"] if item["id"] == "master")
        self.assertAlmostEqual(room["target_area_m2"], 21.0, places=3)
        self.assertEqual(room["target_area_source"], "next3d_draft_profile_suggestion_unconfirmed")
        self.assertEqual(room["room_profile_id"], "master_bedroom")
        self.assertIn("king_or_queen_bed", room["furniture_equipment"])
        self.assertIn("wardrobe_operating_zone", [item["item"] for item in room["clearance_targets"]])
        self.assertTrue(room["layout_guidance"])
        self.assertTrue(result["room_profile_area_defaults_are_unconfirmed_guidance"])
        self.assertFalse(result["external_cad_bim_execution"])

    def test_explicit_area_overrides_profile_default_and_out_of_band_is_only_a_warning(self):
        result = solve_floorplan({
            "floor_plate": {"width_mm": 8000, "depth_mm": 8000},
            "entry_room_id": "master",
            "entry_side": "south",
            "room_program": [
                {"id": "master", "name": "Master Bedroom", "profile_id": "master_bedroom",
                 "target_area_m2": 28.0}
            ],
        })
        room = next(item for item in result["placements"] if item["id"] == "master")
        self.assertAlmostEqual(room["target_area_m2"], 28.0)
        self.assertEqual(room["target_area_source"], "user_supplied_target")
        self.assertIsNotNone(room["area_guideline_warning"])
        self.assertTrue(result["room_profile_guideline_warnings"])

    def test_profile_aliases_resolve_without_name_substring_heuristics(self):
        result = solve_floorplan({
            "floor_plate": {"width_mm": 10000, "depth_mm": 8000},
            "entry_room_id": "bath",
            "entry_side": "south",
            "room_program": [
                {"id": "bath", "name": "Family Bathroom", "room_type": "bathroom"}
            ],
        })
        room = next(item for item in result["placements"] if item["id"] == "bath")
        self.assertEqual(room["room_profile_id"], "shared_bathroom")
        self.assertIn("wc", room["furniture_equipment"])
        self.assertTrue(room["service_requirements"])

    def test_corridor_profile_requires_route_or_explicit_area_instead_of_inventing_one(self):
        with self.assertRaisesRegex(FloorplanSolveError, "no Next3D profile default"):
            solve_floorplan({
                "floor_plate": {"width_mm": 10000, "depth_mm": 8000},
                "entry_room_id": "corridor",
                "entry_side": "south",
                "room_program": [
                    {"id": "corridor", "name": "Main Corridor", "profile_id": "corridor"}
                ],
            })


if __name__ == "__main__":
    unittest.main(verbosity=2)
