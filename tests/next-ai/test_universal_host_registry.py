from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REGISTRY_PATH = ROOT / "adapters" / "host-registry" / "targets.v1.json"
MANIFEST_SCHEMA_PATH = ROOT / "schemas" / "next-ai-host-manifest.v1.schema.json"
ACTION_SCHEMA_PATH = ROOT / "schemas" / "next-ai-action-plan.v2.schema.json"


class UniversalHostRegistryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        cls.manifest_schema = json.loads(MANIFEST_SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.action_schema = json.loads(ACTION_SCHEMA_PATH.read_text(encoding="utf-8"))

    def test_initial_host_cohort_is_exactly_the_four_requested_applications(self):
        hosts = self.registry["external_targets"]
        self.assertEqual({item["host_id"] for item in hosts},
                         {"autocad", "revit", "freecad", "bimcraft"})
        self.assertEqual(len(hosts), 4)

    def test_all_four_hosts_are_windows_prototypes_not_released_support(self):
        for host in self.registry["external_targets"]:
            with self.subTest(host=host["host_id"]):
                self.assertEqual(host["integration"]["supported_operating_systems"], ["windows"])
                self.assertEqual(host["support_status"], "prototype")
                self.assertEqual(host["cohort"], "initial_external")

    def test_mechanical_parts_are_two_host_only_but_building_services_mep_uses_all_four(self):
        hosts = {item["host_id"]: item for item in self.registry["external_targets"]}
        self.assertEqual(
            self.registry["task_family_scope"]["mechanical_parts_machining"],
            ["autocad", "freecad"],
        )
        for host_id in ("autocad", "freecad"):
            with self.subTest(host=host_id):
                self.assertIn("mechanical_parts_machining", hosts[host_id]["supported_task_families"])
                self.assertIn("mechanical_parts_and_assemblies", hosts[host_id]["initial_capability_groups"])
        for host_id in ("revit", "bimcraft"):
            with self.subTest(host=host_id):
                self.assertIn("mechanical_parts_machining", hosts[host_id]["unsupported_task_families"])
                self.assertNotIn("mechanical_parts_machining", hosts[host_id]["supported_task_families"])
        for family in ("architecture", "mep_electrical", "mep_hvac_mechanical_services", "mep_plumbing"):
            with self.subTest(family=family):
                self.assertEqual(
                    self.registry["task_family_scope"][family],
                    ["autocad", "revit", "freecad", "bimcraft"],
                )

    def test_each_host_uses_its_native_integration_mechanism(self):
        hosts = {item["host_id"]: item for item in self.registry["external_targets"]}
        self.assertEqual(hosts["autocad"]["integration"]["mechanism"], "native_dotnet_addin")
        self.assertEqual(hosts["revit"]["integration"]["mechanism"], "native_dotnet_addin")
        self.assertEqual(hosts["freecad"]["integration"]["mechanism"], "native_python_addin")
        self.assertEqual(hosts["bimcraft"]["integration"]["mechanism"], "local_rpc_bridge")

    def test_freecad_is_standalone_and_distinct_from_internal_nextcad(self):
        external = {item["host_id"]: item for item in self.registry["external_targets"]}
        internal = {item["host_id"]: item for item in self.registry["existing_internal_hosts"]}
        self.assertIn("FreeCAD", external["freecad"]["product_name"])
        self.assertIn("NextCAD", internal["nextcad"]["product_name"])
        self.assertEqual(internal["nextcad"]["support_status"], "prototype")

    def test_non_windows_platforms_are_out_of_scope_for_initial_release(self):
        policy = self.registry["operating_system_strategy"]
        self.assertEqual(policy["initial_release"], ["windows"])
        self.assertEqual(set(policy["out_of_scope_until_after_initial_release"]), {"macos", "linux"})

    def test_host_ids_are_unique_across_external_and_internal_hosts(self):
        ids = [item["host_id"] for item in self.registry["external_targets"]]
        ids.extend(item["host_id"] for item in self.registry["existing_internal_hosts"])
        self.assertEqual(len(ids), len(set(ids)))

    def test_connector_manifest_contract_is_host_neutral(self):
        schema = self.manifest_schema
        self.assertEqual(schema["properties"]["family"]["enum"], ["cad", "bim"])
        languages = schema["properties"]["adapter"]["properties"]["language"]["enum"]
        for language in ("python", "csharp", "cpp", "rust"):
            self.assertIn(language, languages)
        unrestricted = schema["properties"]["safety"]["properties"]["unrestricted_code_execution"]
        self.assertIs(unrestricted.get("const"), False)
        self.assertIn(unrestricted.get("default", False), (False, None))

    def test_action_plan_v2_uses_host_id_not_two_application_enum(self):
        schema = self.action_schema
        self.assertIn("host", schema["required"])
        self.assertNotIn("application", schema["required"])
        self.assertNotIn("application", schema["properties"])
        self.assertIn("host_id", schema["properties"]["host"]["required"])
        self.assertEqual(schema["properties"]["schema_version"]["const"], "2.0.0")

    def test_v1_action_plan_remains_present_for_internal_compatibility(self):
        legacy = json.loads((ROOT / "schemas" / "next-ai-action-plan.v1.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(legacy["properties"]["schema_version"]["const"], "1.0.0")
        self.assertEqual(legacy["properties"]["application"]["enum"], ["nextcad", "nextbim"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
