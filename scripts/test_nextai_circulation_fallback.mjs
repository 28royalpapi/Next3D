#!/usr/bin/env node
import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const bridge = path.join(root, "adapters/universal-host/planscript_bridge.mjs");

function room(id, type, x, y, width, depth) {
  return {
    id,
    name: id.replaceAll("_", " ").replace(/\\b\\w/g, value => value.toUpperCase()),
    room_type: type,
    rect: {
      x_mm: x * 1000,
      y_mm: y * 1000,
      width_mm: width * 1000,
      depth_mm: depth * 1000
    }
  };
}

function familyPlan(bedroomCount) {
  const depth = bedroomCount === 5 ? 38000 : 52000;
  const rooms = [
    room("foyer", "foyer", 8, 0, 4, 3),
    room("hall", "hall", 8, 3, 4, (depth - 8000) / 1000),
    room("central_stairwell", "stairwell", 8, depth / 1000 - 5, 4, 4),
    room("dining", "dining", 0, 0, 8, 5),
    room("kitchen", "kitchen", 12, 0, 8, 5)
  ];

  const rowCount = bedroomCount === 5 ? 3 : 5;
  const rowStart = 6.5;
  const rowStep = bedroomCount === 5 ? 6.5 : 7;
  const bedroomDepth = bedroomCount === 5 ? 5.5 : 6;
  let placedBedrooms = 0;
  for (let row = 0; row < rowCount && placedBedrooms < bedroomCount; row++) {
    for (const x of [0, 12]) {
      if (placedBedrooms >= bedroomCount) break;
      rooms.push(room("bedroom_" + (placedBedrooms + 1), "bedroom",
        x, rowStart + row * rowStep, 8, bedroomDepth));
      placedBedrooms++;
    }
  }

  if (bedroomCount === 5) {
    rooms.push(room("bathroom_1", "bath", 0, 26, 8, 4));
    rooms.push(room("bathroom_2", "bath", 12, 26, 8, 4));
    rooms.push(room("living", "living", 12, 30, 8, 5));
  } else {
    rooms.push(room("bathroom_1", "bath", 0, 42.5, 8, 3));
    rooms.push(room("bathroom_2", "bath", 12, 42.5, 8, 3));
    rooms.push(room("living", "living", 0, 46, 8, 5));
  }

  return {
    schema_version: "1.0.0",
    units: "mm",
    building_name: bedroomCount + "-Bedroom Circulation Acceptance",
    building_type: "residential",
    storey_name: "Ground Floor",
    wall_height_mm: 3000,
    wall_thickness_mm: 200,
    envelope: { width_mm: 20000, depth_mm: depth },
    rooms
  };
}

function assertReachable(plan, result, bedroomCount) {
  if (result.rooms?.length !== plan.rooms.length) {
    throw new Error(bedroomCount + "-bedroom solver omitted named spaces: " +
      result.rooms?.length + "/" + plan.rooms.length);
  }
  if (result.solver_access?.status !== "solver_verified") {
    throw new Error(bedroomCount + "-bedroom plan did not return solver reachability verification.");
  }
  const expected = new Set(plan.rooms.map(item => item.id));
  const graph = new Map([...expected].map(id => [id, new Set()]));
  for (const door of result.solver_access.doors || []) {
    if (!door.room_id || !door.connects_to) continue;
    if (!graph.has(door.room_id) || !graph.has(door.connects_to)) {
      throw new Error("Door graph references an unknown space.");
    }
    graph.get(door.room_id).add(door.connects_to);
    graph.get(door.connects_to).add(door.room_id);
  }
  const reached = new Set(["foyer"]);
  const queue = ["foyer"];
  while (queue.length) {
    const current = queue.shift();
    for (const next of graph.get(current) || []) {
      if (!reached.has(next)) {
        reached.add(next);
        queue.push(next);
      }
    }
  }
  const missing = [...expected].filter(id => !reached.has(id));
  if (missing.length) {
    throw new Error(bedroomCount + "-bedroom output has unreachable spaces: " + missing.join(", "));
  }
  if (result.rooms.some(item => item.dimension_status !== "proposed")) {
    throw new Error("Inferred dimensions must remain marked proposed.");
  }
  console.log("NEXTAI_" + bedroomCount + "_BEDROOM_CIRCULATION=PASS");
  console.log("requested_spaces=" + plan.rooms.length +
    " placed_spaces=" + result.rooms.length +
    " door_connections=" + result.solver_access.door_count);
}

for (const bedroomCount of [5, 10]) {
  const plan = familyPlan(bedroomCount);
  const run = spawnSync(process.execPath, [bridge], {
    input: JSON.stringify(plan),
    encoding: "utf8",
    maxBuffer: 32 * 1024 * 1024
  });
  if (run.status !== 0) {
    process.stderr.write(run.stderr || "NextAI circulation fallback failed.\\n");
    process.exit(1);
  }
  assertReachable(plan, JSON.parse(run.stdout), bedroomCount);
}
