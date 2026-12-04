<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\TechnologyEventResource;
use App\Models\TechnologyEvent;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/** Append-only technology change history (never mutated here). */
class TechnologyEventsController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'event_type' => ['nullable', Rule::in(TechnologyEvent::TYPES)],
            'priority' => ['nullable', Rule::in(TechnologyEvent::PRIORITIES)],
            'technology' => ['nullable', 'string', 'max:128'],
            'program' => ['nullable', 'string', 'max:64'],
            'asset' => ['nullable', 'string', 'max:64'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = TechnologyEvent::query()->orderByDesc('created_at');
        if (isset($filters['event_type'])) {
            $query->where('event_type', $filters['event_type']);
        }
        if (isset($filters['priority'])) {
            $query->where('priority', $filters['priority']);
        }
        if (isset($filters['technology'])) {
            $query->where('technology', mb_strtolower($filters['technology']));
        }
        if (isset($filters['program'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program']));
        }
        if (isset($filters['asset'])) {
            $query->whereIn('asset_id', Mongo::idVariants($filters['asset']));
        }

        return TechnologyEventResource::collection($query->paginate($perPage)->withQueryString());
    }

    public function show(string $id)
    {
        try {
            $event = TechnologyEvent::query()->findOrFail($id);
        } catch (\Throwable) {
            abort(404, 'Technology event not found.');
        }

        return new TechnologyEventResource($event);
    }

    public function statistics()
    {
        $byType = [];
        foreach (TechnologyEvent::TYPES as $type) {
            $count = TechnologyEvent::query()->where('event_type', $type)->count();
            if ($count > 0) {
                $byType[$type] = $count;
            }
        }

        return response()->json([
            'data' => [
                'total' => TechnologyEvent::query()->count(),
                'last_24h' => TechnologyEvent::query()
                    ->where('created_at', '>=', now()->utc()->subDay())->count(),
                'by_type' => (object) $byType,
            ],
        ]);
    }
}
