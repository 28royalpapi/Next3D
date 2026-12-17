# NextAI 6,000-step model and Windows assistant delivery

Checkpoint: 2026-12-15  
Branch: `nextai-deep-training`

## Verified model-only package

The model-only export pipeline passed its archive and manifest checks. It verified:
- 6,000 optimizer steps;
- exactly two GGUF components: Q4_K_M language model and Q8_0 vision projector;
- 663,231,456 combined uncompressed model-asset bytes (663.2 MB decimal; about 632.5 MiB);
- no training checkpoint or training corpus in the model-only package.

Download: [NextAI-Model-6000-Step-Q4-K-M-Q8-0](https://github.com/28royalpapi/Next3D/actions/runs/49506856913/artifacts/16862777256)

| Field | Value |
|---|---:|
| GitHub Actions run | 49506856913 |
| Artifact ID | 16862777256 |
| ZIP bytes | 637,657,393 |
| Model GGUF asset bytes | 663,231,456 |
| ZIP SHA-256 | `a42af11a48e9350e3f7dab94328da9d0b23fbd0ce8ed2b6a0305f879823c2f75` |

The separately retained compact archive is [nextai-step6000-evaluated-compact-candidate](https://github.com/28royalpapi/Next3D/actions/runs/49506856913/artifacts/16862742572), artifact ID 16862742572, ZIP size 639,802,580 bytes.

## Standalone Windows assistant

The Windows standalone workflow passed the .NET 10 self-contained desktop publish, executable/host-choice check, connector-source packaging, and host-contract tests.

Download: [NextAI-Standalone-Windows](https://github.com/28royalpapi/Next3D/actions/runs/49507105625/artifacts/16862052951)

| Field | Value |
|---|---:|
| GitHub Actions run | 49507105625 |
| Artifact ID | 16862052951 |
| ZIP bytes | 711,167,056 |
| Files | 539 |
| ZIP SHA-256 | `7c69f6f32e7f6ff2ff4042b371896a5aa89a661ddbf5f7d9fbe3c8dacf619cea` |

The complete package is larger than the model because it includes the Windows assistant, local inference runtime and four-host connector/installer sources.

## Quality and integration limitations

The current held-out check covered 256 records from a 24,625-record held-out set. It is a partial diagnostic, not a full evaluation or an engineering-accuracy guarantee.

AutoCAD, Revit, FreeCAD and BIMCraft are all represented in the assistant and connector kit. The shared host-contract test passed, but the host matrix still records prototype status. Real in-host operation, image input, undo/rollback, validation and save/reopen still need acceptance separately for each native host. A queued proposal is not proof of native execution.

The full Windows package includes connector setup tooling. Autodesk add-ins must be built against the user's installed proprietary SDK assemblies; BIMCraft needs a running project and its live command bridge. Those constraints mean this is not yet a one-click, preconnected four-host release.

## Artifact retention and durability

Both download links are GitHub Actions artifacts with 30-day retention. They are usable build downloads, but not permanent public release assets. The connected private Hugging Face model repository was inspected and still contains no model weights. A durable release upload and permanent model publishing remain outstanding.

## FreeCAD test policy

The repeated live FreeCAD GUI/model-execution job has been disabled in `.github/workflows/nextai-posttraining-evaluation.yml` for this delivery cycle. The earlier real model-driven bedroom attempt failed after the baseline FreeCAD save/reopen check passed; the subsequent five-operation test did not run. Do not treat source contracts or the native baseline as proof that NextAI's model-driven CAD operations work.

## Stability and test-isolation update — 2026-12-15

- Native FreeCAD model-execution acceptance remains disabled in `.github/workflows/nextai-posttraining-evaluation.yml`. The source-contract workflow asserts that the job remains disabled. No CAD application was launched in this delivery cycle.
- The actual earlier model-driven FreeCAD attempt failed before native CAD operations because the local inference server returned an empty final chat response. The native FreeCAD baseline save/reopen passed; the five-operation model test did not execute.
- The FreeCAD-side Python provider, the shared Windows assistant client and the independent model-only smoke script now request `reasoning_effort: none` from the pinned llama.cpp server for strict JSON-schema output. They report finish reason and token counts on an empty final response, without converting internal reasoning into CAD commands. Mocked provider/source-contract tests pass. The actual model-only inference smoke is still pending.
- The standalone Windows assistant build passed after the shared-client change: run [49507105625](https://github.com/28royalpapi/Next3D/actions/runs/49507105625), artifact 16862052951.
- The three-platform selector GUI smoke test is now manual-only. It will not launch Linux/Windows/macOS GUI automation on normal pushes.
- The native application build workflow now skips pull-request events. Full native CAD builds can only be started through manual workflow dispatch or an explicit `[run-native-build]` push on `nextai-deep-training`. Previously queued pull-request native builds were cancelled.
- The packaging workflow now downloads the already-produced 639.8 MB compact model candidate (run 49506856913, artifact 16862742572), rather than the older 2.83 GB training-containing archive. The new stage run is [49508291615](https://github.com/28royalpapi/Next3D/actions/runs/49508291615); its model-only upload was still running at the end of this checkpoint.

These changes reduce unnecessary full CAD builds and GUI automation during NextAI-only development. They do not certify all four native applications or prove that the empty-response inference issue is fixed.
