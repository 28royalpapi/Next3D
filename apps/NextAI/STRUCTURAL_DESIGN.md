# NextAI — structural engineering and construction planning

NextAI is the structural workflow and construction-planning layer inside Next3D. It reuses the existing NextAI building model and its four native hosts. It does not require a second large structural foundation model.

## The simple division of work

1. **NextAI** reads the current building model, architectural plan, MEP intent, document, grids, levels and dimensions.
2. **NextAI** asks for the structural system, building use, loads, materials, site information and exact design-code edition. It chooses the required calculation/drawing pattern; building labels alone never decide member sizes.
3. The user chooses the external reasoning model (for example Claude or GPT), sees exactly which project-data categories will be sent, and confirms sharing.
4. The external model returns a structured calculation candidate. NextAI checks that it covers every requested member, effect, design check and reinforcement group, and binds it to the exact native document and design-basis hashes.
5. NextAI prepares host-neutral 3D member and rebar-centreline intent. The selected AutoCAD, Revit, FreeCAD or BIMCraft adapter must advertise exact live tools. The Windows user approves native mutations through the existing NextAI action queue.
6. Native receipts/read-back establish what was actually drawn. NextAI then prepares structural plans, sections, bar schedules and the construction-linked 4D presentation.

## Structural patterns in v1

- Global frame and load path.
- Slabs (including the four two-way moment regions), beams, columns, foundations, stairs, retaining walls and connections.
- Reinforcement is explicit: face, direction, bar mark, diameter, cover, spacing or count, distribution axis, a 3D centreline in millimetres and anchorage detail.
- A foundation or retaining-wall request requires a source-hashed geotechnical report, parameter pages and an engineer-reviewed soil interpretation.

V1 deliberately gates to reinforced-concrete frame/wall workflows. Other structural systems must not be approximated. The current MCP contracts validate completeness and provenance; they are not a finite-element solver, independent calculation engine, code-compliance engine or professional sign-off.

## 4D construction view

NextAI's 4D core links CPM activities to the native element IDs, crew roles/counts and equipment IDs. Changing the production crew recalculates the programme. Explicit crew/equipment capacities enable deterministic earliest-feasible-start levelling; non-zero progress must carry an explicit UTC update timestamp and is never inferred from planned dates. The separate Blender scene builder imports a hash-pinned GLB exported by the native host, reveals model elements on their scheduled start, displays the crew/plant working that activity and moves a cinematic camera through the build. It writes a separate Blender scene and optional MP4; it never edits or replaces the native CAD/BIM model.

## Current implementation status

The NextAI MCP server contains the structural workflow contract, design-brief and calculation-candidate checks, drawing-intent preparation, sheet register, resource-capacity-aware 4D scheduling and user-reported progress fields. The Blender scene builder validates the native-model/GLB hashes and presents scheduled elements, crews, equipment and progress in a separate 4D scene. Native structural members/rebar are still not accepted across the four installed hosts, and the Blender render still requires installed-session visual acceptance.

See docs/next-ai/STRUCTURAL_DESIGN_AND_4D.md, apps/NextAI/4d/README.md and training/nextai/operator_phase3/NextAI_STRUCTURAL_PLANNING_CURRICULUM.v1.json.
