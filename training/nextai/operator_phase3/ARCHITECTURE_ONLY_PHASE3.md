# Phase 3 — Architecture-only drawing operator

This is an isolated continuation of the Qwen3.5-0.8B multimodal Phase 2 adapter. It is not the existing mixed-domain Phase 3 planning run.

## Training scope

- Interpret architectural reference drawings and supplied brief/requirements.
- Preserve a separate coordinate frame for each source sheet; do not merge floor-plan pixel/drawing coordinates without a verified transform.
- Build an explicit building-level catalogue with source-backed level identity and elevation evidence. Attach every wall, room, opening and dimension to one declared level.
- Keep room adjacency and door/window connections within a level. Represent cross-level circulation through staircase IDs with distinct from/to levels. Every stair flight and landing must identify its own source sheet and match its assigned level's coordinate frame.
- Recover external perimeter walls, internal partitions, rooms, openings, door/window host walls and adjacency, stair geometry, dimension evidence, scale status, confidence and unknowns.
- Use geometry contract `nextai.phase3.architectural-geometry.v2`; unknown elevations, scales and inter-sheet transforms must remain explicitly unknown, never guessed.
- Produce ordered, host-specific architectural native action plans for AutoCAD, Revit, FreeCAD and BIMCraft.
- Preserve source geometry. Do not redesign a supplied reference unless explicitly requested.
- Never infer load-bearing status from visual appearance.
- Planning supervision is not evidence of actual host execution.

MEP, mechanical and structural task families are excluded. The model must ask for clarification where a dimension, scale, room boundary, opening relationship or host capability is unknown.

## Registered architecture candidate — buildingSMART Duplex (2027-01-01)

The source register now records `buildingsmart-duplex-architecture-ifc` as candidate 10. The source audit [53118603000](https://github.com/28royalpapi/Next3D/actions/runs/53118603000) verified the immutable buildingSMART Community Sample Test Files revision `7ddf57a201f88a0c213d5322b02ed15e94a60a40` and the original architecture IFC SHA-256 `b347a2c8aa8fff6db896a4417a9c50c22ac0ccd7c5cfc22b99b8d29336c606ed` (2,380,763 bytes). The source notice identifies CC BY 4.0 and requires BSI (2020) attribution. The audited architecture model contains Level 1, Level 2 and Roof storeys, with spaces, walls, doors, windows and stair objects.

The available two floor views are simplified projections rendered from the IFC model, not source-authored dimensioned raster plans. The candidate is therefore explicitly `CANDIDATE_REVIEW_REQUIRED`, `training_allowed=false`, and has no `approved_source_files` entry. It still requires human review of image-to-IFC correspondence and four independent host action plans. One building does not materially satisfy the 750-building target. Do not promote it merely because the IFC bytes and CC BY 4.0 notice are verified.

## Corpus gate

The source register is intentionally closed until individual original drawing files have verified ownership/authority, explicit commercial model-training permission, licence obligations, source version, original file SHA-256, reviewer and exact per-file approval entry.

A source register approval entry must include:
- source ID, approved licence SPDX identifier and evidence URL;
- source project ID and source revision;
- safe relative original source file path;
- original source file SHA-256;
- required attribution text and review record.

Every training record must match one approved entry exactly. A dataset cannot approve itself by editing its own copied rights register. The validator compares the dataset register byte-for-byte with the repository register.

The corpus target is 2,400 training, 300 validation and 300 held-out records. Each record group is one building/reference bundle paired across all four hosts. Thus the target is 600/75/75 source-building groups. A building or its duplicate image may not cross splits.

The manifest builder requires the full target and independently validates all records. It will not create a PASS manifest from an incomplete corpus.

## Files

- \`architecture_operator_profile.v1.json\`: separate architecture-only training profile.
- \`architecture_reference_source_register.v1.json\`: source and licence register; currently no source file is approved.
- \`architecture_operator_dataset.py\`: semantic geometry, exact source rights/hash and four-host/split validation.
- \`prepare_architecture_operator_sft.py\`: architecture-only SFT conversion.
- \`phase3_architecture_kaggle_preflight.py\`: no-submission private Kaggle dataset visibility and integrity check.
- \`../kaggle-operator-phase3-architecture-6000/\`: isolated private T4 notebook; fails closed if the architecture dataset is missing or invalid.

## Readiness

The Qwen3.5-0.8B base has image input support and a Q8 vision projector. The training notebook still performs a real image-conditioned forward/backward smoke test with zero optimizer updates before the first optimizer step.

Target: 6,000 additional optimizer updates from the hash-verified 16,000-step Phase 2 adapter, reaching 22,000 cumulative steps.

Do not run training until:
1. a complete, rights-approved architecture dataset exists;
2. its manifest and original file hashes pass;
3. Kaggle lists and downloads the exact private dataset;
4. the Phase 2 final adapter and lineage verify;
5. the T4 and zero-update multimodal smoke test pass.

The Kaggle preflight workflow never pushes a kernel and never starts GPU work. A blocked result is expected until the rights-approved corpus and private dataset exist.

- The architecture-only SFT converter is isolated in `prepare_architecture_operator_sft_impl.py`; the shared mixed-domain `prepare_action_plan_sft.py` remains pinned to its original immutable contents.


## 2027-01-01 final renderer checkpoint

The buildingSMART Duplex model-derived architecture diagnostic views were rerendered in portrait format by workflow [53120442700](https://github.com/28royalpapi/Next3D/actions/runs/53120442700). The view titles and provenance footer are now fully visible. Level 1 displays 6 door, 4 window and 2 `IfcStairFlight` geometry-centre markers; Level 2 displays 8 door and 18 window markers with no stair-flight assigned to that level. Room extents remain explicitly labelled IFC bounding boxes, not construction dimensions. The images are diagnostic cross-checks only and remain excluded from positive raster-to-vector training use. Candidate `buildingsmart-duplex-architecture-ifc` remains `CANDIDATE_REVIEW_REQUIRED`, `training_allowed=false`.
