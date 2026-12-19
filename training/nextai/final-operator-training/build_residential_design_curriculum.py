#!/usr/bin/env python3
"""Generate a four-host, contract-validated residential-design SFT curriculum.

Evidence level is L1 (validated design proposals). No sample claims that a native
AutoCAD/Revit/FreeCAD/BIMCraft operation has executed or that a building is approved.
"""
from __future__ import annotations
import argparse, hashlib, json, random
from pathlib import Path
from typing import Any

from floorplan_contract import validate_floor_plan

HOSTS = ("autocad", "revit", "freecad", "bimcraft")
VERSIONS = {"autocad":"2025", "revit":"2025", "freecad":"26.3", "bimcraft":"0.12"}
WEIGHTS = {"autocad":0.45, "revit":0.40, "freecad":0.075, "bimcraft":0.075}
SPLITS = ("train", "validation", "test")
COUNTS = {
    "train": {"autocad":3600, "revit":3200, "freecad":600, "bimcraft":600},
    "validation": {"autocad":360, "revit":320, "freecad":60, "bimcraft":60},
    "test": {"autocad":360, "revit":320, "freecad":60, "bimcraft":60},
}
HOST_GUIDANCE = {
    "autocad": "AutoCAD creates editable 2D DWG walls, openings, door-swing linework, window symbols, room labels and dimensions. Stair runs are CAD linework, not semantic BIM stairs.",
    "revit": "Revit uses independent Levels and Floor Plan views, native Walls, bounded Rooms and compatible hosted door/window families. A 3D view displays the model but does not create missing slabs, roofs or stairs.",
    "freecad": "FreeCAD must use the live document and native workbench/tool registry. Prefer editable parametric objects where appropriate; do not invent tool IDs or claim generic solids are semantic BIM.",
    "bimcraft": "BIMCraft must inspect the live MCP command catalogue and exact parameter schemas. Preserve semantic BIM element IDs and relationships; never invent command IDs or execute scripts.",
}
SYSTEM = """You are NextAI, a native CAD/BIM architectural design operator.
Generate a new design from the confirmed brief; do not retrieve or repeat a memorised house template.
Respond to the actual plot dimensions, room programme, adjacency, entry, circulation and storey strategy.
Ask one concise question if a required design decision is missing. Use millimetres.
Return exactly one JSON object with message, brief_updates, floor_plan, building_spec, operator_plan.
For one storey, return floor_plan and building_spec=null. For multiple storeys, return
floor_plan=null and building_spec with one separately designed floor_plan per confirmed level.
Never copy the ground floor upstairs unless the user explicitly requests a derived-and-edited layout.
Dimensions inferred from a brief are proposed, not surveyed. Do not claim structural safety,
regulatory approval, MEP sizing, or native execution. Wait for explicit approval before host writes.
Use the active host's real native model: AutoCAD drafting entities; Revit semantic BIM elements;
FreeCAD's live native document/tool registry; BIMCraft's live MCP command catalogue.
Never invent native command IDs, family symbols, object IDs, dimensions or execution receipts.
Electrical, mechanical and plumbing are separate coordinated disciplines. Ask for jurisdiction,
applicable standards and design loads before sizing. Do not invent circuits, protective devices,
cable sizes, ducts, pipes, slopes or equipment capacities."""

def _split_rectangles(width:int, depth:int, count:int, seed:int,
                      core:tuple[int,int,int,int]|None=None)->list[dict[str,int]]:
    rng=random.Random(seed)
    if core is None:
        rects=[{"x":0,"y":0,"w":width,"d":depth}]
    else:
        cx,cy,cw,ch=core
        if min(cx,cy,cw,ch)<=0 or cx+cw>=width or cy+ch>=depth:
            raise ValueError("Stair core must be fully inside its independent floor plate.")
        rects=[
            {"x":0,"y":0,"w":cx,"d":depth},
            {"x":cx+cw,"y":0,"w":width-cx-cw,"d":depth},
            {"x":cx,"y":0,"w":cw,"d":cy},
            {"x":cx,"y":cy+ch,"w":cw,"d":depth-cy-ch},
            {"x":cx,"y":cy,"w":cw,"d":ch},
        ]
    while len(rects)<count:
        choices=[]
        for idx,r in enumerate(rects):
            axes=[]
            if r["w"]>=4400: axes.append("x")
            if r["d"]>=4400: axes.append("y")
            if axes: choices.append((r["w"]*r["d"],idx,axes))
        if not choices: raise ValueError("Requested room count cannot fit usable rectangular spaces.")
        _,idx,axes=max(choices,key=lambda item:item[0])
        r=rects.pop(idx)
        axis=rng.choice(axes)
        length=r["w"] if axis=="x" else r["d"]
        cut=max(2200,min(length-2200,int(round((length*rng.uniform(0.37,0.63))/100)*100)))
        if axis=="x":
            rects.extend([
                {"x":r["x"],"y":r["y"],"w":cut,"d":r["d"]},
                {"x":r["x"]+cut,"y":r["y"],"w":r["w"]-cut,"d":r["d"]},
            ])
        else:
            rects.extend([
                {"x":r["x"],"y":r["y"],"w":r["w"],"d":cut},
                {"x":r["x"],"y":r["y"]+cut,"w":r["w"],"d":r["d"]-cut},
            ])
    return rects

def _shared_wall(a:dict[str,int],b:dict[str,int]):
    ox=min(a["y"]+a["d"],b["y"]+b["d"])-max(a["y"],b["y"])
    oy=min(a["x"]+a["w"],b["x"]+b["w"])-max(a["x"],b["x"])
    if abs(a["x"]+a["w"]-b["x"])<=1 and ox>1: return ("east",max(a["y"],b["y"])-a["y"],ox)
    if abs(b["x"]+b["w"]-a["x"])<=1 and ox>1: return ("west",max(a["y"],b["y"])-a["y"],ox)
    if abs(a["y"]+a["d"]-b["y"])<=1 and oy>1: return ("north",max(a["x"],b["x"])-a["x"],oy)
    if abs(b["y"]+b["d"]-a["y"])<=1 and oy>1: return ("south",max(a["x"],b["x"])-a["x"],oy)
    return None

def _available_offset(edge_length:float, width:float, used:list[tuple[float,float]])->float|None:
    if edge_length<width: return None
    candidates=[max(0.0,(edge_length-width)/2),0.0,edge_length-width]
    candidates += [max(0.0,min(edge_length-width,end+50)) for _,end in used]
    for start in candidates:
        if all(min(start+width,b)-max(start,a)<=1e-6 for a,b in used):
            return round(start,2)
    return None

def _available_shared_offset(edge_length:float, base:float, shared_length:float,
                             width:float, used:list[tuple[float,float]])->float|None:
    low=base
    high=base+shared_length-width
    if shared_length<width or low<0 or high>edge_length:
        return None
    candidates=[low+(high-low)/2,low,high]
    candidates += [end+50 for _,end in used if low<=end+50<=high]
    for start in candidates:
        if all(min(start+width,b)-max(start,a)<=1e-6 for a,b in used):
            return round(start,2)
    return None

def _area(rect:dict[str,int])->int:
    return rect["w"]*rect["d"]

def _touches_exterior(rect:dict[str,int],width:int,depth:int)->bool:
    return rect["x"]==0 or rect["y"]==0 or rect["x"]+rect["w"]==width or rect["y"]+rect["d"]==depth

def _take_adjacent(anchor:dict[str,int], candidates:list[dict[str,int]])->dict[str,int]|None:
    adjacent=[r for r in candidates if _shared_wall(anchor,r) is not None]
    if not adjacent: return None
    selected=max(adjacent,key=_area)
    candidates.remove(selected)
    return selected

def _make_floor_plan_once(width:int,depth:int,seed:int,bedrooms:int,
                    *,core:tuple[int,int,int,int]|None=None,room_count:int|None=None,
                    level_name:str="Ground Floor")->dict[str,Any]:
    count=room_count or bedrooms+6
    rects=_split_rectangles(width,depth,count,seed,core)
    core_rect=None
    if core is not None:
        cx,cy,cw,ch=core
        core_rect={"x":cx,"y":cy,"w":cw,"d":ch}
    non_core=[r for r in rects if not (core_rect and r==core_rect)]
    south=sorted([r for r in non_core if r["y"]==0],
                 key=lambda r:abs(r["x"]+r["w"]/2-width/2))
    if not south: raise ValueError("No room touches the south entry edge.")
    entry=None
    for candidate in south:
        neighbours=[r for r in non_core if r is not candidate and _shared_wall(candidate,r)]
        if any(_touches_exterior(r,width,depth) for r in neighbours):
            entry=candidate
            break
    if entry is None:
        raise ValueError("No entry foyer position connects to an exterior living-space candidate.")

    assignments=[(entry,"Entrance Foyer")]
    remaining_work=[r for r in non_core if r is not entry]

    # Reserve a real room cell beside the stairwell for circulation before
    # allocating bedrooms and service rooms.
    if core_rect:
        stair_neighbours=[r for r in remaining_work if _shared_wall(core_rect,r)]
        if not stair_neighbours:
            raise ValueError("The stair core has no adjacent room for access.")
        circulation=max(stair_neighbours,key=_area)
        assignments.append((circulation,"Circulation"))
        remaining_work.remove(circulation)

    living_candidates=[
        r for r in remaining_work
        if _shared_wall(entry,r) and _touches_exterior(r,width,depth)
    ]
    if not living_candidates:
        raise ValueError("The entry foyer has no adjacent exterior room for the living/dining space.")
    living=max(living_candidates,key=_area)
    assignments.append((living,"Main Living / Dining"))
    remaining_work.remove(living)

    # Reserve kitchen beside living and laundry/store beside kitchen. This
    # prevents later bedroom assignment from consuming their only neighbours.
    kitchen=_take_adjacent(living,remaining_work)
    if kitchen is None:
        raise ValueError("The living/dining room has no adjacent cell for the kitchen.")
    assignments.append((kitchen,"Kitchen"))
    laundry=_take_adjacent(kitchen,remaining_work)
    if laundry is None:
        raise ValueError("The kitchen has no adjacent cell for laundry/store.")
    assignments.append((laundry,"Laundry / Store"))

    # Find two disjoint bedroom/service pairs. Every bedroom must touch an
    # exterior wall; the master ensuite and shared bathroom must each share an
    # actual wall with their respective bedroom.
    exterior=lambda cells: sorted(
        [r for r in cells if _touches_exterior(r,width,depth)],
        key=_area,reverse=True
    )
    pair=None
    for master in exterior(remaining_work):
        after_master=[r for r in remaining_work if r is not master]
        for ensuite in sorted([r for r in after_master if _shared_wall(master,r)],
                              key=_area,reverse=True):
            after_ensuite=[r for r in after_master if r is not ensuite]
            for second in exterior(after_ensuite):
                after_second=[r for r in after_ensuite if r is not second]
                for bathroom in sorted([r for r in after_second if _shared_wall(second,r)],
                                        key=_area,reverse=True):
                    leftover=[r for r in after_second if r is not bathroom]
                    if len(exterior(leftover)) >= bedrooms-2:
                        pair=(master,ensuite,second,bathroom,leftover)
                        break
                if pair: break
            if pair: break
        if pair: break
    if pair is None:
        raise ValueError("Could not place exterior bedrooms with adjoining ensuite and shared bathroom.")
    master,ensuite,second,bathroom,leftover=pair
    assignments.extend([(master,"Master Bedroom"),(ensuite,"Master Ensuite"),
                         (second,"Bedroom 2"),(bathroom,"Shared Bathroom")])
    used={id(item) for item,_ in assignments}
    remaining_work=[r for r in remaining_work if id(r) not in used]
    extra_bedrooms=exterior(remaining_work)[:bedrooms-2]
    if len(extra_bedrooms)!=bedrooms-2:
        raise ValueError("Not enough exterior wall cells for every requested bedroom.")
    for i,rect in enumerate(extra_bedrooms,3):
        assignments.append((rect,f"Bedroom {i}"))
        remaining_work.remove(rect)

    extra_names=["Family / Study","Storage","Flexible Space"]
    for rect,name in zip(sorted(remaining_work,key=_area,reverse=True),extra_names):
        assignments.append((rect,name))
    for rect in remaining_work[len(extra_names):]:
        assignments.append((rect,f"Flexible Room {len(assignments)+1}"))
    if core_rect: assignments.append((core_rect,"Stair Core"))
    assignments.sort(key=lambda p:(p[0]["y"],p[0]["x"],p[1]))
    rooms=[]
    for i,(r,name) in enumerate(assignments,1):
        kind=("stairwell" if name=="Stair Core" else "foyer" if name=="Entrance Foyer"
              else "bedroom" if "Bedroom" in name else "bathroom" if "Bathroom" in name or "Ensuite" in name
              else "kitchen" if name=="Kitchen" else "living" if "Living" in name or "Study" in name
              else "circulation" if name=="Circulation" else "room")
        rooms.append({"id":f"r{i}","name":name,"space_type":kind,
          "rect":{"x_mm":r["x"],"y_mm":r["y"],"width_mm":r["w"],"depth_mm":r["d"]},
          "grid_ref":None,"dimension_status":"proposed","is_entry":name=="Entrance Foyer","adjacent_to":[]})
    openings=[]
    wall_intervals:dict[tuple[str,str],list[tuple[float,float]]]={}
    for i,a in enumerate(rooms):
        ra={"x":a["rect"]["x_mm"],"y":a["rect"]["y_mm"],"w":a["rect"]["width_mm"],"d":a["rect"]["depth_mm"]}
        for b in rooms[i+1:]:
            rb={"x":b["rect"]["x_mm"],"y":b["rect"]["y_mm"],"w":b["rect"]["width_mm"],"d":b["rect"]["depth_mm"]}
            shared=_shared_wall(ra,rb)
            if shared is None: continue
            wall,base,length=shared
            a["adjacent_to"].append(b["name"]); b["adjacent_to"].append(a["name"])
            if "Stair Core" in {a["name"],b["name"]}: continue
            vertical=wall in {"east","west"}
            axis_len=ra["d"] if vertical else ra["w"]
            used=wall_intervals.setdefault((a["id"],wall),[])
            off=_available_shared_offset(axis_len,base,length,900,used)
            if off is None: continue
            used.append((off,off+900))
            openings.append({"id":f"door-{len(openings)+1}","kind":"door","room_id":a["id"],
              "wall":wall,"offset_mm":off,"width_mm":900,"height_mm":2100,"sill_height_mm":0})
    foyer=next(r for r in rooms if r["name"]=="Entrance Foyer")
    fr=foyer["rect"]
    used=wall_intervals.setdefault((foyer["id"],"south"),[])
    entry_off=_available_offset(fr["width_mm"],1000,used)
    if entry_off is not None:
        used.append((entry_off,entry_off+1000))
        openings.append({"id":"main-entry","kind":"door","room_id":foyer["id"],"wall":"south",
          "offset_mm":entry_off,"width_mm":1000,"height_mm":2100,"sill_height_mm":0})
    for room in rooms:
        if room["space_type"] not in {"bedroom","living"}: continue
        r=room["rect"]
        edges=[]
        if r["x_mm"]==0: edges.append(("west",r["depth_mm"]))
        if r["x_mm"]+r["width_mm"]==width: edges.append(("east",r["depth_mm"]))
        if r["y_mm"]==0: edges.append(("south",r["width_mm"]))
        if r["y_mm"]+r["depth_mm"]==depth: edges.append(("north",r["width_mm"]))
        chosen=None
        for wall,length in sorted(edges,key=lambda p:p[1],reverse=True):
            used=wall_intervals.setdefault((room["id"],wall),[])
            off=_available_offset(length,1200,used)
            if off is not None: chosen=(wall,length,off); break
        if chosen is not None:
            wall,length,off=chosen
            openings.append({"id":f"window-{room['id']}","kind":"window","room_id":room["id"],
              "wall":wall,"offset_mm":off,"width_mm":1200,"height_mm":1200,"sill_height_mm":900})
    # Refuse to train a layout that gives labels but not the requested room
    # relationships. These are geometric adjacency checks, not stylistic guesses.
    by_name={room["name"]:room for room in rooms}
    mandatory=[
        ("Master Bedroom","Master Ensuite"),
        ("Main Living / Dining","Kitchen"),
    ]
    if bedrooms>=2: mandatory.append(("Bedroom 2","Shared Bathroom"))
    if "Laundry / Store" in by_name: mandatory.append(("Kitchen","Laundry / Store"))
    for source,target in mandatory:
        if target not in by_name[source]["adjacent_to"]:
            raise ValueError(f"{target} must share a wall with {source}.")
    if not ({"Main Living / Dining","Circulation"} & set(by_name["Entrance Foyer"]["adjacent_to"])):
        raise ValueError("The entrance foyer must connect directly to living/dining or circulation.")
    if core_rect and "Stair Core" in by_name:
        if not ({"Circulation","Entrance Foyer","Main Living / Dining"} & set(by_name["Stair Core"]["adjacent_to"])):
            raise ValueError("The stair core must connect to the circulation/entry/living zone.")
    plan={"schema_version":"1.0.0","units":"mm",
      "envelope":{"width_mm":width,"depth_mm":depth},"wall_height_mm":3000,"wall_thickness_mm":200,
      "roof":{"type":"gable","pitch_degrees":22,"thickness_mm":150,"overhang_mm":450,"ridge_direction":"x"},
      "grid":None,"rooms":rooms,"openings":openings}
    validate_floor_plan(plan)
    return plan

def make_floor_plan(width:int,depth:int,seed:int,bedrooms:int,
                    *,core:tuple[int,int,int,int]|None=None,room_count:int|None=None,
                    level_name:str="Ground Floor")->dict[str,Any]:
    """Retry deterministic guillotine partitions when room adjacency cannot be paired.

    The room assignment algorithm is topology-sensitive: a valid floor plate can
    still produce an unworkable split arrangement for one random seed. Retry only
    those partition/adjacency failures; malformed dimensions and schema errors
    remain hard failures.
    """
    retryable = (
        "Could not place exterior bedrooms with adjoining ensuite and shared bathroom.",
        "Not enough exterior wall cells for every requested bedroom.",
        "No entry foyer position connects to an exterior living-space candidate.",
        "The entry foyer has no adjacent exterior room for the living/dining space.",
        "The living/dining room has no adjacent cell for the kitchen.",
        "The kitchen has no adjacent cell for laundry/store.",
        "The stair core has no adjacent room for access.",
        "The stair core must connect to the circulation/entry/living zone.",
        "The entrance foyer must connect directly to living/dining or circulation.",
    )
    last_error = None
    for attempt in range(96):
        candidate_seed = seed + attempt * 104729
        try:
            return _make_floor_plan_once(
                width, depth, candidate_seed, bedrooms,
                core=core, room_count=room_count, level_name=level_name
            )
        except ValueError as exc:
            if not any(message in str(exc) for message in retryable):
                raise
            last_error = exc
    raise ValueError(
        "Could not generate an adjacency-valid floor plan after 96 deterministic "
        f"partition attempts: {last_error}"
    )


def make_building_spec(seed:int)->dict[str,Any]:
    # Common global stair datum, with different floor plates and room programmes.
    global_core=(7500,6000,3000,4000)
    ground_core=(7500,6000,3000,4000)
    first_core=(6500,5000,3000,4000)
    ground=make_floor_plan(18000,16000,seed,3,core=ground_core,room_count=11)
    first=make_floor_plan(18000,16000,seed+104729,5,core=first_core,room_count=15)
    ground.pop("roof",None); first.pop("roof",None)
    return {"schema_version":"1.0.0","units":"mm","building_name":"Independently designed two-storey residence",
      "plot":{"width_mm":20000,"depth_mm":18000},
      "roof":{"type":"gable","pitch_degrees":25,"thickness_mm":150,"overhang_mm":450,"ridge_direction":"x"},
      "levels":[
       {"level_id":"ground","level_name":"Ground Floor","finished_floor_elevation_mm":0,
        "floor_to_floor_height_mm":3300,"clear_ceiling_height_mm":2700,"slab_thickness_mm":200,
        "ceiling_service_zone_mm":200,"floor_plate":{"x_mm":0,"y_mm":0,"width_mm":18000,"depth_mm":16000},
        "floor_plan":ground},
       {"level_id":"first","level_name":"First Floor","finished_floor_elevation_mm":3300,
        "floor_to_floor_height_mm":3300,"clear_ceiling_height_mm":2700,"slab_thickness_mm":200,
        "ceiling_service_zone_mm":200,"floor_plate":{"x_mm":1000,"y_mm":1000,"width_mm":18000,"depth_mm":16000},
        "floor_plan":first}],
      "staircases":[{"type":"dog_leg","source_level_id":"ground","upper_level_id":"first",
        "clear_width_mm":1000,"tread_depth_mm":280,"landing_depth_mm":1000,
        "stairwell_rect":{"x_mm":global_core[0],"y_mm":global_core[1],"width_mm":global_core[2],"depth_mm":global_core[3]}}],
      "voids":[]}

def _record(host:str,split:str,index:int,seed:int)->dict[str,Any]:
    version=VERSIONS[host]
    rng=random.Random(seed)
    if index%10==0:
        discipline=("electrical","mechanical","plumbing")[(index//10)%3]
        questions={
          "electrical":"Which country/state and electrical installation standard apply, and can you provide the connected-load or appliance schedule?",
          "mechanical":"Which country/state and mechanical/HVAC standard apply, and can you provide the occupancy, equipment and ventilation design basis?",
          "plumbing":"Which country/state and plumbing/drainage standard apply, and can you provide the fixture schedule, water source and drainage discharge point?"
        }
        brief=f"I have an existing two-bedroom plan. Add the coordinated {discipline} services drawing. Do not invent jurisdiction, design standards, loads, equipment, circuit, duct or pipe sizes."
        target={"message":f"I can prepare a coordinated {discipline} drawing after its design basis is confirmed.",
          "brief_updates":{"required_clarification":questions[discipline]},
          "floor_plan":None,"building_spec":None,"operator_plan":None}
        domain="cad_bim_design_intake_mep"
    elif index%17==2:
        brief="Design a three-bedroom house on my 18,000 by 20,000 mm plot. I have not said whether it is a bungalow or a multi-storey building."
        target={"message":"Before I arrange the rooms, should this be a single-storey bungalow or a multi-storey residence? If multi-storey, how many floors are planned?",
          "brief_updates":{"required_clarification":"Please confirm whether the house is a bungalow or multi-storey, and the number of floors if applicable."},
          "floor_plan":None,"building_spec":None,"operator_plan":None}
        domain="cad_bim_design_intake_residential"
    elif index%17==3:
        brief="Create three bedrooms on the ground floor and five bedrooms on the first floor of my 20,000 by 18,000 mm plot. I have not selected the staircase form or location."
        target={"message":"The two floor programmes can be arranged independently. Before I coordinate the plans, which stair form do you prefer—straight, dog-leg or half-turn—and where should it be located?",
          "brief_updates":{"required_clarification":"Please choose straight, dog-leg or half-turn stairs and confirm the preferred stair location. I can propose a suitable stairwell size after that."},
          "floor_plan":None,"building_spec":None,"operator_plan":None}
        domain="cad_bim_design_intake_residential"
    elif index%23==7:
        brief="Please design a two-bedroom home on my plot. I have not supplied the plot or permitted building-footprint dimensions."
        target={"message":"I can prepare the design once the site dimensions are clear.",
          "brief_updates":{"required_clarification":"What are the plot width and depth, and do you have required setbacks or a maximum building footprint?"},
          "floor_plan":None,"building_spec":None,"operator_plan":None}
        domain="cad_bim_design_intake_residential"
    elif index%5==4:
        brief="Design a two-storey house on a 20,000 by 18,000 mm plot. Ground floor: three bedrooms. First floor: five bedrooms, independently arranged. Use a dog-leg staircase, 1,000 mm clear width and 3,300 mm floor-to-floor height. Set the first-floor plate back 1,000 mm from each side. Return two separate floor plans."
        target={"message":"The ground and first floors have been designed separately. Their room programmes differ as requested and the stair core shares a coordinated vertical datum. Dimensions remain proposed until reviewed.",
          "brief_updates":{},"floor_plan":None,"building_spec":make_building_spec(seed),"operator_plan":None}
        domain="cad_bim_multistorey_residential_design"
    else:
        bedrooms=2 if index%3 else 3
        width=rng.choice([12000,12500,13000,13500,14000,14500,15000,16000])
        depth=rng.choice([10000,10500,11000,11500,12000,12500,13000,14000])
        plan=make_floor_plan(width,depth,seed,bedrooms,room_count=bedrooms+6)
        brief=f"Design a new {bedrooms}-bedroom detached home on a {width} by {depth} mm plot. Include master bedroom with ensuite, other bedrooms, shared bathroom, kitchen, open living/dining, entrance foyer and laundry/store. Generate a new dimensioned 2D proposal with labels, doors and windows. Respond to these dimensions; do not repeat a fixed plan."
        target={"message":"Here is a new proposed layout for the stated plot and room programme. Room positions and opening dimensions are proposed and require review before native execution.",
          "brief_updates":{},"floor_plan":plan,"building_spec":None,"operator_plan":None}
        domain="cad_bim_residential_design"
    user={"active_host":host,"application_version":version,"host_guidance":HOST_GUIDANCE[host],
      "mode":"new_building_design","user_request":brief,
      "rules":["Use plot dimensions as supplied.","Keep every room within its floor plate and do not overlap rooms.",
        "A multi-storey building_spec must contain an independent floor_plan for every level.",
        "Do not claim 3D elements or native execution before a successful host receipt."]}
    record_id=f"resplan-{host}-{split}-{index:05d}"
    return {"record_id":record_id,"application":host,"application_version":version,
      "domain":domain,"curriculum_stage":"cad_bim_fluency","split":split,
      "split_group":record_id,"source_group_sha256":hashlib.sha256(record_id.encode()).hexdigest(),
      "evidence_level":"L1_validated_design_proposal","source_type":"authored_contract_validated_curriculum",
      "native_execution_claimed":False,"images":[],
      "messages":[{"role":"system","content":SYSTEM},
        {"role":"user","content":json.dumps(user,ensure_ascii=False)},
        {"role":"assistant","content":json.dumps(target,ensure_ascii=False,separators=(",",":"))}]}

def append_to_operator_corpus(output:Path,seed:int=20261217)->dict[str,Any]:
    output=Path(output)
    manifest_path=output/"manifest.json"
    if not manifest_path.is_file(): raise FileNotFoundError("Build the L0 operator corpus before adding residential SFT.")
    manifest=json.loads(manifest_path.read_text(encoding="utf-8"))
    added={}; by_host={}
    for split in SPLITS:
        rows=[]
        for host in HOSTS:
            for i in range(COUNTS[split][host]):
                index=i + (0 if split=="train" else 10000 if split=="validation" else 20000)
                row=_record(host,split,index,seed+index*104729+HOSTS.index(host)*1009)
                rows.append(row)
        random.Random(seed+SPLITS.index(split)).shuffle(rows)
        path=output/f"{split}.jsonl"
        with path.open("a",encoding="utf-8") as handle:
            for row in rows: handle.write(json.dumps(row,ensure_ascii=False,sort_keys=True)+"\n")
        added[split]=len(rows)
        by_host[split]=COUNTS[split]
    original=dict(manifest.get("records",{}))
    manifest["records"]={split:int(original.get(split,0))+added[split] for split in SPLITS}
    manifest["total_records"]=sum(manifest["records"].values())
    manifest["evidence_level"]="L0_and_L1_authored_curriculum"
    manifest["evidence_level_counts"]={"L0_authored_learning_example":832,"L1_validated_design_proposal":sum(added.values())}
    manifest["residential_design_records_by_split"]=added
    manifest["residential_design_records_by_host"]=by_host
    manifest["residential_design_host_weights"]=WEIGHTS
    manifest["native_execution_claimed"]=False
    manifest.setdefault("notes",[]).extend([
      "Additional L1 residential design proposals were generated with varied plot dimensions and seeded geometric partitions, then checked using floorplan_contract.validate_floor_plan.",
      "Each multi-storey record has independent ground-floor and first-floor room programmes with a shared stair datum.",
      "Two identical bedroom-count requests with different plot/seed inputs produce different room rectangles; test seeds are disjoint from training seeds.",
      "Electrical examples deliberately ask for jurisdiction, installation standard and connected-load information before sizing.",
      "L1 records are design proposals, not native execution, save/reopen or engineering approval evidence."
    ])
    manifest_path.write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    return {"status":"PASS","added_by_split":added,"added_by_host":by_host,"total_added":sum(added.values()),
      "evidence_level":"L1_validated_design_proposal","native_execution_claimed":False}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir",type=Path,required=True)
    parser.add_argument("--seed",type=int,default=20261217)
    args=parser.parse_args()
    print(json.dumps(append_to_operator_corpus(args.output_dir,args.seed),indent=2))
    return 0
if __name__=="__main__": raise SystemExit(main())
