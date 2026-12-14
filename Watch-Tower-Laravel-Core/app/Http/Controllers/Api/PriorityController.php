<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\PriorityScoreResource;
use App\Models\AssetPriorityScore;
use App\Models\ProgramPriorityScore;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/**
 * Stored research-priority scores (Module 06).
 *
 * Scores are relative research-priority rankings, NOT success prediction,
 * NOT vulnerability probability, NOT authorization. Read-only here — the
 * Python engine computes and persists them.
 */
class PriorityController extends Controller
{
    public function programIndex(Request $request)
    {
        $filters = $request->validate([
            'category' => ['nullable', 'string', 'max:32'],
            'min_total' => ['nullable', 'numeric', 'min:0', 'max:100'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        // Latest score per program; history stays out of band.
        $latest = collect(ProgramPriorityScore::query()
            ->orderByDesc('computed_at')->limit(500)->get())
            ->unique(fn ($s) => (string) ($s->program_id ?? ''))
            ->values()
            ->filter(function ($s) use ($filters) {
                if (! empty($filters['category']) && ($s->category ?? '') !== $filters['category']) {
                    return false;
                }
                if (isset($filters['min_total']) && (float) ($s->total ?? 0) < (float) $filters['min_total']) {
                    return false;
                }
                return true;
            })
            ->sortByDesc(fn ($s) => (float) ($s->total ?? 0))
            ->values();

        $page = (int) $request->query('page', 1);
        $page = max(1, $page);
        $slice = $latest->forPage($page, $perPage)->values();

        return response()->json([
            'data' => PriorityScoreResource::collection($slice),
            'meta' => [
                'current_page' => $page,
                'per_page' => $perPage,
                'total' => $latest->count(),
                'disclaimer' => 'Research priority is a relative ranking from public evidence. '
                    . 'It is not a probability of finding, qualifying, or being paid for a vulnerability.',
            ],
        ]);
    }

    public function assetIndex(Request $request)
    {
        $filters = $request->validate([
            'program_id' => ['nullable', 'string', 'max:64'],
            'category' => ['nullable', 'string', 'max:32'],
            'min_total' => ['nullable', 'numeric', 'min:0', 'max:100'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = AssetPriorityScore::query();
        if (! empty($filters['program_id'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program_id']));
        }
        if (! empty($filters['category'])) {
            $query->where('category', $filters['category']);
        }
        if (isset($filters['min_total'])) {
            $query->where('total', '>=', (float) $filters['min_total']);
        }
        $query->orderByDesc('total')->orderByDesc('computed_at');

        $paginator = $query->paginate($perPage);

        return response()->json([
            'data' => PriorityScoreResource::collection($paginator->items()),
            'meta' => [
                'current_page' => $paginator->currentPage(),
                'per_page' => $perPage,
                'total' => $paginator->total(),
                'last_page' => $paginator->lastPage(),
                'disclaimer' => 'Asset research priority is relative research ordering, evidence-bound, '
                    . 'and scope-gated. It authorizes nothing.',
            ],
        ]);
    }

    public function assetShow(string $assetId)
    {
        $score = AssetPriorityScore::query()
            ->whereIn('asset_id', Mongo::idVariants($assetId))
            ->orderByDesc('computed_at')
            ->first();
        if ($score === null) {
            return response()->json(['data' => null,
                'message' => 'No asset priority score yet (run a program intelligence sync first).'], 200);
        }
        return new PriorityScoreResource($score);
    }

    public function programHistory(string $programId)
    {
        $scores = ProgramPriorityScore::query()
            ->whereIn('program_id', Mongo::idVariants($programId))
            ->orderByDesc('computed_at')
            ->limit(50)
            ->get();
        return response()->json(['data' => PriorityScoreResource::collection($scores)]);
    }
}
