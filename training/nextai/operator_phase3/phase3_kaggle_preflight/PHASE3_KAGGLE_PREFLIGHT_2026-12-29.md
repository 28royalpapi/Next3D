# NextAI Phase 3 Kaggle preflight — 29 December 2026

**Result: BLOCKED — Kaggle authentication and static preflight passed; training submission was correctly withheld.**

## Verified preflight run

- Latest GitHub Actions workflow: [52500409589](https://github.com/28royalpapi/Next3D/actions/runs/52500409589)
- Latest PR branch head: `32165674cfc6f0ff1f856f73fda39d9c519ba64a` (the pull-request workflow checked out merge ref `c076a97a10126dde51f60e3a05d0e22b43da1d72`, recorded in its receipt).
- Conclusion: `success` for the preflight workflow (success means the fail-closed decision and receipt were produced, not that training was approved).
- Receipt artifact: [18136340719](https://github.com/28royalpapi/Next3D/actions/runs/52500409589/artifacts/18136340719)
- Artifact SHA-256: `669b8baa9da0e93abadf9adbb267a3afdee1e8173812d58fc1036ce288748833`.
- The earlier completed preflight [52499932961](https://github.com/28royalpapi/Next3D/actions/runs/52499932961) also passed its static and Kaggle-account checks and produced the same eight-blocker decision.
- Receipt status: `BLOCKED`
- Kaggle account verification: `habeeblateef` — `PASS`
- Kernel push attempted: `false`
- GPU training started: `false`

## Exact source and training lineage verified

- Phase 3 notebook immutable source commit: `b017522b976faf98675062cb1a00d1850d2e5fde`
- Phase 3 notebook SHA-256: `3358fbe6975320139e7bff2a398e15a99b2146d138015792ff4a1efe89719b2a`
- Kaggle kernel metadata SHA-256: `6791492c66ae67322cf1137d0d8eddd60a9272d4ac50f9ab7e7e98e90e80bd25`
- Phase 2 provenance SHA-256: `88b3e4a2285f959b10ef572f46ee8bf10a2d68706cbccf44249696b33a7c1486`
- Phase 3 training profile SHA-256: `32bcddd3b8c857e5a55cc8b1f0c2d29468ecb075a1c2203ea3aeaa2ad6b5f333`
- Phase 2 training lineage: 6,000 Phase 1 + 10,000 Phase 2 = 16,000 optimizer updates, with the final adapter/provenance hashes verified.
- Intended Phase 3 training: 6,000 additional optimizer updates; cumulative target 22,000.
- Intended Kaggle machine: private NVIDIA T4 GPU kernel with the verified Phase 2 final-adapter dataset attached.

The notebook is syntactically checked, Kaggle metadata is checked, the immutable code source files are byte-identical to the pinned source commit, and the Phase 2 adapter provenance and its recorded SHA-256 values pass preflight.

## Exact fail-closed dataset and review blockers

The preflight found **zero** reviewed Phase 3 `dataset_manifest.json` files. It therefore did not publish or attach a Phase 3 dataset and rejected kernel submission.

1. `EXPECTED_EXACTLY_ONE_REVIEWED_PHASE3_DATASET_MANIFEST; found 0`
2. `PHASE3_KAGGLE_DATASET_SOURCE_HAS_NOT_BEEN_PUBLISHED_OR_ATTACHED`
3. `NO_FULL_REVIEWED_2_400_298_298_CORPUS_IS_PRESENT_IN_THIS_SUBMISSION_CHECKOUT`
4. `AMATECT_CC_BY_SA_3_0_COMPATIBILITY_NOT_APPROVED`
5. `AMATECT_FOUR_HOST_PLANS_AND_COORDINATE_SEMANTIC_MAPPING_NOT_HUMAN_APPROVED`
6. `NO_COMPLETE_CONTROLLED_REFERENCE_GROUP_HAS_BEEN_ADMITTED`
7. `NO_POSITIVE_NATIVE_TRAINING_RECORDS_HAVE_BEEN_ADMITTED`
8. `SAME_BUILDING_EIGHT_SHEET_COORDINATED_MEP_PACKAGE_IS_INCOMPLETE`

The required splits remain 2,400 training / 298 validation / 298 test records. Phase 3 planning supervision still requires reviewed, source-grounded records and four-host pairing for architecture/coordinated MEP, and AutoCAD/FreeCAD pairing for mechanical tasks. Generated-only/IFC-derived views and review-only drawing candidates cannot be promoted to positive records without the required review and schema evidence.

## Amatect original CAD source materialization — review candidate only

- Source package: Amatect / Jay Osborne, *Farmhouse Drawing Set V-001*; CC BY-SA 3.0.
- Source workflow: [52497913699](https://github.com/28royalpapi/Next3D/actions/runs/52497913699)
- Source artifact: [18134153100](https://github.com/28royalpapi/Next3D/actions/runs/52497913699/artifacts/18134153100)
- Original DWG signature: `AC1027`; SHA-256 `a8a06a5aebf91fd79398b505d299f8becd9e5deee9832603bd813dfc6bd6ab43`.
- Inspection DXF SHA-256: `ed9fd441c86ba971dd006d77dc92e2168f2cb1ca152d9bd24d76216e813357bf`.
- Canonical A1.2/A1.3 vector audit SHA-256: `20b12f9413c9b408e913e5898872a41fd7dbd178f5bc9b0872b0fb4207a43c13`.
- Plan candidate: `training/nextai/operator_phase3/review_queue/AMATECT_FARMHOUSE_V001_FOUR_HOST_ARCHITECTURE_REVIEW.v1.json`.
- Four-host draft: `training/nextai/operator_phase3/reference_images/AMATECT_FARMHOUSE_V001_FOUR_HOST_ACTION_PLAN_DRAFT_2026-12-29.md`.

The DWG-derived schedule records 553 A1.2 and 477 A1.3 source entities and the candidate 32 ft × 16 ft principal footprints. Candidate origins are not user-approved, vector primitives are not semantically classified into wall/room/opening/stair records, the LibreDWG derivative had 317 audit repairs, and the source's CC BY-SA 3.0 compatibility has not been accepted. This is an architecture-only source; it is not the complete coordinated MEP package. It remains explicitly excluded from train/validation/test.

## Decision

Do not push the Phase 3 Kaggle kernel or spend T4 time until the reviewed corpus, source licensing decisions, host-specific human-reviewed plans, complete MEP source coverage, prepared dataset manifest, and Kaggle Phase 3 input dataset all pass. The successful preflight is not a Kaggle training submission and does not claim that the 6,000 Phase 3 optimizer steps have started.
