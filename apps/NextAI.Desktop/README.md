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
