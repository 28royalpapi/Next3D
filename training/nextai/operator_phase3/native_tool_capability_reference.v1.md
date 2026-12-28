# Phase 3 native tool capability reference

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

Adapter schema version: `autocad-native-api-1.1.0`

| Native tool ID | Parameters and constraints | Appropriate use / verified behavior | Preconditions and limitations |
|---|---|---|---|
| `autocad.create_line` | `start[3]`, `end[3]`, `units ∈ {mm, cm, m, in, ft}`, `coordinate_system = world`, optional `layer` (1–120 chars). | Create one native AutoCAD model-space Line; layer is created or reused; read-back geometry and measured length are checked. | Active writable DWG; INSUNITS must be a supported non-unitless value; endpoints must differ. Creates an unsaved DB object in a committed transaction. |
| `autocad.create_polyline` | `vertices`: 2D XY points, 2–1000; `closed`; `elevation`; units as above; world coordinates; optional layer. | Create a native polyline in the active drawing. | Active writable DWG and supported drawing/input units; polyline vertices are 2D XY plus elevation. |
| `autocad.create_circle` | `center[3]`, positive `radius`, units as above, world coordinates, optional layer. | Create one native circle. | Active writable DWG, supported units, radius > 0. |
| `autocad.create_arc` | `center[3]`, positive `radius`, `start_angle_degrees` and `end_angle_degrees` each in [-360, 360], units as above, world coordinates, optional layer. | Create one native arc. | Active writable DWG and supported units. The schema bounds each angle but does not itself define drawing intent or choose an arc orientation for the model. |
| `autocad.modify_line` | Hex object handle (1–32 chars), `start[3]`, `end[3]`, units as above, world coordinates. | Modify the identified native line in place. | Target handle must resolve to an editable Line in the active drawing; supported units; non-zero length; do not substitute a newly created line for an edit of the same object. |
| `autocad.create_floor_plan` | `floor_plan_json` (10–1,000,000 chars); nested JSON contract is validated by the universal floor-plan/building-level contracts and AutoCAD builder. | Create native DWG floor-plan objects; dispatches to multi-storey builder when more than one level is supplied. | Must have a validated, user-approved floor-plan specification. The wrapper schema is a string envelope; the nested contract is the real geometry/room/opening/level specification. |
| `autocad.create_mep_schematic` | `mep_drawing_json` (10–1,000,000 chars); nested MEP contract. | Create an editable native DWG MEP schematic overlay and return entity handles. | Explicit approval required. This builder does not perform engineering sizing, coordination or code compliance. Treat it as drawing reconstruction, not an engineering calculation. |
| `autocad.create_mechanical_part` | `part_spec_json` (20–100,000 chars); nested `controlled_mechanical_part_seed` contract. | Create a native AutoCAD `Solid3d` for controlled MCH-001 bracket or MCH-002 stepped-shaft/keyway seed using Boolean unite/subtract operations; check read-back 3D extents and measured solid volume against the analytic feature specification in millimetres. | Active writable DWG with supported `INSUNITS`; only the two declared seed IDs are supported. Thread is a nominal cylinder plus metadata, not helical thread geometry. Not load-rated or release-for-manufacture. |
| `autocad.undo_native_action` | `target_request_id`: exactly 32 lowercase hexadecimal characters. | Reverse a supported prior NextAI native action using its recorded request/receipt. | Requires a matching prior action receipt in the active document/session. It is not a generic, unscoped global Undo. |
| `autocad.inspect_drawing` | No parameters. | Read-only model-space entity count and drawing units. | Active drawing required; read-only observation. |

The dispatcher exposes ten typed operations. It does not expose every AutoCAD ribbon command as a NextAI executable action.

## Revit

Source: `adapters/revit/NextAI.Revit/RevitNativeToolDispatcher.cs`

Adapter schema version: `revit-native-api-1.0.0`

| Native tool ID | Parameters and constraints | Appropriate use / verified behavior | Preconditions and limitations |
|---|---|---|---|
| `revit.create_model_curve` | `start[3]`, `end[3]`, `units = mm`, `coordinate_system = project_internal_origin`. | Create a native ModelCurve and SketchPlane in a committed Revit Transaction; read back endpoints and measured length. | Active Revit project; endpoints differ; coordinates are millimetres from project internal origin. |
| `revit.create_detail_curve` | `start[3]`, `end[3]`, `units = mm`, `coordinate_system = active_view_plane`. | Create a native detail curve in the active view. | Active Revit project and suitable active view plane; it is view-specific documentation geometry, not a 3D model curve. |
| `revit.modify_model_curve` | Numeric-string `element_id`, `start[3]`, `end[3]`, mm, project internal origin. | Modify the existing native model curve identified by ElementId. | Element ID must resolve to a supported editable model curve; endpoints must remain valid. |
| `revit.create_floor_plan` | `floor_plan_json` string (10–1,000,000 chars). | Native floor-plan builder; supports single-storey and multi-storey specifications. | Active writable Revit project and valid user-approved nested floor-plan contract. |
| `revit.create_mep_schematic` | `mep_drawing_json` string (10–1,000,000 chars). | Create native 2D detail-curve and text-note MEP documentation, with returned ElementIds. | Active writable Revit project/view and valid user-approved MEP sheet specification. **This tool creates an editable 2D schematic overlay, not connected Pipe, Duct, CableTray or Conduit systems.** It does not perform sizing, calculations, code compliance or clash validation. |
| `revit.undo_native_action` | 32-character lowercase hexadecimal `target_request_id`. | Reverse a supported prior NextAI action using its recorded request/receipt. | Matching prior action and same active project/session required; not a generic unscoped Undo. |
| `revit.inspect_project` | No parameters. | Read-only project element count and ordered level names. | Active Revit project required. |

The current typed Revit dispatcher exposes seven operations. It does not currently expose independent typed `create_wall`, `create_floor`, `create_stair`, hosted door/window family, Pipe, Duct, CableTray or Conduit tools. Floor-plan builder support is through its nested contract. Do not invent those tool IDs in a training target.

## FreeCAD

Source: `adapters/freecad/NextAIWorkbench/native_action_dispatcher.py`

Adapter schema version: `freecad-draft-api-1.1.0`

| Native tool ID | Parameters and constraints | Appropriate use / verified behavior | Preconditions and limitations |
|---|---|---|---|
| `freecad.create_draft_line` | `start[3]`, `end[3]`, `units = mm`, `coordinate_system = document_world`, optional label (1–120 chars). | Create a native Draft line in the active FreeCAD document. | Active writable document; finite 3D coordinates; endpoints differ. |
| `freecad.create_draft_wire` | `points`: 2–1000 XYZ points; `closed`; mm; document_world; optional label. | Create an editable Draft wire/polyline. | Active writable document; every point has three finite coordinates. |
| `freecad.create_draft_circle` | `center[3]`, radius > 0 and ≤ 1,000,000 mm; mm; document_world; optional label. | Create a native Draft circle. | Active writable document and finite coordinates/radius. |
| `freecad.create_draft_dimension` | `start[3]`, `end[3]`, `dimension_line_point[3]`, mm; document_world; optional label. | Create an editable Draft dimension object. | Active writable document; valid finite points. |
| `freecad.modify_draft_line` | Existing `object_name`, `start[3]`, `end[3]`, mm; document_world. | Modify the same Draft line object in place. | Named object must exist and be a supported Draft line in the current document. |
| `freecad.create_floor_plan` | `floor_plan_json` string (10–1,000,000 chars), nested universal floor-plan contract. | Create native Arch/Draft floor-plan geometry; supports multi-storey builder and reads back all returned document objects after recompute. | Active writable FreeCAD document; user-approved, valid floor-plan/level-stack input. |
| `freecad.create_mep_schematic` | `architectural_plan_json` and `mep_drawing_json` strings (each 10–1,000,000 chars). | Build editable native FreeCAD MEP schematic objects and verify returned shapes are non-null and valid. | Active writable document; valid paired architecture + MEP specifications. It is a schematic model, not a calculated/code-compliant installation design. |
| `freecad.create_mechanical_part` | `part_spec_json` (20–100,000 chars); nested `controlled_mechanical_part_seed` contract. | Build one native `Part::Feature` solid using FreeCAD Part workbench boxes, cylinders and Boolean fuse/cut; recompute and validate solid count, shape validity, expected bounding extents and analytic feature volume. | Active writable document; only MCH-001 and MCH-002 controlled seed specs are supported. Thread is nominal-cylinder metadata only, not a helical thread. Not load-rated or release-for-manufacture. |
| `freecad.undo_native_action` | 32-character lowercase hexadecimal `target_request_id`. | Reverse a supported prior NextAI action by its receipt. | Matching previous action/document required. |
| `freecad.inspect_document` | No parameters. | Read-only active-document inspection. | Open FreeCAD document required. |

The current typed FreeCAD dispatcher exposes ten operations. The current inventory is Draft primitives plus the floor-plan/MEP builders; do not infer that Sketcher constraints, PartDesign Body/Pad/Pocket/Revolve/Fillet/Chamfer or arbitrary FreeCAD GUI commands are already exposed through this typed handoff merely because FreeCAD itself supports them.

## BIMCraft

Source: `apps/NextAI.Desktop/BIMCraftMcpService.cs`

BIMCraft is deliberately not represented by a fixed, guessed command list. The desktop connector starts the installed BIMCraft MCP server and calls:
- `tools/list` to obtain the running server's tool IDs and exact `inputSchema`;
- `list_commands` to discover the running application's native command catalogue and parameter definitions;
- live context/model inspection for the current project identity and version.

The connector may expose live `desktop_context`, `inspect_model`, `list_commands`, `query_elements`, `script` and `execute` MCP tools when their schemas are present and allowed. It conditionally exposes:
- `bimcraft.execute` only when the live schema supports `execute(command, params)`;
- `bimcraft.undo_native_action` only when the live command catalogue supports a native undo command;
- `bimcraft.create_floor_plan` only when the live catalogue exposes the required `level`, `type`, `wall`, `floor` and `room` commands with their required parameter fields.

For a generic BIMCraft `execute` action, the live native command must also publish a machine-readable JSON Schema for its parameters. Prose-only parameter documentation is not considered schema-valid and the connector refuses to guess those arguments. The active BIMCraft MCP server version, protocol, app version, command catalogue, tool schemas and hashes must be captured in the training record.

Do not assert that BIMCraft has a native MEP command, a command schema, a supported undo operation or any other capability unless that capability was actually returned by the active installed BIMCraft MCP session. The static connector can create floor plans only when the live required commands exist; its conditional floor-plan wrapper is not proof of general MEP support.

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
