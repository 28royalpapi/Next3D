# Phase 3 planning-supervision dataset assembly runbook

## Outcome

This runbook prepares the **separate planning-supervision corpus** for the approved 6,000-step Kaggle run. Its purpose is to teach NextAI to read the user's existing drawing bundle, identify geometry and dimensions, apply the documented Phase 3 principles, select capabilities from the active host's versioned native catalogue, and produce a valid, ordered host-specific action plan.

The source drawings are the model inputs. **Do not redraw them.** Their bytes, sheet identities and SHA-256 values must be preserved.

The output is a proposed action plan, not evidence that any native command ran. Real AutoCAD, Revit, FreeCAD and BIMCraft execution receipts remain in the separate connector/release acceptance stream.

## Required corpus size for the 6,000 steps

The authoritative figures are in `phase3_training_budget.v1.json` under `planning_supervision`.

| Split | Records | Paired reference groups |
|---|---:|---:|
| Train | 2,400 | 700 |
| Validation | 298 | 87 |
| Held-out test | 298 | 87 |

The six group families are:
- Tool/capability grounding: 80 train / 10 validation / 10 test groups; four host records per group.
- Architecture: 200 / 25 / 25 groups; four host records per group.
- Same-building coordinated MEP: 120 / 15 / 15 groups; four host records per group.
- Dimensioned mechanical component/assembly: 200 / 25 / 25 groups; two host records per group (AutoCAD and FreeCAD).
- Edit/recovery planning: 60 / 7 / 7 groups; four host records per group.
- Integrated operator planning: 40 / 5 / 5 groups; four host records per group.

These counts total 2,400 / 298 / 298 records. They are **planning records**, not native application sessions. The older 3,500 / 350 / 350 native-session quotas remain in the native execution evidence track and must not be substituted here.

## Existing drawing bundle

Use the approved assets already tracked under `reference_images/` as immutable source inputs. The inventory file `phase3_reference_asset_inventory.v1.json` and source registry identify their origin and current limitations.

A complete coordinated MEP reference group needs all eight sheets from one building:
1. Ground-floor architectural plan.
2. Upper-floor architectural plan.
3. Ground-floor electrical plan.
4. Upper-floor electrical plan.
5. Ground-floor HVAC/mechanical-services plan.
6. Upper-floor HVAC/mechanical-services plan.
7. Ground-floor plumbing plan.
8. Upper-floor plumbing plan.

The generic plumbing-detail reference is not a substitute for a missing sheet from the same building. Likewise, one electrical sheet cannot represent the complete coordinated package. A dimensioned mechanical component/assembly group must include an appropriate dimensioned orthographic or sectioned assembly drawing.

For architecture-only groups, include at least the ground-floor and upper-floor plans. For multi-storey tasks, the record must state which sheets are present and explicitly identify any missing floors.

## One reference group, independently rebuilt by each required host

A reference group represents one exact ordered drawing bundle and one confirmed-requirements object. Its host members must share:
- The same group ID and group family.
- The same confirmed-requirements SHA-256.
- The same ordered drawing/sheet bundle and source-bundle SHA-256.
- The same split (train, validation or test).

Each host has its own independently authored record and its own native capability catalogue and action plan. Architecture and coordinated MEP groups require AutoCAD, Revit, FreeCAD and BIMCraft. Mechanical part/assembly groups require AutoCAD and FreeCAD only. No host may copy another host's command list or claim that an imported/exported model is its independent reconstruction.

Never split members of one reference group across train, validation and test. Never place identical source image bytes in more than one split.

## Host capability catalogue

Use `native_tool_capability_reference.v1.md` as the source-code-grounded inventory of the current typed operations and their limitations. The exact schemas still come from each running adapter's `BuildLiveTools()/build_live_tools()`, or BIMCraft's actual MCP `tools/list`/ `list_commands` response. Record the actual app version and hashes; do not fill a missing BIMCraft command from assumptions.

### Controlled mechanical-part seed operations

The AutoCAD and FreeCAD typed adapters now expose a versioned `create_mechanical_part` action for the two controlled seed IDs in `mechanical/`:
- AutoCAD: `autocad.create_mechanical_part`, schema `autocad-native-api-1.1.0`, implemented with native `Solid3d` primitives and Boolean operations.
- FreeCAD: `freecad.create_mechanical_part`, schema `freecad-draft-api-1.1.0`, implemented with native Part B-rep operations and a `Part::Feature` object.

Both accept the nested `controlled_mechanical_part_seed` JSON specification, validate the resulting solid and bounding extents, and provide receipt-bound undo. They support only MCH-001 and MCH-002. MCH-002's M20 x 1.5 end is represented as a nominal cylindrical segment with thread metadata; no helical thread is generated. Neither seed is load-rated or released for manufacture. The adapter additions and schema tests do not constitute desktop acceptance: each app must still create, inspect, edit, undo, save, close, reopen and verify its own native model before either seed can become positive training data.


## Host capability catalogue

The plan must be based on the target application's tools, not on a generic list of CAD command names.

For each host and exact application version, capture or verify:
- Catalogue source: `versioned_adapter_contract` or `live_host_runtime_capture`.
- Catalogue version, source reference, timestamp with timezone, scope and completeness.
- Every in-scope native tool ID, input JSON Schema, schema version and SHA-256.
- Tool purpose, units, preconditions, side effects, limitations and verification method.
- Exact tool-ID namespace for the host. Do not reuse or relabel another application's tool IDs.

A catalogue marked complete must actually cover the actions needed for that record's task family. Documentation-only toolbar inventories or screenshots without the corresponding exact tool/schema binding are not complete native capability catalogues. BIMCraft runtime commands/schemas must come from its MCP `tools/list` / command discovery, not guessed from another host. If a required schema or parameter constraint is unavailable, record that as an unresolved capability and do not invent a successful action.

## Drawing interpretation and target plan

Each record needs:
- Observed elements and source locations in the image (walls, wall faces/centrelines, room/space boundaries, openings, doors/windows, stairs/landings/voids, equipment, devices, symbols, routes, dimensions, annotations).
- Exact dimension strings and where each is visible. Distinguish illegible or absent values from measured or confirmed values.
- Units and confidence; explicit unknowns, questions and assumptions.
- The linked Phase 3 principles that constrain the reconstruction.
- An explicit planning disposition (`actions_proposed` or `requires_clarification`) and a target-host-specific, dependency-ordered proposed action sequence.
- Schema-valid arguments for every proposed native tool call, expected postconditions and a proposed verification plan.
- Attributable human review: reviewer and timezone-aware review timestamp.

A reviewed record may correctly contain zero native actions when a critical dimension, location, wall relationship, storey, service route or target-host capability is unknown. In that case set `planning_disposition.status=requires_clarification`, `mutation_permitted=false`, supply at least one specific question, retain the relevant item in `interpretation.unknowns`, and set `proposed_actions=[]`. This is a valid stop-and-ask planning target, not an execution failure. Mechanical MCH seed records are an exception: they still require their one controlled, schema-validated native create action. Never invent a dimension or coordinate just to make the action array non-empty.

Do not silently infer scale, invent coordinates or fabricate a room ID. If a dimension, wall relationship, level, route or parameter is ambiguous, mark it as an unknown and request clarification; do not create downstream coordinate-dependent actions that assume its value.

## Source record construction order

For each reference group:
1. Freeze the original approved image files and collect each file's SHA-256. Add the drawing ID, sheet ID, sheet type, discipline, level and source type.
2. Write the confirmed requirements once. Hash the canonical JSON object; re-use that exact requirements object for each required host.
3. Create the reference-group metadata with the shared group ID, correct family, requirements hash and ordered source-bundle hash.
4. Prepare a separate record for each required host. Do not duplicate the same host plan across multiple application targets.
5. Include the full application/version capability catalogue and exact schema hashes for that host.
6. Record the drawing interpretation and ordered action plan. Validate every action's arguments against the exact tool schema.
7. Have a reviewer approve each host plan. The reviewer confirms the interpretation and proposed actions against the drawing and tool catalogue; approval is not a claim of execution.
8. Keep every paired host record together in its assigned split. Use building/reference family isolation, not random row splitting.

## Manifest and SFT preparation

Place the source files in one directory:
`dataset_manifest.json` is created by the manifest builder, and the three JSONL source files plus referenced images are supplied:

```text
phase3-planning-source/
  train.jsonl
  validation.jsonl
  test.jsonl
  images/
    ...
```

Each JSONL line is one host-specific record conforming to schema `nextai.phase3.drawing-to-native-action-plan.v2`. The manifest builder validates full paired coverage and writes a PASS manifest only after all checks succeed:

```bash
python training/nextai/operator_phase3/build_action_plan_dataset_manifest.py \
  --data-dir /path/to/phase3-planning-source
```

It must report `status: PASS`, `full_training_coverage: true`, exact record and group counts, source split SHA-256 values and a data fingerprint. The builder writes `dataset_manifest.json` and a separate `dataset_manifest.sha256` sidecar only after the complete corpus validates. The manifest is write-once: if either file already exists, the builder refuses to overwrite it. If the corpus fails preflight, the pending manifest is removed and no published manifest or digest is left behind. Never edit a manifest or its digest manually. For independent verification, run:

```bash
python training/nextai/operator_phase3/build_action_plan_dataset_manifest.py \
  --data-dir /path/to/phase3-planning-source \
  --verify-only
```

The verifier checks the exact manifest bytes against the SHA-256 sidecar, rechecks the three source split hashes, and reruns full coverage validation. If any source or manifest byte changes, create a new versioned dataset directory and rebuild; do not overwrite the existing manifest.

Then prepare the multimodal SFT package. The CLI enforces full coverage; there is no command-line bypass:

```bash
python training/nextai/operator_phase3/prepare_action_plan_sft.py \
  --source-data-dir /path/to/phase3-planning-source \
  --output-dir /path/to/phase3-planning-sft
```

The converter copies reference images byte-for-byte, retains their hashes and order, inserts one image placeholder for each image, embeds the host's capability catalogue and generates JSON action-plan targets with `NOT_EXECUTED_PLANNING_ONLY`. It writes `nextai.phase3.action-plan-sft.v2` plus a fingerprint for the prepared train/validation/test files.

The Kaggle notebook revalidates the source data, each split hash, all reference images, the prepared SFT rows and their group/split integrity before downloading/loading the model. It also verifies the Phase 2 adapter provenance and T4 hardware, then performs a no-optimizer image-conditioned smoke test. Only after every gate passes can the 6,000 optimizer updates begin.

## Known admission gaps at the time of this runbook

The approved references already tracked are valid visual inputs; they are not, by themselves, a populated planning-supervision dataset. The currently indexed same-building package is incomplete for the full eight-sheet coordinated MEP requirement, and the generic plumbing detail does not belong to that building. The required dimensioned mechanical reference coverage and the complete reviewed host-paired plans/tool catalogues also remain to be admitted.

Therefore the manifest builder must currently fail closed when run against an incomplete corpus. This is intentional. It prevents a few repeated previews, synthetic examples, guessed parameters or unreviewed plans from being treated as a 6,000-step professional training set.

## Completion definition

The planning corpus is admitted only when:
- The full 2,400/298/298 record split and every family/group/host-stage minimum passes.
- Every reference group is complete for its allocated hosts, and its image bundle and confirmed requirements hashes match.
- Every image decodes and matches its SHA-256.
- Every host catalogue is complete for its scope, versioned, attributable and hash-pinned.
- Every action argument conforms to its target tool schema and the action order/dependencies are valid.
- Every record is human-reviewed and labelled planning-only.
- The dataset manifest builder and SFT converter both return PASS.
- Kaggle preflight validates exact immutable source commit, dataset fingerprints, Phase 2 adapter lineage and zero-optimizer multimodal smoke test.

Kaggle training success is a further, separate state. It requires the actual 6,000-step Kaggle execution receipt and final adapter hashes; none of those are implied by a dataset PASS.
