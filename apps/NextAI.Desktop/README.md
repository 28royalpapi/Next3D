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

## Shared workspace viewport and host selection

The dark workspace now reads a versioned local geometry snapshot from
`%LOCALAPPDATA%\NextAI\handoff\geometry\<host>.json`. AutoCAD, Revit, FreeCAD and
BIMCraft publish snapshots from their own live document APIs/MCP query surface.
Each record carries the exact native object ID plus the host version, session,
document, capture time, coordinate space, units and supported geometry or a
clearly marked bounding-box proxy. Unknown scale or geometry is not invented.

The WPF canvas renders a fit-to-view XY plan or an axonometric projection
of supported native polylines, circles, insertion points, bounding-box
proxies, and bounded tessellated solid wireframes published by Revit and
FreeCAD. Mesh snapshots preserve the native object ID and are capped at
50,000 vertices / 100,000 triangles per object; the tessellation is display
data, not editable native topology. AutoCAD and BIMCraft solid objects may
still appear as bounding-box proxies where their current snapshot adapters do
not publish face meshes. It retains each host-native object ID and scopes selection to the
exact host version, session and document. Clicking AutoCAD/Revit/FreeCAD
geometry routes a native selection call to the actual application
(AutoCAD handle, Revit ElementId, FreeCAD object name or BIMCraft desktop
element ID). For BIMCraft, NextAI first resolves the exact ID with
`select_by_id`, then calls the connected desktop's `desktop_show` operation
to open/navigate to the element and select it in the real BIMCraft UI. It
verifies the returned `desktop_context.selection` and `active_view` before
reporting success. This requires the project to be open through BIMCraft's
desktop-connected MCP (`bimcraft-cli mcp --connect`) and the user to enable
**File → Settings → Agents → Let agents move my view**; BIMCraft keeps that
permission off by default and refuses view movement while the user is drawing,
dragging or sketching. Actual model edits still use live typed tool schemas,
Windows approval and host-produced receipts.

This is a read-only native-geometry projection, not a re-parented AutoCAD,
Revit or FreeCAD window. It now renders tessellated solid wireframes for
Revit and FreeCAD, but does not yet provide shaded solid faces, hidden-line
removal, perspective camera control, snapping or direct drag-to-edit.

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
