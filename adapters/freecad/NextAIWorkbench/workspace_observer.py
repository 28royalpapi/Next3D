"""Live observer for the active FreeCAD desktop document.

Watches native document/object and selection changes, then publishes bounded
structured state to the local NextAI broker. It does not execute model actions.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from adapter import host_identity, register_with_broker
from workspace_publisher import WorkspacePublisher


def _safe(callable_value, fallback=None):
    try:
        return callable_value()
    except Exception:
        return fallback


def _vec(value):
    if value is None:
        return None
    return [round(float(value.x), 4), round(float(value.y), 4), round(float(value.z), 4)]


_NATIVE_CATALOGUE_CACHE = None


def _native_tool_catalogue():
    """Expose the reviewed FreeCAD typed tool schemas to the standalone operator."""
    global _NATIVE_CATALOGUE_CACHE
    if _NATIVE_CATALOGUE_CACHE is not None:
        return _NATIVE_CATALOGUE_CACHE
    try:
        from next_ai import tool_registry
        commands = []
        for item in tool_registry.TOOLS:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                continue
            read_only = bool(item.get("read_only", False))
            commands.append({
                "id": item["name"],
                "description": str(item.get("description", ""))[:2500],
                "parameters": item.get("parameters") if isinstance(item.get("parameters"), dict) else {},
                "registration_kind": "observe" if read_only else "edit",
                # The FreeCAD dispatcher wraps an approved plan in one
                # openTransaction/commitTransaction/abortTransaction boundary.
                "undoable": not read_only,
            })
        _NATIVE_CATALOGUE_CACHE = {
            "schema_version": str(getattr(tool_registry, "TOOL_SCHEMA_VERSION", "unknown")),
            "commands": commands,
        }
    except Exception:
        # Manual observation must continue even if the optional agent package is absent.
        _NATIVE_CATALOGUE_CACHE = {"schema_version": "unavailable", "commands": []}
    return _NATIVE_CATALOGUE_CACHE


def _capture_viewport_image(view):
    """Capture only the active FreeCAD viewport, with a strict size budget."""
    if view is None or not hasattr(view, "saveImage"):
        return None
    fd, filename = tempfile.mkstemp(prefix="nextai-viewport-", suffix=".jpg")
    os.close(fd)
    try:
        for width, height in ((768, 576), (640, 480)):
            try:
                view.saveImage(filename, width, height, "Current")
                image = Path(filename).read_bytes()
            except Exception:
                return None
            # 225 KB of raw image bytes keeps the base64 payload within the
            # local broker's 900 KB snapshot contract, including model geometry.
            if len(image) < 4 or image[:2] != b"\xff\xd8" or image[-2:] != b"\xff\xd9":
                return None
            if len(image) <= 225_000:
                return {
                    "mime_type": "image/jpeg",
                    "data_base64": base64.b64encode(image).decode("ascii"),
                    "width": width,
                    "height": height,
                    "source": "FreeCAD active 3D viewport",
                    "captured_at": datetime.now(timezone.utc).isoformat(),
                }
        return None
    finally:
        try:
            os.unlink(filename)
        except OSError:
            pass


def _object_state(obj: Any) -> dict:
    item = {
        "id": str(getattr(obj, "Name", "")),
        "name": str(getattr(obj, "Name", "")),
        "label": str(getattr(obj, "Label", "")),
        "type": str(getattr(obj, "TypeId", "unknown")),
        "properties": {},
    }
    for prop in ("Length", "Width", "Height", "Radius", "Diameter", "Angle", "Thickness", "Material"):
        if prop not in getattr(obj, "PropertiesList", []):
            continue
        value = _safe(lambda: getattr(obj, prop))
        if isinstance(value, (str, bool, int, float)):
            item["properties"][prop] = value
    placement = _safe(lambda: obj.Placement)
    if placement is not None:
        item["placement"] = {
            "position_mm": _vec(_safe(lambda: placement.Base)),
            "rotation_axis": _vec(_safe(lambda: placement.Rotation.Axis)),
            "rotation_degrees": round(float(_safe(lambda: placement.Rotation.Angle, 0.0)) * 180.0 / 3.141592653589793, 4),
        }
    shape = _safe(lambda: obj.Shape)
    if shape is not None:
        box = _safe(lambda: shape.BoundBox)
        if box is not None:
            item["bounds_mm"] = {
                "min": [round(float(box.XMin), 4), round(float(box.YMin), 4), round(float(box.ZMin), 4)],
                "max": [round(float(box.XMax), 4), round(float(box.YMax), 4), round(float(box.ZMax), 4)],
                "size": [round(float(box.XLength), 4), round(float(box.YLength), 4), round(float(box.ZLength), 4)],
            }
        item["geometry"] = {
            "valid": bool(_safe(lambda: not shape.isNull() and shape.isValid(), False)),
            "solid_count": int(_safe(lambda: len(shape.Solids), 0)),
            "face_count": int(_safe(lambda: len(shape.Faces), 0)),
            "edge_count": int(_safe(lambda: len(shape.Edges), 0)),
            "volume_mm3": round(float(_safe(lambda: shape.Volume, 0.0)), 4),
        }
    parents = _safe(lambda: list(obj.InList), [])
    item["parents"] = [str(getattr(parent, "Name", "")) for parent in parents[:40]]
    return item


class FreeCADWorkspaceObserver:
    def __init__(self, App, Gui, QtCore, interval_ms: int = 900):
        self.App, self.Gui, self.QtCore = App, Gui, QtCore
        self.interval_ms = max(500, min(int(interval_ms), 5000))
        self.publisher = None
        self._host_id = ""
        self._next_registration_attempt = 0.0
        self._registration_backoff = 3.0
        self.timer = QtCore.QTimer()
        self.timer.setInterval(self.interval_ms)
        self.timer.timeout.connect(self._tick)
        self._dirty = True
        self._last_view_signature = None
        self._last_attempt = 0.0
        self._last_warning = 0.0
        self._registered = False
        self._documents_by_name = {}

    def start(self):
        identity = host_identity()
        self._host_id = identity.host_id
        self._last_view_signature = self._view_signature()
        # Start observing even when the broker is not ready. Registration and
        # publication are retried by the GUI timer, without blocking the host UI.
        if hasattr(self.App, "addDocumentObserver"):
            self.App.addDocumentObserver(self)
            self._registered = True
        if hasattr(self.Gui, "Selection") and hasattr(self.Gui.Selection, "addObserver"):
            self.Gui.Selection.addObserver(self)
        self.timer.start()
        self.publish_if_changed(force=True)
        return self

    def stop(self):
        self.timer.stop()
        try:
            if self._registered and hasattr(self.App, "removeDocumentObserver"):
                self.App.removeDocumentObserver(self)
        except Exception:
            pass
        try:
            if hasattr(self.Gui, "Selection") and hasattr(self.Gui.Selection, "removeObserver"):
                self.Gui.Selection.removeObserver(self)
        except Exception:
            pass

    def _view_signature(self):
        """Cheap viewport signature so orbit, pan, zoom and view changes are observed."""
        gui_document = _safe(lambda: self.Gui.activeDocument())
        view = _safe(lambda: gui_document.activeView()) if gui_document else None
        workbench = _safe(lambda: self.Gui.activeWorkbench())
        return (
            str(_safe(lambda: view.getCameraOrientation(), "")) if view else "",
            str(_safe(lambda: view.getCamera(), ""))[:3500] if view else "",
            str(_safe(lambda: view.getCameraType(), "")) if view and hasattr(view, "getCameraType") else "",
            str(_safe(lambda: workbench.name(), workbench)) if workbench else "",
        )

    def _tick(self):
        # The native document observer catches geometry changes. This lightweight
        # signature separately catches user navigation that does not edit geometry.
        try:
            signature = self._view_signature()
            if signature != self._last_view_signature:
                self._last_view_signature = signature
                self._dirty = True
        except Exception:
            # Never interrupt FreeCAD's GUI event loop for optional view observation.
            pass
        self.publish_if_changed()

    def _mark_dirty(self, *args):
        self._dirty = True

    slotCreatedObject = _mark_dirty
    slotDeletedObject = _mark_dirty
    slotChangedObject = _mark_dirty
    slotChangedDocument = _mark_dirty
    slotRecomputedDocument = _mark_dirty
    slotUndoDocument = _mark_dirty
    slotRedoDocument = _mark_dirty
    slotActivatedDocument = _mark_dirty
    slotRelabelDocument = _mark_dirty

    @staticmethod
    def _record_native_close_marker(host_id: str, version: str, document_id: str, native_path: str, close_event: str) -> bool:
        """Write the shared local-only close marker consumed by the .NET L3 verifier."""
        try:
            if not document_id or not native_path or not os.path.isfile(native_path):
                return False
            host = str(host_id).strip().lower()
            if host not in {"autocad", "revit", "freecad", "bimcraft"}:
                return False
            raw_version = str(version or "").strip()
            if host == "freecad" and raw_version.startswith("26.3"):
                raw_version = "26.3"
            elif host == "bimcraft" and raw_version.startswith("0.12"):
                raw_version = "0.12"
            local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
            root = Path(local) / "NextAI" / "operator-traces" / "lifecycle" / "closed"
            project_hash = hashlib.sha256((host + "|" + document_id).encode("utf-8")).hexdigest()
            path_hash = hashlib.sha256(os.path.abspath(native_path).upper().encode("utf-8")).hexdigest()
            marker = {
                "schema_version": "nextai-native-document-close-marker.v1",
                "host_id": host,
                "application_version": raw_version,
                "project_id_hash": project_hash,
                "native_file_path_sha256": path_hash,
                "close_confirmed": True,
                "close_event": close_event,
                "source_type": "native_host_close_event",
                "synthetic": False,
                "closed_at_utc": datetime.now(timezone.utc).isoformat(),
            }
            target = root / host / (project_hash + ".json")
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_suffix(".tmp")
            temporary.write_text(json.dumps(marker, sort_keys=True), encoding="utf-8")
            os.replace(str(temporary), str(target))
            return True
        except Exception:
            return False

    def slotDeletedDocument(self, document):
        """FreeCAD's native document observer callback; not a broker disconnect."""
        try:
            name = str(getattr(document, "Name", document) or "")
            previous = self._documents_by_name.pop(name, None)
            if previous:
                version_parts = self.App.Version()
                version = ".".join(str(part) for part in version_parts[:3])
                self._record_native_close_marker(
                    self._host_id,
                    version,
                    previous.get("id", ""),
                    previous.get("path", ""),
                    "FreeCAD.slotDeletedDocument",
                )
        except Exception:
            # Optional training evidence must never interrupt document close.
            pass
        self._dirty = True

    addSelection = _mark_dirty
    removeSelection = _mark_dirty
    setSelection = _mark_dirty
    clearSelection = _mark_dirty

    def snapshot(self) -> dict:
        doc = self.App.ActiveDocument
        if doc is None:
            document = {"id": "no-open-document", "name": "No document open", "dirty": False}
            objects = []
            object_count = 0
        else:
            uid = str(_safe(lambda: doc.Uid, "") or doc.Name)
            document = {
                "id": uid,
                "name": str(doc.Label or doc.Name),
                "path": str(_safe(lambda: doc.FileName, "") or ""),
                "dirty": bool(_safe(lambda: doc.Modified, False)),
            }
            self._documents_by_name[str(doc.Name)] = dict(document)
            native_objects = list(doc.Objects)
            object_count = len(native_objects)
            objects = [_object_state(obj) for obj in native_objects[:2000]]

        selected = []
        selection = _safe(lambda: self.Gui.Selection.getSelectionEx(), [])
        for entry in selection or []:
            selected.append({
                "id": str(_safe(lambda: entry.Object.Name, "")),
                "label": str(_safe(lambda: entry.Object.Label, "")),
                "subelements": [str(value) for value in (_safe(lambda: entry.SubElementNames, []) or [])[:80]],
            })
        gui_document = _safe(lambda: self.Gui.activeDocument())
        view = _safe(lambda: gui_document.activeView()) if gui_document else None
        workbench = _safe(lambda: self.Gui.activeWorkbench())
        orientation = _safe(lambda: view.getCameraOrientation()) if view else None
        camera = _safe(lambda: view.getCamera()) if view else None
        camera_type = _safe(lambda: view.getCameraType()) if view and hasattr(view, "getCameraType") else None
        version_parts = self.App.Version()
        version = ".".join(str(part) for part in version_parts[:3])
        unit_schema = _safe(
            lambda: self.App.ParamGet("User parameter:BaseApp/Preferences/Units").GetInt("UserSchema"),
            None,
        )
        return {
            "application_name": "FreeCAD",
            "application_version": version,
            "document": document,
            "units": {"native_unit_schema": unit_schema, "coordinate_length": "FreeCAD document units"},
            "coordinate_system": {"name": "document global coordinates", "origin_mm": [0, 0, 0]},
            "active_view": {
                "workbench": str(_safe(lambda: workbench.name(), workbench)),
                "camera_type": str(camera_type or ""),
                "orientation": str(orientation or ""),
                "camera_state": str(camera or "")[:3500],
            },
            "selection": selected,
            "active_command": "",
            "objects": objects,
            "object_count": object_count,
            "native_catalogue": _native_tool_catalogue(),
            "viewport_image": _capture_viewport_image(view),
            "workspace_summary": {"source": "FreeCAD native document observer + reviewed NextAI tool registry + viewport capture", "observed_at": time.time()},
        }

    def publish_if_changed(self, force: bool = False):
        # The observer remains active even if the local broker starts after FreeCAD.
        # Registration retries are bounded and run on FreeCAD's GUI timer thread.
        if not self._dirty and not force:
            return
        now = time.monotonic()
        if now - self._last_attempt < 0.5:
            return
        self._last_attempt = now
        try:
            if self.publisher is None:
                if now < self._next_registration_attempt:
                    return
                try:
                    register_with_broker()
                    self.publisher = WorkspacePublisher(self._host_id)
                    self._registration_backoff = 3.0
                    self._next_registration_attempt = 0.0
                except Exception:
                    self._next_registration_attempt = now + self._registration_backoff
                    self._registration_backoff = min(self._registration_backoff * 2.0, 30.0)
                    raise

            current_snapshot = self.snapshot()
            receipt = self.publisher.publish(current_snapshot)
            self._dirty = False
            if receipt.get("status") == "changed":
                self.App.Console.PrintMessage(
                    "NextAI live workspace observed: sequence %s; %s\\n"
                    % (receipt.get("sequence"), ", ".join(
                        item.get("kind", "change") for item in receipt.get("changes", [])
                    ))
                )
        except Exception as exc:
            self._dirty = True
            # A broker restart clears its in-memory host session. Re-register
            # and republish on a later bounded retry instead of becoming stuck.
            if self.publisher is not None:
                self.publisher = None
                self._next_registration_attempt = now + self._registration_backoff
                self._registration_backoff = min(self._registration_backoff * 2.0, 30.0)
            if now - self._last_warning > 30:
                self.App.Console.PrintWarning(
                    "NextAI live observation is waiting for the local broker: %s\\n" % exc
                )
                self._last_warning = now
