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
    envelope: {width_mm: 24000, depth_mm: 24000},
    rooms: [
      {id:"foyer",name:"Entrance Foyer",room_type:"foyer",
       rect:{x_mm:10000,y_mm:0,width_mm:4000,depth_mm:4000}},
      {id:"hall",name:"Main Hall",room_type:"hall",
       rect:{x_mm:10000,y_mm:4000,width_mm:4000,depth_mm:8000}},
      {id:"living",name:"Living Room",room_type:"living",
       rect:{x_mm:14000,y_mm:4000,width_mm:10000,depth_mm:8000}},
      {id:"bedroom",name:"Bedroom 1",room_type:"bedroom",
       rect:{x_mm:0,y_mm:4000,width_mm:10000,depth_mm:8000}},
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

  const mansionGrid = {
    ...gridProposal,
    building_name: "Custom Mansion Space-by-Space Grid",
    envelope: {width_mm:12000,depth_mm:8000},
    grid: {
      x_axes:[{id:"A",coordinate_mm:0},{id:"B",coordinate_mm:4000},
              {id:"C",coordinate_mm:8000},{id:"D",coordinate_mm:12000}],
      y_axes:[{id:"1",coordinate_mm:0},{id:"2",coordinate_mm:4000},
              {id:"3",coordinate_mm:8000}]
    },
    rooms: [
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
  const mansionRun = spawnSync(process.execPath, [bridge, JSON.stringify({layout_mode:"grid_based"})], {
    input:JSON.stringify(mansionGrid),encoding:"utf8",maxBuffer:32*1024*1024
  });
  assert(mansionRun.status === 0, mansionRun.stderr || "Custom mansion grid layout failed.");
  const mansionResult = JSON.parse(mansionRun.stdout);
  assert(mansionResult.rooms.length === 6, "Custom grid lost one or more user-named spaces.");
  assert(mansionResult.solver_access?.connected_room_count === 6,
    "Custom mansion graph did not connect every occupiable space to the entry.");
  assert(mansionResult.solver_access?.door_connection_candidates.length >= 6,
    "Requested room/stair adjacencies were not retained as shared-boundary candidates.");
  assert(mansionResult.rooms.find(room=>room.id==="stair")?.space_type === "stairwell",
    "The staircase core was not preserved as its own named space.");
  assert(mansionResult.warnings.length === 1 && mansionResult.warnings[0].includes("Main Living Room"),
    "Target-area deviation was not surfaced as a review warning.");
  assert(mansionResult.solver_access?.native_doors_created === false,
    "Shared-boundary candidates must not be misrepresented as native doors.");

  const impossibleMansion = JSON.parse(JSON.stringify(mansionGrid));
  impossibleMansion.rooms.find(room=>room.id==="stair").adjacent_to = ["Main Hall","Main Living Room"];
  impossibleMansion.rooms.find(room=>room.id==="bedroom").adjacent_to = ["Entrance Foyer"];
  const impossibleRun = spawnSync(process.execPath, [bridge, JSON.stringify({layout_mode:"grid_based"})], {
    input:JSON.stringify(impossibleMansion),encoding:"utf8",maxBuffer:32*1024*1024
  });
  assert(impossibleRun.status !== 0 &&
    /Requested adjacency .*not physically possible/.test(impossibleRun.stderr),
    "A physically impossible named stair/room adjacency was not rejected.");

  const disconnectedMansion = JSON.parse(JSON.stringify(mansionGrid));
  disconnectedMansion.rooms.find(room=>room.id==="stair").adjacent_to = ["Main Hall","Main Living Room"];
  disconnectedMansion.rooms.find(room=>room.id==="bedroom").adjacent_to = [];
  const disconnectedRun = spawnSync(process.execPath, [bridge, JSON.stringify({layout_mode:"grid_based"})], {
    input:JSON.stringify(disconnectedMansion),encoding:"utf8",maxBuffer:32*1024*1024
  });
  assert(disconnectedRun.status !== 0 &&
    /no verified access path/.test(disconnectedRun.stderr),
    "A custom room with no path from the entry was not rejected.");

  // Native connectors and the shared floor-plan contract accept up to 500
  // named spaces per level. Exercise a >100-room grid plan end-to-end so the
  // older free-placement limit cannot silently cap custom mansion layouts.
  const manyRoomCount = 101;
  const manyColumns = 11;
  const manyRows = 10;
  const manyRoomPlan = {
    schema_version:"1.0.0", units:"mm",
    building_name:"101-Space Grid Capacity Acceptance",
    building_type:"other", storey_name:"Ground Floor",
    wall_height_mm:3000, wall_thickness_mm:200,
    envelope:{width_mm:manyColumns*1000,depth_mm:manyRows*1000},
    grid:{
      x_axes:Array.from({length:manyColumns+1},(_,i)=>({id:"X"+i,coordinate_mm:i*1000})),
      y_axes:Array.from({length:manyRows+1},(_,i)=>({id:"Y"+i,coordinate_mm:i*1000}))
    },
    rooms:Array.from({length:manyRoomCount},(_,i)=>{
      const col=i%manyColumns, row=Math.floor(i/manyColumns);
      return {
        id:"space-"+(i+1),name:"Space "+(i+1),space_type:"room",
        is_entry:i===0,
        rect:{x_mm:col*1000,y_mm:row*1000,width_mm:1000,depth_mm:1000},
        grid_ref:{x_start:"X"+col,x_end:"X"+(col+1),y_start:"Y"+row,y_end:"Y"+(row+1)}
      };
    })
  };
  const manyRun=spawnSync(process.execPath,[bridge,JSON.stringify({layout_mode:"grid_based"})],{
    input:JSON.stringify(manyRoomPlan),encoding:"utf8",maxBuffer:32*1024*1024
  });
  assert(manyRun.status===0,manyRun.stderr||"101-space grid allocation was rejected.");
  const manyResult=JSON.parse(manyRun.stdout);
  assert(manyResult.rooms.length===manyRoomCount,"The grid bridge did not preserve all 101 named spaces.");
  assert(manyResult.solver_access?.connected_room_count===manyRoomCount,
    "The 101-space connected grid was not fully reachable from its entry.");
  assert(manyResult.solver_access?.native_doors_created===false,
    "Grid adjacency must not be represented as native door creation.");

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

  const roomsById = new Map(convertedResult.rooms.map(room => [room.id, room]));
  const openingSignature = opening => [
    opening.kind, opening.room_id, opening.connects_to || "exterior",
    opening.edge, opening.position?.x_mm, opening.position?.y_mm, opening.width_mm
  ].join("|");
  const signatures = convertedResult.openings.map(openingSignature);
  assert(new Set(signatures).size === signatures.length,
    "Production bridge emitted duplicate door/window openings.");
  const planScriptOpeningCount = (convertedResult.plan_script.match(/^\s*opening (?:door|window) /gm) || []).length;
  assert(planScriptOpeningCount === convertedResult.openings.length,
    "PlanScript text and normalized opening schedule contain different opening counts.");

  for (const opening of convertedResult.openings) {
    assert(["door","window"].includes(opening.kind), "Bridge emitted an unsupported opening type.");
    assert(["north","south","east","west"].includes(opening.edge), "Bridge omitted the opening's wall edge.");
    assert(["horizontal","vertical"].includes(opening.orientation), "Bridge omitted the opening orientation.");
    assert(Number.isFinite(opening.position?.x_mm) && Number.isFinite(opening.position?.y_mm),
      "Bridge did not resolve a real millimetre coordinate for an opening.");
    assert(opening.position.x_mm >= -1 && opening.position.x_mm <= convertedResult.envelope.width_mm + 1,
      "Opening X coordinate lies outside the building envelope.");
    assert(opening.position.y_mm >= -1 && opening.position.y_mm <= convertedResult.envelope.depth_mm + 1,
      "Opening Y coordinate lies outside the building envelope.");
    assert(roomsById.has(opening.room_id), "Opening refers to an unknown source room.");
    if (opening.connects_to) {
      assert(roomsById.has(opening.connects_to), "Opening refers to an unknown adjacent room.");
      const a = roomsById.get(opening.room_id).rect;
      const b = roomsById.get(opening.connects_to).rect;
      const onVertical = (
        Math.abs(a.x_mm + a.width_mm - b.x_mm) <= 2 ||
        Math.abs(a.x_mm - (b.x_mm + b.width_mm)) <= 2
      ) && opening.orientation === "vertical" &&
        Math.abs(opening.position.x_mm - (
          Math.abs(a.x_mm + a.width_mm - b.x_mm) <= 2
            ? (a.x_mm + a.width_mm + b.x_mm) / 2
            : (a.x_mm + b.x_mm + b.width_mm) / 2
        )) <= 2;
      const onHorizontal = (
        Math.abs(a.y_mm + a.depth_mm - b.y_mm) <= 2 ||
        Math.abs(a.y_mm - (b.y_mm + b.depth_mm)) <= 2
      ) && opening.orientation === "horizontal" &&
        Math.abs(opening.position.y_mm - (
          Math.abs(a.y_mm + a.depth_mm - b.y_mm) <= 2
            ? (a.y_mm + a.depth_mm + b.y_mm) / 2
            : (a.y_mm + b.y_mm + b.depth_mm) / 2
        )) <= 2;
      assert(onVertical || onHorizontal, "Internal opening is not located on the shared wall of its two rooms.");
    } else {
      assert(opening.is_exterior === true, "An opening without an adjacent room must be marked exterior.");
    }
  }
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
