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
                "question": "Which country/state and applicable electrical, mechanical and plumbing standards govern this project?"}

    if "electrical" in services:
        if not state.get("electrical_supply"):
            return {"field": "electrical_supply",
                    "question": "What electrical supply should the design assume: single-phase, three-phase, or should this be confirmed with the utility?"}
        if not state.get("electrical_room_schedule"):
            return {"field": "electrical_room_schedule",
                    "question": "For these rooms — " + ", ".join(names) + " — confirm lighting, socket outlets and any special equipment/load requirements. I will not guess appliance loads."}
        if not state.get("distribution_board_location"):
            return {"field": "distribution_board_location",
                    "question": "Where should the main distribution board be located, subject to safe access and the applicable electrical rules?"}

    if "mechanical" in services:
        if not state.get("mechanical_strategy"):
            return {"field": "mechanical_strategy",
                    "question": "Should the mechanical layout provide natural ventilation only, mechanical extract, air-conditioning, or a combination?"}
        if not state.get("mechanical_room_schedule"):
            return {"field": "mechanical_room_schedule",
                    "question": "For these rooms — " + ", ".join(names) + " — identify which need air-conditioning, extract ventilation or other mechanical equipment."}

    if "plumbing" in services:
        if not state.get("water_source"):
            return {"field": "water_source",
                    "question": "What is the water source: public supply, borehole, well, tanker/storage, or a combination?"}
        if not state.get("plumbing_fixture_schedule"):
            return {"field": "plumbing_fixture_schedule",
                    "question": "Confirm the sanitary and water fixtures for each bathroom, WC, kitchen, laundry and other wet area. I will derive locations from the approved room plan, not assume fixture counts."}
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
