# Shared building-model engine candidate review

## Candidate evaluated

- Repository: https://github.com/3dneweraai/3d-new-era-ai
- Pinned revision: `3b9bf5909f8050e6b27e9fcf20a055e72b00fecb`
- Declared workspace licence: MIT OR Apache-2.0; both licence texts are included upstream.
- Evaluation boundary: source audit and Rust domain/MCP tests, headless only. No GUI is launched and no upstream code is copied into production adapters at this stage.

## Why it is relevant

The source has a shared project/document model with commands and undo/redo; storey add/select/update/delete; straight, L, U and spiral stair geometry; stair openings cut into the storey above; hip, gable and shed roof generation; and electrical, plumbing and lighting model/check APIs.

This is materially closer to a shared building model than a chat prompt that emits a list of unrelated rectangles. It is a candidate geometry/model subsystem, not a proven replacement for NextAI or a turnkey integration.

## Critical limitations

- The project's documented electrical/plumbing standard references include Brazilian NBR standards. We must not label them Nigerian, British, Eurocode or otherwise applicable without a separate sourced jurisdiction pack.
- The repository is its own building-design editor and command model. It is not a drop-in native backend for AutoCAD, Revit, FreeCAD and BIMCraft.
- IFC interoperability, multi-unit apartment brief support, native drawings in all four host applications, and the proposed NextAI conversation/approval flow still need separate technical evaluation.
- A passing upstream Rust suite proves only the tested upstream code paths; it does not prove NextAI's design quality or native host acceptance.

## Decision gate

Do not vendor production code until the pinned core and MCP tests pass and we have completed a small headless scenario covering a multi-storey building, aligned stair opening, generated roof, and explicit electrical/plumbing checks. Keep the license files and upstream attribution if any code is later reused.
