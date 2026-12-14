<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\AdvisoryResource;
use App\Models\AdvisoryIntelligence;
use App\Models\Asset;
use App\Models\TechnologyObservation;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/**
 * Advisory intelligence (Module 06) — public feeds only (CISA KEV, NVD).
 *
 * Advisory records are signals for manual review. They never assert
 * exploitability; applicability must be established from version
 * evidence and Module 02 scope authorization stays mandatory.
 */
class AdvisoriesController extends Controller
{
    /** Mirror of Python PRODUCT_ALIASES (exact lowercase matching only). */
    private const PRODUCT_ALIASES = [
        'jquery' => ['jquery'],
        'lodash' => ['lodash'],
        'bootstrap' => ['bootstrap'],
        'django' => ['django'],
        'laravel' => ['laravel', 'laravel/framework'],
        'ruby on rails' => ['rails'],
        'express' => ['express'],
        'next.js' => ['next.js'],
        'wordpress' => ['wordpress'],
        'nginx' => ['nginx'],
        'apache' => ['apache http server', 'http_server', 'apache'],
        'drupal' => ['drupal'],
        'gitlab' => ['gitlab'],
        'grafana' => ['grafana'],
        'jenkins' => ['jenkins'],
    ];

    public function index(Request $request)
    {
        $filters = $request->validate([
            'source' => ['nullable', 'string', Rule::in(['cisa-kev', 'nvd'])],
            'kev_only' => ['nullable', 'string', Rule::in(['true', 'false'])],
            'product' => ['nullable', 'string', 'max:120'],
            'q' => ['nullable', 'string', 'max:64'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = AdvisoryIntelligence::query();
        if (! empty($filters['source'])) {
            $query->where('source', $filters['source']);
        }
        if (! empty($filters['kev_only']) && $filters['kev_only'] === 'true') {
            $query->where('kev_listed', true);
        }
        if (! empty($filters['product'])) {
            $query->where('product', strtolower($filters['product']));
        }
        if (! empty($filters['q'])) {
            $query->where('cve_id', 'regex', '/' . Mongo::regexSafe($filters['q']) . '/i');
        }
        $query->orderByDesc('retrieved_at')->orderByDesc('created_at');

        return AdvisoryResource::collection(
            $query->paginate($perPage)->withQueryString()
        );
    }

    public function show(string $id)
    {
        $advisory = $this->find($id);
        if ($advisory === null) {
            return response()->json(['data' => null, 'message' => "Advisory not found: {$id}"], 404);
        }
        return new AdvisoryResource($advisory);
    }

    /**
     * Advisories whose product exactly matches an observed technology of
     * the asset (aliased, conservative). This is a review lead, never a
     * verdict — see the disclaimer in every payload.
     */
    public function forAsset(string $assetId)
    {
        $asset = $this->findAsset($assetId);
        if ($asset === null) {
            return response()->json(['data' => null, 'message' => "Asset not found: {$assetId}"], 404);
        }
        try {
            $observations = TechnologyObservation::query()
                ->whereIn('asset_id', Mongo::idVariants((string) $asset->_id))
                ->where('status', 'ACTIVE')
                ->limit(500)
                ->get(['technology', 'version', 'version_precision']);
        } catch (\Throwable) {
            $observations = collect();
        }

        $products = [];
        foreach ($observations as $observation) {
            $technology = strtolower((string) ($observation->technology ?? ''));
            if ($technology === '') {
                continue;
            }
            foreach (self::PRODUCT_ALIASES[$technology] ?? [$technology] as $alias) {
                $products[] = $alias;
            }
        }
        $products = array_values(array_unique($products));

        $matches = $products === [] ? collect() : AdvisoryIntelligence::query()
            ->whereIn('product', $products)
            ->orderByDesc('kev_listed')
            ->orderByDesc('retrieved_at')
            ->limit(50)
            ->get();

        return response()->json(['data' => [
            'asset_id' => (string) $asset->_id,
            'asset_value' => $asset->canonical_value ?? null,
            'observed_technologies' => $observations->map(
                fn ($o) => ['technology' => $o->technology, 'version' => $o->version ?? null,
                    'version_precision' => $o->version_precision ?? 'UNKNOWN'])->values(),
            'matched_products' => $products,
            'advisory_count' => $matches->count(),
            'advisories' => AdvisoryResource::collection($matches),
            'disclaimer' => 'Advisory applicability is a review signal only. Version evidence and '
                . 'scope authorization are required; exploitability is never asserted.',
        ]]);
    }

    /** Advisory ingestion runs in the Python collector (public feeds only). */
    public function refresh()
    {
        return response()->json(['data' => [
            'queued' => false,
            'message' => 'Advisory ingestion is performed by the Python collector from hard-coded '
                . 'public feed hosts (cisa.gov, services.nvd.nist.gov). This API never fetches '
                . 'remote advisories itself; run the collector to refresh intelligence.',
        ]], 200);
    }

    private function find(string $id): ?AdvisoryIntelligence
    {
        foreach (Mongo::idVariants($id) as $variant) {
            $advisory = AdvisoryIntelligence::query()->where('_id', $variant)->first();
            if ($advisory) {
                return $advisory;
            }
        }
        return AdvisoryIntelligence::query()->where('cve_id', strtoupper($id))->first();
    }

    private function findAsset(string $id): ?Asset
    {
        try {
            foreach (Mongo::idVariants($id) as $variant) {
                $asset = Asset::query()->where('_id', $variant)->first();
                if ($asset) {
                    return $asset;
                }
            }
        } catch (\Throwable) {
            return null;
        }
        return null;
    }
}
