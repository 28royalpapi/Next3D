# NextAI engineering-operator release gates

**Decision owner:** Next3D / NextAI product requirements  
**Status:** Mandatory acceptance contract — not a declaration that the product has passed.

NextAI is a local engineering operator embedded in CAD/BIM applications. It must not be released as a chat-only assistant, a drawing-template inserter, or a construction-company brochure.

## 1. Non-negotiable user journey

A non-technical user opens a supported CAD/BIM application and finds the NextAI dock/palette already available. They describe the outcome in ordinary language. NextAI asks only for missing information, one useful question at a time, and retains confirmed answers.

For an architectural project, the intake must capture and confirm:
- building type, form, site/plot dimensions and units;
- number of storeys and a separate floor plate for every level;
- room programme, dwelling/unit counts, bedroom/master-bedroom/en-suite split, bathrooms, kitchen and circulation spaces;
- room areas and dimensions, room adjacency, doors, windows and external openings;
- floor-to-floor height, clear ceiling height, slab thickness, voids/setbacks and vertical circulation;
- stair type and geometry (including dog-leg / half-turn), landings, headroom and connections between levels;
- whether the user wants identical repeated floors or individually designed levels.

The system must not silently invent site geometry, room areas, dimensions, openings, or engineering assumptions. It must show a preview and request approval before writing to the host.

## 2. Architectural native-model acceptance

A request is not passed because a prompt was answered or a JSON plan was generated. The native host project must be created, recomputed, saved, closed, reopened and inspected.

Minimum release scenarios:
1. A two-bedroom apartment with a master suite and an explicit bathroom schedule.
2. A three-bedroom apartment with a separately verified master/en-suite split.
3. Two independent two-bedroom apartments on one ground floor, with a shared dog-leg stair and separate unit identities.
4. A multi-storey mansion with a different upper-floor plate, explicit setbacks/voids, distinct per-level room schedules and a real stair transition between each adjacent level.
5. User-selected repeated-floor duplication, preserving level identity and vertical offsets.
6. Doors, windows, door swings, window placement and wall-hosted openings; missing openings are a failure, not a warning.
7. Dimensions, room names, room areas, schedules, layers/categories, floor labels and readable plan sheets.
8. A native roof matching the approved flat, gable, hip, shed or mansard specification; roof elevations/sections must visibly include that roof and be saved as native drawing views.

For every scenario, the acceptance receipt must include the host/version, operation IDs, native object types and counts, room/unit/level counts, measured geometry, validation results, saved file hash, reopen result and any unsupported requirements.

## 3. Coordinated MEP acceptance

MEP must be derived from the approved architectural plan and must preserve room/level IDs and coordinates. Generate separate, clearly named ground-floor, first-floor, and subsequent floor sheets for:
- electrical layouts and circuit/device schedules;
- plumbing cold/hot water, sanitary and drainage layouts, fixtures, stacks and risers;
- mechanical ventilation/HVAC layouts, equipment, ducts/routes and schedules.

Check that devices and fixtures belong to valid rooms, routes connect to valid endpoints, penetrations/shafts are coordinated, and every floor has a separate sheet. Cross-storey riser continuity must be checked. A schematic proposal must never be described as a calculated or code-approved design. Engineering calculations and jurisdiction/code checks require their own explicit validated package.

## 4. Real CAD operation acceptance

NextAI must use each host's native API/command surface to create and edit geometry and semantic objects. A stored example, generated SVG, screenshot, static catalogue, or external file pasted into the application is not a pass.

For each host, tests must demonstrate:
- discovery of host version and capabilities;
- native create, edit, duplicate, delete/undo where supported, recompute/regenerate, save and reopen;
- operation receipt with object IDs/types and measured geometry;
- correct active document and units;
- recoverable errors and no silent partial success;
- the dock/palette remains visible and usable while native operations run.

## 5. Host and version matrix

- AutoCAD: 2015–2027 (2014 may be retained as an experimental target but is not part of the current required release matrix).
- Revit: 2014–2027.
- FreeCAD: supported release versions must be explicitly enumerated and tested against their actual embedded Python/API.
- BIMCraft: test the actual shipped build and native command protocol, not merely a CLI mock or schema test.

An SDK compile is only a compile gate. It does not establish that an add-in loads, displays its NextAI panel, executes native operations, saves/reopens a project, or works with the user's real installation. Each version needs a native smoke/acceptance result or must be marked unsupported.

## 6. Always-visible assistant and installer

The standard installer must:
- detect installed supported host applications and their versions;
- install the correct version-specific connector and dependencies;
- register the add-in using the host's supported startup mechanism;
- open the NextAI panel on first usable host startup (with a visible ribbon/menu/toolbar fallback);
- configure the shared local model runtime once and reuse it across hosts;
- verify installation and show a plain-language repair path;
- never require the user to manually copy DLLs, Python files or configuration entries.

The current repository already contains startup/panel implementations for AutoCAD, Revit and FreeCAD. Those source implementations still require version-by-version packaged-install and native startup acceptance. BIMCraft's equivalent first-run experience must be separately verified.

## 7. Model promotion and training rule

Do not increase training steps merely to produce a larger number. Keep the 0.8B parameter architecture fixed unless measured results justify a change. Compare candidate checkpoints on a held-out engineering-operator suite before promoting one.

The held-out suite must measure:
- brief comprehension and missing-information questions;
- exact room/unit/storey counts and areas;
- distinct multi-storey floor plates and duplicate-floor intent;
- dog-leg stair topology and circulation;
- openings, dimensions and room schedules;
- electrical, plumbing and mechanical coordination;
- valid host tool selection and argument/schema correctness;
- actual native execution success, save/reopen integrity and recovery from tool errors;
- latency, peak RAM/VRAM, package size and CPU-only local inference.

A checkpoint is promoted only when it improves the weighted engineering acceptance score without regressing critical safety/geometry checks, native tool-call validity, runtime limits or model-size budget. Loss alone is not a promotion metric.

## 8. Release status vocabulary

Use only:
- **PASS** — the stated acceptance ran on the named host/version and all checks passed with an artifact/receipt.
- **FAIL** — a check ran and failed.
- **BLOCKED** — a prerequisite (SDK, licensed host, runner, model or fixture) prevented the check.
- **NOT RUN** — no test evidence exists.
- **COMPILE ONLY** — API compile succeeded; native runtime acceptance is not implied.

Never convert COMPILE ONLY, a skipped workflow, a mocked host, a model-only diagnostic, or a queued training job into a PASS.

## 9. Current evidence snapshot (16 December 2026)

- FreeCADCmd five-operation native operation and save/reopen acceptance: PASS on the tested CI FreeCAD environment (workflow run 49825474095). This is a focused native operation suite, not the complete architectural scenarios above.
- AutoCAD API compile matrix: passing for the versioned jobs previously recorded; AutoCAD 2014 remains outstanding. Native in-application acceptance across every release remains NOT RUN.
- Revit API compile matrix: passing for the versioned jobs previously recorded. Native in-application acceptance across every release remains NOT RUN.
- FreeCAD multi-storey native roof, hosted door/window, setback, void and dog-leg staircase acceptance: implementation and expanded native acceptance are queued; no new PASS is claimed until the FCStd save/reopen artifact is inspected. Roof elevations/sections, roof coverings and complete MEP engineering remain separate release gates.
- BIMCraft native command and startup/version matrix: NOT RUN as a complete suite.
- The Kaggle 6,000-step checkpoint is a pilot. A continuation from that checkpoint was submitted targeting 12,000 cumulative steps. The last read-only audit at 19:20 UTC on 16 December reported the Kaggle worker RUNNING and GPU quota 14.26 hours used / 15.74 hours remaining. No training completion or 12,000-step checkpoint has been verified at that audit.
- No further training step increase is authorized by this document. Stop at the current target, evaluate the checkpoint on the held-out operator suite, and decide based on measured performance.
