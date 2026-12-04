"""Deterministic scoring tests (Module 06)."""

import unittest

import mongomock

from core.program_intelligence.models import PRIORITY_INSUFFICIENT
from core.program_intelligence.priority_scorer import (
    DEFAULT_WEIGHTS, compute_score, compute_program_score, latest_program_score,
)
from core.program_intelligence.scoring.explainability import render_explanation
from core.program_intelligence.scoring.weights import validate_weights, save_weights, load_weights

NOW_BUNDLE = {
    "program_id": "p1",
    "scope": {"authorization": "IN_SCOPE", "authorized": True},
    "signals": {
        "new_assets": ["a1"],
        "new_scope_entries": ["x.acme.com"],
        "authorized_asset_count": 30,
        "api_asset_count": 2,
        "wildcard_count": 1,
        "technology_intelligence": {"potentially_relevant": 1, "confirmed": 0},
        "recent_changes": [{"id": "c1", "type": "POLICY_CHANGED"}],
        "coverage_pct": 0.5,
        "coverage_gap_entries": 3,
        "reward": {"offers_bounties": True, "max_advertised_bounty": 5000},
        "policy": {"offers_bounties": True, "safe_harbor": True, "managed": False,
                   "allows_disclosure": True},
        "freshness": {"age_days": 3, "confidence": 0.9},
    },
    "provenance": {"test": True},
}


class ScoringTest(unittest.TestCase):
    def test_deterministic_same_input_same_output(self):
        first = compute_score(NOW_BUNDLE)
        second = compute_score(NOW_BUNDLE)
        self.assertEqual(first.to_dict(), second.to_dict())

    def test_default_weights_sum_to_100(self):
        self.assertEqual(sum(DEFAULT_WEIGHTS.values()), 100.0)

    def test_full_breakdown_returned(self):
        result = compute_score(NOW_BUNDLE)
        self.assertEqual(len(result.factors), 8)
        for factor in result.factors:
            self.assertGreaterEqual(factor.points, 0.0)
            self.assertLessEqual(factor.points, factor.weight)
        self.assertEqual(result.gate["status"], "ELIGIBLE")

    def test_gate_ineligible_scores_zero(self):
        bundle = {**NOW_BUNDLE, "scope": {"authorization": "OUT_OF_SCOPE",
                                          "authorized": False,
                                          "reason": "entry excluded by program policy"}}
        result = compute_score(bundle)
        self.assertEqual(result.total, 0.0)
        self.assertEqual(result.category, PRIORITY_INSUFFICIENT)
        self.assertEqual(result.gate["status"], "INELIGIBLE")
        self.assertEqual(result.confidence, 0.0)

    def test_gate_unknown_is_ineligible(self):
        bundle = {**NOW_BUNDLE, "scope": {"authorization": "UNKNOWN", "authorized": False}}
        self.assertEqual(compute_score(bundle).gate["status"], "INELIGIBLE")

    def test_missing_data_never_high_score(self):
        bundle = {"program_id": "p2", "scope": {"authorization": "IN_SCOPE", "authorized": True},
                  "signals": {}}
        result = compute_score(bundle)
        self.assertEqual(result.total, 0.0)
        self.assertEqual(result.category, PRIORITY_INSUFFICIENT)
        self.assertEqual(len(result.missing_info), 8)

    def test_half_missing_ceiling(self):
        # 4 of 8 factors present at full strength -> missing fraction 0.5 -> INSUFFICIENT_INTELLIGENCE
        bundle = {"program_id": "p3", "scope": {"authorization": "IN_SCOPE", "authorized": True},
                  "signals": {
                      "reward": {"offers_bounties": True, "max_advertised_bounty": 20000},
                      "policy": {"offers_bounties": True, "safe_harbor": True},
                      "freshness": {"age_days": 1, "confidence": 1.0},
                      "coverage_pct": 0.2, "coverage_gap_entries": 5,
                  }}
        result = compute_score(bundle)
        self.assertEqual(result.category, PRIORITY_INSUFFICIENT)

    def test_stale_data_halves_confidence(self):
        fresh = compute_score(NOW_BUNDLE)
        stale_bundle = {**NOW_BUNDLE,
                        "signals": {**NOW_BUNDLE["signals"],
                                    "freshness": {"age_days": 120, "confidence": 0.9}}}
        stale = compute_score(stale_bundle)
        fresh_f = next(f for f in fresh.factors if f.factor == "freshness_confidence")
        stale_f = next(f for f in stale.factors if f.factor == "freshness_confidence")
        self.assertTrue(stale_f.stale)
        self.assertAlmostEqual(stale_f.confidence, fresh_f.confidence / 2.0, places=3)

    def test_consumed_signal_ids_prevent_double_counting(self):
        with_change = {**NOW_BUNDLE,
                       "signals": {**NOW_BUNDLE["signals"],
                                   "recent_changes": [{"id": "c1", "type": "POLICY_CHANGED"}]}}
        without = {**NOW_BUNDLE,
                   "signals": {**NOW_BUNDLE["signals"],
                               "recent_changes": [{"id": "c1", "type": "POLICY_CHANGED"}],
                               "consumed_signal_ids": ["c1"]}}
        a = compute_score(with_change)
        b = compute_score(without)
        factor_a = next(f for f in a.factors if f.factor == "historical_change")
        factor_b = next(f for f in b.factors if f.factor == "historical_change")
        self.assertGreater(factor_a.points, factor_b.points)
        self.assertEqual(factor_b.points, 0.0)

    def test_explanation_mentions_gate_and_disclaimer(self):
        result = compute_score({**NOW_BUNDLE,
                                "scope": {"authorization": "OUT_OF_SCOPE",
                                          "authorized": False}})
        text = render_explanation({
            "total": result.total, "category": result.category,
            "confidence": result.confidence, "gate": result.gate,
            "factors": [], "increased": [], "decreased": [],
            "missing_info": [],
        })
        self.assertIn("gate", text.lower())
        eligible = render_explanation(compute_score(NOW_BUNDLE).to_dict())
        self.assertIn("NOT a vulnerability probability", eligible)


class WeightsTest(unittest.TestCase):
    def test_validate_rejects_unknown_factor(self):
        with self.assertRaises(ValueError):
            validate_weights({"not_a_factor": 5.0})

    def test_validate_rejects_out_of_range(self):
        with self.assertRaises(ValueError):
            validate_weights({"reward_attractiveness": 500.0})

    def test_validate_rejects_tiny_total(self):
        with self.assertRaises(ValueError):
            validate_weights({key: 0.0 for key in DEFAULT_WEIGHTS})

    def test_persisted_settings_audit(self):
        from database import db as dbmod
        dbmod.set_client(mongomock.MongoClient())
        db = dbmod.get_db()
        from datetime import datetime, timezone
        now = datetime(2026, 12, 1, tzinfo=timezone.utc)
        doc = save_weights(db, {"reward_attractiveness": 12.0}, actor="admin@example.com", now=now)
        self.assertEqual(doc["updated_by"], "admin@example.com")
        self.assertIsNone(doc["previous_weights"])
        doc2 = save_weights(db, {"policy_compatibility": 7.5}, actor="second", now=now)
        self.assertEqual(doc2["previous_weights"]["reward_attractiveness"], 12.0)
        loaded = load_weights(db)
        self.assertEqual(loaded["policy_compatibility"], 7.5)
        self.assertEqual(loaded["reward_attractiveness"], 12.0)

    def test_corrupt_settings_fall_back_to_defaults(self):
        from database import db as dbmod
        dbmod.set_client(mongomock.MongoClient())
        db = dbmod.get_db()
        db["priority_settings"].insert_one({"settings_id": "default",
                                            "weights": {"attack_surface": 10**9}})
        self.assertEqual(load_weights(db), DEFAULT_WEIGHTS)


if __name__ == "__main__":
    unittest.main()
