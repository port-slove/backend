import unittest
from datetime import datetime, timedelta, timezone

from app.mvp_core import ALERT_SCORE_THRESHOLD, Observation, evaluate_track, haversine_nm, parse_provider_time
from app.mvp_recommend import PORT_REFERENCE, VesselSpec, berth_timeline, plan_vessel

UTC = timezone.utc
T0 = datetime(2026, 11, 16, 1, 0, tzinfo=UTC)
REF_LAT, REF_LON = PORT_REFERENCE["incheon"]


def obs(
    i,
    *,
    minutes=0,
    lat=37.85,
    lon=126.60,
    sog=12.0,
    valid=True,
    status="unverified",
    codes=(),
    provider_minutes=None,
    provider=True,
    mmsi=1,
):
    received = T0 + timedelta(minutes=minutes)
    prov = None
    if provider:
        base = T0 + timedelta(minutes=minutes if provider_minutes is None else provider_minutes)
        prov = base
    return Observation(
        id=i,
        mmsi=mmsi,
        received_at=received,
        provider_time=prov,
        latitude=lat,
        longitude=lon,
        sog_kn=sog,
        cog_deg=180.0,
        provider_valid=valid,
        position_status=status,
        reason_codes=tuple(codes),
    )


def codes_of(result):
    return {r["code"] for r in result["reasons"]}


class ReliabilityTests(unittest.TestCase):
    def test_clean_track_is_ok_with_full_score(self):
        track = [obs(1, minutes=0), obs(2, minutes=10, lat=37.85 - 2 / 60)]
        result = evaluate_track(track)
        self.assertEqual((result["score"], result["status"], result["anomaly"]), (100, "ok", False))
        self.assertEqual(result["reasons"], [])

    def test_impossible_speed_is_anomaly_and_alert(self):
        # 0.8 deg latitude (~48 nm) in one hour is about 48 kn: not plausible.
        track = [obs(1, minutes=0, sog=48.0), obs(2, minutes=60, lat=37.05, sog=48.0)]
        result = evaluate_track(track)
        self.assertIn("impossible_speed", codes_of(result))
        self.assertTrue(result["anomaly"])
        self.assertEqual(result["status"], "alert")

    def test_sog_mismatch_is_penalty_without_anomaly(self):
        track = [obs(1, minutes=0, sog=30.0), obs(2, minutes=60, lat=37.85 - 0.1, sog=30.0)]
        result = evaluate_track(track)
        self.assertIn("sog_mismatch", codes_of(result))
        self.assertFalse(result["anomaly"])
        self.assertEqual(result["score"], 85)
        self.assertEqual(result["status"], "ok")

    def test_long_gap_between_observations_is_not_checked(self):
        track = [obs(1, minutes=0, sog=16.0), obs(2, minutes=180, lat=37.05, sog=16.0)]
        result = evaluate_track(track)
        self.assertEqual(result["reasons"], [])
        self.assertEqual(result["score"], 100)

    def test_unavailable_position_and_provider_invalid_are_penalized(self):
        track = [obs(1, minutes=0, lat=91.0, codes=("position_unavailable",), valid=False, status="invalid")]
        result = evaluate_track(track)
        self.assertEqual(codes_of(result), {"position_unavailable", "provider_invalid"})
        self.assertEqual(result["score"], 20)
        self.assertEqual(result["status"], "alert")

    def test_duplicate_observation_detected(self):
        track = [obs(1, minutes=0), obs(2, minutes=1)]
        track[1] = Observation(**{**track[1].__dict__, "provider_time": track[0].provider_time})
        result = evaluate_track(track)
        self.assertIn("duplicate_observation", codes_of(result))

    def test_provider_time_reversal_is_anomaly(self):
        track = [obs(1, minutes=0, provider_minutes=10), obs(2, minutes=1, provider_minutes=5)]
        result = evaluate_track(track)
        self.assertIn("provider_time_reversal", codes_of(result))
        self.assertTrue(result["anomaly"])
        self.assertEqual(result["status"], "alert")

    def test_missing_provider_time_is_small_penalty(self):
        result = evaluate_track([obs(1, minutes=0, provider=False)])
        self.assertEqual(codes_of(result), {"provider_time_missing"})
        self.assertEqual(result["score"], 95)

    def test_score_never_below_zero(self):
        track = [
            obs(1, minutes=0, lat=91.0, codes=("position_unavailable",), valid=False, status="invalid"),
            obs(2, minutes=1, lat=37.0, sog=99.0, provider_minutes=-5),
        ]
        result = evaluate_track(track)
        self.assertGreaterEqual(result["score"], 0)

    def test_no_observations_is_no_data(self):
        result = evaluate_track([])
        self.assertEqual(result["status"], "no_data")

    def test_repeated_evaluation_is_deterministic_and_time_does_not_raise_score(self):
        track = [obs(1, minutes=0, sog=30.0), obs(2, minutes=60, lat=37.85 - 0.1, sog=30.0)]
        first = evaluate_track(track)
        second = evaluate_track(track)
        self.assertEqual(first, second)
        self.assertLess(first["score"], 100)

    def test_threshold_is_forty(self):
        self.assertEqual(ALERT_SCORE_THRESHOLD, 40)

    def test_parse_provider_time(self):
        self.assertEqual(
            parse_provider_time("2026-11-16 01:02:03.000000000 +0000 UTC"),
            datetime(2026, 11, 16, 1, 2, 3, tzinfo=UTC),
        )
        self.assertIsNone(parse_provider_time("bad"))
        self.assertIsNone(parse_provider_time(None))


def _good_latest(sog=12.0, lat=37.85):
    return obs(9, minutes=10, lat=lat, sog=sog)


OK_EVAL = {"status": "ok", "score": 100, "anomaly": False, "reasons": []}
SPEC = VesselSpec(min_speed_kn=5.0, max_speed_kn=16.0, ref_speed_kn=12.0, ref_fuel_t_per_h=2.0)


class RecommendationTests(unittest.TestCase):
    def setUp(self):
        self.now = T0 + timedelta(minutes=10)
        self.latest = _good_latest()
        self.dist = haversine_nm(self.latest.latitude, self.latest.longitude, REF_LAT, REF_LON)

    def _plan(self, **overrides):
        kwargs = dict(
            now=self.now,
            port_code="incheon",
            latest=self.latest,
            evaluation=OK_EVAL,
            spec=SPEC,
            berth_id="B1",
            berth_available_at=self.now + timedelta(hours=6),
        )
        kwargs.update(overrides)
        return plan_vessel(**kwargs)

    def test_advised_plan_separates_eta_and_target_eta_and_units(self):
        plan = self._plan(berth_available_at=self.now + timedelta(hours=3))
        expected_eta = self.now + timedelta(hours=self.dist / 12.0)
        target = self.now + timedelta(hours=3)
        self.assertEqual(plan["status"], "advised")
        self.assertEqual(plan["eta_utc"], expected_eta.isoformat())
        self.assertEqual(plan["target_eta_utc"], target.isoformat())
        self.assertNotEqual(plan["eta_utc"], plan["target_eta_utc"])
        self.assertAlmostEqual(plan["required_speed_kn"], self.dist / 3.0, places=2)
        self.assertAlmostEqual(plan["advised_speed_kn"], self.dist / 3.0, places=2)
        self.assertEqual(plan["berth_source"], "simulation")
        self.assertGreater(plan["fuel_saved_t"], 0)
        self.assertAlmostEqual(plan["co2_saved_tco2"], plan["fuel_saved_t"] * 3.114, places=3)

    def test_berth_earlier_than_eta_keeps_eta_as_target(self):
        plan = self._plan(berth_available_at=self.now + timedelta(hours=1))
        self.assertEqual(plan["target_eta_utc"], plan["eta_utc"])
        self.assertEqual(plan["wait_hours_current"], 0.0)

    def test_berth_later_than_eta_creates_current_wait(self):
        plan = self._plan(berth_available_at=self.now + timedelta(hours=3))
        self.assertAlmostEqual(plan["wait_hours_current"], 3.0 - self.dist / 12.0, places=2)

    def test_exceeding_max_speed_is_infeasible_without_clamp(self):
        spec = VesselSpec(min_speed_kn=5.0, max_speed_kn=8.0, ref_speed_kn=12.0, ref_fuel_t_per_h=2.0)
        plan = self._plan(spec=spec, berth_available_at=self.now + timedelta(hours=2))
        self.assertEqual((plan["status"], plan["reason"]), ("infeasible", "exceeds_max_speed"))
        self.assertIsNone(plan["advised_speed_kn"])
        self.assertIsNone(plan["fuel_saved_t"])

    def test_below_min_speed_goes_to_review(self):
        spec = VesselSpec(min_speed_kn=15.0, max_speed_kn=16.0, ref_speed_kn=12.0, ref_fuel_t_per_h=2.0)
        plan = self._plan(spec=spec)
        self.assertEqual((plan["status"], plan["reason"]), ("review", "below_min_speed_wait_at_anchorage"))
        self.assertIsNone(plan["advised_speed_kn"])

    def test_target_in_past_is_infeasible(self):
        at_port = obs(9, minutes=10, lat=REF_LAT, lon=REF_LON, sog=5.0)
        plan = self._plan(latest=at_port, berth_available_at=self.now - timedelta(minutes=5))
        self.assertEqual((plan["status"], plan["reason"]), ("infeasible", "target_in_past"))

    def test_alert_evaluation_holds_recommendation(self):
        plan = self._plan(evaluation={"status": "alert"})
        self.assertEqual((plan["status"], plan["reason"]), ("held", "alert"))
        self.assertIsNone(plan["advised_speed_kn"])

    def test_invalid_latest_position_holds(self):
        bad = obs(9, minutes=10, lat=91.0, valid=False, status="invalid", codes=("position_unavailable",))
        plan = self._plan(latest=bad)
        self.assertEqual((plan["status"], plan["reason"]), ("held", "latest_position_invalid"))

    def test_stationary_vessel_has_no_eta(self):
        plan = self._plan(latest=_good_latest(sog=0.1))
        self.assertEqual((plan["status"], plan["reason"]), ("eta_unavailable", "vessel_stationary"))
        self.assertIsNone(plan["eta_utc"])

    def test_missing_spec_and_berth_are_explicit(self):
        self.assertEqual(self._plan(spec=None)["status"], "spec_missing")
        plan = self._plan(berth_id=None, berth_available_at=None)
        self.assertEqual(plan["status"], "berth_unavailable")
        self.assertIsNone(plan["target_eta_utc"])

    def test_no_observation(self):
        plan = self._plan(latest=None)
        self.assertEqual(plan["status"], "no_observation")

    def test_plan_is_deterministic(self):
        self.assertEqual(self._plan(), self._plan())

    def test_berth_timeline_marks_simulation_source(self):
        plan = self._plan()
        plan["mmsi"] = 1
        timeline = berth_timeline(
            [{"berth_id": "B1", "available_at_utc": self.now + timedelta(hours=6)}], [plan]
        )
        self.assertEqual(timeline[0]["source"], "simulation")
        self.assertEqual(timeline[0]["planned_arrivals"][0]["mmsi"], 1)
        self.assertEqual(len(timeline[0]["anticipated_waits"]), 1)


if __name__ == "__main__":
    unittest.main()
