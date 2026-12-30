from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[2]
DISPATCHER_PATH = ROOT / "adapters/freecad/NextAIWorkbench/native_action_dispatcher.py"
BUILDER_PATH = ROOT / "adapters/freecad/NextAIWorkbench/mep_native_builder.py"
for import_root in (ROOT / "adapters" / "universal-host", BUILDER_PATH.parent):
    if str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))
# Import the FreeCAD builder only after both of its sibling module roots are available.

SPEC = importlib.util.spec_from_file_location("nextai_freecad_native_dispatcher", DISPATCHER_PATH)
DISPATCHER = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(DISPATCHER)
validate_multistorey_mep_package = DISPATCHER.validate_multistorey_mep_package


def _valid_package():
    services = ["electrical", "mechanical", "plumbing"]
    levels = [
        {"level_id": "ground", "level_name": "Ground Floor", "finished_floor_elevation_mm": 0,
         "floor_to_floor_height_mm": 3200, "clear_ceiling_height_mm": 2800,
         "ceiling_service_zone_mm": 200, "slab_thickness_mm": 200, "floor_plate": {
            "x_mm": 0, "y_mm": 0, "width_mm": 10000, "depth_mm": 8000,
        }, "sheets": []},
        {"level_id": "first", "level_name": "First Floor", "finished_floor_elevation_mm": 3200,
         "floor_to_floor_height_mm": 3000, "clear_ceiling_height_mm": 2600,
         "ceiling_service_zone_mm": 200, "slab_thickness_mm": 200, "floor_plate": {
            "x_mm": 0, "y_mm": 0, "width_mm": 10000, "depth_mm": 8000,
        }, "sheets": []},
    ]
    sheets = []
    for level in levels:
        for discipline in services:
            sheet_id = f"{level['level_id']}-{discipline}"
            sheet = {
                "sheet_id": sheet_id,
                "level_id": level["level_id"],
                "level_name": level["level_name"],
                "finished_floor_elevation_mm": level["finished_floor_elevation_mm"],
                "discipline": discipline,
                "coordinate_space": "floor_local",
                "floor_plate": dict(level["floor_plate"]),
                "architectural_plan": {"schema_version": "1.0.0"},
                "drawing": {"services": [discipline]},
            }
            sheets.append(sheet)
            level["sheets"].append({"sheet_id": sheet_id, "discipline": discipline})
    return {
        "schema_version": "1.0.0",
        "drawing_type": "multi_storey_mep_sheet_package",
        "requested_services": services,
        "level_count": len(levels),
        "drawings_by_level": levels,
        "sheet_count": len(sheets),
        "sheets": sheets,
        "approval_required_before_native_host_write": True,
        "construction_approved": False,
        "engineering_compliance_certified": False,
        "engineering_validation": "not_performed",
    }


class FreeCADMultiStoreyMepNativeToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dispatcher_source = DISPATCHER_PATH.read_text(encoding="utf-8")
        cls.builder_source = BUILDER_PATH.read_text(encoding="utf-8")

    def test_multistorey_mep_is_advertised_as_an_exact_write_tool(self):
        tools = DISPATCHER.build_live_tools()
        matches = [item for item in tools if item["tool_id"] == "freecad.create_multistorey_mep_sheets"]
        self.assertEqual(len(matches), 1)
        tool = matches[0]
        self.assertEqual(tool["host"], "freecad")
        self.assertFalse(tool["read_only"])
        schema = tool["schema"]
        self.assertEqual(schema["type"], "object")
        self.assertEqual(schema["required"], ["mep_package_json"])
        self.assertEqual(schema["properties"]["mep_package_json"]["type"], "string")
        self.assertEqual(schema["properties"]["mep_package_json"]["maxLength"], 1_000_000)
        self.assertFalse(schema["additionalProperties"])
        expected_hash = hashlib.sha256(DISPATCHER._canonical(schema)).hexdigest()
        self.assertEqual(tool["schema_sha256"], expected_hash)

    def test_package_requires_a_complete_storey_by_discipline_matrix(self):
        validated = validate_multistorey_mep_package(_valid_package())
        self.assertEqual(validated["level_ids"], ["ground", "first"])
        self.assertEqual(validated["requested_services"], ["electrical", "mechanical", "plumbing"])
        self.assertEqual(validated["expected_sheet_count"], 6)

        package = _valid_package()
        package["sheets"] = [
            sheet for sheet in package["sheets"]
            if not (sheet["level_id"] == "first" and sheet["discipline"] == "plumbing")
        ]
        package["sheet_count"] = len(package["sheets"])
        with self.assertRaisesRegex(ValueError, "discipline coverage must be complete"):
            validate_multistorey_mep_package(package)

    def test_package_rejects_mislabelled_or_mislevelled_sheets(self):
        package = _valid_package()
        package["sheets"][0]["finished_floor_elevation_mm"] = 3200
        with self.assertRaisesRegex(ValueError, "elevation differs from its approved building-level datum"):
            validate_multistorey_mep_package(package)

        package = _valid_package()
        package["sheets"][0]["level_name"] = "First Floor"
        with self.assertRaisesRegex(ValueError, "level_name differs from its approved building-level metadata"):
            validate_multistorey_mep_package(package)

    def test_package_rejects_inconsistent_vertical_stack_and_service_zone(self):
        package = _valid_package()
        package["drawings_by_level"][1]["finished_floor_elevation_mm"] = 3400
        for sheet in package["sheets"]:
            if sheet["level_id"] == "first":
                sheet["finished_floor_elevation_mm"] = 3400
        with self.assertRaisesRegex(ValueError, "vertically inconsistent"):
            validate_multistorey_mep_package(package)

        package = _valid_package()
        package["drawings_by_level"][0]["ceiling_service_zone_mm"] = 500
        with self.assertRaisesRegex(ValueError, "service zone and slab exceed"):
            validate_multistorey_mep_package(package)

    def test_package_rejects_duplicate_storey_discipline_pair(self):
        package = _valid_package()
        duplicate = dict(package["sheets"][0])
        duplicate["sheet_id"] = "duplicate-ground-electrical"
        package["sheets"].append(duplicate)
        package["sheet_count"] = len(package["sheets"])
        with self.assertRaisesRegex(ValueError, "Duplicate MEP sheet"):
            validate_multistorey_mep_package(package)

    def test_package_requires_storey_local_geometry_and_no_certification_claim(self):
        package = _valid_package()
        package["sheets"][0]["coordinate_space"] = "building_global"
        with self.assertRaisesRegex(ValueError, "floor-local"):
            validate_multistorey_mep_package(package)

        package = _valid_package()
        package["engineering_compliance_certified"] = True
        with self.assertRaisesRegex(ValueError, "cannot claim construction approval or engineering certification"):
            validate_multistorey_mep_package(package)

    def test_dispatcher_checks_every_package_level_in_active_document_before_write(self):
        self.assertIn("validate_multistorey_mep_package(mep_package)", self.dispatcher_source)
        self.assertIn('"NextAIFinishedFloorElevationMM"', self.dispatcher_source)
        self.assertIn('getattr(obj, "NextAILevelId", "")', self.dispatcher_source)
        self.assertIn('anchor["elevation_mm"] - expected_elevation', self.dispatcher_source)
        self.assertIn("len(matching_anchors) < 2", self.dispatcher_source)
        self.assertIn("Create and verify the architecture in this document before submitting its MEP package.", self.dispatcher_source)

    def test_native_action_dispatch_calls_the_existing_multistorey_builder(self):
        self.assertIn('if tool_id == "freecad.create_multistorey_mep_sheets":', self.dispatcher_source)
        self.assertIn('arguments.get("mep_package_json")', self.dispatcher_source)
        self.assertIn("build_native_multistorey_mep_sheets(", self.dispatcher_source)
        self.assertIn("user_approved=True", self.dispatcher_source)
        self.assertIn("expected_sheet_count", self.dispatcher_source)
        self.assertIn("sheet_receipts", self.dispatcher_source)
        self.assertIn("native_object_ids", self.dispatcher_source)
        self.assertIn('"saved": bool(doc.FileName)', self.dispatcher_source)

    def test_receipt_verifies_each_sheet_and_each_new_native_object(self):
        self.assertIn("mep_receipt.get(\"sheet_count\") != expected_sheet_count", self.dispatcher_source)
        self.assertIn("len(sheet_receipts) != expected_sheet_count", self.dispatcher_source)
        self.assertIn("obj.Name in before_names", self.dispatcher_source)
        self.assertIn("not shape.isNull() and shape.isValid()", self.dispatcher_source)
        self.assertIn('"shape_present": shape_present', self.dispatcher_source)
        self.assertIn('"native_shapes_validated": sum(1 for item in native_objects if item["shape_valid"] is True)', self.dispatcher_source)
        self.assertIn("no verified native geometric shapes", self.dispatcher_source)
        self.assertIn("receipt_sheet_ids", self.dispatcher_source)
        self.assertIn('str(getattr(obj, "NextAILevelId", "")) != expected_level_id', self.dispatcher_source)
        self.assertIn('str(getattr(obj, "NextAIDiscipline", "")).casefold() != expected_discipline', self.dispatcher_source)
        self.assertIn('"sheet_receipts_verified": len(sheet_receipts)', self.dispatcher_source)

    def test_multistorey_mep_action_is_receipt_bound_undoable(self):
        self.assertIn('"freecad.create_multistorey_mep_sheets", "freecad.create_mechanical_part"', self.dispatcher_source)
        self.assertIn("target_tool in {", self.dispatcher_source)
        self.assertIn("target_action_reversed", self.dispatcher_source)

    def test_freecad_architecture_storeys_persist_finished_floor_datum(self):
        architecture_builder = (
            ROOT / "adapters/freecad/NextAIWorkbench/floorplan_builder.py"
        ).read_text(encoding="utf-8")
        self.assertIn("NextAIFinishedFloorElevationMM", architecture_builder)
        self.assertIn("_add_level_property(obj, level_id, level_name, floor_elevation_mm)", architecture_builder)
        self.assertIn("float(level[\"finished_floor_elevation_mm\"])", architecture_builder)
        self.assertIn("building_part, str(level[\"level_id\"]), str(level[\"level_name\"])", architecture_builder)

    def test_all_native_mep_objects_receive_level_and_discipline_identity(self):
        self.assertGreaterEqual(
            self.builder_source.count('_add_text_property(symbol, "NextAILevelId"'),
            1,
        )
        self.assertIn('_add_text_property(text, "NextAILevelId"', self.builder_source)
        self.assertIn('_add_text_property(wire, "NextAILevelId"', self.builder_source)
        self.assertIn('_add_text_property(title, "NextAILevelId"', self.builder_source)
        self.assertIn('"Complete discipline scope represented by this MEP sheet"', self.builder_source)
        self.assertIn('",".join(drawing["services"])', self.builder_source)

    def test_mep_schematic_rejects_undeclared_discipline_and_zero_length_route(self):
        module_spec = importlib.util.spec_from_file_location("nextai_freecad_mep_native_builder_test", BUILDER_PATH)
        module = importlib.util.module_from_spec(module_spec)
        assert module_spec and module_spec.loader
        module_spec.loader.exec_module(module)
        plan = {
            "envelope": {"width_mm": 5000, "depth_mm": 4000},
            "rooms": [{"id": "r1", "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 2500, "depth_mm": 2000}}],
        }
        drawing = {
            "drawing_type": "coordinated_mep_floor_plan", "units": "mm",
            "approval_required": True, "engineering_validation": {"status": "not_performed"},
            "jurisdiction": "NG", "standards": {}, "services": ["electrical"],
            "elements": [], "routes": [],
        }
        bad_discipline = dict(drawing)
        bad_discipline["routes"] = [{
            "id": "r-1", "discipline": "plumbing", "points": [
                {"x_mm": 100, "y_mm": 100}, {"x_mm": 200, "y_mm": 100},
            ],
        }]
        with self.assertRaisesRegex(module.NativeMEPError, "discipline not declared"):
            module._validate_drawing(plan, bad_discipline)

        zero_length = dict(drawing)
        zero_length["routes"] = [{
            "id": "r-2", "discipline": "electrical", "points": [
                {"x_mm": 100, "y_mm": 100}, {"x_mm": 100, "y_mm": 100},
            ],
        }]
        with self.assertRaisesRegex(module.NativeMEPError, "zero-length"):
            module._validate_drawing(plan, zero_length)

    def test_mep_sheet_title_records_all_declared_disciplines_not_last_loop_value(self):
        self.assertIn('",".join(drawing["services"])', self.builder_source)
        self.assertNotIn('_add_text_property(title, "NextAIDiscipline", service,', self.builder_source)

    def test_multistorey_builder_uses_one_package_transaction(self):
        start = self.builder_source.index("def build_native_mep_schematic(")
        end = self.builder_source.index("def build_native_multistorey_mep_sheets(", start)
        single_sheet = self.builder_source[start:end]
        self.assertIn("manage_transaction: bool = True", single_sheet)
        self.assertIn("if manage_transaction:", single_sheet)
        self.assertRegex(single_sheet, r"if manage_transaction:\s+doc.commitTransaction\(\)")
        self.assertRegex(single_sheet, r"if manage_transaction:\s+doc.abortTransaction\(\)")

        start = self.builder_source.index("def build_native_multistorey_mep_sheets(")
        multistorey = self.builder_source[start:]
        self.assertIn('doc.openTransaction("NextAI: create approved multi-storey MEP sheets")', multistorey)
        self.assertIn("manage_transaction=False", multistorey)
        self.assertIn("doc.commitTransaction()", multistorey)
        self.assertIn("doc.abortTransaction()", multistorey)

    def test_builder_requires_separate_mep_approval_and_rejects_construction_claims(self):
        start = self.builder_source.index("def build_native_multistorey_mep_sheets(")
        method = self.builder_source[start:]
        self.assertIn("user_approved is not True", method)
        self.assertIn('mep_package.get("drawing_type") != "multi_storey_mep_sheet_package"', method)
        self.assertIn('mep_package.get("approval_required_before_native_host_write") is not True', method)
        self.assertIn('mep_package.get("construction_approved") is not False', method)
        self.assertIn('mep_package.get("engineering_compliance_certified") is not False', method)
        self.assertIn("Each multi-storey MEP sheet must contain exactly its labelled discipline", method)
        self.assertIn("doc.abortTransaction()", method)


if __name__ == "__main__":
    unittest.main(verbosity=2)
