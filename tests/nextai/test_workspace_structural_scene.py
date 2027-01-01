from __future__ import annotations

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/WorkspaceStructuralSceneStore.cs"
STRUCTURAL_CONTRACT = ROOT / "apps/NextAI.McpServer/StructuralDesignContract.cs"
MCP = ROOT / "apps/NextAI.McpServer/Program.cs"
WINDOW = ROOT / "apps/NextAI.Desktop/MainWindow.xaml.cs"
XAML = ROOT / "apps/NextAI.Desktop/MainWindow.xaml"
DESKTOP_README = ROOT / "apps/NextAI.Desktop/README.md"


class WorkspaceStructuralSceneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = STORE.read_text(encoding="utf-8")
        cls.contract = STRUCTURAL_CONTRACT.read_text(encoding="utf-8")
        cls.mcp = MCP.read_text(encoding="utf-8")
        cls.window = WINDOW.read_text(encoding="utf-8")
        cls.xaml = XAML.read_text(encoding="utf-8")
        cls.readme = DESKTOP_README.read_text(encoding="utf-8")

    def test_scene_is_separate_from_host_geometry_and_persisted_under_workspace_root(self):
        self.assertIn('Path.Combine(HostHandoffStore.RootDirectory, "workspace", "structural-scene.json")', self.store)
        self.assertIn("ReceiptSchemaVersion", self.store)
        self.assertIn("scene_sha256", self.store)
        self.assertIn("Sha256(sceneJson)", self.store)
        self.assertIn("File.Replace(temporary, path, null, true)", self.store)
        self.assertIn("File.Move(temporary, path)", self.store)
        self.assertIn("static class WorkspaceStructuralSceneStore", self.store)

    def test_store_requires_source_bound_draft_and_forbids_approval_or_native_mutation(self):
        for rule in (
            "workspace_structural_drawing_intent_prepared",
            "nextai.workspace-structural-drawing-intent.v1",
            "nextai_standalone_workspace",
            "source_candidate_sha256",
            "source_project_document_sha256",
            "workspace_output_permitted",
            "native_mutation_permitted",
            "native_host_execution_available",
            "engineering_design_approved",
            "issue_for_construction",
            "workspace_review_required",
        ):
            self.assertIn(rule, self.store)
        self.assertIn("ValidateDrawingIntent(intent)", self.store)
        self.assertIn("ValidatePersistedScene(sceneDocument.RootElement)", self.store)

    def test_scene_has_bounded_finite_3d_bar_geometry_only(self):
        self.assertIn("MaximumMembers = 5000", self.store)
        self.assertIn("MaximumBarPaths = 20000", self.store)
        self.assertIn("MaximumVerticesPerBar = 4096", self.store)
        self.assertIn("MaximumTotalVertices = 200000", self.store)
        self.assertIn('Text(shape, "representation") != "3d_centerline_mm"', self.store)
        self.assertIn("vertex.GetArrayLength() != 3", self.store)
        self.assertIn("double.IsNaN(n) || double.IsInfinity(n)", self.store)
        self.assertIn("memberIds.Contains(memberId)", self.store)

    def test_candidate_without_optional_reinforcement_group_does_not_crash_drawing_intent_preparation(self):
        self.assertIn('var reinforcementGroups = Child(Child(member, "reinforcement"), "bar_groups");', self.contract)
        self.assertIn("if (reinforcementGroups.ValueKind == JsonValueKind.Array)", self.contract)

    def test_mcp_publication_revalidates_candidate_before_local_storage(self):
        for tool in (
            "nextai.workspace_structural_scene_status",
            "nextai.publish_workspace_structural_scene",
            "nextai.clear_workspace_structural_scene",
        ):
            self.assertIn(tool, self.mcp)
        self.assertIn("StructuralDesignContract.PrepareWorkspaceDrawingIntent(briefJson, candidateJson)", self.mcp)
        self.assertIn("WorkspaceStructuralSceneStore.Publish(drawingIntentJson)", self.mcp)
        self.assertIn("Only when nextai.prepare_structural_drawing_intent returns workspace_structural_drawing_intent_prepared", self.mcp)
        self.assertIn("Never invent missing beam/column placements", self.mcp)
        self.assertIn("WorkspaceStructuralSceneStore.Status()", self.mcp)
        self.assertIn("WorkspaceStructuralSceneStore.Clear()", self.mcp)
        self.assertIn("workspace_scene_published = false", self.mcp)

    def test_standalone_workspace_is_the_default_view_and_native_host_is_optional_reference(self):
        self.assertIn('Tag="workspace"', self.xaml)
        self.assertIn('Tag="native"', self.xaml)
        self.assertIn('SelectedIndex="0"', self.xaml)
        self.assertIn("ViewportSourceSelector_SelectionChanged", self.xaml)
        self.assertIn("IsWorkspaceSceneSelected()", self.window)
        self.assertIn("RefreshWorkspaceStructuralViewport()", self.window)
        self.assertIn("WorkspaceStructuralSceneStore.Read()", self.window)
        self.assertIn("NativeGeometrySnapshotStore.Read(hostId", self.window)
        self.assertIn("WORKSPACE MODEL", self.xaml)
        self.assertIn("NATIVE HOST REFERENCE", self.xaml)

    def test_workspace_renderer_never_routes_clicks_to_native_objects(self):
        start = self.window.index("private void RefreshWorkspaceStructuralViewport()")
        end = self.window.index("private void RefreshNativeViewport()", start)
        renderer = self.window[start:end]
        self.assertIn('shape.TryGetProperty("vertices"', renderer)
        self.assertIn("ProjectViewportPoint(point, 1.0)", renderer)
        self.assertIn("DRAFT PREVIEW", renderer)
        self.assertIn("NOT FOR CONSTRUCTION", renderer)
        self.assertIn("IsHitTestVisible = false", renderer)
        self.assertNotIn("RouteNativeViewportSelection", renderer)
        self.assertNotIn("PublishApprovedNativeAction", renderer)

    def test_workspace_documentation_distinguishes_draft_preview_from_engineering_acceptance(self):
        self.assertIn("WORKSPACE MODEL", self.readme)
        self.assertIn("nextai.publish_workspace_structural_scene", self.readme)
        self.assertIn("does not invent member placements", self.readme)
        self.assertIn("not a numerical solver", self.readme)
        self.assertIn("NOT FOR CONSTRUCTION", self.readme)


if __name__ == "__main__":
    unittest.main(verbosity=2)
