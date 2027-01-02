"""Strict structured output contract for image-conditioned architecture compatibility."""
from __future__ import annotations

import json
import re
from typing import Any


ARCHITECTURE_VISION_SYSTEM_PROMPT = (
    "You are NextAI's visual architectural drawing input adapter. Inspect only the image "
    "attached to the current user message. Do not use external references, remembered "
    "examples, other conversations, URLs, building names, metadata, or unrelated engineering "
    "domains. Do not invent geometry or dimensions."
)

ARCHITECTURE_VISION_PROMPT = (
    "Briefly describe visible architectural drawing evidence in one to three sentences. "
    "Mention walls, room divisions, openings, windows and staircase area only when visible. "
    "State when a feature or dimension is unclear. Do not output CAD commands, analysis steps, "
    "a new plan, metadata, citations, or any content unrelated to this image."
)

ARCHITECTURE_VISION_RESPONSE_PREFIX = '{"language":"nlp","trace":"'

EVIDENCE_PATTERNS = {
    "walls": r"\bwall(?:s)?\b",
    "rooms": r"\broom(?:s)?\b",
    "doors_or_openings": r"\bdoor(?:s)?\b|\bopening(?:s)?\b",
    "windows_or_glazing": r"\bwindow(?:s)?\b|\bglazing\b",
    "staircase_area": r"\bstair(?:s|case)?\b",
    "dimensions": r"\bdimensions?\b|\bmeasurements?\b",
}


def build_architecture_vision_messages(image: Any) -> list[dict[str, Any]]:
    """Build a multimodal prompt with an assistant JSON prefix, not a hard-coded answer."""
    return [
        {"role": "system", "content": ARCHITECTURE_VISION_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": [
                {"type": "image", "image": image},
                {"type": "text", "text": ARCHITECTURE_VISION_PROMPT},
            ],
        },
        {"role": "assistant", "content": ARCHITECTURE_VISION_RESPONSE_PREFIX},
    ]


def validate_architecture_vision_response(
    generated: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Require exactly one complete production response object at the start of output."""
    if not isinstance(generated, str) or not generated.strip():
        raise ValueError("Image-conditioned model returned an empty response.")

    raw = generated.strip()
    if not raw.startswith("{"):
        raise ValueError("Image-conditioned response must start with its JSON object.")

    try:
        structured = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(
            "Image-conditioned response is not one complete strict JSON object: "
            f"{exc.msg} at character {exc.pos}; output={raw[:1800]}"
        ) from exc

    if not isinstance(structured, dict):
        raise ValueError("Image-conditioned response JSON root must be an object.")
    expected_keys = {"language", "trace"}
    if set(structured) != expected_keys:
        raise ValueError(
            "Image-conditioned response must contain exactly language and trace; "
            f"received_keys={sorted(structured.keys())}"
        )
    if structured.get("language") != "nlp" or not isinstance(structured.get("trace"), str):
        raise ValueError("Image-conditioned response has an invalid language/trace field type.")

    trace = structured["trace"].strip()
    if len(trace) < 5:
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
        r"\b(?:uncertain|not discernible|not visible|not legible|cannot be read|unreadable|unclear)\b",
        normalized,
    ))

    report = {
        "status": "PASS",
        "response_schema": "language_nlp_trace_v1",
        "language": "nlp",
        "response_keys": sorted(structured.keys()),
        "trace_character_count": len(trace),
        "evidence_categories": evidence,
        "numeric_value_count": len(numeric_values),
        "measurement_unit_present": has_measurement_unit,
        "dimensions_explicitly_uncertain": dimensions_explicitly_uncertain,
        "is_architectural_semantic_accuracy_proof": False,
        "limitation": (
            "This validates strict image-conditioned structured output compatibility only. "
            "Category mentions are diagnostics, not accuracy gates; semantic accuracy remains "
            "a separate labelled evaluation under Requirement 4."
        ),
    }
    return structured, report
