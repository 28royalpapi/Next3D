#!/usr/bin/env python3
"""Build a clean, part-isolated mechanical drawing curriculum from DraftForge.

DraftForge is synthetic CC BY 4.0 source material. Each selected drawing is paired
with a parametric CadQuery reference script, explicit variables and geometry checks.
Only the upstream clean all/train split is read. Upstream test/dirty/extra material
is never loaded into the training split. A deterministic part_id split is created
inside this clean source-training partition.
"""
from __future__ import annotations
import argparse, ast, hashlib, io, json, re, shutil, sys
from collections import Counter
from pathlib import Path
from typing import Any

DATASET_ID = "dattasid/draftforge-cad-engineering-drawings"
DATASET_REVISION = "0bc085237c4abea45accacb01b27525e95417dc7"
DATASET_URL = f"https://huggingface.co/datasets/{DATASET_ID}"
LICENSE = "CC-BY-4.0"
SCHEMA = "nextai.draftforge-mechanical-drawing-pack.v1"
SPLITS = ("train", "validation", "test")
HOSTS = ("autocad", "revit", "freecad", "bimcraft")
FAMILIES = (
 "plate","disc","shaft","square_nut","wingnut","hexnut","locknut","eyebolt","pin","clevis",
 "key","pillowblock","flangehousing","linearblock","lever","link","conrod","graphlink","masterrod","knob",
)
SAMPLES_PER_FAMILY, TRAIN_PER_FAMILY, VALIDATION_PER_FAMILY, TEST_PER_FAMILY = 30,20,5,5
# Keep the streaming shuffle bounded. The image column is cast to decode=False
# before buffering, so rows retain compressed payloads rather than decoded RGB frames.
DRAFTFORGE_SHUFFLE_BUFFER_SIZE = 128

class DraftForgeError(ValueError): pass

def sha256_bytes(payload: bytes) -> str:
 return hashlib.sha256(payload).hexdigest()

def sha256_file(path: Path) -> str:
 digest=hashlib.sha256()
 with path.open("rb") as stream:
  for chunk in iter(lambda:stream.read(1024*1024),b""): digest.update(chunk)
 return digest.hexdigest()

def _safe_part_token(part_id: str) -> str:
 token=re.sub(r"[^A-Za-z0-9_.-]+","_",str(part_id)).strip("._")
 if not token: raise DraftForgeError("DraftForge part_id cannot be used as an asset filename.")
 return token[:120]

def _source_meta(row: dict[str,Any]) -> dict[str,Any]:
 raw=row.get("meta")
 try: value=json.loads(raw) if isinstance(raw,str) else raw
 except json.JSONDecodeError as exc: raise DraftForgeError(f"{row.get('id')}: meta is invalid JSON.") from exc
 if not isinstance(value,dict) or not isinstance(value.get("variables"),dict) or not value["variables"]:
  raise DraftForgeError(f"{row.get('id')}: parametric variables are missing.")
 drawing=value.get("drawing")
 if not isinstance(drawing,dict) or drawing.get("projection") not in {"first","third"}:
  raise DraftForgeError(f"{row.get('id')}: first/third-angle projection metadata is missing.")
 check=value.get("check")
 try:
  volume=float(check["volume_mm3"]); bbox=[float(v) for v in check["bbox_mm"]]
 except (TypeError,KeyError,ValueError) as exc:
  raise DraftForgeError(f"{row.get('id')}: invalid volume/bounding-box check.") from exc
 if volume<=0 or len(bbox)!=6: raise DraftForgeError(f"{row.get('id')}: volume and six-value bounding box required.")
 return value

def _clean_script(row: dict[str,Any]) -> str:
 script=row.get("script")
 if not isinstance(script,str) or len(script.strip())<80:
  raise DraftForgeError(f"{row.get('id')}: source CadQuery script missing/too short.")
 try: ast.parse(script)
 except SyntaxError as exc: raise DraftForgeError(f"{row.get('id')}: invalid Python reference script: {exc}") from exc
 if "cadquery" not in script.casefold() or "result" not in script:
  raise DraftForgeError(f"{row.get('id')}: expected CadQuery script defining result.")
 return script

def _image_bytes(image_value: Any) -> bytes:
 try:
  from PIL import Image
 except ImportError as exc: raise RuntimeError("Pillow is required to extract DraftForge images.") from exc
 if isinstance(image_value,Image.Image):
  buffer=io.BytesIO(); image_value.convert("RGB").save(buffer,format="PNG"); return buffer.getvalue()
 if isinstance(image_value,dict):
  raw=image_value.get("bytes")
  if isinstance(raw,bytes) and raw:
   with Image.open(io.BytesIO(raw)) as image:
    buffer=io.BytesIO(); image.convert("RGB").save(buffer,format="PNG"); return buffer.getvalue()
  local=image_value.get("path")
  if local and Path(str(local)).is_file():
   with Image.open(str(local)) as image:
    buffer=io.BytesIO(); image.convert("RGB").save(buffer,format="PNG"); return buffer.getvalue()
 if isinstance(image_value,bytes) and image_value:
  with Image.open(io.BytesIO(image_value)) as image:
   buffer=io.BytesIO(); image.convert("RGB").save(buffer,format="PNG"); return buffer.getvalue()
 raise DraftForgeError("Image value was not a decoded image or image byte payload.")

def _draftforge_stream():
 try:
  from datasets import Image as DatasetImage, load_dataset
 except ImportError as exc: raise RuntimeError("Install datasets and huggingface_hub to fetch DraftForge.") from exc
 dataset=load_dataset(DATASET_ID,"all",split="train",streaming=True,revision=DATASET_REVISION)
 # Decode only selected drawings later in _image_bytes(). This prevents the
 # streaming shuffle buffer and the 600-row selection map retaining full-size
 # decoded PIL images simultaneously on the CPU runner.
 dataset=dataset.cast_column("image",DatasetImage(decode=False))
 return dataset.shuffle(seed=20261222,buffer_size=DRAFTFORGE_SHUFFLE_BUFFER_SIZE)

def _selected_source_rows(max_rows: int|None=None) -> list[dict[str,Any]]:
 dataset=_draftforge_stream()
 by_family={family:{} for family in FAMILIES}; scanned=0
 for row in dataset:
  scanned+=1
  if scanned % 500 == 0:
   selected_so_far=sum(len(items) for items in by_family.values())
   print(f"DRAFTFORGE_SCAN_PROGRESS rows={scanned} selected_parts={selected_so_far}/600",file=sys.stderr,flush=True)
  if max_rows is not None and scanned>max_rows: break
  if row.get("split")!="train" or row.get("dirty") is not False or int(row.get("drawing_idx",-1))!=0: continue
  family=str(row.get("family") or ""); part_id=str(row.get("part_id") or "")
  if family not in by_family or not part_id or part_id in by_family[family]: continue
  by_family[family][part_id]=row
  if all(len(items)>=SAMPLES_PER_FAMILY for items in by_family.values()): break
 shortage={family:len(items) for family,items in by_family.items() if len(items)<SAMPLES_PER_FAMILY}
 if shortage: raise DraftForgeError("Insufficient unique clean train parts per family: "+json.dumps(shortage,sort_keys=True))
 selected=[]
 for family in FAMILIES:
  ordered=sorted(by_family[family],key=lambda p:hashlib.sha256(f"{DATASET_REVISION}:{p}".encode()).hexdigest())[:SAMPLES_PER_FAMILY]
  selected.extend(by_family[family][p] for p in ordered)
 return selected

def _assign_part_splits(rows: list[dict[str,Any]]) -> dict[str,str]:
 output={}
 for family in FAMILIES:
  group=[r for r in rows if r["family"]==family]
  ordered=sorted(group,key=lambda r:hashlib.sha256(f"{DATASET_REVISION}:{r['part_id']}".encode()).hexdigest())
  if len(ordered)!=30: raise DraftForgeError(f"{family}: expected 30 unique parts.")
  for row in ordered[:20]: output[str(row["part_id"])]="train"
  for row in ordered[20:25]: output[str(row["part_id"])]="validation"
  for row in ordered[25:30]: output[str(row["part_id"])]="test"
 return output

def build_draftforge_pack(output_dir:Path,max_rows:int|None=None)->dict[str,Any]:
 output_dir=output_dir.resolve(); manifest_path=output_dir/"manifest.json"
 if manifest_path.is_file():
  validate_draftforge_pack(output_dir)
  return {**json.loads(manifest_path.read_text(encoding="utf-8")),"already_prepared":True}
 rows=_selected_source_rows(max_rows); splits=_assign_part_splits(rows); output_dir.mkdir(parents=True,exist_ok=True)
 records=[]
 for row in rows:
  part_id=str(row["part_id"]); family=str(row["family"]); token=_safe_part_token(part_id); split=splits[part_id]
  meta=_source_meta(row); script=_clean_script(row); payload=_image_bytes(row.get("image"))
  if len(payload)<1000: raise DraftForgeError(f"{row.get('id')}: drawing image unexpectedly small.")
  image_path=output_dir/"images"/split/f"{token}.png"
  script_path=output_dir/"scripts"/split/f"{token}.py"
  meta_path=output_dir/"metadata"/split/f"{token}.json"
  for path in (image_path,script_path,meta_path): path.parent.mkdir(parents=True,exist_ok=True)
  image_path.write_bytes(payload); script_path.write_text(script,encoding="utf-8")
  metadata={
   "id":row["id"],"part_id":part_id,"drawing_idx":int(row.get("drawing_idx",0)),"family":family,
   "bucket":row.get("bucket"),"complexity":float(row.get("complexity",0)),"realism":row.get("realism"),
   "units":"mm","drawing":meta["drawing"],"variables":meta["variables"],"check":meta["check"],
   "annotations":meta.get("annotations",[]),"views":meta.get("views",[]),"part":meta.get("part",{}),
  }
  meta_path.write_text(json.dumps(metadata,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
  records.append({
   "record_id":f"draftforge-{part_id}","source_id":str(row["id"]),"part_id":part_id,"family":family,"split":split,
   "bucket":row.get("bucket"),"complexity":float(row.get("complexity",0)),"realism":row.get("realism"),
   "source_image_path":image_path.relative_to(output_dir).as_posix(),"source_image_sha256":sha256_file(image_path),
   "reference_script_path":script_path.relative_to(output_dir).as_posix(),"reference_script_sha256":sha256_file(script_path),
   "metadata_path":meta_path.relative_to(output_dir).as_posix(),"metadata_sha256":sha256_file(meta_path),
   "projection":meta["drawing"]["projection"],"view_count":int(meta["drawing"].get("n_views",0)),
   "variable_count":len(meta["variables"]),"annotation_count":len(meta.get("annotations",[])),
   "geometry_check":meta["check"],"units":"mm","source_url":DATASET_URL,"source_revision":DATASET_REVISION,
   "license":LICENSE,"attribution":"DraftForge: Dimensioned Engineering Drawings to CadQuery, Siddhartha Datta, CC BY 4.0.",
   "synthetic_reference_material":True,"native_execution_evidence":False,"counts_toward_native_trace_quota":False,
   "counts_toward_7600_operation_reference_quota":False,
  })
 family_split={f:{s:sum(r["family"]==f and r["split"]==s for r in records) for s in SPLITS} for f in FAMILIES}
 manifest={
  "schema_version":SCHEMA,"status":"PASS","dataset_id":DATASET_ID,"dataset_url":DATASET_URL,
  "dataset_revision":DATASET_REVISION,"license":LICENSE,"source_config":"all","source_split_read":"train",
  "source_rows_read":len(rows),"upstream_test_rows_loaded":0,"upstream_dirty_rows_loaded":0,"upstream_extra_rows_loaded":0,
  "sample_per_family":30,"family_count":20,"part_count":len(records),"drawing_count":len(records),
  "family_names":list(FAMILIES),"split_counts":{s:sum(r["split"]==s for r in records) for s in SPLITS},
  "family_split_counts":family_split,"unique_part_ids":len({r["part_id"] for r in records}),
  "unique_image_hashes":len({r["source_image_sha256"] for r in records}),
  "source_group_split_isolation":True,"all_source_images_are_clean":True,"all_source_records_are_from_official_train_split":True,
  "all_cadquery_scripts_parse":True,"native_execution_evidence":False,"counts_toward_native_trace_quota":False,
  "counts_toward_7600_operation_reference_quota":False,
  "scope_note":"Synthetic parametric drawing-to-CadQuery reference material, not original industrial production drawings. The upstream official test, dirty and extra configurations are not loaded. Each selected part is isolated between this pack's train/validation/test groups.",
  "records":records,
 }
 canonical=json.dumps(manifest,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()
 manifest["manifest_sha256"]=sha256_bytes(canonical)
 manifest_path.write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
 validate_draftforge_pack(output_dir)
 return {**manifest,"already_prepared":False}

def validate_draftforge_pack(pack_dir:Path)->dict[str,Any]:
 pack_dir=pack_dir.resolve(); path=pack_dir/"manifest.json"
 if not path.is_file(): raise FileNotFoundError("DraftForge manifest missing.")
 manifest=json.loads(path.read_text(encoding="utf-8"))
 if manifest.get("schema_version")!=SCHEMA or manifest.get("status")!="PASS": raise DraftForgeError("DraftForge pack is not PASS.")
 unhashed=dict(manifest); digest=str(unhashed.pop("manifest_sha256",""))
 expected=sha256_bytes(json.dumps(unhashed,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode())
 if digest!=expected: raise DraftForgeError("DraftForge manifest SHA-256 mismatch.")
 if (manifest.get("dataset_id"),manifest.get("dataset_revision"),manifest.get("license"))!=(DATASET_ID,DATASET_REVISION,LICENSE):
  raise DraftForgeError("DraftForge source identity/revision/licence mismatch.")
 if manifest.get("source_split_read")!="train" or any(manifest.get(k)!=0 for k in ("upstream_test_rows_loaded","upstream_dirty_rows_loaded","upstream_extra_rows_loaded")):
  raise DraftForgeError("Only clean upstream train rows are permitted.")
 if manifest.get("native_execution_evidence") is not False or manifest.get("counts_toward_native_trace_quota") is not False:
  raise DraftForgeError("Drawing references cannot claim native execution.")
 records=manifest.get("records") or []
 if len(records)!=600 or manifest.get("split_counts")!={"train":400,"validation":100,"test":100}:
  raise DraftForgeError("Expected 600 drawings and 400/100/100 group splits.")
 if manifest.get("family_names")!=list(FAMILIES) or manifest.get("sample_per_family")!=30: raise DraftForgeError("Family sample plan mismatch.")
 if len({r.get("part_id") for r in records})!=600: raise DraftForgeError("Duplicate part IDs.")
 family_splits=Counter(); seen_parts={}; image_hashes=set()
 for item in records:
  part_id=str(item.get("part_id") or ""); split=item.get("split"); family=item.get("family")
  if not part_id or split not in SPLITS or family not in FAMILIES: raise DraftForgeError("Invalid part/family/split.")
  if part_id in seen_parts and seen_parts[part_id]!=split: raise DraftForgeError("Part variants crossed splits.")
  seen_parts[part_id]=split; family_splits[(family,split)]+=1
  if item.get("license")!=LICENSE or item.get("synthetic_reference_material") is not True: raise DraftForgeError("Invalid source provenance.")
  if item.get("native_execution_evidence") is not False or item.get("counts_toward_7600_operation_reference_quota") is not False: raise DraftForgeError("Drawing references cannot inflate operation/trace quotas.")
  if item.get("units")!="mm" or item.get("projection") not in {"first","third"}: raise DraftForgeError("Invalid units/projection.")
  for pk,hk in (("source_image_path","source_image_sha256"),("reference_script_path","reference_script_sha256"),("metadata_path","metadata_sha256")):
   relative=Path(str(item.get(pk) or ""))
   if relative.is_absolute() or ".." in relative.parts: raise DraftForgeError("Asset path escapes pack.")
   asset=(pack_dir/relative).resolve()
   if pack_dir not in asset.parents or not asset.is_file() or sha256_file(asset)!=item.get(hk): raise DraftForgeError(f"Missing/hash mismatch: {relative}")
  if item["source_image_sha256"] in image_hashes: raise DraftForgeError("Duplicate image hashes.")
  image_hashes.add(item["source_image_sha256"])
  script=(pack_dir/item["reference_script_path"]).read_text(encoding="utf-8")
  try: ast.parse(script)
  except SyntaxError as exc: raise DraftForgeError(f"Invalid script {part_id}: {exc}") from exc
  if "cadquery" not in script.casefold() or "result" not in script: raise DraftForgeError(f"Missing CadQuery result for {part_id}.")
  meta=json.loads((pack_dir/item["metadata_path"]).read_text(encoding="utf-8"))
  if meta.get("part_id")!=part_id or not meta.get("variables") or not meta.get("check"): raise DraftForgeError(f"Incomplete metadata for {part_id}.")
 for family in FAMILIES:
  if {s:family_splits[(family,s)] for s in SPLITS}!={"train":20,"validation":5,"test":5}:
   raise DraftForgeError(f"{family}: expected 20/5/5.")
 return {"status":"PASS","drawing_count":600,"part_count":600,"split_counts":manifest["split_counts"],
  "family_count":20,"family_split_counts":manifest["family_split_counts"],"unique_image_hashes":len(image_hashes),
  "native_execution_evidence":False,"source_revision":DATASET_REVISION}

def append_draftforge_examples(pack_dir:Path,sft_dir:Path)->dict[str,Any]:
 pack_dir=pack_dir.resolve(); sft_dir=sft_dir.resolve(); validation=validate_draftforge_pack(pack_dir)
 manifest=json.loads((pack_dir/"manifest.json").read_text(encoding="utf-8"))
 aug=sft_dir/"draftforge_augmentation_manifest.json"
 split_paths={s:sft_dir/f"{s}.jsonl" for s in SPLITS}
 for path in split_paths.values():
  if not path.is_file(): raise FileNotFoundError(f"SFT split missing: {path}")
 pack_hash=manifest["manifest_sha256"]
 if aug.is_file():
  old=json.loads(aug.read_text(encoding="utf-8"))
  if old.get("draftforge_pack_manifest_sha256")!=pack_hash: raise DraftForgeError("Pack changed after augmentation.")
  for split,path in split_paths.items():
   if sha256_file(path)!=old.get("combined_split_sha256",{}).get(split): raise DraftForgeError(f"{split}.jsonl changed.")
  return {**old,"already_applied":True}
 appended={s:[] for s in SPLITS}
 guidance={
  "autocad":"Translate measured dimensions into AutoCAD native entities/solids and annotations using the active version's discovered command/API schema; preserve layers and aligned views. Do not paste CadQuery into AutoCAD.",
  "revit":"Treat the part as a component/family candidate, not an architectural wall. Use an appropriate Revit family category, supported family-authoring or FamilyInstance workflow, and native detail views/dimensions; do not output CadQuery as a Revit command.",
  "freecad":"Use the active FreeCAD API with PartDesign/Sketcher/Part and TechDraw for native editable geometry and drawing views. CadQuery is reference data, not a FreeCAD operation.",
  "bimcraft":"Inspect the connected BIMCraft project and live MCP catalogue first. Use only exposed component, geometry, drawing-view and annotation operations; never invent a tool or use CadQuery as a BIMCraft command.",
 }
 for item in manifest["records"]:
  split=item["split"]; token=_safe_part_token(item["part_id"])
  assets=[
   (Path("assets")/f"draftforge_{item['source_image_sha256']}.png","source_image_path","source_image_sha256"),
   (Path("draftforge_reference_scripts")/f"{token}.py","reference_script_path","reference_script_sha256"),
   (Path("draftforge_metadata")/f"{token}.json","metadata_path","metadata_sha256"),
  ]
  for rel,key,hkey in assets:
   target=sft_dir/rel; target.parent.mkdir(parents=True,exist_ok=True); source=pack_dir/item[key]
   if target.exists():
    if sha256_file(target)!=item[hkey]: raise DraftForgeError(f"SFT asset hash mismatch: {rel}")
   else: shutil.copyfile(source,target)
  metadata=json.loads((pack_dir/item["metadata_path"]).read_text(encoding="utf-8"))
  ann=[]
  for a in metadata.get("annotations",[]):
   if isinstance(a,dict):
    ann.append({k:a[k] for k in ("kind","type","text","value","params","view","box") if a.get(k) is not None})
  if not ann: ann=[{"note":"Read visible dimensions and callouts from the drawing; structured annotation list was not supplied."}]
  for host in HOSTS:
   guide=guidance[host]
   user={
    "task":"Read this mechanical drawing and design a native equivalent in the active host. The accompanying dimensions and geometry checks are reference facts, not evidence of an edit.",
    "part_family":item["family"],"part_id":item["part_id"],"source_drawing_id":item["source_id"],
    "drawing_units":"mm","projection":item["projection"]+"-angle","view_count":item["view_count"],
    "complexity":item["complexity"],"realism":item["realism"],"drawing_metadata":metadata["drawing"],
    "visible_dimension_annotation_evidence":ann[:120],"parametric_variables_reference":metadata["variables"],
    "expected_geometry_check_reference":metadata["check"],"auxiliary_parametric_reference_script":assets[1][0].as_posix(),
    "requirements":[
     "identify orthographic, section, detail, broken and isometric views actually present",
     "read dimensions, datum references, tolerances, threads and spline notes only when shown",
     "derive feature relationships from the drawing rather than a memorised part template",
     "respect millimetres and the stated first/third-angle projection",
     "create the appropriate editable host-native component and drawing annotations",
     "compare volume and bounding extents with the source reference and state the tolerance",
     "ask before guessing ambiguous values",
    ],
    "source_license":LICENSE,"source_attribution":item["attribution"],
   }
   assistant={
    "record_type":"draftforge_mechanical_drawing_to_native_interpretation","part_family":item["family"],
    "part_id":item["part_id"],"native_host":host,"native_host_guidance":guide,
    "parametric_variables_from_source":metadata["variables"],"expected_geometry_check_from_source":metadata["check"],
    "drawing_interpretation":{"projection":item["projection"],"view_count":item["view_count"],"annotation_evidence":ann[:120]},
    "native_operation_sequence":[
     "inspect active host/document/units and discover live command/API schemas",
     "confirm the visible dimensions and resolve ambiguities with the user",
     "create a native editable parametric sketch/solid or component",
     "add the measured holes, slots, threads/cosmetic notes, chamfers, fillets and other shown features",
     "create aligned orthographic/section/detail views and native dimensions/notes",
     "compare resulting shape volume and bounding extents with source references",
     "save, close and reopen before reporting completion",
    ],
    "limitations":["source material is synthetic, not a production-certified design","reference values do not prove a host edit occurred","CadQuery script is auxiliary reference data, not a native host command"],
    "source_url":DATASET_URL,"source_license":LICENSE,"native_execution_evidence":False,
   }
   appended[split].append({
    "record_id":f"draftforge-{host}-{item['part_id']}","split":split,
    "split_group":f"draftforge-part:{item['part_id']}","source_group_sha256":hashlib.sha256(item["part_id"].encode()).hexdigest(),
    "application":host,"host_scope":[host],"domain":"mechanical",
    "scenario_family":"dimensioned_mechanical_drawing_to_native_component",
    "curriculum_stage":"mechanical_geometry_and_assemblies","phase":"operator_phase2",
    "record_type":"draftforge_mechanical_drawing_to_native_interpretation",
    "native_execution_evidence":False,"native_trace_record":False,"counts_toward_native_trace_quota":False,
    "counts_toward_7600_operation_reference_quota":False,"source_dataset":DATASET_ID,
    "source_revision":DATASET_REVISION,"source_license":LICENSE,"source_attribution":item["attribution"],
    "source_url":DATASET_URL,"source_part_id":item["part_id"],"source_image_sha256":item["source_image_sha256"],
    "reference_script_path":assets[1][0].as_posix(),"reference_script_sha256":item["reference_script_sha256"],
    "source_metadata_path":assets[2][0].as_posix(),"source_metadata_sha256":item["metadata_sha256"],
    "images":[assets[0][0].as_posix()],
    "messages":[
     {"role":"system","content":f"You are NextAI, a rigorous {host} mechanical drawing operator. Use visible dimensions and source metadata, but do not claim host execution without a live receipt. "+guide},
     {"role":"user","content":[{"type":"image"},{"type":"text","text":json.dumps(user,ensure_ascii=False,sort_keys=True)}]},
     {"role":"assistant","content":json.dumps(assistant,ensure_ascii=False,sort_keys=True)},
    ],
   })
 expected={"train":1600,"validation":400,"test":400}; actual={s:len(appended[s]) for s in SPLITS}
 if actual!=expected: raise DraftForgeError(f"Expected host-expanded counts {expected}, found {actual}.")
 hashes,counts={},{}
 for split,path in split_paths.items():
  existing=path.read_text(encoding="utf-8").rstrip("\n")
  ids={json.loads(line).get("record_id") for line in existing.splitlines() if line.strip()}
  if any(row["record_id"] in ids for row in appended[split]): raise DraftForgeError("DraftForge IDs already exist without manifest.")
  serialized="\n".join(json.dumps(row,ensure_ascii=False,separators=(",",":")) for row in appended[split])
  path.write_text(existing+("\n" if existing else "")+serialized+"\n",encoding="utf-8")
  hashes[split]=sha256_file(path); counts[split]=sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
 result={
  "schema_version":"nextai.draftforge-mechanical-augmentation.v1","status":"PASS",
  "draftforge_pack_manifest_sha256":pack_hash,"source_drawing_count":validation["drawing_count"],
  "unique_part_count":validation["part_count"],"host_expanded_record_counts":actual,
  "total_records_added":sum(actual.values()),"records_per_host":{h:600 for h in HOSTS},
  "native_operation_training_records_added":0,"native_execution_evidence":False,
  "combined_split_sha256":hashes,"combined_split_record_counts":counts,
 }
 aug.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
 return result

def main()->int:
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument("--output-dir",type=Path); parser.add_argument("--append-to-sft-dir",type=Path)
 parser.add_argument("--pack-dir",type=Path); parser.add_argument("--max-rows",type=int,default=None)
 args=parser.parse_args()
 if args.output_dir: result=build_draftforge_pack(args.output_dir,max_rows=args.max_rows)
 elif args.append_to_sft_dir and args.pack_dir: result=append_draftforge_examples(args.pack_dir,args.append_to_sft_dir)
 else: parser.error("Use --output-dir to build, or --append-to-sft-dir with --pack-dir.")
 print(json.dumps(result,indent=2,ensure_ascii=False)); return 0
if __name__=="__main__": raise SystemExit(main())
