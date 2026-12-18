<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\FindingNoteResource;
use App\Http\Resources\FindingRelationshipResource;
use App\Http\Resources\FindingResource;
use App\Http\Resources\FindingValidationResource;
use App\Models\Asset;
use App\Models\Finding;
use App\Models\FindingEvidence;
use App\Models\FindingNote;
use App\Models\FindingObservation;
use App\Models\FindingRecommendation;
use App\Models\FindingRelationship;
use App\Models\FindingReport;
use App\Models\FindingValidationHistory;
use App\Models\Program;
use App\Models\ProgramAccessGrant;
use App\Models\ScopeSnapshot;
use App\Models\User;
use App\Support\Findings;
use App\Support\Mongo;
use App\Support\ScopeMatcher;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/**
 * Finding lifecycle API (Module 7).
 *
 * Every request is authenticated (auth:sanctum + token ability 'api') and
 * authorized per program through ProgramAccess grants; this controller never
 * trusts client-supplied program/actor fields. Transitions reuse the Python
 * lifecycle table; VALIDATED / REPORT_READY / SUBMITTED / ACCEPTED require
 * the human + scope + report gates documented in Support\Findings.
 */
class FindingsController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'program' => ['nullable', 'string', 'max:64'],
            'status' => ['nullable', Rule::in(Findings::statuses())],
            'severity' => ['nullable', Rule::in(Findings::SEVERITIES)],
            'category' => ['nullable', Rule::in(Findings::CATEGORIES)],
            'validation_status' => ['nullable', Rule::in(Findings::VALIDATION_STATUSES)],
            'q' => ['nullable', 'string', 'max:200'],
            'assigned_to' => ['nullable', 'string', 'max:64'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $access = app(\App\Security\ProgramAccess::class);
        $allowed = $access->variants($request->user(), 'read');
        if (! $allowed) {
            abort(403, 'No program read access.');
        }
        if (! empty($filters['program']) && ! $access->allows($request->user(), $filters['program'], 'read')) {
            abort(404);
        }

        $query = Finding::query()->whereIn('program_id', $allowed);
        if (! empty($filters['program'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program']));
        }
        if (! empty($filters['status'])) {
            $query->where('status', $filters['status']);
        }
        if (! empty($filters['severity'])) {
            $query->where('severity', $filters['severity']);
        }
        if (! empty($filters['category'])) {
            $query->where('category', $filters['category']);
        }
        if (! empty($filters['validation_status'])) {
            $query->where('validation_status', $filters['validation_status']);
        }
        if (! empty($filters['assigned_to'])) {
            $query->where('assigned_to', $filters['assigned_to']);
        }
        if (! empty($filters['q'])) {
            $regex = '/'.Mongo::regexSafe($filters['q']).'/i';
            $query->where(function ($inner) use ($regex) {
                $inner->where('title', 'regex', $regex)
                    ->orWhere('endpoint', 'regex', $regex)
                    ->orWhere('source_id', 'regex', $regex);
            });
        }

        return FindingResource::collection(
            $query->orderByDesc('last_observed_at')->paginate($perPage)->withQueryString()
        );
    }

    /** Manual, scope-verified ingest by an authenticated researcher. */
    public function store(Request $request)
    {
        $data = $request->validate([
            'program_id' => ['required', 'string', 'max:64'],
            'endpoint' => ['required', 'string', 'max:2048'],
            'title' => ['required', 'string', 'max:512'],
            'category' => ['nullable', Rule::in(Findings::CATEGORIES)],
            'asset_id' => ['nullable', 'string', 'max:64'],
            'rule_id' => ['nullable', 'string', 'max:200'],
            'parameter' => ['nullable', 'string', 'max:200'],
            'security_boundary' => ['nullable', 'string', 'max:200'],
            'raw_severity' => ['nullable', 'string', 'max:30'],
            'source_id' => ['nullable', 'string', 'max:128'],
        ]);

        $programId = $data['program_id'];
        Findings::gate($request, $programId, 'review', 'Your program role cannot create findings.');

        try {
            $endpoint = Findings::normalizeEndpoint($data['endpoint']);
        } catch (\InvalidArgumentException) {
            abort(422, 'Endpoint must be a valid HTTP(S) URL without credentials.');
        }

        $category = strtoupper((string) ($data['category'] ?? 'OTHER'));
        $title = mb_substr(Findings::stripControl(trim($data['title'])), 0, 200);
        if ($title === '') {
            abort(422, 'Title is required.');
        }

        // Fail closed: ingest only when the program's own scope verifies the endpoint.
        $scope = $this->scopeResult($programId, $endpoint);
        if (($scope['scope_status'] ?? 'UNKNOWN') !== 'IN_SCOPE') {
            abort(422, 'Endpoint is not verifiably in scope for this program ('.($scope['reason'] ?? 'unknown').').');
        }

        $assetId = (string) ($data['asset_id'] ?? '');
        if ($assetId !== '') {
            $this->assertAssetBelongsToProgram($assetId, $programId);
        }

        $sourceId = trim((string) ($data['source_id'] ?? ''));
        if ($sourceId === '') {
            $sourceId = 'api-'.bin2hex(random_bytes(16));
        }

        $userId = (string) $request->user()->getAuthIdentifier();

        // Idempotency: the same client source_id returns the original finding.
        $existingObservation = FindingObservation::query()
            ->where('source_type', 'manual')
            ->where('source_id', $sourceId)
            ->first();
        if ($existingObservation !== null) {
            $original = Finding::query()
                ->whereIn('_id', Mongo::idVariants((string) $existingObservation->finding_id))
                ->first();
            if ($original !== null) {
                return response()->json(['data' => new FindingResource($original)], 200);
            }
        }

        $ruleId = trim((string) ($data['rule_id'] ?? ''));
        $parameter = (string) ($data['parameter'] ?? '');
        $boundary = (string) ($data['security_boundary'] ?? '');
        $fingerprint = Findings::fingerprint(
            $programId,
            $assetId,
            $data['endpoint'],
            $category,
            $ruleId !== '' ? $ruleId : null,
            'manual',
            $sourceId,
            $parameter,
            $boundary
        );

        $now = now()->toIso8601String();
        $finding = $this->findingByFingerprint($fingerprint);
        $created = false;
        if ($finding === null) {
            $document = [
                'fingerprint' => $fingerprint,
                'program_id' => $programId,
                'asset_id' => $assetId !== '' ? $assetId : null,
                'endpoint' => $endpoint,
                'category' => $category,
                'title' => $title,
                'source_id' => $sourceId,
                'status' => 'NEW',
                'severity' => null,
                'validation_status' => 'UNREVIEWED',
                'scope' => $scope,
                'first_observed_at' => $now,
                'last_observed_at' => $now,
                'created_at' => $now,
                'updated_at' => $now,
            ];
            try {
                $model = new Finding();
                $model->forceFill($document);
                $model->save();
                $finding = $model;
                $created = true;
            } catch (\Throwable) {
                // Unique fingerprint race: another writer won; re-read.
                $finding = $this->findingByFingerprint($fingerprint);
                if ($finding === null) {
                    abort(500, 'Finding could not be stored.');
                }
            }
        }

        $observation = [
            'source_type' => 'manual',
            'source_id' => $sourceId,
            'program_id' => $programId,
            'asset_id' => $assetId !== '' ? $assetId : null,
            'target' => $endpoint,
            'endpoint' => $endpoint,
            'category' => $category,
            'title' => $title,
            'rule_id' => $ruleId !== '' ? $ruleId : null,
            'raw_severity' => mb_substr((string) ($data['raw_severity'] ?? ''), 0, 30),
            'fingerprint' => $fingerprint,
            'source_scope_claim' => null,
            'parameter' => mb_substr($parameter, 0, 200),
            'security_boundary' => mb_substr($boundary, 0, 200),
            'finding_id' => (string) $finding->_id,
            'observed_at' => $now,
            'created_at' => $now,
            'source_collection' => 'api',
            'source_record_id' => $sourceId,
            'created_by' => $userId,
            'scope' => $scope,
        ];
        try {
            $row = new FindingObservation();
            $row->forceFill($observation);
            $row->save();
        } catch (\Throwable) {
            // Unique (source_type, source_id): a concurrent identical ingest won.
            $winner = FindingObservation::query()
                ->where('source_type', 'manual')
                ->where('source_id', $sourceId)
                ->first();
            if ($winner === null || (string) $winner->finding_id !== (string) $finding->_id) {
                abort(500, 'Observation could not be stored.');
            }
        }

        if ($created) {
            Findings::audit($userId, 'FINDING_CREATED', [
                'finding_id' => (string) $finding->_id,
                'program_id' => $programId,
                'endpoint' => $endpoint,
            ]);
            $this->queueFindingNotification($finding);
        }

        $fresh = Finding::query()->whereIn('_id', Mongo::idVariants((string) $finding->_id))->first() ?? $finding;

        return response()->json(['data' => new FindingResource($fresh)], $created ? 201 : 200);
    }

    public function show(Request $request, string $id)
    {
        $finding = $this->loadFinding($id);
        Findings::gate($request, (string) $finding->program_id, 'read');

        $findingId = (string) $finding->_id;
        $variants = Mongo::idVariants($findingId);

        $relationships = FindingRelationship::query()
            ->where(function ($query) use ($variants) {
                $query->whereIn('left_id', $variants)->orWhereIn('right_id', $variants);
            })
            ->orderByDesc('created_at')
            ->limit(50)
            ->get();

        $payload = (new FindingResource($finding))->toArray($request);
        $payload['evidence_count'] = FindingEvidence::query()
            ->whereIn('finding_id', $variants)->whereNull('archived_at')->count();
        $payload['relationships'] = FindingRelationshipResource::collection($relationships)->toArray($request);
        $payload['latest_report_version'] = (int) FindingReport::query()
            ->whereIn('finding_id', $variants)->max('version');

        return response()->json(['data' => $payload]);
    }

    /** Edit title/category/severity only; program and ownership are immutable. */
    public function update(Request $request, string $id)
    {
        $finding = $this->loadFinding($id);
        $programId = (string) $finding->program_id;
        Findings::gate($request, $programId, 'review', 'Your program role cannot edit findings.');

        $data = $request->validate([
            'title' => ['sometimes', 'string', 'max:512'],
            'category' => ['sometimes', Rule::in(Findings::CATEGORIES)],
            'severity' => ['sometimes', 'nullable', Rule::in(Findings::SEVERITIES)],
            'severity_rationale' => ['sometimes', 'nullable', 'string', 'max:2000'],
            'cwe' => ['sometimes', 'nullable', 'string', 'max:16'],
        ]);

        $set = ['updated_at' => now()->toIso8601String()];

        if (array_key_exists('title', $data)) {
            $title = mb_substr(Findings::stripControl(trim($data['title'])), 0, 200);
            if ($title === '') {
                abort(422, 'Title cannot be empty.');
            }
            $set['title'] = $title;
        }
        if (array_key_exists('category', $data)) {
            $set['category'] = strtoupper($data['category']);
        }
        if (array_key_exists('cwe', $data)) {
            $cwe = $data['cwe'] === null ? null : trim($data['cwe']);
            if ($cwe !== null && $cwe !== '' && preg_match('/^CWE-[1-9][0-9]{0,6}$/', $cwe) !== 1) {
                abort(422, 'Invalid CWE identifier.');
            }
            $set['cwe'] = $cwe === '' ? null : $cwe;
        }
        if (array_key_exists('severity', $data)) {
            $severity = $data['severity'];
            $rationale = trim((string) ($data['severity_rationale'] ?? ''));
            if ($severity !== null && $rationale === '') {
                abort(422, 'A researcher severity requires a rationale.');
            }
            $set['researcher_severity'] = $severity;
            $set['severity'] = $severity;
            $set['severity_rationale'] = $severity === null ? null : $rationale;
        }

        // No precondition here: a 0-modified result means the stored document
        // already matches (updated_at granularity), not a lost update.
        Finding::query()
            ->whereIn('_id', Mongo::idVariants($id))
            ->update($set);

        Findings::audit((string) $request->user()->getAuthIdentifier(), 'FINDING_UPDATED', [
            'finding_id' => $id,
            'program_id' => $programId,
            'fields' => array_keys($data),
        ]);

        return $this->show($request, $id);
    }

    /** Lifecycle transition with concurrency control and human gates. */
    public function transition(Request $request, string $id)
    {
        $data = $request->validate([
            'to_status' => ['required', Rule::in(Findings::statuses())],
            'reason' => ['required', 'string', 'min:3', 'max:500'],
            'evidence_ids' => ['nullable', 'array', 'max:50'],
            'evidence_ids.*' => ['string', 'max:64'],
        ]);

        $finding = $this->loadFinding($id);
        $programId = (string) $finding->program_id;
        Findings::gate($request, $programId, 'review', 'Your program role cannot transition findings.');

        $from = (string) $finding->status;
        $to = $data['to_status'];
        $allowed = Findings::allowedNextStatuses($from);
        if (! in_array($to, $allowed, true)) {
            abort(422, "Invalid transition from {$from} to {$to}.");
        }

        $findingId = (string) $finding->_id;
        $variants = Mongo::idVariants($findingId);
        $reason = Findings::stripControl(trim($data['reason']));
        $evidenceIds = array_values(array_unique(array_map('strval', $data['evidence_ids'] ?? [])));
        $this->assertEvidenceBelongsToFinding($variants, $evidenceIds);

        // --- Human + scope + report gates (fail closed) ---------------------
        if ($to === 'VALIDATED' && $this->evidenceCount($variants) < 1) {
            abort(422, 'VALIDATED requires at least one evidence record attached to this finding.');
        }
        if ($to === 'REPORT_READY') {
            $scope = $this->scopeResult($programId, (string) $finding->endpoint);
            if (($scope['scope_status'] ?? 'UNKNOWN') !== 'IN_SCOPE') {
                abort(422, 'REPORT_READY requires the current scope of the endpoint to evaluate as IN_SCOPE ('.($scope['reason'] ?? 'unknown').').');
            }
            $report = FindingReport::query()->whereIn('finding_id', $variants)
                ->orderByDesc('version')->first();
            if ($report === null) {
                abort(422, 'REPORT_READY requires a complete report draft.');
            }
            $completeness = Findings::reportCompleteness(
                (array) $report->fields,
                (bool) $report->reproduction_verified
            );
            if (! $completeness['complete']) {
                abort(422, 'Report draft is incomplete: missing '.implode(', ', $completeness['missing']).'.');
            }
        }
        // SUBMITTED = explicit researcher action; ACCEPTED = recorded platform
        // decision. Both require a reason (validated above) and the table gate.

        $userId = (string) $request->user()->getAuthIdentifier();
        $event = [
            'finding_id' => $findingId,
            'from' => $from,
            'to' => $to,
            'actor' => mb_substr($userId, 0, 128),
            'actor_name' => mb_substr((string) ($request->user()->name ?? ''), 0, 128),
            'reason' => mb_substr($reason, 0, 500),
            'evidence_ids' => $evidenceIds,
            'created_at' => now()->toIso8601String(),
        ];

        // Atomic status + embedded history with a status precondition (409 on race).
        $affected = Finding::query()
            ->whereIn('_id', $variants)
            ->where('status', $from)
            ->update([
                '$set' => ['status' => $to, 'updated_at' => $event['created_at']],
                '$push' => ['status_history' => $event],
            ]);
        if (! $affected) {
            abort(409, 'Finding changed concurrently; reload and retry.');
        }

        Findings::audit($userId, 'FINDING_TRANSITION', [
            'finding_id' => $findingId,
            'program_id' => $programId,
            'from' => $from,
            'to' => $to,
            'reason' => $event['reason'],
        ]);

        $fresh = Finding::query()->whereIn('_id', $variants)->first();

        return response()->json(['data' => new FindingResource($fresh), 'event' => $event]);
    }

    public function history(Request $request, string $id)
    {
        $finding = $this->loadFinding($id);
        Findings::gate($request, (string) $finding->program_id, 'read');

        $events = array_values((array) ($finding->status_history ?? []));

        return response()->json(['data' => $events]);
    }

    /** Record an explicit validation evaluation (never a silent auto-confirm). */
    public function recordValidation(Request $request, string $id)
    {
        $data = $request->validate([
            'validation_status' => ['required', Rule::in(Findings::VALIDATION_STATUSES)],
            'method' => ['required', 'string', 'max:64'],
            'explanation' => ['required', 'string', 'min:3', 'max:2000'],
            'confidence' => ['nullable', 'integer', 'min:0', 'max:100'],
            'evidence_ids' => ['nullable', 'array', 'max:50'],
            'evidence_ids.*' => ['string', 'max:64'],
        ]);

        $finding = $this->loadFinding($id);
        $programId = (string) $finding->program_id;
        Findings::gate($request, $programId, 'review', 'Your program role cannot validate findings.');

        $findingId = (string) $finding->_id;
        $variants = Mongo::idVariants($findingId);
        $evidenceIds = array_values(array_unique(array_map('strval', $data['evidence_ids'] ?? [])));
        $this->assertEvidenceBelongsToFinding($variants, $evidenceIds);

        if (in_array($data['validation_status'], Findings::EVIDENCE_REQUIRED_VALIDATIONS, true)
            && $this->evidenceCount($variants) < 1) {
            abort(422, $data['validation_status'].' requires evidence attached to this finding.');
        }

        $userId = (string) $request->user()->getAuthIdentifier();
        $record = [
            'finding_id' => $findingId,
            'program_id' => $programId,
            'validation_status' => $data['validation_status'],
            'method' => mb_substr(Findings::stripControl(trim($data['method'])), 0, 64),
            'confidence' => array_key_exists('confidence', $data) && $data['confidence'] !== null
                ? (int) $data['confidence'] : null,
            'explanation' => Findings::stripControl(trim($data['explanation'])),
            'evidence_ids' => $evidenceIds,
            'actor' => mb_substr($userId, 0, 128),
            'actor_name' => mb_substr((string) ($request->user()->name ?? ''), 0, 128),
            'created_at' => now()->toIso8601String(),
        ];

        $row = new FindingValidationHistory();
        $row->forceFill($record);
        $row->save();

        Finding::query()->whereIn('_id', $variants)->update([
            '$set' => [
                'validation_status' => $record['validation_status'],
                'updated_at' => $record['created_at'],
            ],
        ]);

        Findings::audit($userId, 'FINDING_VALIDATION', [
            'finding_id' => $findingId,
            'program_id' => $programId,
            'validation_status' => $record['validation_status'],
            'method' => $record['method'],
            'evidence_ids' => $evidenceIds,
        ]);

        $fresh = Finding::query()->whereIn('_id', $variants)->first();

        return response()->json([
            'data' => new FindingResource($fresh),
            'record' => new FindingValidationResource((object) $record),
        ], 201);
    }

    public function validationHistory(Request $request, string $id)
    {
        $finding = $this->loadFinding($id);
        Findings::gate($request, (string) $finding->program_id, 'read');

        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);
        $page = FindingValidationHistory::query()
            ->whereIn('finding_id', Mongo::idVariants((string) $finding->_id))
            ->orderByDesc('created_at')
            ->paginate($perPage)
            ->withQueryString();

        return FindingValidationResource::collection($page);
    }

    public function notesIndex(Request $request, string $id)
    {
        $finding = $this->loadFinding($id);
        Findings::gate($request, (string) $finding->program_id, 'review', 'Notes are restricted to reviewer roles.');

        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);
        $page = FindingNote::query()
            ->whereIn('finding_id', Mongo::idVariants((string) $finding->_id))
            ->orderByDesc('created_at')
            ->paginate($perPage)
            ->withQueryString();

        return FindingNoteResource::collection($page);
    }

    public function notesStore(Request $request, string $id)
    {
        $data = $request->validate([
            'note' => ['required', 'string', 'min:1', 'max:2000'],
        ]);

        $finding = $this->loadFinding($id);
        $programId = (string) $finding->program_id;
        Findings::gate($request, $programId, 'review', 'Notes are restricted to reviewer roles.');

        $note = mb_substr(Findings::stripControl(trim($data['note'])), 0, 2000);
        if ($note === '') {
            abort(422, 'Note cannot be empty.');
        }

        $userId = (string) $request->user()->getAuthIdentifier();
        $row = new FindingNote();
        $row->forceFill([
            'finding_id' => (string) $finding->_id,
            'program_id' => $programId,
            'note' => $note,
            'actor' => mb_substr($userId, 0, 128),
            'actor_name' => mb_substr((string) ($request->user()->name ?? ''), 0, 128),
            'created_at' => now()->toIso8601String(),
        ]);
        $row->save();

        Findings::audit($userId, 'FINDING_NOTE_ADDED', [
            'finding_id' => (string) $finding->_id,
            'program_id' => $programId,
        ]);

        return response()->json(['data' => new FindingNoteResource($row)], 201);
    }

    public function assign(Request $request, string $id)
    {
        $data = $request->validate([
            'assignee_id' => ['required', 'string', 'max:64'],
        ]);

        $finding = $this->loadFinding($id);
        $programId = (string) $finding->program_id;
        Findings::gate($request, $programId, 'review', 'Your program role cannot assign findings.');

        $assignee = User::query()->whereIn('_id', Mongo::idVariants($data['assignee_id']))->first();
        if ($assignee === null) {
            abort(404, 'Assignee not found.');
        }
        // The assignee must hold a live grant on this exact program.
        $hasGrant = ProgramAccessGrant::query()
            ->where('user_id', (string) $assignee->getAuthIdentifier())
            ->whereIn('program_id', Mongo::idVariants($programId))
            ->whereNull('revoked_at')
            ->exists();
        if (! $hasGrant) {
            abort(422, 'Assignee has no active access to this program.');
        }

        $userId = (string) $request->user()->getAuthIdentifier();
        Finding::query()->whereIn('_id', Mongo::idVariants((string) $finding->_id))->update([
            '$set' => [
                'assigned_to' => (string) $assignee->getAuthIdentifier(),
                'assigned_at' => now()->toIso8601String(),
                'assigned_by' => $userId,
                'updated_at' => now()->toIso8601String(),
            ],
        ]);

        Findings::audit($userId, 'FINDING_ASSIGNED', [
            'finding_id' => (string) $finding->_id,
            'program_id' => $programId,
            'assignee_id' => (string) $assignee->getAuthIdentifier(),
        ]);

        return $this->show($request, $id);
    }

    public function recommendationsIndex(Request $request, string $id)
    {
        $finding = $this->loadFinding($id);
        Findings::gate($request, (string) $finding->program_id, 'read');

        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);
        $page = FindingRecommendation::query()
            ->whereIn('finding_id', Mongo::idVariants((string) $finding->_id))
            ->orderByDesc('created_at')
            ->paginate($perPage)
            ->withQueryString();

        return response()->json([
            'data' => collect($page->items())->map(fn ($rec) => [
                'id' => (string) $rec->_id,
                'finding_id' => (string) ($rec->finding_id ?? ''),
                'program_id' => (string) ($rec->program_id ?? ''),
                'category' => (string) ($rec->category ?? ''),
                'title' => (string) ($rec->title ?? ''),
                'reason' => (string) ($rec->reason ?? ''),
                'confidence' => $rec->confidence ?? null,
                'status' => (string) ($rec->status ?? 'OPEN'),
                'manual' => (bool) ($rec->manual ?? false),
                'created_at' => $rec->created_at ?? null,
            ])->values(),
            'meta' => [
                'current_page' => $page->currentPage(),
                'last_page' => $page->lastPage(),
                'per_page' => $page->perPage(),
                'total' => $page->total(),
            ],
        ]);
    }

    public function dismissRecommendation(Request $request, string $id, string $recommendationId)
    {
        $data = $request->validate([
            'reason' => ['required', 'string', 'min:3', 'max:500'],
        ]);

        $finding = $this->loadFinding($id);
        $programId = (string) $finding->program_id;
        Findings::gate($request, $programId, 'review', 'Your program role cannot dismiss recommendations.');

        $variants = Mongo::idVariants((string) $finding->_id);
        $rec = FindingRecommendation::query()
            ->whereIn('_id', Mongo::idVariants($recommendationId))
            ->whereIn('finding_id', $variants)
            ->first();
        if ($rec === null) {
            abort(404, 'Recommendation not found for this finding.');
        }
        if ((string) ($rec->status ?? '') === 'DISMISSED') {
            abort(409, 'Recommendation already dismissed.');
        }

        $userId = (string) $request->user()->getAuthIdentifier();
        FindingRecommendation::query()->whereIn('_id', Mongo::idVariants($recommendationId))->update([
            '$set' => [
                'status' => 'DISMISSED',
                'dismissed_by' => $userId,
                'dismissed_at' => now()->toIso8601String(),
                'dismiss_reason' => Findings::stripControl(trim($data['reason'])),
                'updated_at' => now()->toIso8601String(),
            ],
        ]);

        Findings::audit($userId, 'FINDING_RECOMMENDATION_DISMISSED', [
            'finding_id' => (string) $finding->_id,
            'program_id' => $programId,
            'recommendation_id' => $recommendationId,
        ]);

        return response()->json(['data' => ['id' => $recommendationId, 'status' => 'DISMISSED']]);
    }

    // ------------------------------------------------------------------
    // Internals
    // ------------------------------------------------------------------

    private function loadFinding(string $id): Finding
    {
        $finding = Finding::query()->whereIn('_id', Mongo::idVariants($id))->first();
        if ($finding === null) {
            abort(404);
        }

        return $finding;
    }

    /**
     * Best-effort outbox write shared with the Python collector's findings
     * digest (same collection, same dedup key, non-sensitive fields only).
     */
    private function queueFindingNotification(Finding $finding): void
    {
        try {
            $key = 'finding_created:'.(string) $finding->_id;
            $collection = \Illuminate\Support\Facades\DB::connection('mongodb')
                ->getCollection('finding_notifications');
            if ($collection->findOne(['dedup_key' => $key]) !== null) {
                return;
            }
            $collection->insertOne([
                'dedup_key' => $key,
                'event_type' => 'finding_created',
                'finding_id' => (string) $finding->_id,
                'program_id' => (string) ($finding->program_id ?? ''),
                'title' => mb_substr((string) ($finding->title ?? 'Untitled finding'), 0, 200),
                'status' => (string) ($finding->status ?? 'NEW'),
                'severity' => $finding->severity ?? null,
                'confidence' => $finding->confidence ?? null,
                'queued_at' => new \MongoDB\BSON\UTCDateTime((int) (microtime(true) * 1000)),
                'sent_at' => null,
            ]);
        } catch (\Throwable $e) {
            \Illuminate\Support\Facades\Log::warning('finding notification queue failed: '.$e->getMessage());
        }
    }

    /**
     * Evaluate the endpoint against the program's latest scope snapshot.
     * Fail closed: missing program/snapshot aborts instead of guessing.
     *
     * @return array<string, mixed>
     */
    private function scopeResult(string $programId, string $endpoint): array
    {
        $program = Program::query()->whereIn('_id', Mongo::idVariants($programId))->first();
        if ($program === null) {
            abort(404, 'Program not found.');
        }
        if (! ($program->active ?? false)) {
            abort(422, 'Program is inactive; scope cannot authorize new findings.');
        }
        $snapshot = ScopeSnapshot::query()
            ->whereIn('program_id', Mongo::idVariants($programId))
            ->orderByDesc('version_number')
            ->first();
        if ($snapshot === null) {
            abort(422, 'No scope snapshot yet for this program; run the collector first.');
        }

        return ScopeMatcher::fromSnapshot($snapshot->toArray())->evaluate($endpoint, 'URL');
    }

    private function assertAssetBelongsToProgram(string $assetId, string $programId): void
    {
        $asset = Asset::query()->whereIn('_id', Mongo::idVariants($assetId))->first();
        if ($asset === null) {
            abort(422, 'asset_id does not exist.');
        }
        $programIds = array_map('strval', (array) ($asset->program_ids ?? []));
        if (! in_array($programId, $programIds, true)) {
            abort(422, 'asset is not associated with this program.');
        }
    }

    /** @param array<int, mixed> $variants */
    private function assertEvidenceBelongsToFinding(array $variants, array $evidenceIds): void
    {
        if ($evidenceIds === []) {
            return;
        }
        $found = FindingEvidence::query()
            ->whereIn('finding_id', $variants)
            ->whereIn('_id', collect($evidenceIds)->flatMap(fn ($eid) => Mongo::idVariants($eid))->unique()->values()->all())
            ->count();
        if ($found !== count($evidenceIds)) {
            abort(422, 'Every evidence id must belong to this finding.');
        }
    }

    /** Non-archived evidence records attached to the finding. */
    private function evidenceCount(array $variants): int
    {
        return FindingEvidence::query()
            ->whereIn('finding_id', $variants)
            ->whereNull('archived_at')
            ->count();
    }

    private function findingByFingerprint(string $fingerprint): ?Finding
    {
        return Finding::query()->where('fingerprint', $fingerprint)->first();
    }
}
