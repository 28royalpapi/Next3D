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

    def test_initial_external_cohort_has_five_cad_and_three_bim_hosts(self):
        hosts = self.registry["external_targets"]
        cad = [host for host in hosts if host["family"] == "cad"]
        bim = [host for host in hosts if host["family"] == "bim"]
        self.assertEqual(len(cad), 5)
        self.assertEqual(len(bim), 3)
        self.assertEqual(
            {host["host_id"] for host in cad},
            {"freecad", "autocad", "civil3d", "solidworks", "fusion360"},
        )
        self.assertEqual(
            {host["host_id"] for host in bim},
            {"revit", "archicad", "tekla"},
        )

    def test_all_initial_external_targets_are_windows_first_and_not_misreported_as_supported(self):
        for host in self.registry["external_targets"]:
            with self.subTest(host=host["host_id"]):
                self.assertEqual(host["integration"]["supported_operating_systems"], ["windows"])
                self.assertEqual(host["support_status"], "planned")
                self.assertEqual(host["cohort"], "initial_external")

    def test_freecad_is_a_standalone_windows_host_and_reuses_the_nextcad_lineage(self):
        freecad = next(host for host in self.registry["external_targets"] if host["host_id"] == "freecad")
        self.assertEqual(freecad["family"], "cad")
        self.assertEqual(freecad["integration"]["primary_adapter_language"], "python")
        self.assertEqual(freecad["integration"]["mechanism"], "native_python_addin")
        self.assertEqual(freecad["integration"]["supported_operating_systems"], ["windows"])
        self.assertIn("NextCAD/FreeCAD adapter core", freecad["integration"]["host_version_policy"])

    def test_non_windows_platforms_are_out_of_scope_for_initial_release(self):
        strategy = self.registry["operating_system_strategy"]
        self.assertEqual(strategy["initial_release"], ["windows"])
        self.assertEqual(set(strategy["out_of_scope_until_after_initial_release"]), {"macos", "linux"})
        for host in self.registry["external_targets"]:
            with self.subTest(host=host["host_id"]):
                self.assertEqual(host["integration"]["supported_operating_systems"], ["windows"])

    def test_host_ids_are_unique_across_external_and_internal_hosts(self):
        ids = [host["host_id"] for host in self.registry["external_targets"]]
        ids.extend(host["host_id"] for host in self.registry["existing_internal_hosts"])
        self.assertEqual(len(ids), len(set(ids)))

    def test_existing_internal_products_are_preserved_but_not_overstated(self):
        internal = {host["host_id"]: host for host in self.registry["existing_internal_hosts"]}
        self.assertIn("nextcad", internal)
        self.assertIn("nextbim", internal)
        self.assertEqual(internal["nextcad"]["support_status"], "prototype")
        self.assertEqual(internal["nextbim"]["support_status"], "prototype")

    def test_connector_manifest_contract_is_host_neutral(self):
        schema = self.manifest_schema
        self.assertEqual(schema["properties"]["family"]["enum"], ["cad", "bim"])
        self.assertIn("python", schema["properties"]["adapter"]["properties"]["language"]["enum"])
        self.assertIn("csharp", schema["properties"]["adapter"]["properties"]["language"]["enum"])
        self.assertIn("cpp", schema["properties"]["adapter"]["properties"]["language"]["enum"])
        self.assertIn("rust", schema["properties"]["adapter"]["properties"]["language"]["enum"])
        self.assertEqual(
            schema["properties"]["safety"]["properties"]["unrestricted_code_execution"]["const"],
            False,
        )

    def test_action_plan_v2_uses_host_id_not_two_application_enum(self):
        schema = self.action_schema
        self.assertIn("host", schema["required"])
        self.assertNotIn("application", schema["required"])
        self.assertNotIn("application", schema["properties"])
        self.assertIn("host_id", schema["properties"]["host"]["required"])
        self.assertEqual(schema["properties"]["schema_version"]["const"], "2.0.0")

    def test_v1_action_plan_remains_present_for_compatibility(self):
        legacy = json.loads(
            (ROOT / "schemas" / "next-ai-action-plan.v1.schema.json").read_text(encoding="utf-8")
        )
        self.assertEqual(legacy["properties"]["schema_version"]["const"], "1.0.0")
        self.assertEqual(legacy["properties"]["application"]["enum"], ["nextcad", "nextbim"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
