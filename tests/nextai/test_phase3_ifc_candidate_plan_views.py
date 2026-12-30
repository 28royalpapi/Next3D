import importlib.util
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "training/nextai/operator_phase3/extract_ifc_candidate_plan_views.py"
SPEC = importlib.util.spec_from_file_location("phase3_ifc_candidate_plan_views", SCRIPT)
VIEWS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VIEWS)


class IfcCandidateViewGeometryTests(unittest.TestCase):
    def test_triangle_intersection_returns_cross_section_line(self):
        triangle = [(0.0, 0.0, 0.0), (2.0, 0.0, 2.0), (0.0, 2.0, 2.0)]
        segment = VIEWS.triangle_plane_intersection(triangle, 1.0)
        self.assertIsNotNone(segment)
        self.assertEqual(segment, ((1.0, 0.0), (0.0, 1.0)))

    def test_triangle_outside_plane_returns_no_segment(self):
        triangle = [(0.0, 0.0, 3.0), (2.0, 0.0, 4.0), (0.0, 2.0, 5.0)]
        self.assertIsNone(VIEWS.triangle_plane_intersection(triangle, 1.0))

    def test_coplanar_triangle_returns_a_boundary_segment(self):
        triangle = [(0.0, 0.0, 1.0), (2.0, 0.0, 1.0), (0.0, 2.0, 1.0)]
        self.assertIsNotNone(VIEWS.triangle_plane_intersection(triangle, 1.0))

    def test_deduplicates_projected_edges(self):
        segments = [
            ((0.0, 0.0), (1.0, 0.0)),
            ((1.0, 0.0), (0.0, 0.0)),
            ((0.0, 0.0), (0.0, 1.0)),
        ]
        self.assertEqual(len(VIEWS._deduplicate_segments(segments)), 2)

    def test_service_endpoint_containment_against_architecture_bounds(self):
        bounds = [0.0, 0.0, 10.0, 10.0]
        inside = [
            ((1.0, 1.0), (9.0, 9.0)),
            ((0.0, 5.0), (10.0, 5.0)),
        ]
        partially_outside = [
            ((1.0, 1.0), (9.0, 9.0)),
            ((0.0, 5.0), (12.0, 5.0)),
        ]
        self.assertEqual(VIEWS._segment_endpoint_bounds_containment(inside, bounds), 1.0)
        self.assertEqual(VIEWS._segment_endpoint_bounds_containment(partially_outside, bounds), 0.75)
        self.assertIsNone(VIEWS._segment_endpoint_bounds_containment([], bounds))
        self.assertIsNone(VIEWS._segment_endpoint_bounds_containment(inside, None))

    def test_segments_report_world_xy_bounds_for_registration_review(self):
        segments = [
            ((1.0, 2.0), (4.0, -1.0)),
            ((-3.0, 5.0), (2.0, 3.0)),
        ]
        self.assertEqual(VIEWS._segments_xy_bounds_m(segments), [-3.0, -1.0, 4.0, 5.0])
        self.assertIsNone(VIEWS._segments_xy_bounds_m([]))

    def test_empty_ifc_storey_is_reported_as_nonrenderable_not_as_an_image(self):
        self.assertEqual(VIEWS._view_status([]), "NO_RENDERABLE_GEOMETRY")
        self.assertEqual(VIEWS._view_status([((0.0, 0.0), (1.0, 0.0))]), "RENDERED_REVIEW_CANDIDATE")

    def test_architecture_defaults_to_horizontal_section_and_can_use_explicit_footprint(self):
        self.assertEqual(VIEWS._resolve_view_mode("architecture"), "section")
        self.assertEqual(VIEWS._resolve_view_mode("mep"), "footprint")
        self.assertEqual(VIEWS._resolve_view_mode("architecture", "footprint"), "footprint")
        with self.assertRaisesRegex(ValueError, "reserved for architecture"):
            VIEWS._resolve_view_mode("mep", "section")
        with self.assertRaisesRegex(ValueError, "Unsupported IFC review view mode"):
            VIEWS._resolve_view_mode("architecture", "elevation")

    def test_extracts_project_slug_from_registry_url(self):
        candidate = {
            "id": "ifc-bench-duplex-twin-houses",
            "source_page_url": "https://huggingface.co/datasets/ifc-bench/ifc-bench/tree/main/projects/duplex",
        }
        self.assertEqual(VIEWS._source_project_slug(candidate), "duplex")


    def test_storey_assignment_includes_aggregated_spaces_and_contained_elements(self):
        class FakeEntity:
            def __init__(self, entity_id, name, elevation=None, ifc_type="IfcWall"):
                self._id = entity_id
                self.Name = name
                self.Elevation = elevation
                self._ifc_type = ifc_type

            def id(self):
                return self._id

            def is_a(self):
                return self._ifc_type

        class FakeModel:
            def __init__(self):
                self.storey = FakeEntity(10, "Level 1", 0.0, "IfcBuildingStorey")
                self.space = FakeEntity(20, "Kitchen", None, "IfcSpace")
                self.wall = FakeEntity(30, "Kitchen wall", None, "IfcWall")
                self.aggregate = type("RelAggregate", (), {
                    "RelatingObject": self.storey,
                    "RelatedObjects": [self.space],
                })()
                self.contained = type("RelContained", (), {
                    "RelatingStructure": self.storey,
                    "RelatedElements": [self.wall],
                })()

            def by_type(self, name):
                if name == "IfcBuildingStorey":
                    return [self.storey]
                if name == "IfcRelAggregates":
                    return [self.aggregate]
                if name == "IfcRelContainedInSpatialStructure":
                    return [self.contained]
                return []

        storeys, assigned = VIEWS._storey_assignments(FakeModel())
        self.assertEqual(list(storeys), [10])
        self.assertEqual({item.id() for item in assigned[10]}, {20, 30})


    def test_distribution_system_inventory_counts_assigned_members_and_ports(self):
        class FakeEntity:
            def __init__(self, entity_id, name, ifc_type):
                self._id = entity_id
                self.Name = name
                self.LongName = None
                self.Description = None
                self.ObjectType = None
                self.PredefinedType = "NOTDEFINED"
                self._ifc_type = ifc_type

            def id(self):
                return self._id

            def is_a(self):
                return self._ifc_type

        class FakeModel:
            def __init__(self):
                self.system = FakeEntity(1, "Domestic cold water", "IfcDistributionSystem")
                self.pipe = FakeEntity(2, "Pipe segment", "IfcFlowSegment")
                self.fitting = FakeEntity(3, "Elbow", "IfcFlowFitting")
                self.group = type("RelAssignsToGroup", (), {
                    "RelatingGroup": self.system,
                    "RelatedObjects": [self.pipe, self.fitting, self.pipe],
                })()
                self.port_link = object()
                self.port_element = object()

            def by_type(self, name):
                values = {
                    "IfcRelAssignsToGroup": [self.group],
                    "IfcDistributionSystem": [self.system],
                    "IfcRelConnectsPorts": [self.port_link],
                    "IfcRelConnectsPortToElement": [self.port_element],
                }
                return values.get(name, [])

        result = VIEWS._distribution_system_catalogue(FakeModel())
        self.assertEqual(result["distribution_system_count"], 1)
        self.assertEqual(result["systems"][0]["name"], "Domestic cold water")
        self.assertEqual(result["systems"][0]["assigned_member_count"], 2)
        self.assertEqual(
            result["systems"][0]["assigned_member_type_counts"],
            {"IfcFlowFitting": 1, "IfcFlowSegment": 1},
        )
        self.assertEqual(result["port_connection_relationship_count"], 1)
        self.assertEqual(result["port_to_element_relationship_count"], 1)


    def test_distribution_system_inventory_uses_ifc2x3_ifcsystem(self):
        class FakeEntity:
            def __init__(self, entity_id, name, ifc_type):
                self._id = entity_id
                self.Name = name
                self._ifc_type = ifc_type

            def id(self):
                return self._id

            def is_a(self):
                return self._ifc_type

        class FakeModel:
            schema = "IFC2X3"

            def __init__(self):
                self.system = FakeEntity(10, "Domestic cold water", "IfcSystem")
                self.pipe = FakeEntity(11, "Pipe", "IfcFlowSegment")
                self.group = type("RelAssignsToGroup", (), {
                    "RelatingGroup": self.system,
                    "RelatedObjects": [self.pipe],
                })()

            def by_type(self, name):
                if name == "IfcDistributionSystem":
                    raise RuntimeError("Entity with name 'IfcDistributionSystem' not found in schema 'IFC2X3'")
                if name == "IfcSystem":
                    return [self.system]
                if name == "IfcRelAssignsToGroup":
                    return [self.group]
                if name in {"IfcRelConnectsPorts", "IfcRelConnectsPortToElement"}:
                    raise RuntimeError(f"Entity {name} is not available")
                return []

        result = VIEWS._distribution_system_catalogue(FakeModel())
        self.assertEqual(result["system_entity_type"], "IfcSystem")
        self.assertEqual(result["distribution_system_count"], 1)
        self.assertEqual(result["systems"][0]["assigned_member_type_counts"], {"IfcFlowSegment": 1})
        self.assertEqual(result["port_connection_relationship_count"], 0)


    def test_exact_distribution_system_selection_builds_relationship_graph(self):
        class FakeEntity:
            def __init__(self, entity_id, name, ifc_type, parents=()):
                self._id = entity_id
                self.Name = name
                self.ObjectType = None
                self._ifc_type = ifc_type
                self.parents = set(parents) | {ifc_type}

            def id(self):
                return self._id

            def is_a(self, type_name=None):
                return self._ifc_type if type_name is None else type_name in self.parents

        class FakeModel:
            def __init__(self):
                self.system = FakeEntity(100, "Sanitary Riser", "IfcDistributionSystem")
                self.other_system = FakeEntity(101, "Unrelated", "IfcDistributionSystem")
                self.level_one = FakeEntity(10, "Level 1", "IfcBuildingStorey")
                self.level_two = FakeEntity(20, "Level 2", "IfcBuildingStorey")
                self.pipe = FakeEntity(200, "Pipe", "IfcPipeSegment", ["IfcDistributionElement"])
                self.fitting = FakeEntity(201, "Elbow", "IfcPipeFitting", ["IfcDistributionElement"])
                self.uncontained_pipe = FakeEntity(202, "Uncontained pipe", "IfcPipeSegment", ["IfcDistributionElement"])
                self.port_a = FakeEntity(300, "Port A", "IfcDistributionPort")
                self.port_b = FakeEntity(301, "Port B", "IfcDistributionPort")
                self.unrelated_pipe = FakeEntity(203, "Other pipe", "IfcPipeSegment", ["IfcDistributionElement"])
                self.group = type("RelAssignsToGroup", (), {
                    "RelatingGroup": self.system,
                    "RelatedObjects": [self.pipe, self.fitting, self.uncontained_pipe, self.port_a, self.port_b],
                })()
                self.other_group = type("RelAssignsToGroup", (), {
                    "RelatingGroup": self.other_system,
                    "RelatedObjects": [self.unrelated_pipe],
                })()
                self.port_link = type("RelConnectsPorts", (), {
                    "RelatingPort": self.port_a, "RelatedPort": self.port_b,
                })()
                self.pipe_link = type("RelConnectsPortToElement", (), {
                    "RelatingPort": self.port_a, "RelatedElement": self.pipe,
                })()
                self.fitting_link = type("RelConnectsPortToElement", (), {
                    "RelatingPort": self.port_b, "RelatedElement": self.fitting,
                })()
                self.level_one_relation = type("RelContainedInSpatialStructure", (), {
                    "RelatingStructure": self.level_one, "RelatedElements": [self.pipe],
                })()
                self.level_two_relation = type("RelContainedInSpatialStructure", (), {
                    "RelatingStructure": self.level_two, "RelatedElements": [self.fitting],
                })()

            def by_type(self, name):
                return {
                    "IfcDistributionSystem": [self.system, self.other_system],
                    "IfcBuildingStorey": [self.level_one, self.level_two],
                    "IfcRelAssignsToGroup": [self.group, self.other_group],
                    "IfcRelContainedInSpatialStructure": [self.level_one_relation, self.level_two_relation],
                    "IfcRelConnectsPorts": [self.port_link],
                    "IfcRelConnectsPortToElement": [self.pipe_link, self.fitting_link],
                }.get(name, [])

        model = FakeModel()
        selected = VIEWS._distribution_system_members(model, 100)
        self.assertEqual(selected["system"].Name, "Sanitary Riser")
        self.assertEqual(selected["member_ids"], {200, 201, 202, 300, 301})
        self.assertEqual(
            selected["member_entity_type_counts"],
            {"IfcDistributionPort": 2, "IfcPipeFitting": 1, "IfcPipeSegment": 2},
        )
        self.assertEqual(selected["system_mep_member_count"], 3)
        self.assertEqual(selected["member_storey_containment_counts"], {"Level 1": 1, "Level 2": 1})
        self.assertEqual(selected["system_mep_members_with_storey_containment_count"], 2)
        self.assertEqual(selected["system_mep_members_without_storey_containment_count"], 1)
        self.assertEqual(selected["system_port_count"], 2)
        self.assertEqual(selected["connected_port_pair_count"], 1)
        self.assertEqual(selected["port_to_element_relation_count"], 2)
        self.assertEqual(selected["connectivity_graph_node_count"], 5)
        self.assertEqual(selected["connectivity_graph_edge_count"], 3)
        self.assertEqual(selected["connectivity_graph_component_count"], 2)
        self.assertEqual(selected["connectivity_graph_largest_component_node_count"], 4)
        self.assertIn("not a certification", selected["connectivity_scope"])

    def test_exact_distribution_system_selection_fails_closed_for_unknown_id(self):
        class FakeModel:
            def by_type(self, name):
                return {"IfcDistributionSystem": [], "IfcSystem": []}.get(name, [])

        with self.assertRaisesRegex(ValueError, "exposes no IfcDistributionSystem"):
            VIEWS._distribution_system_members(FakeModel(), 12345)

    def test_system_storey_filter_keeps_only_member_mep_products(self):
        class FakeProduct:
            def __init__(self, entity_id, ifc_type, parents=()):
                self._id = entity_id
                self._ifc_type = ifc_type
                self.parents = set(parents) | {ifc_type}

            def id(self):
                return self._id

            def is_a(self, type_name=None):
                return self._ifc_type if type_name is None else type_name in self.parents

        system_pipe = FakeProduct(11, "IfcPipeSegment", ["IfcDistributionElement"])
        other_system_pipe = FakeProduct(12, "IfcPipeSegment", ["IfcDistributionElement"])
        system_port = FakeProduct(13, "IfcDistributionPort")
        storey_wall = FakeProduct(14, "IfcWall", ["IfcBuildingElement"])
        selected = VIEWS._system_mep_products(
            [system_pipe, other_system_pipe, system_port, storey_wall],
            {11, 13},
        )
        self.assertEqual([item.id() for item in selected], [11])

    def test_system_slug_is_filename_safe_and_deterministic(self):
        self.assertEqual(VIEWS._system_slug("Domestic Cold Water / Riser #3", 681143), "domestic-cold-water-riser-3")
        self.assertEqual(VIEWS._system_slug(None, 681143), "system-681143")

    def test_mep_filter_accepts_specialised_ifc4_distribution_elements(self):
        class FakeProduct:
            def __init__(self, exact, parents):
                self.exact = exact
                self.parents = set(parents)

            def is_a(self, type_name=None):
                return self.exact if type_name is None else type_name in self.parents

        pipe = FakeProduct("IfcPipeSegment", {"IfcPipeSegment", "IfcDistributionElement"})
        duct = FakeProduct("IfcDuctSegment", {"IfcDuctSegment", "IfcDistributionElement"})
        heater = FakeProduct("IfcSpaceHeater", {"IfcSpaceHeater", "IfcDistributionElement"})
        wall = FakeProduct("IfcWall", {"IfcWall", "IfcBuildingElement"})
        self.assertTrue(VIEWS._is_mep_product(pipe))
        self.assertTrue(VIEWS._is_mep_product(duct))
        self.assertTrue(VIEWS._is_mep_product(heater))
        self.assertFalse(VIEWS._is_mep_product(wall))


    def test_normalises_storey_elevations_to_metres(self):
        self.assertAlmostEqual(VIEWS._elevation_to_metres(-150.0, 0.001), -0.15)
        self.assertAlmostEqual(VIEWS._elevation_to_metres(3750.0, 0.001), 3.75)
        self.assertAlmostEqual(VIEWS._elevation_to_metres(3.75, 1.0), 3.75)


    def test_projected_footprint_removes_internal_mesh_diagonal(self):
        vertices = [
            (0.0, 0.0, 0.0),
            (2.0, 0.0, 0.0),
            (2.0, 1.0, 0.0),
            (0.0, 1.0, 0.0),
        ]
        faces = [0, 1, 2, 0, 2, 3]
        segments = VIEWS._projected_footprint_segments(
            vertices, faces, simplify_tolerance_m=0.0
        )
        self.assertEqual(len(segments), 4)
        endpoints = {point for segment in segments for point in segment}
        self.assertEqual(
            endpoints,
            {(0.0, 0.0), (2.0, 0.0), (2.0, 1.0), (0.0, 1.0)},
        )

    def test_rejects_source_url_without_project_path(self):
        with self.assertRaisesRegex(ValueError, "Invalid source_page_url"):
            VIEWS._source_project_slug({"source_page_url": "https://example.com/model.ifc"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
