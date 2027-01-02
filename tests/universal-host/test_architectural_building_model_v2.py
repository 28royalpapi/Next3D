from __future__ import annotations

import json
import math
import sys
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
UNIVERSAL = ROOT / "adapters" / "universal-host"
if str(UNIVERSAL) not in sys.path:
    sys.path.insert(0, str(UNIVERSAL))

from architectural_building_model_v2 import (  # noqa: E402
    ArchitecturalBuildingModelError,
    validate_architectural_building_model_v2,
)


IDENTITY = [
    1, 0, 0, 0,
    0, 1, 0, 0,
    0, 0, 1, 0,
    0, 0, 0, 1,
]


def translated(x=0, y=0, z=0):
    return [
        1, 0, 0, x,
        0, 1, 0, y,
        0, 0, 1, z,
        0, 0, 0, 1,
    ]


def frame(identifier, kind, parent=None, transform=None, origin=(0, 0, 0)):
    result = {
        "id": identifier,
        "kind": kind,
        "origin_mm": list(origin),
        "x_axis": [1, 0, 0],
        "y_axis": [0, 1, 0],
        "z_axis": [0, 0, 1],
        "units": "mm",
    }
    if parent is not None:
        result["parent_frame_id"] = parent
        result["transform_to_parent"] = transform or IDENTITY
    return result


def linear_ring(points):
    return {"kind": "linear", "points": [list(point) for point in points]}


def geometry(points, holes=None):
    return {
        "kind": "polygon",
        "components": [{
            "outer_ring": linear_ring(points),
            "holes": [linear_ring(hole) for hole in (holes or [])],
        }],
    }


def curve_geometry(segments):
    return {
        "kind": "polygon",
        "components": [{
            "outer_ring": {"kind": "curve_chain", "segments": segments},
            "holes": [],
        }],
    }


def multipolygon(components):
    return {
        "kind": "multipolygon",
        "components": [
            {"outer_ring": linear_ring(points), "holes": []}
            for points in components
        ],
    }


L_SHAPE = [
    (0, 0), (12000, 0), (12000, 6000),
    (6000, 6000), (6000, 12000), (0, 12000),
]
STAIR_HOLE = [(2000, 2000), (4000, 2000), (4000, 4000), (2000, 4000)]


def opening(identifier, wall_id="wall-ground", station=1000, width=900):
    return {
        "id": identifier,
        "kind": "door",
        "host_wall_id": wall_id,
        "station_mm": station,
        "width_mm": width,
        "height_mm": 2100,
        "dimension_status": "confirmed",
    }


def level(level_id, name, elevation, frame_id, *, include_stair_void=False,
          overlapping_room=False, opening_width=900):
    spaces = [{
        "id": f"space-{level_id}",
        "name": "Gallery / central hall",
        "space_type": "gallery",
        "geometry": geometry(L_SHAPE, [STAIR_HOLE]),
        "boundary_wall_ids": [f"wall-{level_id}"],
        "adjacent_to": [],
        "separated_from": [],
        "dimension_status": "derived",
        "target_area_m2": 104.0,
    }]
    if overlapping_room:
        spaces.append({
            "id": f"space-overlap-{level_id}",
            "name": "Overlapping studio",
            "space_type": "studio",
            "geometry": geometry([
                (5000, 5000), (9000, 5000), (9000, 9000), (5000, 9000)
            ]),
            "dimension_status": "proposed",
        })
    voids = []
    if include_stair_void:
        voids.append({
            "id": "stair-void-first",
            "kind": "stairwell",
            "geometry": geometry(STAIR_HOLE),
            "extends_to_level_ids": ["ground", "first"],
        })
    return {
        "id": level_id,
        "name": name,
        "elevation_mm": elevation,
        "coordinate_frame_id": frame_id,
        "floor_plate": geometry(L_SHAPE),
        "floor_to_floor_height_mm": 3000 if level_id == "ground" else None,
        "clear_ceiling_height_mm": 2700 if level_id == "ground" else None,
        "slab_thickness_mm": 200 if level_id == "ground" else None,
        "spaces": spaces,
        "walls": [{
            "id": f"wall-{level_id}",
            "wall_type": "external",
            "geometry": {
                "segments": [{
                    "kind": "line",
                    "start_mm": [0, 0],
                    "end_mm": [12000, 0],
                }],
                "closed": False,
            },
            "thickness_mm": 200,
            "height_mm": 3000,
            "host_space_ids": [f"space-{level_id}"],
        }],
        "openings": [opening(f"entry-{level_id}", f"wall-{level_id}", 1000, opening_width)],
        "voids": voids,
        "vertical_routes": [],
    }


def sample_model():
    return {
        "schema_version": "nextai.architectural-building-model.v2",
        "units": "mm",
        "geometry_tolerance_mm": 2.0,
        "project": {
            "id": "project-v2",
            "name": "Irregular geometry acceptance",
            "design_stage": "schematic",
            "jurisdiction_status": "unknown",
            "jurisdiction": None,
            "authority": None,
            "code_basis_id": None,
        },
        "site": {
            "id": "site-main",
            "coordinate_frame_id": "site-frame",
            "boundary": geometry([
                (0, 0), (50000, 0), (50000, 50000), (0, 50000)
            ]),
        },
        "coordinate_frames": [
            frame("site-frame", "site"),
            frame("building-frame", "building", "site-frame", IDENTITY),
            frame("ground-frame", "level", "building-frame", IDENTITY),
            frame("first-frame", "level", "building-frame", translated(z=3000), origin=(0, 0, 3000)),
        ],
        "buildings": [{
            "id": "building-main",
            "name": "Irregular multi-storey building",
            "site_id": "site-main",
            "coordinate_frame_id": "building-frame",
            "footprint": geometry(L_SHAPE),
            "grids": [{
                "id": "skewed-grid",
                "kind": "skewed",
                "coordinate_frame_id": "building-frame",
                "origin_mm": [0, 0],
                "x_axis_vector": [1, 0],
                "y_axis_vector": [0.2, 1],
                "axes": [
                    {"id": "A", "axis_kind": "x", "coordinate": 0},
                    {"id": "B", "axis_kind": "x", "coordinate": 6000},
                    {"id": "1", "axis_kind": "y", "coordinate": 0},
                    {"id": "2", "axis_kind": "y", "coordinate": 6000},
                ],
            }],
            "levels": [
                level("ground", "Ground Floor", 0, "ground-frame"),
                level("first", "First Floor", 3000, "first-frame", include_stair_void=True),
            ],
        }],
        "uncertainty_register": [],
        "planning_disposition": "actions_proposed",
        "mutation_permitted": False,
    }


class ArchitecturalBuildingModelV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads(
            (UNIVERSAL / "architectural-building-model.v2.schema.json").read_text(encoding="utf-8")
        )

    def test_schema_is_valid_draft_2020_12_and_separates_v2_from_v1(self):
        Draft202012Validator.check_schema(self.schema)
        self.assertEqual(
            self.schema["properties"]["schema_version"]["const"],
            "nextai.architectural-building-model.v2",
        )
        self.assertIn("geometry_tolerance_mm", self.schema["required"])
        self.assertIn("polygon", self.schema["$defs"]["geometry"]["properties"]["kind"]["enum"])
        self.assertIn("multipolygon", self.schema["$defs"]["geometry"]["properties"]["kind"]["enum"])

    def test_l_shaped_multilevel_sample_conforms_to_the_model_facing_schema(self):
        validator = Draft202012Validator(self.schema)
        errors = sorted(
            validator.iter_errors(sample_model()),
            key=lambda error: list(map(str, error.absolute_path)),
        )
        self.assertEqual(
            errors, [],
            "\\n".join(
                ".".join(map(str, error.absolute_path)) + ": " + error.message
                for error in errors
            ),
        )

    def test_l_shaped_rooms_with_holes_and_two_levels_validate_and_area_is_derived(self):
        result = validate_architectural_building_model_v2(sample_model())
        self.assertEqual(result["building_count"], 1)
        self.assertEqual(result["buildings"][0]["level_count"], 2)
        areas = result["buildings"][0]["levels"][0]["space_areas_m2"]
        self.assertAlmostEqual(areas["space-ground"], 104.0, places=4)
        self.assertEqual(result["code_compliance_status"], "NOT_ASSESSED")
        self.assertEqual(result["native_execution_status"], "NOT_EXECUTED")

    def test_stair_route_can_reference_void_on_connected_upper_level(self):
        model = sample_model()
        model["buildings"][0]["levels"][0]["vertical_routes"] = [{
            "id": "main-stair",
            "kind": "stair",
            "lower_level_id": "ground",
            "upper_level_id": "first",
            "footprint": geometry(STAIR_HOLE),
            "clear_width_mm": 1200,
            "stair_shape": "dog_leg",
            "stairwell_void_id": "stair-void-first",
        }]
        result = validate_architectural_building_model_v2(model)
        self.assertEqual(result["buildings"][0]["level_count"], 2)

    def test_curved_arc_boundary_is_flattened_with_explicit_tolerance(self):
        model = sample_model()
        d_shape = curve_geometry([
            {"kind": "line", "start_mm": [0, 0], "end_mm": [10000, 0]},
            {"kind": "arc", "center_mm": [5000, 0], "radius_mm": 5000,
             "start_angle_degrees": 0, "sweep_angle_degrees": 180},
        ])
        building = model["buildings"][0]
        building["footprint"] = d_shape
        building["grids"] = []
        building["levels"] = [{
            "id": "ground",
            "name": "Ground",
            "elevation_mm": 0,
            "coordinate_frame_id": "ground-frame",
            "floor_plate": d_shape,
            "spaces": [{
                "id": "d-room", "name": "D-shaped hall", "space_type": "hall",
                "geometry": d_shape, "dimension_status": "measured",
            }],
            "walls": [], "openings": [], "voids": [], "vertical_routes": [],
        }]
        result = validate_architectural_building_model_v2(model)
        area = result["buildings"][0]["levels"][0]["space_areas_m2"]["d-room"]
        self.assertAlmostEqual(area, 39.27, delta=0.15)

    def test_cubic_bezier_boundary_is_supported(self):
        model = sample_model()
        k = 2209.0
        bezier_loop = curve_geometry([
            {"kind": "cubic_bezier", "control_points_mm": [[10000, 6000], [10000, 6000 + k], [6000 + k, 10000], [6000, 10000]]},
            {"kind": "cubic_bezier", "control_points_mm": [[6000, 10000], [6000 - k, 10000], [2000, 6000 + k], [2000, 6000]]},
            {"kind": "cubic_bezier", "control_points_mm": [[2000, 6000], [2000, 6000 - k], [6000 - k, 2000], [6000, 2000]]},
            {"kind": "cubic_bezier", "control_points_mm": [[6000, 2000], [6000 + k, 2000], [10000, 6000 - k], [10000, 6000]]},
        ])
        building = model["buildings"][0]
        building["footprint"] = bezier_loop
        building["grids"] = []
        building["levels"] = [{
            "id": "ground", "name": "Ground", "elevation_mm": 0,
            "coordinate_frame_id": "ground-frame", "floor_plate": bezier_loop,
            "spaces": [{"id": "curved-room", "name": "Curved room", "space_type": "lounge",
                        "geometry": bezier_loop, "dimension_status": "proposed"}],
            "walls": [], "openings": [], "voids": [], "vertical_routes": [],
        }]
        result = validate_architectural_building_model_v2(model)
        self.assertGreater(result["buildings"][0]["levels"][0]["space_areas_m2"]["curved-room"], 45.0)

    def test_rational_nurbs_boundaries_are_supported(self):
        model = sample_model()
        weight = 0.7071067811865476
        nurbs_loop = curve_geometry([
            {"kind": "nurbs", "degree": 2,
             "control_points_mm": [[10000, 6000], [10000, 10000], [6000, 10000]],
             "knots": [0, 0, 0, 1, 1, 1], "weights": [1, weight, 1]},
            {"kind": "nurbs", "degree": 2,
             "control_points_mm": [[6000, 10000], [2000, 10000], [2000, 6000]],
             "knots": [0, 0, 0, 1, 1, 1], "weights": [1, weight, 1]},
            {"kind": "nurbs", "degree": 2,
             "control_points_mm": [[2000, 6000], [2000, 2000], [6000, 2000]],
             "knots": [0, 0, 0, 1, 1, 1], "weights": [1, weight, 1]},
            {"kind": "nurbs", "degree": 2,
             "control_points_mm": [[6000, 2000], [10000, 2000], [10000, 6000]],
             "knots": [0, 0, 0, 1, 1, 1], "weights": [1, weight, 1]},
        ])
        building = model["buildings"][0]
        building["footprint"] = nurbs_loop
        building["grids"] = []
        building["levels"] = [{
            "id": "ground", "name": "Ground", "elevation_mm": 0,
            "coordinate_frame_id": "ground-frame", "floor_plate": nurbs_loop,
            "spaces": [{"id": "nurbs-room", "name": "NURBS room", "space_type": "gallery",
                        "geometry": nurbs_loop, "dimension_status": "proposed"}],
            "walls": [], "openings": [], "voids": [], "vertical_routes": [],
        }]
        result = validate_architectural_building_model_v2(model)
        area = result["buildings"][0]["levels"][0]["space_areas_m2"]["nurbs-room"]
        self.assertAlmostEqual(area, math.pi * 4.0**2, delta=0.08)

    def test_multipolygon_floor_plate_supports_separate_wings(self):
        model = sample_model()
        wings = multipolygon([
            [(0, 0), (5000, 0), (5000, 5000), (0, 5000)],
            [(7000, 0), (12000, 0), (12000, 5000), (7000, 5000)],
        ])
        building = model["buildings"][0]
        building["footprint"] = wings
        building["grids"] = []
        building["levels"] = [{
            "id": "ground", "name": "Ground", "elevation_mm": 0,
            "coordinate_frame_id": "ground-frame", "floor_plate": wings,
            "spaces": [
                {"id": "west-wing", "name": "West wing", "space_type": "office",
                 "geometry": geometry([(0, 0), (5000, 0), (5000, 5000), (0, 5000)]),
                 "dimension_status": "confirmed"},
                {"id": "east-wing", "name": "East wing", "space_type": "office",
                 "geometry": geometry([(7000, 0), (12000, 0), (12000, 5000), (7000, 5000)]),
                 "dimension_status": "confirmed"},
            ],
            "walls": [], "openings": [], "voids": [], "vertical_routes": [],
        }]
        result = validate_architectural_building_model_v2(model)
        self.assertEqual(result["buildings"][0]["levels"][0]["space_count"], 2)
        self.assertAlmostEqual(
            sum(result["buildings"][0]["levels"][0]["space_areas_m2"].values()),
            50.0, places=4
        )

    def test_self_intersecting_polygon_is_rejected(self):
        model = sample_model()
        bow_tie = geometry([(0, 0), (12000, 12000), (0, 12000), (12000, 0)])
        model["buildings"][0]["footprint"] = bow_tie
        with self.assertRaisesRegex(ArchitecturalBuildingModelError, "self-intersects"):
            validate_architectural_building_model_v2(model)

    def test_space_inside_another_spaces_polygon_hole_is_not_an_overlap(self):
        model = sample_model()
        level0 = model["buildings"][0]["levels"][0]
        level0["spaces"] = [
            {
                "id": "oval-seating-annulus",
                "name": "Curved seating annulus",
                "space_type": "spectator_seating_row",
                "geometry": geometry(
                    [(1000, 1000), (5000, 1000), (5000, 5000), (1000, 5000)],
                    [[(2000, 2000), (4000, 2000), (4000, 4000), (2000, 4000)]],
                ),
                "dimension_status": "derived",
            },
            {
                "id": "field-of-play",
                "name": "Field of play in the seating void",
                "space_type": "field_of_play",
                "geometry": geometry([
                    (2500, 2500), (3500, 2500), (3500, 3500), (2500, 3500)
                ]),
                "dimension_status": "confirmed",
            },
        ]
        level0["walls"][0]["host_space_ids"] = []
        result = validate_architectural_building_model_v2(model)
        self.assertEqual(result["building_count"], 1)
        self.assertEqual(result["buildings"][0]["level_count"], 2)
        self.assertEqual(set(result["buildings"][0]["levels"][0]["space_areas_m2"]),
                         {"oval-seating-annulus", "field-of-play"})

    def test_overlapping_spaces_are_rejected(self):
        model = sample_model()
        model["buildings"][0]["levels"][0]["spaces"].append({
            "id": "second-space", "name": "Overlapping space", "space_type": "studio",
            "geometry": geometry([(5000, 1000), (9000, 1000), (9000, 5000), (5000, 5000)]),
            "dimension_status": "proposed",
        })
        with self.assertRaisesRegex(ArchitecturalBuildingModelError, "overlap"):
            validate_architectural_building_model_v2(model)

    def test_opening_exceeding_host_wall_is_rejected(self):
        model = sample_model()
        model["buildings"][0]["levels"][0]["openings"][0]["station_mm"] = 11500
        with self.assertRaisesRegex(ArchitecturalBuildingModelError, "extends beyond its host wall"):
            validate_architectural_building_model_v2(model)

    def test_missing_host_wall_identity_is_rejected(self):
        model = sample_model()
        model["buildings"][0]["levels"][0]["openings"][0]["host_wall_id"] = "not-a-wall"
        with self.assertRaisesRegex(ArchitecturalBuildingModelError, "does not resolve to a wall"):
            validate_architectural_building_model_v2(model)

    def test_adjacency_without_a_shared_boundary_is_rejected(self):
        model = sample_model()
        level0 = model["buildings"][0]["levels"][0]
        level0["spaces"].append({
            "id": "remote-space", "name": "Space in the declared internal void", "space_type": "service",
            "geometry": geometry(STAIR_HOLE),
            "dimension_status": "proposed",
        })
        level0["spaces"][0]["adjacent_to"] = ["remote-space"]
        level0["spaces"][1]["adjacent_to"] = ["space-ground"]
        with self.assertRaisesRegex(ArchitecturalBuildingModelError, "without a shared physical boundary"):
            validate_architectural_building_model_v2(model)

    def test_coordinate_frame_scaling_is_rejected_not_silently_applied(self):
        model = sample_model()
        model["coordinate_frames"][1]["transform_to_parent"] = [
            2, 0, 0, 0, 0, 2, 0, 0, 0, 0, 2, 0, 0, 0, 0, 1
        ]
        with self.assertRaisesRegex(ArchitecturalBuildingModelError, "must not scale"):
            validate_architectural_building_model_v2(model)

    def test_multiple_buildings_share_a_site_without_reusing_object_ids(self):
        model = sample_model()
        second = {
            "id": "building-annex", "name": "Annex", "site_id": "site-main",
            "coordinate_frame_id": "annex-frame",
            "footprint": geometry([(0, 0), (5000, 0), (5000, 5000), (0, 5000)]),
            "grids": [{
                "id": "radial-grid", "kind": "radial", "coordinate_frame_id": "annex-frame",
                "origin_mm": [2500, 2500],
                "axes": [
                    {"id": "R1", "axis_kind": "radial_radius", "coordinate": 1000},
                    {"id": "R2", "axis_kind": "radial_radius", "coordinate": 2000},
                    {"id": "A1", "axis_kind": "radial_angle", "coordinate": 0},
                    {"id": "A2", "axis_kind": "radial_angle", "coordinate": 90},
                ],
            }],
            "levels": [{
                "id": "annex-ground", "name": "Annex Ground", "elevation_mm": 0,
                "coordinate_frame_id": "annex-ground-frame",
                "floor_plate": geometry([(0, 0), (5000, 0), (5000, 5000), (0, 5000)]),
                "spaces": [{"id": "annex-room", "name": "Annex room", "space_type": "office",
                            "geometry": geometry([(0, 0), (5000, 0), (5000, 5000), (0, 5000)]),
                            "dimension_status": "confirmed"}],
                "walls": [], "openings": [], "voids": [], "vertical_routes": [],
            }],
        }
        model["coordinate_frames"].extend([
            frame("annex-frame", "building", "site-frame", translated(20000, 20000, 0), origin=(20000, 20000, 0)),
            frame("annex-ground-frame", "level", "annex-frame", IDENTITY),
        ])
        model["buildings"].append(second)
        result = validate_architectural_building_model_v2(model)
        self.assertEqual(result["building_count"], 2)

    def test_unknown_inputs_require_clarification_not_a_design_proposal(self):
        model = sample_model()
        model["uncertainty_register"] = [{
            "field": "fire_code_edition", "status": "unknown", "value": None,
            "source": "not supplied", "confidence": 0.0,
            "question": "Which code edition and local adoption govern this project?",
        }]
        model["planning_disposition"] = "actions_proposed"
        with self.assertRaisesRegex(ArchitecturalBuildingModelError, "require clarification"):
            validate_architectural_building_model_v2(model)


if __name__ == "__main__":
    unittest.main(verbosity=2)
