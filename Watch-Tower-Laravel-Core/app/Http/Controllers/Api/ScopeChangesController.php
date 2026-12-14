<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\ScopeChangeEventResource;
use App\Http\Resources\ScopeImpactReportResource;
use App\Models\ScopeChangeEvent;
use App\Models\ScopeImpactReport;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/** Read API over scope change events written by the Python engine. */
class ScopeChangesController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'event_type' => ['nullable', Rule::in(ScopeChangeEvent::EVENT_TYPES)],
            'priority' => ['nullable', Rule::in(ScopeChangeEvent::PRIORITIES)],
            'impact' => ['nullable', Rule::in(ScopeChangeEvent::IMPACTS)],
            'program' => ['nullable', 'string', 'max:64'],
            'source' => ['nullable', 'string', 'max:64'],
            'since' => ['nullable', 'date'],
            'q' => ['nullable', 'string', 'max:253'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = ScopeChangeEvent::query();
        if (isset($filters['event_type'])) {
            $query->where('event_type', $filters['event_type']);
        }
        if (isset($filters['priority'])) {
            $query->where('priority', $filters['priority']);
        }
        if (isset($filters['impact'])) {
            $query->where('impact', $filters['impact']);
        }
        if (isset($filters['program'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program']));
        }
        if (isset($filters['source'])) {
            $query->where('source', $filters['source']);
        }
        if (isset($filters['since'])) {
            $query->where('detected_at', '>=', new \DateTime($filters['since']));
        }
        $search = trim($filters['q'] ?? '');
        if ($search !== '') {
            $query->where('program_name', 'regex', '/'.Mongo::regexSafe($search).'/i');
        }

        $sort = $request->query('sort') === 'priority' ? 'priority_score' : 'detected_at';

        return ScopeChangeEventResource::collection(
            $query->orderByDesc($sort)->paginate($perPage)->withQueryString()
        );
    }

    public function show(string $id)
    {
        return new ScopeChangeEventResource($this->findEvent($id));
    }

    public function statistics()
    {
        $dayAgo = now()->utc()->subDay();
        $weekAgo = now()->utc()->subDays(7);

        $byType = [];
        foreach (ScopeChangeEvent::EVENT_TYPES as $type) {
            $total = ScopeChangeEvent::query()->where('event_type', $type)->count();
            if ($total === 0) {
                continue;
            }
            $byType[$type] = [
                'total' => $total,
                'last_24h' => ScopeChangeEvent::query()->where('event_type', $type)
                    ->where('detected_at', '>=', $dayAgo)->count(),
                'last_7d' => ScopeChangeEvent::query()->where('event_type', $type)
                    ->where('detected_at', '>=', $weekAgo)->count(),
            ];
        }

        $byPriority = [];
        foreach (ScopeChangeEvent::PRIORITIES as $priority) {
            $count = ScopeChangeEvent::query()->where('priority', $priority)->count();
            if ($count > 0) {
                $byPriority[$priority] = $count;
            }
        }

        $byImpact = [];
        foreach (ScopeChangeEvent::IMPACTS as $impact) {
            $count = ScopeChangeEvent::query()->where('impact', $impact)->count();
            if ($count > 0) {
                $byImpact[$impact] = $count;
            }
        }

        return response()->json([
            'data' => [
                'total' => ScopeChangeEvent::query()->count(),
                'last_24h' => ScopeChangeEvent::query()->where('detected_at', '>=', $dayAgo)->count(),
                'last_7d' => ScopeChangeEvent::query()->where('detected_at', '>=', $weekAgo)->count(),
                'by_type' => (object) $byType,
                'by_priority' => (object) $byPriority,
                'by_impact' => (object) $byImpact,
            ],
        ]);
    }

    /** Impact report associated with one change event's version pair. */
    public function impact(string $id)
    {
        $event = $this->findEvent($id);

        if ($event->program_id === null || $event->new_version === null) {
            return response()->json([
                'data' => null,
                'message' => 'This event is not tied to a snapshot version (no impact report).',
            ], 200);
        }

        $report = ScopeImpactReport::query()
            ->whereIn('program_id', Mongo::idVariants((string) $event->program_id))
            ->where('new_version', (int) $event->new_version)
            ->orderByDesc('computed_at')
            ->first();

        if ($report === null) {
            return response()->json([
                'data' => null,
                'message' => 'No impact report computed for this change yet.',
            ], 200);
        }

        return new ScopeImpactReportResource($report);
    }

    private function findEvent(string $id): ScopeChangeEvent
    {
        try {
            return ScopeChangeEvent::query()->findOrFail($id);
        } catch (\Throwable) {
            abort(404, 'Scope change event not found.');
        }
    }
}
