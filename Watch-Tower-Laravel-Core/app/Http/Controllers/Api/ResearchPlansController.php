<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\ResearchPlanResource;
use App\Models\Asset;
use App\Models\Program;
use App\Models\ProgramIntelligenceEvent;
use App\Models\ResearchPlan;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/**
 * Research strategy plans (Module 06). Plans are guidance only:
 * they never grant authorization and never launch anything.
 *
 * READY requires every linked asset to be IN_SCOPE per Module 02's
 * stored scope_status — authorization is never derived from score.
 */
class ResearchPlansController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'program_id' => ['nullable', 'string', 'max:64'],
            'status' => ['nullable', 'string', Rule::in(ResearchPlan::STATUSES)],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = ResearchPlan::query();
        if (! empty($filters['program_id'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program_id']));
        }
        if (! empty($filters['status'])) {
            $query->where('status', $filters['status']);
        }
        $query->orderByDesc('updated_at');

        return ResearchPlanResource::collection(
            $query->paginate($perPage)->withQueryString()
        );
    }

    public function store(Request $request)
    {
        $data = $request->validate([
            'program_id' => ['required', 'string', 'max:64'],
            'objective' => ['required', 'string', 'max:1000'],
            'title' => ['nullable', 'string', 'max:200'],
            'asset_ids' => ['nullable', 'array', 'max:100'],
            'asset_ids.*' => ['string', 'max:64'],
            'evidence' => ['nullable', 'array', 'max:50'],
            'evidence.*.source' => ['required_with:evidence', 'string', 'max:120'],
            'evidence.*.detail' => ['required_with:evidence', 'string', 'max:500'],
            'technologies' => ['nullable', 'array', 'max:50'],
            'suggested_workflows' => ['nullable', 'array', 'max:20'],
            'manual_review_areas' => ['nullable', 'array', 'max:50'],
            'priority_score' => ['nullable', 'numeric', 'min:0', 'max:100'],
            'confidence' => ['nullable', 'numeric', 'min:0', 'max:1'],
        ]);
        $program = $this->findProgram($data['program_id']);
        if ($program === null) {
            return $this->programNotFound($data['program_id']);
        }
        try {
            $assetIds = $this->validateAssets($program, $data['asset_ids'] ?? []);
        } catch (\InvalidArgumentException $e) {
            return response()->json(['data' => null, 'message' => $e->getMessage()], 422);
        }

        $actor = $this->actor($request);
        $now = now()->utc();
        $permissions = $this->permissionsSummary($program, $assetIds);
        $plan = ResearchPlan::create([
            'program_id' => (string) $program->_id,
            'title' => $data['title'] ?? ('Research plan — ' . ($program->program_name ?? $program->slug)),
            'objective' => $data['objective'],
            'asset_ids' => array_map('strval', $assetIds),
            'recommendation_ids' => [],
            'evidence' => array_values($data['evidence'] ?? []),
            'technologies' => array_values($data['technologies'] ?? []),
            'suggested_workflows' => array_values($data['suggested_workflows'] ?? []),
            'manual_review_areas' => array_values($data['manual_review_areas'] ?? []),
            'priority_score' => isset($data['priority_score']) ? (float) $data['priority_score'] : 0.0,
            'confidence' => isset($data['confidence']) ? (float) $data['confidence'] : 0.0,
            'permissions' => $permissions,
            'status' => 'DRAFT',
            'owner' => $actor,
            'created_at' => $now,
            'updated_at' => $now,
            'completed_at' => null,
            'history' => [[
                'from' => null, 'to' => 'DRAFT', 'actor' => $actor, 'at' => $now, 'note' => 'plan created',
            ]],
        ]);
        $this->emitEvent($plan, 'PLAN_CREATED', $actor);

        return (new ResearchPlanResource($plan))->response()->setStatusCode(201);
    }

    public function show(string $id)
    {
        $plan = $this->findPlan($id);
        if ($plan === null) {
            return $this->notFound($id);
        }
        return new ResearchPlanResource($plan);
    }

    public function update(string $id, Request $request)
    {
        $plan = $this->findPlan($id);
        if ($plan === null) {
            return $this->notFound($id);
        }
        $data = $request->validate([
            'title' => ['nullable', 'string', 'max:200'],
            'objective' => ['nullable', 'string', 'max:1000'],
            'asset_ids' => ['nullable', 'array', 'max:100'],
            'asset_ids.*' => ['string', 'max:64'],
            'evidence' => ['nullable', 'array', 'max:50'],
            'technologies' => ['nullable', 'array', 'max:50'],
            'suggested_workflows' => ['nullable', 'array', 'max:20'],
            'manual_review_areas' => ['nullable', 'array', 'max:50'],
            'priority_score' => ['nullable', 'numeric', 'min:0', 'max:100'],
            'confidence' => ['nullable', 'numeric', 'min:0', 'max:1'],
        ]);

        $actor = $this->actor($request);
        $now = now()->utc();
        $changed = [];

        foreach (['title', 'objective'] as $key) {
            if (isset($data[$key])) {
                $plan->{$key} = $data[$key];
                $changed[] = $key;
            }
        }
        foreach (['evidence', 'technologies', 'suggested_workflows', 'manual_review_areas'] as $key) {
            if (array_key_exists($key, $data) && $data[$key] !== null) {
                $plan->{$key} = array_values($data[$key]);
                $changed[] = $key;
            }
        }
        foreach (['priority_score', 'confidence'] as $key) {
            if (isset($data[$key])) {
                $plan->{$key} = (float) $data[$key];
                $changed[] = $key;
            }
        }
        if (array_key_exists('asset_ids', $data) && $data['asset_ids'] !== null) {
            $program = $this->findProgram((string) $plan->program_id);
            if ($program === null) {
                return $this->programNotFound((string) $plan->program_id);
            }
            try {
                $assetIds = $this->validateAssets($program, $data['asset_ids']);
            } catch (\InvalidArgumentException $e) {
                return response()->json(['data' => null, 'message' => $e->getMessage()], 422);
            }
            $plan->asset_ids = array_map('strval', $assetIds);
            $plan->permissions = $this->permissionsSummary($program, $assetIds);
            $changed[] = 'asset_ids';
        }
        if ($changed === []) {
            return response()->json(['data' => null, 'message' => 'No updatable fields supplied.'], 422);
        }

        $plan->updated_at = $now;
        $history = (array) ($plan->history ?? []);
        $history[] = ['from' => $plan->status, 'to' => $plan->status, 'actor' => $actor,
            'at' => $now, 'note' => 'updated: ' . implode(',', $changed)];
        $plan->history = $history;
        $plan->save();
        $this->emitEvent($plan, 'PLAN_UPDATED', $actor);

        return new ResearchPlanResource($plan);
    }

    /** Archive — plans are never hard-deleted (auditability). */
    public function destroy(string $id, Request $request)
    {
        return $this->setStatus($id, $request, 'ARCHIVED', 'archive');
    }

    public function status(string $id, Request $request)
    {
        $data = $request->validate([
            'status' => ['required', 'string', Rule::in(ResearchPlan::STATUSES)],
            'note' => ['nullable', 'string', 'max:300'],
        ]);
        return $this->setStatus($id, $request, strtoupper($data['status']), 'status', $data['note'] ?? null);
    }

    private function setStatus(string $id, Request $request, string $target,
                               string $verb, ?string $note = null)
    {
        $plan = $this->findPlan($id);
        if ($plan === null) {
            return $this->notFound($id);
        }
        $current = $plan->status ?? 'DRAFT';
        if ($current === $target) {
            return new ResearchPlanResource($plan);
        }
        $allowed = ResearchPlan::TRANSITIONS[$current] ?? [];
        if (! in_array($target, $allowed, true)) {
            return response()->json(['data' => null,
                'message' => "Cannot transition plan from {$current} to {$target}."], 409);
        }

        if ($target === 'READY') {
            // Re-validate live against Module 02's stored scope_status —
            // authorization can drift after the plan was drafted.
            $program = $this->findProgram((string) $plan->program_id);
            if ($program === null) {
                return $this->programNotFound((string) $plan->program_id);
            }
            $permissions = $this->permissionsSummary($program, (array) ($plan->asset_ids ?? []));
            $plan->permissions = $permissions;
            if (! $permissions['all_assets_authorized']) {
                return response()->json(['data' => null,
                    'message' => 'Cannot mark plan READY: one or more linked assets are not IN_SCOPE '
                        . '(authorization is enforced by Module 02, never by score).'], 409);
            }
        }

        $actor = $this->actor($request);
        $now = now()->utc();
        $plan->status = $target;
        $plan->updated_at = $now;
        if ($target === 'COMPLETED') {
            $plan->completed_at = $now;
        }
        $history = (array) ($plan->history ?? []);
        $history[] = ['from' => $current, 'to' => $target, 'actor' => $actor,
            'at' => $now, 'note' => $note ?? ''];
        $plan->history = $history;
        $plan->save();
        $this->emitEvent($plan, 'PLAN_' . $target, $actor);

        return new ResearchPlanResource($plan);
    }

    /** @return array<int, mixed> */
    private function validateAssets(Program $program, array $assetIds): array
    {
        $assetIds = array_values(array_unique($assetIds));
        if ($assetIds === []) {
            return [];
        }
        $programKey = (string) $program->_id;
        $found = [];
        foreach ($assetIds as $rawId) {
            $asset = null;
            foreach (Mongo::idVariants((string) $rawId) as $variant) {
                $asset = Asset::query()->where('_id', $variant)->first();
                if ($asset) {
                    break;
                }
            }
            if ($asset === null) {
                throw new \InvalidArgumentException("Asset not found: {$rawId}");
            }
            $linked = array_map('strval', (array) ($asset->program_ids ?? []));
            if (! in_array($programKey, $linked, true)) {
                throw new \InvalidArgumentException(
                    'Asset ' . ($asset->canonical_value ?? $rawId) . ' is not linked to this program.');
            }
            $found[] = $asset;
        }
        return array_map(fn ($asset) => $asset->_id, $found);
    }

    /** @return array<string, mixed> */
    private function permissionsSummary(Program $program, array $assetIds): array
    {
        $counts = ['IN_SCOPE' => 0, 'OUT_OF_SCOPE' => 0, 'UNKNOWN' => 0, 'OTHER' => 0];
        $allAuthorized = true;
        foreach ($assetIds as $assetId) {
            $asset = null;
            foreach (Mongo::idVariants((string) $assetId) as $variant) {
                $asset = Asset::query()->where('_id', $variant)->first(['scope_status']);
                if ($asset) {
                    break;
                }
            }
            $status = (string) ($asset?->scope_status ?? 'UNKNOWN');
            if (isset($counts[$status])) {
                $counts[$status]++;
            } else {
                $counts['OTHER']++;
            }
            if ($status !== 'IN_SCOPE') {
                $allAuthorized = false;
            }
        }
        return [
            'program_level' => $assetIds === [],
            'asset_count' => count($assetIds),
            'by_scope_status' => $counts,
            'all_assets_authorized' => $allAuthorized,
            'authorization_source' => 'module02-scope-intelligence',
            'note' => 'Authorization is enforced at plan activation and by Module 05 execution gates; '
                . 'a plan never grants authorization.',
        ];
    }

    private function findProgram(string $id): ?Program
    {
        try {
            return Program::query()->find($id);
        } catch (\Throwable) {
            return null;
        }
    }

    private function findPlan(string $id): ?ResearchPlan
    {
        foreach (Mongo::idVariants($id) as $variant) {
            $plan = ResearchPlan::query()->where('_id', $variant)->first();
            if ($plan) {
                return $plan;
            }
        }
        return null;
    }

    private function emitEvent(ResearchPlan $plan, string $eventType, string $actor): void
    {
        ProgramIntelligenceEvent::create([
            'program_id' => (string) $plan->program_id,
            'source' => 'research-plan',
            'event_type' => $eventType,
            'occurred_at' => now()->utc(),
            'summary' => "Plan '{$plan->title}' -> {$plan->status}",
            'evidence' => ['plan_id' => (string) $plan->_id, 'actor' => $actor],
            'provenance' => 'research-planner',
        ]);
    }

    private function actor(Request $request): string
    {
        return substr((string) ($request->header('X-Actor-Name') ?: 'api-admin'), 0, 64);
    }

    private function notFound(string $id)
    {
        return response()->json(['data' => null, 'message' => "Plan not found: {$id}"], 404);
    }

    private function programNotFound(string $id)
    {
        return response()->json(['data' => null, 'message' => "Program not found: {$id}"], 404);
    }
}
