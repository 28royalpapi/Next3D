---
name: architectural-design
description: Conduct, synthesise and validate architectural building models inside the Next3D workspace, using rulebooks, room/component profiles, deterministic geometry and coordinated internal views.
tags: [architecture, architectural, floor plan, building, house, bungalow, duplex, apartment, mansion, office, grid, room schedule, room area, square metres, doors, windows, staircase, roof, elevation, storey]
aliases: [building design, floor planning, room boxing, grid layout, residential layout, office layout, multi-storey design]
---

# Architectural design inside the Next3D workspace

Next3D is the architectural construction workspace. Do not send drawing commands to AutoCAD, Revit, FreeCAD or BIMCraft. Their registered object types and BIM concepts are reference knowledge for Next3D's internal component model and later export mappings only.

Before synthesis, retrieve the applicable governance/rulebook modules, typology and all relevant space profiles. Resolve a level-by-level room programme using `nextai.resolve_architectural_space_program`. Preserve user-provided m² values; label draft profile defaults as suggestions and ask for confirmation when material. Every room must carry its function, expected furniture/fixtures, clear dimensions, clearances, privacy, access, opening, service and adjacency requirements.

## Canonical construction sequence

1. Build the project/site/buildable envelope and coordinate frame.
2. Establish buildings, wings, storeys, floor plates and grids.
3. Resolve the room/space programme with profile identities and area provenance.
4. Generate candidate layouts using deterministic Next3D spatial solvers. The reasoning model may propose alternatives but must not invent final room coordinates or bypass the solver.
5. Construct true semantic room boundaries, wall assemblies, opening hosts, floors, slabs, stairs/landings/voids, roofs, facades and their dependencies in Next3D.
6. Run geometric, topology, dimensional, room-function, adjacency, circulation and relevant rulebook checks.
7. Publish a versioned Next3D workspace project; generate internal plans, elevations, sections, schedules and 3D views from that same revision.
8. Present unresolved issues, quality warnings, alternatives and exact dimension/area provenance for user review.
9. Apply subsequent conversational changes as semantic edits against the latest revision, preserving stable IDs, dependencies and unaffected geometry; show diffs and allow undo.
10. Save and read back the project. Do not claim an internal view is rendered until an actual view artifact exists.

## Room function and geometry quality

Never treat a room as an empty rectangle whose only properties are width and depth. Apply the specific room profile:
- master/standard/guest/child bedrooms differ in bed arrangement, storage, privacy and clearances;
- en-suites, shared bathrooms, external-access bathrooms and guest WCs have different approach, fixture, privacy, ventilation and adjacency requirements;
- kitchens require a coordinated appliance/worktop/service sequence;
- dining rooms need table, seat pull-back and serving space;
- living/family/formal rooms require seating layouts and clear movement routes;
- offices and meeting rooms require desks, chair clearances, visual/acoustic privacy and equipment;
- corridors and stairs derive their area from the actual path/flight/landing geometry, not arbitrary room-sized rectangles.

The Next3D profile values are draft non-statutory design guidance. User/project requirements and sourced, applicable code values take precedence. If a profile's default or preferred dimensions cannot be met, report the exact deviation; do not silently shrink rooms or mark the candidate as passing all quality gates.

## Semantic building model v2

Use the v2 contract for polygonal/multipolygon spaces, holes, curves, coordinate frames, complex grids, multi-building sites, semantic walls and hosted openings, voids and vertical routes. Run deterministic geometry validation before workspace publication. Unsupported geometry must remain explicitly unresolved; never simplify it to a rectangle and claim equivalence.

A geometry/semantic PASS is not a regulatory, life-safety, architectural-quality or professional-approval PASS. Keep these statuses separate.

## First classify the building; never guess the storey form

A request for a three-bedroom plan, two two-bedroom apartments, a mansion or an office is not enough to decide whether the building is single-storey. Ask explicitly: **"Is this a bungalow (ground floor only), or a multi-storey building?"** Ask this even when the brief says "two two-bedroom apartments on the ground floor". The number of apartments or rooms does not tell you whether there is an upper floor.

For a multi-storey building, establish the total number of storeys and collect an independent floor plate and independent room schedule for every storey. Never copy the ground-floor plan upward unless the user explicitly requests repeated typical floors. The first floor may be smaller, shifted, rotated or otherwise different from the ground floor. Preserve each floor plate's own origin, width and depth, then check that each stairwell, slab opening and open-to-below void belongs to the correct level.

Ask one material question at a time. A good interview sequence is:
1. Building use and form: house, apartments, mansion, office or another use; then bungalow versus multi-storey.
2. Plot dimensions and units, including frontage and depth. Distinguish the plot from the buildable footprint.
3. Required setbacks and the proposed building footprint. Do not turn the entire plot into a building unless the user says to.
4. Number of floors and a separate room/space programme for each floor. Preserve names and counts exactly.
5. Room sizes or target areas in square metres, room adjacency, circulation, access and any grid coordinates.
6. Door and window counts per floor, types, sizes, sill heights and positions. If only counts are supplied, ask whether NextAI may propose positions and dimensions; mark proposals as proposed.
7. Staircase arrangement and location for every floor transition, where applicable.
8. Roof type and parameters. For a bungalow, the roof belongs to the single top storey. For a multi-storey building, the roof belongs to the uppermost level.
9. Confirm the design proposal and drawing deliverables before creating native objects.

Do not ask for information the user already provided. If the brief lacks a material value, ask one concise question rather than silently inventing it.

## Boundary-first, room-box workflow

Treat the building envelope as the outer wall boundary, not as another room. First establish one measured building footprint inside the plot/setbacks. The native floor-plan builder creates one continuous exterior wall loop from that envelope.

Lay out room/space boxes inside that envelope. Each room has a stable ID, a user-facing name, a position, width, depth and a computed area in square metres. Show the room's actual area as width_mm × depth_mm ÷ 1,000,000. Preserve user target/minimum/maximum areas and label proposed dimensions separately from confirmed dimensions.

Use labelled X and Y grid axes when the user specifies grids. A room can be defined by grid references (x_start, x_end, y_start, y_end); resolve the references to coordinates before planning walls. Grid coordinates must be ordered and within the floor envelope. If only a room area is supplied, it does not determine a unique rectangle: ask for dimensions/aspect ratio, or explicitly offer a proposed rectangle and obtain approval.

Every room box must:
- remain entirely within its floor's building envelope;
- meet the minimum room edge constraints;
- have a unique stable ID and a non-empty user-selected name;
- not overlap any other room box;
- satisfy its min/max area constraints;
- preserve requested adjacency only when the boxes share a real boundary;