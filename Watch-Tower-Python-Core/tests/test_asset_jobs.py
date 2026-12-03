"""Tests for discovery jobs, monitoring, providers and notifications."""

import unittest
from datetime import timedelta
from unittest.mock import patch

import mongomock

from core.asset_intelligence.engine import AssetIntelligenceEngine
from core.asset_intelligence.jobs.discovery_job import DiscoveryJobRunner
from core.asset_intelligence.jobs.monitoring_job import MonitoringRunner
from core.asset_intelligence.models import Observation
from core.asset_intelligence.notifications import build_asset_message, flush_notifications
from core.asset_intelligence.providers.base import DiscoveryProvider, ProviderError
from core.asset_intelligence.providers.certificates import certificate_identity
from core.asset_intelligence.providers.registry import ProviderRegistry
from core.diff import utcnow

PROGRAM = {"_id": "prog-1", "source": "hackerone", "slug": "example",
           "scopes": ["*.example.com"], "outScopes": []}


class FakeProvider(DiscoveryProvider):
    name = "fake"
    max_retries = 1
    rate_limit_per_minute = 0

    def __init__(self, results=None, fail_times=0, name="fake"):
        self.name = name
        self.results = results or []
        self.fail_times = fail_times
        self.calls = 0

    def discover(self, target, context):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ProviderError("temporary failure")
        return list(self.results)


def _registry(*providers):
    registry = ProviderRegistry()
    for provider in providers:
        registry.register(provider)
    return registry


def _observation(value="api.example.com"):
    return Observation(provider="fake", asset_type="SUBDOMAIN", value=value)


class DiscoveryJobTests(unittest.TestCase):
    def setUp(self):
        self.db = mongomock.MongoClient(tz_aware=True).test
        self.engine = AssetIntelligenceEngine(self.db)

    def test_job_creation_is_idempotent(self):
        runner = DiscoveryJobRunner(self.db, registry=_registry(), engine=self.engine)
        job1 = runner.create_job(PROGRAM, ["fake"], "example.com")
        job2 = runner.create_job(PROGRAM, ["fake"], "example.com")
        self.assertEqual(job1["_id"], job2["_id"])
        self.assertEqual(self.db.discovery_jobs.count_documents({}), 1)

    def test_job_runs_and_ingests(self):
        provider = FakeProvider([_observation()])
        runner = DiscoveryJobRunner(self.db, registry=_registry(provider), engine=self.engine)
        job = runner.create_job(PROGRAM, ["fake"], "example.com")
        job = runner.run_job(job["_id"], PROGRAM)
        self.assertEqual(job["status"], "COMPLETED")
        self.assertEqual(job["discovered_count"], 1)
        self.assertEqual(self.db.assets.count_documents({"asset_type": "SUBDOMAIN"}), 1)

    def test_rerun_completed_job_is_noop(self):
        provider = FakeProvider([_observation()])
        runner = DiscoveryJobRunner(self.db, registry=_registry(provider), engine=self.engine)
        job = runner.create_job(PROGRAM, ["fake"], "example.com")
        runner.run_job(job["_id"], PROGRAM)
        calls = provider.calls
        runner.run_job(job["_id"], PROGRAM)
        self.assertEqual(provider.calls, calls)  # no re-execution

    def test_retry_recovers_from_transient_failure(self):
        provider = FakeProvider([_observation()], fail_times=1)
        runner = DiscoveryJobRunner(self.db, registry=_registry(provider), engine=self.engine)
        job = runner.create_job(PROGRAM, ["fake"], "example.com")
        with patch("core.asset_intelligence.providers.base.time.sleep"):
            job = runner.run_job(job["_id"], PROGRAM)
        self.assertEqual(job["status"], "COMPLETED")
        self.assertEqual(provider.calls, 2)

    def test_provider_failure_marks_job_failed_and_tracks_health(self):
        provider = FakeProvider(fail_times=99)
        runner = DiscoveryJobRunner(self.db, registry=_registry(provider), engine=self.engine)
        job = runner.create_job(PROGRAM, ["fake"], "example.com")
        with patch("core.asset_intelligence.providers.base.time.sleep"):
            job = runner.run_job(job["_id"], PROGRAM)
        self.assertEqual(job["status"], "FAILED")
        self.assertTrue(job["errors"])
        health = self.db.discovery_sources.find_one({"provider": "fake"})
        self.assertEqual(health["failure_count"], 1)
        self.assertIsNotNone(health["last_error"])

    def test_partial_when_one_provider_fails(self):
        ok = FakeProvider([_observation()], name="ok")
        bad = FakeProvider(fail_times=99, name="bad")
        runner = DiscoveryJobRunner(self.db, registry=_registry(ok, bad), engine=self.engine)
        job = runner.create_job(PROGRAM, ["ok", "bad"], "example.com")
        with patch("core.asset_intelligence.providers.base.time.sleep"):
            job = runner.run_job(job["_id"], PROGRAM)
        self.assertEqual(job["status"], "PARTIAL")
        self.assertEqual(job["discovered_count"], 1)

    def test_cancellation(self):
        runner = DiscoveryJobRunner(self.db, registry=_registry(), engine=self.engine)
        job = runner.create_job(PROGRAM, ["fake"], "example.com")
        self.assertTrue(runner.cancel_job(job["_id"]))
        job = runner.run_job(job["_id"], PROGRAM)
        self.assertEqual(job["status"], "CANCELLED")
        self.assertFalse(runner.cancel_job(job["_id"]))  # already final


class MonitoringTests(unittest.TestCase):
    def setUp(self):
        self.db = mongomock.MongoClient(tz_aware=True).test
        self.engine = AssetIntelligenceEngine(self.db)
        self.runner = MonitoringRunner(self.db, engine=self.engine)

    def test_dns_snapshot_diff_generates_events(self):
        asset = self.engine.upsert_asset("SUBDOMAIN", "api.example.com")
        self.runner.store_dns_snapshot("api.example.com",
                                       [{"record_type": "A", "value": "192.0.2.1", "ttl": 300}],
                                       asset_id=asset["_id"])
        changes = self.runner.store_dns_snapshot("api.example.com",
                                                 [{"record_type": "A", "value": "192.0.2.2", "ttl": 300}],
                                                 asset_id=asset["_id"])
        kinds = {c["kind"] for c in changes}
        self.assertEqual(kinds, {"added", "removed"})
        events = {e["event_type"] for e in self.db.asset_events.find({"asset_id": asset["_id"]})}
        self.assertIn("DNS_RECORD_ADDED", events)
        self.assertIn("DNS_RECORD_REMOVED", events)
        # History retained: both snapshots stored.
        self.assertEqual(self.db.dns_records.count_documents({"hostname": "api.example.com"}), 2)

    def test_dns_a_record_creates_resolves_to_edge(self):
        asset = self.engine.upsert_asset("SUBDOMAIN", "api.example.com")
        self.runner.store_dns_snapshot("api.example.com",
                                       [{"record_type": "A", "value": "192.0.2.9", "ttl": 60}],
                                       asset_id=asset["_id"])
        ip = self.db.assets.find_one({"asset_type": "IP", "canonical_value": "192.0.2.9"})
        self.assertIsNotNone(ip)
        self.assertIsNotNone(self.db.asset_relationships.find_one(
            {"source_asset_id": asset["_id"], "target_asset_id": ip["_id"],
             "relationship_type": "RESOLVES_TO"}))

    def test_certificate_identity_dedup(self):
        a = certificate_identity("C=US, O=Let's Encrypt, CN=R11", "04aabb", "2026-01-01T00:00:00")
        b = certificate_identity("c=us, o=let's encrypt, cn=r11", "04AABB", "2026-01-01T00:00:00")
        c = certificate_identity("C=US, O=Other CA", "04aabb", "2026-01-01T00:00:00")
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertIsNone(certificate_identity(None, None, None))
        fingerprint = "ab" * 32
        self.assertEqual(certificate_identity(None, None, None, fingerprint=fingerprint), fingerprint)

    def test_certificate_ingest_is_deduplicated(self):
        host = self.engine.upsert_asset("SUBDOMAIN", "api.example.com")
        observation = Observation(provider="crtsh-certificates", asset_type="CERTIFICATE",
                                  value="ab" * 32, confidence=0.95,
                                  metadata={"common_name": "api.example.com", "sans": ["api.example.com"],
                                            "issuer": "CN=R11", "serial_number": "01",
                                            "valid_from": utcnow(), "valid_to": utcnow() + timedelta(days=60)})
        self.runner.ingest_certificate(observation, asset_id=host["_id"])
        self.runner.ingest_certificate(observation, asset_id=host["_id"])
        self.assertEqual(self.db.certificates.count_documents({}), 1)
        cert = self.db.certificates.find_one({})
        self.assertEqual(cert["asset_ids"], [host["_id"]])

    def test_certificate_expiry_scan(self):
        host = self.engine.upsert_asset("SUBDOMAIN", "api.example.com")
        now = utcnow()
        self.db.certificates.insert_one({"fingerprint": "cd" * 32, "valid_to": now + timedelta(days=10),
                                         "asset_ids": [host["_id"]]})
        self.db.certificates.insert_one({"fingerprint": "ef" * 32, "valid_to": now + timedelta(days=90),
                                         "asset_ids": [host["_id"]]})
        count = self.runner.scan_certificate_expiry(days=30, now=now)
        self.assertEqual(count, 1)
        self.assertEqual(self.db.asset_events.count_documents({"event_type": "CERTIFICATE_EXPIRING"}), 1)

    def test_technology_ingest(self):
        host = self.engine.upsert_asset("SUBDOMAIN", "api.example.com")
        observation = Observation(provider="technology", asset_type="TECHNOLOGY", value="nginx",
                                  confidence=0.8, metadata={"category": "Web Server", "version": "1.24",
                                                            "detection_method": "header", "evidence": "server: nginx/1.24"})
        self.runner.ingest_technology(observation, host["_id"])
        self.runner.ingest_technology(observation, host["_id"])
        self.assertEqual(self.db.technologies.count_documents({"asset_id": host["_id"]}), 1)


class NotificationTests(unittest.TestCase):
    def setUp(self):
        self.db = mongomock.MongoClient(tz_aware=True).test
        self.engine = AssetIntelligenceEngine(self.db)

    def _ingest(self, value="api.example.com"):
        return self.engine.ingest_observation(
            Observation(provider="crtsh", asset_type="SUBDOMAIN", value=value), PROGRAM)

    @patch("core.asset_intelligence.notifications.notifier.send", return_value=True)
    @patch("core.asset_intelligence.notifications.notifier.configured_channels", return_value=("telegram",))
    def test_digest_sent_and_marked(self, _channels, send):
        self._ingest()
        result = flush_notifications(self.db)
        self.assertGreater(result["events"], 0)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(self.db.asset_events.count_documents(
            {"notification_pending": True, "event_type": "ASSET_DISCOVERED"}), 0)
        # Second flush: nothing pending, no second send.
        result = flush_notifications(self.db, force=True)
        self.assertEqual(result["skipped"], "no pending events")
        self.assertEqual(send.call_count, 1)

    @patch("core.asset_intelligence.notifications.notifier.send", return_value=True)
    @patch("core.asset_intelligence.notifications.notifier.configured_channels", return_value=("telegram",))
    def test_cooldown_prevents_spam(self, _channels, send):
        self._ingest("a.example.com")
        flush_notifications(self.db)
        self._ingest("b.example.com")
        result = flush_notifications(self.db)
        self.assertEqual(result["skipped"], "cooldown active")
        self.assertEqual(send.call_count, 1)

    @patch("core.asset_intelligence.notifications.notifier.configured_channels", return_value=())
    def test_no_channels_configured(self, _channels):
        self._ingest()
        result = flush_notifications(self.db)
        self.assertEqual(result["skipped"], "no notification channels configured")
        # Events stay pending for a later flush.
        self.assertGreater(self.db.asset_events.count_documents({"notification_pending": True}), 0)

    @patch("core.asset_intelligence.notifications.notifier.send", return_value=False)
    @patch("core.asset_intelligence.notifications.notifier.configured_channels", return_value=("discord",))
    def test_failed_delivery_keeps_events_pending(self, _channels, _send):
        self._ingest()
        result = flush_notifications(self.db)
        self.assertEqual(result["skipped"], "delivery failed on all channels")
        self.assertGreater(self.db.asset_events.count_documents(
            {"notification_pending": True, "event_type": "ASSET_DISCOVERED"}), 0)

    def test_message_grouping_and_cap(self):
        events = [{"event_type": "ASSET_DISCOVERED", "asset_id": i, "new_value": {}} for i in range(40)]
        assets = {i: {"display_value": f"host{i}.example.com"} for i in range(40)}
        message = build_asset_message(events, assets, max_items=5)
        self.assertIn("WATCH TOWER — asset intelligence", message)
        self.assertIn("and 35 more", message)
        self.assertNotIn("host39.example.com\n  · host", message)  # capped


if __name__ == "__main__":
    unittest.main()
