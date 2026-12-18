# Module 7 implementation plan (repository-specific)

> **Implementation status (branch `arena/694797eb-watch-tower`, 2026-12-18):**
> all six staged items are implemented and lint/test-covered in this tree —
> Python findings core + Module 4/6 adapters + CVSS (`cvss` library) +
> findings digest notifications; Laravel auth (`/auth/login|logout|me`),
> operator grant administration (`/admin/access-grants`,
> `watchtower:grant`), the full findings API (lifecycle, validation,
> evidence, notes, assign, duplicates/merge/separate/mark-related,
> versioned reports + exports) with deny-by-default program gates; Vue
> `/login`, `/findings`, `/findings/{id}`, `/grants` with route guard and
> 401 handling. CI gained an `api-security-tests` job (PHP 8.3 + `mongo:7`)
> running `AuthApiTest`, `FindingsApiTest` and
> `ProgramEvidenceAuthorizationTest`. Deviations from the plan text below:
> bulk multi-finding merge was not built (single-pair merge/separate with
> provenance is), PDF/AI remain disabled, and runtime verification of the
> Laravel tests happens in CI because this sandbox has no PHP/MongoDB.

## Inspection findings

- Python modules live in `Watch-Tower-Python-Core/core/`; `monitor.py` orchestrates collector cycles. Modules 1–6 have additive MongoDB collections and indexes, but Module 6 Laravel integration has not been runtime-tested in this environment.
- `intelligence_events` retain provenance to the original source. Module 5 stores bounded inline `workflow_artifacts`; `SAFE_CHECK_FINDINGS` contain scanner records and a program/run reference, not confirmed vulnerabilities. Existing artifact storage is inline and capped, not a large-artifact storage service.
- Module 2's scope evaluator is the authority for program-specific target checks; Module 5 has a stricter execution gate. Global asset `scope_status` alone cannot prove authorization for a specific program or URL.
- Module 6 recommendations and technology/advisory data are research leads and context, not proof of exploitability. Existing evidence helpers are not a comprehensive secret-redaction boundary.
- Laravel API routes are mostly throttled but unauthenticated. Sanctum is installed and `/api/user` uses `auth:sanctum`, but the User model has no roles, program membership, or existing evidence authorization policies. No safe evidence API can be exposed until these controls exist and have been tested end-to-end. The Vue client has no established authenticated researcher workflow.
- The sandbox currently has no PHP, Composer, or MongoDB server, so Laravel/runtime and real database tests require another environment. Python uses mongomock and Vue uses Vitest.

## Staged implementation

1. Add an isolated, passive Python findings core with strict normalization, deterministic identity, bounded redacted evidence, provenance, indexing, fail-closed scope and idempotent ingestion. Do not expose sensitive data through existing unauthenticated endpoints. Preserve source records in their original collections rather than copying unredacted payloads.
2. Implement passive evidence assessment, independent severity and explainable confidence; append-only history and explicit lifecycle transitions. No network requests, exploits, or automatic confirmation. Add relationship review and evidence-preserving merge/separation only with concurrency-safe semantics.
3. Build report drafts from explicitly supplied researcher content, with clear missing-section labels, escaping and no auto-submission. Block report readiness unless current program-specific scope authorization is verified.
4. Integrate stored safe-check artifacts and selectively identified intelligence events/recommendations, avoiding auto-classification of all changes as vulnerabilities. Add idempotency and tests against actual schemas. Correlations remain supporting context.
5. Design and implement authenticated users, roles, program grants and evidence authorization before adding Laravel endpoints; apply auth, per-program authorization, throttling, redaction, audit and safe artifact access to every route. Test denial as well as permitted access on real Laravel/MongoDB.
6. Add Vue review, evidence, relationship and editable reporting views only against secured real endpoints. Add notifications that exclude evidence content and obey preferences, plus integration/security tests and operator documentation. Optional AI and PDF remain disabled unless a safe supported integration exists.

Each stage must describe what is implemented versus unavailable; no mock UI or silent security bypass is a substitute for the required access control. Existing dirty work from Modules 1–6 must be preserved.

## Security hardening progress

Two existing Recon artifact routes now require `auth:sanctum` and a server-managed, non-revoked `program_access_grants` record (`user_id` and `program_id` strings, role `researcher` or `admin`). `viewer` is insufficient for raw artifacts; there is no global admin bypass. The list query is constrained to granted program IDs, and the run-artifact route checks the run's stored program and filters artifacts to that program. Audit entries are best effort through existing Recon logging. These changes are **not runtime-verified** in this sandbox; login, account provisioning, Sanctum token persistence and grant management remain unimplemented/unverified. Other pre-existing API routes, including event and run metadata, have not been comprehensively protected and may contain sensitive data. Do not expose this deployment to untrusted users or treat these two protections as application-wide authorization.

The Python foundation now has a conservative scheme/port/path check around the existing scope evaluator and internal in-memory draft rendering in Markdown, escaped HTML and JSON, plus independent severity metadata. Report draft inputs must already be sanitized and access-controlled; storage, edit API, report readiness, CVSS calculation, PDF and platform submission are not implemented. Malicious Markdown links still require a safe renderer. No Module 7 API or Vue pages have been exposed. Laravel tests were added for guest denial and program isolation, but cannot be run here without PHP/Composer/MongoDB.
