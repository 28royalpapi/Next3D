"""Validation boundary for model-independent NextAI drawing intent.

The host-independent contract wraps the validated multi-storey building model
with explicit 2D/3D intent and an uncertainty register. It never authorises a
native write; host capabilities and local approval remain separate gates.
"""
from __future__ import annotations

import math
from typing import Any, Mapping

from building_model import BuildingModelError, validate_building_model

CONTRACT_VERSION = "nextai.building-model-intent.v1"
ALLOWED_STATUSES = {"confirmed", "derived", "proposed", "assumed", "unknown"}
ALLOWED_MODES = {
    "two_dimensional_drawing",
    "three_dimensional_massing",
    "native_parametric_model",
}
ALLOWED_OBJECTS = {
    "walls", "floor_slabs", "slab_openings", "doors", "windows", "stairs",
    "roof", "ducts", "pipes", "cable_trays", "conduits", "equipment",
    "dimensions", "views",
}


class BuildingModelIntentError(ValueError):
    """Raised when design intent is incomplete, contradictory or unsafe to execute."""


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise BuildingModelIntentError(f"{field} must be a non-empty string.")
    return value.strip()


def _finite_probability(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BuildingModelIntentError(f"{field} must be a number between 0 and 1.")
    number = float(value)
    if not math.isfinite(number) or not 0 <= number <= 1:
        raise BuildingModelIntentError(f"{field} must be a finite number between 0 and 1.")
    return number


def _validate_uncertainty_register(items: Any) -> tuple[list[dict[str, Any]], bool]:
    if not isinstance(items, list):
        raise BuildingModelIntentError("uncertainty_register must be an array.")
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    needs_clarification = False
    for index, item in enumerate(items):
        field = f"uncertainty_register[{index}]"
        if not isinstance(item, Mapping):
            raise BuildingModelIntentError(f"{field} must be an object.")
        name = _text(item.get("field"), field + ".field")
        if name in seen:
            raise BuildingModelIntentError(f"{field}.field must be unique.")
        seen.add(name)
        status = _text(item.get("status"), field + ".status").casefold()
        if status not in ALLOWED_STATUSES:
            raise BuildingModelIntentError(f"{field}.status is unsupported.")
        source = _text(item.get("source"), field + ".source")
        confidence = _finite_probability(item.get("confidence"), field + ".confidence")
        question_value = item.get("question")
        question = question_value.strip() if isinstance(question_value, str) else ""
        if status in {"unknown", "assumed"}:
            needs_clarification = True
            if not question:
                raise BuildingModelIntentError(
                    f"{field} with status '{status}' must include a specific question."
                )
        if status == "unknown" and item.get("value") is not None:
            raise BuildingModelIntentError(
                f"{field} cannot assign a numeric/design value while its status is unknown."
            )
        cleaned.append({
            "field": name,
            "status": status,
            "value": item.get("value"),
            "source": source,
            "confidence": confidence,
            "question": question or None,
        })
    return cleaned, needs_clarification


def _validate_dimensions(items: Any) -> list[dict[str, Any]]:
    if items is None:
        return []
    if not isinstance(items, list):
        raise BuildingModelIntentError("dimensions must be an array.")
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(items):
        field = f"dimensions[{index}]"
        if not isinstance(item, Mapping):
            raise BuildingModelIntentError(f"{field} must be an object.")
        identifier = _text(item.get("id"), field + ".id")
        if identifier in seen:
            raise BuildingModelIntentError(f"{field}.id must be unique.")
        seen.add(identifier)
        target = _text(item.get("target"), field + ".target")
        axis = _text(item.get("axis"), field + ".axis").casefold()
        if axis not in {"x", "y", "z", "horizontal", "vertical", "diameter", "radius", "angle"}:
            raise BuildingModelIntentError(f"{field}.axis is unsupported.")
        value = item.get("value_mm")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise BuildingModelIntentError(f"{field}.value_mm must be numeric.")
        value = float(value)
        if not math.isfinite(value) or value < 0:
            raise BuildingModelIntentError(f"{field}.value_mm must be finite and non-negative.")
        status = _text(item.get("status"), field + ".status").casefold()
        if status not in (ALLOWED_STATUSES - {"unknown"}):
            raise BuildingModelIntentError(
                f"{field}.status must be confirmed, derived, proposed or assumed; unknown dimensions belong in uncertainty_register."
            )
        source = _text(item.get("source"), field + ".source")
        cleaned.append({
            "id": identifier, "target": target, "axis": axis,
            "value_mm": value, "status": status, "source": source,
            "confidence": _finite_probability(item.get("confidence", 0.5), field + ".confidence"),
        })
    return cleaned


def validate_building_model_intent(spec: Mapping[str, Any]) -> dict[str, Any]:
    """Validate the shared building model and its planner/uncertainty envelope.

    This validator confirms internal design-intent consistency only. It does
    not check a live CAD/BIM host's tool inventory, execute operations, certify
    design compliance or grant permission to mutate a native document.
    """
    if not isinstance(spec, Mapping):
        raise BuildingModelIntentError("Building model intent must be a JSON object.")
    if spec.get("contract_version") != CONTRACT_VERSION:
        raise BuildingModelIntentError(f"contract_version must be {CONTRACT_VERSION}.")
    if spec.get("schema_version") != "1.0.0" or spec.get("units") != "mm":
        raise BuildingModelIntentError("The underlying building model must use schema 1.0.0 and millimetres.")
    if spec.get("mutation_permitted") is not False:
        raise BuildingModelIntentError("Design intent never authorises native mutation; mutation_permitted must be false.")

    try:
        building = validate_building_model(spec)
    except BuildingModelError as exc:
        raise BuildingModelIntentError(str(exc)) from exc

    dimensions = _validate_dimensions(spec.get("dimensions", []))
    uncertainty, needs_clarification = _validate_uncertainty_register(
        spec.get("uncertainty_register")
    )

    disposition = _text(spec.get("planning_disposition"), "planning_disposition")
    if disposition not in {"actions_proposed", "requires_clarification"}:
        raise BuildingModelIntentError("planning_disposition must be actions_proposed or requires_clarification.")
    if needs_clarification and disposition != "requires_clarification":
        raise BuildingModelIntentError(
            "Unknown or assumed critical values require planning_disposition='requires_clarification'."
        )
    if disposition == "requires_clarification" and not needs_clarification:
        raise BuildingModelIntentError(
            "requires_clarification needs at least one unknown/assumed item in uncertainty_register."
        )

    three_d = spec.get("three_dimensional_intent")
    if not isinstance(three_d, Mapping):
        raise BuildingModelIntentError("three_dimensional_intent is required.")
    mode = _text(three_d.get("mode"), "three_dimensional_intent.mode")
    if mode not in ALLOWED_MODES:
        raise BuildingModelIntentError("three_dimensional_intent.mode is unsupported.")
    objects = three_d.get("objects")
    if (
        not isinstance(objects, list)
        or any(not isinstance(item, str) for item in objects)
        or len(objects) != len(set(objects))
    ):
        raise BuildingModelIntentError("three_dimensional_intent.objects must be a unique array of strings.")
    unsupported = sorted({str(item) for item in objects} - ALLOWED_OBJECTS)
    if unsupported:
        raise BuildingModelIntentError(
            "Unsupported 3D intent objects: " + ", ".join(unsupported)
        )

    return {
        "contract_version": CONTRACT_VERSION,
        "building_model": building,
        "three_dimensional_intent": {
            "mode": mode,
            "objects": list(objects),
            "editable_native_geometry": three_d.get("editable_native_geometry") is True,
        },
        "dimensions": dimensions,
        "uncertainty_register": uncertainty,
        "planning_disposition": disposition,
        "mutation_permitted": False,
        "native_execution_status": "NOT_EXECUTED",
    }
