# Next 3D

Next 3D is a desktop selector for two independent native engineering applications:

- **NextCAD** - the original FreeCAD application with a NextCAD product name and a permanent `Next AI` workspace.
- **Next BIM** - the original BIMCraft application with a Next BIM product name and a permanent `Next AI` workspace.

Each app keeps its own native modelling engine, project/document format, APIs, workbenches, undo history and workflows. They are not merged. Civil 3D is not part of this project.

## Native source in this repository

The original source is connected as pinned Git submodules:

- `upstream/FreeCAD` -> `FreeCAD/FreeCAD` at `00cb280454069966a2fb0a8e7dc184c46e7b38b3`.
- `upstream/BIMCraft` -> `IPedrax/BIMCraft` at `a0c57b738e308d433ab4b8c0c93d7fff9e53bc1b`.

FreeCAD's nested dependencies are pinned by FreeCAD itself and are fetched recursively. To work on the selected Next AI branch:

```bash
git clone --recurse-submodules --branch nextcad https://github.com/28royalpapi/Next3D.git
cd Next3D
bash scripts/apply-source-patches.sh
```

See [NATIVE_SOURCE.md](NATIVE_SOURCE.md) for source revisions, patch scope and build commands. Five separate AI research repositories are pinned under `research/ai-reference/`; their original licences and code remain independent. The native build workflow fetches only `upstream/FreeCAD`, `upstream/BIMCraft` and FreeCAD's own nested dependencies.

## Next AI

The first law is: **understand the native application before allowing AI to operate it.** The AI must use each application's real commands and model, ask when important design information is missing, validate native results and preserve undo/editability.

- [Next AI foundation and first law](docs/next-ai/FOUNDATION.md)
- [Application capability inventory](docs/next-ai/CAPABILITY_MATRIX.md)
- [BIMCraft's 215-command native catalogue](docs/next-ai/catalogs/BIMCRAFT_NATIVE_COMMANDS.v1.json)
- [NextCAD source workbench index](docs/next-ai/catalogs/NEXTCAD_WORKBENCH_SOURCE_INDEX.v1.json)
- [Pinned third-party AI research projects](docs/next-ai/THIRD_PARTY_AI_RESEARCH.md)
- [Dataset, training and evaluation plan](docs/next-ai/DATASET_AND_EVALUATION.md)
- [Integration architecture and implementation order](docs/next-ai/INTEGRATION_ARCHITECTURE.md)
- [Native action-plan schema v1](schemas/next-ai-action-plan.v1.schema.json)

NextAI has moved beyond a workspace-only concept. The repository now contains a NextCAD adapter with a local-only provider path, live workbench/document discovery, a starter typed tool registry, plan approval and transactional execution; a Next BIM native assistant wired to the bundled local NextAI runtime at `127.0.0.1:8001`; a 215-registration BIMCraft command catalogue; engineering knowledge/skill curriculum; and data-preparation, native-trace validation, training and evaluation pipelines.

The repository now also contains a 3,000-optimizer-step Qwen3.5-0.8B candidate exported as a Q4_K_M language model plus a Q8_0 vision projector. The platform-specific `llama-server` runtime is packaged under `runtime/NextAI`; the launcher validates its manifest and hashes, then starts it locally at `127.0.0.1:8001` as `next3d-nextai`, with no API key or cloud fallback. Install the matching `nextai-runtime-Linux`, `nextai-runtime-Windows` or `nextai-runtime-macOS` Actions artifact beside the launcher so that `runtime/NextAI` is present in the Next3D root. The automated NextCAD and Next BIM inference smoke checks have not passed yet, so this is a candidate for local/manual testing—not an accepted autonomous engineering operator. The current three-OS native build, round-trip and remaining test results are recorded in [BUILD_STATUS.md](BUILD_STATUS.md).

## NextAI structural design and 4D construction

Structural design and construction planning are built into the NextAI engineering system inside Next3D. NextAI reads the active building model and its architectural/MEP context in AutoCAD, Revit, FreeCAD or BIMCraft. A user-selected external reasoning model performs the requested structural calculations; NextAI validates the brief, exact code profile, provider/model binding, calculation completeness, checks, reinforcement geometry and provenance before preparing approval-gated native drawing actions.

- [NextAI structural design and 4D rules](docs/next-ai/STRUCTURAL_DESIGN_AND_4D.md)
- [Structural-design implementation boundaries](apps/NextAI/STRUCTURAL_DESIGN.md)
- [NextAI 4D scene builder](apps/NextAI/4d/README.md)
- [NextAI structural planning curriculum](training/nextai/operator_phase3/NEXTAI_STRUCTURAL_PLANNING_CURRICULUM.v1.json)

The current workflow checks reinforced-concrete briefs, external calculation candidates, reinforcement paths, drawing-sheet registers and crew/equipment-linked schedules, with optional capacity-based resource levelling and explicit user-reported progress. It does not yet create or accept native structural/rebar objects across all four installed hosts, independently verify a structural calculation, or issue construction drawings. The Blender output is a separate hash-verified 4D presentation, not a replacement for the native project.

## Selector

- `apps/Next3DLauncher/main.py` - cross-platform Python/Tkinter selector.
- `tests/test_launcher.py` - launcher tests.
- `scripts/capture_selector.py` - selector screenshot and card-callback smoke helper.
- `.github/workflows/launcher-visual-smoke.yml` - selector checks on Ubuntu, Windows and macOS.

## Build verification

`.github/workflows/native-application-build.yml` builds NextCAD and Next BIM from the pinned sources. Its Linux-focused evidence path builds both applications and attempts native trace collection plus real GUI launches; a full Linux/Windows/macOS matrix is available as a separate dispatch option.

A source checkout, passing unit tests or a selector screenshot does not prove a native application is accepted. Native build, launch, model edit and save/reopen evidence is tracked in [BUILD_STATUS.md](BUILD_STATUS.md). The applications must pass those checks before they are called complete.
