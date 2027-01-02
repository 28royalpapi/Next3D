---
name: architectural-geometry-and-topology
description: Preserve and reason about complex architectural geometry, polygonal room boundaries, curved walls, rotated grids, topology, coordinate frames, multi-building sites and geometry constraints before selecting live native CAD/BIM tools.
tags: [architecture, polygon, polygonal, irregular, concave, convex, curve, curved wall, spline, arc, topology, geometry, non-orthogonal, rotated grid, radial grid, atrium, void, split level, multi-wing, campus, freeform, free-form]
aliases: [complex architectural geometry, irregular floor plan, freeform architecture, curved facade, non-rectangular floor plan, geometry and topology]
---

# Architectural geometry and topology

## Authority and execution sequence

Use this skill with Next3D's installed architectural governance. Retrieve the architectural governance resource, applicable AR rulebooks and the project building typology before proposing geometry. Discover the active host's exact live tool IDs and JSON schemas; use only those current descriptors. This skill does not create a tool, guarantee that a host supports a feature, or grant permission to mutate a native document.

The reasoning model proposes structured geometry intent. The shared model owns object identity and relationships. A geometry kernel/solver validates exact geometry. The active host adapter creates native objects after approval. Native read-back is the authoritative evidence for the resulting host model.

## Geometry families that the project model must represent

Do not assume every architectural boundary is axis-aligned or rectangular. The target model must support:

- Simple and compound polygons, including concave boundaries and explicitly typed interior rings/holes.
- Multiple disconnected components and multipolygons where the design explicitly contains separate regions.
- Lines, arcs, circular segments, splines and NURBS curves/surfaces where supported by the geometry kernel and host.
- Mixed straight/curved boundaries, curved facades, rounded corners and complex wall junctions.
- Orthogonal, rotated, skewed, radial, polar, adaptive and multiple local grid systems.
- Multiple coordinate frames, building-local and site coordinates, georeferencing and explicit transforms.
- Stepped, sloped, split-level, cantilevered-as-intent, offset and rotated floor plates.
- Atria, double-height spaces, shafts, stair voids, light wells, courtyards, canopies and open-to-below regions.
- Multiple blocks, wings, towers and buildings on one large site, with independent object identities and shared site coordinates.

These are target capabilities, not a claim that every v1 contract or native host currently accepts them.

## Semantic v2 geometry types

The v2 schema and validator support polygon and multipolygon components, holes, line/arc/cubic-Bezier/rational-NURBS boundary segments, site/building/level coordinate frames, skewed and radial grids, semantic spaces, walls, hosted openings, voids and vertical routes. Declare `geometry_tolerance_mm`; curved areas are calculated from tolerance-based curve flattening, not represented as exact analytic area. The read-only MCP tool `nextai.validate_architectural_building_model_v2` runs deterministic geometry/semantic validation in the MCP server; the Python validator remains an independent CI implementation. A geometry PASS does not imply code or professional approval. Native v2 compilation and four-host acceptance remain outstanding.

## Geometry invariants

For every polygon or curve boundary:

1. Store explicit units, coordinate frame, level identity, source and stable object ID.
2. Distinguish exterior rings, interior rings/holes, disconnected regions and voids.
3. Validate finite coordinates, ring closure, self-intersections, duplicate consecutive vertices, zero-length edges, orientation policy and tolerance.
4. Validate polygon containment, shared boundaries, overlaps, gaps, sliver regions and adjacency against the actual geometry.
5. Preserve curves as curves where supported; do not silently replace them with an arbitrary rectangle or low-resolution approximation.
6. Report any discretisation/tessellation tolerance when a downstream host requires approximation.
7. Compute area and perimeter from validated geometry, not from a bounding rectangle.
8. Track topology and adjacency independently of visual proximity.
9. Re-run dependency-neighbour checks when a boundary changes.
10. Reject invalid geometry or retain it as a non-executable review proposal; never send an invalid shape to the native host.

Tolerance profiles must be tied to units, coordinate scale, operation and host. Do not assume that one global numeric tolerance is valid for a one-metre detail and a multi-hectare site.

## Irregular rooms and spatial relationships

A room can be polygonal or curved. Its area must be calculated from the actual boundary and interior voids, not from a rectangular bounding box. Doors, windows and openings must attach to a verified wall/curve segment and preserve their host relation after edits. Room adjacency must be computed from true shared boundary relationships, not label similarity or nearest-centroid guesses.

For a complex room, preserve separate concepts:
- semantic space boundary;
- physical wall construction and wall thickness;
- clear usable internal boundary;
- opening/door connections;
- floor/slab boundary;
- associated voids and shafts.

Do not assume these boundaries are all identical.

## Grid-based geometry

A grid may be rotated, skewed, radial or local to one building wing. Resolve grid references using the named grid's transform, not by treating every grid axis as global X/Y. A reference such as “between grid A and B” must resolve to exactly one project/building/level/grid context. If ambiguous, ask the user to select the grid or object.

## Capability gap behaviour

The current v1 building/floor-plan contract and its room-box validators primarily represent rectangular room allocations. The general geometry-intent schema contains curves and profiles, but that alone does not provide semantic polygonal room topology, wall-host relationships or a full architecture compiler.

Therefore:
- Use the general geometry-intent route only for the geometry types the active host's live catalogue actually supports.
- Do not report a polygonal space as a validated semantic room until the room topology contract accepts it.
- Do not create a fake rectangular room behind a curved or irregular boundary.
- Mark missing geometry/semantic operations as explicit blockers and preserve the original intended geometry.
- Ask for a supported representation or keep the design in review-only state until the universal model and solver implement the required operation.

## Required acceptance cases

The eventual universal architecture model must pass blind cases covering:
- Concave and convex rooms.
- Polygon holes and multiple interior voids.
- Curved room/facade edges and mixed line-arc boundaries.
- Rotated, skewed and radial grids.
- Self-intersection, duplicate edges, sliver and tolerance failures.
- Shared curved walls, opening hosts and adjacency graph updates.
- Split-level and stepped floor plates.
- Large multi-building sites with coordinate transforms.
- Revisions that preserve unaffected object IDs and geometry.
- Cross-host exchange with measured geometric deviation and explicit data-loss reports.

Until these validators, model contracts and native host operations exist, this skill describes the required behaviour but does not claim acceptance.
