# NextAI AutoCAD and Revit native acceptance kit

This kit installs only the NextAI Autodesk add-in packages. It does not install an Autodesk product, request an Autodesk password, create a cloud VM, or download a training model. AutoCAD and Revit must already be installed and appropriately licensed on the Windows test PC.

## 1. Select the exact host build

Use the exact year and runtime matching the installed product update. Do not guess between .NET 8 and .NET 10 for the 2025 or 2026 products.

| Product year | AutoCAD runtime | Revit runtime |
|---|---|---|
| 2021–2024 | net48 | net48 |
| 2025 | net8 or net10 | net8 or net10 |
| 2026 | net8 or net10 | net8 or net10 |
| 2027 | net10 | net10 |

## 2. Install the add-in

Extract this kit to a folder the tester can access. Open Windows PowerShell as the same user who runs AutoCAD or Revit. Administrator rights are not required.

AutoCAD example:

```powershell
.\Install-NextAI-Autodesk-Acceptance.ps1 -AutodeskHost AutoCAD -Year 2027 -Runtime net10
```

Revit example:

```powershell
.\Install-NextAI-Autodesk-Acceptance.ps1 -AutodeskHost Revit -Year 2027 -Runtime net10
```

Replace the example year/runtime with the actual installed host. The script installs into the current user's Autodesk plug-in folders and verifies the manifest/payload. Restart the selected Autodesk application after installation.

## 3. AutoCAD native acceptance

1. Start the selected AutoCAD version and open a new blank drawing.
2. Run `NEXTAIACCEPTANCE` and inspect the created native 2D plan.
3. Run `NEXTAIEDITUNDO`, select one NextAI-created native curve in the isolated acceptance drawing, and confirm that it moves.
4. Press Ctrl+Z once (or run AutoCAD's native `U` command).
5. Run `NEXTAIVERIFYUNDO`. It must confirm the original geometry and QSAVE the DWG.
6. Close the acceptance DWG in AutoCAD, reopen the exact same file, and run `NEXTAIVERIFYREOPEN`.

Required AutoCAD receipt:
`%LOCALAPPDATA%\NextAI\acceptance\nextai-autocad-edit-undo-acceptance.json`

The receipt must show `status=PASS`, `undo_status=PASS`, `save_status=PASS` and `close_reopen_status=PASS`.

## 4. Revit native acceptance

1. Start the selected Revit version with a saved project fixture (the Snowdon Towers sample or another saved project).
2. Use NextAI > Engineering Assistant > **Native Test** and confirm creation of the separate acceptance project.
3. The acceptance builder creates two storeys and a dedicated, unhosted test wall outside the floor plate. The edit/undo command is restricted to this tagged wall and the exact acceptance RVT.
4. Use **Edit + Undo**. The add-in moves the tagged wall, invokes Revit's native Undo command, verifies the original endpoints and saves the acceptance RVT.
5. Close the acceptance RVT in Revit, reopen the exact file, and use **Verify Reopen**.
6. Confirm that the receipt reports PASS for edit, undo, save and actual close/reopen.

Required Revit receipt:
`%LOCALAPPDATA%\NextAI\acceptance\nextai-revit-edit-undo-acceptance.json`

The receipt must show `status=PASS`, `undo_status=PASS`, `save_status=PASS` and `close_reopen_status=PASS`.

## 5. Capture evidence

The kit includes `Capture-NextAI-Autodesk-Acceptance-Screen.ps1`. It captures the full Windows virtual desktop and appends a SHA-256 entry to a screenshot manifest. Close unrelated/private windows before capturing because the helper records the entire visible desktop.

Run it once at each stage. For AutoCAD 2027, for example:

```powershell
.\Capture-NextAI-Autodesk-Acceptance-Screen.ps1 -AutodeskHost AutoCAD -Year 2027 -Runtime net10 -Stage addin-loaded
.\Capture-NextAI-Autodesk-Acceptance-Screen.ps1 -AutodeskHost AutoCAD -Year 2027 -Runtime net10 -Stage native-execution
.\Capture-NextAI-Autodesk-Acceptance-Screen.ps1 -AutodeskHost AutoCAD -Year 2027 -Runtime net10 -Stage undo-restored
.\Capture-NextAI-Autodesk-Acceptance-Screen.ps1 -AutodeskHost AutoCAD -Year 2027 -Runtime net10 -Stage reopened
```

Use the same four stages for Revit, substituting `-AutodeskHost Revit` and the installed year/runtime. The captures and `screenshot-evidence.v1.json` are stored under `%LOCALAPPDATA%/NextAI/acceptance/evidence/[host]/[year]/[runtime]/`.

For each host/version/runtime, retain:
- the complete JSON acceptance receipt (do not edit its contents);
- all four PNG screenshots and the generated screenshot manifest;
- the host product/version and exact runtime variant;
- any error/dialog text if a step fails.

Do not report a host as passed from a successful DLL build, a loaded ribbon alone, a screenshot alone, or an incomplete receipt. The host runtime acceptance passes only when native execution, edit/Undo, save and actual close/reopen are all demonstrated in the named Autodesk desktop version.

## Scope boundary

This is a controlled native application acceptance kit. It does not claim full architectural reconstruction, coordinated MEP reconstruction, BIM correctness, code compliance or Phase 3 training-data completion. Those remain separate Phase 3 outcomes and data gates.
