# buildingSMART Duplex — preliminary architecture-view inspection

**Date:** 2027-01-01  
**Candidate ID:** `buildingsmart-duplex-architecture-ifc`  
**Decision:** `CANDIDATE_REVIEW_REQUIRED`; `training_allowed=false`  
**Inspection scope:** Assistant visual inspection of the two generated PNGs. This is not independent human approval.

## Source provenance

- Source repository: [buildingSMART Community Sample Test Files](https://github.com/buildingsmart-community/Community-Sample-Test-Files)
- Immutable source revision: `7ddf57a201f88a0c213d5322b02ed15e94a60a40`
- Architecture IFC: `IFC 2.3.0.1 (IFC 2x3)/Duplex Apartment/Duplex_A_20110907.ifc`
- Source size: 2,380,763 bytes
- Source SHA-256: `b347a2c8aa8fff6db896a4417a9c50c22ac0ccd7c5cfc22b99b8d29336c606ed`
- Declared licence: CC BY 4.0. Required attribution: BSI (2020) Duplex Apartment Test Files, buildingSMART International. (C) original authors, CC BY 4.0.
- Exact-file licence evidence: [Ara3D BIM Open Data NOTICE](https://github.com/ara3d/bim-open-data/blob/main/samples/public/NOTICE.md) and [buildingSMART sample repository README at the pinned revision](https://github.com/buildingsmart-community/Community-Sample-Test-Files/blob/7ddf57a201f88a0c213d5322b02ed15e94a60a40/README.md).

The source audit [run 53118603000](https://github.com/28royalpapi/Next3D/actions/runs/53118603000) verified the original four IFC file hashes and parsed the four models. Its architecture model contains Level 1 at 0.000 m, Level 2 at 3.100 m and Roof at 6.000 m; it reports 21 IfcSpace objects, 57 wall entities (1 IfcWall plus 56 IfcWallStandardCase), 14 IfcDoor, 24 IfcWindow and 2 IfcStair/IfcStairFlight objects.

## Rendered architecture projections

The discipline-view workflow [run 53118603012](https://github.com/28royalpapi/Next3D/actions/runs/53118603012) generated two model-derived diagnostic PNGs. These are projections from the IFC geometry, not source-authored 2D drawings.

| Level | Elevation | Image dimensions | Segments | Geometry successes | Assigned products | PNG SHA-256 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Level 1 | 0.000 m | 2520 × 1800 | 856 | 37 | 103 | `a1c4de3aa76b1f89ccae1f6d43fdb942ec157c458b1e14e64588c3f802fa2622` |
| Level 2 | 3.100 m | 2520 × 1800 | 1316 | 45 | 103 | `5bed54be1e14b1716bcbf6eeb2887d8a7f700274b6a1ea49b9b76e978cf3c8b5` |

## Visual findings

Both images show line-based wall geometry and room labels. Level 1 labels include living room, kitchen, foyer, bathrooms and a stair space. Level 2 labels include bedrooms, bathrooms, utility rooms and hallways. The storey axes/elevations provide useful source-model geometry context.

However:

1. These are sparse IFC projections, not dimensioned architectural sheets. No readable dimension strings or conventional dimension annotations are present.
2. Door and window objects are counted in the IFC, but conventional 2D opening symbols and door-swing arcs are not clearly rendered in these PNGs.
3. The stair appears as a labelled region; the PNG alone does not expose a complete, annotated dog-leg/half-turn stair drawing, even though the IFC contains stair objects.
4. The images explicitly identify themselves as model-derived review views, not construction drawings.

## Admission decision

**Keep this source as a geometry cross-check and multi-storey IFC interpretation candidate only. Do not admit these PNGs as positive standalone raster-to-vector training examples.**

Before training use, the project still needs independent human review, verified IFC-to-image object and coordinate correspondence, a richer view renderer or genuine source-authored floor-plan sheets, and separate reviewed AutoCAD, Revit, FreeCAD and BIMCraft action plans. This is one source-building group, not a meaningful fraction of the 750-building-group target. The attribution and CC BY 4.0 obligations must travel with any redistributed derivative asset.

No source file is approved for training by this inspection. No architecture dataset or model weights were produced by this workflow.
