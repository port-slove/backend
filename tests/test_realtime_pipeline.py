"""Real-time pipeline: Real Producer -> Redis Streams -> State Consumer / Analytics Worker.

Redis-backed tests run against a real Redis when POPO_TEST_REDIS_URL is reachable (default
redis://127.0.0.1:6380/15, DB 15 is flushed); otherwise they are skipped with a reason.
"""

import asyncio
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from functools import partial
from pathlib import Path

import httpx
import redis.asyncio as redis

from app import analytics_worker, state_consumer
from app.ai_analysis_history import AiAnalysisHistory
from app.ai_client import AiClient
from app.ais_live import AisLiveCollector, parse_box
from app.ais_store import AisObservationStore
from app.realtime import (
    ANALYSIS_KEY,
    EVENTS_STREAM,
    GROUP_ANALYSIS,
    GROUP_STATE,
    STATE_KEY,
    ensure_group,
    publish,
    read_group,
)

TEST_REDIS_URL = os.environ.get("POPO_TEST_REDIS_URL", "redis://127.0.0.1:6380/15")
NOW = datetime(2026, 11, 25, 6, 0, tzinfo=timezone.utc)


def report(mmsi=123456789, lat=37.45, lon=126.6, sog=7.5, cog=81.0, valid=True, time_utc=None, valid_ts=True):
    time_utc = time_utc or "2026-11-25 06:00:00.000000000 +0000 UTC"
    return {
        "MessageType": "PositionReport",
        "MetaData": {"MMSI": mmsi, "time_utc": time_utc},
        "Message": {
            "PositionReport": {
                "UserID": mmsi,
                "Valid": valid,
                "Latitude": lat,
                "Longitude": lon,
                "Sog": sog,
                "Cog": cog,
                "Timestamp": 10,
            }
        },
    }


def redis_available() -> bool:
    async def probe() -> bool:
        client = redis.from_url(TEST_REDIS_URL, socket_connect_timeout=1)
        try:
            return bool(await client.ping())
        except Exception:
            return False
        finally:
            await client.aclose()

    return asyncio.run(probe())


REDIS_OK = redis_available()


class CollectorProducerTests(unittest.IsolatedAsyncioTestCase):
    """Real Producer behaviour without Redis: what gets published."""

    async def asyncSetUp(self):
        self.published: list[dict] = []

        async def sink(fields):
            self.published.append(fields)

        self.collector = AisLiveCollector("fake-key", parse_box("35,128,36,130"), None, publish=sink)

    async def test_valid_position_is_published_as_flat_event_and_not_judged(self):
        await self.collector.ingest(json.dumps(report()), NOW)
        self.assertEqual(len(self.published), 1)
        event = self.published[0]
        self.assertEqual(event["mmsi"], "123456789")
        self.assertEqual(event["position_status"], "unverified")
        self.assertEqual(event["port_code"], "incheon")
        self.assertEqual(json.loads(event["raw"])["MessageType"], "PositionReport")

    async def test_subscription_confirmation_and_garbage_are_not_published(self):
        await self.collector.ingest(json.dumps({"MessageType": "SubscriptionConfirmation"}), NOW)
        await self.collector.ingest(b"not json", NOW)
        self.assertEqual(self.collector.status, "subscribed")
        self.assertEqual(self.published, [])

    async def test_out_of_range_coordinates_are_published_as_invalid(self):
        await self.collector.ingest(json.dumps(report(lat=91)), NOW)
        self.assertEqual(self.published[0]["position_status"], "invalid")

    async def test_publish_failure_is_counted_and_stream_continues(self):
        async def broken(fields):
            raise redis.RedisError("down")

        self.collector._publish = broken
        await self.collector.ingest(json.dumps(report()), NOW)
        self.assertEqual(self.collector.publish_error_count, 1)

    async def test_valid_position_marks_subscription_live_without_confirmation(self):
        self.assertEqual(self.collector.status, "connecting")
        await self.collector.ingest(json.dumps(report()), NOW)
        self.assertEqual(self.collector.status, "subscribed")

    def test_invalid_bounding_boxes_rejected(self):
        for box in ("nan,1,2,3", "1,2,1,3", "1,2,3", "1,2,3,181"):
            with self.assertRaises(ValueError):
                parse_box(box)


@unittest.skipUnless(REDIS_OK, f"Redis not reachable at {TEST_REDIS_URL}")
class PipelineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = redis.from_url(TEST_REDIS_URL, decode_responses=True)
        await self.client.flushdb()
        await ensure_group(self.client, GROUP_STATE)
        await ensure_group(self.client, GROUP_ANALYSIS)
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Path(self._tmp.name) / "ais.sqlite"
        self.store = AisObservationStore(self.db)
        self.history = AiAnalysisHistory(self.db)
        self.ai_packets: list[dict] = []
        self.last_ts: dict[str, datetime] = {}
        self.ai_mode = "ok"
        self.collector = AisLiveCollector(
            "fake-key",
            parse_box("35,128,36,130"),
            None,
            publish=partial(publish, self.client),
            port_code="incheon",
        )

    async def asyncTearDown(self):
        await self.client.flushdb()
        await self.client.aclose()
        self._tmp.cleanup()

    def ai_client(self) -> AiClient:
        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            self.ai_packets.append(body)
            if self.ai_mode == "down":
                raise httpx.ConnectError("refused")
            if self.ai_mode == "reject":
                return httpx.Response(422, json={"detail": "bad"})
            ts = datetime.fromisoformat(body["timestamp"])
            last = self.last_ts.get(body["mmsi"])
            if last is not None and ts <= last:  # mirrors popo-ai: out-of-order is never judged
                return httpx.Response(
                    200,
                    json={
                        "accepted": False,
                        "mmsi": body["mmsi"],
                        "alert_level": None,
                        "reason": "out_of_order",
                    },
                )
            self.last_ts[body["mmsi"]] = ts
            return httpx.Response(
                200,
                json={
                    "accepted": True,
                    "mmsi": body["mmsi"],
                    "alert_level": "NORMAL",
                    "reason": "normal",
                    "reason_ko": "정상 운항",
                    "nll_score": -2.0,
                    "pred_next_lat": 37.4501,
                    "pred_next_lon": 126.6002,
                },
            )

        return AiClient(transport=httpx.MockTransport(handler))

    async def drain_state(self):
        entries = await read_group(self.client, GROUP_STATE, "t-state", block_ms=10)
        await state_consumer.process_entries(self.client, self.store, entries)
        return entries

    async def drain_analysis(self, ai):
        entries = await read_group(self.client, GROUP_ANALYSIS, "t-analysis", block_ms=10)
        await analytics_worker.process_entries(self.client, ai, self.history, entries, [0])
        return entries

    async def test_event_reaches_snapshot_and_raw_store(self):
        await self.collector.ingest(json.dumps(report()), NOW)
        await self.drain_state()
        snap = await self.client.hgetall(STATE_KEY.format(mmsi=123456789))
        self.assertEqual(snap["position_status"], "unverified")
        self.assertEqual(json.loads(snap["raw"])["Message"]["PositionReport"]["UserID"], 123456789)
        with sqlite3.connect(self.db) as conn:
            count = conn.execute("SELECT COUNT(*) FROM ais_observations WHERE source_mode='live'").fetchone()[
                0
            ]
        self.assertEqual(count, 1)

    async def test_invalid_position_is_kept_in_snapshot_and_raw_store(self):
        await self.collector.ingest(json.dumps(report(lat=91)), NOW)
        await self.drain_state()
        snap = await self.client.hgetall(STATE_KEY.format(mmsi=123456789))
        self.assertEqual(snap["position_status"], "invalid")
        with sqlite3.connect(self.db) as conn:
            count = conn.execute("SELECT COUNT(*) FROM ais_observations").fetchone()[0]
        self.assertEqual(count, 1)

    async def test_storage_failure_still_updates_snapshot(self):
        await self.collector.ingest(json.dumps(report()), NOW)

        class Broken:
            def insert(self, **kwargs):
                raise sqlite3.OperationalError("disk full")

        entries = await read_group(self.client, GROUP_STATE, "t-state", block_ms=10)
        await state_consumer.process_entries(self.client, Broken(), entries)
        snap = await self.client.hgetall(STATE_KEY.format(mmsi=123456789))
        self.assertEqual(snap["position_status"], "unverified")

    async def test_non_position_frames_never_reach_stream(self):
        await self.collector.ingest(json.dumps({"MessageType": "SubscriptionConfirmation"}), NOW)
        self.assertEqual(await self.client.xlen(EVENTS_STREAM), 0)

    async def test_each_packet_is_judged_in_stream_order_and_stored(self):
        for i in range(3):
            stamp = f"2026-11-25 06:00:{i * 10:02d}.000000000 +0000 UTC"
            await self.collector.ingest(json.dumps(report(lon=126.6 + i * 0.001, time_utc=stamp)), NOW)
        await self.drain_state()
        ai = self.ai_client()
        await self.drain_analysis(ai)
        await ai.aclose()
        stamps = [p["timestamp"] for p in self.ai_packets]
        self.assertEqual(stamps, sorted(stamps))
        self.assertEqual(len(self.ai_packets), 3)
        analysis = await self.client.hgetall(ANALYSIS_KEY.format(mmsi=123456789))
        self.assertEqual((analysis["status"], analysis["alert_level"]), ("ok", "NORMAL"))
        self.assertEqual(analysis["model"], "transformer_b200.pt")
        self.assertEqual(analysis["source_mode"], "live")
        self.assertEqual(len(self.history.recent("123456789")), 3)

    async def test_ai_down_is_recorded_as_unavailable_never_normal(self):
        await self.collector.ingest(json.dumps(report()), NOW)
        await self.drain_state()
        self.ai_mode = "down"
        ai = self.ai_client()
        await self.drain_analysis(ai)
        await ai.aclose()
        analysis = await self.client.hgetall(ANALYSIS_KEY.format(mmsi=123456789))
        self.assertEqual(analysis["status"], "unavailable")
        self.assertEqual(analysis["alert_level"], "")
        row = self.history.recent("123456789")[0]
        self.assertEqual((row["status"], row["alert_level"]), ("unavailable", None))

    async def test_invalid_position_is_not_sent_to_model(self):
        await self.collector.ingest(json.dumps(report(lat=91)), NOW)
        await self.drain_state()
        ai = self.ai_client()
        await self.drain_analysis(ai)
        await ai.aclose()
        self.assertEqual(self.ai_packets, [])
        analysis = await self.client.hgetall(ANALYSIS_KEY.format(mmsi=123456789))
        self.assertEqual(analysis["status"], "not_judged_invalid_position")

    async def test_out_of_order_packet_is_recorded_as_not_judged(self):
        stamps = ["06:00:00", "06:00:20", "06:00:10"]  # third packet is older than the second
        for hms in stamps:
            stamp = f"2026-11-25 {hms}.000000000 +0000 UTC"
            await self.collector.ingest(json.dumps(report(time_utc=stamp)), NOW)
        await self.drain_state()
        ai = self.ai_client()
        await self.drain_analysis(ai)
        await ai.aclose()
        self.assertEqual(len(self.ai_packets), 3)  # all sent; the model rejects the late one
        analysis = await self.client.hgetall(ANALYSIS_KEY.format(mmsi=123456789))
        self.assertEqual(analysis["status"], "not_judged_out_of_order")
        self.assertEqual(analysis["alert_level"], "")

    async def test_no_simulation_keys_are_created(self):
        await self.collector.ingest(json.dumps(report()), NOW)
        await self.drain_state()
        ai = self.ai_client()
        await self.drain_analysis(ai)
        await ai.aclose()
        keys = [k async for k in self.client.scan_iter(match="sim:*")]
        self.assertEqual(keys, [])


if __name__ == "__main__":
    unittest.main()
