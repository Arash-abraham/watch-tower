<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\AssetEventResource;
use App\Http\Resources\AssetObservationResource;
use App\Http\Resources\AssetRelationshipResource;
use App\Http\Resources\AssetResource;
use App\Http\Resources\CertificateResource;
use App\Http\Resources\DnsRecordResource;
use App\Http\Resources\TechnologyResource;
use App\Models\Asset;
use App\Models\AssetEvent;
use App\Models\AssetObservation;
use App\Models\AssetRelationship;
use App\Models\Certificate;
use App\Models\DnsRecord;
use App\Models\Technology;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/**
 * Read-only API over the unified asset inventory written by the
 * Python Asset Intelligence Engine.
 */
class AssetsController extends Controller
{
    private const SORTABLE = [
        'first_seen' => 'first_seen',
        'last_seen' => 'last_seen',
        'type' => 'asset_type',
        'value' => 'canonical_value',
        'scope' => 'scope_status',
        'confidence' => 'confidence',
    ];

    public function index(Request $request)
    {
        $filters = $request->validate([
            'type' => ['nullable', Rule::in(Asset::TYPES)],
            'scope' => ['nullable', Rule::in(Asset::SCOPE_STATUSES)],
            'status' => ['nullable', Rule::in(Asset::STATUSES)],
            'provider' => ['nullable', 'string', 'max:64'],
            'program' => ['nullable', 'string', 'max:64'],
            'q' => ['nullable', 'string', 'max:253'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);
        $sort = self::SORTABLE[$request->query('sort', 'last_seen')] ?? 'last_seen';
        $direction = $request->query('direction') === 'asc' ? 'asc' : 'desc';

        $query = Asset::query();

        if (isset($filters['type'])) {
            $query->where('asset_type', $filters['type']);
        }
        if (isset($filters['scope'])) {
            $query->where('scope_status', $filters['scope']);
        }
        if (isset($filters['status'])) {
            $query->where('status', $filters['status']);
        }
        if (isset($filters['provider'])) {
            $query->where('providers', $filters['provider']);
        }
        if (isset($filters['program'])) {
            $query->whereIn('program_ids', Mongo::idVariants($filters['program']));
        }

        $search = trim($filters['q'] ?? '');
        if ($search !== '') {
            $query->where('canonical_value', 'regex', '/'.Mongo::regexSafe($search).'/i');
        }

        $assets = $query->orderBy($sort, $direction)->orderBy('canonical_value')
            ->paginate($perPage)->withQueryString();

        return AssetResource::collection($assets);
    }

    public function show(string $id)
    {
        return new AssetResource($this->findAsset($id));
    }

    /** Global inventory statistics for the overview dashboard. */
    public function statistics()
    {
        $dayAgo = now()->subDay();

        $byType = [];
        foreach (Asset::TYPES as $type) {
            $count = Asset::query()->where('asset_type', $type)->count();
            if ($count > 0) {
                $byType[$type] = $count;
            }
        }

        $byScope = [];
        foreach (Asset::SCOPE_STATUSES as $scope) {
            $count = Asset::query()->where('scope_status', $scope)->count();
            if ($count > 0) {
                $byScope[$scope] = $count;
            }
        }

        $recentEvents = AssetEvent::query()->orderByDesc('timestamp')->limit(15)->get();

        return response()->json([
            'data' => [
                'total_assets' => Asset::query()->count(),
                'active_assets' => Asset::query()->where('status', 'ACTIVE')->count(),
                'new_24h' => Asset::query()->where('first_seen', '>=', $dayAgo)->count(),
                'in_scope' => $byScope['IN_SCOPE'] ?? 0,
                'out_of_scope' => $byScope['OUT_OF_SCOPE'] ?? 0,
                'unknown' => $byScope['UNKNOWN'] ?? 0,
                'conflict' => $byScope['CONFLICT'] ?? 0,
                'unique_ips' => $byType['IP'] ?? 0,
                'unique_domains' => ($byType['DOMAIN'] ?? 0) + ($byType['SUBDOMAIN'] ?? 0),
                'unique_asns' => $byType['ASN'] ?? 0,
                'certificates' => Certificate::query()->count(),
                'technologies' => Technology::query()->count(),
                'by_type' => (object) $byType,
                'by_scope' => (object) $byScope,
                'recent_events' => AssetEventResource::collection($recentEvents),
                'generated_at' => now()->toIso8601String(),
            ],
        ]);
    }

    public function history(Request $request, string $id)
    {
        $asset = $this->findAsset($id);
        $perPage = min(max((int) $request->query('per_page', 50), 1), 200);

        $events = AssetEvent::query()
            ->whereIn('asset_id', Mongo::idVariants((string) $asset->id))
            ->orderByDesc('timestamp')
            ->paginate($perPage)->withQueryString();

        return AssetEventResource::collection($events);
    }

    public function relationships(Request $request, string $id)
    {
        $asset = $this->findAsset($id);
        $limit = min(max((int) $request->query('limit', 100), 1), 500);
        $ids = Mongo::idVariants((string) $asset->id);

        $edges = AssetRelationship::query()
            ->where(function ($query) use ($ids) {
                $query->whereIn('source_asset_id', $ids)->orWhereIn('target_asset_id', $ids);
            })
            ->orderByDesc('last_seen')
            ->limit($limit)
            ->get();

        // Batch-load every endpoint in one query (no N+1).
        $endpointIds = $edges->flatMap(fn ($edge) => [
            (string) $edge->source_asset_id,
            (string) $edge->target_asset_id,
        ])->unique()->flatMap(fn ($value) => Mongo::idVariants($value))->all();

        $nodes = Asset::query()->whereIn('_id', $endpointIds)->get();

        return response()->json([
            'data' => [
                'asset_id' => (string) $asset->id,
                'relationships' => AssetRelationshipResource::collection($edges),
                'assets' => AssetResource::collection($nodes),
            ],
        ]);
    }

    public function observations(Request $request, string $id)
    {
        $asset = $this->findAsset($id);
        $perPage = min(max((int) $request->query('per_page', 50), 1), 200);

        $observations = AssetObservation::query()
            ->whereIn('asset_id', Mongo::idVariants((string) $asset->id))
            ->orderByDesc('observed_at')
            ->paginate($perPage)->withQueryString();

        return AssetObservationResource::collection($observations);
    }

    public function technologies(string $id)
    {
        $asset = $this->findAsset($id);

        $technologies = Technology::query()
            ->whereIn('asset_id', Mongo::idVariants((string) $asset->id))
            ->orderByDesc('last_seen')
            ->limit(200)
            ->get();

        return TechnologyResource::collection($technologies);
    }

    public function certificates(string $id)
    {
        $asset = $this->findAsset($id);

        $certificates = Certificate::query()
            ->whereIn('asset_ids', Mongo::idVariants((string) $asset->id))
            ->orderByDesc('last_seen')
            ->limit(200)
            ->get();

        // A certificate asset also exposes its own inventory document.
        if ($asset->asset_type === 'CERTIFICATE' && $certificates->isEmpty()) {
            $certificates = Certificate::query()
                ->where('fingerprint', $asset->canonical_value)
                ->get();
        }

        return CertificateResource::collection($certificates);
    }

    public function dns(Request $request, string $id)
    {
        $asset = $this->findAsset($id);
        $perPage = min(max((int) $request->query('per_page', 50), 1), 200);

        $query = DnsRecord::query();
        if (in_array($asset->asset_type, ['DOMAIN', 'SUBDOMAIN'], true)) {
            $query->where('hostname', $asset->canonical_value);
        } else {
            $query->whereIn('asset_id', Mongo::idVariants((string) $asset->id));
        }

        if ($request->filled('record_type')) {
            $recordType = strtoupper((string) $request->query('record_type'));
            abort_unless(in_array($recordType, DnsRecord::RECORD_TYPES, true), 422, 'Invalid record type.');
            $query->where('record_type', $recordType);
        }

        $records = $query->orderByDesc('observed_at')->paginate($perPage)->withQueryString();

        return DnsRecordResource::collection($records);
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
