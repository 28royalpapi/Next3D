import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const catalogueUrl = new URL("../../architecture/space-program/residential-and-workplace-room-profiles.v1.json", import.meta.url);
let cachedCatalogue;
let cachedProfileIndex;
let cachedReserveIndex;

function normaliseReference(value) {
  return String(value ?? "").trim().toLocaleLowerCase("en");
}

function indexUnique(items, keySelector, kind) {
  const index = new Map();
  for (const item of items) {
    for (const key of keySelector(item)) {
      const normalised = normaliseReference(key);
      if (!normalised) continue;
      const existing = index.get(normalised);
      if (existing && existing !== item) {
        throw new Error("Ambiguous Next3D " + kind + " catalogue reference '" + key + "'.");
      }
      index.set(normalised, item);
    }
  }
  return index;
}

export function loadArchitecturalSpaceProfileCatalogue() {
  if (cachedCatalogue) return cachedCatalogue;
  const parsed = JSON.parse(readFileSync(fileURLToPath(catalogueUrl), "utf8"));
  if (parsed.schema_version !== "nextai.architectural-space-program-catalogue.v1" ||
      !Array.isArray(parsed.profiles) ||
      !Array.isArray(parsed.reserve_profiles) ||
      !Array.isArray(parsed.distributed_reserve_categories) ||
      !parsed.solver_layout_zones ||
      !Array.isArray(parsed.solver_layout_zones.x_bands) ||
      !Array.isArray(parsed.solver_layout_zones.y_depths) ||
      !parsed.solver_access_policy ||
      parsed.solver_access_policy.schema_version !== "nextai.architectural-solver-access-policy.v1" ||
      parsed.solver_access_policy.value_status !== "legacy_draft_design_proposal_unreviewed" ||
      parsed.solver_access_policy.statutory !== false ||
      parsed.solver_access_policy.requires_project_confirmation !== true ||
      !(Number(parsed.solver_access_policy.default_minimum_shared_wall_mm) > 0) ||
      !(Number(parsed.solver_access_policy.default_ensuite_door_width_mm) > 0) ||
      !parsed.solver_window_placement_policy ||
      parsed.solver_window_placement_policy.schema_version !== "nextai.architectural-solver-window-placement-policy.v1" ||
      parsed.solver_window_placement_policy.value_status !== "legacy_draft_design_proposal_unreviewed" ||
      parsed.solver_window_placement_policy.statutory !== false ||
      parsed.solver_window_placement_policy.requires_project_confirmation !== true ||
      !Number.isFinite(Number(parsed.solver_window_placement_policy.default_corner_clearance_mm)) ||
      Number(parsed.solver_window_placement_policy.default_corner_clearance_mm) < 0 ||
      !Number.isFinite(Number(parsed.solver_window_placement_policy.default_window_to_opening_clearance_mm)) ||
      Number(parsed.solver_window_placement_policy.default_window_to_opening_clearance_mm) < 0) {
    throw new Error("The versioned Next3D architectural space-program catalogue is incomplete or missing solver zoning data.");
  }
  const accessPolicy = parsed.solver_access_policy;
  if (!accessPolicy ||
      accessPolicy.schema_version !== "nextai.architectural-solver-access-policy.v1" ||
      accessPolicy.statutory !== false ||
      accessPolicy.requires_project_confirmation !== true) {
    throw new Error("The shared Next3D solver access policy is missing, unsupported or not confirmation-gated.");
  }
  for (const field of [
    "default_minimum_shared_wall_mm",
    "default_ensuite_door_width_mm",
    "default_internal_door_width_mm",
    "default_exterior_entry_door_width_mm",
    "default_window_opening_width_mm",
  ]) {
    const value = accessPolicy[field];
    if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) {
      throw new Error("Next3D solver access policy field '" + field + "' must be finite and positive.");
    }
  }
  if (parsed.profile_count !== parsed.profiles.length) {
    throw new Error("The Next3D room profile_count does not match the registered profile collection.");
  }
  for (const profile of parsed.profiles) {
    const proposal = profile.solver_window_proposal;
    if (proposal == null) continue;
    if (proposal.dimension_status !== "proposed" ||
        proposal.value_status !== "legacy_draft_design_proposal_unreviewed" ||
        proposal.statutory !== false ||
        proposal.requires_project_confirmation !== true ||
        !(Number(proposal.width_mm) > 0) ||
        !(Number(proposal.height_mm) > 0) ||
        !Number.isFinite(Number(proposal.sill_height_mm)) ||
        Number(proposal.sill_height_mm) < 0 ||
        !String(proposal.preset ?? "").trim()) {
      throw new Error("Room profile '" + profile.profile_id + "' has an invalid or over-authoritative window proposal.");
    }
  }
  // Build both indices before publishing the cache. A duplicate/ambiguous
  // reference must fail closed without leaving a partially initialised cache.
  const profileIndex = indexUnique(parsed.profiles,
    profile => [profile.profile_id, profile.label, ...(profile.aliases ?? [])], "room-profile");
  const reserveIndex = indexUnique([
    ...parsed.reserve_profiles.map(profile => ({ ...profile, catalogue_kind: "spatial_zone" })),
    ...parsed.distributed_reserve_categories.map(profile => ({ ...profile, catalogue_kind: "distributed_allowance" }))
  ], profile => [profile.profile_id ?? profile.category_id, profile.label, ...(profile.aliases ?? [])], "area-reserve");
  cachedProfileIndex = profileIndex;
  cachedReserveIndex = reserveIndex;
  cachedCatalogue = parsed;
  return cachedCatalogue;
}

export function resolveArchitecturalSpaceProfile(reference) {
  loadArchitecturalSpaceProfileCatalogue();
  const key = normaliseReference(reference);
  return key ? cachedProfileIndex.get(key) ?? null : null;
}

export function resolveArchitecturalReserveDefinition(reference) {
  loadArchitecturalSpaceProfileCatalogue();
  const key = normaliseReference(reference);
  return key ? cachedReserveIndex.get(key) ?? null : null;
}

export function getArchitecturalSolverLayoutZones() {
  const catalogue = loadArchitecturalSpaceProfileCatalogue();
  return catalogue.solver_layout_zones;
}

export function getArchitecturalSolverAccessPolicy() {
  return loadArchitecturalSpaceProfileCatalogue().solver_access_policy;
}
