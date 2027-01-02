"""Fail-closed MEP network topology and cross-discipline riser clearance checks.

This is a geometry/topology coordination contract. It does not size services,
select normative separation distances, create native fittings, or prove a whole
host-model clash-free state. Clearance values and their design basis must be
explicitly supplied by the project team.
"""
from __future__ import annotations

import math
from itertools import combinations
from typing import Any, Mapping, Sequence


class MEPNetworkCoordinationError(ValueError):
    """The proposed MEP network or coordination criteria are incomplete."""


_SUPPORTED_SERVICES = {"electrical", "mechanical", "plumbing"}
_FITTING_DEGREES = {
    "terminal": 1,
    "union": 2,
    "elbow": 2,
    "tee": 3,
    "cross": 4,
}


def _number(value: Any, label: str, *, minimum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MEPNetworkCoordinationError(f"{label} must be a finite number.")
    result = float(value)
    if not math.isfinite(result) or (minimum is not None and result < minimum):
        requirement = "finite" if minimum is None else f"finite and at least {minimum:g}"
        raise MEPNetworkCoordinationError(f"{label} must be {requirement}.")
    return result


def validate_mep_network_topology(
    routes: Sequence[Mapping[str, Any]],
    junctions: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Validate route-node incidence and the fitting required at every junction."""
    if not isinstance(routes, Sequence) or isinstance(routes, (str, bytes)) or not routes:
        raise MEPNetworkCoordinationError("At least one network route is required.")
    if not isinstance(junctions, Sequence) or isinstance(junctions, (str, bytes)) or not junctions:
        raise MEPNetworkCoordinationError("Every network endpoint must be represented by an explicit junction.")

    route_by_id: dict[str, Mapping[str, Any]] = {}
    incidence: dict[str, list[tuple[str, str]]] = {}
    for index, route in enumerate(routes):
        if not isinstance(route, Mapping):
            raise MEPNetworkCoordinationError(f"routes[{index}] must be an object.")
        route_id = str(route.get("route_id", "")).strip()
        service = str(route.get("service", "")).strip().casefold()
        system_id = str(route.get("system_id", "")).strip()
        start_node = str(route.get("from_node_id", "")).strip()
        end_node = str(route.get("to_node_id", "")).strip()
        if not route_id or route_id in route_by_id:
            raise MEPNetworkCoordinationError("Network route IDs must be unique and non-empty.")
        if service not in _SUPPORTED_SERVICES or not system_id:
            raise MEPNetworkCoordinationError(f"Network route '{route_id}' requires a supported service and system_id.")
        if not start_node or not end_node or start_node == end_node:
            raise MEPNetworkCoordinationError(f"Network route '{route_id}' requires two distinct junction node IDs.")
        route_by_id[route_id] = route
        incidence.setdefault(start_node, []).append((route_id, "start"))
        incidence.setdefault(end_node, []).append((route_id, "end"))

    junction_by_node: dict[str, Mapping[str, Any]] = {}
    for index, junction in enumerate(junctions):
        if not isinstance(junction, Mapping):
            raise MEPNetworkCoordinationError(f"junctions[{index}] must be an object.")
        node_id = str(junction.get("node_id", "")).strip()
        fitting = str(junction.get("fitting_type", "")).strip().casefold()
        source_reference = str(junction.get("source_reference", "")).strip()
        native_fitting_reference = str(junction.get("native_fitting_reference", "")).strip()
        if not node_id or node_id in junction_by_node:
            raise MEPNetworkCoordinationError("Junction node IDs must be unique and non-empty.")
        if fitting not in _FITTING_DEGREES:
            raise MEPNetworkCoordinationError(f"Junction '{node_id}' has an unsupported or missing fitting_type.")
        if not source_reference:
            raise MEPNetworkCoordinationError(f"Junction '{node_id}' requires a source_reference.")
        degree = len(incidence.get(node_id, []))
        if degree != _FITTING_DEGREES[fitting]:
            raise MEPNetworkCoordinationError(
                f"Junction '{node_id}' has degree {degree}, but fitting '{fitting}' requires "
                f"degree {_FITTING_DEGREES[fitting]}."
            )
        if fitting != "terminal" and not native_fitting_reference:
            raise MEPNetworkCoordinationError(
                f"Junction '{node_id}' requires a host-discovered native fitting reference before execution."
            )
        connected_routes = [route_by_id[route_id] for route_id, _ in incidence.get(node_id, [])]
        services = {str(route.get("service", "")).casefold() for route in connected_routes}
        systems = {str(route.get("system_id", "")) for route in connected_routes}
        if len(services) != 1 or len(systems) != 1:
            raise MEPNetworkCoordinationError(
                f"Junction '{node_id}' mixes service disciplines or system identities without a verified transition."
            )
        declared_service = str(junction.get("service", "")).casefold()
        declared_system = str(junction.get("system_id", ""))
        if declared_service != next(iter(services)) or declared_system != next(iter(systems)):
            raise MEPNetworkCoordinationError(
                f"Junction '{node_id}' service/system declaration does not match its incident routes."
            )
        junction_by_node[node_id] = junction

    missing_nodes = sorted(set(incidence) - set(junction_by_node))
    orphan_nodes = sorted(set(junction_by_node) - set(incidence))
    if missing_nodes:
        raise MEPNetworkCoordinationError("Missing junction records for: " + ", ".join(missing_nodes) + ".")
    if orphan_nodes:
        raise MEPNetworkCoordinationError("Junction records have no incident routes: " + ", ".join(orphan_nodes) + ".")

    counts = {kind: 0 for kind in _FITTING_DEGREES}
    for junction in junction_by_node.values():
        counts[str(junction["fitting_type"]).casefold()] += 1
    return {
        "schema_version": "1.0.0",
        "status": "topology_validated",
        "route_count": len(route_by_id),
        "junction_count": len(junction_by_node),
        "fitting_counts": counts,
        "service_systems": sorted({
            str(route["service"]).casefold() + ":" + str(route["system_id"])
            for route in route_by_id.values()
        }),
        "native_fitting_creation_performed": False,
        "native_network_readback_performed": False,
        "full_building_network_graph_verified": False,
    }


def _route_bounds(route: Mapping[str, Any], index: int) -> tuple[list[float], list[float]]:
    start = route.get("start_point_mm")
    end = route.get("end_point_mm")
    if not isinstance(start, (list, tuple)) or len(start) != 3 or not isinstance(end, (list, tuple)) or len(end) != 3:
        raise MEPNetworkCoordinationError(f"routes[{index}] requires 3D start_point_mm and end_point_mm.")
    a = [_number(v, f"routes[{index}].start_point_mm") for v in start]
    b = [_number(v, f"routes[{index}].end_point_mm") for v in end]
    if math.hypot(a[0] - b[0], a[1] - b[1]) > 5.0 or b[2] <= a[2]:
        raise MEPNetworkCoordinationError(f"routes[{index}] must be an ascending vertical riser for this clearance check.")
    width = _number(route.get("profile_width_mm"), f"routes[{index}].profile_width_mm", minimum=0.001)
    depth = _number(route.get("profile_depth_mm"), f"routes[{index}].profile_depth_mm", minimum=0.001)
    half_w, half_d = width / 2.0, depth / 2.0
    return (
        [min(a[0], b[0]) - half_w, min(a[1], b[1]) - half_d, a[2]],
        [max(a[0], b[0]) + half_w, max(a[1], b[1]) + half_d, b[2]],
    )


def validate_mep_cross_discipline_clearances(
    routes: Sequence[Mapping[str, Any]],
    clearance_rules: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Check submitted vertical-riser envelopes using explicit project clearance rules."""
    if not isinstance(routes, Sequence) or isinstance(routes, (str, bytes)) or len(routes) < 2:
        raise MEPNetworkCoordinationError("At least two MEP risers are required for cross-discipline clearance checking.")
    if not isinstance(clearance_rules, Sequence) or isinstance(clearance_rules, (str, bytes)):
        raise MEPNetworkCoordinationError("clearance_rules must be an explicit sequence.")

    rules: dict[tuple[str, str], Mapping[str, Any]] = {}
    for index, rule in enumerate(clearance_rules):
        if not isinstance(rule, Mapping):
            raise MEPNetworkCoordinationError(f"clearance_rules[{index}] must be an object.")
        a = str(rule.get("service_a", "")).casefold()
        b = str(rule.get("service_b", "")).casefold()
        pair = tuple(sorted((a, b)))
        if a not in _SUPPORTED_SERVICES or b not in _SUPPORTED_SERVICES or a == b:
            raise MEPNetworkCoordinationError("Each clearance rule must name two different supported service disciplines.")
        if pair in rules:
            raise MEPNetworkCoordinationError("Duplicate cross-discipline clearance rule for " + " / ".join(pair) + ".")
        minimum = _number(rule.get("minimum_clearance_mm"), f"clearance_rules[{index}].minimum_clearance_mm")
        if minimum <= 0 or minimum > 5000:
            raise MEPNetworkCoordinationError("minimum_clearance_mm must be greater than 0 and no more than 5000 mm.")
        if not str(rule.get("design_basis", "")).strip() or not str(rule.get("source_reference", "")).strip():
            raise MEPNetworkCoordinationError("Every clearance rule requires a design_basis and source_reference.")
        rules[pair] = rule

    normalized = []
    ids = set()
    services = set()
    for index, route in enumerate(routes):
        if not isinstance(route, Mapping):
            raise MEPNetworkCoordinationError(f"routes[{index}] must be an object.")
        route_id = str(route.get("route_id", "")).strip()
        service = str(route.get("service", "")).casefold()
        if not route_id or route_id in ids or service not in _SUPPORTED_SERVICES:
            raise MEPNetworkCoordinationError("Clearance routes require unique IDs and supported services.")
        ids.add(route_id)
        services.add(service)
        low, high = _route_bounds(route, index)
        normalized.append((route_id, service, low, high))

    required_pairs = {
        tuple(sorted(pair)) for pair in combinations(sorted(services), 2)
    }
    missing = sorted(required_pairs - set(rules))
    if missing:
        raise MEPNetworkCoordinationError(
            "Missing explicit clearance rules for: " + ", ".join(" / ".join(pair) for pair in missing) + "."
        )

    comparisons = []
    for first, second in combinations(normalized, 2):
        first_id, first_service, first_low, first_high = first
        second_id, second_service, second_low, second_high = second
        if first_service == second_service:
            continue
        pair = tuple(sorted((first_service, second_service)))
        rule = rules[pair]
        axis_gaps = [
            max(0.0, first_low[axis] - second_high[axis], second_low[axis] - first_high[axis])
            for axis in range(3)
        ]
        actual = math.sqrt(sum(gap * gap for gap in axis_gaps))
        required = float(rule["minimum_clearance_mm"])
        passed = actual + 1e-6 >= required
        comparisons.append({
            "route_a": first_id,
            "route_b": second_id,
            "service_pair": list(pair),
            "minimum_clearance_mm": required,
            "measured_envelope_gap_mm": round(actual, 3),
            "clearance_satisfied": passed,
            "design_basis": str(rule["design_basis"]),
            "source_reference": str(rule["source_reference"]),
        })

    failed = [item for item in comparisons if not item["clearance_satisfied"]]
    if failed:
        labels = [item["route_a"] + " / " + item["route_b"] for item in failed]
        raise MEPNetworkCoordinationError(
            "Cross-discipline MEP riser envelope clashes or insufficient clearances: " + ", ".join(labels) + "."
        )
    return {
        "schema_version": "1.0.0",
        "status": "submitted_riser_clearances_verified",
        "route_count": len(normalized),
        "comparison_count": len(comparisons),
        "comparisons": comparisons,
        "clearance_rules_used": len(rules),
        "whole_building_clash_detection_performed": False,
        "native_host_clash_detection_performed": False,
    }
