#!/usr/bin/env node
import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const bridge = path.join(root, "adapters/universal-host/planscript_bridge.mjs");
const roomCount = 500;
const columns = 20;
const rows = 25;
const plan = {
  schema_version: "1.0.0",
  units: "mm",
  building_name: "500-Space Grid Capacity Acceptance",
  building_type: "other",
  storey_name: "Ground Floor",
  wall_height_mm: 3000,
  wall_thickness_mm: 200,
  envelope: { width_mm: columns * 1000, depth_mm: rows * 1000 },
  grid: {
    x_axes: Array.from({ length: columns + 1 }, (_, i) => ({ id: "X" + i, coordinate_mm: i * 1000 })),
    y_axes: Array.from({ length: rows + 1 }, (_, i) => ({ id: "Y" + i, coordinate_mm: i * 1000 }))
  },
  rooms: Array.from({ length: roomCount }, (_, i) => {
    const x = i % columns;
    const y = Math.floor(i / columns);
    return {
      id: "space-" + (i + 1),
      name: "Space " + (i + 1),
      space_type: "room",
      is_entry: i === 0,
      rect: { x_mm: x * 1000, y_mm: y * 1000, width_mm: 1000, depth_mm: 1000 },
      grid_ref: { x_start: "X" + x, x_end: "X" + (x + 1), y_start: "Y" + y, y_end: "Y" + (y + 1) }
    };
  })
};
const run = spawnSync(process.execPath, [bridge, JSON.stringify({ layout_mode: "grid_based" })], {
  input: JSON.stringify(plan),
  encoding: "utf8",
  maxBuffer: 32 * 1024 * 1024
});
if (run.status !== 0) {
  process.stderr.write(run.stderr || "NextAI grid bridge rejected the 500-space plan.\n");
  process.exit(1);
}
const result = JSON.parse(run.stdout);
if (result.rooms?.length !== roomCount) throw new Error("Grid bridge did not preserve all 500 named spaces.");
if (result.solver_access?.connected_room_count !== roomCount) {
  throw new Error("Not all 500 spaces are reachable from the confirmed entry.");
}
if (result.solver_access?.native_doors_created !== false) {
  throw new Error("Grid adjacency must not be misreported as native door creation.");
}
console.log("NEXTAI_GRID_BRIDGE_CAPACITY_500=PASS");
console.log("requested_spaces=" + roomCount + " placed_spaces=" + result.rooms.length +
  " reachable_spaces=" + result.solver_access.connected_room_count);

const circulation = spawnSync(process.execPath, [
  path.join(root, "scripts/test_nextai_circulation_fallback.mjs")
], {
  encoding: "utf8",
  maxBuffer: 32 * 1024 * 1024
});
if (circulation.status !== 0) {
  process.stderr.write(circulation.stderr || "NextAI circulation acceptance failed.\\n");
  process.exit(1);
}
process.stdout.write(circulation.stdout);
