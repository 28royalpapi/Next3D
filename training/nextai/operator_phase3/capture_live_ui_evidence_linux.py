"""Capture a native CAD/BIM application's real Linux GUI surface for Phase 3.

The host adapter must first produce a live in-process session manifest and raw
Qt toolbar catalogue. This collector binds those exact QAction/QToolButton
objects to an active X11 application window screenshot and process identity.
It is read-only: it never invokes CAD commands or mutates the document.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
from typing import Any, Mapping


from capture_live_ui_evidence import Phase3UICaptureError, normalise_live_catalogue


def _stable_window_title(value: str) -> str:
    """Remove only FreeCAD's leading modified-marker decoration."""
    return str(value or "").lstrip(" *").strip()


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise Phase3UICaptureError(message)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _window_for_process(process_id: int, expected_title: str) -> tuple[int, str]:
    """Resolve a visible X11 window owned by the exact captured host PID."""
    try:
        result = subprocess.run(
            ["xdotool", "search", "--onlyvisible", "--pid", str(process_id)],
            check=True, capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise Phase3UICaptureError(f"Could not query X11 windows for PID {process_id}: {exc}") from exc
    matches = []
    for raw in result.stdout.splitlines():
        if not raw.strip().isdigit():
            continue
        window_id = int(raw.strip())
        title_result = subprocess.run(
            ["xdotool", "getwindowname", str(window_id)],
            capture_output=True, text=True, timeout=5,
        )
        title = title_result.stdout.strip()
        # FreeCAD prepends an asterisk while a document is modified. It can
        # disappear after save/reopen without changing the process or window.
        # Compare the stable title while retaining the exact captured title
        # in the evidence catalogue.
        stable_title = _stable_window_title(title)
        stable_expected = _stable_window_title(expected_title)
        if stable_title == stable_expected:
            matches.append((window_id, title))
    _require(len(matches) == 1,
             f"Expected one visible X11 window for the exact host process/title; found {len(matches)}.")
    return matches[0]


def _action_index(raw_catalogue: Mapping[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    # FreeCAD legitimately repeats commands across toolbars (for example snap
    # controls). The surface binding includes its exact toolbar path, so index
    # by (toolbar title, command ID) rather than guessing which duplicate wins.
    output: dict[tuple[str, str], dict[str, Any]] = {}
    for toolbar in raw_catalogue.get("toolbars", []):
        if not isinstance(toolbar, Mapping):
            continue
        toolbar_title = str(toolbar.get("title") or "Toolbar")
        for action in toolbar.get("actions", []):
            if not isinstance(action, Mapping):
                continue
            command = str(action.get("object_name") or action.get("command_data") or "").strip()
            key = (toolbar_title, command)
            if command:
                _require(key not in output,
                         f"Duplicate live FreeCAD command {command!r} within toolbar {toolbar_title!r}.")
                output[key] = dict(action, _toolbar_title=toolbar_title)
    return output


def capture_linux_ui_bundle(
    *,
    session_manifest_path: Path,
    raw_catalogue_path: Path,
    runtime_window_path: Path,
    screenshot_path: Path,
    output_dir: Path,
    evidence_root: Path,
    discipline: str,
) -> dict[str, Any]:
    manifest = json.loads(session_manifest_path.read_text(encoding="utf-8"))
    raw = json.loads(raw_catalogue_path.read_text(encoding="utf-8"))
    runtime = json.loads(runtime_window_path.read_text(encoding="utf-8"))

    _require(manifest.get("host_id") in {"freecad", "bimcraft"},
             "Linux live capture currently supports FreeCAD and BIMCraft sessions only.")
    _require(raw.get("host_id") == manifest.get("host_id"),
             "Raw UI catalogue host differs from its native session manifest.")
    _require(raw.get("application_version") == manifest.get("application_version"),
             "Raw UI catalogue version differs from the native session manifest.")
    _require(runtime.get("host_version") == manifest.get("application_version"),
             "Runtime window version differs from the native session manifest.")
    _require(discipline in {"architecture", "electrical", "mechanical", "plumbing", "coordination"},
             "Choose a supported engineering discipline for the workspace snapshot.")

    process_id = runtime.get("process_id")
    process_name = str(runtime.get("process_name") or "").strip()
    window_title = str(runtime.get("window_title") or "").strip()
    _require(isinstance(process_id, int) and process_id > 0,
             "The host's live process ID is required.")
    _require(Path(f"/proc/{process_id}").exists(),
             f"The captured host process {process_id} is no longer running.")
    comm = Path(f"/proc/{process_id}/comm").read_text(encoding="utf-8").strip().casefold()
    _require(comm == process_name.casefold(),
             f"/proc process name {comm!r} differs from captured name {process_name!r}.")
    window_id, live_title = _window_for_process(process_id, window_title)
    _require(_stable_window_title(live_title) == _stable_window_title(window_title),
             "The X11 window identity changed after native UI discovery (apart from FreeCAD's modified marker).")

    screenshot = screenshot_path.expanduser().resolve()
    _require(screenshot.is_file(), "Active application screenshot does not exist.")
    from PIL import Image
    with Image.open(screenshot) as image:
        width, height = image.size
        encoding = image.format
    frame = runtime.get("window_frame") or {}
    _require(width == int(frame.get("width", -1)) and height == int(frame.get("height", -1)),
             "Screenshot dimensions do not match the active FreeCAD window frame.")
    _require(width >= 512 and height >= 512,
             "Active application screenshot must be at least 512 × 512 pixels.")
    screenshot_hash = _sha256_file(screenshot)

    frame_x, frame_y = int(frame["x"]), int(frame["y"])
    main_origin = runtime.get("main_window_origin_global") or {}
    main_x, main_y = int(main_origin["x"]), int(main_origin["y"])
    action_index = _action_index(raw)

    controls: list[dict[str, Any]] = []
    for binding in manifest.get("surface_bindings", []):
        locator = binding.get("locator") or {}
        command = str(binding.get("native_command_identifier") or "").strip()
        panel_path = binding.get("panel_path") or []
        toolbar_title = str(panel_path[-1]) if panel_path else "Toolbar"
        action = action_index.get((toolbar_title, command))
        _require(action is not None,
                 f"{binding.get('surface_id')}: native command {command!r} is absent from live toolbar {toolbar_title!r}.")
        rect = action.get("screen_rect")
        _require(isinstance(rect, Mapping), f"{command}: live Qt button rectangle is missing.")
        _require(action.get("visible") is True and action.get("enabled") is True
                 and action.get("control_fully_visible") is True,
                 f"{command}: toolbar control is hidden, disabled or clipped.")
        # QAction widget geometry is relative to QMainWindow. Convert to the
        # absolute X11 rectangle expected by the shared, strict normalizer.
        controls.append({
            "automation_id": str(action.get("object_name") or command),
            "name": str(locator.get("name") or action.get("text") or ""),
            "control_type": str(locator.get("control_type") or "Button"),
            "visible": True,
            "enabled": True,
            "screen_rect": {
                "left": main_x + int(rect["x"]),
                "top": main_y + int(rect["y"]),
                "right": main_x + int(rect["x"]) + int(rect["width"]),
                "bottom": main_y + int(rect["y"]) + int(rect["height"]),
            },
        })

    captured_at = datetime.now(timezone.utc).isoformat()
    catalogue = normalise_live_catalogue(
        host_manifest=manifest,
        process_id=process_id,
        process_name=process_name,
        window_title=window_title,
        window_rect=(frame_x, frame_y, frame_x + width, frame_y + height),
        screenshot_path=screenshot,
        screenshot_width=width,
        screenshot_height=height,
        controls=controls,
        captured_at_utc=captured_at,
    )
    # Override only the provenance label; the matching, visibility, geometry,
    # schema and screenshot checks above are shared with the Windows capture path.
    catalogue["discovery_source"]["source"] = (
        "FreeCAD live Qt QAction/QToolButton objects plus X11 process/window capture"
    )
    catalogue["catalogue_sha256"] = hashlib.sha256(json.dumps(
        {k: v for k, v in catalogue.items() if k != "catalogue_sha256"},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")).hexdigest()

    visual_source = manifest.get("visual_source")
    _require(isinstance(visual_source, Mapping),
             "The host session manifest must carry screenshot permission and license metadata.")
    root = evidence_root.expanduser().resolve()
    try:
        relative_screenshot = screenshot.relative_to(root).as_posix()
    except ValueError as exc:
        raise Phase3UICaptureError("Screenshot must be stored under --evidence-root.") from exc

    visual_input = {
        "sheet_id": "workspace_snapshot",
        "kind": "workspace_snapshot",
        "discipline": discipline,
        "title": window_title,
        "scale": "not_to_scale_workspace_snapshot",
        "image_path": str(screenshot),
        "image_sha256": screenshot_hash,
        "artifact": {"path": relative_screenshot, "sha256": screenshot_hash},
        "source": dict(visual_source),
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    bundle = {
        "schema_version": "nextai.phase3.ui-capture-bundle.v1",
        "status": "CAPTURED_READ_ONLY_NOT_YET_A_NATIVE_EXECUTION_TRACE",
        "host_id": manifest["host_id"],
        "application_version": manifest["application_version"],
        "process_id": process_id,
        "process_name": process_name,
        "window_id": window_id,
        "window_title": window_title,
        "native_ui_catalogue": catalogue,
        "available_tools": manifest["available_tools"],
        "visual_inputs": [visual_input],
        "privacy": {"contains_personal_data": False, "redaction_status": "not_required_synthetic_smoke_project"},
        "provenance": {"application_process_observed": True},
        "screenshot_path": str(screenshot),
        "screenshot_sha256": screenshot_hash,
        "captured_at_utc": captured_at,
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
    parser.add_argument("--session-manifest", required=True, type=Path)
    parser.add_argument("--raw-catalogue", required=True, type=Path)
    parser.add_argument("--runtime-window", required=True, type=Path)
    parser.add_argument("--screenshot", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--evidence-root", required=True, type=Path)
    parser.add_argument("--discipline", required=True,
                        choices=["architecture", "electrical", "mechanical", "plumbing", "coordination"])
    args = parser.parse_args()
    bundle = capture_linux_ui_bundle(
        session_manifest_path=args.session_manifest,
        raw_catalogue_path=args.raw_catalogue,
        runtime_window_path=args.runtime_window,
        screenshot_path=args.screenshot,
        output_dir=args.output_dir,
        evidence_root=args.evidence_root,
        discipline=args.discipline,
    )
    print(json.dumps({
        "status": bundle["status"],
        "host_id": bundle["host_id"],
        "application_version": bundle["application_version"],
        "process_id": bundle["process_id"],
        "window_title": bundle["window_title"],
        "surface_count": len(bundle["native_ui_catalogue"]["surface_items"]),
        "screenshot_sha256": bundle["screenshot_sha256"],
        "catalogue_sha256": bundle["native_ui_catalogue"]["catalogue_sha256"],
        "actions_invoked": False,
        "bundle": str(args.output_dir / "phase3-ui-capture-bundle.json"),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
