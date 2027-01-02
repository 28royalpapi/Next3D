# Coordinated same-building MEP source candidates — 29 December 2026

**Purpose:** identify a credible same-building source for architecture + electrical + HVAC + plumbing reconstruction and coordinated MEP beta evaluation.  
**Disposition:** source candidates only. No source in this review is admitted to Phase 3 training.

## 1. Best technical candidate — Autodesk Snowdon Towers

Official sources:
- Revit 2027 sample-project catalogue: https://help.autodesk.com/view/RVT/2027/ENU/?guid=GUID-61EF2F22-3A1F-4317-B925-1E85F138BE88
- Snowdon Towers project description and model coordination: https://help.autodesk.com/cloudhelp/2026/ENU/Revit-GetStarted/files/GUID-5DA26FF7-85B3-4E9D-A9F2-FADDD02D88D6.htm

The official documentation identifies a multi-model project containing:
- Architectural model.
- Electrical model.
- HVAC model.
- Plumbing model.
- Structural model.
- Site model.
- Façades model.
- Point cloud.

Autodesk states that the models use the same coordinate system / internal origin and can be linked together. The project description lists a complete set of sheets and models actual architectural elements (walls, doors, windows, floors, ceilings, roofs, stairs, railings, ramps, rooms and shafts), electrical fixtures/equipment/conduits, plumbing fixtures/piping/roof drains/sanitary/domestic-water systems, and HVAC equipment/ducts/pipes/spaces.

**Why this is the strongest technical beta fixture:** the same official project family appears to cover the four required disciplines, with separate authoring models, a shared coordinate basis and real project documentation. It is substantially more complete than the previously reviewed West Riverside, WBDG, Bimpedia Clinic, DigitalHub and combined-MEP Duplex candidate sets.

**Rights gate — BLOCKED:** the Revit sample-project documentation does not display a Creative Commons or other open licence granting redistribution or model-training rights. Autodesk's intellectual-property policy identifies models and other non-text materials included in Autodesk products as in-product content and directs users to the applicable product licence; it says other, non-pre-approved use of Autodesk content requires a separate permission request. Autodesk Support separately instructs users to request permission for marketing/presentation use of Revit sample models. These statements do not establish that private internal model training is prohibited, but they also do not grant it.

Required before any Phase 3 materialization or dataset admission:
1. Obtain written permission or an applicable licence from Autodesk and any third-party contributors covering copying, derivative view generation, internal model training, validation/test use, commercial model use, and redistribution (if contemplated).
2. Download the exact project package only after rights are confirmed; record each model's byte count, SHA-256, project/version metadata and provenance.
3. Verify that all separate model files in the chosen project release remain in one shared coordinate frame and agree on levels/storeys, not merely by filename.
4. Extract same-building view bundles and sheet/view schedules reproducibly. Preserve source model files; distinguish native authored sheets from model-derived projections.
5. Have a human reviewer inspect the exact architecture, electrical, HVAC and plumbing outputs before writing host-specific plans.

**Current disposition:** technically promising, rights not cleared, files not hash-audited in this branch, zero records admitted.

## 2. Open-licence alternative — VTT / Nordic Innovation BIM4LCA

Official sources:
- BIM4LCA downloads: https://www.nordicsustainableconstruction.com/knowledge/2024/august/bim4lca-files
- Nordic Council of Ministers report, section on discipline models: https://pub.norden.org/us2024-439/8-bim-models-supporting-the-bim-based-building-lca.html

The official page describes residential and office example buildings, each produced in wooden- and concrete-structure variants. The project uses separate architectural, structural, electrical and HVAC native/IFC models. The wood-framed variants also include sprinkler systems according to the project report. Electrical content is stored under the HVAC / MagiCAD-for-Revit folders. The official page gives the BIM4LCA files a CC BY-SA 4.0 licence and provides ARCH, STRUCTURAL and HVAC archive downloads.

Exact published attribution:
> BIM4LCA BIM Files © 2024 by Nordic Innovation, an organisation under the Nordic Council of Ministers, licensed under CC BY-SA 4.0.

**Scope limitation:** the official description does not establish a distinct domestic-water/sanitary plumbing discipline model. HVAC, electrical and sprinkler content must not be relabelled as full plumbing. This source is therefore a useful open-licence architecture/electrical/HVAC/sprinkler candidate, but it does not currently close the complete architecture + electrical + HVAC + plumbing requirement.

**Licence decision:** CC BY-SA 4.0 is not the CC BY-SA 3.0 conditional approval already recorded for the Amatect farmhouse. Do not treat that approval as transferable. Keep the VTT archive private and outside the training corpus until the exact licence version, ShareAlike obligations, adapter/data distribution and commercial model terms receive a separate approval.

**Current disposition:** open-licence candidate, archive-level inventory pending, plumbing completeness not proven, no records admitted.

## 3. Existing candidates remain partial or excluded

| Candidate | What is verified | Why it does not close the full MEP gate |
|---|---|---|
| West Riverside Hospital | Separate architecture, mechanical, plumbing and electrical IFC files; matching selected storeys; CC BY 3.0 source licence. | Model-derived plumbing views are not readable whole-floor plans; electrical views are device-location only; no IfcSpace; not eight source-authored sheets. |
| WBDG two-storey office | Architecture and combined MEP IFCs share levels; model-derived architecture views usable as candidates. | MEP is combined and has no reliable discipline separation; no separate electrical model. |
| Bimpedia Clinic | Architecture/structure and MEP split models share project/storey identifiers; CC BY 4.0. | MEP contains heating/supply-air systems but no electrical or sanitary/water plumbing content. |
| DigitalHub | Architecture and separate heating, plumbing and ventilation IFC candidates. | No electrical model; model-derived projections are incomplete and no source-authored complete plan set was verified. |
| buildingSMART Duplex | Two-storey architecture and combined MEP source models, CC BY 4.0. | Combined MEP is not separate electrical/HVAC/plumbing source coverage; not an eight-sheet discipline set. |

## 4. Admission definition

A candidate is not a training source simply because a download page exists or IFC models share a project name. A full same-building MEP beta source must provide:
- Architecture for each selected storey.
- Electrical for those same storeys.
- HVAC for those same storeys.
- Plumbing (domestic water, sanitary, waste/vent/drainage as applicable) for those same storeys.
- Verifiable building identity, level mapping, coordinate registration and source relationship.
- Exact model/source hashes, licence text and attribution requirements.
- Reproducible views with readable context, dimensions/tags where the source includes them.
- Human visual review and separately authored action plans for AutoCAD, Revit, FreeCAD and BIMCraft, based on each live host's own tool/schema catalogue.

**Do not substitute** a generic plumbing detail, an unrelated building's plumbing model, a combined unclassified MEP export, or a model-derived view with missing context for a required discipline sheet.

## Decision

Prioritize Snowdon Towers for a rights-and-source-permission enquiry because it is the best technically complete candidate. In parallel, continue VTT archive indexing as the more open-licence route, but do not claim it supplies plumbing. Neither candidate is currently admitted to train, validation or test.
