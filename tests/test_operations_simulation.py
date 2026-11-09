import unittest

from fastapi.testclient import TestClient

from app.api.main import app


class OperationSimulationTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.base = {"record_id": "r1", "vessel_id": "v1"}

    @staticmethod
    def events(*actions):
        return [{"action": action, "actor": "operator", "occurred_at": f"2025-01-01T00:0{i}:00Z"} for i, action in enumerate(actions)]

    def test_recommendation_lifecycle(self):
        for actions, status in [(('create',), 'draft'), (('create', 'approve'), 'approved'),
                                (('create', 'approve', 'send'), 'pending'),
                                (('create', 'approve', 'send', 'accept'), 'accepted'),
                                (('create', 'approve', 'send', 'reject'), 'rejected')]:
            response = self.client.post('/v1/simulation/recommendation-record', json={**self.base, 'position_verified': True, 'events': self.events(*actions)})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()['status'], status)
            self.assertEqual(response.json()['source_mode'], 'simulation')
            self.assertFalse(response.json()['external_transmission'])
            self.assertEqual(response.json()['storage'], 'client_supplied_not_persisted')

    def test_invalid_transitions_and_unverified_hold(self):
        for actions, verified in [(('create', 'send'), True), (('create', 'approve'), False),
                                  (('create', 'approve', 'send', 'accept', 'reject'), True)]:
            response = self.client.post('/v1/simulation/recommendation-record', json={**self.base, 'position_verified': verified, 'events': self.events(*actions)})
            self.assertEqual(response.status_code, 422)
        response = self.client.post('/v1/simulation/recommendation-record', json={**self.base, 'position_verified': False, 'events': self.events('create')})
        self.assertEqual(response.status_code, 200)

    def test_incident_targets_and_notes(self):
        for target in ('vts', 'coast_guard'):
            for actions, status in [(('create',), 'requested'), (('create', 'complete'), 'completed')]:
                events = self.events(*actions)
                events[-1]['note'] = 'simulation result'
                response = self.client.post('/v1/simulation/incident-record', json={**self.base, 'target': target, 'reason': 'position anomaly', 'events': events})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()['status'], status)
                self.assertEqual(response.json()['input']['events'][-1]['note'], 'simulation result')
                self.assertFalse(response.json()['external_transmission'])
        response = self.client.post('/v1/simulation/incident-record', json={**self.base, 'target': 'vts', 'reason': 'x', 'events': self.events('complete')})
        self.assertEqual(response.status_code, 422)

    def test_invalid_times_and_untrusted_fields(self):
        events = self.events('create', 'approve')
        events.reverse()
        for modified in (events, [{'action': 'create', 'actor': 'x', 'occurred_at': '2999-01-01T00:00:00Z'}],
                         [{'action': 'create', 'actor': 'x', 'occurred_at': '2025-01-01T00:00:00'}]):
            response = self.client.post('/v1/simulation/recommendation-record', json={**self.base, 'position_verified': True, 'events': modified})
            self.assertEqual(response.status_code, 422)
        response = self.client.post('/v1/simulation/incident-record', json={**self.base, 'target': 'vts', 'reason': 'x', 'events': self.events('create'), 'external_transmission': True})
        self.assertEqual(response.status_code, 422)


if __name__ == '__main__':
    unittest.main()
