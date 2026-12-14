<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\IntelligenceAuditLogResource;
use App\Http\Resources\IntelligenceEventResource;
use App\Http\Resources\IntelligenceFeedbackResource;
use App\Http\Resources\IntelligenceIncidentResource;
use App\Models\IntelligenceAuditLog;
use App\Models\IntelligenceEvent;
use App\Models\IntelligenceFeedback;
use App\Models\IntelligenceIncident;
use App\Support\IntelligenceRecommendations;
use App\Support\Mongo;
use Carbon\CarbonImmutable;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/**
 * Intelligence incident management (Module 04).
 *
 * Lifecycle transitions mirror the Python engine and are audited.
 * Resolving or dismissing an incident never deletes events.
 */
class IntelligenceIncidentsController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'status' => ['nullable', Rule::in(IntelligenceIncident::STATUSES)],
            'priority' => ['nullable', Rule::in(IntelligenceIncident::PRIORITIES)],
            'category' => ['nullable', Rule::in(IntelligenceEvent::CATEGORIES)],
            'program' => ['nullable', 'string', 'max:64'],
            'assigned_to' => ['nullable', 'string', 'max:64'],
            'open_only' => ['nullable', 'boolean'],
            'q' => ['nullable', 'string', 'max:128'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = IntelligenceIncident::query()
            ->orderByDesc('priority_score')
            ->orderByDesc('last_seen');
        if ($request->boolean('open_only')) {
            $query->whereIn('status', ['OPEN', 'ACKNOWLEDGED', 'INVESTIGATING', 'REOPENED']);
        }
        if (isset($filters['status'])) {
            $query->where('status', $filters['status']);
        }
        if (isset($filters['priority'])) {
            $query->where('priority', $filters['priority']);
        }
        if (isset($filters['category'])) {
            $query->where('category', $filters['category']);
        }
        if (isset($filters['program'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program']));
        }
        if (isset($filters['assigned_to'])) {
            $query->where('assigned_to', $filters['assigned_to']);
        }
        if (($filters['q'] ?? '') !== '') {
            $regex = '/'.Mongo::regexSafe($filters['q']).'/i';
            $query->where('title', 'regex', $regex);
        }

        return IntelligenceIncidentResource::collection(
            $query->paginate($perPage)->withQueryString()
        );
    }

    public function show(string $id)
    {
        return new IntelligenceIncidentResource($this->find($id));
    }

    /** Manual incident creation (audited). */
    public function store(Request $request)
    {
        $payload = $request->validate([
            'title' => ['required', 'string', 'max:160'],
            'summary' => ['nullable', 'string', 'max:2000'],
            'category' => ['required', Rule::in(IntelligenceEvent::CATEGORIES)],
            'program_id' => ['nullable', 'string', 'max:64'],
            'actor' => ['nullable', 'string', 'max:64'],
        ]);
        $now = CarbonImmutable::now();
        $actor = $payload['actor'] ?? 'api';

        $incident = new IntelligenceIncident;
        $incident->fill([]);
        $incident->title = $payload['title'];
        $incident->summary = $payload['summary'] ?? 'Manually created incident.';
        $incident->category = $payload['category'];
        $incident->categories = [$payload['category']];
        $incident->correlation_key = 'manual:'.uniqid();
        $incident->correlation_evidence = [[
            'dimension' => 'manual',
            'detail' => "created manually by {$actor}",
        ]];
        $incident->program_id = $payload['program_id'] ?? null;
        $incident->primary_asset_id = null;
        $incident->related_asset_ids = [];
        $incident->related_event_ids = [];
        $incident->event_count = 0;
        $incident->status = 'OPEN';
        $incident->status_history = [[
            'status' => 'OPEN', 'actor' => $actor,
            'note' => 'manually created', 'at' => $now,
        ]];
        $incident->assigned_to = null;
        $incident->notes = [];
        $incident->tags = ['manual'];
        $incident->impact = [];
        $incident->priority = 'INFO';
        $incident->priority_score = 0.0;
        $incident->score_explanation = [
            'score' => 0.0, 'priority' => 'INFO', 'factors' => [],
            'model_version' => 'manual',
            'disclaimer' => 'Manually created — no automatic scoring until events are correlated.',
        ];
        $incident->confidence = 0.0;
        $incident->notified = true; // manual incidents never auto-notify
        $incident->first_seen = $now;
        $incident->last_seen = $now;
        $incident->created_at = $now;
        $incident->updated_at = $now;
        $incident->save();

        $this->audit((string) $incident->id, 'create_manual', $actor, ['title' => $incident->title]);

        return (new IntelligenceIncidentResource($incident))
            ->response()->setStatusCode(201);
    }

    /** Partial update: tags, title, status (validated transition), notes. */
    public function update(Request $request, string $id)
    {
        $payload = $request->validate([
            'title' => ['nullable', 'string', 'max:160'],
            'tags' => ['nullable', 'array', 'max:20'],
            'tags.*' => ['string', 'max:40'],
            'status' => ['nullable', Rule::in(IntelligenceIncident::STATUSES)],
            'add_note' => ['nullable', 'string', 'max:2000'],
            'actor' => ['nullable', 'string', 'max:64'],
            'note' => ['nullable', 'string', 'max:500'],
        ]);
        $incident = $this->find($id);
        $actor = $payload['actor'] ?? 'api';
        $now = CarbonImmutable::now();

        if (isset($payload['status'])) {
            $this->applyTransition($incident, $payload['status'], $actor, $payload['note'] ?? null);
        }
        if (isset($payload['title'])) {
            $incident->title = $payload['title'];
            $this->audit($id, 'edit_title', $actor, ['title' => $payload['title']]);
        }
        if (isset($payload['tags'])) {
            $incident->tags = array_values(array_unique($payload['tags']));
            $this->audit($id, 'edit_tags', $actor, ['tags' => $incident->tags]);
        }
        if (isset($payload['add_note'])) {
            $notes = $incident->notes ?? [];
            $notes[] = ['text' => $payload['add_note'], 'actor' => $actor, 'at' => $now];
            $incident->notes = $notes;
            $this->audit($id, 'note', $actor, ['text' => mb_substr($payload['add_note'], 0, 500)]);
        }
        $incident->updated_at = $now;
        $incident->save();

        return new IntelligenceIncidentResource($incident->refresh());
    }

    public function acknowledge(Request $request, string $id)
    {
        return $this->transitionEndpoint($request, $id, 'ACKNOWLEDGED');
    }

    public function resolve(Request $request, string $id)
    {
        return $this->transitionEndpoint($request, $id, 'RESOLVED');
    }

    public function dismiss(Request $request, string $id)
    {
        return $this->transitionEndpoint($request, $id, 'DISMISSED');
    }

    public function assign(Request $request, string $id)
    {
        $payload = $request->validate([
            'assignee' => ['nullable', 'string', 'max:64'],
            'actor' => ['nullable', 'string', 'max:64'],
        ]);
        $incident = $this->find($id);
        $incident->assigned_to = $payload['assignee'] ?? null;
        $incident->updated_at = CarbonImmutable::now();
        $incident->save();
        $this->audit($id, 'assign', $payload['actor'] ?? 'api',
            ['assignee' => $payload['assignee'] ?? null]);

        return new IntelligenceIncidentResource($incident->refresh());
    }

    public function history(string $id)
    {
        $incident = $this->find($id);
        $audits = IntelligenceAuditLog::query()
            ->whereIn('incident_id', Mongo::idVariants($id))
            ->orderByDesc('created_at')
            ->limit(200)
            ->get();

        return response()->json([
            'data' => [
                'status_history' => $incident->status_history ?? [],
                'audit_log' => IntelligenceAuditLogResource::collection($audits),
            ],
        ]);
    }

    public function relatedEvents(Request $request, string $id)
    {
        $this->find($id);
        $perPage = min(max((int) $request->query('per_page', 50), 1), 200);
        $events = IntelligenceEvent::query()
            ->whereIn('incident_id', Mongo::idVariants($id))
            ->orderByDesc('occurred_at')
            ->paginate($perPage);

        return IntelligenceEventResource::collection($events);
    }

    public function recommendations(string $id)
    {
        $incident = $this->find($id);

        return response()->json([
            'data' => IntelligenceRecommendations::forIncident($incident->toArray()),
            'meta' => [
                'disclaimer' => 'Recommendations are safe review steps. They are NOT '
                    .'exploitation guidance and never imply a confirmed vulnerability.',
            ],
        ]);
    }

    public function feedback(Request $request, string $id)
    {
        $payload = $request->validate([
            'feedback_type' => ['required', Rule::in(IntelligenceFeedback::TYPES)],
            'comment' => ['nullable', 'string', 'max:1000'],
            'user_id' => ['nullable', 'string', 'max:64'],
        ]);
        $incident = $this->find($id);

        $feedback = new IntelligenceFeedback;
        $feedback->incident_id = $incident->getRawOriginal('_id') ?? $incident->id;
        $feedback->event_ids = $incident->related_event_ids ?? [];
        $feedback->user_id = $payload['user_id'] ?? 'api';
        $feedback->feedback_type = $payload['feedback_type'];
        $feedback->comment = $payload['comment'] ?? null;
        $feedback->incident_category = $incident->category;
        $feedback->program_id = $incident->program_id;
        $feedback->created_at = CarbonImmutable::now();
        $feedback->save();

        return (new IntelligenceFeedbackResource($feedback))
            ->response()->setStatusCode(201);
    }

    /** Correlation explorer: evidence of why events were grouped. */
    public function correlations(Request $request)
    {
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);
        $incidents = IntelligenceIncident::query()
            ->orderByDesc('last_seen')
            ->paginate($perPage);

        $data = collect($incidents->items())->map(fn ($incident) => [
            'incident_id' => (string) $incident->id,
            'title' => $incident->title,
            'correlation_key' => $incident->correlation_key,
            'correlation_evidence' => $incident->correlation_evidence ?? [],
            'categories' => $incident->categories ?? [],
            'event_count' => (int) ($incident->event_count ?? 0),
            'related_asset_ids' => array_map('strval', (array) ($incident->related_asset_ids ?? [])),
            'confidence' => (float) ($incident->confidence ?? 0),
            'first_seen' => optional($incident->first_seen)->toIso8601String(),
            'last_seen' => optional($incident->last_seen)->toIso8601String(),
        ]);

        return response()->json([
            'data' => $data,
            'meta' => [
                'current_page' => $incidents->currentPage(),
                'last_page' => $incidents->lastPage(),
                'total' => $incidents->total(),
            ],
        ]);
    }

    // ------------------------------------------------------------------

    private function transitionEndpoint(Request $request, string $id, string $target)
    {
        $payload = $request->validate([
            'actor' => ['nullable', 'string', 'max:64'],
            'note' => ['nullable', 'string', 'max:500'],
        ]);
        $incident = $this->find($id);
        $this->applyTransition($incident, $target,
            $payload['actor'] ?? 'api', $payload['note'] ?? null);
        $incident->updated_at = CarbonImmutable::now();
        $incident->save();

        return new IntelligenceIncidentResource($incident->refresh());
    }

    private function applyTransition(IntelligenceIncident $incident, string $target,
        string $actor, ?string $note): void
    {
        $allowed = IntelligenceIncident::TRANSITIONS[$incident->status] ?? [];
        if (! in_array($target, $allowed, true)) {
            abort(409, "Cannot move {$incident->status} -> {$target}.");
        }
        $now = CarbonImmutable::now();
        $history = $incident->status_history ?? [];
        $history[] = ['status' => $target, 'actor' => $actor, 'note' => $note, 'at' => $now];
        $from = $incident->status;
        $incident->status = $target;
        $incident->status_history = $history;
        $this->audit((string) $incident->id, 'status:'.strtolower($target), $actor,
            ['from' => $from, 'note' => $note]);
    }

    private function audit(string $incidentId, string $action, string $actor, array $detail): void
    {
        $log = new IntelligenceAuditLog;
        $log->incident_id = Mongo::idVariants($incidentId)[0];
        $log->action = $action;
        $log->actor = $actor;
        $log->detail = $detail;
        $log->created_at = CarbonImmutable::now();
        $log->save();
    }

    private function find(string $id): IntelligenceIncident
    {
        try {
            return IntelligenceIncident::query()->findOrFail($id);
        } catch (\Throwable) {
            abort(404, 'Intelligence incident not found.');
        }
    }
}
