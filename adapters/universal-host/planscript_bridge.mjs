#!/usr/bin/env node
/**
 * NextAI bridge to the pinned PlanScript spatial solver.
 * Input: PlanScript intent JSON file or stdin.
 * Output: stable NextAI floor-plan JSON in millimetres plus SVG preview.
 * The LLM supplies intent; this deterministic bridge owns room placement.
 */
import fs from "node:fs";
import { solve, parseAndValidateIntent, compile } from "./planscript_spatial_solver.mjs";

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

function resolveOpeningPosition(opening, roomById, footprint) {
  const roomId = String(opening.roomId || opening.room_id || "");
  const room = roomById.get(roomId);
  if (!room) throw new Error("Opening references unknown room '" + roomId + "'.");
  const a = rectMm(room);
  const t = Number(opening.position);
  const width = toMm(opening.width);
  if (!Number.isFinite(t) || t < 0 || t > 1 || !Number.isFinite(width) || width <= 0) {
    throw new Error("Opening '" + roomId + "' has an invalid edge position or width.");
  }

  const edge = String(opening.edge || "").toLowerCase();
  const connectsTo = opening.connectsTo || opening.connects_to || null;
  const tolerance = 2;
  let orientation;
  let x;
  let y;

  if (connectsTo) {
    const otherRoom = roomById.get(String(connectsTo));
    if (!otherRoom) throw new Error("Opening connects to unknown room '" + connectsTo + "'.");
    const b = rectMm(otherRoom);
    const overlapX = Math.min(a.x_mm + a.width_mm, b.x_mm + b.width_mm) - Math.max(a.x_mm, b.x_mm);
    const overlapY = Math.min(a.y_mm + a.depth_mm, b.y_mm + b.depth_mm) - Math.max(a.y_mm, b.y_mm);
    const verticalEdges = [
      {edge:"east", gap:Math.abs(a.x_mm + a.width_mm - b.x_mm), x:(a.x_mm + a.width_mm + b.x_mm) / 2, start:Math.max(a.y_mm,b.y_mm), length:overlapY},
      {edge:"west", gap:Math.abs(a.x_mm - (b.x_mm + b.width_mm)), x:(a.x_mm + b.x_mm + b.width_mm) / 2, start:Math.max(a.y_mm,b.y_mm), length:overlapY},
    ];
    const horizontalEdges = [
      {edge:"north", gap:Math.abs(a.y_mm + a.depth_mm - b.y_mm), y:(a.y_mm + a.depth_mm + b.y_mm) / 2, start:Math.max(a.x_mm,b.x_mm), length:overlapX},
      {edge:"south", gap:Math.abs(a.y_mm - (b.y_mm + b.depth_mm)), y:(a.y_mm + b.y_mm + b.depth_mm) / 2, start:Math.max(a.x_mm,b.x_mm), length:overlapX},
    ];
    const candidates = [...verticalEdges, ...horizontalEdges]
      .filter(item => item.gap <= tolerance && item.length >= width - tolerance);
    const selected = candidates.find(item => item.edge === edge) || candidates[0];
    if (!selected) {
      throw new Error("Opening between '" + roomId + "' and '" + connectsTo + "' does not lie on a shared wall wide enough for its width.");
    }
    orientation = ["east","west"].includes(selected.edge) ? "vertical" : "horizontal";
    const along = selected.start + selected.length * t;
    if (along - width / 2 < selected.start - tolerance ||
        along + width / 2 > selected.start + selected.length + tolerance) {
      throw new Error("Opening between '" + roomId + "' and '" + connectsTo + "' falls outside its shared wall segment.");
    }
    if (orientation === "vertical") {
      x = selected.x;
      y = along;
    } else {
      x = along;
      y = selected.y;
    }
    if (x == null || y == null || !Number.isFinite(x) || !Number.isFinite(y)) {
      throw new Error("Opening between '" + roomId + "' and '" + connectsTo + "' has no valid wall coordinate.");
    }
    return {edge:selected.edge,orientation,x_mm:Number(x.toFixed(3)),y_mm:Number(y.toFixed(3)),is_exterior:false};
  }

  const limits = {
    south:{orientation:"horizontal",x:a.x_mm + a.width_mm * t,y:a.y_mm,valid:Math.abs(a.y_mm - footprint.min_y_mm) <= tolerance},
    north:{orientation:"horizontal",x:a.x_mm + a.width_mm * t,y:a.y_mm + a.depth_mm,valid:Math.abs(a.y_mm + a.depth_mm - footprint.max_y_mm) <= tolerance},
    west:{orientation:"vertical",x:a.x_mm,y:a.y_mm + a.depth_mm * t,valid:Math.abs(a.x_mm - footprint.min_x_mm) <= tolerance},
    east:{orientation:"vertical",x:a.x_mm + a.width_mm,y:a.y_mm + a.depth_mm * t,valid:Math.abs(a.x_mm + a.width_mm - footprint.max_x_mm) <= tolerance},
  };
  const selected = limits[edge];
  if (!selected || !selected.valid) {
    throw new Error("Exterior opening on '" + roomId + "' does not lie on the declared building footprint edge.");
  }
  const edgeLength = ["north","south"].includes(edge) ? a.width_mm : a.depth_mm;
  const along = edgeLength * t;
  if (along - width / 2 < -tolerance || along + width / 2 > edgeLength + tolerance) {
    throw new Error("Exterior opening on '" + roomId + "' falls outside the room's exterior wall segment.");
  }
  return {edge,orientation:selected.orientation,x_mm:Number(selected.x.toFixed(3)),y_mm:Number(selected.y.toFixed(3)),is_exterior:true};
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
  if (/study|office/.test(raw)) return "office";
  return "other";
}

function sharesWall(a, b, tolerance = 250) {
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
  if (plan.rooms.length < 1 || plan.rooms.length > 500) {
    throw new Error("NextAI floor-plan must contain between 1 and 500 requested rooms.");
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
  const mainHallId = sourceRooms.find(item => item.type === "hall")?.room.id ?? null;
  const foyerId = sourceRooms.find(item => item.type === "foyer")?.room.id ?? null;
  const mainCirculationId = mainHallId || foyerId;

  const rooms = sourceRooms.map(item => {
    const {room, type, width: roomWidth, depth: roomDepth, area} = item;
    const adjacentTo = sourceRooms
      .filter(other => other.room.id !== room.id &&
        sharesWall(room.rect, other.room.rect))
      .map(other => other.room.id);
    const preferredBands = ["bedroom", "bath"].includes(type) ? ["private"] :
      ["foyer", "hall", "stairwell"].includes(type) ? ["center"] : ["public"];
    const preferredDepths = type === "foyer" ? ["front"] :
      ["bedroom", "bath"].includes(type) ? ["middle", "rear"] :
      type === "kitchen" ? ["rear", "middle"] : ["front", "middle"];
    const isCirculation = ["foyer", "hall", "stairwell"].includes(type);

    // The LLM's suggested hall rectangle is a target, not a measured space.
    // Keep circulation flexible so an oversized generated corridor cannot make
    // an otherwise feasible family home impossible to place.
    const hallTargetArea = Math.min(width * depth * 0.12, Math.max(6, Math.min(area, 24)));
    const hasConfirmedTargetArea = room.target_area_m2 != null;
    const confirmedTargetArea = hasConfirmedTargetArea ? Number(room.target_area_m2) : null;
    if (hasConfirmedTargetArea && (!Number.isFinite(confirmedTargetArea) || confirmedTargetArea <= 0)) {
      throw new Error("Room '" + String(room.name || room.id) + "' has an invalid confirmed target_area_m2.");
    }
    const targetArea = hasConfirmedTargetArea
      ? confirmedTargetArea
      : (type === "hall" ? Number(hallTargetArea.toFixed(2)) : Number(area.toFixed(2)));
    const areaTolerance = Math.max(0.25, targetArea * 0.15);
    const requestedMinimum = room.min_area_m2 == null ? null : Number(room.min_area_m2);
    const requestedMaximum = room.max_area_m2 == null ? null : Number(room.max_area_m2);
    if (requestedMinimum != null && (!Number.isFinite(requestedMinimum) || requestedMinimum <= 0)) {
      throw new Error("Room '" + String(room.name || room.id) + "' has an invalid min_area_m2.");
    }
    if (requestedMaximum != null && (!Number.isFinite(requestedMaximum) || requestedMaximum <= 0)) {
      throw new Error("Room '" + String(room.name || room.id) + "' has an invalid max_area_m2.");
    }
    if (requestedMinimum != null && requestedMaximum != null && requestedMinimum > requestedMaximum) {
      throw new Error("Room '" + String(room.name || room.id) + "' has min_area_m2 above max_area_m2.");
    }
    const spec = {
      id: String(room.id),
      type,
      label: String(room.name || room.id),
      minArea: requestedMinimum != null
        ? requestedMinimum
        : Math.max(2, targetArea - areaTolerance),
      targetArea,
      minWidth: type === "hall" ? 1.2 : Math.max(0.9, Number((roomWidth * 0.65).toFixed(2))),
      minHeight: type === "hall" ? 1.2 : Math.max(0.9, Number((roomDepth * 0.65).toFixed(2))),
      maxWidth: type === "hall" ? width : Math.min(width, Math.max(roomWidth * 1.45, roomWidth + 0.75)),
      maxHeight: type === "hall" ? depth : Math.min(depth, Math.max(roomDepth * 1.45, roomDepth + 0.75)),
      preferredBands,
      preferredDepths,
      mustTouchExterior: ["living", "dining", "kitchen", "bedroom", "office"].includes(type),
      adjacentTo,
    };
    if (isCirculation) spec.isCirculation = true;

    // Explicit user access instructions always win. Otherwise require direct
    // circulation access only when the proposed source rectangles already share
    // a usable boundary. All other links remain solver constraints/preferences;
    // forcing every room directly onto one hall can make a valid plan impossible.
    const explicitAccess = room.needs_access_from ?? room.needsAccessFrom;
    if (Array.isArray(explicitAccess) && explicitAccess.length > 0) {
      spec.needsAccessFrom = explicitAccess.map(value => String(value));
    } else {
      const isEnsuite = room.is_ensuite === true || type === "ensuite" ||
        (type === "bath" && adjacentTo.length === 1 &&
          sourceRooms.find(other => other.room.id === adjacentTo[0])?.type === "bedroom");
      if (!isEnsuite) {
        const directCirculationAccess = adjacentTo.filter(id => {
          const adjacent = sourceRooms.find(other => other.room.id === id);
          return adjacent && ["hall", "corridor", "foyer"].includes(adjacent.type);
        });
        if (directCirculationAccess.length > 0) {
          spec.needsAccessFrom = directCirculationAccess;
        } else if (["kitchen", "dining"].includes(type)) {
          const livingConnection = adjacentTo.find(id =>
            sourceRooms.find(other => other.room.id === id)?.type === "living"
          );
          if (livingConnection) spec.needsAccessFrom = [livingConnection];
        }
      }
    }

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
    areaReservesM2: plan.area_reserves_m2 ?? plan.areaReservesM2 ?? {},
    rooms,
    hard: {noOverlap: true, insideFootprint: true, allRoomsReachable: true},
    accessRulePreset: "traditional",
    weights: {adjacencySatisfaction: 8, respectPreferredZones: 4, maximizeExteriorGlazing: 2, minimizeHallArea: 2},
  };
}

function escapeXml(value) {
  return String(value).replaceAll("&", "&amp;").replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&apos;");
}

function sharedDoorBoundary(a, b, toleranceMm) {
  const verticalOverlap = Math.min(a.y_mm + a.depth_mm, b.y_mm + b.depth_mm) -
    Math.max(a.y_mm, b.y_mm);
  const horizontalOverlap = Math.min(a.x_mm + a.width_mm, b.x_mm + b.width_mm) -
    Math.max(a.x_mm, b.x_mm);
  if (verticalOverlap >= 900 &&
      Math.abs(a.x_mm + a.width_mm - b.x_mm) <= toleranceMm) {
    return {orientation:"vertical", length_mm:verticalOverlap,
      x_mm:(a.x_mm + a.width_mm + b.x_mm) / 2,
      y_mm:Math.max(a.y_mm,b.y_mm) + verticalOverlap / 2};
  }
  if (verticalOverlap >= 900 &&
      Math.abs(b.x_mm + b.width_mm - a.x_mm) <= toleranceMm) {
    return {orientation:"vertical", length_mm:verticalOverlap,
      x_mm:(b.x_mm + b.width_mm + a.x_mm) / 2,
      y_mm:Math.max(a.y_mm,b.y_mm) + verticalOverlap / 2};
  }
  if (horizontalOverlap >= 900 &&
      Math.abs(a.y_mm + a.depth_mm - b.y_mm) <= toleranceMm) {
    return {orientation:"horizontal", length_mm:horizontalOverlap,
      x_mm:Math.max(a.x_mm,b.x_mm) + horizontalOverlap / 2,
      y_mm:(a.y_mm + a.depth_mm + b.y_mm) / 2};
  }
  if (horizontalOverlap >= 900 &&
      Math.abs(b.y_mm + b.depth_mm - a.y_mm) <= toleranceMm) {
    return {orientation:"horizontal", length_mm:horizontalOverlap,
      x_mm:Math.max(a.x_mm,b.x_mm) + horizontalOverlap / 2,
      y_mm:(b.y_mm + b.depth_mm + a.y_mm) / 2};
  }
  return null;
}

function gridPlanResult(plan, options) {
  const width = Number(plan.envelope.width_mm);
  const depth = Number(plan.envelope.depth_mm);
  const tolerance = 1.0; // Room boxes must share a true boundary; wall thickness is not a connectivity tolerance.
  if (!Array.isArray(plan.rooms) || plan.rooms.length < 1 || plan.rooms.length > 500) {
    throw new Error("Grid allocation must contain between 1 and 500 named spaces.");
  }
  const rooms = plan.rooms.map(room => ({
    id:String(room.id), name:String(room.name || room.id),
    room_type:String(room.space_type || room.room_type || inferRoomType(room)).toLowerCase(),
    space_type:String(room.space_type || room.room_type || inferRoomType(room)).toLowerCase(),
    rect:room.rect,
    adjacent_to:Array.isArray(room.adjacent_to) ? room.adjacent_to.map(value => String(value)) : [],
    is_entry:room.is_entry === true,
    target_area_m2:room.target_area_m2 == null ? null : Number(room.target_area_m2),
    min_area_m2:room.min_area_m2 == null ? null : Number(room.min_area_m2),
    max_area_m2:room.max_area_m2 == null ? null : Number(room.max_area_m2),
    dimension_status:"proposed", grid_ref:room.grid_ref || null,
  }));
  for (const room of rooms) {
    const area = Number(room.rect.width_mm) * Number(room.rect.depth_mm) / 1_000_000;
    if (!Number.isFinite(area) || area <= 0) throw new Error("Grid space '" + room.name + "' has invalid geometry.");
    for (const key of ["target_area_m2","min_area_m2","max_area_m2"]) {
      if (room[key] !== null && (!Number.isFinite(room[key]) || room[key] <= 0))
        throw new Error("Grid space '" + room.name + "' has invalid " + key + ".");
    }
    if (room.min_area_m2 !== null && area + 1e-6 < room.min_area_m2)
      throw new Error("Grid space '" + room.name + "' is below its requested minimum area.");
    if (room.max_area_m2 !== null && area - 1e-6 > room.max_area_m2)
      throw new Error("Grid space '" + room.name + "' exceeds its requested maximum area.");
    if (room.min_area_m2 !== null && room.max_area_m2 !== null && room.min_area_m2 > room.max_area_m2)
      throw new Error("Grid space '" + room.name + "' has minimum area above maximum area.");
    room.area_m2 = Number(area.toFixed(3));
  }
  const aliases = new Map();
  for (const room of rooms) {
    aliases.set(room.id.toLowerCase(), room.id);
    aliases.set(room.name.toLowerCase(), room.id);
  }
  const requestedPairs = new Set();
  let explicitAdjacency = false;
  for (const room of rooms) {
    if (room.adjacent_to.length) explicitAdjacency = true;
    for (const target of room.adjacent_to) {
      const targetId = aliases.get(target.trim().toLowerCase());
      if (!targetId) throw new Error("Space '" + room.name + "' references unknown adjacent space '" + target + "'.");
      if (targetId === room.id) throw new Error("Space '" + room.name + "' cannot be adjacent to itself.");
      requestedPairs.add([room.id, targetId].sort().join("::"));
    }
  }
  const graph = new Map(rooms.map(room => [room.id, []]));
  const doorCandidates = [];
  for (let i=0;i<rooms.length;i++) {
    const a=rooms[i].rect;
    if (a.x_mm < 0 || a.y_mm < 0 ||
        a.x_mm+a.width_mm > width+1 || a.y_mm+a.depth_mm > depth+1) {
      throw new Error("Grid room '" + rooms[i].name + "' is outside the confirmed envelope.");
    }
    for (let j=i+1;j<rooms.length;j++) {
      const b=rooms[j].rect;
      const ox=Math.min(a.x_mm+a.width_mm,b.x_mm+b.width_mm)-Math.max(a.x_mm,b.x_mm);
      const oy=Math.min(a.y_mm+a.depth_mm,b.y_mm+b.depth_mm)-Math.max(a.y_mm,b.y_mm);
      if(ox>1 && oy>1) throw new Error("Grid rooms overlap: '"+rooms[i].name+"' and '"+rooms[j].name+"'.");
      const pair=[rooms[i].id,rooms[j].id].sort().join("::");
      const aConstrained = rooms[i].adjacent_to.length > 0;
      const bConstrained = rooms[j].adjacent_to.length > 0;
      const requested = requestedPairs.has(pair) || (!aConstrained && !bConstrained);
      const boundary=sharedDoorBoundary(a,b,tolerance);
      if (requestedPairs.has(pair) && !boundary) {
        throw new Error("Requested adjacency '" + rooms[i].name + "' ↔ '" + rooms[j].name +
          "' is not physically possible: the two spaces do not share a wall with a clear opening.");
      }
      if(boundary && requested) {
        graph.get(rooms[i].id).push(rooms[j].id);
        graph.get(rooms[j].id).push(rooms[i].id);
        doorCandidates.push({from:rooms[i].id,to:rooms[j].id,...boundary});
      }
    }
  }
  const entry=rooms.find(room=>room.is_entry || room.room_type==="foyer" ||
      /foyer|entrance|vestibule/i.test(room.name)) ||
    rooms.filter(room=>Math.abs(room.rect.y_mm)<=tolerance)
      .sort((a,b)=>a.rect.x_mm-b.rect.x_mm)[0];
  if(!entry) throw new Error("Grid allocation has no marked entry/foyer or space adjoining the confirmed entrance edge.");
  const nonOccupiable = new Set(["void","open_to_below","shaft","lightwell","atrium_void"]);
  const occupiable = new Set(rooms.filter(room=>!nonOccupiable.has(room.room_type)).map(room=>room.id));
  const reached=new Set([entry.id]), queue=[entry.id];
  while(queue.length) {
    const id=queue.shift();
    for(const next of graph.get(id)||[]) if(!reached.has(next)){reached.add(next);queue.push(next);}
  }
  const unreachable=rooms.filter(room=>occupiable.has(room.id) && !reached.has(room.id)).map(room=>room.name);
  if(unreachable.length) {
    throw new Error("Grid allocation has spaces with no verified access path from entry '"+entry.name+"': "+unreachable.join(", "));
  }
  const warnings = [
    ...(Array.isArray(plan.warnings) ? plan.warnings.map(item => String(item)) : []),
    ...rooms.filter(room => room.target_area_m2 !== null &&
      Math.abs(room.area_m2 - room.target_area_m2) / room.target_area_m2 > 0.15)
      .map(room => "'" + room.name + "' is " + room.area_m2.toFixed(2) +
        " m² versus target " + room.target_area_m2.toFixed(2) + " m²; review the grid allocation.")
  ];
  const scale=Math.min(1100/width,760/depth),pad=50;
  const canvasWidth=width*scale+pad*2,canvasHeight=depth*scale+pad*2;
  const x=x=>pad+x*scale,y=y=>pad+(depth-y)*scale;
  const svg=[
    '<svg xmlns="http://www.w3.org/2000/svg" width="'+canvasWidth+'" height="'+canvasHeight+'" viewBox="0 0 '+canvasWidth+' '+canvasHeight+'">',
    '<rect width="100%" height="100%" fill="white"/>',
    '<rect x="'+pad+'" y="'+pad+'" width="'+width*scale+'" height="'+depth*scale+'" fill="none" stroke="#333" stroke-width="2"/>'
  ];
  for(const room of rooms) {
    const r=room.rect,rx=x(r.x_mm),ry=y(r.y_mm+r.depth_mm);
    svg.push('<rect x="'+rx+'" y="'+ry+'" width="'+r.width_mm*scale+'" height="'+r.depth_mm*scale+'" fill="none" stroke="#666"/>');
    svg.push('<text x="'+(rx+4)+'" y="'+(ry+13)+'" font-size="10" fill="#333">'+escapeXml(room.name)+'</text>');
  }
  svg.push('</svg>');
  return {
    schema_version:"1.0.0",units:"mm",
    engine:{name:"NextAI Grid Allocation Validator",mode:"confirmed_grid_geometry",warnings},
    building_name:String(plan.building_name||"NextAI Architectural Plan"),
    building_type:String(plan.building_type||"residential"),
    storey_name:String(plan.storey_name||"Ground Floor"),
    wall_height_mm:Number(plan.wall_height_mm||3000),
    wall_thickness_mm:Number(plan.wall_thickness_mm||200),
    envelope:{width_mm:width,depth_mm:depth,dimension_status:"confirmed"},
    grid:plan.grid||null,rooms,
    openings:[],
    warnings,
    solver_access:{
      status:"grid_adjacency_verified_not_native_openings",
      explicit_adjacency_required:explicitAdjacency,
      all_rooms_reachable_required:true,entry_room_id:entry.id,
      connected_room_count:[...reached].filter(id=>occupiable.has(id)).length,
      occupiable_space_count:occupiable.size,room_count:rooms.length,
      door_connection_candidates:doorCandidates,
      native_doors_created:false,
    },
    preview_svg:svg.join(""),
    approval_required:true,
    approval_message:"Grid-line room positions were preserved exactly. Review room adjacencies; candidate door locations are not native door objects.",
  };
}

function run(intentSource, options = {}) {
  let parsed = JSON.parse(intentSource);
  let sourceRooms = [];
  if (parsed && parsed.units === "mm" && parsed.envelope && Array.isArray(parsed.rooms)) {
    const gridMode = ["grid","grid_based","site_grid","grid_allocation"].includes(String(options.layout_mode||"").toLowerCase());
    if (gridMode) return gridPlanResult(parsed, options);
    sourceRooms = parsed.rooms;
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
  const requestedRoomById = new Map(
    sourceRooms.map(room => [String(room.id), room])
  );
  const rooms = placed.map(room => {
    const requested = requestedRoomById.get(String(room.id)) || {};
    return {
      id: room.id,
      name: room.label || room.id,
      room_type: room.type,
      rect: rectMm(room),
      ...(requested.target_area_m2 == null ? {} : {target_area_m2: Number(requested.target_area_m2)}),
      ...(requested.min_area_m2 == null ? {} : {min_area_m2: Number(requested.min_area_m2)}),
      ...(requested.max_area_m2 == null ? {} : {max_area_m2: Number(requested.max_area_m2)}),
      source: "deterministic_planscript_solver",
      dimension_status: "proposed",
    };
  });
  const minX = intent.footprint.min[0], minY = intent.footprint.min[1];
  const maxX = intent.footprint.max[0], maxY = intent.footprint.max[1];
  const openingRoomById = new Map(placed.map(room => [room.id, room]));
  const footprintMm = {
    min_x_mm: toMm(minX),
    min_y_mm: toMm(minY),
    max_x_mm: toMm(maxX),
    max_y_mm: toMm(maxY),
  };
  const openings = (result.state.openings || []).map((opening, index) => {
    const placement = resolveOpeningPosition(opening, openingRoomById, footprintMm);
    return {
      id: String(opening.id || ("opening-" + (index + 1))),
      kind: String(opening.type || "door").toLowerCase(),
      width_mm: toMm(opening.width),
      room_id: opening.roomId || opening.room_id || null,
      connects_to: opening.connectsTo || opening.connects_to || null,
      edge: placement.edge,
      orientation: placement.orientation,
      is_exterior: placement.is_exterior,
      position: {x_mm:placement.x_mm,y_mm:placement.y_mm},
      source: "deterministic_planscript_solver",
    };
  });
  const compiled = compile(result.planScript, {
    emitSVG: true,
    svgOptions: { showDimensions: true, showLabels: true },
  });
  if (compiled.success !== true || typeof compiled.svg !== "string" || !compiled.svg.includes("<svg")) {
    throw new Error("Solver output could not be compiled into an SVG preview.");
  }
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
    grid: options.grid ?? null,
    openings,
    area_budget: result.areaBudget || null,
    plan_script: result.planScript,
    preview_svg: compiled.svg,
    solver_access: {
      all_rooms_reachable_required: true,
      required_access_links: intent.rooms
        .filter(room => Array.isArray(room.needsAccessFrom) && room.needsAccessFrom.length > 0)
        .map(room => ({ room_id: room.id, needs_access_from: [...room.needsAccessFrom] })),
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
  const firstArgument = process.argv[2];
  let inputPath = null;
  let options = {};
  if (firstArgument && firstArgument.trim().startsWith("{")) {
    options = JSON.parse(firstArgument);
  } else if (firstArgument) {
    inputPath = firstArgument;
  }
  if (process.argv[3]) options = JSON.parse(process.argv[3]);
  const source = inputPath ? fs.readFileSync(inputPath, "utf8") : fs.readFileSync(0, "utf8");
  process.stdout.write(JSON.stringify(run(source, options)) + "\n");
} catch (error) {
  fail(error instanceof Error ? error.message : String(error));
}
