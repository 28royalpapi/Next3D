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
  const proposal = {
    schema_version: "1.0.0",
    units: "mm",
    building_name: "Bridge Conversion Test",
    building_type: "residential",
    storey_name: "Ground Floor",
    wall_height_mm: 3000,
    wall_thickness_mm: 200,
    envelope: {width_mm: 24000, depth_mm: 18000},
    rooms: [
      {id:"foyer",name:"Entrance Foyer",room_type:"foyer",
       rect:{x_mm:10000,y_mm:0,width_mm:4000,depth_mm:4000}},
      {id:"hall",name:"Main Hall",room_type:"hall",
       rect:{x_mm:10000,y_mm:4000,width_mm:4000,depth_mm:10000}},
      {id:"living",name:"Living Room",room_type:"living",
       rect:{x_mm:14000,y_mm:4000,width_mm:10000,depth_mm:10000}},
      {id:"bedroom",name:"Bedroom 1",room_type:"bedroom",
       rect:{x_mm:0,y_mm:4000,width_mm:10000,depth_mm:10000}},
    ],
  };
  const gridProposal = {
    schema_version: "1.0.0",
    units: "mm",
    building_name: "Grid Allocation Test",
    building_type: "residential",
    storey_name: "Ground Floor",
    wall_height_mm: 3000,
    wall_thickness_mm: 200,
    envelope: {width_mm: 18000, depth_mm: 14000},
    grid: {
      x_axes: [
        {id:"A",coordinate_mm:0},{id:"B",coordinate_mm:8000},
        {id:"C",coordinate_mm:10000},{id:"D",coordinate_mm:18000}
      ],
      y_axes: [
        {id:"1",coordinate_mm:0},{id:"2",coordinate_mm:4000},
        {id:"3",coordinate_mm:10000}
      ]
    },
    rooms: [
      {id:"foyer",name:"Entrance Foyer",room_type:"foyer",
       rect:{x_mm:8000,y_mm:0,width_mm:2000,depth_mm:4000},
       grid_ref:{x_start:"B",x_end:"C",y_start:"1",y_end:"2"}},
      {id:"hall",name:"Main Hall",room_type:"hall",
       rect:{x_mm:8000,y_mm:4000,width_mm:2000,depth_mm:6000},
       grid_ref:{x_start:"B",x_end:"C",y_start:"2",y_end:"3"}},
      {id:"living",name:"Living Room",room_type:"living",
       rect:{x_mm:10000,y_mm:4000,width_mm:8000,depth_mm:6000},
       grid_ref:{x_start:"C",x_end:"D",y_start:"2",y_end:"3"}},
      {id:"bedroom",name:"Bedroom 1",room_type:"bedroom",
       rect:{x_mm:0,y_mm:4000,width_mm:8000,depth_mm:6000},
       grid_ref:{x_start:"A",x_end:"B",y_start:"2",y_end:"3"}}
    ]
  };
  const gridRun = spawnSync(process.execPath, [bridge, JSON.stringify({layout_mode:"grid_based"})], {
    input: JSON.stringify(gridProposal), encoding:"utf8", maxBuffer:32*1024*1024
  });
  assert(gridRun.status === 0, gridRun.stderr || "Grid layout validation failed.");
  const gridResult = JSON.parse(gridRun.stdout);
  assert(gridResult.engine?.name === "NextAI Grid Allocation Validator",
    "Grid-defined layout was sent through a free-placement solver.");
  assert(gridResult.rooms[0].rect.x_mm === 8000 && gridResult.rooms[0].rect.width_mm === 2000,
    "Grid-defined room geometry was not preserved.");
  assert(gridResult.solver_access?.connected_room_count === 4,
    "Grid adjacency graph did not connect all allocated rooms.");
  assert(gridResult.solver_access?.native_doors_created === false,
    "Grid validator must not claim native door creation.");

  const converted = spawnSync(process.execPath, [bridge], {
    input: JSON.stringify(proposal),
    encoding: "utf8",
    maxBuffer: 32 * 1024 * 1024,
  });
  assert(converted.status === 0, converted.stderr || "NextAI floor-plan contract conversion failed.");
  const convertedResult = JSON.parse(converted.stdout);
  assert(convertedResult.engine?.name === "PlanScript", "NextAI plan did not pass through PlanScript.");
  assert(convertedResult.solver_access?.all_rooms_reachable_required === true,
    "Production bridge did not require room reachability.");
  const requiredLinks = new Map(
    (convertedResult.solver_access?.required_access_links || [])
      .map(link => [link.room_id, link.needs_access_from])
  );
  assert(requiredLinks.get("foyer")?.includes("hall"),
    "Bridge failed to retain the foyer-to-hall access requirement.");
  assert(requiredLinks.get("bedroom")?.includes("hall"),
    "Bridge failed to retain the bedroom-to-hall access requirement.");
  assert(convertedResult.rooms.length >= proposal.rooms.length, "Converted solver omitted requested spaces.");
  assert(convertedResult.solver_access?.door_count >= 1, "Converted solver did not produce door connectivity.");
  console.log("NEXTAI_PLANSCRIPT_BRIDGE=PASS");
  console.log("cases=" + outputs.length + " requested_rooms=" + totalRequested +
    " placed_rooms=" + totalPlaced + " units=mm svg=" + outputs.length);
} catch (error) {
  process.stderr.write((error instanceof Error ? error.stack : String(error)) + "\n");
  process.exitCode = 1;
}
