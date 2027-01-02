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
  if (parsed.schema_version !== "nextai.architectural-space-profile-catalogue.v1" ||
      !Array.isArray(parsed.profiles) ||
      !Array.isArray(parsed.reserve_profiles) ||
      !Array.isArray(parsed.distributed_reserve_categories)) {
    throw new Error("The versioned Next3D architectural space-profile catalogue is incomplete.");
  }
  if (parsed.profile_count !== parsed.profiles.length) {
    throw new Error("The Next3D room profile_count does not match the registered profile collection.");
  }
  cachedCatalogue = parsed;
  cachedProfileIndex = indexUnique(parsed.profiles,
    profile => [profile.profile_id, profile.label, ...(profile.aliases ?? [])], "room-profile");
  cachedReserveIndex = indexUnique([
    ...parsed.reserve_profiles.map(profile => ({ ...profile, catalogue_kind: "spatial_zone" })),
    ...parsed.distributed_reserve_categories.map(profile => ({ ...profile, catalogue_kind: "distributed_allowance" }))
  ], profile => [profile.profile_id ?? profile.category_id, profile.label, ...(profile.aliases ?? [])], "area-reserve");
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
