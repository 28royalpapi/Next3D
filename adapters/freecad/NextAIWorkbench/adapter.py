"""Standalone FreeCAD connector prototype using the native FreeCAD Python API."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from urllib.request import Request, urlopen
from urllib.error import URLError

HERE = Path(__file__).resolve().parent
CORE_PATHS = [
    Path(os.environ.get("NEXTAI_HOME", "")) / "adapters" / "universal-host",
    HERE / "universal-host",
    HERE.parents[1] / "universal-host",
]
for candidate in CORE_PATHS:
    if str(candidate) not in sys.path and candidate.is_dir():
        sys.path.insert(0, str(candidate))

from nextai_host_core import HostIdentity, broker_token  # noqa: E402
from host_version_support import resolve_freecad  # noqa: E402

UI_CATALOG_PATH = HERE.parents[1] / "nextcad-ai" / "NextAI" / "next_ai"
if UI_CATALOG_PATH.is_dir() and str(UI_CATALOG_PATH) not in sys.path:
    sys.path.insert(0, str(UI_CATALOG_PATH))
from native_ui_catalog import capture_freecad_ui_catalog  # noqa: E402
from tool_registry import TOOLS as FREECAD_NATIVE_TOOLS, TOOL_SCHEMA_VERSION  # noqa: E402
from phase3_live_tools import build_freecad_phase3_session_manifest  # noqa: E402

BROKER = "http://127.0.0.1:8020"


def _app_modules():
    try:
        import FreeCAD as App
        import FreeCADGui as Gui
        import Part
    except ImportError as exc:
        raise RuntimeError("This adapter must run inside FreeCAD's embedded Python.") from exc
    return App, Gui, Part


def host_identity() -> HostIdentity:
    App, _Gui, _Part = _app_modules()
    version_parts = App.Version()
    # Keep the same four-part release identity emitted by native_ui_catalog.py.\n    version = ".".join(str(part) for part in version_parts[:4])
    embedded_python = ".".join(str(part) for part in sys.version_info[:3])
    compatibility = resolve_freecad(version, embedded_python)
    if not compatibility.compatible:
        raise RuntimeError(f"Unsupported FreeCAD runtime: {compatibility.notes}")
    host_id = os.environ.get("NEXTAI_HOST_ID", "freecad").strip().lower()
    product = "NextCAD" if host_id == "nextcad" else "FreeCAD"
    return HostIdentity(
        host_id=host_id,
        product_name=product,
        application_version=version or "unknown",
        adapter_id=f"{host_id}-native-python",
        adapter_version="0.1.0",
        api_version=version or None,
        operating_system="windows" if os.name == "nt" else ("macos" if sys.platform == "darwin" else "linux"),
        capability_profile="parametric-cad",
    )


CAPABILITIES = [
    {"id": "freecad.inspect_document", "access": "observe", "status": "implemented"},
    {"id": "freecad.create_box", "access": "create", "status": "implemented"},
    {"id": "freecad.create_line", "access": "create", "status": "implemented"},
]


def write_phase3_capture_manifest(
    *,
    privacy_review: dict,
    output_path: str | Path | None = None,
) -> dict:
    """Export a Phase 3 session manifest from the active FreeCAD process.

    Run from FreeCAD's embedded Python console after activating the workbench
    whose toolbar actions are being captured. The function is read-only: it
    inventories live QAction controls and exact typed tools but executes none.
    """
    identity = host_identity()
    App, Gui, _Part = _app_modules()
    ui_catalogue = capture_freecad_ui_catalog(Gui, App)
    visual_source = {
        "source_type": "native_application_session",
        "terms_reviewed": True,
        "permission_status": "granted",
        "license": "User-authorized internal NextAI Phase 3 native application session capture",
    }
    if not isinstance(privacy_review, dict):
        raise ValueError("A privacy review is required before capturing the application workspace.")
    contains_personal = privacy_review.get("contains_personal_data")
    redaction_status = privacy_review.get("redaction_status")
    if contains_personal is not False and redaction_status != "complete":
        raise ValueError("Review the active project/window for personal data or complete redaction first.")

    manifest = build_freecad_phase3_session_manifest(
        application_version=identity.application_version,
        native_ui_catalogue=ui_catalogue,
        registry_tools=FREECAD_NATIVE_TOOLS,
        visual_source=visual_source,
        tool_registry_schema_version=TOOL_SCHEMA_VERSION,
    )
    manifest["privacy"] = dict(privacy_review)
    manifest["tool_registry_schema_version"] = TOOL_SCHEMA_VERSION
    if output_path is None:
        local = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        output = local / "NextAI" / "phase3" / "freecad" / (
            identity.application_version.replace(".", "_") + "-" +
            str(ui_catalogue.get("active_workbench") or "workbench").replace(" ", "_") +
            "-session-manifest.json"
        )
    else:
        output = Path(output_path).expanduser()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
    return {
        "status": "ready_for_read_only_desktop_capture",
        "host": "freecad",
        "application_version": identity.application_version,
        "active_workbench": manifest["active_workbench"],
        "surface_count": manifest["captured_action_count"],
        "available_native_tool_count": len(manifest["available_tools"]),
        "manifest_path": str(output.resolve()),
        "actions_invoked": False,
    }


def register_with_broker() -> dict:
    identity = host_identity()
    App, Gui, _Part = _app_modules()
    ui_catalog = capture_freecad_ui_catalog(Gui, App)
    payload = {
        "host": identity.to_dict(),
        "capabilities": CAPABILITIES,
        "native_ui_catalog": ui_catalog,
    }
    request = Request(
        BROKER + "/v1/hosts/register",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + broker_token()},
        method="POST",
    )
    try:
        with urlopen(request, timeout=2.0) as response:
            return json.loads(response.read(128_000).decode("utf-8"))
    except (OSError, URLError) as exc:
        raise RuntimeError(f"NextAI local broker is not available: {exc}") from exc


def inspect_document() -> dict:
    App, _Gui, _Part = _app_modules()
    doc = App.ActiveDocument
    if doc is None:
        return {"status": "succeeded", "document": None, "objects": []}
    objects = [
        {"name": obj.Name, "label": obj.Label, "type_id": obj.TypeId}
        for obj in doc.Objects
    ]
    return {
        "status": "succeeded",
        "document": {"name": doc.Name, "label": doc.Label, "object_count": len(objects)},
        "objects": objects,
    }


def create_box(length_mm: float, width_mm: float, height_mm: float, label: str = "NextAI Box") -> dict:
    App, _Gui, _Part = _app_modules()
    dimensions = (float(length_mm), float(width_mm), float(height_mm))
    if any(value <= 0 or value > 1_000_000 for value in dimensions):
        raise ValueError("Box dimensions must be positive and at most 1,000,000 mm.")
    doc = App.ActiveDocument or App.newDocument("NextAI_Project")
    doc.openTransaction("NextAI: create parametric box")
    try:
        obj = doc.addObject("Part::Box", "NextAIBox")
        obj.Label = label[:120]
        obj.Length, obj.Width, obj.Height = dimensions
        doc.recompute()
        if obj.Shape.isNull() or obj.Shape.Volume <= 0:
            raise RuntimeError("FreeCAD did not produce a valid box solid.")
        doc.commitTransaction()
        return {
            "status": "succeeded",
            "object_name": obj.Name,
            "object_label": obj.Label,
            "dimensions_mm": list(dimensions),
            "volume_mm3": float(obj.Shape.Volume),
        }
    except Exception:
        doc.abortTransaction()
        raise


def create_line(start_mm: list[float], end_mm: list[float], label: str = "NextAI Line") -> dict:
    App, _Gui, Part = _app_modules()
    if len(start_mm) != 3 or len(end_mm) != 3:
        raise ValueError("Line start and end must each contain three coordinates in millimetres.")
    start = App.Vector(*(float(value) for value in start_mm))
    end = App.Vector(*(float(value) for value in end_mm))
    if (end - start).Length <= 0:
        raise ValueError("A line must have non-zero length.")
    doc = App.ActiveDocument or App.newDocument("NextAI_Project")
    doc.openTransaction("NextAI: create line")
    try:
        obj = doc.addObject("Part::Feature", "NextAILine")
        obj.Label = label[:120]
        obj.Shape = Part.makeLine(start, end)
        doc.recompute()
        if obj.Shape.isNull() or obj.Shape.Edges.Count != 1:
            raise RuntimeError("FreeCAD line validation failed.")
        doc.commitTransaction()
        return {"status": "succeeded", "object_name": obj.Name, "length_mm": float(obj.Shape.Length)}
    except Exception:
        doc.abortTransaction()
        raise
