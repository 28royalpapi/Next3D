# BIMCraft connector — retain its native Assistant

BIMCraft is the application previously branded NextBIM. It is a Rust application with its own BIM document model, command engine and GUI. It is one of the four initial NextAI Windows hosts alongside AutoCAD, Revit and standalone FreeCAD.

**Do not build a second BIMCraft assistant panel.** Reuse BIMCraft's existing native Assistant palette, brand it as NextAI, and connect it to the same local NextAI model used by the other hosts.

## Native application integration

NextAI must use BIMCraft's existing command loop:

- inspect the open model with inspect_model;
- discover available operations and their current argument descriptions with list_commands;
- inspect specific elements with query_elements;
- execute only the exact native command and schema discovered in the live application with execute;
- keep each approved multi-step turn inside BIMCraft's native command/undo mechanism.

BIMCraft's model is not an AutoCAD drawing or FreeCAD document. Keep its native walls, doors, windows, rooms, floors, levels, schedules, views and IFC/property relationships. A command is not considered available just because it appears in a static knowledge file; list_commands at runtime is authoritative.

## One local NextAI model

The local provider preparation is split into two explicit steps:

1. patches/nextbim-local-provider.patch.gz adds the optional local-only provider route.
2. scripts/fix-nextbim-local-provider-type.py migrates its endpoint and model alias to the shared NextAI llama.cpp service at 127.0.0.1:8001/v1/chat/completions, model alias next3d-nextai.

The migration script verifies the fixed loopback endpoint, shared model alias and allow-list. It keeps the provider keyless and prohibits remote fallback. Do not point BIMCraft to a separate model on Ollama's default port.

On Windows, NextAI Setup registers the shared hidden NextAI Runtime Host in the current user's startup entry. The supervisor detects the BIMCraft desktop process, starts the verified local model on 127.0.0.1:8001, and stops it after all supported CAD/BIM hosts have been closed for the idle grace period. BIMCraft reuses this one model; it does not start a second server or require the separate NextAI desktop window. If the local model cannot start, the existing Assistant reports the unavailable local provider; it must never fall back to a paid or remote model.

The existing scripts/apply-source-patches.sh runs this migration after applying the pinned provider patch. The supervisor provides the same shared runtime used by the AutoCAD/Revit in-host panels and the FreeCAD workbench.

## Residential floor-plan behaviour

The built-in NextAI Assistant should interview the user before calling any write command. Carry confirmed answers forward and ask only one missing question at a time. Establish building type/form, storeys, bedrooms/master-bedroom count, bathroom and ensuite split, living spaces, special rooms, footprint/site dimensions, road access and whether the output is scaled or schematic.

Once the layout is approved:

1. inspect_model and list_commands for the exact live capabilities and project levels;
2. query relevant existing objects and host relationships;
3. discover the actual wall, room/space, door/window, floor, level, view and schedule command schemas available in this version;
4. generate in coherent native BIM stages, with progress/receipts through the existing assistant loop;
5. query the result and validate object IDs, room boundaries, areas, levels and hosted openings;
6. report actual model checks and save state; retain one undo step for the approved assistant turn.

BIMCraft may already expose native Doors, Windows, Rooms and Floors through its command catalogue, but this must be established from the running application's live list_commands response. Never invent a command or its arguments. If a command is missing or disallowed to the assistant, report that gap instead of drawing a 2D label and calling it a BIM element.

## Windows-only first release

The NextAI first-release host matrix is Windows only. Build and acceptance-test the pinned BIMCraft version on Windows, including:

- local model ready/unavailable and no remote fallback;
- native Assistant panel is accessible and branded NextAI;
- project inspection and exact command discovery;
- approved wall/room/door/window/floor operations where advertised by the live command registry;
- cancellation, failed-command rollback and single-turn undo;
- actual geometry/relationships, save, close and reopen;
- no shell, arbitrary Rust/Python or macro execution exposed to the model.

This README documents the integration contract and implementation route; it is not a claim that all BIMCraft commands or all Windows acceptance tests have passed.

## Public agent API: local MCP connection to the open BIMCraft project

The pinned upstream release tag is `v1.0.0-pre.1`, while the Cargo workspace package version exposed as MCP `serverInfo.version` is `0.12.0`. NextAI checks that actual server-reported version (minimum `0.12.0`), the negotiated MCP protocol and the required live tools before enabling the connector. It does not infer the runtime version from the Git tag.

The pinned BIMCraft upstream revision contains its public MCP server in apps/bimcraft-cli/src/mcp.rs. It supports the command bimcraft-cli mcp --connect, which attaches to the project already open in the desktop window rather than creating a separate headless model. The documented tools include inspect_model, list_commands, query_elements, render, execute and atomic script. The implementation in adapters/bimcraft/mcp_client.py uses this documented path.

NextAI Setup now discovers the CLI beside a running BIMCraft desktop process, through the registered install location, standard install folders or PATH. It enables the pinned BIMCraft desktop's documented local control bridge by merging these settings into the user's settings.json beside favorites.json: agents.listen=true, agents.port=0, agents.edit=true. It preserves unrelated preferences, backs up the original settings file once, verifies the written configuration, and respects BIMCRAFT_FAVORITES when the user has selected a custom favorites file. The desktop opens the loopback-only control bridge on its next start and creates its own per-user bridge.json token. NextAI then connects with bimcraft-cli mcp --connect to the project already open in that window. If more than one CLI is found, the installer refuses to guess. If no unambiguous CLI is found, it preserves settings and reports the blocker rather than asking the customer to edit a path.

The connector:
- uses BIMCraft's loopback bridge and its per-user local token;
- discovers the MCP tool list, server/protocol version and live native command catalogue from the running build;
- does not open or replace the active project;
- composes an atomic command batch and requests a dry-run before any approved write;
- blocks project lifecycle/file replacement and direct unreviewed command or script calls.

This bridge setup does not, by itself, install the separately patched NextAI-branded Assistant palette or prove the native Assistant UI is available in every BIMCraft release. That remains a separate product-integration and desktop-acceptance requirement. The MCP connector itself requires no cloud service or paid API.

