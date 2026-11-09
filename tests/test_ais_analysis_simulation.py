import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.ais_analysis_simulation import AisAnalysisInput, analyze_ais
from app.api.main import app


class AisAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, 2, tzinfo=timezone.utc)
        self.first = dict(observed_at=self.now - timedelta(hours=1), received_at=self.now - timedelta(hours=1),
                          latitude_deg=0.0, longitude_deg=0.0, provider_valid=True, sog_kn=5.0)
        self.latest = dict(observed_at=self.now, received_at=self.now, latitude_deg=0.0, longitude_deg=0.1,
                           provider_valid=True, sog_kn=5.0)
        self.track = dict(ship_id="S", max_speed_kn=10.0, samples=[self.first, self.latest])
        ais = {key: self.latest[key] for key in ("observed_at", "received_at", "latitude_deg", "longitude_deg")}
        self.radar = dict(ship_id="S", ais=ais, radar=ais, max_distance_nm=1.0, max_time_difference_seconds=60.0)

    def analyze(self, **changes):
        return analyze_ais(AisAnalysisInput(**{"track": self.track, "radar": self.radar, **changes}), self.now)

    def test_matching_snapshots_link_to_score_but_do_not_verify(self):
        result = self.analyze()
        self.assertEqual((result.status, result.radar.status, result.reliability.score), ("available", "match", 100))
        self.assertEqual(result.computed_at, result.track.computed_at)
        self.assertEqual(result.computed_at, result.reliability.computed_at)
        self.assertEqual((result.position_status, result.recommendation_status), ("unverified", "held"))
        self.assertFalse(result.alert)

    def test_speed_and_radar_mismatch_are_separate_evidence(self):
        radar = {**self.radar, "radar": {**self.radar["radar"], "longitude_deg": 1.0}}
        result = self.analyze(track={**self.track, "max_speed_kn": 1.0}, radar=radar)
        self.assertEqual(result.reliability.score, 0)
        self.assertEqual([item.reason for item in result.reliability.deductions],
                         ["position_jump", "speed_anomaly", "radar_mismatch"])
        self.assertTrue(result.alert)

    def test_inconclusive_radar_does_not_imply_mismatch(self):
        radar = {**self.radar, "radar": {**self.radar["radar"],
                                        "observed_at": self.now - timedelta(minutes=2)}}
        result = self.analyze(radar=radar)
        self.assertEqual(result.radar.status, "inconclusive")
        self.assertIsNone(result.reliability.inputs.radar_match)
        self.assertEqual(result.reliability.score, 100)

    def test_mismatched_snapshot_is_rejected_and_future_sample_unavailable(self):
        with self.assertRaises(ValidationError):
            self.analyze(radar={**self.radar, "ship_id": "other"})
        radar = {**self.radar, "ais": {**self.radar["ais"], "longitude_deg": 0.2}}
        with self.assertRaises(ValidationError):
            self.analyze(radar=radar)
        future = {**self.latest, "received_at": self.now + timedelta(seconds=1)}
        result = self.analyze(track={**self.track, "samples": [self.first, future]}, radar=None)
        self.assertEqual((result.status, result.reason, result.reliability), ("unavailable", "received_in_future", None))

    def test_http_without_radar_does_not_call_external_api(self):
        now = datetime.now(timezone.utc) - timedelta(seconds=1)
        sample = {**self.latest, "observed_at": now.isoformat(), "received_at": now.isoformat()}
        response = TestClient(app).post("/v1/simulation/ais-analysis",
                                       json={"track": {**self.track, "samples": [sample]}, "radar": None})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["source_mode"], response.json()["recommendation_status"]),
                         ("simulation", "held"))

    def test_missing_or_unavailable_speed_and_single_point_do_not_invent_evidence(self):
        for sog in (None, 102.3):
            latest = {**self.latest, "sog_kn": sog}
            result = self.analyze(track={**self.track, "samples": [self.first, latest]}, radar=None)
            self.assertEqual((result.reliability.status, result.reliability.reason, result.reliability.score),
                             ("unavailable", "insufficient_evidence", None))
            self.assertIsNone(result.alert)
        result = self.analyze(track={**self.track, "samples": [self.latest]}, radar=None)
        self.assertEqual(result.reliability.reason, "insufficient_evidence")
        self.assertIsNone(result.reliability.inputs.position_jump)
        saturated = {**self.latest, "sog_kn": 102.2}
        result = self.analyze(track={**self.track, "max_speed_kn": 120.0, "samples": [self.first, saturated]}, radar=None)
        self.assertEqual(result.reliability.reason, "insufficient_evidence")
        high_speed = {**self.latest, "sog_kn": 20.0}
        result = self.analyze(track={**self.track, "samples": [high_speed]}, radar=None)
        self.assertTrue(result.alert)
        self.assertEqual(result.reliability.reason, "insufficient_evidence")


if __name__ == "__main__":
    unittest.main()
