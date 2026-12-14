<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\TechnologyAdvisoryResource;
use App\Http\Resources\TechnologyCatalogResource;
use App\Http\Resources\TechnologyObservationResource;
use App\Http\Resources\TechnologyProviderStatusResource;
use App\Http\Resources\TechnologySignatureResource;
use App\Models\TechnologyAdvisory;
use App\Models\TechnologyCatalogEntry;
use App\Models\TechnologyObservation;
use App\Models\TechnologyProviderStatus;
use App\Models\TechnologySignature;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/**
 * Technology catalog, categories, statistics and the observation
 * inventory. All data is written by the Python Technology
 * Intelligence Engine; this API is read-only.
 */
class TechnologyCatalogController extends Controller
{
    public function catalog(Request $request)
    {
        $filters = $request->validate([
            'category' => ['nullable', Rule::in(TechnologyCatalogEntry::CATEGORIES)],
            'q' => ['nullable', 'string', 'max:128'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = TechnologyCatalogEntry::query()->orderByDesc('last_observed');
        if (isset($filters['category'])) {
            $query->where('category', $filters['category']);
        }
        if (($filters['q'] ?? '') !== '') {
            $query->where('name', 'regex', '/'.Mongo::regexSafe($filters['q']).'/i');
        }

        return TechnologyCatalogResource::collection($query->paginate($perPage)->withQueryString());
    }

    public function categories()
    {
        $categories = [];
        foreach (TechnologyCatalogEntry::CATEGORIES as $category) {
            $count = TechnologyCatalogEntry::query()->where('category', $category)->count();
            $categories[] = [
                'category' => $category,
                'technologies' => $count,
                'observations' => TechnologyObservation::query()
                    ->where('category', $category)->count(),
            ];
        }

        return response()->json(['data' => $categories]);
    }

    public function statistics()
    {
        $byCategory = [];
        foreach (TechnologyCatalogEntry::CATEGORIES as $category) {
            $count = TechnologyObservation::query()->where('category', $category)->count();
            if ($count > 0) {
                $byCategory[$category] = $count;
            }
        }

        $byStatus = [];
        foreach (TechnologyObservation::STATUSES as $status) {
            $count = TechnologyObservation::query()->where('status', $status)->count();
            if ($count > 0) {
                $byStatus[$status] = $count;
            }
        }

        $byExposure = [];
        foreach (TechnologyObservation::EXPOSURE_LABELS as $label) {
            $count = TechnologyObservation::query()->where('exposure.labels', $label)->count();
            if ($count > 0) {
                $byExposure[$label] = $count;
            }
        }

        $topTechnologies = [];
        $names = TechnologyObservation::query()->orderByDesc('last_seen')
            ->limit(500)->pluck('technology')->filter()->countBy()
            ->sortDesc()->take(10);
        foreach ($names as $name => $count) {
            $topTechnologies[] = ['technology' => $name, 'observations' => $count];
        }

        return response()->json([
            'data' => [
                'catalog_total' => TechnologyCatalogEntry::query()->count(),
                'observations_total' => TechnologyObservation::query()->count(),
                'with_version' => TechnologyObservation::query()
                    ->whereNotNull('version')->count(),
                'signatures_enabled' => TechnologySignature::query()->where('enabled', true)->count(),
                'by_category' => (object) $byCategory,
                'by_status' => (object) $byStatus,
                'by_exposure_label' => (object) $byExposure,
                'top_technologies' => $topTechnologies,
            ],
        ]);
    }

    /** Observation inventory with filters (dashboard page 21.2). */
    public function observations(Request $request)
    {
        $filters = $request->validate([
            'category' => ['nullable', Rule::in(TechnologyCatalogEntry::CATEGORIES)],
            'status' => ['nullable', Rule::in(TechnologyObservation::STATUSES)],
            'technology' => ['nullable', 'string', 'max:128'],
            'label' => ['nullable', Rule::in(TechnologyObservation::EXPOSURE_LABELS)],
            'program' => ['nullable', 'string', 'max:64'],
            'q' => ['nullable', 'string', 'max:128'],
            'min_confidence' => ['nullable', 'numeric', 'min:0', 'max:1'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = TechnologyObservation::query()->orderByDesc('last_seen');
        if (isset($filters['category'])) {
            $query->where('category', $filters['category']);
        }
        if (isset($filters['status'])) {
            $query->where('status', $filters['status']);
        }
        if (isset($filters['technology'])) {
            $query->where('technology', mb_strtolower($filters['technology']));
        }
        if (isset($filters['label'])) {
            $query->where('exposure.labels', $filters['label']);
        }
        if (isset($filters['program'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program']));
        }
        if (($filters['q'] ?? '') !== '') {
            $regex = '/'.Mongo::regexSafe($filters['q']).'/i';
            $query->where(function ($inner) use ($regex) {
                $inner->where('technology', 'regex', $regex)
                    ->orWhere('hostname', 'regex', $regex);
            });
        }
        if (isset($filters['min_confidence'])) {
            $query->where('confidence', '>=', (float) $filters['min_confidence']);
        }

        return TechnologyObservationResource::collection(
            $query->paginate($perPage)->withQueryString()
        );
    }

    /** Catalog detail by id or canonical name. */
    public function show(string $id)
    {
        $entry = $this->findEntry($id);

        return new TechnologyCatalogResource($entry);
    }

    /** Advisories known for one catalog technology. */
    public function advisories(string $id)
    {
        $entry = $this->findEntry($id);

        $advisories = TechnologyAdvisory::query()
            ->where('technology', $entry->name)
            ->orderByDesc('fetched_at')
            ->limit(200)
            ->get();

        return TechnologyAdvisoryResource::collection($advisories);
    }

    public function signatures(Request $request)
    {
        $perPage = min(max((int) $request->query('per_page', 50), 1), 200);

        return TechnologySignatureResource::collection(
            TechnologySignature::query()->orderBy('signature_id')
                ->paginate($perPage)->withQueryString()
        );
    }

    public function providers()
    {
        return TechnologyProviderStatusResource::collection(
            TechnologyProviderStatus::query()->whereNotNull('provider')
                ->orderBy('provider')->get()
        );
    }

    private function findEntry(string $id): TechnologyCatalogEntry
    {
        $entry = TechnologyCatalogEntry::query()
            ->whereIn('_id', Mongo::idVariants($id))
            ->first();
        if ($entry === null) {
            $entry = TechnologyCatalogEntry::query()
                ->where('name', mb_strtolower($id))
                ->first();
        }
        if ($entry === null) {
            abort(404, 'Technology not found in catalog.');
        }

        return $entry;
    }
}
