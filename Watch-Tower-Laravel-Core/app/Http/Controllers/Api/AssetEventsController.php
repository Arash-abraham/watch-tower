<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\AssetEventResource;
use App\Models\AssetEvent;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/** Read-only historical asset event stream. */
class AssetEventsController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'event_type' => ['nullable', Rule::in(AssetEvent::TYPES)],
            'asset' => ['nullable', 'string', 'max:64'],
            'program' => ['nullable', 'string', 'max:64'],
            'since' => ['nullable', 'date'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = AssetEvent::query()->orderByDesc('timestamp');
        if (isset($filters['event_type'])) {
            $query->where('event_type', $filters['event_type']);
        }
        if (isset($filters['asset'])) {
            $query->whereIn('asset_id', Mongo::idVariants($filters['asset']));
        }
        if (isset($filters['program'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program']));
        }
        if (isset($filters['since'])) {
            $query->where('timestamp', '>=', new \DateTime($filters['since']));
        }

        return AssetEventResource::collection($query->paginate($perPage)->withQueryString());
    }

    public function statistics()
    {
        $dayAgo = now()->subDay();
        $weekAgo = now()->subDays(7);

        $byType = [];
        foreach (AssetEvent::TYPES as $type) {
            $total = AssetEvent::query()->where('event_type', $type)->count();
            if ($total === 0) {
                continue;
            }
            $byType[$type] = [
                'total' => $total,
                'last_24h' => AssetEvent::query()->where('event_type', $type)
                    ->where('timestamp', '>=', $dayAgo)->count(),
                'last_7d' => AssetEvent::query()->where('event_type', $type)
                    ->where('timestamp', '>=', $weekAgo)->count(),
            ];
        }

        return response()->json([
            'data' => [
                'total' => AssetEvent::query()->count(),
                'last_24h' => AssetEvent::query()->where('timestamp', '>=', $dayAgo)->count(),
                'last_7d' => AssetEvent::query()->where('timestamp', '>=', $weekAgo)->count(),
                'by_type' => (object) $byType,
                'generated_at' => now()->toIso8601String(),
            ],
        ]);
    }
}
