from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CATALOGUE_PATH = ROOT / "architecture" / "sports-venues" / "space-programme.v1.json"
SCHEMA_PATH = ROOT / "schemas" / "nextai-sports-venue-space-programme.v1.schema.json"
SERVICE_PATH = ROOT / "apps" / "NextAI.McpServer" / "SportsVenueSpaceProgramCatalog.cs"
PROGRAM_PATH = ROOT / "apps" / "NextAI.McpServer" / "Program.cs"
PROJECT_PATH = ROOT / "apps" / "NextAI.McpServer" / "NextAI.McpServer.csproj"


class SportsVenueSpaceProgrammeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogue = json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"))
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.service = SERVICE_PATH.read_text(encoding="utf-8")
        cls.program = PROGRAM_PATH.read_text(encoding="utf-8")
        cls.project = PROJECT_PATH.read_text(encoding="utf-8")

    def test_catalogue_is_versioned_and_profiles_have_unique_ids(self):
        self.assertEqual(self.catalogue["schema_version"], "nextai.sports-venue-space-programme.v1")
        self.assertEqual(self.schema["properties"]["schema_version"]["const"], self.catalogue["schema_version"])
        self.assertEqual(self.catalogue["catalogue_status"], "partial_specialist_design_guideline_library")
        ids = [profile["profile_id"] for profile in self.catalogue["profiles"]]
        self.assertEqual(len(ids), 28)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(self.schema["properties"]["catalogue_status"]["const"],
                         self.catalogue["catalogue_status"])

    def test_catalogue_covers_the_major_stadium_user_groups_and_spaces(self):
        profiles = {item["profile_id"]: item for item in self.catalogue["profiles"]}
        required = {
            "stadium_public_arrival_plaza",
            "ticketing_and_security_screening",
            "spectator_concourse",
            "spectator_vomitory",
            "seating_stand_block",
            "accessible_spectator_viewing_platform",
            "spectator_toilet_block",
            "food_beverage_concession",
            "team_home_changing",
            "team_visitor_changing",
            "officials_changing",
            "players_tunnel",
            "first_aid_and_medical_room",
            "event_control_room",
            "security_control_room",
            "broadcast_control_room",
            "media_press_workroom",
            "pitch_maintenance_store",
            "waste_and_service_compound",
        }
        self.assertTrue(required.issubset(profiles))
        for profile in profiles.values():
            self.assertTrue(profile["user_groups"])
            self.assertGreaterEqual(len(profile["spatial_relationships"]), 80)
            self.assertGreaterEqual(len(profile["required_project_inputs"]), 80)
            self.assertFalse(profile["statutory"])
            self.assertEqual(profile["implementation_status"], "functional_programme_profile_only")

    def test_catalogue_does_not_smuggle_in_area_or_code_numbers(self):
        policy = self.catalogue["numeric_values_policy"].lower()
        self.assertIn("no room-area minima", policy)
        self.assertIn("no statutory", policy)
        self.assertIn("exact verified jurisdictional code basis", policy)
        for profile in self.catalogue["profiles"]:
            self.assertIn("no default area or clearance", profile["area_and_dimension_policy"].lower())

    def test_catalogue_is_embedded_and_available_as_local_mcp_tools(self):
        self.assertIn("sports-venue-space-programme.v1.json", self.project)
        self.assertIn("NextAI.McpServer.sports-venue-space-programme.v1.json", self.service)
        self.assertIn('name = "nextai.get_sports_venue_space_programme"', self.program)
        self.assertIn('name = "nextai.get_sports_venue_space_profile"', self.program)
        self.assertIn("SportsVenueSpaceProgramCatalog.GetCatalogue()", self.program)
        self.assertIn("SportsVenueSpaceProgramCatalog.GetProfile(", self.program)
        self.assertIn("For any sports_recreation project", self.program)


if __name__ == "__main__":
    unittest.main()
