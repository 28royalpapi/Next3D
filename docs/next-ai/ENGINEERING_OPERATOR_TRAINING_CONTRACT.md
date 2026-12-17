# NextAI engineering-operator training contract

**Purpose:** make NextAI learn to inspect a live CAD/BIM workspace, reason about the current model and task, use the active application's real operations, react to actual results, and verify the resulting project. The target is an engineering operator—not a conversational CAD reference that repeats stored answers.

## Product behavior

For each turn, the operator must be able to:

1. **Observe:** identify the active application and exact version; inspect the current document, units, coordinate system, selection, active command, view, native objects and available capabilities. Use a real viewport image where available alongside structured native state.
2. **Understand:** infer what the user is doing and what the current model contains. Distinguish native geometry, annotations, BIM semantics, feature history, constraints and external references. Do not infer geometry or requirements that are not observed.
3. **Discover:** request the live callable operation list and exact parameter schemas from the active host. Static documentation teaches concepts; the installed host's live API/catalogue decides what can actually be called.
4. **Plan:** choose a sequence of native operations, units, preconditions, dependencies, expected results and checks. Ask only for a missing requirement that blocks safe progress.
5. **Act:** produce a typed operation call, obtain approval for consequential changes, and let the reviewed host adapter execute it inside the application's own transaction/undo boundary. Never execute model-generated shell, Python, C#, LISP, macros or arbitrary command strings.
6. **Observe again:** consume the actual tool response and refreshed native workspace. Continue, revise or stop based on what really happened—not on an assumed success.
7. **Verify and preserve:** inspect object IDs, geometry, relationships, feature dependencies and warnings; save, close and reopen; record a revision receipt and report unsupported operations honestly.

This is a closed-loop perception–reasoning–tool-use system:

`live workspace + viewport + request → plan → approved native tool call → real tool result → refreshed workspace → next decision`

The model does not need to memorize every answer or every command. It needs to learn how to use the current context and tools. Software knowledge should be supplied by versioned local documentation, searchable references and live capability discovery; the application adapter performs the actual operation.

## Host priority

The initial four-host benchmark remains Windows-first and is pinned to:

| Host | Initial benchmark version | Training emphasis |
|---|---:|---:|
| AutoCAD | 2025 | **45%** — primary CAD benchmark; DWG state, UCS/WCS, layers, entities, command context, 2D and 3D operation as implemented |
| Revit | 2025 | **40%** — primary BIM benchmark; documents, levels, families, hosted elements, walls/floors/roofs, views, schedules and relationships |
| FreeCAD | 26.3 | **7.5%** — parametric feature history, constraints, solids, architecture and native document round-trips |
| BIMCraft | 0.12 | **7.5%** — live MCP command discovery, semantic BIM model and native command execution |

AutoCAD and Revit together therefore receive **85% of the native-operator replay weight**: 45% AutoCAD and 40% Revit. FreeCAD and BIMCraft retain 7.5% each for meaningful cross-platform coverage. These percentages apply to verified native execution replay, not to the entire corpus: the broad engineering-knowledge corpus remains intact. They must be tested on real desktop installations, not merely source parsing or an SDK compile. The current AutoCAD typed executor is still a limited drawing-operation subset; Revit's typed operator is also a subset. Missing operations must be implemented in the host adapter before training examples can claim they can be executed. Civil 3D is a future host adapter and acceptance cohort, not a validated part of this four-host release.

## What counts as training evidence

| Level | Evidence | What it teaches / proves |
|---|---|---|
| L0 | Authored knowledge and schematic examples | Concepts and safe policies only; not application operation |
| L1 | Task episodes with the exact live host tool schema and schema-valid tool calls | Tool selection, arguments, sequencing and plan formation |
| L2 | Captured native execution episodes with before/after workspace state and real tool results | Closed-loop action, observation, correction and failure recovery |
| L3 | Real native save/close/reopen receipts with object and geometry checks | Persistence and round-trip reliability |
| L4 | Independent engineering/domain validation | Technical correctness within the stated scope; not implied by CAD execution |

A generated drawing, synthetic screenshot, mocked tool result, CLI fixture or source-code inventory is never L2/L3 evidence. Failed native actions are valuable recovery examples, but remain labelled as failures.

## Training record contract

Each L1/L2/L3 episode must keep a complete, auditable trajectory, not just a question/answer pair:

- exact application, version/update, document identity and schema/version identifiers;
- genuine initial workspace observation: viewport image (where available), active view, selection, units, coordinate system, object summaries, native feature/relationship state and command/capability catalogue;
- user request and confirmed brief values, with their provenance;
- chosen tool name, exact schema and arguments; no guessed operation IDs or undocumented parameters;
- actual tool response, including errors, created/changed object IDs, geometry or property evidence and transaction/undo receipt;
- refreshed post-action observation, next decision and any corrective action;
- split lineage at the project/skill-family level so related views or paraphrases do not leak across training, validation and test;
- explicit permission, privacy and licence provenance for screenshots, models and documents.

The model target is tool use and response to tool feedback. Do not fabricate a success response for a tool call. L0 lessons may be retained as background/replay material, but they must not be the main or sole evidence for final operator fine-tuning.

## Minimum admission gate before final operator fine-tuning

The final training manifest must contain, for **each** of AutoCAD, Revit, FreeCAD and BIMCraft, at least one independently traceable record in each category:

- live workspace observations;
- schema-grounded tool-use episodes;
- real native execution traces;
- native save/reopen receipts.

This is a minimum gate, not a mastery claim. The benchmark must assign exactly 45% of native-operator replay weight to AutoCAD, 40% to Revit, 7.5% to FreeCAD and 7.5% to BIMCraft. The weights must sum to 100%. The committed bounded-training profile allows up to 8,000 optimizer steps at effective batch size 8 (64,000 training exposures), with 50% of those exposures reserved for successful native operator traces. With a maximum of four replays per distinct trajectory, the full 64,000-exposure budget requires at least 3,600 distinct AutoCAD traces, 3,200 Revit traces, 600 FreeCAD traces and 600 BIMCraft traces. It also requires 720/640/120/120 save-close-reopen receipts respectively. At a 6,000-step run, the dynamic gate scales these minimums down to 2,700/2,400/450/450 traces and 540/480/90/90 save-reopen receipts. These are trace-volume admission thresholds, not claims of mastery.

The data split must prove zero cross-split project and skill-family leakage, and must never use held-out data for gradient updates or retrieval. The code gate is implemented in `training/nextai/final-operator-training/operator_training_gate.py`. The present 832-record course is L0-only and must fail this admission gate.

## Evaluation and promotion

Evaluate the parent and candidate on identical unseen tasks with the exact live host context. Measure separately:

- workspace/application recognition and interpretation;
- task intent and missing-information decisions;
- live tool discovery and operation selection;
- argument/schema correctness, units and coordinate systems;
- multi-step order and dependency management;
- response to actual success/error feedback and re-planning;
- identity-preserving edits, undo/rollback and revision history;
- 3D view navigation and derived 2D deliverables;
- native save/close/reopen and geometry/relationship integrity;
- latency, memory, model size and local/offline operation.

Training loss and generated-example counts are not operator-quality metrics. A candidate is promoted only on measured improvement in the held-out operator suite without critical regressions. Each host/version is accepted separately.

## Current safety and honesty rule

Until native operations, observations and receipts exist for a host/version, show that host as **not yet accepted**. A model may reason about a capability from reference knowledge, but must not claim it can execute it. Never claim professional engineering approval or code compliance from generated CAD/BIM geometry alone.

## Autodesk competitive baseline (checked 17 December 2026)

Do not position NextAI on the claim that Autodesk has no AI. Autodesk already documents AI-driven AutoCAD features, including Smart Blocks and Markup Assist, and the Autodesk Assistant is available in AutoCAD 2026 and later. Autodesk's Revit 2027 Assistant documentation describes project/model queries and task automation such as creating a door schedule. Autodesk states that Assistant capabilities vary by product and version.

The initial engineering-operator acceptance cohort remains pinned to AutoCAD 2025 and Revit 2025 for reproducible compatibility tests. Add separate competitive test cohorts for AutoCAD 2026/2027 and Revit 2027 before making any claim that NextAI is more capable than Autodesk's native Assistant.

Official baseline references:
- [Autodesk: AI-driven AutoCAD features](https://www.autodesk.com/support/technical/article/caas/sfdcarticles/sfdcarticles/What-are-the-AutoCAD-AI-driven-features.html)
- [Autodesk: supported products for Autodesk Assistant](https://www.autodesk.com/support/technical/article/caas/sfdcarticles/sfdcarticles/Autodesk-Assistant-Supported-Products-and-How-to-Use-It.html)
- [Autodesk: How Autodesk Assistant works](https://help.autodesk.com/cloudhelp/ENU/Assistant-User-Guide/files/assistant-topics/AA_How_It_Works.html)
- [Autodesk: Autodesk Assistant in Revit 2027](https://help.autodesk.com/cloudhelp/2027/ENU/Revit-WhatsNew/files/GUID-68D8FE6D-C5B0-4503-AE27-02C715BAC25B.htm)

The differentiator to prove is not natural-language chat alone. It is reliable, multi-step, native model creation and revision; live perception of the active workspace; exact host-tool discovery; response to actual execution feedback; robust save/reopen and rollback; broad version compatibility; and operation across Autodesk and non-Autodesk tools. Any acquisition or valuation thesis must follow demonstrated performance, customer usage and defensible integration—not substitute for them.

## Evidence bundle consumed by the training pipeline

The audited base corpus must include `operator_evidence_manifest.json`. The merge step consumes its four per-host receipt arrays:

- `workspace_observations_by_host`
- `tool_use_episodes_by_host`
- `native_execution_traces_by_host`
- `save_reopen_receipts_by_host`

Each receipt must identify its `record_id` in the base corpus training split, an `artifact_path` relative to that corpus, and the SHA-256 of the actual file. The merge rejects missing files, path traversal outside the corpus, hash mismatches and receipts that do not point to a real training record. The operator gate then checks the receipt's host, pinned version, evidence type, split, live/native provenance, schema validation, execution result and persistence checks.

A count-only manifest, a hash string with no corresponding file, or a synthetic/mock result is insufficient. The notebook runs this gate **after** merging the audited base corpus and the L0 reference course, and **before** loading the model or performing gradient updates. The L0 course itself is expected to fail the operator evidence gate.

## Priority weighting in actual training

The 45/40/7.5/7.5 target is applied to **verified native operator replay**, not merely printed as metadata. For a bounded Kaggle run, the trainer selects a deterministic, evenly spread sample from the full progressive engineering curriculum to fill the non-operator portion of the actual exposure budget, then interleaves native operator trajectories throughout the same budget. The replay stream allocates 45% of its exposures to AutoCAD, 40% to Revit, 7.5% to FreeCAD and 7.5% to BIMCraft. The committed profile targets 50% of the actual training exposures for successful native execution traces. A replayable execution must be a complete decision episode: the same training record must include the live workspace observation, the live-schema tool-use episode and the successful native execution receipt. Isolated successful commands without their observation and tool-use context are excluded. To prevent overfitting, each distinct successful native-execution trajectory can appear at most four times in that replay stream. The sampler fails rather than silently underfilling the target if there are not enough distinct complete episodes. It records the requested and achieved fractions, per-host exposure counts, selected base examples and training-window size. The full audited engineering-knowledge corpus remains intact; L0 reference material is never relabelled as native tool execution.


**Replay anti-overfitting limit:** the host-weighted native operator replay is capped at four exposures per unique successful native-execution record. For a bounded Kaggle run, the sampler must fill the configured native-operator share within the actual optimizer exposure window; it fails before model training if the distinct trace pool is insufficient. The run receipt records the budget, requested and achieved fractions, per-host source counts and per-host exposure counts.
