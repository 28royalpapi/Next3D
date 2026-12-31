from __future__ import annotations

from pathlib import Path
import json
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class RevitNativeMepSegmentToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dispatcher = read("adapters/revit/NextAI.Revit/RevitNativeToolDispatcher.cs")

    def test_project_type_catalogue_is_read_only_and_uses_live_project_elements(self):
        self.assertIn('DescribeTool("revit.inspect_mep_types", inspectSchema.RootElement, true)', self.dispatcher)
        start = self.dispatcher.index("private static string InspectMepTypes")
        end = self.dispatcher.index("private static string CreateMepRoute", start)
        implementation = self.dispatcher[start:end]
        self.assertIn("return JsonSerializer.Serialize(new", implementation)
        for type_name in (
            "PipingSystemType", "PipeType", "MechanicalSystemType", "DuctType",
            "ConduitType", "CableTrayType", "Level"
        ):
            self.assertIn("typeof(" + type_name + ")", implementation)
        self.assertIn("id = type.Id.ToString()", implementation)
        self.assertIn("conduit_types = conduitTypes", implementation)
        self.assertIn("cable_tray_types = cableTrayTypes", implementation)
        self.assertIn("is_with_fitting = type.IsWithFitting", implementation)
        self.assertIn("read_only = true", implementation)

    def test_pipe_and_duct_are_real_native_revit_elements(self):
        self.assertIn('DescribeTool("revit.create_mep_segment", mepSegmentSchema.RootElement, false)', self.dispatcher)
        self.assertIn('"revit.create_mep_segment" => CreateMepSegment', self.dispatcher)
        start = self.dispatcher.index("private static string CreateMepSegment")
        end = self.dispatcher.index("private static string CreateMepSchematic", start)
        implementation = self.dispatcher[start:end]
        self.assertIn("Pipe.Create(document, systemTypeId!, curveTypeId, levelId, start, end)", implementation)
        self.assertIn("Duct.Create(document, systemTypeId!, curveTypeId, levelId, start, end)", implementation)
        self.assertIn("document.GetElement(systemId) is not PipingSystemType", implementation)
        self.assertIn("document.GetElement(systemId) is not MechanicalSystemType", implementation)
        self.assertIn("document.GetElement(curveTypeId) is not PipeType", implementation)
        self.assertIn("document.GetElement(curveTypeId) is not DuctType", implementation)

    def test_native_size_length_and_connector_results_are_verified_after_commit(self):
        start = self.dispatcher.index("private static string CreateMepSegment")
        end = self.dispatcher.index("private static string CreateMepSchematic", start)
        implementation = self.dispatcher[start:end]
        for term in (
            "RBS_PIPE_DIAMETER_PARAM", "RBS_CURVE_WIDTH_PARAM", "RBS_CURVE_HEIGHT_PARAM",
            "persistedLengthMm", "connectedConnectorCount", "persistedCurve.ConnectorManager",
            "native_mep_element_read_back = true", "persisted_size_matches = true"
        ):
            self.assertIn(term, implementation)
        for term in (
            "RBS_CONDUIT_DIAMETER_PARAM", "RBS_CABLETRAY_WIDTH_PARAM",
            "RBS_CABLETRAY_HEIGHT_PARAM", "persistedDiameter.AsDouble()",
            "persistedWidth.AsDouble()", "persistedHeight.AsDouble()",
            "document.Delete(resultId)",
            "generated element was removed instead of returning an unverified success receipt",
        ):
            self.assertIn(term, implementation)
        self.assertIn("network_graph_verified = false", implementation)

    def test_native_electrical_conduit_and_cable_tray_segments_are_created_and_verified(self):
        start = self.dispatcher.index("private static string CreateMepSegment")
        end = self.dispatcher.index("private static string CreateMepSchematic", start)
        implementation = self.dispatcher[start:end]
        for evidence in (
            "Conduit.Create(document, curveTypeId, start, end, levelId)",
            "CableTray.Create(document, curveTypeId, start, end, levelId)",
            "document.GetElement(curveTypeId) is not ConduitType",
            "document.GetElement(curveTypeId) is not CableTrayType",
            "RBS_CONDUIT_DIAMETER_PARAM",
            "RBS_CABLETRAY_WIDTH_PARAM",
            "RBS_CABLETRAY_HEIGHT_PARAM",
            "native electrical conduit element",
            "native electrical cable tray element",
            'routeKind is "pipe" or "conduit"',
            'routeKind is "duct" or "cable_tray"',
            "system_type_id = systemTypeId?.ToString()",
        ):
            self.assertIn(evidence, implementation)

    def test_native_route_compiler_supports_all_four_types_with_verified_dimensions(self):
        start = self.dispatcher.index("private static string CreateMepRoute")
        end = self.dispatcher.index("private static string CreateMepSegment", start)
        implementation = self.dispatcher[start:end]
        for evidence in (
            "Conduit.Create(document, curveTypeId, start, end, segmentLevelId)",
            "CableTray.Create(document, curveTypeId, start, end, segmentLevelId)",
            "NewElbowFitting",
            "electricalRouteTypeSupportsFittings = conduitType.IsWithFitting",
            "electricalRouteTypeSupportsFittings = cableTrayType.IsWithFitting",
            'routeKind is "conduit" or "cable_tray"',
            "IsWithFitting flag is true",
            "electrical_route_type_supports_fittings =",
            "RBS_CONDUIT_DIAMETER_PARAM",
            "RBS_CABLETRAY_WIDTH_PARAM",
            "RBS_CABLETRAY_HEIGHT_PARAM",
            "actual_segment_diameters_mm",
            "actual_segment_widths_mm",
            "actual_segment_heights_mm",
            "exact_requested_element_class_read_back = true",
            "persisted_segment_sizes_match_request = true",
            'arguments.TryGetProperty("segment_level_ids", out JsonElement rawSegmentLevelIds)',
            "segmentLevelIds.Add(segmentLevelId)",
            "segmentLevelIds.Add(levelId)",
            "segmentLevelIds[index]",
            "created.ReferenceLevel",
            "persisted.ReferenceLevel",
            "segment_level_ids = segmentLevelIds.Select",
            "cross_level_segments = segmentLevelIds.Distinct().Count() > 1",
            "Revit MEP route read-back failed and cleanup could not prove removal",
        ):
            self.assertIn(evidence, implementation)
        self.assertIn('routeKind is not ("pipe" or "duct" or "conduit" or "cable_tray")', implementation)
        schema_start = self.dispatcher.index("using JsonDocument mepRouteSchema")
        schema_end = self.dispatcher.find("using JsonDocument", schema_start + len("using JsonDocument inspectMepRouteClearanceSchema"))
        self.assertGreater(schema_end, schema_start)
        route_schema = self.dispatcher[schema_start:schema_end]
        self.assertIn('"segment_level_ids":{"type":"array"', route_schema)
        self.assertIn('"maxItems":49', route_schema)
        self.assertIn("connected_to_two_external_project_connectors = externalEndpointConnectionCount == 2", implementation)
        self.assertNotIn("connected_to_external_equipment_or_system", implementation)
        self.assertIn("route_kind must be pipe, duct, conduit, or cable_tray", implementation)
        self.assertIn("full_building_network_graph_verified = false", implementation)
        self.assertIn("start_connection", implementation)
        self.assertIn("end_connection", implementation)
        self.assertIn("ResolveMepEndpointConnector", implementation)
        self.assertIn("HasReciprocalMepConnectorReference", implementation)


    def test_read_only_mep_catalogue_exposes_exact_physical_connector_references(self):
        start = self.dispatcher.index("private static string InspectMepTypes")
        end = self.dispatcher.index("private static ConnectorManager? GetMepConnectorManager", start)
        implementation = self.dispatcher[start:end]
        for field in (
            "mep_connector_inventory", "owner_element_id = owner.Id.ToString()",
            "owner_unique_id = owner.UniqueId", "connector_id = connector.Id",
            "item.ConnectorType == ConnectorType.End",
            "Domain.DomainCableTrayConduit", "origin_mm =",
            "expected_basis_z =", "UnitTypeId.Millimeters",
            "mep_connector_inventory_truncated"
        ):
            self.assertIn(field, implementation)

    def test_route_endpoint_binding_is_exact_paired_domain_and_geometry_checked(self):
        helper_start = self.dispatcher.index("private static Connector ResolveMepEndpointConnector")
        helper_end = self.dispatcher.index("private static bool HasReciprocalMepConnectorReference", helper_start)
        helper = self.dispatcher[helper_start:helper_end]
        route_start = self.dispatcher.index("private static string CreateMepRoute")
        route_end = self.dispatcher.index("private static string CreateMepSegment", route_start)
        route = self.dispatcher[route_start:route_end]
        schema_start = self.dispatcher.index("using JsonDocument mepRouteSchema")
        schema_end = self.dispatcher.find("using JsonDocument", schema_start + len("using JsonDocument inspectMepRouteClearanceSchema"))
        self.assertGreater(schema_end, schema_start)
        schema = self.dispatcher[schema_start:schema_end]
        for field in ('"start_connection":', '"end_connection":', '"element_unique_id":',
                      '"connector_id":', '"expected_origin_mm":', '"expected_basis_z":'):
            self.assertIn(field, schema)
        self.assertIn("if (hasStartConnection != hasEndConnection)", route)
        for guard in (
            "owner.UniqueId", "connector.ConnectorType != ConnectorType.End",
            "RequiredMepConnectorDomain(routeKind)", "connector.IsConnected",
            "connector.Origin.DistanceTo(expectedOrigin)", "actualBasisZ.DotProduct(expectedBasisZ)",
            "actualBasisZ.DotProduct(routeDirection)"
        ):
            self.assertIn(guard, helper)
        self.assertIn("routeStart.ConnectTo(hostStart)", route)
        self.assertIn("routeEnd.ConnectTo(hostEnd)", route)
        self.assertIn("persistedHostStart", route)
        self.assertIn("persistedHostEnd", route)
        self.assertIn("externalEndpointConnectionCount == 2", route)
        self.assertIn("full_building_network_graph_verified = false", route)
        cleanup = route[route.index("catch (Exception verificationError)"):]
        self.assertIn("ResolveMepEndpointConnector(", cleanup)
        self.assertIn("requireUnconnected: true", cleanup)
        self.assertIn("failed post-commit receipt must not leave equipment attached", cleanup)

    def test_endpoint_attachments_are_never_reported_as_full_building_network_acceptance(self):
        start = self.dispatcher.index("private static string CreateMepRoute")
        end = self.dispatcher.index("private static string CreateMepSegment", start)
        implementation = self.dispatcher[start:end]
        self.assertIn("full_building_network_graph_verified = false", implementation)
        self.assertIn("wider building system graph, all branches and connected equipment schedules are not verified", implementation)
        self.assertIn("save_reopen = \"not_performed\"", implementation)

    def test_route_schema_bounds_per_segment_level_ids_to_native_route_capacity(self):
        match = re.search(
            r'using JsonDocument mepRouteSchema = JsonDocument.Parse\("""(.*?)"""\);',
            self.dispatcher,
            re.DOTALL,
        )
        self.assertIsNotNone(match, "Native Revit route schema must remain explicitly declared.")
        schema = json.loads(match.group(1))
        level_ids = schema["properties"]["segment_level_ids"]
        self.assertEqual(level_ids["type"], "array")
        self.assertEqual(level_ids["items"]["type"], "string")
        self.assertEqual(level_ids["items"]["pattern"], "^[0-9]+$")
        self.assertEqual(level_ids["minItems"], 1)
        self.assertEqual(level_ids["maxItems"], 49)
        self.assertNotIn("segment_level_ids", schema["required"])

    def test_revit_route_clearance_tool_uses_native_solid_intersection_and_live_document_identity(self):
        self.assertIn('DescribeTool("revit.inspect_mep_route_clearance", inspectMepRouteClearanceSchema.RootElement, true)', self.dispatcher)
        self.assertIn('"revit.inspect_mep_route_clearance" => InspectMepRouteClearance', self.dispatcher)
        start = self.dispatcher.index("private static string InspectMepRouteClearance")
        end = self.dispatcher.index("private static ConnectorManager? GetMepConnectorManager", start)
        implementation = self.dispatcher[start:end]
        for evidence in (
            "GeometryCreationUtilities.CreateExtrusionGeometry",
            "ElementIntersectsSolidFilter(envelope)",
            "WhereElementIsNotElementType()",
            "allowedEndpointIds",
            "owner.UniqueId",
            "obstruction_inventory_truncated",
            "RevitLinkInstance",
            'status = everyRouteClear ? "clear" : "obstructed_or_incomplete"',
            "ActiveDocumentId(document)",
            "read_only = true",
        ):
            self.assertIn(evidence, implementation)
        schema_start = self.dispatcher.index("using JsonDocument inspectMepRouteClearanceSchema")
        schema_end = self.dispatcher.index("using JsonDocument selectSchema", schema_start)
        self.assertIn('"profile_width_mm"', self.dispatcher[schema_start:schema_end])
        self.assertIn('"profile_depth_mm"', self.dispatcher[schema_start:schema_end])
        self.assertIn('"allowed_endpoint_elements"', self.dispatcher[schema_start:schema_end])

    def test_revit_opening_inventory_exposes_exact_hosted_opening_boundary_and_floor_identity(self):
        self.assertIn('DescribeTool("revit.inspect_mep_openings", inspectMepOpeningsSchema.RootElement, true)', self.dispatcher)
        start = self.dispatcher.index("private static string InspectMepOpenings")
        end = self.dispatcher.index("private static string InspectMepRouteClearance", start)
        implementation = self.dispatcher[start:end]
        for evidence in (
            "typeof(Opening)", "typeof(Floor)", "opening.Host",
            "opening.BoundaryRect", "opening.BoundaryCurves",
            "host_element_id", "host_unique_id",
            "openings_truncated", "floors_truncated",
            "linked_model_count",
        ):
            self.assertIn(evidence, implementation)

    def test_native_tee_action_uses_three_exact_pipe_or_duct_connectors_and_reciprocal_readback(self):
        self.assertIn('DescribeTool("revit.create_mep_tee", mepTeeSchema.RootElement, false)', self.dispatcher)
        self.assertIn('"revit.create_mep_tee" => CreateMepTee', self.dispatcher)
        start = self.dispatcher.index("private static string CreateMepTee")
        end = self.dispatcher.index("private static string InspectMepNetwork", start)
        implementation = self.dispatcher[start:end]
        for evidence in (
            "document.Create.NewTeeFitting(runStart, runEnd, branch)",
            "ResolveMepTeeConnector",
            "Distinct().Count() != 3",
            "runStart.Origin.DistanceTo(branch.Origin)",
            "fittingManager.Connectors.Size != 3",
            "input.IsConnected",
            "reference.Owner.Id.Equals(input.Owner.Id)",
            "transaction.RollBack()",
            "remove unverified Revit MEP tee fitting",
            "document.Delete(fittingId)",
            "all_three_reciprocal_references_present = true",
        ):
            self.assertIn(evidence, implementation)
        undo = self.dispatcher[self.dispatcher.index("private static string UndoNativeAction"):]
        self.assertIn('"revit.create_mep_tee"', undo)

    def test_native_network_audit_traverses_physical_connector_allrefs_and_checks_expected_component(self):
        self.assertIn('DescribeTool("revit.inspect_mep_network", inspectMepNetworkSchema.RootElement, true)', self.dispatcher)
        self.assertIn('"revit.inspect_mep_network" => InspectMepNetwork', self.dispatcher)
        start = self.dispatcher.index("private static string InspectMepNetwork")
        end = self.dispatcher.index("private static string CreateMepSegment", start)
        implementation = self.dispatcher[start:end]
        for evidence in (
            "GetMepConnectorManager(owner)",
            "connector.AllRefs.Cast<Connector>()",
            "connector.IsConnected",
            "discovered.SetEquals(expected)",
            "unexpectedOpenConnectors",
            "permittedOpen.Contains",
            "inventory_truncated = truncated",
            'status = graphVerified ? "connected_component_verified" : "connected_component_incomplete"',
        ):
            self.assertIn(evidence, implementation)

    def test_limits_avoid_claiming_connected_or_engineering_verified_systems(self):
        start = self.dispatcher.index("private static string CreateMepSegment")
        end = self.dispatcher.index("private static string CreateMepSchematic", start)
        implementation = self.dispatcher[start:end]
        self.assertIn("connected_to_other_native_element = false", implementation)
        self.assertIn("network_graph_verified = false", implementation)
        self.assertIn("Hydraulic/airflow sizing", implementation)
        self.assertIn("building-code compliance", implementation)
        undo = self.dispatcher[self.dispatcher.index("private static string UndoNativeAction"):]
        self.assertIn('"revit.create_mep_segment"', undo)


if __name__ == "__main__":
    unittest.main()
