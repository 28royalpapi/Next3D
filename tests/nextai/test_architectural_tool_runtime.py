from __future__ import annotations

import json
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PROGRAM = ROOT / "apps" / "NextAI.McpServer" / "Program.cs"
PROJECT = ROOT / "apps" / "NextAI.McpServer" / "NextAI.McpServer.csproj"
GOVERNANCE_RUNTIME = ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalGovernanceCatalog.cs"
RULEBOOK_REGISTRY = ROOT / "architecture" / "rulebooks" / "registry.v1.json"
CORE_RULES = ROOT / "architecture" / "rulebooks" / "core-invariants.v1.json"
TYPOLOGIES = ROOT / "architecture" / "building-types" / "catalogue.v1.json"
AUTOCAD = ROOT / "adapters" / "autocad" / "NextAI.AutoCAD" / "AutoCADNativeToolDispatcher.cs"
REVIT = ROOT / "adapters" / "revit" / "NextAI.Revit" / "RevitNativeToolDispatcher.cs"
FREECAD = ROOT / "adapters" / "freecad" / "NextAIWorkbench" / "native_action_dispatcher.py"
BIMCRAFT = ROOT / "apps" / "NextAI.Desktop" / "BIMCraftMcpService.cs"


def registered_ids(path: Path, pattern: str) -> set[str]:
    source = path.read_text(encoding="utf-8")
    return set(re.findall(pattern, source))


class ArchitecturalToolRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.program = PROGRAM.read_text(encoding="utf-8")
        cls.v2_validator = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalBuildingModelV2Validator.cs").read_text(encoding="utf-8")
        cls.project = PROJECT.read_text(encoding="utf-8")
        cls.runtime = GOVERNANCE_RUNTIME.read_text(encoding="utf-8")
        cls.registry = json.loads(RULEBOOK_REGISTRY.read_text(encoding="utf-8"))
        cls.core = json.loads(CORE_RULES.read_text(encoding="utf-8"))
        cls.typologies = json.loads(TYPOLOGIES.read_text(encoding="utf-8"))

    def test_architectural_governance_rulebook_and_typology_are_mcp_tools(self):
        for name in (
            "nextai.get_architectural_governance",
            "nextai.get_architectural_rulebook",
            "nextai.get_building_typology",
        ):
            self.assertIn(f'name = "{name}"', self.program)
            self.assertIn(f'"{name}" =>', self.program)
        self.assertIn("ArchitecturalGovernanceCatalog.GetGovernance()", self.program)
        self.assertIn("ArchitecturalGovernanceCatalog.GetRulebook(", self.program)
        self.assertIn("ArchitecturalGovernanceCatalog.GetBuildingTypology(", self.program)

    def test_architecture_resources_are_embedded_in_the_installed_mcp_server(self):
        for resource in (
            "ARCHITECTURAL_GOVERNANCE_AND_RULEBOOK_FRAMEWORK.v1.md",
            "nextai-architectural-rule.v1.schema.json",
            "architectural-rulebook-registry.v1.json",
            "architectural-core-invariants.v1.json",
            "building-typology-catalogue.v1.json",
        ):
            self.assertIn(resource, self.project)
            self.assertIn(resource, self.runtime)
        self.assertIn("GetManifestResourceStream", self.runtime)
        self.assertIn("reasoning_mode_independent = true", self.runtime)
        self.assertIn("requires_nextai_model_weights = false", self.runtime)

    def test_mcp_project_xml_is_valid_and_embeds_v1_and_v2_building_schemas(self):
        root = ET.parse(PROJECT).getroot()
        resources = [
            item.attrib["Include"]
            for item in root.findall(".//EmbeddedResource")
            if "Include" in item.attrib
        ]
        self.assertIn("../../adapters/universal-host/building-model-intent.schema.v1.json", resources)
        self.assertIn("../../adapters/universal-host/architectural-building-model.v2.schema.json", resources)
        self.assertEqual(
            resources.count("../../adapters/universal-host/architectural-building-model.v2.schema.json"),
            1,
        )

    def test_mcp_smoke_executes_v2_fixture_and_asserts_geometry_only_result(self):
        workflow = (ROOT / ".github" / "workflows" / "nextai-native-connector-contract.yml").read_text(encoding="utf-8")
        self.assertIn("tests/fixtures/architectural-building-model-v2-smoke.json", workflow)
        self.assertIn("tests/fixtures/architectural-building-model-v2-nurbs-smoke.json", workflow)
        self.assertIn("nextai.validate_architectural_building_model_v2", workflow)
        self.assertIn("NEXTAI_ARCHITECTURAL_BUILDING_MODEL_V2_NURBS_AREA_M2", workflow)
        self.assertIn("MCP stdio returned $($responses.Count) responses; expected 86", workflow)
        planner = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalOrthogonalPolygonPlanner.cs").read_text(encoding="utf-8")
        self.assertIn("sharedBoundaryGraphConnected", planner)
        self.assertIn("walkable_access_status", planner)
        for marker in (
            "NEXT3D_PROFILE_BUILDING_USE_COMPATIBILITY=PASS",
            "NEXT3D_EXPLICIT_AREA_FAIL_CLOSED=PASS",
            "NEXT3D_MIXED_USE_ROOM_FUNCTION_GOVERNANCE=PASS",
            "NEXT3D_SINGLE_USE_ROOM_FUNCTION_CONSISTENCY=PASS",
            "NEXT3D_DISCONNECTED_ROOM_TOPOLOGY_GATE=PASS",
        ):
            self.assertIn(marker, workflow)
        self.assertIn("NEXT3D_DOG_LEG_STAIR_COMPONENT_PROFILE=PASS", workflow)
        self.assertIn("NEXT3D_WALL_ASSEMBLY_COMPONENT_PROFILES=PASS", workflow)
        self.assertIn('component_profile_id = "dog_leg_stair"', workflow)
        self.assertIn('component_type = "wall_assembly"', workflow)
        self.assertIn("NEXT3D_MASTER_BEDROOM_PROFILE_LOOKUP=PASS", workflow)
        self.assertIn("NEXT3D_ARCHITECTURAL_SPACE_PROGRAM_EXPLICIT_AREAS=PASS", workflow)
        self.assertIn("NEXT3D_ARCHITECTURAL_SPACE_PROGRAM_SUGGESTION_CONFIRMATION=PASS", workflow)
        self.assertIn("target_area_m2 = 24.0", workflow)
        self.assertIn("target_area_m2 = 6.0", workflow)
        self.assertIn("target_area_m2 = 4.5", workflow)
        self.assertIn("next3d_draft_profile_suggestion_unconfirmed", workflow)
        self.assertIn("external_access_confirmed = $true", workflow)
        self.assertIn("NEXT3D_ARCHITECTURAL_WORKSPACE_PUBLISH=PASS", workflow)
        self.assertIn("NEXT3D_ARCHITECTURAL_WORKSPACE_READBACK=PASS", workflow)
        self.assertIn("Next3D_internal_architectural_workspace", workflow)
        self.assertIn("native_application_commands_used -ne $false", workflow)
        self.assertIn("PASS_GEOMETRY_AND_SEMANTIC_CONTRACT", workflow)
        self.assertIn("space_areas_m2", workflow)
        self.assertIn("area_m2 - 80.0", workflow)
        self.assertIn("unresolved_requirements", workflow)
        self.assertIn("REQUIRES_FURTHER_REVIEW", workflow)
        self.assertIn('code_compliance_status -ne "NOT_ASSESSED"', workflow)
        self.assertIn('native_execution_status -ne "NOT_EXECUTED"', workflow)
        self.assertIn('mutation_permitted -ne $false', workflow)

    def test_room_furniture_and_fixtures_are_validated_counted_and_rendered(self):
        fixture = json.loads((ROOT / "tests" / "fixtures" / "architectural-building-model-v2-smoke.json").read_text(encoding="utf-8"))
        space = fixture["buildings"][0]["levels"][0]["spaces"][0]
        components = space["furniture_and_fixtures"]
        self.assertEqual({item["id"] for item in components}, {"sofa-main", "coffee-table-main"})
        semantic_schema = json.loads((ROOT / "adapters" / "universal-host" / "architectural-building-model.v2.schema.json").read_text(encoding="utf-8"))
        Draft202012Validator = __import__("jsonschema").Draft202012Validator
        schema_errors = list(Draft202012Validator(semantic_schema).iter_errors(fixture))
        self.assertEqual(schema_errors, [], "\\n".join(error.message for error in schema_errors))
        component_catalogue = json.loads(
            (ROOT / "architecture" / "components" / "architectural-component-profiles.v1.json").read_text(encoding="utf-8")
        )
        profile_types = {item["profile_id"]: item["component_type"] for item in component_catalogue["profiles"]}
        for component in components:
            self.assertTrue({"id", "component_profile_id", "component_type", "geometry", "dimension_status"}.issubset(component))
            self.assertEqual(component["component_type"], profile_types[component["component_profile_id"]])
            self.assertGreater(component["parameters"]["height_mm"], 0)
            self.assertEqual(component["parameters"]["height_status"], "proposed")
        validator = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalBuildingModelV2Validator.cs").read_text(encoding="utf-8")
        store = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalWorkspaceProjectStore.cs").read_text(encoding="utf-8")
        renderer = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalWorkspaceSvgRenderer.cs").read_text(encoding="utf-8")
        viewport = (ROOT / "apps" / "NextAI.Desktop" / "ArchitecturalWorkspaceViewportRenderer.cs").read_text(encoding="utf-8")
        workflow = (ROOT / ".github" / "workflows" / "nextai-native-connector-contract.yml").read_text(encoding="utf-8")
        self.assertIn("ValidateSpaceFurnitureAndFixtures", validator)
        self.assertIn("ContainedBy(parentGeometry, geometry", validator)
        self.assertIn("FurnitureFixtureCount", validator)
        self.assertIn("context.Warnings.Add", validator)
        self.assertIn("MinimumBoundaryDistance", validator)
        self.assertIn("minimum_edge_to_edge", validator)
        self.assertIn("draft_non_statutory", validator)
        self.assertIn("GetProfileDefinition(component.ProfileId)", validator)
        self.assertIn("furniture_fixture_count = furnitureFixtureCount", store)
        self.assertIn("removed_furniture_fixture_count = removedFurnitureFixtureCount", store)
        self.assertIn("removed_furniture_fixture_count = context.RemovedFurnitureFixtureCount", validator)
        self.assertIn('if (Text(component, "status") == "removed") continue;', renderer)
        self.assertIn('if (ReadString(component, "status") == "removed") continue;', viewport)
        self.assertIn("ComponentFill(componentType)", renderer)
        self.assertIn("FurnitureFixtureShape", viewport)
        self.assertIn('MakeSelectionKey(buildingId, levelId, "space_component", componentId)', viewport)
        self.assertIn("FurnitureFixtureBrush(component.ComponentType)", viewport)
        self.assertIn("DrawExtrudedFurnitureFootprint", viewport)
        self.assertIn("component.HeightStatus != \"confirmed\"", viewport)
        self.assertIn("Transparent review envelope from explicit stored footprint and height", viewport)
        self.assertIn("Do not invent equipment heights or extrude unverified solids", viewport)
        self.assertIn("ROOM FIXTURES", viewport)
        self.assertIn('id="space-component-sofa-main"', workflow)
        self.assertIn('id="space-component-coffee-table-main"', workflow)
        self.assertIn("$v2Validation.furniture_fixture_count -ne 2", workflow)
        self.assertIn("$planView.object_counts.furniture_fixture_count -ne 2", workflow)
        self.assertIn("coffee_table_to_sofa_clearance", (ROOT / "architecture" / "components" / "architectural-component-profiles.v1.json").read_text(encoding="utf-8"))
        self.assertIn("NEXT3D_PROFILE_DRIVEN_FURNITURE_CLEARANCE_WARNING=PASS", workflow)
        self.assertIn("NEXT3D_FURNITURE_ROOM_BOUNDARY_REJECTION=PASS", workflow)
        self.assertIn("NEXT3D_ROOM_COMPONENT_TYPED_EDIT_PREVIEW_NO_MUTATION=PASS", workflow)
        self.assertIn("NEXT3D_ROOM_COMPONENT_ADD_REMOVE_VERTICAL_EDIT_PREVIEW_NO_MUTATION=PASS", workflow)
        for operation in ("add_space_component", "remove_space_component", "set_space_component_vertical_extent"):
            self.assertIn(f'operation = "{operation}"', workflow)
        self.assertIn('operation = "replace_space_component_geometry"', workflow)
        self.assertIn("$outsideRoomValidation.validation_status -ne \"FAIL\"", workflow)
        self.assertIn("$clearanceWarnings[0] -notmatch \"400 mm\"", workflow)
        door = next(item for item in fixture["buildings"][0]["levels"][0]["openings"] if item["id"] == "entry-door")
        self.assertEqual(door["swing_space_id"], "space-living")
        self.assertEqual(door["swing_geometry_status"], "proposed")
        self.assertTrue(door["swing_clearance_geometry"]["components"])
        self.assertIn("swing_clearance_geometry", validator)
        self.assertIn("ContainedBy(swingParent!.ToList(), swingGeometry", validator)
        self.assertIn("Overlaps(swingGeometry, componentGeometry", validator)
        self.assertIn("NEXT3D_DOOR_SWING_FURNITURE_CLEARANCE_WARNING=PASS", workflow)
        self.assertIn("NEXT3D_DOOR_SWING_ROOM_BOUNDARY_REJECTION=PASS", workflow)
        self.assertIn("NEXT3D_DOOR_SWING_TYPED_EDIT_PREVIEW_NO_MUTATION=PASS", workflow)
        self.assertIn("NEXT3D_DOOR_SWING_CLEAR_PREVIEW_NO_MUTATION=PASS", workflow)
        self.assertIn('operation = "set_door_swing_clearance_geometry"', workflow)
        self.assertIn('operation = "clear_door_swing_clearance_geometry"', workflow)
        self.assertIn("SwingClearanceGeometry", viewport)
        self.assertIn("door swing clearance", viewport)
        self.assertIn('id=\\\"door-swing-zone-', renderer)
        self.assertIn("no swing arc was inferred", renderer)
        self.assertNotIn("Point leafEnd = hinge + normal", renderer)

    def test_preliminary_architectural_quality_review_is_separate_and_non_compensatory(self):
        service = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalDesignQualityReview.cs").read_text(encoding="utf-8")
        self.assertIn('name = "nextai.review_architectural_design_quality"', self.program)
        self.assertIn('"nextai.review_architectural_design_quality" => ArchitecturalDesignQualityReview.Review(', self.program)
        self.assertIn("score = (double?)null", service)
        self.assertIn("score_policy", service)
        self.assertIn("PROJECT_DESIGN_BASIS_INCOMPLETE", service)
        self.assertIn('Text(project, "code_edition")', service)
        self.assertIn('Text(project, "code_amendments_status")', service)
        self.assertIn("amendmentsResolved", service)
        self.assertIn("roomsOutsideAreaGuideline", service)
        self.assertIn("roomsWithoutModeledDaylightOpening", service)
        self.assertIn("doorsWithUnconfirmedSwingEnvelope", service)
        self.assertIn('gateStatuses["room_programme_alignment"]', service)
        self.assertIn('gateStatuses["openings_and_daylight"]', service)
        self.assertIn('gateStatuses["door_openings_and_clearances"]', service)
        self.assertIn("DOOR_SWING_ENVELOPE_MISSING", service)
        self.assertIn("DAYLIGHT_OPENING_NOT_MODELLED", service)
        self.assertIn("WALL_ASSEMBLY_NOT_DEFINED", service)
        self.assertIn("life_safety_accessibility_and_code_compliance", service)
        self.assertIn('"fire strategy, escape-distance and occupant-load calculations"', service)
        self.assertIn('"accessible route, turning-circle and sanitary-facility compliance"', service)
        self.assertIn('code_compliance_status = "NOT_ASSESSED"', service)
        self.assertIn('fire_life_safety_status = "NOT_ASSESSED"', service)
        self.assertIn('accessibility_status = "NOT_ASSESSED"', service)
        self.assertIn('structural_adequacy_status = "NOT_IN_SCOPE"', service)
        self.assertIn('mutation_permitted = false', service)

    def test_semantic_building_model_v2_runtime_validator_is_read_only_and_exposed(self):
        self.assertIn('name = "nextai.validate_architectural_building_model_v2"', self.program)
        self.assertIn('"nextai.validate_architectural_building_model_v2" => ArchitecturalBuildingModelV2Validator.Validate(', self.program)
        self.assertIn("building_model_json", self.program)
        self.assertIn('code_compliance_status = "NOT_ASSESSED"', self.v2_validator)
        self.assertIn('native_execution_status = "NOT_EXECUTED"', self.v2_validator)
        self.assertIn("mutation_permitted = false", self.v2_validator)
        self.assertIn("ArchitecturalBuildingModelV2Validator", self.program)

    def test_architectural_space_profile_catalogue_and_resolver_are_mcp_tools(self):
        for name in (
            "nextai.get_architectural_space_profiles",
            "nextai.get_architectural_space_profile",
            "nextai.resolve_architectural_space_program",
        ):
            self.assertIn(f'name = "{name}"', self.program)
            self.assertIn(f'"{name}" =>', self.program)
        self.assertIn("ArchitecturalSpaceProgramCatalog.GetCatalogue()", self.program)
        self.assertIn("ArchitecturalSpaceProgramCatalog.GetProfile(", self.program)
        self.assertIn("ArchitecturalSpaceProgramCatalog.ResolveProgram(", self.program)
        resolver = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalSpaceProgramCatalog.cs").read_text(encoding="utf-8")
        self.assertIn("applicable_building_uses", resolver)
        self.assertIn("PROFILE_NOT_APPLICABLE_TO_BUILDING_USE", resolver)
        self.assertIn("ROOM_FUNCTIONAL_USE_REQUIRED", resolver)
        self.assertIn("invalid_explicit_value", resolver)
        self.assertIn("profile_applicability_checks", resolver)
        self.assertIn("ROOM_FUNCTIONAL_USE_CONFLICTS_WITH_BUILDING_USE", resolver)
        self.assertIn("residential-and-workplace-room-profiles.v1.json", self.project)
        self.assertNotIn("library of 25 draft architectural space profiles", self.program)
        self.assertIn("nextai-architectural-space-profile-catalogue.v1.schema.json", self.project)
        self.assertIn("nextai.get_architectural_space_profiles", self.program)

    def test_next3d_internal_architectural_workspace_is_the_publish_target(self):
        self.assertIn('name = "nextai.publish_architectural_workspace_model_v2"', self.program)
        self.assertIn('name = "nextai.get_architectural_workspace_project"', self.program)
        self.assertIn('name = "nextai.list_architectural_workspace_projects"', self.program)
        self.assertIn("ArchitecturalWorkspaceProjectStore.Publish(", self.program)
        self.assertIn("ArchitecturalWorkspaceProjectStore.GetProject(", self.program)
        self.assertIn("ArchitecturalWorkspaceProjectStore.ListProjects()", self.program)
        store = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalWorkspaceProjectStore.cs").read_text(encoding="utf-8")
        self.assertIn("Next3D_internal_architectural_workspace", store)
        self.assertIn("workspace_only = true", store)
        self.assertIn("native_application_commands_used = false", store)
        self.assertIn("scene_index", store)
        self.assertIn("revision_history", store)
        self.assertIn("INTERNAL_WPF_PLAN_AND_AXONOMETRIC_PROJECTION_AVAILABLE_SEMANTIC_SCHEDULES_AVAILABLE_ADVANCED_DRAWING_VIEWS_PENDING", store)
        self.assertIn('name = "nextai.get_architectural_workspace_plan_view"', self.program)
        self.assertIn("ArchitecturalWorkspaceProjectStore.GetPlanView(", self.program)
        renderer_path = ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalWorkspaceSvgRenderer.cs"
        self.assertTrue(renderer_path.is_file())
        renderer = renderer_path.read_text(encoding="utf-8")
        self.assertIn("FlattenRingForWorkspaceView", renderer)
        self.assertIn("RENDERED_WITH_LIMITATIONS", renderer)
        self.assertIn("not_yet_rendered", renderer)
        self.assertIn("AppendHorizontalDimension", renderer)
        self.assertIn("AppendVerticalDimension", renderer)
        self.assertIn('svg.Append("<g id=\\"dimension-"', renderer)
        self.assertIn("axis_aligned_geometry_bounding_box_not_internal_clear_dimensions", renderer)
        self.assertIn("clear_dimensions_claimed = false", renderer)
        self.assertIn("room_bounding_extent_annotation_count", renderer)
        self.assertIn('"room_schedule"', store)
        self.assertIn('"door_window_schedule"', store)
        self.assertIn('"grid_schedule"', store)
        self.assertIn('"usage_zone_schedule"', store)
        self.assertNotIn('"automated_room_door_window_schedules",', store)
        validator = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalBuildingModelV2Validator.cs").read_text(encoding="utf-8")
        self.assertIn("FlattenPathForWorkspaceView", validator)
        self.assertIn("FlattenRingForWorkspaceView", validator)
        fixture = json.loads((ROOT / "tests" / "fixtures" / "architectural-building-model-v2-smoke.json").read_text(encoding="utf-8"))
        building = next(item for item in fixture["buildings"] if item["id"] == "runtime-smoke-building")
        level = next(item for item in building["levels"] if item["id"] == "ground")
        grid = next(item for item in building["grids"] if item["id"] == "main-grid")
        self.assertEqual(grid["coordinate_frame_id"], level["coordinate_frame_id"])

    def test_internal_wpf_viewport_renders_project_grid_axes_without_faking_radial_grids(self):
        viewport_path = ROOT / "apps" / "NextAI.Desktop" / "ArchitecturalWorkspaceViewportRenderer.cs"
        self.assertTrue(viewport_path.is_file())
        viewport = viewport_path.read_text(encoding="utf-8")
        self.assertIn("GridAxisShape", viewport)
        self.assertIn('gridKind is not ("orthogonal" or "rotated" or "skewed")', viewport)
        self.assertIn("TransformToSite(localOrigin + localX", viewport)
        self.assertIn("TransformToSite(localOrigin + localY", viewport)
        self.assertIn("GRID VIEW LIMITATION", viewport)
        self.assertIn("GridAxes", viewport)
        self.assertIn("Grid axis '", viewport)
        self.assertIn("GRID AXES", viewport)
        self.assertIn("TryClipGridAxisToBounds", viewport)
        self.assertIn("ClipAxis(", viewport)

    def test_internal_wpf_viewport_uses_opening_metadata_for_door_and_window_symbols(self):
        viewport_path = ROOT / "apps" / "NextAI.Desktop" / "ArchitecturalWorkspaceViewportRenderer.cs"
        viewport = viewport_path.read_text(encoding="utf-8")
        for field in ("ClearWidth", "LeafCount", "Swing", "Handing", "OperableType",
                      "OpeningState", "DimensionStatus"):
            self.assertIn(field, viewport)
        self.assertIn("wallCut", viewport)
        self.assertIn("frameOffset", viewport)
        self.assertIn('opening.Kind == "window"', viewport)
        self.assertIn('opening.Kind == "door"', viewport)
        self.assertIn("absolute swing side not projected without an explicit room-side reference", viewport)
        self.assertIn("AddPlanLine(", viewport)

    def test_workspace_edits_are_typed_preview_first_and_revision_guarded(self):
        service_path = ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalWorkspaceEditService.cs"
        service = service_path.read_text(encoding="utf-8")
        store = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalWorkspaceProjectStore.cs").read_text(encoding="utf-8")
        schema_path = ROOT / "schemas" / "nextai-architectural-workspace-edit-request.v1.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        self.assertEqual(schema["properties"]["schema_version"]["const"],
                         "nextai.architectural-workspace-edit-request.v1")
        supported = {
            schema["$defs"][branch["$ref"].rsplit("/", 1)[-1]]["properties"]["operation"]["const"]
            for branch in schema["$defs"]["operation"]["oneOf"]
        }
        self.assertEqual(supported, {
            "rename_space", "replace_space_geometry", "move_opening",
            "resize_opening", "set_wall_thickness", "move_grid_axis",
            "replace_space_component_geometry", "add_space_component",
            "set_space_component_vertical_extent", "remove_space_component",
            "set_door_swing_clearance_geometry", "clear_door_swing_clearance_geometry"
        })
        self.assertIn("MaximumOperations = 50", service)
        for operation in ("replace_space_component_geometry", "add_space_component", "set_space_component_vertical_extent", "remove_space_component", "set_door_swing_clearance_geometry", "clear_door_swing_clearance_geometry"):
            self.assertIn(f'case "{operation}"', service)
        self.assertIn("EnsureSpaceComponents", service)
        self.assertIn("RequiredSpaceComponents", service)
        self.assertIn("ArchitecturalBuildingModelV2Validator.Validate(proposedModelJson)", service)
        self.assertIn("validationDocument.RootElement.Clone()", service)
        self.assertIn('string.Equals(approvalPhrase, "APPLY " + previewId, StringComparison.Ordinal)', service)
        self.assertIn("preview.ExpectedRevision, preview.BaseModelSha256", service)
        self.assertIn("Pending.TryRemove(previewId", service)
        self.assertIn("ExpiresAtUtc", service)
        self.assertIn("expectedCurrentRevision", store)
        self.assertIn("expectedCurrentModelSha256", store)
        self.assertIn("first call nextai.preview_architectural_workspace_edit", self.program.lower())
        self.assertIn('name = "nextai.preview_architectural_workspace_edit"', self.program)
        self.assertIn('name = "nextai.apply_architectural_workspace_edit"', self.program)
        self.assertIn("nextai-architectural-workspace-edit-request.v1.schema.json", self.project)

    def test_internal_wpf_viewport_selection_is_semantic_and_revision_bound(self):
        viewport_path = ROOT / "apps" / "NextAI.Desktop" / "ArchitecturalWorkspaceViewportRenderer.cs"
        viewport = viewport_path.read_text(encoding="utf-8")
        self.assertIn("Action<string, string>? onObjectSelected", viewport)
        self.assertIn("NEXT3D SELECTION", viewport)
        self.assertIn("selectedObjectId ??", viewport)
        self.assertIn("selectedObjectType ??", viewport)
        self.assertIn('onObjectSelected?.Invoke(wall.SelectionKey, "wall")', viewport)
        self.assertIn("AddPlanLine(canvas", viewport)
        self.assertIn("onObjectSelected?.Invoke(objectId, objectType)", viewport)
        self.assertIn('onObjectSelected?.Invoke(axis.SelectionKey, "grid_axis")', viewport)
        self.assertIn("selectedObjectId", viewport)
        self.assertIn("MakeSelectionKey(buildingId, levelId", viewport)
        self.assertIn("string.Join(\"::\", buildingId, levelId, objectType, objectId)", viewport)
        self.assertIn("polygon.SelectionKey", viewport)
        desktop = (ROOT / "apps" / "NextAI.Desktop" / "MainWindow.xaml.cs").read_text(encoding="utf-8")
        self.assertIn("SelectArchitecturalWorkspaceObject(", desktop)
        self.assertIn("_selectedArchitecturalFingerprint", desktop)
        self.assertIn("A semantic ID selected in an older model revision is no longer an", desktop)
        self.assertIn("NativeViewportSurface_LeftButtonDown", desktop)
        xaml = (ROOT / "apps" / "NextAI.Desktop" / "MainWindow.xaml").read_text(encoding="utf-8")
        self.assertIn('MouseLeftButtonDown="NativeViewportSurface_LeftButtonDown"', xaml)

    def test_architectural_mcp_instructions_forbid_external_host_drawing_commands(self):
        self.assertIn("not the construction workspace", self.program)
        self.assertIn("must not receive drawing commands in this architecture workflow", self.program)
        self.assertIn("Do not call nextai.native_capability_catalog", self.program)
        self.assertIn("nextai.publish_architectural_workspace_model_v2", self.program)
        self.assertIn("No Kaggle/model training is required for this architecture execution path", self.program)

    def test_semantic_building_model_v2_contract_is_read_only_and_separate_from_v1_compiler(self):
        self.assertIn('name = "nextai.architectural_building_model_v2_contract"', self.program)
        self.assertIn('"nextai.architectural_building_model_v2_contract" => LoadArchitecturalBuildingModelV2Schema()', self.program)
        self.assertIn("NextAI.McpServer.architectural-building-model.v2.schema.json", self.program)
        self.assertIn("architectural-building-model.v2.schema.json", self.project)
        self.assertIn("mutation_permitted", self.program)
        self.assertIn("Do not use legacy host-compiled v1 request_building_model/request_floor_plan routes for architecture authoring", self.program)
        self.assertIn("For orthogonal concave floor plates with optional internal holes, call nextai.solve_orthogonal_polygonal_space_plan", self.program)
        self.assertIn("Sloped or curved floor plates and non-rectangular room regions remain review-only", self.program)
        self.assertIn("nextai.validate_architectural_building_model_v2", self.program)
        self.assertIn("private static JsonElement LoadArchitecturalBuildingModelV2Schema()", self.program)

    def test_architectural_design_quality_review_is_separate_and_non_compensatory(self):
        service_path = ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalDesignQualityReview.cs"
        self.assertTrue(service_path.is_file())
        service = service_path.read_text(encoding="utf-8")
        self.assertIn("ArchitecturalBuildingModelV2Validator.Validate(modelJson)", service)
        self.assertIn("PROJECT_DESIGN_BASIS_INCOMPLETE", service)
        self.assertIn("SPACE_AREA_OUTSIDE_GUIDELINE", service)
        self.assertIn("DAYLIGHT_OPENING_NOT_MODELLED", service)
        self.assertIn("OPERABLE_WINDOW_PREFERENCE_UNRESOLVED", service)
        self.assertIn("DOOR_CLEAR_WIDTH_NOT_DECLARED", service)
        self.assertIn("DOOR_SWING_ENVELOPE_MISSING", service)
        self.assertIn("WALL_ASSEMBLY_NOT_DEFINED", service)
        self.assertIn("No compensating aggregate score is calculated", service)
        self.assertIn('code_compliance_status = "NOT_ASSESSED"', service)
        self.assertIn('mutation_permitted = false', service)
        self.assertIn('name = "nextai.review_architectural_design_quality"', self.program)
        self.assertIn('"nextai.review_architectural_design_quality" => ArchitecturalDesignQualityReview.Review(', self.program)
        workflow = (ROOT / ".github" / "workflows" / "nextai-native-connector-contract.yml").read_text(encoding="utf-8")
        self.assertIn('"nextai.review_architectural_design_quality"', workflow)
        self.assertIn('id = 92; method = "tools/call"', workflow)
        self.assertIn("NEXT3D_ARCHITECTURAL_DESIGN_QUALITY_REVIEW=PASS", workflow)

    def test_orthogonal_polygonal_planner_has_profile_constraints_and_mcp_runtime_acceptance(self):
        planner_path = ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalOrthogonalPolygonPlanner.cs"
        self.assertTrue(planner_path.is_file())
        planner = planner_path.read_text(encoding="utf-8")
        self.assertIn("solver_minimum_clear_dimensions_mm", planner)
        self.assertIn("default_minimum_shared_wall_mm", planner)
        self.assertIn("minimum_clear_width_mm = space.MinimumWidthMm", planner)
        self.assertIn("minimum_clear_depth_mm = space.MinimumDepthMm", planner)
        self.assertIn("rooms_require_profile_dimensions_or_explicit_project_minimum = true", planner)
        self.assertIn("orthogonal_polygon_with_optional_holes", planner)
        self.assertIn('native_execution_status = "NOT_EXECUTED"', planner)
        self.assertIn("CANDIDATE_LAYOUT_READY_FOR_REVIEW", planner)
        self.assertIn("contains a sloped edge", planner)

        self.assertIn('name = "nextai.solve_orthogonal_polygonal_space_plan"', self.program)
        self.assertIn('"nextai.solve_orthogonal_polygonal_space_plan" => ArchitecturalOrthogonalPolygonPlanner.Solve(', self.program)
        workflow = (ROOT / ".github" / "workflows" / "nextai-native-connector-contract.yml").read_text(encoding="utf-8")
        self.assertIn('id = 99; method = "tools/call"', workflow)
        self.assertIn('id = 100; method = "tools/call"', workflow)
        self.assertIn('id = 101; method = "tools/call"', workflow)
        self.assertIn("NEXT3D_CONCAVE_ORTHOGONAL_FLOORPLATE_ROOM_PLAN=PASS", workflow)
        self.assertIn("NEXT3D_INTERNAL_FLOORPLATE_VOID_EXCLUSION=PASS", workflow)
        self.assertIn("NEXT3D_SLOPED_FLOORPLATE_FAIL_CLOSED=PASS", workflow)
        self.assertIn("MCP stdio returned $($responses.Count) responses; expected 86", workflow)

    def test_workspace_schedules_are_derived_from_saved_geometry_validated_revision(self):
        service_path = ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalWorkspaceScheduleService.cs"
        self.assertTrue(service_path.is_file())
        service = service_path.read_text(encoding="utf-8")
        self.assertIn("ArchitecturalWorkspaceProjectStore.GetProject(projectId, revision)", service)
        self.assertIn("validated_net_polygon_area_after_holes", service)
        self.assertIn("room_schedule = roomRows", service)
        self.assertIn("wall_schedule = wallRows", service)
        self.assertIn("door_window_schedule = openingRows", service)
        self.assertIn("furniture_fixture_schedule = fixtureRows", service)
        self.assertIn("vertical_circulation_schedule = verticalRouteRows", service)
        self.assertIn("grid_schedule = gridAxisRows", service)
        self.assertIn("usage_zone_schedule = usageZoneRows", service)
        self.assertIn("usage_zone_id = OptionalText(space, \"usage_zone_id\")", service)
        self.assertIn("unresolved_items = unresolved", service)
        room_catalogue = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalSpaceProgramCatalog.cs").read_text(encoding="utf-8")
        contains_profile = room_catalogue[room_catalogue.index("public static bool ContainsProfile"):room_catalogue.index("public static object ResolveProgram")]
        self.assertIn("profile.TryGetProperty(\"aliases\"", contains_profile)
        self.assertIn("StringComparison.OrdinalIgnoreCase", contains_profile)
        self.assertIn('code_compliance_status = "NOT_ASSESSED"', service)
        self.assertIn('native_host_execution_status = "NOT_EXECUTED"', service)
        self.assertIn("mutation_permitted = false", service)
        self.assertIn('name = "nextai.get_architectural_workspace_schedules"', self.program)
        self.assertIn('"nextai.get_architectural_workspace_schedules" => ArchitecturalWorkspaceScheduleService.GetSchedules(', self.program)
        self.assertIn("get_architectural_workspace_schedules", self.program.lower())
        workflow = (ROOT / ".github" / "workflows" / "nextai-native-connector-contract.yml").read_text(encoding="utf-8")
        self.assertIn('id = 105; method = "tools/call"', workflow)
        self.assertIn("NEXT3D_ARCHITECTURAL_WORKSPACE_SCHEDULES_FROM_CANONICAL_MODEL=PASS", workflow)
        self.assertIn("MCP stdio returned $($responses.Count) responses; expected 86", workflow)

    def test_architectural_code_basis_requires_exact_edition_and_amendment_disposition(self):
        schema_path = ROOT / "adapters" / "universal-host" / "architectural-building-model.v2.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        properties = schema["$defs"]["project"]["properties"]
        self.assertEqual(properties["code_edition"]["type"], ["string", "null"])
        self.assertIn("Exact selected code/standard edition", properties["code_edition"]["description"])
        self.assertEqual(properties["code_amendments_status"]["enum"], [
            "confirmed_none", "listed", "unknown", "not_applicable"
        ])
        self.assertTrue(properties["code_amendment_ids"]["uniqueItems"])

        validator = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalBuildingModelV2Validator.cs").read_text(encoding="utf-8")
        self.assertIn('OptionalString(project, "code_edition")', validator)
        self.assertIn('OptionalString(project, "code_amendments_status") ?? "unknown"', validator)
        self.assertIn('code_amendments_status=listed requires one or more exact code_amendment_ids', validator)
        self.assertIn('code_edition")', validator)
        self.assertIn("Exact edition of the selected building-code/standard basis is not recorded.", validator)
        self.assertIn("Jurisdictional amendment status is unknown", validator)
        self.assertIn("confirmed_none", validator)
        self.assertIn("not_applicable", validator)

        review = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalDesignQualityReview.cs").read_text(encoding="utf-8")
        self.assertIn('Text(project, "code_edition")', review)
        self.assertIn('Text(project, "code_amendments_status")', review)
        self.assertIn('amendmentsStatus == "listed" && amendmentIdsPresent', review)
        self.assertIn("exact code/standard edition", review)
        self.assertIn("confirmed amendment disposition and exact amendment identifiers", review)

    def test_architectural_project_schema_enforces_code_edition_and_amendment_ids(self):
        import importlib.util
        self.assertTrue(importlib.util.find_spec("jsonschema"))
        jsonschema = __import__("jsonschema")
        schema = json.loads(
            (ROOT / "adapters" / "universal-host" / "architectural-building-model.v2.schema.json")
            .read_text(encoding="utf-8")
        )
        fixture = json.loads(
            (ROOT / "tests" / "fixtures" / "architectural-building-model-v2-smoke.json")
            .read_text(encoding="utf-8")
        )
        validator = jsonschema.Draft202012Validator(schema)
        self.assertEqual(list(validator.iter_errors(fixture)), [])

        missing_edition = json.loads(json.dumps(fixture))
        missing_edition["project"]["code_basis_id"] = "example-code-basis"
        missing_edition["project"]["code_edition"] = None
        self.assertTrue(any(
            list(error.absolute_path) == ["project", "code_edition"]
            for error in validator.iter_errors(missing_edition)
        ))

        listed_without_ids = json.loads(json.dumps(fixture))
        listed_without_ids["project"]["code_amendments_status"] = "listed"
        listed_without_ids.pop("code_amendment_ids", None)
        self.assertTrue(any(
            error.validator == "required" and "code_amendment_ids" in error.message
            for error in validator.iter_errors(listed_without_ids)
        ))

        confirmed_none_with_ids = json.loads(json.dumps(fixture))
        confirmed_none_with_ids["project"]["code_amendments_status"] = "confirmed_none"
        confirmed_none_with_ids["project"]["code_amendment_ids"] = ["invented-amendment"]
        self.assertTrue(any(
            list(error.absolute_path) == ["project", "code_amendment_ids"]
            for error in validator.iter_errors(confirmed_none_with_ids)
        ))

        explicitly_declared_basis = json.loads(json.dumps(fixture))
        explicitly_declared_basis["project"].update({
            "code_basis_id": "selected-code-basis",
            "code_edition": "selected-edition",
            "code_amendments_status": "listed",
            "code_amendment_ids": ["amendment-1"],
        })
        self.assertEqual(list(validator.iter_errors(explicitly_declared_basis)), [])

    def test_governance_catalogue_is_model_independent_and_status_honest(self):
        self.assertEqual(len(self.registry["rulebooks"]), 24)
        self.assertEqual(len(self.typologies["types"]), 25)
        self.assertEqual(len(self.core["rules"]), 20)
        self.assertTrue(all(rule["lifecycle"]["status"] == "draft" for rule in self.core["rules"]))
        self.assertTrue(all(rule["review"]["technical_status"] == "not_reviewed"
                            for rule in self.core["rules"]))
        self.assertIn("not a completed specialist code/rule pack", self.runtime)
        self.assertIn("draft", self.runtime)

    def test_mcp_server_instructions_require_governance_typology_and_live_tools(self):
        self.assertIn("retrieve nextai.get_architectural_governance", self.program)
        self.assertIn("nextai.get_architectural_rulebook", self.program)
        self.assertIn("nextai.get_building_typology", self.program)
        self.assertIn("nextai.get_architectural_space_profile", self.program)
        self.assertIn("nextai.resolve_architectural_space_program", self.program)
        self.assertIn("nextai.review_architectural_design_quality", self.program)
        self.assertIn("non-compensatory gates", self.program)
        self.assertIn("tools/list", self.program)

    def test_architectural_quality_review_is_registered_once_and_remains_non_compensatory(self):
        self.assertEqual(
            self.program.count('name = "nextai.review_architectural_design_quality"'),
            1,
            "The preliminary architectural quality tool must be registered exactly once.",
        )
        self.assertIn(
            '"nextai.review_architectural_design_quality" => ArchitecturalDesignQualityReview.Review(',
            self.program,
        )
        review_path = ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalDesignQualityReview.cs"
        review = review_path.read_text(encoding="utf-8")
        self.assertIn("GEOMETRY_SEMANTIC_GATE_FAILED", review)
        self.assertIn("PROJECT_DESIGN_BASIS_INCOMPLETE", review)
        self.assertIn("SPACE_AREA_OUTSIDE_GUIDELINE", review)
        self.assertIn("DAYLIGHT_OPENING_NOT_MODELLED", review)
        self.assertIn("DOOR_SWING_ENVELOPE_MISSING", review)
        self.assertIn("WALL_ASSEMBLY_NOT_DEFINED", review)
        self.assertIn("score = (double?)null", review)
        self.assertIn('code_compliance_status = "NOT_ASSESSED"', review)
        self.assertIn('fire_life_safety_status = "NOT_ASSESSED"', review)
        self.assertIn('accessibility_status = "NOT_ASSESSED"', review)
        self.assertIn('structural_adequacy_status = "NOT_IN_SCOPE"', review)
        self.assertIn("mutation_permitted = false", review)

    def test_spaces_are_linked_to_explicit_building_usage_zones_for_profile_applicability(self):
        schema = json.loads(
            (ROOT / "adapters" / "universal-host" / "architectural-building-model.v2.schema.json")
            .read_text(encoding="utf-8")
        )
        usage_zone_field = schema["$defs"]["space"]["properties"]["usage_zone_id"]
        self.assertEqual(usage_zone_field["type"], ["string", "null"])
        self.assertIn("never inferred from the room name", usage_zone_field["description"])

        validator = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalBuildingModelV2Validator.cs").read_text(encoding="utf-8")
        self.assertIn("ValidateSpaceUsageZoneReferences(building, context, buildingId)", validator)
        self.assertIn("references unknown building usage zone", validator)
        self.assertIn("is not assigned to a usage zone", validator)

        review = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalDesignQualityReview.cs").read_text(encoding="utf-8")
        self.assertIn('Text(space, "usage_zone_id")', review)
        self.assertIn("SPACE_USAGE_ZONE_UNASSIGNED", review)
        self.assertIn("SPACE_PROFILE_NOT_APPLICABLE_TO_BUILDING_USE", review)
        self.assertIn("SPACE_USAGE_ZONE_OCCUPANCY_UNCONFIRMED", review)
        self.assertIn('gateStatuses["space_usage_zone_alignment"]', review)
        self.assertIn("rooms_with_profile_use_conflict", review)

    def test_door_swing_envelope_is_checked_against_room_furniture(self):
        validator = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalBuildingModelV2Validator.cs").read_text(encoding="utf-8")
        self.assertIn("Overlaps(swingGeometry, componentGeometry, context.Tolerance)", validator)
        self.assertIn("swing clearance envelope overlaps active furniture/fixture", validator)
        self.assertIn("swing_space_id", validator)
        self.assertIn("swing_geometry_status", validator)
        workflow = (ROOT / ".github" / "workflows" / "nextai-native-connector-contract.yml").read_text(encoding="utf-8")
        self.assertIn("NEXT3D_DOOR_SWING_FURNITURE_CLASH_RUNTIME=PASS", workflow)
        self.assertIn("v2DoorSwingClashModel", workflow)
        self.assertIn("MCP stdio returned $($responses.Count) responses; expected 86", workflow)

    def test_room_component_overlap_and_profile_clearance_checks_are_non_statutory(self):
        validator = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalBuildingModelV2Validator.cs").read_text(encoding="utf-8")
        self.assertIn("Overlaps(existing.Geometry, geometry, context.Tolerance)", validator)
        self.assertIn("Furniture/fixture footprints", validator)
        self.assertIn("MinimumBoundaryDistance(component.Geometry, target.Geometry", validator)
        self.assertIn('GetString(rule, "guidance_status") == "draft_non_statutory"', validator)
        self.assertIn("This is a design-review warning, not a code failure.", validator)

        catalogue = json.loads(
            (ROOT / "architecture" / "components" / "architectural-component-profiles.v1.json")
            .read_text(encoding="utf-8")
        )
        coffee_table = next(profile for profile in catalogue["profiles"] if profile["profile_id"] == "coffee_table")
        clearance = next(rule for rule in coffee_table["clearance_rules"]
                         if rule["rule_id"] == "coffee_table_to_sofa_clearance")
        self.assertEqual(clearance["relation"], "minimum_edge_to_edge")
        self.assertEqual(clearance["target_component_profile_ids"], ["sofa_three_seater", "sofa_two_seater"])
        self.assertEqual(clearance["minimum_clearance_mm"], 450)
        self.assertEqual(clearance["guidance_status"], "draft_non_statutory")

    def test_connected_host_dispatchers_define_the_current_source_inventory(self):
        autocad = registered_ids(AUTOCAD, r'DescribeTool\("([^"]+)"')
        revit = registered_ids(REVIT, r'DescribeTool\("([^"]+)"')
        freecad = registered_ids(FREECAD, r'_tool\("([^"]+)"')
        self.assertEqual(len(autocad), 17)
        self.assertEqual(len(revit), 18)
        self.assertEqual(len(freecad), 17)
        for host, ids in (("autocad", autocad), ("revit", revit), ("freecad", freecad)):
            self.assertTrue(ids)
            self.assertTrue(all(item.startswith(host + ".") for item in ids))
            self.assertIn(host + ".create_floor_plan", ids)
            self.assertIn(host + ".undo_native_action", ids)

    def test_bimcraft_is_discovered_from_runtime_mcp_and_command_catalogues(self):
        source = BIMCRAFT.read_text(encoding="utf-8")
        self.assertIn("tools/list", source)
        self.assertIn("list_commands", source)
        self.assertNotIn("static readonly string[] BimCraftCommands", source)

    def test_mcp_adds_every_verified_live_tool_and_routes_calls_back_to_that_host(self):
        self.assertIn("foreach (NativeToolInfo tool in ReadLiveNativeTools())", self.program)
        self.assertIn("private static List<NativeToolInfo> ReadLiveNativeTools", self.program)
        self.assertIn("HostHandoffStore.ReadConnectorStatus(host, maxAgeSeconds: 30)", self.program)
        self.assertIn("HostHandoffStore.ComputeSchemaHash(schema)", self.program)
        self.assertIn("callable_via_mcp_tools_list = true", self.program)
        self.assertIn("private static object CallDiscoveredNativeTool", self.program)
        self.assertIn("RequestNativeAction(wrapper.RootElement)", self.program)
        self.assertIn("The live schema hash changed. Refresh capabilities and plan again.", self.program)

    def test_mcp_smoke_contract_tracks_required_tools_not_a_fixed_total(self):
        workflow = (ROOT / ".github" / "workflows" / "nextai-native-connector-contract.yml").read_text(encoding="utf-8")
        for name in (
            "nextai.get_architectural_governance",
            "nextai.get_architectural_rulebook",
            "nextai.get_building_typology",
            "nextai.architectural_building_model_v2_contract",
        ):
            self.assertIn(f'"{name}"', workflow)
        self.assertIn("$missingTools.Count -gt 0", workflow)
        self.assertIn("$duplicateTools.Count -gt 0", workflow)
        self.assertNotIn("$tools.Count -ne 39", workflow)

    def test_static_toolbar_observations_are_never_mutation_tools(self):
        self.assertIn("execution_eligible = false", self.program)
        self.assertIn("not callable MCP tools", self.program)
        self.assertIn("NativeToolGuidance(tool.ToolId)", self.program)


if __name__ == "__main__":
    unittest.main(verbosity=2)
