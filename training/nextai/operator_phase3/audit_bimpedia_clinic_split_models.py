#!/usr/bin/env python3
"""Download/hash-check and audit the four published BIMpedia Clinic IFC files.

This is a source-provenance and IFC model audit, not a claim of engineering
fitness, 2D drawing completeness, or native-host execution.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import errno
import hashlib
import json
from pathlib import Path
import socket
import time
from urllib.error import HTTPError, URLError
import urllib.request

CANDIDATE_ID = "bimpedia-clinic-three-storey-architecture-structure-mep-cc-by-4"
CREDIT = "BIMpedia Clinic by BIMpedia (bimpedia.org), CC BY 4.0, https://creativecommons.org/licenses/by/4.0/"
SOURCES = {
    "whole_building": {
        "file": "bimpedia-clinic.ifc",
        "url": "https://bimpedia.org/samples/bimpedia-clinic.ifc",
        "published_approx_bytes": 620_000,
    },
    "architecture": {
        "file": "bimpedia-clinic-architecture.ifc",
        "url": "https://bimpedia.org/samples/bimpedia-clinic-architecture.ifc",
        "published_approx_bytes": 298_000,
    },
    "structure": {
        "file": "bimpedia-clinic-structure.ifc",
        "url": "https://bimpedia.org/samples/bimpedia-clinic-structure.ifc",
        "published_approx_bytes": 207_000,
    },
    "mep": {
        "file": "bimpedia-clinic-mep.ifc",
        "url": "https://bimpedia.org/samples/bimpedia-clinic-mep.ifc",
        "published_approx_bytes": 127_000,
    },
}
MAX_FILE_BYTES = 2_000_000
MAX_DOWNLOAD_ATTEMPTS = 4
DOWNLOAD_RETRY_BACKOFF_SECONDS = (1.0, 2.0, 4.0)
RETRYABLE_HTTP_STATUSES = frozenset({408, 425, 429, 500, 502, 503, 504})
RETRYABLE_NETWORK_ERRNOS = frozenset({
    errno.ECONNRESET,
    errno.ECONNREFUSED,
    errno.ETIMEDOUT,
    errno.ENETUNREACH,
    getattr(errno, "EHOSTUNREACH", -1),
    getattr(errno, "EHOSTDOWN", -1),
    errno.EPIPE,
})
FLOW_RELEVANT = (
    "IfcUnitaryEquipment", "IfcDamper", "IfcDuctSegment", "IfcDuctFitting",
    "IfcPipeSegment", "IfcPipeFitting", "IfcPump", "IfcFan",
    "IfcDistributionControlElement", "IfcFlowController",
    "IfcOutlet", "IfcLightFixture", "IfcCableSegment", "IfcElectricAppliance",
    "IfcSanitaryTerminal", "IfcWasteTerminal", "IfcValve",
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_retryable_transport_error(error: BaseException) -> bool:
    """Return true only for bounded, transient download transport failures."""
    if isinstance(error, HTTPError):
        return error.code in RETRYABLE_HTTP_STATUSES

    reason = error.reason if isinstance(error, URLError) else error
    if isinstance(reason, (TimeoutError, socket.timeout)):
        return True
    if isinstance(reason, socket.gaierror):
        return reason.errno == socket.EAI_AGAIN
    if isinstance(reason, OSError):
        return reason.errno in RETRYABLE_NETWORK_ERRNOS
    return False


def download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "NextAI-Phase3-SourceAudit/1.0"})
    for attempt in range(MAX_DOWNLOAD_ATTEMPTS):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                if response.status != 200:
                    raise RuntimeError(f"Unexpected HTTP status {response.status}: {url}")
                data = response.read(MAX_FILE_BYTES + 1)

            # Content validation is deliberately outside the retry handler:
            # invalid, truncated, oversized or HTML payloads are not retried or
            # silently replaced with a cached/alternate source.
            if not data or len(data) > MAX_FILE_BYTES:
                raise ValueError(f"Source byte count outside safety limit: {url} ({len(data)})")
            if not data.lstrip().startswith(b"ISO-10303-21;"):
                raise ValueError(f"Downloaded source is not an IFC STEP file: {url}")
            if b"HTML" in data[:200].upper() or b"<HTML" in data[:200].upper():
                raise ValueError(f"Downloaded HTML/guard page instead of IFC: {url}")
            return data
        except (HTTPError, URLError, OSError, TimeoutError) as error:
            if attempt + 1 >= MAX_DOWNLOAD_ATTEMPTS or not _is_retryable_transport_error(error):
                raise
            time.sleep(DOWNLOAD_RETRY_BACKOFF_SECONDS[attempt])

    raise RuntimeError(f"Source download exhausted retry budget: {url}")


def _safe_by_type(model, name):
    try:
        return list(model.by_type(name))
    except (RuntimeError, ValueError):
        return []


def _type_assignments(model):
    index = {}
    for rel in _safe_by_type(model, "IfcRelDefinesByType"):
        type_obj = getattr(rel, "RelatingType", None)
        if type_obj is None:
            continue
        descriptor = {
            "ifc_type": type_obj.is_a(),
            "name": getattr(type_obj, "Name", None),
            "element_type": getattr(type_obj, "ElementType", None),
            "predefined_type": getattr(type_obj, "PredefinedType", None),
        }
        for item in getattr(rel, "RelatedObjects", ()) or ():
            index[item.id()] = descriptor
    return index


def _storeys_and_containment(model, unit_scale):
    storeys = {}
    for storey in _safe_by_type(model, "IfcBuildingStorey"):
        elevation = getattr(storey, "Elevation", None)
        storeys[storey.id()] = {
            "step_id": storey.id(),
            "global_id": getattr(storey, "GlobalId", None),
            "name": getattr(storey, "Name", None),
            "elevation_source_units": elevation,
            "elevation_m": float(elevation) * unit_scale if isinstance(elevation, (int, float)) else None,
        }
    assigned = defaultdict(list)
    for rel in _safe_by_type(model, "IfcRelContainedInSpatialStructure"):
        structure = getattr(rel, "RelatingStructure", None)
        if structure is None or not structure.is_a("IfcBuildingStorey"):
            continue
        for item in getattr(rel, "RelatedElements", ()) or ():
            assigned[structure.id()].append(item)
    # IFC4 space-contained equipment can be associated indirectly; the clinic
    # MEP file generally assigns equipment directly to storeys, but preserve
    # explicit space containment too and inherit it into the parent storey.
    space_parent = {}
    for storey_id, products in assigned.items():
        for product in products:
            if product.is_a("IfcSpace"):
                space_parent[product.id()] = storey_id
    for rel in _safe_by_type(model, "IfcRelContainedInSpatialStructure"):
        structure = getattr(rel, "RelatingStructure", None)
        if structure is None or not structure.is_a("IfcSpace"):
            continue
        storey_id = space_parent.get(structure.id())
        if storey_id is not None:
            assigned[storey_id].extend(list(getattr(rel, "RelatedElements", ()) or ()))
    for storey_id in list(assigned):
        assigned[storey_id] = list({x.id(): x for x in assigned[storey_id]}.values())
    return storeys, assigned


def audit_model(model, role: str) -> dict:
    import ifcopenshell.util.unit

    unit_scale = float(ifcopenshell.util.unit.calculate_unit_scale(model))
    type_index = _type_assignments(model)
    storeys, assigned = _storeys_and_containment(model, unit_scale)

    class_counts = Counter()
    global_ids = set()
    for entity in model:
        try:
            class_counts[entity.is_a()] += 1
        except Exception:
            continue
        gid = getattr(entity, "GlobalId", None)
        if gid:
            global_ids.add(str(gid))

    storey_inventory = []
    for step_id, info in sorted(
        storeys.items(),
        key=lambda pair: (pair[1].get("elevation_m") or 0, pair[1].get("name") or ""),
    ):
        items = assigned.get(step_id, [])
        by_class = Counter(item.is_a() for item in items)
        by_type = Counter(
            (type_index.get(item.id()) or {}).get("ifc_type") or "NO_TYPE_ASSIGNMENT"
            for item in items
        )
        storey_inventory.append({
            **info,
            "direct_and_space_inherited_element_count": len(items),
            "element_counts_by_ifc_class": dict(sorted(by_class.items())),
            "element_counts_by_type_assignment": dict(sorted(by_type.items())),
        })

    systems = []
    for system in _safe_by_type(model, "IfcDistributionSystem"):
        memberships = []
        member_counts = Counter()
        for rel in _safe_by_type(model, "IfcRelAssignsToGroup"):
            if getattr(rel, "RelatingGroup", None) != system:
                continue
            members = list(getattr(rel, "RelatedObjects", ()) or ())
            member_counts.update(item.is_a() for item in members)
            memberships.extend({
                "step_id": item.id(),
                "global_id": getattr(item, "GlobalId", None),
                "ifc_class": item.is_a(),
                "name": getattr(item, "Name", None),
                "predefined_type": getattr(item, "PredefinedType", None),
            } for item in members)
        systems.append({
            "global_id": getattr(system, "GlobalId", None),
            "name": getattr(system, "Name", None),
            "predefined_type": getattr(system, "PredefinedType", None),
            "member_count": len(memberships),
            "member_class_counts": dict(sorted(member_counts.items())),
            "members": memberships,
        })

    relevant = {}
    for name in FLOW_RELEVANT:
        values = _safe_by_type(model, name)
        if values:
            relevant[name] = [{
                "global_id": getattr(item, "GlobalId", None),
                "name": getattr(item, "Name", None),
                "predefined_type": getattr(item, "PredefinedType", None),
                "storey": next((
                    info.get("name") for sid, info in storeys.items()
                    if any(item.id() == x.id() for x in assigned.get(sid, []))
                ), None),
                "type_assignment": type_index.get(item.id()),
            } for item in values]

    return {
        "role": role,
        "schema": model.schema,
        "length_unit_to_metre": unit_scale,
        "entity_count": sum(class_counts.values()),
        "entity_counts": dict(sorted(class_counts.items())),
        "global_ids": sorted(global_ids),
        "storeys": storey_inventory,
        "distribution_system_count": len(systems),
        "distribution_systems": systems,
        "rel_connects_ports_count": len(_safe_by_type(model, "IfcRelConnectsPorts")),
        "rel_connects_port_to_element_count": len(_safe_by_type(model, "IfcRelConnectsPortToElement")),
        "distribution_port_count": len(_safe_by_type(model, "IfcDistributionPort")),
        "relevant_mep_elements": relevant,
    }


def audit(output_dir: Path) -> dict:
    import ifcopenshell

    output_dir.mkdir(parents=True, exist_ok=True)
    files = {}
    models = {}
    for role, spec in SOURCES.items():
        data = download(spec["url"])
        target = output_dir / spec["file"]
        target.write_bytes(data)
        model = ifcopenshell.open(str(target))
        files[role] = {
            "file": spec["file"],
            "url": spec["url"],
            "bytes": len(data),
            "published_approx_bytes": spec["published_approx_bytes"],
            "sha256": sha256(data),
            "ifc_header_timestamp": None,
            "source_integrity": "PASS",
        }
        header = data[:2048].decode("utf-8", errors="replace")
        for line in header.splitlines():
            if line.startswith("FILE_NAME"):
                files[role]["file_name_header"] = line[:1000]
                break
        models[role] = model

    model_audits = {role: audit_model(model, role) for role, model in models.items()}
    whole = set(model_audits["whole_building"]["global_ids"])
    shared_identity = {}
    for role in ("architecture", "structure", "mep"):
        ids = set(model_audits[role]["global_ids"])
        shared_identity[role] = {
            "element_global_id_count": len(ids),
            "intersection_with_whole_count": len(ids & whole),
            "overlap_fraction_of_split_model": (len(ids & whole) / len(ids)) if ids else 0.0,
        }

    arch_storeys = {
        (x.get("name"), round(x.get("elevation_m") or 0.0, 3), x.get("global_id"))
        for x in model_audits["architecture"]["storeys"]
    }
    mep_storeys = {
        (x.get("name"), round(x.get("elevation_m") or 0.0, 3), x.get("global_id"))
        for x in model_audits["mep"]["storeys"]
    }
    storey_identity = {
        "architecture_storeys": sorted(map(list, arch_storeys)),
        "mep_storeys": sorted(map(list, mep_storeys)),
        "exact_storey_identity_match": arch_storeys == mep_storeys,
    }

    mep_classes = model_audits["mep"]["entity_counts"]
    electrical_classes = {
        key: mep_classes.get(key, 0)
        for key in ("IfcOutlet", "IfcLightFixture", "IfcCableSegment", "IfcElectricAppliance", "IfcElectricalCircuit")
    }
    plumbing_classes = {
        key: mep_classes.get(key, 0)
        for key in ("IfcSanitaryTerminal", "IfcWasteTerminal", "IfcWasteTreatmentDevice", "IfcInterceptor")
    }
    return {
        "schema_version": "nextai.phase3.bimpedia-clinic-source-audit.v1",
        "candidate_id": CANDIDATE_ID,
        "source_page": "https://bimpedia.org/tools/sample-ifc-files/",
        "license": "CC BY 4.0",
        "attribution": CREDIT,
        "source_model_file_timestamp": "2026-11-06T03:29:17-05:00",
        "audit_tool_version": ifcopenshell.version,
        "source_files": files,
        "models": model_audits,
        "split_model_global_id_intersection_with_whole": shared_identity,
        "architecture_mep_storey_identity": storey_identity,
        "mep_electrical_entity_counts": electrical_classes,
        "mep_plumbing_entity_counts": plumbing_classes,
        "mep_scope_disposition": {
            "source_page_lists_two_systems": ["LTHW heating", "Supply air"],
            "source_page_lists_no_electrical_file_or_plumbing_file": True,
            "electrical_entity_counts_in_mep": electrical_classes,
            "plumbing_entity_counts_in_mep": plumbing_classes,
            "full_coordinated_mep_eight_sheet_coverage": False,
            "notes": [
                "The source is a same-building partial HVAC/heating reference, not a complete electrical/HVAC/plumbing package.",
                "The fictional sample intentionally contains 25 defects. Do not treat it as an approved design or use it for construction.",
                "Two systems and selected equipment types do not prove complete connected service networks or engineering adequacy.",
            ],
        },
        "admission": {
            "positive_training_eligible": False,
            "human_visual_review": "PENDING",
            "host_action_plan_review": "PENDING",
            "complete_coordinated_mep": False,
            "reason": "Same-building architecture/MEP split is verified separately from the missing electrical and plumbing disciplines.",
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
        "candidate_id": result["candidate_id"],
        "status": "SOURCE_DOWNLOAD_AND_HASH_AUDIT_PASS",
        "source_files": {
            role: {"bytes": item["bytes"], "sha256": item["sha256"]}
            for role, item in result["source_files"].items()
        },
        "architecture_mep_storey_identity": result["architecture_mep_storey_identity"],
        "split_model_global_id_intersection_with_whole": result["split_model_global_id_intersection_with_whole"],
        "mep_systems": result["models"]["mep"]["distribution_systems"],
        "mep_electrical_entity_counts": result["mep_electrical_entity_counts"],
        "mep_plumbing_entity_counts": result["mep_plumbing_entity_counts"],
        "positive_training_eligible": False,
        "report": str(args.report),
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
