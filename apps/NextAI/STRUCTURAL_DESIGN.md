# NextAI — structural engineering and construction planning

**Product boundary:** Structural design belongs to the standalone NextAI workspace. Users can begin a structural request there without opening AutoCAD, Revit, FreeCAD or BIMCraft. These four applications remain architectural integrations only in this release.

## Workspace workflow

1. Create/open a NextAI workspace project or import architectural geometry/drawings as read-only source context.
2. Identify building type, levels, grids, structural system, member inventory, spans, supports, openings and load path. Ask for missing evidence rather than guessing.
3. Confirm jurisdiction, authority, exact design-code edition, National Annex/local adoption, load standards, combinations, materials and geotechnical evidence as applicable.
4. Build member-specific requests for global frame, slabs, beams, columns, foundations, stairs, retaining walls and connections.
5. If the user selects an external reasoning provider, show the exact data scope and obtain explicit consent before transmission. Keep returned calculations draft and source-bound.
6. Validate completeness, identity, units, member coverage, effects, check dispositions, reinforcement groups, centre-lines and source hashes.
7. Prepare reviewable structural member/rebar intent, reports and draft sheet registers inside the standalone workspace. No structural actions may be submitted to a native-host execution queue.

## Structural patterns

- Global frame, stability and load path.
- Ground-bearing, suspended, roof, solid, flat, waffle and ribbed slabs.
- Beams, columns, foundations, stairs, retaining walls and connections.
- Reinforcement groups with face, direction, bar mark, diameter, cover, spacing/count, 3D centreline and anchorage/lap details where applicable.
- Foundation and retaining-wall requests require source-hashed geotechnical evidence and engineer-reviewed interpretation.

## Engineering limitations

The current structural contracts validate completeness and provenance; they are not a structural solver or independent code-check engine. The normative method registry currently contains **zero admitted verified method packs**. Therefore the workspace must not claim code-verified numerical design or issue-for-construction approval until exact code editions, clauses/equations, applicability, units/ranges, load factors, calculation traces and independent benchmark examples have been reviewed and admitted. External-model outputs are not ground truth.

## Native application boundary

AutoCAD, Revit, FreeCAD and BIMCraft continue to support the architectural scope already implemented for this release. Native structural member creation, structural drawing mutation and reinforcement/rebar editing are **deferred and unavailable** in all four applications. A host may contribute read-only architectural context; that does not authorize structural mutation. The NextAI MCP structural drawing-intent tool is workspace-only, and BIMCraft's native `rebar_detail` command is rejected before execution.

## 4D construction view

The 4D workflow links draft construction activities, dependencies, crew roles, equipment and explicit user-reported progress to workspace project/member identifiers. Capacity-based resource levelling is deterministic and requires declared capacities. Blender scenes are separate hash-bound presentations, not authoritative structural models, design verification or native CAD/BIM replacements.

## Release acceptance

- Workspace design briefs and source/design-basis hashes are complete and auditable.
- Numerical methods are enabled only for exact code editions with admitted, independently verified method packs.
- External outputs remain draft until independently verified and professionally reviewed.
- Workspace structural intent and schedules are reviewable and clearly marked as non-construction issue.
- Native structural/rebar mutation remains disabled in all four hosts; architecture connector testing and acceptance are tracked separately.
