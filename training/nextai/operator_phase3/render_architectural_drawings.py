#!/usr/bin/env python3
"""Render monochrome CAD-style architectural drawings from audited source WKT."""
from __future__ import annotations
import argparse,bisect,hashlib,json,math,random
from functools import lru_cache
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from shapely import wkt
from shapely.ops import unary_union

try:
 from .architecture_staircase_geometry import staircase_area_sources
except ImportError:  # direct script execution from the workflow
 from architecture_staircase_geometry import staircase_area_sources

SIZE=512
ABBR={"BEDROOM":"BED","BATHROOM":"BATH","KITCHEN":"KIT","LIVINGROOM":"LIVING","CORRIDOR":"CORR","DINING":"DIN","STAIRS":"STAIR","STAIRCASE":"STAIR","BALCONY":"BALC","STOREROOM":"STORE","ROOM":"ROOM","ENTRANCE":"ENTRY"}

def sha256_file(path:Path)->str:
 h=hashlib.sha256()
 with path.open("rb") as f:
  for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
 return h.hexdigest()

@lru_cache(maxsize=8)
def font_for(size:int):
 size=max(6,int(size))
 for candidate in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf","/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"):
  if Path(candidate).is_file(): return ImageFont.truetype(candidate,size=size)
 return ImageFont.load_default()

def axis_index(value:float,coords:list[float])->int:
 asc=coords[0]<coords[-1]; arr=coords if asc else list(reversed(coords)); target=float(value)
 i=bisect.bisect_left(arr,target)
 if i<=0: p=0
 elif i>=len(arr): p=len(arr)-1
 else:
  lo,hi=arr[i-1],arr[i]; p=i-1 if (target-lo)/(hi-lo)<0.5 else i
 return p if asc else len(arr)-1-p

def to_px(point,xaxis,yaxis): return (axis_index(point[0],xaxis),axis_index(point[1],yaxis))

def pixel_rings(geom,xaxis,yaxis):
 simple=geom.simplify(0.012,preserve_topology=True)
 if simple.geom_type=="Polygon": geoms=[simple]
 elif simple.geom_type=="MultiPolygon": geoms=list(simple.geoms)
 else: raise ValueError(f"Expected polygon WKT, received {simple.geom_type}")
 return [[to_px(p,xaxis,yaxis) for p in g.exterior.coords] for g in geoms]

def bbox(points):
 xs=[p[0] for p in points]; ys=[p[1] for p in points]
 return min(xs),min(ys),max(xs),max(ys)

def draw_geom(draw,geom,xaxis,yaxis,fill,outline=0,width=1):
 for ring in pixel_rings(geom,xaxis,yaxis):
  if len(ring)>=3:
   draw.polygon(ring,fill=fill)
   if outline is not None: draw.line(ring,fill=outline,width=width,joint="curve")

def render_plan(record,plan,destination,seed_base=20270101):
 axes=plan.get("raster_coordinate_axes",{}).get("semantic_room_output",{})
 x=axes.get("x",{}).get("coordinates"); y=axes.get("y",{}).get("coordinates")
 if not isinstance(x,list) or len(x)!=SIZE or not isinstance(y,list) or len(y)!=SIZE: raise ValueError("Missing 512x512 geometry-to-raster axes.")
 if axes.get("x",{}).get("coordinate_units")!="m" or axes.get("y",{}).get("coordinate_units")!="m": raise ValueError("Expected metre coordinate axes.")
 seed=int(hashlib.sha256(f"{seed_base}:{record['group_id']}:{plan['plan_id']}".encode()).hexdigest()[:16],16)
 rng=random.Random(seed); wall_width=rng.choice((4,5,6)); fine=rng.choice((1,2))
 im=Image.new("L",(SIZE,SIZE),255); d=ImageDraw.Draw(im); semantic=plan["semantic_geometry"]
 walls=[]
 for entity in semantic.get("walls",[]):
  g=wkt.loads(entity["source_wkt"])
  if g.is_empty or not g.is_valid: raise ValueError("Invalid wall geometry.")
  walls.append(g); draw_geom(d,g,x,y,0,0,wall_width)
 for entity in semantic.get("voids_and_shafts",[]):
  g=wkt.loads(entity["source_wkt"])
  draw_geom(d,g,x,y,255,0,fine)
 doors=windows=0
 for entity in semantic.get("openings",[]):
  kind=entity.get("semantic_class")
  if kind not in ("door","entrance_door","window"): continue
  g=wkt.loads(entity["source_wkt"]); draw_geom(d,g,x,y,255,0,fine)
  rings=pixel_rings(g,x,y)
  if not rings or len(rings[0])<3: continue
  x0,y0,x1,y1=bbox(rings[0])
  if kind=="window":
   if x1-x0>=y1-y0:
    mid=(y0+y1)//2; d.line((x0,mid-1,x1,mid-1),fill=0,width=fine); d.line((x0,mid+1,x1,mid+1),fill=0,width=fine)
   else:
    mid=(x0+x1)//2; d.line((mid-1,y0,mid-1,y1),fill=0,width=fine); d.line((mid+1,y0,mid+1,y1),fill=0,width=fine)
   windows+=1
  else:
   # Opening polygon identifies the aperture, not its hinge; no swing direction is invented.
   if x1-x0>=y1-y0:
    mid=(y0+y1)//2; d.line((x0,mid,x1,mid),fill=0,width=fine+1)
   else:
    mid=(x0+x1)//2; d.line((mid,y0,mid,y1),fill=0,width=fine+1)
   doors+=1
 stairs=staircase_area_sources(semantic)
 for _entity, _source_kind, geometry in stairs:
  # Draw source staircase-area boundaries only; no treads, text label or UP direction is invented.
  draw_geom(d,geometry,x,y,255,0,fine+1)
 room_labels=[]
 for entity in semantic.get("rooms",[]):
  g=wkt.loads(entity["source_wkt"]); label=str(entity.get("room_label") or entity.get("source_entity_subtype") or "ROOM").replace("_"," ").upper()
  c=g.representative_point(); pos=to_px((c.x,c.y),x,y)
  # Preserve room-type ground truth in the sidecar manifest, but do not print
  # source labels into the rendered drawing. The model must infer room regions
  # from architectural linework rather than read the answer from a synthetic tag.
  room_labels.append({"label":label,"centroid_px":[pos[0],pos[1]]})
 if walls:
  bounds=unary_union(walls).bounds; note=f"{bounds[2]-bounds[0]:.2f} m x {bounds[3]-bounds[1]:.2f} m"
  d.rectangle((2,2,min(170,8+len(note)*5),13),fill=255); d.text((5,4),note,fill=0,font=font_for(7))
 geometry_entities = []
 for key in ("walls","rooms","openings","stair_areas","voids_and_shafts"):
  geometry_entities.extend(semantic.get(key,[]))
 floor_ids = sorted({
  int(entity["source_floor_id"]) for entity in geometry_entities
  if entity.get("source_floor_id") is not None
 })
 if len(floor_ids) == 1:
  floor_id = floor_ids[0]
  elevations = [
   float(entity["source_elevation_m"]) for entity in geometry_entities
   if entity.get("source_floor_id") is not None
   and int(entity["source_floor_id"]) == floor_id
   and entity.get("source_elevation_m") is not None
   and math.isfinite(float(entity["source_elevation_m"]))
  ]
  if not elevations:
   elevation = None
   level_binding_status = "SOURCE_FLOOR_ID_ONLY_ELEVATION_UNAVAILABLE"
  elif max(elevations)-min(elevations) > 0.01:
   elevation = None
   level_binding_status = "SOURCE_FLOOR_ELEVATION_INCONSISTENT"
  else:
   elevation = sum(elevations)/len(elevations)
   level_binding_status = "SOURCE_FLOOR_AND_ELEVATION_VERIFIED"
 else:
  floor_id = None
  elevation = None
  level_binding_status = "LEVEL_UNRESOLVED" if not floor_ids else "MULTIPLE_SOURCE_FLOOR_IDS_IN_PLAN"
 stamp="ARCHITECTURAL PLAN"
 d.rectangle((2,498,92,509),fill=255); d.text((5,500),stamp,fill=0,font=font_for(6))
 d.rectangle((0,0,511,511),outline=0,width=1)
 destination.parent.mkdir(parents=True,exist_ok=True); im.save(destination,format="PNG",optimize=True)
 return {"group_id":record["group_id"],"split":record["split"],"plan_id":str(plan["plan_id"]),
  "source_row_id":plan.get("source_row_id"),"source_floor_id":floor_id,
  "source_elevation_m":elevation,"level_binding_status":level_binding_status,
  "path":None,"sha256":sha256_file(destination),
  "bytes":destination.stat().st_size,"width":SIZE,"height":SIZE,"renderer_version":"nextai-cad-plan-renderer.v3",
  "renderer_seed":seed,"wall_count":len(walls),"room_count":len(semantic.get("rooms",[])),
  "door_count":doors,"window_count":windows,"staircase_area_count":len(stairs),
  "staircase_area_explicit_source_count":sum(1 for _,source,_ in stairs if source=="explicit_stair_area"),
  "staircase_area_room_label_source_count":sum(1 for _,source,_ in stairs if source=="room_label_staircase"),
  "room_labels":room_labels,
  "stair_flight_geometry_rendered":False,
  "semantic_room_output_used_as_input":False,"structural_input_used_as_input":False}

def main():
 ap=argparse.ArgumentParser(); ap.add_argument("--dataset-root",required=True,type=Path); ap.add_argument("--output-root",required=True,type=Path); ap.add_argument("--seed",type=int,default=20270101); args=ap.parse_args()
 src=args.dataset_root.resolve(); out=args.output_root.resolve(); sm=json.loads((src/"manifest.json").read_text(encoding="utf-8"))
 if sm.get("status")!="PASS" or sm.get("building_group_count")!=750: raise ValueError("Source 750-building corpus manifest did not pass.")
 records=src/"records.jsonl"
 if sha256_file(records)!=sm["record_sha256"]: raise ValueError("Source records hash mismatch.")
 out.mkdir(parents=True,exist_ok=True); rows=[]; seen=set(); groups={k:set() for k in ("train","validation","test")}
 with records.open(encoding="utf-8") as handle:
  for line in handle:
   record=json.loads(line); split=record["split"]; group=record["group_id"]
   for plan in record["plans"]:
    key=(group,str(plan["plan_id"]))
    if key in seen: raise ValueError(f"Duplicate plan identity {key}")
    seen.add(key); groups[split].add(group)
    rel=Path("drawings")/split/f"{group}_plan-{plan['plan_id']}_architectural_drawing.png"
    item=render_plan(record,plan,out/rel,args.seed); item["path"]=rel.as_posix(); rows.append(item)
 if len(rows)!=1525 or {k:len(v) for k,v in groups.items()}!={"train":600,"validation":75,"test":75}: raise ValueError("Rendered image group/plan totals do not match 600/75/75 and 1,525.")
 manifest={"schema_version":"nextai.architectural-drawing-render-manifest.v3","status":"PASS",
  "renderer_version":"nextai-cad-plan-renderer.v3","renderer_source_sha256":sha256_file(Path(__file__)),
  "staircase_area_source_policy":"UNIQUE_VALID_GEOMETRY_FROM_EXPLICIT_STAIR_AREAS_AND_ROOM_POLYGONS_LABELLED_STAIRS_OR_STAIRCASE",
  "staircase_geometry_helper_sha256":sha256_file(Path(__file__).with_name("architecture_staircase_geometry.py")),
  "source_corpus_manifest_sha256":sha256_file(src/"manifest.json"),"source_records_sha256":sm["record_sha256"],
  "plan_image_count":len(rows),"building_groups_by_split":{k:len(v) for k,v in groups.items()},
  "semantic_room_output_used_as_input":False,"structural_input_used_as_input":False,
  "room_type_labels_printed_in_model_input":False,"source_row_id_used_as_floor_id":False,
  "stair_flight_geometry_rendered":False,
  "inputs":"audited source WKT wall, opening, explicit and room-labelled staircase-area, and void geometry; room-type labels are retained only in sidecar metadata and are not drawn into model input pixels",
  "output_style":"monochrome CAD-style plan linework with wall footprints, door/window apertures and staircase-area outlines; no synthetic stair treads, direction arrows or room/void text labels",
  "level_binding_status_counts":{status:sum(1 for row in rows if row["level_binding_status"]==status) for status in sorted({row["level_binding_status"] for row in rows})},
  "rendered_images":rows}
 (out/"architectural_drawing_manifest.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
 print(json.dumps({"status":"PASS","plan_image_count":len(rows),"building_groups_by_split":manifest["building_groups_by_split"],"renderer_source_sha256":manifest["renderer_source_sha256"]},indent=2))
if __name__=="__main__": main()
