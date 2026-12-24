# NextAI Phase 3 — mechanical-part seed drawings

**Status:** Two controlled, dimensioned mechanical-part smoke-test references are now registered in this folder. They are not positive training records and have not been reconstructed in live AutoCAD or FreeCAD.

These seeds fit inside the existing Phase 3 mechanical stage (steps **4,001–5,000**: 500 AutoCAD + 500 FreeCAD). The Phase 3 budget remains **6,000 additional optimizer steps**. No steps or stage allocations were added. Revit and BIMCraft cover mechanical building services in the separate same-building MEP stage; this machining-parts stage is AutoCAD and FreeCAD only.

## MCH-001 — L-shaped mounting bracket

![MCH-001 repository preview](MCH-001_preview.svg)

Known geometry: 100 × 60 × 70 mm envelope, 10 mm base/web, two Ø12 web through-holes and two 24 × 14 mm obround base slots. [Exact geometry and acceptance checks](MCH-001_geometry_spec.json).

## MCH-002 — stepped shaft with keyway

![MCH-002 repository preview](MCH-002_preview.svg)

Known geometry: 120 mm overall length, stepped Ø20/Ø30/Ø24/M20 end sections, with an 8 × 40 × 3.3 mm keyway on the Ø30 section. [Exact geometry and acceptance checks](MCH-002_geometry_spec.json).

The repository SVGs above are labelled preview diagrams. The companion ZIP contains the full-sheet SVG/PNG drawings and matching editable DXF files for replay. The ZIP also includes the build script, manifest and local DXF parser validation report.

## Acceptance boundary

- These are controlled practice fixtures authored for NextAI, not customer/as-built drawings or release-for-manufacture documentation.
- No material grade, load rating, manufacturing process, surface finish, fit class, thread class or unspecified detail is implied.
- AutoCAD and FreeCAD must reconstruct each item independently from identical reference bytes using their own live, visible, enabled native tools. Do not import one host's completed file into the other.
- A positive training record requires exact host/version, live toolbar/workbench catalogue, visible-control-to-tool mapping, exact native tool ID/schema hash, successful native receipts, independent dimensional/geometry checks, before/after state, real undo and save/close/reopen evidence.
- Local DXF parser reopen is not native AutoCAD or FreeCAD acceptance. Both seeds remain `positive_training_eligible=false`.
- Two seeds are an initial smoke-test set, not the full mechanical corpus. The existing full-run gate requires **250 train + 25 validation + 25 test mechanical reference groups**, each paired across AutoCAD and FreeCAD.
- Phase 1/Phase 2 mechanical records have not been audited in this update; this package does not claim those phases have proven mechanical coverage.

## Files

- `MCH-001_geometry_spec.json`, `MCH-002_geometry_spec.json`: exact dimensional contracts.
- `mechanical_seed_manifest.v1.json`: IDs, hosts, hashes, stage mapping and acceptance policy.
- `generation_validation.json`: local DXF reopen, units, entity counts and file hashes.
- [Download the companion seed bundle](https://github.com/28royalpapi/Next3D/blob/nextai-phase3-native-reconstruction-operator-20261224/training/nextai/operator_phase3/mechanical/README.md) — see the chat attachment for the ZIP with DXF/PNG/full-sheet files.
