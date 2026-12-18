"""Module 4 and Module 6 adapters: explicit, conservative, idempotent."""
import unittest
from unittest import mock

import mongomock

from core.diff import utcnow
from core.findings import integrations, store


class AdaptersTest(unittest.TestCase):
    def setUp(self):
        self.db = mongomock.MongoClient().watchtower
        self.program_id = '6850000000000000000000b1'
        self.db['programs'].insert_one({
            '_id': self.program_id, 'program_name': 'Adapter Program',
            'program_slug': 'adapter-program', 'source': 'test',
            'source_program_id': 'adapter-program', 'status': 'active',
            'last_seen_at': utcnow(), 'is_active': True,
        })

    def test_intelligence_event_without_endpoint_is_rejected(self):
        event_id = 'evt-no-url'
        self.db['intelligence_events'].insert_one({
            '_id': event_id, 'program_id': self.program_id,
            'event_type': 'SCOPE_EXPANDED',
            'new_value': '*.example.com',
            'scope_status_at_event': 'IN_SCOPE',
            'occurred_at': utcnow(),
        })
        with self.assertRaises(ValueError):
            integrations.import_intelligence_event(self.db, event_id)
        self.assertEqual(self.db[store.FINDINGS].count_documents({}), 0)

    def test_unknown_event_id_is_rejected(self):
        with self.assertRaises(ValueError):
            integrations.import_intelligence_event(self.db, 'missing')

    def test_intelligence_event_import_is_passive_and_idempotent(self):
        event_id = 'evt-with-url'
        self.db['intelligence_events'].insert_one({
            '_id': event_id, 'program_id': self.program_id,
            'event_type': 'TECHNOLOGY_CHANGE',
            'evidence': {'detail': 'moved to https://api.example.com/graphql'},
            'scope_status_at_event': 'IN_SCOPE',
            'occurred_at': utcnow(),
        })
        first = integrations.import_intelligence_event(self.db, event_id)
        self.assertTrue(first['created'])
        finding = self.db[store.FINDINGS].find_one({'_id': first['finding_id']})
        # A change is an observation, not a verdict.
        self.assertEqual(finding['status'], 'NEW')
        self.assertIsNone(finding['severity'])
        self.assertEqual(finding['endpoint'], 'https://api.example.com/graphql')
        observation = self.db[store.OBSERVATIONS].find_one(
            {'source_type': 'module4', 'source_id': event_id})
        self.assertIsNotNone(observation)
        self.assertEqual(observation['finding_id'], first['finding_id'])

        second = integrations.import_intelligence_event(self.db, event_id)
        self.assertFalse(second['created'])
        self.assertEqual(self.db[store.OBSERVATIONS].count_documents({}), 1)
        self.assertEqual(self.db[store.FINDINGS].count_documents({}), 1)

    def test_recommendation_without_endpoint_is_rejected(self):
        rec_id = 'rec-no-url'
        self.db['research_recommendations'].insert_one({
            '_id': rec_id, 'program_id': self.program_id,
            'title': 'Look into auth changes',
            'explanation': 'Authentication headers changed recently.',
            'evidence': [], 'status': 'OPEN',
        })
        with self.assertRaises(ValueError):
            integrations.import_research_recommendation(self.db, rec_id)

    def test_recommendation_import_extracts_first_url(self):
        rec_id = 'rec-with-url'
        self.db['research_recommendations'].insert_one({
            '_id': rec_id, 'program_id': self.program_id,
            'title': 'New API surface',
            'explanation': 'Documentation appeared at https://api.example.com/v2/openapi.json',
            'evidence': [], 'status': 'OPEN',
        })
        result = integrations.import_research_recommendation(self.db, rec_id)
        self.assertTrue(result['created'])
        finding = self.db[store.FINDINGS].find_one({'_id': result['finding_id']})
        self.assertEqual(finding['endpoint'], 'https://api.example.com/v2/openapi.json')
        self.assertEqual(finding['status'], 'NEW')
        observation = self.db[store.OBSERVATIONS].find_one(
            {'source_type': 'module6', 'source_id': rec_id})
        self.assertIsNotNone(observation)
        self.assertEqual(observation['source_collection'], 'research_recommendations')

        again = integrations.import_research_recommendation(self.db, rec_id)
        self.assertFalse(again['created'])

    def test_adapters_never_store_raw_source_documents(self):
        event_id = 'evt-evidence-secret'
        self.db['intelligence_events'].insert_one({
            '_id': event_id, 'program_id': self.program_id,
            'event_type': 'TECHNOLOGY_CHANGE',
            'evidence': {'detail': 'https://api.example.com/x', 'token': 'SECRET'},
            'occurred_at': utcnow(),
        })
        result = integrations.import_intelligence_event(self.db, event_id)
        finding = self.db[store.FINDINGS].find_one({'_id': result['finding_id']})
        self.assertNotIn('evidence', finding)
        self.assertNotIn('token', repr(finding))


class FindingsNotificationsTest(unittest.TestCase):
    def setUp(self):
        self.db = mongomock.MongoClient().watchtower

    def _finding(self):
        self.db[store.FINDINGS].insert_one({
            'program_id': '6850000000000000000000b1',
            'title': 'Open redirect in /go', 'endpoint': 'https://x.test/go',
            'status': 'NEW', 'severity': None, 'confidence': None,
            'category': 'CLIENT_SIDE_SECURITY', 'created_at': utcnow(),
        })
        return self.db[store.FINDINGS].find_one({})

    def test_queue_is_idempotent_per_event_and_finding(self):
        from core.findings import notifications
        finding = self._finding()
        self.assertTrue(notifications.queue_finding_event(self.db, 'finding_created', finding))
        self.assertTrue(notifications.queue_finding_event(self.db, 'finding_created', finding))
        self.assertEqual(
            self.db[notifications.FINDING_NOTIFICATIONS].count_documents({'event_type': 'finding_created'}), 1)

    def test_send_pending_marks_sent_and_skips_evidence(self):
        from core.findings import notifications
        finding = self._finding()
        notifications.queue_finding_event(self.db, 'finding_created', finding)

        sent = []
        with mock.patch.object(notifications.notifier, 'configured_channels', return_value=['telegram']):
            count = notifications.send_pending(
                self.db,
                send_fn=lambda channel, text: sent.append((channel, text)) or True,
            )
        self.assertEqual(count, 1)
        self.assertEqual(len(sent), 1)
        text = sent[0][1]
        self.assertIn('Open redirect in /go', text)
        self.assertNotIn('https://x.test', text)  # no endpoints/evidence in digests

        # Idempotent: the second flush finds nothing pending.
        with mock.patch.object(notifications.notifier, 'configured_channels', return_value=['telegram']):
            again = notifications.send_pending(self.db, send_fn=lambda c, t: True)
        self.assertEqual(again, 0)

    def test_no_configured_channels_leaves_queue_pending(self):
        from core.findings import notifications
        finding = self._finding()
        notifications.queue_finding_event(self.db, 'finding_created', finding)
        with mock.patch.object(notifications.notifier, 'configured_channels', return_value=[]):
            count = notifications.send_pending(self.db, send_fn=lambda c, t: True)
        self.assertEqual(count, 0)
        self.assertEqual(
            self.db[notifications.FINDING_NOTIFICATIONS].count_documents({'sent_at': None}), 1)

    def test_failed_delivery_keeps_items_pending(self):
        from core.findings import notifications
        finding = self._finding()
        notifications.queue_finding_event(self.db, 'finding_created', finding)
        with mock.patch.object(notifications.notifier, 'configured_channels', return_value=['telegram']):
            count = notifications.send_pending(self.db, send_fn=lambda c, t: False)
        self.assertEqual(count, 0)
        self.assertEqual(
            self.db[notifications.FINDING_NOTIFICATIONS].count_documents({'sent_at': None}), 1)

    def test_laravel_and_python_share_the_same_dedup_key(self):
        """The Laravel API writes the same outbox document shape."""
        from core.findings import notifications
        finding = self._finding()
        key = 'finding_created:' + str(finding['_id'])
        self.db[notifications.FINDING_NOTIFICATIONS].insert_one({
            'dedup_key': key, 'event_type': 'finding_created',
            'finding_id': str(finding['_id']),
            'program_id': str(finding['program_id']),
            'title': finding['title'], 'status': 'NEW',
            'severity': None, 'confidence': None,
            'queued_at': utcnow(), 'sent_at': None,
        })
        # Python's queue call must not duplicate the Laravel-written entry.
        notifications.queue_finding_event(self.db, 'finding_created', finding)
        self.assertEqual(
            self.db[notifications.FINDING_NOTIFICATIONS].count_documents({'event_type': 'finding_created'}), 1)


if __name__ == '__main__':
    unittest.main()
