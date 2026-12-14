<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\DiscoveryJobResource;
use App\Http\Resources\DiscoverySourceResource;
use App\Models\DiscoveryJob;
use App\Models\DiscoverySource;
use App\Models\Program;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/**
 * Discovery job management.
 *
 * The API creates QUEUED job documents and can cancel jobs; the
 * Python collector (asset_intel.py) executes them. Job creation is
 * idempotent: the key matches the collector's
 * sha256("{program_id}|{sorted providers}|{target}").
 *
 * Only passive providers may be requested here and the target must
 * be one of the program's explicit wildcard in-scope roots —
 * discovered or related assets are never valid targets.
 */
class DiscoveryJobsController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'status' => ['nullable', Rule::in(DiscoveryJob::STATUSES)],
            'program' => ['nullable', 'string', 'max:64'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = DiscoveryJob::query()->orderByDesc('created_at');
        if (isset($filters['status'])) {
            $query->where('status', $filters['status']);
        }
        if (isset($filters['program'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program']));
        }

        return DiscoveryJobResource::collection($query->paginate($perPage)->withQueryString());
    }

    public function show(string $id)
    {
        return new DiscoveryJobResource($this->findJob($id));
    }

    public function sources()
    {
        $sources = DiscoverySource::query()->orderBy('provider')->limit(100)->get();

        return DiscoverySourceResource::collection($sources);
    }

    public function store(Request $request)
    {
        $allowed = (array) config('watchtower.asset_providers', []);
        $data = $request->validate([
            'program_id' => ['required', 'string', 'max:64'],
            'target' => ['required', 'string', 'max:253', 'regex:/\A(?=.{4,253}\z)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}\z/i'],
            'providers' => ['required', 'array', 'min:1', 'max:10'],
            'providers.*' => ['string', Rule::in($allowed)],
        ]);

        try {
            $program = Program::query()->findOrFail($data['program_id']);
        } catch (\Throwable) {
            abort(404, 'Program not found.');
        }

        $target = strtolower(rtrim(trim($data['target']), '.'));
        if (! $this->isAuthorizedRoot($program, $target)) {
            return response()->json([
                'message' => 'Target must be an explicit wildcard in-scope root of the program.',
            ], 422);
        }

        $providers = array_values(array_unique($data['providers']));
        sort($providers);
        $key = hash('sha256', (string) $program->id.'|'.implode(',', $providers).'|'.$target);

        $existing = DiscoveryJob::query()->where('idempotency_key', $key)->first();
        if ($existing) {
            return (new DiscoveryJobResource($existing))
                ->response()->setStatusCode(200);
        }

        $now = now()->utc();
        $job = DiscoveryJob::create([
            'idempotency_key' => $key,
            'program_id' => (string) $program->id,
            'source' => $program->source,
            'slug' => $program->slug,
            'target' => $target,
            'providers' => $providers,
            'status' => 'QUEUED',
            'progress' => (object) [],
            'discovered_count' => 0,
            'errors' => [],
            'created_at' => $now,
            'updated_at' => $now,
            'started_at' => null,
            'finished_at' => null,
            'requested_via' => 'api',
        ]);

        return (new DiscoveryJobResource($job))->response()->setStatusCode(201);
    }

    public function cancel(string $id)
    {
        $job = $this->findJob($id);

        if (! in_array($job->status, ['QUEUED', 'RUNNING'], true)) {
            return response()->json([
                'message' => 'Only queued or running jobs can be cancelled.',
                'status' => $job->status,
            ], 409);
        }

        $job->status = 'CANCELLED';
        $job->updated_at = now()->utc();
        $job->save();

        return new DiscoveryJobResource($job->fresh());
    }

    /** Explicit wildcard in-scope roots only (mirrors core.discovery.scope_roots). */
    private function isAuthorizedRoot(Program $program, string $target): bool
    {
        $outRoots = [];
        foreach ((array) $program->outScopes as $entry) {
            if (is_string($entry)) {
                $outRoots[] = strtolower(trim(str_starts_with($entry, '*.') ? substr($entry, 2) : $entry));
            }
        }

        foreach ((array) $program->scopes as $entry) {
            if (! is_string($entry) || ! str_starts_with($entry, '*.')) {
                continue;
            }
            $root = strtolower(rtrim(trim(substr($entry, 2)), '.'));
            if ($root === $target && ! in_array($target, $outRoots, true)) {
                return true;
            }
        }

        return false;
    }

    private function findJob(string $id): DiscoveryJob
    {
        try {
            return DiscoveryJob::query()->findOrFail($id);
        } catch (\Throwable) {
            abort(404, 'Discovery job not found.');
        }
    }
}
