"""Room-aware MEP design interview for an already validated architectural plan.

This module gathers service-design intent. It does not calculate circuit sizing,
HVAC loads, pipe sizing or regulatory compliance; those require discipline
engines and the declared project standards.
"""
from __future__ import annotations

from typing import Any, Mapping

SUPPORTED = {"electrical", "mechanical", "plumbing"}


class MEPIntakeError(ValueError):
    pass


def _room_names(plan: Mapping[str, Any]) -> list[str]:
    rooms = plan.get("rooms")
    if not isinstance(rooms, list) or not rooms:
        raise MEPIntakeError("An approved architectural floor plan with rooms is required.")
    names = []
    for room in rooms:
        if not isinstance(room, Mapping) or not str(room.get("name", "")).strip():
            raise MEPIntakeError("Every architectural room must have a name.")
        names.append(str(room["name"]).strip())
    return names



def _room_id_for_answer(plan: Mapping[str, Any], value: Any) -> str | None:
    candidate = str(value or "").strip().casefold()
    if not candidate:
        return None
    for room in plan.get("rooms", []):
        if candidate in {str(room.get("id", "")).casefold(), str(room.get("name", "")).casefold()}:
            return str(room["id"])
    return None


def _room_location_question(plan: Mapping[str, Any], field: str, label: str) -> dict[str, str]:
    options = "; ".join(f"{room['name']} (room ID: {room['id']})" for room in plan["rooms"])
    return {"field": field,
            "question": f"Which approved room should contain the {label}? Choose one of these rooms: {options}. Use the room ID or exact room name."}

def next_mep_question(
    plan: Mapping[str, Any],
    requested_services: list[str],
    answers: Mapping[str, Any] | None = None,
) -> dict[str, str] | None:
    """Return one service-specific question, grounded in the supplied room schedule."""
    names = _room_names(plan)
    services = {str(item).casefold() for item in requested_services}
    if not services or not services.issubset(SUPPORTED):
        raise MEPIntakeError("Choose one or more of electrical, mechanical or plumbing.")
    state = dict(answers or {})
    if state.get("architectural_plan_approved") is not True:
        return {"field": "architectural_plan_approved",
                "question": "Please approve the architectural floor plan and room arrangement before I place MEP services."}
    if not state.get("jurisdiction"):
        return {"field": "jurisdiction",
                "question": "Which country/state governs this project? I will keep the design basis explicit and will not assume compliance from the country name alone."}
    discipline_standards = state.get("discipline_standards")
    if not isinstance(discipline_standards, Mapping) or any(
        not str(discipline_standards.get(service, "")).strip() for service in services
    ):
        return {"field": "discipline_standards",
                "question": "For each requested discipline, state the exact project standard or approved design basis (electrical, mechanical and/or plumbing)."}

    if "electrical" in services:
        if not state.get("electrical_supply"):
            return {"field": "electrical_supply",
                    "question": "What electrical supply should the design assume: single-phase, three-phase, or should this be confirmed with the utility?"}
        if not state.get("electrical_room_schedule"):
            return {"field": "electrical_room_schedule",
                    "question": "For these rooms — " + ", ".join(names) + " — confirm lighting, socket outlets and any special equipment/load requirements. I will not guess appliance loads."}
        board_room = state.get("distribution_board_room_id", state.get("distribution_board_location"))
        if not _room_id_for_answer(plan, board_room):
            return _room_location_question(plan, "distribution_board_room_id", "main electrical distribution board")

    if "mechanical" in services:
        if not state.get("mechanical_strategy"):
            return {"field": "mechanical_strategy",
                    "question": "Should the mechanical layout provide natural ventilation only, mechanical extract, air-conditioning, or a combination?"}
        if not state.get("mechanical_room_schedule"):
            return {"field": "mechanical_room_schedule",
                    "question": "For these rooms — " + ", ".join(names) + " — identify which need air-conditioning, extract ventilation or other mechanical equipment."}
        if not _room_id_for_answer(plan, state.get("mechanical_plant_room_id")):
            return _room_location_question(plan, "mechanical_plant_room_id", "mechanical plant, fan or services equipment")

    if "plumbing" in services:
        if not state.get("water_source"):
            return {"field": "water_source",
                    "question": "What is the water source: public supply, borehole, well, tanker/storage, or a combination?"}
        if not state.get("plumbing_fixture_schedule"):
            return {"field": "plumbing_fixture_schedule",
                    "question": "Confirm the sanitary and water fixtures for each bathroom, WC, kitchen, laundry and other wet area. I will derive locations from the approved room plan, not assume fixture counts."}
        if not _room_id_for_answer(plan, state.get("plumbing_stack_room_id")):
            return _room_location_question(plan, "plumbing_stack_room_id", "soil/waste stack or plumbing shaft")
        if not _room_id_for_answer(plan, state.get("water_source_room_id")):
            return _room_location_question(plan, "water_source_room_id", "water tank, pump and/or water heater")
        if not state.get("drainage_strategy"):
            return {"field": "drainage_strategy",
                    "question": "How should wastewater be discharged: public sewer, septic tank/soakaway, treatment system, or another approved arrangement?"}

    return None


def mep_intake_status(
    plan: Mapping[str, Any],
    requested_services: list[str],
    answers: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    question = next_mep_question(plan, requested_services, answers)
    return {
        "complete": question is None,
        "next_question": question,
        "requested_services": sorted({str(item).casefold() for item in requested_services}),
        "room_count": len(_room_names(plan)),
        "requires_architectural_plan_approval": True,
        "requires_discipline_engine_validation": True,
    }
