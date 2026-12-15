from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
NEXTAI_PACKAGE = ROOT / "adapters" / "nextcad-ai" / "NextAI"
sys.path.insert(0, str(NEXTAI_PACKAGE))

from next_ai import tool_registry


class FreeCADAgentFloorPlanIntegrationTests(unittest.TestCase):
    def test_shared_freecad_agent_registers_and_selects_native_floor_plan_tool(self):
        tool = next((item for item in tool_registry.TOOLS
                     if item["name"] == "create_residential_floor_plan"), None)
        self.assertIsNotNone(tool)
        self.assertFalse(tool["read_only"])
        selected = tool_registry.select_tool_schemas("generate a residential building floor plan")
        self.assertIn("create_residential_floor_plan", {item["name"] for item in selected})

    def test_freecad_dispatch_routes_the_approved_floor_plan_tool(self):
        source = (NEXTAI_PACKAGE / "next_ai/freecad_tools.py").read_text(encoding="utf-8")
        floorplan = (NEXTAI_PACKAGE / "next_ai/floorplan.py").read_text(encoding="utf-8")
        for token in (
            'if tool == "create_residential_floor_plan"',
            "create_floor_plan(",
            "manage_transaction=False",
            "progress_callback=progress_callback",
        ):
            self.assertIn(token, source)
        for token in ("Arch.makeWall", "Arch.makeSpace", "Arch.makeBuildingPart", "Draft.make_text", "Draft.make_dimension"):
            self.assertIn(token, floorplan)

    def test_standalone_workbench_uses_the_same_reviewed_conversational_agent(self):
        panel = (ROOT / "adapters/freecad/NextAIWorkbench/nextai_panel.py").read_text(encoding="utf-8")
        installer = (ROOT / "scripts/install-nextai-freecad-workbench.py").read_text(encoding="utf-8")
        self.assertIn("from next_ai.ui import NextAIWidget", panel)
        self.assertIn('"next_ai"', installer)
        self.assertIn("knowledge_packs", installer)
        self.assertIn("universal_host_source = repo / \"adapters\" / \"universal-host\"", installer)
        self.assertIn('workbench_dest / "universal-host"', installer)
        self.assertIn("127.0.0.1:8001", installer)

    def test_freecad_reports_itself_as_a_distinct_host_identity(self):
        init_gui = (ROOT / "adapters/freecad/NextAIWorkbench/InitGui.py").read_text(encoding="utf-8")
        native_tools = (NEXTAI_PACKAGE / "next_ai/freecad_tools.py").read_text(encoding="utf-8")
        self.assertIn('NEXTAI_HOST_ID"] = "freecad"', init_gui)
        self.assertIn('"application": "FreeCAD"', native_tools)

    def test_bimcraft_local_provider_is_migrated_to_same_model_and_loopback_endpoint(self):
        migration = (ROOT / "scripts/fix-nextbim-local-provider-type.py").read_text(encoding="utf-8")
        for token in ('OLD_ENDPOINT = "127.0.0.1:11434"', 'NEW_ENDPOINT = "127.0.0.1:8001"',
                      'next3d-nextai', 'pub const URL: &str = "http://127.0.0.1:8001/v1/chat/completions";'):
            self.assertIn(token, migration)
        self.assertIn("No remote AI provider is contacted.", migration)
        self.assertIn("NEXT BIM LOCAL PROVIDER PASS", migration)

    def test_bimcraft_is_a_first_class_host_identity(self):
        host_core = (ROOT / "adapters/universal-host/nextai_host_core.py").read_text(encoding="utf-8")
        self.assertIn('"bimcraft": "BIMCraft"', host_core)


if __name__ == "__main__":
    unittest.main(verbosity=2)
