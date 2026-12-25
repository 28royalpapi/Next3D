"""Strict same-reference pairing for Phase 3 host-native reconstruction tasks."""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from typing import Any, Mapping

HOSTS = ("autocad", "revit", "freecad", "bimcraft")
FAMILY_HOSTS = {
    "architectural_building": HOSTS,
    "coordinated_mep_building": HOSTS,
    "mechanical_component_assembly": ("autocad", "freecad"),
}
PAIRED_TASK_FAMILIES = set(FAMILY_HOSTS)
# Positive architectural traces need explicit native evidence for topology and
# real wall-hosted openings; a saved file or rendered symbol is not sufficient.
ARCHITECTURE_CHECKS = {
    "walls_and_room_topology_match_reference_without_walls_crossing_openings",
    "doors_are_hosted_in_correct_wall_openings_and_connect_intended_spaces",
    "door_hinge_leaf_and_swing_clearances_match_requirements",
    "windows_are_hosted_in_correct_wall_openings",
    "no_orphaned_or_mid_room_door_window_symbols",
    "stair_landings_voids_and_upper_level_alignment_match_reference",
    "dimensions_and_room_boundaries_match_source",
}
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class FourHostPairingError(ValueError):
    """Raised when a same-reference host-native replay is incomplete or inconsistent."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise FourHostPairingError(message)


def _valid_hash(value: Any) -> bool:
    return isinstance(value, str) and bool(_SHA256.fullmatch(value.lower()))


def _canonical_sha256(value: Any) -> str:
    canonical = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def validate_four_host_reference_groups(
    splits: Mapping[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """Check one independently created native output per required host and replay.

    Architecture and coordinated MEP require all four hosts; mechanical parts require
    AutoCAD and FreeCAD. Reference-image and confirmed-brief hashes must match across
    the required records, while each native project, format and lineage must differ.
    """
    group_split: dict[str, str] = {}
    bundle_owner: dict[str, str] = {}
    source_image_split: dict[str, str] = {}
    source_image_owner: dict[str, str] = {}
    source_family_split: dict[str, str] = {}
    summaries: dict[str, Any] = {}
    for split in ("train", "validation", "test"):
        groups: dict[str, dict[str, Any]] = {}
        family_counts: Counter[str] = Counter()
        paired_records = 0
        for record in splits.get(split, []):
            pairing = record.get("reference_pairing")
            family = str(record.get("phase3_task_family") or "")
            if pairing is None:
                _require(
                    family not in PAIRED_TASK_FAMILIES,
                    f"{record.get('record_id')}: {family} task is missing its native reference_pairing block.",
                )
                continue
            _require(isinstance(pairing, Mapping), f"{record.get('record_id')}: reference_pairing must be an object.")
            pairing = dict(pairing)
            record_id = str(record.get("record_id") or "<missing>")
            family = str(pairing.get("task_family") or family)
            _require(family in PAIRED_TASK_FAMILIES, f"{record_id}: unsupported native paired task family {family!r}.")
            _require(record.get("phase3_task_family") == family, f"{record_id}: phase3_task_family does not match reference_pairing.")
            group_id = str(pairing.get("reference_group_id") or "").strip()
            _require(group_id, f"{record_id}: reference_group_id is missing.")
            previous_split = group_split.setdefault(group_id, split)
            _require(previous_split == split, f"Reference group {group_id!r} leaks between {previous_split} and {split}.")

            bundle_hash = str(pairing.get("reference_bundle_sha256") or "").lower()
            requirements_hash = str(pairing.get("requirements_sha256") or "").lower()
            _require(_valid_hash(bundle_hash), f"{record_id}: reference_bundle_sha256 is invalid.")
            _require(_valid_hash(requirements_hash), f"{record_id}: requirements_sha256 is invalid.")
            source_hashes_raw = pairing.get("source_image_sha256s")
            _require(isinstance(source_hashes_raw, list) and source_hashes_raw, f"{record_id}: source_image_sha256s is empty.")
            source_hashes = sorted(str(value).lower() for value in source_hashes_raw)
            _require(all(_valid_hash(value) for value in source_hashes), f"{record_id}: source image SHA-256 list is invalid.")
            _require(len(source_hashes) == len(set(source_hashes)), f"{record_id}: duplicate source image hashes are not allowed.")
            source_family_id = str(pairing.get("source_family_id") or "").strip()
            if family == "mechanical_component_assembly":
                _require(source_family_id,
                         f"{record_id}: mechanical task is missing its base source-family/assembly identifier.")
                previous_family_split = source_family_split.setdefault(source_family_id, split)
                _require(previous_family_split == split,
                         f"{record_id}: mechanical source family {source_family_id!r} leaks between {previous_family_split} and {split}.")
            bundle_prior_group = bundle_owner.setdefault(bundle_hash, group_id)
            _require(bundle_prior_group == group_id,
                     f"{record_id}: the same reference bundle is being counted as multiple distinct task groups.")
            for digest in source_hashes:
                prior_split_for_image = source_image_split.setdefault(digest, split)
                _require(prior_split_for_image == split,
                         f"{record_id}: source image {digest} leaks between {prior_split_for_image} and {split}.")
                prior_group_for_image = source_image_owner.setdefault(digest, group_id)
                _require(prior_group_for_image == group_id,
                         f"{record_id}: source image {digest} is reused across distinct reference groups.")

            visuals = record.get("visual_inputs") or []
            drawing_visuals = [item for item in visuals if item.get("kind") != "workspace_snapshot"]
            actual_source_hashes = sorted(
                str((item.get("artifact") or {}).get("sha256") or "").lower()
                for item in drawing_visuals
            )
            _require(actual_source_hashes == source_hashes, f"{record_id}: paired source image hashes do not match the actual model drawing inputs.")
            _require(
                all(str(item.get("sheet_id") or "").strip() for item in drawing_visuals),
                f"{record_id}: every drawing image must retain a non-empty source sheet_id.",
            )
            bundle_sheet_ids = [str(item.get("sheet_id") or "").strip() for item in drawing_visuals]
            _require(
                len(bundle_sheet_ids) == len(set(bundle_sheet_ids)),
                f"{record_id}: drawing source sheet IDs must be unique within a reference bundle.",
            )
            bundle_sheets = sorted(
                [
                    {
                        "sheet_id": str(item.get("sheet_id") or ""),
                        "kind": str(item.get("kind") or ""),
                        "discipline": str(item.get("discipline") or ""),
                        "level_id": item.get("level_id"),
                        "image_sha256": str((item.get("artifact") or {}).get("sha256") or "").lower(),
                    }
                    for item in drawing_visuals
                ],
                key=lambda item: item["sheet_id"],
            )
            actual_bundle_hash = _canonical_sha256({"sheets": bundle_sheets})
            _require(bundle_hash == actual_bundle_hash,
                     f"{record_id}: reference_bundle_sha256 does not fingerprint the actual source sheets.")
            requirements_payload = {
                "confirmed_specification": pairing.get("confirmed_specification"),
                "acceptance_requirements": pairing.get("acceptance_requirements"),
            }
            _require(isinstance(requirements_payload["confirmed_specification"], Mapping),
                     f"{record_id}: paired drawing task has no confirmed specification.")
            _require(isinstance(requirements_payload["acceptance_requirements"], list)
                     and requirements_payload["acceptance_requirements"],
                     f"{record_id}: paired drawing task has no explicit acceptance requirements.")
            actual_requirements_hash = _canonical_sha256(requirements_payload)
            _require(requirements_hash == actual_requirements_hash,
                     f"{record_id}: requirements_sha256 does not fingerprint the actual confirmed requirements.")
            kinds = Counter(str(item.get("kind") or "") for item in drawing_visuals)
            architectural_levels = {
                str(item.get("level_id") or "")
                for item in drawing_visuals
                if item.get("kind") == "architectural_floor_plan"
            }
            if family in {"architectural_building", "coordinated_mep_building"}:
                _require(
                    kinds["architectural_floor_plan"] >= 2 and len(architectural_levels) >= 2,
                    f"{record_id}: paired building task must include at least two distinct architectural floor levels.",
                )
            if family in {"architectural_building", "coordinated_mep_building"}:
                validation = record.get("validation") or {}
                architecture_checks = {
                    str(item.get("check_id") or ""): str(item.get("status") or "")
                    for item in validation.get("checks") or []
                    if isinstance(item, Mapping)
                }
                missing_architecture = sorted(ARCHITECTURE_CHECKS - set(architecture_checks))
                failed_architecture = sorted(
                    key for key in ARCHITECTURE_CHECKS
                    if architecture_checks.get(key) != "PASS"
                )
                _require(
                    not missing_architecture and not failed_architecture,
                    f"{record_id}: architectural reconstruction lacks passing wall/opening/topology checks; "
                    f"missing={missing_architecture}, not_passed={failed_architecture}.",
                )
            if family == "coordinated_mep_building":
                for required_kind in ("electrical_plan", "mechanical_plan", "plumbing_plan"):
                    for level_id in architectural_levels:
                        matching_sheets = [
                            item for item in drawing_visuals
                            if item.get("kind") == required_kind
                            and str(item.get("level_id") or "") == level_id
                        ]
                        _require(
                            matching_sheets,
                            f"{record_id}: same-building MEP bundle is missing {required_kind} for level {level_id!r}.",
                        )
                same_building_id = str(pairing.get("same_building_id") or "").strip()
                _require(same_building_id,
                         f"{record_id}: coordinated MEP pairing is missing same_building_id.")
                building_id_in_spec = str(
                    (pairing.get("confirmed_specification") or {}).get("building_id") or ""
                ).strip()
                _require(building_id_in_spec == same_building_id,
                         f"{record_id}: MEP sheets are not tied to the same building ID in the confirmed specification.")
                validation = record.get("validation") or {}
                checks = {
                    str(item.get("check_id") or ""): str(item.get("status") or "")
                    for item in validation.get("checks") or []
                    if isinstance(item, Mapping)
                }
                required_checks = {
                    "electrical_plan_is_separate_and_matches_same_building_levels",
                    "hvac_mechanical_services_plan_is_separate_and_matches_same_building_levels",
                    "plumbing_plan_is_separate_and_matches_same_building_levels",
                    "electrical_devices_routes_and_circuit_references_are_connected_where_native_system_support_exists",
                    "hvac_equipment_supply_return_exhaust_and_terminals_are_connected_where_native_system_support_exists",
                    "plumbing_fixtures_and_pipe_networks_are_connected_where_native_system_support_exists",
                    "mep_risers_connect_the_correct_levels",
                    "mep_routes_are_checked_against_rooms_shafts_stairs_slabs_voids_and_structure",
                }
                missing_checks = sorted(required_checks - set(checks))
                failed_checks = sorted(key for key in required_checks if checks.get(key) != "PASS")
                _require(not missing_checks and not failed_checks,
                         f"{record_id}: coordinated MEP task lacks passing same-building/native-system checks; "
                         f"missing={missing_checks}, not_passed={failed_checks}.")

            required_hosts_for_family = FAMILY_HOSTS[family]
            host = str(record.get("allocation_bucket") or "")
            _require(host in required_hosts_for_family,
                     f"{record_id}: unsupported host for {family}; expected {list(required_hosts_for_family)}.")
            _require(pairing.get("host_id") == host, f"{record_id}: pairing host_id differs from the live host allocation.")
            _require(set(pairing.get("required_hosts") or []) == set(required_hosts_for_family),
                     f"{record_id}: required_hosts do not match the required native hosts for {family}.")
            if family == "mechanical_component_assembly":
                _require(
                    kinds["detail"] + kinds["mechanical_plan"] >= 1,
                    f"{record_id}: mechanical component reference requires a dimensioned detail/mechanical drawing image.",
                )
                specification = pairing.get("confirmed_specification") or {}
                _require(bool(specification.get("mechanical_part_or_assembly_id")),
                         f"{record_id}: mechanical task lacks a confirmed part/assembly identifier.")
                mechanical_checks = {
                    str(item.get("check_id") or ""): str(item.get("status") or "")
                    for item in (record.get("validation") or {}).get("checks") or []
                    if isinstance(item, Mapping)
                }
                required_mechanical_checks = {
                    "dimensioned_geometry_matches_reference",
                    "orthographic_views_and_datums_are_consistent",
                    "native_geometry_or_feature_structure_is_valid",
                }
                missing_mechanical = sorted(required_mechanical_checks - set(mechanical_checks))
                failed_mechanical = sorted(
                    key for key in required_mechanical_checks if mechanical_checks.get(key) != "PASS"
                )
                _require(
                    not missing_mechanical and not failed_mechanical,
                    f"{record_id}: mechanical native reconstruction checks did not pass; "
                    f"missing={missing_mechanical}, not_passed={failed_mechanical}.",
                )
            _require(pairing.get("created_with_host_native_tools") is True,
                     f"{record_id}: output was not confirmed as created with its host-native tools.")
            _require(pairing.get("imported_from_other_host_output") is False,
                     f"{record_id}: another host's completed output cannot be used as this reconstruction.")
            output_hash = str(pairing.get("host_native_output_sha256") or "").lower()
            _require(_valid_hash(output_hash), f"{record_id}: host_native_output_sha256 is invalid.")
            saved_file = ((record.get("round_trip") or {}).get("saved_file") or {})
            _require(str(saved_file.get("sha256") or "").lower() == output_hash,
                     f"{record_id}: native output hash does not match the saved native project receipt.")
            native_format = str(pairing.get("native_project_format") or "").strip()
            _require(native_format, f"{record_id}: native_project_format is missing.")
            ui_catalogue = record.get("native_ui_catalogue") or {}
            app_version = str(pairing.get("host_application_version") or "").strip()
            _require(app_version and app_version == str(ui_catalogue.get("application_version") or ""),
                     f"{record_id}: host application version does not match its live native UI catalogue.")
            capture = ui_catalogue.get("ui_capture") or {}
            _require(capture.get("process_id") is not None,
                     f"{record_id}: paired native UI capture has no active host process ID.")
            lineage_id = str(record.get("project_lineage_id") or "").strip()
            _require(lineage_id, f"{record_id}: project_lineage_id is missing.")

            group = groups.setdefault(group_id, {
                "task_family": family,
                "reference_bundle_sha256": bundle_hash,
                "source_image_sha256s": source_hashes,
                "requirements_sha256": requirements_hash,
                "same_building_id": str(pairing.get("same_building_id") or ""),
                "source_family_id": source_family_id,
                "host_records": {},
            })
            _require(group["task_family"] == family, f"{record_id}: task family differs inside one reference group.")
            _require(group["reference_bundle_sha256"] == bundle_hash, f"{record_id}: reference bundle hash differs across hosts.")
            _require(group["source_image_sha256s"] == source_hashes, f"{record_id}: source drawing hashes differ across hosts.")
            _require(group["requirements_sha256"] == requirements_hash, f"{record_id}: confirmed requirements differ across hosts.")
            _require(group["same_building_id"] == str(pairing.get("same_building_id") or ""),
                     f"{record_id}: same_building_id differs across hosts.")
            _require(group["source_family_id"] == source_family_id,
                     f"{record_id}: source family identifier differs across host records.")
            _require(host not in group["host_records"], f"{record_id}: duplicate {host} replay for reference group {group_id}.")
            group["host_records"][host] = {
                "output_sha256": output_hash,
                "native_project_format": native_format,
                "project_lineage_id": lineage_id,
            }
            paired_records += 1

        for group_id, group in groups.items():
            hosts = set(group["host_records"])
            expected_group_hosts = set(FAMILY_HOSTS[group["task_family"]])
            _require(hosts == expected_group_hosts,
                     f"Reference group {group_id!r} is incomplete: expected {sorted(expected_group_hosts)}, got {sorted(hosts)}.")
            output_hashes = [item["output_sha256"] for item in group["host_records"].values()]
            native_formats = [item["native_project_format"] for item in group["host_records"].values()]
            lineages = [item["project_lineage_id"] for item in group["host_records"].values()]
            expected_host_count = len(expected_group_hosts)
            _require(len(set(output_hashes)) == expected_host_count,
                     f"Reference group {group_id!r} reuses a native output across hosts.")
            _require(len(set(lineages)) == expected_host_count,
                     f"Reference group {group_id!r} reuses a project lineage across hosts.")
            _require(len(set(native_formats)) == expected_host_count,
                     f"Reference group {group_id!r} does not have distinct host-native project formats.")
            family_counts[group["task_family"]] += 1

        summaries[split] = {
            "paired_reference_group_count": len(groups),
            "paired_record_count": paired_records,
            "groups_by_family": dict(family_counts),
        }

    return {
        "status": "PASS",
        "required_hosts": list(HOSTS),
        "required_hosts_by_family": {family: list(hosts) for family, hosts in FAMILY_HOSTS.items()},
        "splits": summaries,
    }
