# NextAI native connector acceptance runbook

This is an installed-application test, not a simulation. Run each test in the named desktop product. Use separate acceptance projects; never run against your working project.

## 1. Prepare the current connector build

Use branch nextai-native-connectors-20261228 from PR #23. As of 2026-12-28, CI has passed the configured exact-year Autodesk API build matrix (20/20 modern year/runtime jobs), the 13/13 legacy Autodesk API matrix, and the 30/30 Windows prebuilt add-in/installer matrix. These cover AutoCAD 2015–2027 and Revit 2014–2027 where the matching Autodesk SDK/runtime lane is available. AutoCAD 2014 is included in installer discovery but its exact R19.1/.NET Framework 4.0 local SDK compile remains outstanding because the hosted Autodesk NuGet matrix starts at the AutoCAD 2015 SDK. These are compile/package checks only; they do not count as desktop acceptance in any installed host. The example commands below use 2027; use the matching installed target year and exact SDK when building locally.

From the repository root on Windows, run:

    dotnet build apps/NextAI.Desktop/NextAI.Desktop.csproj -c Release
    dotnet build adapters/autocad/NextAI.AutoCAD/NextAI.AutoCAD.csproj -c Release -p:AutoCADYear=2027 -p:AutoCADRuntime=net10 -p:AutoCADUseNuGetSdk=true
    dotnet build adapters/revit/NextAI.Revit/NextAI.Revit.csproj -c Release -p:RevitYear=2027 -p:RevitRuntime=net10 -p:RevitUseNuGetSdk=true

Install/enable the AutoCAD and Revit add-ins in their matching product installations, and make sure the existing NextAI FreeCAD workbench and BIMCraft local Agent/MCP bridge are installed and enabled. Start NextAI Desktop and select the matching application. A green CI build alone does not constitute native acceptance.

## 2. AutoCAD

1. Start AutoCAD 2027 and create a new blank drawing.
2. Load the updated NextAI AutoCAD add-in.
3. Run NEXTAINATIVELINEACCEPTANCE.
4. Confirm the test. It creates a 5,000 mm native LINE through the shared typed gateway, edits the same handle to 6,000 mm, invokes AutoCAD's own UNDO, checks that the original 5,000 mm line returns, and saves a separate DWG acceptance copy.
5. Close that acceptance DWG. Reopen the exact file named in %LOCALAPPDATA%\NextAI\acceptance\nextai-autocad-native-line-acceptance.json.
6. Run NEXTAIACCEPTANCEVERIFY.
7. The final receipt is nextai-autocad-native-line-acceptance.json. It must say status PASS and include create/edit/undo operation IDs and the reopened DWG hash.

If the command reports an existing acceptance file, archive that file before deliberately starting another run. The test will not overwrite it.

## 3. Revit

1. Start Revit 2027 and open a saved project.
2. Load the updated NextAI Revit add-in and open the NextAI ribbon panel.
3. Click Line Test. Confirm creation of a separate RVT acceptance copy.
4. The runner creates a 5,000 mm native ModelCurve through the gateway and edits it to 6,000 mm. It then posts Revit's actual Undo command.
5. After Revit completes Undo, click Verify Undo. This checks that the original 5,000 mm geometry is restored and saves/hashes the acceptance RVT.
6. Close that RVT, reopen the exact same saved project, and click Verify Reopen.
7. The final receipt is %LOCALAPPDATA%\NextAI\acceptance\nextai-revit-native-line-acceptance.json. It must say status PASS and contain the same ElementId, create/edit request and operation IDs, undo operation ID and saved/reopened RVT hash.

If a prior acceptance RVT already exists, archive it before running another test. The runner does not overwrite it.

## 4. FreeCAD

1. Start the installed FreeCAD GUI.
2. In the Macro menu, choose the repository macro scripts/accept_nextai_freecad_native_line.FCMacro and execute it.
3. The macro creates a separate FreeCAD document, creates a native Draft line from 0 to 5,000 mm through the typed gateway, edits it to 6,000 mm, invokes FreeCAD's actual Std_Undo, and verifies the original geometry.
4. It saves FCStd, closes only its own acceptance document, reopens that FCStd and verifies the native Draft object name/properties/geometry and saved-file hash.
5. The receipt is %LOCALAPPDATA%\NextAI\acceptance\nextai-freecad-native-line-acceptance.json on Windows. It must say status PASS and include create/edit/undo operation IDs and the FCStd hash.

The macro no longer closes an unrelated active FreeCAD document and will not overwrite an existing acceptance FCStd. Archive a previous result before starting a new test.

## 5. BIMCraft

1. Start the installed BIMCraft desktop and open the exact project to test. Enable its local Agent/MCP bridge.
2. Start NextAI Desktop, select BIMCraft, and wait for the live MCP tools and list_commands catalogue to load.
3. Use a native command that the live command catalogue advertises with a machine-readable parameter schema. The connector refuses to guess parameter values from prose-only documentation.
4. Exercise a create operation and an edit operation on the same native object through bimcraft.execute. Confirm that each receipt identifies the native command, schema and affected native object IDs.
5. Ask NextAI to undo the edit using the exact edit receipt. The connector only exposes this tool if the active live catalogue advertises a parameterless undo; it verifies that no later model changes occurred and that undo restores the exact pre-edit model fingerprint.
6. Save the BIMCraft project, close it, and reopen the exact same project.
7. In NextAI Desktop, select BIMCraft and click Verify BIMCraft Reopen. Confirm the prompt only after you have actually saved, closed and reopened the project. The verifier compares the active project identity and current model snapshot with the pre-edit/undo-restored state, and records the reopened BIMC file hash.
8. The final receipt is %LOCALAPPDATA%\NextAI\acceptance\nextai-bimcraft-native-acceptance.json. It must say status PASS, include create/edit/undo identities, native object IDs, model-state hashes and the saved project hash.

BIMCraft's floor-plan builder now places native wall-hosted openings for the evidenced `Simple door` and `Fixed` window presets. It derives the placement point from the referenced room wall and offset, creates a dimensioned native type, and requires the live `type`, `door` and `window` commands to advertise the exact parameters before dry-run. Other presets are rejected until a matching live family/type is selected and verified. Revit now exposes `revit.create_mep_schematic`, which creates editable native DetailCurve/TextNote overlays on the active floor plan and supports receipt-bound undo; it is a 2D schematic tool, not connected Pipe/Duct/CableTray/Conduit systems. BIMCraft's live catalogue exposes native `pipe`, `duct`, `wire`, `ground_conductor`, `down_conductor` and `network` commands through generic `bimcraft.execute`; the composite cross-host MEP orchestration and engineering validation workflow is still outstanding. Do not count schematic overlays as connected MEP systems or engineering validation.

## 6. Capture live host UI and tool-schema evidence

The connector round-trip receipts above prove typed create/edit/native-undo/save/reopen. They do **not** replace the Phase 3 workspace capture. Every positive architecture, MEP, mechanical or edit/undo trace must also be tied to the same running host process/version, a captured screenshot, and the exact live native tool schema and observed UI/MCP surface.

### AutoCAD and Revit

1. Keep the target application open with the intended drawing/project and NextAI add-in active. The add-in refreshes `%LOCALAPPDATA%\NextAI\handoff\connectors\autocad.json` or `revit.json` with its recent live ribbon catalogue and available native tool schemas.
2. From Windows, use a reviewed binding JSON that pins the exact application version and selects ribbon items by exact tab, panel and observed `id` or `command_parameter`. Each row must also pin the exact native tool ID/schema version and an exact Windows UI Automation locator (automation ID, or exact name + control type + parent path). Do not map controls by approximate labels.
3. Build the host manifest:

       python training/nextai/operator_phase3/build_phase3_host_session_manifest.py --host autocad --bindings C:\NextAI\phase3\autocad-reviewed-bindings.json --output C:\NextAI\phase3\autocad-session-manifest.json

   For Revit, use `--host revit` and its own reviewed binding file. The builder checks the fresh connector heartbeat, exact version, live ribbon item, enabled/visible state, tool schema fingerprint and exact UIA locator. It fails closed on stale data, duplicate controls, missing tools or schema drift.
4. With the matching CAD/BIM application in the foreground, capture the actual window:

       python training/nextai/operator_phase3/capture_live_ui_evidence.py --session-manifest C:\NextAI\phase3\autocad-session-manifest.json --output-dir C:\NextAI\phase3\autocad-capture --evidence-root C:\NextAI\phase3

   Use the Revit manifest/output paths for Revit. The script checks the foreground process identity, captures the active window, resolves exactly one enabled UIA control for every ribbon binding, and writes `phase3-ui-capture-bundle.json` plus screenshot/catalogue hashes.

The reviewed binding file is a one-time per-version control-to-tool review. A new host version or changed ribbon/tool schema requires a new review and capture.

### FreeCAD

1. Start the required FreeCAD version, activate the actual workbench being captured (Draft, Sketcher, Part, PartDesign or Arch), and open the intended project.
2. From FreeCAD's embedded Python console, run the following with the privacy decision for the current workspace:

       from NextAIWorkbench.adapter import write_phase3_capture_manifest
       result = write_phase3_capture_manifest(privacy_review={"contains_personal_data": False, "redaction_status": "not_needed"})
       print(result)

   Set `contains_personal_data=True` and `redaction_status="complete"` only after the screenshot/project has actually been redacted. The method reads the active workbench's live QAction/QToolBar state and exact NextAI tool registry; it executes no commands.
3. Run `capture_live_ui_evidence.py` against the returned manifest path while that FreeCAD process is foregrounded. Capture each workbench separately. A Draft capture does not stand in for PartDesign or Sketcher.

### BIMCraft

1. Start BIMCraft with the same project open and the local Agent/MCP bridge connected in NextAI Desktop. The live bridge reports its exact MCP `tools/list`, `list_commands` catalogue, command parameter descriptions, and adapter tool schemas in the connector heartbeat.
2. Build the manifest using the live bridge catalogue, explicit privacy review, and the observed BIMCraft executable name (use the actual process name shown in Task Manager):

       python training/nextai/operator_phase3/build_phase3_host_session_manifest.py --host bimcraft --privacy-review C:\NextAI\phase3\bimcraft-privacy-review.json --process-name BIMCraft.exe --output C:\NextAI\phase3\bimcraft-session-manifest.json

   Replace `BIMCraft.exe` with the exact observed executable name if it differs. This path binds live MCP tools and native command IDs to the advertised `bimcraft.execute` schema; it does not invent a visible ribbon button or invoke a command.
3. Bring the actual BIMCraft window to the foreground and run `capture_live_ui_evidence.py` with the BIMCraft manifest. The screenshot and active process check are still required even though its callable surfaces are MCP commands.

The capture bundle status is deliberately `CAPTURED_READ_ONLY_NOT_YET_A_NATIVE_EXECUTION_TRACE`. It becomes part of a positive training record only when it is paired with a successful host-specific action plan, native action receipts, before/edit/undo/restored state chain, and verified saved native project/reopen evidence. A screenshot/catalogue by itself is not a positive operator trace.

## 7. Run the four-host acceptance gate

After all four final host receipts exist, from the repository root run:

    python scripts/validate_nextai_native_connector_acceptance.py --json-out "%LOCALAPPDATA%\NextAI\acceptance\native_connector_acceptance_gate.json"

It reads the four receipts under %LOCALAPPDATA%\NextAI\acceptance. Missing receipts, missing IDs, failed undo, missing save/reopen, geometry mismatch or file-hash mismatch produce BLOCKED and a nonzero exit. It must return PASS before the native connector gate is satisfied. The command also writes the machine-readable gate report to `native_connector_acceptance_gate.json`; do not hand-edit that report.

For the Phase 3 Kaggle run, include that exact JSON file in a private Kaggle input dataset and attach it alongside the Phase 3 native trace dataset and the Phase 2 final-adapter output files. The notebook verifies that the gate report covers exactly AutoCAD, Revit, FreeCAD and BIMCraft and that all four statuses are PASS. Keep the four original host receipts and native acceptance project files as the underlying evidence; the summary is a launch-gate record, not a replacement for those files.

## Phase 3 is a separate gate

A native acceptance PASS is necessary but not sufficient for the 6,000-step GPU run. The Phase 3 dataset and the verified Phase 2 final adapter must also be present and validated in the Kaggle inputs. The repository status on 2026-12-28 records no complete Phase 3 native training records. The Phase 2 final adapter, training result and configuration were retrieved from the Phase 2 Kaggle output and all four files matched the committed SHA-256 provenance; a private adapter dataset was created, its seven-file inventory was read-back verified, and its slug is listed in the local Phase 3 kernel metadata. The Phase 3 kernel has not been pushed, so this dataset is not yet attached to a published kernel. The Phase 3 trace dataset and four-host acceptance gate are still missing. Keep the intended training budget at exactly 6,000 GPU steps. No CPU substitute is part of this workflow.

## Revit and BIMCraft MEP command boundaries

- Revit: use `revit.create_mep_schematic` with an approved `coordinated_mep_floor_plan` JSON contract. The active view must be a floor plan whose associated level name exactly matches `storey_name`. The builder validates the room/device/route geometry against the declared envelope and creates native Revit DetailCurve/TextNote elements in one transaction. The returned native element IDs are the receipt-bound undo target. The tool does not create connected Revit Pipe, Duct, CableTray or Conduit systems and does not perform sizing, pressure, load, code or clash calculations.
- BIMCraft: the live command catalogue exposes native `pipe`, `duct`, `wire`, `ground_conductor`, `down_conductor`, `level`, `distribution_system` and `wire_type` commands through the generic execute surface. Query the live project level, system and type choices before using them; never invent type names, levels, offsets or sizes. `network` is a non-mutating analysis command and is not an undoable drawing operation.
- Source policy: the automated Innerscene download endpoint returned 11 anti-bulk-download guard decoys and HTTP 429 for M-101. Those decoy DXFs are rejected and must not be used. The four approved preview PNGs remain valid visual references, but original source files and the full same-building MEP set are still outstanding.
