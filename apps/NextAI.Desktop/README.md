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
