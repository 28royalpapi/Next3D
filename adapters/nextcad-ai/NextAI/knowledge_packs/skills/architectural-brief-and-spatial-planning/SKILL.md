---
name: architectural-brief-and-spatial-planning
description: Interpret architectural briefs and resolve room profiles, rules, site geometry, storeys, stairs, openings, roofs and quality requirements for construction inside the Next3D workspace.
tags: [architecture, architectural, floor plan, floorplan, bungalow, duplex, mansion, apartment, apartments, office, office building, room layout, room boxes, grid, plot, land size, storey, storeys, floors, staircase, stairs, doors, windows, roof, elevations, facade, building design]
aliases: [brief understanding, design reasoning, ask clarification, room boxes, room schedule, spatial planning, ground floor, first floor, multi storey, multi-storey, two bedroom, three bedroom, four bedroom, mansion, offices]
---

# Architectural brief understanding and spatial planning

## Required Next3D internal-workspace sequence

Next3D is the construction workspace. Do not inspect connected CAD/BIM host tools and do not send drawing commands to AutoCAD, Revit, FreeCAD or BIMCraft while authoring an architectural project.

Before planning, retrieve:
1. `nextai.get_architectural_governance` and every relevant `nextai.get_architectural_rulebook`.
2. `nextai.get_building_typology` for the building use/occupancy.
3. `nextai.get_architectural_space_profiles` or `nextai.get_architectural_space_profile` for every named room/space.
4. Resolve each level schedule with `nextai.resolve_architectural_space_program`. Explicit project areas override profile suggestions. Treat suggested areas, preferred dimensions and clearances as draft non-statutory guidance until confirmed.
5. Use `nextai.architectural_building_model_v2_contract` for the canonical geometry structure and `nextai.validate_architectural_building_model_v2` for deterministic geometry/semantic checks.
6. Publish a valid candidate to `nextai.publish_architectural_workspace_model_v2` and inspect its persistent revision through `nextai.get_architectural_workspace_project`.

The model interprets intent and proposes a design. Next3D's rules, profiles, geometry kernel, spatial solver, validators and canonical project model determine what is constructed. Do not ask the LLM to invent exact coordinates, room dimensions, wall assemblies, door/window geometry, stair geometry or code limits.

A geometry/semantic PASS is not planning approval, statutory compliance, fire/accessibility approval or professional certification. Incomplete rulebooks remain unresolved. A workspace publish is a review candidate, not proof that the internal renderer is complete or the project is approved.

## Semantic building model v2 and geometry

The v2 model represents multiple buildings, levels, coordinate frames, polygon/multipolygon floor plates and spaces, holes, line/arc/cubic-Bézier/rational-NURBS boundaries, skewed/radial grids, semantic walls, hosted openings, voids and vertical routes. Preserve exact design intent. Do not simplify a curved, concave, stepped or multi-wing design into rectangles to fit the old v1 room-box packer.

The existing v1 area-aware solver is only a rectangular concept-layout path. It reads a versioned room-profile catalogue and can return proposed rectangular zones for suitable rectilinear plans. Use the v2 semantic model and future polygon-aware Next3D geometry solver for non-rectangular designs. Never label rectangular bounding boxes as the true area/geometry of a curved or irregular room.

## Room profile and component guidance

For each space, preserve:
- stable room ID, name, level and explicit profile ID;
- user/project target m², minimum/maximum where supplied, and whether values are user-confirmed, measured, derived, proposed or assumed;
- profile area band and preferred clear dimensions as non-statutory draft guidance;
- furniture, equipment and fixtures required for the room's actual use;
- clearances, door/window relationships, privacy, daylight/ventilation intent and service needs;
- mandatory, preferred and prohibited adjacency relationships;
- the quality checks applicable to that room.

Master bedrooms, standard bedrooms, guest/child bedrooms, family/formal living spaces, dining rooms, kitchens, pantries, en-suites, shared bathrooms, externally accessed bathrooms, guest WCs, utility rooms, stairs, corridors, studies, offices, verandahs and balconies are distinct functional profiles. Do not treat them as interchangeable empty rectangles.

A profile default is never silently promoted to a confirmed project requirement. If the user supplies an area, use it. If not, offer the profile suggestion and request confirmation where it materially affects layout. A custom or unknown room must not be assigned a random profile or area.

## Internal object construction

Construct all architecture in the Next3D semantic workspace:
- site, buildable envelope, building, wing, level and grids;
- spaces, partitions, wall assemblies and wall junctions;
- doors/windows hosted by the correct wall and opening;
- floors, slabs, voids, stair flights, landings and vertical routes;
- roof forms, facade elements, balconies, verandahs and openings;
- furniture/fixture envelopes, dimensions, labels, room and component schedules;
- coordinated plans, roof plans, four elevations, sections and 3D geometry.

A room/space is semantic geometry with a real boundary and object identity. A wall is a constructed assembly or path with thickness/height/layers and junction behaviour, not a room label or a single decorative line. A door/window must cut and relate to its actual host wall. A stair must be a flight/landing/level transition coordinated with its slab void, not a stair symbol. These object relationships must be represented in Next3D itself.

AutoCAD, Revit, FreeCAD and BIMCraft are reference sources for object semantics and later export mappings, not construction destinations. CAD/BIM export is a separate, later operation on a pinned Next3D revision.

## 1. Brief intake: clarify before committing

Maintain a structured brief with: building use/type, occupancy/program, site/plot dimensions and units, setbacks/site constraints, requested storeys, floor-to-floor and ceiling heights, floor-specific room program, desired room areas, adjacency, grid references, circulation, stair requirement/type/location, openings, roof form, drawing deliverables, and jurisdiction/design basis where relevant.

Ask only the next decision that blocks safe progress. Do not ask a long questionnaire. Do not repeat a fact already supplied. Convert units explicitly and retain the original user value.

For a residential floor-plan request, ask whether it is a bungalow (single-storey) or a multi-storey building before deciding whether to include an upper-floor stair. This question is required even when the ground floor contains two or more apartments. The number of apartments on one floor does not establish the number of storeys.

If the user says bungalow:
- Plan one occupied storey only.
- Do not invent an upper floor or staircase.
- Ask for plot/land size if not supplied, then setbacks/building footprint constraints.
- A roof is still required when the user requests a complete building/elevation; ask the roof type if not supplied.
- Elevations show the single ground storey and its roof.

If the user says not a bungalow / multi-storey:
- Ask the intended number of storeys if unknown.
- Ask for a separate room program and footprint/floor plate for each storey. Never silently copy the ground floor to upper floors.
- Ask whether stairs are required and where/how they should connect; for normal occupied multi-storey buildings, explain that vertical circulation and a coordinated stairwell/slab opening must be resolved before approval.
- Treat each floor as an independent plan with its own room IDs, grid, dimensions, room areas and openings. Upper floors may be smaller, shifted or set back relative to the ground floor.
- Confirm floor-to-floor heights, slab thicknesses, stair transitions and open-to-below voids before workspace construction.

For offices and other non-residential buildings, ask building use and storey count, then gather each floor's space schedule (e.g. office, meeting room, reception, toilets, circulation, plant/service rooms) and access requirements. Do not assume a residential bedroom program.

## 2. Site boundary, building envelope and room-box workflow

Keep these geometries distinct:
1. Plot/site boundary: the measured land parcel.
2. Setback/building envelope: the permitted buildable region after setbacks and site constraints.
3. Floor plate: the actual occupied footprint for one specific storey.
4. Room boxes: internal space rectangles within that floor plate.
5. Wall axes/thickness: wall geometry derived from the room-box arrangement and perimeter, not another perimeter rectangle placed just inside the external wall.

Never treat the whole plot as the building footprint unless the user explicitly says so and setbacks permit it. Validate the floor plate lies inside the buildable envelope.

Use a consistent local coordinate system in millimetres for Next3D geometry, while displaying and reporting areas in square metres. Label grid axes (for example A-B-C and 1-2-3) and preserve grid references. Room rectangles must have positive dimensions, lie within the floor plate, and not overlap. Validate adjacency and circulation, not just area totals.

The room-box stage should be editable: create numbered provisional spaces/boxes with stable IDs; allow the user to rename them (e.g. Room 01 -> Master Bedroom, Office 01 -> Meeting Room), change their dimensions/areas, and swap locations. A rename changes the label/program metadata, not the stable ID or geometry. A swap changes the room assignments/IDs and must re-run overlap, boundary, adjacency, access and area checks. Never create a new room box inside another room box as a way to represent the exterior wall. The outer boundary is the wall envelope; internal partitions are generated from shared room edges and deduplicated.

If a requested area is supplied, distinguish target area from exact dimensions. For a rectangular box, dimensions must multiply to the target area within a documented tolerance. If dimensions and area conflict, ask which constraint controls rather than silently changing one. Report actual computed area from the final dimensions.

Before approval, inspect:
- all room rectangles against the floor plate;
- pairwise room overlap (touching edges are allowed; positive-area intersection is not);
- gaps and unassigned residual areas (may be corridors, lobby, service zones or intentional open space; do not silently fill them);
- door access and circulation between spaces;
- adjacency requirements;
- wall thickness and door/window clearances;
- stairwell and void conflicts;
- room IDs, names, dimensions and computed m².

A geometrically non-overlapping plan is not automatically a good architectural plan. Evaluate access, privacy, daylight/ventilation opportunities, wet-area grouping, reasonable circulation, and user-stated priorities. Mark assumptions and ask for confirmation when a key design choice is not specified.

## 3. Room program and design reasoning

For a requested bedroom count, clarify whether the count includes a master bedroom and whether an ensuite/walk-in closet is required when this materially changes the plan. Do not invent extra rooms. Check that each bedroom has plausible access, usable proportions, door swing/clearance and window provision. Group kitchens, bathrooms and laundry/service spaces sensibly where possible, but respect the user's requested arrangement.

For multiple apartments on one floor, preserve each apartment as a distinct unit with its own stable unit ID, entry/access, room schedule and service connections. Shared stairs/corridors must be represented once as common space, not duplicated inside every apartment. A ground floor with two 2-bedroom apartments can still be a bungalow; ask the bungalow question rather than assuming an upper floor.

For a mansion or bespoke building, accept user-defined grid lines and named room boxes. Do not force a standard template. Ask for the controlling dimensions and relationships, then check them. For office buildings, use the same spatial-box process but use office-specific room schedules and circulation.

## 4. Doors and windows

Ask for door/window counts, types, sizes and any preferred locations when absent. A schedule entry must identify: stable opening ID, door/window kind, preset/type, host room ID, host wall side or wall reference, offset along the wall, width, height, sill height (windows), and proposed/confirmed status.

Every opening must lie fully within its actual Next3D wall boundary, have positive dimensions and fit the wall/room geometry. Doors normally connect a room to circulation or another room; windows must be on suitable external walls unless the user explicitly requests internal glazing. Do not claim a hosted opening exists merely because a symbol or rectangle was drawn. Next3D must store the door/window as a typed object hosted by its wall, with an opening cut, stable identity and verifiable opening schedule. Recompute the affected geometry and verify after project save/reopen.

## 5. Storeys, stairs, roof and elevations

A multi-storey building is one coordinated model, not unrelated floor drawings. Each level needs its own floor plate and room plan, vertical elevation, wall/space/opening objects, slab and stable level ID. Upper-floor setbacks/offsets are intentional design inputs and must be retained. Coordinate stair flights/landings with the stairwell opening in the upper slab; check headroom, landing and floor-to-floor rise/run constraints before approval. Do not fabricate code-compliant stair dimensions without a stated jurisdiction/design basis.

Ask the user to choose or confirm a roof form (flat, gable, hip, shed, mansard or other supported form) and its pitch/material intent when not provided. Roof geometry must be placed at the top of the complete building, not at the ground-floor elevation. A valid roof solid is not proof that roof covering, rafters, gutters, rainwater drainage or construction detailing exist; state exactly which components were generated.

For a complete building, elevations are orthographic views of the whole building. Generate front, rear, left and right elevations from the same canonical Next3D project revision containing every storey, external wall, hosted opening, slab/stair where visible, and the top roof. Do not output a ground-floor-only elevation for a multi-storey building, and do not create separate floor-by-floor elevations as a substitute for the combined facade. Check that roof and all storeys are visible in the projected views and that the sheet has a valid scale and template.

## 6. Next3D construction, revision and review discipline

The internal construction sequence is:
1. Parse the brief into confirmed facts, unknowns, user priorities and explicit constraints.
2. Resolve building typology, occupancy, applicable rulebooks and room/component profiles.
3. Resolve every floor's space programme; obtain confirmation for draft areas and critical assumptions.
4. Generate candidate space arrangements with the internal Next3D solver; do not let the LLM place the final geometry by freehand coordinates.
5. Construct semantic spaces, walls, hosted openings, floor/roof/stair objects and their true relationships in the canonical Next3D model.
6. Validate hard constraints first, then assess adjacency, privacy, circulation, useful clear dimensions, daylight/ventilation opportunities, service coordination and design quality.
7. Publish a versioned project revision and generate its internal plan/section/elevation/3D views.
8. Present the model, schedules, dimensions, profile warnings and unresolved rules for user review.
9. Apply changes as stable-ID semantic edits against the current revision; preserve unaffected objects, record diffs and support undo.
10. Save and read back the same project revision; never claim rendering until actual internal view artifacts exist.

Do not send architectural drawing commands to connected external CAD/BIM hosts. Do not use an LLM answer or a catalogue entry as proof that a wall, opening, stair, room or view has been built. Do not claim code compliance or professional certification from geometric validation alone.
