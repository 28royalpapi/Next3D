# NextAI local MCP server

This is the local MCP entry point for the Windows NextAI workspace. It uses the MCP **stdio** transport and reads the same per-user native-host registry and action handoff used by NextAI Desktop and the four native adapters.

It is intentionally not a hosted service. The executable does not open an HTTP listener, require a public URL, send telemetry, or call a cloud model.

## Build and publish

From the repository root on Windows:

```powershell
dotnet publish apps/NextAI.McpServer/NextAI.McpServer.csproj -c Release -r win-x64 --self-contained true /p:PublishSingleFile=true -o "$env:LOCALAPPDATA\NextAI\Mcp"
```

This creates a local `NextAI.McpServer.exe`. The standalone NextAI Desktop and a selected native host must be installed/running for tool discovery and approval-gated native operations.

## Local MCP clients

For an MCP client that supports stdio servers, add a server entry using the full path to the executable. The exact settings-file location depends on the MCP client.

Example configuration shape:

```json
{
  "mcpServers": {
    "nextai": {
      "command": "C:\\Users\\YOUR_USER\\AppData\\Local\\NextAI\\Mcp\\NextAI.McpServer.exe",
      "args": []
    }
  }
}
```

Replace `YOUR_USER` with the Windows profile folder on that computer. Keep this local configuration private; it should not be committed with credentials or user-specific paths.

## Optional ChatGPT connection through OpenAI Secure MCP Tunnel

ChatGPT does not directly connect to a local `localhost` endpoint. OpenAI's Secure MCP Tunnel supports a local stdio command, so the tunnel client can launch this executable in the same Windows trust boundary without making the NextAI MCP server public.

1. Publish the executable using the command above.
2. Obtain a tunnel ID and a runtime API key through the intended OpenAI Platform organization/workspace. Do not put the key in this repository or in the MCP JSON settings file.
3. Install the current `tunnel-client` release from the official OpenAI instructions.
4. Configure a local stdio profile. The documented command shape is:

```powershell
tunnel-client init --sample sample_mcp_stdio_local --profile nextai-local --tunnel-id <TUNNEL_ID> --mcp-command "$env:LOCALAPPDATA\NextAI\Mcp\NextAI.McpServer.exe"
tunnel-client doctor --profile nextai-local --explain
tunnel-client run --profile nextai-local
```

5. Keep `tunnel-client` running, then add the corresponding custom MCP server in ChatGPT and select **Tunnel** as its connection method. Associate the tunnel with the ChatGPT workspace that will use it.

This setup has an outbound dependency on OpenAI for the tunnel and ChatGPT reasoning. The CAD/BIM host bridge and MCP server remain on the Windows computer; no NextAI VPS or public MCP endpoint is required. The local NextAI Desktop product continues to work without ChatGPT, the tunnel or an OpenAI API key.

## Available tools

| Tool | Purpose |
|---|---|
| `nextai.workspace_status` | Read recent status for the four native hosts. |
| `nextai.list_native_tools` | Discover the exact typed tools, schemas and hashes from one connected host. |
| `nextai.floor_plan_contract` | Read the single-storey millimetre-based floor-plan contract and geometry limits. |
| `nextai.geometry_design_contract` | Return the host-independent general geometry intent schema for curves and 3D primitives. |
| `nextai.inspect_geometry_design` | Validate a design, coordinate frame, uncertainty state and exact live native capability requirements without writing to a host document. |
| `nextai.compile_geometry_design` | Compile supported geometry into exact live host tools and a typed, approval-ready native action sequence. |
| `nextai.building_model_contract` | Read the shared multi-storey design-intent contract, including rooms, walls, openings, voids, stairs, 3D intent, MEP and uncertainty handling. |
| `nextai.request_building_model` | Validate a shared building intent and compile it into the selected host's live native floor-plan tool for local approval, subject to that host's current capabilities. |
| `nextai.sketch_observation_contract` | Return the required schema for vision-extracted or human-traced sketch strokes, source provenance and user-confirmed scale. |
| `nextai.select_sketch_image` | Open a local Windows picker to select a PNG/JPEG sketch and calculate its real SHA-256. Does not transmit image bytes. |
| `nextai.get_active_sketch_image` | Re-read and verify the selected local image, then return it as MCP image content to the connected reasoning client. This is the explicit image-sharing action. |
| `nextai.preview_sketch_geometry` | Calibrate and snap supplied vector strokes into millimetre geometry with topology warnings. Returns a review-only preview; it does not inspect pixels or execute native geometry. |
| `nextai.request_floor_plan` | Submit a full floor-plan JSON to the exact live `<host>.create_floor_plan` tool for local Windows approval. |
| `nextai.request_native_action` | Propose one exact live native tool call for local Windows approval. |
| `nextai.request_native_action_sequence` | Propose 1–256 exact live typed native operations (subject to a 256 KB total argument limit) for one Windows approval; Desktop executes serially and stops on the first missing/failed verified receipt. The sequence is not atomic. |
| `nextai.action_status` | Check whether a single action or drawing sequence is awaiting approval, approved/ready, executing, rejected/blocked, failed or succeeded. |
| `nextai.recent_native_receipts` | Read recent successful receipts for the active native document. |
| `nextai.get_architectural_governance` | Retrieve the installed model-independent governance framework and the 24 architectural rulebook modules. |
| `nextai.get_architectural_rulebook` | Retrieve one AR-01..AR-24 module and its registered core invariants, with draft/partial status preserved. |
| `nextai.get_building_typology` | Retrieve one building-type/occupancy catalogue entry and its associated specialist rulebook modules. |
| `nextai.native_capability_catalog` | Discover exact, fresh, hash-verified live tools from the connected AutoCAD, Revit, FreeCAD and BIMCraft hosts. |

The shared building-model intent schema is versioned at `adapters/universal-host/building-model-intent.schema.v1.json`, embedded into the MCP server, and returned by `nextai.building_model_contract`. The companion Python validator checks multi-storey coordination, vertical circulation, 3D intent and the explicit uncertainty register; a valid planning payload still does not execute native geometry.

## Architectural rulebooks drive the reasoning model

The architectural governance framework, rulebook registry, individual-rule schema, core invariants and building-type catalogue are embedded as Next3D MCP server resources. They are not model weights and do not require a fine-tuned or newly trained LLM.

For an architectural task, the MCP server instructions require the connected reasoning model to:
1. Retrieve `nextai.get_architectural_governance`.
2. Retrieve the applicable AR-01..AR-24 modules with `nextai.get_architectural_rulebook`.
3. Retrieve the applicable building-use/occupancy entry with `nextai.get_building_typology`.
4. Inspect the actual connected host's live tools with `nextai.native_capability_catalog` and/or `nextai.list_native_tools`.
5. Propose a host-independent design, validate its known constraints, then use only the exact live tool ID and schema exposed in MCP `tools/list`.

The rulebook tools are read-only. A catalogue entry or draft rule is not a completed rulebook, legal compliance result or approval. Mandatory code values require project-specific source and edition verification. Missing active rules remain unresolved rather than passing.

## Semantic architectural model v2

The read-only MCP tool `nextai.architectural_building_model_v2_contract` returns the v2 semantic contract for multi-building sites, irregular polygons and multipolygons, interior holes, line/arc/cubic-Bezier/rational-NURBS boundaries, coordinate frames, multiple grid types, semantic spaces, walls, hosted openings, voids and vertical routes.

The v2 host-neutral Python validator is in `adapters/universal-host/architectural_building_model_v2.py` and is exercised by a dedicated CI workflow. It checks topology, containment, area, holes, room overlap, grids, coordinate transforms, wall/opening relationships, openings outside host walls, multi-building/site references, stair level links and uncertainty handling. Curved boundaries are flattened only to the explicit project tolerance, which is reported; calculated curved areas are therefore tolerance-bounded approximations.

**Current release boundary:** the v2 schema is exposed read-only through MCP, and `nextai.validate_architectural_building_model_v2` runs the deterministic geometry/semantic validator in the MCP server. The Python validator remains an independent CI implementation. A geometry PASS does not assess local building codes, fire/life safety, accessibility, environmental performance, architectural quality or structural adequacy. The native v2 building compiler and four-host acceptance are not complete. Do not submit v2 geometry to the v1 `nextai.request_building_model` or `nextai.request_floor_plan` paths; keep native execution review-only with `mutation_permitted=false`.

## The live native tools are the drawing instruments

NextAI does not make the reasoning model memorise LINE, PLINE, Revit API calls or FreeCAD commands. Each connected host publishes its own typed descriptors and JSON schemas. The MCP server validates the current host heartbeat, host namespace and schema SHA-256, adds every accepted descriptor to `tools/list`, and routes a call back to that exact host. The selected schema hash is checked again before an approval proposal is recorded.

- AutoCAD currently source-registers 17 typed operations.
- Revit currently source-registers 18 typed operations.
- FreeCAD currently source-registers 17 typed operations.
- BIMCraft is discovered from the active server's `tools/list` and application `list_commands`; its live command surface is not frozen into a guessed static list.

Those are source inventories, not promises that every tool is available in every installed version or session. The active connector's exact descriptors decide. If a host is offline, a tool is missing, or the schema hash has changed, NextAI must refresh discovery or block the operation. Toolbar observations are context only, never execution permission.

## Sketch-to-geometry preview

The external-reasoning route can now use the local image handoff:
1. Call `nextai.select_sketch_image` to open a Windows file picker. The user selects a PNG/JPEG. NextAI calculates its SHA-256 and stores the selection locally; this step does not share the image.
2. Call `nextai.get_active_sketch_image` to re-read the file, verify its SHA-256 against the selection record, and return the actual image bytes as an MCP image content block. This is the explicit step that shares the image with the connected reasoning model through the active MCP transport.
3. The vision model examines that image and emits `nextai.sketch-observation.v1` vector strokes, copying the returned `source_ref` and `sha256`. A user-confirmed reference dimension is still required; perspective correction additionally requires confirmed page corners and aspect ratio.

The observation's `source_image.path` field carries the opaque `nextai-local-sketch://...` source reference, not the Windows absolute path. The sketch preview compares that reference and SHA-256 to the currently selected local file and sets `source_file_bytes_verified=true` only when the bytes match. A sketch supplied through some other vision workflow can still be normalised, but its file bytes are not verified by this local selection store. The file picker requires an interactive Windows desktop session.

- `nextai.sketch_observation_contract` — the versioned JSON schema for the observation.
- `nextai.preview_sketch_geometry` — deterministic calibration, top-left to lower-left coordinate conversion, endpoint clustering, near-horizontal/vertical alignment, duplicate removal, and topology warnings.

The result keeps doors, windows, dimensions and annotations separate from wall centrelines. It reports disconnected components, dangling endpoints, crossings and unconfirmed wall thickness. It is always `requires_human_review=true`, `mutation_permitted=false` and `native_action_plan_ready=false`.

This is **not yet image-to-native end-to-end reconstruction**: the MCP server does not perform image segmentation or room recognition. The user/model must still review the overlay against the original sketch, identify rooms and attach openings to actual walls. Only then can the reviewed geometry be compiled into the shared building intent and the selected host's live native tools.

## Shared building-model route

For AutoCAD, Revit and FreeCAD, an external model can read `nextai.building_model_contract` and submit a complete `nextai.building-model-intent.v1` JSON object through `nextai.request_building_model`. The compiler validates the level stack, room rectangles, stair connections, floor-plate bounds, vertical dimensions and uncertainty register, then translates the shared intent into the selected host's exact live `create_floor_plan` schema. It proposes one local action; it does not bypass Windows approval.

Host-specific limits are deliberately enforced:
- **AutoCAD:** editable 2D storey-plan sets and 2D stair details. No coordinated 3D building, native slabs or 3D roof from this route.
- **Revit:** native levels, walls, bounded Rooms, hosted door/window families, and—when the approved intent selects `three_dimensional_massing`—native floor slabs, upper slab openings/stair wells and flat/gable footprint roofs. A separate `revit.create_stair` action now uses `StairsEditScope`, native straight runs and an automatic landing for straight or dog-leg stairs after the base/top levels exist. The floor-plan builder itself still places 2D stair plan details; the 3D stair is a separate approval-gated action. The active project must contain a compatible FloorType/RoofType, and every operation is still subject to host execution and read-back verification. Elevation sheets are not claimed.
- **FreeCAD:** native multi-storey Arch geometry, floor slabs and openings, dog-leg/half-turn/straight stair solids and supported roof solids.
- **BIMCraft:** the shared compiler translates supported multi-storey levels, walls, floors, rooms, hosted openings, stair commands, slab openings and flat/gable roofs into its live undoable command script. A confirmed `run_path` is mandatory for each stair. The live command list is host-specific; MEP commands may be discovered and planned by floor/discipline, but coordination and engineering validation are not implied.
- **MEP:** the shared architecture compiler currently rejects non-architectural service requests rather than silently omitting them. The existing MEP tools provide schematic workflows; fully connected and coordinated service modelling remains a separate gate.

Unsupported geometry and unknown/assumed critical values are rejected before proposal creation. The contract does not imply that every requested object is available in every host.

## General geometry design and native compilation

The general geometry route is separate from the building-specific compiler. A reasoning model can describe a design using the versioned `nextai.geometry-design-intent.v1` contract, inspect it against the active host, and compile supported entities into exact live native operations. It is intended to grow beyond memorised building templates so the model can construct new shapes and parts from measurable geometry.

Current curve mappings:
- **AutoCAD:** native line, planar polyline, circle and arc tools.
- **FreeCAD:** native Draft line, Draft wire and Draft circle tools.
- **Revit:** native model-curve line segments; a polyline is expanded into connected native segments. Revit circle and non-AutoCAD arc creation are rejected rather than approximated.

Current primitive-solid mappings remain separate: box and cylinder on all three compiled hosts; cone, sphere and torus only where the live host advertises compatible support. Curve and primitive entities must currently be compiled as separate reviewed sequences. Non-identity coordinate frames, mixed curve/solid payloads, feature graphs, constraints, dimensions and design assertions are not silently transformed or omitted. Unsupported entity types fail closed.

Every compiled step is checked against the connected host's current JSON schema and schema hash. The compiler creates no geometry itself. The resulting action list must be sent to `nextai.request_native_action_sequence`, reviewed in NextAI Desktop, approved by the local user, executed serially by the native host, and checked against its native receipts. A compiled plan is not a drawing, and a receipt is not proof of save/reopen persistence.

## Approval and execution boundary

The MCP server never writes directly into an AutoCAD, Revit, FreeCAD or BIMCraft document.

When a connected host has a fresh heartbeat, its exact live native tool IDs are included directly in MCP `tools/list`. An external reasoning model can therefore call the real discovered tool (for example, an advertised `autocad.*` operation) using the host's actual JSON input schema, rather than guessing command names or manually constructing a generic tool envelope. These live tools are advertised only when the native host is connected at MCP capability discovery time; start/reconnect the host and refresh or reconnect the MCP client to discover newly available host tools.

The live catalogue groups tools by concepts such as 2D drafting, sketch constraints, geometry modification, dimensions/annotation, architecture/BIM, MEP, 3D solids/mechanical, views and project operations. Group labels and keywords help discovery only; they do not turn observed toolbar labels into executable permissions.

`nextai.native_capability_catalog` also returns the hosts' observed ribbon/menu/toolbar inventory in a separate `observed_ui_catalogues` field. Those observations are explicitly read-only context (`execution_eligible=false`). The server returns a bounded, flattened sample of up to 250 visible controls per host, alongside the source catalogue counts and fingerprint. Only exact, hash-verified entries advertised as callable native MCP tools may be invoked.

For architectural plan generation on AutoCAD, Revit or FreeCAD, an external reasoning model first calls `nextai.floor_plan_contract`, discovers the active host's exact tool with `nextai.list_native_tools`, and submits the complete millimetre-based plan using `nextai.request_floor_plan`. This convenience route validates the basic envelope/room geometry and delegates the authoritative argument-schema check to the live native schema. **BIMCraft is deliberately different:** it exposes its live `bimcraft.execute` command/params contract, so the reasoning model must use `nextai.list_native_tools` and `nextai.request_native_action` with the exact BIMCraft schema and command parameters. Other operations use the same generic typed route. No UI toolbar label is treated as an executable command.

`nextai.request_native_action` checks the live connector heartbeat, exact host namespace, exact tool ID, current schema SHA-256 and JSON arguments. It then writes a proposal under:

`%LOCALAPPDATA%\NextAI\mcp\pending\`

NextAI Desktop polls this directory and displays the host, document, tool, action summary and full arguments in a Windows approval dialog. The default decision is **No**. On approval, NextAI Desktop uses the existing `HostHandoffStore.PublishApprovedNativeAction` path. The native host still validates its version, document identity, schema and arguments before it executes.

The MCP proposal result is not a native execution receipt. The caller must use `nextai.action_status` and wait for a host-produced receipt with `verified=true` before describing an operation as completed.

## NextAI structural design and 4D workflow

The NextAI MCP server exposes the structural-design and 4D workflow:

- `nextai.get_structural_member_design_route` — retrieves the Next3D-owned design route for columns, beams, and solid/flat/waffle/ribbed slabs, including source inputs, classifications, calculation effects, checks, reinforcement groups, diagrams and native drawing outputs.
- `nextai.classify_slab_panel_behaviour` — classifies source-backed regular rectangular panels as one-way, two-way or cantilever and returns behaviour-specific moment regions, reinforcement groups and checks; it performs no numerical design or approval.
- `nextai.structural_workflow_contract` — returns the structural scope patterns and mandatory inputs/outputs.
- `nextai.validate_structural_design_brief` — blocks missing/invalid host context, measured geometry, design basis, loads, code profile, provider declaration or reviewed geotechnical inputs.
- `nextai.validate_structural_calculation_candidate` — checks the external model's draft against the exact brief/document hash, selected provider/model, selected code edition, source-backed action combinations and exact factor receipts, unit-bearing effects, clause-linked check evidence, utilization reconciliation, slab moment regions and reinforcement groups/3D centrelines.
Column and beam candidates are also bound to source-confirmed `project.structural_members` inventory records: exact member/native IDs, level, section, restraints, supports, load facts and other required member inputs must match the original brief. Slab candidates must match the source panel's native element ID and level. An external model cannot invent a new column/beam or revise geometry/support/load facts inside its calculation response.
- `nextai.prepare_structural_drawing_intent` — emits host-neutral structural member and reinforcement path intent; it never mutates the project.
- `nextai.build_structural_sheet_register` — prepares the draft drawing/schedule register from scopes and native levels.
- `nextai.build_4d_construction_schedule` — builds a dependency-checked construction schedule, optionally levels activities against explicitly supplied crew/equipment capacities, preserves native element IDs and equipment IDs, and requires a UTC update timestamp for non-zero user-reported progress.

A calculation candidate cannot report a passing check without a matching selected code profile/title/edition, exact clause reference, method-source reference and SHA-256 metadata, a selected source-backed load-combination ID, and a demand/resistance-or-limit/utilization triplet that reconciles. Candidate factor receipts must reproduce the exact action factors in the original project brief. This validates evidence structure and factor consistency only; it does not resolve the referenced method bytes or reproduce the solver. 
The MCP engineering playbook also includes the structural code-profile registry alongside the cross-discipline jurisdiction/edition selection rules. These registries identify supported project-selection profiles and provenance requirements; they are not the normative BS/EN standards, National Annex texts or a complete clause/formula library. An unresolved code edition, authority requirement or source clause must block the affected calculation path.

The member-route registry separates column short/slender and braced/unbraced classification, axial-only/uniaxial/biaxial loading, beam sagging/hogging/shear/torsion envelopes, solid slabs, flat-slab column/middle strips and punching, waffle toppings/ribs in both directions/void formers/support zones, and ribbed-slab routes. It requires the exact selected code edition and project load combinations; Next3D never supplies default load factors. The registry describes requested workflows and outputs; it is not a normative equation library or solver.

The solid-slab route uses the source-backed one-way/two-way/cantilever classifier. Flat, waffle and ribbed slabs are now separate source-classified design systems: flat slabs require their own analysis-method selection, column support positions and explicit drop-panel data; waffle slabs require topping thickness, ribs in both directions, void formers, column supports and solid support zones; ribbed slabs require primary rib direction, topping, rib layout, void formers and support zones. A candidate must retain the exact source panel system selection; it cannot relabel or change the slab family.

The v1 slab-panel classifier is limited to regular rectangular panels with no openings. It requires measured spans, all four physical edge conditions, drawing provenance and the selected code/method basis. Unknown supports, irregular panels, openings and unsupported topologies are blocked instead of guessed. Four-edge panels require an explicit project-selected classification method; Next3D does not silently assume a universal code threshold. The tool returns a calculation request contract only—it does not calculate moments, size reinforcement, certify compliance or approve a design.

The toolset does not call a remote provider or pretend a consent flag is a live UI consent record. The external model/provider is selected by the client; actual data disclosure must be shown and confirmed by that client before it sends project context. No silent provider fallback is supported. A structurally complete external response is still `draft_unverified`; these checks do not reproduce the engineering calculation, certify code compliance or authorise construction. Native drawing actions still use live host tool discovery and `nextai.request_native_action_sequence` for local approval and verified receipts.

The initial reinforced-concrete workflow covers slab, beam, column, foundation, stair, retaining wall, connection and global-frame patterns. Other structural systems must be blocked until their own calculation and detailing patterns are implemented. The 4D scheduler can optionally capacity-level activities against explicit crew/equipment availability and carries user-reported progress with UTC update timestamps. It never infers actual progress from planned dates. The Blender scene builder is in `apps/NextAI/4d`; installed-Blender rendering and visual acceptance remain outstanding.

## Structural floor-role rules

The structural brief requires explicit occupied floor levels and a source-backed role for every identified slab: `ground_bearing_slab`, `suspended_floor_slab` or `roof_slab`. A bungalow has one occupied ground level and cannot contain an intermediate suspended floor slab. Every occupied floor above ground in a multi-storey brief must have at least one source-confirmed suspended floor slab assigned to that level. Ground-bearing slabs are not routed through the suspended-panel one-way/two-way/cantilever classifier; their calculation remains blocked until a dedicated ground/subgrade support method is available. Roof slabs require an explicit source-backed roof level above the top occupied floor. The native model may therefore contain additional reference levels (including roof or basement levels) without counting them as occupied storeys. Roof slabs remain separate from ceiling finishes.

The structural workflow contract preserves `code_profiles` as an array for existing clients and also exposes `code_profile_registry`, the same full installed registry embedded in the shared engineering playbook. It includes UK first/second-generation Eurocode profiles, legacy BS 8110, project-selected national implementation profiles and the Nigeria project-selected authority/standard profile. This is a code-selection and provenance registry, not the normative standard text or a complete formula/clause database.

## Current limitations

- This is a stdio server for local MCP clients and OpenAI Secure MCP Tunnel; it is not a public HTTP server.
- The empty black NextAI workspace shell is not yet an embedded native CAD viewport. Viewport embedding and window focus/selection routing remain separate host integration tasks.
- A proposed action requires the NextAI Desktop application to be running and the intended host connector to have a fresh heartbeat.
- External ChatGPT/LLM reasoning and the local NextAI model are alternative planners. Both must produce the same host-neutral design specification or exact typed native-tool arguments; neither bypasses local approval or native validation.
- The `nextai.request_floor_plan` convenience route handles the shared single-storey rectangular-room contract. For multi-storey architecture, use `nextai.building_model_contract` and `nextai.request_building_model`; the latter compiles the shared intent into the exact host payload and approval-gated native builder. The host execution profile remains authoritative: AutoCAD is 2D-only in this route; Revit supports native slabs/openings/roof in 3D-massing mode and a separate native straight/dog-leg 3D stair action; FreeCAD creates native 3D stair solids; BIMCraft compiles its native command script. MEP is separately planned and its per-host/per-storey limitations must be checked before claiming coordinated services.
- The model still needs a drawing-grounded action plan. MCP supplies tool discovery, handoff and receipts; it does not itself supply architectural reasoning or invent missing geometry.
- No Kaggle dataset, Phase 3 training run or native desktop acceptance is implied by this MCP implementation.

## BIMCraft MEP route contract (NextAI-local)

The current BIMCraft command catalogue describes command parameters in prose rather than
publishing a JSON Schema for every command. NextAI therefore carries a separate,
versioned local contract at
`adapters/universal-host/bimcraft-mep-command-contracts.v1.json`, pinned to the
BIMCraft source revision recorded inside that file.

The first executable native route contracts are:
- **Electrical:** `wire`
- **Mechanical:** `duct`
- **Plumbing:** `pipe`

The local schemas validate exact route points, per-storey level names for 2D paths,
coordinate dimensional consistency, route offsets, valid justification, pipe slope
constraints, duct roll values and the allowed parameter set. Immediately before a
write, NextAI rechecks that the connected BIMCraft project still advertises that
command as an undoable edit and that its live command description matches the
pinned parameter contract. The generic live `bimcraft.execute` schema is also
validated. Batch scripts are dry-run validated before their approved atomic execution.

These are **NextAI-authored parameter schemas derived from the pinned BIMCraft
implementation**, not JSON Schemas published by BIMCraft itself. They create native
route elements; they do not prove that the resulting wires, ducts or pipes form a
connected, clashing-free engineering network. BIMCraft network inspection is a
separate post-route check. Cable sizing, circuit protection, duct/pipe sizing,
equipment calculations, code compliance and cross-level network coordination are
not claimed by this first route contract.


## Verified structural calculation-method library

- `nextai.get_structural_calculation_method_library` looks up method packs by exact project code profile, edition and National Annex/local adoption.
- A method pack is admitted only by `validate_structural_method_pack.py`, with source-byte SHA-256 and documented access rights; exact clause/equation/table/figure references; applicability limits; bounded unit-bearing input ranges; source-bound load factors; ordered calculation steps and intermediate values; independent verification examples; reinforcement output groups; drawing deliverables; and a hash-bound independent engineer review. Cross-references, code edition, National Annex, table/equation links, factor provenance and bar-detail completeness are checked.
- The installed registry currently contains **zero verified normative method packs**. The tool therefore returns `no_verified_method_pack_installed` and `code_verified_calculation_permitted=false`; it never fills the gap with model-generated equations or assumed factors.
- The registry and schema are Next3D-owned resources shared with connected reasoning models. They are not model weights and do not copy full copyrighted standard text.
