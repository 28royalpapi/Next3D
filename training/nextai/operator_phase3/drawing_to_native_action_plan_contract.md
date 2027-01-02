# Phase 3 drawing-to-native-action-plan contract

**Schema:** `nextai.phase3.drawing-to-native-action-plan.v2`

**Purpose:** Train the Phase 2 student to interpret existing approved multi-sheet engineering drawings, apply NextAI's documented engineering principles, understand complete host-native tool catalogues and produce correct, ordered native action plans for AutoCAD, Revit, FreeCAD and BIMCraft.

## No redrawing requirement

The approved PNGs already committed under `operator_phase3/reference_images/` are visual inputs. Do not redraw, regenerate or replace them merely to create training records. Preserve their bytes and SHA-256. The model must interpret dimensions, walls, rooms, openings, annotations and symbols actually visible in the source images. An illegible or absent value is an explicit uncertainty, never a guessed dimension or coordinate.

A record may contain several ordered reference images. For coordinated building MEP, the package must contain all eight required sheets from the **same building**:
- ground-floor architectural plan;
- upper-floor architectural plan;
- ground-floor electrical plan;
- upper-floor electrical plan;
- ground-floor HVAC/mechanical-services plan;
- upper-floor HVAC/mechanical-services plan;
- ground-floor plumbing plan;
- upper-floor plumbing plan.

An unrelated generic plumbing/HVAC detail cannot fill a missing same-building sheet. Dimensioned mechanical part/assembly tasks require the appropriate orthographic/section drawing and readable dimensions.

## Two separate evidence classes

1. `planning_supervision`: a human-reviewed, drawing-grounded interpretation and proposed host-native action sequence. This is eligible for model training after the planning validator passes. It is **not** proof that an application executed the sequence.
2. `native_execution_evidence`: a real installed application session, exact live tool/schema, native receipt, object identity and verified edit/undo/persistence evidence. This is reserved for connector evaluation and release acceptance. It is not a precondition for planning training.

Never relabel a proposed plan as an executed trace. Never fabricate dimensions, coordinates, object IDs, tool schemas, runtime capabilities, native receipts or successful host actions.

## Record schema

Each JSONL record contains:
- immutable `record_id`, `split`, `task_family`, discipline and level;
- a `reference_group` with a shared group ID, family, confirmed-requirements SHA-256 and source-bundle SHA-256;
- an ordered `reference_images` array; each image has its exact path, SHA-256, drawing/sheet identity, discipline, level and source type;
- drawing-grounded interpretation: observed geometry, exact dimension strings and their locations, room/space identities, wall/opening relationships, annotations, units, confidence and explicit unknowns/questions/assumptions;
- applicable principles from Phase 3 architecture/design notes;
- exactly one target host and its exact application/version capability catalogue, including catalogue provenance, catalogue hash, tool IDs, full JSON parameter schemas, schema versions/hashes, purpose, units, preconditions, side effects, limitations and verification methods;
- ordered proposed actions with arguments conforming to the exact target-host schemas, dependencies and expected postconditions;
- a proposed verification plan and attributable human review status, reviewer and timestamp.

### Planning disposition and clarification-only records

Every record must also contain `planning_disposition` with `status`, `mutation_permitted` and `clarification_questions`.

- `actions_proposed`: `proposed_actions` must be non-empty and `mutation_permitted=true`. Every action must be independently grounded in visible drawing facts or confirmed requirements and must not depend on an unresolved critical fact. This disposition only means the plan may advance to the separate user-approval stage; it is not permission to execute or proof of execution.
- `requires_clarification`: `proposed_actions` must be empty, `mutation_permitted=false`, `interpretation.unknowns` must identify at least one unresolved fact, and `clarification_questions` must contain at least one specific question. Mechanical seed records remain subject to their one controlled, schema-validated native create action and cannot use an empty action list.

A reviewed clarification-only record is a valid planning result. It teaches NextAI to stop and ask instead of inventing dimensions or coordinates. It remains `planning_supervision`, not execution evidence, and does not bypass paired-host, reviewer, split, hash, or full-corpus requirements.

## Same-reference, four-host pairing

One reference group represents one exact drawing/image bundle and one confirmed-requirements hash. For architecture and coordinated MEP, the group must have four independently authored records: AutoCAD, Revit, FreeCAD and BIMCraft. A mechanical component/assembly group must have exactly two independently authored records: AutoCAD and FreeCAD. Tool-grounding, edit/recovery-planning and integrated task groups have four host records.

Every group member must use the identical ordered image bundle and requirements hash, while retaining its own host-specific capability catalogue and independently authored action plan. Every group stays in one train, validation or test split. Cross-host export/import is not a valid reconstruction plan.

## Current MEP capability boundary

The coordinated MEP source package in this planning dataset represents **drawing-level MEP sheet reconstruction**. The current Revit MEP adapter creates editable native 2D detail-curve/text-note overlays, not connected Pipe/Duct/CableTray/Conduit systems; AutoCAD and FreeCAD MEP builders likewise create editable schematics and do not perform engineering sizing, code compliance or clash validation. BIMCraft MEP support must be discovered from its installed live MCP/command catalogue and is not assumed. A record must state this scope and include the exact limitations in its host catalogue. Do not label these plans as connected MEP system modelling or engineering design. If connected MEP system creation becomes a required task, the native adapters must first expose and validate those native operations.

## Drawing interpretation rules

- Read dimension text where legible and record the exact string and its position. State units and do not silently scale or convert.
- Distinguish wall centreline, wall face, room boundary and opening.
- Model shared partitions once; do not duplicate overlapping room boxes.
- Associate doors/windows with genuine host walls/openings and record hinge/swing/host-side details only when visible or specified.
- Preserve room adjacency, circulation, stair/landing/void and floor-to-floor relationships.
- Distinguish drawing facts, confirmed requirements, inference and unresolved questions.
- Do not propose coordinate-dependent actions that rely on unresolved critical geometry.
- Apply each target host's exact tool IDs, schemas, valid parameter ranges and preconditions. A tool with a similar name in another host is not interchangeable.

## Planning-only curriculum and data volume

The 6,000-step target is unchanged. The dedicated `planning_supervision` budget in `phase3_training_budget.v1.json` defines 2,400 reviewed training records, 298 validation records and 298 held-out test records, grouped into the six task families. At effective batch size two, 6,000 updates expose 12,000 training examples (approximately five passes over 2,400 unique records).

These are **planning task records and paired reference groups**, not native application sessions. The older 3,500/350/350 native-execution-session quota is not reused or silently treated as a planning quota. The planner validator enforces family/group counts, host pairing, image-bundle identity, split isolation and full-run coverage before the notebook can train.

## Separate release gate

The Kaggle notebook trains image-to-interpretation and image-to-host-action-plan behavior. It does not claim successful action execution, successful undo, saved native files or desktop acceptance. Actual application execution and the create/edit/undo/save/close/reopen tests remain a separate connector/release workstream and can continue in parallel.
