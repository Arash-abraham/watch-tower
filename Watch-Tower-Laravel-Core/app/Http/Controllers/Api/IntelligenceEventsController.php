<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\IntelligenceEventResource;
use App\Models\IntelligenceEvent;
use App\Support\Mongo;
use Carbon\CarbonImmutable;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/** Canonical cross-module event feed (read-only; Module 04). */
class IntelligenceEventsController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'event_category' => ['nullable', Rule::in(IntelligenceEvent::CATEGORIES)],
            'event_type' => ['nullable', 'string', 'max:64'],
            'source_module' => ['nullable', Rule::in(IntelligenceEvent::SOURCE_MODULES)],
            'program' => ['nullable', 'string', 'max:64'],
            'asset' => ['nullable', 'string', 'max:64'],
            'noise' => ['nullable', 'boolean'],
            'dead_letters' => ['nullable', 'boolean'],
            'since_hours' => ['nullable', 'integer', 'min:1', 'max:8760'],
            'q' => ['nullable', 'string', 'max:128'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = IntelligenceEvent::query()->orderByDesc('occurred_at');
        if ($request->boolean('dead_letters')) {
            $query->where('processing_status', 'DEAD_LETTER');
        } elseif ($request->has('noise')) {
            $request->boolean('noise')
                ? $query->where('noise', true)
                : $query->where('noise', '!=', true);
        }
        if (isset($filters['event_category'])) {
            $query->where('event_category', $filters['event_category']);
        }
        if (isset($filters['event_type'])) {
            $query->where('event_type', $filters['event_type']);
        }
        if (isset($filters['source_module'])) {
            $query->where('source_module', $filters['source_module']);
        }
        if (isset($filters['program'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program']));
        }
        if (isset($filters['asset'])) {
            $query->whereIn('asset_id', Mongo::idVariants($filters['asset']));
        }
        if (isset($filters['since_hours'])) {
            $query->where('occurred_at', '>=',
                CarbonImmutable::now()->subHours((int) $filters['since_hours']));
        }
        if (($filters['q'] ?? '') !== '') {
            $regex = '/'.Mongo::regexSafe($filters['q']).'/i';
            $query->where('event_type', 'regex', $regex);
        }

        return IntelligenceEventResource::collection(
            $query->paginate($perPage)->withQueryString()
        );
    }

    public function show(string $id)
    {
        try {
            $event = IntelligenceEvent::query()->findOrFail($id);
        } catch (\Throwable) {
            abort(404, 'Intelligence event not found.');
        }

        return new IntelligenceEventResource($event);
    }

    public function statistics()
    {
        $now = CarbonImmutable::now();
        $byCategory = [];
        foreach (IntelligenceEvent::CATEGORIES as $category) {
            $count = IntelligenceEvent::query()->where('event_category', $category)->count();
            if ($count > 0) {
                $byCategory[$category] = $count;
            }
        }

        return response()->json([
            'data' => [
                'total' => IntelligenceEvent::query()->count(),
                'last_24h' => IntelligenceEvent::query()
                    ->where('occurred_at', '>=', $now->subDay())->count(),
                'last_7d' => IntelligenceEvent::query()
                    ->where('occurred_at', '>=', $now->subWeek())->count(),
                'noise' => IntelligenceEvent::query()->where('noise', true)->count(),
                'dead_letters' => IntelligenceEvent::query()
                    ->where('processing_status', 'DEAD_LETTER')->count(),
                'by_category' => $byCategory,
            ],
        ]);
    }
}
