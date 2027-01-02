# buildingSMART Duplex four-model source audit — 29 December 2026

**Candidate:** `buildingsmart-duplex-original-four-model-source-set`  
**Evidence:** pinned source-byte and IFC2X3 structural audit; not visual approval, native host execution or training admission.  
**CI audit:** [run 52510473075](https://github.com/28royalpapi/Next3D/actions/runs/52510473075), artifact [18139547769](https://github.com/28royalpapi/Next3D/actions/runs/52510473075/artifacts/18139547769).  
**Pinned source revision:** `7ddf57a201f88a0c213d5322b02ed15e94a60a40` of `buildingsmart-community/Community-Sample-Test-Files`.  
**Source reuse:** CC BY 4.0 as stated in the Ara3D BIM Open Data notice for these exact files. Attribution: BSI (2020), *Duplex Apartment Test Files*, buildingSMART International and original authors. CC BY 4.0.

## Original files verified

| Source file | Purpose | Bytes | SHA-256 |
|---|---|---:|---|
| `Duplex_A_20110907.ifc` | Architecture | 2,380,763 | `b347a2c8aa8fff6db896a4417a9c50c22ac0ccd7c5cfc22b99b8d29336c606ed` |
| `Duplex_MEP_20110907.ifc` | Combined MEP | 17,871,432 | `13976a8e223f177a6d7123679e4b02e750cd90c13f7bb20c593be125d9407119` |
| `Duplex_Electrical_20121207.ifc` | Electrical re-export | 1,602,758 | `d47b014ed5b3428496683ee75e4664013f6df8237ea571b8d13f877cea0b7a94` |
| `Duplex_M_20111024_ROOMS_AND_SPACES.ifc` | Rooms and heating | 8,781,887 | `3cd577ecff9daf91632789a408070251a431b198de7be47f64e01c7fda1be92b` |

All four source files downloaded from the immutable revision, matched their exact byte sizes and SHA-256 values, and opened as IFC2X3 with IfcOpenShell 0.9.0.post1.

## Storeys and coordinates

All four files contain the named Level 1 (0.000 m) and Level 2 (3.100 m) elevations, plus Roof at 6.000 m. The three MEP-related exports use the same Level 1/Level 2 storey GlobalIds. The architecture export has different GlobalIds for those same named elevations; GlobalIds are therefore export-local, not a stable cross-file join key. Align by level name/elevation first and check geometry bounds/overlay separately. This does not, on its own, prove XY co-registration.

## Element-type coverage found

- **Architecture:** 38,898 IFC entities; 21 spaces, 56 standard-case walls, 14 doors, 24 windows, 2 stair objects. The model has distinct Level 1 and Level 2 storey assignments.
- **Combined MEP:** 311,480 entities. Assigned type totals include 407 `IfcPipeSegmentType`, 356 `IfcPipeFittingType`, 16 `IfcSanitaryTerminalType`, 8 `IfcValveType`, 18 `IfcCableSegmentType`, 47 `IfcOutletType`, 28 `IfcLightFixtureType`, 14 `IfcElectricApplianceType`, 6 `IfcProtectiveDeviceType`, 2 `IfcDuctSegmentType`, 2 `IfcDuctFittingType`, 2 `IfcFanType`, 2 `IfcBoilerType`, 14 `IfcHeatExchangerType` and 2 `IfcPumpType`.
- **Electrical re-export:** 30,554 entities. It includes 47 outlets, 28 light fixtures, electrical appliances, protective devices/controllers and panel/device objects at both target levels. It does not contain cable/conduit run type assignments; the separate 18 cable/conduit segment type assignments occur in the combined MEP model.
- **Rooms/heating re-export:** 155,212 entities, with 244 pipe-segment type assignments, 205 pipe-fitting type assignments, 20 space-heater/radiator type assignments, two boilers and two pumps. This supports a heating-services reference candidate, not a complete ventilation model.

The type assignments support separately labelled **candidate** renderings for architecture, sanitary/piping, electrical devices plus limited conduit, hydronic heating, and ventilation. They do not automatically assign every generic pipe/fitting to the correct system. Ambiguous pipe/fitting semantics must remain explicit.

## Hard limitation: no connected service systems

Across all four exports the source audit found:

- 0 `IfcSystem` / `IfcDistributionSystem` entities.
- 0 `IfcDistributionPort` entities.
- 0 `IfcRelConnectsPorts` relationships.
- 0 `IfcRelConnectsPortToElement` relationships.
- No system-to-building links.

The separate electrical file does not encode circuit wiring/cable routes. The combined MEP export has only 18 cable/conduit segment type assignments, and the ventilation exports only two duct-segment and two duct-fitting type assignments across the models. Heating elements exist, but that is not proof of a complete air-side HVAC system. The absence of IFC system/port relations does not mean the drawn geometry is unusable; it means connected service networks cannot be claimed or positively labelled from this source.


## Discipline-specific model-derived review views

The original IFCs were rendered through the focused workflow [52512263247](https://github.com/28royalpapi/Next3D/actions/runs/52512263247), artifact [18140943212](https://github.com/28royalpapi/Next3D/actions/runs/52512263247/artifacts/18140943212). The audit/image report SHA-256 is `3808a4475c55efc0bc03c71e45e8ca74134bfd6365be857399a00bcdcd834d18`. A 10-image contact sheet is available at the conversation file `phase3_buildingsmart_duplex_discipline_review_contact_sheet.png`.

### Visual disposition

- **Architecture Level 1 and Level 2:** both show readable overall wall/room layouts, labelled spaces and recognisable door/window/stair geometry. Conditional architecture-only model-derived review candidates. These are simplified IFC section projections, not authored dimensioned drawings.
- **Plumbing Level 1 and Level 2:** source-filtered pipe segments/fittings/sanitary terminals align within the architecture bounding box. The visible routes concentrate around the central wet/service core and do not show an unambiguous building-wide sanitary/water network. Conditional plumbing-detail candidates only; no connectivity is encoded.
- **Electrical device layouts Level 1 and Level 2:** outlets, lights, protective devices and appliance symbols are visible in their spatial context. The separate electrical export has devices but no cable-segment assignments. The combined MEP export provides 14 cable-segment type assignments on Level 1 and 4 on Level 2, but no IFC port/connectivity relationships. These are electrical-device placement candidates, **not circuit plans**.
- **Heating Level 1 and Level 2:** heating pipe/fitting/space-heater entities are present on both levels. Level 2 shows more continuous heating distribution geometry; Level 1 has more scattered fixture/pipe symbols. These are heating-layout candidates, not proof of a connected or hydraulically verified network.
- **Ventilation:** the renderer found no renderable duct geometry on Level 1. It found one duct-segment type assignment on Level 2 in each of the two source files. This is **insufficient to represent a two-floor HVAC ventilation package**.

### Render inventory and image hashes

| Discipline | Level | Source model | Assigned typed elements | Geometry entities rendered | PNG SHA-256 |
|---|---|---|---:|---:|---|
| Plumbing | 1 | Combined MEP | 419 | 419 | `c1b018aca93718dd003bc0d5cbad03e09944eb1339bb263710678e821d137cf4` |
| Plumbing | 2 | Combined MEP | 366 | 366 | `8d33bc7ae28d79f3f7fd58b75099e278ae714bb8aa452532daf314c49c18145f` |
| Electrical | 1 | Electrical re-export | 54 | 54 | `a3cd7ea85a35f90872aabfa2e7547e6d22e964feb24eccfc178dac53c8840798` |
| Electrical | 2 | Electrical re-export | 39 | 39 | `11b601ad41762797fea23139b722a939c2ac76e49616dcfd267fb44febb3fac6` |
| Electrical | 1 | Combined MEP | 72 | 72 | `5c130870abb3af3f9e81457e67c697f7acb8378681f492e7006f662c92e8af82` |
| Electrical | 2 | Combined MEP | 43 | 43 | `10121466930a6c72c61450f819352157aa0a8de481003f06802785b202552323` |
| Heating | 1 | Rooms/heating | 225 | 225 | `fb1ce6a7e6ed79d3b2d132663d23c4499869d8c9e8fc5338dcea5cd5b57ecacc` |
| Heating | 2 | Rooms/heating | 256 | 256 | `73d1a0d26ba05783ef152af64ebb07d698e1bf74a349ea8748967601c691f84e` |
| Ventilation | 2 | Combined MEP | 1 | 1 | `0f12ed7605ff4616ac19dbffa442544f5cba33e2bdcaf9d04f531b0b8922597c` |
| Ventilation | 2 | Rooms/heating | 1 | 1 | `ec80a785a7cf1c63e2f142d7d48b97d2e620d7b707f28dc27a1f9ab6b33a633df` |

Architecture projections were also rendered (Level 1: 856 segments; Level 2: 1,316 segments). The generated review report records 100% of service segment endpoints within the broad architecture model bounding rectangle for rendered views; this is only a coarse spatial sanity check, not room-by-room coordination or clash validation.

### Updated decision

This is materially better than the earlier combined-MEP-only views: it provides visible, discipline-filtered plumbing, electrical device and heating candidates on both floors. However, the source still has no IFC system/port connectivity; the separate electrical export has no cable runs; ventilation geometry is negligible; and the service views are model-derived projections. It therefore remains **ineligible as the complete eight-sheet same-building coordinated MEP reference group**. Human visual and host-plan review remain pending; positive training remains false.

## Admission decision

- Source bytes and file hashes: **PASS**.
- Same named storey levels/elevations: **PASS** (GlobalIds differ between architecture and MEP export; coordinate overlay must still be checked).
- Separate service type categories: **PARTIAL SOURCE EVIDENCE**.
- Complete eight-sheet source-authored architecture/electrical/HVAC/plumbing package: **NOT ESTABLISHED**.
- Connected electrical/plumbing/HVAC systems: **NOT ESTABLISHED**.
- User visual approval / human engineering review: **PENDING**.
- Four-host action-plan review: **PENDING**.
- Phase 3 train/validation/test admission: **NOT ADMITTED**.
- Positive training eligible: **false**.

This source may proceed to model-derived review-view extraction and human visual review. It must not be described as the missing complete coordinated MEP package unless further source evidence resolves the electrical routing, ventilation coverage and system connectivity gaps.
