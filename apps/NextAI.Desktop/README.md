# NextAI for Windows

Standalone Windows engineering workspace. It does not require AutoCAD, Revit, FreeCAD or BIMCraft to be open for a workspace design request.

**Release boundary:** structural design and engineering rules run in this standalone workspace. AutoCAD, Revit, FreeCAD and BIMCraft remain architecture-only native integrations in this release. Native structural member creation, structural drawing mutation and reinforcement/rebar editing are disabled/deferred in all four hosts. Imported host geometry may be used as read-only project context.

Architecture support is still bounded by the exact live tools advertised by each installed host and requires end-to-end native acceptance; this README does not claim every architecture workflow is already accepted.

Place the verified runtime under `runtime\NextAI` beside NextAI.exe or at
`%LOCALAPPDATA%\NextAI\runtime\NextAI`. The app verifies the 6,000-step receipt,
Q4_K_M/Q8_0 files, SHA-256 hashes, Windows llama-server binary and loopback-only
runtime settings before starting inference.

The two model files total 663,231,456 bytes (about 632.5 MiB). The complete runtime
is larger because it includes llama-server.exe and supporting files.

The four host entries are AutoCAD, Revit, FreeCAD and BIMCraft. Approved proposals
are written to a per-user handoff queue. A queued proposal is not native execution:
the native connector must create and validate native objects and write a result receipt.


## Choosing a reasoning mode

The workspace header includes a **Local reasoning / External reasoning** selector. Choose Local reasoning to start the bundled NextAI model, or External reasoning to stop the local model runtime and use ChatGPT or another MCP-capable reasoning client. Switching back to Local reasoning creates a fresh local runtime and verifies it before opening the local assistant.

The original `--external-reasoning` launch argument remains available for automation and older shortcuts:

```powershell
& ".\NextAI.Desktop.exe" --external-reasoning
```

This mode does **not** start, load or require the bundled local model. The desktop remains the local host-connection and approval application. Start the published `NextAI.McpServer.exe` through a stdio MCP client or the optional OpenAI Secure MCP Tunnel, and use ChatGPT or another connected reasoning model to inspect the live tools and submit typed drawing proposals. The external model is not downloaded, stored or merged into the NextAI model.

Without the argument, the desktop starts the local NextAI model and uses the local reasoning assistant. Both modes retain the same native host connectors and local approval boundary. External reasoning requires network access to its provider; the local execution bridge itself does not need a public NextAI endpoint.

## Standalone workspace scene and optional native-host reference

The black viewport opens in **WORKSPACE MODEL** mode. This view is independent
of AutoCAD, Revit, FreeCAD and BIMCraft and does not require a native host to
exist or remain connected. Its local structural draft scene is stored at
`%LOCALAPPDATA%\NextAI\handoff\workspace\structural-scene.json`.

The MCP tool `nextai.publish_workspace_structural_scene` first re-runs
Next3D's source/document/code-basis/candidate validation and only publishes
when the existing structural drawing-intent gate returns
`workspace_structural_drawing_intent_prepared`. Publication atomically stores
the validated member facts, source hashes and explicit 3D reinforcement
centre-lines in millimetres. The separate `nextai.workspace_structural_scene_status`
and `nextai.clear_workspace_structural_scene` tools inspect or clear that
local draft. A candidate blocked by the current verified-method-pack gate
cannot be published.

The workspace preview renders only centre-lines whose 3D coordinates are
explicitly supplied and validated. It does not invent member placements from
grid labels, spans, sections or level names. Where no spatial bar geometry is
present, the UI says so rather than drawing guessed structural members. This
is a review preview, not a numerical solver, independent engineering
verification, approved design or construction drawing. It remains marked
**DRAFT — NOT FOR CONSTRUCTION**, and it never creates native host objects.

For a new building started from a blank brief, the separate
`nextai.publish_workspace_structural_concept` route accepts the schemas
`training/nextai/operator_phase3/workspace_structural_project.v1.schema.json`
and
`training/nextai/operator_phase3/workspace_structural_concept.v1.schema.json`.
The user/project brief must specify a millimetre footprint, ordered floor/roof
level elevations, a jurisdiction/code/edition, structural system, chosen
external provider/model and explicit data-sharing consent. The proposal is
bound to the exact brief SHA-256 and the selected provider/model identity.

Before the model proposal, NextAI calls
`nextai.prepare_workspace_structural_project`. That tool validates the brief
and returns the exact `project_json_sha256`, accepted footprint/levels and
selected provider/model identity. NextAI gives those returned values and the
same unmodified brief to the selected model; the concept must echo them. The
publish operation rechecks the binding before storing any geometry.

Next3D checks the proposed beam/column centre-lines, rectangular sections,
column level-to-level continuity, slab polygons, footprint containment and
finite coordinate/size limits before building bounded wireframe meshes in the
workspace. This is **conceptual geometry only**. It does not calculate loads,
member capacities, deflection, punching shear, stability, reinforcement or
code compliance. No rebar is fabricated from the concept route. Verified
calculation candidates continue through the separate
`nextai.publish_workspace_structural_scene` route and are blocked until their
method-pack and source-validation requirements pass.

Switch to **NATIVE HOST REFERENCE** to inspect the separate read-only live
geometry snapshot from
`%LOCALAPPDATA%\NextAI\handoff\geometry\<host>.json`. AutoCAD, Revit,
FreeCAD and BIMCraft publish these snapshots from their own live document
APIs/MCP query surface. Each record carries the exact native object ID plus
host version, session, document, capture time, coordinate space, units and
supported geometry or a clearly marked bounding-box proxy. Unknown scale or
geometry is not invented.

The WPF native-reference canvas renders supported native polylines, circles,
insertion points, bounds proxies and tessellated solid wireframes published by
Revit and FreeCAD.

Viewport source selection changes only what the black canvas displays; it does not disable NextAI's architecture tools. After explicit local approval, NextAI can still call the selected host's hidden typed architecture commands and verify their receipts. Native toolbars are not exposed in the workspace UI. Structural/rebar operations remain blocked from all four host action queues.

## Interchangeable reasoning providers

The same chat control and conversation history are retained when changing
reasoning mode or supported native host.

- **Local NextAI** is the default provider. It uses the bundled local model via
  the loopback-only `127.0.0.1:8001` endpoint and requires no cloud API key.
- **OpenAI-compatible external provider** is optional. Configure
  `NEXTAI_REASONING_ENDPOINT` and `NEXTAI_REASONING_MODEL`, and optionally
  `NEXTAI_REASONING_API_KEY`. The endpoint must accept the chat-completions
  request and strict JSON-schema response contract used by NextAI.
- **ChatGPT MCP** remains an external client route through the local MCP server
  and optional Secure MCP Tunnel. A ChatGPT subscription is not an OpenAI API
  credential; the local product does not require either service.

Provider changes do not replace the conversation control or clear its history.
Native-host tool discovery, approval and execution receipts remain local.

## Model-generated native drawing sequences

The local reasoner can propose either one exact live native operation or an
ordered sequence of up to 256 operations selected from the active host's current
tool catalogue. This lets the model compose available primitives such as
AutoCAD lines/arcs/circles/polylines, FreeCAD Draft geometry and Revit model or
detail curves into a larger drawing instead of requiring a separate chat turn
for every primitive.

The complete sequence is shown for one Windows approval. Before anything is
queued, the desktop validates every step against the current host, document,
session, tool ID, schema hash and exact argument schema. It then queues one
operation at a time and waits for a successful verified native receipt before
sending the next step. It stops if the connector changes, a receipt fails or a
receipt times out. The batch is **not atomic**: earlier successful operations
remain if a later step fails. A successful receipt proves the host operation
was read back; save/close/reopen persistence is a separate acceptance gate.

This is compositional, not unlimited drawing support. The model can only use
the operations and geometry types that the live native host actually exposes.
Host-specific semantic building builders remain preferable for walls, rooms,
doors/windows, floors, roofs, stairs and MEP when those exact capabilities are
available. BIMCraft currently has no general-purpose primitive drawing API in
this adapter; its live command engine remains authoritative.
