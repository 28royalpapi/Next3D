#!/usr/bin/env node
/**
 * Production bridge from NextAI's confirmed room programme to PlanScript.
 * No language-model coordinates are trusted: this bridge creates and validates
 * room placement, doors, windows, access and geometry deterministically.
 */
import fs from "node:fs";
import { solve, parseAndValidateIntent, compile } from "../research/vendor/planscript/dist/index.js";

function fail(message) {
  process.stderr.write(String(message) + "\n");
  process.exitCode = 1;
}

function rectOf(room) {
  const r = room.rect;
  return { x1: Number(r.x1), y1: Number(r.y1), x2: Number(r.x2), y2: Number(r.y2) };
}

function overlaps(a, b) {
  return Math.min(a.x2, b.x2) - Math.max(a.x1, b.x1) > 1e-6 &&
    Math.min(a.y2, b.y2) - Math.max(a.y1, b.y1) > 1e-6;
}

function applyProfile(source, profile) {
  const intent = structuredClone(source);
  const bands = ["private", "center", "public"];
  if (!Array.isArray(intent.bands) || intent.bands.length !== 3)
    throw new Error("The architectural intent must supply private, centre and public layout bands.");
  const baseBandWidths = Object.fromEntries(intent.bands.map(band => [band.id, Number(band.targetWidth)]));
  intent.bands = bands.map(id => ({ id, targetWidth: baseBandWidths[id] }));
  const bandMap = profile === "mirrored"
    ? { private: "public", public: "private", center: "center" }
    : { private: "private", public: "public", center: "center" };
  if (!Array.isArray(intent.depths) || intent.depths.length !== 3)
    throw new Error("The architectural intent must supply front, middle and rear depth zones.");
  for (const room of intent.rooms) {
    if (room.type === "bedroom" || room.type === "bath" || room.type === "ensuite" || room.type === "closet") {
      room.preferredBands = [bandMap.private];
      room.preferredDepths = ["rear", "middle"];
    } else if (room.type === "living" || room.type === "dining" || room.type === "kitchen" || room.type === "office") {
      room.preferredBands = [bandMap.public];
      room.preferredDepths = ["front", "middle"];
    } else if (room.type === "stairwell" || room.type === "hall" || room.type === "corridor" || room.type === "foyer") {
      room.preferredBands = ["center"];
      room.preferredDepths = ["front", "middle"];
      room.isCirculation = true;
    }
  }
  if (profile === "open") {
    intent.accessRulePreset = "open_plan";
    intent.weights = { ...(intent.weights ?? {}), adjacencySatisfaction: 8, minimizeHallArea: 4 };
  } else {
    intent.accessRulePreset = "traditional";
    intent.weights = { ...(intent.weights ?? {}), respectPreferredZones: 7, adjacencySatisfaction: 6 };
  }
  return intent;
}

function inspect(name, intent, result) {
  if (result.success !== true) throw new Error(result.error || "PlanScript could not solve this brief.");
  const placed = [...result.state.placed.values()];
  const roomSpecs = new Map(intent.rooms.map(room => [room.id, room]));
  const minX = intent.footprint.min[0], minY = intent.footprint.min[1];
  const maxX = intent.footprint.max[0], maxY = intent.footprint.max[1];
  const rooms = placed.map(room => {
    const rect = rectOf(room);
    const spec = roomSpecs.get(room.id);
    if (rect.x1 < minX - 1e-6 || rect.y1 < minY - 1e-6 ||
        rect.x2 > maxX + 1e-6 || rect.y2 > maxY + 1e-6)
      throw new Error("Room '" + room.id + "' is outside the confirmed footprint.");
    if (!(rect.x2 > rect.x1 && rect.y2 > rect.y1))
      throw new Error("Room '" + room.id + "' has invalid geometry.");
    return {
      id: room.id,
      name: spec?.label ?? room.label ?? (room.id === "corridor" ? "Hallway" : room.id),
      kind: spec?.type ?? room.type ?? "circulation",
      rect: {
        x_mm: Math.round(rect.x1 * 1000),
        y_mm: Math.round(rect.y1 * 1000),
        width_mm: Math.round((rect.x2 - rect.x1) * 1000),
        depth_mm: Math.round((rect.y2 - rect.y1) * 1000),
      },
      dimension_status: "proposed",
    };
  });

  for (let i = 0; i < rooms.length; i++) {
    for (let j = i + 1; j < rooms.length; j++) {
      const a = rooms[i].rect, b = rooms[j].rect;
      if (Math.min(a.x_mm+a.width_mm,b.x_mm+b.width_mm)-Math.max(a.x_mm,b.x_mm)>1 &&
          Math.min(a.y_mm+a.depth_mm,b.y_mm+b.depth_mm)-Math.max(a.y_mm,b.y_mm)>1)
        throw new Error("Rooms '" + rooms[i].name + "' and '" + rooms[j].name + "' overlap.");
    }
  }

  const compiled = compile(result.planScript, {
    emitSVG: true,
    svgOptions: { showDimensions: true, showLabels: true },
  });
  if (compiled.success !== true || typeof compiled.svg !== "string" || !compiled.svg.includes("<svg"))
    throw new Error("PlanScript failed to compile the solved layout to an SVG preview.");

  const openings = (result.state.openings ?? []).map((opening, i) => ({
    id: "opening-" + (i + 1),
    kind: opening.type,
    width_mm: Math.round(Number(opening.width ?? 0) * 1000),
    room_id: opening.roomId ?? "",
    wall: opening.edge ?? "",
    offset_mm: 0,
    position_ratio: Number(opening.position ?? 0),
    dimension_status: "proposed",
  }));
  return {
    id: name,
    profile: name,
    score: Number(result.score.total),
    room_count: rooms.length,
    rooms,
    openings,
    plan_script: result.planScript,
    preview_svg: compiled.svg,
    warnings: result.warnings ?? [],
    validation: {
      solver_success: true,
      no_room_overlap: true,
      inside_confirmed_footprint: true,
      reachability_gate: intent.hard.allRoomsReachable !== false,
      dimension_status: "proposed",
    },
  };
}

function geometryKey(item) {
  return item.rooms.map(room => [
    room.id, room.rect.x_mm, room.rect.y_mm,
    room.rect.width_mm, room.rect.depth_mm,
  ].join(":")).sort().join("|");
}

try {
  const input = JSON.parse(fs.readFileSync(0, "utf8"));
  if (!input || typeof input !== "object" || !input.intent)
    throw new Error("Expected JSON input with an intent object.");
  const raw = JSON.stringify(input.intent);
  parseAndValidateIntent(raw);
  const profiles = input.profiles ?? ["traditional", "mirrored", "open"];
  if (!Array.isArray(profiles) || profiles.length < 1 || profiles.length > 3)
    throw new Error("profiles must contain 1 to 3 named alternatives.");
  const alternatives = [];
  const keys = new Set();
  const failures = [];
  for (const profile of profiles) {
    const intent = applyProfile(input.intent, profile);
    const solved = solve(intent, {
      variants: 24,
      repair: true,
      generateCorridor: true,
      fillGaps: false,
      inspect: true,
    });
    try {
      const item = inspect(profile, intent, solved);
      const key = geometryKey(item);
      if (!keys.has(key)) {
        keys.add(key);
        alternatives.push(item);
      }
    } catch (error) {
      failures.push({
        profile,
        error: error instanceof Error ? error.message : String(error),
        solver_success: solved.success,
        unplaced: solved.state?.unplaced ?? [],
        placement_failures: solved.state?.failureReasons ?? [],
        reachability_violations: solved.violations ?? [],
        partial_rooms: [...(solved.partialState?.placed?.values?.() ?? [])].map(room => ({
          id: room.id,
          type: room.type,
          rect: room.rect,
        })),
        partial_openings: solved.partialState?.openings ?? [],
        warnings: solved.warnings ?? [],
      });
    }
  }
  if (alternatives.length === 0)
    throw new Error("No valid alternative was found: " + JSON.stringify(failures));
  process.stdout.write(JSON.stringify({
    schema_version: "1.0.0",
    engine: "PlanScript",
    engine_revision: "6b0a0c08ec4e58ac8001681833fd03546cd144ab",
    unit_conversion: "metres_to_millimetres",
    alternatives,
    failed_profiles: failures,
    result: "VALIDATED_2D_LAYOUT_PROPOSALS",
    native_application_execution: "not_performed",
  }));
} catch (error) {
  fail(error instanceof Error ? error.stack ?? error.message : String(error));
}
