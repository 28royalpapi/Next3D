"""Evidence-first recorder for successful native CAD/BIM operator sessions.

A queued handoff, proposed design, dry-run, or model response is not an executed
native operation. This recorder only writes a training trace after the host adapter
supplies real action results and a verified save-close-reopen receipt.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import uuid
from typing import Any, Mapping

TRACE_SCHEMA = "nextai.native-operator-trace.v1"
SUPPORTED_HOSTS = ("autocad", "revit", "freecad", "bimcraft")
SPLITS = ("train", "validation", "test")
MEP_SERVICES = ("electrical", "mechanical", "plumbing")
MECHANICAL_PART_HOSTS = ("autocad", "freecad")
MECHANICAL_PART_DOMAINS = ("mechanical_design", "mechanical_parts")
VALID_DOMAINS = (
    "architecture", "mechanical_design", "mechanical_parts",
    "electrical_design", "plumbing_design",
    "mep", "mep_coordination", "architecture_mep", "workflow",
)


class NativeTraceCaptureError(ValueError):
    """Raised when a host session cannot be safely recorded as native training evidence."""


def _json_bytes(value: Any) -> bytes:
    try:
        return json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise NativeTraceCaptureError(f"Evidence must be finite, JSON-serializable data: {exc}") from exc


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise NativeTraceCaptureError(message)


def _copy_artifact(source: Path, destination: Path, root: Path) -> dict[str, str]:
    source = source.expanduser().resolve()
    _require(source.is_file(), f"Required native evidence file does not exist: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    relative = destination.resolve().relative_to(root.resolve()).as_posix()
    return {"path": relative, "sha256": _sha256_file(destination)}


def _state_hash(state: Mapping[str, Any]) -> str:
    return _sha256_bytes(_json_bytes(dict(state)))


def native_ui_catalogue_sha256(catalogue: Mapping[str, Any]) -> str:
    """Hash the normalized, read-only live UI catalogue without its hash field."""
    payload = dict(catalogue)
    payload.pop("catalogue_sha256", None)
    return _sha256_bytes(_json_bytes(payload))


@dataclass(frozen=True)
class NativeHostIdentity:
    host_id: str
    application_version: str
    tool_schema_version: str
    session_id: str
    process_id: int
    adapter_id: str
    adapter_version: str
    operating_system: str = "windows"


class NativeTraceRecorder:
    """Capture one model-driven native operation session as one evidence record."""

    def __init__(
        self,
        collection_root: str | Path,
        *,
        identity: NativeHostIdentity,
        split: str,
        allocation_bucket: str,
        project_lineage_id: str,
        task: Mapping[str, Any],
        model_contract: str,
        model_input: Mapping[str, Any],
        model_target: Mapping[str, Any],
        initial_workspace_state: Mapping[str, Any],
        available_tools: list[Mapping[str, Any]],
        project_source: Mapping[str, Any],
        privacy: Mapping[str, Any],
        visual_inputs: list[Mapping[str, Any]],
        record_id: str | None = None,
        native_ui_catalogue: Mapping[str, Any] | None = None,
        require_ui_surface_mapping: bool = False,
    ) -> None:
        self.root = Path(collection_root).expanduser().resolve()
        self.identity = identity
        self.record_id = record_id or uuid.uuid4().hex
        _require(len(self.record_id) >= 12 and all(ch.isalnum() or ch in "-_" for ch in self.record_id),
                 "record_id must be a stable, non-empty identifier.")
        _require(identity.host_id in SUPPORTED_HOSTS, "Unsupported native host.")
        _require(identity.application_version.strip(), "The running application version is required.")
        _require(identity.tool_schema_version.strip(), "The native tool schema version is required.")
        _require(identity.session_id.strip(), "The live application session ID is required.")
        _require(isinstance(identity.process_id, int) and identity.process_id > 0,
                 "The running native application process ID is required.")
        _require(identity.adapter_id.strip() and identity.adapter_version.strip(),
                 "The native adapter identity and version are required.")
        _require(split in SPLITS, "split must be train, validation or test.")
        _require(all(isinstance(value, str) and value for value in (allocation_bucket, project_lineage_id)),
                 "allocation_bucket and project_lineage_id are required.")
        if allocation_bucket == "cross_host_mep":
            _require(task.get("service_discipline") in MEP_SERVICES,
                     "Cross-host MEP capture must identify electrical, mechanical or plumbing separately.")
            _require(task.get("domain") in ("mep", "mep_coordination", "architecture_mep"),
                     "Cross-host MEP traces must be tagged as MEP work.")
        else:
            _require(allocation_bucket == identity.host_id,
                     "Host-specific trace allocation must match the running native application.")
        _require(task.get("domain") in VALID_DOMAINS, "task.domain is missing or unsupported.")
        if task.get("domain") in MECHANICAL_PART_DOMAINS:
            _require(
                identity.host_id in MECHANICAL_PART_HOSTS,
                "Mechanical machining-part traces are supported only in AutoCAD and FreeCAD; "
                "Revit and BIMCraft are building-services/MEP hosts for this product, not machining-part hosts.",
            )
            _require(
                allocation_bucket == identity.host_id,
                "A mechanical machining-part trace must be allocated to its own AutoCAD or FreeCAD host session.",
            )
        _require(str(task.get("prompt") or "").strip(), "The actual user task prompt is required.")
        _require(isinstance(task.get("confirmed_specification"), Mapping),
                 "The user's confirmed design specification is required.")
        _require(isinstance(task.get("acceptance_requirements"), list) and task["acceptance_requirements"],
                 "Explicit native acceptance requirements are required.")
        _require(model_contract in ("nextai_designer_control.v1", "nextai_action_plan.v2"),
                 "Unsupported deployed model I/O contract.")
        _require(isinstance(model_input, Mapping) and model_input,
                 "The actual model input payload is required.")
        _require(isinstance(model_target, Mapping) and model_target,
                 "The actual model response payload is required.")
        _require(isinstance(initial_workspace_state, Mapping),
                 "The pre-operation native workspace state is required.")
        _require(isinstance(available_tools, list) and available_tools,
                 "The live native tool catalogue is required.")
        _require(isinstance(project_source, Mapping) and project_source,
                 "Project source, license and permission evidence are required.")
        _require(project_source.get("terms_reviewed") is True,
                 "Source terms must be reviewed before operator data capture.")
        _require(project_source.get("permission_status") in ("granted", "not_required"),
                 "Project source permission has not been cleared.")
        _require(str(project_source.get("license") or "").strip(),
                 "The project source license must be recorded.")
        if project_source.get("source_type") == "user_owned":
            _require(project_source.get("user_consent") is True,
                     "User-owned project data requires explicit training consent.")
        else:
            _require(project_source.get("source_type") == "native_application_session",
                     "Unsupported project source type.")
        _require(isinstance(privacy, Mapping), "A privacy assessment is required.")
        _require(privacy.get("contains_personal_data") is False or
                 privacy.get("redaction_status") == "complete",
                 "Personal data must be absent or fully redacted.")
        self.allocation_bucket = allocation_bucket
        self.project_lineage_id = project_lineage_id
        self.task = dict(task)
        self.model_contract = model_contract
        self.model_input = dict(model_input)
        self.model_target = dict(model_target)
        self.project_source = dict(project_source)
        self.privacy = dict(privacy)
        self.visual_inputs = [dict(item) for item in visual_inputs]
        _require(self.visual_inputs, "A real raster drawing or native workspace image is required.")
        self.initial_state = dict(initial_workspace_state)
        self.current_state = dict(initial_workspace_state)
        self.initial_state_hash = _state_hash(self.initial_state)
        self.available_tools = [dict(item) for item in available_tools]
        self.tool_index: dict[tuple[str, str], dict[str, Any]] = {}
        for tool in self.available_tools:
            host = str(tool.get("host") or "")
            tool_id = str(tool.get("tool_id") or "")
            version = str(tool.get("schema_version") or "")
            _require(host == identity.host_id and tool_id and version,
                     "Each discovered tool must belong to this live host and have a versioned ID.")
            _require(isinstance(tool.get("schema"), Mapping) and tool["schema"],
                     f"Discovered tool {tool_id!r} is missing its runtime argument schema.")
            key = (tool_id, version)
            _require(key not in self.tool_index, f"Duplicate live tool definition: {key}.")
            self.tool_index[key] = tool

        self.require_ui_surface_mapping = bool(require_ui_surface_mapping)
        self.native_ui_catalogue: dict[str, Any] | None = None
        self.native_ui_surfaces: dict[str, dict[str, Any]] = {}
        if native_ui_catalogue is None:
            _require(
                not self.require_ui_surface_mapping,
                "Phase 3 toolbar-action training requires a captured native UI catalogue.",
            )
        else:
            _require(isinstance(native_ui_catalogue, Mapping),
                     "native_ui_catalogue must be the normalized live UI catalogue object.")
            catalogue = dict(native_ui_catalogue)
            _require(catalogue.get("schema_version") == "nextai.native-ui-action-surface.v1",
                     "The toolbar-action catalogue schema version is unsupported.")
            _require(catalogue.get("host_id") == identity.host_id,
                     "The live UI catalogue host does not match the running native application.")
            _require(catalogue.get("application_version") == identity.application_version,
                     "The live UI catalogue application version does not match the running host.")
            _require(str(catalogue.get("captured_at_utc") or "").strip(),
                     "The live UI catalogue capture timestamp is required.")
            _require(catalogue.get("read_only") is True and catalogue.get("actions_invoked") is False,
                     "The live UI catalogue must be captured read-only without invoking toolbar actions.")
            discovery = catalogue.get("discovery_source")
            _require(isinstance(discovery, Mapping) and discovery.get("live_runtime") is True,
                     "The catalogue must prove discovery from the live running host, not a static documentation map.")
            _require(isinstance(catalogue.get("surface_items"), list) and catalogue["surface_items"],
                     "The live UI catalogue must contain observed ribbon/toolbar/menu/MCP surface items.")
            actual_catalogue_hash = native_ui_catalogue_sha256(catalogue)
            _require(catalogue.get("catalogue_sha256") == actual_catalogue_hash,
                     "The live UI catalogue SHA-256 does not match its captured contents.")
            for surface in catalogue["surface_items"]:
                _require(isinstance(surface, Mapping), "Every live UI surface item must be an object.")
                surface = dict(surface)
                surface_id = str(surface.get("surface_id") or "").strip()
                tool_id = str(surface.get("native_tool_id") or "").strip()
                tool_schema_version = str(surface.get("tool_schema_version") or "").strip()
                _require(surface_id and surface_id not in self.native_ui_surfaces,
                         "Live UI surface IDs must be present and unique.")
                _require(tool_id and tool_schema_version,
                         f"Live UI surface {surface_id!r} must be explicitly bound to a native tool and schema version.")
                _require(str(surface.get("label") or "").strip(),
                         f"Live UI surface {surface_id!r} must preserve its observed toolbar/menu/MCP label.")
                _require(surface.get("visible") is True and surface.get("enabled") is True,
                         f"Live UI surface {surface_id!r} is hidden or disabled and cannot be recorded as an executed tool.")
                key = (tool_id, tool_schema_version)
                _require(key in self.tool_index,
                         f"Live UI surface {surface_id!r} refers to an undiscovered native tool {key}.")
                expected_schema_hash = _sha256_bytes(_json_bytes(self.tool_index[key]["schema"]))
                _require(surface.get("input_schema_sha256") == expected_schema_hash,
                         f"Live UI surface {surface_id!r} schema hash does not match the active tool schema.")
                self.native_ui_surfaces[surface_id] = surface
            _require(self.native_ui_surfaces,
                     "The live UI catalogue has no usable surface-to-native-tool bindings.")
            self.native_ui_catalogue = catalogue

        self.directory = self.root / "records" / split / self.record_id
        _require(not self.directory.exists(), f"Trace record already exists: {self.record_id}")
        self.directory.mkdir(parents=True, exist_ok=False)
        self.actions: list[dict[str, Any]] = []
        self.visual_records: list[dict[str, Any]] = []
        self.started_at = datetime.now(timezone.utc).isoformat()
        self.finished = False
        self._copy_visuals()

    def _copy_visuals(self) -> None:
        seen_sheet_ids: set[str] = set()
        seen_hashes: set[str] = set()
        for index, item in enumerate(self.visual_inputs):
            sheet_id = str(item.get("sheet_id") or "").strip()
            _require(sheet_id and sheet_id not in seen_sheet_ids,
                     "Visual sheets need unique, explicit sheet IDs.")
            seen_sheet_ids.add(sheet_id)
            image_path = Path(str(item.get("image_path") or "")).expanduser()
            _require(image_path.is_file(), f"Visual sheet {sheet_id!r} must be a local image file, not only a URL.")
            digest = _sha256_file(image_path)
            _require(digest not in seen_hashes, "Different sheets must not reuse identical image bytes.")
            seen_hashes.add(digest)
            source = item.get("source")
            _require(isinstance(source, Mapping), f"Visual sheet {sheet_id!r} needs source licensing evidence.")
            _require(source.get("terms_reviewed") is True and source.get("permission_status") == "granted",
                     f"Visual sheet {sheet_id!r} source terms/permission are not cleared.")
            _require(str(source.get("license") or "").strip(),
                     f"Visual sheet {sheet_id!r} license is missing.")
            source_type = source.get("source_type")
            _require(source_type in ("native_application_session", "user_owned", "public_open_license"),
                     f"Visual sheet {sheet_id!r} source type is unsupported.")
            if source_type == "user_owned":
                _require(source.get("user_consent") is True,
                         f"Visual sheet {sheet_id!r} needs explicit user consent.")
            if source_type == "public_open_license":
                _require(str(source.get("source_uri") or "").startswith(("https://", "http://")),
                         f"Visual sheet {sheet_id!r} needs its public source URI.")
            extension = image_path.suffix.lower()
            _require(extension in (".png", ".jpg", ".jpeg", ".webp"),
                     f"Visual sheet {sheet_id!r} is not PNG, JPEG or WebP.")
            artifact = _copy_artifact(
                image_path,
                self.directory / "visuals" / f"{index:02d}-{sheet_id}{extension}",
                self.root,
            )
            record = {key: item.get(key) for key in
                      ("sheet_id", "kind", "discipline", "level_id", "title", "scale")}
            record["artifact"] = artifact
            record["source"] = dict(source)
            self.visual_records.append(record)

    def record_action(
        self,
        *,
        tool_id: str,
        tool_schema_version: str,
        arguments: Mapping[str, Any],
        native_result: Mapping[str, Any],
        transaction_id: str,
        before_state: Mapping[str, Any],
        after_state: Mapping[str, Any],
        status: str = "succeeded",
        ui_surface_ref: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        _require(not self.finished, "The trace is already finalised.")
        _require(status == "succeeded", "Only a successful native operation can be recorded as positive operator data.")
        key = (str(tool_id), str(tool_schema_version))
        _require(key in self.tool_index, f"Native tool {key} was not discovered in this live application session.")
        _require(isinstance(arguments, Mapping), "Native tool arguments must be a typed object.")
        _require(isinstance(native_result, Mapping) and native_result,
                 "A real native execution result is required; a plan or dry-run is not sufficient.")
        _require(str(transaction_id or "").strip(),
                 "Native transaction/execution ID is required.")
        _require(isinstance(before_state, Mapping) and isinstance(after_state, Mapping),
                 "Native before/after workspace snapshots are required.")
        before_hash = _state_hash(before_state)
        after_hash = _state_hash(after_state)
        expected_before = self.initial_state_hash if not self.actions else self.actions[-1]["after_state_sha256"]
        _require(before_hash == expected_before,
                 "Native state chain is discontinuous; this action did not start from the recorded previous result.")
        surface_ref = None
        if self.require_ui_surface_mapping:
            _require(isinstance(ui_surface_ref, Mapping),
                     "Phase 3 positive operator actions require an observed live toolbar/ribbon/MCP surface reference.")
        if ui_surface_ref is not None:
            _require(isinstance(ui_surface_ref, Mapping), "ui_surface_ref must be an object.")
            surface_id = str(ui_surface_ref.get("surface_id") or "").strip()
            _require(surface_id in self.native_ui_surfaces,
                     f"UI surface {surface_id!r} was not captured from this live host session.")
            surface = self.native_ui_surfaces[surface_id]
            _require(surface.get("native_tool_id") == key[0] and
                     surface.get("tool_schema_version") == key[1],
                     "The selected visible UI surface is not bound to the exact native tool/schema that executed.")
            surface_ref = {
                "surface_id": surface_id,
                "surface_type": surface.get("surface_type"),
                "label": surface.get("label"),
                "panel_path": surface.get("panel_path"),
                "native_command_identifier": surface.get("native_command_identifier"),
                "native_tool_id": surface.get("native_tool_id"),
                "tool_schema_version": surface.get("tool_schema_version"),
                "input_schema_sha256": surface.get("input_schema_sha256"),
                "catalogue_sha256": self.native_ui_catalogue["catalogue_sha256"],
            }
        action = {
            "sequence": len(self.actions),
            "host": self.identity.host_id,
            "tool_id": key[0],
            "tool_schema_version": key[1],
            "arguments": dict(arguments),
            "status": "succeeded",
            "transaction_id": str(transaction_id),
            "native_result": dict(native_result),
            "before_state_sha256": before_hash,
            "after_state_sha256": after_hash,
            **({"ui_surface_ref": surface_ref} if surface_ref is not None else {}),
        }
        _json_bytes(action)
        self.actions.append(action)
        self.current_state = dict(after_state)
        return action

    def finalize(
        self,
        *,
        saved_native_project: str | Path,
        round_trip_evidence: Mapping[str, Any],
        validation_checks: list[Mapping[str, Any]],
    ) -> Path:
        """Write the trace only after save/close/reopen and independent verification."""
        _require(not self.finished, "The trace is already finalised.")
        _require(self.actions, "A proposal without successful native host actions cannot be a training trace.")
        _require(isinstance(round_trip_evidence, Mapping), "Host round-trip evidence is required.")
        _require(round_trip_evidence.get("close_confirmed") is True and
                 round_trip_evidence.get("reopen_confirmed") is True,
                 "The native project must be closed and reopened successfully before a trace is written.")
        reopened_state = round_trip_evidence.get("reopened_state")
        _require(isinstance(reopened_state, Mapping), "The reopened native document state is required.")
        reopened_hash = _state_hash(reopened_state)
        final_state_hash = self.actions[-1]["after_state_sha256"]
        _require(reopened_hash == final_state_hash,
                 "The reopened native project does not match the recorded post-operation state.")
        reopened_process_id = round_trip_evidence.get("reopened_process_id")
        _require(isinstance(reopened_process_id, int) and reopened_process_id > 0,
                 "The host must report the process ID used to reopen the native project.")
        _require(reopened_process_id == self.identity.process_id,
                 "The native project was reopened by a different process; capture a new runtime session.")
        checks = [dict(item) for item in validation_checks]
        _require(checks and all(item.get("status") == "PASS" for item in checks),
                 "Every native recompute, geometry and save/reopen acceptance check must pass.")
        check_ids = {str(item.get("check_id") or "") for item in checks}
        _require({"native_recompute", "save_close_reopen"}.issubset(check_ids),
                 "Native recompute and save-close-reopen checks are mandatory.")
        native_project = Path(saved_native_project).expanduser().resolve()
        _require(native_project.is_file(), "The saved native project file is missing.")
        reopened_project_path = Path(str(round_trip_evidence.get("reopened_project_path") or "")).expanduser()
        _require(reopened_project_path.is_file(),
                 "The host must provide the actual native project file that was reopened.")
        _require(_sha256_file(reopened_project_path) == _sha256_file(native_project),
                 "The reopened project bytes differ from the saved native project; this cannot count as a round-trip pass.")
        extension = native_project.suffix.lower()
        _require(extension in (".dwg", ".rvt", ".rfa", ".fcstd", ".ifc", ".bim", ".json"),
                 "Saved evidence must be a native project or explicitly supported BIM exchange file.")
        project_artifact = _copy_artifact(
            native_project, self.directory / ("native-project" + extension), self.root
        )
        evidence_payload = {
            "schema_version": "nextai.native-capture-receipt.v1",
            "record_id": self.record_id,
            "host": {
                "host_id": self.identity.host_id,
                "application_version": self.identity.application_version,
                "session_id": self.identity.session_id,
                "process_id": self.identity.process_id,
                "adapter_id": self.identity.adapter_id,
                "adapter_version": self.identity.adapter_version,
            },
            "started_at_utc": self.started_at,
            "finished_at_utc": datetime.now(timezone.utc).isoformat(),
            "action_count": len(self.actions),
            "action_transaction_ids": [item["transaction_id"] for item in self.actions],
            "native_project": project_artifact,
            "round_trip": {
                "close_confirmed": True,
                "reopen_confirmed": True,
                "reopened_process_id": reopened_process_id,
                "reopened_state_sha256": reopened_hash,
                "reopened_document_identity": str(round_trip_evidence.get("reopened_document_identity") or ""),
                "reopened_project_sha256": _sha256_file(reopened_project_path),
            },
            "validation_check_ids": sorted(check_ids),
        }
        receipt_path = self.directory / "capture-receipt.json"
        receipt_path.write_text(
            json.dumps(evidence_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        receipt_artifact = {
            "path": receipt_path.resolve().relative_to(self.root).as_posix(),
            "sha256": _sha256_file(receipt_path),
        }
        before_hash = self.initial_state_hash
        after_hash = final_state_hash
        visual_levels = {
            str(item.get("level_id") or "").casefold()
            for item in self.visual_records
            if item.get("kind") == "architectural_floor_plan"
        }
        task_family = str(self.task.get("scenario_family") or "")
        if task_family == "distinct_ground_first_floor":
            _require({"ground", "first"}.issubset(visual_levels),
                     "Multi-storey visual training needs distinct ground and first-floor image sheets.")
            _require(len(self.visual_records) >= 2,
                     "Multi-storey visual training needs separate image evidence for at least two levels.")
        record = {
            "schema_version": TRACE_SCHEMA,
            "record_id": self.record_id,
            "split": str(self.directory.parent.name),
            "allocation_bucket": self.allocation_bucket,
            "host_scope": [self.identity.host_id],
            "project_lineage_id": self.project_lineage_id,
            "task": self.task,
            "runtime": {
                "hosts": {
                    self.identity.host_id: {
                        "application_version": self.identity.application_version,
                        "tool_schema_version": self.identity.tool_schema_version,
                        "session_id": self.identity.session_id,
                        "process_id": self.identity.process_id,
                        "build_id": self.identity.adapter_id + "/" + self.identity.adapter_version,
                        "platform": self.identity.operating_system,
                    }
                },
                "available_tools": self.available_tools,
            },
            "model_io": {
                "contract": self.model_contract,
                "input": self.model_input,
                "target": self.model_target,
            },
            **({"native_ui_catalogue": self.native_ui_catalogue,
                "toolbar_action_training_ready": self.require_ui_surface_mapping}
               if self.native_ui_catalogue is not None else {}),
            "visual_inputs": self.visual_records,
            "native_states": {
                "before": {"sha256": before_hash, "state_summary": self.initial_state},
                "after": {"sha256": after_hash, "state_summary": self.current_state},
            },
            "actions": self.actions,
            "round_trip": {
                "close_confirmed": True,
                "reopen_confirmed": True,
                "reopened_state_sha256": reopened_hash,
                "saved_file": project_artifact,
            },
            "validation": {"status": "PASS", "checks": checks},
            "provenance": {
                "capture_mode": "live_native_application",
                "application_process_observed": True,
                "source": self.project_source,
                "privacy": self.privacy,
                "capture_receipt": receipt_artifact,
            },
        }
        self._validate_minimum_record_contract(record)
        record_path = self.directory / "trace.json"
        record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self.finished = True
        return record_path

    @staticmethod
    def _validate_minimum_record_contract(record: Mapping[str, Any]) -> None:
        task = record["task"]
        bucket = record["allocation_bucket"]
        if bucket == "cross_host_mep":
            _require(task.get("service_discipline") in MEP_SERVICES,
                     "Cross-host MEP trace must identify its electrical, mechanical or plumbing service.")
        if record["model_io"]["contract"] == "nextai_designer_control.v1":
            target = record["model_io"]["target"]
            _require(set(target) == {"message", "brief_updates", "floor_plan", "building_spec"},
                     "Designer Control traces must retain the deployed four-property response shape.")
        if record["model_io"]["contract"] == "nextai_action_plan.v2":
            target = record["model_io"]["target"]
            _require(target.get("schema_version") == "2.0.0",
                     "Action-plan v2 traces must retain schema_version 2.0.0.")


def aggregate_trace_records(collection_root: str | Path) -> dict[str, Any]:
    """Create the processor's train/validation/test JSONL files from completed traces."""
    root = Path(collection_root).expanduser().resolve()
    summaries: dict[str, list[dict[str, Any]]] = {split: [] for split in SPLITS}
    seen_ids: set[str] = set()
    for split in SPLITS:
        record_dir = root / "records" / split
        trace_paths = sorted(record_dir.glob("*/trace.json")) if record_dir.is_dir() else []
        for path in trace_paths:
            record = json.loads(path.read_text(encoding="utf-8"))
            _require(record.get("split") == split,
                     f"Trace {path} declares a different split than its storage directory.")
            record_id = str(record.get("record_id") or "")
            _require(record_id and record_id not in seen_ids, f"Duplicate trace record_id: {record_id}")
            seen_ids.add(record_id)
            summaries[split].append(record)
        output = root / f"{split}.jsonl"
        temp = output.with_suffix(".jsonl.tmp")
        with temp.open("w", encoding="utf-8", newline="\n") as handle:
            for record in summaries[split]:
                handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
        os.replace(temp, output)
    return {
        "schema_version": "nextai.native-trace-collection.v1",
        "root": str(root),
        "counts": {split: len(rows) for split, rows in summaries.items()},
        "unique_record_ids": len(seen_ids),
        "data_ready_for_phase2_validation": all(len(summaries[split]) > 0 for split in SPLITS),
    }
