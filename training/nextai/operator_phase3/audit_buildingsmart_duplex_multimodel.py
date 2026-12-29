#!/usr/bin/env python3
"""Hash-pin and inspect all four original buildingSMART Duplex IFC exports.

This is a source audit only. It does not assert that the combined MEP export is
a complete, connected electrical/plumbing/HVAC design or that projected views
are approved drawing sheets.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import urllib.parse
import urllib.request

CANDIDATE_ID = "buildingsmart-duplex-original-four-model-source-set"
SOURCE_REPOSITORY = "https://github.com/buildingsmart-community/Community-Sample-Test-Files"
SOURCE_COMMIT = "7ddf57a201f88a0c213d5322b02ed15e94a60a40"
SOURCE_SUBPATH = "IFC 2.3.0.1 (IFC 2x3)/Duplex Apartment"
LICENSE = "CC BY 4.0"

SOURCES = {
    "architecture": {
        "file": "Duplex_A_20110907.ifc",
        "bytes": 2380763,
        "sha256": "b347a2c8aa8fff6db896a4417a9c50c22ac0ccd7c5cfc22b99b8d29336c606ed",
    },
    "combined_mep": {
        "file": "Duplex_MEP_20110907.ifc",
        "bytes": 17871432,
        "sha256": "13976a8e223f177a6d7123679e4b02e750cd90c13f7bb20c593be125d9407119",
    },
    "electrical": {
        "file": "Duplex_Electrical_20121207.ifc",
        "bytes": 1602758,
        "sha256": "d47b014ed5b3428496683ee75e4664013f6df8237ea571b8d13f877cea0b7a94",
    },
    "rooms_and_heating": {
        "file": "Duplex_M_20111024_ROOMS_AND_SPACES.ifc",
        "bytes": 8781887,
        "sha256": "3cd577ecff9daf91632789a408070251a431b198de7be47f64e01c7fda1be92b",
    },
}

FLOW_CLASSES = (
    "IfcFlowSegment", "IfcFlowFitting", "IfcFlowTerminal",
    "IfcFlowController", "IfcEnergyConversionDevice",
    "IfcFlowMovingDevice", "IfcDistributionControlElement",
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def source_url(filename: str) -> str:
    relative = f"{SOURCE_SUBPATH}/{filename}"
    encoded = urllib.parse.quote(relative, safe="/")
    return (
        "https://media.githubusercontent.com/media/"
        f"buildingsmart-community/Community-Sample-Test-Files/{SOURCE_COMMIT}/{encoded}"
    )


def download_verified(name: str, spec: dict, destination: Path) -> dict:
    destination.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(
        source_url(spec["file"]),
        headers={"User-Agent": "NextAI-Phase3-SourceAudit/1.0"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        if response.status != 200:
            raise RuntimeError(f"{name}: unexpected HTTP status {response.status}")
        data = response.read(spec["bytes"] + 1)
    if len(data) != spec["bytes"]:
        raise ValueError(
            f"{name}: byte count mismatch expected={spec['bytes']} actual={len(data)}"
        )
    actual_hash = sha256_bytes(data)
    if actual_hash != spec["sha256"]:
        raise ValueError(
            f"{name}: SHA-256 mismatch expected={spec['sha256']} actual={actual_hash}"
        )
    destination.write_bytes(data)
    return {
        "file": spec["file"],
        "source_url": source_url(spec["file"]),
        "source_bytes": len(data),
        "sha256": actual_hash,
        "source_commit": SOURCE_COMMIT,
        "integrity": "PASS",
    }


def _entity_type_name(entity):
    if entity is None:
        return None
    try:
        return entity.is_a()
    except Exception:
        return type(entity).__name__


def _text(value):
    if value is None:
        return None
    return str(value)


def type_descriptor(type_obj):
    if type_obj is None:
        return None
    return {
        "ifc_class": _entity_type_name(type_obj),
        "name": _text(getattr(type_obj, "Name", None)),
        "element_type": _text(getattr(type_obj, "ElementType", None)),
        "predefined_type": _text(getattr(type_obj, "PredefinedType", None)),
        "description": _text(getattr(type_obj, "Description", None)),
    }


def build_type_index(model):
    result = {}
    for relation in model.by_type("IfcRelDefinesByType"):
        relating_type = getattr(relation, "RelatingType", None)
        descriptor = type_descriptor(relating_type)
        for item in getattr(relation, "RelatedObjects", ()) or ():
            result[item.id()] = descriptor
    return result


def count_by_type(model, type_name: str) -> int:
    """Return zero for entity classes not defined in this IFC schema version."""
    try:
        return len(model.by_type(type_name))
    except (RuntimeError, ValueError):
        return 0


def inventory_model(model, discipline: str) -> dict:
    import ifcopenshell.util.unit

    length_scale_to_m = float(ifcopenshell.util.unit.calculate_unit_scale(model))
    type_index = build_type_index(model)

    class_counts = Counter()
    storeys = {}
    direct_storey_counts = defaultdict(Counter)
    storey_entity_ids = defaultdict(list)
    named_elements = defaultdict(list)
    flow_type_classes = Counter()
    flow_names = Counter()
    flow_storey_type_counts = defaultdict(Counter)
    global_ids = set()

    for entity in model:
        try:
            entity_class = entity.is_a()
        except Exception:
            continue
        class_counts[entity_class] += 1
        global_id = getattr(entity, "GlobalId", None)
        if global_id:
            global_ids.add(str(global_id))
        if entity_class in FLOW_CLASSES:
            entity_name = _text(getattr(entity, "Name", None)) or ""
            object_type = _text(getattr(entity, "ObjectType", None)) or ""
            type_info = type_index.get(entity.id()) or {}
            type_class = type_info.get("ifc_class") or "NO_IFC_TYPE_ASSIGNMENT"
            flow_type_classes[type_class] += 1
            if entity_name:
                flow_names[entity_name] += 1
            if object_type:
                flow_names[object_type] += 1
            named_elements[entity_class].append({
                "entity_id": int(entity.id()),
                "global_id": str(global_id) if global_id else None,
                "name": entity_name,
                "object_type": object_type,
                "type": type_info,
                "storey_ids": [],
            })

    for storey in model.by_type("IfcBuildingStorey"):
        elevation = getattr(storey, "Elevation", None)
        elevation_m = (
            float(elevation) * length_scale_to_m
            if isinstance(elevation, (int, float)) else None
        )
        storeys[str(storey.id())] = {
            "name": _text(getattr(storey, "Name", None)),
            "global_id": _text(getattr(storey, "GlobalId", None)),
            "elevation_source_units": float(elevation) if isinstance(elevation, (int, float)) else None,
            "elevation_m": elevation_m,
            "length_unit_to_metre": length_scale_to_m,
        }

    # IFC2X3 storey containment and per-storey element counts.
    for relation in model.by_type("IfcRelContainedInSpatialStructure"):
        structure = getattr(relation, "RelatingStructure", None)
        if structure is None or not structure.is_a("IfcBuildingStorey"):
            continue
        storey_id = str(structure.id())
        for item in getattr(relation, "RelatedElements", ()) or ():
            item_class = item.is_a()
            direct_storey_counts[storey_id][item_class] += 1
            storey_entity_ids[storey_id].append(item.id())

    id_to_storey = {}
    for storey_id, entity_ids in storey_entity_ids.items():
        for entity_id in entity_ids:
            id_to_storey[entity_id] = storey_id

    for entity_class, elements in named_elements.items():
        for element in elements:
            storey_id = id_to_storey.get(element["entity_id"])
            if storey_id:
                storey = storeys.get(storey_id) or {}
                element["storey_ids"].append(storey.get("name"))
                flow_storey_type_counts[storey.get("name") or "<unnamed>"][
                    element["type"].get("ifc_class") or "NO_IFC_TYPE_ASSIGNMENT"
                ] += 1

    return {
        "discipline_file": discipline,
        "schema": _text(model.schema),
        "length_unit_to_metre": length_scale_to_m,
        "entity_count": sum(class_counts.values()),
        "entity_counts": dict(sorted(class_counts.items())),
        "storeys": sorted(storeys.values(), key=lambda item: (item.get("elevation_m") or 0, item.get("name") or "")),
        "direct_storey_entity_counts": {
            storeys[sid].get("name") or sid: dict(sorted(counts.items()))
            for sid, counts in direct_storey_counts.items()
        },
        "flow_type_assignment_counts": dict(sorted(flow_type_classes.items())),
        "flow_entity_name_and_object_type_counts": dict(sorted(flow_names.items())),
        "flow_type_assignment_counts_by_storey": {
            key: dict(sorted(value.items())) for key, value in sorted(flow_storey_type_counts.items())
        },
        "flow_entity_samples": {
            kind: values[:150] for kind, values in sorted(named_elements.items())
        },
        "global_ids": sorted(global_ids),
        "ifc_system_count": count_by_type(model, "IfcSystem"),
        "ifc_zone_count": count_by_type(model, "IfcZone"),
        "ifc_distribution_port_count": count_by_type(model, "IfcDistributionPort"),
        "ifc_rel_assigns_to_group_count": count_by_type(model, "IfcRelAssignsToGroup"),
        "ifc_rel_connects_ports_count": count_by_type(model, "IfcRelConnectsPorts"),
        "ifc_rel_connects_port_to_element_count": count_by_type(model, "IfcRelConnectsPortToElement"),
        "ifc_rel_nests_count": count_by_type(model, "IfcRelNests"),
    }


def audit(destination: Path) -> dict:
    import ifcopenshell

    source_root = destination / "source"
    materialized = {}
    models = {}
    global_ids_by_model = {}
    for discipline, spec in SOURCES.items():
        target = source_root / spec["file"]
        materialized[discipline] = download_verified(discipline, spec, target)
        model = ifcopenshell.open(str(target))
        models[discipline] = model
        models_inventory = inventory_model(model, discipline)
        global_ids_by_model[discipline] = set(models_inventory["global_ids"])
        models_inventory["source_integrity"] = materialized[discipline]
        models[discipline] = models_inventory

    overlap = {}
    names = list(global_ids_by_model)
    for i, first in enumerate(names):
        for second in names[i + 1:]:
            overlap[f"{first}__{second}"] = len(global_ids_by_model[first] & global_ids_by_model[second])

    storey_alignment = {}
    arch = models["architecture"]["storeys"]
    for discipline, payload in models.items():
        storey_alignment[discipline] = {
            "matching_level_1": any(
                x.get("name") == "Level 1" and abs((x.get("elevation_m") or 0.0) - 0.0) < 1e-4
                for x in payload["storeys"]
            ),
            "matching_level_2": any(
                x.get("name") == "Level 2" and abs((x.get("elevation_m") or 0.0) - 3.1) < 1e-3
                for x in payload["storeys"]
            ),
        }
    return {
        "schema_version": "nextai.phase3.buildingsmart-duplex-four-model-source-audit.v1",
        "candidate_id": CANDIDATE_ID,
        "status": "SOURCE_BYTES_AND_IFC2X3_MODEL_AUDIT_COMPLETE_NOT_TRAINING_ADMITTED",
        "source_repository": SOURCE_REPOSITORY,
        "source_commit": SOURCE_COMMIT,
        "license": LICENSE,
        "attribution": "BSI (2020) Duplex Apartment Test Files, buildingSMART International. (C) original authors, CC BY 4.0.",
        "audit_tool_version": ifcopenshell.version,
        "source_files": materialized,
        "models": models,
        "cross_model_global_id_intersections": overlap,
        "target_level_alignment": storey_alignment,
        "admission": {
            "positive_training_eligible": False,
            "complete_coordinated_mep_established": False,
            "human_visual_review": "PENDING",
            "host_action_plan_review": "PENDING",
            "reason": (
                "This four-model source set is a discipline-rich residential reference candidate. "
                "Entity type/name classification and per-storey projection still need human review. "
                "The original IFC files contain no named IFC systems or explicit port connections; "
                "a separate electrical export contains devices but no cable/conduit runs. "
                "Do not claim complete connected electrical, plumbing and HVAC design."
            ),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.output_dir)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "report": str(args.report),
        "candidate_id": result["candidate_id"],
        "status": result["status"],
        "models": {
            key: {
                "entity_count": value["entity_count"],
                "storeys": value["storeys"],
                "flow_type_assignment_counts": value["flow_type_assignment_counts"],
                "system_count": value["ifc_system_count"],
                "port_connections": value["ifc_rel_connects_ports_count"],
            }
            for key, value in result["models"].items()
        },
        "target_level_alignment": result["target_level_alignment"],
        "positive_training_eligible": False,
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
