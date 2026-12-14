"""Technology intelligence orchestrator.

Passive by default: analysis of already-authorized signals and of
stored Module 01 observations. Active HTTP fingerprinting only runs
through :meth:`fingerprint_asset`, which requires the Module 02
scope evaluator to say IN_SCOPE *at observation time*.
"""

from __future__ import annotations

import logging

from core.fingerprinting.http_client import BoundedHttpClient, FetchError
from core.fingerprinting.providers.base import FingerprintProviderError
from core.fingerprinting.registry import build_providers
from core.fingerprinting.security import TargetValidationError
from core.technology_intelligence import confidence as confidence_engine
from core.technology_intelligence import history, versions
from core.technology_intelligence.models import (
    Detection, EVENT_CATEGORY_CHANGED, EVENT_CONFIDENCE_CHANGED,
    EVENT_CONFLICT_DETECTED, EVENT_FIRST_SEEN, EVENT_PROVIDER_FAILED,
    EVENT_REDISCOVERED, EVENT_REMOVED, EVENT_VERSION_CHANGED,
    METHOD_ACTIVE_HTTP, OBS_ACTIVE, OBS_REMOVED, OBS_STALE, utcnow,
)
from core.technology_intelligence.signatures import SignatureEngine
from core.technology_intelligence.store import (
    TECHNOLOGY_CATALOG, TECHNOLOGY_OBSERVATIONS, TECHNOLOGY_PROVIDER_STATUS,
    TECHNOLOGY_VERSIONS, ensure_collections, sync_signatures,
)

log = logging.getLogger(__name__)

LEGACY_TECHNOLOGIES = "technologies"  # Module 01 collection, kept in sync

DEFAULT_SETTINGS = {
    "confidence_change_threshold": 0.15,
    "removal_miss_threshold": 3,
    "fetch_timeout": 10,
    "fetch_max_bytes": 512_000,
    "fetch_max_redirects": 3,
    "custom_signature_path": None,
    "confidence_weights": None,
}


class AuthorizationDenied(PermissionError):
    """Active fingerprinting refused: the asset is not IN_SCOPE."""


class TechnologyIntelligenceEngine:
    def __init__(self, db, *, settings: dict | None = None, http_client=None,
                 signature_engine: SignatureEngine | None = None, providers=None):
        self.db = db
        self.settings = {**DEFAULT_SETTINGS, **(settings or {})}
        ensure_collections(db)
        self.signature_engine = signature_engine or SignatureEngine(
            custom_path=self.settings["custom_signature_path"])
        sync_signatures(db, self.signature_engine.signatures + self.signature_engine.disabled)
        self.providers = providers if providers is not None else build_providers(
            self.signature_engine, db)
        self.http_client = http_client or BoundedHttpClient(
            timeout=self.settings["fetch_timeout"],
            max_bytes=self.settings["fetch_max_bytes"],
            max_redirects=self.settings["fetch_max_redirects"],
        )

    # ------------------------------------------------------------------
    # scope authorization (Module 02 is the source of truth)
    # ------------------------------------------------------------------
    def scope_evaluator(self, program_id):
        from core.scope_intelligence.snapshots import SnapshotManager
        from core.scope_intelligence.evaluator import ScopeEvaluator
        snapshot = SnapshotManager(self.db).latest(program_id)
        if snapshot is None:
            return None
        return ScopeEvaluator.from_snapshot(snapshot)

    def authorize_active(self, hostname: str, *, program_id) -> dict:
        """Raise :class:`AuthorizationDenied` unless IN_SCOPE right now."""
        evaluator = self.scope_evaluator(program_id)
        if evaluator is None:
            raise AuthorizationDenied(
                f"no scope snapshot for program {program_id}; active fingerprinting of "
                f"{hostname} denied (unknown scope is not authorization)")
        result = evaluator.evaluate(hostname, "SUBDOMAIN")
        if result["scope_status"] != "IN_SCOPE":
            raise AuthorizationDenied(
                f"{hostname} is {result['scope_status']} for program {program_id}: "
                f"{result['reason']} — active fingerprinting denied")
        return result

    # ------------------------------------------------------------------
    # provider execution with fault isolation
    # ------------------------------------------------------------------
    def _run_providers(self, target: str, context: dict, *, now=None,
                       providers=None) -> tuple[list[Detection], list[str]]:
        now = now or utcnow()
        detections: list[Detection] = []
        failed: list[str] = []
        for provider in (providers if providers is not None else self.providers):
            try:
                detections.extend(provider.execute(target, context))
                self._record_provider_status(provider, True, "", now=now)
            except FingerprintProviderError as exc:
                failed.append(provider.name)
                self._record_provider_status(provider, False, str(exc), now=now)
                history.record(self.db, history.make_event(
                    EVENT_PROVIDER_FAILED, asset_id=context.get("asset_id"),
                    hostname=target, provider=provider.name,
                    detail={"error": str(exc)[:500],
                            "note": "provider failure is observation noise, not technology change"},
                    program_id=context.get("program_id"), now=now))
                log.warning("provider %s failed for %s (isolated): %s", provider.name, target, exc)
        return detections, failed

    def _record_provider_status(self, provider, ok: bool, detail: str, *, now=None) -> None:
        now = now or utcnow()
        status = provider.get_status()
        update = {
            "$set": {"provider": provider.name, "version": provider.version,
                     "configured": status["configured"], "available": ok,
                     "detail": (detail or status["detail"])[:500], "last_run_at": now},
            "$setOnInsert": {"created_at": now},
        }
        if ok:
            update["$set"]["last_success_at"] = now
            update["$set"]["consecutive_failures"] = 0
        else:
            update["$inc"] = {"consecutive_failures": 1}
        self.db[TECHNOLOGY_PROVIDER_STATUS].update_one(
            {"provider": provider.name}, update, upsert=True)

    # ------------------------------------------------------------------
    # detection merge + persistence
    # ------------------------------------------------------------------
    @staticmethod
    def merge_detections(detections: list[Detection]) -> dict[str, dict]:
        """Group detections per technology and keep every signal."""
        groups: dict[str, dict] = {}
        for det in detections:
            if not det.technology:
                continue
            group = groups.setdefault(det.key(), {
                "technology": det.technology, "detections": [], "matches": [],
            })
            group["detections"].append(det)
            group["matches"].append({
                "signature_id": (det.signature_ids or [None])[0],
                "match_type": (det.evidence[0]["kind"] if det.evidence else None),
                "confidence_weight": det.confidence,
                "category": det.category,
                "provider": det.provider,
                "technology": det.technology,
            })
        return groups

    def ingest(self, asset: dict, detections: list[Detection], *,
               program_id=None, scope_result: dict | None = None,
               detection_method: str | None = None, complete_run: bool = False,
               now=None) -> dict:
        """Persist merged detections for one asset. Idempotent."""
        now = now or utcnow()
        asset_id = asset["_id"]
        hostname = asset.get("canonical_value") or asset.get("display_value") or ""
        summary = {"technologies": 0, "events": 0, "new": 0}
        seen_keys: set[str] = set()

        for key, group in self.merge_detections(detections).items():
            seen_keys.add(key)
            scored = confidence_engine.score(
                group["matches"], weights=self.settings["confidence_weights"])
            category = confidence_engine.dominant_category(group["matches"]) or "WEB_SERVER"
            version_record = None
            for det in group["detections"]:
                if det.version:
                    version_record = versions.pick_best(version_record, {
                        "version": det.version, "precision": det.version_precision,
                        "confidence": det.confidence,
                        "method": det.detection_method, "provider": det.provider,
                        "evidence": det.evidence[:1],
                    })
            evidence = [e for det in group["detections"] for e in det.evidence][:20]
            providers = sorted({det.provider for det in group["detections"] if det.provider})
            signature_ids = sorted({s for det in group["detections"] for s in det.signature_ids})
            auth_kinds = sorted({det.auth_kind for det in group["detections"] if det.auth_kind})
            method = detection_method or group["detections"][0].detection_method

            events = self._upsert_observation(
                asset_id=asset_id, hostname=hostname, program_id=program_id,
                technology=group["technology"], category=category,
                confidence=scored["confidence"], breakdown=scored["breakdown"],
                conflict=scored["conflict"], version_record=version_record,
                evidence=evidence, providers=providers, signature_ids=signature_ids,
                auth_kind=(auth_kinds[0] if auth_kinds else None),
                detection_method=method, scope_result=scope_result, now=now)
            summary["technologies"] += 1
            summary["events"] += len(events)
            summary["new"] += sum(1 for e in events if e["event_type"] == EVENT_FIRST_SEEN)

        if complete_run:
            summary["events"] += self._track_misses(asset_id, hostname, program_id,
                                                    seen_keys, now=now)
        return summary

    def _upsert_observation(self, *, asset_id, hostname, program_id, technology,
                            category, confidence, breakdown, conflict, version_record,
                            evidence, providers, signature_ids, auth_kind,
                            detection_method, scope_result, now) -> list[dict]:
        key = technology.lower()
        col = self.db[TECHNOLOGY_OBSERVATIONS]
        previous = col.find_one({"asset_id": asset_id, "technology": key})
        events: list[dict] = []
        display_version = (version_record or {}).get("version")
        display_precision = (version_record or {}).get("precision", "UNKNOWN")
        if display_version is None and previous is not None and previous.get("version"):
            # Missing version evidence is not a version change — keep
            # the last version that had evidence.
            display_version = previous.get("version")
            display_precision = previous.get("version_precision", "UNKNOWN")
        scope_status = (scope_result or {}).get("scope_status", "UNKNOWN")
        scope_version = (scope_result or {}).get("scope_version")

        base = {
            "display_name": technology, "category": category,
            "version": display_version,
            "version_precision": display_precision,
            "confidence": confidence, "confidence_breakdown": breakdown,
            "conflict": conflict, "evidence": evidence, "providers": providers,
            "signature_ids": signature_ids, "auth_kind": auth_kind,
            "detection_method": detection_method,
            "scope_status_at_observation": scope_status,
            "scope_version_at_observation": scope_version,
            "status": OBS_ACTIVE, "miss_count": 0, "last_seen": now, "updated_at": now,
        }
        if program_id is not None:
            base["program_id"] = program_id

        col.update_one(
            {"asset_id": asset_id, "technology": key},
            {"$set": base,
             "$setOnInsert": {"asset_id": asset_id, "technology": key,
                              "hostname": hostname, "first_seen": now, "created_at": now}},
            upsert=True)

        if previous is None:
            events.append(history.make_event(
                EVENT_FIRST_SEEN, asset_id=asset_id, technology=key, hostname=hostname,
                program_id=program_id,
                new={"category": category, "version": display_version, "confidence": confidence},
                detail={"providers": providers}, now=now))
        else:
            if previous.get("status") in (OBS_STALE, OBS_REMOVED):
                events.append(history.make_event(
                    EVENT_REDISCOVERED, asset_id=asset_id, technology=key, hostname=hostname,
                    program_id=program_id, old={"status": previous.get("status")},
                    new={"status": OBS_ACTIVE, "confidence": confidence}, now=now))
            old_version = previous.get("version")
            if display_version and old_version and display_version != old_version:
                events.append(history.make_event(
                    EVENT_VERSION_CHANGED, asset_id=asset_id, technology=key,
                    hostname=hostname, program_id=program_id,
                    old={"version": old_version}, new={"version": display_version},
                    detail={"precision": (version_record or {}).get("precision")}, now=now))
            delta = abs(float(previous.get("confidence") or 0) - confidence)
            if delta >= self.settings["confidence_change_threshold"]:
                events.append(history.make_event(
                    EVENT_CONFIDENCE_CHANGED, asset_id=asset_id, technology=key,
                    hostname=hostname, program_id=program_id,
                    old={"confidence": previous.get("confidence")},
                    new={"confidence": confidence}, now=now))
            if previous.get("category") and previous["category"] != category:
                events.append(history.make_event(
                    EVENT_CATEGORY_CHANGED, asset_id=asset_id, technology=key,
                    hostname=hostname, program_id=program_id,
                    old={"category": previous["category"]}, new={"category": category}, now=now))
        if conflict and (previous is None or (previous.get("conflict") or {}).get(
                "categories") != conflict.get("categories")):
            events.append(history.make_event(
                EVENT_CONFLICT_DETECTED, asset_id=asset_id, technology=key,
                hostname=hostname, program_id=program_id, new=conflict,
                detail={"note": "conflicting signals preserved, not silently resolved"}, now=now))

        history.record_many(self.db, events)
        self._record_version(asset_id, key, version_record, now=now)
        self._sync_catalog(technology, category, display_version, now=now)
        self._sync_legacy(asset_id, key, category, display_version, detection_method,
                          evidence, confidence, now=now)
        return events

    def _record_version(self, asset_id, technology, version_record, *, now) -> None:
        if not version_record or not version_record.get("version"):
            return
        self.db[TECHNOLOGY_VERSIONS].update_one(
            {"asset_id": asset_id, "technology": technology,
             "version": version_record["version"]},
            {"$set": {"precision": version_record.get("precision"),
                      "confidence": float(version_record.get("confidence") or 0),
                      "detection_method": version_record.get("method"),
                      "provider": version_record.get("provider"),
                      "evidence": version_record.get("evidence") or [],
                      "last_seen": now, "active": True},
             "$setOnInsert": {"asset_id": asset_id, "technology": technology,
                              "version": version_record["version"], "first_seen": now}},
            upsert=True)
        # Older versions remain in history but are no longer "active".
        self.db[TECHNOLOGY_VERSIONS].update_many(
            {"asset_id": asset_id, "technology": technology,
             "version": {"$ne": version_record["version"]}},
            {"$set": {"active": False}})

    def _sync_catalog(self, technology, category, version, *, now) -> None:
        update = {
            "$set": {"display_name": technology, "category": category, "last_observed": now},
            "$setOnInsert": {"name": technology.lower(), "first_observed": now,
                             "created_at": now},
        }
        if version:
            update["$addToSet"] = {"versions_seen": version}
        self.db[TECHNOLOGY_CATALOG].update_one(
            {"name": technology.lower()}, update, upsert=True)

    def _sync_legacy(self, asset_id, name, category, version, method, evidence,
                     confidence, *, now) -> None:
        """Keep the Module 01 ``technologies`` collection coherent."""
        self.db[LEGACY_TECHNOLOGIES].update_one(
            {"asset_id": asset_id, "name": name, "version": version or ""},
            {"$setOnInsert": {"asset_id": asset_id, "name": name, "first_seen": now},
             "$set": {"category": category, "version": version,
                      "detection_method": method,
                      "evidence": (evidence[0]["value"] if evidence else None),
                      "confidence": float(confidence), "last_seen": now}},
            upsert=True)

    def _track_misses(self, asset_id, hostname, program_id, seen_keys, *, now) -> int:
        """Absence of evidence is not evidence of absence.

        Unseen observations accumulate ``miss_count``; only after the
        configurable threshold do they become REMOVED_FROM_OBSERVATION
        (STALE in between), and history is never deleted.
        """
        threshold = int(self.settings["removal_miss_threshold"])
        emitted = 0
        for obs in self.db[TECHNOLOGY_OBSERVATIONS].find(
                {"asset_id": asset_id, "status": {"$in": [OBS_ACTIVE, OBS_STALE]}}):
            if obs["technology"] in seen_keys:
                continue
            misses = int(obs.get("miss_count") or 0) + 1
            status = OBS_REMOVED if misses >= threshold else OBS_STALE
            self.db[TECHNOLOGY_OBSERVATIONS].update_one(
                {"_id": obs["_id"]},
                {"$set": {"miss_count": misses, "status": status, "updated_at": now}})
            if status == OBS_REMOVED and obs.get("status") != OBS_REMOVED:
                history.record(self.db, history.make_event(
                    EVENT_REMOVED, asset_id=asset_id, technology=obs["technology"],
                    hostname=hostname, program_id=program_id,
                    old={"status": obs.get("status"), "confidence": obs.get("confidence")},
                    detail={"miss_count": misses, "threshold": threshold,
                            "note": "no longer observed; this does not prove the "
                                    "technology was removed from the asset"},
                    now=now))
                emitted += 1
        return emitted

    # ------------------------------------------------------------------
    # passive + active entry points
    # ------------------------------------------------------------------
    def analyze_passive(self, asset: dict, *, program_id=None, signals: dict | None = None,
                        now=None) -> dict:
        """Passive run: stored TLS/DNS data plus any supplied signals."""
        now = now or utcnow()
        hostname = asset.get("canonical_value") or ""
        context = {"asset_id": asset["_id"], "program_id": program_id,
                   "signals": signals or {}}
        detections, failed = self._run_providers(hostname, context, now=now)
        scope_result = None
        if program_id is not None:
            evaluator = self.scope_evaluator(program_id)
            if evaluator is not None:
                scope_result = evaluator.evaluate(hostname, "SUBDOMAIN")
        summary = self.ingest(asset, detections, program_id=program_id,
                              scope_result=scope_result, complete_run=bool(signals), now=now)
        summary["failed_providers"] = failed
        return summary

    def fingerprint_asset(self, asset: dict, *, program_id, now=None) -> dict:
        """Active HTTP fingerprinting — scope-gated, bounded, read-only."""
        now = now or utcnow()
        hostname = asset.get("canonical_value") or ""
        scope_result = self.authorize_active(hostname, program_id=program_id)

        def authorize(host: str) -> None:
            # Every hop (initial + redirects) must be IN_SCOPE.
            self.authorize_active(host, program_id=program_id)

        url = f"https://{hostname}/"
        try:
            fetched = self.http_client.fetch(url, authorize=authorize)
        except (FetchError, TargetValidationError) as exc:
            try:
                fetched = self.http_client.fetch(f"http://{hostname}/", authorize=authorize)
            except (FetchError, TargetValidationError):
                raise FetchError(f"fingerprint fetch failed for {hostname}: {exc}") from exc

        signals = {
            "url": fetched.final_url, "status": fetched.status,
            "headers": fetched.headers, "html": fetched.body,
            "cookies": fetched.cookies,
        }
        context = {"asset_id": asset["_id"], "program_id": program_id,
                   "signals": signals, "detection_method": METHOD_ACTIVE_HTTP}
        detections, failed = self._run_providers(hostname, context, now=now)
        summary = self.ingest(asset, detections, program_id=program_id,
                              scope_result=scope_result,
                              detection_method=METHOD_ACTIVE_HTTP,
                              complete_run=True, now=now)
        summary["failed_providers"] = failed
        summary["fetched"] = {"status": fetched.status, "final_url": fetched.final_url,
                              "truncated": fetched.truncated,
                              "redirects": len(fetched.redirect_chain)}
        return summary

    # ------------------------------------------------------------------
    def stats(self) -> dict:
        return {
            "catalog": self.db[TECHNOLOGY_CATALOG].count_documents({}),
            "observations": self.db[TECHNOLOGY_OBSERVATIONS].count_documents({}),
            "active_observations": self.db[TECHNOLOGY_OBSERVATIONS].count_documents(
                {"status": OBS_ACTIVE}),
            "versions": self.db[TECHNOLOGY_VERSIONS].count_documents({}),
            "events": self.db["technology_events"].count_documents({}),
            "advisories": self.db["technology_advisories"].count_documents({}),
            "jobs": self.db["fingerprint_jobs"].count_documents({}),
            "signatures": len(self.signature_engine.signatures),
            "signatures_disabled": len(self.signature_engine.disabled),
        }
