<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\FingerprintJobResource;
use App\Http\Resources\TechnologyObservationResource;
use App\Models\FingerprintJob;
use App\Models\Program;
use App\Models\TechnologyCatalogEntry;
use App\Models\TechnologyObservation;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/** Program-level technology inventory and fingerprint requests. */
class ProgramTechnologyController extends Controller
{
    public function index(Request $request, string $id)
    {
        $program = $this->findProgram($id);
        $filters = $request->validate([
            'category' => ['nullable', Rule::in(TechnologyCatalogEntry::CATEGORIES)],
            'status' => ['nullable', Rule::in(TechnologyObservation::STATUSES)],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = TechnologyObservation::query()
            ->whereIn('program_id', Mongo::idVariants((string) $program->id))
            ->orderByDesc('last_seen');
        if (isset($filters['category'])) {
            $query->where('category', $filters['category']);
        }
        if (isset($filters['status'])) {
            $query->where('status', $filters['status']);
        }

        return TechnologyObservationResource::collection(
            $query->paginate($perPage)->withQueryString()
        );
    }

    public function statistics(string $id)
    {
        $program = $this->findProgram($id);
        $variants = Mongo::idVariants((string) $program->id);

        $byCategory = [];
        foreach (TechnologyCatalogEntry::CATEGORIES as $category) {
            $count = TechnologyObservation::query()
                ->whereIn('program_id', $variants)->where('category', $category)->count();
            if ($count > 0) {
                $byCategory[$category] = $count;
            }
        }

        $technologies = TechnologyObservation::query()
            ->whereIn('program_id', $variants)
            ->orderByDesc('last_seen')->limit(500)
            ->pluck('technology')->filter()->unique()->values();

        return response()->json([
            'data' => [
                'observations_total' => TechnologyObservation::query()
                    ->whereIn('program_id', $variants)->count(),
                'distinct_technologies' => $technologies->count(),
                'with_exposure_labels' => TechnologyObservation::query()
                    ->whereIn('program_id', $variants)
                    ->where('exposure.labels', '!=', [])->whereNotNull('exposure')->count(),
                'by_category' => (object) $byCategory,
            ],
        ]);
    }

    /** Queue one scope-gated fingerprint job covering the program. */
    public function fingerprint(Request $request, string $id)
    {
        $program = $this->findProgram($id);
        $payload = $request->validate([
            'priority' => ['nullable', 'integer', 'min:0', 'max:100'],
        ]);

        $existing = FingerprintJob::query()
            ->where('job_type', 'PROGRAM')
            ->whereIn('program_id', Mongo::idVariants((string) $program->id))
            ->whereIn('status', ['QUEUED', 'RUNNING'])
            ->first();
        if ($existing !== null) {
            return (new FingerprintJobResource($existing))
                ->additional(['meta' => ['created' => false]])
                ->response()
                ->setStatusCode(200);
        }

        $job = FingerprintJob::query()->create([
            'job_type' => 'PROGRAM',
            'asset_id' => null,
            'program_id' => $program->getRawOriginal('_id') ?? $program->id,
            'status' => 'QUEUED',
            'priority' => (int) ($payload['priority'] ?? 40),
            'requested_by' => 'api',
            'attempts' => 0,
            'max_attempts' => 3,
            'error' => null,
            'result_summary' => null,
            'created_at' => now()->utc(),
            'started_at' => null,
            'finished_at' => null,
        ]);

        return (new FingerprintJobResource($job))
            ->additional(['meta' => ['created' => true]])
            ->response()
            ->setStatusCode(201);
    }

    private function findProgram(string $id): Program
    {
        try {
            return Program::query()->findOrFail($id);
        } catch (\Throwable) {
            abort(404, 'Program not found.');
        }
    }
}
