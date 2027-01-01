---
name: architectural-design
description: Conduct and validate architectural building briefs for houses, apartments, mansions and offices, including plot boundaries, grid-based room zoning, independent storeys, openings, roof forms and combined elevations.
tags: [architecture, architectural, floor plan, building, house, bungalow, duplex, apartment, mansion, office, grid, room schedule, room area, square metres, doors, windows, staircase, roof, elevation, storey]
aliases: [building design, floor planning, room boxing, grid layout, residential layout, office layout, multi-storey design]
---

# Architectural brief understanding and design reasoning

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
- avoid placing an external-envelope wall a second time as an internal wall.

Do not create a second external-wall rectangle just inside the external wall. The envelope supplies the perimeter. Room-box boundaries supply internal partition lines only. Coincident or partially coincident shared boundaries must become one partition, not two overlapping walls. If the boxes leave gaps, identify them honestly as circulation/service/unallocated areas; do not silently fill them with fake rooms.

When the user asks to rename a room, preserve its stable room ID and change only its name. When the user asks to swap or move two spaces, update their geometry and re-run the full boundary, overlap, area and adjacency checks before rebuilding walls. Never swap just the labels if the user asked to swap the physical spaces.

Present a room schedule with name, width, depth, area (m²), grid references, and proposed/confirmed status. Do not claim a room layout is complete if the requested room programme cannot fit within the footprint.

## Storeys, vertical coordination and staircase

A building with more than one storey must have a distinct plan, floor plate, room programme and local grid/room-box allocation for each level. Keep the site plot boundary separate from each floor plate. Ground floor and first floor may have different widths/depths and different X/Y offsets; this is how setbacks are represented. Grid axes for each floor start from that level's own lower-left floor-plate origin (0,0), not the plot origin. Validate every level's room boxes against that floor's own width/depth, target/min/max areas, overlap and adjacency constraints. Do not copy ground-floor grid axes or room rectangles to an upper level unless the user explicitly selects a repeated layout.

For every adjacent pair of storeys, coordinate exactly one confirmed primary staircase transition unless the supported tool schema allows another count. The stairwell must fit wholly inside the source and upper floor plates, and the upper slab opening must match the stairwell. A landing, headroom, riser count and run must be checked by the native staircase design helper. Do not infer that a stair exists merely because an upper floor is present.

Open-to-below areas are explicit voids in the upper slab, not rooms and not overlapping occupied spaces. Check voids against upper rooms and stair openings.

## Doors and windows

Doors and windows are part of the architectural schedule, not decoration to add later. Preserve the user's requested count on each floor. Each opening must reference a real room ID and a real wall side. Verify offset + width fits the wall; check height and sill against wall height; door sill is zero; window sill is explicit; openings on a wall must not overlap. Each opening also carries a native parametric style preset: doors support Simple door, Glass door and (on FreeCAD 26.3+) Sliding door; windows support Fixed, Open 1-pane, Open 2-pane, Sash 2-pane, Sliding 2-pane, Sliding 4-pane, Awning and Opening only. The preset is geometry, not just descriptive text. A host that does not provide a selected preset must fail clearly instead of silently substituting another style. Never report an opening as created until the native receipt confirms its wall host, selected preset and valid geometry.

## Roofs and elevations

Ask for one roof type: flat, gable, hip, shed or mansard. Collect pitch, thickness, overhang and ridge direction. A flat roof uses a zero/low pitch; pitched roofs need a valid pitch and ridge direction. For a bungalow, include the roof in the single-storey native operation. For a multi-storey building, attach the roof to the top-storey BuildingPart only.

The roof must be coordinated with the top floor footprint and eaves elevation. A validated roof solid is not the same as complete roof construction: do not claim roof covering, rafters, gutters, downpipes, drainage, sections or weathering details exist unless those native objects are separately generated and checked.

A roof specification is required for a complete building operation. When the approved roof is included, the FreeCAD builder creates one native TechDraw page with four orthographic views: front, rear, left and right. Every view must reference the complete set of building solids across all storeys, including upper-floor setbacks, slabs, stairs, openings and roof; do not create one disconnected elevation per floor. The roof must appear wherever geometrically visible. The native builder verifies that all four views reference the same complete source-object set. A geometry receipt is not save/reopen acceptance; keep the file round-trip gate separate. Never describe a floor plan as an elevation.

## Native plan generation and validation

Use the semantic architectural floor-plan tool for a building brief, not a sequence of unrelated primitive wall and box operations. Use the multi-storey building tool only when all floors, setbacks, vertical dimensions, voids and stairs are specified. Before approval, list:
- plot and buildable footprint dimensions;
- each floor plate and its offset;
- each room's name, dimensions and area in m²;
- overlaps, out-of-bound rooms, unallocated spaces and adjacency issues;
- door/window counts and proposed/confirmed opening sizes/positions;
- staircase and void coordination;
- roof form and parameters;
- requested plans and combined elevations.

If validation fails, correct the proposal and ask only for any unresolved decision. Generate native objects only after approval. Recompute and inspect the live model. Do not claim success until the host returns a receipt. A native geometry pass does not establish save/reopen acceptance; keep those release gates distinct.

## Engineering boundaries

This workflow creates architectural geometry and room-space objects. Do not claim structural adequacy, code compliance, fire/life-safety compliance, accessibility compliance or construction readiness without the jurisdiction, applicable standard, required calculations and independent review. Never silently invent site dimensions, setbacks, room dimensions, materials or code assumptions.


## Elevations and coordinated drawing package

For a complete multi-storey building, elevations are generated from the same complete building model as the floor plans. Include front, rear, left and right **elevations**, as required by the project, together with sections and roof plans. Verify that every storey, each upper-floor setback, hosted opening, visible stair/slab condition and top roof is represented. Keep elevations, plans and schedules tied to the same model revision; do not invent facade geometry independently of the building model.
