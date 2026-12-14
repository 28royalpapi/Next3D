"""Conversation-state helpers for collecting a usable building-design brief.

The language model handles phrasing and context. These deterministic rules keep the
workspace from drawing a scaled plan before its essential inputs are known.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping


QUESTION_ORDER = (
    ("building_type", "What type of building is this floor plan for: a house, an apartment, an office, a shop, or another building?"),
    ("building_form", "Should it be a bungalow, a duplex, or another multi-storey form?"),
    ("storeys", "How many storeys should the building have?"),
    ("room_program", "How many bedrooms, bathrooms/toilets and other rooms should it contain? Please name any special rooms too."),
    ("scale_mode", "Should I make this to actual site/building dimensions, or create a clearly marked schematic layout?"),
)

OPTIONAL_PROMPTS = {
    "site_dimensions_mm": "What are the plot or overall building dimensions in millimetres (width × depth)?",
    "road_edge": "Which side of the plot faces the access road: north, south, east or west?",
    "north_rotation_degrees": "What is the north direction relative to the drawing's positive Y axis, in degrees?",
    "jurisdiction": "Which country, state or local authority should later planning checks refer to?",
    "preferred_layout": "Do you prefer an open-plan living/dining area or separate rooms?",
}


def merge_confirmed_answers(current: Mapping[str, Any] | None, updates: Mapping[str, Any]) -> dict[str, Any]:
    """Merge model-extracted answers without discarding previously confirmed user input."""
    result = deepcopy(dict(current or {}))
    for key, value in updates.items():
        if key in {"building_type", "building_form", "storeys", "room_program", "scale_mode",
                   "site_dimensions_mm", "road_edge", "north_rotation_degrees",
                   "jurisdiction", "preferred_layout"} and value is not None:
            result[key] = deepcopy(value)
    return result


def next_required_question(brief: Mapping[str, Any]) -> dict[str, str] | None:
    """Return one question only; optional context is never turned into a blocker."""
    for key, question in QUESTION_ORDER:
        value = brief.get(key)
        if value is None or value == "" or value == []:
            return {"field": key, "question": question}

    mode = str(brief.get("scale_mode", "")).casefold()
    if mode in {"scaled", "to_scale", "site_fitted", "dimensioned"}:
        dims = brief.get("site_dimensions_mm")
        if not isinstance(dims, Mapping) or not dims.get("width_mm") or not dims.get("depth_mm"):
            return {
                "field": "site_dimensions_mm",
                "question": "What are the actual plot or building dimensions (width × depth)? I need them to make a scaled layout."
            }
    return None


def intake_status(brief: Mapping[str, Any]) -> dict[str, Any]:
    question = next_required_question(brief)
    return {
        "complete": question is None,
        "next_question": question,
        "confirmed_fields": sorted(key for key, value in brief.items() if value not in (None, "", [])),
        "optional_fields": sorted(OPTIONAL_PROMPTS),
        "allow_proposed_dimensions": bool(brief.get("allow_proposed_dimensions", False)),
    }


def require_layout_approval(plan: Mapping[str, Any]) -> None:
    """A generated layout is a proposal until a person approves its dimensions and arrangement."""
    if plan.get("layout_approved_by_user") is not True:
        raise ValueError("The proposed room arrangement and dimensions require user approval before native modelling.")
