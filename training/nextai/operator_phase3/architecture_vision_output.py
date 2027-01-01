"""Shared, scope-correct output contract for image-conditioned model compatibility."""
from __future__ import annotations

import json
import re
from typing import Any


ARCHITECTURE_VISION_PROMPT = (
    "Inspect the attached architectural floor-plan image. Return ONLY one valid JSON "
    "object with exactly two top-level keys: language and trace. Set language to nlp. "
    "In trace, briefly describe only what the image visibly supports about the plan. "
    "Mention walls, rooms, doors/openings, windows and staircase area when identifiable; "
    "explicitly mark anything unclear or not discernible. Do not invent dimensions, room "
    "names, element positions, stair treads, landings, direction arrows or host-wall IDs. "
    "Do not generate CAD commands or a new floor plan. Output valid JSON only."
)

EVIDENCE_PATTERNS = {
    "walls": r"\bwall(?:s)?\b",
    "rooms": r"\broom(?:s)?\b",
    "doors_or_openings": r"\bdoor(?:s)?\b|\bopening(?:s)?\b",
    "windows_or_glazing": r"\bwindow(?:s)?\b|\bglazing\b",
    "staircase_area": r"\bstair(?:s|case)?\b",
    "dimensions": r"\bdimensions?\b|\bmeasurements?\b",
}


def validate_architecture_vision_response(
    generated: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate the real model's structured response without claiming semantic accuracy."""
    if not isinstance(generated, str) or len(generated.strip()) < 3:
        raise ValueError("Image-conditioned model returned an empty response.")

    decoder = json.JSONDecoder()
    structured: dict[str, Any] | None = None
    for match in re.finditer(r"\{", generated):
        try:
            candidate, _end = decoder.raw_decode(generated[match.start():])
        except json.JSONDecodeError:
            continue
        if isinstance(candidate, dict):
            structured = candidate
            break
    if structured is None:
        raise ValueError(
            "Image-conditioned model did not return a complete JSON object: "
            + generated[:2500]
        )

    if structured.get("language") != "nlp" or not isinstance(structured.get("trace"), str):
        raise ValueError(
            "Image-conditioned response must use the production language/trace JSON shape: "
            + generated[:2500]
        )
    trace = structured["trace"].strip()
    if len(trace) < 8:
        raise ValueError("Image-conditioned architecture trace is empty or too short.")

    normalized = trace.casefold()
    evidence = {
        name: bool(re.search(pattern, normalized, flags=re.IGNORECASE))
        for name, pattern in EVIDENCE_PATTERNS.items()
    }
    numeric_values = re.findall(r"(?<![A-Za-z])\d+(?:\.\d+)?", trace)
    has_measurement_unit = bool(re.search(
        r"\b(?:mm|cm|metres?|meters?|inches?|feet|ft)\b", normalized
    ))
    dimensions_explicitly_uncertain = bool(re.search(
        r"\b(?:uncertain|not discernible|not visible|not legible|cannot be read|unreadable)\b",
        normalized,
    ))
    if numeric_values and not has_measurement_unit and not dimensions_explicitly_uncertain:
        dimensions_status = "NUMERIC_OUTPUT_WITHOUT_UNIT"
    elif numeric_values and has_measurement_unit:
        dimensions_status = "MEASURED_WITH_UNITS"
    elif dimensions_explicitly_uncertain:
        dimensions_status = "EXPLICITLY_UNCERTAIN"
    else:
        dimensions_status = "NOT_REPORTED"

    report = {
        "status": "PASS",
        "response_schema": "language_nlp_trace_v1",
        "language": "nlp",
        "trace_character_count": len(trace),
        "evidence_categories": evidence,
        "numeric_value_count": len(numeric_values),
        "measurement_unit_present": has_measurement_unit,
        "dimensions_status": dimensions_status,
        "dimensions_explicitly_uncertain": dimensions_explicitly_uncertain,
        "is_architectural_semantic_accuracy_proof": False,
        "limitation": (
            "This validates image-conditioned structured output compatibility only. "
            "The category-presence flags are diagnostic, not accuracy gates. It is not a "
            "labelled semantic evaluation or a replacement for Requirement 4."
        ),
    }
    return structured, report
