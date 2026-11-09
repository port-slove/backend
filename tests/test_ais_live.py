import asyncio
import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.ais_live import AisLiveCollector, parse_box
from app.api.main import create_app


class AisLiveTests(unittest.TestCase):
    def setUp(self):
        self.collector = AisLiveCollector('fake-key', parse_box('35,128,36,130'), None)
        self.now = datetime.now(timezone.utc)
        self.report = {'MessageType': 'PositionReport', 'MetaData': {}, 'Message': {'PositionReport': {
            'UserID': 123456789, 'Valid': True, 'Latitude': 35.1, 'Longitude': 129.1,
            'Sog': 2.0, 'Cog': 50.0, 'Timestamp': 10}}}

    def test_ingest_confirmation_and_position_remains_unverified(self):
        self.collector.ingest(json.dumps({'MessageType': 'SubscriptionConfirmation'}).encode(), self.now)
        self.assertEqual(self.collector.status, 'subscribed')
        self.collector.ingest(json.dumps(self.report).encode(), self.now)
        p = self.collector.records[123456789]
        self.assertEqual((p.source_mode, p.position_status, p.recommendation_status), ('live', 'unverified', 'held'))
        self.assertIsNone(p.observed_at)
        self.collector.ingest(b'not json', self.now)
        self.assertEqual(len(self.collector.records), 1)

    def test_out_of_range_coordinates_mark_invalid(self):
        self.report['Message']['PositionReport']['Latitude'] = 91
        self.collector.ingest(json.dumps(self.report), self.now)
        self.assertEqual(self.collector.records[123456789].position_status, 'invalid')

    def test_invalid_bounding_boxes_rejected(self):
        for box in ('nan,1,2,3', '1,2,1,3', '1,2,3', '1,2,3,181'):
            with self.assertRaises(ValueError):
                parse_box(box)

    def test_unconfigured_and_invalid_config_api(self):
        with patch.dict('os.environ', {'POPO_AISSTREAM_API_KEY': '', 'POPO_AISSTREAM_BBOX': ''}):
            with TestClient(create_app()) as client:
                self.assertEqual(client.get('/v1/ais/positions').json()['status'], 'not_configured')
        with patch.dict('os.environ', {'POPO_AISSTREAM_API_KEY': 'fake-key', 'POPO_AISSTREAM_BBOX': 'bad'}):
            with TestClient(create_app()) as client:
                response = client.get('/v1/ais/positions')
                self.assertEqual(response.json()['status'], 'invalid_configuration')
                self.assertNotIn('fake-key', response.text)

    def test_subscription_sent_and_received_without_network(self):
        async def scenario():
            sent = []
            event = asyncio.Event()
            class Socket:
                async def __aenter__(self): return self
                async def __aexit__(self, *args): return None
                async def send(self, value): sent.append(json.loads(value))
                def __aiter__(self): return self
                async def __anext__(self):
                    if not event.is_set():
                        event.set()
                        return json.dumps(self_message)
                    await asyncio.Future()
            self_message = self.report
            collector = AisLiveCollector('fake-key', parse_box('35,128,36,130'), lambda *a, **kw: Socket())
            task = asyncio.create_task(collector.run())
            await asyncio.wait_for(event.wait(), timeout=2)
            await asyncio.sleep(0)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertEqual(sent[0]['FilterMessageTypes'], ['PositionReport'])
            self.assertIn(123456789, collector.records)
        asyncio.run(scenario())


if __name__ == '__main__':
    unittest.main()
