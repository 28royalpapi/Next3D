from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))
from mep_discipline_validation import MEPValidationError, validate_mep_calculation_package


def package():
    drawing = {
        "engineering_validation": {"status": "not_performed"},
        "services": ["electrical", "mechanical", "plumbing"],
        "standards": {
            "electrical": "IEC 60364 project design basis",
            "mechanical": "ASHRAE project design basis",
            "plumbing": "IPC project design basis",
        },
    }
    calculations = {
        "jurisdiction": "Nigeria, Lagos",
        "design_revision": "M-01",
        "calculated_by": "Project MEP designer",
        "disciplines": {
            "electrical": {
                "standard_system": "IEC 60364 project design basis",
                "standard_reference": "IEC 60364-5-52 design calculation record",
                "nominal_voltage_v": 230,
                "phase_count": 1,
                "frequency_hz": 50,
                "earthing_system": "TN-S",
                "circuits": [{
                    "id": "LGT-01",
                    "diversified_load_w": 2400,
                    "power_factor": 0.95,
                    "protective_device_rating_a": 16,
                    "cable_derated_ampacity_a": 20,
                    "calculated_voltage_drop_percent": 2.0,
                    "permitted_voltage_drop_percent": 3.0,
                    "calculated_earth_fault_loop_impedance_ohm": 0.6,
                    "maximum_earth_fault_loop_impedance_ohm": 1.0,
                    "calculation_reference": "IEC 60364-4-41 / calculation sheet E-01",
                }],
            },
            "mechanical": {
                "standard_system": "ASHRAE project design basis",
                "standard_reference": "ASHRAE project design basis",
                "design_mode": "cooling",
                "zones": [{
                    "room_id": "living",
                    "sensible_load_w": 1800,
                    "supply_airflow_m3_h": 750,
                    "room_design_temperature_c": 25,
                    "supply_air_temperature_c": 17,
                    "required_outdoor_airflow_m3_h": 100,
                    "outdoor_airflow_m3_h": 120,
                    "calculation_reference": "Room load and ventilation schedule M-01",
                }],
            },
            "plumbing": {
                "standard_system": "IPC project design basis",
                "standard_reference": "IPC project design basis",
                "branches": [{
                    "id": "CW-01",
                    "design_flow_l_s": 0.2,
                    "internal_diameter_mm": 20,
                    "maximum_velocity_m_s": 1.5,
                    "available_residual_pressure_kpa": 180,
                    "minimum_required_pressure_kpa": 100,
                    "drainage_gradient_percent": 1.0,
                    "minimum_gradient_percent": 0.5,
                    "calculation_reference": "Hydraulic schedule P-01",
                }],
            },
        },
    }
    return drawing, calculations


class MEPDisciplineValidationTests(unittest.TestCase):
    def test_valid_supplied_calculation_package_passes_arithmetic_checks_but_not_signoff(self):
        drawing, calculation_package = package()
        result = validate_mep_calculation_package(drawing, calculation_package)
        self.assertEqual(result["status"], "calculation_checks_passed_engineer_signoff_required")
        self.assertEqual(result["failed_check_count"], 0)
        self.assertEqual(result["check_count"], 7)
        self.assertEqual(result["engineering_compliance"], "not_certified")
        self.assertEqual(result["independent_engineer_review"], "required")
        self.assertFalse(result["construction_authorized"])
        current = result["disciplines"]["electrical"]["circuits"][0]["calculated_design_current_a"]
        self.assertAlmostEqual(current, 2400 / (230 * 0.95), places=4)

    def test_rejects_missing_standard_system_or_clause_reference(self):
        drawing, calculation_package = package()
        del calculation_package["disciplines"]["electrical"]["standard_reference"]
        with self.assertRaisesRegex(MEPValidationError, "standard_reference"):
            validate_mep_calculation_package(drawing, calculation_package)

    def test_standard_system_must_match_the_drawing_design_basis(self):
        drawing, calculation_package = package()
        calculation_package["disciplines"]["mechanical"]["standard_system"] = "Unrelated standard"
        with self.assertRaisesRegex(MEPValidationError, "does not match"):
            validate_mep_calculation_package(drawing, calculation_package)

    def test_electrical_current_protection_and_cable_capacity_failures_are_reported(self):
        drawing, calculation_package = package()
        calculation_package["disciplines"]["electrical"]["circuits"][0]["cable_derated_ampacity_a"] = 10
        result = validate_mep_calculation_package(drawing, calculation_package)
        self.assertEqual(result["status"], "calculation_checks_failed")
        failures = [item for item in result["checks"] if item["status"] == "fail"]
        self.assertEqual([item["check_id"] for item in failures], ["electrical_current_breaker_cable"])
        self.assertFalse(result["construction_authorized"])

    def test_mechanical_airflow_capacity_and_outdoor_air_requirements_are_checked(self):
        drawing, calculation_package = package()
        calculation_package["disciplines"]["mechanical"]["zones"][0]["supply_airflow_m3_h"] = 100
        calculation_package["disciplines"]["mechanical"]["zones"][0]["outdoor_airflow_m3_h"] = 50
        result = validate_mep_calculation_package(drawing, calculation_package)
        failures = [item for item in result["checks"] if item["status"] == "fail"]
        self.assertEqual({item["check_id"] for item in failures},
                         {"air_sensible_capacity", "outdoor_airflow"})

    def test_plumbing_velocity_pressure_and_drainage_gradient_are_checked(self):
        drawing, calculation_package = package()
        branch = calculation_package["disciplines"]["plumbing"]["branches"][0]
        branch["internal_diameter_mm"] = 5
        branch["available_residual_pressure_kpa"] = 20
        branch["drainage_gradient_percent"] = 0.1
        result = validate_mep_calculation_package(drawing, calculation_package)
        failures = [item for item in result["checks"] if item["status"] == "fail"]
        self.assertEqual({item["check_id"] for item in failures},
                         {"pipe_velocity", "residual_pressure", "drainage_gradient"})

    def test_rejects_missing_requested_discipline_package(self):
        drawing, calculation_package = package()
        del calculation_package["disciplines"]["plumbing"]
        with self.assertRaisesRegex(MEPValidationError, "missing plumbing"):
            validate_mep_calculation_package(drawing, calculation_package)

    def test_refuses_to_revalidate_an_already_promoted_drawing_without_original_schematic_status(self):
        drawing, calculation_package = package()
        drawing["engineering_validation"]["status"] = "pass"
        with self.assertRaisesRegex(MEPValidationError, "Only a schematic"):
            validate_mep_calculation_package(drawing, calculation_package)

    def test_offline_cli_surfaces_optional_calculation_evidence_without_approving_construction(self):
        from mep_drawing_cli import build as build_mep_cli

        architectural_plan = {
            "schema_version":"1.0.0","units":"mm","building_name":"MEP CLI integration test",
            "building_type":"residential","storey_name":"Ground Floor",
            "envelope":{"width_mm":10000,"depth_mm":8000},
            "wall_height_mm":3000,"wall_thickness_mm":200,
            "rooms":[
                {"id":"living","name":"Living Room","rect":{"x_mm":0,"y_mm":0,"width_mm":6000,"depth_mm":5000}},
                {"id":"kitchen","name":"Kitchen","rect":{"x_mm":6000,"y_mm":0,"width_mm":4000,"depth_mm":4000}},
                {"id":"bathroom","name":"Bathroom","rect":{"x_mm":6000,"y_mm":4000,"width_mm":3000,"depth_mm":3000}},
                {"id":"bedroom","name":"Master Bedroom","rect":{"x_mm":0,"y_mm":5000,"width_mm":5000,"depth_mm":3000}},
            ],
        }
        brief = {
            "jurisdiction":"Nigeria, Lagos",
            "standards":{
                "electrical":"IEC 60364 project design basis",
                "mechanical":"ASHRAE project design basis",
                "plumbing":"IPC project design basis",
            },
            "electrical":{"distribution_board_room_id":"kitchen"},
            "mechanical":{"mechanical_plant_room_id":"kitchen","supply_rooms":["living"],"extract_rooms":["kitchen","bathroom"]},
            "plumbing":{"plumbing_stack_room_id":"bathroom","water_source_room_id":"kitchen",
                        "fixtures_by_room":{"bathroom":["wc","wash_basin","shower"],"kitchen":["kitchen_sink"]}},
        }
        drawing = {
            "engineering_validation":{"status":"not_performed"},
            "services":["electrical","mechanical","plumbing"],
            "standards":brief["standards"],
        }
        calc = package()[1]
        request = {
            "architectural_plan":architectural_plan,
            "architectural_plan_approved":True,
            "requested_services":["electrical","mechanical","plumbing"],
            "brief":brief,
        }
        # Build with the actual generated drawing's declared design basis.
        from mep_auto_layout import generate_mep_auto_layout
        generated = generate_mep_auto_layout(
            architectural_plan, architectural_plan_approved=True,
            requested_services=request["requested_services"], brief=brief
        )
        calc["disciplines"]["electrical"]["standard_system"] = generated["standards"]["electrical"]
        calc["disciplines"]["mechanical"]["standard_system"] = generated["standards"]["mechanical"]
        calc["disciplines"]["plumbing"]["standard_system"] = generated["standards"]["plumbing"]
        request["calculation_package"] = calc
        result = build_mep_cli(request)
        self.assertEqual(result["cli_receipt"]["calculation_check_status"],
                         "calculation_checks_passed_engineer_signoff_required")
        self.assertTrue(result["cli_receipt"]["basic_calculation_checks_performed"])
        self.assertFalse(result["cli_receipt"]["full_discipline_design_calculations_performed"])
        self.assertFalse(result["cli_receipt"]["engineering_compliance_certified"])
        self.assertFalse(result["cli_receipt"]["construction_approved"])
        self.assertEqual(result["calculation_package_validation"]["independent_engineer_review"], "required")


if __name__ == "__main__":
    unittest.main(verbosity=2)
