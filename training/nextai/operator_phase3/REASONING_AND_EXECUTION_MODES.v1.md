# NextAI reasoning and native drawing execution architecture

**Status:** product architecture decision and implementation contract, 29 December 2026  
**Release hosts:** AutoCAD, Revit, FreeCAD and BIMCraft only

## 1. One drawing executor, two interchangeable reasoners

NextAI has two operating modes. They share one local native execution system; they do not require two different drawing implementations.

| Mode | Reasoning/planning | Native drawing and verification |
|---|---|---|
| **NextAI Local** | The bundled Qwen3.5-0.8B NextAI student interprets the request, uses its learned engineering knowledge and produces a structured design/action plan. | The same local NextAI execution layer, host adapters and native CAD/BIM APIs. |
| **NextAI External Reasoning** | ChatGPT or another MCP-capable reasoning model interprets the request and produces the same structured plan or exact typed native-tool requests. The local language model is not started or required. | The same local NextAI execution layer, host adapters and native CAD/BIM APIs. |

External mode does not mean that ChatGPT is copied into NextAI, that its weights are stored by NextAI, or that NextAI calls a cloud drawing service. The reasoning model remains with its provider. NextAI receives a typed proposal over MCP and executes only through the locally installed native host connector.

The external mode requires connectivity to the external reasoning provider. The NextAI executor, handoff queue and approval bridge remain local. A local stdio MCP client works without a public NextAI endpoint. A remote ChatGPT client may need an approved secure tunnel; that is an optional connectivity path, not a mandatory NextAI cloud service.

## 2. Phase 1, 2 and 3 weights: preserve lineage, do not add tensors blindly

The verified Phase 2 provenance identifies one Qwen/Qwen3.5-0.8B base model and a LoRA adapter (rank 16). Phase 2 was trained from the Phase 1 adapter lineage. Phase 2's final adapter at global step 10,000 is the required Phase 3 starting point. The Phase 2 recovery checkpoint at step 5,200 and the step 9,900 checkpoint are not acceptable substitutes.

The local model should therefore be treated as one sequential student:

1. Start from the pinned base model and the verified Phase 1 adapter.
2. Continue training that adapter through Phase 2, preserving its Phase 1 knowledge.
3. If Phase 3 planning training is admitted, continue from the hash-verified Phase 2 final adapter with the pinned Phase 3 dataset and a fresh Phase 3 optimizer/scheduler.
4. Package and evaluate the resulting final adapter with the exact base-model, tokenizer, processor and adapter provenance.

Do **not** arithmetically add, average or concatenate Phase 1, Phase 2 and Phase 3 weight files as if they were independent compatible models. Phase 1 is already in the Phase 2 lineage; Phase 3 should continue that lineage. Any later adapter merge or quantisation must be an explicit, reproducible conversion followed by regression evaluation for knowledge retention, drawing-plan correctness and native-tool selection.

The external reasoning model is not a fourth adapter and is not part of this weight-composition process. It remains a replaceable planner. It does not need to be downloaded, bundled or merged with the NextAI student.

## 3. Shared plan contract between reasoner and executor

A reasoner must not instruct NextAI to imitate arbitrary mouse movements or blindly click a toolbar label. It should return structured engineering intent and/or an ordered list of exact typed host-tool calls. The common execution pipeline is:

1. **Observe:** identify the active host, version, document, session, units, current model state and live native tool catalogue.
2. **Interpret:** bind user intent and supplied drawings to a design brief; preserve source measurements, dimensions, coordinates, constraints and uncertainties.
3. **Normalise:** produce a host-neutral semantic geometry specification with explicit coordinate system and units. For supported floor plans, the initial MCP convenience contract uses millimetres from the lower-left building-envelope origin.
4. **Resolve capabilities:** select the exact currently advertised tool ID and input schema for that host/version; bind the schema hash. A toolbar/ribbon/workbench observation is discovery evidence, not execution authority.
5. **Validate and review:** check required fields, bounds, dimensions, geometry relationships and unresolved assumptions. Ask rather than fabricate missing design-critical information. Present the complete operation and arguments for local approval.
6. **Execute:** invoke the host-native API inside its transaction/undo model. No generic shell, arbitrary Python, free-form macro or unsafe UI replay is allowed as a substitute for a typed native operation.
7. **Verify:** inspect native object IDs, geometry, dimensions, constraints, room/wall/opening/level relationships, connectivity or feature history as applicable.
8. **Persist:** save, close and reopen where the task's acceptance contract requires it; compare the reopened project against its verified target state.
9. **Report:** distinguish proposed, approved, queued, executed, verified and persisted states. Only a native host receipt with successful independent verification is completion evidence.

Edits use the same pipeline but must bind the intended existing native object(s), establish the pre-edit state, apply a reversible or explicitly confirmed operation, use the host's real undo path when requested, and verify the resulting state.

## 4. Native engine responsibilities

The executor is not a second reasoning model. It is deterministic integration software plus host-specific geometry builders, validators and recovery logic.

- **AutoCAD:** editable DWG entities, layers, dimensions, blocks, 2D/3D geometry and database transactions through the matching AutoCAD API.
- **Revit:** semantic BIM elements, levels, walls, rooms, hosted components, stairs, floors, views and connected MEP systems through the matching Revit API and ExternalEvent/Transaction model.
- **FreeCAD:** parametric document objects, Sketcher geometry/constraints, Part/PartDesign, Draft and Arch/BIM through the installed FreeCAD Python/GUI APIs and document transactions.
- **BIMCraft:** only the exact commands and schemas exposed by the active BIMCraft MCP server and native project engine.

A capability is available only when the running host advertises it and its schema has been validated. A common feature category does not imply that all four hosts implement the same geometry or semantics. If the host cannot perform an operation safely, NextAI must report that limitation rather than make a visually convincing but false claim.

## 5. Drawing image and hand-sketch intake

The drawing/sketch pipeline is a front-end to the same plan contract:

- preserve the original image and its SHA-256;
- use a confirmed scale or user-provided reference dimensions; do not infer metric scale from an uncalibrated picture;
- rectify perspective only when the page corners and aspect ratio are confirmed;
- detect and separate walls, openings, symbols, dimensions and annotations with confidence/uncertainty;
- snap and normalise candidate geometry while preserving source traces;
- report disconnected endpoints, crossings, missing dimensions, ambiguous room topology and other unresolved conditions;
- ask for confirmation before converting the observation into an executable native plan.

The deterministic sketch geometry normaliser is not itself image segmentation or a full vision system. An image-to-native release claim requires a real vision observation stage, user review, the shared plan contract and verified native output in the target host.

## 6. Release gates that remain separate

Training, software compilation and desktop acceptance prove different things.

- **Phase 3 planning data:** the complete, provenance-checked and human-reviewed 2,400 train / 298 validation / 298 held-out test records must exist before publishing the corresponding Kaggle dataset. Counts in a plan or validator are not records.
- **Kaggle:** preflight is not dataset publication, submission or training. Submit only after the reviewed dataset and pinned Phase 2 adapter pass the gates. Retain the exact kernel, dataset, accelerator, adapter and result receipts.
- **Native execution:** each target host/version needs genuine create, edit, undo, save, close, reopen and geometry/semantic validation receipts. CI compilation is not desktop acceptance.
- **Workspace viewport:** a black WPF panel is only the desktop shell. It is not a live embedded native viewport. Each host needs a supported view-surface/handle integration and correct focus, resize, selection and camera routing before that claim is made.
- **Sketch reconstruction:** schema and geometric normalisation tests are not an end-to-end image-to-native acceptance run.
- **Coordinated MEP:** one complete rights-cleared same-building reference bundle and its independently reviewed, host-specific reconstructions are required. A model-source candidate or a fragmented projection is not an approved training bundle.

The four-host product scope remains fixed for this release. Blender is excluded from this integration and Phase 3 acceptance scope.

## 7. Current implementation boundary

The Windows desktop supports an explicit `--external-reasoning` startup mode that does not start the local model. The local .NET stdio MCP server exposes workspace status, live tool discovery, an initial single-storey rectangular-room floor-plan submission route, generic typed native-action proposals, action status and native receipts. Proposals are bound to the current host/version/session/document/tool/schema and require local Windows approval. Native execution and a verified host receipt remain separate steps.

The MCP floor-plan convenience route is intentionally narrower than the complete host-neutral floor-plan contract: its initial preflight accepts explicit rectangular room coordinates, not grid-reference-only rooms, openings, roof geometry or multi-storey geometry. Other capabilities must be discovered through the live typed native tool catalogue and pass their own schema/host validation.

The local Desktop reasoner also supports an ordered native-action sequence of up to 24 live typed operations. It proposes the entire sequence for one user approval, validates every action against the active host's exact live tool ID/schema hash/argument schema, and executes serially. Each next step is held until the preceding operation returns a successful verified native receipt. A host/session/document change, invalid schema, failed receipt or receipt timeout stops the remaining sequence. The sequence is not atomic and does not roll back earlier successful operations. It is a composition mechanism for the operations a host exposes, not a claim that every CAD/BIM object or semantic feature is available in every host. External MCP reasoners can use `nextai.request_native_action_sequence` to submit 1–24 exact typed operations as one proposal. The MCP server validates every step against the active host's live schema, the Windows user approves the entire sequence once, and Desktop routes it through the same serial executor and per-step verified receipt gate used by the local reasoner. MCP `nextai.action_status` reports awaiting approval, approved/ready, executing, rejected/blocked, failed or succeeded states. The sequence is not atomic and does not roll back earlier successful operations.

For general drawing, the model must translate intent into geometry using the actual host's available primitive/semantic commands. AutoCAD, FreeCAD and Revit expose different native primitive types; BIMCraft is governed by its live semantic command catalogue and is not represented as a general-purpose CAD primitive API. Native application verification and save/close/reopen acceptance remain separate.

The live viewport, full sketch vision pipeline, complete four-host drawing capability, all desktop acceptance receipts and the Phase 3 dataset/training gates are not yet complete. This document defines the intended common architecture; it does not assert that those gates have passed.

## 9. Shared engineering playbooks are system resources, not model weights

The architectural, structural, electrical, plumbing, HVAC/MEP and mechanical drawing principles are delivered by the installed Next3D operator system through the read-only MCP tool `nextai.get_engineering_playbook`. The tool accepts a discipline name and returns the relevant versioned curriculum, common workflow rules, code-profile registry, nested native-tool contracts and verification boundaries.

This is deliberately separate from the Qwen3.5 NextAI student adapter:

- A user who selects **External Reasoning** does not need to download or load the NextAI model weights to receive these rules. The connected MCP reasoning client calls `nextai.get_engineering_playbook` for `architecture`, `structural`, `electrical`, `plumbing`, `hvac_mep` or `mechanical` before drafting.
- The same MCP tool and resources are available in **Local Reasoning**. The local model may additionally learn these patterns from training, but learned weights are not the sole storage or delivery mechanism for the product's engineering rules.
- Next3D's deterministic host adapters, live schema checks, review gates, approval bridge and native read-back remain responsible for safe execution. A playbook response is guidance only; it cannot approve an external calculation, transmit a drawing, or mutate a CAD/BIM document.
- The external structural model receives the structural request assembled by Next3D, performs numerical analysis/design, and returns a traceable result. Next3D checks completeness and provenance; an independent qualified engineer reviews the result. The external model cannot self-approve, and NextAI does not become a structural solver.
- These resources are small application assets. They are not model tensors, are not blended into external model weights, and do not require the user to install our local student model.

Example external-reasoning sequence:

1. Call `nextai.get_engineering_playbook` with `discipline="architecture"` before interpreting or editing an architectural drawing.
2. Call it with `discipline="structural"` for structural recognition, request completeness, provider/consent rules and calculation-result review requirements.
3. Inspect the live native capability catalogue for the active host/version, then prepare a typed proposal using only the returned schema.
4. Obtain local user approval and verify the native receipt and read-back.

This lets customers bring a supported external reasoning model while still using Next3D's own drawing principles and controlled execution system.
