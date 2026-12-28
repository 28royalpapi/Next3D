"""Prepare real live-toolbar/native-tool traces as a separate Phase 3 SFT dataset.

This processor never modifies the recovered Phase 2 corpus. It accepts only
finalized native application traces that cite the exact captured UI surface,
native tool ID and schema hash used for each successful operation.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[3]
PHASE2_DIR = ROOT / "training" / "nextai" / "operator_phase2"
sys.path.insert(0, str(PHASE2_DIR))

try:
    import phase2_dataset
except ImportError as exc:  # pragma: no cover - exercised by the CLI/CI environment
    raise RuntimeError("The Phase 2 evidence validator must be importable for Phase 3 trace preparation.") from exc

try:
    from four_host_reference_pairing import ARCHITECTURE_CHECKS, validate_four_host_reference_groups
except ImportError as exc:  # pragma: no cover - exercised by the CLI/CI environment
    raise RuntimeError("The Phase 3 four-host reference pairing validator is missing.") from exc

HOSTS = ("autocad", "revit", "freecad", "bimcraft")
SPLITS = ("train", "validation", "test")
UI_SCHEMA = "nextai.native-ui-action-surface.v1"
MINIMUM_RECORDS_PER_HOST_AND_SPLIT = {"train": 50, "validation": 10, "test": 10}

FLOOR_PLAN_RECONSTRUCTION_RULES = (
    "Treat the building as connected room spaces and wall/opening geometry, not isolated "
    "room rectangles or symbols. Create one coherent external perimeter and each shared "
    "partition once; preserve wall thickness, corners, junctions, room closure, non-overlap, "
    "dimensions, adjacency, circulation, stairs, landings and upper-floor void alignment. "
    "Never invent an opening where the source drawing or confirmed brief does not locate it. "
    "Every door must occupy a real gap in its correct host wall, connect the intended pair of "
    "spaces, and preserve its type, overall clear width, jamb, hinge/hand, leaf and swing "
    "clearance. A double door is one coordinated opening with two leaves. Every window must "
    "occupy the correct wall opening and interrupt the wall; preserve its width, position, "
    "frame/glazing, sill and head heights where specified. Never put a door/window symbol in "
    "the middle of a room, leave wall geometry through an opening, or stretch a symbol while "
    "leaving the wall unchanged. Ask for clarification when wall, room, opening, swing, level "
    "or dimension cannot be determined. Before mutation, show the room/area/adjacency and "
    "door-window proposal for approval; after execution, verify wall topology, openings, "
    "clearances, dimensions and unchanged objects against the actual host state."
)


def apply_floor_plan_reconstruction_training(
    example: dict[str, Any],
    context: dict[str, Any],
    task_family: str | None,
) -> dict[str, Any]:
    """Attach mandatory architectural reasoning and acceptance checks to model inputs."""
    if task_family not in {"architectural_building", "coordinated_mep_building"}:
        return context
    messages = example.get("messages")
    _require(
        isinstance(messages, list) and messages and isinstance(messages[0], Mapping),
        "Phase 3 floor-plan training example is missing its system message.",
    )
    messages[0]["content"] += " PHASE 3 FLOOR-PLAN PRINCIPLES: " + FLOOR_PLAN_RECONSTRUCTION_RULES
    context["floor_plan_reconstruction_contract"] = {
        "required_rules": [FLOOR_PLAN_RECONSTRUCTION_RULES],
        "required_native_validation_checks": sorted(ARCHITECTURE_CHECKS),
        "critical_failure_policy": "Reject the host record if any required check is missing or not PASS.",
        "clarification_policy": "Do not invent door/window locations, wall hosts, room adjacency or dimensions.",
    }
    return context



class Phase3DatasetError(ValueError):
    """Raised when a trace is not safe or valid for toolbar-action training."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise Phase3DatasetError(message)


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value)).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_ui_capture(
    record: Mapping[str, Any],
    catalogue: Mapping[str, Any],
    host_runtime: Mapping[str, Any],
    record_id: str,
) -> dict[str, Any]:
    """Require a real app screenshot and pixel-grounded references for visible controls."""
    capture = catalogue.get("ui_capture")
    _require(isinstance(capture, Mapping),
             f"{record_id}: native UI catalogue is missing its active-application screenshot receipt.")
    capture = dict(capture)
    _require(capture.get("capture_source") == "active_application_window",
             f"{record_id}: UI screenshot must come from the active native application window.")
    process_id = capture.get("process_id")
    _require(isinstance(process_id, int) and process_id > 0 and
             process_id == host_runtime.get("process_id"),
             f"{record_id}: UI screenshot process ID does not match the active host process.")
    _require(str(capture.get("window_title") or "").strip(),
             f"{record_id}: UI screenshot must retain the active application window title.")
    _require(str(capture.get("captured_at_utc") or "").strip(),
             f"{record_id}: UI screenshot capture timestamp is missing.")
    try:
        image_width = int(capture.get("image_width"))
        image_height = int(capture.get("image_height"))
    except (TypeError, ValueError):
        raise Phase3DatasetError(f"{record_id}: UI screenshot dimensions are missing or invalid.")
    _require(image_width >= 512 and image_height >= 512,
             f"{record_id}: UI screenshot is too small for visual control recognition.")
    screenshot_hash = str(capture.get("screenshot_sha256") or "").lower()
    _require(len(screenshot_hash) == 64 and all(ch in "0123456789abcdef" for ch in screenshot_hash),
             f"{record_id}: UI screenshot SHA-256 is missing or invalid.")

    visual_inputs = record.get("visual_inputs")
    _require(isinstance(visual_inputs, list),
             f"{record_id}: the UI screenshot must also be supplied as a multimodal visual input.")
    sheet_id = str(capture.get("visual_input_sheet_id") or "").strip()
    matching = [
        item for item in visual_inputs
        if isinstance(item, Mapping) and str(item.get("sheet_id") or "") == sheet_id
    ]
    _require(len(matching) == 1,
             f"{record_id}: UI screenshot must reference exactly one visual_inputs sheet by sheet_id.")
    screenshot_input = matching[0]
    _require(screenshot_input.get("kind") == "workspace_snapshot",
             f"{record_id}: UI screenshot visual input must be classified as workspace_snapshot.")
    screenshot_artifact = screenshot_input.get("artifact") or {}
    _require(str(screenshot_artifact.get("sha256") or "").lower() == screenshot_hash,
             f"{record_id}: UI screenshot receipt hash differs from the multimodal image supplied to the model.")

    surfaces = catalogue.get("surface_items") or []
    gui_types = {"ribbon_button", "toolbar_action", "menu_item"}
    gui_count = 0
    for index, item in enumerate(surfaces):
        if not isinstance(item, Mapping):
            continue
        surface_type = str(item.get("surface_type") or "")
        if surface_type not in gui_types:
            continue
        gui_count += 1
        _require(str(item.get("screenshot_sha256") or "").lower() == screenshot_hash,
                 f"{record_id}: visible UI surface {index} is not bound to the captured application screenshot.")
        rect = item.get("screen_rect")
        _require(isinstance(rect, Mapping),
                 f"{record_id}: visible UI surface {index} has no pixel rectangle locating its real control/icon.")
        try:
            x, y = int(rect.get("x")), int(rect.get("y"))
            width, height = int(rect.get("width")), int(rect.get("height"))
        except (TypeError, ValueError):
            raise Phase3DatasetError(
                f"{record_id}: visible UI surface {index} has an invalid screen rectangle."
            )
        _require(x >= 0 and y >= 0 and width > 0 and height > 0 and
                 x + width <= image_width and y + height <= image_height,
                 f"{record_id}: visible UI surface {index} screen rectangle falls outside the captured screenshot.")
    _require(gui_count > 0 or any(
        isinstance(item, Mapping) and item.get("surface_type") in {"mcp_tool", "mcp_command"}
        for item in surfaces
    ), f"{record_id}: catalogue contains no visually observed controls or live MCP tool surfaces.")
    return {
        "screenshot_sha256": screenshot_hash,
        "screenshot_width": image_width,
        "screenshot_height": image_height,
        "visually_located_gui_surface_count": gui_count,
    }


def validate_toolbar_action_trace(record: Mapping[str, Any]) -> dict[str, Any]:
    """Require a version-matched live UI catalogue and exact action-to-tool links."""
    record_id = str(record.get("record_id") or "<missing>")
    _require(record.get("toolbar_action_training_ready") is True,
             f"{record_id}: trace was not finalized as toolbar-action training-ready.")
    catalogue = record.get("native_ui_catalogue")
    _require(isinstance(catalogue, Mapping),
             f"{record_id}: normalized native_ui_catalogue is missing.")
    catalogue = dict(catalogue)
    _require(catalogue.get("schema_version") == UI_SCHEMA,
             f"{record_id}: unsupported native UI action-surface catalogue.")
    host_id = str(record.get("allocation_bucket") or "")
    host_scope = record.get("host_scope")
    _require(host_id in HOSTS and host_scope == [host_id],
             f"{record_id}: toolbar-action trace must target exactly one supported host.")
    runtime = record.get("runtime") or {}
    host_runtime = (runtime.get("hosts") or {}).get(host_id) or {}
    _require(catalogue.get("host_id") == host_id,
             f"{record_id}: UI catalogue host does not match the trace host.")
    _require(str(catalogue.get("application_version") or "") ==
             str(host_runtime.get("application_version") or ""),
             f"{record_id}: UI catalogue application version differs from the native host session.")
    _require(str(catalogue.get("captured_at_utc") or "").strip(),
             f"{record_id}: UI catalogue capture timestamp is missing.")
    _require(catalogue.get("read_only") is True and catalogue.get("actions_invoked") is False,
             f"{record_id}: UI discovery must be read-only and must not invoke toolbar actions.")
    discovery = catalogue.get("discovery_source")
    _require(isinstance(discovery, Mapping) and discovery.get("live_runtime") is True,
             f"{record_id}: UI catalogue is not proven to come from live runtime discovery.")
    surfaces = catalogue.get("surface_items")
    _require(isinstance(surfaces, list) and surfaces,
             f"{record_id}: no live ribbon/toolbar/menu/MCP surface items were bound.")
    host_runtime = (runtime.get("hosts") or {}).get(host_id) or {}
    ui_visual = _validate_ui_capture(record, catalogue, host_runtime, record_id)
    hash_payload = dict(catalogue)
    supplied_hash = str(hash_payload.pop("catalogue_sha256", "") or "")
    _require(supplied_hash and supplied_hash == _sha256(hash_payload),
             f"{record_id}: UI catalogue SHA-256 mismatch.")
    surface_index: dict[str, dict[str, Any]] = {}
    for index, item_value in enumerate(surfaces):
        _require(isinstance(item_value, Mapping),
                 f"{record_id}: UI surface item {index} is not an object.")
        item = dict(item_value)
        surface_id = str(item.get("surface_id") or "").strip()
        _require(surface_id and surface_id not in surface_index,
                 f"{record_id}: UI surface IDs must be unique and non-empty.")
        _require(item.get("visible") is True and item.get("enabled") is True,
                 f"{record_id}: disabled or hidden controls cannot be positive training evidence.")
        _require(str(item.get("label") or "").strip(),
                 f"{record_id}: observed UI surface label is missing.")
        surface_index[surface_id] = item

    tools = runtime.get("available_tools")
    _require(isinstance(tools, list) and tools,
             f"{record_id}: runtime native tool catalogue is missing.")
    tool_index: dict[tuple[str, str], dict[str, Any]] = {}
    for tool in tools:
        if tool.get("host") != host_id:
            continue
        key = (str(tool.get("tool_id") or ""), str(tool.get("schema_version") or ""))
        _require(key[0] and key[1] and isinstance(tool.get("schema"), dict),
                 f"{record_id}: discovered native tool lacks ID, schema version or schema.")
        _require(key not in tool_index,
                 f"{record_id}: duplicate live native tool definition {key}.")
        tool_index[key] = tool
    _require(tool_index, f"{record_id}: no live native tools were captured for {host_id}.")

    actions = record.get("actions")
    _require(isinstance(actions, list) and actions,
             f"{record_id}: no successful native actions were recorded.")
    used_surface_ids: set[str] = set()
    for index, action_value in enumerate(actions):
        _require(isinstance(action_value, Mapping),
                 f"{record_id}: native action {index} is not an object.")
        action = dict(action_value)
        _require(action.get("status") == "succeeded",
                 f"{record_id}: only successful native actions can enter Phase 3.")
        tool_key = (str(action.get("tool_id") or ""), str(action.get("tool_schema_version") or ""))
        _require(tool_key in tool_index,
                 f"{record_id}: action {index} does not use an exact live native tool/schema.")
        ref = action.get("ui_surface_ref")
        _require(isinstance(ref, Mapping),
                 f"{record_id}: action {index} has no exact UI surface reference.")
        surface_id = str(ref.get("surface_id") or "")
        _require(surface_id in surface_index,
                 f"{record_id}: action {index} cites a UI surface not present in the captured catalogue.")
        surface = surface_index[surface_id]
        _require(surface.get("native_tool_id") == tool_key[0] and
                 surface.get("tool_schema_version") == tool_key[1],
                 f"{record_id}: action {index} UI surface is bound to a different native tool.")
        schema_hash = _sha256(tool_index[tool_key]["schema"])
        _require(surface.get("input_schema_sha256") == schema_hash and
                 ref.get("input_schema_sha256") == schema_hash,
                 f"{record_id}: action {index} input schema hash differs from its live tool schema.")
        _require(ref.get("catalogue_sha256") == supplied_hash,
                 f"{record_id}: action {index} UI catalogue fingerprint does not match.")
        _require(ref.get("native_tool_id") == tool_key[0] and
                 ref.get("tool_schema_version") == tool_key[1],
                 f"{record_id}: action {index} UI reference tool ID/schema version mismatch.")
        _require(surface_id not in used_surface_ids or
                 surface.get("surface_type") in {"ribbon_button", "toolbar_action", "menu_item", "mcp_tool", "mcp_command"},
                 f"{record_id}: invalid reused UI surface reference.")
        used_surface_ids.add(surface_id)

    model_io = record.get("model_io") or {}
    _require(model_io.get("contract") == "nextai_action_plan.v2",
             f"{record_id}: toolbar-action SFT requires the native action-plan v2 contract.")
    model_input = model_io.get("input") or {}
    _require(isinstance(model_input.get("available_native_tools"), list),
             f"{record_id}: model input must include the live native tool catalogue.")
    supplied_tools = {
        (str(item.get("host") or ""), str(item.get("tool_id") or ""), str(item.get("schema_version") or "")):
        _sha256(item.get("schema") or {})
        for item in model_input["available_native_tools"]
    }
    runtime_tools = {
        (str(item.get("host") or ""), str(item.get("tool_id") or ""), str(item.get("schema_version") or "")):
        _sha256(item.get("schema") or {})
        for item in tools
    }
    _require(supplied_tools == runtime_tools,
             f"{record_id}: the model was not given exactly the same live tool/schema catalogue that executed.")
    plan = model_io.get("target") or {}
    steps = plan.get("steps") or []
    _require(len(steps) == len(actions),
             f"{record_id}: model action-plan step count differs from the verified native action count.")
    for index, (step, action) in enumerate(zip(steps, actions)):
        _require(step.get("tool") == action.get("tool_id") and
                 step.get("tool_schema_version") == action.get("tool_schema_version"),
                 f"{record_id}: model step {index} does not match the successfully executed native tool.")
        _require(step.get("arguments") == action.get("arguments"),
                 f"{record_id}: model step {index} arguments differ from the verified native execution.")

    native_ui_input = model_input.get("native_ui_catalogue")
    if native_ui_input is None:
        host_context = model_input.get("host_context") or {}
        native_ui_input = host_context.get("native_ui_catalogue")
    _require(isinstance(native_ui_input, Mapping),
             f"{record_id}: the model input did not include the observed native UI catalogue.")
    _require(native_ui_input.get("catalogue_sha256") == supplied_hash,
             f"{record_id}: the model saw a different UI catalogue from the one used for execution.")

    return {
        "record_id": record_id,
        "host": host_id,
        "application_version": catalogue["application_version"],
        "project_lineage_id": record["project_lineage_id"],
        "ui_surface_count": len(surface_index),
        "surface_count_used": len(used_surface_ids),
        "action_count": len(actions),
        "tool_ids": sorted({str(action["tool_id"]) for action in actions}),
        "catalogue_sha256": supplied_hash,
        **ui_visual,
    }


def _load_split_records(input_root: Path) -> dict[str, list[dict[str, Any]]]:
    output: dict[str, list[dict[str, Any]]] = {}
    seen: set[str] = set()
    for split in SPLITS:
        path = input_root / f"{split}.jsonl"
        _require(path.is_file(), f"Missing trace split file: {path}")
        rows: list[dict[str, Any]] = []
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise Phase3DatasetError(f"{path.name}:{line_no}: {exc}") from exc
            _require(isinstance(row, dict), f"{path.name}:{line_no}: trace must be a JSON object.")
            _require(row.get("record_id") not in seen,
                     f"{path.name}:{line_no}: duplicate trace ID {row.get('record_id')!r}.")
            seen.add(row.get("record_id"))
            _require(row.get("split") == split,
                     f"{path.name}:{line_no}: record is stored in the wrong split.")
            rows.append(row)
        output[split] = rows
    return output


def prepare_phase3_dataset(
    input_dir: Path,
    output_dir: Path,
    *,
    validate_only: bool = False,
) -> dict[str, Any]:
    input_dir = input_dir.resolve()
    splits = _load_split_records(input_dir)
    # Fail closed on incomplete or cross-host-converted architecture/MEP replays.
    # Groups with all four hosts must share the same image/requirements hashes and
    # produce four distinct, independently saved native project outputs.
    pairing_summary = validate_four_host_reference_groups(splits)
    all_ids: set[str] = set()
    lineage_split: dict[str, str] = {}
    image_split: dict[str, str] = {}
    reports: dict[str, list[dict[str, Any]]] = {split: [] for split in SPLITS}
    host_counts: dict[str, Counter[str]] = {split: Counter() for split in SPLITS}
    examples: dict[str, list[dict[str, Any]]] = {split: [] for split in SPLITS}
    evidence_rows: dict[str, list[dict[str, Any]]] = {split: [] for split in SPLITS}

    for split in SPLITS:
        for record in splits[split]:
            record["_evidence_root"] = str(input_dir)
            summary = validate_toolbar_action_trace(record)
            # Reuse the strict native-project, visual, transaction, state-chain,
            # consent, host/process and save/close/reopen validation already used
            # by the native trace evidence pipeline.
            phase2_dataset.validate_record(record, input_dir, allow_test_fixture=False)
            record_id = str(record["record_id"])
            lineage = str(record["project_lineage_id"])
            _require(record_id not in all_ids, f"Duplicate Phase 3 record ID: {record_id}")
            all_ids.add(record_id)
            prior_split = lineage_split.setdefault(lineage, split)
            _require(prior_split == split,
                     f"Project lineage {lineage!r} leaks between {prior_split} and {split}.")
            for visual in record.get("visual_inputs") or []:
                digest = str(
                    visual.get("image_sha256")
                    or ((visual.get("artifact") or {}).get("sha256"))
                    or ""
                ).lower()
                if digest:
                    prior_image_split = image_split.setdefault(digest, split)
                    _require(prior_image_split == split,
                             f"Visual source image {digest} leaks between {prior_image_split} and {split}.")

            # Convert the genuine model input/target into the same multimodal
            # conversational shape used by the existing trainer, then attach the
            # exact live UI catalogue that the verified actions referenced.
            example = phase2_dataset._to_sft(record)
            example["messages"][0]["content"] += (
                " PHASE 3 LIVE TOOLBAR TRAINING: Inspect the supplied native_ui_catalogue for "
                "the exact active application's visible ribbon, toolbar, menu or MCP control. "
                "Choose only a surface explicitly bound to the exact live native tool ID, "
                "schema version and input-schema hash. The surface catalogue is observational, "
                "not permission to mutate. Produce the native action-plan steps that match the "
                "observed task and exact native schemas; require approval for mutations, then "
                "verify the actual native result. Never infer a tool from a label alone."
            )
            user_message = example["messages"][1]
            text_parts = [part for part in user_message["content"] if part.get("type") == "text"]
            _require(len(text_parts) == 1, f"{record_id}: expected exactly one serialized model input.")
            context = json.loads(text_parts[0]["text"])
            context["native_ui_catalogue"] = record["native_ui_catalogue"]
            task_family = record.get("phase3_task_family")
            context = apply_floor_plan_reconstruction_training(example, context, task_family)
            if record.get("reference_pairing") is not None:
                context["reference_pairing"] = record["reference_pairing"]
                context["phase3_task_family"] = record.get("phase3_task_family")
            context["toolbar_action_training"] = {
                "mode": "live_toolbar_and_native_tool_execution",
                "instruction": "Use the exact visible UI surface and its bound native tool/schema to choose each engineering operation. A label alone is not permission to mutate; use the discovered schema, approval and native verification.",
                "executed_actions": [
                    {
                        "sequence": action["sequence"],
                        "ui_surface_ref": action["ui_surface_ref"],
                        "tool_id": action["tool_id"],
                        "tool_schema_version": action["tool_schema_version"],
                    }
                    for action in record["actions"]
                ],
            }
            text_parts[0]["text"] = json.dumps(context, ensure_ascii=False, sort_keys=True)
            example["phase"] = "operator_phase3"
            example["record_type"] = "live_toolbar_native_execution"
            example["toolbar_action_training_ready"] = True
            if record.get("reference_pairing") is not None:
                example["reference_pairing"] = record["reference_pairing"]
                example["phase3_task_family"] = record.get("phase3_task_family")
            example["application_version"] = summary["application_version"]
            example["native_ui_catalogue_sha256"] = summary["catalogue_sha256"]
            example["native_action_count"] = summary["action_count"]
            example["used_ui_surface_count"] = summary["surface_count_used"]
            evidence = example.pop("_evidence_sidecar")
            evidence["native_ui_catalogue"] = record["native_ui_catalogue"]
            evidence["toolbar_action_training_ready"] = True
            evidence["split"] = split
            evidence["allocation_bucket"] = record.get("allocation_bucket")
            evidence["project_lineage_id"] = record.get("project_lineage_id")
            evidence["task"] = record.get("task")
            if record.get("reference_pairing") is not None:
                evidence["reference_pairing"] = record["reference_pairing"]
                evidence["phase3_task_family"] = record.get("phase3_task_family")
            evidence_rows[split].append(evidence)
            phase2_dataset.materialize_training_images(example, input_dir, output_dir)
            examples[split].append(example)
            host_counts[split][summary["host"]] += 1
            reports[split].append(summary)

    _require(all(examples[split] for split in SPLITS),
             "Phase 3 needs non-empty train, validation and test splits.")
    for split in SPLITS:
        missing_hosts = set(HOSTS) - set(host_counts[split])
        _require(not missing_hosts,
                 f"Phase 3 {split} split is missing live toolbar traces from hosts: {sorted(missing_hosts)}.")
        for host in HOSTS:
            minimum = MINIMUM_RECORDS_PER_HOST_AND_SPLIT[split]
            actual = int(host_counts[split].get(host, 0))
            _require(actual >= minimum,
                     f"Phase 3 {split} split requires at least {minimum} verified native toolbar traces for {host}; found {actual}.")

    manifest = {
        "schema_version": "nextai.phase3.toolbar-action-dataset.v1",
        "status": "PASS",
        "phase": "operator_phase3",
        "purpose": "Teach native toolbar/ribbon/menu/MCP selection and verified engineering redraw/edit sequences from real application sessions.",
        "source_collection": str(input_dir),
        "split_counts": {split: len(examples[split]) for split in SPLITS},
        "host_counts": {split: dict(host_counts[split]) for split in SPLITS},
        "minimum_records_per_host_and_split": MINIMUM_RECORDS_PER_HOST_AND_SPLIT,
        "project_lineage_count": len(lineage_split),
        "distinct_visual_hash_count": len(image_split),
        "host_version_counts": {
            host: dict(Counter(
                item["application_version"]
                for split in SPLITS for item in reports[split]
                if item["host"] == host
            ))
            for host in HOSTS
        },
        "native_action_count": sum(item["action_count"] for split in SPLITS for item in reports[split]),
        "toolbar_action_training_ready_records": sum(len(reports[split]) for split in SPLITS),
        "all_actions_have_exact_ui_surface_refs": True,
        "all_actions_match_live_native_tool_schema_hashes": True,
        "all_records_pass_native_save_close_reopen": True,
        "four_host_reference_pairing_status": pairing_summary["status"],
        "four_host_reference_pairing": pairing_summary,
        "all_paired_reference_groups_have_independent_native_outputs": pairing_summary["status"] == "PASS",
        "phase2_dataset_modified": False,
        "prepared_at_utc": datetime.now(timezone.utc).isoformat(),
        "records": {split: reports[split] for split in SPLITS},
    }
    if validate_only:
        return manifest

    output_dir.mkdir(parents=True, exist_ok=True)
    for split in SPLITS:
        sft_path = output_dir / f"{split}.jsonl"
        evidence_path = output_dir / f"{split}.native-evidence.jsonl"
        with sft_path.open("w", encoding="utf-8", newline="\n") as sft, evidence_path.open("w", encoding="utf-8", newline="\n") as evidence:
            for example, sidecar in zip(examples[split], evidence_rows[split]):
                sft.write(json.dumps(example, ensure_ascii=False) + "\n")
                evidence.write(json.dumps(sidecar, ensure_ascii=False) + "\n")
        manifest.setdefault("artifacts", {})[split] = {
            "sft_path": sft_path.name,
            "sft_sha256": _sha256_file(sft_path),
            "evidence_path": evidence_path.name,
            "evidence_sha256": _sha256_file(evidence_path),
            "records": len(examples[split]),
        }
    manifest["data_fingerprint"] = hashlib.sha256(
        "".join(manifest["artifacts"][split]["sft_sha256"] for split in SPLITS).encode("ascii")
    ).hexdigest()
    manifest["phase2_source_fingerprint"] = "unchanged-and-not-imported"
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "dataset_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True,
                        help="Native trace collection root containing train.jsonl, validation.jsonl and test.jsonl.")
    parser.add_argument("--output-dir", type=Path, required=True,
                        help="Separate Phase 3 toolbar-action SFT output; must not be the Phase 2 corpus.")
    parser.add_argument("--validate-only", action="store_true",
                        help="Validate live toolbar action traces without materializing SFT files.")
    args = parser.parse_args()
    result = prepare_phase3_dataset(args.input_dir, args.output_dir, validate_only=args.validate_only)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())