"""Recommendation engine tests (Module 06) — fixtures only, no network."""

import unittest
from datetime import datetime, timedelta, timezone

import mongomock

from core.program_intelligence.recommendations import generators
from core.program_intelligence.recommendations.deduplication import upsert_recommendation
from core.program_intelligence.recommendations.lifecycle import (
    TransitionError, can_transition, transition,
)
from core.program_intelligence.opportunity_engine import (
    build_context, generate_recommendations, list_recommendations, expire_stale,
)
from core.program_intelligence.models import RECOMMENDATIONS

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
CUTOFF = NOW - timedelta(days=30)

PROGRAM = {
    "_id": "p1", "source": "hackerone", "slug": "acme", "program_name": "Acme",
    "program_url": "https://hackerone.com/acme",
    "scopes": ["*.acme.com"], "outScopes": [],
    "scope_details": {"in": [{"asset_identifier": "*.acme.com", "type": "URL",
                              "eligible_for_bounty": True}], "out": []},
    "asset_types": {"*.acme.com": "URL"},
    "active": True, "first_seen_at": NOW - timedelta(days=400), "last_synced_at": NOW,
    "meta": {"offers_bounties": True, "max_payout": 10000, "submission_state": "open"},
    "conflicts": [],
}


def seeded_db():
    from database import db as dbmod
    dbmod.set_client(mongomock.MongoClient())
    db = dbmod.get_db()
    db["programs"].insert_one(dict(PROGRAM))
    asset = {"asset_type": "SUBDOMAIN", "canonical_value": "app.acme.com",
             "normalized_value": "app.acme.com", "display_value": "app.acme.com",
             "scope_status": "IN_SCOPE", "first_seen": NOW - timedelta(days=2),
             "last_seen": NOW, "status": "ACTIVE", "miss_count": 0, "confidence": 0.9,
             "providers": ["crtsh"], "program_ids": ["p1"], "metadata": {},
             "created_at": NOW - timedelta(days=2), "updated_at": NOW}
    db["assets"].insert_one(asset)
    return db


class GeneratorsTest(unittest.TestCase):
    def test_generators_emit_evidence_and_open_status(self):
        db = seeded_db()
        ctx = build_context(db, PROGRAM, now=NOW)
        all_recs = []
        for generator in generators.GENERATORS:
            all_recs.extend(generator(db, ctx))
        self.assertTrue(all_recs, "expected at least one recommendation from seeded observations")
        for rec in all_recs:
            self.assertEqual(rec["status"], "OPEN")
            self.assertTrue(rec["evidence"], "recommendation without evidence is not allowed")
            for item in rec["evidence"]:
                self.assertTrue(item.get("source"))
                self.assertTrue(item.get("detail"))
            self.assertTrue(rec["dedup_key"])

    def test_every_recommendation_category_constant_valid(self):
        from core.program_intelligence.models import REC_CATEGORIES
        db = seeded_db()
        ctx = build_context(db, PROGRAM, now=NOW)
        for generator in generators.GENERATORS:
            for rec in generator(db, ctx):
                self.assertIn(rec["category"], REC_CATEGORIES)

    def test_generate_recommendations_idempotent(self):
        db = seeded_db()
        first = generate_recommendations(db, PROGRAM, now=NOW)
        second = generate_recommendations(db, PROGRAM, now=NOW)
        self.assertGreaterEqual(first["created"], 1)
        self.assertEqual(second["created"], 0)
        self.assertEqual(db[RECOMMENDATIONS].count_documents({}),
                         first["created"] + second["refreshed"] - second["refreshed"]
                         + db[RECOMMENDATIONS].count_documents({}) - db[RECOMMENDATIONS].count_documents({}))
        self.assertEqual(db[RECOMMENDATIONS].count_documents({}),
                         db[RECOMMENDATIONS].count_documents({"status": "OPEN"}))

    def test_out_of_scope_asset_recommendations_marked_ineligible(self):
        db = seeded_db()
        db["assets"].update_one({}, {"$set": {"scope_status": "OUT_OF_SCOPE"}})
        program = db["programs"].find_one()
        generate_recommendations(db, program, now=NOW)
        for rec in db[RECOMMENDATIONS].find({"category": "NEW_APPLICATION_SURFACE"}):
            self.assertEqual(rec["gate"]["status"], "INELIGIBLE")
            self.assertEqual(rec["priority_score"], 0.0)


class DedupTest(unittest.TestCase):
    def test_upsert_increments_seen_count(self):
        db = seeded_db()
        doc = {"program_id": "p1", "category": "NEW_SCOPE", "title": "t",
               "evidence": [{"source": "s", "detail": "d"}],
               "dedup_key": "abc123", "status": "OPEN", "priority_score": 10.0}
        _, created = upsert_recommendation(db, doc, now=NOW)
        self.assertTrue(created)
        _, created = upsert_recommendation(db, {**doc, "priority_score": 42.0}, now=NOW)
        self.assertFalse(created)
        stored = db[RECOMMENDATIONS].find_one({"dedup_key": "abc123"})
        self.assertEqual(stored["seen_count"], 2)
        self.assertEqual(stored["priority_score"], 42.0)

    def test_upsert_requires_dedup_key(self):
        db = seeded_db()
        with self.assertRaises(ValueError):
            upsert_recommendation(db, {"program_id": "p1", "category": "NEW_SCOPE"}, now=NOW)


class LifecycleTest(unittest.TestCase):
    def test_accept_dismiss_reopen_flow(self):
        db = seeded_db()
        doc = {"program_id": "p1", "category": "NEW_SCOPE", "title": "t",
               "evidence": [{"source": "s", "detail": "d"}],
               "dedup_key": "k1", "status": "OPEN"}
        upsert_recommendation(db, doc, now=NOW)
        rec = db[RECOMMENDATIONS].find_one()
        transition(db, rec["_id"], "ACCEPTED", actor="a", note="looks good", now=NOW)
        self.assertEqual(db[RECOMMENDATIONS].find_one()["status"], "ACCEPTED")
        transition(db, rec["_id"], "DISMISSED", actor="a", now=NOW)
        self.assertEqual(db[RECOMMENDATIONS].find_one()["status"], "DISMISSED")
        with self.assertRaises(TransitionError):
            transition(db, rec["_id"], "CONVERTED_TO_PLAN", actor="a", now=NOW)
        transition(db, rec["_id"], "OPEN", actor="a", note="re-review", now=NOW)
        self.assertEqual(db[RECOMMENDATIONS].find_one()["status"], "OPEN")

    def test_invalid_transition_rejected(self):
        self.assertFalse(can_transition("DISMISSED", "ACCEPTED"))
        self.assertTrue(can_transition("OPEN", "ACCEPTED"))

    def test_expire_stale(self):
        db = seeded_db()
        old = NOW - timedelta(days=10)
        doc = {"program_id": "p1", "category": "NEW_SCOPE", "title": "t",
               "evidence": [{"source": "s", "detail": "d"}],
               "dedup_key": "old1", "status": "OPEN",
               "expires_at": old}
        upsert_recommendation(db, doc, now=NOW - timedelta(days=40))
        expired = expire_stale(db, now=NOW)
        self.assertEqual(expired, 1)
        self.assertEqual(db[RECOMMENDATIONS].find_one({"dedup_key": "old1"})["status"], "EXPIRED")


class ListRecommendationsTest(unittest.TestCase):
    def test_pagination(self):
        db = seeded_db()
        generate_recommendations(db, PROGRAM, now=NOW)
        page = list_recommendations(db, program_id="p1", limit=1, offset=0)
        self.assertEqual(page["limit"], 1)
        self.assertEqual(len(page["items"]), 1)
        self.assertGreaterEqual(page["total"], 1)


if __name__ == "__main__":
    unittest.main()
