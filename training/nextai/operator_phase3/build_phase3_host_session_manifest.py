#!/usr/bin/env python3
"""Build a strict Phase 3 host manifest from the active connector heartbeat.

AutoCAD/Revit require an explicit reviewed ribbon-binding file. BIMCraft uses
its live MCP tools/list + list_commands catalogue. This utility never guesses
a tool from a label and never invokes a host command.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any, Mapping, Sequence


SUPPORTED = {"autocad", "revit", "freecad", "bimcraft"}
EXPECTED_PROCESS_NAMES = {
    "autocad": ["acad.exe"],
    "revit": ["revit.exe"],
    "freecad": ["FreeCAD.exe"],
}
DEFAULT_ROOT = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "NextAI" / "handoff" / "connectors"


class ManifestBuildError(ValueError):
    pass


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ManifestBuildError(message)


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def sha256_json(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def load_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    _require(isinstance(value, dict), f"{path.name} must contain a JSON object.")
    return value


def _fresh_connector(status: Mapping[str, Any], host_id: str, max_age_seconds: int) -> None:
    _require(status.get("host_id") == host_id, "Connector heartbeat host_id does not match the requested host.")
    _require(status.get("status") == "connected", "The native host is not currently connected.")
    raw = str(status.get("last_seen_utc") or "")
    _require(raw, "Connector heartbeat is missing last_seen_utc.")
    try:
        seen = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ManifestBuildError("Connector heartbeat last_seen_utc is not a valid ISO-8601 timestamp.") from exc
    if seen.tzinfo is None:
        seen = seen.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - seen.astimezone(timezone.utc)).total_seconds()
    _require(0 <= age <= max_age_seconds, f"Connector heartbeat is stale ({age:.1f}s; max {max_age_seconds}s). Keep the host open and retry.")


def _tool_index(status: Mapping[str, Any], host_id: str) -> dict[tuple[str, str], dict[str, Any]]:
    tools = status.get("available_native_tools")
    _require(isinstance(tools, list) and tools, "The connector has not published live executable native-tool schemas.")
    output: dict[tuple[str, str], dict[str, Any]] = {}
    for index, item in enumerate(tools):
        _require(isinstance(item, Mapping), f"available_native_tools[{index}] is not an object.")
        tool_id = str(item.get("tool_id") or "")
        version = str(item.get("schema_version") or "")
        schema = item.get("schema")
        _require(item.get("host") == host_id and tool_id and version and isinstance(schema, Mapping) and schema,
                 f"available_native_tools[{index}] is missing host/tool/schema identity.")
        key = (tool_id, version)
        _require(key not in output, f"Duplicate live native tool {key}.")
        digest = sha256_json(schema)
        supplied = str(item.get("schema_sha256") or "")
        _require(not supplied or supplied.lower() == digest, f"{tool_id}: connector schema fingerprint does not match its schema.")
        output[key] = {
            "host": host_id,
            "tool_id": tool_id,
            "schema_version": version,
            "schema": dict(schema),
            "read_only": bool(item.get("read_only", False)),
        }
    return output


def _iter_autodesk_items(catalogue: Mapping[str, Any]):
    for tab in catalogue.get("tabs", []):
        if not isinstance(tab, Mapping):
            continue
        tab_title = str(tab.get("title") or "")
        for panel in tab.get("panels", []):
            if not isinstance(panel, Mapping):
                continue
            panel_title = str(panel.get("title") or "")
            stack = list(panel.get("items", []))
            while stack:
                item = stack.pop(0)
                if not isinstance(item, Mapping):
                    continue
                yield tab_title, panel_title, item
                children = item.get("children")
                if isinstance(children, list):
                    stack[0:0] = children


def _validate_locator(locator: Any, label: str) -> dict[str, Any]:
    _require(isinstance(locator, Mapping), f"{label}: an exact Windows UI Automation locator is required.")
    value = dict(locator)
    automation_id = str(value.get("automation_id") or "").strip()
    name = str(value.get("name") or "").strip()
    control_type = str(value.get("control_type") or "").strip()
    _require(
        bool(automation_id and control_type) or bool(name and control_type),
        f"{label}: locator must contain an exact automation_id or exact name plus control_type.",
    )
    parent_path = value.get("parent_path")
    if parent_path is not None:
        _require(isinstance(parent_path, list) and all(isinstance(item, str) and item for item in parent_path),
                 f"{label}: locator parent_path must be an array of exact UIA parent names.")
    return value


def list_autodesk_surface_candidates(
    status: Mapping[str, Any],
    host_id: str,
    max_age_seconds: int = 30,
) -> dict[str, Any]:
    """Export observed ribbon controls for human review; this is not an executable manifest."""
    _fresh_connector(status, host_id, max_age_seconds)
    catalogue = status.get("native_ui_catalog")
    _require(isinstance(catalogue, Mapping), "The connector has not captured its active Autodesk ribbon catalogue.")
    _require(catalogue.get("host_id") == host_id
             and catalogue.get("application_version") == status.get("application_version"),
             "Live ribbon catalogue host/version does not match connector heartbeat.")
    _require(catalogue.get("read_only") is True and catalogue.get("actions_invoked") is False,
             "Ribbon candidate discovery must remain read-only.")
    _require(catalogue.get("available") is True
             and catalogue.get("capture_status") == "captured_from_active_autodesk_ribbon",
             "Active Autodesk ribbon was not successfully captured.")
    tools = _tool_index(status, host_id)
    items = []
    for tab_title, panel_title, item in _iter_autodesk_items(catalogue):
        item_id = str(item.get("id") or "")
        command_parameter = str(item.get("command_parameter") or "")
        label = str(item.get("text") or "")
        if not (item_id or command_parameter or label):
            continue
        items.append({
            "tab_title": tab_title,
            "panel_title": panel_title,
            "id": item_id,
            "command_parameter": command_parameter,
            "label": label,
            "tooltip": str(item.get("tooltip") or ""),
            "runtime_type": str(item.get("runtime_type") or ""),
            "is_visible": item.get("is_visible") is True,
            "is_enabled": item.get("is_enabled") is True,
            "children": item.get("children", []),
            "admissible_for_reviewed_binding": (
                item.get("is_visible") is True and item.get("is_enabled") is True
                and bool(label) and bool(item_id or command_parameter)
            ),
        })
    return {
        "schema_version": "nextai.phase3.autodesk-ribbon-surface-candidates.v1",
        "status": "REVIEW_REQUIRED_NOT_AN_EXECUTABLE_HOST_MANIFEST",
        "host_id": host_id,
        "application_version": str(status.get("application_version") or ""),
        "connector_session_id": str(status.get("session_id") or ""),
        "source_heartbeat_utc": str(status.get("last_seen_utc") or ""),
        "available_native_tools": list(tools.values()),
        "observed_ribbon_items": items,
        "candidate_count": len(items),
        "admissible_candidate_count": sum(1 for item in items if item["admissible_for_reviewed_binding"]),
        "rule": "No tool mapping is guessed. Copy exact tab/panel/item identity into a reviewed bindings file and provide an exact UI Automation locator before building a host manifest.",
        "read_only": True,
        "actions_invoked": False,
    }


def build_autodesk_manifest(
    status: Mapping[str, Any],
    bindings_doc: Mapping[str, Any],
    host_id: str,
    max_age_seconds: int,
) -> dict[str, Any]:
    _fresh_connector(status, host_id, max_age_seconds)
    _require(bindings_doc.get("schema_version") == "nextai.phase3.reviewed-surface-bindings.v1",
             "Reviewed binding file has an unsupported schema_version.")
    _require(bindings_doc.get("host_id") == host_id, "Reviewed binding file host_id does not match.")
    version = str(status.get("application_version") or "")
    _require(version and bindings_doc.get("application_version") == version,
             "Reviewed bindings must pin the exact currently connected application version.")
    catalogue = status.get("native_ui_catalog")
    _require(isinstance(catalogue, Mapping), "The connector has not captured its active Autodesk ribbon catalogue.")
    _require(catalogue.get("host_id") == host_id and catalogue.get("application_version") == version,
             "Live ribbon catalogue host/version does not match connector heartbeat.")
    _require(catalogue.get("read_only") is True and catalogue.get("actions_invoked") is False,
             "Ribbon catalogue must be read-only and must not have invoked actions.")
    _require(catalogue.get("available") is True and catalogue.get("capture_status") == "captured_from_active_autodesk_ribbon",
             "Active Autodesk ribbon was not successfully captured.")

    tools = _tool_index(status, host_id)
    raw_bindings = bindings_doc.get("bindings")
    _require(isinstance(raw_bindings, list) and raw_bindings,
             "At least one reviewed ribbon-to-tool binding is required.")
    surfaces = []
    surface_ids: set[str] = set()
    all_items = list(_iter_autodesk_items(catalogue))
    for index, binding in enumerate(raw_bindings):
        _require(isinstance(binding, Mapping), f"bindings[{index}] must be an object.")
        surface_id = str(binding.get("surface_id") or "").strip()
        _require(surface_id and surface_id not in surface_ids, "Reviewed surface IDs must be unique and non-empty.")
        surface_ids.add(surface_id)
        tab_title = str(binding.get("tab_title") or "")
        panel_title = str(binding.get("panel_title") or "")
        selector = binding.get("item_selector")
        _require(isinstance(selector, Mapping), f"{surface_id}: item_selector is required.")
        selector_field = str(selector.get("field") or "")
        selector_value = str(selector.get("value") or "")
        _require(selector_field in {"id", "command_parameter"} and selector_value,
                 f"{surface_id}: item_selector must use exact ribbon id or command_parameter.")
        matches = [
            item for tab, panel, item in all_items
            if tab == tab_title and panel == panel_title
            and str(item.get(selector_field) or "") == selector_value
        ]
        _require(len(matches) == 1,
                 f"{surface_id}: exact live ribbon selector must match one item; found {len(matches)}.")
        item = matches[0]
        _require(item.get("is_visible") is True and item.get("is_enabled") is True,
                 f"{surface_id}: ribbon item is not positively visible and enabled.")
        label = str(binding.get("label") or "")
        _require(label and label == str(item.get("text") or ""),
                 f"{surface_id}: reviewed label must exactly equal the observed ribbon text.")
        command_id = str(binding.get("native_command_identifier") or "")
        observed_command = str(item.get("command_parameter") or item.get("id") or "")
        _require(command_id and command_id == observed_command,
                 f"{surface_id}: command identifier does not exactly match the observed ribbon item.")
        tool_id = str(binding.get("native_tool_id") or "")
        tool_version = str(binding.get("tool_schema_version") or "")
        tool = tools.get((tool_id, tool_version))
        _require(tool is not None, f"{surface_id}: referenced native tool/schema version is not in the live connector registry.")
        locator = _validate_locator(binding.get("locator"), surface_id)
        surfaces.append({
            "surface_id": surface_id,
            "surface_type": "ribbon_button",
            "label": label,
            "panel_path": [tab_title, panel_title],
            "native_command_identifier": command_id,
            "native_tool_id": tool_id,
            "tool_schema_version": tool_version,
            "input_schema_sha256": sha256_json(tool["schema"]),
            "locator": locator,
        })
    return _base_manifest(status, host_id, tools, surfaces, bindings_doc)


def _collect_bimcraft_command_records(value: Any) -> list[dict[str, str]]:
    """Find real list_commands records inside the MCP result's nested content."""
    found: dict[str, dict[str, str]] = {}

    def visit(node: Any) -> None:
        if isinstance(node, Mapping):
            command_id = str(node.get("id") or "").strip()
            label = str(node.get("label") or "").strip()
            if command_id:
                parameter_value = None
                for key in ("parameters", "params", "params_doc", "description"):
                    if key in node:
                        parameter_value = node[key]
                        break
                if parameter_value is not None:
                    if isinstance(parameter_value, str):
                        parameter_description = parameter_value.strip()
                    else:
                        parameter_description = json.dumps(
                            parameter_value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                        )
                    menu = str(node.get("menu") or "Native commands").strip()
                    if command_id in found:
                        _require(found[command_id] == {
                            "id": command_id, "label": label, "menu": menu, "params": parameter_description
                        }, f"Conflicting duplicate BIMCraft command record: {command_id}.")
                    else:
                        found[command_id] = {
                            "id": command_id,
                            "label": label,
                            "menu": menu,
                            "params": parameter_description,
                        }
            for key, child in node.items():
                if isinstance(child, (Mapping, list, tuple)):
                    visit(child)
                elif key == "text" and isinstance(child, str):
                    # MCP tools/call commonly wraps list_commands JSON in a
                    # content[].text field. Parse only that defined transport
                    # field; never parse arbitrary descriptions as instructions.
                    text_value = child.strip()
                    if text_value.startswith(("{", "[")):
                        try:
                            visit(json.loads(text_value))
                        except json.JSONDecodeError:
                            pass
        elif isinstance(node, (list, tuple)):
            for child in node:
                visit(child)

    visit(value)
    return list(found.values())


def build_bimcraft_manifest(
    status: Mapping[str, Any],
    privacy_doc: Mapping[str, Any],
    expected_process_names: Sequence[str],
    max_age_seconds: int,
) -> dict[str, Any]:
    _fresh_connector(status, "bimcraft", max_age_seconds)
    catalogue = status.get("native_ui_catalog")
    _require(isinstance(catalogue, Mapping) and catalogue.get("host_id") == "bimcraft",
             "Live BIMCraft connector catalogue is missing.")
    _require(catalogue.get("read_only") is True and catalogue.get("actions_invoked") is False,
             "BIMCraft catalogue must be read-only.")
    _require(catalogue.get("capture_status") == "captured_from_live_bimcraft_mcp",
             "BIMCraft MCP catalogue was not captured from the connected live bridge.")
    tools = _tool_index(status, "bimcraft")
    raw_mcp_tools = catalogue.get("mcp_tools")
    _require(isinstance(raw_mcp_tools, list) and raw_mcp_tools,
             "BIMCraft live tools/list catalogue is missing.")
    mcp_tool_schemas = {
        str(item.get("name") or ""): item.get("inputSchema")
        for item in raw_mcp_tools
        if isinstance(item, Mapping)
        and str(item.get("name") or "")
        and isinstance(item.get("inputSchema"), Mapping)
    }
    mcp_names = set(mcp_tool_schemas)
    for name, mcp_schema in mcp_tool_schemas.items():
        key = ("bimcraft." + name, next((v for (tool, v) in tools if tool == "bimcraft." + name), ""))
        published = tools.get(key)
        if published is not None:
            _require(
                sha256_json(mcp_schema) == sha256_json(published["schema"]),
                f"BIMCraft MCP tool {name!r} schema differs from the active NextAI host-tool registry."
            )
    commands = _collect_bimcraft_command_records(catalogue.get("native_command_catalog"))
    _require(commands,
             "BIMCraft live list_commands catalogue is missing or contains no exact command/parameter records.")
    surfaces = []
    for name in sorted(mcp_names):
        key = ("bimcraft." + name, next((v for (tool, v) in tools if tool == "bimcraft." + name), ""))
        tool = tools.get(key)
        if tool is None:
            continue
        surfaces.append({
            "surface_id": "bimcraft:mcp-tool:" + name,
            "surface_type": "mcp_tool",
            "label": name,
            "panel_path": ["Live MCP tools"],
            "native_command_identifier": name,
            "native_tool_id": tool["tool_id"],
            "tool_schema_version": tool["schema_version"],
            "input_schema_sha256": sha256_json(tool["schema"]),
            "visible": True,
            "enabled": True,
        })
    execute_tools = [(key, tool) for key, tool in tools.items() if key[0] == "bimcraft.execute"]
    _require(len(execute_tools) == 1, "BIMCraft must publish exactly one live bimcraft.execute command/params tool.")
    execute_key, execute = execute_tools[0]
    command_ids: set[str] = set()
    for index, command in enumerate(commands):
        command_id = command["id"]
        label = command["label"]
        menu = command["menu"]
        _require(command_id and label and command_id not in command_ids,
                 f"BIMCraft native command {index} has missing or duplicate identity.")
        command_ids.add(command_id)
        surfaces.append({
            "surface_id": "bimcraft:mcp-command:" + command_id,
            "surface_type": "mcp_command",
            "label": label,
            "panel_path": [part.strip() for part in menu.split(">") if part.strip()],
            "native_command_parameter_contract": command["params"],
            "native_command_identifier": command_id,
            "native_tool_id": execute_key[0],
            "tool_schema_version": execute_key[1],
            "input_schema_sha256": sha256_json(execute["schema"]),
            "visible": True,
            "enabled": True,
        })
    _require(surfaces, "BIMCraft live MCP session yielded no callable tools or native commands.")
    return _base_manifest(status, "bimcraft", tools, surfaces, privacy_doc, expected_process_names)


def _base_manifest(
    status: Mapping[str, Any],
    host_id: str,
    tools: Mapping[tuple[str, str], Mapping[str, Any]],
    surfaces: list[dict[str, Any]],
    review: Mapping[str, Any],
    expected_process_names: Sequence[str] | None = None,
) -> dict[str, Any]:
    version = str(status.get("application_version") or "")
    process_names = list(expected_process_names or EXPECTED_PROCESS_NAMES.get(host_id, []))
    _require(process_names and all(isinstance(x, str) and x.strip() for x in process_names),
             "Expected active host process names must be explicitly pinned.")
    privacy = review.get("privacy") if "privacy" in review else review
    visual = review.get("visual_source")
    _require(isinstance(privacy, Mapping), "An explicit privacy review is required.")
    _require(
        privacy.get("contains_personal_data") is False
        or (privacy.get("contains_personal_data") is True and privacy.get("redaction_status") == "complete"),
        "Review the project/window for personal data or complete redaction before capture.",
    )
    _require(isinstance(visual, Mapping)
             and visual.get("source_type") == "native_application_session"
             and visual.get("terms_reviewed") is True
             and visual.get("permission_status") == "granted"
             and str(visual.get("license") or "").strip(),
             "Visual source permission/terms metadata is missing.")
    _require(surfaces, "No exact live UI/MCP surface bindings were created.")
    return {
        "schema_version": "nextai.phase3.host-session-manifest.v1",
        "host_id": host_id,
        "application_version": version,
        "expected_process_names": process_names,
        "available_tools": list(tools.values()),
        "surface_bindings": surfaces,
        "privacy": dict(privacy),
        "visual_source": dict(visual),
        "source_connector_session_id": str(status.get("session_id") or ""),
        "source_document_id": str(status.get("document_id") or ""),
        "source_heartbeat_utc": str(status.get("last_seen_utc") or ""),
        "read_only": True,
        "actions_invoked": False,
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, choices=sorted(SUPPORTED))
    parser.add_argument("--connector-status", type=Path)
    parser.add_argument("--bindings", type=Path,
                        help="Required reviewed exact ribbon binding map for AutoCAD/Revit.")
    parser.add_argument("--privacy-review", type=Path,
                        help="Required privacy/visual-source review JSON for BIMCraft.")
    parser.add_argument("--process-name", action="append", default=[],
                        help="BIMCraft executable process name; repeat when multiple exact signed names are used.")
    parser.add_argument("--list-surfaces", action="store_true",
                        help="For AutoCAD/Revit, export exact observed ribbon items for review; does not create an executable manifest.")
    parser.add_argument("--max-age-seconds", type=int, default=30)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    status_path = args.connector_status or (DEFAULT_ROOT / (args.host + ".json"))
    status = load_object(status_path)
    if args.host in {"autocad", "revit"} and args.list_surfaces:
        report = list_autodesk_surface_candidates(status, args.host, args.max_age_seconds)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
        print(json.dumps({
            "status": report["status"],
            "host_id": args.host,
            "application_version": report["application_version"],
            "candidate_count": report["candidate_count"],
            "admissible_candidate_count": report["admissible_candidate_count"],
            "output": str(args.output.resolve()),
            "actions_invoked": False,
        }, indent=2))
        return 0
    if args.host in {"autocad", "revit"}:
        if not args.bindings:
            raise SystemExit("--bindings is required for exact AutoCAD/Revit ribbon-to-tool review.")
        review = load_object(args.bindings)
        manifest = build_autodesk_manifest(status, review, args.host, args.max_age_seconds)
    elif args.host == "bimcraft":
        if not args.privacy_review or not args.process_name:
            raise SystemExit("--privacy-review and at least one exact --process-name are required for BIMCraft.")
        review = load_object(args.privacy_review)
        manifest = build_bimcraft_manifest(status, review, args.process_name, args.max_age_seconds)
    else:
        raise SystemExit("FreeCAD has a native embedded-Python manifest writer: call write_phase3_capture_manifest(...) from its Python console.")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": "READY_FOR_READ_ONLY_DESKTOP_CAPTURE",
        "host_id": args.host,
        "application_version": manifest["application_version"],
        "surface_count": len(manifest["surface_bindings"]),
        "tool_count": len(manifest["available_tools"]),
        "process_names": manifest["expected_process_names"],
        "manifest_path": str(args.output.resolve()),
        "actions_invoked": False,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
