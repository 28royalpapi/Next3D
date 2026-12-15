#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const bridge = path.join(root, "adapters/universal-host/planscript_bridge.mjs");
const fixtures = path.join(root, "research/floorplanning/fixtures");
const outputs = [];

function assert(ok, message) {
  if (!ok) throw new Error(message);
}
function run(name) {
  const input = path.join(fixtures, name);
  const child = spawnSync(process.execPath, [bridge, input], { encoding: "utf8" });
  assert(child.status === 0, child.stderr || ("Bridge failed for " + name));
  const data = JSON.parse(child.stdout);
  assert(data.schema_version === "1.0.0" && data.units === "mm", "Missing stable millimetre contract.");
  assert(data.approval_required === true, "Unapproved layouts must remain proposals.");
  assert(data.preview_svg.includes("<svg"), "Missing compiled SVG preview.");
  assert(data.rooms.length >= 7, "Expected all required rooms plus generated circulation.");
  const ids = new Set(data.rooms.map(room => room.id));
  for (const id of ["foyer", "central_stairwell", "living", "dining", "kitchen", "master_bedroom", "bedroom_2", "bathroom", "hall"]) {
    assert(ids.has(id), "Required room missing: " + id);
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
  return data;
}
try {
  outputs.push(run("two-bedroom-central-stair-a.json"));
  outputs.push(run("two-bedroom-central-stair-b.json"));
  const a = outputs[0].rooms.map(r => [r.id, r.rect.x_mm, r.rect.y_mm, r.rect.width_mm, r.rect.depth_mm]).join("|");
  const b = outputs[1].rooms.map(r => [r.id, r.rect.x_mm, r.rect.y_mm, r.rect.width_mm, r.rect.depth_mm]).join("|");
  assert(a !== b, "Alternative design briefs produced identical layouts.");
  console.log("NEXTAI_PLANSCRIPT_BRIDGE=PASS");
  console.log("cases=2 rooms=" + outputs.reduce((n, x) => n + x.rooms.length, 0) + " units=mm svg=2");
} catch (error) {
  process.stderr.write((error instanceof Error ? error.stack : String(error)) + "\n");
  process.exitCode = 1;
}
