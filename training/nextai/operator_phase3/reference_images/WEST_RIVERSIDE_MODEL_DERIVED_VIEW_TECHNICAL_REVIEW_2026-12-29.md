# West Riverside Hospital IFC4 model-derived views — technical review (2026-12-29)

**Overall disposition: useful source-model inspection material; not approved training drawings and not a complete coordinated eight-sheet drawing package.** The eight PNGs were generated from four source IFC models and visually inspected. They are model-derived projections, not original source-authored 2D sheets. All remain `positive_training_eligible=false`.

## Pinned source provenance

- Source project: West Riverside Hospital, IFC-Bench / OpenIFC Model Repository, University of Auckland.
- Immutable source revision: `ebacaf2de71cedd7226897497fcdf8b143c5b66f`.
- Project licence: CC BY 3.0 Unported. Attribution: Solihin, W. *West Riverside Hospital IFC Models*, OpenIFC Model Repository, University of Auckland.
- Four source files were downloaded and SHA-256 verified before geometry extraction:
  - Architecture `arc_ifc4.ifc`: `230afa4d72a59c9ce18cdd9a7bc7c5c3e409a46078de6e14b19741b4cf92cf09`.
  - Mechanical/HVAC `mech_ifc4.ifc`: `04a29bc312fe0b026634ad86390e8b72c1d1c1765255351f787503d3d8ce1c13`.
  - Plumbing `plumb_ifc4.ifc`: `bb53f0eb8f7295e91e0fb6ec6b79a30022a2e0e248714aab6bb1a8930c4793dd`.
  - Electrical `elec_ifc4.ifc`: `8e404c4e4c9085338383a89ae57a3a31ebe96ee406214392a1bf69a6775dcecc`.
- The source audit found common `Level 1` at 0 m and `Level 2` at approximately 6 m in all four models. Matching storey names/elevations do not alone prove shared XY registration or service-to-room coordination.
- Focused extraction workflow: [run 52466116918](https://github.com/28royalpapi/Next3D/actions/runs/52466116918), **PASS**. It completed source hash verification, IFC tests, all eight selected view extractions, image hashing and artifact upload.
- Review artifact: [18120329486](https://github.com/28royalpapi/Next3D/actions/runs/52466116918/artifacts/18120329486).
- Latest focused extraction with world-coordinate bounds: [run 52467258803](https://github.com/28royalpapi/Next3D/actions/runs/52467258803), **PASS**; [artifact 18122313420](https://github.com/28royalpapi/Next3D/actions/runs/52467258803/artifacts/18122313420). It regenerated all eight PNG/SVG views, recomputed image hashes and recorded SI-metre XY bounds.
- The images were rendered from IFC world-coordinate geometry in SI metres. The architecture source required an explicit XY-footprint projection because the initial +1 m horizontal section plane produced no renderable geometry.

## Eight view results and technical visual assessment

| View | Segment count | Successful product meshes / assigned | PNG SHA-256 | Visual disposition |
|---|---:|---:|---|---|
| Architecture — Level 1 (0 m) | 4,877 | 699 / 844 | `b4061d245c039854d7a47340541de52a788fbe06c49c37a6cddf1efdbaa4866` | **Conditional geometry candidate.** Clear overall footprint and many internal partitions. No room names, dimensions, door/window tags, schedules or original sheet annotations. |
| Architecture — Level 2 (6 m) | 3,652 | 548 / 909 | `8c9b4a79fcb6f02aa63f87ab30d35bccbf71177c4e943a44bce4e6c058179f91` | **Conditional geometry candidate.** Recognisable upper-level footprint and many partitions. Some geometry is skipped; no space labels, dimensions or original drawing annotations. |
| HVAC — Level 1 | 16,099 | 2,147 / 2,684 | `4f5006d9a12973956dc59e1b92115dd0c9762cac13eb8f26c0edfd9707719e19` | **Conditional, discipline-specific geometry candidate.** Visible branching and distributed routing. It lacks architecture underlay, readable service tags, sizes, schedules and system identifiers in the rendered view. |
| HVAC — Level 2 | 8,481 | 1,013 / 1,294 | `42de5c43ec05960471309918f6575ac797fc044603d47e1a603e1295002209ed` | **Weak standalone visual.** Much sparser and more fragmented than Level 1; many isolated components and short segments. Not a complete service plan. |
| Plumbing — Level 1 | 4,669 | 558 / 588 | `06bcb68b1c91369f55c91f0ee7836a364c04a712d958d62277f9587e28612950` | **Reject as standalone floor-plan visual.** Most of the floorplate is blank, with a few isolated vertical clusters and small segments. Insufficient context to interpret a complete plumbing layout. |
| Plumbing — Level 2 | 10,576 | 1,269 / 1,299 | `0ee4323e23bc0882441c26f6ff66d36d7a47d5ef21b1ff6179eea1670fd92fda` | **Reject as standalone floor-plan visual.** Several disconnected local pipe groups with no room/background context or drawing annotations; not an interpretable whole-floor plan. |
| Electrical — Level 1 | 4,389 | 389 / 756 | `c09e59bca6680b92621eb96da289fa73285576d72017b4c3a6047cf1b904eaa5` | **Weak device-layout candidate only.** Many distributed device/light-like symbols, but the projection does not show a clear circuit-routing network, tags, panel schedules or readable circuit identifiers. |
| Electrical — Level 2 | 2,169 | 374 / 573 | `da658278d56c212487a5e8b28dd1b829f89bc08a0bfc0438b227d1090585fe21` | **Weak device-layout candidate only.** Similar symbol/device distribution with no circuit topology, annotations, panel schedule or clear room context. |

## Interpretation and limits

1. Architecture views are useful only for broad footprint and partition-topology interpretation. The extracted model contains no observed `IfcSpace` entities, so the current output cannot teach dependable room naming or room semantics.
2. HVAC Level 1 is the strongest MEP projection. HVAC Level 2 is substantially sparser. Neither is a source-authored plan or a validated service design.
3. Plumbing is not suitable as a whole-floor visual input in its present projection. Electrical is a distribution of devices/fixtures, not a readable wiring/circuit plan.
4. Projection segment counts and successful tessellation counts measure extraction, not visual quality, system connectivity, engineering completeness or code compliance.
5. The eight selected views are derived from the same hospital model family, but this does not automatically make them eight coordinated drawing sheets. No original 2D sheet annotations, dimension chains, room schedules or authored discipline linework are present.
6. The latest focused extractor records model-world XY bounds in SI metres. Architecture Level 1: [-12.272474, 47.145571, 87.576191, 140.336649]; Level 2: [-12.272380, 44.781040, 87.576278, 140.301463]. HVAC Level 1: [-10.182286, 56.699130, 82.620116, 136.758867]; Level 2: [-8.761509, 54.704846, 82.243385, 136.601681]. Electrical Level 1: [-9.723058, 52.352936, 82.788749, 138.731007]; Level 2: [-9.367799, 55.727901, 85.520714, 137.789178]. Plumbing Level 1: [6.815268, 62.430669, 83.804227, 119.163340]; Level 2: [-0.370652, 55.893816, 84.107639, 121.164448]. All service extents sit within or close to the architecture extents and share comparable world-coordinate magnitudes, which is **consistent with a common XY frame**. This is a bounding-extent check, not proof that each service element is spatially registered to the intended room/wall or that the systems are coordinated. The absence of IfcSpace entities prevents a dependable room-identity overlay.
7. All images remain diagnostic/review candidates. No user visual approval, human engineering review, host-specific action-plan approval or native host reconstruction is implied.

## Recommended admission

- Keep both architecture images as conditional geometry-study candidates only, subject to cross-model frame alignment and human visual approval.
- Keep HVAC Level 1 as a conditional system-geometry candidate; do not promote HVAC Level 2 to a whole-floor service-plan target without a more informative view or context.
- Exclude both plumbing projections from positive visual planning targets in their current form.
- Do not train electrical plan interpretation from these images as if they contain wiring circuits. They may only support a limited device-location interpretation task after a reviewer approves that narrower scope.
- Do not use this candidate to satisfy the eight authored same-building MEP drawing-sheet rule. It has no source-authored sheets and the current derived visuals are incomplete for plumbing and electrical.
- If later used for limited planning supervision, author separate host-specific plans from the verified source IFC model and actual target-host capabilities. A projection image must not be made to imply dimensions or tool parameters that it does not visibly contain.

**Review authoring status:** AI-assisted visual/technical review for triage. Human approval and engineering review are still pending. **Training eligibility remains false.**


## Architecture-context overlay review — 29 December 2026

The service IFC geometry was rendered again over its same-storey architecture footprint as a separate diagnostic view. The original single-discipline projections remain in the artifact; the new overlay images are additive and carry both the MEP source hash and architecture context hash. They are still model-derived review images, not authored drawings.

- Focused overlay workflow: [52468911898](https://github.com/28royalpapi/Next3D/actions/runs/52468911898), **PASS**.
- Artifact: [18123231232](https://github.com/28royalpapi/Next3D/actions/runs/52468911898/artifacts/18123231232), archive digest `c8d2879de8d9f3e4fb5911db51455bbef9c8a29992b57eecfeacac76a9fb7162`.
- Eight standalone level views were regenerated and hashed; six additional service-with-architecture-context overlays were rendered. All eight source files were hash-verified again.
- The endpoint-in-architecture-bounding-box diagnostic returned 1.0 for all six service views. This means the sampled segment endpoints fall within the rectangular bounds of the architecture projection (with the configured 1.0 m tolerance); it is **not** a polygon-intersection test, point-to-wall registration test or engineering coordination certificate.

### Latest standalone and contextual image hashes

| View | Standalone PNG SHA-256 | Architecture-context overlay PNG SHA-256 | Visual result |
|---|---|---|---|
| Architecture — Level 1 | `dddc0ffdc5878caee5e00fdab9ceee45ae60d61deb71869fd8fd38fdeacd3617` | — | Conditional footprint/partition geometry only. |
| Architecture — Level 2 | `f8572e8cb356536e61e258cdb1d38204698f859d637d1ce6ed78ad0cf1f74909` | — | Conditional footprint/partition geometry only. |
| HVAC — Level 1 | `bf38bba5ab1ba1788d08c33b2d7899a34566eb312a652e59a9f26c3e3fcddd58` | `c650d64b504bd2306eb8b19aae6d93052f5e249f8be41cb21728af07682e4fac` | **Best service candidate.** Underlay makes distributed duct routing substantially easier to interpret against the floorplate and partitions. Still no readable sizes, tags, system names or schedules. |
| HVAC — Level 2 | `0eae7e91a9549f9e25b863093ded358e8fded1a0316281f023aecf25f68b2824` | `3860b794d82eb89be4a86b257f5e7a52667280556d66bdbc2809f50a1484f4bb` | Still sparse and fragmented; the underlay provides context but does not make this a usable whole-floor HVAC plan. |
| Plumbing — Level 1 | `71a37b6bc48ecf80a6db5a7bc777aae7f226e772b17b0033a560c80c51739335` | `cbfb1b8130eb117ba1ce197e16904f7cf800909493f2c0c362568fe05818c607` | Still only a small local cluster in a large floorplate; **exclude as a whole-floor plumbing visual**. |
| Plumbing — Level 2 | `fa94fd3c9aac7f60c9aaeaa555a1d2fae4cc61844b5c55943c1a9d6a6642fc21` | `e7baba641ce63297d5a420c417a94d9cf233aee6b345570ccbba2173dd3a4a36` | Some local pipe runs can be located within the footprint, but large areas remain blank and systems/fixtures are not fully interpretable; **exclude as a whole-floor plumbing visual**. |
| Electrical — Level 1 | `0a888cf1e3f6b8f2bb20fae8a5f8047b1c1a8b71a361fb064b591aff4ba64f7e` | `de69f8255ee531c4f8843fef104c2ada460e541326d27943a6074b1d94278dde` | The underlay clarifies where device-like symbols sit in the floorplate. Keep only as a **limited device-location candidate**, not circuit/wiring-plan supervision. |
| Electrical — Level 2 | `5a4715bd9621ebd2c5798b35af0176b2d1905bfaccc6157e6afb6c7c5433d860` | `8e9d8eb1c1abca0a2b1e29f56cd76dce2e800a8095098111654f171bee74791a` | Same limitation: device/fixture locations gain architectural context, but there is no readable circuit topology, panel schedule or wiring route; not a circuit-plan target. |

### Final disposition after overlay inspection

- **Conditional visual candidates:** architecture Level 1/2 (broad geometry only), HVAC Level 1 (service routing geometry), electrical Level 1/2 only for a narrowly scoped device-location task after explicit approval.
- **Not suitable as whole-floor plan targets:** HVAC Level 2, plumbing Level 1/2, and electrical circuit/wiring interpretation.
- The overlay does not establish source-authored dimensions, room identities, circuit paths or connected-service correctness. No `IfcSpace` room objects were observed in the reviewed source files.
- The West Riverside source still does not provide eight original, dimensioned, source-authored 2D architecture/electrical/HVAC/plumbing sheets. It must not be admitted as a complete coordinated MEP group under the current eight-sheet rule.
- All 14 rendered images (eight standalones and six context overlays) remain `positive_training_eligible=false`. No user visual approval, human engineering review, host-specific action-plan review or native host reconstruction is implied.

The review contact sheet for the six overlays is provided separately for visual inspection. This is an AI-assisted technical triage, not a human design sign-off.

## IFC-system-filtered MEP diagnostic views — 30 December 2026

The original four-model IFC4 source audit and broad eight-view workflow were extended with **exact, registry-pinned IFC system selections**. This is a supplementary diagnostic extraction. It does not replace the broad discipline views, does not create authored sheets, and does not change the source admission decision.

- Strict system-view workflow: [52731632998](https://github.com/28royalpapi/Next3D/actions/runs/52731632998) — **success**.
- Job: `163202363455`.
- Artifact: [18233108236](https://github.com/28royalpapi/Next3D/actions/runs/52731632998/artifacts/18233108236) (`nextai-phase3-west-riverside-four-discipline-review`, 12,287,569 bytes).
- The extractor and exact-system tests passed before the four pinned IFC4 files were opened and byte-hash verified.
- The strict workflow verified all five configured STEP IDs are present in the report, at least one selected system produces geometry, each system view is pending human review and not training eligible, and the system connectivity caveat remains explicit.
- Output report: `views/view-extraction-report.json`.
- Report status: `MODEL_DERIVED_VIEWS_GENERATED_REVIEW_REQUIRED`.
- Broad discipline views: 8.
- Selected system/storey records: 10.
- System/storey records with renderable geometry: 8.
- Report-wide `positive_training_eligible`: **false**.

### Exact system selection and report metrics

The source registry contains the following exact IFC STEP IDs, not fuzzy name searches:

| Source IFC | STEP ID | IFC system | Level | System members | MEP members contained on level | Port-port relationships | Port-to-element relationships | Projected segments | Disposition |
|---|---:|---|---|---:|---:|---:|---:|---:|---|
| Mechanical | 2042895 | SA / Supply Air | Level 1 | 5,331 | 203 | 1,776 | 3,552 | 1,571 | Rendered, review-only |
| Mechanical | 2042895 | SA / Supply Air | Level 2 | 5,331 | 223 | 1,776 | 3,552 | 1,669 | Rendered, review-only |
| Mechanical | 2073318 | RA 52 / Return Air | Level 1 | 1,102 | 87 | 368 | 736 | 308 | Rendered, review-only |
| Mechanical | 2073318 | RA 52 / Return Air | Level 2 | 1,102 | 60 | 368 | 736 | 258 | Rendered, review-only |
| Plumbing | 681143 | Domestic Cold Water 3 | Level 1 | 2,065 | 1 | 688 | 1,376 | 10 | Rendered, highly sparse |
| Plumbing | 681143 | Domestic Cold Water 3 | Level 2 | 2,065 | 36 | 688 | 1,376 | 370 | Rendered, partial |
| Plumbing | 689533 | Sanitary 26 | Level 1 | 2,162 | 1 | 723 | 1,446 | 15 | Rendered, highly sparse |
| Plumbing | 689533 | Sanitary 26 | Level 2 | 2,162 | 111 | 723 | 1,446 | 890 | Rendered, partial |
| Electrical | 130026 | System 32 (light-fixture group) | Level 1 | 71 | 0 | 0 | 0 | 0 | No members on this level |
| Electrical | 130026 | System 32 (light-fixture group) | Level 2 | 71 | 0 | 0 | 0 | 0 | No members on this level |

**Important graph interpretation:** the relationship values above are counts of IFC `IfcRelConnectsPorts` and `IfcRelConnectsPortToElement` relationships among members of the selected IFC group. The extractor also writes union-find graph node/edge/component diagnostics and largest-component size. These are source-data topology diagnostics only. They do not prove hydraulic or airflow continuity, correct direction, branch completeness, service-to-equipment assignment, capacity, balancing, circuit continuity, clash clearance or engineering compliance.

### Visual inspection of the generated system-only and architecture-context PNGs

The standalone system views and their architecture-context overlays were inspected after the artifact was downloaded.

- **SA / Supply Air (2042895):** Level 1 contains identifiable distributed duct runs and fittings across two broad parts of the floorplate. Level 2 is much more fragmented, with many isolated markers and short fragments. It remains a partial geometry candidate, not a whole-floor HVAC drawing.
- **RA 52 / Return Air (2073318):** Level 1 shows several localized duct runs with bends. Level 2 is sparse and fragmented, mostly isolated duct/fitting symbols. The source group name and IFC relationships do not make the Level 2 projection a complete return-air plan.
- **Domestic Cold Water 3 (681143):** Level 1 has only one MEP product projected on the target storey; its 10 segments form a single isolated small loop-like shape, not a usable floor-wide water route. Level 2 shows a longer trunk-like run with several drops, but the view has no readable fixture/room labels or hydraulic data and covers only part of the floorplate.
- **Sanitary 26 (689533):** Level 1 likewise has one MEP product and 15 projected segments forming a small isolated loop-like shape. Level 2 is more informative: a long horizontal route with several vertical branches is visible, but it is still a partial model-derived route without fixture/room semantics, drainage slopes, invert levels or a verified whole-floor connection map.
- **Electrical system 32 (130026):** the selected group has 71 members in the source IFC, but none of those members is contained on the two selected storeys and the group exposes zero distribution ports/port relationships. No electrical system view was invented. This source selection is a light-fixture group, not a cable/conduit/circuit route.

### Admission decision after system-specific extraction

The extractor materially improves traceability: it can isolate a named IFC group and report exact per-storey membership and its IFC relationship diagnostics. It does **not** solve the core visual/data-quality gap by itself.

- The eight broad discipline projections remain review candidates with the earlier limitations.
- Four mechanical system/storey views (SA and RA 52 across two levels) render; the SA Level 1 and RA Level 1 images are the most interpretable, while Level 2 views remain sparse.
- Four plumbing system/storey records render, but the two Level 1 records are single-object fragments and Level 2 routes are partial, not whole-floor service plans.
- The electrical STEP group has no Level 1/Level 2 members, so no circuit/schematic visual is available from this selected group.
- The source still has no eight source-authored, dimensioned architecture/electrical/HVAC/plumbing sheets. Model-derived system geometry is not a substitute.
- All 10 system records explicitly retain `training_eligible=false` and `PENDING_HUMAN_VISUAL_REVIEW`. **No system view has been human-approved or admitted to train/validation/test.**
- The source-level status remains `NOT_ADMITTED_REFERENCE_MODEL_ONLY`. Rights/attribution, level/coordinate verification, independent human engineering review and actual four-host reconstruction/action plans remain outstanding.
