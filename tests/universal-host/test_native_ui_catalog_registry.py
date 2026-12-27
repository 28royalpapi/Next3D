from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "adapters" / "universal-host"
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))

from nextai_host_core import HostContractError, HostSessionRegistry  # noqa: E402


def hello(host_id: str = "autocad", native_ui_catalog=None, native_command_catalog=None):
    return {
        "host": {
            "host_id": host_id,
            "product_name": {
                "autocad": "AutoCAD",
                "revit": "Autodesk Revit",
                "freecad": "FreeCAD",
                "bimcraft": "BIMCraft",
            }[host_id],
            "application_version": "test-version",
            "adapter_id": host_id + "-test-adapter",
            "adapter_version": "1.0.0",
            "operating_system": "windows",
        },
        "capabilities": [
            {"id": host_id + ".inspect", "access": "observe", "status": "implemented"}
        ],
        "native_ui_catalog": native_ui_catalog,
        "native_command_catalog": native_command_catalog,
    }


class NativeUICatalogRegistryTests(unittest.TestCase):
    def test_live_ui_catalog_is_preserved_separately_from_executable_capabilities(self):
        catalog = {
            "schema_version": "1.0.0",
            "host_id": "autocad",
            "read_only": True,
            "actions_invoked": False,
            "discovery_source": {"read_only": True, "actions_invoked": False},
            "tabs": [{"title": "Home", "panels": [{"title": "Draw", "items": [{"text": "Line"}]}]}],
        }
        session = HostSessionRegistry().register(hello(native_ui_catalog=catalog))
        self.assertEqual(session["native_ui_catalog"], catalog)
        self.assertEqual(
            [item["id"] for item in session["capabilities"]],
            ["autocad.inspect"],
        )
        self.assertNotIn("autocad.line", [item["id"] for item in session["capabilities"]])

    def test_ui_catalog_must_match_active_host(self):
        catalog = {
            "host_id": "revit",
            "discovery_source": {"read_only": True, "actions_invoked": False},
        }
        with self.assertRaises(HostContractError):
            HostSessionRegistry().register(hello("autocad", native_ui_catalog=catalog))

    def test_ui_catalog_must_be_read_only_and_must_not_invoke_actions(self):
        for discovery in (
            {"read_only": False, "actions_invoked": False},
            {"read_only": True, "actions_invoked": True},
        ):
            with self.subTest(discovery=discovery):
                catalog = {"host_id": "autocad", "discovery_source": discovery}
                with self.assertRaises(HostContractError):
                    HostSessionRegistry().register(hello(native_ui_catalog=catalog))

    def test_live_native_command_catalog_is_preserved_without_becoming_a_capability(self):
        commands = [{"id": "PartDesign::Pad", "label": "Pad", "parameters": {"length": "Length"}}]
        session = HostSessionRegistry().register(
            hello("freecad", native_command_catalog=commands)
        )
        self.assertEqual(session["native_command_catalog"], commands)
        self.assertEqual(
            [item["id"] for item in session["capabilities"]],
            ["freecad.inspect"],
        )

    def test_invalid_native_command_catalog_type_is_rejected(self):
        with self.assertRaises(HostContractError):
            HostSessionRegistry().register(
                hello("bimcraft", native_command_catalog="not-a-catalogue")
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
