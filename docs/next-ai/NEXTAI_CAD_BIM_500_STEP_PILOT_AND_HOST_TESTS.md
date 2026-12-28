# NextAI CAD/BIM operator pilot and host-test matrix

Date: 17 December 2026  
Branch: `nextai-deep-training`

## 1. The next training experiment is deliberately small

The separate private Kaggle pilot is configured for **500 optimizer steps** against the Qwen3.5-0.8B student. It does not resume or overwrite the earlier 6,000-step training run.

The current generator creates 270 authored examples:

| Split | Records | Purpose |
|---|---:|---|
| Train | 210 | Operator behaviour and native-schema proposals |
| Validation | 30 | Model selection / checkpoint comparison |
| Test | 30 | Held-out comparison only |

It creates original schematic image assets for paired ground/first-floor plans, four-side whole-building elevations, individual electrical/mechanical/plumbing sheets, room-box and overlap examples, plus a schematic interface map for AutoCAD, Revit, FreeCAD and BIMCraft. It does **not** scrape random plan images from Pinterest or commercial drawing libraries.

The visual assets are authored schematics, not captured screenshots of the commercial applications. Every generated row is marked as an authored synthetic learning example. The manifest claims zero native execution traces. Do not treat this corpus as evidence that a model has already operated CAD.

The pilot is set to:
- 500 optimizer steps;
- micro-batch 1, gradient accumulation 2;
- sequence length 2,048;
- LoRA rank 8;
- base model `Qwen/Qwen3.5-0.8B`;
- separate validation and test splits;
- no Hugging Face upload and no GGUF export.

A 500-step receipt is a training-run acceptance, not engineering mastery. The candidate should only be kept if held-out behaviour improves without regressions and the actual host acceptance tests pass.

## 2. What the curriculum teaches

The authored scenarios include:
- asking bungalow versus upper floors before choosing a staircase or multi-storey operation;
- not mistaking two apartments on one ground floor for a multi-storey building;
- plot boundary, setback/buildable envelope, floor plate and internal room boxes as different geometries;
- room naming, stable room IDs, area, grid position, room adjacency and overlap rejection;
- separate ground and upper floor programs, independent footprints and setbacks;
- hosted door/window schedules;
- roof form and combined front/rear/left/right whole-building elevations;
- separate electrical, mechanical and plumbing discipline workflows;
- inspect/propose/approve/execute/recompute/recover/save behaviour;
- differences in actual command/API capability between the four hosts.

The generator provides complete example proposals as well as clarification-only examples. Those proposals use the same JSON output shape as the in-host assistant: `message`, `brief_updates`, `floor_plan`, and `building_spec`. They do not train the model to invent host commands, Python macros or direct code execution.

## 3. Host truth table

| Host | Current native capability reviewed | Material limitation that must be visible to the operator |
|---|---|---|
| FreeCAD | Native Arch walls/spaces/building parts; hosted openings; independent multi-storey floor plates; slabs/voids; native stair solids; five roof geometry types; combined four-side TechDraw elevations | Roof coverings, rafters, gutters/rainwater design and complete engineering/code checks are not included. Save/reopen must be verified by the live acceptance receipt. |
| AutoCAD | Editable 2D DWG wall strips, room labels, dimensions and opening plan symbols; multi-storey 2D plans placed side-by-side; 2D stair details | This builder does not create a 3D coordinated building, 3D stair, floor slabs, roof geometry or whole-building elevations. It is a CAD drafting deliverable, not semantic BIM Rooms. |
| Revit | Native Levels, Walls, bounded Rooms/Room Tags and hosted door/window family instances; independent floor plates and 2D stair plan details | The current builder's stairs are DetailCurves, not a 3D Revit Stair. It does not create floor slabs, roof geometry or combined elevations. Current save/reopen status remains unperformed. |
| BIMCraft | Runtime command catalogue and active model must be inspected before every proposed action | Do not claim support for a building operation unless the running BIMCraft version exposes the required command and parameter schema. |

The host training profiles and the DWG/Revit receipts now state these distinctions explicitly. A successful 2D AutoCAD drawing must never be described as a complete 3D BIM building.

## 4. AutoCAD 2025 test path

The first practical AutoCAD target is one desktop release line, **AutoCAD 2025**. The add-in runtime must match the installed 2025 update: .NET 8 before Update 1.4, or .NET 10 from Update 1.4 onward. This is selected at build time; an API compile is not the same thing as a live AutoCAD test.

A native acceptance command has been added:
1. Start AutoCAD 2025 and open a new blank drawing.
2. Load the signed/installed NextAI AutoCAD add-in.
3. Run `NEXTAIACCEPTANCE` in the command line and confirm the explicit test prompt.
4. The command creates a four-room native 2D plan with one door and two windows, writes a DWG under `%LOCALAPPDATA%\\NextAI\\acceptance`, reopens that DWG through the AutoCAD database API, and checks the required wall/label/dimension/door/window layers and model-space entity inventory.
5. The JSON receipt reports PASS/FAIL and the exact DWG path.

This checks the native AutoCAD API drawing and persistence route. It does **not** test whether the language model independently understood a user brief, and it explicitly reports that this builder did not generate a 3D roof or elevations.

Autodesk's Core Console can batch-process DWGs and run supported .NET/ObjectARX code, but it is not a substitute for the desktop palette test: Autodesk documents that UI libraries such as WPF and `AcMgd.dll` must not be used by Core Console add-ins.

## 5. Revit test project

Use Autodesk's official **Snowdon Towers** sample project set as the Revit coordination fixture. The 2026 sample includes separate Architectural, Site, Façades, Structural, Plumbing, HVAC and Electrical RVTs, plus a point cloud. Autodesk states that the models share the same coordinate system and supplies view templates for coordination.

Suggested host test sequence:
1. Open the Architectural RVT in the installed Revit version.
2. Link the HVAC, Electrical and Plumbing sample RVTs using the common internal origin.
3. Inspect levels, wall types, door/window family types, spaces/rooms, service equipment, conduits, pipes and ducts before issuing a write.
4. Run the NextAI panel through Revit's ExternalEvent path.
5. Test one approved architectural change at a time, verify actual elements and relationships, then save a separate test copy and reopen it.
6. Run MEP coordination checks against the same room/level/shaft references. Do not report sizing, loads, clash-free status or code compliance unless actual calculations and checks have run.

Revit does not provide a local standalone RevitCoreConsole in current versions; the live API test must run inside desktop Revit (or in a separately configured cloud automation environment). An API compilation matrix alone is not runtime acceptance.

## 6. Release evidence labels

Every result must be labelled with one of these distinct states:
- `SOURCE_IMPLEMENTED`: code/skill/contract exists.
- `COMPILE_PASS`: adapter compiles against the selected API target.
- `HOST_RUNTIME_PASS`: the operation executed inside the actual application.
- `GEOMETRY_PASS`: native objects, topology, dimensions, relationships and recompute were checked.
- `SAVE_REOPEN_PASS`: saved file was closed/reopened and the expected objects were verified.
- `ENGINEERING_ACCEPTANCE_PASS`: discipline-level design calculations, coordination and applicable code checks were independently validated.

Do not promote one state into another. In particular, synthetic training images and API compile tests do not prove host runtime behaviour.

## Official test resources

- Revit sample project files: https://help.autodesk.com/cloudhelp/2025/ENU/Revit-GetStarted/files/GUID-61EF2F22-3A1F-4317-B925-1E85F138BE88.htm
- Snowdon Towers model coordination: https://help.autodesk.com/cloudhelp/2026/ENU/Revit-GetStarted/files/GUID-5DA26FF7-85B3-4E9D-A9F2-FADDD02D88D6.htm
- AutoCAD Core Console and API limitations: https://help.autodesk.com/cloudhelp/2026/ENU/AutoCAD-Core-Console/files/AUTOCAD_CORE_CONSOLE.html
- Autodesk free trial / eligible student access: https://www.autodesk.com/free-trials
