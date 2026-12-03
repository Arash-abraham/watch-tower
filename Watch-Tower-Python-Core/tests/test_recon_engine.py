"""Tests for the Recon Automation Engine (Module 05).

All external tools are mocked — the suite never requires subfinder,
httpx, katana or nuclei to be installed and never performs network
access.
"""

import io
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import mongomock

from core import notifier
from core.recon import (
    kill_switch, policy_engine, scheduler, workflow_validator,
)
from core.recon.adapters import base as adapter_base
from core.recon.adapters.discovery import SubfinderAdapter, CrtShAdapter
from core.recon.adapters.service import KatanaAdapter, NucleiAdapter
from core.recon.artifact_manager import list_artifacts
from core.recon.builtin_workflows import seed_builtin_workflows
from core.recon.engine import WorkflowEngine
from core.recon.models import (
    RUN_CANCELLED, RUN_COMPLETED, RUN_COMPLETED_WITH_WARNINGS, RUN_FAILED,
    RUN_PAUSED, RUN_QUEUED, TRIGGER_MANUAL,
)
from core.recon.notifications import send_run_notification
from core.recon.rate_limiter import TokenBucket
from core.recon.scope_gate import ScopeAuthorizationError, ScopeAuthorizationGate
from core.recon.store import (
    WORKFLOW_ARTIFACTS, WORKFLOW_DEFINITIONS, WORKFLOW_RUNS,
    WORKFLOW_SCHEDULES, WORKFLOW_STEPS, EXECUTION_AUDIT_LOGS,
)
from core.recon.workflow_manager import (
    WorkflowError, create_definition, enqueue_run, get_definition,
)

NOW = datetime(2026, 12, 3, 12, 0, 0, tzinfo=timezone.utc)

WILDCARD = "WILDCARD_DOMAIN"
EXACT = "EXACT_DOMAIN"
INCLUDE = "INCLUDE"
EXCLUDE = "EXCLUDE"


def make_db():
    return mongomock.MongoClient(tz_aware=True).db


def seed_program(db, *, program_id="p1", scopes=("*.example.com",), out_scopes=()):
    db["programs"].insert_one({
        "_id": program_id, "source": "hackerone", "slug": "acme",
        "program_name": "Acme Program", "scopes": list(scopes),
        "outScopes": list(out_scopes), "scope_details": {"in": list(scopes), "out": list(out_scopes)},
        "active": True,
    })


def seed_scope_snapshot(db, *, program_id="p1", rules=None):
    rules = rules or [
        {"rule_id": "r1", "rule_type": WILDCARD, "value": "*.example.com",
         "normalized_value": "*.example.com", "inclusion": INCLUDE, "valid": True},
    ]
    db["scope_snapshots"].insert_one({
        "program_id": program_id, "version_number": 1,
        "normalized_scope": rules, "collected_at": NOW,
        "normalized_scope_hash": "hash",
    })


def make_gate(db, program_id="p1", resolver=None):
    program = db["programs"].find_one({"_id": program_id})
    return ScopeAuthorizationGate(db, program or {}, resolver=resolver)


# ---------------------------------------------------------------------------
# Scope gate
# ---------------------------------------------------------------------------

class ScopeGateTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()
        seed_program(self.db)
        seed_scope_snapshot(self.db)

    def test_authorized_subdomain_accepted(self):
        gate = make_gate(self.db, resolver=lambda host: ["93.184.216.34"])
        decision = gate.authorize("api.example.com", "SUBDOMAIN", operation="http_probe",
                                  resolve=True)
        self.assertEqual(decision["scope_status"], "IN_SCOPE")
        self.assertEqual(decision["resolved_ips"], ["93.184.216.34"])

    def test_out_of_scope_rejected(self):
        gate = make_gate(self.db)
        with self.assertRaises(ScopeAuthorizationError):
            gate.authorize("evil.com", "SUBDOMAIN", operation="http_probe")

    def test_excluded_domain_rejected(self):
        self.db["scope_snapshots"].delete_many({})
        seed_scope_snapshot(self.db, rules=[
            {"rule_id": "r1", "rule_type": WILDCARD, "value": "*.example.com",
             "normalized_value": "*.example.com", "inclusion": INCLUDE, "valid": True},
            {"rule_id": "r2", "rule_type": EXACT, "value": "internal.example.com",
             "normalized_value": "internal.example.com", "inclusion": EXCLUDE, "valid": True},
        ])
        gate = make_gate(self.db)
        with self.assertRaises(ScopeAuthorizationError):
            gate.authorize("internal.example.com", "SUBDOMAIN", operation="scope_validate")

    def test_unknown_scope_rejected_fail_closed(self):
        self.db["scope_snapshots"].delete_many({})
        gate = make_gate(self.db)
        with self.assertRaises(ScopeAuthorizationError):
            gate.authorize("api.example.com", "SUBDOMAIN", operation="http_probe")

    def test_private_dns_resolution_rejected(self):
        gate = make_gate(self.db, resolver=lambda host: ["10.1.2.3"])
        with self.assertRaises(ScopeAuthorizationError):
            gate.authorize("api.example.com", "SUBDOMAIN", operation="http_probe", resolve=True)

    def test_metadata_dns_resolution_rejected(self):
        gate = make_gate(self.db, resolver=lambda host: ["169.254.169.254"])
        with self.assertRaises(ScopeAuthorizationError):
            gate.authorize("api.example.com", "SUBDOMAIN", operation="http_probe", resolve=True)

    def test_redirect_to_out_of_scope_rejected(self):
        gate = make_gate(self.db)
        with self.assertRaises(ScopeAuthorizationError):
            gate.authorize_url("https://evil.com/redirect", operation="http_probe", resolve=False)

    def test_redirect_to_disallowed_port_rejected(self):
        gate = make_gate(self.db)
        with self.assertRaises(ScopeAuthorizationError):
            gate.authorize_url("https://api.example.com:22/", operation="http_probe", resolve=False)

    def test_scope_decision_audited(self):
        gate = make_gate(self.db)
        gate.authorize("api.example.com", "SUBDOMAIN", operation="http_probe")
        entries = list(self.db[EXECUTION_AUDIT_LOGS].find({"action": "SCOPE_DECISION"}))
        self.assertTrue(entries)
        self.assertEqual(entries[0]["decision"], "IN_SCOPE")


# ---------------------------------------------------------------------------
# Adapters
# ---------------------------------------------------------------------------

class FakeProcess:
    def __init__(self, stdout=b"", stderr=b"", returncode=0, block=False):
        self.stdout = io.BytesIO(stdout)
        self.stderr = io.BytesIO(stderr)
        self.returncode = returncode
        self.pid = 4242
        self.stdin = None
        self._block = block

    def poll(self):
        return None if self._block else self.returncode

    def wait(self, timeout=None):
        return self.returncode


class AdapterTests(unittest.TestCase):
    def test_missing_tool_detection(self):
        adapter = SubfinderAdapter()
        with mock.patch("shutil.which", return_value=None):
            status = adapter.check_available()
            self.assertFalse(status["installed"])
            result = adapter.run({"domain": "example.com"})
            self.assertEqual(result.status, "UNAVAILABLE")

    def test_version_detection(self):
        adapter = SubfinderAdapter()
        with mock.patch("shutil.which", return_value="/usr/bin/subfinder"), \
                mock.patch("subprocess.run") as run:
            run.return_value = mock.Mock(stdout="subfinder v2.8.0", stderr="")
            version = adapter.get_version()
            self.assertEqual(version, "2.8.0")

    def test_argument_array_no_shell(self):
        adapter = SubfinderAdapter()
        argv, stdin = adapter.build_command({"domain": "example.com"}, {})
        self.assertIsInstance(argv, list)
        self.assertEqual(argv[0], "subfinder")
        joined = " ".join(argv)
        self.assertNotIn(";", joined)
        self.assertNotIn("&&", joined)

    def test_successful_execution(self):
        adapter = SubfinderAdapter()
        payload = json.dumps({"host": "api.example.com"}).encode() + b"\n"
        version_mock = mock.patch("subprocess.run",
                                  return_value=mock.Mock(stdout="subfinder v2.8.0", stderr=""))
        with mock.patch("shutil.which", return_value="/usr/bin/subfinder"), \
                version_mock, \
                mock.patch("subprocess.Popen") as popen:
            popen.return_value = FakeProcess(stdout=payload)
            result = adapter.run({"domain": "example.com"}, timeout=5)
            self.assertEqual(result.status, "SUCCESS")
            self.assertEqual(result.records[0]["hostname"], "api.example.com")

    def test_malformed_output_no_crash(self):
        adapter = SubfinderAdapter()
        version_mock = mock.patch("subprocess.run",
                                  return_value=mock.Mock(stdout="subfinder v2.8.0", stderr=""))
        with mock.patch("shutil.which", return_value="/usr/bin/subfinder"), \
                version_mock, \
                mock.patch("subprocess.Popen") as popen:
            popen.return_value = FakeProcess(stdout=b"\x00garbage not json\n\n")
            result = adapter.run({"domain": "example.com"}, timeout=5)
            self.assertEqual(result.records, [])

    def test_nonzero_exit_code_reported(self):
        adapter = SubfinderAdapter()
        version_mock = mock.patch("subprocess.run",
                                  return_value=mock.Mock(stdout="subfinder v2.8.0", stderr=""))
        with mock.patch("shutil.which", return_value="/usr/bin/subfinder"), \
                version_mock, \
                mock.patch("subprocess.Popen") as popen:
            popen.return_value = FakeProcess(stdout=b"", returncode=2)
            result = adapter.run({"domain": "example.com"}, timeout=5)
            self.assertIn("exited with code 2", result.errors)

    def test_cancellation(self):
        adapter = SubfinderAdapter()
        version_mock = mock.patch("subprocess.run",
                                  return_value=mock.Mock(stdout="subfinder v2.8.0", stderr=""))
        with mock.patch("shutil.which", return_value="/usr/bin/subfinder"), \
                version_mock, \
                mock.patch("subprocess.Popen") as popen:
            popen.return_value = FakeProcess(stdout=b"x", block=True)
            result = adapter.run({"domain": "example.com"}, timeout=10,
                                 cancel_check=lambda: True)
            self.assertEqual(result.status, "CANCELLED")

    def test_timeout(self):
        adapter = SubfinderAdapter()

        class Hanging(FakeProcess):
            def __init__(self):
                super().__init__(stdout=b"", block=True)

        version_mock = mock.patch("subprocess.run",
                                  return_value=mock.Mock(stdout="subfinder v2.8.0", stderr=""))
        with mock.patch("shutil.which", return_value="/usr/bin/subfinder"), \
                version_mock, \
                mock.patch("subprocess.Popen") as popen:
            popen.return_value = Hanging()
            result = adapter.run({"domain": "example.com"}, timeout=1)
            self.assertEqual(result.status, "TIMEOUT")


class NucleiPolicyTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()

    def test_nuclei_denied_by_default_policy(self):
        policy = policy_engine.load_policy(self.db)
        self.assertFalse(policy["nuclei_enabled"])
        adapter = NucleiAdapter()
        result = adapter.run({"url": "https://api.example.com"},
                             config={"template_ids": ["tech-detect"]}, policy=policy)
        self.assertEqual(result.status, "DENIED")

    def test_nuclei_denied_without_allowlist(self):
        policy_engine.save_policy(self.db, {"nuclei_enabled": True}, updated_by="test")
        policy = policy_engine.load_policy(self.db)
        adapter = NucleiAdapter()
        result = adapter.run({"url": "https://api.example.com"},
                             config={"template_ids": ["tech-detect"]}, policy=policy)
        self.assertEqual(result.status, "DENIED")

    def test_nuclei_denied_for_unreviewed_template(self):
        policy_engine.save_policy(self.db, {"nuclei_enabled": True,
                                            "permitted_template_ids": ["tech-detect"]},
                                  updated_by="test")
        policy = policy_engine.load_policy(self.db)
        adapter = NucleiAdapter()
        result = adapter.run({"url": "https://api.example.com"},
                             config={"template_ids": ["some-rce-template"]}, policy=policy)
        self.assertEqual(result.status, "DENIED")

    def test_safe_checks_refuses_without_policy(self):
        # enable the workflow explicitly; the policy still forbids nuclei
        seed_program(self.db)
        seed_scope_snapshot(self.db)
        seed_builtin_workflows(self.db)
        from core.recon.workflow_manager import set_enabled
        set_enabled(self.db, "safe-security-checks", True, actor="test")
        run = enqueue_run(self.db, "safe-security-checks", program_id="p1", owner="test")
        engine = WorkflowEngine(self.db)
        result = engine.process_queued(limit=1)
        self.assertEqual(len(result), 1)
        steps = list(self.db[WORKFLOW_STEPS].find({"run_id": result[0]["_id"]}))
        safe = next(s for s in steps if s["step_id"] == "safe_checks")
        self.assertEqual(safe["status"], "COMPLETED")   # refused cleanly, did not act
        self.assertEqual(safe["output_summary"].get("findings"), 0)
        self.assertEqual(safe["output_summary"].get("note"), "nuclei-disabled")


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

class WorkflowValidationTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()
        self.policy = policy_engine.load_policy(self.db)

    def _base(self):
        return {"key": "test-flow", "name": "Test Flow", "version": "1.0.0",
                "trigger": "MANUAL",
                "target_selection": {"policy": "program_in_scope"},
                "steps": [{"id": "a", "type": "load_scope", "name": "Load"}]}

    def test_valid_definition(self):
        self.assertEqual(workflow_validator.validate_definition(self._base(), policy=self.policy), [])

    def test_cycle_rejected(self):
        definition = self._base()
        definition["steps"] = [
            {"id": "a", "type": "normalize", "name": "A", "depends_on": ["b"]},
            {"id": "b", "type": "normalize", "name": "B", "depends_on": ["a"]},
        ]
        problems = workflow_validator.validate_definition(definition, policy=self.policy)
        self.assertTrue(any("cycle" in p for p in problems))

    def test_unknown_dependency_rejected(self):
        definition = self._base()
        definition["steps"].append({"id": "b", "type": "normalize", "name": "B",
                                    "depends_on": ["nope"]})
        problems = workflow_validator.validate_definition(definition, policy=self.policy)
        self.assertTrue(any("unknown step" in p for p in problems))

    def test_arbitrary_command_rejected(self):
        definition = self._base()
        definition["steps"][0]["config"] = {"command": "rm -rf /"}
        problems = workflow_validator.validate_definition(definition, policy=self.policy)
        self.assertTrue(any("not allowed" in p for p in problems))

    def test_execution_policy_cannot_widen_global(self):
        definition = self._base()
        definition["execution_policy"] = {"max_concurrency": 999}
        problems = workflow_validator.validate_definition(definition, policy=self.policy)
        self.assertTrue(any("max_concurrency" in p for p in problems))

    def test_forbidden_shell_tool_not_in_allowlist(self):
        definition = self._base()
        definition["steps"] = [{"id": "a", "type": "http_probe", "name": "Probe",
                                "tool": "nmap", "depends_on": []}]
        problems = workflow_validator.validate_definition(definition, policy=self.policy)
        self.assertTrue(problems)


# ---------------------------------------------------------------------------
# Engine end-to-end (mocked external tools)
# ---------------------------------------------------------------------------

def _fake_crtsh(name):
    def fake(domain, timeout=45):
        return [(f"api.{domain}", ["crtsh"]), (f"www.{domain}", ["crtsh"]),
                (f"evil.other.com", ["crtsh"])]
    return fake


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()
        seed_program(self.db)
        seed_scope_snapshot(self.db)
        seed_builtin_workflows(self.db)

    def test_passive_asset_discovery_end_to_end(self):
        with mock.patch("core.discovery._crtsh", _fake_crtsh("example.com")):
            run = enqueue_run(self.db, "passive-asset-discovery", program_id="p1", owner="test")
            engine = WorkflowEngine(self.db)
            result = engine.process_queued(limit=1)
        self.assertEqual(len(result), 1)
        final = result[0]
        self.assertIn(final["status"], (RUN_COMPLETED, RUN_COMPLETED_WITH_WARNINGS))
        assets = list(self.db["assets"].find({"program_ids": "p1"}))
        hostnames = {a["canonical_value"] for a in assets}
        self.assertIn("api.example.com", hostnames)
        # out-of-scope host must never be stored
        self.assertNotIn("evil.other.com", hostnames)
        # Module 01 emitted discovery events
        self.assertGreater(self.db["asset_events"].count_documents({"event_type": "ASSET_DISCOVERED"}), 0)
        artifacts = list(self.db[WORKFLOW_ARTIFACTS].find({"run_id": final["_id"]}))
        self.assertTrue(any(a["artifact_type"] == "subdomains" for a in artifacts))

    def test_duplicate_run_prevention(self):
        first = enqueue_run(self.db, "passive-asset-discovery", program_id="p1",
                            owner="test", idempotency_key="fixed-key")
        second = enqueue_run(self.db, "passive-asset-discovery", program_id="p1",
                             owner="test", idempotency_key="fixed-key")
        self.assertEqual(first["_id"], second["_id"])
        self.assertTrue(second.get("deduplicated"))

    def test_per_program_quota_enforced(self):
        policy_engine.save_policy(self.db, {"max_runs_per_program_per_hour": 2}, updated_by="test")
        for _ in range(2):
            enqueue_run(self.db, "passive-asset-discovery", program_id="p1", owner="test")
        with self.assertRaises(WorkflowError):
            enqueue_run(self.db, "passive-asset-discovery", program_id="p1", owner="test")

    def test_cancellation_before_start(self):
        run = enqueue_run(self.db, "passive-asset-discovery", program_id="p1", owner="test")
        engine = WorkflowEngine(self.db)
        self.assertTrue(engine.cancel(run["_id"], actor="test"))
        processed = engine.process_queued(limit=1)
        self.assertEqual(len(processed), 1)
        self.assertEqual(processed[0]["status"], RUN_CANCELLED)

    def test_cancel_before_start_produces_cancelled_run(self):
        run = enqueue_run(self.db, "passive-asset-discovery", program_id="p1", owner="test")
        self.db[WORKFLOW_RUNS].update_one({"_id": run["_id"]},
                                           {"$set": {"cancel_requested": True}})
        engine = WorkflowEngine(self.db)
        processed = engine.process_queued(limit=1)
        self.assertEqual(processed[0]["status"], RUN_CANCELLED)

    def test_pause_and_resume(self):
        run = enqueue_run(self.db, "passive-asset-discovery", program_id="p1", owner="test")
        self.db[WORKFLOW_RUNS].update_one({"_id": run["_id"]}, {"$set": {"status": "RUNNING"}})
        engine = WorkflowEngine(self.db)
        self.assertTrue(engine.pause(run["_id"], actor="test"))
        self.db[WORKFLOW_RUNS].update_one({"_id": run["_id"]}, {"$set": {"status": RUN_PAUSED}})
        self.assertTrue(engine.resume(run["_id"], actor="test"))
        resumed = self.db[WORKFLOW_RUNS].find_one({"_id": run["_id"]})
        self.assertEqual(resumed["status"], RUN_QUEUED)
        self.assertFalse(resumed["pause_requested"])

    def test_recovery_of_interrupted_run(self):
        run = enqueue_run(self.db, "passive-asset-discovery", program_id="p1", owner="test")
        self.db[WORKFLOW_RUNS].update_one(
            {"_id": run["_id"]},
            {"$set": {"status": "RUNNING",
                      "updated_at": datetime.now(timezone.utc) - timedelta(hours=3)}})
        engine = WorkflowEngine(self.db)
        result = engine.recover_interrupted(stale_after_seconds=3600)
        self.assertEqual(result["requeued"], 1)
        reloaded = self.db[WORKFLOW_RUNS].find_one({"_id": run["_id"]})
        self.assertEqual(reloaded["status"], RUN_QUEUED)
        self.assertEqual(reloaded["recovery_count"], 1)

    def test_kill_switch_blocks_and_cancels(self):
        run = enqueue_run(self.db, "passive-asset-discovery", program_id="p1", owner="test")
        kill_switch.engage(self.db, actor="test", reason="incident")
        engine = WorkflowEngine(self.db)
        self.assertEqual(engine.process_queued(limit=1), [])
        reloaded = self.db[WORKFLOW_RUNS].find_one({"_id": run["_id"]})
        self.assertEqual(reloaded["status"], RUN_CANCELLED)
        with self.assertRaises(WorkflowError):
            enqueue_run(self.db, "passive-asset-discovery", program_id="p1", owner="test")
        kill_switch.disengage(self.db, actor="test")

    def test_failed_run_blocks_and_audits(self):
        # discovery roots derive from an empty program scope -> fail closed
        self.db["programs"].delete_many({})
        self.db["scope_snapshots"].delete_many({})
        seed_program(self.db, program_id="p1", scopes=[], out_scopes=[])
        run = enqueue_run(self.db, "passive-asset-discovery", program_id="p1", owner="test")
        engine = WorkflowEngine(self.db)
        result = engine.process_queued(limit=1)
        self.assertEqual(result[0]["status"], RUN_FAILED)


# ---------------------------------------------------------------------------
# Scheduler
# ---------------------------------------------------------------------------

class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()
        seed_program(self.db)
        seed_scope_snapshot(self.db)
        seed_builtin_workflows(self.db)

    def test_cron_validation(self):
        self.assertIsNone(scheduler.validate_cron("0 6 * * 1-5"))
        self.assertIsNotNone(scheduler.validate_cron("not cron"))
        self.assertIsNotNone(scheduler.validate_cron("* * * *"))

    def test_next_run_daily(self):
        nxt = scheduler.compute_next_run(
            {"schedule_type": "daily", "hour": 6, "minute": 30, "timezone": "UTC"}, NOW)
        self.assertEqual((nxt.hour, nxt.minute), (6, 30))
        self.assertGreater(nxt, NOW)

    def test_due_schedule_claim_is_atomic(self):
        schedule = scheduler.create_schedule(
            self.db, workflow_id="passive-asset-discovery", program_id="p1",
            schedule_type="hourly", minute=0)
        self.db[WORKFLOW_SCHEDULES].update_one(
            {"_id": schedule["_id"]}, {"$set": {"next_run_at": NOW - timedelta(minutes=1)}})
        engine = WorkflowEngine(self.db)
        first = scheduler.enqueue_due(self.db, engine, NOW)
        second = scheduler.enqueue_due(self.db, engine, NOW)
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 0)

    def test_resumed_schedule_computes_fresh_next_run(self):
        schedule = scheduler.create_schedule(
            self.db, workflow_id="passive-asset-discovery", program_id="p1",
            schedule_type="daily", hour=6, minute=0)
        scheduler.pause_schedule(self.db, schedule["_id"])
        paused = self.db[WORKFLOW_SCHEDULES].find_one({"_id": schedule["_id"]})
        self.assertFalse(paused["enabled"])
        scheduler.resume_schedule(self.db, schedule["_id"])
        resumed = self.db[WORKFLOW_SCHEDULES].find_one({"_id": schedule["_id"]})
        self.assertTrue(resumed["enabled"])
        self.assertGreater(resumed["next_run_at"], NOW)


# ---------------------------------------------------------------------------
# Notification deduplication
# ---------------------------------------------------------------------------

class NotificationTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()
        seed_program(self.db)
        seed_scope_snapshot(self.db)
        seed_builtin_workflows(self.db)

    def test_notification_sent_once_per_run(self):
        run = enqueue_run(self.db, "passive-asset-discovery", program_id="p1", owner="test")
        self.db[WORKFLOW_RUNS].update_one(
            {"_id": run["_id"]},
            {"$set": {"status": RUN_COMPLETED, "discovered_assets": 3,
                      "notification_context": {"new_assets": 3}}})
        with mock.patch.object(notifier, "configured_channels", return_value=("telegram",)), \
                mock.patch.object(notifier, "send", return_value=True) as send:
            first = send_run_notification(self.db, run["_id"])
            second = send_run_notification(self.db, run["_id"])
        self.assertTrue(first["sent"])
        self.assertFalse(second["sent"])
        self.assertEqual(send.call_count, 1)


class RateLimiterTests(unittest.TestCase):
    def test_token_bucket_blocks_burst(self):
        bucket = TokenBucket(1.0, capacity=1)
        self.assertTrue(bucket.acquire())
        self.assertFalse(bucket.acquire(block=False))


if __name__ == "__main__":
    unittest.main()
