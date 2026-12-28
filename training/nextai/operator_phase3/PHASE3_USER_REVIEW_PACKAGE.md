# NextAI Phase 3 — User Review Package

**Status:** Historical scope package, updated by the 2026-12-28 action-plan training decision below. It is not a Kaggle submission receipt or native-operator acceptance.  
**Branch:** `nextai-phase3-native-reconstruction-operator-20261224`  
**Audited commit before this review-pack update:** `3d6d5b0f90cbf02047ab140cf16446ee35ba887a`



## 2026-12-28 decision: action-plan training is separate from native execution acceptance

The immediate Phase 3 run is **6,000 steps of drawing-to-native-action-plan training**. The user-approved drawings already exist in the repository and will be reused; no further user drawing upload is required for this initial corpus. The model must learn what each sheet shows, read its dimensions/labels/symbols, understand the documented capability and limitations of each host's operations, and prepare an ordered host-specific plan that conforms to the real shared/host builder contracts.

The four user-approved previews are:
- A-201 ground-floor architecture (same 17 x 9 m house as A-202 and E-101).
- A-202 upper-floor architecture (same house).
- E-101 ground-floor electrical/lighting (same house).
- PL-DETAIL generic enlarged kitchen/bath plumbing (separate reference, not the 17 x 9 m house).

The initial action-plan dataset additionally uses the pinned 200/40/50 Swiss Dwellings architectural image pack and the pinned 1,889-record MIT mechanical image pack. The former supports room/access/topology interpretation, but its coordinate units are not established; no metric coordinates are invented. The latter is generated/parametric drawing material from 17 base assembly families and is allocated to AutoCAD and FreeCAD only; it is not native execution evidence or production-certified manufacturing data.

Every plan example is explicitly labelled `NOT_EXECUTED_PLAN_ONLY` and contributes zero native execution sessions. The action-plan training gate checks the actual image assets, operation/tool references, shared schemas, exact source revisions, file hashes, split isolation, four-host coverage and multimodal preflight. It does **not** require four installed desktop applications to have passed first.

The real native connector acceptance remains essential, but it is a separate parallel/release workstream: each of AutoCAD, Revit, FreeCAD and BIMCraft must independently create/edit/undo/save/close/reopen and verify its own native project before the system is accepted as a working operator.

**MEP source limitation:** the present approved sheets do not form the complete eight-sheet same-building architecture + ground/upper electrical + ground/upper HVAC + ground/upper plumbing package. The action-plan training may interpret E-101 and PL-DETAIL separately. It also includes nine CC0 MEP catalogue descriptions as text-only lessons (three HVAC, three electrical and three plumbing); their source DXF/image files are not materialized, so they are not visual examples. It must not claim coordinated whole-building MEP coverage or invent missing sheets.

## What this package is for

Phase 3 is an **operator programme**, not another broad engineering-knowledge course. The target is to make NextAI observe a live CAD/BIM host, identify the real controls and exact native tool schemas, plan, execute, inspect, edit, undo, save, close, reopen and verify.

## The four-host rule

The same original floor-plan/building reference bundle must be independently recreated in:

1. AutoCAD — native editable DWG, using AutoCAD's own commands/API and visible controls.
2. Revit — native semantic RVT/BIM elements using Revit's own API, families and ribbon/tool mappings.
3. FreeCAD — native FCStd objects/workbenches/constraints using FreeCAD's own commands and APIs.
4. BIMCraft — native project objects using the active installation's real live MCP/native commands and schemas.

A completed DWG exported into Revit, FreeCAD or BIMCraft does **not** pass. The source is the same; the action sequence, tool schemas, project file and verification evidence are host-specific.

The same rule applies to the coordinated MEP building packet: ground and upper architectural plans plus separate ground- and upper-floor electrical, HVAC/mechanical-services and plumbing plans all describe the same building. Each of the four hosts must make its own native result. Mechanical component/assembly drawing reconstruction is required in AutoCAD and FreeCAD; Revit and BIMCraft are tested for supported mechanical-services/MEP tools, not falsely treated as machining CAD.

## Image versus non-image tasks

| Phase 3 stage | Engineering reference drawing image? | Required evidence |
|---|---|---|
| Live workspace / ribbon / toolbar / workbench grounding | No | Real active-host screenshot, icon/control locations, live native tool IDs and schemas |
| Architecture reconstruction | Yes | Same source bundle independently rebuilt by all four hosts |
| Same-building electrical / HVAC / plumbing | Yes | Same-building reference sheets and four independent native outputs |
| Mechanical components / assemblies | Yes | Dimensioned drawing references; AutoCAD and FreeCAD outputs |
| Edit / undo / recovery / save / reopen | **No separate drawing image** | Native before/after state, committed edit, actual undo, save-close-reopen receipts |
| Integrated operator run | Yes | Full reference-to-native-output task in each host |

The toolbar screenshot is still required when it is evidence for a visible UI control. It is not an engineering reference image and does not turn an undo trace into an image-reconstruction example.

## Fixed Phase 3 training budget

The target is **exactly 6,000 additional optimizer steps** (not 6,000 commands or 6,000 drawings). The six stage windows remain in `phase3_training_budget.v1.json`. The new action-plan dataset uses equal host-specific architecture plan coverage and host-specific tool/principle lessons; mechanical drawing plans are assigned only to AutoCAD and FreeCAD. The former native-session quotas apply to verified execution-trace mode/release, not this initial action-plan training mode.

Phase 3 must start only from the receipt-verified Phase 2 final adapter at step 10,000 (16,000 cumulative). The planned Phase 3 end is 6,000 additional steps (22,000 cumulative). No Phase 3 Kaggle GPU run has been submitted.

## Separate planning and execution evidence gates

An architecture or coordinated-MEP group is one reference bundle rebuilt separately in all four applications. It produces four independent positive native sessions and four different saved native project hashes, while the sessions share the same source-image hashes and confirmed-requirements hash. A mechanical component/assembly group is rebuilt separately in AutoCAD and FreeCAD only, producing two distinct native sessions and projects.

The proposed minimum group quota for the full 6,000-step run is:

| Split | Architecture groups (4 hosts) | Coordinated MEP groups (4 hosts) | Mechanical part groups (2 hosts) | Total groups | Native sessions |
|---|---:|---:|---:|---:|---:|
| Train | 469 | 281 | 250 | 1,000 | 3,500 |
| Validation | 47 | 28 | 25 | 100 | 350 |
| Held-out test | 47 | 28 | 25 | 100 | 350 |

These are **verified-native-trace quotas for the strict execution evidence path**. They are not required by the initial action-plan training mode and must not be confused with its image-conditioned plan rows. Actual native project outputs, edit/undo and persistence receipts are still required for native-operator release.

For every pair group, the builder and trainer independently recompute:
- the reference-bundle hash from the actual drawing-sheet IDs, kinds, disciplines, levels and image hashes;
- the requirements hash from the explicit confirmed specification and acceptance requirements carried with the reference pairing;
- the host pairing from the SHA-verified native evidence sidecars.

Architecture and MEP groups must contain one successful record from each of the four apps, four distinct native output hashes, four distinct native project formats and separate project lineages. Mechanical component groups must contain one successful record from AutoCAD and one from FreeCAD, with distinct DWG/FCStd outputs. The host version must match that session's live UI catalogue. A converted project or a manifest-only count cannot pass.

For the MEP family, every bundle must contain ground and upper architectural plans, plus ground and upper electrical, HVAC/mechanical-services and plumbing sheets. The four hosts must each pass the specified same-building coordination checks; a host with a missing native function is marked BLOCKED, not silently counted as passed. For mechanical components, only AutoCAD and FreeCAD are required; the same dimensioned image is used in both, and each must create its own DWG or FCStd project.


## Additional image-source audit

The repository also has an apartment-unit image builder (200 train / 40 validation / 50 test from the pinned CC-BY-4.0 Swiss Dwellings source), a 65-part/130-sheet CADSY mechanical builder, a 1,889-conversation/17-base-assembly mechanical reference builder, and a larger synthetic DraftForge builder. The CADSY sheets are generated from STEP and require per-part upstream licence review; the Rokala material is parametric/generated reference material; DraftForge is about 9.58 GB and is not included in the current package.

The source register also lists CC0 standalone references for a two-storey house power plan, generic HVAC office and plant-room drawings, plumbing details/drainage, a two-bedroom apartment plan, and a small IFC apartment. They are useful supporting sheets, but they do **not** currently form one coordinated same-building ground/upper architecture + electrical + HVAC + plumbing packet. The repository source register reports zero verified licensed architectural plan sheets ingested at the audited point. The full asset-by-asset status is in `phase3_reference_asset_inventory.v1.json`.

## What is implemented in the package now

- A reference-pairing validator rejects incomplete architecture/MEP four-host groups and incomplete mechanical AutoCAD/FreeCAD pairs; it checks source-sheet hashes, confirmed requirements, duplicate reference bundles, cross-split image leakage, cross-host output conversion, reused project files/lineages, live host-version binding, per-level MEP coverage and same-building coordination results.
- The trace-to-SFT builder stores the pair identity and confirmed requirements in the hashed native evidence sidecar.
- The trainer re-reads those sidecars, recomputes the pairing, and refuses the 6,000-step run unless the paired-group quotas pass.
- The Kaggle CPU preflight includes the new pairing tests. Kaggle is still only a training environment; actual app sessions must be recorded in Windows installations first.

This is a data-integrity and training-admission gate. It does not itself operate AutoCAD, Revit, FreeCAD or BIMCraft and it does not substitute for real desktop tests.
## Source-material audit and honest limitations

The Phase 3 repository contains four user-approved image previews and reference/source manifests. It also contains builders and pinned source packs:
- Architectural plan images are materialised by a pinned Swiss Dwellings corpus builder.
- Nine CC0 MEP DXF references are listed (three electrical, three HVAC, three plumbing) and rendered to PNG by a builder. They are **not** one coordinated same-building package.
- Mechanical reference images are materialised from a pinned MIT dataset that the builder describes as programmatically generated/parametric variants from 17 STEP families.

The Kaggle notebook materialises the pinned architectural and mechanical image packs, and the action-plan builder copies and hash-verifies the four approved PNGs. Nine CC0 MEP source descriptions are included as text-only planning lessons; their image/DXF bytes are not materialized. The complete coordinated same-building MEP package remains missing; keep the individual sheets separate and do not claim the eight-sheet coverage gate is met. See `phase3_reference_asset_inventory.v1.json`.

## What approval would and would not mean

Approving this package means approving the **scope, four-host rule, fixed step allocation and evidence gates**. It does not mean the trace dataset exists, that all four applications have passed, that the Phase 3 model has been trained, or that NextAI is already a working operator.

## Files to inspect

- `phase3_four_host_reconstruction_contract.v1.json` — exact same-reference / four-native-output contract.
- `phase3_training_budget.v1.json` — 6,000-step schedule and data gates.
- `two_blind_reconstruction_challenges.v1.json` — held-out residential+MEP and mechanical tests.
- `toolbar_action_training_standard.v1.json` — exact live UI/icon-to-tool-schema evidence.
- `phase3_reference_asset_inventory.v1.json` — honest inventory of what source-image material is present and what still must be built.
- `PHASE3_IMPLEMENTATION_AND_RECONSTRUCTION_PLAN.md` — implementation work packages and release criteria.

**Do not submit the action-plan run until the new action-plan dataset builder and validator pass, the Phase 2 final adapter fingerprint is verified, and the Kaggle multimodal preflight succeeds. Do not require the four-host desktop release gate before this training run.**
