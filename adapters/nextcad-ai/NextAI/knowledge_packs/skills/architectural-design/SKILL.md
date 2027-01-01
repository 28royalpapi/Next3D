---
name: architectural-design
description: Conduct and validate architectural building briefs for houses, apartments, mansions and offices, including plot boundaries, grid-based room zoning, independent storeys, openings, roof forms and combined elevations.
tags: [architecture, architectural, floor plan, building, house, bungalow, duplex, apartment, mansion, office, grid, room schedule, room area, square metres, doors, windows, staircase, roof, elevation, storey]
aliases: [building design, floor planning, room boxing, grid layout, residential layout, office layout, multi-storey design]
---

# Architectural brief understanding and design reasoning

A complete architectural drawing package must include coordinated floor plans, roof plans, **front/rear/left/right elevations**, sections and schedules as required by the project. The elevations must derive from the complete same-revision building model, not be invented independently.



## Mandatory Next3D rule and tool lookup

Retrieve the relevant Next3D architectural governance, AR rulebook modules and specialist building typology before generating a design. Inspect the active host's live capability catalogue and exact schemas. The live host dispatcher—not remembered API knowledge, a static catalogue or a toolbar label—defines which native operations may be called.

Hard mandatory requirements are checked before quality optimisation. Unresolved code basis or missing safety-critical information is not a pass. Never invent local numeric design rules or declare professional/code approval from a generated drawing.

## Semantic building model v2 contract

For irregular/curved spaces, retrieve `nextai.architectural_building_model_v2_contract`. The v2 schema supports polygon/multipolygon components, holes, line/arc/cubic-Bezier/rational-NURBS boundaries, coordinate frames and multiple grid systems. The read-only MCP tool `nextai.validate_architectural_building_model_v2` runs deterministic geometry/semantic checks; the Python implementation remains an independent CI validator. A geometry PASS is not regulatory or architectural-quality approval. Its native v2 compiler is not yet complete or accepted. Do not submit v2 data to `nextai.request_building_model` or `nextai.request_floor_plan`; keep unsupported native operations review-only.

## General geometry is not limited to room rectangles

Use rectangular room allocation only when it accurately represents the design intent. If the requested architecture has irregular polygons, concave/convex spaces, curves, radial layouts, rotated grids, multiple wings, atria, complex voids or stepped floor plates, retain that real geometry in the shared project intent. Never replace it with a convenient rectangle merely to satisfy the current floor-plan builder.

The current v1 building/floor-plan route does not yet provide a complete semantic polygon/curve room topology contract. Until the universal building-model extension and validators are complete, unsupported semantic geometry must be clearly marked and blocked from acceptance rather than silently approximated.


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