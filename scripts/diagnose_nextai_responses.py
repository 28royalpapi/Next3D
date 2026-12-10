#!/usr/bin/env python3
"""Print full trained-NextAI responses using an already-built local runtime package."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import smoke_nextai_model as smoke  # noqa: E402


def main() -> int:
    wait_status = smoke.wait_for_model(300)
    system_prompt = smoke.assignment(smoke.NEXTAI_MODULE / "ui.py", "SYSTEM_PROMPT")
    registry = smoke.native_tools()
    by_name = smoke.schema_map(registry)

    scenarios = {
        "line_missing_length": (
            [by_name["create_draft_line_by_length"]],
            "I need you to draw a line for me.",
        ),
        "line_500mm": (
            [by_name["create_draft_line_by_length"]],
            "Create one straight horizontal line 500 mm long, starting at the origin.",
        ),
        "bungalow_floor_plan": (
            [
                by_name["create_draft_wire"],
                by_name["create_draft_text"],
                by_name["create_arch_wall"],
                by_name["create_draft_rectangle"],
            ],
            "Prepare an explicitly unscaled 2D bungalow floor-plan zoning proposal on a 20,000 mm "
            "wide by 30,000 mm deep rectangular plot, with road along the south/front 20,000 mm "
            "boundary. Include two master bedrooms (each ensuite), two regular bedrooms, one "
            "shared bathroom, a sitting room, a separate family lounge, a kitchen, a dining area "
            "and a store. Propose preliminary editable room sizes that fit the plot and label them "
            "as proposals/placeholders, not approved dimensions. Use closed Draft outlines for the "
            "zones and Draft text labels. Do not invent door, window, room-object or compliance "
            "tools. Produce schematic zones only and label the drawing a preliminary concept.",
        ),
    }

    results = {"runtime": wait_status, "model": smoke.MODEL, "responses": {}}
    for name, (tools, prompt) in scenarios.items():
        try:
            response = smoke.post_chat(smoke.build_messages(system_prompt, tools, prompt), max_tokens=1800)
            results["responses"][name] = {
                "status": "response_received",
                "message": response.get("message"),
                "plan": response.get("plan"),
            }
        except Exception as exc:
            results["responses"][name] = {
                "status": "error",
                "error": f"{type(exc).__name__}: {exc}",
            }
    output = ROOT / "artifacts" / "nextai-full-response-diagnostics.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
