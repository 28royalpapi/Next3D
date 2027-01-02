# Amatect Farmhouse Drawing Set V-001 — source and visual review (2026-12-29)

**Disposition: source PDF and original DWG successfully materialized and hash-verified; five architecture sheets and four architecture/electrical/RCP sheets have been technically inspected. The source is conditionally approved by the project owner for private/internal Phase 3 architecture-planning training under CC BY-SA 3.0. Human visual/engineering review, common-datum approval, semantic vector mapping and four-host plan review remain pending. This is not a complete eight-sheet coordinated MEP package.**

## Source provenance and byte verification

- Original source: Amatect / Jay Osborne, *Farmhouse Drawing Set V-001* (2014–2015).
- Wikimedia Commons source page: https://commons.wikimedia.org/wiki/File:Farmhouse_Drawing_Set_V-001.pdf
- Direct source file: https://upload.wikimedia.org/wikipedia/commons/5/57/Farmhouse_Drawing_Set_V-001.pdf
- Stated licence: Creative Commons Attribution-ShareAlike 3.0 Unported (CC BY-SA 3.0). The source itself displays the BY-SA marking and open-source blueprints notice.
- Attribution: Amatect / Jay Osborne (2014–2015), *Farmhouse Drawing Set V-001*. Link the licence, provide attribution and note modifications; adaptations must be shared under CC BY-SA 3.0 or a compatible licence.
- Materialization workflow: [run 52472728514](https://github.com/28royalpapi/Next3D/actions/runs/52472728514), **PASS**.
- Artifact: [18123373538](https://github.com/28royalpapi/Next3D/actions/runs/52472728514/artifacts/18123373538).
- Original PDF: 2,660,844 bytes, 25 pages.
- SHA-1: `bea8a1911b9cebffadaebee5c603dfa360a41ece` (matches the pinned source value).
- SHA-256: `5d3c5552f4fc5710e1bef0b92c6c5f35f460da47b22e7a80e9e4183b56dbfdbf`.
- The workflow verified the PDF signature, exact byte count, SHA-1 and page count before rendering. It then computed SHA-256 for every preview PNG.
- Local review package: `amatect-farmhouse-source-review-package.zip`; contact sheet: `amatect-farmhouse-review-contact-sheet.png` (available in the current work session, not committed into the repository).

## Visually inspected pages

All four page renders are full-sheet previews at 3,060 × 1,980 pixels. The drawing title blocks specify a scale of 1/4 inch = 1 foot. The source uses imperial dimensions; do not silently convert dimensions or infer metric values.

| Sheet | Page index | Preview SHA-256 | Observed content | Review disposition |
|---|---:|---|---|---|
| A1.2 — First-floor plan | 5 | `f97bee32cef9c562186dbee668b740808d097320a69edb57134a4e543ac54cff` | Living room, laundry, WC, utility, coats, kitchen, dining, front/back porches, central stair, chimney/woodstove, doors and swing arcs, windows, dimension strings and north arrow. | **Conditional architecture candidate.** Dimensioned and clearly labelled; requires human visual/engineering review. |
| A1.3 — Second-floor plan | 6 | `5892ae853ffda7150adefe1a58593bfae76b9fb9283da7b9a0d1c73d72e7b2f7` | Main bedroom, bedroom, bathroom, stair hall, chimney, stair, doors/windows, dimension strings and roof/porch relationships. Stair callout shows 16 risers at 7.5 inches. | **Conditional architecture candidate.** Paired with A1.2 from the same source set; exact stair geometry still needs the referenced stair detail and human verification. |
| A1.5 — First-floor reflected ceiling/electrical plan | 8 | `5a00e31afffb2c0c5bfa4f5e7d403bd217179622a985d847ab44d73a6abe0384` | First-floor ceiling types/heights, lights/fans, switching and electrical/ceiling symbols; architectural room context remains visible. | **Conditional electrical/RCP candidate.** Suitable for a narrow drawing interpretation task after review, not a connected electrical-system design. |
| A1.6 — Second-floor reflected ceiling/electrical plan | 9 | `8e27e6094662828add94d13400080fa093246747e777f1078d3d804c027c35e5` | Second-floor ceiling types, lighting/fan symbols, switching and electrical/ceiling notation; room/stair context remains visible. | **Conditional electrical/RCP candidate.** Suitable for a narrow drawing interpretation task after review, not a complete wiring/circuit design. |

The first- and second-floor plans appear to belong to one consistent farmhouse drawing set: the title block, sheet numbering, grid/section references, central stair and overall plan geometry correspond. The two electrical/RCP sheets carry the same project identity and level geometry. This supports a same-building architecture/electrical reference family, subject to human confirmation.

## Useful training scope if rights are cleared

Potentially suitable planning targets after explicit human review:
- interpret a dimensioned first/second-floor residential plan in imperial units;
- preserve the same building identity while mapping each floor separately;
- identify visible rooms, wall boundaries, doors/windows, swing arcs, porches and the stair location;
- interpret the stair callout and defer unresolved tread/landing detail until the referenced detail sheet is checked;
- interpret first/second-floor reflected ceiling and electrical symbol layouts as drawing-level documentation.

Do not infer hidden geometry, structural adequacy, services sizing, electrical circuit continuity or code compliance from these sheets. The source itself says plumbing and HVAC are design-build items; the PDF does not provide the coordinated eight-sheet same-building architecture/electrical/HVAC/plumbing package required for the Phase 3 coordinated MEP family.

## Licence and commercial-admission gate

CC BY-SA 3.0 is materially different from the CC0 preview assets already approved. The project owner has conditionally approved private/internal architecture-planning training use subject to attribution, modification notices, ShareAlike controls and private Kaggle visibility. This project admission decision does not settle whether model weights/adapters must be shared under CC BY-SA 3.0; public adapter distribution remains blocked pending a separate legal decision.

- Current licence status: `PROJECT_OWNER_CONDITIONALLY_APPROVED_PRIVATE_TRAINING_USE_CC_BY_SA_3_0` (see `../licensing/AMATECT_FARMHOUSE_V001_CC_BY_SA_3_0_CONDITIONAL_APPROVAL_2026-12-29.md`).
- User visual/engineering approval: `PENDING`.
- Human engineering/source review: `PENDING`.
- Positive training eligibility: `false`.
- No source content from this PDF has been inserted into the Phase 3 JSONL corpus or attached to Kaggle.

This note records source provenance and AI-assisted visual triage. It is not legal advice, user approval, human engineering sign-off or a claim of native CAD/BIM reconstruction.
