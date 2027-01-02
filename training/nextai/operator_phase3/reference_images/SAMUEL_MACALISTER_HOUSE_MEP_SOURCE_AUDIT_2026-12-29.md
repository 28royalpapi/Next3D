# Samuel Macalister sample-house / MEP source audit — 29 December 2026

**Candidate:** `ifc-bench-samuel-macalister-sample-house-architecture-mep`  
**Source audit:** [GitHub Actions run 52512763860](https://github.com/28royalpapi/Next3D/actions/runs/52512763860), artifact [18141216819](https://github.com/28royalpapi/Next3D/actions/runs/52512763860/artifacts/18141216819).  
**Pinned IFC-Bench revision:** `2cf7ed638dda9e2e5ab8ffbf235d66c938ad6bc1`.  
**License:** GNU GPL v3 (GPL-3.0-or-later), as stated in the project model card and `license.txt`; copyright BIMserver.org (2009–2017). Project-owner licence decision has not been given. No dataset admission is allowed under the separate Amatect CC BY-SA approval.

## Pinned source files

| File | Bytes | SHA-256 | Schema | Entities | Active length unit |
|---|---:|---|---|---:|---|
| `arc.ifc` | 25,400,254 | `1421b55315b99044b639db2704dc086aeb42a37d6032bbc2aecdc8649f7c05f2` | IFC4 | 496,141 | millimetre |
| `mep.ifc` | 29,610,955 | `de8835f2852a7be4cabceeba1bed3027a3bcc3f3c3cc69ae2b16e58ac4158ecb` | IFC4 | 460,168 | metre |

Both source files downloaded at their pinned sizes and passed the STEP text integrity/structure parser.

## Important MEP result

The MEP file is genuinely richer than the previous combined-MEP candidates:

- 15 IFC distribution-system entities.
- 37 system-group assignments.
- 2,024 `IfcRelConnectsPorts` relationships.
- 92 `IfcRelConnectsPortToElement` relationships.
- 4,140 nested distribution ports.
- 15 service-to-building relationships.

Named service systems include sewer, cold water, hot water, water circulation, supply air, extract air, outdoor air, exhaust air, cooling flow/return, heat flow and heat return. Example membership: supply air 309 elements; extract air 97; sewer 90; cold water 220; hot water 108; heat flow 339; heat return 329. These are IFC topology/type facts, not proof of engineering correctness, hydraulic/airflow sizing or code compliance.

## Why this does not close the same-building MEP source gap

The two files have a material internal identity/storey mismatch:

| Evidence | Architecture file | MEP file |
|---|---|---|
| IFC project name | `001-00` | `Geldropseweg 47` |
| IFC building name | `Samuel Macalister sample house design` | `Hybrid BIM building` |
| Main occupied storeys | Level 1 at 0.0 m; Level 2 at 3.0 m | Ground at 0.0 m; first at 3.5 m; second at 7.0 m |

The model card labels the two files as architecture and MEP for a modern Samuel Macalister house, but the embedded IFC project/building names and level counts/elevations do not substantiate that they represent the same building and coordinate frame. The current two-storey architecture file cannot be paired with this three-storey MEP file as one coherent eight-sheet source family without further authoritative provenance.

## Admission decision

- Source bytes, file sizes and source hashes: **PASS**.
- MEP system topology evidence: **PASS** as a separate MEP systems research fixture.
- Shared architecture/MEP building identity and floor-level alignment: **FAIL / NOT PROVEN**.
- GPLv3 project licence approval: **PENDING**.
- Coordinated same-building eight-sheet MEP family: **NOT ADMITTED**.
- Positive training eligible: **false**.

This MEP IFC may be useful later as a standalone MEP systems capability/evaluation fixture after its GPLv3 use is separately approved. It must not be combined with the architecture file or counted as the missing coordinated same-building MEP training source on the current evidence.
