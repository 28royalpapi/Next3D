# IFC-Bench multi-building source review — 2026-12-29

**Disposition: source candidates only. None of these model sets is user-approved or admitted to Phase 3 training.**

This review expands the Phase 3 source inventory beyond the incomplete Innerscene 17 × 9 m drawing family. It examines project-specific model cards, project-specific licence files, model paths, byte sizes and immutable Hugging Face LFS object IDs. The exact pinned revisions and file identifiers are stored in `reference_source_registry.v1.json`.

These are **IFC source models**, not original eight-sheet raster drawing bundles. They may provide a path to multi-discipline reference geometry, but only after a reproducible view-extraction process, source-model audit and user visual approval.

## Candidate comparison

| Candidate | Building / scope | Models | Project licence | Size of listed discipline models | Main limitation |
|---|---|---|---|---:|---|
| [DigitalHub](https://huggingface.co/datasets/ifc-bench/ifc-bench/tree/main/projects/digital_hub) | RWTH Aachen office building | Architecture, heating, plumbing, ventilation | MIT | 67,829,367 bytes | Storey coverage and alignment have not been verified from raw IFC files. |
| [Duplex](https://huggingface.co/datasets/ifc-bench/ifc-bench/tree/main/projects/duplex) | Two-storey duplex, two twin houses | Architecture, combined MEP | CC BY 4.0 | 12,785,521 bytes | Combined MEP file; separate electrical/plumbing/heating/ventilation coverage is not established. |
| [Dental clinic](https://huggingface.co/datasets/ifc-bench/ifc-bench/tree/main/projects/dental_clinic) | Two-storey redacted medical/dental clinic | Architecture, combined MEP, structure | CC BY 4.0 | 158,364,746 bytes | MEP systems are combined; no discipline-specific plan coverage has been verified. |
| [West Riverside Hospital](https://huggingface.co/datasets/ifc-bench/ifc-bench/tree/main/projects/west_riverside_hospital) | Multi-storey hospital | Architecture, structure, mechanical, plumbing, electrical, fire alarm, sprinklers; IFC2X3 and IFC4 versions | CC BY 3.0 | 455,337,862 bytes | Different disciplines cover different numbers of levels; no IfcSpace elements exist. |

## Provenance and licence notes

### DigitalHub — office building
The project card identifies four models from one RWTH Aachen University office building: architecture, MEP heating, MEP plumbing and MEP ventilation. The project-specific `license.txt` contains the MIT licence and copyright notice for the 2020 RWTH Aachen University E3D Institute of Energy Efficiency and Sustainable Building. The registry pins each model's object ID. The source model is not yet imported or checked for common floor alignment.

### Duplex — twin houses
The project card describes a two-storey duplex with two twin houses, and lists architecture and MEP models for the same project. Its project-specific licence file states CC BY 4.0 and attributes the test files to BSI (2020), buildingSMART International. The source directory also contains BOQ spreadsheets and product-data PDFs; review their individual provenance before using them as training references. The two IFC models total 12,785,521 bytes.

### Dental clinic
The project card describes a two-storey real clinic with medical, dental, pediatric and imaging suites, with identifying information redacted. It lists architecture, MEP and structure models. The licence file states CC BY 4.0 and attributes the test files to BSI (2020), buildingSMART International. The three model files total 158,364,746 bytes. This is a potential healthcare architecture/MEP reference, not a residential example.

### West Riverside Hospital
The project card and licence file identify the West Riverside Hospital IFC models, donated by Wawan Solihin and hosted by the OpenIFC Model Repository, University of Auckland. The project-specific licence is CC BY 3.0 with attribution; the licence file records confirmation by Professor Robert Amor on 1 April 2026.

The model card reports these different level coverages: architecture 8 levels; mechanical 11; structural 15; plumbing 5; electrical 7; fire alarm 5; sprinklers 5. It provides both IFC2X3 and IFC4 versions. It also explicitly warns that no model contains `IfcSpace` elements, so room semantics cannot be inferred as though room objects were present. This is a strong candidate for systems and schema coverage, but only a common, verified storey subset can be paired across disciplines.

## Candidate priorities for the next source-validation pass

1. **Residential floor-plan reference:** use the existing approved Innerscene A-201/A-202 images as the starting point; the Duplex is the best small two-storey model candidate for a separately sourced twin-house comparison.
2. **Separated services models:** DigitalHub is the smaller candidate with separate heating, plumbing and ventilation IFC files; Sixty5 adds separate electrical and plumbing models but lacks a complete active heating/cooling system.
3. **Large coordination/model-interpretation coverage:** West Riverside provides the broadest declared discipline and IFC-schema range, but its differing level coverage and missing IfcSpace objects need special handling.
4. **Healthcare building coverage:** Dental Clinic provides a second two-storey architecture/MEP/structure source family, subject to raw model inspection.

These priorities are for source review only; they are not training labels or a claim that a source is suitable for every host.

## Mandatory admission gates — still open

- Verify the exact source-file revisions and licences at the pinned references when materializing data. Preserve required attribution.
- Download and hash only the selected model files; do not add hundreds of megabytes of IFC binaries to the Next3D source repository.
- Parse the actual IFC content to check units, spatial containment, storey names/elevations, element geometry, system connectivity and cross-discipline registration.
- Select a common floor subset for each building and record any gaps; do not imply all disciplines cover every architectural floor.
- Generate reference images from the original model using a reproducible, documented native-view extraction process. These are model-derived views, not the original 2D drawing sheets.
- Visually inspect and obtain user approval for the exact images and source scope before using them as training inputs.
- Create drawing-grounded interpretations and separate, independently reviewed action plans for AutoCAD, Revit, FreeCAD and BIMCraft using the actual target-host capability catalogues and exact schema hashes.
- Keep planning supervision separate from execution evidence. Only real host sessions and verified receipts can prove native execution.

**Current result:** five additional IFC-Bench source candidates are now indexed across the Sixty5, DigitalHub, Duplex, Dental Clinic and West Riverside groups. They improve our source options, but do not close the approved-image gap, do not satisfy the eight-sheet 2D MEP requirement by themselves, and do not make the Phase 3 planning dataset ready for Kaggle.


## Raw IFC inspection — 2026-12-29

### Duplex architecture — complete source-file text inspection

The full 1,656,153-byte `arc.ifc` file was read from the pinned IFC-Bench repository revision and parsed for STEP entity records. This is direct source-file evidence, not just a project-card claim.

- Schema: IFC2X3.
- Units: metre, square metre and cubic metre.
- Project/building: one `IfcProject` (`Duplex Apartment`) and one `IfcBuilding`.
- Storeys: `T/FDN` at −1.25 m; `Level 1` at 0.0 m; `Level 2` at 3.1 m; `Roof` at 6.0 m.
- Entity occurrences in the complete file: 21 `IfcSpace`, 56 `IfcWallStandardCase`, 14 `IfcDoor`, 24 `IfcWindow`, 2 `IfcStair`, 21 `IfcSlab`, 1 `IfcRoof`, 8 `IfcBeam`.

This is a promising small two-storey architecture fixture with explicit space, wall, opening and stair entities. It is not user-approved as a visual reference, and it has not been independently reconstructed by any NextAI target host.

### Duplex combined MEP — sampled source inspection

The 11,129,368-byte `mep.ifc` header identifies IFC2X3 and `Autodesk Revit MEP 2011 - 1.0`. The sampled STEP ranges contain `IfcFlowSegment`, `IfcFlowFitting`, `IfcFlowController` and `IfcSpace` records. Only selected ranges were inspected; the complete component inventory, system types, storey coverage and geometry alignment against the architecture model remain unverified. No count derived from those samples is treated as a complete project quantity.

### DigitalHub architecture — sampled source inspection

The first 80,000 bytes of the 9,022,255-byte `arc.ifc` file identify IFC4, Autodesk Revit 2019 (DEU), the `DigitalHUB Liegenschaft` project, the `DigitalHub` building, and metric length/area/volume units. The inspected range contains three storey records: `B01_OKRD` at −3.37 m, `E00_OKRD` at −0.15 m and `E01_OKRD` at 3.75 m, plus 12 `IfcSpace` records. This is a minimum observed inventory from the initial text range, not a complete model parse. The separate heating, plumbing and ventilation models have not yet been raw-parsed.

The exact inspection scope and source object references are also recorded against the relevant entries in `reference_source_registry.v1.json`.

**Important:** none of this inspection creates approved reference images or planning targets. The next admission step remains reproducible model-view extraction, full source-model checks for the selected scope, human visual approval, and separately authored four-host native action plans.


## Complete Duplex IFC audit — CI run 52452363696

The repository now contains a repeatable, dependency-free IFC STEP source auditor at `training/nextai/operator_phase3/audit_ifc_source_models.py`, plus six parser/negative tests and a GitHub Actions job. The job downloaded both full source files from the immutable IFC-Bench revision and generated the report artifact:

- [CI run 52452363696](https://github.com/28royalpapi/Next3D/actions/runs/52452363696) — PASS, including compile, all six tests, complete pinned source download, STEP parse and report upload.
- [Audit report artifact](https://github.com/28royalpapi/Next3D/actions/runs/52452363696/artifacts/18114624431) — if the artifact link is not resolvable, use the CI run's Artifacts section.

### Source-file identities

| Source file | Bytes | SHA-256 | IFC schema | Parsed entities |
|---|---:|---|---|---:|
| `arc.ifc` | 1,656,153 | `707a032566dee8e969a44d95509be46d646440e2443624709f8d3ae2b45f4656` | IFC2X3 | 27,529 |
| `mep.ifc` | 11,129,368 | `285f85de4424416ba6bade121588dbe0ae278fb4fdb0f4b782051cfdc7c92972` | IFC2X3 | 195,586 |

Both declare METRE as the active length unit.

### Cross-file storey mapping and direct containment

| Storey | Elevation | Architecture direct assignments | Combined MEP direct assignments |
|---|---:|---:|---:|
| Foundation (`T/FDN`) | −1.25 m | 14 | no storey record |
| Level 1 | 0.0 m | 52 | 419 |
| Level 2 | 3.1 m | 73 | 339 |
| Roof | 6.0 m | 7 | 1 |

The two files use matching Level 1, Level 2 and Roof elevations within floating-point precision. The architecture file has 21 spaces, 56 standard walls, 14 doors, 24 windows and 2 stairs. The combined MEP file has 427 flow segments, 358 flow fittings, 14 flow controllers and 42 spaces.

**Important limit:** direct IFC containment counts and matching elevations do not certify solid geometry, element alignment, service connectivity or engineering correctness. The MEP content is a single combined MEP export; this audit does not classify it as separate electrical, plumbing and HVAC drawings. It is therefore a much more useful two-storey source candidate, but it does **not** satisfy the eight-sheet coordinated MEP training gate.

The complete source facts and exact hashes are recorded in the candidate's `raw_source_inspection` registry entry. Positive training eligibility remains false pending geometry/visual review, approved extracted views, and independently reviewed host-specific action plans.
