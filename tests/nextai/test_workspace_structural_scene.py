from __future__ import annotations

from pathlib import Path
import json
import unittest

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/WorkspaceStructuralSceneStore.cs"
PROJECT_SCHEMA = ROOT / "training/nextai/operator_phase3/workspace_structural_project.v1.schema.json"
CONCEPT_SCHEMA = ROOT / "training/nextai/operator_phase3/workspace_structural_concept.v1.schema.json"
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
        cls.project_schema = json.loads(PROJECT_SCHEMA.read_text(encoding="utf-8"))
        cls.concept_schema = json.loads(CONCEPT_SCHEMA.read_text(encoding="utf-8"))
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
        self.assertIn("ValidatePersistedScene(sceneRoot)", self.store)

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

    def test_blank_project_brief_schema_requires_dimensions_levels_code_and_provider_consent(self):
        required = set(self.project_schema["required"])
        self.assertTrue({"coordinate_system", "project_envelope", "design_basis", "structural_system", "external_reasoning"} <= required)
        project = self.project_schema["properties"]
        self.assertEqual(project["coordinate_system"]["properties"]["units"]["const"], "mm")
        envelope = project["project_envelope"]["properties"]
        self.assertIn("footprint_vertices_mm", envelope)
        self.assertIn("levels", envelope)
        self.assertIn("elevation_mm", envelope["levels"]["items"]["required"])
        self.assertTrue({"jurisdiction", "code_id", "edition"} <= set(project["design_basis"]["properties"]))
        self.assertTrue({"provider_id", "model_id", "data_sharing_consent"} <= set(project["external_reasoning"]["properties"]))
        self.assertIs(project["external_reasoning"]["properties"]["data_sharing_consent"]["const"], True)

    def test_concept_schema_binds_candidate_to_exact_project_hash_and_selected_model(self):
        required = set(self.concept_schema["required"])
        self.assertTrue({"project_json_sha256", "provider_id", "provider_model_id", "candidate_status", "members"} <= required)
        member = self.concept_schema["$defs"]["member"]["properties"]
        self.assertEqual(member["member_type"]["enum"], ["beam", "column", "slab"])
        representations = {
            branch["properties"]["representation"]["const"]
            for branch in member["geometry"]["oneOf"]
        }
        self.assertEqual(representations, {"linear_prismatic_member_mm", "horizontal_slab_polygon_mm"})
        self.assertEqual(self.concept_schema["properties"]["candidate_status"]["const"], "conceptual_draft")

    def test_concept_geometry_is_bounded_to_explicit_footprint_and_level_inputs(self):
        self.assertIn("PublishConcept(string projectJson, string conceptJson)", self.store)
        self.assertIn("ValidateConceptBrief(project, concept, projectJson)", self.store)
        self.assertIn('Text(project, "schema_version") != "nextai.workspace-structural-project.v1"', self.store)
        self.assertIn('Text(concept, "schema_version") != "nextai.workspace-structural-concept.v1"', self.store)
        self.assertIn("Sha256(projectJson)", self.store)
        self.assertIn('Text(concept, "project_json_sha256") != projectHash', self.store)
        self.assertIn("data_sharing_consent", self.store)
        self.assertIn("provider_model_id", self.store)
        self.assertIn("ValidateSimplePolygon(footprint", self.store)
        self.assertIn("SegmentInsidePolygon(start, end, footprint)", self.store)
        self.assertIn("section/solid extends outside the source project footprint", self.store)
        self.assertIn("connect two explicitly defined project levels", self.store)

    def test_concept_meshes_are_wireframes_only_and_never_claim_engineering_verification(self):
        self.assertIn("BuildLinearMemberMesh", self.store)
        self.assertIn("BuildSlabMesh", self.store)
        self.assertIn("WorkspaceStructuralWireframe", self.store)
        self.assertIn('scene_mode = "conceptual_layout_draft"', self.store)
        self.assertIn("conceptual_only = true", self.store)
        self.assertIn("calculation_verified = false", self.store)
        self.assertIn("engineering_design_approved = false", self.store)
        self.assertIn("issue_for_construction = false", self.store)
        self.assertIn("native_mutation_permitted = false", self.store)

    def test_concept_scene_has_aggregate_geometry_budgets(self):
        self.assertIn("MaximumConceptGeometryVertices = 200000", self.store)
        self.assertIn("MaximumConceptGeometryEdges = 400000", self.store)
        self.assertIn("aggregate local wireframe geometry limits", self.store)

    def test_project_preparation_returns_hash_after_complete_brief_validation(self):
        self.assertIn("PrepareProject(string projectJson)", self.store)
        self.assertIn('Text(project, "schema_version") != "nextai.workspace-structural-project.v1"', self.store)
        self.assertIn("ValidateSimplePolygon(footprint", self.store)
        self.assertIn("levels must be ordered by strictly increasing elevation", self.store)
        self.assertIn("Explicit user data-sharing consent is required", self.store)
        self.assertIn("project_json_sha256 = Sha256(projectJson)", self.store)
        self.assertIn("nextai.prepare_workspace_structural_project", self.mcp)
        self.assertIn("WorkspaceStructuralSceneStore.PrepareProject", self.mcp)
        self.assertIn("Never ask the model to guess or calculate the hash", self.mcp)

    def test_blank_project_concept_has_a_separate_workspace_only_mcp_route(self):
        self.assertIn("nextai.publish_workspace_structural_concept", self.mcp)
        self.assertIn("WorkspaceStructuralSceneStore.PublishConcept", self.mcp)
        self.assertIn("project_json", self.mcp)
        self.assertIn("concept_json", self.mcp)
        self.assertIn("never turn a conceptual preview into a calculation candidate or native host action", self.mcp)
        self.assertIn("publish_workspace_structural_concept", self.readme)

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

    def test_next3d_workspace_is_the_only_architecture_authoring_view(self):
        self.assertIn('Tag="workspace"', self.xaml)
        self.assertNotIn('Tag="native"', self.xaml)
        self.assertIn('SelectedIndex="0"', self.xaml)
        self.assertIn("ViewportSourceSelector_SelectionChanged", self.xaml)
        self.assertIn("IsWorkspaceSceneSelected()", self.window)
        self.assertIn("RefreshWorkspaceStructuralViewport()", self.window)
        self.assertIn("ArchitecturalWorkspaceSceneStore.ReadLatest()", self.window)
        self.assertIn("ArchitecturalWorkspaceViewportRenderer.Render(", self.window)
        self.assertIn("WORKSPACE MODEL", self.xaml)
        self.assertNotIn("NATIVE HOST REFERENCE", self.xaml)
        self.assertIn("Next3D owns the canonical architectural model", self.xaml)

    def test_workspace_renderer_never_routes_clicks_to_native_objects(self):
        start = self.window.index("private void RefreshWorkspaceStructuralViewport()")
        end = self.window.index("private void RefreshNativeViewport()", start)
        renderer = self.window[start:end]
        self.assertIn('shape.TryGetProperty("vertices"', renderer)
        self.assertIn("ProjectViewportPoint(point, 1.0)", renderer)
        self.assertIn("CONCEPTUAL STRUCTURAL GEOMETRY ONLY", renderer)
        self.assertIn("geometry_3d", renderer)
        self.assertIn("memberWireframes", renderer)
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
        self.assertIn("workspace_structural_project.v1.schema.json", self.readme)
        self.assertIn("workspace_structural_concept.v1.schema.json", self.readme)


if __name__ == "__main__":
    unittest.main(verbosity=2)
