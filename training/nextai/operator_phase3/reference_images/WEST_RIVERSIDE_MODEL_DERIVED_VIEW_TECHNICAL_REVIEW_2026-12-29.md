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
