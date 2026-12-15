#!/usr/bin/env node
/**
 * NextAI bridge to the pinned PlanScript spatial solver.
 * Input: PlanScript intent JSON file or stdin.
 * Output: stable NextAI floor-plan JSON in millimetres plus SVG preview.
 * The LLM supplies intent; this deterministic bridge owns room placement.
 */
import fs from "node:fs";
import { solve, parseAndValidateIntent, compile } from "../../research/vendor/planscript/dist/index.js";

function fail(message) {
  process.stderr.write(String(message) + "\n");
  process.exitCode = 1;
}
function toMm(value) {
  return Number((Number(value) * 1000).toFixed(3));
}
function rectMm(room) {
  const r = room.rect;
  return {
    x_mm: toMm(r.x1),
    y_mm: toMm(r.y1),
    width_mm: toMm(r.x2 - r.x1),
    depth_mm: toMm(r.y2 - r.y1),
  };
}
function run(intentSource, options = {}) {
  const intent = parseAndValidateIntent(intentSource);
  const result = solve(intent, {
    variants: Math.max(1, Math.min(100, Number(options.variants || 32))),
    repair: true,
    generateCorridor: true,
    fillGaps: false,
    inspect: true,
  });
  if (result.success !== true) {
    throw new Error(result.error || "PlanScript could not satisfy the requested spatial constraints.");
  }
  const placed = [...result.state.placed.values()];
  const byId = new Map(placed.map(room => [room.id, room]));
  for (const required of intent.rooms) {
    if (!byId.has(required.id)) throw new Error("Solver omitted required room '" + required.id + "'.");
  }
  const rooms = placed.map(room => ({
    id: room.id,
    name: room.label || room.id,
    room_type: room.type,
    rect: rectMm(room),
    source: "deterministic_planscript_solver",
    dimension_status: "proposed",
  }));
  const openings = (result.state.openings || []).map((opening, index) => ({
    id: String(opening.id || ("opening-" + (index + 1))),
    kind: String(opening.type || "door").toLowerCase(),
    width_mm: toMm(opening.width),
    room_id: opening.roomId || opening.room_id || null,
    source: "deterministic_planscript_solver",
  }));
  const compiled = compile(result.planScript, {
    emitSVG: true,
    svgOptions: { showDimensions: true, showLabels: true },
  });
  if (compiled.success !== true || typeof compiled.svg !== "string" || !compiled.svg.includes("<svg")) {
    throw new Error("Solver output could not be compiled into an SVG preview.");
  }
  const minX = intent.footprint.min[0], minY = intent.footprint.min[1];
  const maxX = intent.footprint.max[0], maxY = intent.footprint.max[1];
  const output = {
    schema_version: "1.0.0",
    units: "mm",
    engine: {
      name: "PlanScript",
      mode: "deterministic_spatial_solver",
      score: Number(result.score.total),
      warnings: result.warnings || [],
    },
    building_name: String(options.building_name || "NextAI Architectural Plan"),
    building_type: String(options.building_type || "residential"),
    storey_name: String(options.storey_name || "Ground Floor"),
    wall_height_mm: Number(options.wall_height_mm || 3000),
    wall_thickness_mm: Number(options.wall_thickness_mm || 200),
    envelope: {
      width_mm: toMm(maxX - minX),
      depth_mm: toMm(maxY - minY),
      dimension_status: "proposed",
    },
    rooms,
    openings,
    plan_script: result.planScript,
    preview_svg: compiled.svg,
    approval_required: true,
    approval_message: "Review room arrangement, dimensions, doors and windows before native CAD/BIM authoring.",
  };
  for (let i = 0; i < rooms.length; i++) {
    const a = rooms[i].rect;
    if (a.x_mm < -1e-6 || a.y_mm < -1e-6 ||
        a.x_mm + a.width_mm > output.envelope.width_mm + 1e-6 ||
        a.y_mm + a.depth_mm > output.envelope.depth_mm + 1e-6) {
      throw new Error("Room '" + rooms[i].id + "' escaped the validated building envelope.");
    }
    for (let j = i + 1; j < rooms.length; j++) {
      const b = rooms[j].rect;
      const overlapX = Math.min(a.x_mm + a.width_mm, b.x_mm + b.width_mm) - Math.max(a.x_mm, b.x_mm);
      const overlapY = Math.min(a.y_mm + a.depth_mm, b.y_mm + b.depth_mm) - Math.max(a.y_mm, b.y_mm);
      if (overlapX > 1e-6 && overlapY > 1e-6) {
        throw new Error("Room overlap detected: '" + rooms[i].id + "' and '" + rooms[j].id + "'.");
      }
    }
  }
  return output;
}
try {
  const inputPath = process.argv[2];
  const source = inputPath ? fs.readFileSync(inputPath, "utf8") : fs.readFileSync(0, "utf8");
  const options = process.argv[3] ? JSON.parse(process.argv[3]) : {};
  process.stdout.write(JSON.stringify(run(source, options)) + "\n");
} catch (error) {
  fail(error instanceof Error ? error.message : String(error));
}
