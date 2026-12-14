"""Recommendation generators — every generator emits evidence-backed recs.

No generator invents evidence; each recommendation cites stored
observations (scope events, asset observations, technology observations,
policy/reward events). Generators never launch workflows and never
assert vulnerabilities.
"""

from __future__ import annotations

import re
from datetime import timedelta

from core.program_intelligence.evidence_manager import dedup_key, make_evidence, sanitize_text
from core.program_intelligence.models import (
    REC_API_OPPORTUNITY, REC_AUTH_CHANGE, REC_COVERAGE_GAP, REC_NEW_APPLICATION,
    REC_NEW_SCOPE, REC_POLICY_CHANGE, REC_REASSESSMENT, REC_TECHNOLOGY_CHANGE,
)
REC_TTL_DAYS = 30
MAX_PER_CATEGORY = 25

_API_RE = re.compile(r"(/api(/|$|\?)|graphql|swagger|openapi|/rest/|/v\d+/)", re.I)
_AUTH_RE = re.compile(r"(auth|login|signin|sso|oauth|openid|saml|identity|okta|auth0|keycloak|\.well-known/openid)", re.I)
_API_TECH = {"graphql", "swagger", "openapi", "grpc", "oauth2", "postman"}
_AUTH_TECH = {"oauth", "openid", "saml", "okta", "auth0", "keycloak", "pingfederate", "azure-ad"}


def _rec(ctx, *, category, title, evidence, explanation, action, authorization="PROGRAM_LEVEL",
         asset_id=None, confidence=0.6, natural_key=None) -> dict:
    now = ctx["now"]
    pid = ctx["program"]["_id"]
    natural = natural_key or (evidence[0]["detail"][:120] if evidence else title)
    dedup = dedup_key(pid, category, natural)
    return {
        "program_id": pid,
        "asset_id": asset_id,
        "category": category,
        "title": sanitize_text(title, max_len=200),
        "explanation": sanitize_text(explanation, max_len=600),
        "recommended_next_action": sanitize_text(action, max_len=400),
        "evidence": evidence,
        "authorization": authorization,
        "confidence": round(max(0.0, min(1.0, confidence)), 3),
        "status": "OPEN",
        "dedup_key": dedup,
        "priority_score": None,  # filled by the opportunity engine
        "created_at": now,
        "updated_at": now,
        "expires_at": now + timedelta(days=REC_TTL_DAYS),
        "source": "opportunity-engine",
    }


def gen_new_scope(db, ctx) -> list[dict]:
    recs = []
    for event in ctx.get("scope_events", [])[:MAX_PER_CATEGORY]:
        if event.get("impact") != "EXPANSION":
            continue
        rule = ((event.get("detail") or {}).get("rule") or {})
        value = rule.get("value") or (event.get("detail") or {}).get("value") or "scope entry"
        ev = make_evidence("module02-scope-intelligence",
                           f"{event.get('event_type')}: {value}",
                           event.get("detected_at") or ctx["now"], ref=str(event.get("_id")))
        recs.append(_rec(ctx, category=REC_NEW_SCOPE,
                         title=f"New in-scope asset added: {value}",
                         evidence=[ev],
                         explanation=(f"The program expanded scope to include {value}. Newly added "
                                      "scope is historically the least-tested and most rewarding surface; "
                                      "it is worth reviewing first among authorized targets."),
                         action="Enumerate authorized assets under the new entry, review restrictions and eligibility, then fingerprint.",
                         authorization="IN_SCOPE", confidence=0.9,
                         natural_key=f"scope:{event.get('_id')}"))
    return recs


def gen_new_application(db, ctx) -> list[dict]:
    recs = []
    cutoff = ctx["cutoff"]
    for asset in ctx.get("assets_new", [])[:MAX_PER_CATEGORY]:
        value = asset.get("canonical_value") or "unknown"
        ev = make_evidence("module01-asset-intelligence",
                           f"asset observed via {', '.join(asset.get('providers') or ['unknown'])}: {value}",
                           asset.get("first_seen") or ctx["now"], ref=str(asset.get("_id")))
        authorization = asset.get("scope_status") or "UNKNOWN"
        recs.append(_rec(ctx, category=REC_NEW_APPLICATION,
                         title=f"Newly observed surface: {value}",
                         evidence=[ev],
                         explanation=(f"Asset {value} was first observed inside this program's linkage in the "
                                      "analysis window. New surfaces tend to be less mature and less tested."),
                         action="Review the asset manually; fingerprint technologies; map endpoints; check authorization before any testing.",
                         asset_id=asset.get("_id"), authorization=authorization,
                         confidence=0.75, natural_key=f"asset:{asset.get('_id')}"))
    return recs


def gen_api_opportunity(db, ctx) -> list[dict]:
    recs = []
    seen = 0
    for asset in ctx.get("api_assets", []):
        if seen >= MAX_PER_CATEGORY:
            break
        seen += 1
        value = asset.get("canonical_value") or "unknown"
        ev = make_evidence("module01-asset-intelligence", f"API-like surface: {value}",
                           asset.get("first_seen") or ctx["now"], ref=str(asset.get("_id")))
        recs.append(_rec(ctx, category=REC_API_OPPORTUNITY,
                         title=f"API research opportunity: {value}",
                         evidence=[ev],
                         explanation=(f"{value} exposes API-shaped behavior (path/host pattern or API technology). "
                                      "APIs concentrate authorization, object-level access and input-validation logic."),
                         action="Review API schema/auth manually; check for object-level authorization and input handling on authorized endpoints only.",
                         asset_id=asset.get("_id"),
                         authorization=asset.get("scope_status") or "UNKNOWN",
                         confidence=0.65, natural_key=f"api:{asset.get('_id')}"))
    for obs in ctx.get("api_technologies", []):
        if seen >= MAX_PER_CATEGORY:
            break
        seen += 1
        ev = make_evidence("module03-technology-intelligence",
                           f"API technology observed: {obs.get('technology')} on asset {obs.get('asset_id')}",
                           obs.get("created_at") or ctx["now"], ref=str(obs.get("_id")))
        recs.append(_rec(ctx, category=REC_API_OPPORTUNITY,
                         title=f"API technology observed: {obs.get('technology')}",
                         evidence=[ev],
                         explanation=(f"Technology '{obs.get('technology')}' indicates an API surface. "
                                      "Review its schema exposure, authentication and authorization model manually."),
                         action="Manually review API security posture on the linked authorized asset.",
                         asset_id=obs.get("asset_id"),
                         authorization=ctx.get("asset_scope", {}).get(str(obs.get("asset_id")), "UNKNOWN"),
                         confidence=0.6, natural_key=f"apitech:{obs.get('_id')}"))
    return recs


def gen_technology_change(db, ctx) -> list[dict]:
    recs = []
    for obs in ctx.get("technology_changes", [])[:MAX_PER_CATEGORY]:
        tech = obs.get("technology") or "unknown"
        version = obs.get("version")
        detail = f"technology {tech}{' v' + str(version) if version else ''} observed on asset {obs.get('asset_id')}"
        ev = make_evidence("module03-technology-intelligence", detail,
                           obs.get("created_at") or ctx["now"], ref=str(obs.get("_id")))
        updates = (obs.get("updated_at") and obs.get("created_at")
                   and obs["updated_at"] != obs["created_at"])
        kind = "changed" if updates else "newly observed"
        recs.append(_rec(ctx, category=REC_TECHNOLOGY_CHANGE,
                         title=f"Technology {kind}: {tech}",
                         evidence=[ev],
                         explanation=(f"{tech} was {kind} on an authorized asset. Technology shifts often introduce "
                                      "new attack surface or retire mitigations and deserve prompt review."),
                         action="Review the change; check advisories with qualified applicability; verify authorization before testing.",
                         asset_id=obs.get("asset_id"),
                         authorization=ctx.get("asset_scope", {}).get(str(obs.get("asset_id")), "UNKNOWN"),
                         confidence=0.6, natural_key=f"tech:{obs.get('_id')}"))
    return recs


def gen_auth_change(db, ctx) -> list[dict]:
    recs = []
    for signal in ctx.get("auth_signals", [])[:MAX_PER_CATEGORY]:
        kind = signal.get("kind")  # 'asset' | 'technology'
        if kind == "asset":
            value = signal.get("value") or "auth surface"
            ev = make_evidence("module01-asset-intelligence",
                               f"authentication-shaped asset: {value}",
                               signal.get("observed_at") or ctx["now"], ref=str(signal.get("asset_id")))
            asset_id, authz = signal.get("asset_id"), signal.get("scope_status") or "UNKNOWN"
            title = f"Authentication surface: {value}"
        else:
            value = signal.get("technology") or "auth technology"
            ev = make_evidence("module03-technology-intelligence",
                               f"authentication technology observed: {value}",
                               signal.get("observed_at") or ctx["now"], ref=str(signal.get("obs_id")))
            asset_id = signal.get("asset_id")
            authz = ctx.get("asset_scope", {}).get(str(asset_id), "UNKNOWN")
            title = f"Authentication technology: {value}"
        recs.append(_rec(ctx, category=REC_AUTH_CHANGE,
                         title=title,
                         evidence=[ev],
                         explanation=("Authentication-related surface appeared or changed. Identity logic concentrates "
                                      "high-impact flaws (session handling, token validation, object-level access)."),
                         action="Manually review authentication/authorization flows on the authorized target; verify MFA, session and reset paths.",
                         asset_id=asset_id, authorization=authz, confidence=0.6,
                         natural_key=f"auth:{kind}:{signal.get('id')}"))
    return recs


def gen_coverage_gap(db, ctx) -> list[dict]:
    recs = []
    for gap in (ctx.get("coverage") or {}).get("gaps", [])[:MAX_PER_CATEGORY]:
        state = gap.get("state") or "UNCERTAIN"
        if state == "UNAVAILABLE":
            continue
        ev = make_evidence("module06-coverage-analyzer",
                           f"in-scope entry '{gap.get('entry')}' — {state}",
                           ctx["now"])
        recs.append(_rec(ctx, category=REC_COVERAGE_GAP,
                         title=f"Underexplored scope: {gap.get('entry')}",
                         evidence=[ev],
                         explanation=(f"In-scope entry '{gap.get('entry')}' has not been resolved to an investigated "
                                      f"asset ({state}). Coverage gaps are the clearest signal of where authorized "
                                      "research time is currently underspent."),
                         action=gap.get("suggested_action") or "Review the gap and schedule authorized discovery.",
                         authorization="IN_SCOPE", confidence=0.8,
                         natural_key=f"gap:{gap.get('entry')}:{state}"))
    return recs


def gen_policy_change(db, ctx) -> list[dict]:
    recs = []
    for event in ctx.get("policy_events", [])[:MAX_PER_CATEGORY]:
        event_type = event.get("event_type") or "POLICY_CHANGED"
        ev = make_evidence("module06-program-intelligence",
                           f"{event_type}: {event.get('summary') or ''}",
                           event.get("occurred_at") or ctx["now"], ref=str(event.get("_id")))
        recs.append(_rec(ctx, category=REC_POLICY_CHANGE,
                         title=f"Program policy/reward change: {event_type}",
                         evidence=[ev],
                         explanation=("The program changed its reward/policy/status terms. Policy changes alter "
                                      "eligibility, safe-harbor coverage and what is worth researching before and after."),
                         action="Re-read the published program policy; confirm testing rules and reward eligibility before any further work.",
                         authorization="PROGRAM_LEVEL", confidence=0.9,
                         natural_key=f"policy:{event.get('_id')}"))
    return recs


def gen_reassessment(db, ctx) -> list[dict]:
    """Revisit older changes that were never turned into research."""
    recs = []
    cutoff_old = ctx["now"] - timedelta(days=14)
    cutoff_floor = ctx["now"] - timedelta(days=180)
    for change in ctx.get("historical_changes", [])[:5]:
        at = change.get("at")
        if at is None or at >= cutoff_old or at < cutoff_floor:
            continue
        ev = make_evidence(change.get("source") or "history",
                           f"change not reassessed: {change.get('type')}",
                           at, ref=str(change.get("id")))
        recs.append(_rec(ctx, category=REC_REASSESSMENT,
                         title=f"Reassess earlier change: {change.get('type')}",
                         evidence=[ev],
                         explanation=("A historical program change was never converted into research activity. "
                                      "Older changes are commonly overlooked once the initial wave of attention fades."),
                         action="Review the historical change against current assets; decide whether research is warranted now.",
                         authorization=change.get("authorization", "PROGRAM_LEVEL"),
                         confidence=0.6, natural_key=f"reassess:{change.get('id')}"))
    return recs


GENERATORS = (
    gen_new_scope,
    gen_new_application,
    gen_api_opportunity,
    gen_technology_change,
    gen_auth_change,
    gen_coverage_gap,
    gen_policy_change,
    gen_reassessment,
)
