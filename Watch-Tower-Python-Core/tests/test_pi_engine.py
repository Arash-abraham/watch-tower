"""End-to-end engine tests (Module 06) with mongomock — never live platforms."""

import unittest
from datetime import datetime, timedelta, timezone

import mongomock

from core.program_intelligence import advisory_service, engine, strategy_planner
from core.program_intelligence.comparison_engine import compare_programs
from core.program_intelligence.coverage_analyzer import analyze_coverage
from core.program_intelligence.models import ADVISORIES, RECOMMENDATIONS
from core.program_intelligence.timeline_manager import program_timeline

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)

PROGRAM = {
    "_id": "p_acme", "source": "hackerone", "slug": "acme", "program_name": "Acme Corp",
    "program_url": "https://hackerone.com/acme",
    "scopes": ["*.acme.com", "https://api.acme.com/v1/*"],
    "outScopes": ["blog.acme.com"],
    "scope_details": {
        "in": [{"asset_identifier": "*.acme.com", "type": "URL", "severity": "high",
                "eligible_for_bounty": True},
               {"asset_identifier": "https://api.acme.com/v1/*", "type": "URL",
                "severity": "high", "eligible_for_bounty": True}],
        "out": [{"asset_identifier": "blog.acme.com", "type": "URL"}],
    },
    "asset_types": {"*.acme.com": "URL", "https://api.acme.com/v1/*": "URL", "blog.acme.com": "URL"},
    "active": True, "first_seen_at": NOW - timedelta(days=400), "last_synced_at": NOW,
    "meta": {"offers_bounties": True, "max_payout": 25000, "submission_state": "open",
             "managed": True},
    "conflicts": [],
}


def seeded_db(with_asset=True):
    from database import db as dbmod
    dbmod.set_client(mongomock.MongoClient())
    db = dbmod.get_db()
    db["programs"].insert_one(dict(PROGRAM))
    if with_asset:
        asset = {"asset_type": "SUBDOMAIN", "canonical_value": "app.acme.com",
                 "normalized_value": "app.acme.com", "display_value": "app.acme.com",
                 "scope_status": "IN_SCOPE", "first_seen": NOW - timedelta(days=3),
                 "last_seen": NOW, "status": "ACTIVE", "miss_count": 0,
                 "confidence": 0.9, "providers": ["crtsh"],
                 "program_ids": ["p_acme"], "metadata": {},
                 "created_at": NOW - timedelta(days=3), "updated_at": NOW}
        db["assets"].insert_one(asset)
    return db


class SyncEngineTest(unittest.TestCase):
    def test_full_sync_produces_profiles_recommendations_scores(self):
        db = seeded_db()
        result = engine.sync_program(db, "p_acme", now=NOW)
        self.assertTrue(result["profile"]["created"])
        self.assertEqual(result["scope_analysis"]["total_scope_entries"], 2)
        self.assertGreaterEqual(result["opportunities"]["created"], 1)
        self.assertGreater(result["coverage"]["gap_count"], 0)
        scores = list(db["program_priority_scores"].find({"program_id": "p_acme"}))
        self.assertEqual(len(scores), 1)
        self.assertIn("breakdown", scores[0])

    def test_sync_all_isolates_failures(self):
        db = seeded_db()
        db["programs"].insert_one({"_id": "broken", "source": "not-a-source",
                                   "slug": "broken", "program_name": "Broken"})
        result = engine.sync_all(db, now=NOW)
        self.assertEqual(result["synced"], 1)
        self.assertEqual(result["failed"], 1)

    def test_dashboard_summary(self):
        db = seeded_db()
        engine.sync_program(db, "p_acme", now=NOW)
        summary = engine.dashboard_summary(db, now=NOW)
        self.assertEqual(summary["programs_tracked"], 1)
        self.assertEqual(summary["profiles"], 1)
        self.assertGreaterEqual(summary["recommendation_summary"]["open"], 1)


class CoverageTest(unittest.TestCase):
    def test_gaps_have_honest_states_and_workflow_suggestions(self):
        db = seeded_db()
        coverage = analyze_coverage(db, "p_acme", now=NOW)
        self.assertEqual(coverage["total_in_scope_entries"], 2)
        self.assertEqual(coverage["covered_entries"], 1)  # only *.acme.com matched
        gap_entries = {g["entry"] for g in coverage["gaps"]}
        self.assertTrue(any(str(e).startswith("https://api.acme.com") for e in gap_entries),
                        gap_entries)
        for gap in coverage["gaps"]:
            self.assertIn(gap["state"],
                          {"NOT_DISCOVERED", "NOT_YET_SCANNED", "SCAN_FAILED",
                           "SCANNED_EMPTY", "UNAVAILABLE", "UNCERTAIN"})
            self.assertTrue(gap["suggested_workflow"])

    def test_no_recon_runs_means_not_yet_scanned(self):
        db = seeded_db(with_asset=False)
        coverage = analyze_coverage(db, "p_acme", now=NOW)
        self.assertTrue(all(g["state"] in ("NOT_YET_SCANNED", "UNAVAILABLE")
                            for g in coverage["gaps"]))


class PlanTest(unittest.TestCase):
    def test_ready_blocked_by_unauthorized_asset(self):
        db = seeded_db()
        asset = db["assets"].find_one()
        db["assets"].update_one({"_id": asset["_id"]}, {"$set": {"scope_status": "OUT_OF_SCOPE"}})
        plan = strategy_planner.create_plan(db, {
            "program_id": "p_acme", "objective": "Review the API surface",
            "asset_ids": [asset["_id"]],
        }, actor="tester", now=NOW)
        with self.assertRaises(strategy_planner.PlanValidationError):
            strategy_planner.set_plan_status(db, plan["_id"], "READY", actor="tester", now=NOW)

    def test_ready_allowed_for_in_scope_asset(self):
        db = seeded_db()
        asset = db["assets"].find_one()
        plan = strategy_planner.create_plan(db, {
            "program_id": "p_acme", "objective": "Review the new wildcard surface",
            "asset_ids": [asset["_id"]],
        }, actor="tester", now=NOW)
        ready = strategy_planner.set_plan_status(db, plan["_id"], "READY", actor="tester", now=NOW)
        self.assertEqual(ready["status"], "READY")
        self.assertTrue(ready["permissions"]["all_assets_authorized"])

    def test_plan_lifecycle_transitions(self):
        db = seeded_db()
        plan = strategy_planner.create_plan(db, {
            "program_id": "p_acme", "objective": "Initial recon review",
        }, actor="tester", now=NOW)
        with self.assertRaises(strategy_planner.PlanValidationError):
            strategy_planner.set_plan_status(db, plan["_id"], "IN_PROGRESS", actor="tester", now=NOW)
        strategy_planner.set_plan_status(db, plan["_id"], "READY", actor="tester", now=NOW)
        started = strategy_planner.set_plan_status(db, plan["_id"], "IN_PROGRESS", actor="tester", now=NOW)
        self.assertEqual(started["status"], "IN_PROGRESS")
        done = strategy_planner.set_plan_status(db, plan["_id"], "COMPLETED", actor="tester", now=NOW)
        self.assertEqual(done["status"], "COMPLETED")
        self.assertIsNotNone(done["completed_at"])

    def test_plan_rejects_foreign_asset(self):
        db = seeded_db()
        other = {"asset_type": "SUBDOMAIN", "canonical_value": "unrelated.example.net",
                 "normalized_value": "unrelated.example.net", "display_value": "unrelated.example.net",
                 "scope_status": "IN_SCOPE", "first_seen": NOW, "last_seen": NOW,
                 "status": "ACTIVE", "program_ids": ["another-program"],
                 "created_at": NOW, "updated_at": NOW, "providers": [],
                 "confidence": 1.0, "miss_count": 0, "metadata": {}}
        foreign_id = db["assets"].insert_one(other).inserted_id
        with self.assertRaises(strategy_planner.PlanValidationError):
            strategy_planner.create_plan(db, {
                "program_id": "p_acme", "objective": "x",
                "asset_ids": [foreign_id],
            }, actor="tester", now=NOW)

    def test_convert_recommendation_to_plan(self):
        db = seeded_db()
        engine.sync_program(db, "p_acme", now=NOW)
        rec = db[RECOMMENDATIONS].find_one({"status": "OPEN"})
        plan = strategy_planner.convert_recommendation_to_plan(
            db, rec["_id"], actor="tester", now=NOW)
        self.assertEqual(plan["program_id"], "p_acme")
        refreshed = db[RECOMMENDATIONS].find_one({"_id": rec["_id"]})
        self.assertEqual(refreshed["status"], "CONVERTED_TO_PLAN")


class TimelineTest(unittest.TestCase):
    def test_timeline_paginates_and_filters(self):
        db = seeded_db()
        engine.sync_program(db, "p_acme", now=NOW)
        page = program_timeline(db, "p_acme", limit=2, offset=0)
        self.assertEqual(page["limit"], 2)
        self.assertLessEqual(len(page["items"]), 2)
        self.assertGreaterEqual(page["total"], 1)
        program_only = program_timeline(db, "p_acme", source="program")
        self.assertTrue(all(i["source"] == "program" for i in program_only["items"]))


class ComparisonTest(unittest.TestCase):
    def test_comparison_uses_stored_facts_only(self):
        db = seeded_db()
        other = dict(PROGRAM)
        other = {k: v for k, v in other.items()}
        other["_id"] = "p_other"
        other["slug"] = "other"
        other["program_name"] = "Other"
        db["programs"].insert_one(other)
        engine.sync_program(db, "p_acme", now=NOW)
        engine.sync_program(db, "p_other", now=NOW, include_recommendations=False)
        result = compare_programs(db, ["p_acme", "p_other"], now=NOW, persist=True)
        self.assertEqual(len(result["rows"]), 2)
        for row in result["rows"]:
            self.assertTrue(row["max_is_advertised_not_expected"])
            self.assertNotIn("expected_payout", row)
            self.assertNotIn("finding_probability", row)
        self.assertIn("disclaimer", result)

    def test_comparison_rejects_unknown_program(self):
        db = seeded_db()
        with self.assertRaises(ValueError):
            compare_programs(db, ["p_acme", "nope"], now=NOW)


class AdvisoryServiceTest(unittest.TestCase):
    KEV_PAYLOAD = {
        "vulnerabilities": [
            {"cveID": "CVE-2024-1234", "vendorProject": "WordPress", "product": "wordpress",
             "vulnerabilityName": "XSS in core", "dateAdded": "2024-05-01",
             "shortDescription": "WordPress before 6.5 has an XSS.",
             "requiredAction": "Update", "dueDate": "2024-05-15",
             "knownRansomwareCampaignUse": "Unknown"},
            {"cveID": "not-a-cve", "vendorProject": "x", "product": "y"},
        ]
    }

    NVD_PAYLOAD = {
        "vulnerabilities": [{
            "cve": {
                "id": "CVE-2024-5678",
                "descriptions": [{"lang": "en", "value": "jQuery < 3.5.0 prototype pollution."}],
                "published": "2024-06-01T00:00:00.000",
                "lastModified": "2024-06-02T00:00:00.000",
                "metrics": {"cvssMetricV31": [{"cvssData": {"baseSeverity": "HIGH"}}]},
                "configurations": [{
                    "nodes": [{"cpeMatch": [
                        {"vulnerable": True,
                         "criteria": "cpe:2.3:a:jquery:jquery:*:*:*:*:*:*:*:*",
                         "versionStartIncluding": "3.0.0",
                         "versionEndExcluding": "3.5.0"},
                    ]}],
                }],
            },
        }],
    }

    def test_cisa_kev_sync_normalizes_and_dedups(self):
        db = seeded_db()
        out = advisory_service.sync_cisa_kev(db, fetcher=lambda: self.KEV_PAYLOAD, now=NOW)
        self.assertEqual(out["synced"], 1)  # invalid CVE id skipped
        out = advisory_service.sync_cisa_kev(db, fetcher=lambda: self.KEV_PAYLOAD, now=NOW)
        self.assertEqual(out["synced"], 1)
        self.assertEqual(db[ADVISORIES].count_documents({}), 1)
        doc = db[ADVISORIES].find_one()
        self.assertEqual(doc["cve_id"], "CVE-2024-1234")
        self.assertTrue(doc["kev_listed"])
        self.assertEqual(doc["source"], "cisa-kev")

    def test_nvd_sync_parses_ranges_and_severity(self):
        db = seeded_db()
        out = advisory_service.sync_nvd_recent(
            db, fetcher=lambda: self.NVD_PAYLOAD, now=NOW)
        self.assertEqual(out["synced"], 1)
        doc = db[ADVISORIES].find_one({"cve_id": "CVE-2024-5678"})
        self.assertEqual(doc["severity"], "HIGH")
        self.assertEqual(doc["affected"][0]["introduced"], "3.0.0")
        self.assertEqual(doc["affected"][0]["fixed"], "3.5.0")
        self.assertEqual(doc["affected"][0]["product"], "jquery")

    def test_kev_failure_is_surfaced_not_raised(self):
        db = seeded_db()
        out = advisory_service.sync_cisa_kev(db, fetcher=lambda: 1 / 0, now=NOW)
        self.assertEqual(out["synced"], 0)
        self.assertTrue(out["errors"])

    def test_applicability_confirmed_by_evidence(self):
        db = seeded_db()
        asset = db["assets"].find_one()
        db["technology_observations"].insert_one({
            "asset_id": asset["_id"], "technology": "jquery", "version": "3.2.1",
            "version_precision": "EXACT", "status": "ACTIVE", "created_at": NOW,
            "last_seen": NOW,
        })
        advisory_service.sync_nvd_recent(db, fetcher=lambda: self.NVD_PAYLOAD, now=NOW)
        matches = advisory_service.match_advisories_for_asset(db, asset["_id"])
        statuses = [m["applicability"] for m in matches]
        self.assertIn("APPLICABILITY_CONFIRMED_BY_EVIDENCE", statuses)

    def test_applicability_not_applicable_outside_range(self):
        db = seeded_db()
        asset = db["assets"].find_one()
        db["technology_observations"].insert_one({
            "asset_id": asset["_id"], "technology": "jquery", "version": "3.6.0",
            "version_precision": "EXACT", "status": "ACTIVE", "created_at": NOW,
            "last_seen": NOW,
        })
        advisory_service.sync_nvd_recent(db, fetcher=lambda: self.NVD_PAYLOAD, now=NOW)
        matches = advisory_service.match_advisories_for_asset(db, asset["_id"])
        statuses = [m["applicability"] for m in matches]
        self.assertIn("NOT_APPLICABLE", statuses)

    def test_applicability_unverified_without_version(self):
        db = seeded_db()
        asset = db["assets"].find_one()
        db["technology_observations"].insert_one({
            "asset_id": asset["_id"], "technology": "jquery", "version": None,
            "version_precision": "UNKNOWN", "status": "ACTIVE", "created_at": NOW,
            "last_seen": NOW,
        })
        advisory_service.sync_nvd_recent(db, fetcher=lambda: self.NVD_PAYLOAD, now=NOW)
        matches = advisory_service.match_advisories_for_asset(db, asset["_id"])
        statuses = [m["applicability"] for m in matches]
        self.assertIn("APPLICABILITY_UNVERIFIED", statuses)

    def test_no_exploitability_language(self):
        db = seeded_db()
        asset = db["assets"].find_one()
        db["technology_observations"].insert_one({
            "asset_id": asset["_id"], "technology": "jquery", "version": "3.2.1",
            "version_precision": "EXACT", "status": "ACTIVE", "created_at": NOW,
            "last_seen": NOW,
        })
        advisory_service.sync_nvd_recent(db, fetcher=lambda: self.NVD_PAYLOAD, now=NOW)
        for match in advisory_service.match_advisories_for_asset(db, asset["_id"]):
            self.assertIn("exploitation was never attempted", match["disclaimer"])


if __name__ == "__main__":
    unittest.main()


class NotificationDigestTest(unittest.TestCase):
    def test_digest_sends_once_and_marks_notified(self):
        from unittest import mock

        from core import notifier
        from core.program_intelligence import notifications

        db = seeded_db()
        engine.sync_program(db, "p_acme", now=NOW)
        db["program_intelligence_events"].insert_one({
            "program_id": "p_acme", "source": "hackerone",
            "event_type": "PROGRAM_REWARD_CHANGED", "occurred_at": NOW,
            "summary": "REWARD_POLICY_CHANGED", "evidence": {},
            "provenance": "provider-dataset",
        })
        with mock.patch.object(notifier, "configured_channels", return_value=("telegram", "discord")), \
                mock.patch.object(notifier, "send", return_value=True) as send:
            count = notifications.send_digest(db, now=NOW)
            self.assertGreaterEqual(count, 1)
            self.assertEqual(send.call_count, 2)
            second = notifications.send_digest(db, now=NOW)
            self.assertEqual(second, 0)
            self.assertEqual(send.call_count, 2)


class SyncRequestTest(unittest.TestCase):
    def test_queue_claim_success_failure_and_id_conversion(self):
        from bson import ObjectId
        from unittest.mock import patch

        db = seeded_db(False)
        oid = ObjectId()
        db.programs.insert_one({**PROGRAM, '_id': oid})
        jobs = db.scope_collection_jobs
        jobs.insert_many([
            {'scope': 'program_intelligence_sync_request', 'status': 'QUEUED', 'program_id': str(oid)},
            {'scope': 'program_intelligence_sync_request', 'status': 'QUEUED', 'program_id': 'missing'},
            {'scope': 'other', 'status': 'QUEUED', 'program_id': 'p_acme'},
        ])
        with patch.object(engine, 'sync_program') as sync:
            result = engine.process_sync_requests(db)
        sync.assert_called_once_with(db, oid)
        self.assertEqual(result, {'completed': 1, 'failed': 1})
        self.assertEqual(jobs.count_documents({'status': 'SUCCESS'}), 1)
        self.assertEqual(jobs.count_documents({'status': 'FAILED'}), 1)
        self.assertEqual(jobs.count_documents({'status': 'QUEUED'}), 1)
        self.assertEqual(engine.process_sync_requests(db), {'completed': 0, 'failed': 0})
