from __future__ import annotations

import unittest

import numpy as np

from training.nextai.operator_phase3.interpret_architecture_topology import (
    CLASSES,
    interpret_topology,
)


def empty_inputs(shape=(64, 64)):
    probabilities = {name: np.zeros(shape, dtype=np.float32) for name in CLASSES}
    masks = {name: np.zeros(shape, dtype=bool) for name in CLASSES}
    return probabilities, masks


def source_geometry(floor_id=2, elevation=3.6):
    entity = {"source_floor_id": floor_id, "source_elevation_m": elevation}
    return {
        "walls": [dict(entity)],
        "rooms": [dict(entity)],
        "openings": [dict(entity)],
        "stair_areas": [dict(entity)],
    }


class ArchitectureTopologyTests(unittest.TestCase):
    def test_level_is_bound_only_from_one_consistent_source_floor(self):
        probabilities, masks = empty_inputs()
        result = interpret_topology(probabilities, masks, source_geometry())
        self.assertEqual(
            result["source_level_metadata_audit"]["status"], "SOURCE_FLOOR_AND_ELEVATION_VERIFIED"
        )
        self.assertEqual(result["source_level_metadata_audit"]["source_floor_id"], 2)
        self.assertEqual(result["source_level_metadata_audit"]["source_elevation_m"], 3.6)

    def test_multiple_floor_ids_fail_closed(self):
        probabilities, masks = empty_inputs()
        geometry = source_geometry()
        geometry["rooms"].append({
            "source_floor_id": 3, "source_elevation_m": 6.9
        })
        result = interpret_topology(probabilities, masks, geometry)
        self.assertEqual(result["source_level_metadata_audit"]["status"], "MULTIPLE_FLOOR_IDS_IN_PLAN")
        self.assertIsNone(result["source_level_metadata_audit"]["source_floor_id"])

    def test_level_metadata_is_explicitly_source_sidecar_not_model_inference(self):
        probabilities, masks = empty_inputs()
        result = interpret_topology(probabilities, masks, source_geometry())
        self.assertEqual(
            result["source_level_metadata_audit_provenance"],
            "GROUND_TRUTH_SOURCE_GEOMETRY_SIDECAR_NOT_MODEL_OUTPUT",
        )
        self.assertFalse(result["model_level_binding_inferred"])
        self.assertFalse(result["model_inter_storey_stair_connection_inferred"])
        self.assertEqual(
            result["source_geometry_audit_counts"]["provenance"],
            "GROUND_TRUTH_SOURCE_GEOMETRY_SIDECAR_NOT_MODEL_OUTPUT",
        )

    def test_opening_without_wall_is_uncertain(self):
        probabilities, masks = empty_inputs()
        masks["door"][30:34, 30:34] = True
        probabilities["door"][30:34, 30:34] = 0.95
        result = interpret_topology(probabilities, masks, source_geometry())
        door = result["doors"]["components"][0]
        self.assertEqual(door["host_wall_status"], "UNCERTAIN_NO_PREDICTED_WALL_COMPONENT")
        self.assertIsNone(door["host_wall_component_id"])

    def test_opening_near_single_wall_component_can_be_associated(self):
        probabilities, masks = empty_inputs()
        masks["wall"][20:22, 5:59] = True
        masks["wall"][22:55, 5:7] = True
        masks["wall"][22:55, 57:59] = True
        masks["wall"][53:55, 5:59] = True
        masks["door"][22:27, 28:36] = True
        probabilities["wall"][masks["wall"]] = 0.95
        probabilities["door"][masks["door"]] = 0.96
        result = interpret_topology(probabilities, masks, source_geometry())
        door = result["doors"]["components"][0]
        self.assertEqual(door["host_wall_status"], "NEAREST_WALL_COMPONENT_CANDIDATE_NOT_VERIFIED_HOST_WALL")
        self.assertIsNone(door["host_wall_component_id"])
        self.assertIsNotNone(door["nearest_wall_component_candidate_id"])

    def test_room_touching_image_edge_is_marked_truncated(self):
        probabilities, masks = empty_inputs()
        masks["room"][0:20, 10:30] = True
        probabilities["room"][masks["room"]] = 0.9
        result = interpret_topology(probabilities, masks, source_geometry())
        room = result["room_regions"]["components"][0]
        self.assertEqual(room["boundary_status"], "TRUNCATED_AT_IMAGE_EDGE")
        self.assertFalse(result["room_regions"]["room_names_inferred"])
        self.assertFalse(result["room_regions"]["room_connectivity_inferred"])

    def test_room_component_emits_closed_pixel_cell_boundary(self):
        probabilities, masks = empty_inputs()
        masks["room"][10:30, 12:42] = True
        probabilities["room"][masks["room"]] = 0.9
        result = interpret_topology(probabilities, masks, source_geometry())
        room = result["room_regions"]["components"][0]
        self.assertEqual(room["boundary_trace_status"], "PASS_CLOSED_PIXEL_CELL_RINGS")
        self.assertEqual(len(room["boundary_rings_px"]), 1)
        ring = room["boundary_rings_px"][0]
        self.assertTrue(ring["closed"])
        self.assertEqual(ring["ring_role"], "outer")
        self.assertEqual(len(ring["points_px"]), 4)

    def test_stairs_remain_area_only(self):
        probabilities, masks = empty_inputs()
        masks["staircase_area"][10:30, 10:20] = True
        probabilities["staircase_area"][masks["staircase_area"]] = 0.9
        result = interpret_topology(probabilities, masks, source_geometry())
        self.assertEqual(
            result["staircases"]["status"],
            "AREA_ONLY_NO_FLIGHT_OR_LEVEL_CONNECTION_GEOMETRY",
        )
        self.assertEqual(len(result["staircases"]["components"]), 1)

    def test_all_class_shapes_must_match(self):
        probabilities, masks = empty_inputs()
        probabilities["balcony"] = np.zeros((32, 32), dtype=np.float32)
        with self.assertRaises(ValueError):
            interpret_topology(probabilities, masks, source_geometry())


if __name__ == "__main__":
    unittest.main()
