<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\FingerprintJobResource;
use App\Models\FingerprintJob;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/** Fingerprint job queue: list, inspect, cancel. */
class FingerprintJobsController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'status' => ['nullable', Rule::in(FingerprintJob::STATUSES)],
            'job_type' => ['nullable', Rule::in(FingerprintJob::TYPES)],
            'program' => ['nullable', 'string', 'max:64'],
            'asset' => ['nullable', 'string', 'max:64'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = FingerprintJob::query()->orderByDesc('created_at');
        if (isset($filters['status'])) {
            $query->where('status', $filters['status']);
        }
        if (isset($filters['job_type'])) {
            $query->where('job_type', $filters['job_type']);
        }
        if (isset($filters['program'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program']));
        }
        if (isset($filters['asset'])) {
            $query->whereIn('asset_id', Mongo::idVariants($filters['asset']));
        }

        return FingerprintJobResource::collection($query->paginate($perPage)->withQueryString());
    }

    public function show(string $id)
    {
        return new FingerprintJobResource($this->findJob($id));
    }

    public function statistics()
    {
        $byStatus = [];
        foreach (FingerprintJob::STATUSES as $status) {
            $count = FingerprintJob::query()->where('status', $status)->count();
            if ($count > 0) {
                $byStatus[$status] = $count;
            }
        }

        return response()->json([
            'data' => [
                'total' => FingerprintJob::query()->count(),
                'queued' => FingerprintJob::query()->where('status', 'QUEUED')->count(),
                'last_24h' => FingerprintJob::query()
                    ->where('created_at', '>=', now()->utc()->subDay())->count(),
                'by_status' => (object) $byStatus,
            ],
        ]);
    }

    public function cancel(string $id)
    {
        $job = $this->findJob($id);

        if (! in_array($job->status, ['QUEUED', 'RUNNING'], true)) {
            abort(409, 'Only QUEUED or RUNNING jobs can be cancelled.');
        }

        $job->status = 'CANCELLED';
        $job->finished_at = now()->utc();
        $job->save();

        return new FingerprintJobResource($job->refresh());
    }

    private function findJob(string $id): FingerprintJob
    {
        try {
            return FingerprintJob::query()->findOrFail($id);
        } catch (\Throwable) {
            abort(404, 'Fingerprint job not found.');
        }
    }
}
