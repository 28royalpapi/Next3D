# Duplex IFC model-derived view — technical visual review (2026-12-29)

**Disposition: architecture views are conditional review candidates; MEP views are rejected for visual training. No view is user-approved or training-eligible yet.**

## Provenance and completed extraction

- Source: IFC-Bench / BSI (2020) Duplex Apartment Test Files, buildingSMART International.
- Immutable source revision: `9e47a955e2d394e9a7ab66669ab9d71459e39503`.
- Licence: CC BY 4.0; attribute BSI (2020), Duplex Apartment Test Files, buildingSMART International.
- IFC audit and model-derived view extraction workflow: [run 52455117035](https://github.com/28royalpapi/Next3D/actions/runs/52455117035), **PASS**.
- Run completed all stages: parser/storey tests, projection tests, pinned IfcOpenShell install, view extraction, full Duplex source audit and separate-discipline DigitalHub source audit.
- Artifact: [ZIP artifact 18116832292](https://github.com/28royalpapi/Next3D/actions/runs/52453497615/artifacts/18116832292), SHA-256 `a64467be05f65dab52fe632b9b3e2dd0b91835fcc79ba942b57f3b74af009ff5`.
- Architecture IFC SHA-256: `707a032566dee8e969a44d95509be46d646440e2443624709f8d3ae2b45f4656`; combined MEP IFC SHA-256: `285f85de4424416ba6bade121588dbe0ae278fb4fdb0f4b782051cfdc7c92972`.
- The complete audit is structural/model provenance. It does not certify building-services connectivity, design correctness or code compliance.

## Visual findings

| View | Output SHA-256 | Technical review |
|---|---|---|
| Architecture — Level 1 (0.000 m) | `b15334579be30bc33d08c8efc114f00d770ff47ee42e3782b8ef3aa8e69888b7` | **Conditional candidate.** The room/wall topology and named spaces are recognizable. It is a 1.0 m horizontal section through the model, not an authored drawing sheet. Some stair geometry failed tessellation; doors, window schedules, swing arcs, dimensions and drawing annotations are not faithfully represented. |
| Architecture — Level 2 (3.100 m) | `f7ea370066b5842aed961de55c8fd82eebec988a37bd6ad6b813a69a51c267cb` | **Conditional candidate.** The mirrored/paired room layout and room labels are recognizable. It is a 1.0 m horizontal section, not an authored drawing. Some windows and other components do not intersect the cut plane; dimensions, door swings and annotation detail are absent. |
| MEP — Level 1 (0.000 m) | `5a05e69b6dfbf1e06389d68c5f3eba29a65a3fbb28f36793a09ebeb421e000de` | **Reject for visual training.** XY projection is sparse/fragmented, with large amounts of isolated geometry and no clear circuit/system labels or readable discipline separation. 120,265 projected segments are not evidence of quality. |
| MEP — Level 2 (3.100 m) | `5bc3c585b0e7eeb6a3147078e82d6fcc17e201b79ad38cd99b9549c899ef475b` | **Reject for visual training.** XY projection is cluttered and contains unrelated/ambiguous outlines with no usable system labels or discipline separation. 49,085 projected segments are not evidence of quality. |

### What may be learned from the architecture candidates

Potentially useful, after user visual approval and independent human review:
- relative room placement and broad room adjacency;
- visible wall and room-boundary topology;
- room labels and the two-level relationship;
- model-derived geometry interpretation when exact coordinates are separately verified against the source IFC.

Do **not** use these views to supervise exact dimension transcription, door/window detailing, stair construction, original drawing conventions, construction annotations or dimensional compliance. The image itself does not contain those source-sheet details.

### MEP disposition

Keep both MEP images in the audit artifact for diagnostics only. Do not include them in a Phase 3 planning image bundle, do not label them as electrical/HVAC/plumbing drawings, and do not use them as the missing same-building eight-sheet package. The source is one combined MEP IFC; the current projection does not establish connected service-system quality.

## Admission state and next action

- All four image outputs remain `positive_training_eligible=false`.
- The two architecture views are `TECHNICALLY_REVIEWED_CONDITIONAL_USER_VISUAL_APPROVAL_REQUIRED`.
- The two MEP views are `TECHNICALLY_REVIEWED_EXCLUDED_FROM_VISUAL_TRAINING`.
- Before any architecture view is used in a reviewed action-plan group, a human reviewer must confirm the image is an acceptable visual representation and independently check geometry/room identity and target-host actions against the pinned source model.
- Do not count the two storey views as four different buildings or multiply them into additional unique reference groups.
- Preserve the original source attribution and the image SHA-256 values above.

This review is an AI-assisted technical inspection record. It is not represented as user approval or a human engineering review.
