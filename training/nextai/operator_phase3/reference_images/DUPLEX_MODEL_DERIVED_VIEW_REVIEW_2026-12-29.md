# Duplex IFC model-derived view review — 2026-12-29

**Status: generated source-inspection candidates only. Not user-approved reference drawings and not training examples.**

## Reproducible generation

- Source repository: [IFC-Bench Duplex project](https://huggingface.co/datasets/ifc-bench/ifc-bench/tree/main/projects/duplex)
- Immutable source revision: `9e47a955e2d394e9a7ab66669ab9d71459e39503`
- IFC sources: architecture `arc.ifc` and combined MEP `mep.ifc`
- Geometry tool: `extract_ifc_candidate_plan_views.py`, IfcOpenShell `0.9.0.post1`
- Source audit + view generation: [CI run 52453497615](https://github.com/28royalpapi/Next3D/actions/runs/52453497615), PASS
- Artifact: [nextai-phase3-duplex-ifc-source-audit, ID 18116832292](https://github.com/28royalpapi/Next3D/actions/runs/52453497615/artifacts/18116832292)

## Generated views and measured output

| Model view | Floor elevation | Successful product meshes | Assigned products | Unique 2D segments | Room labels |
|---|---:|---:|---:|---:|---:|
| Architecture — Level 1 | 0.0 m | 37 | 62 (including 10 spaces) | 856 | 10 |
| Architecture — Level 2 | 3.1 m | 45 | 83 (including 10 spaces) | 1,316 | 10 |
| Combined MEP — Level 1 | 0.0 m | 419 | 439 (including 20 aggregated spaces) | 120,265 | — |
| Combined MEP — Level 2 | 3.1 m | 339 | 359 (including 20 aggregated spaces) | 49,085 | — |

The architecture views are horizontal section projections one metre above each storey. They show the repeated twin-house room layout and the named spaces in both units. The extractor now includes `IfcSpace` objects linked to storeys through `IfcRelAggregates`, in addition to directly contained objects. A regression test covers that IFC relationship.

The MEP views currently project all accepted flow-segment, fitting, controller, terminal and energy-conversion geometry onto XY. They are visibly more fragmented and cluttered than the architectural sections. Their segment counts are not a quality score and do not demonstrate complete, connected or correctly classified building services.

## Visual disposition

- **Architecture Level 1/2:** useful for source geometry review and locating named spaces. Because this model represents two twin-house units, several room names repeat. The sections remain model-derived and do not reproduce source-authored 2D linework, dimensions, annotations or construction details.
- **MEP Level 1/2:** retain as diagnostic projections only. They are not clean standalone service drawings and should not be offered as positive visual training inputs.
- **Registration:** matching storey elevations are established from the source IFCs, but exact cross-file XY registration and service-to-room alignment are not certified by the current view generator.

## Current decision

The Duplex IFC collection is now a reproducible two-floor architecture-plus-combined-MEP source model for further inspection. It is **not** admitted as a complete coordinated MEP drawing group because its services are in one combined model, system classification and connectivity still require source inspection, and it does not provide the eight original same-building 2D sheets.

No human visual approval of these generated views, four-host native reconstructions, action-plan reviews or native execution receipts have been captured. Keep `positive_training_eligible=false`.
