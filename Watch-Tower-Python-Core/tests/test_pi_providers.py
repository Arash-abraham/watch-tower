"""Tests for the program intelligence providers (Module 06).

All providers read the public dataset interface through mocked fetchers —
never live platforms, never network access.
"""

import unittest
from datetime import datetime, timezone
from unittest import mock

import mongomock

from core.program_intelligence import profile_manager
from core.program_intelligence.providers import SUPPORTED_PROVIDERS, get_provider, ProviderError
from core.program_intelligence.providers.base import UNAVAILABLE

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)

PROGRAM = {
    "_id": "p1",
    "source": "hackerone",
    "slug": "acme",
    "program_name": "Acme",
    "program_url": "https://hackerone.com/acme",
    "scopes": ["*.acme.com"],
    "outScopes": ["blog.acme.com"],
    "scope_details": {
        "in": [{"asset_identifier": "*.acme.com", "type": "URL",
                "eligible_for_bounty": True}],
        "out": [{"asset_identifier": "blog.acme.com", "type": "URL"}],
    },
    "asset_types": {"*.acme.com": "URL", "blog.acme.com": "URL"},
    "active": True,
    "first_seen_at": NOW,
    "last_synced_at": NOW,
    "meta": {"offers_bounties": True, "max_payout": 10000, "submission_state": "open",
             "safe_harbor": True, "managed": False, "allows_disclosure": True},
    "conflicts": [],
}


class ProviderTest(unittest.TestCase):
    def test_all_four_platforms_registered(self):
        self.assertEqual(SUPPORTED_PROVIDERS, ("hackerone", "bugcrowd", "yeswehack", "intigriti"))

    def test_unknown_provider_rejected(self):
        with self.assertRaises(ProviderError):
            get_provider("not-a-platform")

    def test_reward_info_distinguishes_advertised_max(self):
        provider = get_provider("hackerone")
        reward = provider.reward_info(PROGRAM)
        self.assertEqual(reward["max_advertised_bounty"], 10000)
        self.assertTrue(reward["max_is_advertised_not_expected"])
        self.assertEqual(reward["reward_categories"], UNAVAILABLE)  # absent != zero

    def test_policy_info_marks_unavailable_fields(self):
        provider = get_provider("hackerone")
        policy = provider.policy_info(PROGRAM)
        self.assertEqual(policy["rules"], UNAVAILABLE)
        self.assertEqual(policy["testing_restrictions"], UNAVAILABLE)
        self.assertEqual(policy["prohibited_activities"], UNAVAILABLE)
        self.assertTrue(policy["safe_harbor"])

    def test_missing_bounty_not_zero(self):
        program = {**PROGRAM, "meta": {"submission_state": "open"}}
        reward = get_provider("hackerone").reward_info(program)
        self.assertIsNone(reward["max_bounty"])
        self.assertIsNone(reward["min_bounty"])

    def test_status_defaults_open_when_active(self):
        provider = get_provider("bugcrowd")
        status = provider.program_status(PROGRAM)
        self.assertEqual(status["status"], "OPEN")
        self.assertTrue(status["active"])

    def test_detect_changes_first_observation_is_empty(self):
        provider = get_provider("hackerone")
        self.assertEqual(provider.detect_changes(None, PROGRAM, now=NOW), [])

    def test_detect_changes_reward_change(self):
        provider = get_provider("hackerone")
        previous = {"meta": {"offers_bounties": True, "max_payout": 5000, "submission_state": "open"},
                    "active": True}
        current = {"meta": {"offers_bounties": True, "max_payout": 20000, "submission_state": "open"},
                   "active": True}
        changes = provider.detect_changes(previous, current, now=NOW)
        types = {c["change_type"] for c in changes}
        self.assertIn("REWARD_POLICY_CHANGED", types)

    def test_detect_changes_status_change(self):
        provider = get_provider("hackerone")
        previous = {"meta": PROGRAM["meta"], "active": True}
        current = {"meta": PROGRAM["meta"], "active": False}
        changes = provider.detect_changes(previous, current, now=NOW)
        types = {c["change_type"] for c in changes}
        self.assertIn("PROGRAM_STATUS_CHANGED", types)

    def test_fetch_programs_uses_mocked_source(self):
        provider = get_provider("hackerone")
        with mock.patch("core.sources.fetch_source", return_value=[{"handle": "acme"}]) as fetch:
            items = provider.fetch_programs()
        fetch.assert_called_once()
        self.assertEqual(items, [{"handle": "acme"}])

    def test_fetch_failure_wrapped(self):
        provider = get_provider("yeswehack")
        with mock.patch("core.sources.fetch_source", side_effect=RuntimeError("boom")):
            with self.assertRaises(ProviderError):
                provider.fetch_programs()


class ProfileManagerTest(unittest.TestCase):
    def setUp(self):
        from database import db as dbmod
        dbmod.set_client(mongomock.MongoClient())
        self.db = dbmod.get_db()
        self.db["programs"].insert_one(dict(PROGRAM))

    def test_sync_creates_profile(self):
        result = profile_manager.sync_program_profile(self.db, self.db["programs"].find_one(), now=NOW)
        self.assertTrue(result["created"])
        profile = self.db["program_intelligence_profiles"].find_one({"program_id": "p1"})
        self.assertEqual(profile["program_name"], "Acme")
        self.assertEqual(profile["max_bounty"], 10000)
        self.assertEqual(profile["provenance"]["source"], "hackerone public dataset")
        events = list(self.db["program_intelligence_events"].find({"event_type": "PROGRAM_PROFILE_CREATED"}))
        self.assertEqual(len(events), 1)

    def test_sync_idempotent_without_changes(self):
        profile_manager.sync_program_profile(self.db, self.db["programs"].find_one(), now=NOW)
        result = profile_manager.sync_program_profile(self.db, self.db["programs"].find_one(), now=NOW)
        self.assertFalse(result["created"])
        self.assertEqual(result["changes"], [])

    def test_reward_change_recorded(self):
        profile_manager.sync_program_profile(self.db, self.db["programs"].find_one(), now=NOW)
        updated = dict(PROGRAM)
        updated["meta"] = {**PROGRAM["meta"], "max_payout": 30000}
        self.db["programs"].update_one({"_id": "p1"}, {"$set": updated})
        result = profile_manager.sync_program_profile(self.db, self.db["programs"].find_one(), now=NOW)
        types = [c["change_type"] for c in result["changes"]]
        self.assertIn("REWARD_POLICY_CHANGED", types)
        self.assertEqual(self.db["program_reward_history"].count_documents({}), 1)
        self.assertGreaterEqual(
            self.db["program_intelligence_events"].count_documents({"event_type": "PROGRAM_REWARD_CHANGED"}), 1)


if __name__ == "__main__":
    unittest.main()
