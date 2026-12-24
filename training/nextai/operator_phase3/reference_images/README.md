# Phase 3 reference-image directory

**Status:** The folder contains four user-reviewed source-preview PNGs, but the architectural/MEP image package is still partial and none of these previews alone constitutes a positive native training record.

## Architecture and building-services reference previews

The source-led candidate is the Innerscene 17 × 9 m house drafting set. The following are the current viewer links:

- [A-201 ground-floor plan](https://www.innerscene.com/v/5wdowMF3LwPDPmqFy01POA)
- [A-202 upper-floor plan](https://www.innerscene.com/v/5lo3ZTwIVG2tmYgHgC1a0G)
- [E-101 electrical/lighting plan](https://www.innerscene.com/v/7NDk0CZu1Yptk4RDuagS7T)
- [M-101 HVAC plan](https://www.innerscene.com/v/7j6CMT0kX18jTuVFxJWYcZ)

The three user-reviewed previews A-201, A-202 and E-101 come from the same identified 17 × 9 m building set. The generic plumbing detail preview is a **separate practice reference**, not plumbing for this house. The full eight-sheet same-building MEP gate remains unmet: matching upper-floor electrical, ground/upper HVAC (where required by the sheet package) and ground/upper plumbing drawings have not all been confirmed and materialized. Do not invent or combine sheets from different buildings.

The earlier assistant-authored mansion/floor-plan sheets were rejected and must not be used as positive training references.

## Mechanical parts are a separate Phase 3 task family

Two controlled mechanical smoke-test references have now been added under [the mechanical folder](../mechanical/README.md):

- **MCH-001:** L-shaped mounting bracket, with two Ø12 web holes and two obround base slots.
- **MCH-002:** stepped shaft with a specified keyway and nominal threaded end.

They sit inside the existing Phase 3 mechanical-parts stage, steps **4,001–5,000**, allocated **500 AutoCAD + 500 FreeCAD**. They do not add steps. Revit and BIMCraft cover building-services mechanical MEP in the separate four-host MEP stage, not machining-part reconstruction.

The drawings are controlled practice fixtures, not certified manufacturing drawings. Their DXF files reopen in the local parser as millimetre drawings, but that is not a live AutoCAD or FreeCAD result. Both parts remain ineligible as positive training data until the user approves them and each is independently reconstructed in both AutoCAD and FreeCAD with live toolbar/workbench inventory, exact native tool/schema bindings, actual receipts, independent geometry checks, undo and save/close/reopen evidence.

The two parts are only an initial smoke-test seed. The full-run mechanical data gate remains **250 train + 25 validation + 25 test reference groups**, each with paired native sessions in AutoCAD and FreeCAD. Phase 1/Phase 2 mechanical records have not been audited in this update, so this does not claim earlier mechanical coverage.

## Admission rule

A positive training record must use authentic, traceable source geometry; carry the exact same reference bytes through every required host; record actual host/version and live visible enabled controls; bind each native action to the exact live tool ID/schema hash; contain successful action receipts; pass independent dimensional/geometry checks; and prove undo plus save/close/reopen persistence.

No incomplete architecture/MEP bundle or untested mechanical fixture may be silently promoted to a successful training example.
