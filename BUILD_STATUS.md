# Build and verification status

## Live checkpoint — 2026-12-15

Evidence is from GitHub Actions on `nextai-deep-training`. Keep prototype status separate from native host acceptance.

### NextAI model and downloadable packages

- The 6,000-step Qwen3.5-0.8B multimodal candidate has a clean model-only export containing a Q4_K_M language model and Q8_0 vision projector.
- The two model assets total **663,231,456 bytes** (663.2 MB decimal; about 632.5 MiB). The model-only GitHub Actions ZIP is **637,657,393 bytes** (artifact ID 16859924906; run [49504486407](https://github.com/28royalpapi/Next3D/actions/runs/49504486407)).
- The compact candidate archive ZIP is **639,802,580 bytes** (artifact ID 16861337978; same run). Both model artifacts exclude the training checkpoint and training corpus.
- The clean model-only artifact ZIP SHA-256 is `7617b609f110471cd05ac96b7ec424acd856077fea7b2260ebc09a899ab69c83`.
- The separate standalone Windows assistant ZIP is **711,162,570 bytes**, 539 files, artifact ID 16862190516 from run [49505030373](https://github.com/28royalpapi/Next3D/actions/runs/49505030373). Its Windows desktop publish and four-host connector-contract jobs passed.
- These are GitHub Actions artifacts with 30-day retention, not permanent GitHub Release assets. The connected private Hugging Face model repo still has no model weights uploaded.

### Model quality and native application integration

- The held-out diagnostic checked 256 records out of 24,625; it is partial diagnostic evidence, not full evaluation or proof of engineering accuracy.
- The four host choices and connector source packages exist for AutoCAD, Revit, FreeCAD and BIMCraft. The shared host contract tests passed.
- The four-host matrix still marks each connector as a prototype. Queueing an approved proposal is not proof that the host executed it. Autodesk requires locally installed product/API assemblies; BIMCraft requires a running project and live MCP command discovery.
- Native in-host tool execution, image prompting, rollback/undo, validation and save/reopen acceptance have not been established across all four hosts. Do not market the connectors as fully operational yet.
- The repeat FreeCAD GUI/model-execution job in `.github/workflows/nextai-posttraining-evaluation.yml` has been disabled for this delivery cycle at the user's request. A previous run passed the FreeCAD baseline save/reopen, but the actual model-driven bedroom operation failed and the five-operation suite was skipped. The existing in-flight run cannot be retroactively changed by a branch edit.

### Release decision

The compact model export and Windows assistant package are real downloadable build artifacts. The model is **not yet a fully accepted engineering operator**, and the four native host integrations are **not yet production-accepted**. GitHub Actions artifacts expire after 30 days; durable release hosting and permanent model publishing remain outstanding.

---


## Live release checkpoint — 2026-12-11

This section supersedes the historical 2026-11-26 checkpoint below. Evidence is from the current `nextai-deep-training` branch and its GitHub Actions runs; a green build step is not treated as a complete application acceptance pass.

### NextCAD and Next BIM native builds

Latest native matrix: [Actions run 48607839986](https://github.com/28royalpapi/Next3D/actions/runs/48607839986), source commit `f7d418d4132c85f028cb5e27a74cfb0bd7a8ff33`.

| Application / OS | Native build | Real model save/reopen | Additional evidence | Current result |
|---|---|---|---|---|
| NextCAD / Linux | Pass | Pass | 2,216-test FreeCAD suite, runtime capability census and GUI capture passed | Pass |
| NextCAD / Windows | Pass | Pass | Native NextAI typed-operation acceptance, launch, capability census and desktop capture passed | 11 of 26 separate FreeCAD test executables failed to load with Windows status `0xc0000135`; overall job remains failed |
| NextCAD / macOS | In progress on rerun | Pending | Original matrix job was cancelled before starting | Pending |
| Next BIM / Linux | Pass | Pass | Clippy, build, native trace split and GUI capture passed | 26 UI-suite tests failed; overall job remains failed |
| Next BIM / Windows | Pass | Pass | Clippy, native round-trip, app launch and desktop capture passed | 26 UI-suite tests failed; overall job remains failed |
| Next BIM / macOS | Pass | Pass | Clippy, native round-trip and application launch passed | 26 UI-suite tests failed; overall job remains failed |

The 26 Next BIM test failures repeat on all three OS runs: Assistant UI settings/interaction tests, two Co-Work tests and updater UI tests. They have not been hidden or removed from the CI gate. The core native create/edit/save/reopen checks passed on all three platforms; that is not the same as the full UI test suite passing.

### NextAI model and local runtime

- [Held-out evaluation and compact export](https://github.com/28royalpapi/Next3D/actions/runs/48474751612) produced the current 3,000-optimizer-step candidate.
- The release candidate uses a Q4_K_M language GGUF plus a Q8_0 vision projector; the two GGUF files total **663,231,456 bytes**. The evaluation receipt says `PARTIAL_HELDOUT_DIAGNOSTIC_COMPLETE`; this is a diagnostic candidate, not a claim of production-grade engineering accuracy.
- [Runtime packaging and inference acceptance](https://github.com/28royalpapi/Next3D/actions/runs/48607839779) builds a platform-matched static `llama-server` and stages the model under `runtime/NextAI`. Linux and Windows packages are available from that run. The macOS package was also produced from the same candidate artifact in [run 48604489451](https://github.com/28royalpapi/Next3D/actions/runs/48604489451); a later repeat was cancelled while downloading the 2.8 GB source artifact, so the earlier successful macOS package remains the usable one.
- The runtime is integrated with the Next3D launcher. When `runtime/NextAI` is beside the launcher, it validates the 3,000-step manifest, GGUF sizes and SHA-256 hashes, then starts the local model at `127.0.0.1:8001` with alias `next3d-nextai`. No API key or cloud fallback is used. NextCAD and Next BIM still open if the optional model package is missing or starting.
- Automated model inference acceptance has **not** passed yet. The NextCAD smoke set returned empty/malformed responses, and the Next BIM smoke did not complete the expected typed multi-step tool-call sequence. The candidate is packaged for local/manual inspection; it must not be described as an accepted autonomous engineering operator.
- The private Hugging Face model repository is not the delivery location for these weights. The deployable candidate is held in the GitHub Actions runtime-package artifacts.

### Current release decision

The source integrations, application builds, native model round-trip checks and 3,000-step NextAI candidate are real. However, this is **not yet a fully green three-OS release**: NextCAD macOS is pending, NextCAD Windows has unresolved test-executable load failures, Next BIM has 26 repeated UI-suite failures, and NextAI's automated inference checks are not accepted. Keep PR [#3](https://github.com/28royalpapi/Next3D/pull/3) unmerged until those release gates are consciously resolved.

The current artifact and CI links above are the source of truth. The 2026-11-26 text below is retained only as a historical checkpoint and is superseded by this section.

---
## Historical checkpoint — 2026-11-26 (superseded)

- Working branch: `nextai-operator-foundation`; current checkpoint commit: `71789997dd303a67f4ca3e047130772cee06a605`.
- Latest native matrix: [Actions run 45853989447](https://github.com/28royalpapi/Next3D/actions/runs/45853989447). At this checkpoint the six NextCAD/Next BIM OS jobs are still running; no full native acceptance claim is made.
- The run's pinned-source verification and all **171** NextAI/data-pipeline tests passed, including the three new notebook-contract tests.
- Current native fixes included the Linux XKB runtime before the NextCAD GUI acceptance step, a 600-second timeout for the real GUI acceptance macro (no assertions skipped), and corrected README count of 215 BIMCraft registrations.
- The Qwen3.5 notebook now evaluates base and tuned models on the same held-out corpus and separately runs the train-excluded engineering benchmark against both; both reports are persisted with the candidate.
- The latest corpus audit remains 25,780 train / 2,730 validation / 1,415 held-out test records across 83 labelled domains. The raw training corpus is not included in the audit artifact.
- The connected Hugging Face credential now reports repository contribution permission. The intended private model and dataset repositories exist but currently contain only repository metadata; no corpus, checkpoint or model weights have been uploaded.
- No fine-tuning has started and no GPU job is running. The project's existing constraint against paid Hugging Face Jobs or paid Space hardware remains in force. The free ZeroGPU allowance is not sufficient for the full multimodal training run.
- Do not call a Python test, a training script, a prepared dataset, or a model candidate a trained student. Training, independent evaluation, export and local runtime acceptance remain pending.

## Selector

The selector-only GitHub Actions run `44911879342` passed on Ubuntu 24.04, Windows 2025 and macOS 15 Intel. This validates the selector UI and its app-card callbacks only.

## Source provenance and patch preparation

- NextCAD source is pinned to the exact FreeCAD commit represented by the supplied archive. Its five nested git submodules are pinned by that upstream commit and are initialized recursively.
- Next BIM source is pinned to the exact BIMCraft commit represented by the supplied archive.
- The NextCAD and Next BIM patch sets were applied to clean extractions of the supplied original archives and compared with the prepared working trees. Only the intended four source files differ.
- Static source assertions verify both Next AI workspace markers and the NextCAD/Next BIM product identities. These checks are not compilation tests.

## Native app acceptance - pending

The native application workflow builds and tests both applications on Linux, Windows and macOS. Until its jobs finish successfully, the following are **not** claimed:

- successful native compilation on all three operating systems;
- a real NextCAD or Next BIM application launch;
- successful creation/editing/saving/reopening of a CAD or BIM model;
- complete tool-level acceptance of every original workbench and command.

The local execution environment has no Rust/Cargo compiler, Pixi environment or FreeCAD executable, so these native checks cannot be completed locally here.

## Screenshots

The source archives contain genuine upstream documentation images, not screenshots of the modified NextCAD or Next BIM applications. No image is labelled as a Next 3D application screenshot until it is captured from the newly built executable. The Linux native build workflow attempts to upload real GUI screenshots as artifacts after launching each application.

## Current AI curriculum preparation

- The checked-in Next BIM native command catalogue contains **215 registrations** at the pinned BIMCraft revision. Registrations are inventory entries, not proof that all 215 commands are exposed to or mastered by Next AI.
- The CPU-only curriculum workflow completed successfully in Actions run `45831337789`. Its audit reports 25,780 train, 2,730 validation and 1,415 held-out test records across 83 labelled domains, with split-integrity checks passing and the held-out test excluded from gradient updates. The artifact contains the manifest and audit profile, not the full raw training corpus.
- Native NextCAD training examples now include the same reviewed, task-selected typed tool schemas supplied at runtime. Held-out evaluation now supplies those schemas too. These changes are awaiting the native source-preparation CI run.
- No fine-tuned model has been produced or evaluated yet. No Hugging Face paid GPU job has been started. The free-account ZeroGPU allowance is 5 GPU minutes/day; the 25,780-record multimodal fine-tune is not being represented as achievable within that quota. NextCAD live runtime capture is still missing (0 runtime commands and 0 Python API members in the current census), and the 28-case engineering benchmark has not yet been run against a trained student. Native unseen-task execution remains pending.

## Next AI

- NextCAD has a native Next AI workbench adapter with a local-only OpenAI-compatible provider, live workbench/document discovery, a typed starter tool registry, native plan approval, and one-transaction execution. The starter write tools remain limited; full Sketcher, PartDesign, Assembly, TechDraw, advanced BIM, FEM and CAM coverage is not yet complete.
- NextCAD's workspace now accepts local drawing images (up to four per turn), sends them as multimodal data only to the loopback model endpoint, and retains only text in the conversation history. This is source implementation; real inference and image-reading quality are pending.
- NextCAD now retrieves its bundled CAD, BIM/construction, engineering-validation and drawing-intake skill packs together with native FreeCAD manual excerpts.
- The provider now checks the local Ollama version and selected model installation before users rely on image input. The selected model identifier is the Hugging Face Ollama route `hf.co/turintech/Qwen3.5-0.8B-Artemis-GGUF:Q5_K_M`, which requires Ollama 0.40.11 or newer for the publisher's multimodal setup.
- Selected model candidate: Qwen3.5-0.8B Artemis Q5_K_M, approximately 569 MB plus its approximately 205 MB vision projector. These are approximate download sizes; the full package-size acceptance remains pending. The earlier axteam 541,903,360-byte quantisation has been superseded because its model card says it lacks the vision encoder.
- A specialist engineering training and evaluation plan is documented in `docs/next-ai/ENGINEERING_SPECIALIZATION.md`. No fine-tune has been completed yet.
- Next BIM reuses BIMCraft's native Assistant as the default Next AI workspace. The local-provider source patch and 215-command catalogue exist, but the exact Artemis model configuration, multimodal image path, full command-level acceptance and runtime behaviour remain to be completed and tested.
- Neither the selected model nor the CAD/BIM adapters have passed an end-to-end local model test or the native desktop build/launch/save-reopen gates. The 1.2 GB cross-platform package target is not yet proven.



## 2026-11-26 verified pipeline update

- Curriculum audit: Actions run [45831337789](https://github.com/28royalpapi/Next3D/actions/runs/45831337789) passed. Main corpus: 25,780 train / 2,730 validation / 1,415 test; 83 labelled domains; zero cross-split identity conflicts; test excluded from training.
- The census includes 32 NextCAD source modules and 215 Next BIM command registrations. It does **not** contain live NextCAD runtime commands/API members; source presence must not be presented as a complete runtime inventory.
- The earlier native CI run [45838757169](https://github.com/28royalpapi/Next3D/actions/runs/45838757169) was superseded and cancelled while later commits were pushed; it must not be reported as a full pass. Use the live checkpoint above for current evidence.
- No model has been fine-tuned. No paid HF Job or upgraded Space hardware may be used under the existing project constraint. The connected Hugging Face credential now reports repository contribution permission, but the target private repositories remain empty.
