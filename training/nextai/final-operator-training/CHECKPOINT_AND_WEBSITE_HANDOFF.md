# Final NextAI training — checkpoint and website handoff

This execution checklist is deliberately separate from the independent 500-step pilot.

## Parent-model selection

Use the newest checkpoint with an independently verified receipt.

| Parent candidate | Status | Rule |
|---|---|---|
| Qwen3.5-0.8B NextAI, cumulative 6,000 steps | Original checkpoint and private Kaggle recovery dataset independently verified | **The only permitted parent** for this final run |
| Superseded 6,000-to-12,000 continuation | Must be cancelled and terminal cancellation confirmed before the new GPU run | Never select its 12,000-step output as the parent |
| Independent 500-step operator pilot | Separate base-model run | Not a parent and not the final training |

Private 6,000-step recovery dataset:
habeeblateef/nextai-qwen-priority-resume-6000-20261216

6,000→12,000 continuation kernel:
habeeblateef/nextai-qwen3-5-cad-bim-priority-training

The original 6,000-step checkpoint is the only allowed parent. The superseded 6,000-to-12,000 continuation must be stopped and terminal cancellation confirmed before the final kernel is submitted.

## Why final training should warm-start, not resume the old optimizer

The final operator curriculum changes the training corpus and its train/validation/test fingerprints. The existing trainer checks exact split hashes, model settings and curriculum schedule before allowing a Trainer checkpoint resume. Reusing optimizer/scheduler state with a changed corpus violates that contract.

Correct final-stage procedure:

1. Extract the original 6,000-step parent's verified merged_16bit model as the new local base.
2. Verify config, tokenizer/processor, language weights and vision pathway/projector are present. Record file sizes and SHA-256.
3. Initialize new LoRA/optimizer training from that merged model using a fresh optimizer. Do not pass --resume-from-checkpoint when corpus/schedule fingerprints change.
4. Keep the audited general engineering/CAD/BIM corpus and add the 8,000-record host-labelled L1 residential-design curriculum (AutoCAD 45%, Revit 40%, FreeCAD 7.5%, BIMCraft 7.5%). This run does not claim these L1 proposals are real native execution traces.
5. Save a new merged model, adapter, optimizer checkpoint, training result and lineage receipt. Record parent checkpoint SHA, corpus SHA, exact Git commit, GPU, steps and config.
6. Run held-out tests against both parent and final candidate using identical record fingerprints.

Never reset to untouched Qwen/Qwen3.5-0.8B after a verified NextAI checkpoint exists.

## Final-stage corpus requirements

- 3D modelling is the normal modelling context; no 2D-only bias.
- CAD/BIM and 3D modelling for AutoCAD, Revit, FreeCAD and BIMCraft host contexts.
- Feature history, parametric dependencies, assemblies and edit-in-place.
- Navigate 3D views and derived 2D drawings, plans, sections, elevations and sheets.
- Persistent revision history: named snapshots, change-set, diff, restore, branch alternatives, impact analysis and safe rollback.
- Architecture, structure, electrical, mechanical, plumbing, civil/site, product and manufacturing work.
- Multi-turn intake; retain context; one clarification only when required.
- Images/multi-view geometry with legitimate sources and provenance. Generated diagrams are labelled schematic. Native screenshots/traces are captured only from real applications.
- Real native execution traces are a separate source class. L0 synthetic teaching scenarios are never counted as real application operation.
- No held-out test/validation data in gradient updates or retrieval.

## Website handoff gate

Do not upload an incomplete kernel, training notebook, corpus, private checkpoint or model missing its vision pathway.

Before upload require: final candidate receipt and matched merged weights/adapter; multimodal GGUF with language model and Q8_0 vision projector; verified local llama.cpp image input using alias next3d-nextai; checksums and clean install/start test; model card with base model, sources/licences, training scope, benchmark comparison and host limitations; compact runtime/model only (not raw corpus, optimizer, SDKs or build cache). Present each host according to actual per-version acceptance.

If a native feature is not exposed by a host adapter, do not market the model as able to execute it in that host. Keep a 3D reasoning proposal separate from a verified 3D native result.
