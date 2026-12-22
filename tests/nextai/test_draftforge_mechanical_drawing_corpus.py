from __future__ import annotations
import hashlib, json, struct, sys, tempfile, types, unittest, zlib
from unittest.mock import patch
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
PHASE2=ROOT/"training"/"nextai"/"operator_phase2"
sys.path.insert(0,str(PHASE2))
from build_draftforge_mechanical_drawing_corpus import DATASET_ID,DATASET_REVISION,DRAFTFORGE_SHUFFLE_BUFFER_SIZE,FAMILIES,HOSTS,SPLITS,_assign_part_splits,_draftforge_stream,_image_bytes,append_draftforge_examples,validate_draftforge_pack

def tiny_png(width=1100,height=780,marker=0):
 def chunk(kind,data):
  raw=kind+data
  return struct.pack(">I",len(data))+raw+struct.pack(">I",zlib.crc32(raw)&0xffffffff)
 rows=b"".join(b"\x00"+bytes([marker % 256, (marker // 256) % 256, (marker // 65536) % 256])*width for _ in range(height))
 return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",width,height,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(rows))+chunk(b"IEND",b"")

def sample_script(value):
 return f"import cadquery as cq\nwidth = {value}\nheight = 12\nthickness = 3\nresult = cq.Workplane('XY').box(width, height, thickness)\n"

class DraftForgeCorpusTests(unittest.TestCase):
 def test_streaming_shuffle_buffer_is_memory_bounded(self):
  self.assertEqual(DRAFTFORGE_SHUFFLE_BUFFER_SIZE,128)

 def test_stream_uses_lazy_image_decode_before_shuffle(self):
  class FakeDataset:
   def __init__(self): self.cast=None; self.shuffle_args=None
   def cast_column(self,name,feature): self.cast=(name,feature); return self
   def shuffle(self,seed,buffer_size): self.shuffle_args=(seed,buffer_size); return self
  fake=FakeDataset()
  load_calls=[]
  class FakeImage:
   def __init__(self,decode=True): self.decode=decode
  def fake_load_dataset(*args,**kwargs):
   load_calls.append((args,kwargs))
   return fake
  fake_datasets=types.SimpleNamespace(Image=FakeImage,load_dataset=fake_load_dataset)
  with patch.dict(sys.modules,{"datasets":fake_datasets}):
   result=_draftforge_stream()
  self.assertEqual(load_calls,[( (DATASET_ID,"all"), {"split":"train","streaming":True,"revision":DATASET_REVISION})])
  self.assertEqual(fake.cast[0],"image")
  self.assertIsInstance(fake.cast[1],FakeImage)
  self.assertFalse(fake.cast[1].decode)
  self.assertEqual(fake.shuffle_args,(20261222,DRAFTFORGE_SHUFFLE_BUFFER_SIZE))
  self.assertIs(result,fake)

 def test_lazy_image_payload_is_decoded_only_when_requested(self):
  payload=tiny_png(width=20,height=20,marker=7)
  encoded=_image_bytes({"bytes":payload,"path":None})
  self.assertTrue(encoded.startswith(b"\\x89PNG\\r\\n\\x1a\\n"))

 def make_pack(self,root):
  records=[]
  for family in FAMILIES:
   for index in range(30):
    part_id=f"{family}-{index:03d}"
    split="train" if index<20 else "validation" if index<25 else "test"
    image_rel=f"images/{split}/{part_id}.png"; script_rel=f"scripts/{split}/{part_id}.py"; meta_rel=f"metadata/{split}/{part_id}.json"
    image_path,script_path,meta_path=(root/p for p in (image_rel,script_rel,meta_rel))
    for path in (image_path,script_path,meta_path): path.parent.mkdir(parents=True,exist_ok=True)
    image_path.write_bytes(tiny_png(marker=len(records)))
    script=sample_script(index+1); script_path.write_text(script,encoding="utf-8")
    meta={"id":f"{part_id}-d0","part_id":part_id,"drawing_idx":0,"family":family,"bucket":family,
     "complexity":2.0,"realism":"typical","units":"mm","drawing":{"projection":"third","n_views":3},
     "variables":{"width":index+1,"height":12,"thickness":3},
     "check":{"volume_mm3":(index+1)*36,"bbox_mm":[0,0,0,index+1,12,3]},
     "annotations":[{"type":"dimension","text":f"{index+1} mm","value":index+1,"view":"front"}],"views":[],"part":{"family":family}}
    meta_path.write_text(json.dumps(meta),encoding="utf-8")
    records.append({"record_id":f"draftforge-{part_id}","source_id":f"{part_id}-d0","part_id":part_id,"family":family,
     "split":split,"bucket":family,"complexity":2.0,"realism":"typical","source_image_path":image_rel,
     "source_image_sha256":hashlib.sha256(image_path.read_bytes()).hexdigest(),"reference_script_path":script_rel,
     "reference_script_sha256":hashlib.sha256(script_path.read_bytes()).hexdigest(),"metadata_path":meta_rel,
     "metadata_sha256":hashlib.sha256(meta_path.read_bytes()).hexdigest(),"projection":"third","view_count":3,
     "variable_count":3,"annotation_count":1,"geometry_check":meta["check"],"units":"mm",
     "source_url":"https://huggingface.co/datasets/dattasid/draftforge-cad-engineering-drawings",
     "source_revision":DATASET_REVISION,"license":"CC-BY-4.0",
     "attribution":"DraftForge: Dimensioned Engineering Drawings to CadQuery, Siddhartha Datta, CC BY 4.0.",
     "synthetic_reference_material":True,"native_execution_evidence":False,
     "counts_toward_native_trace_quota":False,"counts_toward_7600_operation_reference_quota":False})
  manifest={"schema_version":"nextai.draftforge-mechanical-drawing-pack.v1","status":"PASS",
   "dataset_id":"dattasid/draftforge-cad-engineering-drawings",
   "dataset_url":"https://huggingface.co/datasets/dattasid/draftforge-cad-engineering-drawings",
   "dataset_revision":DATASET_REVISION,"license":"CC-BY-4.0","source_config":"all","source_split_read":"train",
   "source_rows_read":600,"upstream_test_rows_loaded":0,"upstream_dirty_rows_loaded":0,"upstream_extra_rows_loaded":0,
   "sample_per_family":30,"family_count":20,"part_count":600,"drawing_count":600,"family_names":list(FAMILIES),
   "split_counts":{"train":400,"validation":100,"test":100},
   "family_split_counts":{f:{"train":20,"validation":5,"test":5} for f in FAMILIES},
   "unique_part_ids":600,"unique_image_hashes":600,"source_group_split_isolation":True,"all_source_images_are_clean":True,
   "all_source_records_are_from_official_train_split":True,"all_cadquery_scripts_parse":True,
   "native_execution_evidence":False,"counts_toward_native_trace_quota":False,
   "counts_toward_7600_operation_reference_quota":False,"scope_note":"Synthetic drawing-to-CadQuery records.",
   "records":records}
  canonical=json.dumps(manifest,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()
  manifest["manifest_sha256"]=hashlib.sha256(canonical).hexdigest()
  (root/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
 def test_part_ids_are_isolated_and_sample_counts_are_exact(self):
  rows=[{"family":f,"part_id":f"{f}-{i:03d}"} for f in FAMILIES for i in range(30)]
  splits=_assign_part_splits(rows)
  self.assertEqual(len(splits),600)
  self.assertEqual({s:list(splits.values()).count(s) for s in SPLITS},{"train":400,"validation":100,"test":100})
 def test_validates_600_drawings_and_adds_2400_host_interpretations(self):
  with tempfile.TemporaryDirectory() as temporary:
   root=Path(temporary)/"draftforge";root.mkdir();self.make_pack(root)
   result=validate_draftforge_pack(root);self.assertEqual(result["status"],"PASS");self.assertEqual(result["drawing_count"],600)
   sft=Path(temporary)/"sft";sft.mkdir()
   for split in SPLITS:(sft/f"{split}.jsonl").write_text(json.dumps({"record_id":f"base-{split}","messages":[{"role":"user","content":"base"},{"role":"assistant","content":"base"}]})+"\n",encoding="utf-8")
   aug=append_draftforge_examples(root,sft)
   self.assertEqual(aug["status"],"PASS");self.assertEqual(aug["total_records_added"],2400)
   self.assertEqual(aug["host_expanded_record_counts"],{"train":1600,"validation":400,"test":400})
   rows=[json.loads(line) for line in (sft/"train.jsonl").read_text().splitlines() if line.strip()]
   draft=[r for r in rows if r.get("record_type")=="draftforge_mechanical_drawing_to_native_interpretation"]
   self.assertEqual(len(draft),1600);self.assertEqual({r["application"] for r in draft},set(HOSTS))
   self.assertTrue(all(r["native_execution_evidence"] is False for r in draft))
   self.assertTrue(all(r["counts_toward_7600_operation_reference_quota"] is False for r in draft))
   self.assertEqual(len({r["split_group"] for r in draft}),400)

if __name__=="__main__": unittest.main()
