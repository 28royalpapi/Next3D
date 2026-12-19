from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
NEXTAI_PACKAGE = ROOT / "adapters" / "nextcad-ai" / "NextAI"
sys.path.insert(0, str(NEXTAI_PACKAGE))
from next_ai import tool_registry


class FreeCADAgentFloorPlanIntegrationTests(unittest.TestCase):
    def test_shared_agent_exposes_reviewed_native_freecad_primitives(self):
        names = {item["name"] for item in tool_registry.TOOLS}
        self.assertIn("create_arch_wall", names)
        self.assertIn("create_part_box", names)
        self.assertIn("create_draft_wire", names)
        self.assertIn("create_model_schedule", names)

    def test_standalone_freecad_builder_uses_native_arch_objects_and_transaction(self):
        source = (ROOT / "adapters/freecad/NextAIWorkbench/floorplan_builder.py").read_text(encoding="utf-8")
        for token in ("validate_floor_plan", "Arch.makeWall", "Arch.makeSpace",
                      "Arch.makeBuildingPart", "Draft.make_text", "Draft.make_dimension"):
            self.assertIn(token, source)
        for token in ("doc.openTransaction", "doc.commitTransaction", "doc.abortTransaction",
                      "user_approved is not True"):
            self.assertIn(token, source)

    def test_standalone_workbench_uses_native_dock_and_reuses_local_agent(self):
        panel = (ROOT / "adapters/freecad/NextAIWorkbench/nextai_panel.py").read_text(encoding="utf-8")
        init_gui = (ROOT / "adapters/freecad/NextAIWorkbench/InitGui.py").read_text(encoding="utf-8")
        installer = (ROOT / "scripts/install-nextai-freecad-workbench.py").read_text(encoding="utf-8")
        self.assertIn("QDockWidget", panel)
        self.assertIn("from next_ai.ui import NextAIWidget", panel)
        self.assertIn("show_panel", init_gui)
        self.assertIn("universal_host_source = repo / \"adapters\" / \"universal-host\"", installer)
        self.assertIn('workbench_dest / "universal-host"', installer)
        self.assertIn('shared_ai_source / "response_parser.py"', installer)
        self.assertNotIn('shared_ai_source / "floorplan.py"', installer)

    def test_freecad_and_internal_nextcad_have_distinct_host_identity(self):
        init_gui = (ROOT / "adapters/freecad/NextAIWorkbench/InitGui.py").read_text(encoding="utf-8")
        adapter = (ROOT / "adapters/freecad/NextAIWorkbench/adapter.py").read_text(encoding="utf-8")
        self.assertIn('os.environ["NEXTAI_HOST_ID"] = "freecad"', init_gui)
        self.assertIn('os.environ.get("NEXTAI_HOST_ID", "freecad")', adapter)
        self.assertIn('product = "NextCAD" if host_id == "nextcad" else "FreeCAD"', adapter)
        self.assertIn("resolve_freecad(version, embedded_python)", adapter)

    def test_freecad_consumes_standalone_approved_handoff_and_writes_native_receipt(self):
        panel = (ROOT / "adapters/freecad/NextAIWorkbench/nextai_panel.py").read_text(encoding="utf-8")
        for token in ("write_connector_status", "claim_next_floor_plan", "build_floor_plan",
                      "complete_floor_plan", "geometry_validation", "native_objects"):
            self.assertIn(token, panel)


    def test_freecad_handoff_dispatches_approved_multistorey_buildings(self):
        panel = (ROOT / "adapters/freecad/NextAIWorkbench/nextai_panel.py").read_text(encoding="utf-8")
        handoff = (ROOT / "adapters/universal-host/host_handoff.py").read_text(encoding="utf-8")
        builder = (ROOT / "adapters/freecad/NextAIWorkbench/floorplan_builder.py").read_text(encoding="utf-8")
        self.assertIn("publish_approved_multistorey_building", handoff)
        self.assertIn("create_multistorey_building", handoff)
        for operation in (
            "create_floor_plan", "create_multistorey_building",
            "create_multistorey_mep_sheets", "execute_operator_plan",
        ):
            self.assertIn(operation, panel)
        self.assertIn("claim_next_floor_plan(", panel)
        self.assertIn("build_multistorey_building(", panel)
        self.assertIn("stair_objects", panel)
        self.assertIn("assemble_level_stack", builder)
    def test_shared_freecad_agent_exposes_approved_architectural_floorplan_queue(self):
        item = next((entry for entry in tool_registry.TOOLS
                     if entry["name"] == "queue_architectural_floor_plan"), None)
        self.assertIsNotNone(item)
        self.assertEqual(item["parameters"]["required"], ["floor_plan"])
        plan = item["parameters"]["properties"]["floor_plan"]
        self.assertEqual(plan["properties"]["rooms"]["maxItems"], 500)
        self.assertIn("openings", plan["properties"])
        self.assertEqual(plan["properties"]["openings"]["type"], "array")
        self.assertLessEqual(plan["properties"]["openings"]["maxItems"], 120)
        source = (ROOT / "adapters/nextcad-ai/NextAI/next_ai/freecad_tools.py").read_text(encoding="utf-8")
        self.assertIn('if tool == "queue_architectural_floor_plan":', source)
        self.assertIn("publish_approved_floor_plan", source)
        prompt = (ROOT / "adapters/nextcad-ai/NextAI/next_ai/ui.py").read_text(encoding="utf-8")
        self.assertIn("ARCHITECTURAL BUILDING INTERVIEW", prompt)
        self.assertIn("grid-based briefs", prompt)

    def test_shared_freecad_agent_exposes_the_native_multistorey_operation(self):
        item = next((entry for entry in tool_registry.TOOLS
                     if entry["name"] == "queue_multistorey_building"), None)
        self.assertIsNotNone(item)
        schema = item["parameters"]
        self.assertIn("building_spec", schema["required"])
        building = schema["properties"]["building_spec"]
        self.assertEqual(building["required"], ["plot", "levels", "staircases"])
        self.assertIn("roof", building["properties"])
        self.assertNotIn("roof", building["required"])
        self.assertEqual(building["properties"]["levels"]["maxItems"], 100)
        stair = building["properties"]["staircases"]["items"]["properties"]["type"]
        self.assertEqual(set(stair["enum"]), {"straight", "dog_leg", "half_turn"})
        source = (ROOT / "adapters/nextcad-ai/NextAI/next_ai/freecad_tools.py").read_text(encoding="utf-8")
        self.assertIn('if tool == "queue_multistorey_building":', source)
        self.assertIn("publish_approved_multistorey_building", source)
    def test_freecad_local_provider_uses_shared_model_endpoint(self):
        installer = (ROOT / "scripts/install-nextai-freecad-workbench.py").read_text(encoding="utf-8")
        self.assertIn("127.0.0.1:8001", installer)

    def test_freecad_native_mep_writer_preserves_schematic_only_guard_and_native_groups(self):
        source = (ROOT / "adapters/freecad/NextAIWorkbench/mep_native_builder.py").read_text(encoding="utf-8")
        for token in ("build_native_mep_schematic", "App::DocumentObjectGroup",
                      "Draft.make_wire", "Part.makeCircle",
                      "engineering_validation", "not_performed",
                      "construction_approved", "False",
                      "user_approved is not True"):
            self.assertIn(token, source)
        panel = (ROOT / "adapters/freecad/NextAIWorkbench/nextai_panel.py").read_text(encoding="utf-8")
        self.assertIn("mep_approved_by_user", panel)
        self.assertIn("build_native_mep_schematic", panel)
        self.assertIn("native_mep_receipt", panel)


if __name__ == "__main__":
    unittest.main(verbosity=2)
