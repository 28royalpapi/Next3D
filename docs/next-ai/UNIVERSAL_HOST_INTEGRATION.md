# NextAI — Universal CAD/BIM host integration

**Decision status:** initial host cohort and connector architecture baseline.  
**Scope:** CAD and BIM only.  
**Implementation status:** the connector framework and host targets below are the agreed engineering direction; entries marked planned are not working integrations.

## Product boundary

NextAI is a separately installed, local-first engineering assistant. A customer installs NextAI once and connects it to CAD/BIM products already installed and licensed on that computer. The customer does not need to install NextCAD or Next BIM to use NextAI with another vendor's application.

NextCAD (FreeCAD-based) and Next BIM (BIMCraft-based) remain ecosystem products and existing internal integration targets. They are not prerequisites for third-party host support.

NextAI does not replace a host application's geometry kernel, BIM database, feature history, transaction system, file format, or engineering solvers. The selected host remains the source of truth for its native project.

## The architecture: one core, many native connectors

```text
NextAI desktop installer / in-host workspace
                    |
          Local NextAI orchestrator
     Qwen inference + engineering skills
    retrieval + planning + permission policy
                    |
         Versioned host-neutral protocol
       JSON action plans / typed tool calls
                    |
             Local IPC broker
     (named pipes on Windows; equivalent
      local-only transport on other OSs)
                    |
    +---------------+-------------------+
    |               |                   |
 AutoCAD adapter  Revit adapter      Fusion adapter ...
    |               |                   |
 AutoCAD .NET     Revit .NET       Fusion API
 native database  native BIM model native design model
    |               |                   |
    +---------- host-native validation --+
```

There is one model, one orchestration flow, one engineering knowledge/retrieval layer, one permission system, and one versioned action protocol. Each application gets a small native connector that implements the same contract using the API and extension mechanism that application supports.

The model never needs to know whether the connector is written in Python, C#, C++, Rust or TypeScript. It produces a structured action plan. The connector advertises its installed application's capabilities and translates approved, typed actions into native API calls.

### What the language differences mean

| Host implementation language | What it changes | What it does not change |
| --- | --- | --- |
| Python | How a connector calls the host SDK and handles callbacks/events | The shared JSON action schema, model, planner, permissions or installer design |
| C# / .NET | Requires a .NET add-in, matching SDK/runtime and version-specific build | It does not require a C# AI model or a separate AI service |
| C / C++ | Requires native compilation, SDK headers/libraries and often a separate binary per OS/version | It does not change the user-facing NextAI protocol |
| Rust | Requires a Rust adapter or bridge around the host's native command layer | It does not require the rest of NextAI to be rewritten in Rust |
| TypeScript / JavaScript | Requires the host's supported script/add-in runtime | It does not change the core action vocabulary |

We do not need proprietary application source code to integrate when the vendor exposes a supported developer API or extension point. We need the public SDK/API, developer terms, compatible build environment, and access to the application/version for real acceptance testing. Reading or copying the application's internal source is not the integration strategy.

If a product lacks a suitable native API, a file-exchange or UI-automation fallback may be investigated, but it must be labelled as a lower-capability mode. It must not be marketed as equivalent to a native connector.

## Initial external host cohort

These seven applications are selected to cover general drafting, civil infrastructure, mechanical/product design, architectural BIM and structural BIM. This is a product-coverage selection, not a claim that these are a definitive market-share ranking.

### CAD — four initial targets

| Application | Engineering area | Native extension route | Initial adapter language | Initial OS target |
| --- | --- | --- | --- | --- |
| AutoCAD | General 2D/3D drafting and design | Managed .NET add-in | C# | Windows |
| Civil 3D | Civil/infrastructure CAD: surfaces, alignments, profiles, corridors and networks | Civil 3D .NET API over AutoCAD .NET | C# | Windows |
| SOLIDWORKS | Mechanical parts, assemblies and drawings | COM API / native add-in | C# | Windows |
| Autodesk Fusion | Product design, parametric CAD and manufacturing | Native script/add-in API | Python first; C++/TypeScript available | Windows initially; macOS after connector acceptance |

### BIM — three initial targets

| Application | BIM area | Native extension route | Initial adapter language | Initial OS target |
| --- | --- | --- | --- | --- |
| Revit | Architecture, structures and MEP building BIM | .NET add-in with a registered dockable pane | C# | Windows |
| Archicad | Architectural BIM and documentation | C/C++ Add-On | C++ | Windows |
| Tekla Structures | Structural BIM, detailing and constructible models | Tekla Open API (.NET) | C# | Windows |

The initial full seven-host rollout is **Windows-first** because it gives us one coherent first-release target across this chosen cohort. Fusion and Archicad have macOS extension routes, so macOS can be added for those connectors after dedicated builds and tests. Linux is not in the initial host-support commitment. The local model runtime and shared protocol should remain portable, but portability of the core does not imply that every CAD/BIM host supports every operating system.

Official developer references:
- AutoCAD Managed .NET API: https://help.autodesk.com/cloudhelp/2026/ENU/OARX-DevGuide-Managed/files/GUID-390A47DB-77AF-433A-994C-2AFBBE9996AE.htm
- AutoCAD/ObjectARX platform and API boundaries: https://help.autodesk.com/cloudhelp/2025/ENU/AutoCAD-Customization/files/GUID-3FF72BD0-9863-4739-8A45-B14AF1B67B06.htm
- Civil 3D API families: https://help.autodesk.com/cloudhelp/2022/ENU/Civil3D-DevGuide/files/GUID-1FC5774A-14EB-48CC-8A0A-FA983E8B9703.htm
- SOLIDWORKS API languages and COM access: https://help.solidworks.com/2026/english/SolidWorks/sldworks/c_solidworks_api.htm?id=3.26
- Fusion API languages: https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/PythonSpecific_UM.htm
- Revit dockable pane API: https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/3c913e04-4444-319e-04bb-61a4784b5d4d.htm
- Archicad Add-On API: https://support.graphisoft.com/hc/en-us/articles/53107030934417-Getting-Started-with-the-API-DevKit
- Tekla Open API (.NET/C#): https://developer.tekla.com/documentation/how-tekla-open-api-works

## Host application internals are not the integration contract

The source-code language of the host product is not our system boundary. The supported developer API, its threading rules, object model, transaction model, and add-in lifecycle are our boundary.

For each host we must audit:

1. Supported public API and extension mechanism.
2. API language bindings and required SDK/toolchain.
3. Supported host versions and binary compatibility.
4. Operating-system and CPU architecture support.
5. UI extension points and whether a real dockable pane is possible.
6. Thread affinity and main-thread dispatch requirements.
7. Native transactions, undo/rollback and save/reopen behaviour.
8. Native object inspection, geometry/BIM validation and error reporting.
9. Vendor licensing, partner-program and redistribution restrictions.
10. Build, installation, update, removal and crash-isolation behaviour.

We do not need the application's source tree unless a licence-permitted source-level investigation is explicitly useful. We do need version-specific API documentation and real host installations for acceptance tests.

## Shared action and connector contract

- Keep `schemas/next-ai-action-plan.v1.schema.json` unchanged for compatibility with the existing NextCAD/Next BIM implementation.
- Use `schemas/next-ai-action-plan.v2.schema.json` for host-neutral plans. It identifies a host by `host_id` and carries the detected application, adapter and OS versions.
- Each installed connector publishes a host manifest conforming to `schemas/next-ai-host-manifest.v1.schema.json`.
- Every connector reports the actual host version, adapter/API version, OS, native document identity, units and available typed capabilities.
- A tool call is namespaced and validated against the installed connector's registered JSON Schema. The model cannot invent a native operation or expand its own permission set.
- The local broker performs discovery, authentication/authorization, request correlation, timeouts and structured error/result transport. No public network listener is required.
- Local inference remains on-device. No cloud provider or paid API fallback is permitted by default.

## Safety and acceptance rules

A connector is not "supported" merely because its source compiles or its panel appears. Each host/version/OS combination must pass:

1. Application discovery and connector installation/uninstallation.
2. Real in-app panel launch and communication with the local NextAI runtime.
3. Read-only document and selection inspection.
4. Typed native create, modify and delete operations for its declared first capability set.
5. User approval before consequential model mutations.
6. Host-native transaction/undo or a tested rollback strategy.
7. Post-operation geometry/BIM/property validation with actual measurements and object IDs.
8. Save, close, reopen and verify the same native project.
9. Crash/restart and local-runtime-unavailable behaviour without corrupting the project.
10. Security checks proving there is no unrestricted shell, macro, Python or arbitrary code execution tool exposed to the model.

The host manifest must list only capabilities that are actually implemented. A capability is not "validated" until this acceptance evidence exists for the specified host version and OS. Planned targets remain labelled planned.

## Implementation sequence

1. **Universal contract (this change):** host manifest, host-neutral action-plan schema and seven-host registry.
2. **Common local broker:** connector discovery, version handshake, capability exchange, typed request/result/error protocol and host thread dispatch.
3. **First external CAD pilot:** AutoCAD Windows C# add-in and native panel, with inspect/create/edit/validate/save/reopen acceptance.
4. Civil 3D adapter, reusing only the AutoCAD transport and safe infrastructure—not assuming Civil 3D objects are plain AutoCAD entities.
5. SOLIDWORKS connector.
6. Autodesk Fusion connector.
7. Revit connector with native dockable pane and BIM transaction tests.
8. Archicad C++ add-on, including version- and OS-specific builds.
9. Tekla Structures connector and structural detailing/quantity acceptance.
10. Extend capability coverage discipline by discipline; release only tested host/version/OS combinations.

This order starts with the most reusable general CAD API, then its civil-specialist sibling, then mechanical/product CAD, before building out architectural and structural BIM connectors. The shared protocol does not make all native capability sets identical; each host must advertise its real supported operations.
