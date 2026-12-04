"""Tests for the Asset Intelligence core: normalization, identity,
scope classification, engine ingestion, relationships and history."""

import unittest
from datetime import timedelta

import mongomock

from core.asset_intelligence import history, identity, normalizer, security
from core.asset_intelligence.engine import AssetIntelligenceEngine
from core.asset_intelligence.models import Observation
from core.asset_intelligence.scope_resolver import ScopeResolver
from core.diff import utcnow


class NormalizerTests(unittest.TestCase):
    def test_hostname_variants_collapse(self):
        for raw in ["API.EXAMPLE.COM.", "api.example.com", "https://api.example.com",
                    "api.example.com:443", " api.example.com \n"]:
            self.assertEqual(normalizer.normalize_hostname(raw), "api.example.com", raw)

    def test_hostname_rejects_invalid(self):
        for raw in ["", None, 42, "-bad.example.com", "foo", "exa mple.com",
                    "a" * 300 + ".com", "example..com"]:
            self.assertIsNone(normalizer.normalize_hostname(raw), raw)

    def test_idna_handling(self):
        self.assertEqual(normalizer.normalize_hostname("münchen.example.com"),
                         "xn--mnchen-3ya.example.com")
        self.assertEqual(normalizer.display_hostname("xn--mnchen-3ya.example.com"),
                         "münchen.example.com")

    def test_wildcard_hostnames(self):
        self.assertEqual(normalizer.normalize_hostname("*.Example.COM", allow_wildcard=True),
                         "*.example.com")
        self.assertIsNone(normalizer.normalize_hostname("*.example.com"))

    def test_ipv4_normalization(self):
        self.assertEqual(normalizer.normalize_ip("192.0.2.1"), "192.0.2.1")
        self.assertIsNone(normalizer.normalize_ip("999.0.0.1"))
        self.assertIsNone(normalizer.normalize_ip("example.com"))

    def test_ipv6_normalization_compresses(self):
        self.assertEqual(normalizer.normalize_ip("2001:0db8:0000:0000:0000:0000:0000:0001"),
                         "2001:db8::1")
        self.assertEqual(normalizer.normalize_ip("2001:DB8::1"), "2001:db8::1")

    def test_private_and_reserved_detection(self):
        for ip in ["10.0.0.1", "127.0.0.1", "169.254.1.1", "::1", "fe80::1", "192.168.1.1"]:
            self.assertTrue(normalizer.is_private_or_reserved(ip), ip)
        self.assertFalse(normalizer.is_private_or_reserved("93.184.216.34"))

    def test_url_normalization(self):
        parsed = normalizer.normalize_url("HTTPS://API.Example.com:443/Path/?q=1")
        self.assertEqual(parsed["host"], "api.example.com")
        self.assertEqual(parsed["port"], 443)
        self.assertIsNone(normalizer.normalize_url("ftp://example.com/"))

    def test_port_and_service(self):
        self.assertEqual(normalizer.normalize_port("443"), 443)
        self.assertIsNone(normalizer.normalize_port(70000))
        self.assertEqual(normalizer.normalize_service("api.example.com", 443), "api.example.com:443/tcp")

    def test_asn_normalization(self):
        self.assertEqual(normalizer.normalize_asn("AS13335"), "AS13335")
        self.assertEqual(normalizer.normalize_asn("13335"), "AS13335")
        self.assertIsNone(normalizer.normalize_asn("ASabc"))

    def test_registrable_domain_uses_psl(self):
        self.assertEqual(normalizer.registrable_domain("a.b.example.co.uk"), "example.co.uk")
        self.assertEqual(normalizer.registrable_domain("api.example.com"), "example.com")


class IdentityTests(unittest.TestCase):
    def test_canonical_identity_is_type_scoped(self):
        self.assertEqual(identity.canonical_identity("SUBDOMAIN", "API.example.COM."),
                         "SUBDOMAIN:api.example.com")
        self.assertEqual(identity.canonical_identity("IP", "2001:DB8::1"), "IP:2001:db8::1")
        self.assertIsNone(identity.canonical_identity("IP", "not-an-ip"))

    def test_classify_asset_type(self):
        self.assertEqual(identity.classify_asset_type("AS13335"), "ASN")
        self.assertEqual(identity.classify_asset_type("192.0.2.7"), "IP")
        self.assertEqual(identity.classify_asset_type("example.com"), "DOMAIN")
        self.assertEqual(identity.classify_asset_type("api.example.com"), "SUBDOMAIN")
        self.assertEqual(identity.classify_asset_type("https://example.com/x"), "URL")
        self.assertIsNone(identity.classify_asset_type("###"))


class ScopeResolverTests(unittest.TestCase):
    def setUp(self):
        self.program = {
            "scopes": ["*.example.com", "exact.example.org", "203.0.113.0/24", "https://app.example.net/api"],
            "outScopes": ["*.internal.example.com", "blocked.example.com"],
        }
        self.resolver = ScopeResolver(self.program)

    def test_wildcard_match_is_in_scope(self):
        status, evidence = self.resolver.classify("SUBDOMAIN", "api.example.com")
        self.assertEqual(status, "IN_SCOPE")
        self.assertEqual(evidence["in_rule"], "*.example.com")

    def test_wildcard_does_not_match_apex(self):
        status, _ = self.resolver.classify("DOMAIN", "example.com")
        self.assertEqual(status, "UNKNOWN")

    def test_out_of_scope(self):
        # Exact exclusion overrides the broad wildcard grant.
        status, _ = self.resolver.classify("SUBDOMAIN", "blocked.example.com")
        self.assertEqual(status, "OUT_OF_SCOPE")

    def test_deeper_wildcard_exclusion_wins(self):
        status, _ = self.resolver.classify("SUBDOMAIN", "x.internal.example.com")
        self.assertEqual(status, "OUT_OF_SCOPE")

    def test_conflict_on_equal_specificity(self):
        resolver = ScopeResolver({"scopes": ["*.example.com"], "outScopes": ["*.example.com"]})
        status, evidence = resolver.classify("SUBDOMAIN", "api.example.com")
        self.assertEqual(status, "CONFLICT")
        self.assertIsNotNone(evidence["in_rule"])
        self.assertIsNotNone(evidence["out_rule"])
        self.assertFalse(resolver.is_authorized_for_active("SUBDOMAIN", "api.example.com"))

    def test_cidr_only_authorizes_listed_ranges(self):
        self.assertEqual(self.resolver.classify("IP", "203.0.113.55")[0], "IN_SCOPE")
        self.assertEqual(self.resolver.classify("IP", "198.51.100.1")[0], "UNKNOWN")

    def test_related_assets_stay_unknown(self):
        # An ASN or shared IP never matches hostname rules.
        self.assertEqual(self.resolver.classify("ASN", "AS13335")[0], "UNKNOWN")

    def test_only_in_scope_is_authorized_for_active(self):
        self.assertTrue(self.resolver.is_authorized_for_active("SUBDOMAIN", "api.example.com"))
        self.assertFalse(self.resolver.is_authorized_for_active("SUBDOMAIN", "x.internal.example.com"))
        self.assertFalse(self.resolver.is_authorized_for_active("SUBDOMAIN", "blocked.example.com"))
        self.assertFalse(self.resolver.is_authorized_for_active("ASN", "AS13335"))


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.db = mongomock.MongoClient(tz_aware=True).test
        self.engine = AssetIntelligenceEngine(self.db)
        self.program = {"_id": "prog-1", "source": "hackerone", "slug": "example",
                        "scopes": ["*.example.com"], "outScopes": ["*.internal.example.com"]}

    def _observe(self, value, provider="crtsh", asset_type="SUBDOMAIN"):
        return Observation(provider=provider, asset_type=asset_type, value=value)

    def test_deduplication_across_providers(self):
        self.engine.ingest_observation(self._observe("API.EXAMPLE.COM.", "crtsh"), self.program)
        self.engine.ingest_observation(self._observe("api.example.com", "subfinder"), self.program)
        docs = list(self.db.assets.find({"asset_type": "SUBDOMAIN"}))
        self.assertEqual(len(docs), 1)
        self.assertEqual(sorted(docs[0]["providers"]), ["crtsh", "subfinder"])

    def test_first_seen_preserved_last_seen_advances(self):
        t0 = utcnow()
        t1 = t0 + timedelta(seconds=90)
        a1 = self.engine.ingest_observation(self._observe("api.example.com"), self.program, now=t0)
        a2 = self.engine.ingest_observation(self._observe("api.example.com"), self.program, now=t1)
        self.assertEqual(a1["_id"], a2["_id"])
        # mongomock truncates datetimes to milliseconds; compare with tolerance.
        self.assertLess(abs((a2["first_seen"] - t0).total_seconds()), 0.01)
        self.assertLess(abs((a2["last_seen"] - t1).total_seconds()), 0.01)
        self.assertGreater(a2["last_seen"], a2["first_seen"])

    def test_same_value_different_type_is_different_asset(self):
        self.engine.upsert_asset("TECHNOLOGY", "nginx")
        self.engine.upsert_asset("DISCOVERY_SOURCE", "nginx")
        self.assertEqual(self.db.assets.count_documents({"canonical_value": "nginx"}), 2)

    def test_unnormalizable_observation_rejected(self):
        self.assertIsNone(self.engine.ingest_observation(self._observe("-bad-.example..com"), self.program))
        self.assertEqual(self.db.assets.count_documents({"asset_type": "SUBDOMAIN"}), 0)

    def test_scope_classification_and_events(self):
        asset = self.engine.ingest_observation(self._observe("api.example.com"), self.program)
        stored = self.db.assets.find_one({"_id": asset["_id"]})
        self.assertEqual(stored["scope_status"], "IN_SCOPE")
        events = {e["event_type"] for e in self.db.asset_events.find({"asset_id": asset["_id"]})}
        self.assertIn("ASSET_DISCOVERED", events)
        self.assertIn("SCOPE_CLASSIFICATION_CHANGED", events)

    def test_discovered_assets_without_rule_stay_unknown(self):
        asset = self.engine.ingest_observation(self._observe("api.other-company.com"), self.program)
        self.assertEqual(self.db.assets.find_one({"_id": asset["_id"]})["scope_status"], "UNKNOWN")

    def test_conflicting_rules_mark_conflict(self):
        program = {"_id": "prog-c", "source": "bugcrowd", "slug": "conflicted",
                   "scopes": ["*.example.com"], "outScopes": ["*.example.com"]}
        asset = self.engine.ingest_observation(self._observe("x.example.com"), program)
        self.assertEqual(self.db.assets.find_one({"_id": asset["_id"]})["scope_status"], "CONFLICT")

    def test_specific_exclusion_is_out_of_scope(self):
        asset = self.engine.ingest_observation(self._observe("x.internal.example.com"), self.program)
        self.assertEqual(self.db.assets.find_one({"_id": asset["_id"]})["scope_status"], "OUT_OF_SCOPE")

    def test_program_association_recorded(self):
        asset = self.engine.ingest_observation(self._observe("api.example.com"), self.program)
        link = self.db.asset_programs.find_one({"asset_id": asset["_id"], "program_id": "prog-1"})
        self.assertIsNotNone(link)
        self.assertEqual(link["scope_status"], "IN_SCOPE")
        # Idempotent: re-ingest does not duplicate.
        self.engine.ingest_observation(self._observe("api.example.com"), self.program)
        self.assertEqual(self.db.asset_programs.count_documents({"asset_id": asset["_id"]}), 1)

    def test_subdomain_relationship_created(self):
        asset = self.engine.ingest_observation(self._observe("api.example.com"), self.program)
        parent = self.db.assets.find_one({"asset_type": "DOMAIN", "canonical_value": "example.com"})
        self.assertIsNotNone(parent)
        edge = self.db.asset_relationships.find_one({
            "source_asset_id": parent["_id"], "target_asset_id": asset["_id"],
            "relationship_type": "HAS_SUBDOMAIN"})
        self.assertIsNotNone(edge)

    def test_relationships_not_duplicated(self):
        a = self.engine.upsert_asset("SUBDOMAIN", "api.example.com")
        b = self.engine.upsert_asset("IP", "192.0.2.1")
        self.engine.upsert_relationship(a["_id"], b["_id"], "RESOLVES_TO", evidence="x")
        self.engine.upsert_relationship(a["_id"], b["_id"], "RESOLVES_TO", evidence="y")
        self.assertEqual(self.db.asset_relationships.count_documents(
            {"source_asset_id": a["_id"], "target_asset_id": b["_id"], "relationship_type": "RESOLVES_TO"}), 1)

    def test_self_relationship_refused(self):
        a = self.engine.upsert_asset("SUBDOMAIN", "api.example.com")
        self.engine.upsert_relationship(a["_id"], a["_id"], "RESOLVES_TO")
        self.assertEqual(self.db.asset_relationships.count_documents(
            {"relationship_type": "RESOLVES_TO"}), 0)

    def test_observations_are_append_only(self):
        self.engine.ingest_observation(self._observe("api.example.com", "crtsh"), self.program)
        self.engine.ingest_observation(self._observe("api.example.com", "subfinder"), self.program)
        asset = self.db.assets.find_one({"asset_type": "SUBDOMAIN"})
        self.assertEqual(self.db.asset_observations.count_documents({"asset_id": asset["_id"]}), 2)

    def test_ingest_program_scopes(self):
        counts = self.engine.ingest_program_scopes({
            "_id": "prog-2", "source": "bugcrowd", "slug": "demo",
            "scopes": ["*.demo.example", "203.0.113.9", "https://app.demo.example/"],
            "outScopes": ["*.corp.demo.example"],
        })
        self.assertGreaterEqual(counts["assets"], 3)
        self.assertEqual(self.db.assets.count_documents({"asset_type": "IP"}), 1)

    def test_traverse_limits_and_returns_nodes(self):
        a = self.engine.upsert_asset("SUBDOMAIN", "api.example.com")
        b = self.engine.upsert_asset("IP", "192.0.2.1")
        c = self.engine.upsert_asset("ASN", "AS64500")
        self.engine.upsert_relationship(a["_id"], b["_id"], "RESOLVES_TO")
        self.engine.upsert_relationship(b["_id"], c["_id"], "ANNOUNCED_BY_ASN")
        graph = self.engine.traverse(a["_id"], depth=2)
        ids = {n["_id"] for n in graph["nodes"]}
        self.assertEqual(ids, {a["_id"], b["_id"], c["_id"]})
        shallow = self.engine.traverse(a["_id"], depth=1)
        self.assertNotIn(c["_id"], {n["_id"] for n in shallow["nodes"]})

    def test_mark_stale_assets_soft_transition(self):
        asset = self.engine.upsert_asset("SUBDOMAIN", "old.example.com")
        self.db.assets.update_one({"_id": asset["_id"]}, {"$set": {"miss_count": 5}})
        changed = self.engine.mark_stale_assets()
        self.assertEqual(changed, 1)
        doc = self.db.assets.find_one({"_id": asset["_id"]})
        self.assertEqual(doc["status"], "INACTIVE")  # never deleted

    def test_statistics_reflect_real_data(self):
        self.engine.ingest_observation(self._observe("api.example.com"), self.program)
        stats = self.engine.statistics()
        self.assertGreaterEqual(stats["total_assets"], 1)
        self.assertIn("SUBDOMAIN", stats["by_type"])
        self.assertIn("IN_SCOPE", stats["by_scope"])


class HistoryTests(unittest.TestCase):
    def test_dns_diff_added_removed_changed(self):
        old = [{"record_type": "A", "value": "192.0.2.1", "ttl": 300},
               {"record_type": "MX", "value": "mail.example.com", "ttl": 300}]
        new = [{"record_type": "A", "value": "192.0.2.1", "ttl": 600},
               {"record_type": "A", "value": "192.0.2.2", "ttl": 300}]
        changes = history.diff_dns_snapshots(old, new)
        kinds = {(c["kind"], c["record_type"], c["value"]) for c in changes}
        self.assertIn(("added", "A", "192.0.2.2"), kinds)
        self.assertIn(("removed", "MX", "mail.example.com"), kinds)
        self.assertIn(("changed", "A", "192.0.2.1"), kinds)

    def test_dns_diff_empty_when_equal(self):
        snapshot = [{"record_type": "A", "value": "192.0.2.1", "ttl": 300}]
        self.assertEqual(history.diff_dns_snapshots(snapshot, snapshot), [])

    def test_ip_change_event(self):
        self.assertIsNone(history.ip_change_event("a", ["192.0.2.1"], ["192.0.2.1"]))
        event = history.ip_change_event("a", ["192.0.2.1"], ["192.0.2.2"])
        self.assertEqual(event["event_type"], "IP_CHANGED")

    def test_events_carry_required_fields(self):
        event = history.make_event("ASSET_DISCOVERED", "a", source="crtsh")
        for field in ("event_type", "asset_id", "previous_value", "new_value",
                      "source", "timestamp", "confidence", "metadata"):
            self.assertIn(field, event)


class SecurityTests(unittest.TestCase):
    def test_active_requires_in_scope(self):
        security.require_active_authorization("IN_SCOPE")
        for status in ("OUT_OF_SCOPE", "UNKNOWN", "PENDING_REVIEW", "CONFLICT"):
            with self.assertRaises(security.AuthorizationError):
                security.require_active_authorization(status, asset="api.example.com")

    def test_provider_url_allowlist(self):
        self.assertEqual(security.validate_provider_url("https://crt.sh/?q=x"), "https://crt.sh/?q=x")
        for url in ("https://evil.example.com/", "http://crt.sh/", "https://127.0.0.1/",
                    "https://user:pass@crt.sh/"):
            with self.assertRaises(ValueError):
                security.validate_provider_url(url)

    def test_sanitize_text(self):
        self.assertEqual(security.sanitize_text("ok\x00\x07 value"), "ok value")
        self.assertEqual(len(security.sanitize_text("x" * 5000)), 2000)


if __name__ == "__main__":
    unittest.main()
