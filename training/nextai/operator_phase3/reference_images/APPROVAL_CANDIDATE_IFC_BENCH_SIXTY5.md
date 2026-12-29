# Source review candidate — IFC-Bench Sixty5 multidisciplinary residential model

**Status: CANDIDATE ONLY — not user-approved, not admitted to Phase 3 training.**

This candidate was registered on 2026-12-29 after inspecting the Hugging Face repository files, project model card, explicit licence file and IFC-Bench v2 QA records. It is being considered because several discipline-separated IFC models describe the same residential project.

## Source and provenance

- Dataset: [IFC-Bench](https://huggingface.co/datasets/ifc-bench/ifc-bench)
- Project directory: [projects/sixty5](https://huggingface.co/datasets/ifc-bench/ifc-bench/tree/main/projects/sixty5)
- Original source named by the model card: [buildingSMART Community-Sample-Test-Files — IFC 2x3 SDK S1](https://github.com/buildingsmart-community/Community-Sample-Test-Files/tree/main/IFC%202.3.0.1%20(IFC%202x3)/SDK%20-%20S1)
- Pinned Hugging Face repository revision: `9e47a955e2d394e9a7ab66669ab9d71459e39503`
- Project model card: `projects/sixty5/model_card.md`; its front matter states `CC BY 4.0`, identifies Selahattin Doelger as author, and says the source is buildingSMART.
- Project licence file: `projects/sixty5/license.txt`; it states Creative Commons Attribution 4.0 International. It leaves the copyright holder unspecified. Attribution chain and precise reuse conditions therefore still require review.

## Source model files inventoried

| File | Discipline | Bytes | Hugging Face LFS object ID |
|---|---|---:|---|
| `arc.ifc` | Architecture | 342,657,851 | `309a933d6100242b2c67e76bb5f039e1f878a560` |
| `electrical.ifc` | Electrical | 97,058,912 | `3786919694acbc85516153a385272af720d91450` |
| `plumbing.ifc` | Plumbing | 222,099,255 | `c4c42a6fea31d749c4bc9f23d688d7580d016f55` |
| `ventilation.ifc` | Ventilation | 114,891,068 | `714f4028966bf67c76da8dc1f3c3cfe57fcd6537` |
| `facade.ifc` | Facade | 6,067,026 | `c13adda8182ecd60ea490b530cff77ab9d9598e8` |
| `kitchen.ifc` | Kitchen | 49,670,229 | `2948471107a75699bb3f40e521935770ebf15df7` |
| `str.ifc` | Structural | 7,422,441 | `5b538771e21ac698ca31045a791c4a2057dbc119` |

The four principal architecture/electrical/plumbing/ventilation IFC files total **776,707,086 bytes**. All seven discipline files total **839,866,782 bytes**, before the licence, model card and snapshot. The full project folder is about 840 MB. Do not copy this large source pack into the Next3D Git repository just to register it; retain the pinned external source references.

## What the project records establish

The model card describes Sixty5 as a modern residential complex at Strijp-S and lists architecture, electrical, plumbing, facade, kitchen, structural and ventilation IFC models as belonging to that same complex.

The IFC-Bench v2 QA records for project `sixty5` provide additional model-derived evidence:

- QA record 790 (dataset row index 788) describes 19 defined storeys: foundation, ground, levels 1–16 and roof. It reports residential units on 17 storeys, from ground floor through level 16.
- QA records 791–810 provide level-by-level residential unit summaries/elevations. The model notes simplified residential-unit spaces rather than detailed apartment-room definitions.
- Electrical QA records 840–855 describe electrical components, lighting, conduits, distribution equipment and level-based distribution.
- Plumbing QA records 856–872 describe plumbing systems, pipes, fittings, terminal devices, water heating equipment and network details.
- Ventilation QA records 883–899 describe ventilation, duct and associated pipe networks. One response reports 2,052 duct segments across 19 building levels.

These are QA summaries derived from the IFC files, not direct inspection of the raw model geometry. The IFC files still need independent parsing and visual/model review.

## Important limitations — do not overstate the MEP coverage

1. This is a discipline-separated **native IFC model collection**, not an eight-sheet 2D drawing set. It does not provide the required eight original ground/upper raster drawing sheets. Any floor-plan, reflected service or discipline views must be generated from the source models using a reproducible extraction process and then visually reviewed before use as model inputs.
2. The ventilation QA reports **zero hydronic heating/cooling systems** and no dedicated cooling system. It is valid to describe the supplied model as ventilation/air-distribution coverage, not as complete active HVAC coverage.
3. The model card says 105 apartments, while an IFC-Bench QA answer reports 110 residential units. This conflict must be resolved against the raw IFC model before either count is used as a label.
4. The project source licence explicitly states CC BY 4.0, but the copyright holder is unspecified in the licence file. Required attribution must be retained and the upstream provenance reviewed.
5. The source files have not yet been imported, visually audited, or independently rebuilt in AutoCAD, Revit, FreeCAD or BIMCraft.
6. The presence of an IFC model does not satisfy the four-host rule. Every target host must independently create its own native project from the same approved reference inputs; direct import or conversion of one host's result into another does not count.
7. The candidate is not suitable for a small two-storey residential reconstruction exercise without extracting and separately reviewing a clear, representative two-level scope.

## Admission gate

Before this candidate can contribute to Phase 3 planning supervision:

- confirm source attribution and CC BY 4.0 reuse conditions;
- download and hash-pin only the source files needed for the selected scope;
- inspect the raw IFC model identities, geometry, units, levels and discipline alignment;
- extract a documented, repeatable set of same-building visual views for a defined floor range;
- have the resulting images and scope visually approved;
- produce independently reviewed drawing interpretations and distinct ordered plans for AutoCAD, Revit, FreeCAD and BIMCraft using exact host-specific tool schemas;
- keep model-derived planning supervision separate from any native-execution success evidence.

**Current disposition:** `CANDIDATE_PENDING_SOURCE_PROVENANCE_AND_USER_VISUAL_REVIEW`. This does not replace the current 17 × 9 m Innerscene source candidate, does not close the existing eight-sheet drawing gap, and does not make the Phase 3 dataset ready for Kaggle.
