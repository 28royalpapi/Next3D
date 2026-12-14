# BIMCraft connector: use the native assistant, not a second BIM engine

BIMCraft is the application that was previously branded NextBIM. Its language is Rust and its project model is not an AutoCAD drawing or a FreeCAD document.

NextAI integrates through BIMCraft's existing Assistant palette and the native command loop:

- read the current project with `inspect_model`;
- discover exact operations with `list_commands`;
- inspect existing objects with `query_elements`;
- execute the exact command with `execute`;
- retain BIMCraft's own validation, command rollback and merged undo step.

The pinned BIMCraft assistant already understands the native wall/door/window/room/floor workflow. Next3D's existing source preparation installs the local-only NextAI provider patch, brands the native Assistant as **Next AI**, and installs the shared engineering/design intake knowledge. Do not add a second competing panel or bypass the command bridge.

The local provider patch is `patches/nextbim-local-provider.patch.gz`; it talks to the installed local NextAI llama.cpp service and has no paid API or remote fallback. The existing patch is applied by `scripts/apply-source-patches.sh` to the pinned BIMCraft submodule. This host remains Windows-only for the NextAI first release.

For residential floor plans, Next AI must ask the user for the building type, storey count, room programme and scaled/schematic choice before it makes changes. It should use `list_commands` to retrieve the live parameter contracts for `wall`, `door`, `window`, `room`, `floor`, `level`, `view` and schedules, then execute a coherent approved sequence. A 2D label or outline must not be described as a native BIM room or hosted door/window.
