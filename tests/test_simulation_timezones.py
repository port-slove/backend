import unittest
from datetime import datetime, timedelta, timezone

from app.berth_simulation import BerthCandidate
from app.jit_simulation import JitInput
from app.kpi_simulation import VesselSnapshot
from app.timeline_simulation import TimelineSegment


class SimulationTimezoneTests(unittest.TestCase):
    def test_offsets_are_normalized_to_utc_across_inputs(self):
        kst = timezone(timedelta(hours=9))
        local = datetime(2026, 1, 1, 9, tzinfo=kst)
        expected = datetime(2026, 1, 1, tzinfo=timezone.utc)
        jit = JitInput(ship_id="S", position_status="verified", observed_at=local, received_at=local,
                       berth_available_at=local + timedelta(hours=5), distance_nm=10.0, current_speed_kn=5.0,
                       min_speed_kn=1.0, max_speed_kn=10.0, wind_speed_mps=0.0, wind_incidence_deg=0.0,
                       wave_height_m=0.0,
                       current_along_track_kn=0.0,
                       fuel_reference_speed_kn=5.0, fuel_reference_t_per_hour=1.0,
                       anchorage_fuel_t_per_hour=0.0, co2_t_per_fuel_t=1.0)
        berth = BerthCandidate(berth_id="A", available_at=local, max_length_m=10.0,
                               max_draft_m=5.0, allowed_ship_types=["container"])
        vessel = VesselSnapshot(ship_id="S", state="anchored", anchored_at=local, requires_attention=False)
        segment = TimelineSegment(segment_id="1", berth_id="A", ship_id="S", kind="loading",
                                  starts_at=local, ends_at=local + timedelta(hours=1))
        self.assertEqual(jit.observed_at.isoformat(), expected.isoformat())
        self.assertEqual(berth.available_at.isoformat(), expected.isoformat())
        self.assertEqual(vessel.anchored_at.isoformat(), expected.isoformat())
        self.assertEqual(segment.starts_at.isoformat(), expected.isoformat())


if __name__ == "__main__":
    unittest.main()
