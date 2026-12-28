"""Create one combined four-sided TechDraw elevation sheet from a native building.

The source is the live FreeCAD document, not a stored drawing or image. Every
view projects the complete approved building: all tagged storeys, their native
walls/openings/slabs/stairs and the roof attached to the top level.
"""
from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Iterable


class ElevationError(ValueError):
    """The live native building cannot produce a valid combined elevation sheet."""


def _template_path(App) -> Path:
    """Find the official TechDraw template across installed and portable layouts."""
    roots: list[Path] = []
    configured = os.environ.get("NEXTAI_TECHDRAW_TEMPLATE_DIR", "").strip()
    if configured:
        roots.append(Path(configured).expanduser())
    for getter in ("getResourceDir", "getHomePath", "getUserAppDataDir"):
        try:
            value = getattr(App, getter)()
            if value:
                roots.append(Path(value).expanduser())
        except Exception:
            # Not every supported FreeCAD build exposes all three getters.
            continue

    template_names = ("A3_LandscapeTD.svg", "A4_LandscapeTD.svg")
    candidates: list[Path] = []
    seen_roots: set[str] = set()
    for root in roots:
        try:
            resolved = root.resolve()
        except OSError:
            continue
        key = str(resolved).casefold()
        if key in seen_roots or not resolved.is_dir():
            continue
        seen_roots.add(key)
        # Resource APIs vary between an installation root, its data directory,
        # and the Mod directory itself. Check the official layouts explicitly.
        candidates.extend(
            base / "Mod" / "TechDraw" / "Templates" / name
            for base in (resolved, resolved / "data", resolved / "share")
            for name in template_names
        )
        candidates.extend(
            resolved / "TechDraw" / "Templates" / name for name in template_names
        )
        if resolved.name.casefold() == "templates":
            candidates.extend(resolved / name for name in template_names)
    # Prefer FreeCAD's installed standard templates. Use the bundled,
    # project-owned A3 sheet only when the portable/host installation omits them.
    candidates.append(
        Path(__file__).resolve().parent / "templates" / "NextAI_A3_Landscape.svg"
    )
    for candidate in candidates:
        if candidate.is_file() and not candidate.is_symlink():
            return candidate

    raise ElevationError(
        "The official FreeCAD TechDraw A3/A4 landscape template was not found in "
        "NEXTAI_TECHDRAW_TEMPLATE_DIR, getResourceDir(), getHomePath() or "
        "getUserAppDataDir(); no elevation sheet was created."
    )


def _collect_building_sources(doc, level_ids: Iterable[str]) -> tuple[list, dict]:
    requested = {str(value).strip() for value in level_ids}
    requested.discard("")
    if not requested:
        raise ElevationError("At least one explicit building level ID is required.")

    by_level: dict[str, list] = {level_id: [] for level_id in requested}
    for obj in doc.Objects:
        properties = getattr(obj, "PropertiesList", [])
        if "NextAILevelId" not in properties:
            continue
        level_id = str(getattr(obj, "NextAILevelId", "")).strip()
        if level_id not in requested:
            continue

        type_id = str(getattr(obj, "TypeId", ""))
        # Rooms/spaces and group containers describe the design but are not
        # facade solids. Their walls/openings are separate native source objects.
        if (
            "Space" in type_id
            or "BuildingPart" in type_id
            or "DocumentObjectGroup" in type_id
            or str(getattr(obj, "Name", "")).startswith("NextAISpace")
        ):
            continue

        shape = getattr(obj, "Shape", None)
        if shape is None:
            continue
        try:
            if shape.isNull() or not shape.isValid() or float(shape.Volume) <= 0.0:
                continue
        except Exception:
            continue
        by_level[level_id].append(obj)

    missing = sorted(level_id for level_id, objects in by_level.items() if not objects)
    if missing:
        raise ElevationError(
            "The active native document has no validated facade solids for level(s): "
            + ", ".join(missing)
            + ". Build the approved architecture before generating elevations."
        )

    # Preserve model order while removing duplicate links.
    all_objects = []
    seen = set()
    for level_id in sorted(by_level):
        for obj in by_level[level_id]:
            if obj.Name not in seen:
                seen.add(obj.Name)
                all_objects.append(obj)
    return all_objects, by_level


def _combined_bounds(objects) -> dict[str, float]:
    boxes = []
    for obj in objects:
        shape = getattr(obj, "Shape", None)
        if shape is None or shape.isNull() or not shape.isValid():
            continue
        box = shape.BoundBox
        if not all(math.isfinite(float(value)) for value in (
            box.XMin, box.YMin, box.ZMin, box.XMax, box.YMax, box.ZMax
        )):
            raise ElevationError("A building source contains a non-finite native bounding box.")
        boxes.append(box)
    if not boxes:
        raise ElevationError("The selected building levels contain no valid native solids.")
    return {
        "x_min": min(float(box.XMin) for box in boxes),
        "y_min": min(float(box.YMin) for box in boxes),
        "z_min": min(float(box.ZMin) for box in boxes),
        "x_max": max(float(box.XMax) for box in boxes),
        "y_max": max(float(box.YMax) for box in boxes),
        "z_max": max(float(box.ZMax) for box in boxes),
    }


def build_building_elevation_sheets(
    *,
    level_ids: Iterable[str],
    user_approved: bool,
    doc=None,
) -> dict:
    """Create a single A3 landscape sheet with front/rear/left/right whole-building views."""
    if user_approved is not True:
        raise PermissionError("Combined building elevations must be approved before native TechDraw objects are created.")

    try:
        import FreeCAD as App
        import TechDraw  # noqa: F401 - importing registers the native TechDraw object types
    except ImportError as exc:
        raise ElevationError(
            "The active FreeCAD installation does not provide the TechDraw workbench."
        ) from exc

    document = doc or App.ActiveDocument
    if document is None:
        raise ElevationError("Open the approved building model before generating elevations.")

    sources, by_level = _collect_building_sources(document, level_ids)
    bounds = _combined_bounds(sources)
    building_width = bounds["x_max"] - bounds["x_min"]
    building_depth = bounds["y_max"] - bounds["y_min"]
    building_height = bounds["z_max"] - bounds["z_min"]
    if min(building_width, building_depth, building_height) <= 1.0:
        raise ElevationError("The complete building bounds are not large enough for four orthographic elevations.")

    template_path = _template_path(App)
    page = document.addObject("TechDraw::DrawPage", "NextAICombinedElevations")
    page.Label = "NextAI — Combined Building Elevations (Four Sides)"
    template = document.addObject("TechDraw::DrawSVGTemplate", "NextAIElevationTemplate")
    template.Label = "NextAI A3 Landscape Elevation Sheet"
    template.Template = str(template_path)
    page.Template = template

    # TechDraw obtains the page dimensions from its SVG template after it has
    # been shown once. Keep the standard native template rather than creating
    # a rasterized preview or an external image.
    page.Visibility = False
    page.Visibility = True
    document.recompute()
    page_width = float(page.PageWidth)
    page_height = float(page.PageHeight)
    if not all(math.isfinite(value) and value > 100 for value in (page_width, page_height)):
        raise ElevationError("TechDraw returned invalid sheet dimensions for the selected template.")

    view_width_limit = page_width * 0.34
    view_height_limit = page_height * 0.34
    scale = min(
        view_width_limit / max(building_width, building_depth),
        view_height_limit / building_height,
    )
    if not math.isfinite(scale) or scale <= 0:
        raise ElevationError("Could not calculate a valid common elevation scale.")

    # Two rows, with one whole-building orthographic projection in every
    # quadrant. Both floor plates and the upper roof remain in each Source.
    definitions = (
        ("Front", App.Vector(0, -1, 0), App.Vector(1, 0, 0), page_width * 0.25, page_height * 0.72),
        ("Rear", App.Vector(0, 1, 0), App.Vector(1, 0, 0), page_width * 0.75, page_height * 0.72),
        ("Left", App.Vector(-1, 0, 0), App.Vector(0, 1, 0), page_width * 0.25, page_height * 0.27),
        ("Right", App.Vector(1, 0, 0), App.Vector(0, 1, 0), page_width * 0.75, page_height * 0.27),
    )
    view_objects = []
    for side, direction, x_direction, x_pos, y_pos in definitions:
        view = document.addObject("TechDraw::DrawViewPart", "NextAI" + side + "Elevation")
        view.Label = "Complete Building — " + side + " Elevation"
        page.addView(view)
        view.Source = list(sources)
        view.Direction = direction
        view.XDirection = x_direction
        view.ScaleType = "Custom"
        view.Scale = scale
        view.X = x_pos
        view.Y = y_pos
        view_objects.append(view)

    if "NextAILevelCount" not in page.PropertiesList:
        page.addProperty("App::PropertyInteger", "NextAILevelCount", "NextAI", "Number of complete building levels represented")
    if "NextAILevelIds" not in page.PropertiesList:
        page.addProperty("App::PropertyStringList", "NextAILevelIds", "NextAI", "Stable level IDs represented in every elevation")
    if "NextAIElevationStatus" not in page.PropertiesList:
        page.addProperty("App::PropertyString", "NextAIElevationStatus", "NextAI", "Native combined elevation view generation status")
    page.NextAILevelCount = len(by_level)
    page.NextAILevelIds = sorted(by_level)
    page.NextAIElevationStatus = "native_techdraw_views_created"

    document.recompute()
    # Verify every view references the same full-building source set. A separate
    # per-floor elevation would fail this check.
    source_names = {obj.Name for obj in sources}
    for view in view_objects:
        actual_sources = {
            obj.Name for obj in list(getattr(view, "Source", []) or [])
        }
        if actual_sources != source_names:
            raise ElevationError(
                "The " + view.Label + " does not reference the full building source set."
            )
        if float(getattr(view, "Scale", 0.0)) <= 0:
            raise ElevationError("TechDraw produced a non-positive scale for " + view.Label + ".")
        direction = getattr(view, "Direction", None)
        if direction is None or float(direction.Length) <= 0:
            raise ElevationError("TechDraw produced an invalid projection direction for " + view.Label + ".")

    document.recompute()
    return {
        "status": "succeeded",
        "host": "freecad",
        "drawing_type": "native_combined_building_elevations",
        "page": page.Name,
        "page_label": page.Label,
        "template": str(template_path),
        "template_object": template.Name,
        "sheet_size_mm": {"width": page_width, "height": page_height},
        "scale": scale,
        "level_ids": sorted(by_level),
        "level_count": len(by_level),
        "source_objects": [obj.Name for obj in sources],
        "source_object_count": len(sources),
        "elevation_views": [
            {
                "name": view.Name,
                "label": view.Label,
                "direction": [float(view.Direction.x), float(view.Direction.y), float(view.Direction.z)],
                "source_count": len(list(view.Source)),
            }
            for view in view_objects
        ],
        "bounds_mm": bounds,
        "geometry_validation": "PASS",
        "save_reopen": "not_performed",
    }
