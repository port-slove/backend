import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.cargo_impact_simulation import CargoImpactInput, calculate_cargo_impact


class CargoImpactTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        history = [dict(history_id=str(i), ship_id="H", ship_type="container", berth_id="A",
                        cargo_type="cargo", ship_length_m=100.0, draft_m=8.0,
                        handled_t=20.0, handling_hours=2.0, completed_at=self.now - timedelta(days=1))
                   for i in range(3)]
        self.cargo = dict(ship_id="BERTHED", ship_type="container", berth_id="A", cargo_type="cargo",
                          ship_length_m=100.0, draft_m=8.0, total_cargo_t=100.0, handled_t=20.0,
                          started_at=self.now - timedelta(hours=2), observed_at=self.now, received_at=self.now,
                          scheduled_completion_at=self.now + timedelta(hours=6), history=history)
        self.jit = dict(ship_id="INBOUND", position_status="verified", observed_at=self.now, received_at=self.now,
                        berth_available_at=self.now + timedelta(hours=6), distance_nm=100.0, current_speed_kn=20.0,
                        min_speed_kn=5.0, max_speed_kn=22.0, wind_speed_mps=0.0, wind_incidence_deg=0.0,
                        wave_height_m=0.0, current_along_track_kn=0.0, fuel_reference_speed_kn=10.0,
                        fuel_reference_t_per_hour=10.0, anchorage_fuel_t_per_hour=1.0, co2_t_per_fuel_t=3.0)
        self.affected = dict(berth_id="A", previous=self.jit)

    def calculate(self, **changes):
        data = CargoImpactInput(**{"cargo": self.cargo, "affected_vessels": [self.affected], **changes})
        return calculate_cargo_impact(data, self.now)

    def test_predicted_berth_delay_reaches_same_ship_recalculation(self):
        result = self.calculate()
        self.assertEqual(result.status, "available")
        self.assertEqual(result.cargo_prediction.estimated_completion_at, self.now + timedelta(hours=8))
        impact = result.impacts[0]
        self.assertEqual(impact.changed_fields, ["berth_available_at"])
        self.assertEqual(impact.previous.target_eta, self.now + timedelta(hours=6))
        self.assertEqual(impact.updated.target_eta, self.now + timedelta(hours=8))
        self.assertEqual(impact.updated.recommended_speed_kn, 12.5)
        self.assertEqual(impact.computed_at, result.computed_at)

    def test_unverified_position_stays_held_and_missing_history_stops(self):
        held = self.calculate(affected_vessels=[{**self.affected, "previous": {**self.jit, "position_status": "unverified"}}])
        self.assertEqual(held.impacts[0].updated.status, "held")
        self.assertIsNone(held.impacts[0].updated.recommended_speed_kn)
        unavailable = self.calculate(cargo={**self.cargo, "history": []})
        self.assertEqual((unavailable.status, unavailable.reason, unavailable.impacts),
                         ("unavailable", "cargo_prediction_unavailable", []))

    def test_inconsistent_berths_and_duplicate_ships_are_rejected(self):
        with self.assertRaises(ValidationError):
            self.calculate(affected_vessels=[{**self.affected, "berth_id": "B"}])
        with self.assertRaises(ValidationError):
            self.calculate(affected_vessels=[self.affected, self.affected])

    def test_http_response_is_simulation(self):
        now = datetime.now(timezone.utc)
        history = [{**h, "completed_at": (now - timedelta(days=1)).isoformat()} for h in self.cargo["history"]]
        cargo = {**self.cargo, "history": history, "started_at": (now - timedelta(hours=2)).isoformat(),
                 "observed_at": (now - timedelta(seconds=2)).isoformat(), "received_at": (now - timedelta(seconds=1)).isoformat(),
                 "scheduled_completion_at": (now + timedelta(hours=6)).isoformat()}
        jit = {**self.jit, "observed_at": (now - timedelta(seconds=2)).isoformat(),
               "received_at": (now - timedelta(seconds=1)).isoformat(),
               "berth_available_at": (now + timedelta(hours=6)).isoformat()}
        response = TestClient(app).post("/v1/simulation/cargo-impact",
                                       json={"cargo": cargo, "affected_vessels": [{"berth_id": "A", "previous": jit}]})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["source_mode"], "simulation")
        self.assertEqual(response.json()["impacts"][0]["updated"]["target_eta"],
                         response.json()["cargo_prediction"]["estimated_completion_at"])


if __name__ == "__main__":
    unittest.main()
