<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\ScopeCollectionJobResource;
use App\Models\ScopeCollectionJob;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/** Collection health: job history written by the Python engine. */
class ScopeCollectionJobsController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'status' => ['nullable', Rule::in(ScopeCollectionJob::STATUSES)],
            'source' => ['nullable', 'string', 'max:64'],
            'scope' => ['nullable', Rule::in(['source', 'program', 'refresh_request'])],
            'program' => ['nullable', 'string', 'max:64'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = ScopeCollectionJob::query()->orderByDesc('finished_at');
        if (isset($filters['status'])) {
            $query->where('status', $filters['status']);
        }
        if (isset($filters['source'])) {
            $query->where('source', $filters['source']);
        }
        if (isset($filters['scope'])) {
            $query->where('scope', $filters['scope']);
        }
        if (isset($filters['program'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program']));
        }

        return ScopeCollectionJobResource::collection(
            $query->paginate($perPage)->withQueryString()
        );
    }

    public function show(string $id)
    {
        try {
            $job = ScopeCollectionJob::query()->findOrFail($id);
        } catch (\Throwable) {
            abort(404, 'Collection job not found.');
        }

        return new ScopeCollectionJobResource($job);
    }

    public function statistics()
    {
        $dayAgo = now()->utc()->subDay();

        $byStatus = [];
        foreach (ScopeCollectionJob::STATUSES as $status) {
            $count = ScopeCollectionJob::query()->where('status', $status)->count();
            if ($count > 0) {
                $byStatus[$status] = $count;
            }
        }

        $sources = [];
        $sourceNames = ScopeCollectionJob::query()->where('scope', 'source')
            ->orderByDesc('finished_at')->limit(500)->pluck('source')
            ->filter()->unique()->values();
        foreach ($sourceNames as $source) {
            $last = ScopeCollectionJob::query()
                ->where('scope', 'source')->where('source', $source)
                ->orderByDesc('finished_at')->first();
            $sources[$source] = [
                'last_status' => $last?->status,
                'last_run' => optional($last?->finished_at)->toIso8601String(),
                'failures_24h' => ScopeCollectionJob::query()
                    ->where('scope', 'source')->where('source', $source)
                    ->where('status', 'FAILED')
                    ->where('finished_at', '>=', $dayAgo)->count(),
            ];
        }

        return response()->json([
            'data' => [
                'total' => ScopeCollectionJob::query()->count(),
                'last_24h' => ScopeCollectionJob::query()->where('finished_at', '>=', $dayAgo)->count(),
                'failed_24h' => ScopeCollectionJob::query()->where('status', 'FAILED')
                    ->where('finished_at', '>=', $dayAgo)->count(),
                'by_status' => (object) $byStatus,
                'sources' => (object) $sources,
            ],
        ]);
    }
}
