#!/usr/bin/env python3
"""Build source-backed HVAC, electrical and plumbing drawing references from CC0 DXFs.

The resulting images and source DXFs are interpretation-only learning material.
They are never native execution traces, engineering approval or construction advice.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

HOSTS = ("autocad", "revit", "freecad", "bimcraft")
SPLITS = ("train", "validation", "test")
DISCIPLINES = ("hvac", "electrical", "plumbing")
LICENSE = "CC0-1.0"
CATALOG_PATH = Path(__file__).with_name("mep_drawing_sources.v1.json")


class MEPReferenceError(ValueError):
    pass


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def _render_layout_image(
    document: Any,
    layout: Any,
    output_path: Path,
    *,
    all_layers_visible: bool,
) -> None:
    """Render one DXF layout at readable resolution without changing the source DXF."""
    try:
        import matplotlib.pyplot as plt
        from ezdxf.addons.drawing import Frontend, RenderContext
        from ezdxf.addons.drawing.config import (
            BackgroundPolicy,
            ColorPolicy,
            Configuration,
        )
        from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    except ImportError as exc:
        raise MEPReferenceError("Matplotlib and the ezdxf drawing add-on are required.") from exc

    context = RenderContext(document)
    context.set_current_layout(layout)
    if all_layers_visible:
        def show_all_layers(layer_properties: list[Any]) -> None:
            for properties in layer_properties:
                properties.is_visible = True
        context.set_layer_properties_override(show_all_layers)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure = plt.figure(figsize=(14, 10), dpi=150, facecolor="white")
    axes = figure.add_axes([0.015, 0.015, 0.97, 0.97])
    axes.set_facecolor("white")
    backend = MatplotlibBackend(axes)
    config = Configuration(
        background_policy=BackgroundPolicy.WHITE,
        color_policy=ColorPolicy.BLACK,
    )
    try:
        Frontend(context, backend, config=config).draw_layout(layout, finalize=True)
        axes.set_aspect("equal", adjustable="datalim")
        axes.axis("off")
        figure.savefig(
            output_path,
            dpi=150,
            bbox_inches="tight",
            pad_inches=0.12,
            facecolor="white",
        )
    finally:
        plt.close(figure)


def _inspect_rendered_image(image_path: Path, source_id: str) -> dict[str, Any]:
    from PIL import Image, ImageChops, ImageStat

    # Verify file integrity before decoding pixels.
    with Image.open(image_path) as check_image:
        width, height = check_image.size
        if width < 500 or height < 350:
            raise MEPReferenceError(f"{source_id}: rendered sheet is too small: {check_image.size}.")
        check_image.verify()

    with Image.open(image_path) as image:
        image.load()
        rgb = image.convert("RGB")
        white = Image.new("RGB", rgb.size, (255, 255, 255))
        difference = ImageChops.difference(rgb, white)
        if difference.getbbox() is None:
            raise MEPReferenceError(f"{source_id}: rendered sheet is blank; no visible drawing pixels.")
        mean_difference = sum(ImageStat.Stat(difference).mean) / 3.0
        if mean_difference < 0.5:
            raise MEPReferenceError(
                f"{source_id}: rendered sheet has insufficient visible contrast "
                f"(mean RGB difference {mean_difference:.3f})."
            )
        visible_mask = difference.convert("L").point(lambda pixel: 255 if pixel > 3 else 0)
        visible_pixel_fraction = ImageStat.Stat(visible_mask).mean[0] / 255.0
    return {
        "image_width": width,
        "image_height": height,
        "visible_pixel_fraction": visible_pixel_fraction,
        "mean_rgb_difference": mean_difference,
    }


def _render_source_drawing(
    document: Any,
    source_id: str,
    image_path: Path,
) -> dict[str, Any]:
    """Render modelspace first, then paper layouts; retry with layer visibility override.

    Some published DXFs have source layers switched off/frozen. The fallback
    changes only the in-memory RenderContext, not the downloaded DXF.
    """
    layouts = list(document.layouts)
    layouts.sort(key=lambda layout: (layout.name.casefold() != "model", layout.name.casefold()))
    diagnostics: list[dict[str, Any]] = []
    for layout_index, layout in enumerate(layouts):
        entities = list(layout)
        if not entities:
            continue
        entity_types = Counter(entity.dxftype() for entity in entities)
        layout_diagnostic: dict[str, Any] = {
            "name": layout.name,
            "entity_count": len(entities),
            "entity_types": dict(entity_types.most_common(10)),
        }
        diagnostics.append(layout_diagnostic)
        for all_layers_visible in (False, True):
            mode = "all_layers_visible_render_override" if all_layers_visible else "source_layer_visibility"
            candidate = image_path.with_name(
                f".{image_path.stem}.{layout_index}.{mode}.candidate.png"
            )
            candidate.unlink(missing_ok=True)
            try:
                _render_layout_image(
                    document,
                    layout,
                    candidate,
                    all_layers_visible=all_layers_visible,
                )
                image_metrics = _inspect_rendered_image(candidate, source_id)
            except Exception as exc:
                candidate.unlink(missing_ok=True)
                layout_diagnostic[f"{mode}_error"] = f"{type(exc).__name__}: {exc}"
                continue
            candidate.replace(image_path)
            return {
                "render_layout_name": layout.name,
                "render_layer_visibility_mode": mode,
                "render_layout_entity_count": len(entities),
                "render_layout_entity_types": dict(entity_types),
                **image_metrics,
            }

    off_layers = [layer.dxf.name for layer in document.layers if layer.is_off()]
    frozen_layers = [layer.dxf.name for layer in document.layers if layer.is_frozen()]
    raise MEPReferenceError(
        f"{source_id}: no DXF layout produced visible pixels; "
        f"layouts={json.dumps(diagnostics, sort_keys=True)}; "
        f"off_layers={off_layers[:30]}; frozen_layers={frozen_layers[:30]}"
    )


def read_catalog(path: Path = CATALOG_PATH) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if value.get("schema_version") != "nextai.mep-drawing-source-catalog.v1":
        raise MEPReferenceError("Unsupported MEP source catalogue.")
    if value.get("license") != LICENSE:
        raise MEPReferenceError("MEP reference catalogue must be CC0-1.0.")
    records = value.get("sources")
    if not isinstance(records, list) or len(records) != 9:
        raise MEPReferenceError("The MEP starter set must contain nine verified drawings.")
    ids = set()
    coverage = Counter()
    split_coverage = {split: set() for split in SPLITS}
    for item in records:
        record_id = str(item.get("id") or "")
        if not record_id or record_id in ids:
            raise MEPReferenceError("MEP source IDs must be present and unique.")
        ids.add(record_id)
        discipline = item.get("discipline")
        split = item.get("split")
        if discipline not in DISCIPLINES or split not in SPLITS:
            raise MEPReferenceError(f"{record_id}: invalid discipline or split.")
        if not str(item.get("source_page_url", "")).startswith("https://"):
            raise MEPReferenceError(f"{record_id}: source page URL is missing.")
        if not str(item.get("download_url", "")).startswith("https://"):
            raise MEPReferenceError(f"{record_id}: direct DXF download URL is missing.")
        if not str(item.get("description") or "").strip():
            raise MEPReferenceError(f"{record_id}: drawing description is missing.")
        coverage[discipline] += 1
        split_coverage[split].add(discipline)
    if coverage != Counter({item: 3 for item in DISCIPLINES}):
        raise MEPReferenceError(f"Expected three source drawings per MEP discipline: {dict(coverage)}.")
    if any(values != set(DISCIPLINES) for values in split_coverage.values()):
        raise MEPReferenceError("Train, validation and test must each contain HVAC, electrical and plumbing.")
    return value


def _download_and_render(source: dict[str, Any], drawing_path: Path, image_path: Path) -> dict[str, Any]:
    try:
        import requests
        import ezdxf
    except ImportError as exc:
        raise MEPReferenceError(
            "Install requests, ezdxf and matplotlib to download and render MEP DXF references."
        ) from exc

    response = requests.get(
        source["download_url"],
        headers={"User-Agent": "NextAI-Open-Source-Training-Corpus/1.0"},
        timeout=(20, 120),
    )
    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        content_type = response.headers.get("content-type", "unknown")
        raise MEPReferenceError(
            f"{source['id']}: DXF download failed with HTTP {response.status_code}; "
            f"content-type={content_type}; url={source['download_url']}"
        ) from exc
    content_type = response.headers.get("content-type", "")
    if "text/html" in content_type.casefold():
        raise MEPReferenceError(
            f"{source['id']}: download endpoint returned HTML instead of a DXF; "
            f"url={source['download_url']}"
        )
    payload = response.content
    if len(payload) < 256:
        raise MEPReferenceError(f"{source['id']}: downloaded file is unexpectedly small ({len(payload)} bytes).")
    drawing_path.parent.mkdir(parents=True, exist_ok=True)
    drawing_path.write_bytes(payload)

    try:
        document = ezdxf.readfile(str(drawing_path))
        auditor = document.audit()
        modelspace = document.modelspace()
        entity_count = len(modelspace)
    except Exception as exc:
        raise MEPReferenceError(f"{source['id']}: downloaded file is not a readable DXF: {exc}") from exc
    if auditor.errors:
        raise MEPReferenceError(
            f"{source['id']}: DXF audit found {len(auditor.errors)} structural errors."
        )
    if entity_count < 5:
        raise MEPReferenceError(f"{source['id']}: model space has only {entity_count} entities.")

    image_path.parent.mkdir(parents=True, exist_ok=True)
    render_metadata = _render_source_drawing(document, source["id"], image_path)

    return {
        "drawing_sha256": sha256_file(drawing_path),
        "image_sha256": sha256_file(image_path),
        "drawing_bytes": drawing_path.stat().st_size,
        "image_bytes": image_path.stat().st_size,
        "modelspace_entity_count": entity_count,
        "dxf_audit_error_count": len(auditor.errors),
        **render_metadata,
        "off_layer_names": [layer.dxf.name for layer in document.layers if layer.is_off()],
        "frozen_layer_names": [layer.dxf.name for layer in document.layers if layer.is_frozen()],
        "insunits_header": document.header.get("$INSUNITS"),
    }


def build_mep_pack(output_dir: Path, catalog_path: Path = CATALOG_PATH) -> dict[str, Any]:
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "manifest.json"
    if manifest_path.is_file():
        validate_mep_pack(output_dir, catalog_path)
        return {**json.loads(manifest_path.read_text(encoding="utf-8")), "already_prepared": True}

    catalog = read_catalog(catalog_path)
    records = []
    for source in catalog["sources"]:
        stem = source["id"]
        print(
            f"MEP_SOURCE_START id={stem} discipline={source['discipline']} split={source['split']}",
            file=sys.stderr,
            flush=True,
        )
        drawing_rel = Path("drawings") / f"{stem}.dxf"
        image_rel = Path("images") / f"{stem}.png"
        try:
            metadata = _download_and_render(
                source, output_dir / drawing_rel, output_dir / image_rel
            )
        except Exception as exc:
            raise MEPReferenceError(
                f"{stem}: source download/render/validation failed: {type(exc).__name__}: {exc}"
            ) from exc
        print(
            f"MEP_SOURCE_PASS id={stem} drawing_bytes={metadata['drawing_bytes']} "
            f"image_bytes={metadata['image_bytes']} entities={metadata['modelspace_entity_count']}",
            file=sys.stderr,
            flush=True,
        )
        records.append({
            **source,
            "record_id": f"innerscene-mep-{stem}",
            "license": LICENSE,
            "attribution": "Innerscene original model; CC0 public-domain dedication.",
            "declared_drawing_units": "millimetres, as stated on the source drawing page",
            "drawing_path": drawing_rel.as_posix(),
            "image_path": image_rel.as_posix(),
            **metadata,
            "native_execution_evidence": False,
            "counts_toward_native_trace_quota": False,
            "counts_toward_7600_operation_reference_quota": False,
        })

    split_counts = dict(Counter(item["split"] for item in records))
    discipline_split = {
        split: dict(Counter(item["discipline"] for item in records if item["split"] == split))
        for split in SPLITS
    }
    manifest = {
        "schema_version": "nextai.mep-drawing-reference-pack.v1",
        "status": "PASS",
        "publisher": catalog["publisher"],
        "catalog_path": catalog_path.name,
        "catalog_sha256": sha256_file(catalog_path),
        "license": LICENSE,
        "record_count": len(records),
        "split_counts": split_counts,
        "discipline_split_coverage": discipline_split,
        "unique_drawing_hashes": len({item["drawing_sha256"] for item in records}),
        "unique_image_hashes": len({item["image_sha256"] for item in records}),
        "disciplines": list(DISCIPLINES),
        "native_execution_evidence": False,
        "counts_toward_native_trace_quota": False,
        "scope_note": (
            "Nine original CC0 DXF references: three each for HVAC, electrical and plumbing. "
            "These are drawing-interpretation examples, not evidence of live host execution. "
            "Source notes state that examples are generic and not for construction; do not infer "
            "design adequacy, code compliance, loads, cable ratings or equipment sizing."
        ),
        "records": records,
    }
    canonical = json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    manifest["manifest_sha256"] = sha256_bytes(canonical)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    validate_mep_pack(output_dir, catalog_path)
    return manifest


def validate_mep_pack(pack_dir: Path, catalog_path: Path = CATALOG_PATH) -> dict[str, Any]:
    pack_dir = pack_dir.resolve()
    manifest_path = pack_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("MEP drawing pack manifest is missing.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != "nextai.mep-drawing-reference-pack.v1" or manifest.get("status") != "PASS":
        raise MEPReferenceError("MEP drawing pack is not PASS.")
    if manifest.get("license") != LICENSE or manifest.get("native_execution_evidence") is not False:
        raise MEPReferenceError("MEP source licence/evidence class is invalid.")
    unhashed = dict(manifest)
    declared_hash = str(unhashed.pop("manifest_sha256", ""))
    expected_hash = sha256_bytes(json.dumps(unhashed, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())
    if declared_hash != expected_hash:
        raise MEPReferenceError("MEP pack manifest SHA-256 mismatch.")
    catalog = read_catalog(catalog_path)
    if manifest.get("catalog_sha256") != sha256_file(catalog_path):
        raise MEPReferenceError("MEP source catalogue changed after pack creation.")
    records = manifest.get("records") or []
    if len(records) != 9 or manifest.get("record_count") != 9:
        raise MEPReferenceError(f"Expected nine MEP sheets; found {len(records)}.")
    if manifest.get("split_counts") != {"train": 3, "validation": 3, "test": 3}:
        raise MEPReferenceError("MEP train/validation/test split counts are incorrect.")
    if manifest.get("discipline_split_coverage") != {
        split: {discipline: 1 for discipline in DISCIPLINES} for split in SPLITS
    }:
        raise MEPReferenceError("Every data split must include one drawing per MEP discipline.")

    expected_ids = {item["id"] for item in catalog["sources"]}
    if {item.get("id") for item in records} != expected_ids:
        raise MEPReferenceError("MEP records do not match the nine approved catalogue sources.")
    drawing_hashes, image_hashes = set(), set()
    for item in records:
        if item.get("license") != LICENSE or item.get("native_execution_evidence") is not False:
            raise MEPReferenceError("MEP record licence or execution provenance is invalid.")
        if item.get("counts_toward_native_trace_quota") is not False or item.get("counts_toward_7600_operation_reference_quota") is not False:
            raise MEPReferenceError("MEP interpretation records cannot count toward the native operation quota.")
        if item.get("discipline") not in DISCIPLINES or item.get("split") not in SPLITS:
            raise MEPReferenceError("MEP record has invalid discipline/split.")
        for path_key, hash_key in (("drawing_path", "drawing_sha256"), ("image_path", "image_sha256")):
            relative = Path(str(item.get(path_key) or ""))
            if relative.is_absolute() or ".." in relative.parts:
                raise MEPReferenceError("MEP asset path escapes the pack.")
            path = (pack_dir / relative).resolve()
            if pack_dir not in path.parents or not path.is_file():
                raise FileNotFoundError(f"MEP asset is missing: {relative}")
            if sha256_file(path) != item.get(hash_key):
                raise MEPReferenceError(f"MEP SHA-256 mismatch: {relative}")
        if item["drawing_sha256"] in drawing_hashes or item["image_sha256"] in image_hashes:
            raise MEPReferenceError("Duplicate MEP source drawings or rendered images are not allowed.")
        drawing_hashes.add(item["drawing_sha256"])
        image_hashes.add(item["image_sha256"])
    return {
        "status": "PASS",
        "record_count": len(records),
        "split_counts": manifest["split_counts"],
        "discipline_split_coverage": manifest["discipline_split_coverage"],
        "unique_drawing_hashes": len(drawing_hashes),
        "unique_image_hashes": len(image_hashes),
        "native_execution_evidence": False,
    }


def append_mep_examples(pack_dir: Path, sft_dir: Path, catalog_path: Path = CATALOG_PATH) -> dict[str, Any]:
    pack_dir = pack_dir.resolve()
    sft_dir = sft_dir.resolve()
    validation = validate_mep_pack(pack_dir, catalog_path)
    manifest = json.loads((pack_dir / "manifest.json").read_text(encoding="utf-8"))
    augmentation_path = sft_dir / "mep_reference_augmentation_manifest.json"
    split_paths = {split: sft_dir / f"{split}.jsonl" for split in SPLITS}
    for path in split_paths.values():
        if not path.is_file():
            raise FileNotFoundError(f"SFT split is missing: {path}")
    pack_hash = manifest["manifest_sha256"]
    if augmentation_path.is_file():
        previous = json.loads(augmentation_path.read_text(encoding="utf-8"))
        if previous.get("mep_pack_manifest_sha256") != pack_hash:
            raise MEPReferenceError("MEP source pack changed after augmentation.")
        for split, path in split_paths.items():
            if sha256_file(path) != previous.get("combined_split_sha256", {}).get(split):
                raise MEPReferenceError(f"{split}.jsonl changed after MEP augmentation.")
        return {**previous, "already_applied": True}

    appended = {split: [] for split in SPLITS}
    for item in manifest["records"]:
        image_relative = Path("assets") / f"{item['image_sha256']}.png"
        target = sft_dir / image_relative
        target.parent.mkdir(parents=True, exist_ok=True)
        source = pack_dir / item["image_path"]
        if target.exists():
            if sha256_file(target) != item["image_sha256"]:
                raise MEPReferenceError(f"MEP asset hash mismatch in SFT: {target}")
        else:
            import shutil
            shutil.copyfile(source, target)
        for host in HOSTS:
            host_rule = {
                "autocad": "Use the active AutoCAD version's drawing entities, named layers, blocks, text and dimensions; preserve the source drawing units.",
                "revit": "Map the drawing to Revit's native MEP categories, system types, connectors, levels and hosted elements only when those live APIs and parameters are available.",
                "freecad": "Use the active FreeCAD Draft/Arch/BIM or appropriate workbench objects; distinguish 2D source geometry from actual system objects.",
                "bimcraft": "Inspect the connected BIMCraft live project tools and catalogue; use only supported MEP object and routing operations.",
            }[host]
            user_text = {
                "task": "Interpret this source building-services drawing and explain how its information should be represented in the active host.",
                "drawing_title": item["title"],
                "discipline": item["discipline"],
                "source_description": item["description"],
                "declared_drawing_units": item["declared_drawing_units"],
                "analysis_targets": [
                    "identify symbols, devices, fixtures, terminals, equipment and routes actually shown",
                    "trace connectivity and distinguish supply/return, hot/cold, drainage/vent, or electrical circuit relationships as appropriate",
                    "read the legend, dimensions, labels, callouts and drawing notes",
                    "separate source facts from assumptions; never invent load, cable size, duct size, flow, pressure, circuit rating or code compliance",
                    "coordinate the service drawing with room use, level, shaft and structure only when those references exist",
                    "propose a native host operation sequence using live-discovered schemas; this source is not an execution receipt",
                ],
                "source_page_url": item["source_page_url"],
                "source_license": LICENSE,
            }
            assistant_text = {
                "record_type": "mep_drawing_interpretation_only",
                "drawing_title": item["title"],
                "discipline": item["discipline"],
                "source_description": item["description"],
                "native_host": host,
                "host_semantic_guidance": host_rule,
                "verification_targets": [
                    "system connectivity and element relationships",
                    "route/fixture placement against the referenced architectural floor",
                    "drawing dimensions, tags, notes and legend consistency",
                    "save and reopen in the target host before claiming completion",
                ],
                "source_page_url": item["source_page_url"],
                "source_license": LICENSE,
                "native_execution_evidence": False,
            }
            appended[item["split"]].append({
                "record_id": f"mep-reference-{host}-{item['id']}",
                "split": item["split"],
                "split_group": f"mep-source:{item['id']}",
                "source_group_sha256": hashlib.sha256(item["id"].encode()).hexdigest(),
                "application": host,
                "host_scope": [host],
                "domain": "mep",
                "service_discipline": item["discipline"],
                "scenario_family": f"{item['discipline']}_drawing_interpretation",
                "curriculum_stage": "architectural_reasoning_and_native_building",
                "phase": "operator_phase2",
                "record_type": "mep_drawing_interpretation_only",
                "native_execution_evidence": False,
                "native_trace_record": False,
                "counts_toward_native_trace_quota": False,
                "counts_toward_7600_operation_reference_quota": False,
                "source_dataset": "Innerscene original drawing library",
                "source_license": LICENSE,
                "source_page_url": item["source_page_url"],
                "source_download_url": item["download_url"],
                "source_drawing_sha256": item["drawing_sha256"],
                "images": [image_relative.as_posix()],
                "messages": [
                    {"role": "system", "content": (
                        f"You are NextAI, an accurate {host} MEP drawing operator. "
                        "Interpret the supplied original drawing, distinguish documented facts from assumptions, "
                        "and never claim a native edit has run without a genuine live-host receipt. " + host_rule
                    )},
                    {"role": "user", "content": [
                        {"type": "image"},
                        {"type": "text", "text": json.dumps(user_text, ensure_ascii=False, sort_keys=True)},
                    ]},
                    {"role": "assistant", "content": json.dumps(assistant_text, ensure_ascii=False, sort_keys=True)},
                ],
            })

    # All 36 host-expanded rows retain the original drawing's split; no source sheet crosses splits.
    expected_counts = {"train": 12, "validation": 12, "test": 12}
    actual_counts = {split: len(appended[split]) for split in SPLITS}
    if actual_counts != expected_counts:
        raise MEPReferenceError(f"Unexpected MEP augmentation counts: {actual_counts}.")

    combined_hashes, combined_counts = {}, {}
    for split, path in split_paths.items():
        lines = path.read_text(encoding="utf-8").rstrip("\n")
        existing_ids = {
            json.loads(line).get("record_id")
            for line in lines.splitlines() if line.strip()
        }
        if any(row["record_id"] in existing_ids for row in appended[split]):
            raise MEPReferenceError("MEP record IDs already exist without a valid augmentation manifest.")
        serialised = "\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in appended[split])
        path.write_text(lines + ("\n" if lines else "") + serialised + "\n", encoding="utf-8")
        combined_hashes[split] = sha256_file(path)
        combined_counts[split] = sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())

    result = {
        "schema_version": "nextai.mep-reference-augmentation.v1",
        "status": "PASS",
        "mep_pack_manifest_sha256": pack_hash,
        "mep_records_added": actual_counts,
        "total_mep_records_added": sum(actual_counts.values()),
        "discipline_coverage": {split: {discipline: 4 for discipline in DISCIPLINES} for split in SPLITS},
        "host_coverage": {host: {split: 3 for split in SPLITS} for host in HOSTS},
        "native_operation_training_records_added": 0,
        "native_execution_evidence": False,
        "validation": validation,
        "combined_split_sha256": combined_hashes,
        "combined_split_record_counts": combined_counts,
    }
    augmentation_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--append-to-sft-dir", type=Path)
    parser.add_argument("--pack-dir", type=Path)
    parser.add_argument("--catalog", type=Path, default=CATALOG_PATH)
    args = parser.parse_args()
    if args.output_dir:
        result = build_mep_pack(args.output_dir, args.catalog)
    elif args.append_to_sft_dir and args.pack_dir:
        result = append_mep_examples(args.pack_dir, args.append_to_sft_dir, args.catalog)
    else:
        parser.error("Specify --output-dir to build, or --append-to-sft-dir with --pack-dir to augment SFT.")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
