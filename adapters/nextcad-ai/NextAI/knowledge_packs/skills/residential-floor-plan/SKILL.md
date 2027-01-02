---
name: residential-floor-plan
description: Resolve residential room programmes and construct coordinated semantic floor plans, wall assemblies, hosted openings, stairs, floors, elevations and 3D geometry inside the Next3D workspace.
tags: [architecture, residential, house, bedroom, floorplan, bungalow, duplex, room-schedule, walls, doors, windows]
aliases: [three bedroom, 3 bedroom, four bedroom, house plan, bungalow, duplex, maisonette, residential floor plan]
---

# Residential architectural design inside Next3D

## Understand the brief before drawing

A bedroom count is not a complete floor-plan specification. Ask the user the high-value questions that determine the room programme:

- Is it a bungalow or a storey house? How many floors?
- How many bedrooms are master bedrooms?
- How many toilets/bathrooms in total? Which are ensuite, shared, or guest WC?
- One sitting/living room, or a formal sitting room plus a separate family lounge?
- Which additional spaces are needed: dining, kitchen, pantry, store, laundry, study, guest room, prayer room, maid's room, carport?
- What are the plot width and depth, road/access side, north/orientation if known, and desired setbacks?
- Is the deliverable an unscaled adjacency concept, dimensioned schematic, site-fitted layout or coordinated 3D BIM model?

Do not assume one bathroom per bedroom. Do not decide the master-bedroom count or lounge count on the user's behalf. Carry confirmed answers forward and do not repeat questions.

If plot dimensions are missing, offer an unscaled relationship concept only. Room sizes, wall thicknesses, setbacks and circulation widths must be confirmed or explicitly proposed for review; do not silently present defaults as regulations.

## Convert the brief into a room programme

Record each room as a distinct semantic space with:
- stable room mark/ID, name and exact floor/level;
- explicit room profile (master bedroom, standard bedroom, ensuite, shared/external bathroom, guest WC, kitchen, dining, living, study, laundry, store, etc.);
- requested room count and occupant/use requirements;
- user/project target square metres and dimensions with provenance (user-confirmed, measured, derived, proposed, assumed or unknown);
- the profile's suggested area range, preferred proportions and furniture/fixtures as non-statutory guidance;
- clear dimensions and practical furniture/fixture access clearances;
- public/private/service zoning, privacy and adjacency/separation requirements;
- opening/daylight/ventilation/service requirements and any wet-area relationships.

Check the room-count arithmetic. For example, a three-bedroom brief must still distinguish the number of master rooms, ensuite bathrooms, shared bathrooms and guest WC. Do not infer those counts from the phrase "three-bedroom".

## Plan layout before wall construction

1. Establish drawing units, origin, orientation, plot/site envelope and building footprint.
2. Group spaces into public, private and service zones.
3. Arrange the entry, living spaces, bedrooms, wet areas, kitchen and circulation according to the confirmed relationships.
4. Check that the plan fits the envelope and has a coherent circulation route. Identify privacy conflicts, dead ends and overlapping spaces.
5. Obtain approval of the room adjacency/layout plan before committing to detailed geometry.

## Next3D internal construction strategy

Next3D itself creates the architectural model. Do not use a connected application's toolbar or registered tool commands to author the project.

Construct a canonical semantic model in ordered stages:
1. Site boundary, buildable envelope, orientation and coordinate/grid systems.
2. Building footprints, wings, storeys, floor plates and level elevations.
3. User-resolved room programme with profile IDs, area targets and functional requirements.
4. Candidate spaces from the deterministic Next3D spatial solver.
5. Exterior wall assemblies, internal partitions and real wall junctions derived from space boundaries.
6. Hosted doors/windows with exact wall identity, opening cut, swing/handing, clear width and schedule.
7. Floors/slabs, stair flights/landings, connected level transitions and aligned voids.
8. Roof forms, facade elements, balconies/verandahs, furniture/fixtures and service-space reservations.
9. Dimensions, labels, schedules, plans, roof plan, four elevations, sections and 3D views from the same project revision.

A room is a semantic space, not a label inside an empty box. A wall is a real geometry/assembly with thickness, height, layers, junctions and finishes. A door/window is a typed hosted opening which cuts the wall. A stair is a 3D flight/landing/level connection coordinated with the void, not a symbol. Never claim these objects exist until the Next3D project model and internal view/read-back actually contain them.

The profile library supplies draft, non-statutory design guidance. User/project areas override it. If room dimensions, furniture fit, adjacency or access conflict, return an explicit issue and request a decision; do not silently shrink rooms or replace them with a generic layout.

## Schedules and drawings

Create an appropriate room schedule and a wall/opening schedule when supported. Room schedule fields: mark, room name, level, modelled width, modelled length, calculated area, use/occupancy note, value status (confirmed/proposed/measured) and object ID. Wall schedule fields: wall mark, level, type, modelled height, modelled thickness, measured path length, material (only if actually assigned) and object ID.

Create overall dimensions, important room dimensions, labels, sections/elevations and drawing sheets from the canonical Next3D workspace model. Report which values were measured from the actual model and which remain proposed.

## Checks and boundaries

- Verify room counts against the agreed brief.
- Verify room zones fit within the building envelope and do not unintentionally overlap.
- Check circulation/access relationships, openings, level associations and wall/room boundaries from the Next3D workspace model.
- Save and read back the exact Next3D workspace revision; confirm the model and schedule remain linked to stable object IDs.
- Do not claim planning approval, accessibility compliance, fire compliance, structural adequacy or buildability without the relevant site data, jurisdiction, standards and independent checks.


## Export boundary

Only after the Next3D project has been reviewed should an export be prepared. Export is a separate operation from construction and must be tied to a pinned workspace revision. Do not call external CAD/BIM tools to create the project. Report each export format's supported objects, transformed/degraded properties and unsupported features; do not claim universal or lossless compatibility without round-trip evidence.
