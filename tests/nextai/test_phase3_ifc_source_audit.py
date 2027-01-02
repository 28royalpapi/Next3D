import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "training/nextai/operator_phase3/audit_ifc_source_models.py"
SPEC = importlib.util.spec_from_file_location("phase3_ifc_source_audit", SCRIPT)
AUDITOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDITOR)


FIXTURE = """ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('A fixture, with parentheses (kept together)'),'2;1');
FILE_SCHEMA(('IFC2X3'));
ENDSEC;
DATA;
#1=IFCPROJECT('project',#2,'Test project',$,$,$,$,(#3),#5);
#2=IFCOWNERHISTORY($,$,$,.NOCHANGE.,$,$,$,0);
#3=IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.);
#4=IFCSIUNIT(*,.AREAUNIT.,$,.SQUARE_METRE.);
#5=IFCUNITASSIGNMENT((#3,#4));
#10=IFCBUILDINGSTOREY('ground',#2,'Ground floor',$,$,#20,.ELEMENT.,0.);
#11=IFCBUILDINGSTOREY('first',#2,'First floor',$,$,#21,.ELEMENT.,3.0);
#12=IFCBUILDING('building',#2,'House (north wing, east side)',$,$,#22,$,$,.ELEMENT.,$);
#30=IFCWALLSTANDARDCASE('wall',#2,'Wall, external',$,$,#31,#32,'W-01');
#31=IFCLOCALPLACEMENT($,$);
#32=IFCPRODUCTDEFINITIONSHAPE($,$,());
#33=IFCDOOR('door',#2,'Door (D-01)',$,$,#34,#35,'D-01');
#34=IFCLOCALPLACEMENT($,$);
#35=IFCPRODUCTDEFINITIONSHAPE($,$,());
#36=IFCSPACE('space',#2,'Living room',$,$,#37,#38,'Living',.ELEMENT.,.INTERNAL.,$);
#37=IFCLOCALPLACEMENT($,$);
#38=IFCPRODUCTDEFINITIONSHAPE($,$,());
#40=IFCRELCONTAINEDINSPATIALSTRUCTURE('rel',#2,$,$,(#30,#33,#36),#10);
#41=IFCWINDOW('window',#2,'Window',$,$,#42,#43,'W-01');
#42=IFCLOCALPLACEMENT($,$);
#43=IFCPRODUCTDEFINITIONSHAPE($,$,());
#44=IFCRELCONTAINEDINSPATIALSTRUCTURE('rel2',#2,$,$,(#41),#11);
#50=IFCSYSTEM('system',#2,'Domestic cold water',$,$,$,.ELEMENT.);
#51=IFCFLOWSEGMENT('flow',#2,'Pipe segment',$,$,#52,#53,$);
#52=IFCLOCALPLACEMENT($,$);
#53=IFCPRODUCTDEFINITIONSHAPE($,$,());
#54=IFCRELASSIGNSTOGROUP('group',#2,$,$,(#51),.NOTDEFINED.,#50);
ENDSEC;
END-ISO-10303-21;
"""


class Phase3IfcSourceAuditTests(unittest.TestCase):
    def test_parses_schema_metric_units_projects_and_storey_elevations(self):
        result = AUDITOR.parse_ifc_text(FIXTURE, "duplex-test.ifc")
        self.assertEqual(result["schema"], ["IFC2X3"])
        self.assertEqual(result["project_names"], ["Test project"])
        self.assertEqual(result["building_names"], ["House (north wing, east side)"])
        self.assertEqual(result["storey_count"], 2)
        self.assertEqual(
            [(s["name"], s["elevation"]) for s in result["storeys"]],
            [("Ground floor", 0.0), ("First floor", 3.0)],
        )
        self.assertIn(
            {"unit_type": "LENGTHUNIT", "prefix": None, "name": "METRE"},
            result["si_units"],
        )
        self.assertEqual(result["active_length_unit"]["name"], "METRE")

    def test_parses_nested_arguments_and_direct_storey_containment(self):
        result = AUDITOR.parse_ifc_text(FIXTURE)
        ground, first = result["storeys"]
        self.assertEqual(ground["directly_contained_element_count"], 3)
        self.assertEqual(
            ground["directly_contained_entity_counts"],
            {"IFCDOOR": 1, "IFCSPACE": 1, "IFCWALLSTANDARDCASE": 1},
        )
        self.assertEqual(first["directly_contained_entity_counts"], {"IFCWINDOW": 1})
        self.assertEqual(result["important_entity_counts"]["IFCSPACE"], 1)

    def test_keeps_commas_and_parentheses_inside_ifc_strings(self):
        text = "ISO-10303-21;DATA;#1=IFCWALL('id',$,'Wall, (curved)',$,$,$,$,$);ENDSEC;END-ISO-10303-21;"
        entity = list(AUDITOR.iter_step_entities(text))[0]
        self.assertEqual(entity[2][2], "'Wall, (curved)'")
        self.assertEqual(AUDITOR.step_string(entity[2][2]), "Wall, (curved)")


    def test_parses_ifc2x3_system_groups_and_member_counts(self):
        result = AUDITOR.parse_ifc_text(FIXTURE, "duplex-mep-test.ifc")
        catalogue = result["system_catalogue"]
        self.assertEqual(catalogue["system_entity_count"], 1)
        system = catalogue["systems"][0]
        self.assertEqual(system["entity_type"], "IFCSYSTEM")
        self.assertEqual(system["name"], "Domestic cold water")
        self.assertEqual(system["assigned_member_count"], 1)
        self.assertEqual(system["assigned_member_entity_counts"], {"IFCFLOWSEGMENT": 1})


    def test_parses_ifc4_distribution_system_predefined_type(self):
        text = """ISO-10303-21;
HEADER;
FILE_SCHEMA(('IFC4'));
ENDSEC;
DATA;
#1=IFCPROJECT('project',#2,'Test project',$,$,$,$,(#3),#4);
#2=IFCOWNERHISTORY($,$,$,.NOCHANGE.,$,$,$,0);
#3=IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.);
#4=IFCUNITASSIGNMENT((#3));
#12=IFCBUILDING('building',#2,'DigitalHub',$,$,$,$,$,.ELEMENT.,$);
#50=IFCDISTRIBUTIONSYSTEM('system',#2,'Heating distribution',$,'MEP',$,.ELEMENT.,.HEATING.);
#51=IFCFLOWSEGMENT('flow',#2,'Heating pipe',$,$,#52,#53,$);
#52=IFCLOCALPLACEMENT($,$);
#53=IFCPRODUCTDEFINITIONSHAPE($,$,());
#54=IFCRELASSIGNSTOGROUP('group',#2,$,$,(#51),.NOTDEFINED.,#50);
#55=IFCDISTRIBUTIONPORT('port',#2,'Port');
#56=IFCRELNESTS('nest',#2,$,$,#51,(#55));
#57=IFCRELSERVICESBUILDINGS('service',#2,$,$,#50,(#12));
ENDSEC;
END-ISO-10303-21;"""
        result = AUDITOR.parse_ifc_text(text, "ifc4-mep-test.ifc")
        system = result["system_catalogue"]["systems"][0]
        self.assertEqual(system["entity_type"], "IFCDISTRIBUTIONSYSTEM")
        self.assertEqual(system["name"], "Heating distribution")
        self.assertEqual(system["predefined_type"], "HEATING")
        self.assertEqual(system["assigned_member_count"], 1)
        self.assertEqual(system["assigned_member_entity_counts"], {"IFCFLOWSEGMENT": 1})
        catalogue = result["system_catalogue"]
        self.assertEqual(catalogue["port_nesting_relationship_count"], 1)
        self.assertEqual(catalogue["nested_port_count"], 1)
        self.assertEqual(catalogue["port_parent_entity_counts"], {"IFCFLOWSEGMENT": 1})
        self.assertEqual(catalogue["service_building_relationship_count"], 1)
        self.assertEqual(catalogue["systems_linked_to_building_count"], 1)
        self.assertEqual(catalogue["buildings_linked_to_systems"], ["DigitalHub"])

    def test_rejects_truncated_ifc_files(self):
        with self.assertRaisesRegex(ValueError, "truncated"):
            AUDITOR.parse_ifc_text(FIXTURE.replace("END-ISO-10303-21;", ""), "truncated.ifc")

    def test_rejects_duplicate_entity_ids(self):
        duplicate = FIXTURE.replace(
            "ENDSEC;\nEND-ISO-10303-21;",
            "#30=IFCWALL('duplicate',#2,'Duplicate',$,$,$,$,$);\nENDSEC;\nEND-ISO-10303-21;",
        )
        with self.assertRaisesRegex(ValueError, "Duplicate STEP entity id"):
            AUDITOR.parse_ifc_text(duplicate)

    def test_expected_source_sha256_is_verified_and_mismatch_is_rejected(self):
        payload = FIXTURE.encode("utf-8")
        digest = AUDITOR.sha256_bytes(payload)
        self.assertEqual(AUDITOR.verify_expected_sha256(payload, digest, "fixture.ifc"), digest)
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            AUDITOR.verify_expected_sha256(payload, "0" * 64, "fixture.ifc")

    def test_source_download_rejects_declared_size_above_200_mib(self):
        with self.assertRaisesRegex(ValueError, "Unexpected source size declaration"):
            AUDITOR.download_source(
                "https://example.invalid/large.ifc",
                AUDITOR.MAX_SOURCE_BYTES + 1,
            )

    def test_candidate_download_uses_source_page_project_slug_and_pinned_revision(self):
        registry = {
            "candidates": [{
                "id": "ifc-bench-duplex-twin-houses",
                "source_revision": "revision123",
                "source_page_url": "https://huggingface.co/datasets/ifc-bench/ifc-bench/tree/main/projects/duplex",
                "source_models": [{"file": "arc.ifc", "discipline": "architecture", "bytes": 10, "lfs_oid": "object"}],
            }]
        }
        with patch.object(AUDITOR, "download_source", return_value=FIXTURE.encode("utf-8")) as download:
            result = AUDITOR.audit_candidate(registry, "ifc-bench-duplex-twin-houses")
        called_url = download.call_args.args[0]
        self.assertIn("/resolve/revision123/projects/duplex/arc.ifc", called_url)
        self.assertEqual(result["files"][0]["audit"]["storey_count"], 2)
        self.assertFalse(result["positive_training_eligible"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
