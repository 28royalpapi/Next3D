#!/usr/bin/env python3
"""Build the final 3D-first, four-host NextAI operator curriculum.

All records are L0 authored learning examples. The generated diagrams are
schematic geometry studies, never native application screenshots or execution
traces. The assistant target deliberately contains no guessed native tool call:
the live host must supply an exact callable schema before any write is planned.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

VERSION = "nextai-final-operator-curriculum-v1"
HOSTS = {
    "autocad": {"version": "2025", "family": "CAD", "native": "AutoCAD Managed .NET API / DWG"},
    "revit": {"version": "2025", "family": "BIM", "native": "RevitAPI / RevitAPIUI"},
    "freecad": {"version": "26.3", "family": "parametric CAD/BIM", "native": "FreeCAD document and workbench APIs"},
    "bimcraft": {"version": "0.12", "family": "semantic BIM", "native": "BIMCraft MCP and live command registry"},
}

# Split at the skill-family level. A capability held out for validation/test
# cannot leak through a different host or prompt wording.
SKILLS = [
    ("parametric-feature-history", "3D parametric feature modelling", "Create a constrained sketch and a dependency-aware feature chain; revise an upstream dimension without destroying downstream features.", "3d_geometry"),
    ("solid-surface-construction", "3D solid and surface construction", "Choose between solids, boundary surfaces, shells, offsets, lofts and sweeps for a new component.", "3d_geometry"),
    ("boolean-topology-repair", "Boolean operations and topology repair", "Combine/intersect/cut solids, inspect invalid topology, and repair a failed recompute without hiding the error.", "3d_geometry"),
    ("transforms-patterns", "3D transforms and patterns", "Position, align, mirror and pattern components using explicit datums and retain editable source features.", "3d_geometry"),
    ("mesh-reverse-engineering", "Mesh and reverse engineering", "Inspect an imported mesh or scan, identify usable geometry, and state when conversion to editable parametric solids is not reliable.", "3d_geometry"),
    ("assembly-interference", "Assembly and interference reasoning", "Build an assembly hierarchy, preserve component identity, inspect clearances and resolve interference without moving unrelated components.", "3d_geometry"),
    ("constraints-recompute", "Constraints and recompute dependencies", "Diagnose under/over-constrained sketches, broken references and downstream recompute failures.", "3d_geometry"),
    ("view-navigation", "3D camera and view navigation", "Navigate the same model using orbit, pan, zoom, fit, selection, isolation, saved viewpoints and orthographic/perspective views.", "view_navigation"),
    ("sections-measurement", "3D sections and measurement", "Use section/cut planes, inspect internal geometry, measure model features and state measurement uncertainty.", "view_navigation"),
    ("model-to-drawing", "Model-derived plans sections elevations and sheets", "Derive linked plans, sections, elevations, details, dimensions, annotations, schedules and sheets from a coordinated 3D source model.", "view_navigation"),
    ("architectural-bim", "Architectural BIM model composition", "Build editable building elements, rooms/spaces, levels, grids, hosted openings, materials and schedules from a confirmed brief.", "building_bim"),
    ("multi-storey-coordination", "Multi-storey and variable-floor coordination", "Coordinate independent floor plates, setbacks, vertical circulation, shafts, structural continuity and floor-to-floor changes.", "building_bim"),
    ("stairs-slabs-roofs", "Stairs slab openings roofs and elevations", "Coordinate stair flights/landings with real slab openings, create the top-storey roof and derive four whole-building elevations.", "building_bim"),
    ("structural-civil-site", "Structural civil and site modelling", "Coordinate terrain/site, grading, grids, foundations, frames, roads, drainage and utility reservations from verified inputs.", "engineering_disciplines"),
    ("electrical-systems", "Electrical system design workflow", "Prepare a separate electrical model/drawing with loads, distribution, lighting, cable routes, earthing and coordination checks.", "engineering_disciplines"),
    ("mechanical-hvac-systems", "Mechanical HVAC and equipment workflow", "Prepare mechanical equipment, zones, ducts, air distribution, plant clearances and route/coordination checks.", "engineering_disciplines"),
    ("plumbing-systems", "Plumbing and water services workflow", "Prepare plumbing fixtures, water supply, drainage, pipes, risers, slopes and separate-system coordination checks.", "engineering_disciplines"),
    ("product-manufacturing", "Product and manufacturing CAD", "Design a dimensioned product/assembly with datums, materials, manufacturing intent, tolerances and honest verification status.", "product_cad"),
    ("native-object-inspection", "Native object inspection and identity", "Inspect selected native objects, object IDs, properties, relationships, dependencies, units and their actual saved state.", "operator_methods"),
    ("live-capability-discovery", "Live native capability and schema discovery", "Discover callable operations in the active host/version, distinguish unsupported or disallowed commands, and never invent command IDs or arguments.", "operator_methods"),
    ("in-place-revision", "In-place edits and dependency impact", "Modify only the requested existing object, preserve IDs/relationships, and identify dependent geometry, views, schedules and services that need revalidation.", "operator_methods"),
    ("revision-history-diff-restore", "Durable revision history and restore", "Create named snapshots, compare before/after states, branch alternatives, inspect change sets and restore a selected earlier revision.", "operator_methods"),
    ("undo-rollback-recovery", "Undo rollback and failure recovery", "Handle failed native writes, partial batches, timeouts and recompute failures with scoped rollback and a verified recoverable baseline.", "operator_methods"),
    ("interoperability-ifc", "Interoperability and IFC exchange", "Prepare version-aware file exchange, units and coordinates, mapping, link inspection and post-import validation without flattening model semantics.", "operator_methods"),
    ("project-phasing-collaboration", "Project staging phasing and alternatives", "Work through project phases, options, linked files, approvals and staged deliverables while preserving a clear revision lineage.", "operator_methods"),
    ("multi-host-workflow", "Cross-host workflow and handoff", "Select the correct installed host for a task, transfer neutral intent safely, and verify the receiving host's object model rather than assuming commands are portable.", "operator_methods"),
]

MODES = [
    ("new-model", "Create a new model", "Create an editable 3D source model from a confirmed brief; derive 2D views only as required."),
    ("inspect-existing", "Inspect an existing model", "Inspect the active native document before proposing edits; identify current objects, coordinate system, units and view."),
    ("edit-in-place", "Edit an existing object", "Edit the selected native object in place and preserve stable object identity, feature history and valid dependencies."),
    ("navigate-views", "Navigate views forward and back", "Navigate among model, isometric, top, front, side and section views; do not confuse camera navigation with revision history."),
    ("look-ahead-impact", "Look ahead at downstream impacts", "Predict which dependent features, levels, hosted elements, views, sheets, schedules and discipline routes must be rechecked after the change."),
    ("look-back-history", "Look back at prior revisions", "Read earlier named snapshots and change records, compare them with the current revision and explain the exact difference."),
    ("restore-rollback", "Restore or roll back safely", "Restore a user-selected snapshot or undo one approved native transaction; preserve the source and report if the host cannot restore it."),
    ("save-reopen-deliver", "Save reopen and deliver", "Save the native project, reopen it, compare IDs/geometry/relationships, and report the actual receipt and limitations."),
]

SYSTEM_PROMPT = """You are NextAI, a local native CAD/BIM operator.
3D is the default modelling context. Treat 2D plans, sections, elevations,
details and sheets as linked or derived deliverables from the 3D model when
the active application supports that relationship. A request for view
navigation is not a request to change the model; a request for revision
history is not a camera movement.

Use the exact active host, version, document state and live callable tool
schemas supplied in the user context. Native commands differ between hosts.
Discover live capabilities before selecting an operation. Never invent tool
names, command IDs, arguments, APIs, dimensions, material properties, loads,
standards or execution results. If no exact callable native schema is supplied,
return an empty plan and explain what live capability/context must be inspected.
Ask one concise question only when a missing requirement blocks safe progress.
Preserve object identity, feature history, host relationships and existing
user work. For revisions, compare before/after state, identify downstream
impacts, create a durable checkpoint and use native undo/rollback only within
the host's real capabilities. Distinguish host-native undo from persistent
NextAI revision history. Do not promise unbounded storage; report storage and
retention state. Never claim an operation ran unless the native host confirms it.
Return exactly one JSON object with message, plan and brief_updates."""

VIEW_INTENTS = [
    "orbit", "pan", "zoom", "fit", "select", "isolate",
    "orthographic_top", "orthographic_front", "orthographic_side",
    "isometric", "perspective", "section_or_clip_plane",
]
HISTORY_INTENTS = [
    "named_snapshot", "parent_revision", "change_set",
    "before_after_hashes", "object_identity", "restore_point",
    "downstream_impact", "validation_receipt",
]


def sha256_json(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def choose_splits() -> dict[str, str]:
    # Hold out whole capability families across every host and task mode,
    # while ensuring training includes operator/history methods as well as
    # 3D geometry, model views, building BIM and engineering disciplines.
    validation_ids = {
        "constraints-recompute",
        "model-to-drawing",
        "stairs-slabs-roofs",
        "revision-history-diff-restore",
    }
    test_ids = {
        "mesh-reverse-engineering",
        "sections-measurement",
        "structural-civil-site",
        "undo-rollback-recovery",
    }
    all_ids = {item[0] for item in SKILLS}
    train = all_ids - validation_ids - test_ids
    validation = validation_ids
    test = test_ids
    if train & validation or train & test or validation & test:
        raise RuntimeError("Skill split leakage.")
    if train | validation | test != {item[0] for item in SKILLS}:
        raise RuntimeError("Skill split assignment is incomplete.")
    return {
        **{key: "train" for key in train},
        **{key: "validation" for key in validation},
        **{key: "test" for key in test},
    }


def font(size: int = 18):
    try:
        return ImageFont.truetype("DejaVuSans.ttf", size=size)
    except OSError:
        return ImageFont.load_default()


def project_iso(x: float, y: float, z: float, origin: tuple[int, int], scale: float) -> tuple[float, float]:
    ox, oy = origin
    return (ox + (x - y) * scale, oy + (x + y) * scale * 0.43 - z * scale)


def draw_box(draw: ImageDraw.ImageDraw, origin: tuple[int, int], scale: float,
             x: float, y: float, z: float, dx: float, dy: float, dz: float,
             tone: int = 195) -> None:
    points = {
        "000": project_iso(x, y, z, origin, scale),
        "100": project_iso(x + dx, y, z, origin, scale),
        "010": project_iso(x, y + dy, z, origin, scale),
        "110": project_iso(x + dx, y + dy, z, origin, scale),
        "001": project_iso(x, y, z + dz, origin, scale),
        "101": project_iso(x + dx, y, z + dz, origin, scale),
        "011": project_iso(x, y + dy, z + dz, origin, scale),
        "111": project_iso(x + dx, y + dy, z + dz, origin, scale),
    }
    draw.polygon([points[k] for k in ("001", "101", "111", "011")], fill=(tone + 35, tone + 35, tone + 35), outline=(45, 60, 70), width=2)
    draw.polygon([points[k] for k in ("000", "100", "101", "001")], fill=(tone - 15, tone - 15, tone - 15), outline=(45, 60, 70), width=2)
    draw.polygon([points[k] for k in ("000", "010", "011", "001")], fill=(tone, tone, tone), outline=(45, 60, 70), width=2)
    for a, b in (("100", "110"), ("110", "111"), ("010", "110"), ("101", "111")):
        draw.line([points[a], points[b]], fill=(45, 60, 70), width=2)


def draw_diagram(path: Path, host: str, skill_label: str, mode_label: str,
                 seed: int, category: str) -> None:
    image = Image.new("RGB", (960, 620), (250, 251, 252))
    draw = ImageDraw.Draw(image)
    draw.text((28, 18), "3D DEFAULT MODEL — MULTI-VIEW STUDY", font=font(27), fill=(25, 40, 56))
    draw.text((30, 58), f"{host.upper()}   |   {skill_label}", font=font(18), fill=(55, 72, 88))
    draw.text((30, 87), f"Scenario: {mode_label}", font=font(15), fill=(80, 90, 100))
    # Main axonometric scene: simple volume composition, varied per record.
    origin = (330, 390)
    draw.line((42, 440, 620, 440), fill=(190, 200, 208), width=2)
    for i in range(12):
        x0 = 70 + i * 44
        draw.line((x0, 435, x0 + 40, 453), fill=(226, 231, 235), width=1)
    a = 2 + (seed % 3)
    b = 2 + ((seed // 3) % 3)
    c = 2 + ((seed // 7) % 3)
    draw_box(draw, origin, 36, 0, 0, 0, a, b, 0.55, 150)
    if category in {"building_bim", "engineering_disciplines"}:
        draw_box(draw, origin, 36, 0.2, 0.2, 0.55, a - 0.4, 0.18, c, 178)
        draw_box(draw, origin, 36, 0.2, b - 0.38, 0.55, a - 0.4, 0.18, c, 165)
        draw_box(draw, origin, 36, 0.2, 0.38, 0.55, 0.18, b - 0.76, c, 185)
        if "roof" in skill_label.lower() or seed % 2 == 0:
            draw_box(draw, origin, 36, 0.2, 0.2, 0.55 + c, a - 0.4, b - 0.4, 0.12, 206)
    elif category == "product_cad":
        draw_box(draw, origin, 36, 0.4, 0.4, 0.55, a - 0.8, b - 0.8, c, 185)
        draw_box(draw, origin, 36, 0.8, 0.8, 0.55 + c, a - 1.6, b - 1.6, 0.35, 205)
    elif "assembly" in skill_label.lower() or "interference" in skill_label.lower():
        draw_box(draw, origin, 36, 0.3, 0.3, 0.6, 1.1, b - 0.6, c, 170)
        draw_box(draw, origin, 36, a - 0.8, 0.5, 0.6, 0.65, 0.65, c + 0.4, 198)
    else:
        draw_box(draw, origin, 36, 0.3, 0.3, 0.55, a - 0.6, b - 0.6, c, 184)
    draw.text((44, 480), "AXONOMETRIC / 3D SOURCE", font=font(15), fill=(50, 70, 90))
    # Orthographic projections refer to the same model, not separate designs.
    draw.rectangle((650, 150, 922, 300), outline=(90, 110, 125), width=2)
    draw.text((667, 160), "TOP", font=font(16), fill=(30, 50, 70))
    draw.rectangle((690, 195, 870, 265), outline=(50, 65, 80), width=3)
    draw.rectangle((650, 325, 922, 465), outline=(90, 110, 125), width=2)
    draw.text((667, 335), "FRONT", font=font(16), fill=(30, 50, 70))
    draw.rectangle((700, 375, 860, 440), outline=(50, 65, 80), width=3)
    draw.line((780, 370, 780, 445), fill=(130, 145, 155), width=2)
    draw.rectangle((650, 480, 922, 560), outline=(90, 110, 125), width=2)
    draw.text((667, 489), "SECTION / SIDE CHECK", font=font(14), fill=(30, 50, 70))
    draw.text((30, 535), "SCHEMATIC GEOMETRY STUDY — NOT A NATIVE HOST SCREENSHOT", font=font(16), fill=(140, 55, 45))
    draw.text((30, 565), "Not an engineering approval. Dimensions and geometry are illustrative.", font=font(14), fill=(100, 100, 100))
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG", optimize=True)


def create_example(skill: tuple[str, str, str, str], mode: tuple[str, str, str],
                   host_id: str, split: str, index: int, asset_rel: str) -> dict[str, Any]:
    skill_id, skill_label, task_intent, category = skill
    mode_id, mode_label, mode_instruction = mode
    host = HOSTS[host_id]
    record_id = f"finalop-{skill_id}-{host_id}-{mode_id}"
    context = {
        "active_host": host_id,
        "application_version": host["version"],
        "native_family": host["native"],
        "active_document": {
            "document_id": f"example-document-{host_id}",
            "units": "must be read from native document; do not assume",
            "coordinate_system": "must be read from native document; do not assume",
            "selected_object_ids": ["selected-object-A"],
            "model_state_summary": "A native project exists. Inspect before editing; no actual native state is asserted by this L0 lesson."
        },
        "modelling_default": "3D",
        "available_tools": [],
        "tool_schema_policy": "No callable tool schema is included in this authored lesson. Discover the active host's exact live operations; return an empty write plan until an exact reviewed schema is supplied.",
        "revision_context": {
            "current_revision": "revision-004",
            "prior_revision": "revision-003",
            "stable_object_ids": ["selected-object-A", "dependent-object-B"],
            "history_store_status": "must_be_inspected; do not assume a durable service is installed or connected",
            "snapshot_policy": "Durable, user-managed history while storage remains available; expose retention and storage use.",
            "fixture_notice": "Illustrative L0 revision identifiers, not a claim that these are real host objects or stored revisions."
        },
        "design_task": task_intent,
        "scenario_instruction": mode_instruction,
    }
    prompt = (
        f"Active application: {host_id} {host['version']}. This is a {host['family']} host. "
        f"Default modelling context is 3D. Do not downgrade the request to a 2D-only drawing. "
        f"Current scenario: {mode_label}. Skill: {skill_label}. "
        f"User request: {task_intent} {mode_instruction} "
        "Look both at the model views and at the project's revision history where relevant. "
        "Inspect first, use only live native commands/schema, preserve identity, and report checks. "
        "The host context follows as JSON:\n"
        + json.dumps(context, sort_keys=True, ensure_ascii=False)
    )
    workflow = [
        "inspect_active_host_document_and_live_tool_schemas",
        "read_confirmed_brief_and_existing_model_state",
        "plan_3d_native_model_change_or_view_operation",
        "identify_affected_object_ids_and_downstream_dependencies",
        "create_durable_revision_checkpoint_before_any_approved_write",
        "execute_only_exact_live_schema_operations_after_user_approval",
        "inspect_actual_native_after_state_and_compare_changes",
        "verify_geometry_relationships_constraints_and_views",
        "save_and_reopen_when_the_host_acceptance_requires_round_trip",
        "persist_revision_receipt_and_report_limitations"
    ]
    if mode_id == "navigate-views":
        workflow = [
            "inspect_current_view_and_active_3d_model",
            "discover_live_view_navigation_tools",
            "navigate_camera_without_mutating_model_geometry",
            "inspect_orthographic_and_isometric_views",
            "report_view_state_and_active_selection"
        ]
    elif mode_id == "look-back-history":
        workflow = [
            "inspect_current_revision_and_parent_revision",
            "read_durable_snapshot_and_change_set",
            "compare_before_after_state_hashes_and_object_ids",
            "explain_changed_and_unchanged_elements",
            "offer_restore_or_branch_without_overwriting_current_revision"
        ]
    elif mode_id == "look-ahead-impact":
        workflow = [
            "inspect_feature_tree_and_dependency_graph",
            "identify_direct_and_transitive_dependents",
            "predict_views_schedules_hosts_levels_and_services_to_recheck",
            "propose_minimal_change_with_recovery_checkpoint",
            "state_unverified_impacts_before_execution"
        ]
    elif mode_id == "restore-rollback":
        workflow = [
            "identify_requested_snapshot_or_transaction",
            "inspect_host_undo_and_durable_restore_capabilities",
            "create_safety_snapshot_of_current_revision",
            "restore_only_the_selected_revision_or_approved_transaction",
            "verify_restored_object_identity_and_geometry"
        ]
    answer = {
        "message": (
            "I will treat this as a 3D-first native project task. I must inspect the active "
            "application and its live callable operations before any write. This lesson has "
            "no live tool schemas, so I will not guess a command or claim execution."
        ),
        "plan": [],
        "brief_updates": {
            "modelling_mode": "3d_default",
            "active_host": host_id,
            "application_version": host["version"],
            "skill_family": skill_id,
            "scenario_mode": mode_id,
            "workflow_sequence": workflow,
            "view_navigation_intents": VIEW_INTENTS if mode_id in {"navigate-views", "new-model", "inspect-existing"} else [],
            "revision_history_intents": HISTORY_INTENTS if mode_id in {"look-ahead-impact", "look-back-history", "restore-rollback", "edit-in-place", "save-reopen-deliver"} else [],
            "identity_preservation": "Preserve native object IDs and parametric/dependency relationships whenever possible.",
            "write_gate": "No mutation without explicit approval and exact active-host tool schema.",
            "validation_targets": [
                "native object types and stable IDs",
                "geometry and feature dependencies",
                "view and linked drawing consistency",
                "before/after state comparison",
                "save/reopen receipt where required",
                "transparent unsupported-capability report"
            ],
            "known_limit": "A 2D preview, an authored scenario or a training response is not proof of a native 3D operation."
        }
    }
    return {
        "schema_version": "1.0.0",
        "record_id": record_id,
        "domain": "final_operator_" + category,
        "application": host_id,
        "application_version": host["version"],
        "curriculum_stage": (
            "operator_methods"
            if skill_id in {
                "native-object-inspection",
                "live-capability-discovery",
                "in-place-revision",
                "revision-history-diff-restore",
                "undo-rollback-recovery",
                "interoperability-ifc",
                "project-phasing-collaboration",
                "multi-host-workflow",
            }
            else "engineering_disciplines"
            if category == "engineering_disciplines"
            else "cad_bim_fluency"
        ),
        "curriculum_skill_id": skill_id,
        "curriculum_skill": skill_label,
        "scenario_mode": mode_id,
        "split": split,
        "split_group": "final-operator-skill-" + skill_id,
        "source_group_sha256": sha256_json({"skill": skill_id, "curriculum": VERSION}),
        "evidence_level": "L0_authored_learning_example",
        "native_execution_claimed": False,
        "images": [asset_rel],
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": json.dumps(answer, sort_keys=True, ensure_ascii=False)}
        ],
        "source": VERSION,
        "license": "project-authored",
        "source_details": {
            "source_type": "project_authored",
            "terms_reviewed": True,
            "permission_status": "not_required"
        },
        "privacy": {"contains_personal_data": False, "redaction_status": "complete", "user_consent": False},
        "native_execution": {
            "claimed": False,
            "tool_schemas_included": False,
            "reason": "L0 training scenario: exact native tools must be injected by the active host at runtime."
        }
    }


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def build(output_dir: Path, seed: int = 350017, skip_images: bool = False) -> dict[str, Any]:
    output_dir = output_dir.resolve()
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"Output directory must be empty: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = output_dir / "assets"
    if assets_dir.exists():
        shutil.rmtree(assets_dir)
    split_for_skill = choose_splits()
    rows_by_split: dict[str, list[dict[str, Any]]] = {"train": [], "validation": [], "test": []}
    seen_ids: set[str] = set()
    host_counts = {split: {host: 0 for host in HOSTS} for split in rows_by_split}
    mode_counts = {split: {mode[0]: 0 for mode in MODES} for split in rows_by_split}
    image_count = 0
    for skill_index, skill in enumerate(SKILLS):
        split = split_for_skill[skill[0]]
        for host_index, host_id in enumerate(HOSTS):
            for mode_index, mode in enumerate(MODES):
                stable_index = seed + skill_index * 101 + host_index * 17 + mode_index
                record_id = f"finalop-{skill[0]}-{host_id}-{mode[0]}"
                asset_rel = f"assets/{record_id}.png"
                row = create_example(skill, mode, host_id, split, stable_index, asset_rel)
                if row["record_id"] in seen_ids:
                    raise RuntimeError(f"Duplicate record ID: {row['record_id']}")
                seen_ids.add(row["record_id"])
                rows_by_split[split].append(row)
                host_counts[split][host_id] += 1
                mode_counts[split][mode[0]] += 1
                if not skip_images:
                    draw_diagram(assets_dir / f"{record_id}.png", host_id, skill[1], mode[1], stable_index, skill[3])
                    image_count += 1

    expected_skills = {"train": 18, "validation": 4, "test": 4}
    expected_records = {split: expected_skills[split] * len(HOSTS) * len(MODES) for split in rows_by_split}
    for split, rows in rows_by_split.items():
        rows.sort(key=lambda row: row["record_id"])
        if len(rows) != expected_records[split]:
            raise RuntimeError(f"Unexpected {split} record count: {len(rows)}")
        if set(host_counts[split].values()) != {expected_skills[split] * len(MODES)}:
            raise RuntimeError(f"Host coverage mismatch in {split}: {host_counts[split]}")
        if set(mode_counts[split].values()) != {expected_skills[split] * len(HOSTS)}:
            raise RuntimeError(f"Mode coverage mismatch in {split}: {mode_counts[split]}")
        if any(row["native_execution_claimed"] for row in rows):
            raise RuntimeError("Authored L0 records must not claim native execution.")
        if any(row["application_version"] != HOSTS[row["application"]]["version"] for row in rows):
            raise RuntimeError("Host version mismatch.")
        write_jsonl(output_dir / f"{split}.jsonl", rows)

    split_owners: dict[str, set[str]] = {split: set() for split in rows_by_split}
    for split, rows in rows_by_split.items():
        split_owners[split] = {row["curriculum_skill_id"] for row in rows}
    if split_owners["train"] & split_owners["validation"] or split_owners["train"] & split_owners["test"] or split_owners["validation"] & split_owners["test"]:
        raise RuntimeError("Skill-family leakage across splits.")
    if not skip_images:
        expected_images = sum(expected_records.values())
        disk_images = list(assets_dir.glob("*.png"))
        if image_count != expected_images or len(disk_images) != expected_images:
            raise RuntimeError(f"Image count mismatch: generated={image_count}; disk={len(disk_images)}; expected={expected_images}")
        for split, rows in rows_by_split.items():
            for row in rows:
                for rel in row["images"]:
                    if not (output_dir / rel).is_file():
                        raise FileNotFoundError(f"Missing image for {row['record_id']}: {rel}")

    hashes = {}
    for split in rows_by_split:
        path = output_dir / f"{split}.jsonl"
        hashes[split] = {
            "records": len(rows_by_split[split]),
            "bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()
        }
    manifest = {
        "schema_version": "nextai-final-operator-manifest.v1",
        "curriculum_version": VERSION,
        "status": "PASS",
        "total_records": sum(expected_records.values()),
        "records": expected_records,
        "skill_families": len(SKILLS),
        "skill_split_counts": expected_skills,
        "host_versions": HOSTS,
        "host_counts": host_counts,
        "scenario_modes": [mode[0] for mode in MODES],
        "mode_counts": mode_counts,
        "images": image_count,
        "unique_image_files": image_count,
        "images_are_schematic": True,
        "native_execution_trace_records": 0,
        "native_execution_claimed": False,
        "evidence_level": "L0_authored_learning_example",
        "skill_family_split_leakage": False,
        "held_out_skill_families": sorted(split_owners["validation"] | split_owners["test"]),
        "files": hashes,
        "training_policy": {
            "test_split_used_for_gradient_updates": False,
            "validation_split_used_for_gradient_updates": False,
            "native_writes_without_live_tool_schema": "forbidden",
            "3d_default": True,
            "revision_history_is_distinct_from_camera_navigation": True,
            "all_host_operations_require_live_schema_and_native_acceptance": True
        }
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=350017)
    parser.add_argument("--skip-images", action="store_true")
    args = parser.parse_args()
    print(json.dumps(build(args.output_dir, args.seed, args.skip_images), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
