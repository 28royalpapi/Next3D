# NextAI 6,000-step runtime installation

The Kaggle training run and the downloadable application runtime are different deliverables.

- The training notebook keeps the full training checkpoint, optimizer state, corpus references and audit records.
- The compact Windows runtime contains the Q4_K_M language model, Q8_0 vision projector, matching llama.cpp server and runtime manifest.
- The native Next3D launcher expects this runtime at `runtime/NextAI` and starts it locally before opening NextCAD or Next BIM.

## Build and acceptance path

The canonical workflow is `.github/workflows/nextai-posttraining-evaluation.yml`.
It reuses the completed 6,000-step candidate, verifies the partial held-out diagnostic, exports a clean model-only package and builds the Windows local inference runtime. The native FreeCAD GUI/model-execution job is intentionally disabled in this delivery cycle; no FreeCAD bedroom or multi-operation runtime test is launched by this workflow.

The diagnostic covers 256 records from a 24,625-record held-out set. It is not a full held-out evaluation and does not prove engineering accuracy. The four host connectors remain prototypes until native execution, validation, undo/rollback and save/reopen are independently accepted in each host.

## Current downloadable artifacts

- Model only: [NextAI 6,000-step model ZIP](https://github.com/28royalpapi/Next3D/actions/runs/49506856913/artifacts/16862777256) — 637,657,393-byte ZIP; two GGUF assets total 663,231,456 bytes.
- Complete Windows assistant: [NextAI standalone Windows package](https://github.com/28royalpapi/Next3D/actions/runs/49507105625/artifacts/16862052951) — 711,167,056-byte ZIP, including the desktop assistant, a local runtime and the four connector source/installer kit.

GitHub Actions artifacts are temporary and currently have a 30-day retention period; these links are not permanent release URLs. The private Hugging Face model repository has not yet received the binary weights.

## Place the packaged runtime in the Next3D product

1. Download and extract the successful Actions artifact named `nextai-runtime-Windows`.
2. From the Next3D repository root, run PowerShell:

```powershell
python .\scripts\install_nextai_runtime.py --runtime-package .\artifacts\nextai-runtime-Windows --destination .\runtime\NextAI
```

The source directory passed to `--runtime-package` must directly contain `nextai-model-manifest.json`, `runtime-package-receipt.json`, `bin\llama-server.exe`, and both GGUF model files. The installer validates the 6,000-step receipt, held-out evaluation marker, Q4_K_M/Q8_0 formats, file sizes and SHA-256 hashes, Windows server binary and local-only runtime configuration before replacing an existing installation.

It stages and verifies the new runtime first. A failed verification leaves the existing `runtime\NextAI` installation untouched.

## Local execution contract

- Model alias: `next3d-nextai`
- Chat endpoint: `http://127.0.0.1:8001/v1/chat/completions`
- Health endpoint: `http://127.0.0.1:8001/health`
- Bind address: loopback only
- API key: not required
- Cloud/remote inference fallback: disabled

The Next3D launcher checks this folder and starts the local server before opening the CAD/BIM application. If the package is absent or invalid, it reports that NextAI is not installed/ready; it does not silently switch to a paid or remote model.
