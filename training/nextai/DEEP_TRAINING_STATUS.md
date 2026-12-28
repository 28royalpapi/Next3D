# NextAI live status update — 16 December 2026

This update supersedes earlier in-progress notes where the latest CI evidence below is newer. It does not mark the full training programme or all native host-version acceptance as complete.

## Website correction
- Public CAD-first website: https://nextai-livid.vercel.app/
- Website source: `website/nextai/index.html` on `nextai-deep-training`.
- The page now shows actual AutoCAD, Revit, FreeCAD, BIMCraft and Tekla Structures software-interface references, a code-rendered FreeCAD + NextAI dock concept, and a system-flow visual for local model → tool registry → host adapter.
- Tekla Structures is labelled an integration target pending validation; the four current native host targets remain AutoCAD, Revit, FreeCAD and BIMCraft.
- Founder credit is exactly “Designed by Yakub Muhammed Olajuwon”.
- The model and installer are not hosted on the website. The 3D viewport and dock are clearly labelled as concept/illustrative UI, not a live host session.

## Application API compile matrix
- AutoCAD 2015–2020 legacy connector API builds: PASS.
- AutoCAD 2021, 2022, 2023 and 2024 now compile separately against their exact versioned SDK packages: PASS.
- AutoCAD 2025 base .NET 8 and Update 1.4+ .NET 10 builds: PASS.
- AutoCAD 2026 through Update 1.1 .NET 8 and Update 1.2+ .NET 10 builds: PASS.
- AutoCAD 2027 .NET 10 build: PASS.
- Revit 2014–2020 legacy API compile jobs: PASS.
- Revit 2021–2027 versioned API compile jobs: PASS, including the .NET 8/.NET 10 runtime combinations.
- AutoCAD 2014 remains outstanding. The first ObjectARX 2014 download attempt returned an unexpectedly small file; a new workflow now tries the 2014 SDK and the Autodesk-documented 2013 SDK compatibility fallback. The new run is queued. This is not yet a 2014 compile pass.
- These are API compile results, not proof of live in-application operation on every installed desktop release. Native per-version acceptance remains outstanding.

Relevant passing exact-year matrix run: GitHub Actions run 49826229305.

## Training continuation
- Verified resume source: the existing Kaggle checkpoint at optimizer step 6,000. The archive includes `checkpoint-6000/trainer_state.json`, optimizer/scheduler state, adapter weights and training configuration.
- A private Kaggle resume dataset was created: `habeeblateef/nextai-qwen-priority-resume-6000-20261216`.
- The notebook now resumes from step 6,000 and targets 12,000 cumulative optimizer steps, with the same 2,048-token sequence length and no model upload to Hugging Face.
- Kaggle accepted the new run and reported `KernelWorkerStatus.RUNNING` on 16 December 2026. GPU quota after submission: 19.08 hours remaining, refreshing 19 December 2026 00:00 UTC.
- This is a continuation segment, not full training. The one-pass estimate remains approximately 28,137 optimizer steps at effective batch 8; additional training beyond 12,000 will still be required, and further epochs/quality acceptance remain outstanding.
- Submission workflow: https://github.com/28royalpapi/Next3D/actions/runs/49826746233
- Kaggle kernel: https://www.kaggle.com/code/habeeblateef/nextai-qwen3-5-cad-bim-priority-training

## Runtime and native FreeCAD validation
- The 6,000-step model-only planning diagnostic passed.
- A clean model-only artifact was produced at 637,657,393 bytes (compressed GitHub artifact); the Windows runtime artifact is 645,661,439 bytes. Neither has been uploaded to the public website.
- The five-operation FreeCADCmd native acceptance is running again against the corrected closed-wire XY-coordinate contract. The previous 4/5 failure was a test expectation mismatch (model returned valid 2D XY points while the test expected 3D points); the macro now requests and compares 2D XY points. Do not mark native acceptance complete until the new run's receipt passes.
- Windows desktop/host-contract workflow run 49826229284 passed; the PowerShell MEP proposal bridge and Python host-contract tests passed. This does not substitute for native acceptance in every CAD application.


# NextAI deep-training status — 16 December 2026

**Current decision: 6,000-step bounded pilot completed; not full-corpus deep training and not yet approved for professional release.** The live NextAI fixes are being validated against the existing checkpoint. Do not confuse a completed Kaggle kernel, a compact GGUF package or a green application build with a full engineering acceptance.

## Verified training run and scope

The read-only Kaggle audit [workflow run 49785823649](https://github.com/28royalpapi/Next3D/actions/runs/49785823649) verified:

- Kernel `habeeblateef/nextai-qwen3-5-cad-bim-priority-training`: **COMPLETE**.
- **6,000 total optimizer steps**, resumed from the saved step-2,300 checkpoint (3,700 new optimizer steps in this run).
- GPU: **NVIDIA Tesla T4**; training loss **0.1056041671509544**; runtime **19,157.9477 seconds**.
- Corpus manifest SHA-256: `a4e730fbfe44c9d91fe8f9c736634b6df862e799a9057eaa09e68b0a27a5676b`.
- Output includes adapter weights, merged 16-bit checkpoint, checkpoint-6000, tokenizer and training/evaluation reports. Kaggle output archive: 1,537,431,545 bytes.
- Post-training export kernel also reports **COMPLETE**.

**Scope correction:** the notebook invokes the training runner with `--pilot`, `MAX_STEPS = 6000`, batch size 1 and gradient accumulation 8 (effective batch 8). The 6,000-step limit is therefore a bounded pilot, not a full pass through the **225,091-row training split**. The preflight guarantees coverage of the priority CAD/BIM curriculum stage; it does not prove that every training row was presented. At effective batch 8, a simple nominal one-pass budget is approximately **28,137 optimizer steps**. This is a planning estimate, not a guarantee under the curriculum sampler. The 6,000-step pilot's nominal presentations are 48,000, not a unique-record coverage count.

At the audit time, Kaggle showed **10.91 GPU hours used and 19.09 GPU hours remaining** out of 30, refreshing on 19 December 2026 at 00:00 UTC. No new training kernel was submitted or restarted by the read-only audit. Do not spend the remaining quota without a checkpoint-continuation plan and a realistic acceptance target.

## 16 December follow-up repairs

Latest follow-up source commits:
- `88e312d`: Draft wire schema now requires an explicit `closed` boolean, preventing ambiguous open/closed outlines.
- `b7d0b16`: the FreeCAD native acceptance now accepts a valid 2D XY origin for Draft rectangles; the native geometry check still verifies Z=0 after execution.
- `3438738`: the two-bedroom alternatives test now preserves the model's room programme but replaces unreliable, overlapping model coordinates with an explicitly reported deterministic host-side layout allocation. The raw model geometry is retained in the receipt for audit. This is a safe geometry post-processor, not proof that the 0.8B model autonomously solves room placement.
- `d6636df` / `1de9165`: regression tests added and corrected for the deterministic layout report and mandatory Draft-wire closure schema.

The deterministic two-bedroom test fixtures use a 12,000 × 18,000 mm envelope, seven unique room cells, a central stair cell, proposed-only dimensions, and two materially different alternatives. The model still must return the exact seven-room programme; its untrusted coordinates are preserved as diagnostic evidence and are not passed through as native geometry.

Latest checks:
- [Model inference diagnostic, run 49795730023](https://github.com/28royalpapi/Next3D/actions/runs/49795730023): running; local runtime and per-turn strict schema checks passed before the model inference step.
- [Compact model export, run 49795729994](https://github.com/28royalpapi/Next3D/actions/runs/49795729994): model-only archive staging passed; Windows runtime repackaging is running.
- [Windows assistant/host contracts, run 49795864268](https://github.com/28royalpapi/Next3D/actions/runs/49795864268): host-contract suite passed; desktop build is running.
- [Legacy API compile matrix, run 49795864231](https://github.com/28royalpapi/Next3D/actions/runs/49795864231): running.

## Current implementation repairs

The active branch is `nextai-deep-training`. The latest application/host implementation under test is commit `11bbad22549df6add23c0b0a8ed5c38ffb12e77c`; the current report update is a documentation-only commit.

- The provider and FreeCAD acceptance harness now use the exact `Live NextCAD context and typed native tools` marker. The native acceptance path can require exactly one operation against the exact live tool schema; ordinary interactive requests can still ask a clarification question.
- Draft line acceptance recognises the actual FreeCAD Draft Wire proxy (`Part::FeaturePython`). The Part box acceptance verifies the default origin on the native object rather than making an optional origin argument mandatory.
- Acceptance diagnostics preserve the raw model response. Provider tests cover strict tool extraction, exact plan cardinality and safe failure when the live tool context is absent.
- The shared Windows CAD/BIM designer prompt now enforces the 40-room cap, unique non-empty room IDs/names, no empty room list, exact `plot_dimensions_mm` (land boundary) and `site_dimensions_mm` (building footprint) fields, and `floor_plan: null` for record-only requests.
- Model-generated room geometry can only be labelled `dimension_status: proposed`; the Windows host schema and validator reject `measured` for generated proposals. The measured label is reserved for verified source/survey geometry.
- The structured apartment-intake smoke test now requires the distinct plot and building-footprint dimensions, three separate two-bedroom units, per-unit bathrooms and WC count, U-shaped central stair, roof, services scope and jurisdiction, while forcing no floor-plan generation during record-only intake.

## Current CI and model evidence

- [Windows assistant and host contracts, run 49788027037](https://github.com/28royalpapi/Next3D/actions/runs/49788027037): **host-contracts PASS; Windows desktop build PASS** on the latest prompt/validator changes.
- [Legacy Autodesk API compile matrix, run 49788026899](https://github.com/28royalpapi/Next3D/actions/runs/49788026899): **13/13 AutoCAD/Revit reference compile jobs PASS**.
- [Handoff contracts, run 49788012784](https://github.com/28royalpapi/Next3D/actions/runs/49788012784): PASS.
- [Latest actual 6,000-step model inference diagnostic, run 49788018112](https://github.com/28royalpapi/Next3D/actions/runs/49788018112): runtime download, runtime-file validation and strict per-turn schema tests have passed; model-generated inference is still running in this status snapshot. The previous diagnostic proved line generation, Part box generation, water-tower planning and strict residential intake, but failed the two-bedroom layout because the model labelled proposed dimensions as measured. The latest schema correction is intended to close that exact gap; do not mark it passed until run 49788018112 returns a passing receipt.
- [Compact model and Windows-runtime packaging, run 49788018093](https://github.com/28royalpapi/Next3D/actions/runs/49788018093): clean compact model-only archive staged and validated; static Windows llama-server packaging was still running in this status snapshot.
- The staged model artifact is a two-file GGUF candidate (Q4_K_M language model plus Q8_0 vision projector), approximately **637.7 MB zipped / 663.2 MB raw model files**. Latest artifacts from run 49788018093: [model archive](https://github.com/28royalpapi/Next3D/actions/runs/49788018093/artifacts/16995535703) and [evaluated compact candidate](https://github.com/28royalpapi/Next3D/actions/runs/49788018093/artifacts/16995560814). This is a compact model candidate, not a complete app/runtime installer or professional-release approval.

## Remaining release blockers — do not mark complete

1. **Actual model inference:** await the current run 49788018112 receipt. The line and Part-box test results, structured intake result, and two-layout geometry/evidence-status checks must all be reviewed from actual model output.
2. **Native FreeCAD execution:** the full FreeCAD GUI/native operation workflow in `.github/workflows/nextai-posttraining-evaluation.yml` remains deliberately disabled with `if: false`. No new 5/5 live native create/edit/save/reopen result has been earned. Do not mark native FreeCAD acceptance complete.
3. **Full-corpus training:** the 6,000-step pilot does not cover the complete training split. Plan and execute a checkpointed continuation with verified step count, data exposure, held-out evaluation and quota guard; the remaining current Kaggle quota does not by itself prove a full pass is feasible in one session.
4. **Hugging Face publication:** `Justin75685/nextai-qwen35-engineering-student` still contains only `.gitattributes`; no model weights are published there and no HF Jobs are active. The GitHub Actions model artifacts are the current downloadable candidate.
5. **Engineering readiness:** a low training loss is not a CAD/BIM accuracy score or engineering sign-off. Professional release still requires native save/reopen evidence, held-out evaluation, code/jurisdiction boundaries and explicit limits on multi-storey, structural, electrical, mechanical and plumbing capabilities.

## Primary evidence

- [Active deep-training branch](https://github.com/28royalpapi/Next3D/tree/nextai-deep-training).
- [Kaggle training receipt and quota audit](https://github.com/28royalpapi/Next3D/actions/runs/49785823649).
- [Latest inference diagnostic](https://github.com/28royalpapi/Next3D/actions/runs/49788018112).
- [Latest Windows host contracts and desktop build](https://github.com/28royalpapi/Next3D/actions/runs/49788027037).
- [Latest compact model/runtime packaging](https://github.com/28royalpapi/Next3D/actions/runs/49788018093).

The earlier 28 November section below is retained as historical evidence only. Its pre-training statements are superseded by the verified 16 December receipt.


---


**Decision: NOT READY to start fine-tuning.** The curriculum breadth is now substantial and independently audited in its standalone form, but the final merged corpus has not passed its exact Qwen tokenizer/leakage gate and the latest native NextCAD/Next BIM acceptance workflow has not completed.

The authoritative finish criteria are in [NATIVE_OPERATION_FINISH_LINE_GATE.md](NATIVE_OPERATION_FINISH_LINE_GATE.md). Earlier dated reports and historical 400-million-token targets are superseded. The current training runner has no project-wide token minimum by default.

## Verified curriculum inventory

| Curriculum layer | Records | Current evidence level |
|---|---:|---|
| NextCAD practical collection | 20,000 | L0 authored scenarios |
| Next BIM practical collection | 20,000 | L0 authored scenarios |
| Engineering disciplines | 20,000 | L0 authored scenarios |
| Complex engineering projects | 20,000 | L0 authored scenarios |
| Native operator/tool selection/recovery | 20,000 | L0 authored scenarios |
| Analytical engineering | 25 families × 10,000 = 250,000 | L0 formula-backed educational calculations |
| BIMCraft capability lessons | 2,150 (215 commands × 10 dimensions) | L0 pinned metadata knowledge |
| NextCAD module lessons | 192 (32 modules × 6 dimensions) | L0 pinned source knowledge |
| Local project skill lessons | 75 across 16 skill packs | L0 authored knowledge |

The practical collections have 80,000 train, 10,000 validation and 10,000 held-out test records. All eight scenario axes are present in every collection: project context, objective, operation, starting state, constraint, input quality, deliverable and affected input. The 45–96 affected-input options per collection each have at least 166 examples; other axes have at least 1,980 examples per option. The original subject allocations are also tested.

### Standalone exact-tokenizer evidence

Deep-training validation [run 46130904424](https://github.com/28royalpapi/Next3D/actions/runs/46130904424) completed successfully with **175 unit tests**. The 100,000 practical curriculum passed exact Qwen/Qwen3.5-0.8B tokenization:

- Train: 76,157,082 text tokens
- Validation: 9,521,610
- Held-out test: 9,528,431
- Total: 95,207,123
- Zero missing images, cross-split identity leakage, cross-split exact-text leakage, within-split duplicate text or duplicate IDs.

The same run audited the capability and skill sidecars: 2,342 metadata lessons plus 75 skill lessons, with 2,505,999 text tokens and zero duplicate IDs/text or cross-split leakage. These sidecars are L0; the audit does not claim native execution.

The 250,000 analytical records previously measured 129,430,330 training text tokens. A subsequent builder correction now keeps all 25 families outside the capped public/mixed sampler and verifies their per-family counts in the final JSONL splits. The new unit tests for that preservation passed in the current corpus-loader regression run.

## Master curriculum expansion — 28 November 2026

The authored master curriculum has been expanded from **62 subjects / 620 records** to
**98 subjects / 980 records** (ten examples per subject). The new records are generated by
the versioned master-curriculum builder, remain outside the capped public/mixed sampler, and
are labelled **L0 authored learning examples**. They are not native execution traces,
engineering approvals or evidence of model mastery.

| Collection | Subjects | Records |
|---|---:|---:|
| NextCAD | 12 | 120 |
| Next BIM | 12 | 120 |
| Engineering disciplines | 28 | 280 |
| Complex engineering projects | 23 | 230 |
| Native operator, tool selection and recovery | 23 | 230 |
| **Total** | **98** | **980** |

The new specialist engineering subjects explicitly add electrical distribution, lighting,
earthing/protection, control panels, instrumentation/PLC, power-system studies and renewable
microgrids, plus HVAC/thermal design, thermodynamics, machine elements, product manufacturing
and electromechanical integration.

The new operator subjects add requirements traceability, multidisciplinary orchestration,
inspect-plan-execute-verify, schema/version drift, partial-success recovery, rollback,
change-impact mapping, guarded batch operations, unfamiliar capability discovery,
evidence-based handoff and adaptive design interviewing.

The new integrated projects add a data centre, factory, solar-hybrid microgrid, water-treatment
plant, airport terminal, electrical substation, hospital expansion, transport/utility corridor,
mixed-use high-rise, warehouse/logistics centre, automated packaging machine, microwave appliance
and unfamiliar autonomous-inspection robot. The latter three specifically exercise complex
mechanical product design and compositional problem solving.

The builder assigns **784 train / 98 validation / 98 held-out test** records, with eight
training variants, one delivery validation variant and one independent-review test variant
per subject. The held-out practical examination remains separate. The exact materialization,
stage counts and split checks are run by the test_master_project_curriculum.py test and the
deep-training validation workflow. A passing curriculum test does not prove native CAD/BIM
execution or engineering correctness; those remain separate readiness gates.

## Remaining hard blockers

### 1. Complete merged-corpus build and leakage audit

- Previous full-corpus run [46128394535](https://github.com/28royalpapi/Next3D/actions/runs/46128394535) reached the tokenizer gate but failed on exact normalized conversations crossing train and validation.
- A read-only leakage diagnostic now reports record IDs, source/domain, split-group lineage and image fingerprints; the audit is not weakened and duplicates are not silently discarded.
- The merged-corpus adapter now preserves scenario-axis metadata, and regression tests verify the metadata survives conversion.
- Latest full-corpus run [46131656244](https://github.com/28royalpapi/Next3D/actions/runs/46131656244) passed its loader/split regression tests and capability census, and was still preparing the merged curriculum at the latest check. The final merged tokenizer audit and diagnostic report have not yet completed.

### 2. Native NextCAD and Next BIM execution

- The pinned source census currently finds 32 NextCAD source modules, **zero live NextCAD runtime commands/API members**, and 215 BIMCraft registered commands. The live NextCAD census is incomplete.
- BIMCraft's 2,150 lessons and NextCAD's 192 source-module lessons are knowledge obligations, not proof that the commands execute.
- NextCAD still needs a successful GUI acceptance run proving create/edit/save/reopen and the corrected Boolean-volume assertion.
- Next BIM still needs native wall and floor operations with save/reopen evidence across train, validation and test.
- Native application workflow [run 46131141810](https://github.com/28royalpapi/Next3D/actions/runs/46131141810) was still running the NextCAD Linux build and Next BIM native test suite at the latest check. No successful new native training artifact is claimed.

### 3. Fine-tuning access and evaluation

- Fine-tuning has **not** started. No adapter, checkpoint or trained weights exist.
- Hugging Face account `Justin75685` has zero running jobs. The private dataset and model repositories contain only `.gitattributes`.
- The connected Hugging Face OAuth credential is read-only (`read-repos`, no write scope). A separate write-enabled `HF_TOKEN` is needed to publish weights to the private model repository.
- No paid compute has been used or launched.
- The 18-task practical exam and independent engineering benchmark remain held-out evaluation material, not training data.

## Finish-line sequence

1. Complete the latest full merged-corpus build and inspect its read-only leakage diagnostic.
2. Repair any source-level duplicate/split lineage issues; rebuild until the final Qwen tokenizer audit passes with zero leakage and duplicates.
3. Complete the live NextCAD runtime census and native NextCAD/Next BIM acceptance evidence; rebuild the corpus using the completed native workflow artifact.
4. Run held-out base-model evaluations and verify the exam remains excluded from training.
5. Obtain the write-enabled Hugging Face secret if publishing the resulting adapter is required.
6. Only then declare readiness for a bounded, zero-cost first fine-tuning pilot.

**Do not start fine-tuning based only on example counts or a successful standalone curriculum audit.**


# Verified training metrics and release-push update — 16 December 2026, 17:47 UTC

This section supersedes earlier uncertainty about the token volume in the 6,000-step pilot. Metrics were retrieved from historical Kaggle kernel version 4 using a read-only audit.

## Exact Qwen tokenizer corpus audit
- Corpus audit status: PASS.
- Train split: **230,211,847 Qwen tokenizer text tokens**.
- Validation split: **19,524,368**.
- Held-out test split: **18,385,819**.
- Total across all splits: **268,122,034 tokens**.
- The 230.2M train-token figure is the measured unique text token volume of the source training split. It is not the number of tokens the 6,000-step pilot consumed or completed learning.
- The training result records 6,000 optimizer steps, bounded-pilot scope, 27,258 spaced-replay exposures, training loss 0.1056041671509544 and 19,157.9477 seconds runtime.
- With batch size 1 and gradient accumulation 8, the nominal sample presentation budget is 48,000 examples. The trainer reported 2.505 train samples/second over the measured runtime, approximately 47,991 sample presentations. This is not a tokenizer token count; exact unpadded token consumption per step is not currently reported.
- Therefore the user's approximate 25M figure is not confirmed as an exact runtime token count. The corpus has 230.2M unique train text tokens. Model-exposed tokens across the 6,000 updates require a separate exact count from the training loop.

## Kaggle continuation — latest read-only status
- The step-6,000 checkpoint is attached to the existing private Kaggle kernel along with the full audited corpus.
- Kernel version **7** was successfully pushed to the same `habeeblateef/nextai-qwen3-5-cad-bim-priority-training` kernel.
- Latest read-only audit at **16 December 2026, 17:46 UTC**: `KernelWorkerStatus.RUNNING`.
- GPU shape: NVIDIA Tesla T4.
- Quota at that audit: **11.14 hours used, 18.86 hours remaining**; refresh 19 December 2026 00:00 UTC.
- Version 7 continues from the verified `checkpoint-6000` and targets **12,000 cumulative optimizer steps**, not 12,000 additional steps. It is the same Qwen3.5-0.8B candidate, not a larger parameter-count model.
- No 12,000-step completion receipt exists yet. Do not claim the continuation is finished until the Kaggle receipt and checkpoint-12000 state prove it.
- Kaggle kernel: https://www.kaggle.com/code/habeeblateef/nextai-qwen3-5-cad-bim-priority-training
- Latest launch: https://github.com/28royalpapi/Next3D/actions/runs/49862614253
- Latest read-only verification: https://github.com/28royalpapi/Next3D/actions/runs/49863325626

## Application and website acceptance evidence
- Public website: https://nextai-livid.vercel.app/ . Negative construction-company wording has been removed; the FreeCAD screen uses a real FreeCAD 1.0 dark BIM workbench screenshot with source credit. No model or installer is distributed there.
- Revit 2014–2027 API reference compile matrix: PASS in the currently audited matrix. This is compile acceptance, not a live GUI test on every installed Revit release.
- AutoCAD 2015–2027 API compile matrix: PASS for the available yearly SDK mappings.
- BIMCraft 0.12.0 native CLI acceptance: PASS. Two test operations (wall and floor) increased object counts from 7 to 8 walls and 1 to 2 floors, and the project was saved/reopened successfully. Evidence level L3 native CLI + L4 save/reopen; independent engineering validation is not claimed. Run: https://github.com/28royalpapi/Next3D/actions/runs/49528603729
- FreeCAD: the corrected 2D/3D origin-coordinate test is in place. The current FreeCADCmd model-inference/native acceptance chain is still running; no new five-operation pass receipt yet.
- Current 6,000-step Windows runtime packaging built the static llama.cpp server successfully and is at the model-only planning diagnostic. Runtime artifact upload and the FreeCADCmd stage have not yet finished in this run.

## Readiness decision
- The 6,000-step pilot and compact model are real; model-only inference and native acceptance are separate gates.
- The 12,000 cumulative-step Kaggle continuation is running but not complete.
- API build support is not equivalent to live acceptance in every AutoCAD/Revit version.
- NextAI is **not yet professionally release-ready** until the 12,000-step run (or a revised justified training gate), native FreeCAD operation/save/reopen acceptance, live host integration acceptance, and remaining release gates pass.


# Evening continuation snapshot — 16 December 2026, 17:49 UTC

- Kaggle kernel version 7 remains `KernelWorkerStatus.RUNNING`; private step-6,000 resume dataset is attached and GPU is enabled on Tesla T4.
- Most recent quota read: 11.22 hours used, **18.78 hours remaining**, refresh 19 December 2026 00:00 UTC.
- The Kaggle worker status alone does not prove optimiser progress. The latest output receipt was skipped because the running kernel has not completed; the current cumulative step must be confirmed by trainer-state output, not by status alone.
- The 230,211,847 token measure is the train split's unique Qwen-tokenizer corpus size. The 6,000-step run did not consume every token in that corpus. The trainer throughput/runtime implies approximately 47,991 example presentations (about 48,000 nominal batch slots at effective batch 8); the exact total of non-padding input tokens actually seen by the model is not currently recorded in a trustworthy receipt.
- BIMCraft 0.12.0 native wall/floor CLI acceptance is a synthetic deterministic fixture executed by the BIMCraft CLI, with save/reopen verification. It is native command evidence but **not** a Qwen-generated operation acceptance test.
- A separate FreeCAD 26.3 native Arch/multi-storey/MEP acceptance workflow was started to execute real FreeCADCmd creation and save/reopen macros. It is still running; no acceptance receipts are confirmed yet.
- The 6,000-step Qwen model diagnostic / FreeCADCmd chain remains in the model-only inference diagnostic step. The Windows llama.cpp server build and local model installation already completed; the diagnostic and downstream FreeCADCmd five-operation test are still outstanding.


# 16 December 2026 — Engineering-operator acceptance law and live audit

The mandatory release contract is recorded in [NEXTAI_ENGINEERING_OPERATOR_RELEASE_GATES.md](../../docs/next-ai/NEXTAI_ENGINEERING_OPERATOR_RELEASE_GATES.md). It defines the user's required natural-language architectural intake, host-native operations, per-storey MEP sheets, persistent assistant panel, save/reopen proof, and evidence vocabulary. It explicitly prohibits step-count-only training promotion.

## Newly confirmed native acceptance evidence
- FreeCADCmd five-operation native operation + save/reopen: PASS, run [49825474095](https://github.com/28royalpapi/Next3D/actions/runs/49825474095). This is a bounded five-operation suite, not full release coverage.
- FreeCAD 26.3 native two-storey building: PASS, run [49813920281](https://github.com/28royalpapi/Next3D/actions/runs/49813920281). It verifies separate floor plates, setbacks, slab voids and dog-leg stairs, plus FCStd save/reopen.
- FreeCAD 26.3 native Arch floor-plan: PASS, run [49863942932](https://github.com/28royalpapi/Next3D/actions/runs/49863942932), with saved native project and receipt.
- These are genuine FreeCADCmd/FreeCAD 26.3 native tests. They do not establish door/window hosting or coordinated multi-storey MEP acceptance.

## Known functional gaps — do not hide them
- FreeCAD floor-plan builder explicitly rejects hosted doors/windows before modifying the document. Multi-storey builder also rejects hosted doors/windows.
- Revit floor-plan builder explicitly rejects hosted door/window openings and multi-storey plans in its current builder.
- AutoCAD floor-plan builder has a typed opening model and creates door/window layers and geometry, but its builder receipt still marks save/reopen as not performed. A separate native AutoCAD runtime test is still required.
- FreeCAD has a native MEP schematic writer and a multi-storey MEP package generator, but the writer marks engineering validation and save/reopen as not performed. These are proposals, not certified engineering calculations or fully accepted multi-storey native MEP sheets.
- Revit's current floor-plan builder is single-level; native multi-level plan creation is not yet proven. BIMCraft native command acceptance remains pending.
- AutoCAD/Revit version-specific SDK/API compile jobs are compile-only evidence. They do not prove add-in startup, persistent palette/dock, real operations, or save/reopen on every version.

## User-facing assistant startup
- AutoCAD extension source opens the NextAI Palette automatically on initialization and has a NEXTAI command fallback.
- Revit extension source registers a dockable pane, attempts to show it on first idle, and provides a ribbon launcher fallback.
- FreeCAD workbench source opens its dock on startup and has a menu/toolbar command; the installer sets the actual FreeCAD startup workbench preference.
- These are source-level implementations. The installer and first-launch experience still require end-to-end validation on real installed versions and the BIMCraft desktop application.

## Kaggle continuation — last verified at 19:20 UTC
- Kernel latest status: RUNNING (read-only audit run [49883011210](https://github.com/28royalpapi/Next3D/actions/runs/49883011210)).
- At that audit: 14.26 GPU hours used, 15.74 GPU hours remaining; quota refresh 19 December 2026 00:00 UTC.
- The training output was not yet verified because the latest kernel had not completed. The audit explicitly printed `MODEL_OUTPUT_VERIFICATION=SKIPPED_KERNEL_NOT_COMPLETE`.
- The latest Kaggle continuation is a resume from the 6,000-step checkpoint, targeting 12,000 cumulative optimizer steps. No 12,000-step checkpoint, measured held-out engineering improvement, or promotion decision has been verified.
- A fresh read-only audit run [49887348848](https://github.com/28royalpapi/Next3D/actions/runs/49887348848) was queued at 19:40 UTC; it has not yet returned a result.
- No additional training target is authorized until the current continuation is audited and the checkpoint passes the held-out engineering-operator suite.

## Validation currently queued after the release-gate changes
- BIMCraft headless native CLI acceptance: [run 49887520118](https://github.com/28royalpapi/Next3D/actions/runs/49887520118).
- FreeCAD 26.3 two-storey acceptance: [run 49887526535](https://github.com/28royalpapi/Next3D/actions/runs/49887526535).
- Windows assistant/host contracts and model/bedroom contracts are also queued after the source changes. Queued is not PASS.
