#!/usr/bin/env node
/**
 * Isolated acceptance for the production grid allocation branch.
 * This bypasses the heuristic free-placement solver and tests the user's
 * explicit named-box / grid-line workflow directly through planscript_bridge.
 */
import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const bridge = path.join(root, "adapters/universal-host/planscript_bridge.mjs");

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

function runGrid(plan, label) {
  const child = spawnSync(process.execPath, [bridge, JSON.stringify({layout_mode:"grid_based"})], {
    input:JSON.stringify(plan), encoding:"utf8", maxBuffer:64*1024*1024
  });
  assert(child.status === 0, label + ": " + (child.stderr || "bridge returned a non-zero exit code"));
  return JSON.parse(child.stdout);
}

function expectGridFailure(plan, expression, label) {
  const child = spawnSync(process.execPath, [bridge, JSON.stringify({layout_mode:"grid_based"})], {
    input:JSON.stringify(plan), encoding:"utf8", maxBuffer:64*1024*1024
  });
  assert(child.status !== 0, label + ": invalid layout unexpectedly passed");
  assert(expression.test(child.stderr), label + ": unexpected error: " + child.stderr);
}

function mansionPlan() {
  return {
    schema_version:"1.0.0", units:"mm",
    building_name:"Custom Mansion Space-by-Space Grid",
    building_type:"residential", storey_name:"Ground Floor",
    wall_height_mm:3300, wall_thickness_mm:200,
    envelope:{width_mm:12000,depth_mm:8000},
    grid:{
      x_axes:[{id:"A",coordinate_mm:0},{id:"B",coordinate_mm:4000},
              {id:"C",coordinate_mm:8000},{id:"D",coordinate_mm:12000}],
      y_axes:[{id:"1",coordinate_mm:0},{id:"2",coordinate_mm:4000},
              {id:"3",coordinate_mm:8000}]
    },
    rooms:[
      {id:"foyer",name:"Entrance Foyer",space_type:"foyer",is_entry:true,
       rect:{x_mm:0,y_mm:0,width_mm:4000,depth_mm:4000},
       adjacent_to:["Main Hall","Main Living Room"],
       grid_ref:{x_start:"A",x_end:"B",y_start:"1",y_end:"2"}},
      {id:"hall",name:"Main Hall",space_type:"hall",
       rect:{x_mm:0,y_mm:4000,width_mm:4000,depth_mm:4000},
       adjacent_to:["Entrance Foyer","Dog-leg Stair Core"],
       grid_ref:{x_start:"A",x_end:"B",y_start:"2",y_end:"3"}},
      {id:"living",name:"Main Living Room",space_type:"living",target_area_m2:20,
       rect:{x_mm:4000,y_mm:0,width_mm:4000,depth_mm:4000},
       adjacent_to:["Entrance Foyer","Dog-leg Stair Core","Shared Bathroom"],
       grid_ref:{x_start:"B",x_end:"C",y_start:"1",y_end:"2"}},
      {id:"stair",name:"Dog-leg Stair Core",space_type:"stairwell",
       rect:{x_mm:4000,y_mm:4000,width_mm:4000,depth_mm:4000},
       adjacent_to:["Main Hall","Main Living Room","Master Bedroom"],
       grid_ref:{x_start:"B",x_end:"C",y_start:"2",y_end:"3"}},
      {id:"bath",name:"Shared Bathroom",space_type:"bath",
       rect:{x_mm:8000,y_mm:0,width_mm:4000,depth_mm:4000},
       adjacent_to:["Main Living Room"],
       grid_ref:{x_start:"C",x_end:"D",y_start:"1",y_end:"2"}},
      {id:"bedroom",name:"Master Bedroom",space_type:"bedroom",
       rect:{x_mm:8000,y_mm:4000,width_mm:4000,depth_mm:4000},
       adjacent_to:["Dog-leg Stair Core"],
       grid_ref:{x_start:"C",x_end:"D",y_start:"2",y_end:"3"}}
    ]
  };
}

function oneHundredOneRoomPlan() {
  const intervalCount = 101;
  const step = 900;
  const width = intervalCount * step;
  const xAxes = Array.from({length:intervalCount + 1}, (_, i) => ({
    id:"X" + i, coordinate_mm:i * step
  }));
  const yAxes = [
    {id:"Y0",coordinate_mm:0},
    {id:"Y1",coordinate_mm:2000},
    {id:"Y2",coordinate_mm:3500},
    {id:"Y3",coordinate_mm:10000}
  ];
  const rooms = [
    {id:"entry",name:"Entrance Foyer",space_type:"foyer",is_entry:true,
     rect:{x_mm:0,y_mm:0,width_mm:step,depth_mm:2000},
     adjacent_to:["Main Corridor"],
     grid_ref:{x_start:"X0",x_end:"X1",y_start:"Y0",y_end:"Y1"}},
    {id:"corridor",name:"Main Corridor",space_type:"corridor",
     rect:{x_mm:0,y_mm:2000,width_mm:width,depth_mm:1500},
     adjacent_to:[],
     grid_ref:{x_start:"X0",x_end:"X101",y_start:"Y1",y_end:"Y2"}}
  ];
  for (let i = 0; i < intervalCount; i++) {
    rooms.push({
      id:"zone-" + (i + 1),
      name:"Custom Zone " + String(i + 1).padStart(3,"0"),
      space_type:i === 0 ? "office" : "room",
      rect:{x_mm:i * step,y_mm:3500,width_mm:step,depth_mm:6500},
      adjacent_to:["Main Corridor"],
      grid_ref:{x_start:"X" + i,x_end:"X" + (i + 1),y_start:"Y2",y_end:"Y3"}
    });
  }
  return {
    schema_version:"1.0.0",units:"mm",
    building_name:"Variable Count Grid Stress Test",
    building_type:"commercial",storey_name:"Ground Floor",
    wall_height_mm:3000,wall_thickness_mm:200,
    envelope:{width_mm:width,depth_mm:10000},
    grid:{x_axes:xAxes,y_axes:yAxes},
    rooms
  };
}

try {
  const mansion = mansionPlan();
  const result = runGrid(mansion, "mansion six-space acceptance");
  assert(result.engine?.name === "NextAI Grid Allocation Validator",
    "Mansion custom grid was routed to the auto-placement solver.");
  assert(result.rooms.length === 6, "Mansion grid lost user-defined spaces.");
  assert(result.solver_access?.connected_room_count === 6,
    "Mansion has an occupiable room without an entry path.");
  assert(result.solver_access?.native_doors_created === false,
    "Grid adjacency candidates were misreported as native doors.");
  assert(result.rooms.find(room => room.id === "stair")?.space_type === "stairwell",
    "User-defined dog-leg stair core name/type was not preserved.");
  assert(result.solver_access?.door_connection_candidates.length >= 6,
    "Requested shared-boundary connections were not calculated.");
  assert(result.warnings?.length === 1 && result.warnings[0].includes("Main Living Room"),
    "Target-area review warning was not produced.");

  const impossible = mansionPlan();
  impossible.rooms.find(room => room.id === "bedroom").adjacent_to = ["Entrance Foyer"];
  expectGridFailure(impossible, /Requested adjacency .*not physically possible/,
    "impossible stair/bedroom adjacency");

  const disconnected = mansionPlan();
  disconnected.rooms.find(room => room.id === "stair").adjacent_to = ["Main Hall","Main Living Room"];
  disconnected.rooms.find(room => room.id === "bedroom").adjacent_to = [];
  expectGridFailure(disconnected, /no verified access path/,
    "disconnected custom bedroom");

  const large = oneHundredOneRoomPlan();
  const largeResult = runGrid(large, "101-room grid acceptance");
  assert(largeResult.rooms.length === 103, "The 101-room stress case lost requested spaces.");
  assert(largeResult.solver_access?.connected_room_count === 103,
    "The 101-room grid graph did not connect all spaces from the entry.");
  assert(largeResult.solver_access?.native_doors_created === false,
    "Large-grid adjacency must remain distinct from actual native door creation.");

  console.log("NEXTAI_CUSTOM_GRID_SPACE_ACCEPTANCE=PASS");
  console.log(JSON.stringify({
    mansion:{named_spaces:result.rooms.length,connected:result.solver_access.connected_room_count,
      adjacency_candidates:result.solver_access.door_connection_candidates.length},
    large_grid:{rooms:largeResult.rooms.length,connected:largeResult.solver_access.connected_room_count},
    negative_tests:["impossible adjacency rejected","unreachable space rejected"]
  },null,2));
} catch (error) {
  process.stderr.write((error instanceof Error ? error.stack : String(error)) + "\n");
  process.exitCode = 1;
}
