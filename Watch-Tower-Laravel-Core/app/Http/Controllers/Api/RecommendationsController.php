<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\RecommendationResource;
use App\Models\Program;
use App\Models\ProgramIntelligenceEvent;
use App\Models\ResearchRecommendation;
use App\Models\ResearchPlan;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/**
 * Evidence-backed research recommendations (Module 06).
 *
 * Lifecycle: accept / dismiss / re-open (reassess) / convert to plan.
 * Manual recommendations still require non-empty evidence.
 */
class RecommendationsController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'program_id' => ['nullable', 'string', 'max:64'],
            'category' => ['nullable', 'string', Rule::in(ResearchRecommendation::CATEGORIES)],
            'status' => ['nullable', 'string', Rule::in(ResearchRecommendation::STATUSES)],
            'min_priority' => ['nullable', 'numeric', 'min:0', 'max:100'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = ResearchRecommendation::query();
        if (! empty($filters['program_id'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program_id']));
        }
        if (! empty($filters['category'])) {
            $query->where('category', $filters['category']);
        }
        if (! empty($filters['status'])) {
            $query->where('status', $filters['status']);
        }
        if (isset($filters['min_priority'])) {
            $query->where('priority_score', '>=', (float) $filters['min_priority']);
        }
        $query->orderByDesc('priority_score')->orderByDesc('created_at');

        return RecommendationResource::collection(
            $query->paginate($perPage)->withQueryString()
        );
    }

    public function show(string $id)
    {
        $recommendation = $this->find($id);
        if ($recommendation === null) {
            return $this->notFound($id);
        }
        return new RecommendationResource($recommendation);
    }

    public function store(Request $request)
    {
        $data = $request->validate([
            'program_id' => ['required', 'string', 'max:64'],
            'asset_id' => ['nullable', 'string', 'max:64'],
            'category' => ['required', 'string', Rule::in(ResearchRecommendation::CATEGORIES)],
            'title' => ['required', 'string', 'max:200'],
            'explanation' => ['required', 'string', 'max:1000'],
            'recommended_next_action' => ['required', 'string', 'max:500'],
            'evidence' => ['required', 'array', 'min:1'],
            'evidence.*.source' => ['required', 'string', 'max:120'],
            'evidence.*.detail' => ['required', 'string', 'max:500'],
            'authorization' => ['nullable', 'string', Rule::in(['IN_SCOPE', 'OUT_OF_SCOPE', 'UNKNOWN', 'PROGRAM_LEVEL'])],
            'priority_score' => ['nullable', 'numeric', 'min:0', 'max:100'],
            'confidence' => ['nullable', 'numeric', 'min:0', 'max:1'],
        ]);
        try {
            $program = Program::query()->find($data['program_id']);
        } catch (\Throwable) {
            $program = null;
        }
        if ($program === null) {
            return $this->notFound($data['program_id']);
        }

        $actor = $this->actor($request);
        $recommendation = ResearchRecommendation::create([
            'program_id' => (string) $program->_id,
            'asset_id' => $data['asset_id'] ?? null,
            'category' => $data['category'],
            'title' => $data['title'],
            'explanation' => $data['explanation'],
            'recommended_next_action' => $data['recommended_next_action'],
            'evidence' => $data['evidence'],
            'authorization' => $data['authorization'] ?? 'PROGRAM_LEVEL',
            'priority_score' => isset($data['priority_score']) ? (float) $data['priority_score'] : null,
            'confidence' => isset($data['confidence']) ? (float) $data['confidence'] : 0.5,
            'status' => 'OPEN',
            'dedup_key' => 'manual:' . sha1($data['program_id'] . '|' . $data['category'] . '|' . $data['title'] . '|' . now()->timestamp),
            'seen_count' => 1,
            'created_at' => now()->utc(),
            'updated_at' => now()->utc(),
            'expires_at' => now()->utc()->addDays(30),
            'source' => 'api-manual',
        ]);
        $this->emitEvent($recommendation, 'RECOMMENDATION_CREATED', $actor, 'manual recommendation created');

        return (new RecommendationResource($recommendation))->response()->setStatusCode(201);
    }

    public function accept(string $id, Request $request)
    {
        return $this->transition($id, 'ACCEPTED', $request, 'accept');
    }

    public function dismiss(string $id, Request $request)
    {
        return $this->transition($id, 'DISMISSED', $request, 'dismiss');
    }

    public function reassess(string $id, Request $request)
    {
        return $this->transition($id, 'OPEN', $request, 'reassess');
    }

    /** Convert an open recommendation into a DRAFT research plan. */
    public function convertToPlan(string $id, Request $request)
    {
        $recommendation = $this->find($id);
        if ($recommendation === null) {
            return $this->notFound($id);
        }
        if (! in_array($recommendation->status, ['OPEN', 'ACCEPTED'], true)) {
            return $this->conflict("Recommendation in status {$recommendation->status} cannot be converted.");
        }

        $data = $request->validate([
            'objective' => ['nullable', 'string', 'max:1000'],
            'title' => ['nullable', 'string', 'max:200'],
        ]);
        $actor = $this->actor($request);
        $now = now()->utc();

        $assetIds = $recommendation->asset_id ? [(string) $recommendation->asset_id] : [];
        $plan = ResearchPlan::create([
            'program_id' => (string) $recommendation->program_id,
            'title' => $data['title'] ?? ('Plan: ' . ($recommendation->title ?? 'research plan')),
            'objective' => $data['objective'] ?? ($recommendation->explanation ?? $recommendation->title),
            'asset_ids' => $assetIds,
            'recommendation_ids' => [(string) $recommendation->_id],
            'evidence' => (array) ($recommendation->evidence ?? []),
            'technologies' => [],
            'suggested_workflows' => [],
            'manual_review_areas' => array_filter([$recommendation->recommended_next_action]),
            'priority_score' => (float) ($recommendation->priority_score ?? 0),
            'confidence' => (float) ($recommendation->confidence ?? 0),
            'permissions' => [
                'program_level' => $assetIds === [],
                'asset_count' => count($assetIds),
                'all_assets_authorized' => null,
                'authorization_source' => 'module02-scope-intelligence',
                'note' => 'Authorization is re-validated when the plan is marked READY.',
            ],
            'status' => 'DRAFT',
            'owner' => $actor,
            'created_at' => $now,
            'updated_at' => $now,
            'completed_at' => null,
            'history' => [[
                'from' => null, 'to' => 'DRAFT', 'actor' => $actor, 'at' => $now,
                'note' => 'converted from recommendation ' . (string) $recommendation->_id,
            ]],
        ]);

        $recommendation->status = 'CONVERTED_TO_PLAN';
        $recommendation->reviewed_by = $actor;
        $recommendation->reviewed_at = $now;
        $recommendation->updated_at = $now;
        $lifecycle = (array) ($recommendation->lifecycle ?? []);
        $lifecycle[] = ['from' => $recommendation->getOriginal('status') ?? 'OPEN',
            'to' => 'CONVERTED_TO_PLAN', 'actor' => $actor, 'at' => $now,
            'note' => 'converted to plan ' . (string) $plan->_id];
        $recommendation->lifecycle = $lifecycle;
        $recommendation->save();
        $this->emitEvent($recommendation, 'RECOMMENDATION_CONVERTED_TO_PLAN', $actor,
            'converted to research plan ' . (string) $plan->_id);

        return response()->json(['data' => [
            'plan_id' => (string) $plan->_id,
            'recommendation' => new RecommendationResource($recommendation),
        ]], 201);
    }

    private function transition(string $id, string $target, Request $request, string $verb)
    {
        $recommendation = $this->find($id);
        if ($recommendation === null) {
            return $this->notFound($id);
        }
        $current = $recommendation->status ?? 'OPEN';
        $allowed = ResearchRecommendation::TRANSITIONS[$current] ?? [];
        if (! in_array($target, $allowed, true)) {
            return $this->conflict("Cannot {$verb} a recommendation in status {$current}.");
        }
        $data = $request->validate([
            'note' => ['nullable', 'string', 'max:300'],
        ]);
        $actor = $this->actor($request);
        $now = now()->utc();

        $lifecycle = (array) ($recommendation->lifecycle ?? []);
        $lifecycle[] = ['from' => $current, 'to' => $target, 'actor' => $actor,
            'at' => $now, 'note' => ($data['note'] ?? '') . ''];
        $recommendation->status = $target;
        $recommendation->reviewed_by = $actor;
        $recommendation->reviewed_at = $now;
        $recommendation->updated_at = $now;
        $recommendation->lifecycle = $lifecycle;
        $recommendation->save();
        $this->emitEvent($recommendation, 'RECOMMENDATION_' . $target, $actor, $verb);

        return new RecommendationResource($recommendation);
    }

    private function find(string $id): ?ResearchRecommendation
    {
        $variants = Mongo::idVariants($id);
        foreach ($variants as $variant) {
            $match = ResearchRecommendation::query()->where('_id', $variant)->first();
            if ($match) {
                return $match;
            }
        }
        return null;
    }

    private function emitEvent(ResearchRecommendation $recommendation, string $eventType,
                               string $actor, string $note): void
    {
        ProgramIntelligenceEvent::create([
            'program_id' => (string) $recommendation->program_id,
            'source' => 'recommendation',
            'event_type' => $eventType,
            'occurred_at' => now()->utc(),
            'summary' => $note,
            'evidence' => ['recommendation_id' => (string) $recommendation->_id, 'actor' => $actor],
            'provenance' => 'recommendation-lifecycle',
        ]);
    }

    private function actor(Request $request): string
    {
        return substr((string) ($request->header('X-Actor-Name') ?: 'api-admin'), 0, 64);
    }

    private function notFound(string $id)
    {
        return response()->json(['data' => null, 'message' => "Recommendation not found: {$id}"], 404);
    }

    private function conflict(string $message)
    {
        return response()->json(['data' => null, 'message' => $message], 409);
    }
}
