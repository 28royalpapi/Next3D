"""Normalize local model JSON responses into a bounded native tool plan."""
from __future__ import annotations

import json
import re
from typing import Any

MESSAGE_FIELDS = ("message", "answer", "response", "explanation", "summary", "content")
PLAN_FIELDS = ("plan", "operations", "steps", "action_plan", "actions", "tool_calls", "native_operations", "commands")


def _json_object(text: str) -> dict[str, Any]:
    decoder = json.JSONDecoder()
    stripped = text.strip()
    fence = chr(96) * 3
    if stripped.startswith(fence):
        stripped = re.sub(r"^" + re.escape(fence) + r"[a-zA-Z0-9_-]*\s*", "", stripped)
        stripped = re.sub(r"\s*" + re.escape(fence) + r"$", "", stripped)
    try:
        value = json.loads(stripped)
        if isinstance(value, dict):
            return value
    except (TypeError, ValueError):
        pass
    for match in re.finditer(r"\{", stripped):
        try:
            value, _end = decoder.raw_decode(stripped[match.start():])
        except (TypeError, ValueError):
            continue
        if isinstance(value, dict):
            return value
    raise ValueError("NextAI did not return a JSON object. No native operation was executed.")


def _message(value: dict[str, Any]) -> str:
    for field in MESSAGE_FIELDS:
        candidate = value.get(field)
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    reason = value.get("blocking_reason") or value.get("explanation")
    if isinstance(reason, str) and reason.strip():
        return reason.strip()
    status = value.get("status") or value.get("current_state")
    if isinstance(status, str) and status.strip():
        return "NextAI status: " + status.strip() + "."
    return "NextAI prepared a structured response for review."


def _arguments(value: Any, step_index: int) -> dict[str, Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError as exc:
            raise ValueError(f"Native plan step {step_index} has invalid JSON arguments.") from exc
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"Native plan step {step_index} arguments must be a JSON object.")
    return value


def _normalize_step(step: Any, step_index: int) -> dict[str, Any]:
    if not isinstance(step, dict):
        raise ValueError(f"Native plan step {step_index} must be a JSON object.")
    function = step.get("function") or step.get("function_call")
    if isinstance(function, dict):
        tool = function.get("name") or function.get("tool") or function.get("command")
        args = function.get("arguments", function.get("parameters", function.get("args", function.get("params"))))
    else:
        tool = (
            step.get("tool") or step.get("tool_name") or step.get("tool_id")
            or step.get("capability_id") or step.get("name") or step.get("command_id")
            or step.get("operation") or step.get("command")
        )
        args = step.get(
            "args",
            step.get("arguments", step.get("parameters", step.get("params", step.get("input", step.get("payload"))))),
        )
    if not isinstance(tool, str) or not tool.strip():
        raise ValueError(f"Native plan step {step_index} has no typed tool identifier.")
    if tool.strip().casefold() in {"script", "run_script", "shell", "python", "execute_code"}:
        raise ValueError(f"Native plan step {step_index} attempted a prohibited code-execution tool.")
    return {"tool": tool.strip(), "args": _arguments(args, step_index)}


def _plan(value: dict[str, Any]) -> list[dict[str, Any]]:
    candidate: Any = None
    for field in PLAN_FIELDS:
        if field in value:
            candidate = value[field]
            break
    if candidate is None:
        for field in ("data", "result", "native_plan"):
            nested = value.get(field)
            if isinstance(nested, dict):
                for plan_field in PLAN_FIELDS:
                    if plan_field in nested:
                        candidate = nested[plan_field]
                        break
            if candidate is not None:
                break
    if candidate is None:
        return []
    if isinstance(candidate, dict):
        candidate = candidate.get("steps", candidate.get("operations", candidate.get("actions")))
    if not isinstance(candidate, list) or len(candidate) > 20:
        raise ValueError("NextAI returned an invalid or oversized native plan.")
    return [_normalize_step(step, index) for index, step in enumerate(candidate, start=1)]


def parse_response(raw: str) -> dict[str, Any]:
    """Return the stable {message, plan} envelope used by the FreeCAD workspace."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("NextAI returned an empty response. No native operation was executed.")
    value = _json_object(raw)
    updates = value.get("brief_updates", {})
    if not isinstance(updates, dict):
        updates = {}
    return {
        "message": _message(value),
        "plan": _plan(value),
        "brief_updates": updates,
    }
