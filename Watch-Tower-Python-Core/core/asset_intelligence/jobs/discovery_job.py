"""Idempotent discovery jobs.

A job is a document in ``discovery_jobs``. Creation is idempotent on
``idempotency_key`` (program + providers + target): re-submitting the
same job returns the existing document instead of duplicating work.
Execution checks for cancellation between providers and records
per-provider progress so partial failures stay visible.
"""

from __future__ import annotations

import logging

from core.asset_intelligence.engine import AssetIntelligenceEngine
from core.asset_intelligence.models import (
    JOB_CANCELLED,
    JOB_COMPLETED,
    JOB_FAILED,
    JOB_PARTIAL,
    JOB_QUEUED,
    JOB_RUNNING,
)
from core.asset_intelligence.providers.base import ProviderError
from core.asset_intelligence.providers.registry import default_registry
from core.asset_intelligence.store import DISCOVERY_JOBS, DISCOVERY_SOURCES
from core.diff import utcnow

log = logging.getLogger(__name__)


class DiscoveryJobRunner:
    def __init__(self, db, registry=None, engine: AssetIntelligenceEngine | None = None):
        self.db = db
        self.registry = registry or default_registry()
        self.engine = engine or AssetIntelligenceEngine(db)

    def create_job(self, program: dict, providers: list[str], target: str,
                   idempotency_key: str | None = None, now=None) -> dict:
        now = now or utcnow()
        key = idempotency_key or AssetIntelligenceEngine.idempotency_key(
            program.get("_id"), providers, target
        )
        existing = self.db[DISCOVERY_JOBS].find_one({"idempotency_key": key})
        if existing is not None:
            return existing
        document = {
            "idempotency_key": key,
            "program_id": program.get("_id"),
            "source": program.get("source"),
            "slug": program.get("slug"),
            "target": target,
            "providers": list(providers),
            "status": JOB_QUEUED,
            "progress": {},
            "discovered_count": 0,
            "errors": [],
            "created_at": now,
            "updated_at": now,
            "started_at": None,
            "finished_at": None,
        }
        self.db[DISCOVERY_JOBS].insert_one(document)
        return self.db[DISCOVERY_JOBS].find_one({"idempotency_key": key})

    def cancel_job(self, job_id) -> bool:
        result = self.db[DISCOVERY_JOBS].update_one(
            {"_id": job_id, "status": {"$in": [JOB_QUEUED, JOB_RUNNING]}},
            {"$set": {"status": JOB_CANCELLED, "updated_at": utcnow()}},
        )
        return result.modified_count == 1

    def run_job(self, job_id, program: dict, now=None) -> dict:
        """Execute one job. Safe to re-run: ingestion is idempotent."""
        now = now or utcnow()
        job = self.db[DISCOVERY_JOBS].find_one({"_id": job_id})
        if job is None:
            raise ValueError("job not found")
        if job["status"] in {JOB_COMPLETED, JOB_CANCELLED}:
            return job
        self.db[DISCOVERY_JOBS].update_one({"_id": job_id}, {"$set": {"status": JOB_RUNNING, "started_at": now}})
        discovered = 0
        failures = 0
        for provider_name in job.get("providers") or []:
            current = self.db[DISCOVERY_JOBS].find_one({"_id": job_id}, {"status": 1})
            if current and current["status"] == JOB_CANCELLED:
                return self.db[DISCOVERY_JOBS].find_one({"_id": job_id})
            provider = self.registry.get(provider_name)
            if provider is None:
                failures += 1
                self._record_provider(job_id, provider_name, "unknown provider", 0)
                continue
            try:
                observations = provider.execute(job["target"], {"program": program})
            except ProviderError as exc:
                failures += 1
                self._record_provider(job_id, provider_name, str(exc), 0)
                self.db[DISCOVERY_JOBS].update_one({"_id": job_id}, {"$push": {"errors": f"{provider_name}: {exc}"}})
                continue
            for observation in observations:
                asset = self.engine.ingest_observation(observation, program=program, now=now)
                if asset is not None:
                    discovered += 1
            self._record_provider(job_id, provider_name, None, len(observations))
        status = JOB_COMPLETED if failures == 0 else JOB_PARTIAL if discovered else JOB_FAILED
        self.db[DISCOVERY_JOBS].update_one(
            {"_id": job_id},
            {"$set": {"status": status, "discovered_count": discovered, "finished_at": utcnow(), "updated_at": utcnow()}},
        )
        return self.db[DISCOVERY_JOBS].find_one({"_id": job_id})

    def _record_provider(self, job_id, provider_name: str, error: str | None, count: int) -> None:
        now = utcnow()
        self.db[DISCOVERY_JOBS].update_one(
            {"_id": job_id},
            {"$set": {f"progress.{provider_name}": {"count": count, "error": error, "finished_at": now}}},
        )
        self.db[DISCOVERY_SOURCES].update_one(
            {"provider": provider_name},
            {
                "$setOnInsert": {"provider": provider_name, "success_count": 0, "failure_count": 0},
                "$set": {"last_success_at" if error is None else "last_failure_at": now,
                         "last_error": error},
                "$inc": {"success_count" if error is None else "failure_count": 1},
            },
            upsert=True,
        )
