"""Shared live-workspace observation and change journal for native CAD/BIM hosts.

The journal stores bounded, privacy-conscious snapshots in the local broker process.
It is an observation stream, not a durable project-history or undo database.
"""
from __future__ import annotations

from collections import deque
from copy import deepcopy
import hashlib
import json
import math
import threading
import time
from typing import Any, Mapping

SUPPORTED_HOSTS = {"autocad", "revit", "freecad", "nextcad", "bimcraft", "nextbim", "civil3d"}
MAX_OBJECTS = 2000
MAX_EVENTS = 512
MAX_EVENT_OBJECTS = 100
MAX_SNAPSHOT_BYTES = 900_000


class LiveWorkspaceError(ValueError):
    """A host snapshot is malformed or exceeds the observation contract."""


def _clean(value: Any, *, depth: int = 0) -> Any:
    if depth > 8:
        raise LiveWorkspaceError("Workspace snapshot nesting exceeds eight levels.")
    if value is None or isinstance(value, (bool, int, str)):
        if isinstance(value, str):
            return value[:4096]
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise LiveWorkspaceError("Workspace snapshot contains a non-finite number.")
        return round(value, 8)
    if isinstance(value, Mapping):
        if len(value) > 100:
            raise LiveWorkspaceError("A workspace object contains too many properties.")
        return {
            str(key)[:120]: _clean(item, depth=depth + 1)
            for key, item in list(value.items())[:100]
        }
    if isinstance(value, (list, tuple, set)):
        if len(value) > 500:
            raise LiveWorkspaceError("A workspace list exceeds 500 entries.")
        return [_clean(item, depth=depth + 1) for item in list(value)[:500]]
    raise LiveWorkspaceError("Workspace snapshot contains a non-JSON value: " + type(value).__name__)


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _object_identity(item: Mapping[str, Any]) -> str:
    for key in ("id", "uid", "unique_id", "handle", "name"):
        value = item.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    raise LiveWorkspaceError("Every observed native object needs a stable id, uid, handle or name.")


def _object_brief(item: Mapping[str, Any]) -> dict[str, str]:
    return {
        "id": str(item.get("id", "")),
        "label": str(item.get("label") or item.get("name") or item.get("id") or "")[:160],
        "type": str(item.get("type") or item.get("type_id") or item.get("category") or "unknown")[:120],
    }


class LiveWorkspaceJournal:
    """Thread-safe per-host snapshot store with bounded, sequence-numbered diffs."""

    def __init__(self, max_events: int = MAX_EVENTS, max_objects: int = MAX_OBJECTS) -> None:
        if max_events < 8 or max_objects < 1:
            raise ValueError("Journal bounds are too small.")
        self.max_events = int(max_events)
        self.max_objects = min(int(max_objects), MAX_OBJECTS)
        self._lock = threading.RLock()
        self._snapshots: dict[str, dict[str, Any]] = {}
        self._events: dict[str, deque[dict[str, Any]]] = {}
        self._sequences: dict[str, int] = {}
        self._last_observed: dict[str, float] = {}

    def _normalise(self, host_id: str, snapshot: Mapping[str, Any]) -> dict[str, Any]:
        host = str(host_id).strip().lower()
        if host not in SUPPORTED_HOSTS:
            raise LiveWorkspaceError("Unsupported observation host: " + host)
        if not isinstance(snapshot, Mapping):
            raise LiveWorkspaceError("Workspace snapshot must be an object.")
        version = str(snapshot.get("application_version") or "").strip()
        if not version:
            raise LiveWorkspaceError("Workspace snapshot must identify the exact application version.")
        document = snapshot.get("document")
        if not isinstance(document, Mapping):
            raise LiveWorkspaceError("Workspace snapshot must include a document object.")
        document_id = str(document.get("id") or document.get("document_id") or "").strip()
        document_name = str(document.get("name") or document.get("title") or "").strip()
        if not document_id or not document_name:
            raise LiveWorkspaceError("Workspace snapshot must identify its active document.")
        raw_objects = snapshot.get("objects", [])
        if not isinstance(raw_objects, list):
            raise LiveWorkspaceError("Workspace objects must be a list.")
        truncated = len(raw_objects) > self.max_objects
        objects: list[dict[str, Any]] = []
        seen: set[str] = set()
        for raw in raw_objects[: self.max_objects]:
            if not isinstance(raw, Mapping):
                raise LiveWorkspaceError("Each observed object must be an object.")
            cleaned = _clean(raw)
            identity = _object_identity(cleaned)
            if identity in seen:
                raise LiveWorkspaceError("Duplicate native object identity: " + identity)
            seen.add(identity)
            cleaned["id"] = identity
            objects.append(cleaned)
        objects.sort(key=lambda item: item["id"])
        normalised = {
            "host_id": host,
            "application_name": str(snapshot.get("application_name") or host)[:120],
            "application_version": version[:120],
            "document": _clean({
                "id": document_id,
                "name": document_name,
                "path": str(document.get("path") or "")[:1024],
                "dirty": document.get("dirty"),
            }),
            "units": _clean(snapshot.get("units") or {}),
            "coordinate_system": _clean(snapshot.get("coordinate_system") or {}),
            "active_view": _clean(snapshot.get("active_view") or {}),
            "selection": _clean(snapshot.get("selection") or []),
            "active_command": str(snapshot.get("active_command") or "")[:160],
            "objects": objects,
            "native_catalogue": _clean(snapshot.get("native_catalogue") or {}),
            "object_count_reported": int(snapshot.get("object_count", len(raw_objects))),
            "objects_truncated": truncated or bool(snapshot.get("objects_truncated")),
            "workspace_summary": _clean(snapshot.get("workspace_summary") or {}),
        }
        raw_viewport = snapshot.get("viewport_image")
        if isinstance(raw_viewport, Mapping):
            mime_type = str(raw_viewport.get("mime_type") or "")
            data_base64 = raw_viewport.get("data_base64")
            width = raw_viewport.get("width")
            height = raw_viewport.get("height")
            signature_ok = (
                (mime_type == "image/jpeg" and isinstance(data_base64, str) and data_base64.startswith("/9j/"))
                or (mime_type == "image/png" and isinstance(data_base64, str) and data_base64.startswith("iVBORw0KGgo"))
            )
            if (signature_ok and 64 <= len(data_base64) <= 300_000
                    and isinstance(width, int) and 160 <= width <= 1600
                    and isinstance(height, int) and 120 <= height <= 1200):
                normalised["viewport_image"] = {
                    "mime_type": mime_type,
                    "data_base64": data_base64,
                    "width": width,
                    "height": height,
                    "source": str(raw_viewport.get("source") or "native viewport")[:100],
                    "captured_at": str(raw_viewport.get("captured_at") or "")[:64],
                }
        model_revision_payload = {
            "document": normalised["document"],
            "units": normalised["units"],
            "coordinate_system": normalised["coordinate_system"],
            "objects": normalised["objects"],
            "native_catalogue": normalised["native_catalogue"],
        }
        normalised["model_revision_hash"] = _digest(model_revision_payload)
        size = len(_canonical(normalised).encode("utf-8"))
        if size > MAX_SNAPSHOT_BYTES and "viewport_image" in normalised:
            # A screenshot is optional evidence. Preserve the native geometry and
            # identities even when a large drawing leaves insufficient room for pixels.
            normalised.pop("viewport_image", None)
            size = len(_canonical(normalised).encode("utf-8"))
        if size > MAX_SNAPSHOT_BYTES:
            raise LiveWorkspaceError(
                f"Workspace snapshot is {size} bytes; maximum is {MAX_SNAPSHOT_BYTES}."
            )
        return normalised

    def publish(self, host_id: str, snapshot: Mapping[str, Any]) -> dict[str, Any]:
        """Record a snapshot and emit an event only when the meaningful state changes."""
        normalised = self._normalise(host_id, snapshot)
        host = normalised["host_id"]
        object_map = {item["id"]: item for item in normalised["objects"]}
        snapshot_hash = _digest(normalised)
        now = time.time()
        with self._lock:
            previous = self._snapshots.get(host)
            previous_hash = _digest(previous) if previous is not None else None
            self._last_observed[host] = now
            if previous_hash == snapshot_hash:
                return {
                    "status": "unchanged",
                    "host_id": host,
                    "sequence": self._sequences.get(host, 0),
                    "revision_hash": snapshot_hash,
                    "changes": [],
                }

            old_objects = {item["id"]: item for item in previous["objects"]} if previous else {}
            added_ids = sorted(set(object_map) - set(old_objects))
            deleted_ids = sorted(set(old_objects) - set(object_map))
            modified_ids = sorted(
                key for key in set(old_objects).intersection(object_map)
                if _digest(old_objects[key]) != _digest(object_map[key])
            )
            changes: list[dict[str, Any]] = []
            old_doc = previous.get("document") if previous else None
            if previous is None:
                changes.append({"kind": "workspace_opened", "document": normalised["document"]["name"]})
            elif old_doc.get("id") != normalised["document"]["id"]:
                changes.append({
                    "kind": "document_switched",
                    "from": old_doc.get("name", ""),
                    "to": normalised["document"]["name"],
                })
            if added_ids:
                changes.append({
                    "kind": "objects_added", "count": len(added_ids),
                    "objects": [_object_brief(object_map[key]) for key in added_ids[:MAX_EVENT_OBJECTS]],
                })
            if modified_ids:
                changes.append({
                    "kind": "objects_modified", "count": len(modified_ids),
                    "objects": [_object_brief(object_map[key]) for key in modified_ids[:MAX_EVENT_OBJECTS]],
                })
            if deleted_ids:
                changes.append({
                    "kind": "objects_deleted", "count": len(deleted_ids),
                    "objects": [_object_brief(old_objects[key]) for key in deleted_ids[:MAX_EVENT_OBJECTS]],
                })
            if previous is not None:
                for key, kind in (
                    ("selection", "selection_changed"),
                    ("active_view", "view_changed"),
                    ("active_command", "command_changed"),
                    ("units", "units_changed"),
                    ("coordinate_system", "coordinate_system_changed"),
                ):
                    if previous.get(key) != normalised.get(key):
                        changes.append({"kind": kind, "current": normalised.get(key)})
            if not changes:
                changes.append({"kind": "workspace_state_changed"})
            sequence = self._sequences.get(host, 0) + 1
            self._sequences[host] = sequence
            event = {
                "sequence": sequence,
                "observed_at": now,
                "host_id": host,
                "application_version": normalised["application_version"],
                "document_id": normalised["document"]["id"],
                "revision_hash": snapshot_hash,
                "object_count": normalised["object_count_reported"],
                "changes": changes,
            }
            if host not in self._events:
                self._events[host] = deque(maxlen=self.max_events)
            self._events[host].append(event)
            self._snapshots[host] = normalised
            return {
                "status": "changed",
                "host_id": host,
                "sequence": sequence,
                "revision_hash": snapshot_hash,
                "changes": deepcopy(changes),
            }

    def current(self, host_id: str) -> dict[str, Any] | None:
        host = str(host_id).strip().lower()
        with self._lock:
            snapshot = self._snapshots.get(host)
            if snapshot is None:
                return None
            return {
                "snapshot": deepcopy(snapshot),
                "sequence": self._sequences.get(host, 0),
                "last_observed_at": self._last_observed.get(host),
            }

    def events_since(self, host_id: str, after_sequence: int = 0, limit: int = 100) -> dict[str, Any]:
        host = str(host_id).strip().lower()
        if isinstance(after_sequence, bool) or int(after_sequence) < 0:
            raise LiveWorkspaceError("after_sequence must be a non-negative integer.")
        limit = max(1, min(int(limit), 200))
        with self._lock:
            events = list(self._events.get(host, ()))
            current_sequence = self._sequences.get(host, 0)
            oldest = events[0]["sequence"] if events else current_sequence + 1
            gap = bool(events and int(after_sequence) < oldest - 1)
            selected = [item for item in events if item["sequence"] > int(after_sequence)][:limit]
            return {
                "host_id": host,
                "current_sequence": current_sequence,
                "oldest_available_sequence": oldest,
                "history_gap": gap,
                "events": deepcopy(selected),
            }

    def operator_context(self, host_id: str, *, max_objects: int = 120) -> dict[str, Any] | None:
        current = self.current(host_id)
        if current is None:
            return None
        snapshot = current["snapshot"]
        events = self.events_since(host_id, max(0, current["sequence"] - 12), limit=12)
        return {
            "host_id": snapshot["host_id"],
            "application": snapshot["application_name"],
            "application_version": snapshot["application_version"],
            "document": snapshot["document"],
            "units": snapshot["units"],
            "coordinate_system": snapshot["coordinate_system"],
            "active_view": snapshot["active_view"],
            "selection": snapshot["selection"],
            "active_command": snapshot["active_command"],
            "object_count": snapshot["object_count_reported"],
            "objects_truncated": snapshot["objects_truncated"],
            "objects": snapshot["objects"][:max(1, min(int(max_objects), 500))],
            "native_catalogue": snapshot["native_catalogue"],
            "viewport_image": snapshot.get("viewport_image"),
            "recent_changes": events["events"],
            "sequence": current["sequence"],
            "last_observed_at": current["last_observed_at"],
            "revision_hash": events["events"][-1]["revision_hash"] if events["events"] else None,
            "model_revision_hash": snapshot["model_revision_hash"],
            "observation_is_live": True,
            "history_gap": events["history_gap"],
        }
