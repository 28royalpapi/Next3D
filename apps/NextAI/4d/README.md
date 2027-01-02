# NextAI 4D scene builder

4D construction scheduling and visualization are built into NextAI. The native CAD/BIM application remains the source of truth. The current 4D pipeline is:

1. The native AutoCAD/Revit/FreeCAD/BIMCraft project is the authoritative model.
2. Export a presentation GLB from the host after design review. Preserve stable native element IDs in a separate manifest that maps each native ID to its GLB object name.
3. NextAI's CPM tool produces activity start/finish workdays, role-based crew counts, plant/equipment IDs and native element IDs.
4. The Blender scene builder validates the source host/version/document SHA-256, the exported GLB SHA-256, the element map and activity links.
5. Blender imports only the hash-verified GLB, reveals mapped objects progressively according to schedule, overlays separately positioned activity cards with crew, equipment, user-reported progress and its update timestamp, and produces a camera move, a separate .blend scene and optional MP4.

## Manifest fields

- schema_version: nextai.4d-scene.v1
- native_source: host_id, application_version, document_id, document_sha256
- render_model: relative path to the host-exported .glb and exact sha256
- element_bindings: unique native_element_id to glb_object_name mapping
- activities: NextAI CPM output, including activity_id, start_workday, finish_workday_exclusive, native_element_ids, crew_counts and equipment_ids
- render: fps, seconds per workday, resolution, output name, camera target and whether to render the MP4

Run with Blender 5.2 LTS or another explicitly tested version:

    blender --background --python build_4d_scene.py -- --manifest nextai_4d_scene.json

Set render.render_video=true to render the MP4 after the .blend is saved. Start with 1920×1080 and a short sample before attempting long cinematic sequences. Use licensed or original worker/plant assets only; the current scene shows role/crew/plant overlays and does not claim to simulate real individual workers, site logistics or detailed construction physics.

This is a presentation animation, not a construction method statement, safety assessment or validated progress report. When explicit crew and equipment capacities are provided, the schedule applies a deterministic resource-leveling heuristic; without them it remains dependency-only CPM. Progress values are user-reported and time-stamped, never inferred from planned dates. The native model remains unchanged.
