# Amatect Farmhouse V-001 — source-grounded four-host architecture plan candidate

**Status:** DRAFT FOR VISUAL, LICENCE, COORDINATE AND HOST-PLAN REVIEW — NOT A TRAINING RECORD  
**Evidence class:** planning-supervision candidate; no native execution is claimed.  
**Reference group:** `amatect-virginia-farmhouse-v001-two-storey-architecture-review-01`  
**Source:** Amatect / Jay Osborne, *Farmhouse Drawing Set V-001* (2014–2015).  
**Source licence:** CC BY-SA 3.0. **Project-owner conditional approval is recorded for private/internal Phase 3 architecture-planning training use**, subject to attribution, modification notices and ShareAlike obligations. Public redistribution of an adapter trained on this source remains private or must use CC BY-SA 3.0 pending a separate legal release decision. See `licensing/AMATECT_FARMHOUSE_V001_CC_BY_SA_3_0_CONDITIONAL_APPROVAL_2026-12-29.md`.


## Current source-use decision

Private/internal architecture-planning use under CC BY-SA 3.0 is conditionally approved by the project owner and recorded in `licensing/AMATECT_FARMHOUSE_V001_CC_BY_SA_3_0_CONDITIONAL_APPROVAL_2026-12-29.md`. This resolves the earlier private-training licence hold. It does not approve visual interpretation, the candidate common datum, host plan details, public adapter distribution, or dataset admission. The current training eligibility remains false until the separate visual, geometry/semantic, host-plan and attributable human-review gates pass.

## Immutable source integrity

The author download page is [Amatect Farmhouse](https://www.amatect.com/farmhouse). Its official CAD download is `FarmhouseV-001a.dwg`.

- Original DWG signature: `AC1027`; bytes: `1,928,787`.
- Original DWG SHA-256: `a8a06a5aebf91fd79398b505d299f8becd9e5deee9832603bd813dfc6bd6ab43`.
- Original DWG SHA-1: `e332e9f1e86ccad05c13a9b94a530aa28d16065c`.
- Source PDF SHA-256: `5d3c5552f4fc5710e1bef0b92c6c5f35f460da47b22e7a80e9e4183b56dbfdbf`; 2,660,844 bytes; 25 pages.

The DWG was downloaded by the source-materialization workflow and signature/hash-checked. It was converted only for inspection using LibreDWG `dwg2dxf`, pinned to upstream commit `0e062c4cd7e9f39eb2dcf2ae17d5f76ab4ce7b90` and archive Git-blob SHA-1 `f30d50ed8e86094a43ca88a90c5f5cdf9d6ef048` (LibreDWG is GPL-3.0-or-later).

- DXF size: `12,212,477` bytes; SHA-256: `ed9fd441c86ba971dd006d77dc92e2168f2cb1ca152d9bd24d76216e813357bf`.
- DXF header: `$ACADVER=AC1027`, `$INSUNITS=1` (inches), `$MEASUREMENT=0`.
- Source modelspace: 19,940 entities.
- DXF audit: 0 reported errors, 317 repairs/fixes.

**Conversion caveat:** LibreDWG logged unknown SAB tags and unstable/unsupported class warnings. Some advanced or vertical-specific objects may be lost or altered. The source DWG and original PDF remain authoritative; DXF is an inspection derivative only. Any geometry relying on unsupported objects must be checked in native AutoCAD.

## Exact ordered source drawing bundle

| Order | Sheet | PDF page | Use | Rendered PNG SHA-256 |
|---:|---|---:|---|---|
| 1 | A1.2 | 6 | First-floor plan | `f97bee32cef9c562186dbee668b740808d097320a69edb57134a4e543ac54cff` |
| 2 | A1.3 | 7 | Second-floor plan | `5892ae853ffda7150adefe1a58593bfae76b9fb9283da7b9a0d1c73d72e7b2f7` |
| 3 | A3.0 | 18 | Building section | `81dcfc4a37cd2a16a73caf6c8d2fde2cdce7097703d7e623aa14ef14400d3559` |
| 4 | A3.2 | 20 | Central hall and stair section | `f5e3482960232b8aaa7c764ee0dfda227d528e74685fdf6ec8e9c70afa0d282f` |
| 5 | A4.0 | 21 | Stair and wall details | `d2462d2be733c472721385d204d12a052eef27a13e82911dc8406fb297f7c742` |

The first and second floor sheets were independently rendered from the DWG-derived DXF and visually compared against the original PDF sheets. The main room layout, perimeter geometry, stair core, doors/windows and porch geometry visibly correspond. This is a technical source comparison, not user approval and not proof that every converted DXF object survived losslessly.

## Source-grounded building interpretation

### Levels and footprint

A1.2 and A1.3 each show a principal footprint of 32 ft × 16 ft:

- Width: 384 in = 32 ft = 9,753.6 mm.
- Depth: 192 in = 16 ft = 4,876.8 mm.
- A3.0/A3.2 level callouts: first-floor finish `+0′-0″` (0 mm), second-floor finish `+10′-0″` (3,048 mm); top of plate `+19′-0″`; roof ridge `+29′-2″`.

The candidate local origin derived from DWG dimension/geometry alignment is:

| Sheet | Candidate WCS origin (inches) | Local footprint (mm) |
|---|---|---|
| A1.2 first floor | (1824.000078, 6577.274715) | 0,0 to 9753.6,4876.8 |
| A1.3 second floor | (3456.000078, 6577.274715) | 0,0 to 9753.6,4876.8 |

These two WCS origins are separate drawing sheet locations. They are **not** an approved common project datum or coordinate transform. The proposed shared local coordinate system must be approved before the plans are used to generate native geometry.

### Extracted spatial labels

The reproducible vector extraction preserves drawing handles and local coordinates for each selected entity. Examples of room-label insertion points (mm, from the candidate sheet origin):

| A1.2 first floor | X | Y |
|---|---:|---:|
| Living room | 1825.0 | 3725.2 |
| Kitchen | 8321.5 | 3725.2 |
| Dining | 8321.5 | 1677.5 |
| Utility | 6191.9 | 2823.7 |
| Coats | 6191.9 | 1947.4 |
| WC | 6191.9 | 4661.4 |
| Laundry | 3794.6 | 2219.4 |
| Front porch | 1825.0 | -1121.3 |
| Back porch | 5474.3 | 5682.0 |

| A1.3 second floor | X | Y |
|---|---:|---:|
| Main bedroom | 1889.8 | 2538.4 |
| Bedroom | 7922.0 | 1593.6 |
| Bathroom | 7939.0 | 4602.6 |
| Stair hall | 4814.7 | 4602.6 |

These are the label insertion points, not room centroids, boundaries or rectangular extents. Do not send them as room rectangles to a host adapter.

### Extracted vector-entity coverage

The reproducible extraction script `training/nextai/operator_phase3/extract_amatect_plans.py` emits the original entity handle, DXF entity type, source layer, WCS coordinates, candidate local millimetres, geometry/control points and entity bounding box.

| Sheet | Total entities | Lines | Dimensions | Arcs | Circles | Polylines | Inserts | MTEXT |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A1.2 | 553 | 373 | 59 | 5 | 10 | 21 | 24 | 49 |
| A1.3 | 477 | 295 | 55 | 13 | 10 | 17 | 24 | 47 |

The extraction is stored as `CAD-SOURCE/converted/plan-vector-coordinate-audit.v1.json` in the source-materialization artifact (1,031,803 bytes). Its Actions-artifact SHA-256 is `20b12f9413c9b408e913e5898872a41fd7dbd178f5bc9b0872b0fb4207a43c13` (parser ezdxf 1.4.4). A1.2 also contains 1 HATCH; A1.3 contains 1 HATCH and 1 ELLIPSE, included in the entity totals above. It intentionally stores vector primitives and original handles instead of guessing semantic wall/room/opening categories from the source's partly generic/numeric layer names.

**Remaining geometry work:** identify and connect wall-face/centreline segments; classify the actual doors/windows and their clear widths/offsets; reconcile interior room polygons and stairwell/winder geometry across A1.2/A1.3/A3.0/A3.2/A4.0; and confirm the common datum. No wall type, opening schedule, room rectangle or stairwell rectangle has been fabricated.


## DWG vector dimension extraction update (29 December 2026)

The pinned vector audit now retains the original DXF `DIMENSION` entity measurements and extension/dimension-line points instead of relying only on raster reading:

- A1.2 first floor: **59 measured dimension entities**.
- A1.3 second floor: **55 measured dimension entities**.
- Both sheets independently contain a 384 in × 192 in principal envelope (32 ft × 16 ft; 9,753.6 × 4,876.8 mm).
- The source audit records each dimension's DXF handle, source layer, dimension type, exact measurement in inches and millimetres, any text override, both extension points, and dimension-line point.
- Audit artifact SHA-256: `20b12f9413c9b408e913e5898872a41fd7dbd178f5bc9b0872b0fb4207a43c13`.

This is an important improvement over the raster-only draft, but it does **not** automatically identify which dimension belongs to a specific room, wall face/centreline, door/window opening or stair boundary. The semantic association and common coordinate transform remain review gates. Keep the source geometry as measured, not as invented room rectangles or host parameters.


## Source-authored symbol and annotation extraction update (29 December 2026)

The original DWG-derived DXF vector audit also contains named source block inserts and text labels. The new extractor preserves each block insert's DXF handle, source layer, local-mm insertion point, rotation and X/Y/Z scale, plus MTEXT handle/layer/text/position. It classifies only explicit source block-name patterns; it does not infer wall semantics from numeric layers.

| Sheet | Door-symbol inserts | Window-symbol inserts | Plumbing-fixture symbols | Source entities |
|---|---:|---:|---:|---:|
| A1.2 — first floor | 6 | 5 | 3 | 553 |
| A1.3 — second floor | 6 | 7 | 1 | 477 |

A1.2 has source block names `door plan 36 thirdclosed`, `door plan 30`, `door plan 24`, `window plan 30`, `window plan 24`, `Sink - Kitchen - 2`, `Sink - Corner - 1` and `TOILET wall hung plan`. A1.3 contains the corresponding door/window blocks and `TOILET round TOTO top`.

The plan text preserves room labels including living room, kitchen, dining, front porch, utility, coats, WC, laundry, main bedroom, bedroom, bathroom and stair hall. Stair notes include `16 RISERS @ 7.5\"`, `3 RISERS @ 7.5\"` (ground floor), UP/DOWN markers, railing and the referenced stair detail on A1.7.

**Interpretation boundary:** those block names prove the source drawing contains those symbols. They do not prove host-native family/type choices, exact wall cut geometry or exact opening dimensions. The DXF's numeric layers 0–5 still cannot be safely labelled as walls/partitions/room boundaries without reviewing the block definitions and full vector geometry against the original PDF. The shared local datum and semantic schedule remain unapproved.

## Host-specific native action plans

Every host plan below is a separate native plan. Exact live versions, runtime tool schemas and host catalogue hashes still need to be captured from the installed applications before any action plan can be approved.

| Host | Native entry | What the current builder actually supports | What remains blocked |
|---|---|---|---|
| AutoCAD | `autocad.inspect_drawing`, then `autocad.create_floor_plan` | Live schema is `autocad-native-api-1.1.0`; create tool takes `floor_plan_json`. `FloorPlanBuilder.BuildMultiStorey` accepts 2–100 independent levels and a staircase list, generates editable 2D storey plans arranged side-by-side plus 2D stair detail views. | This is not a native 3D building, 3D stair, slab, roof or elevations. Room records are rectangles; openings are attached to a named room edge with offset/width. Vector mapping is required first. |
| Revit | `revit.inspect_project`, then `revit.create_floor_plan` | Live schema is `revit-native-api-1.0.0`; create tool takes `floor_plan_json`. Multi-storey route creates native Levels, Walls, bounded Rooms, RoomTags and hosted door/window families when compatible family symbols are loaded. | The stair output is native 2D DetailCurves on connected floor-plan views, not a 3D Revit Stair. This path does not create slabs, roof or elevation geometry. |
| FreeCAD | `freecad.inspect_document`, then multi-storey building path | Adapter exposes single-storey `freecad.create_floor_plan`; separate `build_multistorey_building` supports 2–100 levels with independent floor plans, floor plates, checked slab solids, voids/open-to-below and native checked stair solids. Roof solids and TechDraw elevations are conditional on an approved roof specification. | Current solid stair types are straight, dog-leg and half-turn; quarter-turn/spiral solids remain gated. The source's winder stair/well geometry must be verified against the supported footprint before selecting one. |
| BIMCraft | Live MCP `tools/list` and `list_commands`; then `bimcraft.create_floor_plan` | Runtime-discovered command builder requires level, type, wall, floor and room capabilities with live parameter schemas; it can dry-run, execute and inspect the model after execution. | No command ID is assumed. Stair, roof, openings, family/type and elevation commands must be found in the running app catalogue and checked against exact schemas before they can appear in a plan. |

A read-only inspection preflight is now explicitly specified before any reconstruction call:

- **AutoCAD:** `autocad.inspect_drawing({})`, schema version `autocad-native-api-1.1.0`, with the source-defined object-only/empty-properties JSON Schema.
- **Revit:** `revit.inspect_project({})`, schema version `revit-native-api-1.0.0`, with the same object-only/empty-properties schema.
- **FreeCAD:** `freecad.inspect_document({})`, schema version `freecad-draft-api-1.1.0`, with the same object-only/empty-properties schema.
- **BIMCraft:** discover and invoke only the live read-only `desktop_context`, `inspect_model` and `list_commands` MCP tools after `tools/list`; schemas and version are captured from that live server.

These are source-code-grounded read-only inspection steps, not completed desktop observations. Exact installed app/server versions, session/document identities and actual live schema SHA-256 values still must be captured from each user's running host session. No mutating create-floor-plan action is authorised by this draft.

All four host pathways use independent native calls. The intended level elevations are source-derived at 0 and 3,048 mm, but the common plan origin, geometry schedule and exact native types remain review gates. The source's annotated 16 risers at 7.5 in, 10 in typical tread, 7.5 in typical riser, 6 in minimum winder depth and 80 in minimum clear are retained as requirements. Do not substitute a generic dog-leg/half-turn merely because that is the available host tool if it fails to match the source winder.

## Scope boundary

This five-sheet bundle is for **architecture only**. A1.5/A1.6 are reflected-ceiling/electrical sheets, not a complete coordinated MEP package. This source set supplies no complete same-building two-floor HVAC and plumbing plans. It must not be counted as the eight-sheet coordinated MEP reference group.

## Human decisions required before admission

1. The project owner has conditionally approved private/internal Phase 3 architecture-planning use under CC BY-SA 3.0. Preserve attribution, source/licence links, modification notices and ShareAlike conditions. Do not publicly distribute an adapter trained on this source under a proprietary licence without a separate legal release decision; keep it private or use CC BY-SA 3.0.
2. Visually approve or reject the five-sheet architecture bundle; the full-resolution PDF and CAD-derived comparisons must be checked.
3. Approve the common coordinate datum/origin transform.
4. Review the vector-derived wall, room, door/window and winder-stair schedule against the original DWG and PDF.
5. Inspect each host's exact installed version, active project context and live tool catalogue/schema hashes.
6. Obtain attributable reviewer identity, timestamp and approval for the drawing interpretation and each host-specific plan.

**Admission remains false.** This candidate is not in train/validation/test JSONL and does not count toward 2,400/298/298. It contains no positive execution claim or fabricated human approval.
