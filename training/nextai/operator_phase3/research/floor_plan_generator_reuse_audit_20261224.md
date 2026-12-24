# Floor-plan generator source reuse audit — 2026-12-24

**Purpose:** identify existing public software that can help NextAI generate high-quality room-level residential plans from a brief, while preserving the separate native AutoCAD, Revit, FreeCAD and BIMcraft execution requirement.

**Decision:** a strong room-level .NET engine exists, but its repository does not declare a project licence. Do not copy or redistribute its source in Next3D until the owner grants an explicit licence. The approved drawing PNGs are committed separately; no third-party generator source code has been imported.

## 1. Best functional match: Plan Studio by EBA

- Repository: https://github.com/BhaveshY/plan-studio-by-eba
- Latest observed release: v0.4.0 (2026-12-21).
- Stack: C#/.NET 8 CLI and local web workbench; core geometry engine targets netstandard2.0.
- Source size observed from GitHub API: about 32 MB; Windows x64 portable release: about 57 MB.
- The repository contains an actual generation engine, candidate ranking, room templates, topology/access graph, geometric validation, revision handling and IFC/DXF/SVG export.
- The published examples cover connected apartments, rooms arranged around stair/lift/shaft cores, irregular multi-unit plates, fixed zones, voids, multiple buildings and repeated floors.
- Its local browser workbench can apply queued room/partition/opening changes, keep selected geometry fixed, undo/redo and save a project. Its tests include access paths, entry/room adjacency, door movement, preserving window positions, edit/reopen and export checks.
- The repository's latest observed .NET CI run (2026-12-21) completed successfully. This is evidence that the author's test suite passed, not independent proof of professional architectural quality.

### Important limits and legal status

1. **No project-level licence was found.** GitHub repository metadata reports no licence, and a root `LICENSE` file is absent. `licenses/` and `THIRD-PARTY-NOTICES.md` describe third-party dependencies; they are not a licence grant for the Plan Studio application source itself. Public visibility is not permission to copy the code. Obtain an explicit licence or written permission before importing source, adapting it, or redistributing it with Next3D.
2. The product is an agent-driven local layout engine, not a standalone trained LLM. Its documented workflow uses local Codex to interpret the brief and call the engine. The C# engine itself consumes a structured JSON contract.
3. Its README explicitly says connected single dwellings use a rectangular envelope. Its polygon solver supports irregular plates, bays, voids and fixed zones, but that broader capability should not be assumed to make every single-house outline supported.
4. It is a residential design-study tool. The authors explicitly reserve professional review for stairs, egress, accessibility, structure, glazing and services; it states native CAD/BIM import and reload require separate checks.
5. The repository documents a Grasshopper/Rhino adapter. It does not document native toolbar integrations for AutoCAD, Revit, FreeCAD or BIMcraft.

**Assessment:** best fit to study for its room-level geometry, topology, constraints, candidate ranking and iterative-edit architecture. **Reuse status: BLOCKED_PENDING_OWNER_LICENCE.** Do not copy its source into Next3D yet.

Links:
- https://github.com/BhaveshY/plan-studio-by-eba
- https://github.com/BhaveshY/plan-studio-by-eba/blob/main/docs/engine.md
- https://github.com/BhaveshY/plan-studio-by-eba/blob/main/INSTALL.md
- https://github.com/BhaveshY/plan-studio-by-eba/actions

## 2. Best clearly licensed geometry-language/compiler candidate: ArchLang

- Repository: https://github.com/ChanMeng666/archlang
- Licence: MIT.
- Stack: TypeScript/Node.js; Node.js 18+.
- Defines a floor-plan DSL with rooms, walls, doors, windows, furniture, dimensions, stairs and multi-level examples; compiles deterministic source into SVG, DXF and PDF and exposes CLI/MCP surfaces.
- It can give NextAI a compact editable plan representation and structured compiler diagnostics instead of asking the language model to emit unverified raw coordinates directly.
- It is a compiler/DSL, not the generator model: the agent must still understand the user's brief and author or revise the DSL.
- Its own lint/validation must be tested against real room-access, door/window, stair, daylight, circulation and Nigerian/other applicable design requirements. A successful compile or lint result is not equivalent to a professionally valid plan.

**Assessment:** a lawful candidate for a controlled sandbox evaluation and possible integration of its MIT-licensed code with notices preserved. Do not treat it as a complete finished floor-plan operator.

Links:
- https://github.com/ChanMeng666/archlang
- https://github.com/ChanMeng666/archlang/blob/main/spec.llm.md
- https://archlang.uk/floor-plan-dsl

## 3. Best small trained floor-layout model: Autodesk FLOORA

- Code: https://github.com/AutodeskAILab/floora (Apache-2.0).
- Models: https://huggingface.co/ADSKAILab/floora-0.6b and https://huggingface.co/ADSKAILab/floora-1.7b.
- Model card describes a 0.6B and a 1.7B model with a custom compact architectural DSL and inference code.
- **Scope mismatch:** FLOORA's documented output is multifamily floorplate polygons labelled `core`, `corridor` and `living_unit`. That is not a room-by-room house plan with bedrooms, ensuite bathrooms, living rooms, kitchens, doors and windows.
- The public dataset is approximately 27.6 GB and marked ODbL. Review the dataset licence and obligations before redistributing or deriving a combined dataset from it. The model card and code are Apache-2.0; that does not change the dataset's separate licence.
- The accompanying research reports model and human-evaluation results for its declared multifamily task. Those results should not be generalised to single-family house plans or native CAD/BIM operations.

**Assessment:** useful research/teacher candidate for massing, compact DSL and geometry-aware generation. Not a replacement for NextAI's room-level house planner.

Links:
- https://github.com/AutodeskAILab/floora
- https://huggingface.co/ADSKAILab/floora-0.6b
- https://huggingface.co/datasets/ADSKAILab/floora_dataset
- https://arxiv.org/abs/2609.36064

## 4. Other projects reviewed

### ArchiGen
https://github.com/Dropio12/archigen — MIT. Its README describes a natural-language-to-plan stack with Qwen3, GSDiff/HouseDiffusion, Shapely and IFC/DXF export. The actual CPU constraint solver inspected in this audit filters to floor 0 and uses rectangular recursive partitioning. It also expects a substantial external stack (Docker, Redis/Neo4j, databases and a GPU path for its ML models). **Not selected for direct integration.**

### HypergraphFormer
https://github.com/hsalehipour/HypergraphFormer — research code for controllable floor-plan generation from access graphs. No repository-level licence was found during this audit. It is not approved for source copying; use only after licence clarification.

### FloorPlanner
https://github.com/pjm4github/floorplanner — useful as a desktop floor-plan editor/reference, but it is not the natural-language room-layout generator NextAI needs.

## Recommended NextAI direction

Separate the problem into two independent layers:

1. **Architectural planner:** conversational brief intake and clarification; a structured room/building specification; room dimensions and area budgets; room adjacency and reachability graph; floor-to-floor/stair relationships; wall/opening geometry; explicit doors, windows and schedules; constraint checks; ranked candidate plans; and safe iterative edits that preserve unselected geometry.
2. **Native application operator:** for each currently running host, independently discover the actual visible toolbar/ribbon/workbench/MCP surface, exact native tool ID and argument schema. Translate the accepted plan into that host's own actions and inspect the actual native result.

A geometry engine or DSL must never stand in for the second layer. Exporting one generated DXF/IFC or replaying a generic script is not proof that AutoCAD, Revit, FreeCAD or BIMcraft used its own native toolbar/workbench.

## Phase 3 non-negotiable native-operation gate

Every positive operation record must include:
- exact host and application version;
- a read-only, live-captured UI catalogue from that running application (not a static documentation list);
- visible and enabled toolbar/ribbon/workbench/MCP control identity and screen location;
- exact live native tool ID, schema version and schema hash bound to that visible control;
- model-generated arguments and the host's actual successful native execution receipt;
- before/after workspace state and geometric/semantic checks;
- save, close, reopen and post-reopen verification.

AutoCAD, Revit, FreeCAD and BIMcraft remain four separate execution targets. Revit and BIMcraft must not be merged. Machine-part and machining tasks remain limited to AutoCAD and FreeCAD.

The existing Phase 3 budget's eight-sheet same-building MEP requirement is unchanged. The four approved image previews currently provide A-201, A-202 and E-101 from one building family plus a separate generic plumbing detail; they do not yet provide a complete coordinated eight-sheet MEP package.

## Current project status

- User-approved drawing previews are committed at `training/nextai/operator_phase3/reference_images/APPROVED_REFERENCE_DRAWINGS_PHASE3_20261224.md`.
- No third-party floor-plan generator source has been copied into Next3D.
- Plan Studio by EBA source reuse is blocked pending an explicit licence from its owner.
- ArchLang is the clearest MIT-licensed compiler candidate for a bounded proof of concept.
- Phase 3 has not been launched. The Phase 2 final 10,000-step receipt and exact adapter fingerprint must be verified before Phase 3 training.
- The intended training sequence remains Phase 1 6,000 steps → Phase 2 10,000 steps → Phase 3 6,000 steps.
