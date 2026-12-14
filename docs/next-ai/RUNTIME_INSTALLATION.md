# NextAI 6,000-step runtime installation

The Kaggle training run and the downloadable application runtime are different deliverables.

- The training notebook keeps the full training checkpoint, optimizer state, corpus references and audit records.
- The compact Windows runtime contains the Q4_K_M language model, Q8_0 vision projector, matching llama.cpp server and runtime manifest.
- The native Next3D launcher expects this runtime at `runtime/NextAI` and starts it locally before opening NextCAD or Next BIM.

## Build and acceptance path

The canonical workflow is `.github/workflows/nextai-posttraining-evaluation.yml`.
It reuses the completed 6,000-step Kaggle training kernel, performs held-out evaluation and compact export, packages the Windows local runtime, then launches the real FreeCAD desktop acceptance test. The bedroom scenario uses a disposable benchmark document and does not edit an existing user project.

A passing source-contract test or successful runtime packaging job does not, by itself, mean the model-driven FreeCAD bedroom test has passed. Check the workflow's `freecad-bedroom` job and the artifact named `nextai-freecad-6000-step-bedroom-acceptance`.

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
