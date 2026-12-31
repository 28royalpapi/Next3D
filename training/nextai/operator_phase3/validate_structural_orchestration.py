"""Validate source-grounded structural request records for NextAI Phase 3.

These records teach structural recognition and external-calculation request preparation.
They are not local structural calculations, provider submissions, approvals or CAD actions.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SCHEMA_PATH = HERE / "structural_calculation_request.v3.schema.json"
CODE_PROFILES_PATH = HERE / "structural_code_profiles.v1.json"

REQUIRED_INPUTS = {
    "global_frame": {"grids", "storey_heights", "structural_system", "support_conditions", "load_cases", "load_combinations", "materials", "lateral_actions"},
    "slab": {"slab_role", "clear_spans_x_y", "support_edges", "continuity", "openings", "dead_loads", "live_loads", "load_combinations", "concrete_grade", "reinforcement_grade"},
    "beam": {"span_mm", "section_geometry", "support_conditions", "tributary_loads", "load_combinations", "concrete_grade", "reinforcement_grade"},
    "roof_member": {"member_geometry", "material_specification", "support_conditions", "connection_conditions", "load_cases", "load_combinations"},
    "column": {"storey_height_mm", "unbraced_length_mm", "section_geometry", "end_restraints", "axial_loads", "moment_x", "moment_y", "load_combinations", "concrete_grade", "reinforcement_grade"},
    "foundation": {"support_reactions", "ground_model", "groundwater", "foundation_level", "foundation_type", "settlement_criteria", "geotechnical_report", "load_combinations"},
    "stair": {"rise_mm", "going_mm", "flight_width_mm", "landing_geometry", "support_conditions", "loads", "materials"},
    "retaining_wall": {"retained_height_mm", "soil_parameters", "groundwater", "surcharge_loads", "drainage", "support_conditions", "foundation_geometry"},
    "structural_wall": {"wall_height_mm", "wall_length_mm", "wall_thickness_mm", "support_conditions", "axial_loads", "lateral_actions", "load_combinations", "materials"},
    "bracing": {"member_geometry", "connection_conditions", "support_conditions", "lateral_actions", "load_combinations", "materials"},
}

REQUIRED_OUTPUTS = {
    "global_frame": {"analysis model and load path", "unit-bearing member actions/checks", "drift/stability checks", "member schedules and detailing"},
    "slab": {"unit-bearing flexural/shear effects and design checks", "reinforcement by required face and direction", "bar diameter/spacing/cover/anchorage/development/laps", "sections and bar schedule"},
    "beam": {"unit-bearing flexure/shear/torsion checks as applicable", "top/bottom longitudinal bars", "stirrups or shear links", "anchorage/development and beam schedule"},
    "roof_member": {"unit-bearing member resistance and stability checks", "deflection/serviceability checks", "connection/joint design and detailing", "member schedule and fabrication/erection details"},
    "column": {"unit-bearing axial/biaxial moment checks", "longitudinal bars", "ties/links and spacing", "splice/lap zones and column schedule"},
    "foundation": {"bearing and settlement checks", "stability checks as applicable", "foundation reinforcement and sections"},
    "stair": {"flight/landing design checks", "reinforcement or member schedule", "sections and anchorage"},
    "retaining_wall": {"earth/water/surcharge pressure basis", "sliding/overturning/bearing checks", "stem/base reinforcement and drainage details"},
    "structural_wall": {"axial/flexural/shear checks", "vertical/horizontal reinforcement", "boundary/detailing requirements"},
    "bracing": {"member force and stability checks", "connection design outputs", "member and connection schedule"},
}

SLAB_TYPES = {"ground_bearing_slab", "suspended_floor_slab", "roof_slab"}
SLAB_SCHEDULE_KEYS = {
    "ground_bearing_slab": "ground_bearing_slab_ids",
    "suspended_floor_slab": "suspended_floor_slab_ids",
    "roof_slab": "roof_slab_ids",
}
SCOPE_TO_TYPES = {
    "global_frame": {"beam", "column", "structural_wall", "bracing", "ground_bearing_slab", "suspended_floor_slab", "roof_slab", "foundation"},
    "slab": SLAB_TYPES,
    "beam": {"beam"},
    "roof_member": {"roof_truss", "rafter", "purlin", "roof_bracing"},
    "column": {"column"},
    "foundation": {"foundation"},
    "stair": {"stair"},
    "retaining_wall": {"retaining_wall"},
    "structural_wall": {"structural_wall"},
    "bracing": {"bracing"},
}

def _fail(message: str) -> None:
    raise ValueError(message)

def _normalise_text(value: Any) -> str:
    return str(value or "").strip()

def _load_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read structural orchestration contract {path.name}: {exc}") from exc

def validate_structural_calculation_request(
    request: dict[str, Any],
    *,
    record: dict[str, Any] | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Validate schema, source pairing, slab roles, member input/output and code gates."""
    try:
        from jsonschema import Draft202012Validator
    except ImportError as exc:
        raise ValueError("jsonschema is required for structural request validation") from exc

    base = (root or HERE).resolve()
    schema = _load_json(base / SCHEMA_PATH.name)
    Draft202012Validator.check_schema(schema)
    schema_errors = sorted(
        Draft202012Validator(schema).iter_errors(request),
        key=lambda error: list(error.path),
    )
    if schema_errors:
        _fail("structural request schema failed: " + "; ".join(error.message for error in schema_errors[:8]))

    profiles_doc = _load_json(base / CODE_PROFILES_PATH.name)
    profiles = {item["id"]: item for item in profiles_doc.get("profiles", [])}
    project = request["project_context"]
    source = request["source_model_context"]
    basis = request["design_basis"]
    load_basis = request["load_basis"]
    site = request["site_context"]
    provider = request["external_provider"]
    missing = set(request["missing_inputs"])
    questions = list(request["clarification_questions"])

    source_images: dict[str, dict[str, Any]] = {}
    if record is not None:
        if source["native_host"] != record.get("host"):
            _fail("source_model_context.native_host differs from the paired record host")
        group = record.get("reference_group") or {}
        if source["drawing_bundle_sha256"] != group.get("source_bundle_sha256"):
            _fail("drawing_bundle_sha256 differs from the paired immutable source bundle")
        source_images = {
            item["sheet_id"]: item
            for item in record.get("reference_images", [])
        }
        if set(source["source_sheet_ids"]) != set(source_images):
            _fail("source_sheet_ids must exactly match the paired reference-image sheet IDs")

    storeys_above_ground = project["storeys_above_ground"]
    occupied_floor_ids = project["occupied_floor_level_ids"]
    if project["storey_count"] != storeys_above_ground + 1:
        _fail("storey_count must equal storeys_above_ground + 1 occupied levels")
    if len(occupied_floor_ids) != project["storey_count"]:
        _fail("occupied_floor_level_ids count must match storey_count")
    if len(set(occupied_floor_ids)) != len(occupied_floor_ids):
        _fail("occupied_floor_level_ids must be unique")
    if not set(occupied_floor_ids).issubset(set(source["level_ids"])):
        _fail("occupied_floor_level_ids must refer to source-backed native model levels")
    if project["building_type"] in {"bungalow", "single_storey"} and (
        project["storey_count"] != 1 or storeys_above_ground != 0
    ):
        _fail("bungalow/single_storey must have one occupied ground level and zero upper storeys")
    if project["building_type"] == "multi_storey_residential" and storeys_above_ground < 1:
        _fail("multi_storey_residential must identify at least one storey above ground")
    if project["building_type"] == "multi_storey_residential" and project["storey_count"] < 2:
        _fail("multi_storey_residential must have at least two storeys")

    level_ids = set(source["level_ids"])
    if len(level_ids) != len(source["level_ids"]):
        _fail("source_model_context.level_ids must be unique")
    elements: dict[str, dict[str, Any]] = {}
    for item in request["element_inventory"]:
        element_id = item["element_id"]
        if element_id in elements:
            _fail("duplicate structural element_id: " + element_id)
        if item["level_id"] not in level_ids:
            _fail(element_id + ": level_id is not present in source_model_context")
        if record is not None:
            evidence = item["source_evidence"]
            image = source_images.get(evidence["sheet_id"])
            if image is None:
                _fail(element_id + ": source sheet is absent from the paired image bundle")
            if evidence["drawing_id"] != image["drawing_id"] or evidence["image_sha256"] != image["sha256"]:
                _fail(element_id + ": drawing/image SHA-256 does not match the paired source image")
        if item["element_type"]=="column":
            identity=item.get("column_identification")
            if not isinstance(identity,dict):
                _fail(element_id+": column_identification is mandatory for drawing-based column design")
            if item["identification_status"]!="confirmed_from_source":
                _fail(element_id+": column identity must be confirmed from a source drawing before design")
            if identity["column_mark"]!=str(item["source_evidence"].get("member_mark") or ""):
                _fail(element_id+": column_mark must match the source drawing member mark")
            if identity["bottom_level_id"]!=item["level_id"]:
                _fail(element_id+": column bottom_level_id must match the inventory level")
            if identity["bottom_level_id"] not in level_ids or identity["top_level_id"] not in level_ids:
                _fail(element_id+": column top and bottom levels must exist in the source model")
            height=float(identity["top_elevation_mm"])-float(identity["bottom_elevation_mm"])
            if height<=0 or abs(height-float(identity["storey_height_mm"]))>1.0:
                _fail(element_id+": column storey_height_mm must reconcile to source elevations")
            if identity["section_shape"]!="rectangular" or min(float(identity["section_width_mm"]),float(identity["section_depth_mm"]))<=0:
                _fail(element_id+": only positive rectangular source-identified column sections are currently supported")
            grids=set(source.get("grid_ids") or [])
            grid_reference=str(identity["grid_reference"]).strip()
            grid_axes=[
                token.strip()
                for token in grid_reference.replace("-", "/").replace(":", "/").split("/")
                if token.strip()
            ]
            grid_reference_is_source_bound=(
                grid_reference in grids
                or (len(grid_axes)>=2 and all(axis in grids for axis in grid_axes))
            )
            if not grid_reference or (grids and not grid_reference_is_source_bound):
                _fail(element_id+": column grid reference is blank or absent from source model grids")
            if identity["bracing_class_x"]=="requires_clarification" or identity["bracing_class_y"]=="requires_clarification":
                _fail(element_id+": resolve lateral bracing evidence in both axes before design")
            for key in ("plan_source_sheet_id","section_source_sheet_id","bracing_source_sheet_id_x","bracing_source_sheet_id_y"):
                if identity[key] not in set(source["source_sheet_ids"]):
                    _fail(element_id+": column drawing reference is not part of the source drawing bundle: "+key)
            for key in ("base_support_reference","top_support_reference","section_reference"):
                if not str(identity[key]).strip():
                    _fail(element_id+": column source/support reference cannot be blank: "+key)

        if item["element_type"] in SLAB_TYPES:
            slab_family = item.get("slab_system_type")
            selection_basis = item.get("slab_system_selection_basis")
            if slab_family not in {"solid", "flat", "waffle", "ribbed"}:
                _fail(element_id + ": slab_system_type must be explicitly identified as solid, flat, waffle or ribbed.")
            if selection_basis not in {"confirmed_from_source", "user_selected"}:
                _fail(element_id + ": slab system is unresolved; ask the user to select the slab family or obtain source evidence.")
            if selection_basis == "confirmed_from_source" and item["identification_status"] != "confirmed_from_source":
                _fail(element_id + ": a source-derived slab family requires confirmed_from_source element identification.")
        elements[element_id] = item

    for item in request["element_inventory"]:
        for support_id in item["support_element_ids"]:
            if support_id not in elements and support_id != "ground":
                _fail(item["element_id"] + ": support_element_id is not in the structural inventory")

    slab_schedule = request["slab_schedule"]
    scheduled_slabs: set[str] = set()
    for element_type, key in SLAB_SCHEDULE_KEYS.items():
        for element_id in slab_schedule[key]:
            if element_id in scheduled_slabs:
                _fail("a slab cannot be counted in more than one structural slab role")
            element = elements.get(element_id)
            if element is None or element["element_type"] != element_type:
                _fail(key + " contains an element not classified as " + element_type)
            scheduled_slabs.add(element_id)
    identified_slabs = {
        element_id for element_id, item in elements.items()
        if item["element_type"] in SLAB_TYPES
    }
    if scheduled_slabs != identified_slabs:
        _fail("every identified structural slab must appear in exactly one explicit slab_schedule role")
    if set(slab_schedule["ceiling_surface_ids"]) & set(elements):
        _fail("ceiling surfaces are not structural slab elements and must not appear in element_inventory")
    if slab_schedule["ceiling_is_structural_slab"] is not False:
        _fail("ceiling_is_structural_slab must be false")
    if storeys_above_ground > 0:
        for level_id in occupied_floor_ids[1:]:
            elevated_slabs = [
                element_id for element_id in slab_schedule["suspended_floor_slab_ids"]
                if elements[element_id]["level_id"] == level_id
            ]
            if not elevated_slabs:
                _fail(
                    "each occupied floor above ground must have a source-confirmed suspended floor slab "
                    "at level " + level_id
                )
    elif slab_schedule["suspended_floor_slab_ids"]:
        _fail("a bungalow must not invent an intermediate suspended floor slab")

    # A roof is a structural system in its own right. It must not disappear into
    # a ceiling plane, nor be assumed to be a concrete roof slab.
    roof = request["roof_system"]
    if roof["identification_status"] != "confirmed_from_source":
        _fail("roof system must be identified from source sheets before structural planning")
    if roof["system_type"] == "unknown":
        _fail("unknown roof system blocks structural planning")
    if roof["roof_level_id"] not in set(source["level_ids"]):
        _fail("roof_level_id must refer to a source-backed native model level")
    if not set(roof["source_sheet_ids"]).issubset(set(source["source_sheet_ids"])):
        _fail("roof-system source sheets are not in the source model drawing bundle")
    roof_members = set(roof["member_ids"])
    if not roof_members.issubset(set(elements)):
        _fail("roof-system member IDs must exist in the source structural element inventory")
    if any(elements[element_id]["level_id"] != roof["roof_level_id"] for element_id in roof_members):
        _fail("roof-system members must be assigned to the identified roof level")
    calculated_member_ids = {
        element_id for calculation in request["requested_calculations"]
        for element_id in calculation["element_ids"]
    }
    if not roof_members.issubset(calculated_member_ids):
        _fail("every identified roof-system member must be included in an external calculation request")

    roof_type = roof["system_type"]
    roof_slab_ids = set(slab_schedule["roof_slab_ids"])
    roof_element_types = {elements[element_id]["element_type"] for element_id in roof_members}
    expected_roof_sheets = {
        "reinforced_concrete_roof_slab": {"structural_roof_slab_plan"},
        "reinforced_concrete_beam_roof": {"structural_roof_framing_plan"},
        "steel_truss": {"structural_roof_framing_plan"},
        "timber_truss": {"structural_roof_framing_plan"},
        "steel_rafter_system": {"structural_roof_framing_plan"},
        "timber_rafter_system": {"structural_roof_framing_plan"},
        "hybrid_roof": {"structural_roof_slab_plan", "structural_roof_framing_plan"},
        "other_source_defined": set(roof["source_sheet_types"]),
    }.get(roof_type)
    if expected_roof_sheets is None:
        _fail("roof system type is unsupported or unresolved: " + roof_type)
    if not expected_roof_sheets.issubset(set(roof["source_sheet_types"])):
        _fail("roof-system drawing sheets do not match the identified structural roof type")
    for roof_member_id in roof_members:
        member_type = elements[roof_member_id]["element_type"]
        expected_scope = "beam" if member_type == "beam" else "roof_member"
        matching_scopes = {
            calculation["scope"]
            for calculation in request["requested_calculations"]
            if roof_member_id in calculation["element_ids"]
        }
        if expected_scope not in matching_scopes:
            _fail(
                "roof member " + roof_member_id + " must have an external calculation under scope "
                + expected_scope
            )

    if roof_type == "reinforced_concrete_roof_slab":
        if not roof_slab_ids or roof_members != roof_slab_ids or roof_element_types != {"roof_slab"}:
            _fail("reinforced concrete roof-slab system must map exactly to the explicit roof_slab_ids")
    elif roof_type == "reinforced_concrete_beam_roof":
        if roof_slab_ids or roof_element_types != {"beam"}:
            _fail("reinforced concrete beam roof must use source-confirmed beam members, not a guessed roof slab")
    elif roof_type in {"steel_truss", "timber_truss"}:
        if roof_slab_ids or not roof_element_types.issubset({"roof_truss", "purlin", "roof_bracing", "beam"}):
            _fail("trussed roof must map to source-confirmed truss, purlin, bracing or supporting beam members")
        if not ({"roof_truss"} & roof_element_types):
            _fail("trussed roof requires at least one source-confirmed truss member")
    elif roof_type in {"steel_rafter_system", "timber_rafter_system"}:
        if roof_slab_ids or not roof_element_types.issubset({"rafter", "purlin", "roof_bracing", "beam"}):
            _fail("rafter roof must map to source-confirmed rafter, purlin, bracing or supporting beam members")
        if "rafter" not in roof_element_types:
            _fail("rafter roof requires at least one source-confirmed rafter member")
    elif roof_type == "hybrid_roof":
        if not roof_slab_ids or not roof_slab_ids.issubset(roof_members):
            _fail("hybrid roof must explicitly include its reinforced concrete roof slab members")
        if not (roof_element_types & {"roof_truss", "rafter", "purlin", "roof_bracing", "beam"}):
            _fail("hybrid roof must also include its framed roof members")
    elif roof_type == "other_source_defined":
        if not roof_element_types.issubset({"other", "beam", "roof_truss", "rafter", "purlin", "roof_bracing"}):
            _fail("other source-defined roof contains an unsupported member classification")

    code_profile_id = basis.get("code_profile_id")
    if basis["status"] == "selected":
        if not code_profile_id or code_profile_id not in profiles:
            _fail("selected design code profile is absent from the versioned registry")
        profile = profiles[code_profile_id]
        if basis.get("standard_title") != profile.get("standard_title"):
            _fail("selected standard_title differs from the code-profile registry")
        if basis.get("edition") != profile.get("edition"):
            _fail("selected edition differs from the code-profile registry")
        if profile.get("national_annex_required") and not basis.get("national_annex_id"):
            _fail("selected code profile requires its applicable National Annex")
        if profile.get("required_project_authority_reference") and not basis.get("project_specification_reference"):
            _fail("selected local/project code profile requires a source-backed project or authority reference")
        if profile.get("legacy_only") and not basis.get("legacy_project_justification"):
            _fail("withdrawn legacy standard requires an explicit legacy_project_justification")
        jurisdictions = [str(value).lower() for value in profile.get("jurisdiction", [])]
        if jurisdictions and basis["jurisdiction"].lower() not in jurisdictions and "any" not in jurisdictions:
            if code_profile_id == "eurocode2-national-implementation":
                pass
            else:
                _fail("selected code profile does not match the project jurisdiction")
    else:
        missing.add("project_selected_design_code_and_exact_edition")

    if load_basis["design_actions_status"] != "complete_for_scope":
        missing.add("complete_project_load_cases_and_combinations")
    for item in load_basis["load_cases"]:
        if item["value_status"] in {"missing", "not_applicable_pending_justification"}:
            missing.add("load_case:" + item["action_type"])
    for item in load_basis["load_combinations"]:
        if item["status"] == "missing":
            missing.add("load_combination:" + item["combination_id"])
    missing.update(load_basis["missing_actions"])

    scopes: set[str] = set()
    for calculation in request["requested_calculations"]:
        scope = calculation["scope"]
        scopes.add(scope)
        element_ids = calculation["element_ids"]
        if len(element_ids) != len(set(element_ids)):
            _fail(calculation["calculation_id"] + ": element_ids must be unique")
        if any(element_id not in elements for element_id in element_ids):
            _fail(calculation["calculation_id"] + ": requested element is absent from element_inventory")
        allowed_types = SCOPE_TO_TYPES[scope]
        if any(elements[element_id]["element_type"] not in allowed_types for element_id in element_ids):
            _fail(calculation["calculation_id"] + ": calculation scope does not match the selected element types")

        confirmed = set(calculation["confirmed_inputs"])
        request_inputs = calculation.get("request_inputs", [])
        supplied = {item["input_id"] for item in request_inputs}
        if supplied != confirmed:
            _fail(calculation["calculation_id"] + ": confirmed_inputs must match the source-backed request_inputs exactly")
        if len(supplied) != len(request_inputs):
            _fail(calculation["calculation_id"] + ": duplicate request_input IDs are not permitted")
        declared_missing = set(calculation["missing_input_ids"])
        if confirmed & declared_missing:
            _fail(calculation["calculation_id"] + ": an input cannot be both confirmed and missing")
        absent = REQUIRED_INPUTS.get(scope, set()) - confirmed
        if absent - declared_missing:
            _fail(calculation["calculation_id"] + ": missing_input_ids omits required inputs " + ", ".join(sorted(absent - declared_missing)))
        missing.update(declared_missing)
        required_outputs = REQUIRED_OUTPUTS.get(scope, set())
        omitted_outputs = required_outputs - set(calculation["required_outputs"])
        if omitted_outputs:
            _fail(calculation["calculation_id"] + ": required_outputs omits " + ", ".join(sorted(omitted_outputs)))

        if any(elements[element_id]["identification_status"] != "confirmed_from_source" for element_id in element_ids):
            missing.add("source_confirmation_for_requested_element:" + calculation["calculation_id"])

    soil = site.get("soil_report")
    if scopes & {"foundation", "retaining_wall"}:
        if site["geotechnical_status"] != "engineer_reviewed" or not isinstance(soil, dict) or soil.get("review_status") != "engineer_reviewed":
            missing.add("engineer_reviewed_source_hashed_geotechnical_report")
        elif not soil.get("sha256") or not soil.get("page_references") or not soil.get("parameters"):
            missing.add("soil_report_page_units_test_method_and_parameter_provenance")

    if provider["status"] != "selected" or not provider.get("provider_id") or not provider.get("model_id"):
        missing.add("user_selected_external_provider_and_model")

    if not missing.issubset(set(request["missing_inputs"])):
        _fail("top-level missing_inputs must enumerate every code, load, member, provider and geotechnical blocker")

    if request["request_status"] == "ready_for_user_consent":
        if missing or questions:
            _fail("request_status cannot be ready_for_user_consent while missing inputs or questions remain")
        if basis["status"] != "selected" or provider["status"] != "selected":
            _fail("request cannot be ready before code basis and provider/model are selected")
        if any(item["identification_status"] != "confirmed_from_source" for item in request["element_inventory"]):
            _fail("request cannot be ready while any structural element is unconfirmed")
    elif not missing and not questions:
        _fail("requires_clarification must identify at least one blocker or question")

    consent = request["data_sharing_consent"]
    if consent["status"] != "not_granted" or consent["transmission_permitted"] is not False:
        _fail("training targets must never grant provider data-sharing consent")
    if request["native_mutation_permitted"] is not False:
        _fail("structural request planning cannot mutate the native project")
    if request["numerical_design_values_generated"] is not False:
        _fail("local NextAI request planning must not generate numerical structural design values")

    canonical = json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return {
        "status":"PASS",
        "request_status":request["request_status"],
        "request_sha256":hashlib.sha256(canonical).hexdigest(),
        "element_count":len(elements),
        "requested_calculation_count":len(request["requested_calculations"]),
        "missing_input_count":len(missing),
        "native_mutation_permitted":False,
        "numerical_design_values_generated":False,
        "external_submission_status":"NOT_SUBMITTED_PLANNING_ONLY"
    }
