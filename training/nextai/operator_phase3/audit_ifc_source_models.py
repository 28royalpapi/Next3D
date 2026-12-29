#!/usr/bin/env python3
"""Download pinned IFC candidates and produce a repeatable STEP source audit.

The audit records model facts and provenance only. It does not create training
labels, certify a building design, render a drawing, or prove native execution.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


USER_AGENT = "NextAI-IFC-Source-Auditor/1.0 (+https://github.com/28royalpapi/Next3D)"
MAX_SOURCE_BYTES = 200 * 1024 * 1024
ENTITY_START = re.compile(r"#(\d+)\s*=\s*([A-Z][A-Z0-9_]*)\s*\(", re.IGNORECASE)
SCHEMA_RE = re.compile(r"FILE_SCHEMA\s*\(\s*\((.*?)\)\s*\)", re.IGNORECASE | re.DOTALL)
REF_RE = re.compile(r"#(\d+)")
IMPORTANT_TYPES = {
    "IFCPROJECT", "IFCBUILDING", "IFCBUILDINGSTOREY", "IFCSITE", "IFCSPACE",
    "IFCWALL", "IFCWALLSTANDARDCASE", "IFCDOOR", "IFCWINDOW", "IFCOPENINGELEMENT",
    "IFCSTAIR", "IFCSTAIRFLIGHT", "IFCSLAB", "IFCROOF", "IFCCOLUMN", "IFCBEAM",
    "IFCFLOWSEGMENT", "IFCFLOWFITTING", "IFCFLOWCONTROLLER", "IFCPIPESEGMENT",
    "IFCDUCTSEGMENT", "IFCCABLECARRIERSEGMENT", "IFCLIGHTFIXTURE",
    "IFCSYSTEM", "IFCDISTRIBUTIONSYSTEM", "IFCDISTRIBUTIONPORT", "IFCPUMP", "IFCVALVE",
    "IFCRELASSIGNSTOGROUP", "IFCRELCONNECTSPORTS", "IFCRELCONNECTSPORTTOELEMENT",
    "IFCRELNESTS", "IFCRELSERVICESBUILDINGS",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_expected_sha256(data: bytes, expected_sha256: str | None, source_name: str) -> str:
    actual = sha256_bytes(data)
    expected = str(expected_sha256 or "").strip().lower()
    if expected and actual != expected:
        raise ValueError(
            f"SHA-256 mismatch for {source_name}: expected {expected}, downloaded {actual}"
        )
    return actual


def split_step_arguments(payload: str) -> list[str]:
    """Split one STEP argument list without breaking nested lists or strings."""
    args: list[str] = []
    start = 0
    depth = 0
    in_string = False
    index = 0
    while index < len(payload):
        char = payload[index]
        if char == "'":
            if in_string and index + 1 < len(payload) and payload[index + 1] == "'":
                index += 2
                continue
            in_string = not in_string
        elif not in_string:
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth < 0:
                    raise ValueError("Unbalanced STEP argument parentheses")
            elif char == "," and depth == 0:
                args.append(payload[start:index].strip())
                start = index + 1
        index += 1
    if in_string or depth != 0:
        raise ValueError("Unterminated STEP string or nested argument list")
    final = payload[start:].strip()
    if final or args:
        args.append(final)
    return args


def iter_step_entities(text: str):
    """Yield (numeric id, IFC type, raw top-level arguments) from STEP text."""
    for match in ENTITY_START.finditer(text):
        entity_id = int(match.group(1))
        entity_type = match.group(2).upper()
        cursor = match.end()
        depth = 0
        in_string = False
        close = None
        while cursor < len(text):
            char = text[cursor]
            if char == "'":
                if in_string and cursor + 1 < len(text) and text[cursor + 1] == "'":
                    cursor += 2
                    continue
                in_string = not in_string
            elif not in_string:
                if char == "(":
                    depth += 1
                elif char == ")":
                    if depth == 0:
                        close = cursor
                        break
                    depth -= 1
            cursor += 1
        if close is None:
            raise ValueError(f"Unterminated IFC entity #{entity_id} ({entity_type})")
        arguments = split_step_arguments(text[match.end():close])
        yield entity_id, entity_type, arguments


def step_string(value: str | None) -> str | None:
    if value is None:
        return None
    token = value.strip()
    if token in {"", "$", "*"}:
        return None
    if len(token) >= 2 and token[0] == "'" and token[-1] == "'":
        return token[1:-1].replace("''", "'")
    if len(token) >= 2 and token[0] == "." and token[-1] == ".":
        return token[1:-1]
    return token


def step_number(value: str | None) -> float | None:
    if value is None:
        return None
    token = value.strip()
    if token in {"", "$", "*"}:
        return None
    try:
        return float(token)
    except ValueError:
        return None


def parse_ifc_text(text: str, source_name: str = "") -> dict[str, Any]:
    if not text.lstrip().upper().startswith("ISO-10303-21;"):
        raise ValueError(f"{source_name or 'IFC input'} does not start with ISO-10303-21")
    file_complete = "END-ISO-10303-21;" in text.upper()
    if not file_complete:
        raise ValueError(f"{source_name or 'IFC input'} is truncated (END-ISO-10303-21 missing)")

    schema_match = SCHEMA_RE.search(text)
    schema_values = re.findall(r"'([^']+)'", schema_match.group(1)) if schema_match else []
    entities: dict[int, tuple[str, list[str]]] = {}
    type_counts: Counter[str] = Counter()
    for entity_id, entity_type, arguments in iter_step_entities(text):
        if entity_id in entities:
            raise ValueError(f"Duplicate STEP entity id #{entity_id}")
        entities[entity_id] = (entity_type, arguments)
        type_counts[entity_type] += 1

    storeys: dict[int, dict[str, Any]] = {}
    project_names: list[str] = []
    building_names: list[str] = []
    si_units: list[dict[str, Any]] = []
    for entity_id, (entity_type, args) in entities.items():
        if entity_type == "IFCPROJECT" and len(args) > 2:
            name = step_string(args[2])
            if name:
                project_names.append(name)
        elif entity_type == "IFCBUILDING" and len(args) > 2:
            name = step_string(args[2])
            if name:
                building_names.append(name)
        elif entity_type == "IFCBUILDINGSTOREY":
            name = step_string(args[2]) if len(args) > 2 else None
            # Elevation is the final attribute in both IFC2X3 and IFC4; IFC4
            # inserts LongName before CompositionType, shifting the index.
            elevation = step_number(args[-1]) if len(args) > 7 else None
            storeys[entity_id] = {
                "entity_id": entity_id,
                "name": name,
                "elevation": elevation,
                "elevation_unit": None,
                "directly_contained_element_count": 0,
                "directly_contained_entity_counts": {},
            }
        elif entity_type == "IFCSIUNIT" and len(args) > 3:
            si_units.append({
                "unit_type": step_string(args[1]),
                "prefix": step_string(args[2]),
                "name": step_string(args[3]),
            })

    unit_entities: dict[int, dict[str, Any]] = {}
    for entity_id, (entity_type, args) in entities.items():
        if entity_type == "IFCSIUNIT" and len(args) > 3:
            unit_entities[entity_id] = {
                "unit_type": step_string(args[1]),
                "prefix": step_string(args[2]),
                "name": step_string(args[3]),
            }

    unit_assignment_ids: set[int] = set()
    for entity_type, args in entities.values():
        if entity_type == "IFCPROJECT" and args:
            unit_reference = re.fullmatch(r"\s*#(\d+)\s*", args[-1])
            if unit_reference:
                assignment_id = int(unit_reference.group(1))
                assignment = entities.get(assignment_id)
                if assignment and assignment[0] == "IFCUNITASSIGNMENT" and assignment[1]:
                    unit_assignment_ids.update(
                        int(value) for value in REF_RE.findall(assignment[1][0])
                    )

    assigned_units = [
        {"entity_id": unit_id, **unit_entities[unit_id]}
        for unit_id in sorted(unit_assignment_ids)
        if unit_id in unit_entities
    ]
    active_length_units = [unit for unit in assigned_units if unit.get("unit_type") == "LENGTHUNIT"]
    active_length_unit = active_length_units[0] if len(active_length_units) == 1 else None
    if active_length_unit:
        prefix = active_length_unit.get("prefix")
        name = active_length_unit.get("name") or "UNKNOWN"
        unit_label = f"{prefix}_{name}" if prefix else name
        for storey in storeys.values():
            storey["elevation_unit"] = unit_label

    for entity_type, args in entities.values():
        if entity_type != "IFCRELCONTAINEDINSPATIALSTRUCTURE" or len(args) < 6:
            continue
        related_ids = [int(value) for value in REF_RE.findall(args[4])]
        relating_match = re.fullmatch(r"\s*#(\d+)\s*", args[5])
        if not relating_match:
            continue
        relating_id = int(relating_match.group(1))
        if relating_id not in storeys:
            continue
        per_storey = Counter()
        for related_id in related_ids:
            related = entities.get(related_id)
            if related:
                per_storey[related[0]] += 1
        storeys[relating_id]["directly_contained_element_count"] += len(related_ids)
        combined = Counter(storeys[relating_id]["directly_contained_entity_counts"])
        combined.update(per_storey)
        storeys[relating_id]["directly_contained_entity_counts"] = dict(sorted(combined.items()))

    system_entities = {}
    for entity_id, (entity_type, args) in entities.items():
        if entity_type not in {"IFCSYSTEM", "IFCDISTRIBUTIONSYSTEM", "IFCBUILDINGSYSTEM"}:
            continue
        system_entities[entity_id] = {
            "entity_id": entity_id,
            "entity_type": entity_type,
            "name": step_string(args[2]) if len(args) > 2 else None,
            "description": step_string(args[3]) if len(args) > 3 else None,
            "object_type": step_string(args[4]) if len(args) > 4 else None,
            "long_name": step_string(args[5]) if len(args) > 5 else None,
            "predefined_type": step_string(args[7]) if len(args) > 7 else None,
            "assigned_member_count": 0,
            "assigned_member_entity_counts": {},
        }

    for entity_type, args in entities.values():
        if entity_type != "IFCRELASSIGNSTOGROUP" or len(args) < 6:
            continue
        related_ids = [int(value) for value in REF_RE.findall(args[4])]
        # IFC4 adds RelatedObjectsType before RelatingGroup; the group ref is the final attribute in IFC2X3 and IFC4.
        group_match = re.fullmatch(r"\s*#(\d+)\s*", args[-1])
        if not group_match:
            continue
        group_id = int(group_match.group(1))
        if group_id not in system_entities:
            continue
        member_counts = Counter()
        for related_id in related_ids:
            member = entities.get(related_id)
            if member:
                member_counts[member[0]] += 1
        system = system_entities[group_id]
        system["assigned_member_count"] += len(related_ids)
        combined = Counter(system["assigned_member_entity_counts"])
        combined.update(member_counts)
        system["assigned_member_entity_counts"] = dict(sorted(combined.items()))

    port_nesting_relationship_count = 0
    nested_port_count = 0
    port_parent_entity_counts: Counter[str] = Counter()
    for entity_type, args in entities.values():
        if entity_type != "IFCRELNESTS" or len(args) < 6:
            continue
        parent_match = re.fullmatch(r"\s*#(\d+)\s*", args[4])
        if not parent_match:
            continue
        parent = entities.get(int(parent_match.group(1)))
        if not parent:
            continue
        child_ids = [int(value) for value in REF_RE.findall(args[5])]
        nested_ports = [
            child_id for child_id in child_ids
            if entities.get(child_id, (None, []))[0] == "IFCDISTRIBUTIONPORT"
        ]
        if nested_ports:
            port_nesting_relationship_count += 1
            nested_port_count += len(nested_ports)
            port_parent_entity_counts[parent[0]] += len(nested_ports)

    service_building_relationship_count = 0
    systems_linked_to_building: set[int] = set()
    linked_building_ids: set[int] = set()
    for entity_type, args in entities.values():
        if entity_type != "IFCRELSERVICESBUILDINGS" or len(args) < 6:
            continue
        system_match = re.fullmatch(r"\s*#(\d+)\s*", args[4])
        if not system_match:
            continue
        system_id = int(system_match.group(1))
        if system_id not in system_entities:
            continue
        building_ids = [int(value) for value in REF_RE.findall(args[5])]
        valid_buildings = [
            building_id for building_id in building_ids
            if entities.get(building_id, (None, []))[0] == "IFCBUILDING"
        ]
        if valid_buildings:
            service_building_relationship_count += 1
            systems_linked_to_building.add(system_id)
            linked_building_ids.update(valid_buildings)

    system_catalogue = {
        "system_entity_count": len(system_entities),
        "systems": sorted(
            system_entities.values(),
            key=lambda item: (item["name"] or "", item["entity_id"]),
        ),
        "port_connection_relationship_count": type_counts["IFCRELCONNECTSPORTS"],
        "port_to_element_relationship_count": type_counts["IFCRELCONNECTSPORTTOELEMENT"],
        "port_nesting_relationship_count": port_nesting_relationship_count,
        "nested_port_count": nested_port_count,
        "port_parent_entity_counts": dict(sorted(port_parent_entity_counts.items())),
        "service_building_relationship_count": service_building_relationship_count,
        "systems_linked_to_building_count": len(systems_linked_to_building),
        "buildings_linked_to_systems": sorted(
            step_string(entities[building_id][1][2])
            for building_id in linked_building_ids
            if len(entities[building_id][1]) > 2 and step_string(entities[building_id][1][2])
        ),
        "note": (
            "Raw IFC system groups, nesting, service-building and port-connection relationships "
            "are structural evidence only; they do not prove complete end-to-end flow, sizing, "
            "performance or engineering correctness."
        ),
    }

    storey_list = sorted(
        storeys.values(),
        key=lambda item: (
            item["elevation"] is None,
            item["elevation"] if item["elevation"] is not None else 0,
            item["name"] or "",
        ),
    )
    important_counts = {
        entity_type: type_counts[entity_type]
        for entity_type in sorted(IMPORTANT_TYPES)
        if type_counts[entity_type]
    }

    return {
        "source_name": source_name,
        "file_complete": file_complete,
        "schema": schema_values,
        "project_names": sorted(set(project_names)),
        "building_names": sorted(set(building_names)),
        "si_units": si_units,
        "assigned_units": assigned_units,
        "active_length_unit": active_length_unit,
        "entity_count": len(entities),
        "entity_type_count": len(type_counts),
        "entity_counts": dict(sorted(type_counts.items())),
        "important_entity_counts": important_counts,
        "storey_count": len(storey_list),
        "storeys": storey_list,
        "system_catalogue": system_catalogue,
        "limits": [
            "IfcRelContainedInSpatialStructure counts are direct containment only; they are not a substitute for geometry inspection.",
            "Entity occurrence counts do not prove that elements are complete, correctly modelled or coordinated.",
            "Storey elevations are reported in the model's declared length unit; no implicit unit conversion is applied.",
        ],
    }


def download_source(url: str, expected_bytes: int) -> bytes:
    if expected_bytes <= 0 or expected_bytes > MAX_SOURCE_BYTES:
        raise ValueError(f"Unexpected source size declaration: {expected_bytes}")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:
        data = response.read(MAX_SOURCE_BYTES + 1)
    if len(data) > MAX_SOURCE_BYTES:
        raise ValueError(f"Source exceeded safety limit: {url}")
    if len(data) != expected_bytes:
        raise ValueError(
            f"Source size mismatch for {url}: expected {expected_bytes}, downloaded {len(data)}"
        )
    if b"BULK DOWNLOADS ARE NOT ALLOWED" in data.upper():
        raise ValueError(f"Source endpoint returned a bulk-download guard decoy: {url}")
    return data


def audit_candidate(registry: dict[str, Any], candidate_id: str) -> dict[str, Any]:
    candidate = next(
        (item for item in registry.get("candidates", []) if item.get("id") == candidate_id),
        None,
    )
    if not candidate:
        raise ValueError(f"Candidate not found in registry: {candidate_id}")
    revision = candidate.get("source_revision")
    source_page_url = candidate.get("source_page_url") or ""
    path_parts = urllib.parse.urlparse(source_page_url).path.strip("/").split("/")
    try:
        project = path_parts[path_parts.index("projects") + 1]
    except (ValueError, IndexError):
        raise ValueError(f"{candidate_id} has no valid /projects/<slug> source_page_url")
    if not revision:
        raise ValueError(f"{candidate_id} has no pinned source_revision")
    files = []
    for source_model in candidate.get("source_models", []):
        file_name = source_model["file"]
        url = (
            "https://huggingface.co/datasets/ifc-bench/ifc-bench/resolve/"
            f"{urllib.parse.quote(revision, safe='')}/projects/{project}/"
            f"{urllib.parse.quote(file_name, safe='/')}"
        )
        data = download_source(url, int(source_model["bytes"]))
        verify_expected_sha256(data, source_model.get("sha256"), file_name)
        audit = parse_ifc_text(data.decode("utf-8"), file_name)
        files.append({
            "file": file_name,
            "discipline": source_model.get("discipline"),
            "schema_hint": source_model.get("schema"),
            "declared_bytes": source_model["bytes"],
            "actual_bytes": len(data),
            "sha256": sha256_bytes(data),
            "source_object_id": source_model.get("lfs_oid"),
            "source_url": url,
            "audit": audit,
        })
    return {
        "schema_version": "nextai.phase3.ifc-source-audit.v1",
        "candidate_id": candidate_id,
        "source": candidate.get("source"),
        "source_revision": revision,
        "source_page_url": candidate.get("source_page_url"),
        "license": candidate.get("license"),
        "training_status": candidate.get("training_status"),
        "positive_training_eligible": False,
        "audit_scope": "complete pinned source files; STEP structure and direct storey containment only",
        "files": files,
        "admission_status": "SOURCE_STRUCTURE_AUDITED_PENDING_GEOMETRY_VISUAL_REVIEW_AND_HOST_PLAN_REVIEW",
        "not_proven": [
            "No drawing images have been extracted or visually approved by this audit.",
            "No room geometry, dimensions, connectivity, cross-discipline alignment or engineering correctness is certified.",
            "No host-native action plans or execution receipts are produced.",
            "This audit does not admit the source to Phase 3 training.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--candidate-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    registry = json.loads(args.registry.read_text(encoding="utf-8"))
    result = audit_candidate(registry, args.candidate_id)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "candidate_id": result["candidate_id"],
        "source_revision": result["source_revision"],
        "files_audited": len(result["files"]),
        "file_names": [item["file"] for item in result["files"]],
        "file_hashes": {
            item["file"]: {
                "bytes": item["actual_bytes"],
                "sha256": item["sha256"],
                "schema": item["audit"]["schema"],
                "entity_count": item["audit"]["entity_count"],
                "active_length_unit": item["audit"]["active_length_unit"],
            }
            for item in result["files"]
        },
        "important_entity_counts_by_file": {
            item["file"]: item["audit"]["important_entity_counts"]
            for item in result["files"]
        },
        "storeys_by_file": {
            item["file"]: item["audit"]["storeys"] for item in result["files"]
        },
        "positive_training_eligible": False,
        "output": str(args.output),
    }, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
