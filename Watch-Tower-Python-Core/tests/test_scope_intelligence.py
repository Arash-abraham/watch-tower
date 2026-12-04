"""Tests for the Scope & Change Intelligence Engine (Module 02)."""

import unittest
from unittest import mock

import mongomock

from core.scope_intelligence import correlation, events as events_mod, impact as impact_mod
from core.scope_intelligence import notifications as notif_mod
from core.scope_intelligence import rules as rules_mod
from core.scope_intelligence import scoring
from core.scope_intelligence.differ import diff_snapshots
from core.scope_intelligence.engine import ScopeIntelligenceEngine
from core.scope_intelligence.evaluator import ScopeEvaluator
from core.scope_intelligence.models import (
    EVENT_ASSET_RECLASSIFIED,
    EVENT_COLLECTION_FAILED,
    EVENT_COLLECTION_RECOVERED,
    EVENT_CONFLICT_DETECTED,
    EVENT_RESTRICTION_CHANGED,
    EVENT_RULE_ADDED,
    EVENT_RULE_REMOVED,
    EVENT_SCOPE_EXPANDED,
    EVENT_SCOPE_RESTRICTED,
    IMPACT_EXPANSION,
    IMPACT_RESTRICTION,
    INCLUSION_IN,
    INCLUSION_OUT,
    SCOPE_CONFLICT,
    SCOPE_IN,
    SCOPE_OUT,
    SCOPE_UNKNOWN,
)
from core.scope_intelligence.snapshots import SnapshotManager
from core.scope_intelligence.store import (
    SCOPE_AUDIT_LOGS,
    SCOPE_CHANGE_EVENTS,
    SCOPE_COLLECTION_JOBS,
    SCOPE_CONFLICTS,
    SCOPE_IMPACT_REPORTS,
    SCOPE_SNAPSHOTS,
)


def make_program(db, *, scopes, out_scopes=(), slug="acme", source="hackerone",
                 scope_details=None, asset_types=None):
    doc = {
        "source": source,
        "slug": slug,
        "program_name": slug.title(),
        "scopes": list(scopes),
        "outScopes": list(out_scopes),
        "scope_details": scope_details or {"in": [], "out": []},
        "asset_types": asset_types or {},
        "active": True,
    }
    doc["_id"] = db.programs.insert_one(doc).inserted_id
    return doc


class RuleNormalizationTests(unittest.TestCase):
    def test_classification_matrix(self):
        cases = {
            "example.com": ("EXACT_DOMAIN", "example.com"),
            "*.example.com": ("WILDCARD_DOMAIN", "*.example.com"),
            "192.0.2.5": ("IP_ADDRESS", "192.0.2.5"),
            "192.0.2.10/24": ("CIDR_RANGE", "192.0.2.0/24"),
            "https://app.example.com/api": ("URL", "https://app.example.com:443/api"),
            "https://github.com/acme/widget": ("SOURCE_CODE_REPOSITORY", None),
            "https://apps.apple.com/app/id12345": ("IOS_APPLICATION", None),
            "https://play.google.com/store/apps/details?id=com.acme": ("ANDROID_PACKAGE", None),
            "api-*.example.com": ("URL_PATTERN", "api-*.example.com"),
        }
        for raw, (expected_type, expected_norm) in cases.items():
            with self.subTest(raw=raw):
                rule_type, normalized = rules_mod.classify_value(raw)
                self.assertEqual(rule_type, expected_type)
                if expected_norm is not None:
                    self.assertEqual(normalized, expected_norm)

    def test_idna_normalization(self):
        rule_type, normalized = rules_mod.classify_value("*.exämple.com")
        self.assertEqual(rule_type, "WILDCARD_DOMAIN")
        self.assertEqual(normalized, "*.xn--exmple-cua.com")

    def test_cidr_canonicalized_not_mangled(self):
        self.assertEqual(rules_mod.normalize_cidr("192.0.2.10/24"), "192.0.2.0/24")
        self.assertEqual(rules_mod.normalize_cidr("2001:db8::1/64"), "2001:db8::/64")
        self.assertIsNone(rules_mod.normalize_cidr("not/a/cidr"))

    def test_invalid_value_kept_but_flagged(self):
        db = mongomock.MongoClient().db
        program = make_program(db, scopes=["%%%invalid%%%", "example.com"])
        rules = rules_mod.parse_program_rules(program)
        invalid = [r for r in rules if not r["valid"]]
        self.assertEqual(len(invalid), 1)
        self.assertEqual(invalid[0]["value"], "%%%invalid%%%")

    def test_exclusions_never_invented(self):
        db = mongomock.MongoClient().db
        program = make_program(db, scopes=["*.example.com"])
        rules = rules_mod.parse_program_rules(program)
        self.assertTrue(all(r["inclusion"] == INCLUSION_IN for r in rules))

    def test_duplicates_merged_with_originals(self):
        db = mongomock.MongoClient().db
        program = make_program(db, scopes=["Example.COM", "example.com"])
        rules = rules_mod.parse_program_rules(program)
        self.assertEqual(len(rules), 1)
        self.assertEqual(sorted(rules[0]["originals"]), ["Example.COM", "example.com"])


class HashingTests(unittest.TestCase):
    def test_scope_hash_order_independent(self):
        db = mongomock.MongoClient().db
        a = make_program(db, slug="a", scopes=["a.example.com", "*.b.example.com", "192.0.2.0/24"])
        b = make_program(db, slug="b", scopes=["192.0.2.0/24", "*.b.example.com", "a.example.com"])
        hash_a = rules_mod.scope_hash(rules_mod.parse_program_rules(a))
        hash_b = rules_mod.scope_hash(rules_mod.parse_program_rules(b))
        self.assertEqual(hash_a, hash_b)

    def test_formatting_only_change_same_hash(self):
        db = mongomock.MongoClient().db
        a = make_program(db, slug="a", scopes=["Example.COM", "192.0.2.10/24"])
        b = make_program(db, slug="b", scopes=["example.com", "192.0.2.0/24"])
        self.assertEqual(rules_mod.scope_hash(rules_mod.parse_program_rules(a)),
                         rules_mod.scope_hash(rules_mod.parse_program_rules(b)))

    def test_semantic_change_different_hash(self):
        db = mongomock.MongoClient().db
        a = make_program(db, slug="a", scopes=["api.example.com"])
        b = make_program(db, slug="b", scopes=["*.api.example.com"])
        self.assertNotEqual(rules_mod.scope_hash(rules_mod.parse_program_rules(a)),
                            rules_mod.scope_hash(rules_mod.parse_program_rules(b)))


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.db = mongomock.MongoClient().db
        self.manager = SnapshotManager(self.db)

    def test_first_snapshot_is_version_one(self):
        program = make_program(self.db, scopes=["*.example.com"])
        result = self.manager.record(program)
        self.assertTrue(result["created"])
        self.assertEqual(result["snapshot"]["version_number"], 1)

    def test_no_new_version_without_meaningful_change(self):
        program = make_program(self.db, scopes=["*.example.com"])
        self.manager.record(program)
        # Formatting change only.
        program["scopes"] = ["*.EXAMPLE.com"]
        result = self.manager.record(program)
        self.assertFalse(result["created"])
        self.assertEqual(self.db[SCOPE_SNAPSHOTS].count_documents({}), 1)
        # Raw hash is still recorded for auditing.
        snapshot = self.manager.latest(program["_id"])
        self.assertEqual(len(snapshot["raw_hashes"]), 2)

    def test_new_version_on_semantic_change(self):
        program = make_program(self.db, scopes=["api.example.com"])
        self.manager.record(program)
        program["scopes"] = ["*.api.example.com"]
        result = self.manager.record(program)
        self.assertTrue(result["created"])
        self.assertEqual(result["snapshot"]["version_number"], 2)

    def test_snapshots_are_immutable(self):
        program = make_program(self.db, scopes=["a.example.com"])
        first = self.manager.record(program)["snapshot"]
        program["scopes"] = ["b.example.com"]
        self.manager.record(program)
        stored_first = self.manager.get_version(program["_id"], 1)
        self.assertEqual(stored_first["normalized_scope_hash"], first["normalized_scope_hash"])
        self.assertEqual(stored_first["raw_scope"]["scopes"], ["a.example.com"])

    def test_removed_rules_marked_inactive_never_deleted(self):
        program = make_program(self.db, scopes=["a.example.com", "b.example.com"])
        self.manager.record(program)
        program["scopes"] = ["a.example.com"]
        self.manager.record(program)
        rules = list(self.db.scope_rules.find({"program_id": program["_id"]}))
        self.assertEqual(len(rules), 2)
        inactive = [r for r in rules if not r["active"]]
        self.assertEqual(len(inactive), 1)
        self.assertEqual(inactive[0]["value"], "b.example.com")


class DifferTests(unittest.TestCase):
    def _snap(self, db, manager, program, scopes, out=()):
        program["scopes"] = list(scopes)
        program["outScopes"] = list(out)
        return manager.record(program)

    def setUp(self):
        self.db = mongomock.MongoClient().db
        self.manager = SnapshotManager(self.db)
        self.program = make_program(self.db, scopes=[])

    def test_added_and_removed(self):
        r1 = self._snap(self.db, self.manager, self.program, ["a.example.com"])
        r2 = self._snap(self.db, self.manager, self.program, ["b.example.com"])
        diff = diff_snapshots(r1["snapshot"], r2["snapshot"])
        self.assertEqual([r["value"] for r in diff["added"]], ["b.example.com"])
        self.assertEqual([r["value"] for r in diff["removed"]], ["a.example.com"])

    def test_exact_to_wildcard_is_semantic_expansion(self):
        r1 = self._snap(self.db, self.manager, self.program, ["api.example.com"])
        r2 = self._snap(self.db, self.manager, self.program, ["*.api.example.com"])
        diff = diff_snapshots(r1["snapshot"], r2["snapshot"])
        self.assertEqual(diff["added"], [])
        self.assertEqual(diff["removed"], [])
        self.assertEqual(len(diff["semantic_changes"]), 1)
        change = diff["semantic_changes"][0]
        self.assertEqual(change["kind"], "wildcard_broadened")
        self.assertEqual(change["impact"], IMPACT_EXPANSION)

    def test_wildcard_to_exact_is_semantic_restriction(self):
        r1 = self._snap(self.db, self.manager, self.program, ["*.example.com"])
        r2 = self._snap(self.db, self.manager, self.program, ["www.example.com"])
        diff = diff_snapshots(r1["snapshot"], r2["snapshot"])
        change = diff["semantic_changes"][0]
        self.assertEqual(change["kind"], "wildcard_narrowed")
        self.assertEqual(change["impact"], IMPACT_RESTRICTION)

    def test_cidr_widened(self):
        r1 = self._snap(self.db, self.manager, self.program, ["192.0.2.0/26"])
        r2 = self._snap(self.db, self.manager, self.program, ["192.0.2.0/24"])
        diff = diff_snapshots(r1["snapshot"], r2["snapshot"])
        change = diff["semantic_changes"][0]
        self.assertEqual(change["kind"], "cidr_widened")
        self.assertEqual(change["impact"], IMPACT_EXPANSION)

    def test_exclusion_added_is_restriction(self):
        r1 = self._snap(self.db, self.manager, self.program, ["*.example.com"])
        r2 = self._snap(self.db, self.manager, self.program, ["*.example.com"], out=["admin.example.com"])
        diff = diff_snapshots(r1["snapshot"], r2["snapshot"])
        self.assertEqual(diff["restriction_count"], 1)
        self.assertEqual(diff["expansion_count"], 0)

    def test_restriction_text_change_is_modification(self):
        self.program["scope_details"] = {"in": [{"target": "a.example.com"}], "out": []}
        r1 = self._snap(self.db, self.manager, self.program, ["a.example.com"])
        self.program["scope_details"] = {
            "in": [{"target": "a.example.com", "instruction": "no automated scanning"}], "out": []}
        r2 = self._snap(self.db, self.manager, self.program, ["a.example.com"])
        self.assertTrue(r2["created"])
        diff = diff_snapshots(r1["snapshot"], r2["snapshot"])
        self.assertEqual(len(diff["modified"]), 1)
        self.assertIn("restrictions", diff["modified"][0]["changes"])
        self.assertEqual(diff["modified"][0]["impact"], IMPACT_RESTRICTION)


class EvaluatorTests(unittest.TestCase):
    def _evaluator(self, scopes, out=()):
        db = mongomock.MongoClient().db
        program = make_program(db, scopes=scopes, out_scopes=out)
        return ScopeEvaluator(rules_mod.parse_program_rules(program), version_number=1)

    def test_wildcard_never_matches_apex(self):
        ev = self._evaluator(["*.example.com"])
        self.assertEqual(ev.evaluate("example.com", "DOMAIN")["scope_status"], SCOPE_UNKNOWN)
        self.assertEqual(ev.evaluate("www.example.com", "SUBDOMAIN")["scope_status"], SCOPE_IN)
        self.assertEqual(ev.evaluate("a.b.example.com", "SUBDOMAIN")["scope_status"], SCOPE_IN)

    def test_exact_never_matches_subdomains(self):
        ev = self._evaluator(["example.com"])
        self.assertEqual(ev.evaluate("example.com", "DOMAIN")["scope_status"], SCOPE_IN)
        self.assertEqual(ev.evaluate("www.example.com", "SUBDOMAIN")["scope_status"], SCOPE_UNKNOWN)

    def test_specific_exclusion_beats_broad_inclusion(self):
        ev = self._evaluator(["*.example.com"], out=["admin.example.com"])
        result = ev.evaluate("admin.example.com", "SUBDOMAIN")
        self.assertEqual(result["scope_status"], SCOPE_OUT)
        self.assertIn("more specific", result["reason"])

    def test_equal_specificity_is_conflict_never_in_scope(self):
        ev = self._evaluator(["api.example.com"], out=["api.example.com"])
        result = ev.evaluate("api.example.com", "SUBDOMAIN")
        self.assertEqual(result["scope_status"], SCOPE_CONFLICT)

    def test_unmatched_is_unknown_never_in_scope(self):
        ev = self._evaluator(["*.example.com"])
        self.assertEqual(ev.evaluate("other.net", "DOMAIN")["scope_status"], SCOPE_UNKNOWN)

    def test_cidr_membership(self):
        ev = self._evaluator(["192.0.2.10/24"])
        self.assertEqual(ev.evaluate("192.0.2.200", "IP")["scope_status"], SCOPE_IN)
        self.assertEqual(ev.evaluate("192.0.3.1", "IP")["scope_status"], SCOPE_UNKNOWN)

    def test_url_rule_host_and_path(self):
        ev = self._evaluator(["https://app.example.com/api"])
        self.assertEqual(ev.evaluate("https://app.example.com/api/v2", "URL")["scope_status"], SCOPE_IN)
        self.assertEqual(ev.evaluate("https://app.example.com/other", "URL")["scope_status"], SCOPE_UNKNOWN)
        self.assertEqual(ev.evaluate("app.example.com", "SUBDOMAIN")["scope_status"], SCOPE_IN)

    def test_invalid_rules_never_match(self):
        ev = self._evaluator(["%%%broken%%%", "a.example.com"])
        self.assertEqual(ev.evaluate("a.example.com", "SUBDOMAIN")["scope_status"], SCOPE_IN)

    def test_every_result_is_explainable(self):
        ev = self._evaluator(["*.example.com"])
        result = ev.evaluate("www.example.com", "SUBDOMAIN")
        self.assertTrue(result["reason"])
        self.assertIsNotNone(result["matching_rule"])
        self.assertEqual(result["scope_version"], 1)


class ScoringTests(unittest.TestCase):
    def test_expansion_scores_higher_than_neutral(self):
        expansion = scoring.score_event(impact=IMPACT_EXPANSION)
        neutral = scoring.score_event(impact="NEUTRAL")
        self.assertGreater(expansion["score"], neutral["score"])

    def test_factors_are_stored_and_explainable(self):
        result = scoring.score_event(impact=IMPACT_EXPANSION,
                                     rule={"rule_type": "WILDCARD_DOMAIN", "value": "*.x.com"})
        names = {f["factor"] for f in result["factors"]}
        self.assertIn("expansion", names)
        self.assertIn("wildcard_rule", names)
        self.assertTrue(all(f["detail"] for f in result["factors"]))

    def test_weights_configurable_via_env(self):
        weights = scoring.load_weights(env={"SCOPE_WEIGHT_EXPANSION": "90"})
        result = scoring.score_event(impact=IMPACT_EXPANSION, weights=weights)
        self.assertGreaterEqual(result["score"], 90)
        self.assertEqual(result["priority"], "CRITICAL")

    def test_score_clamped_to_bounds(self):
        weights = scoring.load_weights(env={"SCOPE_WEIGHT_EXPANSION": "500"})
        result = scoring.score_event(impact=IMPACT_EXPANSION, weights=weights)
        self.assertLessEqual(result["score"], 100)


class EngineAndEventsTests(unittest.TestCase):
    def setUp(self):
        self.db = mongomock.MongoClient().db
        self.engine = ScopeIntelligenceEngine(self.db)

    def test_pipeline_creates_events_traceable_to_snapshots(self):
        program = make_program(self.db, scopes=["api.example.com"])
        self.engine.process_program(program)
        program["scopes"] = ["*.api.example.com"]
        self.engine.process_program(program)
        events = list(self.db[SCOPE_CHANGE_EVENTS].find({"event_type": EVENT_SCOPE_EXPANDED}))
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event["old_version"], 1)
        self.assertEqual(event["new_version"], 2)
        self.assertIsNotNone(event["snapshot_id"])
        self.assertIn(event["priority"], ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"))
        self.assertTrue(event["priority_factors"])

    def test_unchanged_scope_creates_no_events(self):
        program = make_program(self.db, scopes=["api.example.com"])
        self.engine.process_program(program)
        before = self.db[SCOPE_CHANGE_EVENTS].count_documents({})
        self.engine.process_program(program)
        self.assertEqual(self.db[SCOPE_CHANGE_EVENTS].count_documents({}), before)
        self.assertEqual(self.db[SCOPE_SNAPSHOTS].count_documents({}), 1)

    def test_conflict_detection_and_dedup(self):
        program = make_program(self.db, scopes=["api.example.com"], out_scopes=["api.example.com"])
        self.engine.process_program(program)
        conflicts = list(self.db[SCOPE_CONFLICTS].find({"resolved": False}))
        self.assertEqual(len(conflicts), 1)
        events = list(self.db[SCOPE_CHANGE_EVENTS].find({"event_type": EVENT_CONFLICT_DETECTED}))
        self.assertEqual(len(events), 1)
        # Re-processing after another change must not duplicate the conflict.
        program["scopes"] = ["api.example.com", "new.example.com"]
        self.engine.process_program(program)
        self.assertEqual(self.db[SCOPE_CONFLICTS].count_documents({"resolved": False}), 1)
        self.assertEqual(self.db[SCOPE_CHANGE_EVENTS].count_documents(
            {"event_type": EVENT_CONFLICT_DETECTED}), 1)

    def test_collection_failure_is_never_destructive(self):
        program = make_program(self.db, scopes=["*.example.com"])
        self.engine.process_program(program)
        snapshots_before = self.db[SCOPE_SNAPSHOTS].count_documents({})
        self.engine.record_source_failure("hackerone", "HTTP 503")
        self.assertEqual(self.db[SCOPE_SNAPSHOTS].count_documents({}), snapshots_before)
        failure = self.db[SCOPE_CHANGE_EVENTS].find_one({"event_type": EVENT_COLLECTION_FAILED})
        self.assertIsNotNone(failure)
        # Recovery event on the next success.
        self.engine.record_source_success("hackerone", programs=5)
        recovered = self.db[SCOPE_CHANGE_EVENTS].find_one({"event_type": EVENT_COLLECTION_RECOVERED})
        self.assertIsNotNone(recovered)

    def test_drain_refresh_requests_from_api(self):
        program = make_program(self.db, scopes=["a.example.com"])
        # The API queues a refresh request (string program_id, like Laravel).
        self.db[SCOPE_COLLECTION_JOBS].insert_one({
            "scope": "refresh_request", "status": "QUEUED",
            "source": program["source"], "slug": program["slug"],
            "program_id": str(program["_id"]), "requested_via": "api"})
        processed = self.engine.drain_refresh_requests()
        self.assertEqual(processed, 1)
        job = self.db[SCOPE_COLLECTION_JOBS].find_one({"scope": "refresh_request"})
        self.assertEqual(job["status"], "SUCCESS")
        self.assertEqual(self.db[SCOPE_SNAPSHOTS].count_documents({}), 1)
        # Unknown program -> FAILED, never destructive.
        self.db[SCOPE_COLLECTION_JOBS].insert_one({
            "scope": "refresh_request", "status": "QUEUED",
            "source": "hackerone", "slug": "ghost"})
        self.engine.drain_refresh_requests()
        failed = self.db[SCOPE_COLLECTION_JOBS].find_one({"slug": "ghost"})
        self.assertEqual(failed["status"], "FAILED")

    def test_rule_added_and_removed_events(self):
        program = make_program(self.db, scopes=["a.example.com"])
        self.engine.process_program(program)
        program["scopes"] = ["b.example.com"]
        self.engine.process_program(program)
        self.assertEqual(self.db[SCOPE_CHANGE_EVENTS].count_documents(
            {"event_type": EVENT_RULE_ADDED, "new_version": 2}), 1)
        self.assertEqual(self.db[SCOPE_CHANGE_EVENTS].count_documents(
            {"event_type": EVENT_RULE_REMOVED, "new_version": 2}), 1)

    def test_restriction_change_event(self):
        program = make_program(self.db, scopes=["a.example.com"],
                               scope_details={"in": [{"target": "a.example.com"}], "out": []})
        self.engine.process_program(program)
        program["scope_details"] = {
            "in": [{"target": "a.example.com", "instruction": "no scanners"}], "out": []}
        self.engine.process_program(program)
        event = self.db[SCOPE_CHANGE_EVENTS].find_one({"event_type": EVENT_RESTRICTION_CHANGED})
        self.assertIsNotNone(event)
        self.assertEqual(event["impact"], IMPACT_RESTRICTION)

    def test_manual_override_requires_reason_and_is_audited(self):
        program = make_program(self.db, scopes=["*.example.com"])
        self.db.assets.insert_one({"asset_type": "SUBDOMAIN", "canonical_value": "x.example.com",
                                   "scope_status": "UNKNOWN"})
        with self.assertRaises(ValueError):
            self.engine.apply_manual_override(program, "x.example.com", "SUBDOMAIN",
                                              SCOPE_IN, actor="", reason="")
        self.engine.apply_manual_override(program, "x.example.com", "SUBDOMAIN", SCOPE_IN,
                                          actor="analyst", reason="confirmed with program owner")
        audit_entry = self.db[SCOPE_AUDIT_LOGS].find_one({"action": "manual_scope_override"})
        self.assertIsNotNone(audit_entry)
        self.assertEqual(audit_entry["actor"], "analyst")
        assoc = self.db.asset_programs.find_one({"program_id": program["_id"]})
        self.assertTrue(assoc["manual_override"])
        self.assertEqual(assoc["scope_status"], SCOPE_IN)


class CorrelationTests(unittest.TestCase):
    def setUp(self):
        self.db = mongomock.MongoClient().db
        self.engine = ScopeIntelligenceEngine(self.db)

    def _add_asset(self, program, value, status, asset_type="SUBDOMAIN"):
        asset_id = self.db.assets.insert_one({
            "asset_type": asset_type, "canonical_value": value,
            "scope_status": status, "status": "ACTIVE"}).inserted_id
        self.db.asset_programs.insert_one({
            "asset_id": asset_id, "program_id": program["_id"],
            "scope_status": status, "source": program["source"], "slug": program["slug"]})
        return asset_id

    def test_only_affected_assets_reclassified_and_never_deleted(self):
        program = make_program(self.db, scopes=["*.example.com", "other.net"])
        self.engine.process_program(program)
        affected = self._add_asset(program, "www.example.com", SCOPE_IN)
        untouched = self._add_asset(program, "other.net", SCOPE_IN, asset_type="DOMAIN")
        # Remove the wildcard: www.example.com loses authorization.
        program["scopes"] = ["other.net"]
        summary = self.engine.process_program(program)
        self.assertEqual(summary["reclassified"], 1)
        self.assertEqual(self.db.assets.count_documents({}), 2)  # never deleted
        assoc = self.db.asset_programs.find_one({"asset_id": affected})
        self.assertEqual(assoc["scope_status"], SCOPE_UNKNOWN)
        other = self.db.asset_programs.find_one({"asset_id": untouched})
        self.assertEqual(other["scope_status"], SCOPE_IN)  # untouched
        event = self.db[SCOPE_CHANGE_EVENTS].find_one({"event_type": EVENT_ASSET_RECLASSIFIED})
        self.assertIsNotNone(event)
        self.assertEqual(event["detail"]["asset"], "www.example.com")

    def test_impact_report_counts(self):
        program = make_program(self.db, scopes=["api.example.com"])
        self.engine.process_program(program)
        self._add_asset(program, "api.example.com", SCOPE_IN)
        self._add_asset(program, "beta.api.example.com", SCOPE_UNKNOWN)
        program["scopes"] = ["*.api.example.com"]
        self.engine.process_program(program)
        report = self.db[SCOPE_IMPACT_REPORTS].find_one({"program_id": program["_id"]})
        self.assertIsNotNone(report)
        self.assertEqual(report["status"], "DONE")
        counts = report["counts"]
        self.assertEqual(counts["newly_in_scope"], 1)   # beta.api.example.com
        self.assertEqual(counts["newly_unknown"], 1)    # apex api.example.com (exact removed)

    def test_large_programs_queue_async_impact(self):
        engine = ScopeIntelligenceEngine(self.db, async_impact_threshold=0)
        program = make_program(self.db, scopes=["a.example.com"])
        engine.process_program(program)
        self._add_asset(program, "a.example.com", SCOPE_IN)
        program["scopes"] = ["b.example.com"]
        summary = engine.process_program(program)
        self.assertEqual(summary["impact"], "QUEUED")
        queued = self.db[SCOPE_IMPACT_REPORTS].find_one({"status": "QUEUED"})
        self.assertIsNotNone(queued)
        processed = impact_mod.run_queued_impacts(self.db, engine.snapshots, differ=diff_snapshots)
        self.assertEqual(processed, 1)
        done = self.db[SCOPE_IMPACT_REPORTS].find_one({"program_id": program["_id"]})
        self.assertEqual(done["status"], "DONE")


class NotificationTests(unittest.TestCase):
    def setUp(self):
        self.db = mongomock.MongoClient().db
        self.engine = ScopeIntelligenceEngine(self.db)

    def _make_events(self):
        program = make_program(self.db, scopes=["api.example.com"])
        self.engine.process_program(program)
        program["scopes"] = ["*.api.example.com"]
        self.engine.process_program(program)

    def test_digest_sent_and_events_marked(self):
        self._make_events()
        with mock.patch("core.notifier.configured_channels", return_value=("telegram",)), \
                mock.patch("core.notifier.send", return_value=True) as send:
            result = notif_mod.flush_notifications(self.db, force=True)
        self.assertGreater(result["events"], 0)
        message = send.call_args[0][1]
        self.assertIn("scope intelligence", message)
        self.assertEqual(self.db[SCOPE_CHANGE_EVENTS].count_documents(
            {"notified": False, "priority": {"$in": notif_mod.eligible_priorities()}}), 0)
        # Second flush: nothing pending (idempotent).
        with mock.patch("core.notifier.configured_channels", return_value=("telegram",)), \
                mock.patch("core.notifier.send", return_value=True):
            again = notif_mod.flush_notifications(self.db, force=True)
        self.assertEqual(again["skipped"], "no pending events")

    def test_failed_delivery_keeps_events_pending(self):
        self._make_events()
        pending_before = self.db[SCOPE_CHANGE_EVENTS].count_documents({"notified": False})
        with mock.patch("core.notifier.configured_channels", return_value=("telegram",)), \
                mock.patch("core.notifier.send", return_value=False):
            result = notif_mod.flush_notifications(self.db, force=True)
        self.assertEqual(result["skipped"], "delivery failed on all channels")
        self.assertEqual(self.db[SCOPE_CHANGE_EVENTS].count_documents({"notified": False}),
                         pending_before)

    def test_priority_floor_respected(self):
        self.assertIn("CRITICAL", notif_mod.eligible_priorities())
        self.assertNotIn("INFO", notif_mod.eligible_priorities())


if __name__ == "__main__":
    unittest.main()
