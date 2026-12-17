import sys, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"training"/"nextai"))
from evaluate_nextai import select_final_operator_rows

class FinalOperatorEvaluationSelectionTests(unittest.TestCase):
    def row(self,host,category,index):
        domains={"two_bedroom":"cad_bim_residential_design","multi_storey":"cad_bim_multistorey_residential_design","mep_clarification":"cad_bim_design_intake_mep","residential_intake":"cad_bim_design_intake_residential"}
        prompt="Design a new two-bedroom detached home on a 12000 by 10000 mm plot." if category=="two_bedroom" else "Confirm the missing building design requirement."
        return {"record_id":f"{host}-{category}-{index}","application":host,"evidence_level":"L1_validated_design_proposal","domain":domains[category],"messages":[{"role":"user","content":prompt}]}
    def test_balances_all_hosts_and_categories(self):
        hosts=("autocad","revit","freecad","bimcraft"); cats=("two_bedroom","multi_storey","mep_clarification","residential_intake")
        rows=[self.row(h,c,i) for h in hosts for c in cats for i in range(10)]
        selected,receipt=select_final_operator_rows(rows,128,3407)
        self.assertEqual(len(selected),128)
        for h in hosts:
            self.assertEqual(sum(r["application"]==h for r in selected),32)
            self.assertTrue(all(receipt["counts"][h][c]==8 for c in cats))
    def test_fails_closed_on_missing_host_category(self):
        rows=[self.row("autocad","two_bedroom",i) for i in range(10)]
        with self.assertRaisesRegex(RuntimeError,"FINAL_OPERATOR_EVAL_COVERAGE_MISSING"):
            select_final_operator_rows(rows,128,3407)

if __name__=="__main__": unittest.main()
