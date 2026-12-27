"""Capture a real, read-only Windows CAD/BIM workspace snapshot for Phase 3.

The host adapter supplies live native tool schemas and exact UI-to-tool bindings.
This module only captures the foreground application window and resolves those
bindings against live Windows UI Automation controls. It never clicks controls
or executes CAD/BIM commands.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Mapping, Sequence


class Phase3UICaptureError(RuntimeError):
    """Raised when live UI evidence cannot be captured without guessing."""


def _canonical_bytes(value: Any) -> bytes:
    try:
        return json.dumps(
            value, ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise Phase3UICaptureError(f"Evidence is not canonical JSON: {exc}") from exc


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise Phase3UICaptureError(message)


def _normalise_process_name(value: Any) -> str:
    return Path(str(value or "")).name.casefold()


def _validate_privacy_review(privacy: Any) -> dict[str, Any]:
    _require(isinstance(privacy, Mapping), "An explicit privacy review is required before screenshot capture.")
    result = dict(privacy)
    _require(
        result.get("contains_personal_data") is False or result.get("redaction_status") == "complete",
        "The active application window/project may contain personal data; redact it before capture.",
    )
    return result


def _control_rect(control: Mapping[str, Any], window_rect: Sequence[int]) -> dict[str, int]:
    rect = control.get("screen_rect")
    _require(isinstance(rect, Mapping), "UI Automation control is missing its screen rectangle.")
    try:
        left, top = int(rect["left"]), int(rect["top"])
        right, bottom = int(rect["right"]), int(rect["bottom"])
    except (KeyError, TypeError, ValueError) as exc:
        raise Phase3UICaptureError("UI Automation returned an invalid control rectangle.") from exc
    win_left, win_top, win_right, win_bottom = map(int, window_rect)
    x, y = left - win_left, top - win_top
    width, height = right - left, bottom - top
    _require(width > 0 and height > 0, "Visible UI controls must have a non-empty screen rectangle.")
    _require(x >= 0 and y >= 0 and x + width <= win_right - win_left and
             y + height <= win_bottom - win_top,
             "UI control rectangle falls outside the captured application window.")
    return {"x": x, "y": y, "width": width, "height": height}


def _matches_locator(control: Mapping[str, Any], locator: Mapping[str, Any]) -> bool:
    """Exact UIA matching only: no fuzzy labels or partial-string matching."""
    automation_id = str(locator.get("automation_id") or "")
    name = str(locator.get("name") or "")
    control_type = str(locator.get("control_type") or "")
    parent_path = locator.get("parent_path")
    if automation_id:
        if str(control.get("automation_id") or "") != automation_id:
            return False
    else:
        _require(name and control_type,
                 "A locator needs an exact automation_id or exact name plus control_type.")
        if str(control.get("name") or "") != name:
            return False
        if str(control.get("control_type") or "") != control_type:
            return False
    if control_type and str(control.get("control_type") or "") != control_type:
        return False
    if parent_path is not None:
        _require(isinstance(parent_path, list) and all(isinstance(p, str) for p in parent_path),
                 "parent_path must be a list of exact UIA parent names.")
        if control.get("parent_path") != parent_path:
            return False
    return True


def normalise_live_catalogue(
    *,
    host_manifest: Mapping[str, Any],
    process_id: int,
    process_name: str,
    window_title: str,
    window_rect: Sequence[int],
    screenshot_path: str | Path,
    screenshot_width: int,
    screenshot_height: int,
    controls: list[Mapping[str, Any]],
    captured_at_utc: str | None = None,
) -> dict[str, Any]:
    """Bind explicitly declared native tools to exact live UIA controls."""
    host_id = str(host_manifest.get("host_id") or "")
    version = str(host_manifest.get("application_version") or "")
    _require(host_id in {"autocad", "revit", "freecad", "bimcraft"},
             "Unsupported Phase 3 host.")
    _require(version.strip(), "The exact active application version/build is required.")
    _require(isinstance(process_id, int) and process_id > 0, "A live foreground process ID is required.")
    _require(window_title.strip(), "The active application window title is required.")
    _require(screenshot_width >= 512 and screenshot_height >= 512,
             "The active application screenshot must be at least 512 × 512 pixels.")
    expected_names = host_manifest.get("expected_process_names")
    _require(isinstance(expected_names, list) and expected_names,
             "The host manifest must pin the expected executable process names.")
    expected = {_normalise_process_name(x) for x in expected_names}
    _require(_normalise_process_name(process_name) in expected,
             f"Foreground process {process_name!r} does not match the selected {host_id} host.")
    screenshot = Path(screenshot_path).expanduser().resolve()
    _require(screenshot.is_file(), "The active application screenshot file is missing.")
    screenshot_hash = _sha256_file(screenshot)

    tools = host_manifest.get("available_tools")
    _require(isinstance(tools, list) and tools,
             "The host adapter did not provide live native tool schemas.")
    tool_index: dict[tuple[str, str], dict[str, Any]] = {}
    for tool in tools:
        _require(isinstance(tool, Mapping), "Every live tool entry must be an object.")
        key = (str(tool.get("tool_id") or ""), str(tool.get("schema_version") or ""))
        _require(tool.get("host") == host_id and key[0] and key[1],
                 "Every live tool must have an exact host, tool_id and schema_version.")
        _require(isinstance(tool.get("schema"), Mapping) and tool["schema"],
                 f"Live tool {key[0]!r} is missing its runtime input schema.")
        _require(key not in tool_index, f"Duplicate live native tool: {key}.")
        tool_index[key] = dict(tool)

    bindings = host_manifest.get("surface_bindings")
    _require(isinstance(bindings, list) and bindings,
             "The host adapter must provide exact, reviewed UI-control-to-tool bindings.")
    surfaces: list[dict[str, Any]] = []
    used_surface_ids: set[str] = set()
    for binding in bindings:
        _require(isinstance(binding, Mapping), "Every UI binding must be an object.")
        binding = dict(binding)
        surface_id = str(binding.get("surface_id") or "").strip()
        _require(surface_id and surface_id not in used_surface_ids,
                 "Surface IDs must be present and unique within a capture.")
        used_surface_ids.add(surface_id)
        surface_type = str(binding.get("surface_type") or "")
        _require(surface_type in {"ribbon_button", "toolbar_action", "menu_item", "mcp_tool", "mcp_command"},
                 f"{surface_id}: unsupported live surface type {surface_type!r}.")
        control: Mapping[str, Any] = {}
        rect_value = None
        if surface_type in {"ribbon_button", "toolbar_action", "menu_item"}:
            locator = binding.get("locator")
            _require(isinstance(locator, Mapping), f"{surface_id}: exact UIA locator is missing.")
            matches = [item for item in controls if _matches_locator(item, locator)]
            _require(len(matches) == 1,
                     f"{surface_id}: expected exactly one live UIA control; found {len(matches)}.")
            control = matches[0]
            _require(control.get("visible") is True and control.get("enabled") is True,
                     f"{surface_id}: hidden or disabled controls cannot ground a positive action.")
            rect_value = _control_rect(control, window_rect)
        else:
            # MCP tools/commands are live callable surfaces, not necessarily visible
            # ribbon buttons. Their availability is proven by tools/list/list_commands.
            _require(binding.get("visible") is True and binding.get("enabled") is True,
                     f"{surface_id}: live MCP surface must be explicitly advertised and callable.")
        tool_key = (
            str(binding.get("native_tool_id") or ""),
            str(binding.get("tool_schema_version") or ""),
        )
        _require(tool_key in tool_index,
                 f"{surface_id}: binding references an undiscovered native tool {tool_key}.")
        schema_hash = _sha256(tool_index[tool_key]["schema"])
        supplied_hash = str(binding.get("input_schema_sha256") or schema_hash)
        _require(supplied_hash == schema_hash,
                 f"{surface_id}: binding schema hash differs from the live host schema.")
        label = str(binding.get("label") or "")
        _require(label.strip(), f"{surface_id}: the observed control label is missing.")
        surface = {
            "surface_id": surface_id,
            "surface_type": surface_type,
            "label": label,
            "panel_path": binding.get("panel_path", []),
            "native_command_identifier": str(binding.get("native_command_identifier") or ""),
            "native_tool_id": tool_key[0],
            "tool_schema_version": tool_key[1],
            "input_schema_sha256": schema_hash,
            "visible": True,
            "enabled": True,
            "automation_id": str(control.get("automation_id") or ""),
            "control_type": str(control.get("control_type") or
                                 ("MCP Tool" if surface_type == "mcp_tool" else
                                  "MCP Command" if surface_type == "mcp_command" else "")),
            "screenshot_sha256": screenshot_hash,
            **({"screen_rect": rect_value} if rect_value is not None else {}),
        }
        surfaces.append(surface)

    captured_at = captured_at_utc or datetime.now(timezone.utc).isoformat()
    catalogue = {
        "schema_version": "nextai.native-ui-action-surface.v1",
        "host_id": host_id,
        "application_version": version,
        "captured_at_utc": captured_at,
        "read_only": True,
        "actions_invoked": False,
        "discovery_source": {
            "live_runtime": True,
            "source": "Windows UI Automation from the active foreground CAD/BIM process",
            "tool_schemas": "host adapter live in-process/MCP tool catalogue",
        },
        "ui_capture": {
            "capture_source": "active_application_window",
            "process_id": process_id,
            "process_name": process_name,
            "window_title": window_title,
            "captured_at_utc": captured_at,
            "image_width": screenshot_width,
            "image_height": screenshot_height,
            "screenshot_sha256": screenshot_hash,
            "visual_input_sheet_id": "workspace_snapshot",
            "screenshot_path": str(screenshot),
        },
        "surface_items": surfaces,
    }
    catalogue["catalogue_sha256"] = _sha256(catalogue)
    return catalogue


def _capture_foreground(
    host_manifest: Mapping[str, Any],
    output_dir: Path,
    *,
    evidence_root: Path | None = None,
    visual_discipline: str = "coordination",
) -> dict[str, Any]:
    # Validate consent/privacy before obtaining any pixels from the active window.
    privacy_review = _validate_privacy_review(host_manifest.get("privacy"))
    if __import__("os").name != "nt":
        raise Phase3UICaptureError("Live desktop capture requires Windows with the native CAD/BIM application open.")
    try:
        import win32gui
        import win32process
        import psutil
        from PIL import ImageGrab
        from pywinauto import Desktop
    except ImportError as exc:
        raise Phase3UICaptureError(
            "Install the Phase 3 Windows capture requirements: pywinauto, pywin32, psutil and Pillow."
        ) from exc

    hwnd = win32gui.GetForegroundWindow()
    _require(hwnd, "There is no active foreground application window.")
    _thread_id, process_id = win32process.GetWindowThreadProcessId(hwnd)
    _require(process_id > 0, "Could not identify the foreground application process.")
    process_name = psutil.Process(process_id).name()
    title = win32gui.GetWindowText(hwnd)
    rect = tuple(int(x) for x in win32gui.GetWindowRect(hwnd))
    _require(len(rect) == 4 and rect[2] - rect[0] >= 512 and rect[3] - rect[1] >= 512,
             "The active application window is too small or minimised.")
    output_dir.mkdir(parents=True, exist_ok=True)
    screenshot_path = output_dir / "active-application.png"
    image = ImageGrab.grab(bbox=rect, all_screens=True)
    image.save(screenshot_path, format="PNG")
    width, height = image.size

    try:
        window = Desktop(backend="uia").window(handle=hwnd).wrapper_object()
        descendants = window.descendants()
    except Exception as exc:
        raise Phase3UICaptureError(f"Could not inspect the live application UI Automation tree: {exc}") from exc
    controls: list[dict[str, Any]] = []
    for item in descendants:
        try:
            info = item.element_info
            box = item.rectangle()
            parent_names = []
            parent = item.parent()
            for _ in range(5):
                if parent is None:
                    break
                parent_name = str(getattr(parent.element_info, "name", "") or "")
                if parent_name:
                    parent_names.append(parent_name)
                parent = parent.parent()
            controls.append({
                "automation_id": str(getattr(info, "automation_id", "") or ""),
                "name": str(getattr(info, "name", "") or ""),
                "control_type": str(getattr(info, "control_type", "") or ""),
                "parent_path": list(reversed(parent_names)),
                "visible": bool(item.is_visible()),
                "enabled": bool(item.is_enabled()),
                "screen_rect": {
                    "left": int(box.left), "top": int(box.top),
                    "right": int(box.right), "bottom": int(box.bottom),
                },
            })
        except Exception:
            continue

    catalogue = normalise_live_catalogue(
        host_manifest=host_manifest,
        process_id=int(process_id),
        process_name=process_name,
        window_title=title,
        window_rect=rect,
        screenshot_path=screenshot_path,
        screenshot_width=width,
        screenshot_height=height,
        controls=controls,
    )
    visual_source = host_manifest.get("visual_source")
    _require(isinstance(visual_source, Mapping),
             "The session manifest must include source-permission and privacy metadata for the workspace image.")
    _require(visual_discipline in {"architecture", "electrical", "mechanical", "plumbing", "coordination"},
             "Workspace snapshots must be assigned to an engineering discipline.")
    evidence_root_resolved = (evidence_root or output_dir.parent).expanduser().resolve()
    try:
        relative_screenshot = screenshot_path.relative_to(evidence_root_resolved).as_posix()
    except ValueError as exc:
        raise Phase3UICaptureError(
            "The screenshot must be stored beneath --evidence-root so its artifact can be hashed offline."
        ) from exc
    screenshot_hash = catalogue["ui_capture"]["screenshot_sha256"]
    visual_input = {
        "sheet_id": "workspace_snapshot",
        "kind": "workspace_snapshot",
        "discipline": visual_discipline,
        "title": title,
        "scale": "not_to_scale_workspace_snapshot",
        "image_path": str(screenshot_path),
        "image_sha256": screenshot_hash,
        "artifact": {"path": relative_screenshot, "sha256": screenshot_hash},
        "source": dict(visual_source),
    }
    bundle = {
        "schema_version": "nextai.phase3.ui-capture-bundle.v1",
        "status": "CAPTURED_READ_ONLY_NOT_YET_A_NATIVE_EXECUTION_TRACE",
        "host_id": catalogue["host_id"],
        "application_version": catalogue["application_version"],
        "process_id": int(process_id),
        "window_title": title,
        "native_ui_catalogue": catalogue,
        "available_tools": host_manifest["available_tools"],
        "visual_inputs": [visual_input],
        "privacy": privacy_review,
        "provenance": {"application_process_observed": True},
        "evidence_root": str(evidence_root_resolved),
        "screenshot_path": str(screenshot_path),
        "screenshot_sha256": catalogue["ui_capture"]["screenshot_sha256"],
        "captured_at_utc": catalogue["captured_at_utc"],
        "actions_invoked": False,
    }
    (output_dir / "native-ui-catalogue.json").write_text(
        json.dumps(catalogue, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (output_dir / "phase3-ui-capture-bundle.json").write_text(
        json.dumps(bundle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return bundle


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-manifest", required=True, type=Path,
                        help="Host-generated JSON with live schemas and exact UI bindings.")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--evidence-root", type=Path, default=None,
                        help="Root under which the screenshot artifact path must remain relative. Defaults to output-dir's parent.")
    parser.add_argument("--discipline", choices=["architecture", "electrical", "mechanical", "plumbing", "coordination"],
                        default="coordination", help="Engineering discipline represented by the active workspace snapshot.")
    args = parser.parse_args()
    manifest = json.loads(args.session_manifest.read_text(encoding="utf-8"))
    bundle = _capture_foreground(
        manifest, args.output_dir,
        evidence_root=args.evidence_root,
        visual_discipline=args.discipline,
    )
    print(json.dumps({
        "status": bundle["status"],
        "host_id": bundle["host_id"],
        "application_version": bundle["application_version"],
        "process_id": bundle["process_id"],
        "window_title": bundle["window_title"],
        "surface_count": len(bundle["native_ui_catalogue"]["surface_items"]),
        "screenshot_sha256": bundle["screenshot_sha256"],
        "actions_invoked": False,
        "privacy_review": bundle["privacy"],
        "bundle": str(args.output_dir / "phase3-ui-capture-bundle.json"),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
