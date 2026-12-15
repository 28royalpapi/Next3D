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
| ZIP SHA-256 | `7617b609f110471cd05ac96b7ec424acd856077fea7b2260ebc09a899ab69c83` |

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
| ZIP SHA-256 | `75dd3fd30da7b685f91cba33ac5da115c148120cae4a9c3ec69465308488ac71` |

The complete package is larger than the model because it includes the Windows assistant, local inference runtime and four-host connector/installer sources.

## Quality and integration limitations

The current held-out check covered 256 records from a 24,625-record held-out set. It is a partial diagnostic, not a full evaluation or an engineering-accuracy guarantee.

AutoCAD, Revit, FreeCAD and BIMCraft are all represented in the assistant and connector kit. The shared host-contract test passed, but the host matrix still records prototype status. Real in-host operation, image input, undo/rollback, validation and save/reopen still need acceptance separately for each native host. A queued proposal is not proof of native execution.

The full Windows package includes connector setup tooling. Autodesk add-ins must be built against the user's installed proprietary SDK assemblies; BIMCraft needs a running project and its live command bridge. Those constraints mean this is not yet a one-click, preconnected four-host release.

## Artifact retention and durability

Both download links are GitHub Actions artifacts with 30-day retention. They are usable build downloads, but not permanent public release assets. The connected private Hugging Face model repository was inspected and still contains no model weights. A durable release upload and permanent model publishing remain outstanding.

## FreeCAD test policy

The repeated live FreeCAD GUI/model-execution job has been disabled in `.github/workflows/nextai-posttraining-evaluation.yml` for this delivery cycle. The earlier real model-driven bedroom attempt failed after the baseline FreeCAD save/reopen check passed; the subsequent five-operation test did not run. Do not treat source contracts or the native baseline as proof that NextAI's model-driven CAD operations work.
