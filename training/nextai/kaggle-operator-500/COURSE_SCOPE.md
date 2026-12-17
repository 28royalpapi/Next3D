# NextAI CAD/BIM Operator — 500-step pilot scope (v5)

**Kernel:** habeeblateef/nextai-cad-bim-operator-500  
**Base:** Qwen/Qwen3.5-0.8B  
**Target:** 500 optimizer steps, effective batch 2 (micro-batch 1 × accumulation 2), T4, 2,048-token context, LoRA rank 8, no Hugging Face upload and no GGUF export.

This is an independent candidate experiment. It does not overwrite or pretend to continue the earlier 6,000-step checkpoint. The candidate must be evaluated against the base on the same held-out set before any promotion or merge.

## Training data

The v5 builder creates 410 authored records:

- 20 general operator topics × 18 cases each = 360 records.
- A dedicated 50-case two-bedroom bungalow series: 35 train, 10 validation, 5 held-out test.
- Final authored split counts: 315 train, 50 validation, 45 test.
- The Kaggle notebook adds one real multi-level visual-reasoning record to training only, giving 316 train / 50 validation / 45 test.

The two-bedroom set varies plot and footprint dimensions, front orientation, roof form, and five distinct normalized room-box arrangements. Every example carries a floor-plan image and a matching four-sided bungalow elevation image. The proposal retains exactly two bedrooms, a master ensuite, a shared bathroom, stable room IDs, room areas derived from scaled geometry, five door entries and four window entries.

The 20 general topics cover bungalow clarification, storey-count intake, site/footprint distinction, grid and named room boxes, overlap rejection, apartment briefs, openings, multi-storey setback coordination, roof/elevation coordination, dog-leg stairs and slab opening, native CAD/BIM host operation, MEP intake/coordination, failure recovery, office layouts and complete bungalow/multi-storey proposals.

## Real floor-plan visual reference

The notebook obtains two annotated plan images from the same building in the public Swiss Dwellings enriched dataset: building ID 8, distinct plan IDs, ground-level elevation 0.0 m and an upper-plan elevation 5.8 m. The target includes room types, room polygon geometry, centroids, elevations and door/passage access relations.

Source: https://huggingface.co/datasets/philippds/modified-swiss-dwellings-enriched  
License: CC BY 4.0  
Underlying dataset citation: Swiss Dwellings v3.0.0, Standfest et al., DOI 10.5281/zenodo.7788422.  
Only the two selected images are added, with attribution in the corpus record. They are not copied into validation or held-out test.

Most generated drawings, including the CAD-host interface diagrams, are original synthetic schematics. They are labelled as such and are not represented as screenshots of commercial CAD applications. The real Swiss images are architectural floor-plan references, not application-interface screenshots.

## What the 500-step result can establish

The notebook preflights JSONL splits, image paths, host coverage, record counts and the exact 500-step training target before GPU work. It then audits the corpus, trains the candidate, evaluates the full 45-record held-out test split, compares baseline and candidate evidence, verifies the adapter and writes a machine-readable receipt plus an artifact bundle.

A successful training receipt proves only that the requested training/evaluation workflow completed. It does not prove the model is an accurate engineering designer, that it can independently operate AutoCAD/Revit/FreeCAD/BIMCraft, or that native objects survive save/reopen. Those are separate host acceptance gates documented in docs/next-ai/NATIVE_AUTOCAD_REVIT_FREECAD_BIMCRAFT_TEST_FIXTURES.md.

The pilot must not be promoted solely because training loss falls. Compare schema validity, clarification correctness, room-box geometry, opening schedule structure, tool/application selection and held-out results; then test approved proposals in each actual native host.