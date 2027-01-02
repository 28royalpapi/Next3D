# DigitalHub separate-discipline IFC source audit — 2026-12-29

**Disposition: strong source candidate; not admitted to Phase 3 training.** The complete pinned IFC4 source audit passed. Ground/first-floor model-derived views are being generated in a separate workflow step and still require visual inspection and user approval.

## Provenance

- Dataset project: [IFC-Bench DigitalHub](https://huggingface.co/datasets/ifc-bench/ifc-bench/tree/main/projects/digital_hub)
- Original project source: [RWTH E3D DigitalHub](https://github.com/RWTH-E3D/DigitalHub/tree/master)
- Immutable IFC-Bench revision: `9e47a955e2d394e9a7ab66669ab9d71459e39503`
- Project-specific licence: MIT, with copyright notice for RWTH Aachen University — E3D Institute of Energy Efficiency and Sustainable Building. Preserve that notice and permission statement.
- Full source audit: [GitHub Actions run 52455206094](https://github.com/28royalpapi/Next3D/actions/runs/52455206094)
- Audit artifact: [artifact 18117701390](https://github.com/28royalpapi/Next3D/actions/runs/52455206094/artifacts/18117701390)

## Immutable source-file identities

| File | Discipline | Bytes | IFC schema | Declared length unit | SHA-256 |
|---|---|---:|---|---|---|
| `arc.ifc` | Architecture | 9,022,255 | IFC4 | metre | `19d7d02d53c2b88e86890ee236297b12bbb0f7748030cd32ff6a22762e9966bb` |
| `heating.ifc` | Heating | 20,890,415 | IFC4 | millimetre | `a5603e8f6aa4cbf63aece92f92f503e9a578702d8fe96a6d4661490f1843710d` |
| `plumbing.ifc` | Plumbing | 25,178,864 | IFC4 | millimetre | `0b1d6b0abd8d4cc3f5f798c7581bed2b39b40110ba6348d5470bbef646cfed79` |
| `ventilation.ifc` | Ventilation | 12,737,833 | IFC4 | millimetre | `c0a1807875957c4154d45d14a3b5ed480dd3178a5bdc3262302a7eccf76d5cb1` |

All four use IFC4 and describe the same DigitalHub building. The architecture file is in metres; the three services files are in millimetres. The source registry records the individual file hashes, source object identifiers, file sizes and licence.

## Verified level correspondence

| Common storey | Architecture | Heating | Plumbing | Ventilation |
|---|---:|---:|---:|---:|
| Basement `B01_OKRD` | −3.37 m | −3.37 m | −3.37 m | −3.37 m |
| Ground `E00_OKRD` | −0.15 m | −0.15 m | −0.15 m | −0.15 m |
| First `E01_OKRD` | 3.75 m | 3.75 m | 3.75 m | 3.75 m |

The three target storeys are present in all four files. The raw source values for the three service models are −3370, −150 and 3750 millimetres; they normalise to the same elevations as the architecture file. The initial two-floor view scope is `E00_OKRD` and `E01_OKRD`, with the basement retained in the source audit but not selected for the first review images.

Directly contained object counts by file:

| File | Basement | Ground | First |
|---|---:|---:|---:|
| Architecture | 63 | 314 | 208 |
| Heating | 302 | 732 | 761 |
| Plumbing | 100 | 565 | 345 |
| Ventilation | 102 | 616 | 592 |

These are direct IFC spatial-containment counts, not totals for every object nested or referenced elsewhere in each model.

## Discipline and system evidence

| Discipline | Named IFC systems | IFC group-member assignments | Port-to-port relationships | Selected physical elements |
|---|---:|---:|---:|---|
| Heating | 42 | 5,659 | 1,873 | 914 pipe segments, 5 pumps, 65 valves |
| Plumbing | 19 | 3,105 | 1,025 | 504 pipe segments, 3 valves |
| Ventilation | 4 | 3,933 | 1,310 | 595 duct segments |

The system catalogues include heating return/supply groups, domestic cold/hot water, rainwater/wastewater, and supply/outdoor/exhaust air groups. These counts establish that the source files contain explicit system-group relationships and many `IfcRelConnectsPorts` relations; they are materially stronger than the Duplex MEP model, which had no named system groups or port connections.

**Important limits:** group-member totals include `IfcDistributionPort` objects as well as physical service elements. The audit did not find `IfcRelConnectsPortToElement` relationships in these files. Port-to-port relationships and system grouping are not proof of end-to-end connectivity, correct attachment, complete systems, sizing, hydraulic balance, electrical loading, HVAC performance or engineering-code compliance.

## View extraction and admission status

The registry now selects `E00_OKRD` and `E01_OKRD` for all four files. The review-view extractor has been updated to:
- accept IFC4 distribution-element subclasses such as pipe/duct segments, fittings, valves and heating equipment;
- identify separate output layers as architecture, heating, plumbing and ventilation;
- convert each model's declared storey elevations into metres before rendering and reporting;
- retain system catalogue metadata alongside the extracted views.

The four model-derived views (architecture, heating, plumbing and ventilation) for each selected floor are not source-author 2D sheets. They are diagnostic projections/sections derived from IFC geometry. Their geometry, room registration and visual legibility must be checked before anyone considers them reference images.

No views have yet been approved for training. No drawing-to-action-plan targets have been authored or human-reviewed from this candidate. No four-host native reconstruction or native execution receipt exists. The candidate remains `positive_training_eligible=false`.
