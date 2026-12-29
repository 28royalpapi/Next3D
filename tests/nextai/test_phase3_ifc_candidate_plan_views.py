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

    def test_extracts_project_slug_from_registry_url(self):
        candidate = {
            "id": "ifc-bench-duplex-twin-houses",
            "source_page_url": "https://huggingface.co/datasets/ifc-bench/ifc-bench/tree/main/projects/duplex",
        }
        self.assertEqual(VIEWS._source_project_slug(candidate), "duplex")

    def test_rejects_source_url_without_project_path(self):
        with self.assertRaisesRegex(ValueError, "Invalid source_page_url"):
            VIEWS._source_project_slug({"source_page_url": "https://example.com/model.ifc"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
