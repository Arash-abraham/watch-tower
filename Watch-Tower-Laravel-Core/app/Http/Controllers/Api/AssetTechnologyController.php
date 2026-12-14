<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\FingerprintJobResource;
use App\Http\Resources\TechnologyEventResource;
use App\Http\Resources\TechnologyObservationResource;
use App\Http\Resources\TechnologyVersionResource;
use App\Models\Asset;
use App\Models\FingerprintJob;
use App\Models\TechnologyEvent;
use App\Models\TechnologyObservation;
use App\Models\TechnologyVersion;
use App\Support\Mongo;
use Illuminate\Http\Request;

/**
 * Per-asset technology intelligence: current stack, version history,
 * change events, exposure review items and scope-gated fingerprint
 * requests. Fingerprinting never accepts arbitrary URLs — only
 * assets that already exist in the inventory can be queued, and the
 * Python engine re-checks scope authorization before any request.
 */
class AssetTechnologyController extends Controller
{
    /** Rich Module 03 observations for one asset. */
    public function technologies(string $id)
    {
        $asset = $this->findAsset($id);

        $observations = TechnologyObservation::query()
            ->whereIn('asset_id', Mongo::idVariants((string) $asset->id))
            ->orderByDesc('confidence')
            ->limit(200)
            ->get();

        return TechnologyObservationResource::collection($observations);
    }

    public function history(string $id)
    {
        $asset = $this->findAsset($id);

        $versions = TechnologyVersion::query()
            ->whereIn('asset_id', Mongo::idVariants((string) $asset->id))
            ->orderByDesc('last_seen')
            ->limit(500)
            ->get();

        return TechnologyVersionResource::collection($versions);
    }

    public function events(Request $request, string $id)
    {
        $asset = $this->findAsset($id);
        $perPage = min(max((int) $request->query('per_page', 50), 1), 200);

        $events = TechnologyEvent::query()
            ->whereIn('asset_id', Mongo::idVariants((string) $asset->id))
            ->orderByDesc('created_at')
            ->paginate($perPage)
            ->withQueryString();

        return TechnologyEventResource::collection($events);
    }

    public function exposure(string $id)
    {
        $asset = $this->findAsset($id);

        $observations = TechnologyObservation::query()
            ->whereIn('asset_id', Mongo::idVariants((string) $asset->id))
            ->whereNotNull('exposure')
            ->orderByDesc('last_seen')
            ->limit(200)
            ->get();

        return response()->json([
            'data' => TechnologyObservationResource::collection($observations)->resolve(),
            'meta' => [
                'disclaimer' => 'Exposure labels are conservative review signals derived from '
                    .'version comparison against advisory and end-of-life reference data. '
                    .'They are NOT confirmed vulnerabilities; nothing was exploited or validated.',
            ],
        ]);
    }

    /** Queue one scope-gated fingerprint job for an existing asset. */
    public function fingerprint(Request $request, string $id)
    {
        $asset = $this->findAsset($id);
        $payload = $request->validate([
            'priority' => ['nullable', 'integer', 'min:0', 'max:100'],
        ]);

        if ($asset->asset_type !== 'SUBDOMAIN') {
            abort(422, 'Only SUBDOMAIN assets can be fingerprinted.');
        }

        $programId = collect($asset->program_ids ?? [])->first();
        if ($programId === null) {
            abort(422, 'Asset has no program association; fingerprinting requires a program scope.');
        }

        $existing = FingerprintJob::query()
            ->where('job_type', 'ASSET')
            ->whereIn('asset_id', Mongo::idVariants((string) $asset->id))
            ->whereIn('status', ['QUEUED', 'RUNNING'])
            ->first();
        if ($existing !== null) {
            return (new FingerprintJobResource($existing))
                ->additional(['meta' => ['created' => false]])
                ->response()
                ->setStatusCode(200);
        }

        $job = FingerprintJob::query()->create([
            'job_type' => 'ASSET',
            'asset_id' => $asset->getRawOriginal('_id') ?? $asset->id,
            'program_id' => $programId,
            'status' => 'QUEUED',
            'priority' => (int) ($payload['priority'] ?? 50),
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

    private function findAsset(string $id): Asset
    {
        try {
            return Asset::query()->findOrFail($id);
        } catch (\Throwable) {
            abort(404, 'Asset not found.');
        }
    }
}
