# BIMpedia Clinic IFC source and discipline audit — 29 December 2026

**Candidate:** bimpedia-clinic-three-storey-architecture-structure-mep-cc-by-4
**Audit:** [GitHub Actions run 52515109076](https://github.com/28royalpapi/Next3D/actions/runs/52515109076), artifact [18143345143](https://github.com/28royalpapi/Next3D/actions/runs/52515109076/artifacts/18143345143).
**Source page:** https://bimpedia.org/tools/sample-ifc-files/
**Licence:** CC BY 4.0; attribution to BIMpedia Clinic by BIMpedia (bimpedia.org), https://creativecommons.org/licenses/by/4.0/.

## Original source bytes verified

All four URLs returned IFC STEP files and were opened with IfcOpenShell 0.9.0.post1. Their exact byte counts and SHA-256 values are:

| File | Bytes | SHA-256 |
|---|---:|---|
| bimpedia-clinic.ifc | 634,999 | eecbaccd3b2cad40844d338be12d8aafe81790fafe2fb956f9a954ca48896176 |
| bimpedia-clinic-architecture.ifc | 305,232 | 6a5d1c63bdd5267f0c1c0bfce4431504d8b402d043d290acbedc6b6b8c2ba821 |
| bimpedia-clinic-structure.ifc | 212,213 | 140721250a4a52307d291743365f13ea3f91bef3bd10b4f3ef44c165c684573d |
| bimpedia-clinic-mep.ifc | 130,305 | ca937dc29c2f6defc9a6cb04d3e1d007586e031fd1be5ee2899a98df4e927c3f |

The IFC headers identify a common source timestamp of 2026-11-06T03:29:17-05:00, authoring application IfcOpenShell 0.8.4.post1 and the CC BY 4.0 credit string.

## Same-building identity and level coverage

The architecture, structure and MEP split models share the same storey GlobalIds as the whole-building file. Each split file's element GlobalIds are completely represented in the whole model:

- Architecture: 1,160/1,160 GlobalIds match the whole building (100%).
- Structure: 848/848 (100%).
- MEP: 583/583 (100%).

The architecture and MEP models share four exact storeys:

| Storey | Elevation |
|---|---:|
| 00 Ground floor | 0.0 m |
| 01 First floor | 3.6 m |
| 02 Second floor | 7.2 m |
| 03 Roof | 10.8 m |

This is strong evidence that the source split files belong to one model and share levels/identity.

## What the MEP model actually contains

The MEP file contains two distribution systems:

| System | Predefined type | Members | Member classes |
|---|---|---:|---|
| LTHW heating | HEATING | 43 | 6 pipe segments, 2 pumps, 35 unitary equipment |
| Supply air | VENTILATION | 55 | 12 dampers, 6 duct segments, 37 unitary equipment |

The source-page description identifies fan-coil units, air-handling units, ducts, pipes, fire dampers and pumps. The per-level inventory contains heating/supply-air elements at all three occupied levels.

However, the audit found no electrical outlets, lighting fixtures, cable segments, electrical appliances or circuits. It found no sanitary terminals, waste terminals, waste treatment devices or plumbing interceptors. There are also zero IfcDistributionPort, IfcRelConnectsPorts or IfcRelConnectsPortToElement entities in the MEP file. The two IFC distribution-system groups are useful source semantics, but native port connectivity is not encoded.

The model also contains approximately 25 intentional defects according to its publisher. It is an educational diagnostic model, not a clean design or construction-ready package.

## Admission disposition

- Original file download, STEP identification and SHA-256: **PASS**.
- Same-building split-file GlobalId and storey identity: **PASS**.
- Architecture + structure + heating + supply-air source: **VERIFIED PARTIAL PACKAGE**.
- Electrical discipline: **MISSING**.
- Sanitary/domestic water/waste plumbing: **MISSING**.
- Complete coordinated eight-sheet architecture/electrical/HVAC/plumbing package: **NOT MET**.
- Human/user visual review and four-host action-plan review: **PENDING**.
- Positive Phase 3 training eligibility: **false**.

This is a strong partial HVAC/heating source and a potential architecture-to-MEP context fixture. It does not close the complete coordinated MEP blocker. No positive training records have been created from it.