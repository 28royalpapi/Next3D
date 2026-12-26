"""Evidence-based MEP calculation-package preflight.

This module validates supplied discipline calculations and performs only the
explicitly defined arithmetic checks below. It does not pick cables, breakers,
ducts, pumps, pipe sizes or code tables. Standards clauses and derated capacities
must come from an identified, independently checked design basis. A passing
result is not regulatory approval or construction authorization.
"""
from __future__ import annotations

import math
from typing import Any, Mapping

SUPPORTED = {"electrical", "mechanical", "plumbing"}
AIR_DENSITY_KG_M3 = 1.2
AIR_SPECIFIC_HEAT_J_KG_K = 1005.0


class MEPValidationError(ValueError):
    """Invalid or incomplete MEP calculation package."""


def _number(value: Any, field: str, *, minimum: float = 0.0, strict: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MEPValidationError(f"{field} must be numeric.")
    result = float(value)
    if not math.isfinite(result) or (result <= minimum if strict else result < minimum):
        comparison = "greater than" if strict else "at least"
        raise MEPValidationError(f"{field} must be {comparison} {minimum:g}.")
    return result


def _required_text(value: Any, field: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise MEPValidationError(f"{field} is required.")
    return text


def _electrical(section: Mapping[str, Any], checks: list[dict[str, Any]]) -> dict[str, Any]:
    voltage = _number(section.get("nominal_voltage_v"), "electrical.nominal_voltage_v", minimum=0, strict=True)
    phase_count = section.get("phase_count")
    if isinstance(phase_count, bool) or phase_count not in (1, 3):
        raise MEPValidationError("electrical.phase_count must be 1 or 3.")
    frequency = _number(section.get("frequency_hz"), "electrical.frequency_hz", minimum=0, strict=True)
    earthing = _required_text(section.get("earthing_system"), "electrical.earthing_system")
    standard = _required_text(section.get("standard_reference"), "electrical.standard_reference")
    circuits = section.get("circuits")
    if not isinstance(circuits, list) or not circuits:
        raise MEPValidationError("electrical.circuits must contain at least one fully scheduled circuit.")

    results = []
    for index, circuit in enumerate(circuits):
        prefix = f"electrical.circuits[{index}]"
        if not isinstance(circuit, Mapping):
            raise MEPValidationError(prefix + " must be an object.")
        name = _required_text(circuit.get("id"), prefix + ".id")
        active_power = _number(circuit.get("diversified_load_w"), prefix + ".diversified_load_w", strict=True)
        power_factor = _number(circuit.get("power_factor"), prefix + ".power_factor", minimum=0, strict=True)
        if power_factor > 1:
            raise MEPValidationError(prefix + ".power_factor must not exceed 1.")
        design_current = active_power / (voltage * power_factor)
        if phase_count == 3:
            design_current /= math.sqrt(3.0)

        breaker = _number(circuit.get("protective_device_rating_a"), prefix + ".protective_device_rating_a", strict=True)
        derated_capacity = _number(circuit.get("cable_derated_ampacity_a"), prefix + ".cable_derated_ampacity_a", strict=True)
        voltage_drop = _number(circuit.get("calculated_voltage_drop_percent"), prefix + ".calculated_voltage_drop_percent")
        max_voltage_drop = _number(circuit.get("permitted_voltage_drop_percent"), prefix + ".permitted_voltage_drop_percent", strict=True)
        max_zs = _number(circuit.get("maximum_earth_fault_loop_impedance_ohm"), prefix + ".maximum_earth_fault_loop_impedance_ohm", strict=True)
        measured_zs = _number(circuit.get("calculated_earth_fault_loop_impedance_ohm"), prefix + ".calculated_earth_fault_loop_impedance_ohm")
        clause = _required_text(circuit.get("calculation_reference"), prefix + ".calculation_reference")
        # Basic protective coordination inequality: Ib <= In <= Iz.
        current_check = design_current <= breaker + 1e-9 and breaker <= derated_capacity + 1e-9
        drop_check = voltage_drop <= max_voltage_drop + 1e-9
        zs_check = measured_zs <= max_zs + 1e-9
        for check_id, passed, expected, actual, unit in (
            ("electrical_current_breaker_cable", current_check, f"Ib <= In <= Iz ({breaker:g} <= {derated_capacity:g} A)", design_current, "A"),
            ("electrical_voltage_drop", drop_check, max_voltage_drop, voltage_drop, "%"),
            ("electrical_earth_fault_loop_impedance", zs_check, max_zs, measured_zs, "ohm"),
        ):
            checks.append({
                "discipline": "electrical", "element_id": name, "check_id": check_id,
                "status": "pass" if passed else "fail", "expected": expected,
                "actual": round(actual, 4), "unit": unit, "reference": clause,
            })
        results.append({
            "id": name, "calculated_design_current_a": round(design_current, 4),
            "breaker_rating_a": breaker, "derated_cable_ampacity_a": derated_capacity,
            "calculated_voltage_drop_percent": voltage_drop,
            "calculated_earth_fault_loop_impedance_ohm": measured_zs,
            "checks_passed": current_check and drop_check and zs_check,
        })
    return {
        "nominal_voltage_v": voltage, "phase_count": phase_count,
        "frequency_hz": frequency, "earthing_system": earthing,
        "standard_reference": standard, "circuits": results,
    }


def _mechanical(section: Mapping[str, Any], checks: list[dict[str, Any]]) -> dict[str, Any]:
    standard = _required_text(section.get("standard_reference"), "mechanical.standard_reference")
    mode = _required_text(section.get("design_mode"), "mechanical.design_mode").casefold()
    if mode not in {"cooling", "heating"}:
        raise MEPValidationError("mechanical.design_mode must be cooling or heating.")
    zones = section.get("zones")
    if not isinstance(zones, list) or not zones:
        raise MEPValidationError("mechanical.zones must contain room-by-room design loads and airflows.")
    results = []
    for index, zone in enumerate(zones):
        prefix = f"mechanical.zones[{index}]"
        if not isinstance(zone, Mapping):
            raise MEPValidationError(prefix + " must be an object.")
        room_id = _required_text(zone.get("room_id"), prefix + ".room_id")
        sensible_load = _number(zone.get("sensible_load_w"), prefix + ".sensible_load_w", strict=True)
        supply_flow = _number(zone.get("supply_airflow_m3_h"), prefix + ".supply_airflow_m3_h", strict=True)
        room_temp = float(_number(zone.get("room_design_temperature_c"), prefix + ".room_design_temperature_c", minimum=-273.15))
        supply_temp = float(_number(zone.get("supply_air_temperature_c"), prefix + ".supply_air_temperature_c", minimum=-273.15))
        if mode == "cooling":
            delta_t = room_temp - supply_temp
        else:
            delta_t = supply_temp - room_temp
        if delta_t <= 0:
            raise MEPValidationError(prefix + " supply air temperature does not provide the requested heating/cooling direction.")
        airflow_m3_s = supply_flow / 3600.0
        sensible_capacity = AIR_DENSITY_KG_M3 * AIR_SPECIFIC_HEAT_J_KG_K * airflow_m3_s * delta_t
        required_ventilation = _number(zone.get("required_outdoor_airflow_m3_h"), prefix + ".required_outdoor_airflow_m3_h")
        actual_outdoor_airflow = _number(zone.get("outdoor_airflow_m3_h"), prefix + ".outdoor_airflow_m3_h")
        clause = _required_text(zone.get("calculation_reference"), prefix + ".calculation_reference")
        load_ok = sensible_capacity + 1e-6 >= sensible_load
        ventilation_ok = actual_outdoor_airflow + 1e-6 >= required_ventilation
        checks.extend([
            {"discipline":"mechanical","element_id":room_id,"check_id":"air_sensible_capacity",
             "status":"pass" if load_ok else "fail","expected":sensible_load,
             "actual":round(sensible_capacity,3),"unit":"W","reference":clause},
            {"discipline":"mechanical","element_id":room_id,"check_id":"outdoor_airflow",
             "status":"pass" if ventilation_ok else "fail","expected":required_ventilation,
             "actual":actual_outdoor_airflow,"unit":"m3/h","reference":clause},
        ])
        results.append({
            "room_id":room_id,"sensible_load_w":sensible_load,
            "calculated_sensible_capacity_w":round(sensible_capacity,3),
            "supply_airflow_m3_h":supply_flow,
            "required_outdoor_airflow_m3_h":required_ventilation,
            "outdoor_airflow_m3_h":actual_outdoor_airflow,
            "checks_passed":load_ok and ventilation_ok,
        })
    return {"standard_reference":standard,"design_mode":mode,"zones":results}


def _plumbing(section: Mapping[str, Any], checks: list[dict[str, Any]]) -> dict[str, Any]:
    standard = _required_text(section.get("standard_reference"), "plumbing.standard_reference")
    branches = section.get("branches")
    if not isinstance(branches, list) or not branches:
        raise MEPValidationError("plumbing.branches must contain hydraulic design records.")
    results = []
    for index, branch in enumerate(branches):
        prefix = f"plumbing.branches[{index}]"
        if not isinstance(branch, Mapping):
            raise MEPValidationError(prefix + " must be an object.")
        branch_id = _required_text(branch.get("id"), prefix + ".id")
        flow_l_s = _number(branch.get("design_flow_l_s"), prefix + ".design_flow_l_s", strict=True)
        diameter_mm = _number(branch.get("internal_diameter_mm"), prefix + ".internal_diameter_mm", strict=True)
        max_velocity = _number(branch.get("maximum_velocity_m_s"), prefix + ".maximum_velocity_m_s", strict=True)
        actual_velocity = 4.0 * (flow_l_s / 1000.0) / (math.pi * (diameter_mm / 1000.0) ** 2)
        velocity_ok = actual_velocity <= max_velocity + 1e-9
        pressure_available = _number(branch.get("available_residual_pressure_kpa"), prefix + ".available_residual_pressure_kpa")
        pressure_required = _number(branch.get("minimum_required_pressure_kpa"), prefix + ".minimum_required_pressure_kpa")
        pressure_ok = pressure_available + 1e-9 >= pressure_required
        drainage = branch.get("drainage_gradient_percent")
        gradient_ok = True
        if drainage is not None:
            gradient_value = _number(drainage, prefix + ".drainage_gradient_percent", strict=True)
            minimum_gradient = _number(branch.get("minimum_gradient_percent"), prefix + ".minimum_gradient_percent", strict=True)
            gradient_ok = gradient_value + 1e-9 >= minimum_gradient
        else:
            gradient_value = None
        clause = _required_text(branch.get("calculation_reference"), prefix + ".calculation_reference")
        checks.extend([
            {"discipline":"plumbing","element_id":branch_id,"check_id":"pipe_velocity",
             "status":"pass" if velocity_ok else "fail","expected":max_velocity,
             "actual":round(actual_velocity,4),"unit":"m/s","reference":clause},
            {"discipline":"plumbing","element_id":branch_id,"check_id":"residual_pressure",
             "status":"pass" if pressure_ok else "fail","expected":pressure_required,
             "actual":pressure_available,"unit":"kPa","reference":clause},
        ])
        if gradient_value is not None:
            checks.append({"discipline":"plumbing","element_id":branch_id,"check_id":"drainage_gradient",
                           "status":"pass" if gradient_ok else "fail","expected":minimum_gradient,
                           "actual":gradient_value,"unit":"%","reference":clause})
        results.append({
            "id":branch_id,"design_flow_l_s":flow_l_s,"internal_diameter_mm":diameter_mm,
            "calculated_velocity_m_s":round(actual_velocity,4),
            "available_residual_pressure_kpa":pressure_available,
            "minimum_required_pressure_kpa":pressure_required,
            "drainage_gradient_percent":gradient_value,
            "checks_passed":velocity_ok and pressure_ok and gradient_ok,
        })
    return {"standard_reference":standard,"branches":results}


def validate_mep_calculation_package(
    drawing: Mapping[str, Any],
    calculation_package: Mapping[str, Any],
) -> dict[str, Any]:
    """Check supplied calculation records; never infer standards tables or sign off construction."""
    if not isinstance(drawing, Mapping) or not isinstance(calculation_package, Mapping):
        raise MEPValidationError("A proposed MEP drawing and explicit calculation package are required.")
    if drawing.get("engineering_validation", {}).get("status") != "not_performed":
        raise MEPValidationError("Only a schematic MEP drawing awaiting independent calculation review is accepted.")
    jurisdiction = _required_text(calculation_package.get("jurisdiction"), "calculation_package.jurisdiction")
    revision = _required_text(calculation_package.get("design_revision"), "calculation_package.design_revision")
    author = _required_text(calculation_package.get("calculated_by"), "calculation_package.calculated_by")
    services = drawing.get("services")
    records = calculation_package.get("disciplines")
    if not isinstance(services, list) or not services or not isinstance(records, Mapping):
        raise MEPValidationError("The calculation package must cover every requested MEP discipline.")
    functions = {"electrical": _electrical, "mechanical": _mechanical, "plumbing": _plumbing}
    results = {}
    checks: list[dict[str, Any]] = []
    drawing_standards = drawing.get("standards")
    if not isinstance(drawing_standards, Mapping):
        raise MEPValidationError("The original drawing must retain its named discipline standards.")
    for service in services:
        if service not in SUPPORTED or service not in functions:
            raise MEPValidationError(f"Unsupported MEP discipline '{service}'.")
        section = records.get(service)
        if not isinstance(section, Mapping):
            raise MEPValidationError(f"Calculation package is missing {service}.")
        declared_standard = _required_text(drawing_standards.get(service), f"drawing.standards.{service}")
        calculation_standard = _required_text(section.get("standard_system"), f"{service}.standard_system")
        if calculation_standard != declared_standard:
            raise MEPValidationError(
                f"{service} calculation standard system does not match the approved drawing design basis."
            )
        results[service] = functions[service](section, checks)
    failed = [check for check in checks if check["status"] != "pass"]
    return {
        "schema_version": "1.0.0",
        "status": "calculation_checks_passed_engineer_signoff_required" if not failed else "calculation_checks_failed",
        "jurisdiction": jurisdiction,
        "design_revision": revision,
        "calculated_by": author,
        "disciplines": results,
        "checks": checks,
        "check_count": len(checks),
        "passed_check_count": len(checks) - len(failed),
        "failed_check_count": len(failed),
        "engineering_compliance": "not_certified",
        "independent_engineer_review": "required",
        "construction_authorized": False,
        "limitations": [
            "Electrical cable ampacity, protective-device selection, voltage-drop and loop-impedance values are checked only against supplied calculation evidence; no proprietary cable tables or fault-level calculations are generated.",
            "Mechanical airflow sensible-capacity calculation omits latent loads, psychrometrics, equipment selection, duct pressure losses, acoustics and outdoor climate validation.",
            "Plumbing velocity, residual pressure and supplied drainage-gradient values are checked; simultaneous fixture demand, network headloss, vent sizing and fixture-unit table selection are not generated.",
            "The named standards and clauses are user-supplied references and are not independently interpreted or certified by this validator.",
        ],
    }
