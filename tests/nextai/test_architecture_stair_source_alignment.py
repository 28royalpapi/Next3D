from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from training.nextai.operator_phase3.architecture_staircase_geometry import (
    staircase_area_sources,
)
from training.nextai.operator_phase3.build_architecture_semantic_masks import (
    class_entities,
)
from training.nextai.operator_phase3.render_architectural_drawings import (
    axis_index,
    render_plan,
)


def polygon_wkt(x0: float, y0: float, x1: float, y1: float) -> str:
    return (
        f"POLYGON (({x0} {y0}, {x1} {y0}, {x1} {y1}, "
        f"{x0} {y1}, {x0} {y0}))"
    )


class ArchitectureStairSourceAlignmentTests(unittest.TestCase):
    def test_mask_and_renderer_select_the_same_explicit_and_room_stair_geometry(self):
        semantic = {
            "stair_areas": [{"source_wkt": polygon_wkt(1, 1, 2, 2)}],
            "rooms": [
                {"room_label": "stairs", "source_wkt": polygon_wkt(3, 3, 4, 4)},
                {"room_label": "bedroom", "source_wkt": polygon_wkt(5, 5, 6, 6)},
            ],
        }

        sources = staircase_area_sources(semantic)
        mask_entities = class_entities(semantic)["staircase_area"]

        self.assertEqual(len(sources), 2)
        self.assertEqual(len(mask_entities), 2)
        self.assertEqual(
            [source for _, source, _ in sources],
            ["explicit_stair_area", "room_label_staircase"],
        )
        self.assertEqual(
            {entity["source_wkt"] for entity in mask_entities},
            {entity["source_wkt"] for entity, _, _ in sources},
        )

    def test_topologically_duplicate_staircase_geometry_is_emitted_once(self):
        shared = polygon_wkt(1, 1, 2, 2)
        semantic = {
            "stair_areas": [{"source_wkt": shared}],
            "rooms": [{"room_label": "staircase", "source_wkt": shared}],
        }

        self.assertEqual(len(staircase_area_sources(semantic)), 1)
        self.assertEqual(len(class_entities(semantic)["staircase_area"]), 1)

    def test_non_stair_room_labels_are_excluded(self):
        semantic = {
            "stair_areas": [],
            "rooms": [{"room_label": "livingroom", "source_wkt": polygon_wkt(1, 1, 2, 2)}],
        }

        self.assertEqual(staircase_area_sources(semantic), [])
        self.assertEqual(class_entities(semantic)["staircase_area"], [])

    def test_room_label_stair_area_is_drawn_without_a_text_label(self):
        coordinates = np.linspace(0.0, 10.0, 512).tolist()
        axes = {
            "x": {"coordinates": coordinates, "coordinate_units": "m"},
            "y": {"coordinates": coordinates, "coordinate_units": "m"},
        }
        semantic = {
            "walls": [],
            "voids_and_shafts": [],
            "openings": [],
            "stair_areas": [],
            "rooms": [{
                "room_label": "stairs",
                "source_wkt": polygon_wkt(2, 2, 4, 4),
            }],
        }
        record = {"group_id": "synthetic-stair-group", "split": "train"}
        plan = {
            "plan_id": "synthetic-stair-plan",
            "raster_coordinate_axes": {"semantic_room_output": axes},
            "semantic_geometry": semantic,
        }

        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "stair-plan.png"
            report = render_plan(record, plan, output)
            with Image.open(output) as image:
                pixels = np.asarray(image.convert("L"))

        px = axis_index(2.0, coordinates)
        py = axis_index(3.0, coordinates)
        self.assertEqual(report["staircase_area_count"], 1)
        self.assertEqual(report["staircase_area_room_label_source_count"], 1)
        self.assertEqual(int(pixels[py, px]), 0)
        self.assertEqual(int(pixels[axis_index(3.0, coordinates), axis_index(3.0, coordinates)]), 255)


if __name__ == "__main__":
    unittest.main()
