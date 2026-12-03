"""Tests for the Technology Intelligence & Fingerprinting Engine (Module 03)."""

import unittest
from datetime import timedelta
from unittest import mock

import mongomock

from core.fingerprinting import html as html_mod
from core.fingerprinting import security as fsec
from core.fingerprinting.http_client import BoundedHttpClient, FetchError, FetchResult
from core.fingerprinting.providers.base import FingerprintProvider, FingerprintProviderError
from core.fingerprinting.providers.dns_infrastructure import DnsInfrastructureProvider
from core.fingerprinting.providers.tls_metadata import TlsMetadataProvider
from core.technology_intelligence import advisories as adv_mod
from core.technology_intelligence import confidence as conf_mod
from core.technology_intelligence import history as hist_mod
from core.technology_intelligence import notifications as notif_mod
from core.technology_intelligence import taxonomy
from core.technology_intelligence import versions as ver_mod
from core.technology_intelligence.engine import (
    AuthorizationDenied, TechnologyIntelligenceEngine,
)
from core.technology_intelligence.jobs import FingerprintJobQueue
from core.technology_intelligence.models import (
    Detection, EVENT_CATEGORY_CHANGED, EVENT_CONFIDENCE_CHANGED,
    EVENT_CONFLICT_DETECTED, EVENT_FIRST_SEEN, EVENT_PROVIDER_FAILED,
    EVENT_REDISCOVERED, EVENT_REMOVED, EVENT_VERSION_CHANGED, LABEL_ADVISORY_MATCH,
    LABEL_END_OF_LIFE, LABEL_NEEDS_REVIEW, LABEL_OUTDATED, LABEL_POSSIBLE_EXPOSURE,
    MATCH_TYPES, OBS_ACTIVE, OBS_REMOVED, OBS_STALE, VERSION_EXACT, VERSION_FAMILY,
    VERSION_RANGE, VERSION_UNKNOWN, utcnow,
)
from core.technology_intelligence.signatures import (
    SignatureEngine, SignatureError, load_signatures, validate_signature,
)
from core.technology_intelligence.store import (
    FINGERPRINT_JOBS, TECHNOLOGY_ADVISORIES, TECHNOLOGY_CATALOG,
    TECHNOLOGY_EVENTS, TECHNOLOGY_OBSERVATIONS, TECHNOLOGY_PROVIDER_STATUS,
    TECHNOLOGY_VERSIONS,
)


def make_db():
    return mongomock.MongoClient().db


def seed_program(db, *, scopes=None, out=None):
    """Create a program plus a Module 02 scope snapshot."""
    from core.scope_intelligence.snapshots import SnapshotManager
    program = {
        "source": "hackerone", "slug": "example", "program_name": "Example",
        "scopes": scopes if scopes is not None else ["*.example.com"],
        "outScopes": out if out is not None else ["private.example.com"],
        "scope_details": {"in": [], "out": []},
    }
    program["_id"] = db["programs"].insert_one(program).inserted_id
    SnapshotManager(db).record(program)
    return program


def seed_asset(db, hostname, program_id=None):
    doc = {"asset_type": "SUBDOMAIN", "canonical_value": hostname,
           "display_value": hostname, "status": "ACTIVE",
           "program_ids": [program_id] if program_id else []}
    doc["_id"] = db["assets"].insert_one(doc).inserted_id
    return doc


BASE_SIGNALS = {
    "url": "https://shop.example.com/",
    "status": 200,
    "headers": {"server": "nginx/1.24.0", "cf-ray": "abc123",
                "x-powered-by": "PHP/8.1.2"},
    "html": ('<html><head><meta name="generator" content="WordPress 6.4">'
             '<script src="/js/jquery-3.6.0.min.js"></script>'
             '<link rel="stylesheet" href="/css/bootstrap-4.6.2.min.css"></head>'
             '<body>wp-content/themes/x</body></html>'),
    "cookies": ["phpsessid"],
}


def make_engine(db, **kwargs):
    return TechnologyIntelligenceEngine(db, **kwargs)


class FakeHttpClient:
    """Deterministic stand-in for BoundedHttpClient."""

    def __init__(self, result=None, hops=None, error=None):
        self.result = result
        self.hops = hops or []
        self.error = error
        self.authorized_hosts = []

    def fetch(self, url, *, authorize=None):
        if authorize:
            from urllib.parse import urlsplit
            authorize(urlsplit(url).hostname)
            for hop in self.hops:
                authorize(hop)
                self.authorized_hosts.append(hop)
        if self.error:
            raise self.error
        return self.result or FetchResult(
            url=url, final_url=url, status=200,
            headers=dict(BASE_SIGNALS["headers"]), body=BASE_SIGNALS["html"],
            cookies=list(BASE_SIGNALS["cookies"]), redirect_chain=[], truncated=False)


class TaxonomyTests(unittest.TestCase):
    def test_exactly_twelve_categories(self):
        self.assertEqual(len(taxonomy.CATEGORIES), 12)

    def test_evidence_only_categories(self):
        self.assertTrue(taxonomy.is_evidence_only(taxonomy.CATEGORY_DATABASE))
        self.assertTrue(taxonomy.is_evidence_only(taxonomy.CATEGORY_LANGUAGE_RUNTIME))
        self.assertFalse(taxonomy.is_evidence_only(taxonomy.CATEGORY_WEB_SERVER))

    def test_legacy_alias_normalization(self):
        self.assertEqual(taxonomy.normalize_category("Web Server"), "WEB_SERVER")
        self.assertEqual(taxonomy.normalize_category("CDN"), "CDN_EDGE")
        self.assertIsNone(taxonomy.normalize_category("Quantum Nonsense"))

    def test_auth_kinds_distinguish_protocol_and_provider(self):
        self.assertNotEqual(taxonomy.AUTH_KIND_PROTOCOL, taxonomy.AUTH_KIND_IDENTITY_PROVIDER)


class SignatureTests(unittest.TestCase):
    def test_builtin_signatures_load_cleanly(self):
        signatures, problems = load_signatures()
        self.assertEqual(problems, [])
        self.assertGreaterEqual(len(signatures), 40)
        used_types = {s["match_type"] for s in signatures}
        self.assertEqual(used_types, set(MATCH_TYPES), "all ten match types exercised")

    def test_validation_rejects_missing_field(self):
        with self.assertRaises(SignatureError):
            validate_signature({"id": "x-y-z", "technology": "X"})

    def test_validation_rejects_unknown_category_and_match_type(self):
        base = {"id": "test-sig-1", "technology": "X", "category": "WEB_SERVER",
                "match_type": "HEADER", "pattern": "x", "confidence_weight": 0.5,
                "evidence_description": "", "enabled": True, "version": 1}
        with self.assertRaises(SignatureError):
            validate_signature({**base, "category": "NOPE"})
        with self.assertRaises(SignatureError):
            validate_signature({**base, "match_type": "NOPE"})

    def test_validation_rejects_unsafe_regex(self):
        base = {"id": "test-sig-2", "technology": "X", "category": "WEB_SERVER",
                "match_type": "HEADER", "pattern": "(a+)+b", "confidence_weight": 0.5,
                "evidence_description": "", "enabled": True, "version": 1}
        with self.assertRaises(SignatureError):
            validate_signature(base)
        # bounded repetition stays allowed
        ok = validate_signature({**base, "pattern": r"nginx/(\d+(?:\.\d+){1,3})"})
        self.assertEqual(ok["id"], "test-sig-2")

    def test_validation_rejects_version_rule_without_group(self):
        base = {"id": "test-sig-3", "technology": "X", "category": "WEB_SERVER",
                "match_type": "HEADER_VALUE", "header": "server", "pattern": "x",
                "confidence_weight": 0.5, "version_extraction": "nginx",
                "evidence_description": "", "enabled": True, "version": 1}
        with self.assertRaises(SignatureError):
            validate_signature(base)

    def test_duplicate_detection(self):
        raw = {"id": "dup-sig", "technology": "X", "category": "WEB_SERVER",
               "match_type": "HEADER", "pattern": "^x-test$", "confidence_weight": 0.5,
               "evidence_description": "", "enabled": True, "version": 1}
        with mock.patch("core.technology_intelligence.signatures.load_signatures") as _:
            pass  # not needed; test validate-level duplicates via engine path
        from core.technology_intelligence import signatures as sig_mod
        import json, tempfile, os
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump([raw, dict(raw)], handle)
            path = handle.name
        try:
            sigs, problems = sig_mod.load_signatures(path)
            self.assertTrue(any("duplicate signature id" in p for p in problems))
        finally:
            os.unlink(path)

    def test_disabled_signature_not_matched(self):
        raw = validate_signature({
            "id": "disabled-sig", "technology": "X", "category": "WEB_SERVER",
            "match_type": "HEADER", "pattern": "^x-test$", "confidence_weight": 0.9,
            "evidence_description": "", "enabled": False, "version": 1})
        engine = SignatureEngine([raw])
        self.assertEqual(engine.match({"headers": {"x-test": "1"}}), [])
        self.assertEqual(len(engine.disabled), 1)

    def test_all_match_types_fire_on_fixture(self):
        engine = SignatureEngine()
        signals = dict(BASE_SIGNALS)
        signals.update(html_mod.parse_signals(signals["html"]))
        signals["tls"] = {"issuer": "Cloudflare, Inc.", "subject": "example.com", "sans": []}
        signals["dns"] = {"cname": ["d111.cloudfront.net."], "ns": [], "txt": []}
        signals["url"] = "https://shop.example.com/oauth2/authorize"
        matched_types = {m["match_type"] for m in engine.match(signals)}
        for match_type in ("HEADER", "HEADER_VALUE", "HTML_META", "HTML_CONTENT",
                           "SCRIPT_PATH", "CSS_PATH", "URL_PATTERN", "TLS_ATTRIBUTE",
                           "DNS_PATTERN", "RESPONSE_METADATA"):
            self.assertIn(match_type, matched_types)

    def test_version_only_with_explicit_rule(self):
        engine = SignatureEngine()
        matches = engine.match({"headers": {"server": "litespeed"}})
        litespeed = [m for m in matches if m["technology"] == "LiteSpeed"]
        self.assertTrue(litespeed)
        self.assertIsNone(litespeed[0]["version"])
        self.assertEqual(litespeed[0]["version_precision"], VERSION_UNKNOWN)

    def test_evidence_preserved(self):
        engine = SignatureEngine()
        matches = engine.match({"headers": {"server": "nginx/1.24.0"}})
        nginx = [m for m in matches if m["technology"] == "nginx"][0]
        self.assertIn("nginx", nginx["evidence"]["value"])
        self.assertIn("header server", nginx["evidence"]["source"])


class VersionTests(unittest.TestCase):
    def test_precisions(self):
        self.assertEqual(ver_mod.normalize_version("1.24.0"), ("1.24.0", VERSION_EXACT))
        self.assertEqual(ver_mod.normalize_version("v2.1"), ("2.1", VERSION_FAMILY))
        self.assertEqual(ver_mod.normalize_version("7"), ("7", VERSION_FAMILY))
        self.assertEqual(ver_mod.normalize_version(">=5.0")[1], VERSION_RANGE)
        self.assertEqual(ver_mod.normalize_version("latest"), (None, VERSION_UNKNOWN))
        self.assertEqual(ver_mod.normalize_version(None), (None, VERSION_UNKNOWN))

    def test_never_fabricates(self):
        self.assertEqual(ver_mod.normalize_version("banana-9000x"), (None, VERSION_UNKNOWN))

    def test_compare_and_family(self):
        self.assertEqual(ver_mod.compare("1.2.3", "1.2.10"), -1)
        self.assertEqual(ver_mod.compare("2.0", "2.0.0"), 0)
        self.assertIsNone(ver_mod.compare("abc", "1.0"))
        self.assertTrue(ver_mod.same_family("1.24.0", "1.24.9"))
        self.assertFalse(ver_mod.same_family("1.24.0", "1.25.0"))

    def test_in_range_conservative(self):
        self.assertTrue(ver_mod.in_range("1.5", "1.0", "2.0"))
        self.assertFalse(ver_mod.in_range("2.0", "1.0", "2.0"))
        self.assertFalse(ver_mod.in_range("0.9", "1.0", None))
        self.assertIsNone(ver_mod.in_range(None, "1.0", "2.0"))
        self.assertIsNone(ver_mod.in_range("weird", "1.0", "2.0"))

    def test_pick_best_prefers_precision(self):
        exact = {"version": "1.2.3", "precision": VERSION_EXACT, "confidence": 0.5}
        family = {"version": "1.2", "precision": VERSION_FAMILY, "confidence": 0.9}
        self.assertEqual(ver_mod.pick_best(family, exact), exact)
        self.assertEqual(ver_mod.pick_best(exact, family), exact)


class ConfidenceTests(unittest.TestCase):
    def _match(self, sig_id, weight=0.8, match_type="HEADER", category="WEB_SERVER",
               provider="p1"):
        return {"signature_id": sig_id, "match_type": match_type, "category": category,
                "confidence_weight": weight, "provider": provider, "technology": "x"}

    def test_independent_signals_raise_confidence(self):
        one = conf_mod.score([self._match("a")])
        two = conf_mod.score([self._match("a"), self._match("b", match_type="HTML_META")])
        self.assertGreater(two["confidence"], one["confidence"])
        self.assertLess(two["confidence"], 1.0)

    def test_cap_below_one(self):
        many = [self._match(f"s{i}", weight=0.99) for i in range(10)]
        self.assertLessEqual(conf_mod.score(many)["confidence"], 0.99)

    def test_duplicate_signal_not_double_counted(self):
        once = conf_mod.score([self._match("a")])
        twice = conf_mod.score([self._match("a"), self._match("a")])
        self.assertEqual(once["confidence"], twice["confidence"])
        self.assertEqual(len(twice["breakdown"]), 2)
        self.assertFalse(twice["breakdown"][1]["counted"])

    def test_conflict_marked_and_penalized_not_resolved(self):
        matches = [self._match("a", category="CMS"),
                   self._match("b", category="BACKEND_FRAMEWORK")]
        scored = conf_mod.score(matches)
        self.assertIsNotNone(scored["conflict"])
        self.assertEqual(sorted(scored["conflict"]["categories"]),
                         ["BACKEND_FRAMEWORK", "CMS"])
        clean = conf_mod.score([self._match("a", category="CMS"),
                                self._match("b", category="CMS")])
        self.assertGreater(clean["confidence"], scored["confidence"])

    def test_breakdown_is_explainable(self):
        scored = conf_mod.score([self._match("a")])
        entry = scored["breakdown"][0]
        for key in ("signature_id", "match_type", "signature_weight", "strength"):
            self.assertIn(key, entry)

    def test_configurable_weights(self):
        low_reliability = conf_mod.score(
            [self._match("a")],
            weights={"provider_reliability": {"p1": 0.1}})
        self.assertLess(low_reliability["confidence"],
                        conf_mod.score([self._match("a")])["confidence"])


class FingerprintSecurityTests(unittest.TestCase):
    def test_scheme_credentials_port(self):
        with self.assertRaises(fsec.TargetValidationError):
            fsec.validate_fingerprint_target("ftp://example.com/", resolve=False)
        with self.assertRaises(fsec.TargetValidationError):
            fsec.validate_fingerprint_target("https://user:pw@example.com/", resolve=False)
        with self.assertRaises(fsec.TargetValidationError):
            fsec.validate_fingerprint_target("https://example.com:6379/", resolve=False)

    def test_literal_private_ip_rejected(self):
        for bad in ("http://127.0.0.1/", "http://10.0.0.5/", "http://169.254.169.254/",
                    "http://[::1]/"):
            with self.assertRaises(fsec.TargetValidationError, msg=bad):
                fsec.validate_fingerprint_target(bad)

    def test_hostname_resolving_to_private_rejected(self):
        with self.assertRaises(fsec.TargetValidationError):
            fsec.validate_fingerprint_target(
                "https://rebind.example.com/", resolver=lambda h: ["192.168.1.1"])
        result = fsec.validate_fingerprint_target(
            "https://ok.example.com/", resolver=lambda h: ["93.184.216.10"])
        self.assertEqual(result["addresses"], ["93.184.216.10"])

    def test_redirect_destination_revalidated_and_authorized(self):
        with self.assertRaises(fsec.TargetValidationError):
            fsec.validate_redirect("https://a.example.com/", "http://127.0.0.1/admin")
        denied = []
        def authorize(host):
            denied.append(host)
            raise PermissionError("out of scope")
        with self.assertRaises(PermissionError):
            fsec.validate_redirect("https://a.example.com/", "https://evil.example.org/",
                                   resolver=lambda h: ["93.184.216.9"], authorize=authorize)
        self.assertEqual(denied, ["evil.example.org"])

    def test_verify_peer_detects_rebinding(self):
        with self.assertRaises(fsec.TargetValidationError):
            fsec.verify_peer(lambda: ("10.0.0.8", 443), ["93.184.216.10"])
        fsec.verify_peer(lambda: ("93.184.216.10", 443), ["93.184.216.10"])


class FakeResponse:
    def __init__(self, status=200, headers=None, body=b"", is_redirect=False):
        self.status_code = status
        self.headers = headers or {}
        self._body = body
        self.is_redirect = is_redirect
        self.cookies = []
        self.encoding = "utf-8"
        self.raw = type("Raw", (), {"_connection": None})()

    def iter_content(self, chunk_size=16384):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i:i + chunk_size]

    def close(self):
        pass


class HttpClientTests(unittest.TestCase):
    def _client(self, responses, **kwargs):
        session = mock.Mock()
        session.get = mock.Mock(side_effect=responses)
        return BoundedHttpClient(session=session,
                                 resolver=lambda h: ["93.184.216.10"], **kwargs), session

    def test_body_size_cap(self):
        client, _ = self._client([FakeResponse(body=b"A" * 100_000)], max_bytes=1000)
        result = client.fetch("https://big.example.com/")
        self.assertTrue(result.truncated)
        self.assertEqual(len(result.body), 1000)

    def test_redirects_validated_per_hop(self):
        responses = [
            FakeResponse(status=301, headers={"Location": "https://next.example.com/"},
                         is_redirect=True),
            FakeResponse(body=b"<html>ok</html>"),
        ]
        client, session = self._client(responses)
        seen = []
        result = client.fetch("https://start.example.com/", authorize=seen.append)
        self.assertEqual(result.status, 200)
        # the redirect destination is authorized twice: once when the
        # Location header is validated, once before its own request
        self.assertEqual(seen, ["start.example.com", "next.example.com",
                                "next.example.com"])
        self.assertEqual(result.redirect_chain, ["https://start.example.com/"])

    def test_redirect_to_private_blocked(self):
        responses = [FakeResponse(status=302, headers={"Location": "http://127.0.0.1/"},
                                  is_redirect=True)]
        client, _ = self._client(responses)
        client.resolver = lambda h: ["93.184.216.10"]
        with self.assertRaises(fsec.TargetValidationError):
            client.fetch("https://start.example.com/")

    def test_too_many_redirects(self):
        responses = [FakeResponse(status=301,
                                  headers={"Location": "https://loop.example.com/"},
                                  is_redirect=True)] * 10
        client, _ = self._client(responses, max_redirects=2)
        with self.assertRaises(FetchError):
            client.fetch("https://loop.example.com/")

    def test_network_error_wrapped(self):
        client, _ = self._client([OSError("timed out")])
        with self.assertRaises(FetchError):
            client.fetch("https://slow.example.com/")


class EngineIngestTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()
        self.engine = make_engine(self.db, http_client=FakeHttpClient())
        self.program = seed_program(self.db)
        self.asset = seed_asset(self.db, "shop.example.com", self.program["_id"])

    def _detections(self, version="1.24.0"):
        det = [Detection(technology="nginx", category="WEB_SERVER", version=version,
                         version_precision=VERSION_EXACT if version else VERSION_UNKNOWN,
                         confidence=0.9, provider="http-headers",
                         signature_ids=["nginx-server-header"],
                         evidence=[{"kind": "HEADER_VALUE", "value": f"nginx/{version}",
                                    "source": "header server", "captured_at": utcnow()}])]
        return det

    def test_first_seen_creates_everything(self):
        summary = self.engine.ingest(self.asset, self._detections(),
                                     program_id=self.program["_id"])
        self.assertEqual(summary["new"], 1)
        obs = self.db[TECHNOLOGY_OBSERVATIONS].find_one({"technology": "nginx"})
        self.assertEqual(obs["status"], OBS_ACTIVE)
        self.assertEqual(obs["version"], "1.24.0")
        self.assertTrue(self.db[TECHNOLOGY_CATALOG].find_one({"name": "nginx"}))
        self.assertTrue(self.db[TECHNOLOGY_VERSIONS].find_one(
            {"technology": "nginx", "version": "1.24.0", "active": True}))
        self.assertTrue(self.db["technologies"].find_one(
            {"asset_id": self.asset["_id"], "name": "nginx"}))
        events = [e["event_type"] for e in self.db[TECHNOLOGY_EVENTS].find({})]
        self.assertEqual(events, [EVENT_FIRST_SEEN])

    def test_reingest_is_idempotent(self):
        self.engine.ingest(self.asset, self._detections(), program_id=self.program["_id"])
        self.engine.ingest(self.asset, self._detections(), program_id=self.program["_id"])
        self.assertEqual(self.db[TECHNOLOGY_OBSERVATIONS].count_documents({}), 1)
        self.assertEqual(self.db[TECHNOLOGY_EVENTS].count_documents(
            {"event_type": EVENT_FIRST_SEEN}), 1)

    def test_version_change_event_and_history(self):
        self.engine.ingest(self.asset, self._detections("1.24.0"),
                           program_id=self.program["_id"])
        self.engine.ingest(self.asset, self._detections("1.25.1"),
                           program_id=self.program["_id"])
        event = self.db[TECHNOLOGY_EVENTS].find_one({"event_type": EVENT_VERSION_CHANGED})
        self.assertEqual(event["old"]["version"], "1.24.0")
        self.assertEqual(event["new"]["version"], "1.25.1")
        versions = {v["version"]: v["active"] for v in
                    self.db[TECHNOLOGY_VERSIONS].find({"technology": "nginx"})}
        self.assertEqual(versions, {"1.24.0": False, "1.25.1": True})

    def test_missing_version_evidence_is_not_a_version_change(self):
        self.engine.ingest(self.asset, self._detections("1.24.0"),
                           program_id=self.program["_id"])
        self.engine.ingest(self.asset, self._detections(None),
                           program_id=self.program["_id"])
        self.assertIsNone(self.db[TECHNOLOGY_EVENTS].find_one(
            {"event_type": EVENT_VERSION_CHANGED}))
        obs = self.db[TECHNOLOGY_OBSERVATIONS].find_one({"technology": "nginx"})
        self.assertEqual(obs["version"], "1.24.0")

    def test_confidence_change_threshold(self):
        base = self._detections()
        self.engine.ingest(self.asset, base, program_id=self.program["_id"])
        low = self._detections()
        low[0].confidence = 0.2
        self.engine.ingest(self.asset, low, program_id=self.program["_id"])
        self.assertTrue(self.db[TECHNOLOGY_EVENTS].find_one(
            {"event_type": EVENT_CONFIDENCE_CHANGED}))

    def test_category_change_event(self):
        self.engine.ingest(self.asset, self._detections(), program_id=self.program["_id"])
        changed = self._detections()
        changed[0].category = "CDN_EDGE"
        self.engine.ingest(self.asset, changed, program_id=self.program["_id"])
        event = self.db[TECHNOLOGY_EVENTS].find_one({"event_type": EVENT_CATEGORY_CHANGED})
        self.assertEqual(event["old"]["category"], "WEB_SERVER")
        self.assertEqual(event["new"]["category"], "CDN_EDGE")

    def test_conflict_event_recorded_once_and_preserved(self):
        conflicting = self._detections() + [Detection(
            technology="nginx", category="CDN_EDGE", confidence=0.8,
            provider="html-content", signature_ids=["other-sig"],
            evidence=[{"kind": "HTML_CONTENT", "value": "nginx", "source": "", 
                       "captured_at": utcnow()}])]
        self.engine.ingest(self.asset, conflicting, program_id=self.program["_id"])
        self.engine.ingest(self.asset, conflicting, program_id=self.program["_id"])
        self.assertEqual(self.db[TECHNOLOGY_EVENTS].count_documents(
            {"event_type": EVENT_CONFLICT_DETECTED}), 1)
        obs = self.db[TECHNOLOGY_OBSERVATIONS].find_one({"technology": "nginx"})
        self.assertIsNotNone(obs["conflict"])

    def test_absence_threshold_then_removal_then_rediscovery(self):
        self.engine.settings["removal_miss_threshold"] = 2
        self.engine.ingest(self.asset, self._detections(),
                           program_id=self.program["_id"], complete_run=True)
        self.engine.ingest(self.asset, [], program_id=self.program["_id"],
                           complete_run=True)
        obs = self.db[TECHNOLOGY_OBSERVATIONS].find_one({"technology": "nginx"})
        self.assertEqual(obs["status"], OBS_STALE)
        self.assertIsNone(self.db[TECHNOLOGY_EVENTS].find_one(
            {"event_type": EVENT_REMOVED}), "one miss is not removal")
        self.engine.ingest(self.asset, [], program_id=self.program["_id"],
                           complete_run=True)
        obs = self.db[TECHNOLOGY_OBSERVATIONS].find_one({"technology": "nginx"})
        self.assertEqual(obs["status"], OBS_REMOVED)
        removed = self.db[TECHNOLOGY_EVENTS].find_one({"event_type": EVENT_REMOVED})
        self.assertIn("does not prove", removed["detail"]["note"])
        # rediscovery
        self.engine.ingest(self.asset, self._detections(),
                           program_id=self.program["_id"], complete_run=True)
        self.assertTrue(self.db[TECHNOLOGY_EVENTS].find_one(
            {"event_type": EVENT_REDISCOVERED}))
        # history still intact
        self.assertEqual(self.db[TECHNOLOGY_EVENTS].count_documents({}), 3)


class ActiveFingerprintTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()
        self.program = seed_program(self.db)

    def test_in_scope_asset_fingerprinted(self):
        engine = make_engine(self.db, http_client=FakeHttpClient())
        asset = seed_asset(self.db, "shop.example.com", self.program["_id"])
        summary = engine.fingerprint_asset(asset, program_id=self.program["_id"])
        self.assertGreater(summary["technologies"], 0)
        obs = self.db[TECHNOLOGY_OBSERVATIONS].find_one({"technology": "nginx"})
        self.assertEqual(obs["scope_status_at_observation"], "IN_SCOPE")
        self.assertEqual(obs["detection_method"], "ACTIVE_HTTP")

    def test_out_of_scope_denied(self):
        engine = make_engine(self.db, http_client=FakeHttpClient())
        asset = seed_asset(self.db, "private.example.com", self.program["_id"])
        with self.assertRaises(AuthorizationDenied):
            engine.fingerprint_asset(asset, program_id=self.program["_id"])

    def test_unknown_scope_is_not_authorization(self):
        engine = make_engine(self.db, http_client=FakeHttpClient())
        asset = seed_asset(self.db, "nothing.example.org", self.program["_id"])
        with self.assertRaises(AuthorizationDenied):
            engine.fingerprint_asset(asset, program_id=self.program["_id"])

    def test_no_snapshot_means_denied(self):
        engine = make_engine(self.db, http_client=FakeHttpClient())
        asset = seed_asset(self.db, "shop.example.com")
        with self.assertRaises(AuthorizationDenied):
            engine.fingerprint_asset(asset, program_id="missing-program")

    def test_redirect_hop_out_of_scope_denied(self):
        client = FakeHttpClient(hops=["private.example.com"])
        engine = make_engine(self.db, http_client=client)
        asset = seed_asset(self.db, "shop.example.com", self.program["_id"])
        with self.assertRaises(AuthorizationDenied):
            engine.fingerprint_asset(asset, program_id=self.program["_id"])
        self.assertEqual(self.db[TECHNOLOGY_OBSERVATIONS].count_documents({}), 0,
                         "nothing ingested when a redirect hop is unauthorized")


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()

    def test_provider_failure_is_isolated(self):
        class BoomProvider(FingerprintProvider):
            name = "boom"
            def detect(self, target, context):
                raise RuntimeError("kaput")
        engine = make_engine(self.db)
        boom = BoomProvider(engine.signature_engine)
        boom.max_retries = 0
        engine.providers = [boom] + engine.providers
        program = seed_program(self.db)
        asset = seed_asset(self.db, "shop.example.com", program["_id"])
        summary = engine.analyze_passive(
            asset, program_id=program["_id"], signals=dict(BASE_SIGNALS))
        self.assertIn("boom", summary["failed_providers"])
        self.assertGreater(summary["technologies"], 0, "other providers still ran")
        self.assertTrue(self.db[TECHNOLOGY_EVENTS].find_one(
            {"event_type": EVENT_PROVIDER_FAILED, "provider": "boom"}))
        status = self.db[TECHNOLOGY_PROVIDER_STATUS].find_one({"provider": "boom"})
        self.assertEqual(status["consecutive_failures"], 1)

    def test_tls_provider_links_existing_certificates(self):
        engine = make_engine(self.db)
        self.db["certificates"].insert_one({
            "fingerprint": "AB" * 20, "common_name": "shop.example.com",
            "sans": ["shop.example.com"], "issuer": "Cloudflare, Inc.",
        })
        provider = TlsMetadataProvider(engine.signature_engine, db=self.db)
        detections = provider.detect("shop.example.com", {})
        self.assertTrue(detections)
        self.assertEqual(detections[0].technology, "Cloudflare")
        self.assertIn("certificate ABABABABABABABAB", detections[0].evidence[0]["source"])
        self.assertEqual(self.db["certificates"].count_documents({}), 1,
                         "no duplicate certificate records")

    def test_dns_provider_reuses_records_and_disclaims_ownership(self):
        engine = make_engine(self.db)
        self.db["dns_records"].insert_many([
            {"hostname": "cdn.example.com", "record_type": "CNAME",
             "value": "d111.cloudfront.net."},
        ])
        provider = DnsInfrastructureProvider(engine.signature_engine, db=self.db)
        detections = provider.detect("cdn.example.com", {})
        names = {d.technology for d in detections}
        self.assertIn("Amazon CloudFront", names)
        aws = [d for d in detections if d.technology == "Amazon Web Services"]
        self.assertTrue(aws)
        self.assertIn("does not prove ownership", aws[0].evidence[0]["source"])

    def test_provider_interface_complete(self):
        engine = make_engine(self.db)
        for provider in engine.providers:
            self.assertTrue(provider.get_provider_name())
            self.assertTrue(provider.get_provider_version())
            self.assertTrue(provider.get_supported_categories())
            status = provider.get_status()
            self.assertIn("configured", status)

    def test_unconfigured_provider_reports_health(self):
        provider = TlsMetadataProvider(signature_engine=None, db=None)
        status = provider.get_status()
        self.assertFalse(status["configured"])
        with self.assertRaises(FingerprintProviderError):
            provider.execute("x.example.com")


class JobQueueTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()
        self.program = seed_program(self.db)
        self.engine = make_engine(self.db, http_client=FakeHttpClient())
        self.queue = FingerprintJobQueue(self.db, self.engine, max_attempts=2,
                                         refresh_interval_hours=0)

    def test_enqueue_idempotent(self):
        asset = seed_asset(self.db, "shop.example.com", self.program["_id"])
        job1, created1 = self.queue.enqueue_asset(asset["_id"], program_id=self.program["_id"])
        job2, created2 = self.queue.enqueue_asset(asset["_id"], program_id=self.program["_id"])
        self.assertTrue(created1)
        self.assertFalse(created2)
        self.assertEqual(job1["_id"], job2["_id"])

    def test_asset_job_success(self):
        asset = seed_asset(self.db, "shop.example.com", self.program["_id"])
        self.queue.enqueue_asset(asset["_id"], program_id=self.program["_id"])
        stats = self.queue.drain()
        self.assertEqual(stats, {"processed": 1, "succeeded": 1, "failed": 0,
                                 "cancelled": 0})
        job = self.db[FINGERPRINT_JOBS].find_one({})
        self.assertEqual(job["status"], "SUCCESS")
        self.assertGreater(job["result_summary"]["technologies"], 0)

    def test_out_of_scope_job_cancelled_not_retried(self):
        asset = seed_asset(self.db, "private.example.com", self.program["_id"])
        self.queue.enqueue_asset(asset["_id"], program_id=self.program["_id"])
        self.queue.drain()
        job = self.db[FINGERPRINT_JOBS].find_one({})
        self.assertEqual(job["status"], "CANCELLED")
        self.assertIn("OUT_OF_SCOPE", job["error"])

    def test_failed_job_retries_then_fails(self):
        self.engine.http_client = FakeHttpClient(error=FetchError("boom"))
        asset = seed_asset(self.db, "shop.example.com", self.program["_id"])
        self.queue.enqueue_asset(asset["_id"], program_id=self.program["_id"])
        self.queue.drain(limit=1)
        job = self.db[FINGERPRINT_JOBS].find_one({})
        self.assertEqual(job["status"], "QUEUED", "first failure goes back to the queue")
        self.assertEqual(job["attempts"], 1)
        self.queue.drain(limit=1)
        job = self.db[FINGERPRINT_JOBS].find_one({})
        self.assertEqual(job["status"], "FAILED")
        self.assertEqual(job["attempts"], 2)

    def test_priority_order(self):
        a1 = seed_asset(self.db, "a.example.com", self.program["_id"])
        a2 = seed_asset(self.db, "b.example.com", self.program["_id"])
        self.queue.enqueue_asset(a1["_id"], program_id=self.program["_id"], priority=10)
        self.queue.enqueue_asset(a2["_id"], program_id=self.program["_id"], priority=90)
        self.queue.drain(limit=1)
        done = self.db[FINGERPRINT_JOBS].find_one({"status": "SUCCESS"})
        self.assertEqual(done["asset_id"], a2["_id"])

    def test_cancel(self):
        asset = seed_asset(self.db, "shop.example.com", self.program["_id"])
        job, _ = self.queue.enqueue_asset(asset["_id"], program_id=self.program["_id"])
        cancelled = self.queue.cancel(job["_id"])
        self.assertEqual(cancelled["status"], "CANCELLED")

    def test_program_job_skips_out_of_scope(self):
        seed_asset(self.db, "shop.example.com", self.program["_id"])
        seed_asset(self.db, "private.example.com", self.program["_id"])
        self.queue.enqueue_program(self.program["_id"])
        self.queue.drain()
        job = self.db[FINGERPRINT_JOBS].find_one({})
        self.assertEqual(job["status"], "SUCCESS")
        self.assertEqual(job["result_summary"]["fingerprinted"], 1)
        self.assertEqual(job["result_summary"]["skipped_out_of_scope"], 1)


class AdvisoryTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()
        self.program = seed_program(self.db)
        self.engine = make_engine(self.db, http_client=FakeHttpClient())
        self.asset = seed_asset(self.db, "shop.example.com", self.program["_id"])

    def _observe(self, technology="jquery", version="1.9.0",
                 precision=VERSION_EXACT):
        detections = [Detection(technology=technology, category="JAVASCRIPT_LIBRARY",
                                version=version, version_precision=precision,
                                confidence=0.9, provider="script-assets",
                                signature_ids=["jquery-script-path"])]
        self.engine.ingest(self.asset, detections, program_id=self.program["_id"])
        return self.db[TECHNOLOGY_OBSERVATIONS].find_one({"technology": technology})

    def test_refresh_with_fake_osv_fetcher(self):
        payload = {"vulns": [{"id": "GHSA-xxxx", "summary": "XSS in jQuery",
                              "affected": [{"ranges": [{"events": [
                                  {"introduced": "1.0"}, {"fixed": "3.5.0"}]}]}],
                              "published": "2020-04-29T00:00:00Z"}]}
        summary = adv_mod.refresh(self.db, technologies=["jquery"], sources=["osv"],
                                  fetchers={"osv": lambda p: payload})
        self.assertEqual(summary["fetched"], 1)
        self.assertEqual(summary["errors"], [])
        doc = self.db[TECHNOLOGY_ADVISORIES].find_one({"advisory_id": "GHSA-xxxx"})
        self.assertEqual(doc["affected"], [{"introduced": "1.0", "fixed": "3.5.0"}])
        self.assertIn("osv.dev", doc["url"])
        self.assertIsNotNone(doc["fetched_at"])
        # refresh again: upsert, no duplicates
        adv_mod.refresh(self.db, technologies=["jquery"], sources=["osv"],
                        fetchers={"osv": lambda p: payload})
        self.assertEqual(self.db[TECHNOLOGY_ADVISORIES].count_documents({}), 1)

    def test_source_failure_reported_not_raised(self):
        def boom(_):
            raise RuntimeError("network down")
        summary = adv_mod.refresh(self.db, technologies=["jquery"], sources=["osv"],
                                  fetchers={"osv": boom})
        self.assertEqual(summary["fetched"], 0)
        self.assertTrue(summary["errors"])

    def _seed_advisory(self, introduced="1.0", fixed="3.5.0"):
        self.db[TECHNOLOGY_ADVISORIES].insert_one({
            "source": "osv", "advisory_id": "GHSA-xxxx", "technology": "jquery",
            "summary": "XSS", "affected": [{"introduced": introduced, "fixed": fixed}],
            "url": "https://osv.dev/vulnerability/GHSA-xxxx", "fetched_at": utcnow()})

    def test_exact_version_in_range_is_advisory_match_not_vuln_claim(self):
        self._seed_advisory()
        obs = self._observe(version="1.9.0")
        exposure = adv_mod.evaluate_observation(self.db, obs)
        self.assertIn(LABEL_ADVISORY_MATCH, exposure["labels"])
        self.assertIn(LABEL_POSSIBLE_EXPOSURE, exposure["labels"])
        self.assertIn("NOT confirmed", exposure["disclaimer"])

    def test_fixed_version_not_labeled(self):
        self._seed_advisory()
        obs = self._observe(version="3.6.0")
        exposure = adv_mod.evaluate_observation(self.db, obs)
        self.assertNotIn(LABEL_ADVISORY_MATCH, exposure["labels"])

    def test_unknown_version_needs_review(self):
        self._seed_advisory()
        obs = self._observe(version=None, precision=VERSION_UNKNOWN)
        exposure = adv_mod.evaluate_observation(self.db, obs)
        self.assertIn(LABEL_NEEDS_REVIEW, exposure["labels"])
        self.assertNotIn(LABEL_ADVISORY_MATCH, exposure["labels"])

    def test_family_version_is_conservative(self):
        self._seed_advisory()
        obs = self._observe(version="2.1", precision=VERSION_FAMILY)
        exposure = adv_mod.evaluate_observation(self.db, obs)
        self.assertIn(LABEL_NEEDS_REVIEW, exposure["labels"])
        self.assertNotIn(LABEL_ADVISORY_MATCH, exposure["labels"])

    def test_eol_and_outdated_labels(self):
        obs = self._observe(technology="php", version="7.4.3")
        eol_data = {"php": {"latest_known": "8.3",
                            "eol": [{"family": "7.4", "eol_date": "2022-11-28"}],
                            "source_url": "https://endoflife.date/php"}}
        exposure = adv_mod.evaluate_observation(self.db, obs, eol_data=eol_data)
        self.assertIn(LABEL_END_OF_LIFE, exposure["labels"])
        self.assertIn(LABEL_OUTDATED, exposure["labels"])

    def test_recompute_persists_exposure(self):
        self._seed_advisory()
        self._observe(version="1.9.0")
        summary = adv_mod.recompute_exposure(self.db)
        self.assertEqual(summary["evaluated"], 1)
        obs = self.db[TECHNOLOGY_OBSERVATIONS].find_one({"technology": "jquery"})
        self.assertIn(LABEL_ADVISORY_MATCH, obs["exposure"]["labels"])


class HistoryTests(unittest.TestCase):
    def test_unknown_event_type_rejected(self):
        with self.assertRaises(ValueError):
            hist_mod.make_event("TECHNOLOGY_EXPLODED")

    def test_classify_change_separates_noise_from_change(self):
        self.assertEqual(hist_mod.classify_change(previous=None, current={"version": "1"}),
                         "REAL_CHANGE")
        self.assertEqual(hist_mod.classify_change(previous={"version": "1"},
                                                  current={"version": "2"}),
                         "VERSION_CHANGE")
        self.assertEqual(hist_mod.classify_change(
            previous={"version": "1", "confidence": 0.5},
            current={"version": "1", "confidence": 0.9}), "CONFIDENCE_CHANGE")
        self.assertEqual(hist_mod.classify_change(previous=None, current=None,
                                                  provider_failed=True),
                         "PROVIDER_FAILURE")
        self.assertEqual(hist_mod.classify_change(previous=None, current=None,
                                                  evidence_missing=True),
                         "MISSING_EVIDENCE")


class NotificationTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()
        self.now = utcnow()

    def _event(self, event_type=EVENT_VERSION_CHANGED, priority="HIGH", program=None):
        event = hist_mod.make_event(event_type, technology="nginx",
                                    hostname="shop.example.com",
                                    old={"version": "1.24.0"}, new={"version": "1.25.1"},
                                    program_id=program, priority=priority)
        hist_mod.record(self.db, event)

    def test_digest_sends_and_marks_notified(self):
        self._event()
        with mock.patch.object(notif_mod.notifier, "configured_channels",
                               return_value=("telegram",)), \
             mock.patch.object(notif_mod.notifier, "send", return_value=True) as send:
            sent = notif_mod.send_digest(self.db, dashboard_url="https://dash.local")
        self.assertEqual(sent, 1)
        message = send.call_args[0][1]
        self.assertIn("VERSION CHANGED", message)
        self.assertIn("1.24.0 → 1.25.1", message)
        self.assertIn("https://dash.local/technology/changes", message)
        self.assertEqual(self.db[TECHNOLOGY_EVENTS].count_documents({"notified": True}), 1)

    def test_cooldown_blocks_second_digest(self):
        self._event()
        with mock.patch.object(notif_mod.notifier, "configured_channels",
                               return_value=("telegram",)), \
             mock.patch.object(notif_mod.notifier, "send", return_value=True):
            self.assertEqual(notif_mod.send_digest(self.db), 1)
            self._event()
            self.assertEqual(notif_mod.send_digest(self.db), 0, "cooldown active")

    def test_priority_floor_filters_info_events(self):
        self._event(EVENT_REDISCOVERED, priority="INFO")
        with mock.patch.object(notif_mod.notifier, "configured_channels",
                               return_value=("telegram",)), \
             mock.patch.object(notif_mod.notifier, "send", return_value=True):
            self.assertEqual(notif_mod.send_digest(self.db), 0)
        self.assertEqual(self.db[TECHNOLOGY_EVENTS].count_documents({"notified": False}), 1)

    def test_muted_program_skipped(self):
        self._event(program="prog-1")
        with mock.patch.object(notif_mod, "muted_programs", return_value={"prog-1"}), \
             mock.patch.object(notif_mod.notifier, "configured_channels",
                               return_value=("telegram",)), \
             mock.patch.object(notif_mod.notifier, "send", return_value=True):
            self.assertEqual(notif_mod.send_digest(self.db), 0)

    def test_no_channels_no_crash(self):
        self._event()
        with mock.patch.object(notif_mod.notifier, "configured_channels",
                               return_value=()):
            self.assertEqual(notif_mod.send_digest(self.db), 0)


class StatsTests(unittest.TestCase):
    def test_stats_counts(self):
        db = make_db()
        engine = make_engine(db, http_client=FakeHttpClient())
        program = seed_program(db)
        asset = seed_asset(db, "shop.example.com", program["_id"])
        engine.fingerprint_asset(asset, program_id=program["_id"])
        stats = engine.stats()
        self.assertGreater(stats["observations"], 0)
        self.assertGreater(stats["catalog"], 0)
        self.assertGreater(stats["signatures"], 40)


if __name__ == "__main__":
    unittest.main()
