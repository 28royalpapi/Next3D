from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "training/nextai/operator_phase3/extract_buildingsmart_duplex_discipline_views.py"
SPEC = importlib.util.spec_from_file_location("phase3_buildingsmart_duplex_views", SCRIPT)
VIEWS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VIEWS)


class BuildingSmartDuplexDisciplineViewTests(unittest.TestCase):
    def test_architecture_view_title_uses_a_real_line_break(self):
        title = VIEWS.architecture_view_title(
            "Duplex Apartment — model diagnostic projection", "Level 1", 0.0
        )
        self.assertEqual(
            title.splitlines(),
            [
                "Duplex Apartment — model diagnostic projection",
                "ARCHITECTURE — Level 1 (0.000 m storey elevation)",
            ],
        )

    def test_architecture_footer_has_three_visible_provenance_lines(self):
        source_hash = "b" * 64
        footer = VIEWS.architecture_view_footer(source_hash, 6, 4, 2, 10)
        self.assertEqual(len(footer.splitlines()), 3)
        self.assertIn("NOT A CONSTRUCTION DRAWING", footer.splitlines()[0])
        self.assertIn(source_hash, footer.splitlines()[1])
        self.assertIn("stair flights 2", footer.splitlines()[2])
        self.assertIn("not drawing dimensions", footer.splitlines()[2])

    def test_model_bbox_returns_center_and_positive_extents(self):
        result = VIEWS.model_bbox_xy([
            (0.0, -2.0, 0.0), (4.5, -2.0, 3.0),
            (4.5, 1.5, 3.0), (0.0, 1.5, 0.0),
        ])
        self.assertEqual(result["bbox_xy_m"], [0.0, -2.0, 4.5, 1.5])
        self.assertEqual((result["x"], result["y"]), (2.25, -0.25))
        self.assertEqual((result["extent_x_m"], result["extent_y_m"]), (4.5, 3.5))

    def test_model_bbox_rejects_nonfinite_and_degenerate_geometry(self):
        with self.assertRaisesRegex(ValueError, "non-finite"):
            VIEWS.model_bbox_xy([(0.0, 0.0, 0.0), (float("nan"), 1.0, 0.0)])
        with self.assertRaisesRegex(ValueError, "degenerate"):
            VIEWS.model_bbox_xy([(1.0, 0.0, 0.0), (1.0, 1.0, 0.0)])

    def test_architecture_marker_uses_source_geometry_bbox_centre(self):
        class Product:
            def id(self):
                return 42
            def is_a(self):
                return "IfcDoor"
        marker = VIEWS.architecture_marker_record(
            Product(), [(0, 0, 0), (1, 0, 2), (1, 0.2, 2), (0, 0.2, 0)], 3
        )
        self.assertEqual(marker["marker_id"], "D03")
        self.assertEqual(marker["position_basis"], "IFC_WORLD_GEOMETRY_XY_BOUNDING_BOX_CENTRE")
        self.assertEqual((marker["x"], marker["y"]), (0.5, 0.1))
        self.assertTrue(marker["not_a_symbol_or_dimension"])

    def test_space_annotation_is_explicitly_model_bbox_not_drawing_dimension(self):
        label = VIEWS.format_space_extent_label({
            "name": "Living Room", "x": 2.0, "y": 3.0,
            "bbox_xy_m": [0.0, 0.0, 5.2, 3.6],
        })
        self.assertEqual(label["bbox_extent_x_m"], 5.2)
        self.assertEqual(label["bbox_extent_y_m"], 3.6)
        self.assertIn("IFC bbox", label["display_label"])
        self.assertIn("\nIFC bbox", label["display_label"])
        self.assertIn("not a drawing dimension", label["display_label"])

    def test_marker_types_are_limited_to_door_window_and_stair(self):
        self.assertEqual(
            VIEWS.ARCHITECTURE_MARKER_TYPES,
            {"IfcDoor": "D", "IfcWindow": "W", "IfcStair": "S", "IfcStairFlight": "S"},
        )
        self.assertEqual(
            VIEWS.ARCHITECTURE_MARKER_SYMBOLS["IfcStairFlight"],
            VIEWS.ARCHITECTURE_MARKER_SYMBOLS["IfcStair"],
        )

    def test_stair_flight_is_resolved_from_ifc_aggregate_parent(self):
        class Item:
            def __init__(self, step_id, ifc_type):
                self.step_id, self.ifc_type = step_id, ifc_type
            def id(self):
                return self.step_id
            def is_a(self):
                return self.ifc_type

        stair = Item(100, "IfcStair")
        flight = Item(101, "IfcStairFlight")
        class Relation:
            RelatingObject = stair
            RelatedObjects = [flight]
        class Model:
            def by_type(self, name):
                return [Relation()] if name == "IfcRelAggregates" else []
        class Settings:
            USE_WORLD_COORDS = 1
            CONVERT_BACK_UNITS = 2
            def set(self, *_):
                pass
        class Geometry:
            @staticmethod
            def settings():
                return Settings()
            @staticmethod
            def create_shape(settings, product):
                if product.is_a() == "IfcStair":
                    raise RuntimeError("No suitable IfcRepresentation found")
                return SimpleNamespace(geometry=SimpleNamespace(
                    verts=[0.0, 0.0, 0.0, 2.0, 0.0, 0.0,
                           2.0, 0.3, 0.2, 0.0, 0.3, 0.2]
                ))
        fake_ifcopenshell = SimpleNamespace(geom=Geometry)
        markers, skipped = VIEWS.extract_architecture_markers(
            fake_ifcopenshell, Model(), [stair]
        )
        self.assertEqual(len(markers), 1)
        self.assertEqual(markers[0]["ifc_type"], "IfcStairFlight")
        self.assertEqual(markers[0]["marker_id"], "S01")
        self.assertEqual(markers[0]["position_basis"],
                         "IFC_WORLD_GEOMETRY_XY_BOUNDING_BOX_CENTRE")
        self.assertEqual(skipped, [{
            "step_id": 100,
            "ifc_type": "IfcStair",
            "reason": "RuntimeError:No suitable IfcRepresentation found",
        }])

    def test_discipline_filters_are_explicit_and_not_generic_flow_entity_copies(self):
        self.assertIn("IfcSanitaryTerminalType", VIEWS.DISCIPLINE_TYPE_ALLOWLIST["plumbing"])
        self.assertIn("IfcPipeSegmentType", VIEWS.DISCIPLINE_TYPE_ALLOWLIST["plumbing"])
        self.assertIn("IfcCableSegmentType", VIEWS.DISCIPLINE_TYPE_ALLOWLIST["electrical"])
        self.assertIn("IfcLightFixtureType", VIEWS.DISCIPLINE_TYPE_ALLOWLIST["electrical"])
        self.assertIn("IfcSpaceHeaterType", VIEWS.DISCIPLINE_TYPE_ALLOWLIST["heating"])
        self.assertIn("IfcDuctSegmentType", VIEWS.DISCIPLINE_TYPE_ALLOWLIST["ventilation"])
        self.assertNotIn("IfcPipeSegmentType", VIEWS.DISCIPLINE_TYPE_ALLOWLIST["electrical"])

    def test_product_selection_uses_exact_ifc_type_assignments(self):
        products = [SimpleNamespace(id=lambda n=n: n) for n in (1, 2, 3, 4)]
        type_index = {
            1: {"ifc_class": "IfcPipeSegmentType"},
            2: {"ifc_class": "IfcPipeFittingType"},
            3: {"ifc_class": "IfcCableSegmentType"},
            4: {"ifc_class": "IfcLightFixtureType"},
        }
        selected, counts = VIEWS.select_products_by_type(
            products, type_index, VIEWS.DISCIPLINE_TYPE_ALLOWLIST["plumbing"]
        )
        self.assertEqual([item.id() for item in selected], [1, 2])
        self.assertEqual(counts, {"IfcPipeFittingType": 1, "IfcPipeSegmentType": 1})

    def test_space_contained_service_elements_inherit_parent_storey(self):
        class Item:
            def __init__(self, step_id, ifc_type):
                self.step_id = step_id
                self.ifc_type = ifc_type
            def id(self):
                return self.step_id
            def is_a(self, expected=None):
                if expected is None:
                    return self.ifc_type
                return self.ifc_type == expected

        space = Item(10, "IfcSpace")
        sanitary_fixture = Item(20, "IfcFlowTerminal")
        level_wall = Item(30, "IfcWallStandardCase")
        class Relation:
            RelatingStructure = space
            RelatedElements = [sanitary_fixture]
        class Model:
            def by_type(self, name):
                return [Relation()] if name == "IfcRelContainedInSpatialStructure" else []
        assignments = {100: [space, level_wall]}
        nested = VIEWS.include_space_contained_products(
            Model(), {100: Item(100, "IfcBuildingStorey")}, assignments
        )
        self.assertEqual(nested[100], 1)
        self.assertEqual({item.id() for item in assignments[100]}, {10, 20, 30})

    def test_electrical_and_ventilation_are_not_claimed_as_complete_networks(self):
        self.assertIn("IfcCableSegmentType", VIEWS.DISCIPLINE_TYPE_ALLOWLIST["electrical"])
        self.assertEqual(
            VIEWS.SOURCE_COMMIT,
            "7ddf57a201f88a0c213d5322b02ed15e94a60a40",
        )
        self.assertEqual(VIEWS.CANDIDATE_ID,
                         "buildingsmart-duplex-original-four-model-source-set")


if __name__ == "__main__":
    unittest.main(verbosity=2)
