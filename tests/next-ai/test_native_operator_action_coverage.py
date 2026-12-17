from __future__ import annotations

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DESIGNER = ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs"
AUTOCAD_EXECUTOR = ROOT / "adapters/autocad/NextAI.AutoCAD/NativeOperatorExecutor.cs"
REVT_EXECUTOR = ROOT / "adapters/revit/NextAI.Revit/RevitNativeOperatorExecutor.cs"
AUTOCAD_APP = ROOT / "adapters/autocad/NextAI.AutoCAD/NextAIExtension.cs"
REVIT_APP = ROOT / "adapters/revit/NextAI.Revit/NextAIApplication.cs"
AUTOCAD_OBSERVER = ROOT / "adapters/autocad/NextAI.AutoCAD/AutoCADWorkspaceObserver.cs"
REVIT_OBSERVER = ROOT / "adapters/revit/NextAI.Revit/RevitWorkspaceObserver.cs"
FREECAD_REGISTRY = ROOT / "adapters/nextcad-ai/NextAI/next_ai/tool_registry.py"
FREECAD_TOOLS = ROOT / "adapters/nextcad-ai/NextAI/next_ai/freecad_tools.py"
FREECAD_UI = ROOT / "adapters/nextcad-ai/NextAI/next_ai/ui.py"
FREECAD_OBSERVER = ROOT / "adapters/freecad/NextAIWorkbench/workspace_observer.py"
FREECAD_PANEL = ROOT / "adapters/freecad/NextAIWorkbench/nextai_panel.py"
BIMCRAFT_CLIENT = ROOT / "adapters/bimcraft/mcp_client.py"


def source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def between(text: str, start: str, end: str) -> str:
    start_at = text.index(start)
    end_at = text.index(end, start_at)
    return text[start_at:end_at]


class NativeOperatorActionCoverageTests(unittest.TestCase):
    """Static wiring tests; these do not replace compiling/running the host APIs."""

    @classmethod
    def setUpClass(cls):
        cls.designer = source(DESIGNER)
        cls.autocad_executor = source(AUTOCAD_EXECUTOR)
        cls.revit_executor = source(REVT_EXECUTOR)
        cls.autocad_app = source(AUTOCAD_APP)
        cls.revit_app = source(REVIT_APP)
        cls.autocad_observer = source(AUTOCAD_OBSERVER)
        cls.revit_observer = source(REVIT_OBSERVER)
        cls.freecad_registry = source(FREECAD_REGISTRY)
        cls.freecad_tools = source(FREECAD_TOOLS)
        cls.freecad_ui = source(FREECAD_UI)
        cls.freecad_observer = source(FREECAD_OBSERVER)
        cls.freecad_panel = source(FREECAD_PANEL)
        cls.bimcraft_client = source(BIMCRAFT_CLIENT)
        cls.tool_section = between(
            cls.designer,
            "private static string[] OperatorToolsForHost",
            "private static string NativeOperatorInstructions",
        )

    def tools_for(self, host: str) -> set[str]:
        return set(re.findall(r'"(' + re.escape(host) + r'\.[a-z_]+)"', self.tool_section))

    def executor_cases(self, text: str, host: str) -> set[str]:
        cases = set(re.findall(r'case "(' + re.escape(host) + r'\.[a-z_]+)"', text))
        cases.update(re.findall(r'firstOperatorTool == "(' + re.escape(host) + r'\.[a-z_]+)"', text))
        cases.update(re.findall(r'firstTool == "(' + re.escape(host) + r'\.[a-z_]+)"', text))
        return cases

    def test_every_autocad_chat_action_has_a_native_executor_and_advertised_capability(self):
        tools = self.tools_for("autocad")
        self.assertTrue(tools)
        self.assertEqual(tools, self.executor_cases(self.autocad_executor, "autocad"))
        advertised = set(re.findall(r'id = "(autocad\.[a-z_]+)"', self.autocad_app))
        self.assertTrue(tools.issubset(advertised))
        for tool in tools:
            self.assertIn(tool, self.designer)



    def test_autocad_operator_creates_native_3d_slab_wall_solids_and_openings(self):
        floorplan = source(ROOT / "adapters/autocad/NextAI.AutoCAD/FloorPlanBuilder.cs")
        self.assertIn("Build3DWallShell(", floorplan)
        self.assertIn("slab.CreateBox(spec.WidthMm, spec.DepthMm, slabThicknessMm)", floorplan)
        self.assertIn("wall.CreateBox(length, spec.WallThicknessMm, spec.WallHeightMm)", floorplan)
        self.assertIn("BooleanOperationType.BoolSubtract", floorplan)
        self.assertIn("opening.SillHeightMm + opening.HeightMm / 2.0", floorplan)
        self.assertIn("view.ViewDirection = new Vector3d(1, -1, 1).GetNormal()", floorplan)
        self.assertIn("document.Editor.SetCurrentView(view)", floorplan)
        self.assertIn('firstTool == "autocad.create_3d_wall_shell"', self.autocad_executor)
        self.assertIn("FloorPlanBuilder.Build3DWallShell(", self.autocad_executor)
        self.assertIn('"autocad.create_3d_wall_shell"', self.designer)
        self.assertIn('id = "autocad.create_3d_wall_shell"', self.autocad_app)

    def test_autocad_floorplan_preserves_and_dimensions_door_window_sizes(self):
        floorplan = source(ROOT / "adapters/autocad/NextAI.AutoCAD/FloorPlanBuilder.cs")
        self.assertIn("public double HeightMm { get; set; }", floorplan)
        self.assertIn("public double SillHeightMm { get; set; }", floorplan)
        self.assertIn("HeightMm = openingHeight", floorplan)
        self.assertIn("SillHeightMm = openingSillHeight", floorplan)
        self.assertIn('"NEXTAI-OPENING-DIMENSIONS"', floorplan)
        self.assertIn('"NEXTAI-OPENING-LABELS"', floorplan)
        self.assertIn("AddOpeningAnnotations", floorplan)
        self.assertIn("AddDimension(db, tr, modelSpace, created, measuredStart, measuredEnd, dimensionPoint, dimensionLayer)", floorplan)
        self.assertIn("opening.HeightMm", floorplan)
        self.assertIn("opening.SillHeightMm", floorplan)
        self.assertIn("new Arc(hinge, opening.WidthMm, arcStart, arcEnd)", floorplan)

    def test_revit_floor_profile_is_validated_and_placed_on_the_selected_level(self):
        self.assertIn("BoundaryValidation.IsValidHorizontalBoundary(profile)", self.revit_executor)
        self.assertIn("BuiltInParameter.FLOOR_HEIGHTABOVELEVEL_PARAM", self.revit_executor)
        self.assertIn("levelOffset.Set(0.0)", self.revit_executor)
        self.assertIn("new XYZ(ToInternal(xMm), ToInternal(yMm), 0)", self.revit_executor)

    def test_revit_ceiling_profile_is_validated_and_offset_from_the_selected_level(self):
        self.assertIn("BoundaryValidation.IsValidHorizontalBoundary(profile)", self.revit_executor)
        self.assertIn("Ceiling.Create(doc, profile, ceilingType.Id, level.Id)", self.revit_executor)
        self.assertIn("BuiltInParameter.CEILING_HEIGHTABOVELEVEL_PARAM", self.revit_executor)
        self.assertIn("offsetParameter.Set(ToInternal(offset))", self.revit_executor)
        self.assertIn("new XYZ(ToInternal(xMm), ToInternal(yMm), 0)", self.revit_executor)

    def test_revit_footprint_roof_is_native_and_uses_live_level_and_roof_type_catalogues(self):
        self.assertIn('"revit.create_roof"', self.designer)
        self.assertIn('case "revit.create_roof"', self.revit_executor)
        self.assertIn('doc.Create.NewFootPrintRoof(', self.revit_executor)
        self.assertIn('roof.set_DefinesSlope(modelCurve, true)', self.revit_executor)
        self.assertIn('roof.set_SlopeAngle(modelCurve, slopeRatio)', self.revit_executor)
        self.assertIn('roof_types = new FilteredElementCollector(doc).OfClass(typeof(RoofType))', self.revit_observer)
        self.assertIn('"roof_types"', self.designer)
        self.assertIn('new { id = "revit.create_roof", access = "create", status = "implemented" }', self.revit_app)
        self.assertIn('ValidateRevitCatalogueReference(workspace, "roof_types"', self.designer)
        self.assertIn('slope_edge_indices', self.designer)


    def test_revit_stairs_use_native_edit_scope_live_types_and_geometry_validation(self):
        self.assertIn('firstOperatorTool == "revit.create_stair"', self.revit_executor)
        self.assertIn("new StairsEditScope(doc,", self.revit_executor)
        self.assertIn("editScope.Start(baseLevel.Id, topLevel.Id)", self.revit_executor)
        self.assertIn("StairsRun.CreateStraightRun(", self.revit_executor)
        self.assertIn("stairs.DesiredRisersNumber = desiredRisers", self.revit_executor)
        self.assertIn("stairs.ActualRisersNumber != desiredRisers", self.revit_executor)
        self.assertIn("actualRiserHeightMm", self.revit_executor)
        self.assertIn("actualTreadDepthMm", self.revit_executor)
        self.assertIn("run.ActualRunWidth", self.revit_executor)
        self.assertIn('new { id = "revit.create_stair", access = "create", status = "implemented" }', self.revit_app)
        self.assertIn("stair_types = new FilteredElementCollector(doc).OfClass(typeof(StairsType))", self.revit_observer)
        self.assertIn('"revit.create_stair"', self.designer)
        self.assertIn('"stair_types"', self.designer)

    def test_revit_floor_creation_is_native_and_uses_live_level_and_floor_type_catalogues(self):
        self.assertIn('"revit.create_floor"', self.designer)
        self.assertIn('case "revit.create_floor"', self.revit_executor)
        self.assertIn("Floor.Create(doc, profile, floorType.Id, level.Id)", self.revit_executor)
        self.assertIn('floor_types = new FilteredElementCollector(doc).OfClass(typeof(FloorType))', self.revit_observer)
        self.assertIn('"floor_types"', self.designer)
        self.assertIn('new { id = "revit.create_floor", access = "create", status = "implemented" }', self.revit_app)

    def test_every_revit_chat_action_has_a_native_executor_and_advertised_capability(self):
        tools = self.tools_for("revit")
        self.assertTrue(tools)
        self.assertEqual(tools, self.executor_cases(self.revit_executor, "revit"))
        advertised = set(re.findall(r'id = "(revit\.[a-z_]+)"', self.revit_app))
        self.assertTrue(tools.issubset(advertised))
        for tool in tools:
            self.assertIn(tool, self.designer)

    def test_autocad_3d_sphere_torus_and_wedge_are_registered_validated_and_executed(self):
        for tool, method in (
            ("autocad.create_sphere", "CreateSphere(radius)"),
            ("autocad.create_torus", "CreateTorus(majorRadius, minorRadius)"),
            ("autocad.create_wedge", "CreateWedge(lengthX, lengthY, height)"),
        ):
            self.assertIn(f'"{tool}"', self.designer)
            self.assertIn(f'case "{tool}"', self.autocad_executor)
            self.assertIn(method, self.autocad_executor)
            self.assertIn(f'id = "{tool}", access = "create", status = "implemented"', self.autocad_app)

    def test_revit_native_ceiling_room_beam_and_column_operations_are_registered(self):
        for tool in (
            "revit.create_ceiling",
            "revit.create_room",
            "revit.create_beam",
            "revit.create_column",
        ):
            self.assertIn(f'"{tool}"', self.designer)
            self.assertIn(f'case "{tool}"', self.revit_executor)
            self.assertIn(f'id = "{tool}", access = "create", status = "implemented"', self.revit_app)
        self.assertIn("Ceiling.Create(doc,", self.revit_executor)
        self.assertIn("doc.Create.NewRoom(level, new UV(", self.revit_executor)
        self.assertIn("StructuralType.Beam", self.revit_executor)
        self.assertIn("StructuralType.Column", self.revit_executor)

    def test_revit_catalogue_publishes_ceiling_types_and_structural_families(self):
        for key in ("ceiling_types", "structural_symbols"):
            self.assertIn(key, self.revit_observer)
        self.assertIn('"beam"', self.revit_observer)
        self.assertIn('"column"', self.revit_observer)

    def test_autocad_3d_box_solid_is_registered_validated_and_executed_natively(self):
        self.assertIn('"autocad.create_box_solid"', self.designer)
        self.assertIn('case "autocad.create_box_solid"', self.autocad_executor)
        self.assertIn("CreateBox(lengthX, lengthY, height)", self.autocad_executor)
        self.assertIn("solid.TransformBy(Matrix3d.Displacement", self.autocad_executor)
        self.assertIn('new { id = "autocad.create_box_solid", access = "create", status = "implemented" }', self.autocad_app)
        self.assertIn("NeedNumber(args, \"length_x\"", self.designer)
        self.assertIn("NeedNumber(args, \"length_y\"", self.designer)
        self.assertIn("NeedNumber(args, \"height\"", self.designer)

    def test_autocad_standard_view_navigation_is_a_registered_validated_native_operation(self):
        tool = "autocad.set_standard_view"
        self.assertIn(f'"{tool}"', self.designer)
        self.assertIn(f'case "{tool}"', self.autocad_executor)
        self.assertIn(f'id = "{tool}", access = "modify", status = "implemented"', self.autocad_app)
        self.assertIn('Editor.SetCurrentView(view)', self.autocad_executor)
        self.assertIn('view.ViewDirection = direction', self.autocad_executor)
        self.assertIn('view.PerspectiveEnabled = false', self.autocad_executor)
        self.assertIn('viewName is not ("top" or "bottom" or "front" or "back" or "left" or "right" or "isometric")', self.designer)
        for view_name in ("top", "bottom", "front", "back", "left", "right", "isometric"):
            self.assertIn(f'"{view_name}"', self.designer)
            self.assertIn(f'"{view_name}"', self.autocad_executor)

    def test_autocad_executor_checks_the_approved_live_document_revision_before_writing(self):
        for required in (
            "PublishCurrentNow(document)",
            "observation_is_live",
            "workspace_sequence",
            "revision_hash",
            "model_revision_hash",
            "document_id",
            "StartTransaction",
        ):
            self.assertIn(required, self.autocad_executor)

    def test_revit_executor_checks_the_approved_live_document_revision_before_writing(self):
        for required in (
            "PublishCurrentNow(uiapp, expectedVersion)",
            "observation_is_live",
            "workspace_sequence",
            "model_revision_hash",
            "document_id",
            "transaction.Start()",
            "transaction.RollBack()",
        ):
            self.assertIn(required, self.revit_executor)

    def test_freecad_registered_write_tools_have_native_dispatch_implementations(self):
        names = set(re.findall(r'"name": "([a-zA-Z0-9_]+)"', self.freecad_registry))
        self.assertGreaterEqual(len(names), 30)
        read_only = {"inspect_document", "discover_capabilities"}
        write_tools = names - read_only
        missing = sorted(name for name in write_tools if f'"{name}"' not in self.freecad_tools)
        self.assertEqual(missing, [])
        self.assertIn("execute_approved_plan", self.freecad_registry)
        self.assertIn("allowed_tool_names", self.freecad_registry)
        self.assertIn("Approve Native Plan", self.freecad_ui)
        self.assertIn("execute_approved_plan", self.freecad_ui)

    def test_freecad_standalone_operator_uses_catalogue_and_revision_guarded_transaction(self):
        observer = source(FREECAD_OBSERVER)
        panel = source(FREECAD_PANEL)
        registry = source(FREECAD_REGISTRY)
        tools = source(FREECAD_TOOLS)
        self.assertIn("_native_tool_catalogue", observer)
        self.assertIn('"native_catalogue": _native_tool_catalogue()', observer)
        self.assertIn('"execute_operator_plan"', panel)
        self.assertIn("publisher.current()", panel)
        self.assertIn("model_revision_hash", panel)
        self.assertIn("tool_registry.execute_approved_plan", panel)
        self.assertIn("doc.openTransaction", tools)
        self.assertIn("doc.abortTransaction", tools)
        self.assertIn("allowed_tool_names", registry)

    def test_freecad_heartbeat_uses_the_same_three_part_version_as_workspace_snapshot(self):
        panel = source(FREECAD_PANEL)
        observer = source(FREECAD_OBSERVER)
        self.assertIn("App.Version()[:3]", panel)
        self.assertIn("self.App.Version()[:3]", observer)

    def test_freecad_live_observation_is_started_and_retried(self):
        self.assertIn("FreeCADWorkspaceObserver", self.freecad_panel)
        self.assertIn("observer.start()", self.freecad_panel)
        self.assertIn("QTimer", self.freecad_observer)
        self.assertIn("_next_registration_attempt", self.freecad_observer)
        self.assertIn("publish_if_changed", self.freecad_observer)

    def test_bimcraft_uses_live_catalogue_atomic_dry_run_and_continuous_observation(self):
        for required in (
            "list_commands()",
            "_command_ids(catalogue)",
            "build_atomic_command_script(steps, command_ids)",
            '"dry_run": True',
            '"dry_run": False',
            "if not approved:",
            "_workspace_observer_loop",
            "_request_lock",
            "document_identity_unavailable",
        ):
            self.assertIn(required, self.bimcraft_client)

    def test_observers_supply_the_live_catalogues_used_by_typed_operators(self):
        self.assertIn("block_definitions", self.autocad_observer)
        self.assertIn("native_catalogue", self.autocad_observer)
        for required in ("nativeCatalogue", "levels", "wall_types", "family_symbols", "OST_Doors", "OST_Windows"):
            self.assertIn(required, self.revit_observer)


if __name__ == "__main__":
    unittest.main()
