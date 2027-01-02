# Phase 3 native tool capability reference

## 2027-01-01 runtime authority and source inventory

The runtime source of truth is the **connected host's current typed dispatcher**, not this static reference:

- AutoCAD and Revit publish their descriptors from `BuildLiveTools()` in their respective native dispatchers.
- FreeCAD publishes its descriptors from `build_live_tools()` in `adapters/freecad/NextAIWorkbench/native_action_dispatcher.py`.
- BIMCraft is discovered dynamically from the installed MCP server's `tools/list` and the active application's `list_commands` response. There is intentionally no authoritative static BIMCraft command count.

At MCP capability discovery, `Program.BuildMcpToolList()` appends every descriptor accepted by `ReadLiveNativeTools()` to `tools/list`. The reader requires a fresh host heartbeat, correct host namespace, object JSON schema and matching SHA-256. `nextai.native_capability_catalog` returns the same live descriptors grouped by concept. Calls are routed by `CallDiscoveredNativeTool()`, which re-reads the live host inventory and sends the exact descriptor to the approval-gated action path. The selected schema hash is checked again immediately before creating the local approval proposal.

This means there is no hard-coded four-host whitelist of drawing actions in the model. The model can call only the real tools the connected host advertises at that time. A disconnected host exposes no native tools; reconnect the host and refresh MCP discovery. A toolbar label or the host application's general feature list is not a callable action.

Source-level dispatcher inventory at the inspected repository revision `c908f447f9afc8145ee4b6b40460a5332ce90943`:

- AutoCAD: 17 source-registered typed operation IDs.
- Revit: 18 source-registered typed operation IDs.
- FreeCAD: 17 source-registered typed operation IDs.
- BIMCraft: dynamic runtime inventory; no static operation count is asserted.

These are **source registrations**, not a claim that every operation is available in every installed host version or connected session. Live MCP descriptors and schemas always win.


**Evidence source:** current adapter implementations in this repository. This is a source-code reference, not a claim that every host/version has been captured from a running desktop session. A training record must still capture the exact live host version, current tool catalogue, schemas and hashes.

## How a source record must use this reference

The authoritative parameter schema is the exact schema returned by the running adapter's native-tool inventory:
- AutoCAD/Revit: the respective `BuildLiveTools()` method in the versioned host adapter.
- FreeCAD: `build_live_tools()` in `native_action_dispatcher.py`.
- BIMCraft: the running MCP server's `tools/list` and `list_commands` response, filtered by the NextAI service's typed-action policy.

Normalise the returned descriptor's `schema` field to `host_capability_catalogue.tools[].input_schema`, retain the exact `schema_sha256` and `schema_version`, and add the actual host application version, capture time, source reference and reviewed purpose/units/preconditions/side effects/limitations/verification metadata. Do not copy a schema from another host or infer BIMCraft commands from a toolbar screenshot.

The static adapter methods return the native API operations actually dispatched by NextAI. A UI ribbon button, documentation page or command label is not by itself an executable native tool.

## AutoCAD

Source: `adapters/autocad/NextAI.AutoCAD/AutoCADNativeToolDispatcher.cs`

The current source registers 17 typed IDs. The active AutoCAD connector publishes only those descriptors actually supported by its installed/versioned adapter and active writable drawing.

| Native tool ID | Capability family |
|---|---|
| `autocad.create_line` | Native line drafting |
| `autocad.create_polyline` | Native 2D polyline/profile drafting |
| `autocad.create_circle` | Native circle drafting |
| `autocad.create_arc` | Native arc drafting |
| `autocad.modify_line` | Edit an identified existing line |
| `autocad.create_floor_plan` | Validated architectural floor-plan builder |
| `autocad.apply_floor_plan_edit` | Receipt-bound architectural floor-plan revision |
| `autocad.create_mep_schematic` | Editable 2D MEP schematic, not a calculated network |
| `autocad.create_mechanical_part` | Controlled mechanical seed geometry only |
| `autocad.create_primitive_solid` | Supported native 3D primitive solid |
| `autocad.create_mep_riser_solid` | Controlled 3D MEP riser representation |
| `autocad.apply_solid_feature` | Supported solid feature operation |
| `autocad.create_stair` | Native stair geometry within the adapter's supported scope |
| `autocad.undo_native_action` | Undo a prior receipted NextAI action |
| `autocad.inspect_drawing` | Read-only drawing inspection |
| `autocad.inspect_mep_riser_clearance` | Read-only supported riser-clearance inspection |
| `autocad.select_object` | Native object selection route |

Important limits remain task-specific. For example, the floor-plan builder is not an unrestricted architectural modelling API; the MEP schematic is not a connected/sized installation; controlled mechanical seed geometry is not general manufacturing design. Inspect each live schema and receipt.

## Revit

Source: `adapters/revit/NextAI.Revit/RevitNativeToolDispatcher.cs`

The current source registers 18 typed IDs. The live list is filtered by the installed Revit adapter/API version and active project/view.

| Native tool ID | Capability family |
|---|---|
| `revit.create_model_curve` | Native 3D model curve |
| `revit.create_detail_curve` | Active-view detail curve |
| `revit.modify_model_curve` | Edit an identified model curve |
| `revit.create_floor_plan` | Validated native architectural floor-plan builder |
| `revit.create_primitive_solid` | Supported native 3D primitive |
| `revit.apply_solid_feature` | Supported native solid feature |
| `revit.create_stair` | Native Revit stair creation |
| `revit.create_mep_segment` | Native MEP segment |
| `revit.create_mep_route` | Native MEP route |
| `revit.inspect_mep_types` | Read-only project MEP type inspection |
| `revit.inspect_mep_openings` | Read-only MEP opening inspection |
| `revit.inspect_mep_route_clearance` | Read-only route-clearance inspection |
| `revit.create_mep_tee` | Native MEP tee/fitting operation |
| `revit.inspect_mep_network` | Read-only network inspection |
| `revit.create_mep_schematic` | Editable 2D MEP documentation, not a connected network |
| `revit.undo_native_action` | Undo a prior receipted NextAI action |
| `revit.inspect_project` | Read-only active-project inspection |
| `revit.select_elements` | Native element selection route |

A present source registration does not establish that an operation works in every Revit year/update or project template. Check the connected adapter's exact schema, version, type catalogue and current project conditions. The MEP schematic remains distinct from native connected MEP routing.

## FreeCAD

Source: `adapters/freecad/NextAIWorkbench/native_action_dispatcher.py`

The current source registers 17 typed IDs. The running workbench's `build_live_tools()` descriptor list is the callable authority.

| Native tool ID | Capability family |
|---|---|
| `freecad.create_draft_line` | Native Draft line |
| `freecad.create_draft_wire` | Native Draft polyline/wire |
| `freecad.create_draft_circle` | Native Draft circle |
| `freecad.create_draft_dimension` | Native Draft dimension |
| `freecad.modify_draft_line` | Edit an identified Draft line |
| `freecad.create_floor_plan` | Native Arch/Draft architectural builder |
| `freecad.create_stair` | Supported native staircase geometry |
| `freecad.create_mep_schematic` | Editable native MEP schematic representation |
| `freecad.create_multistorey_mep_sheets` | Per-level MEP sheet workflow |
| `freecad.create_mechanical_part` | Controlled mechanical seed geometry only |
| `freecad.create_mep_route_3d` | Native 3D route representation |
| `freecad.inspect_mep_route_clearance` | Read-only route-clearance inspection |
| `freecad.create_primitive_solid` | Supported native primitive solid |
| `freecad.apply_part_feature` | Supported Part feature operation |
| `freecad.undo_native_action` | Undo a prior receipted NextAI action |
| `freecad.inspect_document` | Read-only document inspection |
| `freecad.select_objects` | Native object selection route |

Do not assume every FreeCAD workbench feature is exposed. The current dispatcher inventory is not a claim that every Sketcher constraint, PartDesign operation or arbitrary GUI command is available through NextAI.

## BIMCraft

Source: `apps/NextAI.Desktop/BIMCraftMcpService.cs` and the active BIMCraft MCP server.

BIMCraft deliberately has no fixed static tool list in this reference. At runtime NextAI discovers:

- The installed server's `tools/list` descriptors and exact JSON `inputSchema`.
- The active application's `list_commands` native command catalogue and parameter definitions.
- Project/document identity, application/server version and current model context.
- Undoability and machine-readable parameter schema where a mutation depends on it.

The desktop connector conditionally provides typed NextAI bridge actions only when the live command/schema contract supports them. In particular, `bimcraft.execute` is not a claim that every BIMCraft command is automatically safe or approved. The target command and its parameters must be present in the current catalogue, and the schema must be machine-readable. The architecture compiler checks required command families individually. If one is missing, the relevant operation is unavailable; do not substitute another host's command.

## Shared nested contracts

The host wrappers for `create_floor_plan` accept a JSON string, not a fully expanded JSON Schema at the outer tool boundary. The nested specification must therefore be captured and validated separately:
- `adapters/universal-host/floorplan_contract.py` — schema 1.0.0; mm units; building envelope; plot + floor plate supplied together; wall height 2,000–10,000 mm; wall thickness 50–1,000 mm; room count 1–500; minimum room edge 900 mm; unique room IDs; room rectangles or labelled grid references; no room overlap; checked adjacency; area bounds/tolerance; doors/windows hosted to a room wall with supported presets, dimensions, sill height and non-overlapping wall intervals. This contract has room rectangles and openings; it is not a full polygon topology solver.
- `adapters/universal-host/building_level_stack.py` — independent floor plate per level; plot bounds; ordered unique level IDs; floor-to-floor and clear heights; slab/service zone; open-to-below voids with lower/upper level references.
- AutoCAD and Revit floor-plan builders add host-specific object creation around this validated contract; FreeCAD also supports the independent multi-storey level stack.
- MEP schematic builders create editable drawing/documentation geometry. They do not provide engineering calculations, code compliance or clash validation; Revit's current tool is explicitly 2D documentation, not connected MEP systems.

## Training admission rule

A planning record is eligible only when its catalogue is built from the exact live/source adapter schema for the target host/version, identifies the actual supported task scope, and clearly states limitations. The following are not equivalent and must not be conflated:
1. A documented native application command.
2. A command visible on a toolbar.
3. A typed NextAI adapter tool with an exact input schema.
4. A runtime tool that is actually available in the installed host version.
5. A successful, receipt-backed native execution.

Phase 3 planning records can train item 3/4 selection and ordered action planning. Only separate native execution evidence can prove item 5.
