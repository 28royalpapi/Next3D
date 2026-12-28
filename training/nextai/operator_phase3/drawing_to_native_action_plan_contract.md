# Phase 3 drawing-to-native-action-plan contract

**Purpose:** Train the Phase 2 student to interpret existing approved drawing images and produce valid, ordered native action plans for AutoCAD, Revit, FreeCAD and BIMCraft.

## No redrawing requirement
The four committed, user-approved PNGs under `operator_phase3/reference_images/` are visual inputs. Do not redraw, regenerate, or replace them merely to create training records. Preserve their bytes and SHA-256. The model must interpret the dimensions, walls, rooms, openings, annotations and symbols visible in each source image. Any illegible or absent value is an uncertainty to resolve, not a value to invent.

## Two separate evidence classes
1. `planning_supervision`: a human-reviewed, drawing-grounded interpretation and proposed native action sequence. This is eligible for model training after the validator passes. It is **not** proof that an application executed the sequence.
2. `native_execution_evidence`: a real application session, exact live tool/schema, receipt, native object identity and persistence/undo evidence. It is reserved for connector evaluation and release acceptance. It is not a precondition for starting planning training.

Never relabel a plan as an executed trace. Never fabricate coordinates, dimensions, room names, object IDs, tool schemas, successful receipts or host capabilities.

## Record contents
Each JSONL record must contain:
- immutable `record_id`, split and task family;
- reference image path, SHA-256, drawing/sheet identity, discipline and level;
- visual interpretation: observed geometry/features, dimension strings with source locations, room/space identities, wall/opening relationships, annotations, units and confidence;
- explicit unknowns and questions/assumptions;
- applicable principles from the Phase 3 architecture notes;
- exactly one target host and its application/version capability catalogue;
- per-tool ID, purpose, full parameter schema, schema version/hash, units, preconditions, side effects, limitations and verification method;
- ordered proposed actions with arguments conforming to those exact schemas, dependencies and expected postconditions;
- validation results and reviewer provenance.

A record may use the same image bytes for all four hosts, but it must have four separately authored host-specific plans. Revit schemas must never be copied into BIMCraft, and AutoCAD/FreeCAD tools must not be treated as interchangeable.

## Drawing interpretation rules
- Read dimensions from the drawing where legible; record the exact string and its location. Do not silently convert units or infer scale.
- Distinguish a wall centreline, wall face, room boundary and opening.
- Model a shared partition once, not as two overlapping room boxes.
- Doors/windows must be associated with their host wall and genuine opening; a symbol overlay alone is insufficient.
- Preserve room adjacency, circulation, stair/landing/void and floor-to-floor relationships.
- Distinguish existing drawing facts, user-confirmed requirements, inferred hypotheses and unresolved values.
- If a value is ambiguous or missing, emit a clarification requirement and do not create a coordinate-dependent action that assumes it.

## Training and evaluation
The 6,000-step target remains unchanged. Split by source-building/reference-family before generating variants to prevent image leakage. Validation and test images must not appear in training. The training set is a planning corpus; it does not need successful desktop receipts. Keep a separate held-out action-plan evaluation and a separate native connector acceptance report.

Do not submit a 6,000-step run until the planning corpus contains enough reviewed, non-duplicated examples across all four hosts and the notebook/trainer explicitly consume this schema. The existing 3,500/350/350 *native-session* quotas and four-host desktop gate must not be silently repurposed as planning-data quotas.
