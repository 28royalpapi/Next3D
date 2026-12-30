"""Create a cinematic NextAI 4D presentation from a host-exported GLB and CPM schedule.

Run: blender --background --python build_4d_scene.py -- --manifest scene.json
The native AutoCAD/Revit/FreeCAD/BIMCraft project remains authoritative. This script
only imports a hash-verified presentation export and animates its visibility.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from datetime import datetime
from typing import Any, Mapping


class NextAI4DError(ValueError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def validate_scene_manifest(manifest: Mapping[str, Any], root: Path) -> list[str]:
    errors: list[str] = []
    if manifest.get("schema_version") != "nextai.4d-scene.v1":
        errors.append("schema_version must be nextai.4d-scene.v1")
    native = manifest.get("native_source")
    if not isinstance(native, Mapping):
        native = {}
        errors.append("native_source is required")
    if native.get("host_id") not in {"autocad", "revit", "freecad", "bimcraft"}:
        errors.append("native_source.host_id must be an authoritative native host")
    for key in ("application_version", "document_id"):
        if not isinstance(native.get(key), str) or not native[key].strip():
            errors.append(f"native_source.{key} is required")
    digest = native.get("document_sha256")
    if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        errors.append("native_source.document_sha256 must be lowercase SHA-256")
    model = manifest.get("render_model")
    if not isinstance(model, Mapping):
        model = {}
        errors.append("render_model is required")
    glb_path = (root / str(model.get("path", ""))).resolve()
    if not glb_path.is_file():
        errors.append("render_model.path must resolve to a host-exported GLB file")
    elif model.get("sha256") != sha256_file(glb_path):
        errors.append("render_model.sha256 does not match exported GLB bytes")
    settings = manifest.get("render", {})
    fps = settings.get("fps", 24) if isinstance(settings, Mapping) else 0
    seconds = settings.get("seconds_per_workday", 2.0) if isinstance(settings, Mapping) else 0
    if isinstance(fps, bool) or not isinstance(fps, int) or not 12 <= fps <= 60:
        errors.append("render.fps must be between 12 and 60")
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or not 0.25 <= seconds <= 30:
        errors.append("render.seconds_per_workday must be between 0.25 and 30")
    bindings = manifest.get("element_bindings")
    if not isinstance(bindings, list) or not bindings:
        errors.append("element_bindings must map native IDs to GLB object names")
        bindings = []
    ids: set[str] = set()
    names: set[str] = set()
    for i, item in enumerate(bindings):
        if not isinstance(item, Mapping):
            errors.append(f"element_bindings[{i}] must be an object")
            continue
        native_id, object_name = item.get("native_element_id"), item.get("glb_object_name")
        if not isinstance(native_id, str) or not native_id.strip() or native_id in ids:
            errors.append(f"element_bindings[{i}].native_element_id must be unique and non-empty")
        else:
            ids.add(native_id)
        if not isinstance(object_name, str) or not object_name.strip() or object_name in names:
            errors.append(f"element_bindings[{i}].glb_object_name must be unique and non-empty")
        else:
            names.add(object_name)
    activities = manifest.get("activities")
    if not isinstance(activities, list) or not activities:
        errors.append("activities must contain an NextAI CPM schedule")
        activities = []
    seen_activities: set[str] = set()
    for i, activity in enumerate(activities):
        if not isinstance(activity, Mapping):
            errors.append(f"activities[{i}] must be an object")
            continue
        activity_id = activity.get("activity_id")
        if not isinstance(activity_id, str) or not activity_id.strip() or activity_id in seen_activities:
            errors.append(f"activities[{i}].activity_id must be unique and non-empty")
        else:
            seen_activities.add(activity_id)
        progress = activity.get("progress_percent", 0.0)
        if isinstance(progress, bool) or not isinstance(progress, (int, float)) or not math.isfinite(progress) or not 0 <= progress <= 100:
            errors.append(f"activities[{i}].progress_percent must be between 0 and 100")
        else:
            expected_status = "complete" if progress >= 100 else "in_progress" if progress > 0 else "not_started"
            status = activity.get("progress_status")
            if status is not None and status != expected_status:
                errors.append(f"activities[{i}].progress_status does not match progress_percent")
        progress_updated = activity.get("progress_updated_at_utc")
        if progress > 0 and progress_updated is None:
            errors.append(f"activities[{i}].progress_updated_at_utc is required when progress_percent is non-zero")
        if progress_updated is not None:
            if not isinstance(progress_updated, str) or not progress_updated.strip():
                errors.append(f"activities[{i}].progress_updated_at_utc must be a UTC date-time string")
            else:
                try:
                    parsed_progress_time = datetime.fromisoformat(progress_updated.replace("Z", "+00:00"))
                    if parsed_progress_time.tzinfo is None or parsed_progress_time.utcoffset().total_seconds() != 0:
                        errors.append(f"activities[{i}].progress_updated_at_utc must include a UTC offset")
                except ValueError:
                    errors.append(f"activities[{i}].progress_updated_at_utc must be ISO 8601")
        start, finish = activity.get("start_workday"), activity.get("finish_workday_exclusive")
        if isinstance(start, bool) or not isinstance(start, int) or start < 0:
            errors.append(f"activities[{i}].start_workday must be a non-negative integer")
        if isinstance(finish, bool) or not isinstance(finish, int) or not isinstance(start, int) or finish <= start:
            errors.append(f"activities[{i}].finish_workday_exclusive must be after start_workday")
        refs = activity.get("native_element_ids")
        if not isinstance(refs, list) or not refs:
            errors.append(f"activities[{i}] must link one or more native elements")
        else:
            for ref in refs:
                if ref not in ids:
                    errors.append(f"activities[{i}] has no GLB binding for native element {ref}")
        crews = activity.get("crew_counts", {})
        if not isinstance(crews, Mapping) or any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in crews.values()):
            errors.append(f"activities[{i}].crew_counts must contain non-negative integer role counts")
        equipment = activity.get("equipment_ids", [])
        if not isinstance(equipment, list) or any(not isinstance(v, str) or not v.strip() for v in equipment):
            errors.append(f"activities[{i}].equipment_ids must contain non-empty equipment IDs")
        elif len(set(equipment)) != len(equipment):
            errors.append(f"activities[{i}].equipment_ids must not contain duplicates")
    schedule_metadata = manifest.get("schedule_metadata")
    if schedule_metadata is not None:
        if not isinstance(schedule_metadata, Mapping):
            errors.append("schedule_metadata must be an object")
        else:
            leveling = schedule_metadata.get("resource_leveling")
            if leveling not in {"not_requested", "capacity_limited_earliest_feasible_start"}:
                errors.append("schedule_metadata.resource_leveling is unsupported or missing")
            baseline_finish = schedule_metadata.get("cpm_baseline_finish_workday_exclusive")
            if isinstance(baseline_finish, bool) or not isinstance(baseline_finish, int) or baseline_finish < 0:
                errors.append("schedule_metadata.cpm_baseline_finish_workday_exclusive must be a non-negative integer")
    return errors


def build_scene(manifest_path: Path) -> None:
    import bpy  # type: ignore - only available inside Blender

    manifest_path = manifest_path.resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    errors = validate_scene_manifest(manifest, manifest_path.parent)
    if errors:
        raise NextAI4DError("4D scene blocked:\n- " + "\n- ".join(errors))
    glb = (manifest_path.parent / manifest["render_model"]["path"]).resolve()
    settings = manifest.get("render", {})
    fps = int(settings.get("fps", 24))
    frames_per_day = max(1, round(fps * float(settings.get("seconds_per_workday", 2.0))))
    project_finish = max(a["finish_workday_exclusive"] for a in manifest["activities"])

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(glb))
    scene = bpy.context.scene
    objects = {item["native_element_id"]: bpy.data.objects.get(item["glb_object_name"])
               for item in manifest["element_bindings"]}
    missing = [native_id for native_id, obj in objects.items() if obj is None]
    if missing:
        raise NextAI4DError("GLB is missing mapped object names for: " + ", ".join(missing))
    for native_id, obj in objects.items():
        obj["nextai_native_element_id"] = native_id

    # Progressive construction reveal: an element appears at the start of its
    # first scheduled activity; it is never fabricated or regenerated here.
    first_use: dict[str, int] = {}
    for activity in manifest["activities"]:
        for native_id in activity["native_element_ids"]:
            first_use[native_id] = min(first_use.get(native_id, activity["start_workday"]), activity["start_workday"])
    for native_id, obj in objects.items():
        frame = 1 + first_use.get(native_id, 0) * frames_per_day
        obj.hide_render = True
        obj.keyframe_insert(data_path="hide_render", frame=1)
        obj.hide_render = False
        obj.keyframe_insert(data_path="hide_render", frame=frame)
        obj["nextai_first_workday"] = first_use.get(native_id, 0)

    schedule_metadata = manifest.get("schedule_metadata", {})
    if isinstance(schedule_metadata, Mapping):
        scene["nextai_resource_leveling"] = schedule_metadata.get("resource_leveling", "not_provided")
        scene["nextai_progress_source"] = schedule_metadata.get("progress_source", "user_reported_activity_input")
    scene.render.fps = fps
    scene.frame_start = 1
    scene.frame_end = max(2, project_finish * frames_per_day)
    scene.render.resolution_x = int(settings.get("resolution_x", 1920))
    scene.render.resolution_y = int(settings.get("resolution_y", 1080))
    scene.render.resolution_percentage = 100
    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.filepath = str((manifest_path.parent / settings.get("output_video", "nextai-4d.mp4")).resolve())
    scene.view_settings.view_transform = "AgX"

    # Camera-facing task cards show the assigned team and plant during its work window.
    camera_data = bpy.data.cameras.new("NextAI_Cinematic_Camera")
    camera = bpy.data.objects.new("NextAI_Cinematic_Camera", camera_data)
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera_data.lens = 38
    camera.location = (18, -24, 20)
    target = bpy.data.objects.new("NextAI_Camera_Target", None)
    scene.collection.objects.link(target)
    target.location = tuple(settings.get("camera_target_xyz", [0, 0, 0]))
    track = camera.constraints.new(type="TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    camera.keyframe_insert(data_path="location", frame=1)
    camera.location = (13, -19, 15)
    camera.keyframe_insert(data_path="location", frame=scene.frame_end)
    target.keyframe_insert(data_path="location", frame=1)
    target.keyframe_insert(data_path="location", frame=scene.frame_end)

    world = scene.world or bpy.data.worlds.new("NextAI_World")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes.get("Background").inputs["Strength"].default_value = 0.35
    light_data = bpy.data.lights.new("NextAI_Key_Area", type="AREA")
    light_data.energy = 5000
    light_data.shape = "DISK"
    light_data.size = 18
    light = bpy.data.objects.new("NextAI_Key_Area", light_data)
    scene.collection.objects.link(light)
    light.location = (12, -18, 24)

    overlay_origin = tuple(settings.get("overlay_camera_xyz", [-5.2, 3.2, -10.0]))
    overlay_rows = max(1, int(settings.get("overlay_rows", 5)))
    row_spacing = float(settings.get("overlay_row_spacing", 0.65))
    column_spacing = float(settings.get("overlay_column_spacing", 3.8))
    for activity_index, activity in enumerate(manifest["activities"]):
        start = 1 + activity["start_workday"] * frames_per_day
        finish = 1 + activity["finish_workday_exclusive"] * frames_per_day
        crew = ", ".join(f"{role}: {count}" for role, count in sorted(activity["crew_counts"].items()) if count) or "not assigned"
        equipment = ", ".join(activity.get("equipment_ids", [])) or "none"
        progress = float(activity.get("progress_percent", 0.0))
        progress_status = activity.get("progress_status", "complete" if progress >= 100 else "in_progress" if progress > 0 else "not_started")
        progress_updated = activity.get("progress_updated_at_utc", "date not supplied")
        text = bpy.data.curves.new("NextAI_Task_" + activity["activity_id"], type="FONT")
        text.body = f"{activity.get('name', activity['activity_id'])}\nCrew: {crew}\nPlant: {equipment}\nProgress: {progress:.0f}% ({progress_status})\nUpdated: {progress_updated}"
        text.size = float(settings.get("overlay_text_size", 0.28))
        card = bpy.data.objects.new("NextAI_Task_Card_" + activity["activity_id"], text)
        scene.collection.objects.link(card)
        card.parent = camera
        column, row = divmod(activity_index, overlay_rows)
        card.location = (overlay_origin[0] + column * column_spacing, overlay_origin[1] - row * row_spacing, overlay_origin[2])
        card.hide_render = True
        card.keyframe_insert(data_path="hide_render", frame=1)
        card.keyframe_insert(data_path="hide_render", frame=max(1, start - 1))
        card.hide_render = False
        card.keyframe_insert(data_path="hide_render", frame=start)
        card.hide_render = True
        card.keyframe_insert(data_path="hide_render", frame=finish)

    blend_path = (manifest_path.parent / "nextai-4d-scene.blend").resolve()
    scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    if bool(settings.get("render_video", False)):
        bpy.ops.render.render(animation=True)
    print(f"NextAI_4D_SCENE_CREATED={blend_path}; frames={scene.frame_end}; video={scene.render.filepath}")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[sys.argv.index("--") + 1:]) if "--" in sys.argv else (argv or [])
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True, type=Path)
    parsed = parser.parse_args(args)
    build_scene(parsed.manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
