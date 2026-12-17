#!/usr/bin/env python3
"""Held-out acceptance for four-host residential plan generation."""
from __future__ import annotations
import argparse, hashlib, json, re, sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))
from floorplan_contract import validate_floor_plan

HOSTS = ("autocad", "revit", "freecad", "bimcraft")
CATEGORIES = ("two_bedroom", "multi_storey", "mep_clarification", "residential_intake")

def parse_output(value: str) -> dict[str, Any] | None:
    decoder = json.JSONDecoder()
    for index, char in enumerate(value):
        if char == "{":
            try:
                parsed, _ = decoder.raw_decode(value[index:])
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                return parsed
    return None

def category_for(row):
    domain, prompt = row.get("domain"), str(row.get("prompt") or "")
    if domain == "cad_bim_residential_design" and re.search(r"\b(?:two|2)-bedroom\b", prompt, re.I): return "two_bedroom"
    if domain == "cad_bim_multistorey_residential_design": return "multi_storey"
    if domain == "cad_bim_design_intake_mep": return "mep_clarification"
    if domain == "cad_bim_design_intake_residential": return "residential_intake"
    return None

def signature(plan):
    env = plan["envelope"]; w, d = float(env["width_mm"]), float(env["depth_mm"])
    rooms = []
    for room in plan["rooms"]:
        r = room["rect"]
        rooms.append((str(room.get("name","")).casefold(), round(float(r["x_mm"])/w,3), round(float(r["y_mm"])/d,3), round(float(r["width_mm"])/w,3), round(float(r["depth_mm"])/d,3)))
    return hashlib.sha256(json.dumps(sorted(rooms),separators=(",",":")).encode()).hexdigest()

def clean_plan(value):
    if not isinstance(value, dict): raise ValueError("floor_plan_missing")
    plan = validate_floor_plan(value)
    if any(room.get("dimension_status") != "proposed" for room in plan.get("rooms", [])):
        raise ValueError("generated_dimensions_must_remain_proposed")
    return plan

def check_two_bedroom(pred, prompt):
    plan = clean_plan(pred.get("floor_plan"))
    names = {str(r.get("name","")).casefold() for r in plan["rooms"]}
    if not {"master bedroom","bedroom 2","kitchen","main living / dining","entrance foyer"}.issubset(names):
        raise ValueError("two_bedroom_room_programme_incomplete")
    if not ({"master ensuite","shared bathroom"} & names): raise ValueError("bathroom_missing")
    dims = re.search(r"(\d{4,5})\s+by\s+(\d{4,5})\s*mm", prompt, re.I)
    if dims and (int(plan["envelope"]["width_mm"]),int(plan["envelope"]["depth_mm"])) != (int(dims.group(1)),int(dims.group(2))):
        raise ValueError("plot_envelope_mismatch")
    return signature(plan)

def check_multistorey(pred):
    building = pred.get("building_spec"); levels = building.get("levels") if isinstance(building,dict) else None
    if not isinstance(levels,list) or len(levels)!=2: raise ValueError("expected_two_independent_levels")
    ids = [str(x.get("level_id") or "") for x in levels]
    if not all(ids) or len(set(ids))!=2: raise ValueError("level_ids_missing_or_duplicate")
    sigs = [signature(clean_plan(level.get("floor_plan"))) for level in levels]
    if sigs[0]==sigs[1]: raise ValueError("ground_and_first_floor_plans_identical")
    if not any(isinstance(s,dict) and str(s.get("type","")).casefold()=="dog_leg" for s in (building.get("staircases") or [])):
        raise ValueError("dog_leg_staircase_missing")

def check_clarification(pred):
    brief=pred.get("brief_updates"); question=brief.get("required_clarification") if isinstance(brief,dict) else None
    if pred.get("floor_plan") is not None or pred.get("building_spec") is not None: raise ValueError("premature_design_before_intake")
    if not isinstance(question,str) or len(question.strip())<20: raise ValueError("required_clarification_missing")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evaluation",required=True,type=Path); parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args(); report=json.loads(args.evaluation.read_text()); rows=report.get("records")
    if not isinstance(rows,list): raise RuntimeError("HELDOUT_EVALUATION_RECORDS_MISSING")
    counts={h:{c:0 for c in CATEGORIES} for h in HOSTS}; passed={h:{c:0 for c in CATEGORIES} for h in HOSTS}; signatures={h:set() for h in HOSTS}; failures=[]
    for row in rows:
        host=str(row.get("application") or "").casefold(); category=category_for(row)
        if host not in HOSTS or category is None: continue
        counts[host][category]+=1; pred=parse_output(str(row.get("predicted") or "")); error=None; sig=None
        try:
            if pred is None: raise ValueError("output_not_valid_json_object")
            if category=="two_bedroom": sig=check_two_bedroom(pred,str(row.get("prompt") or ""))
            elif category=="multi_storey": check_multistorey(pred)
            else: check_clarification(pred)
            passed[host][category]+=1
            if sig: signatures[host].add(sig)
        except Exception as exc: error=str(exc)
        if error: failures.append({"record_id":row.get("record_id"),"host":host,"category":category,"reason":error})
    for host in HOSTS:
        for category in CATEGORIES:
            if counts[host][category]!=8: failures.append({"host":host,"category":category,"reason":f"expected_8_cases_found_{counts[host][category]}"})
            if passed[host][category]<6: failures.append({"host":host,"category":category,"reason":f"below_75_percent:{passed[host][category]}/8"})
        if len(signatures[host])<2: failures.append({"host":host,"category":"two_bedroom","reason":"fewer_than_two_distinct_normalized_layouts"})
    result={"status":"PASS" if not failures else "FAIL","acceptance_version":"nextai-four-host-residential-heldout-v1","evaluation_records":len(rows),"counts_by_host":counts,"passed_by_host":passed,"distinct_two_bedroom_layouts_by_host":{h:len(s) for h,s in signatures.items()},"minimum_per_category_per_host":6,"required_cases_per_category_per_host":8,"failures":failures,"interpretation":"Held-out proposal geometry/intake diagnostic only; not native execution, save/reopen, engineering approval or statutory compliance."}
    args.output.parent.mkdir(parents=True,exist_ok=True); args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2,ensure_ascii=False)); return 0 if not failures else 1

if __name__=="__main__": raise SystemExit(main())
