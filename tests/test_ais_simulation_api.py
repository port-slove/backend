import unittest

from fastapi.testclient import TestClient

from app.api.main import app


class AisSimulationTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.message = {
            "MessageType": "PositionReport",
            "MetaData": {},
            "Message": {"PositionReport": {"UserID": 123456789, "Valid": True, "Latitude": 35.0,
                       "Longitude": 129.0, "Sog": 12.4, "Cog": 86.7, "Timestamp": 22}},
        }

    def send(self, **changes):
        body = {**self.message, "Message": {"PositionReport": {
            **self.message["Message"]["PositionReport"], **changes,
        }}}
        return self.client.post("/v1/simulation/ais-position", json=body)

    def test_normal_position_is_still_held_and_not_real_data(self):
        response = self.send()
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["source_mode"], "simulation")
        self.assertEqual(data["position_status"], "unverified")
        self.assertEqual(data["recommendation_status"], "held")
        self.assertEqual(data["berth_assignment_status"], "held")
        self.assertIsNone(data["observed_at"])
        self.assertEqual(data["raw"], self.message)

    def test_unavailable_position_and_invalid_position_are_distinct(self):
        unavailable = self.send(Latitude=91, Longitude=181).json()
        invalid = self.send(Latitude=92).json()
        self.assertEqual(unavailable["reason_codes"], ["position_unavailable"])
        self.assertEqual(invalid["reason_codes"], ["position_out_of_range"])
        self.assertEqual(unavailable["position_status"], "invalid")
        self.assertEqual(invalid["recommendation_status"], "held")

    def test_coordinate_boundary_and_provider_validation(self):
        self.assertEqual(self.send(Latitude=-90, Longitude=180).json()["position_status"], "unverified")
        response = self.send(Valid=False).json()
        self.assertEqual(response["reason_codes"], ["provider_marked_invalid"])
        self.assertEqual(response["position_status"], "invalid")

    def test_bad_mmsi_and_timestamp_rejected(self):
        self.assertEqual(self.send(UserID=0).status_code, 422)
        self.assertEqual(self.send(Timestamp=64).status_code, 422)


if __name__ == "__main__":
    unittest.main()
