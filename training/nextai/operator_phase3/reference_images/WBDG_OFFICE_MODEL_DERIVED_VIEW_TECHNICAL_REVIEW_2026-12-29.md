# WBDG two-storey office — Phase 3 source and view review

**Review date:** 2026-12-29  
**Evidence type:** AI-assisted technical source/view review. Not user approval, human engineering approval, native execution, or a construction drawing set.  
**Candidate:** `ifc-bench-wbdg-office-two-storey-architecture-mep`  
**Pinned IFC-Bench revision:** `2cf7ed638dda9e2e5ab8ffbf235d66c938ad6bc1`

## Source and reuse terms

The WBDG source package contains `arc.ifc`, `mep.ifc`, and `str.ifc` for one two-storey office building. The project-specific `license.txt` repeats the WBDG Common BIM Files reuse terms: copying, distribution, display, use and derivative works, including for-profit use, are permitted when the source is properly cited whenever the models are presented. These are permissive attribution-only terms, not a Creative Commons licence. The project-specific file also cautions that IFC-Bench holds no separate grant from the original publisher.

Required source citation: U.S. Army Corps of Engineers ERDC-CERL and buildingSMART alliance (2011), *Common Building Information Model Files: Office Building (2011-09-14 IFC 2x3 Coordination MVD)*, National Institute of Building Sciences / WBDG.

## Source audit

Pinned source audit [workflow 52505920606](https://github.com/28royalpapi/Next3D/actions/runs/52505920606) completed PASS and uploaded artifact [18136793805](https://github.com/28royalpapi/Next3D/actions/runs/52505920606/artifacts/18136793805).

| Model | Bytes | SHA-256 | IFC | Length unit | Entities |
|---|---:|---|---|---|---:|
| `arc.ifc` | 4,099,293 | `7108485ac8d2856922a83f1353aea8c6eaab60ff393546750bf648200617a544` | IFC2X3 | metre | 62,930 |
| `mep.ifc` | 41,894,594 | `835263f1a9f84663e19b2d1a73420a09919293d7932a3a514d1fa26ede3dcc1e` | IFC2X3 | metre | 702,618 |
| `str.ifc` | 11,067,475 | `3286777da15bac8a5b2bffaa14fd10a34fa72cbdfbabc8b072c05737f4c280cb` | IFC2X3 | metre | 184,489 |

Architecture and MEP both contain Level 1 at 0.000 m, Level 2 at 4.267221 m and Roof at 7.924821 m. This proves matching named storeys and elevations in the two files, not precise cross-model coordinate registration by itself.

Architecture inventory: 99 IfcSpace, 487 IfcWallStandardCase, 102 IfcDoor, 69 IfcWindow, and 2 IfcStair. Both selected levels contain substantial wall/door/window/space elements.

The combined MEP file contains generic flow elements: 1,959 IfcFlowSegment, 2,241 IfcFlowFitting, 12 IfcFlowController, 1 IfcEnergyConversionDevice and 11 IfcFlowMovingDevice. The raw STEP audit found **zero IfcSystem/IfcDistributionSystem groups, zero IfcRelConnectsPorts, zero IfcRelConnectsPortToElement, and zero system-to-building links**. No separate electrical model is present. The generic flow elements cannot be honestly assigned to electrical, HVAC and plumbing plans without additional authoritative source semantics. This source therefore does not satisfy the eight-sheet same-building architecture/electrical/HVAC/plumbing requirement.

## Model-derived visual review

Pinned geometry projection [workflow 52505609323](https://github.com/28royalpapi/Next3D/actions/runs/52505609323) completed PASS and uploaded artifact [18136843788](https://github.com/28royalpapi/Next3D/actions/runs/52505609323/artifacts/18136843788). Report SHA-256: `c85acfefe606f76502842669881a2f14dd40028c34e8e74e465701f183336fbb`.

Four PNGs were inspected:

- `architecture-level-1.png` — readable overall plan, room labels, corridor, perimeter/interior walls, doors, windows and stairs. Conditional architecture-only reference candidate.
- `architecture-level-2.png` — readable upper floor and room/space layout. Conditional architecture-only reference candidate.
- `mep-mep_combined-level-1.png` — many service routes and fittings, but dense and unclassified. Exclude as a discipline-specific training plan.
- `mep-mep_combined-level-2.png` — dense combined routes and fittings, not discipline-separated or sufficiently self-explanatory. Exclude as a discipline-specific training plan.

The images are projections of IFC geometry with model-world coordinates in metres. They are not source-author-authored 2D sheets, do not contain conventional drawing dimensions/scales, and do not prove design correctness or service connectivity.

## Admission disposition

- **Architecture-only:** retain as a candidate for user visual approval and separate human-reviewed host action plans. Do not admit before those reviews.
- **Coordinated MEP:** reject this candidate for the required eight-sheet task family unless a separate source provides same-building electrical, HVAC and plumbing semantics and the missing discipline-specific references.
- **Positive training:** false. No records were created from this source.
- **Native execution:** none claimed.

The original IFC models, SHA-256 values, source object identifiers, model metadata and all generated image hashes are recorded in `reference_source_registry.v1.json`.
