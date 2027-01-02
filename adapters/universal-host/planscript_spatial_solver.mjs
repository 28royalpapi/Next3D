/**
 * NextAI self-contained deterministic floor-plan spatial solver.
 *
 * This replaces the previously referenced, untracked PlanScript bundle.
 * Room rectangles are space regions. The compiled drawing uses one outer
 * envelope and one line for each shared internal boundary.
 *
 * Units at this boundary are metres. This is a conceptual rectangular
 * floor-planning engine, not a building-code or construction verifier.
 */

import {
  getArchitecturalSolverAccessPolicy,
  getArchitecturalSolverLayoutZones,
  resolveArchitecturalSpaceProfile,
} from "./architectural_space_profile_catalogue.mjs";

const EPS = 1e-6;
const BEAM_WIDTH = 72;
const MAX_CANDIDATES_PER_STATE = 180;

function number(value, label, fallback) {
  const parsed = value == null && fallback != null ? fallback : Number(value);
  if (!Number.isFinite(parsed)) throw new Error(label + " must be a finite number.");
  return parsed;
}

function areaOf(rect) {
  return (rect.x2 - rect.x1) * (rect.y2 - rect.y1);
}

function overlap(a, b) {
  return Math.min(a.x2, b.x2) - Math.max(a.x1, b.x1) > EPS &&
    Math.min(a.y2, b.y2) - Math.max(a.y1, b.y1) > EPS;
}

function sharedSide(a, b) {
  const vertical = Math.min(a.y2, b.y2) - Math.max(a.y1, b.y1);
  const horizontal = Math.min(a.x2, b.x2) - Math.max(a.x1, b.x1);
  if (vertical > EPS && Math.abs(a.x2 - b.x1) <= EPS)
    return {edge: "east", length: vertical, coordinate: (a.x2 + b.x1) / 2,
      start: Math.max(a.y1, b.y1), end: Math.min(a.y2, b.y2), orientation: "vertical"};
  if (vertical > EPS && Math.abs(a.x1 - b.x2) <= EPS)
    return {edge: "west", length: vertical, coordinate: (a.x1 + b.x2) / 2,
      start: Math.max(a.y1, b.y1), end: Math.min(a.y2, b.y2), orientation: "vertical"};
  if (horizontal > EPS && Math.abs(a.y2 - b.y1) <= EPS)
    return {edge: "north", length: horizontal, coordinate: (a.y2 + b.y1) / 2,
      start: Math.max(a.x1, b.x1), end: Math.min(a.x2, b.x2), orientation: "horizontal"};
  if (horizontal > EPS && Math.abs(a.y1 - b.y2) <= EPS)
    return {edge: "south", length: horizontal, coordinate: (a.y1 + b.y2) / 2,
      start: Math.max(a.x1, b.x1), end: Math.min(a.x2, b.x2), orientation: "horizontal"};
  return null;
}

function touchesEdge(rect, width, depth, edge) {
  if (edge === "south") return Math.abs(rect.y1) <= EPS;
  if (edge === "north") return Math.abs(rect.y2 - depth) <= EPS;
  if (edge === "west") return Math.abs(rect.x1) <= EPS;
  if (edge === "east") return Math.abs(rect.x2 - width) <= EPS;
  return false;
}

function touchesExterior(rect, width, depth) {
  return touchesEdge(rect, width, depth, "south") ||
    touchesEdge(rect, width, depth, "north") ||
    touchesEdge(rect, width, depth, "west") ||
    touchesEdge(rect, width, depth, "east");
}

function validateIntent(intent) {
  if (!intent || typeof intent !== "object") throw new Error("Floor-plan intent must be an object.");
  if (intent.units !== "m") throw new Error("Spatial solver intent must use metres.");
  const footprint = intent.footprint;
  if (!footprint || footprint.kind !== "rect" ||
      !Array.isArray(footprint.min) || !Array.isArray(footprint.max) ||
      footprint.min.length !== 2 || footprint.max.length !== 2)
    throw new Error("A rectangular footprint with min/max coordinates is required.");
  const minX = number(footprint.min[0], "footprint.min[0]");
  const minY = number(footprint.min[1], "footprint.min[1]");
  const maxX = number(footprint.max[0], "footprint.max[0]");
  const maxY = number(footprint.max[1], "footprint.max[1]");
  if (maxX - minX < 1.5 || maxY - minY < 1.5)
    throw new Error("Floorplate width and depth must both be at least 1.5 m.");
  if (!Array.isArray(intent.rooms) || intent.rooms.length < 1 || intent.rooms.length > 250)
    throw new Error("Floor-plan must contain between 1 and 250 rooms.");
  const seen = new Set();
  const rooms = intent.rooms.map((source, index) => {
    if (!source || typeof source !== "object") throw new Error("Room " + index + " must be an object.");
    const id = String(source.id || "").trim();
    if (!id || seen.has(id)) throw new Error("Every room needs a unique non-empty id.");
    seen.add(id);
    const profileReferences = [
      source.profile_id, source.profileId, source.room_profile_id,
      source.type, source.label, source.name,
    ].filter(value => value != null && String(value).trim().length > 0);
    let profile = null;
    for (const reference of profileReferences) {
      profile = resolveArchitecturalSpaceProfile(reference);
      if (profile) break;
    }
    const targetArea = number(source.targetArea, id + ".targetArea");
    const minArea = number(source.minArea, id + ".minArea", targetArea);
    if (targetArea <= 0 || minArea <= 0 || minArea > targetArea + EPS)
      throw new Error("Room " + id + " has an invalid minimum/target area.");
    const minimumDimensions = profile?.solver_minimum_clear_dimensions_mm;
    const minWidth = number(source.minWidth, id + ".minWidth",
      minimumDimensions ? Number(minimumDimensions.width) / 1000 : undefined);
    const minHeight = number(source.minHeight, id + ".minHeight",
      minimumDimensions ? Number(minimumDimensions.depth) / 1000 : undefined);
    const preferredAspect = source.aspect ?? source.aspectRatio ?? profile?.preferred_aspect_ratio;
    if (preferredAspect == null) {
      throw new Error("Room " + id + " has no registered Next3D profile; supply an explicit aspect ratio and minimum clear width/depth.");
    }
    if (!profile && (source.minWidth == null || source.minHeight == null)) {
      throw new Error("Custom room '" + id + "' must supply both minWidth and minHeight when no registered Next3D profile is selected.");
    }
    const maxWidth = number(source.maxWidth, id + ".maxWidth", maxX - minX);
    const maxHeight = number(source.maxHeight, id + ".maxHeight", maxY - minY);
    if (minWidth <= 0 || minHeight <= 0 || maxWidth < minWidth || maxHeight < minHeight)
      throw new Error("Room " + id + " has invalid width/depth constraints.");
    return {
      ...source,
      id,
      label: String(source.label || source.name || source.type || id),
      type: String(profile?.solver_class || source.type || "other").toLowerCase(),
      profileId: profile?.profile_id ?? null,
      profileGuidanceStatus: profile ? "draft_non_statutory_user_confirmation_required" : "user_defined_custom_room",
      targetArea,
      minArea,
      aspect: preferredAspect,
      minWidth,
      minHeight,
      maxWidth,
      maxHeight,
      solverExteriorWindowPreference: source.solverExteriorWindowPreference ??
        source.exteriorWindowPreference ?? profile?.solver_exterior_window_preference ?? false,
      needsAccessFrom: Array.isArray(source.needsAccessFrom) ? source.needsAccessFrom.map(String) : [],
      adjacentTo: Array.isArray(source.adjacentTo) ? source.adjacentTo.map(String) : [],
      preferredBands: Array.isArray(source.preferredBands)
        ? source.preferredBands.map(String)
        : (profile?.solver_preferred_bands ?? []).map(String),
      preferredDepths: Array.isArray(source.preferredDepths)
        ? source.preferredDepths.map(String)
        : (profile?.solver_preferred_depths ?? []).map(String),
    };
  });
  for (const room of rooms) {
    for (const id of room.needsAccessFrom)
      if (!seen.has(id)) throw new Error("Room " + room.id + " needs access from unknown room " + id + ".");
    for (const id of room.adjacentTo)
      if (!seen.has(id)) throw new Error("Room " + room.id + " references unknown adjacent room " + id + ".");
  }
  const width = maxX - minX, depth = maxY - minY;
  const minimumArea = rooms.reduce((sum, room) => sum + room.minArea, 0);
  if (minimumArea > width * depth + EPS)
    throw new Error("Minimum room areas exceed the gross floorplate area.");
  const areaReserves = intent.areaReservesM2 ?? intent.area_reserves_m2 ?? {};
  if (!areaReserves || typeof areaReserves !== "object" || Array.isArray(areaReserves))
    throw new Error("area_reserves_m2 must be a named object of explicit square-metre allowances.");
  const distributedReserveAreasM2 = {};
  const spatialReserveAreasM2 = {};
  for (const [rawName, rawArea] of Object.entries(areaReserves)) {
    const name = String(rawName).trim();
    const area = number(rawArea, "area_reserves_m2." + name);
    if (!name || area < 0) throw new Error("Area reserve names must be non-empty and areas non-negative.");
    if (area <= EPS) continue;
    const key = name.toLowerCase();
    if (/wall|partition|structure|column|finish|tolerance/.test(key)) {
      distributedReserveAreasM2[name] = area;
      continue;
    }
    if (/stair|lift|elevator|circulation|corridor|shaft|service|core/.test(key)) {
      const synonyms = key.includes("stair") ? ["stair", "stairwell"] :
        key.includes("lift") || key.includes("elevator") ? ["lift", "elevator"] :
        key.includes("circulation") || key.includes("corridor") ? ["hall", "corridor", "foyer", "lobby", "circulation"] :
        key.includes("shaft") ? ["shaft"] :
        key.includes("service") || key.includes("core") ? ["service", "utility", "mechanical", "electrical", "core"] : [];
      const matchingArea = rooms.filter(room => synonyms.some(token =>
        (room.type + " " + room.label).toLowerCase().includes(token)
      )).reduce((sum, room) => sum + room.targetArea, 0);
      if (matchingArea + Math.max(0.25, area * 0.05) < area)
        throw new Error("Spatial reserve '" + name + "' (" + area.toFixed(2) +
          " m²) must be represented by actual room-program geometry; matching room targets total " +
          matchingArea.toFixed(2) + " m².");
      spatialReserveAreasM2[name] = area;
      continue;
    }
    throw new Error("Unknown area reserve category '" + name +
      "'. Use explicit wall/structure/finish allowances or represented stair/lift/circulation/shaft/service spaces.");
  }
  const grossFloorplateAreaM2 = width * depth;
  const roomTargetAreaM2 = rooms.reduce((sum, room) => sum + room.targetArea, 0);
  const distributedReserveAreaM2 = Object.values(distributedReserveAreasM2).reduce((a, b) => a + b, 0);
  const remainingAreaM2 = grossFloorplateAreaM2 - roomTargetAreaM2 - distributedReserveAreaM2;
  const areaBudget = {
    gross_floor_plate_area_m2: Number(grossFloorplateAreaM2.toFixed(3)),
    room_target_area_m2: Number(roomTargetAreaM2.toFixed(3)),
    distributed_reserve_area_m2: Number(distributedReserveAreaM2.toFixed(3)),
    distributed_reserve_areas_m2: distributedReserveAreasM2,
    spatial_reserve_areas_m2: spatialReserveAreasM2,
    allocable_room_and_spatial_area_m2: Number((grossFloorplateAreaM2 - distributedReserveAreaM2).toFixed(3)),
    remaining_unallocated_area_m2: Number(remainingAreaM2.toFixed(3)),
    reserve_semantics: "Spatial reserves must also be present as real room-program spaces; distributed wall/structure/finish allowances reduce the allocable area without becoming room rectangles."
  };
  if (remainingAreaM2 < -0.001)
    throw new Error("AREA_BUDGET_EXCEEDED: confirmed rooms plus distributed wall/structure/finish reserves exceed the gross floorplate by " +
      Math.abs(remainingAreaM2).toFixed(2) + " m². Reallocation requires approval.");
  return {
    ...intent,
    footprint: {kind: "rect", min: [minX, minY], max: [maxX, maxY]},
    rooms,
    areaBudget,
  };
}

export function parseAndValidateIntent(raw) {
  const parsed = typeof raw === "string" ? JSON.parse(raw) : raw;
  return validateIntent(parsed);
}

function preferredRanges(items, start, end, fallbackIds) {
  if (!Array.isArray(items) || !items.length) return [];
  const weight = item => Number(item?.targetWidth ?? item?.targetDepth ?? item?.ratio);
  const usable = items.filter(item => item && Number.isFinite(weight(item)) && weight(item) > 0);
  const total = usable.reduce((sum, item) => sum + weight(item), 0);
  if (!usable.length || total <= EPS) return [];
  let cursor = start;
  return usable.map(item => {
    const length = (end - start) * weight(item) / total;
    const result = {id: String(item.id), min: cursor, max: cursor + length};
    cursor += length;
    return result;
  });
}

function roomDimensions(room, width, depth) {
  const aspectSpec = room.aspect;
  let aspect = number(
    aspectSpec && typeof aspectSpec === "object"
      ? (aspectSpec.preferred || Math.sqrt(number(aspectSpec.min, room.id + ".aspect.min", 0.5) *
          number(aspectSpec.max, room.id + ".aspect.max", 1.5)))
      : aspectSpec,
    room.id + ".aspect"
  );
  if (aspectSpec && typeof aspectSpec === "object") {
    const minimumAspect = number(aspectSpec.min, room.id + ".aspect.min", 0.2);
    const maximumAspect = number(aspectSpec.max, room.id + ".aspect.max", 5.0);
    if (minimumAspect <= 0 || maximumAspect < minimumAspect)
      throw new Error("Room " + room.id + " has invalid aspect-ratio limits.");
    aspect = Math.min(maximumAspect, Math.max(minimumAspect, aspect));
  }
  const area = room.targetArea;
  const values = new Set();
  const add = (w, h) => {
    if (!Number.isFinite(w) || !Number.isFinite(h) || w <= 0 || h <= 0) return;
    if (w + EPS < room.minWidth || h + EPS < room.minHeight) return;
    if (w - EPS > room.maxWidth || h - EPS > room.maxHeight) return;
    if (w - EPS > width || h - EPS > depth) return;
    if (Math.abs(w * h - area) > Math.max(0.02, area * 0.002)) return;
    values.add(w.toFixed(4) + "|" + h.toFixed(4));
  };
  for (const factor of [1, 0.88, 1.12, 0.76, 1.24, 0.66, 1.36, 0.58, 1.5]) {
    const w = Math.sqrt(area * aspect) * factor;
    const h = area / w;
    add(w, h);
    add(h, w);
  }
  const result = [...values].map(value => {
    const parts = value.split("|").map(Number);
    return {width: parts[0], depth: parts[1]};
  });
  result.sort((a, b) => {
    const ar = a.width / a.depth, br = b.width / b.depth;
    return Math.abs(Math.log(ar / aspect)) - Math.abs(Math.log(br / aspect));
  });
  return result;
}

function coordinateSet(values, min, max) {
  return [...new Set(
    values.filter(value => Number.isFinite(value) &&
      value >= min - EPS && value <= max + EPS
    ).map(value => Number(value.toFixed(4)))
  )].sort((a, b) => a - b);
}

function bandPenalty(room, rect, xBands, yBands) {
  let penalty = 0;
  const cx = (rect.x1 + rect.x2) / 2, cy = (rect.y1 + rect.y2) / 2;
  if (room.preferredBands.length && xBands.length) {
    if (!xBands.some(band => room.preferredBands.includes(band.id) &&
        cx >= band.min - EPS && cx <= band.max + EPS)) penalty += 1.8;
  }
  if (room.preferredDepths.length && yBands.length) {
    if (!yBands.some(band => room.preferredDepths.includes(band.id) &&
        cy >= band.min - EPS && cy <= band.max + EPS)) penalty += 1.2;
  }
  return penalty;
}

function candidateScore(room, rect, placed, width, depth, xBands, yBands, minimumSharedBoundaryM) {
  const links = [];
  for (const other of placed.values()) {
    const shared = sharedSide(rect, other.rect);
    if (shared && shared.length >= minimumSharedBoundaryM - EPS) links.push({id: other.id, length: shared.length});
  }
  const satisfiedRequired = room.needsAccessFrom.filter(id => links.some(link => link.id === id)).length;
  const satisfiedPreferred = room.adjacentTo.filter(id => links.some(link => link.id === id)).length;
  let exteriorPenalty = room.mustTouchExterior && !touchesExterior(rect, width, depth) ? 100 : 0;
  if (room.solverExteriorWindowPreference && !touchesExterior(rect, width, depth))
    exteriorPenalty += 0.65;
  if (room.mustTouchEdge && !touchesEdge(rect, width, depth, String(room.mustTouchEdge).toLowerCase()))
    exteriorPenalty += 100;
  const requiredPlaced = room.needsAccessFrom.filter(id => placed.has(id));
  const missingRequired = requiredPlaced.length - satisfiedRequired;
  const connectivityPenalty = links.length === 0 && placed.size > 0 ? 100 : 0;
  const score = satisfiedRequired * 16 + satisfiedPreferred * 4 +
    Math.min(links.reduce((sum, item) => sum + Math.min(item.length, 4), 0), 12) -
    bandPenalty(room, rect, xBands, yBands) - exteriorPenalty -
    missingRequired * 40 - connectivityPenalty;
  return {score, links};
}

function positionsFor(room, dims, placed, width, depth, xBands, yBands, minimumSharedBoundaryM) {
  const xs = [0, width - dims.width];
  const ys = [0, depth - dims.depth];
  for (const band of xBands) xs.push(band.min, band.max - dims.width,
    (band.min + band.max - dims.width) / 2);
  for (const band of yBands) ys.push(band.min, band.max - dims.depth,
    (band.min + band.max - dims.depth) / 2);
  for (const other of placed.values()) {
    const r = other.rect;
    xs.push(r.x2, r.x1 - dims.width, r.x1, r.x2 - dims.width,
      (r.x1 + r.x2 - dims.width) / 2);
    ys.push(r.y2, r.y1 - dims.depth, r.y1, r.y2 - dims.depth,
      (r.y1 + r.y2 - dims.depth) / 2);
  }
  const xValues = coordinateSet(xs, 0, width - dims.width);
  const yValues = coordinateSet(ys, 0, depth - dims.depth);
  const values = [];
  for (const y of yValues) for (const x of xValues) {
    const rect = {x1: x, y1: y, x2: x + dims.width, y2: y + dims.depth};
    if ([...placed.values()].some(other => overlap(rect, other.rect))) continue;
    if (room.mustTouchExterior && !touchesExterior(rect, width, depth)) continue;
    if (room.mustTouchEdge && !touchesEdge(rect, width, depth, String(room.mustTouchEdge).toLowerCase())) continue;
    const scored = candidateScore(room, rect, placed, width, depth, xBands, yBands, minimumSharedBoundaryM);
    if (placed.size > 0 && scored.links.length === 0) continue;
    if (room.needsAccessFrom.some(id => placed.has(id)) &&
        !room.needsAccessFrom.every(id => !placed.has(id) ||
          scored.links.some(link => link.id === id))) continue;
    values.push({rect, score: scored.score});
  }
  values.sort((a, b) => b.score - a.score ||
    a.rect.y1 - b.rect.y1 || a.rect.x1 - b.rect.x1);
  return values.slice(0, MAX_CANDIDATES_PER_STATE);
}

function requiredOrderings(rooms) {
  const entry = rooms.find(room => room.hasExteriorDoor || room.mustTouchEdge ||
    /foyer|entrance|entry|lobby/.test(room.type + " " + room.label));
  const others = rooms.filter(room => room !== entry);
  const byDegree = (a, b) =>
    (b.needsAccessFrom.length + b.adjacentTo.length) -
    (a.needsAccessFrom.length + a.adjacentTo.length) ||
    b.targetArea - a.targetArea || a.id.localeCompare(b.id);
  const first = entry ? [entry, ...others.slice().sort(byDegree)] : rooms.slice().sort(byDegree);
  const second = entry ? [entry, ...others.slice().sort((a, b) =>
    b.targetArea - a.targetArea || byDegree(a, b))] : rooms.slice().sort((a, b) =>
    b.targetArea - a.targetArea || byDegree(a, b));
  const third = entry ? [entry, ...others.slice().sort((a, b) =>
    a.targetArea - b.targetArea || byDegree(a, b))] : rooms.slice().sort((a, b) =>
    a.targetArea - b.targetArea || byDegree(a, b));
  return [first, second, third];
}

function stateSignature(state, order) {
  return order.map(room => {
    const placed = state.placed.get(room.id);
    return placed ? room.id + ":" + [
      placed.rect.x1, placed.rect.y1, placed.rect.x2, placed.rect.y2
    ].map(v => v.toFixed(2)).join(",") : "";
  }).join("|");
}

function completeChecks(rooms, placed, width, depth, frontEdge, minimumSharedBoundaryM) {
  const missing = [];
  const graph = new Map(rooms.map(room => [room.id, new Set()]));
  for (const room of rooms) {
    const current = placed.get(room.id);
    for (const otherId of room.needsAccessFrom) {
      const other = placed.get(otherId);
      if (!other || !sharedSide(current.rect, other.rect) ||
          sharedSide(current.rect, other.rect).length < minimumSharedBoundaryM - EPS)
        missing.push(room.id + " needs a shared access wall with " + otherId);
    }
    if (room.mustTouchExterior && !touchesExterior(current.rect, width, depth))
      missing.push(room.id + " must touch the external perimeter");
    if (room.mustTouchEdge && !touchesEdge(current.rect, width, depth, String(room.mustTouchEdge).toLowerCase()))
      missing.push(room.id + " must touch the " + room.mustTouchEdge + " edge");
    for (const other of rooms) {
      if (room.id >= other.id) continue;
      const otherPlacement = placed.get(other.id);
      const shared = sharedSide(current.rect, otherPlacement.rect);
      if (shared && shared.length >= minimumSharedBoundaryM - EPS) {
        graph.get(room.id).add(other.id);
        graph.get(other.id).add(room.id);
      }
    }
  }
  const entry = rooms.find(room => room.hasExteriorDoor || room.mustTouchEdge ||
    /foyer|entrance|entry|lobby/.test(room.type + " " + room.label));
  if (entry && !touchesEdge(placed.get(entry.id).rect, width, depth, frontEdge))
    missing.push("Entry room " + entry.id + " does not touch the requested front edge " + frontEdge + ".");
  const visited = new Set();
  if (entry) {
    const queue = [entry.id];
    while (queue.length) {
      const id = queue.shift();
      if (visited.has(id)) continue;
      visited.add(id);
      for (const next of graph.get(id) || []) if (!visited.has(next)) queue.push(next);
    }
  } else if (rooms.length) {
    const queue = [rooms[0].id];
    while (queue.length) {
      const id = queue.shift();
      if (visited.has(id)) continue;
      visited.add(id);
      for (const next of graph.get(id) || []) if (!visited.has(next)) queue.push(next);
    }
  }
  if (visited.size !== rooms.length)
    missing.push("Only " + visited.size + " of " + rooms.length + " rooms are reachable through shared walls.");
  return {ok: missing.length === 0, missing, graph};
}

function buildOpenings(rooms, placed, width, depth, frontEdge, defaults, accessPolicy) {
  const result = [];
  const seenPairs = new Set();
  const doorWidth = number(defaults.doorWidth, "defaults.doorWidth",
    Number(accessPolicy.default_internal_door_width_mm) / 1000);
  const exteriorDoorWidth = number(defaults.exteriorDoorWidth, "defaults.exteriorDoorWidth",
    Number(accessPolicy.default_exterior_entry_door_width_mm) / 1000);
  const windowWidth = number(defaults.windowWidth, "defaults.windowWidth",
    Number(accessPolicy.default_window_opening_width_mm) / 1000);
  const entry = rooms.find(room => room.hasExteriorDoor || room.mustTouchEdge ||
    /foyer|entrance|entry|lobby/.test(room.type + " " + room.label));

  if (entry) {
    const rect = placed.get(entry.id).rect;
    const edge = touchesEdge(rect, width, depth, frontEdge) ? frontEdge :
      (["south", "north", "east", "west"].find(side => touchesEdge(rect, width, depth, side)) || frontEdge);
    result.push({id: "exterior-entry-door", type: "door", width: exteriorDoorWidth,
      roomId: entry.id, edge, position: 0.5});
  }

  for (let i = 0; i < rooms.length; i++) for (let j = i + 1; j < rooms.length; j++) {
    const a = rooms[i], b = rooms[j];
    const key = [a.id, b.id].sort().join("|");
    if (seenPairs.has(key)) continue;
    const shared = sharedSide(placed.get(a.id).rect, placed.get(b.id).rect);
    if (!shared || shared.length < doorWidth + 0.1) continue;
    seenPairs.add(key);
    result.push({id: "door-" + a.id + "-" + b.id, type: "door", width: doorWidth,
      roomId: a.id, connectsTo: b.id, edge: shared.edge, position: 0.5});
  }

  for (const room of rooms) {
    if (room.solverExteriorWindowPreference !== true) continue;
    const rect = placed.get(room.id).rect;
    const edges = ["north", "south", "east", "west"].filter(edge => touchesEdge(rect, width, depth, edge));
    if (!edges.length) continue;
    const edge = edges.sort((a, b) => {
      const length = (side) => side === "north" || side === "south" ? rect.x2 - rect.x1 : rect.y2 - rect.y1;
      return length(b) - length(a);
    })[0];
    const length = edge === "north" || edge === "south" ? rect.x2 - rect.x1 : rect.y2 - rect.y1;
    if (length >= windowWidth + 0.2 && !(room.id === (entry && entry.id) && edge === frontEdge))
      result.push({id: "window-" + room.id, type: "window", width: windowWidth,
        roomId: room.id, edge, position: 0.5});
  }
  return result;
}

function rankPartial(states, rooms, width, depth, xBands, yBands, minimumSharedBoundaryM) {
  return states.map(state => {
    let score = state.score;
    const placed = state.placed;
    for (const room of rooms) {
      if (!placed.has(room.id)) continue;
      for (const preferredId of room.adjacentTo) {
        if (!placed.has(preferredId)) continue;
        const shared = sharedSide(placed.get(room.id).rect, placed.get(preferredId).rect);
        if (shared && shared.length >= minimumSharedBoundaryM - EPS) score += 1.25;
      }
    }
    // Keep free edge runs and room geometry coherent; avoid needless slivers.
    for (const room of rooms) if (placed.has(room.id)) {
      const r = placed.get(room.id).rect;
      const margin = Math.min(r.x1, r.y1, width - r.x2, depth - r.y2);
      score -= Math.max(0, margin) * 0.025;
    }
    return {state, score};
  }).sort((a, b) => b.score - a.score);
}

export function solve(intent, options = {}) {
  try {
    const validated = validateIntent(intent);
    const minX = validated.footprint.min[0], minY = validated.footprint.min[1];
    const maxX = validated.footprint.max[0], maxY = validated.footprint.max[1];
    const width = maxX - minX, depth = maxY - minY;
    const rooms = validated.rooms;
    const accessPolicy = getArchitecturalSolverAccessPolicy();
    const requestedMinimumSharedWallMm = intent.minimumSharedWallMm ?? intent.minimum_shared_wall_mm;
    const minimumSharedWallMm = number(
      requestedMinimumSharedWallMm,
      "minimumSharedWallMm",
      Number(accessPolicy.default_minimum_shared_wall_mm)
    );
    if (minimumSharedWallMm <= 0 || minimumSharedWallMm > 10000)
      throw new Error("minimumSharedWallMm must be positive and no greater than 10000 mm.");
    const minimumSharedBoundaryM = minimumSharedWallMm / 1000;
    const totalTargets = rooms.reduce((sum, room) => sum + room.targetArea, 0);
    const totalMinimums = rooms.reduce((sum, room) => sum + room.minArea, 0);
    if (totalMinimums > width * depth + EPS)
      return {success: false, error: "Room minimums exceed the measured floorplate."};
    if (totalTargets > width * depth + EPS)
      return {success: false, error: "Confirmed room target areas exceed the gross floorplate. Reallocation requires approval."};

    const layoutZones = getArchitecturalSolverLayoutZones();
    const xBandDefinitions = Array.isArray(validated.bands) && validated.bands.length
      ? validated.bands : layoutZones.x_bands;
    const yDepthDefinitions = Array.isArray(validated.depths) && validated.depths.length
      ? validated.depths : layoutZones.y_depths;
    const xBands = preferredRanges(xBandDefinitions, minX, maxX, []);
    const yBands = preferredRanges(yDepthDefinitions, minY, maxY, []);
    const orderings = requiredOrderings(rooms);
    let best = null;
    const failures = [];
    for (const order of orderings) {
      let beam = [{placed: new Map(), score: 0}];
      for (const room of order) {
        const dimensions = roomDimensions(room, width, depth);
        if (!dimensions.length) {
          failures.push("No dimension satisfies " + room.id + " target area and edge constraints.");
          beam = [];
          break;
        }
        const expanded = [];
        for (const state of beam) {
          for (const dims of dimensions) {
            const candidates = positionsFor(room, dims, state.placed, width, depth, xBands, yBands, minimumSharedBoundaryM);
            for (const candidate of candidates) {
              const scored = candidateScore(room, candidate.rect, state.placed, width, depth, xBands, yBands, minimumSharedBoundaryM);
              const placed = new Map(state.placed);
              placed.set(room.id, {id: room.id, label: room.label, type: room.type,
                profileId: room.profileId, rect: candidate.rect, targetArea: room.targetArea});
              expanded.push({placed, score: state.score + scored.score});
            }
          }
        }
        if (!expanded.length) {
          failures.push("No non-overlapping connected placement found for " + room.id + ".");
          beam = [];
          break;
        }
        const ranked = rankPartial(expanded, rooms, width, depth, xBands, yBands, minimumSharedBoundaryM);
        const unique = new Set();
        beam = [];
        for (const item of ranked) {
          const signature = stateSignature(item.state, order);
          if (unique.has(signature)) continue;
          unique.add(signature);
          beam.push(item.state);
          if (beam.length >= BEAM_WIDTH) break;
        }
      }
      for (const state of beam) {
        if (state.placed.size !== rooms.length) continue;
        const checks = completeChecks(rooms, state.placed, width, depth,
          String(validated.frontEdge || "south").toLowerCase(), minimumSharedBoundaryM);
        if (!checks.ok) {
          failures.push(...checks.missing);
          continue;
        }
        const finalScore = rankPartial([state], rooms, width, depth, xBands, yBands, minimumSharedBoundaryM)[0].score;
        if (!best || finalScore > best.score) best = {state, score: finalScore, checks};
      }
    }
    if (!best) {
      const uniqueFailures = [...new Set(failures)].slice(0, 8);
      return {success: false, error: "No layout satisfied room fit, access and perimeter constraints. " +
        uniqueFailures.join(" ")};
    }

    const placed = new Map();
    for (const room of rooms) {
      const selected = best.state.placed.get(room.id);
      placed.set(room.id, {
        id: room.id,
        label: room.label,
        type: room.type,
        profileId: room.profileId,
        profileGuidanceStatus: room.profileGuidanceStatus,
        aspect: room.aspect,
        preferredBands: room.preferredBands,
        preferredDepths: room.preferredDepths,
        solverExteriorWindowPreference: room.solverExteriorWindowPreference,
        minWidth: room.minWidth,
        minHeight: room.minHeight,
        rect: {
          x1: Number((selected.rect.x1 + minX).toFixed(4)),
          y1: Number((selected.rect.y1 + minY).toFixed(4)),
          x2: Number((selected.rect.x2 + minX).toFixed(4)),
          y2: Number((selected.rect.y2 + minY).toFixed(4)),
        },
        targetArea: room.targetArea,
      });
    }
    const openings = buildOpenings(rooms, best.state.placed, width, depth,
      String(validated.frontEdge || "south").toLowerCase(), validated.defaults || {}, accessPolicy);
    const scriptObject = {
      schema: "nextai.planscript.spatial-layout.v1",
      units: "m",
      footprint: {min: [minX, minY], max: [maxX, maxY]},
      rooms: [...placed.values()],
      openings,
      solver_access_policy: {
        minimum_shared_wall_mm: minimumSharedWallMm,
        source: requestedMinimumSharedWallMm == null
          ? "catalogue_legacy_draft_policy_unconfirmed" : "user_or_project_override",
        value_status: accessPolicy.value_status,
        statutory: false
      },
    };
    const planScript = JSON.stringify(scriptObject);
    const warnings = [
      "Conceptual orthogonal room zoning only; not a building-code or construction approval.",
      "Wall thickness, door swings, window detailing, daylight, structure, fire safety, accessibility and MEP coordination require host-native review.",
    ];
    return {
      success: true,
      state: {placed, openings},
      score: {total: Number(best.score.toFixed(3))},
      warnings,
      areaBudget: validated.areaBudget,
      solverAccessPolicy: {
        minimumSharedWallMm,
        defaultInternalDoorWidthMm: Number(accessPolicy.default_internal_door_width_mm),
        defaultExteriorEntryDoorWidthMm: Number(accessPolicy.default_exterior_entry_door_width_mm),
        defaultWindowOpeningWidthMm: Number(accessPolicy.default_window_opening_width_mm),
        source: requestedMinimumSharedWallMm == null
          ? "catalogue_legacy_draft_policy_unconfirmed" : "user_or_project_override",
        valueStatus: accessPolicy.value_status,
        statutory: false,
        requiresProjectConfirmation: true
      },
      planScript,
    };
  } catch (error) {
    return {success: false, error: error instanceof Error ? error.message : String(error)};
  }
}

function svgEscape(value) {
  return String(value).replaceAll("&", "&amp;").replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&apos;");
}

export function compile(planScript, options = {}) {
  try {
    const data = typeof planScript === "string" ? JSON.parse(planScript) : planScript;
    if (!data || data.schema !== "nextai.planscript.spatial-layout.v1" ||
        !Array.isArray(data.rooms) || !data.footprint)
      return {success: false, error: "PlanScript spatial layout payload is invalid."};
    const minX = Number(data.footprint.min[0]), minY = Number(data.footprint.min[1]);
    const maxX = Number(data.footprint.max[0]), maxY = Number(data.footprint.max[1]);
    const width = maxX - minX, depth = maxY - minY;
    if (!(width > 0 && depth > 0)) return {success: false, error: "Invalid SVG floorplate bounds."};
    const canvasWidth = Number(options.svgOptions && options.svgOptions.width || 1200);
    const canvasHeight = Number(options.svgOptions && options.svgOptions.height || 900);
    const margin = 70;
    const scale = Math.min((canvasWidth - 2 * margin) / width, (canvasHeight - 2 * margin) / depth);
    const drawingWidth = width * scale, drawingHeight = depth * scale;
    const left = (canvasWidth - drawingWidth) / 2, top = (canvasHeight - drawingHeight) / 2;
    const px = x => left + (x - minX) * scale;
    const py = y => top + (maxY - y) * scale;
    const parts = [
      '<svg xmlns="http://www.w3.org/2000/svg" width="' + canvasWidth + '" height="' + canvasHeight + '" viewBox="0 0 ' + canvasWidth + ' ' + canvasHeight + '">',
      '<rect width="100%" height="100%" fill="#ffffff"/>',
      '<g id="room-zones" stroke="none">'
    ];
    for (const room of data.rooms) {
      const r = room.rect;
      parts.push('<rect x="' + px(r.x1).toFixed(2) + '" y="' + py(r.y2).toFixed(2) +
        '" width="' + ((r.x2 - r.x1) * scale).toFixed(2) + '" height="' +
        ((r.y2 - r.y1) * scale).toFixed(2) + '" fill="#f1f0ed"/>');
    }
    parts.push('</g><g id="external-perimeter" fill="none" stroke="#252525" stroke-width="5">');
    parts.push('<rect x="' + px(minX).toFixed(2) + '" y="' + py(maxY).toFixed(2) +
      '" width="' + drawingWidth.toFixed(2) + '" height="' + drawingHeight.toFixed(2) + '"/>');
    parts.push('</g><g id="shared-internal-partitions" fill="none" stroke="#252525" stroke-width="3">');
    for (let i = 0; i < data.rooms.length; i++) for (let j = i + 1; j < data.rooms.length; j++) {
      const side = sharedSide(data.rooms[i].rect, data.rooms[j].rect);
      if (!side) continue;
      if (side.orientation === "vertical") {
        parts.push('<line x1="' + px(side.coordinate).toFixed(2) + '" y1="' + py(side.end).toFixed(2) +
          '" x2="' + px(side.coordinate).toFixed(2) + '" y2="' + py(side.start).toFixed(2) + '"/>');
      } else {
        parts.push('<line x1="' + px(side.start).toFixed(2) + '" y1="' + py(side.coordinate).toFixed(2) +
          '" x2="' + px(side.end).toFixed(2) + '" y2="' + py(side.coordinate).toFixed(2) + '"/>');
      }
    }
    parts.push('</g><g id="room-labels" fill="#222222" font-family="Arial,sans-serif" font-size="15" text-anchor="middle">');
    for (const room of data.rooms) {
      const r = room.rect;
      const cx = (r.x1 + r.x2) / 2, cy = (r.y1 + r.y2) / 2;
      parts.push('<text x="' + px(cx).toFixed(2) + '" y="' + (py(cy) + 5).toFixed(2) + '">' +
        svgEscape(room.label || room.id) + '</text>');
      if (options.svgOptions && options.svgOptions.showDimensions) {
        parts.push('<text x="' + px(cx).toFixed(2) + '" y="' + (py(cy) + 23).toFixed(2) +
          '" font-size="11">' + (r.x2 - r.x1).toFixed(2) + ' × ' +
          (r.y2 - r.y1).toFixed(2) + ' m</text>');
      }
    }
    parts.push('</g>');
    parts.push('<text x="' + (canvasWidth / 2) + '" y="' + (canvasHeight - 18) +
      '" font-family="Arial,sans-serif" font-size="12" fill="#555" text-anchor="middle">' +
      width.toFixed(2) + ' m × ' + depth.toFixed(2) + ' m floorplate</text>');
    parts.push('</svg>');
    return {success: true, svg: parts.join("")};
  } catch (error) {
    return {success: false, error: error instanceof Error ? error.message : String(error)};
  }
}
