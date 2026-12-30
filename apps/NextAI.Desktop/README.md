# NextAI for Windows

Standalone Windows engineering assistant. It does not require Next3D.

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

The WPF canvas currently renders a fit-to-view XY projection of supported
polylines, circles and native bounding boxes. Clicking an object keeps its
native host/document identity and routes a read-only selection request to the
matching native application (AutoCAD handle, Revit ElementId, FreeCAD object
name, or BIMCraft `select_by_id`). Actual edits still use the live typed tool
schema, Windows approval and host-produced receipts.

This is a native-geometry projection, not a re-parented AutoCAD/Revit/FreeCAD
window and not yet a complete GPU-backed 3D viewport. Perspective/axonometric
camera control, full solid-face rendering, snaps, and drag-to-edit remain
separate viewport milestones.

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
