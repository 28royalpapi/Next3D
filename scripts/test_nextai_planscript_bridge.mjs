#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const bridge = path.join(root, "adapters/universal-host/planscript_bridge.mjs");
const fixtures = path.join(root, "research/floorplanning/fixtures");

function assert(ok, message) {
  if (!ok) throw new Error(message);
}
function run(name) {
  const input = path.join(fixtures, name);
  const child = spawnSync(process.execPath, [bridge, input], {
    encoding: "utf8",
    maxBuffer: 32 * 1024 * 1024,
  });
  assert(child.status === 0, child.stderr || ("Bridge failed for " + name));
  const data = JSON.parse(child.stdout);
  assert(data.schema_version === "1.0.0" && data.units === "mm", "Missing stable millimetre contract.");
  assert(data.approval_required === true, "Unapproved layouts must remain proposals.");
  assert(data.preview_svg.includes("<svg"), "Missing compiled SVG preview.");

  const expected = JSON.parse(fs.readFileSync(input, "utf8"));
  const ids = new Set(data.rooms.map(room => room.id));
  assert(data.rooms.length >= expected.rooms.length, "Solver lost requested rooms.");
  for (const requested of expected.rooms) {
    assert(ids.has(requested.id), "Required room missing: " + requested.id);
  }
  for (let i = 0; i < data.rooms.length; i++) {
    const a = data.rooms[i].rect;
    assert(a.width_mm > 0 && a.depth_mm > 0, "Non-positive room dimensions.");
    assert(a.x_mm + a.width_mm <= data.envelope.width_mm + 0.01, "Room outside width.");
    assert(a.y_mm + a.depth_mm <= data.envelope.depth_mm + 0.01, "Room outside depth.");
    for (let j = i + 1; j < data.rooms.length; j++) {
      const b = data.rooms[j].rect;
      const ox = Math.min(a.x_mm + a.width_mm, b.x_mm + b.width_mm) - Math.max(a.x_mm, b.x_mm);
      const oy = Math.min(a.y_mm + a.depth_mm, b.y_mm + b.depth_mm) - Math.max(a.y_mm, b.y_mm);
      assert(!(ox > 0.01 && oy > 0.01), "Overlapping rooms: " + data.rooms[i].id + " / " + data.rooms[j].id);
    }
  }
  return {name, data, requestedCount:expected.rooms.length};
}
try {
  const cases = fs.readdirSync(fixtures).filter(file => file.endsWith(".json")).sort();
  assert(cases.length > 0, "No floor-plan fixtures exist.");
  const outputs = cases.map(run);
  const duplicateSchedules = new Map();
  for (const item of outputs) {
    const key = JSON.stringify(item.data.rooms.map(room => room.id).sort());
    if (!duplicateSchedules.has(key)) duplicateSchedules.set(key, []);
    duplicateSchedules.get(key).push(item);
  }
  for (const group of duplicateSchedules.values()) {
    if (group.length < 2) continue;
    const signature = item => item.data.rooms
      .map(room => [room.id, room.rect.x_mm, room.rect.y_mm, room.rect.width_mm, room.rect.depth_mm])
      .sort((a,b)=>a[0].localeCompare(b[0]));
    assert(JSON.stringify(signature(group[0])) !== JSON.stringify(signature(group[1])),
      "Alternative design briefs produced identical layouts.");
  }
  const totalRequested = outputs.reduce((n, item) => n + item.requestedCount, 0);
  const totalPlaced = outputs.reduce((n, item) => n + item.data.rooms.length, 0);
  console.log("NEXTAI_PLANSCRIPT_BRIDGE=PASS");
  console.log("cases=" + outputs.length + " requested_rooms=" + totalRequested +
    " placed_rooms=" + totalPlaced + " units=mm svg=" + outputs.length);
} catch (error) {
  process.stderr.write((error instanceof Error ? error.stack : String(error)) + "\n");
  process.exitCode = 1;
}
