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

## Raster images for the model\n\nThe source files above are full-sheet SVGs at 2400 × 1700. Before creating multimodal training records, render them without cropping using `../render_phase3_reference_images.py` after installing `../requirements-reference-rendering.txt`. The renderer records SHA-256 for each SVG and its PNG. Use the exact same PNG bytes for all required host replays of a reference bundle.\n\n## Reconstruction rule

The architecture, structure and MEP sheets use the same `nextai-two-storey-mansion-training-reference-v1` package and the same declared building geometry. AutoCAD, Revit, FreeCAD and BIMcraft must independently reproduce each applicable sheet/model using their own active native tools. For the mechanical component sheet, AutoCAD and FreeCAD must independently create the native drawing/solid.

This bundle is a first controlled reference family. It does not replace broader coverage for 1–10-bedroom apartments, different mansion layouts, other stair types, elevations, sections, roofs, or additional mechanical assemblies. These must be added as distinct, geometry-backed drawing families rather than duplicates/crops of this sheet.
