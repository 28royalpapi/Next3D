#!/usr/bin/env node
/**
 * Evaluate a deterministic floor-plan solver against structured NextAI briefs.
 *
 * This deliberately does NOT call the 0.8B language model and does NOT launch
 * AutoCAD, Revit, FreeCAD or BIMCraft. It measures the spatial solver only.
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

function inspectSolution(caseName, intent, result) {
  assert(result.success === true, result.error || "Solver did not return a successful result.");
  const placed = [...result.state.placed.values()];
  const byId = new Map(placed.map(room => [room.id, room]));
  const requested = intent.rooms.map(room => room.id);

  for (const id of requested) {
    assert(byId.has(id), `Requested room '${id}' was not placed.`);
  }

  const [minX, minY] = intent.footprint.min;
  const [maxX, maxY] = intent.footprint.max;
  const geometry = placed.map(room => ({ id: room.id, type: room.type, ...rectOf(room), band: room.band ?? null, depth: room.depth ?? null }));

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

  // solve() returns success only after its own hard constraints, door placement
  // and allRoomsReachable check have completed when that flag is true.
  const byRoom = Object.fromEntries(geometry.map(room => [room.id, room]));
  const dimensions = room => ({ width: room.x2 - room.x1, depth: room.y2 - room.y1, area: (room.x2 - room.x1) * (room.y2 - room.y1) });
  const stairDims = dimensions(byRoom.central_stairwell);
  const foyerDims = dimensions(byRoom.foyer);
  assert(stairDims.width >= 2.4 && stairDims.width <= 4.0 &&
    stairDims.depth >= 4.0 && stairDims.depth <= 6.0,
    `Stairwell dimensions are not a plausible bounded stair core: ${JSON.stringify(stairDims)}`);
  assert(foyerDims.width <= 4.0 && foyerDims.depth <= 4.0,
    `Foyer has become a corridor-sized strip: ${JSON.stringify(foyerDims)}`);
  for (const id of ["living", "dining", "kitchen", "master_bedroom", "bedroom_2", "bathroom", "hall"]) {
    const dims = dimensions(byRoom[id]);
    assert(dims.width <= 7.0 && dims.depth <= 6.0,
      `Room '${id}' is an implausibly long strip: ${JSON.stringify(dims)}`);
  }

  const doorCount = result.state.openings.filter(opening => opening.type === "door").length;
  const windowCount = result.state.openings.filter(opening => opening.type === "window").length;
  assert(Number.isFinite(result.score.total), "Solver score is not finite.");
  assert(doorCount >= 1, "No doors were generated.");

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

  const stair = byId.get("central_stairwell");
  let centralStair = null;
  if (stair) {
    const r = rectOf(stair);
    const cx = (r.x1 + r.x2) / 2;
    const cy = (r.y1 + r.y2) / 2;
    const width = maxX - minX, depth = maxY - minY;
    centralStair = {
      center_m: [Number(cx.toFixed(3)), Number(cy.toFixed(3))],
      withinCentralZone: cx >= minX + width * 0.30 && cx <= minX + width * 0.70 &&
        cy >= minY + depth * 0.30 && cy <= minY + depth * 0.70,
      band: stair.band ?? null,
      depth: stair.depth ?? null,
    };
    assert(centralStair.withinCentralZone,
      `Stairwell is not in the central 40% of the footprint: ${JSON.stringify(centralStair)}`);
  }

  return {
    assessment: "PASS",
    requested_room_count: requested.length,
    placed_room_count: placed.length,
    envelope_m: { width: maxX - minX, depth: maxY - minY },
    no_overlap: true,
    inside_envelope: true,
    solver_reachability_gate: intent.hard.allRoomsReachable !== false,
    doors: doorCount,
    windows: windowCount,
    score: result.score.total,
    central_stair: centralStair,
    rooms: geometry,
    warnings: result.warnings ?? [],
    output_files: [`${slug}.psc`, `${slug}.svg`],
  };
}

const cases = [
  "two-bedroom-central-stair-a.json",
  "two-bedroom-central-stair-b.json",
];

const receipt = {
  engine: "PlanScript",
  upstream_repository: "https://github.com/jfromaniello/planscript",
  upstream_revision: "6b0a0c08ec4e58ac8001681833fd03546cd144ab",
  licence: "MIT",
  execution_mode: "headless deterministic layout solver; no LLM and no CAD GUI",
  cases: {},
  failures: [],
};

for (const file of cases) {
  const name = path.basename(file, ".json");
  let result = null;
  try {
    const raw = fs.readFileSync(path.join(FIXTURES, file), "utf8");
    const intent = parseAndValidateIntent(raw);
    result = solve(intent, {
      variants: 24,
      repair: true,
      generateCorridor: true,
      fillGaps: false,
      inspect: true,
    });
    receipt.cases[name] = inspectSolution(name, intent, result);
  } catch (error) {
    receipt.cases[name] = {
      assessment: "NEEDS_WORK",
      error: error instanceof Error ? error.message : String(error),
      violations: result?.violations ?? [],
      reachability: result?.inspectTrace?.reachability ?? null,
      door_decisions: result?.inspectTrace?.doorDecisions ?? [],
      final_layout: result?.inspectTrace?.finalLayout ?? [],
      warnings: result?.inspectTrace?.warnings ?? [],
    };
    receipt.failures.push(name);
  }
}

if (receipt.failures.length === 0) {
  const a = receipt.cases["two-bedroom-central-stair-a"];
  const b = receipt.cases["two-bedroom-central-stair-b"];
  const byName = item => Object.fromEntries(item.rooms.map(room => [room.id, [room.x1, room.y1, room.x2, room.y2]]));
  const aa = byName(a), bb = byName(b);
  const different = Object.keys(aa).some(id =>
    !bb[id] || aa[id].some((n, i) => Math.abs(n - bb[id][i]) > 1e-3));
  if (!different) {
    receipt.failures.push("alternative-layouts-not-distinct");
    receipt.alternative_layouts_distinct = false;
  } else {
    receipt.alternative_layouts_distinct = true;
  }
}

receipt.result = receipt.failures.length === 0 ? "PASS" : "FAIL";
fs.writeFileSync(path.join(OUTPUT, "evaluation.json"), JSON.stringify(receipt, null, 2) + "\n", "utf8");
console.log(JSON.stringify(receipt, null, 2));
console.log(`NEXTAI_FLOORPLAN_ENGINE_EVALUATION=${receipt.result}`);
if (receipt.result !== "PASS") process.exitCode = 1;
