# NextAI deep-training status — 16 December 2026

**Current decision: training completed at 6,000 optimizer steps; public release and professional-readiness gates remain open.** This current section supersedes the historical 28 November readiness snapshot below. A completed fine-tuning job is not evidence that the model has passed native CAD/BIM execution, complex project reasoning or independent engineering evaluation.

## Verified training run and compute state

The read-only Kaggle audit [workflow run 49785823649](https://github.com/28royalpapi/Next3D/actions/runs/49785823649) retrieved the completed training output and independently checked its receipt and archive contents. It verified:

- Kernel `habeeblateef/nextai-qwen3-5-cad-bim-priority-training`: **COMPLETE**.
- **6,000 actual optimizer steps**, not a planned step count.
- GPU: **NVIDIA Tesla T4**.
- Training loss: **0.1056041671509544**.
- Training runtime: **19,157.9477 seconds**.
- Corpus manifest SHA-256: `a4e730fbfe44c9d91fe8f9c736634b6df862e799a9057eaa09e68b0a27a5676b`.
- Completed output contains the adapter, checkpoint-6000, merged 16-bit weights, tokenizer and training/evaluation reports. The downloaded Kaggle output archive is 1,537,431,545 bytes.
- The post-training export kernel `habeeblateef/nextai-qwen3-5-cad-bim-priority-posttraining-6000` also reports **COMPLETE**.

At the audit time, Kaggle showed **10.91 GPU hours used and 19.09 GPU hours remaining** out of 30, refreshing at 2026-12-19 00:00 UTC. TPU showed 20 hours remaining. The audit was read-only: it did not submit, restart or schedule a new training run.

## Current implementation repairs

The active branch is `nextai-deep-training`. The provider and FreeCAD acceptance harness now agree on the exact `Live NextCAD context and typed native tools` marker. The acceptance runner can require exactly one operation from the exact live tool schemas, while ordinary interactive turns retain the ability to ask a clarification question and return an empty plan.

The FreeCAD line acceptance expectation now recognises the actual Draft Wire proxy (`Part::FeaturePython`), and the Part box acceptance checks the default native origin separately from its mandatory dimensions. The macro captures the raw model response before validation, so a future failure report retains the model's output. Regression tests cover exact tool extraction, non-empty acceptance plans and schema-bound required arguments.

The shared Windows CAD/BIM assistant prompt now explicitly states the 40-room proposal limit, unique non-empty room IDs/names, and the no-empty-room-list rule. The application-side checks remain strict: dimensions, room counts, overlap, boundary and approval are not relaxed.

## Remaining release blockers — do not mark complete yet

1. **Actual model inference:** the Windows local inference diagnostic must finish against the existing 6,000-step runtime. The strict native-schema unit tests passed in the 16 December diagnostic run; the real model-generated line, Part box and floor-plan checks are a separate gate. Complex residential interview/alternative-layout behaviour still needs a passing held-out run.
2. **Native FreeCAD execution:** the post-training workflow's full FreeCAD build/GUI/operation acceptance job is currently deliberately disabled with `if: false`. The corrected macro has therefore not yet earned a new 5/5 live native FreeCAD create/edit/save/reopen result. Do not report the native operation suite as passed.
3. **Compact downloadable model:** stage and validate the compact model-only export, then publish a single clearly named downloadable artifact. The 1.537 GB Kaggle training-output archive is not the user-facing compact deliverable and contains files that must not ship with the runtime.
4. **Hugging Face publication:** as of this status update, `Justin75685/nextai-qwen35-engineering-student` still contains only `.gitattributes`, and there are no active HF jobs. The weights are not published there. The connected session lacks a confirmed write-enabled upload credential.
5. **Engineering readiness:** the 6,000-step loss is a training metric, not an accuracy score or engineering sign-off. Hold-out evaluations, native save/reopen evidence, code/jurisdiction boundaries and unsupported multi-storey/structural/MEP claims remain separate release gates.

## Current branch and CI evidence

- [Active branch](https://github.com/28royalpapi/Next3D/tree/nextai-deep-training).
- [Kaggle training receipt and quota audit](https://github.com/28royalpapi/Next3D/actions/runs/49785823649).
- [16 December NextAI inference diagnostic](https://github.com/28royalpapi/Next3D/actions/runs/49785890576).
- [16 December compact export/runtime packaging](https://github.com/28royalpapi/Next3D/actions/runs/49785897682).

The earlier 28 November report below is retained as a historical record of the pre-training state; its statements that fine-tuning had not started and no adapter/checkpoint existed are superseded by the verified 16 December training receipt.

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
