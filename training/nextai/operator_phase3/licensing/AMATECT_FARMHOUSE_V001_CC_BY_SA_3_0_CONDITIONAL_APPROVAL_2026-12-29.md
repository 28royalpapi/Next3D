# Amatect Farmhouse V-001 — Phase 3 source-use decision

**Decision date:** 2026-12-29  
**Decision authority:** Project-owner instruction in this conversation: “Please give the approval.”  
**Decision:** **CONDITIONALLY APPROVED for private Phase 3 architecture-planning training use under CC BY-SA 3.0.**  
**Important boundary:** This is a project data-admission decision, not a legal opinion or a representation that a lawyer has approved model-weight distribution.

## Source and licence

- Work: *Farmhouse Drawing Set V-001* (2014–2015).
- Author / attribution: Amatect / Jay Osborne.
- Source page: https://www.amatect.com/farmhouse
- Original PDF: https://commons.wikimedia.org/wiki/File:Farmhouse_Drawing_Set_V-001.pdf
- Original DWG: https://www.amatect.com/s/FarmhouseV-001a.dwg
- Licence: [Creative Commons Attribution-ShareAlike 3.0 Unported](https://creativecommons.org/licenses/by-sa/3.0/).
- Original PDF SHA-256: `5d3c5552f4fc5710e1bef0b92c6c5f35f460da47b22e7a80e9e4183b56dbfdbf`.
- Original DWG SHA-256: `a8a06a5aebf91fd79398b505d299f8becd9e5deee9832603bd813dfc6bd6ab43`.

The CC BY-SA 3.0 deed permits copying and adaptation for commercial or non-commercial purposes, subject to attribution, ShareAlike and no-additional-restrictions conditions. This project therefore accepts the source for the private Phase 3 architecture-planning dataset, provided the conditions below are implemented. The licence does not grant any endorsement by the creator.

## Required controls

1. **Attribution must travel with every dataset release.** Include the author, title, source URL, licence URL, copyright notice if present, and a plain statement identifying each change. Do not imply Amatect or Jay Osborne endorses NextAI.
2. **ShareAlike must be retained for redistributed adaptations.** Any publicly redistributed adapted drawing pages or other material that is an adaptation of the source must be released under CC BY-SA 3.0 or a licence expressly compatible with it. Do not add access restrictions or technical measures that remove the freedoms the licence grants.
3. **Keep the training source traceable.** Preserve the original PDF and DWG hashes, page identifiers, rendered-image hashes, the vector-extraction provenance, and a copy of this decision in the private training package. Do not substitute the LibreDWG-converted DXF for the original DWG.
4. **Keep this source isolated in the dataset manifest.** Record the licence and attribution per source group. Keep all paired host records and every view/crop from this building in the same split.
5. **Do not treat this as MEP approval.** The source set supports an architecture-only two-level family plus reflected-ceiling/electrical sheets. It does not contain the eight-sheet same-building electrical/HVAC/plumbing package required for coordinated MEP supervision.
6. **Do not publish the model adapter under incompatible terms by assumption.** Creative Commons' AI-training guidance describes a conservative approach under which publicly shared AI models or outputs based on ShareAlike content would follow the same ShareAlike licence. The legal status of model weights and whether an exception applies can depend on jurisdiction and facts. Accordingly, the Phase 3 adapter trained using this source must remain private until one of these release paths is selected: (a) release it under CC BY-SA 3.0, (b) obtain a written legal assessment supporting another licence, or (c) exclude this source and retrain the distributable adapter without it. Do not represent this decision as resolving that separate model-distribution question.

## Kaggle dataset visibility rule

The Phase 3 Kaggle dataset containing this source must be created and kept **private** under the current project-owner approval. Do not make the Kaggle dataset public while it contains the Amatect PDF/DWG, rendered pages, or adapted drawing data. A public release would require a separate project-owner distribution decision and ShareAlike-compliant licensing/attribution for the shared drawing material. The existing Phase 3 Kaggle notebook is also configured as private.

## Scope approved now

- Private/internal copying, hashing, full-sheet rendering, CAD-source inspection, geometry observation and inclusion in a **private** Phase 3 architecture-planning dataset.
- Commercially oriented project development is not prohibited by the CC BY-SA 3.0 deed, provided the licence conditions are followed.
- The source may be used for architecture-only planning records after drawing/geometry and host-specific plans pass the separate review requirements.

## Not approved by this decision

- Admission of the source into train/validation/test JSONL before the drawing interpretation, coordinate transform, vector-to-semantic mapping and each host plan are reviewed.
- Admission into a coordinated MEP reference group.
- Public redistribution of the original or adapted drawing assets outside the ShareAlike conditions.
- Public distribution of model weights under a proprietary or otherwise incompatible licence without a separate legal decision.

## Status separation

`licence_compatibility_status = PROJECT_OWNER_CONDITIONALLY_APPROVED_PRIVATE_TRAINING_USE_CC_BY_SA_3_0`

`human_visual_review_status = PENDING`

`host_action_plan_review_status = PENDING`

`positive_training_eligible = false` until the non-licence review gates pass.

## Basis

- CC BY-SA 3.0 deed: https://creativecommons.org/licenses/by-sa/3.0/
- CC BY-SA 3.0 legal code: https://creativecommons.org/licenses/by-sa/3.0/legalcode
- Creative Commons, “Using CC-Licensed Works for AI Training”: https://creativecommons.org/using-cc-licensed-works-for-ai-training-2/

Creative Commons notes that its AI-training checklist is deliberately conservative and may over-comply with what copyright law requires. This record adopts that conservative posture for public distribution of the derived adapter rather than claiming that the legal question has a universally settled answer.
