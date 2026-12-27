# NextAI native CAD/BIM host test fixtures and operator acceptance

**Current test targets:** AutoCAD 2025, Revit 2025, FreeCAD 26.3 and BIMCraft 0.12.

This is a practical test kit for running NextAI against real application documents. The sample files and developer SDKs are free to download where stated; that does **not** make AutoCAD or Revit desktop licences free. Do not use a compile result as proof of native runtime operation.

## 1. Free fixtures and SDKs

### AutoCAD 2025

- [Autodesk AutoCAD Sample Files](https://www.autodesk.com/support/technical/article/caas/tsarticles/ts/6XGQklp3ZcBFqljLPjrnQ9.html). Autodesk says these sample DWGs apply to AutoCAD 2010 and later. Start with **Architectural Example (Imperial)**, **Architectural - Annotation, Scaling and Multileaders**, and **Blocks and Tables (Metric)**. The last file is useful for block/layer/table regression.
- [AutoCAD .NET API developer portal](https://aps.autodesk.com/developer/overview/autocad-api).
- [ObjectARX SDK](https://aps.autodesk.com/developer/overview/objectarx-autocad-sdk). Autodesk makes the SDK available at no charge. The AutoCAD desktop host still requires an appropriate Autodesk licence.
- First pinned build target: AutoCAD 2025 .NET 8 (AutoCADYear=2025, AutoCADRuntime=net8). Build against its version-matched API assemblies/package; do not copy a 2027 assembly into the 2025 plug-in.

### Revit 2025

- [Revit 2025 Sample Project Files](https://help.autodesk.com/cloudhelp/2025/ENU/Revit-GetStarted/files/GUID-61EF2F22-3A1F-4317-B925-1E85F138BE88.htm). Use the **Snowdon Towers** sample set (Architecture, Electrical, Facades, HVAC, Plumbing, Site, Structural) as a coordinated fixture. The same page links basic and advanced architectural, structural and MEP sample RVT files.
- [How to Use the Snowdon Towers Sample Project](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-GetStarted/files/GUID-5DA26FF7-85B3-4E9D-A9F2-FADDD02D88D6.htm). The sample disciplines share a coordinate system and can be linked for model coordination.
- [Revit API and SDK developer portal](https://aps.autodesk.com/developer/overview/revit-api). Autodesk publishes the SDK samples and versioned API reference material. The Revit API assemblies are also installed with the licensed Revit desktop product.
- [Revit roof sample files](https://help.autodesk.com/cloudhelp/2027/ENU/Revit-GetStarted/files/GUID-785EDA82-B8DD-4BF3-A508-E7FC4860E24D.htm) and [stair/railing sample files](https://help.autodesk.com/cloudhelp/2027/ENU/Revit-GetStarted/files/GUID-899499DB-C96A-4C66-8500-0CC4E3FD62B1.htm).
- First pinned build target: Revit 2025 .NET 8 (RevitYear=2025, RevitRuntime=net8) for the 2025.4 API package. Revit 2025 updates from 2025.5 onward require the matching .NET 10 build. Use the installed update's supported runtime.

### FreeCAD 26.3

- [Official FreeCAD 26.3 download](https://github.com/FreeCAD/FreeCAD/releases/tag/26.3). The portable Windows archive is suitable for a clean test environment and does not require a paid host licence.
- [BIM/Arch Workbench documentation](https://github.com/FreeCAD/FreeCAD-documentation/wiki/BIM_Workbench).
- The current native multi-storey workflow pins the FreeCAD 26.3 portable archive by SHA-256 and runs a real FreeCADCmd macro. It tests native floors, slabs/voids, dog-leg stair geometry, hosted door/window objects, roof forms and combined TechDraw elevations, then saves, closes, reopens and rechecks the FCStd file.

### BIMCraft 0.12

- The current [BIMCraft upstream project](https://github.com/IPedrax/BIMCraft) is used as the CLI/native project fixture.
- The acceptance workflow builds BIMCraft from source, applies the NextAI integration patches, builds its native CLI and runs a command-driven project save/reopen scenario.
- BIMCraft commands are version-dependent. At runtime NextAI must inspect list_commands and the open model, then use exact live command IDs and schemas. A headless CLI pass is not evidence that the desktop Assistant palette is loaded or that a human-facing desktop session works.

## 2. Run the installed AutoCAD 2025 test

The AutoCAD adapter already registers the command **NEXTAIACCEPTANCE** in NextAIHostAcceptanceCommands.cs.

1. Install/open a licensed AutoCAD 2025 desktop session and build/load the matching NextAI 2025 plug-in.
2. Open a **new blank drawing**. The command deliberately refuses a populated drawing so it cannot mix acceptance objects with user work.
3. Load the plug-in with AutoCAD's **NETLOAD** command, selecting the built NextAI.AutoCAD.dll.
4. Enter **NEXTAIACCEPTANCE** at the AutoCAD command line and confirm **Run**.
5. Inspect the generated DWG and receipt under %LOCALAPPDATA%/NextAI/acceptance/.

The current acceptance verifies four native 2D room layouts, wall/partition layers, room labels, dimensions, one door and two window representations, plus DWG save/reopen and the reopened entity/layer inventory.

### AutoCAD edit, native Undo and actual close/reopen

After `NEXTAIACCEPTANCE` writes the acceptance drawing, open the resulting `%LOCALAPPDATA%/NextAI/acceptance/nextai-autocad-native-acceptance.dwg` as the active drawing. The additional commands are registered in the same plug-in:

1. Run `NEXTAIEDITUNDO` and select one of the generated native curves. The command records its geometry, then commits a 500-unit move.
2. Use AutoCAD's own Undo (Ctrl+Z or `U`) once.
3. Run `NEXTAIVERIFYUNDO`. It checks that the original geometry is restored and saves with `QSAVE`.
4. Close the acceptance DWG in AutoCAD, reopen that exact DWG, and run `NEXTAIVERIFYREOPEN`.
5. Inspect `%LOCALAPPDATA%/NextAI/acceptance/nextai-autocad-edit-undo-acceptance.json`. It reports PASS only when the entity handle still resolves and its geometry matches the pre-edit baseline after reopening.

These commands refuse to operate on drawings other than the isolated NextAI acceptance file. The real Undo and close/reopen are intentionally performed in the AutoCAD desktop UI, not simulated by a database-only test.

**Known AutoCAD limitation:** this acceptance is a native 2D plan workflow. Its receipt explicitly says that the current AutoCAD builder does not generate a 3D roof or combined elevations. Passing this test does not mean AutoCAD has passed full multi-storey BIM, roof or elevation acceptance, and it does not test the LLM's independent brief reasoning.

## 3. Run the installed Revit 2025 test

The Revit add-in registers a ribbon button named **Native Test** backed by NextAINativeAcceptanceCommand.cs.

1. Install/open a licensed Revit 2025 project session and build/load the matching NextAI 2025 add-in.
2. Open a saved copy of the Snowdon Towers Architectural sample (or another saved RVT test project). The acceptance rejects unsaved projects and family documents.
3. Use the NextAI ribbon's **Native Test** button and confirm the separate test copy.
4. Inspect the new acceptance RVT and receipt under %LOCALAPPDATA%/NextAI/acceptance/.

The command leaves the original fixture untouched. It saves a separate copy, creates two independent levels/floor plans with different floor-plate sizes and a shifted first floor, creates native Revit Walls and bounded Rooms, creates wall-hosted door/window FamilyInstances, adds a stair plan detail, saves, reopens the project and verifies the native objects.

The acceptance builder also adds a dedicated unhosted Revit Wall outside the generated floor plate, tagged `NextAI native edit undo acceptance fixture`; no generated door/window host or customer wall is used for the edit test.

The NextAI ribbon also exposes **Edit + Undo** and **Verify Reopen**. Run **Edit + Undo** while the generated `nextai-revit-native-acceptance.rvt` is active. It moves only that tagged test wall in a named Revit transaction, posts Revit's own Undo command, checks that the wall returns to its recorded baseline, and saves the acceptance project. Then close the acceptance RVT in Revit, reopen that exact file, and click **Verify Reopen**. The final command reads the sidecar receipt, resolves the same wall by its stable UniqueId and checks that its geometry still matches the pre-edit baseline. Its receipt is `%LOCALAPPDATA%/NextAI/acceptance/nextai-revit-edit-undo-acceptance.json`.

The close/reopen is intentionally completed by the desktop tester. The add-in does not call `OpenAndActivateDocument` from an Idling event; Autodesk documents that API's event-context restrictions.

**Known Revit limitation:** the current stair is represented by 2D Revit DetailCurve objects, not a native 3D Revit Stair. The test does not generate structural floor slabs, a native roof or four whole-building elevations. The receipt records these limitations explicitly. Passing this test is not full Revit engineering acceptance.

## 4. FreeCAD native test

The GitHub Actions workflow .github/workflows/nextai-freecad-multistorey-acceptance.yml downloads the official FreeCAD 26.3 portable archive, verifies its SHA-256, runs scripts/accept_nextai_freecad_multistorey.FCMacro, and uploads the native FCStd project plus JSON receipt.

The scenario checks independent ground/first floor plans, upper-floor setbacks, door/window wall hosting, dog-leg stair flights/landing, slab openings, native roof types, combined front/rear/left/right TechDraw elevations and a save-close-reopen round trip.

This is a real native FreeCADCmd execution, not a desktop GUI/palette-first-launch test. The saved model and receipt are the evidence; queued or pending CI is not a pass.

## 5. BIMCraft native CLI test

The workflow .github/workflows/nextai-bimcraft-cli-acceptance.yml builds the patched BIMCraft desktop source and native CLI, then runs scripts/run_nextbim_ai_acceptance.py. The job creates native walls/floors and validates persisted project state after reopening. It uploads the saved projects and receipt.

**Known boundary:** it is headless CLI acceptance; the interactive desktop Assistant/palette still requires a separate in-application startup test.

## 6. Test the model's reasoning separately from the adapter

The native application test only checks what the adapter can do when it receives an approved proposal. For each host, the operator evaluation must also run the same 50+ brief variants against the frozen model before approval. The test harness should capture:

- whether it asks the missing question (bungalow vs multi-storey, plot vs footprint, room schedule, opening counts and roof form);
- whether each level receives its own floor plate, room schedule and stable IDs;
- whether generated room boxes stay inside their floor plate and do not overlap;
- whether it identifies the correct host operations and refuses unsupported operations;
- whether errors are inspected and corrected without leaving a corrupt or partially modified model;
- whether the final native project and drawing views survive save/reopen.

Keep the base 6,000-step model and 500-step candidate on the same held-out examples. Report exact-match/schema validity, room-box geometric validity, clarification accuracy, application/tool selection, native execution and save/reopen as separate measurements. The 500-step pilot is an experiment, not a guarantee of mastery. Do not start a 12,000-step continuation merely because a 500-step pilot has completed.

## Evidence levels

- **Source implemented:** a builder or adapter exists in the repository.
- **API compile:** the adapter compiles against the pinned SDK; no host runtime has been exercised.
- **Host loaded:** the plug-in is loaded in the named desktop application.
- **Native operation:** the approved task modifies real native objects and returns an inspectable receipt.
- **Save/reopen:** those objects and relationships survive closing and reopening the saved document.
- **Engineering acceptance:** an independent review verifies dimensions, spatial logic, discipline coordination and the specified jurisdiction/design basis. Geometry validity alone is not engineering approval.

Do not report a host as fully working based only on compilation, a generated schematic, or a headless test. A release statement must name the exact host version, acceptance command/workflow, test scope, limitations and receipt.
