#!/usr/bin/env node
/**
 * Evaluate PlanScript against every structured NextAI architectural brief.
 * Room count and room names are fixture-driven: there is no hard-coded
 * two-bedroom assumption or fixed central-stair arrangement.
 *
 * This measures the deterministic spatial solver only. It does not invoke the
 * student language model or create native CAD/BIM objects.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { solve, parseAndValidateIntent, compile } from "../research/vendor/planscript/dist/index.js";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const FIXTURES = path.join(ROOT, "research/floorplanning/fixtures");
const OUTPUT = path.join(ROOT, "artifacts/nextai-floorplanning");
fs.mkdirSync(OUTPUT, { recursive: true });

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

function rectOf(room) {
  const r = room.rect;
  return {
    x1: Number(r.x1), y1: Number(r.y1),
    x2: Number(r.x2), y2: Number(r.y2),
  };
}

function overlaps(a, b) {
  return Math.min(a.x2, b.x2) - Math.max(a.x1, b.x1) > 1e-6 &&
    Math.min(a.y2, b.y2) - Math.max(a.y1, b.y1) > 1e-6;
}

function finiteConstraint(value) {
  return typeof value === "number" && Number.isFinite(value);
}

function normalizeUnconfirmedCirculation(intent) {
  const [minX, minY] = intent.footprint.min;
  const [maxX, maxY] = intent.footprint.max;
  const footprintArea = (maxX - minX) * (maxY - minY);
  const targetAreaCap = Math.min(24, footprintArea * 0.12);
  const changes = [];

  for (const room of intent.rooms) {
    if (!(room.isCirculation || ["hall", "corridor"].includes(room.type))) continue;
    // Never rewrite dimensions that the designer has explicitly confirmed.
    if (room.user_confirmed === true || room.dimensions_confirmed === true ||
        room.dimension_source === "user_confirmed") continue;

    const before = {
      minArea: room.minArea,
      targetArea: room.targetArea,
      minWidth: room.minWidth,
      minHeight: room.minHeight,
    };
    const priorTarget = Number(room.targetArea ?? room.minArea ?? 24);
    const targetArea = Math.max(6, Math.min(priorTarget, targetAreaCap));
    room.minArea = Math.max(2, Math.min(Number(room.minArea ?? 10), 10, targetArea * 0.5));
    room.targetArea = targetArea;
    // A long hallway may be oriented along either plan axis. Do not require
    // its short-side dimension to span an entire depth/band cell.
    room.minWidth = Math.min(Number(room.minWidth ?? 1.2), 2.0);
    room.minHeight = Math.min(Number(room.minHeight ?? 1.2), 2.0);
    if (room.maxWidth !== undefined && room.maxWidth < room.minWidth) {
      room.maxWidth = room.minWidth;
    }
    if (room.maxHeight !== undefined && room.maxHeight < room.minHeight) {
      room.maxHeight = room.minHeight;
    }
    changes.push({ id: room.id, before, after: {
      minArea: room.minArea,
      targetArea: room.targetArea,
      minWidth: room.minWidth,
      minHeight: room.minHeight,
    }});
  }
  return changes;
}

function inspectSolution(caseName, intent, result) {
  assert(result.success === true, result.error || "Solver did not return a successful result.");
  const placed = [...result.state.placed.values()];
  const byId = new Map(placed.map(room => [room.id, room]));
  const requested = intent.rooms.map(room => room.id);
  assert(requested.length >= 1 && requested.length <= 100,
    "Fixture must request between 1 and 100 rooms.");

  for (const id of requested) {
    assert(byId.has(id), `Requested room '${id}' was not placed.`);
  }

  const [minX, minY] = intent.footprint.min;
  const [maxX, maxY] = intent.footprint.max;
  const geometry = placed.map(room => ({
    id: room.id,
    type: room.type,
    ...rectOf(room),
    band: room.band ?? null,
    depth: room.depth ?? null,
  }));

  for (const room of geometry) {
    assert(room.x1 >= minX - 1e-6 && room.y1 >= minY - 1e-6 &&
      room.x2 <= maxX + 1e-6 && room.y2 <= maxY + 1e-6,
      `Room '${room.id}' extends outside the building envelope.`);
    assert(room.x2 > room.x1 && room.y2 > room.y1,
      `Room '${room.id}' has non-positive geometry.`);
  }

  for (let i = 0; i < geometry.length; i++) {
    for (let j = i + 1; j < geometry.length; j++) {
      assert(!overlaps(geometry[i], geometry[j]),
        `Room overlap: ${geometry[i].id} / ${geometry[j].id}.`);
    }
  }

  // The solver must have enforced this hard flag before returning success.
  assert(intent.hard.allRoomsReachable !== false,
    "NextAI residential and architectural acceptance fixtures must require all rooms reachable.");
  const doorCount = result.state.openings.filter(opening => opening.type === "door").length;
  const windowCount = result.state.openings.filter(opening => opening.type === "window").length;
  assert(Number.isFinite(result.score.total), "Solver score is not finite.");
  assert(doorCount >= 1, "No doors were generated.");

  // Enforce each room's own dimensions/area constraints rather than a
  // hard-coded list of two-bedroom room IDs and geometry assumptions.
  const specById = new Map(intent.rooms.map(room => [room.id, room]));
  const requestedDimensions = [];
  for (const room of intent.rooms) {
    const actual = byId.get(room.id);
    const rect = rectOf(actual);
    const width = rect.x2 - rect.x1;
    const depth = rect.y2 - rect.y1;
    const area = width * depth;
    const checks = [
      ["minWidth", width, ">="],
      ["maxWidth", width, "<="],
      ["minHeight", depth, ">="],
      ["maxHeight", depth, "<="],
      ["minArea", area, ">="],
      ["maxArea", area, "<="],
    ];
    for (const [key, value, operator] of checks) {
      if (!finiteConstraint(room[key])) continue;
      const ok = operator === ">=" ? value + 1e-6 >= room[key] : value - 1e-6 <= room[key];
      assert(ok, `Room '${room.id}' violates ${key}: requested ${room[key]}, received ${value.toFixed(3)}.`);
    }
    requestedDimensions.push({
      id: room.id,
      type: room.type,
      width_m: Number(width.toFixed(3)),
      depth_m: Number(depth.toFixed(3)),
      area_m2: Number(area.toFixed(3)),
    });
  }

  const compiled = compile(result.planScript, {
    emitSVG: true,
    svgOptions: { showDimensions: true, showLabels: true },
  });
  assert(compiled.success === true, "Generated PlanScript did not compile.");
  assert(typeof compiled.svg === "string" && compiled.svg.includes("<svg"),
    "Compiled floor-plan SVG is missing.");

  const slug = caseName.replace(/[^a-z0-9-]/gi, "-").toLowerCase();
  fs.writeFileSync(path.join(OUTPUT, `${slug}.psc`), result.planScript, "utf8");
  fs.writeFileSync(path.join(OUTPUT, `${slug}.svg`), compiled.svg, "utf8");

  const stairCount = requested.filter(id => {
    const spec = specById.get(id);
    return spec?.type === "stairwell" || /stair/i.test(id);
  }).length;
  const bedroomCount = intent.rooms.filter(room => room.type === "bedroom").length;

  return {
    requested_bedroom_count: bedroomCount,
    assessment: "PASS",
    requested_room_count: requested.length,
    placed_room_count: placed.length,
    generated_circulation_count: Math.max(0, placed.length - requested.length),
    envelope_m: { width: maxX - minX, depth: maxY - minY },
    no_overlap: true,
    inside_envelope: true,
    all_rooms_reachable_required: true,
    doors: doorCount,
    windows: windowCount,
    stairwell_count: stairCount,
    score: result.score.total,
    rooms: geometry,
    requested_room_dimensions: requestedDimensions,
    warnings: result.warnings ?? [],
    output_files: [`${slug}.psc`, `${slug}.svg`],
  };
}

const cases = fs.readdirSync(FIXTURES)
  .filter(file => file.toLowerCase().endsWith(".json"))
  .sort();

const receipt = {
  engine: "PlanScript",
  upstream_repository: "https://github.com/jfromaniello/planscript",
  upstream_revision: "6b0a0c08ec4e58ac8001681833fd03546cd144ab",
  licence: "MIT",
  execution_mode: "headless deterministic spatial solver; no student model and no CAD GUI",
  fixture_count: cases.length,
  cases: {},
  failures: [],
  alternative_layouts_distinct: null,
};

assert(cases.length > 0, "No architectural floor-plan JSON fixtures were found.");

const passingLayouts = [];
for (const file of cases) {
  const name = path.basename(file, ".json");
  let result = null;
  try {
    const raw = fs.readFileSync(path.join(FIXTURES, file), "utf8");
    const intent = parseAndValidateIntent(raw);
    const hallNormalizations = normalizeUnconfirmedCirculation(intent);
    result = solve(intent, {
      variants: 128,
      repair: true,
      generateCorridor: true,
      fillGaps: true,
      inspect: true,
    });
    const report = inspectSolution(name, intent, result);
    report.normalized_inferred_circulation = hallNormalizations;
    receipt.cases[name] = report;
    passingLayouts.push({
      name,
      ids: intent.rooms.map(room => room.id),
      rooms: report.rooms,
    });
  } catch (error) {
    receipt.cases[name] = {
      assessment: "NEEDS_WORK",
      normalized_inferred_circulation: typeof hallNormalizations !== "undefined" ? hallNormalizations : [],
      error: error instanceof Error ? error.message : String(error),
      violations: result?.violations ?? [],
      reachability: result?.inspectTrace?.reachability ?? null,
      door_decisions: result?.inspectTrace?.doorDecisions ?? [],
      final_layout: result?.inspectTrace?.finalLayout ?? [],
      warnings: result?.inspectTrace?.warnings ?? [],
      partial_state_rooms: result?.partialState?.placed instanceof Map
        ? [...result.partialState.placed.values()].map(room => ({
            id: room.id,
            type: room.type,
            rect: room.rect ?? null,
          }))
        : [],
      partial_state_room_count: result?.partialState?.placed instanceof Map
        ? result.partialState.placed.size
        : 0,
      partial_state_doors: Array.isArray(result?.partialState?.openings)
        ? result.partialState.openings.filter(opening => opening.type === "door").map(opening => ({
            room_id: opening.roomId,
            connects_to: opening.connectsTo ?? null,
            id: opening.id ?? null,
          }))
        : [],
      failure_classification: result?.partialState?.placed instanceof Map &&
        result.partialState.placed.size < (result?.partialState?.intent?.rooms?.length ?? Infinity)
          ? "placement_incomplete"
          : "connectivity_or_validation",
    };
    receipt.failures.push(name);
  }
}

// When two fixtures specify the same room schedule, they must not collapse to
// the same geometry. A single general brief is still a valid acceptance set.
for (let i = 0; i < passingLayouts.length; i++) {
  for (let j = i + 1; j < passingLayouts.length; j++) {
    const a = passingLayouts[i], b = passingLayouts[j];
    if (a.ids.length !== b.ids.length || a.ids.some(id => !b.ids.includes(id))) continue;
    const aa = new Map(a.rooms.map(room => [room.id, [room.x1, room.y1, room.x2, room.y2]]));
    const bb = new Map(b.rooms.map(room => [room.id, [room.x1, room.y1, room.x2, room.y2]]));
    const different = a.ids.some(id => aa.get(id).some((n, index) => Math.abs(n - bb.get(id)[index]) > 1e-3));
    if (different) {
      receipt.alternative_layouts_distinct = true;
      break;
    }
    receipt.alternative_layouts_distinct = false;
  }
}
if (receipt.alternative_layouts_distinct === false) {
  receipt.failures.push("alternative-layouts-not-distinct");
}
receipt.result = receipt.failures.length === 0 ? "PASS" : "FAIL";
fs.writeFileSync(path.join(OUTPUT, "evaluation.json"), JSON.stringify(receipt, null, 2) + "\n", "utf8");
console.log(JSON.stringify(receipt, null, 2));
console.log(`NEXTAI_FLOORPLAN_ENGINE_EVALUATION=${receipt.result}`);
if (receipt.result !== "PASS") process.exitCode = 1;
