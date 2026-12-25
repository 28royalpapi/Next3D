# NextAI zero-touch native operator — product and release plan

**Status:** implementation contract; not yet desktop-release accepted  
**Product:** NextAI for Windows  
**Target hosts:** AutoCAD, Revit, FreeCAD and BIMCraft only

## 1. Customer experience

The customer is an engineer, drafter or designer, not a software installer. The intended journey is:

1. Download one signed NextAI Windows installer.
2. Install it per-user without needing administrator rights for ordinary per-user installation.
3. The installer detects the CAD/BIM applications and versions already installed.
4. It installs or registers the correct native NextAI integration for each detected host and reports any unsupported or blocked host in ordinary language.
5. The customer opens AutoCAD, Revit, FreeCAD or BIMCraft. A compact NextAI assistant surface is already available inside that application.
6. The local model runtime starts automatically and privately when a supported host is open. The customer does not open a second app, terminal, Python interpreter, MCP console or model server.
7. The customer describes the task, attaches drawings if needed, sees what NextAI is inspecting and planning, approves proposed document changes, and watches the native application create or edit the result.
8. NextAI reports the actual native receipt and verification result. It does not claim success when a host action, geometry check, undo or persistence step failed.

No customer-facing instruction may require editing a PATH, setting an environment variable, installing a .NET/Python SDK, finding a DLL, configuring a local endpoint, or typing a terminal command. If setup cannot complete, the installer should offer a simple Retry, Repair or support report, not a developer error dump.

## 2. The in-application surface

Use the existing host-native extension surfaces; do not build a web chat as the primary authoring experience and do not replace BIMCraft's existing Assistant palette.

| Host | Native container | Product behaviour |
|---|---|---|
| AutoCAD | PaletteSet docked/auto-hide panel | Compact NextAI panel, active DWG context, drawing attachments, activity, proposal approval and actual DWG result |
| Revit | Right-side DockablePane | Same assistant interaction in the active RVT project, with Revit-native proposal and transaction receipts |
| FreeCAD | Right-side QDockWidget in the NextAI workbench | Same interaction inside FreeCAD, using the active document and live workbench actions |
| BIMCraft | Existing native Assistant palette | Brand and use its existing assistant; connect to the active BIMCraft project and exact live MCP/native command catalogue |

The shared visual language should feel like a compact browser-extension side panel: small heading and host/version indicator, conversation history, one message composer, attachment control, a restrained activity/status area, and proposal preview/approval controls only when applicable. The CAD/BIM viewport remains the main workspace. Do not place a second desktop assistant window in the user's required workflow.

## 3. Drawing task applicability

| Drawing/task family | AutoCAD | Revit | FreeCAD | BIMCraft |
|---|:---:|:---:|:---:|:---:|
| Architecture and floor plans | Yes | Yes | Yes | Yes |
| Building-services electrical | Yes | Yes | Yes | Yes |
| Building-services HVAC/mechanical services | Yes | Yes | Yes | Yes |
| Building-services plumbing | Yes | Yes | Yes | Yes |
| Mechanical machining parts and assemblies | Yes | No | Yes | No |

Architecture and building-services reference packages must be independently reconstructed from the same approved source bytes in all four host applications. Mechanical machining drawings are independently reconstructed in AutoCAD and FreeCAD only. Do not import one host's completed model into another host as a substitute for reconstruction. Do not manufacture a Revit or BIMCraft machining workflow that the native product cannot support.

A host may only advertise an operation if its own currently live toolbar/ribbon/workbench/MCP catalogue exposes the exact enabled native action and schema. Similar-looking controls in different hosts are not interchangeable.

## 4. Version detection and release truth

The intended version coverage currently recorded in the compatibility files is:

- AutoCAD 2014–2027. Pre-2021 uses separate .NET Framework legacy adapters; 2021–2024 uses .NET Framework 4.8; 2025 and 2026 need update-specific .NET 8/.NET 10 selection; 2027 uses .NET 10.
- Revit 2014–2027. Pre-2021 uses separate legacy adapters; 2021–2024 uses .NET Framework 4.8; 2025 and 2026 need update-specific .NET 8/.NET 10 selection; 2027 uses .NET 10.
- FreeCAD probe targets: 0.21.x, 1.0.x, 1.1.x and 26.3.x, with the embedded Python/Qt and required native API features probed in the actual application.
- BIMCraft is gated by its live MCP serverInfo version (currently the code requires 0.12.0 or later), negotiated protocol and required live tools.

These are **compatibility targets/mappings, not blanket release acceptance**. Each year/update and each FreeCAD release must be reported separately. The current desktop-operator matrix explicitly says no year is supported until that exact connector installs, loads in the real Windows application, uses the live UI/tool schema, creates and edits native objects, proves the host's real undo, and passes save/close/reopen verification. Do not call all listed years accepted merely because a build mapping or manifest exists.

## 5. Zero-touch installation architecture

The installer should be a single per-user Windows package with a repairable, version-aware installation transaction:

1. Detect installed host product, exact year/version/update, executable/API location and architecture. Do not guess between multiple registered copies.
2. Select a prebuilt connector where permitted and available. Where Autodesk's proprietary API references or licensing require per-customer compilation, keep that build step silent and private to NextAI; never ask the customer to install or configure the build tools.
3. Install the connector in the application's native extension/add-in location and register the host's normal startup mechanism.
4. Verify the installed connector file, manifest, host version and startup registration before reporting success.
5. Preserve the customer's existing host configuration, do not replace or reset existing preferences, and write backups before any preference edit.
6. Install one shared local model runtime and the runtime supervisor in the per-user NextAI directory. All hosts use the same one model process; no host starts a second copy.
7. Add a per-user Windows logon background supervisor. It waits without loading the model while no supported CAD/BIM host is open; it starts the local model when a supported host appears and releases the model after all supported hosts have been closed for an idle grace period.
8. On uninstall, remove only NextAI's startup entry, connectors and runtime components. Never delete customer DWG/RVT/FCStd/BIMCraft project files.

The installer may provision private SDK/build dependencies under the user's local application-data directory where a host-year connector still requires them. This is an internal implementation detail and must not become a customer configuration step. A successful installer run is not the same as desktop native acceptance.

## 6. Shared local runtime

One hidden Windows Runtime Host owns the local llama.cpp process on 127.0.0.1:8001. It must:

- validate the installed model manifest, 6,000-step receipt, Q4_K_M language model, Q8_0 vision projector, GGUF file sizes and SHA-256 values, llama-server.exe hash and local-only settings;
- bind only to 127.0.0.1, use the fixed model alias next3d-nextai, require no API key and never fall back to cloud/remote inference;
- enforce a single-instance mutex and avoid spawning duplicate llama servers;
- monitor the four target host process families and the standalone NextAI desktop app;
- start the local model automatically when a supported host is active, retry a failed server with bounded backoff, write local diagnostics, and stop the model after the idle grace period;
- expose simple ensure and stop entry points for host adapters and installer repair/uninstall;
- remain independent of the customer's PATH, Python, .NET SDK and manual environment-variable settings.

AutoCAD/Revit current and legacy add-ins, FreeCAD and the BIMCraft startup integration must all use this same supervisor. Opening a host panel must not depend on the separate NextAI desktop window.

## 7. One operator contract, host-specific execution

The chat layer must not remain a floor-plan-only interface. Use a host-neutral task envelope with explicit task family and approved scope, for example:

- architecture / room-layout / building assembly;
- electrical building services;
- HVAC/mechanical building services;
- plumbing building services;
- mechanical component / machining-part drawing (AutoCAD and FreeCAD only);
- drawing inspection, dimension extraction, revision, annotation and other supported host-native edits.

Each task passes through the same lifecycle: observe active project and live UI/tool catalogue; interpret the source drawing and confirmed brief; ask one consequential missing question at a time; prepare a validated proposal; wait for explicit approval; execute through the exact host-native operation/schema; inspect actual results; perform requested edits/undo; save, close, reopen and verify when required. Each host retains its own SDK/API/command schemas and native objects.

## 8. First-run and release acceptance

A clean Windows test machine should have no manually installed Python, Node, .NET SDK or model server and should use a standard per-user Windows account.

A host/year acceptance run must prove:

1. installer detects the installed year/update and installs the matching connector without a user-facing technical choice;
2. opening the host automatically loads the compact NextAI panel in the native application;
3. the background supervisor starts the one local model without opening the separate NextAI desktop window;
4. the correct active host/version/project appears in the panel;
5. the panel reads the actual live native UI/tool catalogue and exact schemas;
6. a test drawing is inspected, one consequential question is asked if needed, a proposal is shown, and no write happens before approval;
7. an in-scope drawing is independently created or edited with actual native receipts and independent geometry/semantic checks;
8. a real host undo restores the prior state when the acceptance scenario requests undo;
9. a separate acceptance copy saves, closes and reopens, and the result survives with verified geometry/object identities;
10. uninstall removes the startup process and NextAI connectors without deleting user project files.

The four host applications and every claimed year/version require separate evidence. CI compilation, installer source tests, generated JSON, a preview or a CLI mock are not substitutes for running the actual desktop host.

## 9. Known blockers found in the current source

- The AutoCAD palette, Revit dock and FreeCAD dock already exist; BIMCraft already has a native Assistant palette. These should be unified, not replaced.
- The standalone WPF NextAI window starts and owns llama-server. The modern AutoCAD/Revit panels and BIMCraft provider consume 127.0.0.1:8001 but do not independently guarantee the runtime is running.
- The FreeCAD panel exposes a manual “Check local model” control and does not automatically start the model runtime.
- The modern shared NextAIDesignerControl is centred on an architectural floor-plan JSON contract. Mechanical machining and other domain tasks need an explicit general task/operation envelope and host-specific adapters, not false floor-plan schema reuse.
- The Windows installer currently provisions private .NET/Python build tools and compiles Autodesk add-ins on the customer's PC where needed. That is automatic, but is more fragile than a tested prebuilt connector and requires reliable network/repair handling.
- The compatibility target matrix is wider than the currently accepted native desktop evidence. AutoCAD/Revit 2014–2020 and each later year/update must be individually built and tested. FreeCAD and BIMCraft also need exact-version acceptance.
- The native desktop acceptance matrix is still NOT_ACCEPTED_EDIT_UNDO_DESKTOP_PROOF_MISSING. Do not promote the release to supported until its actual edit/undo/round-trip evidence is available.

## 10. Training and budget boundary

This is a runtime/product engineering workstream, not a reason to increase the agreed Phase 3 target. Phase 3 remains 6,000 additional optimizer steps. Machining examples are a paired AutoCAD/FreeCAD task family only; architecture and building-services MEP remain independent four-host task families. Do not submit training until the existing Phase 2 receipt, adapter fingerprint and Phase 3 dataset gates have passed.
