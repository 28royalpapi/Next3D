#!/usr/bin/env python3
"""Render the committed full-sheet Phase 3 SVG references as model-ready PNGs.

The SVG files remain the source of truth. Rendering is lossless in geometry
terms: no crop, annotation removal, rescale of the drawing model or dimension
rewrite is performed. The output manifest records SHA-256 for both sides.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
IMAGE_DIR = HERE / "reference_images"
MANIFEST = IMAGE_DIR / "reference_image_bundle_manifest.v1.json"
EXPECTED_SIZE = (2400, 1700)


class ReferenceRenderError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def render(manifest_path: Path, output_dir: Path) -> dict[str, Any]:
    try:
        import cairosvg
        from PIL import Image
    except ImportError as exc:
        raise ReferenceRenderError(
            "Install training/nextai/operator_phase3/requirements-reference-rendering.txt "
            "before rendering reference images."
        ) from exc

    bundle = json.loads(manifest_path.read_text(encoding="utf-8"))
    sheets = bundle.get("sheets")
    if not isinstance(sheets, list) or len(sheets) != 10:
        raise ReferenceRenderError("Expected exactly 10 full-sheet SVG references in the bundle manifest.")

    output_dir.mkdir(parents=True, exist_ok=True)
    rendered: list[dict[str, Any]] = []
    for item in sheets:
        source = IMAGE_DIR / Path(item["repository_path"]).name
        if not source.is_file() or source.suffix.lower() != ".svg":
            raise ReferenceRenderError(f"Missing SVG reference sheet: {source}")
        target = output_dir / (source.stem + ".png")
        cairosvg.svg2png(
            url=str(source),
            write_to=str(target),
            output_width=EXPECTED_SIZE[0],
            output_height=EXPECTED_SIZE[1],
        )
        with Image.open(target) as image:
            image.verify()
        with Image.open(target) as image:
            if image.format != "PNG" or image.size != EXPECTED_SIZE:
                raise ReferenceRenderError(
                    f"Rendered image has invalid format/size: {target} ({image.format}, {image.size})"
                )
            mode = image.mode
        rendered.append({
            "sheet_id": item["sheet"],
            "discipline": item["discipline"],
            "reference_bundle_id": item["reference_bundle_id"],
            "required_hosts": item["required_hosts"],
            "source_svg_path": str(source.relative_to(HERE)),
            "source_svg_sha256": sha256(source),
            "rendered_png_path": str(target),
            "rendered_png_sha256": sha256(target),
            "width": EXPECTED_SIZE[0],
            "height": EXPECTED_SIZE[1],
            "mode": mode,
            "crop_applied": False,
        })

    output_manifest = {
        "schema_version": "nextai.phase3.rendered-reference-images.v1",
        "source_manifest_sha256": sha256(manifest_path),
        "building_bundle_id": bundle["building_bundle_id"],
        "mechanical_bundle_id": bundle["mechanical_bundle_id"],
        "renderer": "CairoSVG",
        "canvas_pixels": list(EXPECTED_SIZE),
        "rendered_images": rendered,
        "same_reference_replay": {
            "architecture_structure_mep_hosts": ["autocad", "revit", "freecad", "bimcraft"],
            "mechanical_component_hosts": ["autocad", "freecad"],
            "same_source_image_hash_required_across_hosts": True,
            "cross_host_output_conversion_as_reconstruction_forbidden": True,
        },
    }
    target_manifest = output_dir / "rendered_reference_image_manifest.v1.json"
    target_manifest.write_text(json.dumps(output_manifest, indent=2) + "\n", encoding="utf-8")
    return output_manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--output-dir", type=Path, default=HERE / "rendered_png")
    args = parser.parse_args()
    result = render(args.manifest.resolve(), args.output_dir.resolve())
    print(json.dumps({
        "status": "PASS",
        "rendered_sheets": len(result["rendered_images"]),
        "output_directory": str(args.output_dir.resolve()),
        "image_size": list(EXPECTED_SIZE),
        "all_full_sheet_no_crop": all(not item["crop_applied"] for item in result["rendered_images"]),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
