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
function inferRoomType(room) {
  const raw = (String(room.room_type || "") + " " + String(room.name || "")).toLowerCase();
  if (/foyer|entrance|vestibule/.test(raw)) return "foyer";
  if (/stair|stairwell/.test(raw)) return "stairwell";
  if (/hall|corridor|passage|lobby/.test(raw)) return "hall";
  if (/bath|toilet|wc|shower|ensuite|en-suite/.test(raw)) return "bath";
  if (/kitchen|pantry/.test(raw)) return "kitchen";
  if (/dining/.test(raw)) return "dining";
  if (/living|lounge|family room|sitting/.test(raw)) return "living";
  if (/bedroom|master|guest room/.test(raw)) return "bedroom";
  if (/study|office/.test(raw)) return "study";
  return "room";
}

function sharesWall(a, b, tolerance = 0.25) {
  const xOverlap = Math.min(a.x_mm + a.width_mm, b.x_mm + b.width_mm) - Math.max(a.x_mm, b.x_mm);
  const yOverlap = Math.min(a.y_mm + a.depth_mm, b.y_mm + b.depth_mm) - Math.max(a.y_mm, b.y_mm);
  const verticalGap = Math.min(
    Math.abs(a.x_mm + a.width_mm - b.x_mm),
    Math.abs(b.x_mm + b.width_mm - a.x_mm)
  );
  const horizontalGap = Math.min(
    Math.abs(a.y_mm + a.depth_mm - b.y_mm),
    Math.abs(b.y_mm + b.depth_mm - a.y_mm)
  );
  return (verticalGap <= tolerance && yOverlap >= 0.9) ||
         (horizontalGap <= tolerance && xOverlap >= 0.9);
}

function nextAIPlanToIntent(plan) {
  if (!plan || typeof plan !== "object" || !plan.envelope || !Array.isArray(plan.rooms)) {
    throw new Error("Input is not a NextAI floor-plan proposal or a PlanScript intent.");
  }
  if (plan.units !== "mm") throw new Error("NextAI floor-plan input must use millimetres.");
  const width = Number(plan.envelope.width_mm) / 1000;
  const depth = Number(plan.envelope.depth_mm) / 1000;
  if (!Number.isFinite(width) || !Number.isFinite(depth) || width < 1.5 || depth < 1.5) {
    throw new Error("NextAI floor-plan envelope is invalid.");
  }
  if (plan.rooms.length < 1 || plan.rooms.length > 100) {
    throw new Error("NextAI floor-plan must contain between 1 and 100 requested rooms.");
  }
  const sourceRooms = plan.rooms.map((room, index) => {
    const r = room.rect;
    if (!r) throw new Error("Room " + index + " does not contain proposed dimensions.");
    const roomWidth = Number(r.width_mm) / 1000;
    const roomDepth = Number(r.depth_mm) / 1000;
    if (!Number.isFinite(roomWidth) || !Number.isFinite(roomDepth) || roomWidth < 0.9 || roomDepth < 0.9) {
      throw new Error("Room '" + room.id + "' has invalid proposed dimensions.");
    }
    return {room, type: inferRoomType(room), width: roomWidth, depth: roomDepth, area: roomWidth * roomDepth};
  });
  const originalRects = new Map(plan.rooms.map(room => [room.id, room.rect]));
  const rooms = sourceRooms.map(item => {
    const {room, type, width: roomWidth, depth: roomDepth, area} = item;
    const adjacentTo = sourceRooms
      .filter(other => other.room.id !== room.id &&
        sharesWall(room.rect, other.room.rect))
      .map(other => other.room.id);
    const preferredBands = ["bedroom", "bath", "study"].includes(type) ? ["private"] :
      ["foyer", "hall", "stairwell"].includes(type) ? ["center"] : ["public"];
    const preferredDepths = type === "foyer" ? ["front"] :
      ["bedroom", "bath"].includes(type) ? ["middle", "rear"] :
      type === "kitchen" ? ["rear", "middle"] : ["front", "middle"];
    const spec = {
      id: String(room.id),
      type,
      label: String(room.name || room.id),
      minArea: Math.max(2, Number((area * 0.62).toFixed(2))),
      targetArea: Number(area.toFixed(2)),
      minWidth: Math.max(0.9, Number((roomWidth * 0.65).toFixed(2))),
      minHeight: Math.max(0.9, Number((roomDepth * 0.65).toFixed(2))),
      maxWidth: Math.min(width, Math.max(roomWidth * 1.45, roomWidth + 0.75)),
      maxHeight: Math.min(depth, Math.max(roomDepth * 1.45, roomDepth + 0.75)),
      preferredBands,
      preferredDepths,
      mustTouchExterior: ["living", "dining", "kitchen", "bedroom", "study"].includes(type),
      adjacentTo,
    };
    if (["hall", "foyer", "stairwell"].includes(type)) spec.isCirculation = true;
    if (type === "foyer") {
      spec.hasExteriorDoor = true;
      spec.mustTouchEdge = "south";
    }
    return spec;
  });
  const horizontal = width * 0.34;
  const center = width * 0.32;
  return {
    units: "m",
    footprint: {kind: "rect", min: [0, 0], max: [width, depth]},
    frontEdge: "south",
    bands: [
      {id: "private", targetWidth: horizontal},
      {id: "center", targetWidth: center},
      {id: "public", targetWidth: width - horizontal - center},
    ],
    depths: [
      {id: "front", targetDepth: depth / 3},
      {id: "middle", targetDepth: depth / 3},
      {id: "rear", targetDepth: depth / 3},
    ],
    defaults: {doorWidth: 0.9, windowWidth: 1.5, exteriorDoorWidth: 1.1, corridorWidth: 1.2},
    rooms,
    hard: {noOverlap: true, insideFootprint: true, allRoomsReachable: true},
    accessRulePreset: "traditional",
    weights: {adjacencySatisfaction: 8, respectPreferredZones: 4, maximizeExteriorGlazing: 2, minimizeHallArea: 2},
  };
}

function run(intentSource, options = {}) {
  let parsed = JSON.parse(intentSource);
  if (parsed && parsed.units === "mm" && parsed.envelope && Array.isArray(parsed.rooms)) {
    parsed = nextAIPlanToIntent(parsed);
  }
  const intent = parseAndValidateIntent(JSON.stringify(parsed));
  const result = solve(intent, {
    variants: Math.max(1, Math.min(128, Number(options.variants || 128))),
    repair: true,
    generateCorridor: true,
    fillGaps: true,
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
    connects_to: opening.connectsTo || null,
    position: opening.position ? {x_mm: toMm(opening.position.x), y_mm: toMm(opening.position.y)} : null,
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
    solver_access: {
      all_rooms_reachable_required: true,
      door_count: openings.filter(item => item.kind === "door").length,
      doors: openings.filter(item => item.kind === "door").map(item => ({
        room_id: item.room_id, connects_to: item.connects_to
      })),
      status: "solver_verified",
    },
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
