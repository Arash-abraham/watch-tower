"""Scope-gated fingerprint job queue.

Jobs are the ONLY path to active fingerprinting. Creation is
idempotent (an identical QUEUED job is returned, not duplicated),
execution re-checks scope authorization at run time, failures retry
up to a bounded attempt count, and per-asset refresh intervals stop
needless re-fingerprinting.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from core.technology_intelligence.engine import AuthorizationDenied
from core.technology_intelligence.models import (
    JOB_CANCELLED, JOB_FAILED, JOB_QUEUED, JOB_RUNNING, JOB_SUCCESS, utcnow,
)
from core.technology_intelligence.store import FINGERPRINT_JOBS, TECHNOLOGY_OBSERVATIONS

log = logging.getLogger(__name__)

JOB_TYPE_ASSET = "ASSET"
JOB_TYPE_PROGRAM = "PROGRAM"

DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_PROGRAM_ASSET_LIMIT = 25


class FingerprintJobQueue:
    def __init__(self, db, engine, *, max_attempts: int = DEFAULT_MAX_ATTEMPTS,
                 program_asset_limit: int = DEFAULT_PROGRAM_ASSET_LIMIT,
                 refresh_interval_hours: int = 24):
        self.db = db
        self.engine = engine
        self.max_attempts = max_attempts
        self.program_asset_limit = program_asset_limit
        self.refresh_interval_hours = refresh_interval_hours

    # -- creation ---------------------------------------------------------
    def enqueue_asset(self, asset_id, *, program_id, priority: int = 50,
                      requested_by: str = "system", now=None) -> tuple[dict, bool]:
        """Queue one asset job. Returns ``(job, created)``."""
        now = now or utcnow()
        existing = self.db[FINGERPRINT_JOBS].find_one(
            {"job_type": JOB_TYPE_ASSET, "asset_id": asset_id,
             "status": {"$in": [JOB_QUEUED, JOB_RUNNING]}})
        if existing:
            return existing, False
        job = {
            "job_type": JOB_TYPE_ASSET, "asset_id": asset_id, "program_id": program_id,
            "status": JOB_QUEUED, "priority": int(priority), "requested_by": requested_by,
            "attempts": 0, "max_attempts": self.max_attempts, "error": None,
            "result_summary": None, "created_at": now, "started_at": None,
            "finished_at": None,
        }
        job["_id"] = self.db[FINGERPRINT_JOBS].insert_one(job).inserted_id
        return job, True

    def enqueue_program(self, program_id, *, priority: int = 40,
                        requested_by: str = "system", now=None) -> tuple[dict, bool]:
        now = now or utcnow()
        existing = self.db[FINGERPRINT_JOBS].find_one(
            {"job_type": JOB_TYPE_PROGRAM, "program_id": program_id,
             "status": {"$in": [JOB_QUEUED, JOB_RUNNING]}})
        if existing:
            return existing, False
        job = {
            "job_type": JOB_TYPE_PROGRAM, "asset_id": None, "program_id": program_id,
            "status": JOB_QUEUED, "priority": int(priority), "requested_by": requested_by,
            "attempts": 0, "max_attempts": self.max_attempts, "error": None,
            "result_summary": None, "created_at": now, "started_at": None,
            "finished_at": None,
        }
        job["_id"] = self.db[FINGERPRINT_JOBS].insert_one(job).inserted_id
        return job, True

    def cancel(self, job_id, *, now=None) -> dict | None:
        now = now or utcnow()
        self.db[FINGERPRINT_JOBS].update_one(
            {"_id": job_id, "status": {"$in": [JOB_QUEUED, JOB_RUNNING]}},
            {"$set": {"status": JOB_CANCELLED, "finished_at": now}})
        return self.db[FINGERPRINT_JOBS].find_one({"_id": job_id})

    # -- execution ----------------------------------------------------------
    def _recently_fingerprinted(self, asset_id, now) -> bool:
        if self.refresh_interval_hours <= 0:
            return False
        cutoff = now - timedelta(hours=self.refresh_interval_hours)
        return self.db[TECHNOLOGY_OBSERVATIONS].find_one(
            {"asset_id": asset_id, "detection_method": "ACTIVE_HTTP",
             "last_seen": {"$gte": cutoff}}) is not None

    def _claim_next(self, now) -> dict | None:
        job = self.db[FINGERPRINT_JOBS].find_one(
            {"status": JOB_QUEUED}, sort=[("priority", -1), ("created_at", 1)])
        if job is None:
            return None
        self.db[FINGERPRINT_JOBS].update_one(
            {"_id": job["_id"], "status": JOB_QUEUED},
            {"$set": {"status": JOB_RUNNING, "started_at": now},
             "$inc": {"attempts": 1}})
        return self.db[FINGERPRINT_JOBS].find_one({"_id": job["_id"]})

    def _finish(self, job, *, status, error=None, summary=None, now=None) -> None:
        now = now or utcnow()
        if status == JOB_FAILED and job["attempts"] < job.get("max_attempts", self.max_attempts):
            # retry queue: back to QUEUED, error preserved
            self.db[FINGERPRINT_JOBS].update_one(
                {"_id": job["_id"]},
                {"$set": {"status": JOB_QUEUED, "error": (error or "")[:500]}})
            return
        self.db[FINGERPRINT_JOBS].update_one(
            {"_id": job["_id"]},
            {"$set": {"status": status, "error": (error or None) and str(error)[:500],
                      "result_summary": summary, "finished_at": now}})

    def _run_asset_job(self, job, now) -> tuple[str, str | None, dict | None]:
        from core.asset_intelligence.store import ASSETS
        asset = self.db[ASSETS].find_one({"_id": job["asset_id"]})
        if asset is None:
            return JOB_FAILED, "asset not found", None
        if self._recently_fingerprinted(asset["_id"], now):
            return JOB_SUCCESS, None, {"skipped": "fingerprinted within refresh interval"}
        try:
            summary = self.engine.fingerprint_asset(asset, program_id=job["program_id"], now=now)
            return JOB_SUCCESS, None, summary
        except AuthorizationDenied as exc:
            # Not retryable: scope said no.
            return JOB_CANCELLED, str(exc), None
        except Exception as exc:  # noqa: BLE001 - job isolation
            return JOB_FAILED, str(exc), None

    def _run_program_job(self, job, now) -> tuple[str, str | None, dict | None]:
        from core.asset_intelligence.store import ASSETS
        evaluator = self.engine.scope_evaluator(job["program_id"])
        if evaluator is None:
            return JOB_CANCELLED, "no scope snapshot for program; nothing is authorized", None
        assets = list(self.db[ASSETS].find(
            {"asset_type": "SUBDOMAIN", "program_ids": job["program_id"],
             "status": {"$ne": "INACTIVE"}}).limit(self.program_asset_limit * 4))
        summary = {"assets_considered": len(assets), "fingerprinted": 0,
                   "skipped_out_of_scope": 0, "skipped_recent": 0, "failed": 0}
        processed = 0
        for asset in assets:
            if processed >= self.program_asset_limit:
                break
            hostname = asset.get("canonical_value") or ""
            if evaluator.evaluate(hostname, "SUBDOMAIN")["scope_status"] != "IN_SCOPE":
                summary["skipped_out_of_scope"] += 1
                continue
            if self._recently_fingerprinted(asset["_id"], now):
                summary["skipped_recent"] += 1
                continue
            processed += 1
            try:
                self.engine.fingerprint_asset(asset, program_id=job["program_id"], now=now)
                summary["fingerprinted"] += 1
            except (AuthorizationDenied, Exception) as exc:  # noqa: BLE001
                summary["failed"] += 1
                log.warning("program job %s: asset %s failed: %s", job["_id"], hostname, exc)
        return JOB_SUCCESS, None, summary

    def drain(self, *, limit: int = 10, now=None) -> dict:
        """Process up to ``limit`` queued jobs, priority first."""
        now = now or utcnow()
        stats = {"processed": 0, "succeeded": 0, "failed": 0, "cancelled": 0}
        for _ in range(limit):
            job = self._claim_next(now)
            if job is None:
                break
            stats["processed"] += 1
            if job["job_type"] == JOB_TYPE_PROGRAM:
                status, error, summary = self._run_program_job(job, now)
            else:
                status, error, summary = self._run_asset_job(job, now)
            self._finish(job, status=status, error=error, summary=summary, now=now)
            key = {JOB_SUCCESS: "succeeded", JOB_FAILED: "failed",
                   JOB_CANCELLED: "cancelled"}.get(status)
            if key:
                stats[key] += 1
        return stats
