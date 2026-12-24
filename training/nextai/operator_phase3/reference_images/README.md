# NextAI Phase 3 — Large reference drawing set

**Bundle:** `nextai-two-storey-mansion-training-reference-v1`  
**Status:** Original vector reference sheets for user inspection.  
**Important:** These are deliberately created as full drawing sheets, not symbol crops. They contain source dimensions and matching source geometry. They are controlled operator-reconstruction references, **not construction or engineering approval drawings**.

## Main two-storey building reference

![A-101 Ground floor architecture](A-101_ground_floor_architecture.svg)

![A-102 First floor architecture](A-102_first_floor_architecture.svg)

![S-101 Structural column setting-out](S-101_column_setting_out.svg)

## Same-building electrical, HVAC and plumbing references

![E-101 Ground floor electrical](e_101.svg)

![E-102 First floor electrical](e_102.svg)

![M-101 Ground floor HVAC](m_101.svg)

![M-102 First floor HVAC](m_102.svg)

![P-101 Ground floor plumbing](p_101.svg)

![P-102 First floor plumbing](p_102.svg)

## Mechanical component reference — AutoCAD and FreeCAD

![MC-101 Dimensioned support bracket](MC-101_dimensioned_support_bracket.svg)

## Raster images for the model

The source files above are full-sheet SVGs at 2400 × 1700. Before creating multimodal training records, render them without cropping using `../render_phase3_reference_images.py` after installing `../requirements-reference-rendering.txt`. The renderer records SHA-256 for each SVG and its PNG. Use the exact same PNG bytes for all required host replays of a reference bundle.

## Additional official Revit-origin reference source

Autodesk's [Snowdon Towers Revit sample project](https://help.autodesk.com/cloudhelp/2025/ENU/Revit-GetStarted/files/GUID-61EF2F22-3A1F-4317-B925-1E85F138BE88.htm) is listed by Autodesk as a coordinated project with architectural, electrical, facade, HVAC, plumbing, site and structural Revit models. It is an important supplementary large-project source for the same-image Revit/BIMcraft/AutoCAD/FreeCAD reconstruction workflow.

The Autodesk RVT models are **not copied into this repository**. Revit can export selected views/sheets to full-size images; those exact exported images can then be replayed in all four hosts. Confirm Autodesk's applicable sample-content reuse/training terms before using exported material in model training. A Revit-origin input does not allow the BIMcraft or other host to pass by importing the completed Revit model: every host must recreate its own native output.

BIMcraft's [official interface and tool documentation](https://github.com/IPedrax/BIMCraft/wiki/Introduction) describes its Revit-style ribbon profile. Its [Plumbing and HVAC tools](https://github.com/IPedrax/BIMCraft/wiki/Plumbing-and-HVAC) document native pipe and duct commands, fixtures, connector-based pipe networks and MCP command examples. This is why the same full-sheet reference can be used for Revit and BIMcraft while preserving separate native tool IDs, schemas and execution receipts.

## Reconstruction rule

The architecture, structure and MEP sheets use the same `nextai-two-storey-mansion-training-reference-v1` package and the same declared building geometry. AutoCAD, Revit, FreeCAD and BIMcraft must independently reproduce each applicable sheet/model using their own active native tools. For the mechanical component sheet, AutoCAD and FreeCAD must independently create the native drawing/solid.

This bundle is a first controlled reference family. It does not replace broader coverage for 1–10-bedroom apartments, different mansion layouts, other stair types, elevations, sections, roofs, or additional mechanical assemblies. These must be added as distinct, geometry-backed drawing families rather than duplicates/crops of this sheet.
