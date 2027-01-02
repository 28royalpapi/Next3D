from __future__ import annotations
import unittest
from room_area_measurement_contract import RoomAreaMeasurementError, validate_room_area_measurements

class RoomAreaMeasurementContractTests(unittest.TestCase):
    def measured(self, room_id="R1"):
        return {"room_id":room_id,"allocated_rectangle_area_m2":24.0,"native_net_area_m2":21.75,
                "native_net_area_status":"verified_from_native_host","native_element_id":"Room:123",
                "native_boundary_references":["Wall:1","Wall:2","Wall:3","Wall:4"],
                "measurement_basis":"Revit Room.Area after closed boundary readback"}

    def test_allocated_area_is_distinct_from_native_net_area(self):
        report=validate_room_area_measurements(["R1"],[self.measured()],"revit")
        row=report["room_area_measurements"][0]
        self.assertEqual(report["status"],"complete")
        self.assertEqual(row["allocated_rectangle_area_m2"],24.0)
        self.assertEqual(row["native_net_area_m2"],21.75)

    def test_pending_readback_cannot_publish_an_allocated_area_as_native(self):
        row=self.measured()
        row.update(native_net_area_m2=None,native_net_area_status="pending_host_geometry_readback",
                   native_boundary_references=[],measurement_basis="BIMCraft native room readback")
        report=validate_room_area_measurements(["R1"],[row],"bimcraft")
        self.assertEqual(report["status"],"pending_native_room_area_readback")
        self.assertIsNone(report["room_area_measurements"][0]["native_net_area_m2"])

    def test_measured_area_requires_native_boundary_references(self):
        row=self.measured()
        row["native_boundary_references"]=[]
        with self.assertRaisesRegex(RoomAreaMeasurementError,"boundary references"):
            validate_room_area_measurements(["R1"],[row],"revit")

    def test_expected_room_ids_are_complete_unique_and_known(self):
        with self.assertRaisesRegex(RoomAreaMeasurementError,"Missing one"):
            validate_room_area_measurements(["R1","R2"],[self.measured()],"revit")
        with self.assertRaisesRegex(RoomAreaMeasurementError,"Duplicate"):
            validate_room_area_measurements(["R1"],[self.measured(),self.measured()],"revit")
        with self.assertRaisesRegex(RoomAreaMeasurementError,"Unknown"):
            validate_room_area_measurements(["R1"],[self.measured("R2")],"revit")

    def test_unsupported_host_area_requires_explicit_limitation(self):
        row=self.measured()
        row.update(native_net_area_m2=None,native_net_area_status="not_supported_for_this_host",
                   native_boundary_references=[],measurement_basis="No native room area",
                   measurement_limitation="Host API returned no measurable native boundary.")
        report=validate_room_area_measurements(["R1"],[row],"bimcraft")
        self.assertEqual(report["unsupported_room_count"],1)
