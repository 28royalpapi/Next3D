# Phase 3 CPU virtual-CAD geometry preflight

This is a CPU-only geometry execution and DXF round-trip check for canonical 2D action plans. It lets the project test geometry construction and dimensional constraints without reserving a Kaggle GPU.

## What it does

- Executes canonical line, polyline, circle, text and aligned-dimension actions.
- Exports an editable DXF using ezdxf.
- Reopens the DXF and runs the DXF auditor.
- Checks entity counts and declared dimensions.
- Writes a machine-readable receipt that explicitly labels the result as virtual CPU geometry execution.

Run from the repository root:

```bash
python training/nextai/operator_phase3/virtual_cad/cpu_geometry_backend.py \
  --plan training/nextai/operator_phase3/virtual_cad/smoke_plan.v1.json \
  --output-dir /tmp/nextai-phase3-cpu
```

Dependencies: `ezdxf`. The repository's Kaggle Phase 3 notebook already installs ezdxf and shapely.

## What it does not do

This is not an AutoCAD, Revit, FreeCAD or BIMCraft session. It does not read a source drawing image, discover toolbars, call native application tools, create native RVT/FCStd/BIMCraft projects, perform real host undo, or prove host save/close/reopen. A virtual receipt has `native_application_executed=false` and `positive_phase3_native_training_eligible=false`.

Therefore:

- CPU geometry execution does **not** replace Phase 3 model-weight fine-tuning.
- CPU geometry execution does **not** satisfy the existing native Phase 3 trace gate.
- It is useful for preflight, geometry-plan verification, regression tests and preparing a plan before replaying it independently in each real host.
- The existing 6,000-step multimodal fine-tune remains a GPU job in the current Kaggle notebook. It should not be submitted until the Phase 2 adapter and training data are attached and all gates pass.

The intended evidence separation is: `reference_only`, `virtual_cpu_geometry_execution`, and `native_verified`. Never promote one class into another.
