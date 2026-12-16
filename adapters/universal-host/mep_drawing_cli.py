"""Offline CLI bridge for approved-architecture MEP schematic proposals.

Input JSON:
{
  "architectural_plan": { ... validated NextAI floor-plan contract ... },
  "architectural_plan_approved": true,
  "requested_services": ["electrical", "mechanical", "plumbing"],
  "brief": { ... explicit MEP service brief ... }
}

Output is one JSON MEP drawing contract. The SVG preview is included as
`preview_svg`. No engineering calculations or code compliance are performed.
"""
from __future__ import annotations

import json
import sys
from typing import Any

from mep_auto_layout import generate_mep_auto_layout, MEPAutoLayoutError
from mep_drawing_generator import render_mep_svg, MEPDrawingError


def build(request: Any) -> dict[str, Any]:
    if not isinstance(request, dict):
        raise ValueError("Input must be one JSON object.")
    plan = request.get("architectural_plan")
    if not isinstance(plan, dict):
        raise ValueError("architectural_plan must be a validated floor-plan object.")
    services = request.get("requested_services")
    if not isinstance(services, list) or not services:
        raise ValueError("requested_services must contain electrical, mechanical and/or plumbing.")
    brief = request.get("brief")
    if not isinstance(brief, dict):
        raise ValueError("brief must contain explicit jurisdiction, standards and service schedules.")

    drawing = generate_mep_auto_layout(
        plan,
        architectural_plan_approved=request.get("architectural_plan_approved") is True,
        requested_services=services,
        brief=brief,
    )
    drawing["preview_svg"] = render_mep_svg(plan, drawing)
    drawing["cli_receipt"] = {
        "status": "generated",
        "approval_required_before_native_host_write": True,
        "engineering_calculations_performed": False,
        "construction_approved": False,
    }
    return drawing


def main() -> int:
    try:
        request = json.load(sys.stdin)
        result = build(request)
        json.dump(result, sys.stdout, ensure_ascii=False, separators=(",", ":"))
        sys.stdout.write("\\n")
        return 0
    except (json.JSONDecodeError, OSError, ValueError, MEPAutoLayoutError, MEPDrawingError) as exc:
        json.dump({"status": "error", "error": str(exc)}, sys.stdout, ensure_ascii=False)
        sys.stdout.write("\\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
