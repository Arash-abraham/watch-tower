"""Tests for the Smart Change Detection & Risk Prioritization Engine (Module 04)."""

import unittest
from datetime import datetime, timedelta

import mongomock

from core.intelligence import semantic
from core.intelligence.adapters import (
    AssetEventsAdapter, PlatformChangesAdapter, ScopeEventsAdapter,
    TechnologyEventsAdapter, default_adapters,
)
from core.intelligence.correlator import Correlator, correlation_key
from core.intelligence.engine import SmartIntelligenceEngine
from core.intelligence.feedback import (
    FeedbackError, MUTE_THRESHOLD, get_preferences, record_feedback,
    set_preferences,
)
from core.intelligence.impact import analyze_impact
from core.intelligence.incidents import IncidentManager, TransitionError
from core.intelligence.ingestion import IngestionEngine
from core.intelligence.models import (
    CATEGORY_ASSET_DISCOVERY, CATEGORY_DNS_CHANGE, CATEGORY_MULTI_SIGNAL,
    CATEGORY_PROVIDER_HEALTH, CATEGORY_SCOPE_CHANGE,
    CATEGORY_TECHNOLOGY_CHANGE, INCIDENT_ACKNOWLEDGED, INCIDENT_DISMISSED,
    INCIDENT_OPEN, INCIDENT_REOPENED, INCIDENT_RESOLVED,
    SCORING_MODEL_VERSION, STATUS_DEAD_LETTER, make_event, score_to_priority,
    validate_event,
)
from core.intelligence.notifications import send_digest
from core.intelligence.priority import DEFAULT_WEIGHTS, load_weights, score_incident
from core.intelligence.recommendations import recommend
from core.intelligence.store import (
    INTEL_AUDIT_LOGS, INTEL_EVENTS, INTEL_FEEDBACK, INTEL_INCIDENTS,
    INTEL_PREFERENCES, INTEL_SCORES, INTEL_STATE,
)
from core.intelligence.summaries import daily_summary, render_digest

NOW = datetime(2026, 12, 3, 12, 0, 0)


def make_db():
    return mongomock.MongoClient().db


def seed_asset_event(db, *, event_type="ASSET_DISCOVERED", asset_id="a1",
                     program_id="p1", ts=NOW, confidence=0.8, new=None,
                     previous=None, metadata=None):
    return db["asset_events"].insert_one({
        "event_type": event_type, "asset_id": asset_id, "program_id": program_id,
        "previous_value": previous, "new_value": new or {"value": "api.example.com"},
        "source": "crtsh", "confidence": confidence,
        "metadata": metadata or {"scope_status": "IN_SCOPE"},
        "timestamp": ts, "notification_pending": True,
    }).inserted_id


def seed_scope_event(db, *, event_type="SCOPE_EXPANDED", impact="EXPANSION",
                     program_id="p1", ts=NOW, confidence="HIGH"):
    return db["scope_change_events"].insert_one({
        "program_id": program_id, "source": "hackerone", "slug": "acme",
        "program_name": "Acme", "event_type": event_type, "impact": impact,
        "confidence": confidence, "priority": "HIGH", "priority_score": 60,
        "priority_factors": [], "detail": {"kind": "wildcard_broadened"},
        "old_version": 1, "new_version": 2, "detected_at": ts, "notified": False,
    }).inserted_id


def seed_tech_event(db, *, event_type="TECHNOLOGY_VERSION_CHANGED",
                    asset_id="a1", program_id="p1", ts=NOW, old=None, new=None,
                    detail=None):
    return db["technology_events"].insert_one({
        "event_type": event_type, "asset_id": asset_id, "program_id": program_id,
        "technology": "nginx", "hostname": "api.example.com",
        "old": old if old is not None else {"version": "1.18.0"},
        "new": new if new is not None else {"version": "1.25.3"},
        "detail": detail or {}, "provider": "http-headers", "priority": "HIGH",
        "notified": False, "created_at": ts,
    }).inserted_id


def seed_platform_change(db, *, change_type="program_added", ts=NOW):
    return db["changes"].insert_one({
        "source": "hackerone", "slug": "acme", "program_name": "Acme",
        "type": change_type, "scope": None, "target": "https://acme.example",
        "asset_type": None, "detected_at": ts, "notified": False,
    }).inserted_id


# ---------------------------------------------------------------------------
# canonical model
# ---------------------------------------------------------------------------
class CanonicalModelTests(unittest.TestCase):
    def test_make_event_valid(self):
        event = make_event(
            event_type="ASSET_DISCOVERED", event_category=CATEGORY_ASSET_DISCOVERY,
            source_module="asset_intelligence", source_collection="asset_events",
            source_id="x", occurred_at=NOW, confidence=0.8)
        self.assertEqual(validate_event(event), [])
        self.assertTrue(event["deduplication_key"])

    def test_validation_catches_problems(self):
        event = make_event(
            event_type="X", event_category=CATEGORY_ASSET_DISCOVERY,
            source_module="asset_intelligence", source_collection="c",
            source_id=1, occurred_at=NOW)
        event["confidence"] = 7.0
        event["source_module"] = "bogus"
        problems = validate_event(event)
        self.assertTrue(any("confidence" in p for p in problems))
        self.assertTrue(any("source_module" in p for p in problems))

    def test_dedup_key_stable_and_sensitive(self):
        a = make_event(event_type="T", event_category=CATEGORY_DNS_CHANGE,
                       source_module="asset_intelligence", source_collection="c",
                       source_id=1, occurred_at=NOW, new_value={"v": 1})
        b = make_event(event_type="T", event_category=CATEGORY_DNS_CHANGE,
                       source_module="asset_intelligence", source_collection="c",
                       source_id=2, occurred_at=NOW + timedelta(hours=1),
                       new_value={"v": 1})
        c = make_event(event_type="T", event_category=CATEGORY_DNS_CHANGE,
                       source_module="asset_intelligence", source_collection="c",
                       source_id=3, occurred_at=NOW, new_value={"v": 2})
        self.assertEqual(a["deduplication_key"], b["deduplication_key"])
        self.assertNotEqual(a["deduplication_key"], c["deduplication_key"])

    def test_priority_bands(self):
        self.assertEqual(score_to_priority(85), "CRITICAL")
        self.assertEqual(score_to_priority(60), "HIGH")
        self.assertEqual(score_to_priority(45), "MEDIUM")
        self.assertEqual(score_to_priority(25), "LOW")
        self.assertEqual(score_to_priority(5), "INFO")


# ---------------------------------------------------------------------------
# adapters
# ---------------------------------------------------------------------------
class AdapterTests(unittest.TestCase):
    def test_asset_adapter_maps_categories_and_confidence(self):
        db = make_db()
        seed_asset_event(db, event_type="DNS_RECORD_CHANGED", confidence=0.65)
        raw = db["asset_events"].find_one({})
        event = AssetEventsAdapter().normalize(raw)
        self.assertEqual(event["event_category"], CATEGORY_DNS_CHANGE)
        self.assertAlmostEqual(event["confidence"], 0.65)
        self.assertEqual(event["scope_status_at_event"], "IN_SCOPE")
        self.assertEqual(event["source_collection"], "asset_events")

    def test_scope_adapter_maps_confidence_words_and_health(self):
        db = make_db()
        seed_scope_event(db)
        event = ScopeEventsAdapter().normalize(db["scope_change_events"].find_one({}))
        self.assertEqual(event["event_category"], CATEGORY_SCOPE_CHANGE)
        self.assertAlmostEqual(event["confidence"], 0.9)
        self.assertEqual(event["evidence"]["impact"], "EXPANSION")

        seed_scope_event(db, event_type="SCOPE_COLLECTION_FAILED", impact="NEUTRAL")
        raw = db["scope_change_events"].find_one({"event_type": "SCOPE_COLLECTION_FAILED"})
        health = ScopeEventsAdapter().normalize(raw)
        self.assertEqual(health["event_category"], CATEGORY_PROVIDER_HEALTH)

    def test_technology_adapter_exposure_hint(self):
        db = make_db()
        seed_tech_event(db, detail={"labels": ["END_OF_LIFE"]})
        event = TechnologyEventsAdapter().normalize(db["technology_events"].find_one({}))
        self.assertEqual(event["event_category"], "TECHNOLOGY_EXPOSURE")

    def test_platform_adapter_skips_legacy_scope_rows(self):
        db = make_db()
        db["changes"].insert_one({"type": "scope_added", "detected_at": NOW,
                                  "slug": "acme", "source": "hackerone"})
        raw = db["changes"].find_one({})
        self.assertIsNone(PlatformChangesAdapter().normalize(raw))

    def test_adapter_raises_on_missing_timestamp(self):
        raw = {"_id": 1, "event_type": "ASSET_DISCOVERED"}
        with self.assertRaises(ValueError):
            AssetEventsAdapter().normalize(raw)


# ---------------------------------------------------------------------------
# ingestion
# ---------------------------------------------------------------------------
class IngestionTests(unittest.TestCase):
    def test_ingest_all_sources(self):
        db = make_db()
        seed_asset_event(db)
        seed_scope_event(db)
        seed_tech_event(db)
        seed_platform_change(db)
        summary = IngestionEngine(db).run(NOW)
        self.assertEqual(summary["ingested"], 4)
        self.assertEqual(summary["dead_letters"], 0)
        self.assertEqual(db[INTEL_EVENTS].count_documents({}), 4)

    def test_ingestion_is_idempotent(self):
        db = make_db()
        seed_asset_event(db)
        engine = IngestionEngine(db)
        engine.run(NOW)
        second = engine.run(NOW)
        self.assertEqual(second["ingested"], 0)
        self.assertEqual(db[INTEL_EVENTS].count_documents({}), 1)

    def test_malformed_document_becomes_dead_letter(self):
        db = make_db()
        db["asset_events"].insert_one({"event_type": "ASSET_DISCOVERED",
                                       "timestamp": "not-a-datetime"})
        summary = IngestionEngine(db).run(NOW)
        self.assertEqual(summary["dead_letters"], 1)
        dead = db[INTEL_EVENTS].find_one({"processing_status": STATUS_DEAD_LETTER})
        self.assertIsNotNone(dead)
        self.assertIn("timestamp", dead["error"])

    def test_malformed_does_not_stop_valid_events(self):
        db = make_db()
        db["asset_events"].insert_one({"event_type": "ASSET_DISCOVERED",
                                       "timestamp": None})
        seed_asset_event(db)
        summary = IngestionEngine(db).run(NOW)
        self.assertEqual(summary["ingested"], 1)
        self.assertEqual(summary["dead_letters"], 1)

    def test_duplicate_merges_inside_window(self):
        db = make_db()
        seed_asset_event(db, ts=NOW, new={"value": "x"}, metadata={})
        seed_asset_event(db, ts=NOW + timedelta(hours=2), new={"value": "x"},
                         metadata={})
        summary = IngestionEngine(db, dedup_window_hours=24).run(NOW)
        self.assertEqual(summary["ingested"], 1)
        self.assertEqual(summary["merged"], 1)
        event = db[INTEL_EVENTS].find_one({"processing_status": {"$ne": STATUS_DEAD_LETTER}})
        self.assertEqual(event["occurrences"], 2)
        self.assertEqual(len(event["merged_source_ids"]), 1)  # provenance preserved

    def test_recurrence_outside_window_is_new_logical_event(self):
        db = make_db()
        seed_asset_event(db, ts=NOW, new={"value": "x"}, metadata={})
        seed_asset_event(db, ts=NOW + timedelta(days=3), new={"value": "x"},
                         metadata={})
        summary = IngestionEngine(db, dedup_window_hours=24).run(NOW)
        self.assertEqual(summary["ingested"], 2)
        self.assertEqual(summary["merged"], 0)

    def test_adapter_failure_is_isolated(self):
        class Broken(AssetEventsAdapter):
            source_collection = "asset_events_broken"

            def fetch(self, db, since):  # noqa: ARG002
                raise RuntimeError("boom")

        db = make_db()
        seed_scope_event(db)
        engine = IngestionEngine(db, adapters=[Broken(), ScopeEventsAdapter()])
        summary = engine.run(NOW)
        self.assertEqual(summary["adapter_errors"], 1)
        self.assertEqual(summary["ingested"], 1)

    def test_cursor_advances(self):
        db = make_db()
        seed_asset_event(db, ts=NOW)
        engine = IngestionEngine(db)
        engine.run(NOW)
        cursors = (db[INTEL_STATE].find_one({"_id": "intelligence_cursors"})
                   or {}).get("cursors") or {}
        self.assertEqual(cursors.get("asset_events"), NOW)


# ---------------------------------------------------------------------------
# semantic noise
# ---------------------------------------------------------------------------
class SemanticTests(unittest.TestCase):
    def _event(self, **overrides):
        base = make_event(
            event_type="DNS_RECORD_CHANGED", event_category=CATEGORY_DNS_CHANGE,
            source_module="asset_intelligence", source_collection="asset_events",
            source_id=1, occurred_at=NOW)
        base.update(overrides)
        return base

    def test_provider_failure_is_noise(self):
        noise, reason = semantic.classify_noise(
            self._event(event_type="TECHNOLOGY_PROVIDER_FAILED"))
        self.assertTrue(noise)
        self.assertIn("provider_failure", reason)

    def test_collection_failed_is_noise(self):
        noise, _ = semantic.classify_noise(
            self._event(event_type="SCOPE_COLLECTION_FAILED"))
        self.assertTrue(noise)

    def test_small_confidence_drift_is_noise(self):
        noise, reason = semantic.classify_noise(self._event(
            event_type="TECHNOLOGY_CONFIDENCE_CHANGED",
            previous_value={"confidence": 0.80}, new_value={"confidence": 0.85}))
        self.assertTrue(noise)
        self.assertEqual(reason, "confidence_drift_below_threshold")

    def test_large_confidence_drift_is_signal(self):
        noise, _ = semantic.classify_noise(self._event(
            event_type="TECHNOLOGY_CONFIDENCE_CHANGED",
            previous_value={"confidence": 0.9}, new_value={"confidence": 0.3}))
        self.assertFalse(noise)

    def test_formatting_only_change_is_noise(self):
        noise, reason = semantic.classify_noise(self._event(
            previous_value={"value": "API.Example.COM."},
            new_value={"value": "api.example.com"}))
        self.assertTrue(noise)
        self.assertEqual(reason, "formatting_only_change")

    def test_real_change_is_signal(self):
        noise, _ = semantic.classify_noise(self._event(
            previous_value={"value": "1.2.3.4"}, new_value={"value": "5.6.7.8"}))
        self.assertFalse(noise)


# ---------------------------------------------------------------------------
# correlation
# ---------------------------------------------------------------------------
class CorrelationTests(unittest.TestCase):
    def _ingest(self, db):
        IngestionEngine(db).run(NOW)

    def test_same_asset_events_group_together(self):
        db = make_db()
        seed_asset_event(db, event_type="DNS_RECORD_CHANGED",
                         new={"value": "1.1.1.1"}, metadata={})
        seed_tech_event(db, ts=NOW + timedelta(hours=1))
        self._ingest(db)
        groups = Correlator(db).build_groups(now=NOW)
        self.assertEqual(len(groups), 1)
        group = groups[0]
        self.assertEqual(group["correlation_key"], "asset:a1")
        self.assertEqual(group["category"], CATEGORY_MULTI_SIGNAL)
        self.assertTrue(any(e["dimension"] == "multi_signal" for e in group["evidence"]))

    def test_unrelated_assets_stay_separate(self):
        db = make_db()
        seed_asset_event(db, asset_id="a1", metadata={})
        seed_asset_event(db, asset_id="a2", new={"value": "other.example.com"},
                         metadata={})
        self._ingest(db)
        groups = Correlator(db).build_groups(now=NOW)
        self.assertEqual(len(groups), 2)

    def test_program_level_events_group_by_program(self):
        db = make_db()
        seed_scope_event(db)
        self._ingest(db)
        groups = Correlator(db).build_groups(now=NOW)
        self.assertEqual(groups[0]["correlation_key"], "program:p1")

    def test_temporal_window_splits_groups(self):
        db = make_db()
        seed_asset_event(db, ts=NOW, metadata={})
        seed_asset_event(db, event_type="DNS_RECORD_CHANGED",
                         ts=NOW + timedelta(days=10),
                         new={"value": "1.1.1.1"}, metadata={})
        self._ingest(db)
        groups = Correlator(db, window_hours=48).build_groups(now=NOW)
        self.assertEqual(len(groups), 2)

    def test_relationship_correlation_merges_linked_assets(self):
        db = make_db()
        seed_asset_event(db, asset_id="a1", metadata={})
        seed_asset_event(db, asset_id="a2", new={"value": "cdn.example.com"},
                         metadata={})
        db["asset_relationships"].insert_one(
            {"source_asset_id": "a1", "target_asset_id": "a2",
             "relationship_type": "CNAME"})
        self._ingest(db)
        groups = Correlator(db, use_relationships=True).build_groups(now=NOW)
        self.assertEqual(len(groups), 1)
        self.assertEqual(sorted(groups[0]["asset_ids"]), ["a1", "a2"])

    def test_noise_events_never_correlate(self):
        db = make_db()
        seed_tech_event(db, event_type="TECHNOLOGY_PROVIDER_FAILED",
                        old=None, new=None)
        self._ingest(db)
        self.assertEqual(Correlator(db).build_groups(now=NOW), [])


# ---------------------------------------------------------------------------
# impact + priority
# ---------------------------------------------------------------------------
class PriorityTests(unittest.TestCase):
    def _events(self):
        db = make_db()
        seed_asset_event(db)
        seed_scope_event(db)
        seed_tech_event(db)
        IngestionEngine(db).run(NOW)
        return list(db[INTEL_EVENTS].find({"noise": {"$ne": True}}))

    def test_score_is_explainable_and_bounded(self):
        scoring = score_incident(self._events(), now=NOW)
        self.assertLessEqual(scoring["score"], 100)
        self.assertEqual(scoring["model_version"], SCORING_MODEL_VERSION)
        self.assertEqual(len(scoring["factors"]), len(DEFAULT_WEIGHTS))
        total = round(sum(f["points"] for f in scoring["factors"]), 2)
        self.assertEqual(min(100.0, total), scoring["score"])
        self.assertIn("not", scoring["disclaimer"].lower())

    def test_score_is_reproducible(self):
        events = self._events()
        a = score_incident(events, now=NOW)
        b = score_incident(events, now=NOW)
        self.assertEqual(a["score"], b["score"])
        self.assertEqual(a["factors"], b["factors"])

    def test_unknown_scope_is_cautious(self):
        high = make_event(event_type="ASSET_DISCOVERED",
                          event_category=CATEGORY_ASSET_DISCOVERY,
                          source_module="asset_intelligence",
                          source_collection="c", source_id=1, occurred_at=NOW,
                          scope_status_at_event="IN_SCOPE", confidence=0.8)
        unknown = dict(high, scope_status_at_event=None)
        s_in = score_incident([high], now=NOW)["score"]
        s_unknown = score_incident([unknown], now=NOW)["score"]
        self.assertGreater(s_in, s_unknown)

    def test_duplicates_do_not_inflate_score(self):
        event = make_event(event_type="ASSET_DISCOVERED",
                           event_category=CATEGORY_ASSET_DISCOVERY,
                           source_module="asset_intelligence",
                           source_collection="c", source_id=1, occurred_at=NOW,
                           scope_status_at_event="IN_SCOPE", confidence=0.8)
        single = dict(event, occurrences=1)
        merged = dict(event, occurrences=50)  # dedup-merged recurrences
        self.assertEqual(score_incident([single], now=NOW)["score"],
                         score_incident([merged], now=NOW)["score"])

    def test_missing_evidence_contributes_zero(self):
        scoring = score_incident([], now=NOW)
        self.assertEqual(scoring["score"], 0.0)

    def test_weights_configurable(self):
        weights = load_weights({"scope_expansion": 50, "bogus": 9})
        self.assertEqual(weights["scope_expansion"], 50)
        self.assertNotIn("bogus", weights)

    def test_impact_counts_unique_assets(self):
        events = [
            make_event(event_type="DNS_RECORD_CHANGED",
                       event_category=CATEGORY_DNS_CHANGE,
                       source_module="asset_intelligence", source_collection="c",
                       source_id=i, occurred_at=NOW, asset_id="a1")
            for i in range(3)
        ]
        impact = analyze_impact(events)
        self.assertEqual(impact["affected_assets"], 1)
        self.assertEqual(impact["infrastructure"]["changes"], 3)


# ---------------------------------------------------------------------------
# incidents
# ---------------------------------------------------------------------------
class IncidentTests(unittest.TestCase):
    def _engine(self, db, **kwargs):
        return SmartIntelligenceEngine(db, use_relationships=False, **kwargs)

    def test_cycle_creates_incident(self):
        db = make_db()
        seed_asset_event(db)
        seed_tech_event(db, ts=NOW + timedelta(minutes=30))
        summary = self._engine(db).run_cycle(NOW)
        self.assertEqual(summary["incidents"]["created"], 1)
        incident = db[INTEL_INCIDENTS].find_one({})
        self.assertEqual(incident["status"], INCIDENT_OPEN)
        self.assertEqual(incident["event_count"], 2)
        self.assertTrue(incident["score_explanation"]["factors"])
        self.assertEqual(db[INTEL_SCORES].count_documents({}), 1)
        event = db[INTEL_EVENTS].find_one({"event_type": "ASSET_DISCOVERED"})
        self.assertEqual(event["incident_id"], incident["_id"])

    def test_new_events_attach_to_active_incident(self):
        db = make_db()
        engine = self._engine(db)
        seed_asset_event(db)
        engine.run_cycle(NOW)
        seed_tech_event(db, ts=NOW + timedelta(hours=1))
        summary = engine.run_cycle(NOW + timedelta(hours=1))
        self.assertEqual(summary["incidents"]["updated"], 1)
        self.assertEqual(db[INTEL_INCIDENTS].count_documents({}), 1)
        incident = db[INTEL_INCIDENTS].find_one({})
        self.assertEqual(incident["event_count"], 2)
        self.assertFalse(incident["notified"])

    def test_resolved_incident_reopens_on_new_evidence(self):
        db = make_db()
        engine = self._engine(db)
        seed_asset_event(db)
        engine.run_cycle(NOW)
        incident = db[INTEL_INCIDENTS].find_one({})
        manager = IncidentManager(db)
        manager.transition(incident["_id"], INCIDENT_RESOLVED, actor="alice")
        seed_tech_event(db, ts=NOW + timedelta(hours=2))
        summary = engine.run_cycle(NOW + timedelta(hours=2))
        self.assertEqual(summary["incidents"]["reopened"], 1)
        updated = db[INTEL_INCIDENTS].find_one({})
        self.assertEqual(updated["status"], INCIDENT_REOPENED)
        audits = list(db[INTEL_AUDIT_LOGS].find({"action": "reopen"}))
        self.assertEqual(len(audits), 1)

    def test_lifecycle_transitions_and_audit(self):
        db = make_db()
        seed_asset_event(db)
        self._engine(db).run_cycle(NOW)
        incident = db[INTEL_INCIDENTS].find_one({})
        manager = IncidentManager(db)
        manager.transition(incident["_id"], INCIDENT_ACKNOWLEDGED, actor="alice")
        manager.assign(incident["_id"], "bob", actor="alice")
        manager.add_note(incident["_id"], "looking into it", actor="bob")
        manager.transition(incident["_id"], INCIDENT_RESOLVED, actor="bob",
                           note="done")
        final = db[INTEL_INCIDENTS].find_one({})
        self.assertEqual(final["status"], INCIDENT_RESOLVED)
        self.assertEqual(final["assigned_to"], "bob")
        self.assertEqual(len(final["notes"]), 1)
        statuses = [h["status"] for h in final["status_history"]]
        self.assertEqual(statuses, [INCIDENT_OPEN, INCIDENT_ACKNOWLEDGED,
                                    INCIDENT_RESOLVED])
        self.assertGreaterEqual(db[INTEL_AUDIT_LOGS].count_documents({}), 4)

    def test_invalid_transition_rejected(self):
        db = make_db()
        seed_asset_event(db)
        self._engine(db).run_cycle(NOW)
        incident = db[INTEL_INCIDENTS].find_one({})
        with self.assertRaises(TransitionError):
            IncidentManager(db).transition(incident["_id"], INCIDENT_REOPENED,
                                           actor="alice")

    def test_dismiss_preserves_source_events(self):
        db = make_db()
        seed_asset_event(db)
        self._engine(db).run_cycle(NOW)
        incident = db[INTEL_INCIDENTS].find_one({})
        IncidentManager(db).transition(incident["_id"], INCIDENT_DISMISSED,
                                       actor="alice")
        self.assertEqual(db["asset_events"].count_documents({}), 1)
        self.assertEqual(db[INTEL_EVENTS].count_documents(
            {"processing_status": {"$ne": STATUS_DEAD_LETTER}}), 1)

    def test_detach_event_rescores_and_audits(self):
        db = make_db()
        seed_asset_event(db)
        seed_tech_event(db, ts=NOW + timedelta(minutes=5))
        self._engine(db).run_cycle(NOW)
        incident = db[INTEL_INCIDENTS].find_one({})
        before = incident["priority_score"]
        tech_event = db[INTEL_EVENTS].find_one(
            {"event_type": "TECHNOLOGY_VERSION_CHANGED"})
        IncidentManager(db).detach_event(incident["_id"], tech_event["_id"],
                                         actor="alice", reason="unrelated")
        after = db[INTEL_INCIDENTS].find_one({})
        self.assertEqual(after["event_count"], 1)
        self.assertLess(after["priority_score"], before)
        detached = db[INTEL_EVENTS].find_one({"_id": tech_event["_id"]})
        self.assertIsNone(detached["incident_id"])
        self.assertEqual(db[INTEL_AUDIT_LOGS].count_documents(
            {"action": "detach_event"}), 1)


# ---------------------------------------------------------------------------
# recommendations
# ---------------------------------------------------------------------------
class RecommendationTests(unittest.TestCase):
    def test_out_of_scope_gets_passive_only_note(self):
        incident = {"categories": [CATEGORY_ASSET_DISCOVERY],
                    "impact": {"assets": {"scope_statuses_observed": ["OUT_OF_SCOPE"]}}}
        steps = recommend(incident)
        note = next(s for s in steps if s["kind"] == "authorization_note")
        self.assertIn("passive review only", note["text"])

    def test_unknown_scope_is_cautious(self):
        incident = {"categories": [CATEGORY_TECHNOLOGY_CHANGE], "impact": {}}
        steps = recommend(incident)
        note = next(s for s in steps if s["kind"] == "authorization_note")
        self.assertIn("UNKNOWN", note["text"])

    def test_exposure_recommendation_never_claims_vulnerability(self):
        incident = {"categories": ["TECHNOLOGY_EXPOSURE"], "impact": {}}
        text = " ".join(s["text"] for s in recommend(incident))
        self.assertIn("review lead", text)
        disclaimer = next(s for s in recommend(incident) if s["kind"] == "disclaimer")
        self.assertIn("No recommendation implies a vulnerability", disclaimer["text"])


# ---------------------------------------------------------------------------
# feedback
# ---------------------------------------------------------------------------
class FeedbackTests(unittest.TestCase):
    def _incident(self, db):
        seed_asset_event(db)
        SmartIntelligenceEngine(db, use_relationships=False).run_cycle(NOW)
        return db[INTEL_INCIDENTS].find_one({})

    def test_record_feedback(self):
        db = make_db()
        incident = self._incident(db)
        doc = record_feedback(db, incident_id=incident["_id"], user_id="u1",
                              feedback_type="USEFUL", comment="good catch")
        self.assertEqual(doc["incident_category"], incident["category"])
        self.assertEqual(db[INTEL_FEEDBACK].count_documents({}), 1)

    def test_unknown_type_rejected(self):
        db = make_db()
        incident = self._incident(db)
        with self.assertRaises(FeedbackError):
            record_feedback(db, incident_id=incident["_id"], user_id="u1",
                            feedback_type="MEH")

    def test_negative_feedback_creates_reversible_mute(self):
        db = make_db()
        incident = self._incident(db)
        for _ in range(MUTE_THRESHOLD):
            record_feedback(db, incident_id=incident["_id"], user_id="u1",
                            feedback_type="NOT_USEFUL")
        prefs = get_preferences(db, "u1")
        self.assertEqual(len(prefs["mutes"]), 1)
        mute_key = next(iter(prefs["mutes"]))
        self.assertTrue(prefs["mutes"][mute_key]["auto"])
        # reversible:
        cleared = set_preferences(db, "u1", clear_mutes=[mute_key])
        self.assertEqual(cleared["mutes"], {})

    def test_feedback_never_changes_global_scoring(self):
        db = make_db()
        incident = self._incident(db)
        before = incident["priority_score"]
        for _ in range(MUTE_THRESHOLD):
            record_feedback(db, incident_id=incident["_id"], user_id="u1",
                            feedback_type="FALSE_POSITIVE")
        after = db[INTEL_INCIDENTS].find_one({})["priority_score"]
        self.assertEqual(before, after)


# ---------------------------------------------------------------------------
# summaries + notifications
# ---------------------------------------------------------------------------
class DigestTests(unittest.TestCase):
    class FakeNotifier:
        def __init__(self, channels=("telegram",), ok=True):
            self.channels = channels
            self.ok = ok
            self.messages = []

        def configured_channels(self):
            return self.channels

        def send(self, channel, text):
            self.messages.append((channel, text))
            return self.ok

    def _seed_incident(self, db):
        seed_asset_event(db)
        seed_scope_event(db)
        seed_tech_event(db)
        SmartIntelligenceEngine(db, use_relationships=False).run_cycle(NOW)

    def test_daily_summary_references_incidents(self):
        db = make_db()
        self._seed_incident(db)
        summary = daily_summary(db, now=NOW + timedelta(hours=1))
        self.assertGreaterEqual(summary["incidents"], 1)
        self.assertTrue(summary["incident_ids"])
        text = render_digest(summary)
        self.assertIn("incident", text)
        self.assertIn("confirmed vulnerability", text)

    def test_digest_respects_priority_floor_and_marks_notified(self):
        db = make_db()
        self._seed_incident(db)
        notifier = self.FakeNotifier()
        result = send_digest(db, notifier=notifier, min_priority="INFO",
                             cooldown_seconds=0, now=NOW)
        self.assertGreaterEqual(result["sent"], 1)
        self.assertEqual(db[INTEL_INCIDENTS].count_documents(
            {"notified": True}), result["sent"])
        # second run: nothing new to say
        again = send_digest(db, notifier=notifier, min_priority="INFO",
                            cooldown_seconds=0, now=NOW + timedelta(hours=1))
        self.assertEqual(again["sent"], 0)

    def test_digest_cooldown(self):
        db = make_db()
        self._seed_incident(db)
        notifier = self.FakeNotifier()
        send_digest(db, notifier=notifier, min_priority="INFO",
                    cooldown_seconds=900, now=NOW)
        result = send_digest(db, notifier=notifier, min_priority="INFO",
                             cooldown_seconds=900, now=NOW + timedelta(seconds=60))
        self.assertEqual(result.get("skipped"), "cooldown")

    def test_delivery_failure_keeps_incidents_unnotified(self):
        db = make_db()
        self._seed_incident(db)
        notifier = self.FakeNotifier(ok=False)
        result = send_digest(db, notifier=notifier, min_priority="INFO",
                             cooldown_seconds=0, now=NOW)
        self.assertEqual(result.get("skipped"), "delivery_failed")
        self.assertEqual(db[INTEL_INCIDENTS].count_documents({"notified": True}), 0)


# ---------------------------------------------------------------------------
# engine statistics / misc
# ---------------------------------------------------------------------------
class EngineTests(unittest.TestCase):
    def test_statistics(self):
        db = make_db()
        seed_asset_event(db)
        seed_tech_event(db, event_type="TECHNOLOGY_PROVIDER_FAILED",
                        old=None, new=None)
        engine = SmartIntelligenceEngine(db, use_relationships=False)
        engine.run_cycle(NOW)
        stats = engine.statistics()
        self.assertEqual(stats["events_total"], 2)
        self.assertEqual(stats["events_noise"], 1)
        self.assertEqual(stats["incidents_total"], 1)
        self.assertIn(INCIDENT_OPEN, stats["incidents_by_status"])

    def test_default_adapters_cover_four_sources(self):
        modules = {a.get_source_module() for a in default_adapters()}
        self.assertEqual(modules, {"asset_intelligence", "scope_intelligence",
                                   "technology_intelligence", "platform"})

    def test_correlation_key_fallbacks(self):
        self.assertEqual(correlation_key({"asset_id": "a"}), "asset:a")
        self.assertEqual(correlation_key({"program_id": "p"}), "program:p")
        self.assertTrue(correlation_key({"event_type": "X"}).startswith("type:"))


if __name__ == "__main__":
    unittest.main()
