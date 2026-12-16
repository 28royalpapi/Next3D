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

    def test_native_building_tool_is_selected_and_dispatched_for_mansions_and_mep(self):
        names = {item["name"] for item in tool_registry.TOOLS}
        self.assertIn("create_building_model", names)
        selected = {item["name"] for item in tool_registry.select_tool_schemas(
            "Design a mansion on a 30 by 40 metre land plot with a ground-floor gym, "
            "a different upper floor, windows, plumbing, mechanical ducts and electrical conduits"
        )}
        self.assertIn("create_building_model", selected)
        source = (ROOT / "adapters/nextcad-ai/NextAI/next_ai/freecad_tools.py").read_text(encoding="utf-8")
        self.assertIn('if tool == "create_building_model":', source)
        self.assertIn("build_building_model(", source)
        self.assertIn("manage_transaction=False", source)

    def test_composite_builder_creates_native_architecture_openings_and_schematic_mep(self):
        contract = (ROOT / "adapters/universal-host/building_model_contract.py").read_text(encoding="utf-8")
        builder = (ROOT / "adapters/universal-host/building_model_builder.py").read_text(encoding="utf-8")
        for token in ("target_area_m2", "storeys", "site", "footprint", "mep_routes",
                      '"door"', '"window"', '"electrical"', '"mechanical"', '"plumbing"'):
            self.assertIn(token, contract)
        for token in ("Arch.makeWall", "Arch.makeSpace", "Arch.makeBuildingPart",
                      "Arch.makeWindow", "Arch.addComponents", "Arch.makePipe",
                      "NextAIRoomAreaM2", "m²", "_find_host_wall",
                      "NextAIValidationStatus", "manage_transaction"):
            self.assertIn(token, builder)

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

    def test_freecad_local_provider_uses_shared_model_endpoint(self):
        installer = (ROOT / "scripts/install-nextai-freecad-workbench.py").read_text(encoding="utf-8")
        self.assertIn("127.0.0.1:8001", installer)


if __name__ == "__main__":
    unittest.main(verbosity=2)
