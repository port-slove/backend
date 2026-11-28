import asyncio
import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.ais_live import AisLiveCollector, parse_box
from app.api.main import create_app


class AisLiveSubscriptionTests(unittest.TestCase):
    def test_subscription_sent_and_received_without_network(self):
        report = {
            "MessageType": "PositionReport",
            "MetaData": {},
            "Message": {
                "PositionReport": {
                    "UserID": 123456789,
                    "Valid": True,
                    "Latitude": 35.1,
                    "Longitude": 129.1,
                    "Sog": 2.0,
                    "Cog": 50.0,
                    "Timestamp": 10,
                }
            },
        }

        async def scenario():
            sent = []
            published = []
            event = asyncio.Event()

            async def sink(fields):
                published.append(fields)

            class Socket:
                async def __aenter__(self):
                    return self

                async def __aexit__(self, *args):
                    return None

                async def send(self, value):
                    sent.append(json.loads(value))

                def __aiter__(self):
                    return self

                async def __anext__(self):
                    if not event.is_set():
                        event.set()
                        return json.dumps(report)
                    await asyncio.Future()

            collector = AisLiveCollector(
                "fake-key", parse_box("35,128,36,130"), lambda *a, **kw: Socket(), sink
            )
            task = asyncio.create_task(collector.run())
            await asyncio.wait_for(event.wait(), timeout=2)
            await asyncio.sleep(0.01)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertEqual(sent[0]["FilterMessageTypes"], ["PositionReport"])
            self.assertEqual(published[0]["mmsi"], "123456789")

        asyncio.run(scenario())


class AisLiveIdleTests(unittest.TestCase):
    def test_silent_socket_is_reconnected_after_idle_timeout(self):
        from unittest.mock import patch as mock_patch

        import app.ais_live as ais_live

        opened = []

        async def sink(fields):
            return None

        class SilentSocket:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def send(self, value):
                return None

            def __aiter__(self):
                return self

            async def __anext__(self):
                await asyncio.Future()

        def connect(*args, **kwargs):
            opened.append(1)
            return SilentSocket()

        async def scenario():
            collector = AisLiveCollector("fake-key", parse_box("35,128,36,130"), connect, sink)
            task = asyncio.create_task(collector.run())
            await asyncio.sleep(1.5)  # first idle timeout + 1s reconnect backoff
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

        with (
            mock_patch.object(ais_live, "IDLE_TIMEOUT_SECONDS", 0.05),
            mock_patch.object(ais_live.secrets, "randbelow", lambda n: 0),
        ):
            with self.assertLogs("app.ais_live", level="WARNING") as logs:
                asyncio.run(scenario())
        self.assertGreaterEqual(len(opened), 2)
        self.assertTrue(any("TimeoutError" in line for line in logs.output))


class AisLiveApiConfigTests(unittest.TestCase):
    def test_unconfigured_and_invalid_config_api(self):
        with patch.dict("os.environ", {"POPO_AISSTREAM_API_KEY": "", "POPO_AISSTREAM_BBOX": ""}):
            with TestClient(create_app()) as client:
                self.assertEqual(client.get("/v1/ais/positions").json()["status"], "not_configured")
        with patch.dict("os.environ", {"POPO_AISSTREAM_API_KEY": "fake-key", "POPO_AISSTREAM_BBOX": "bad"}):
            with TestClient(create_app()) as client:
                response = client.get("/v1/ais/positions")
                self.assertEqual(response.json()["status"], "invalid_configuration")
                self.assertNotIn("fake-key", response.text)


if __name__ == "__main__":
    unittest.main()
