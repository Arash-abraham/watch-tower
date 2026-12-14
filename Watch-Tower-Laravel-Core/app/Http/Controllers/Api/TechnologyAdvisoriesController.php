<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\TechnologyAdvisoryResource;
use App\Models\TechnologyAdvisory;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/**
 * Advisory reference data. Advisories are review signals matched
 * conservatively against observed versions — never presented as
 * confirmed vulnerabilities.
 */
class TechnologyAdvisoriesController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'technology' => ['nullable', 'string', 'max:128'],
            'source' => ['nullable', Rule::in(TechnologyAdvisory::SOURCES)],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = TechnologyAdvisory::query()->orderByDesc('fetched_at');
        if (isset($filters['technology'])) {
            $query->where('technology', mb_strtolower($filters['technology']));
        }
        if (isset($filters['source'])) {
            $query->where('source', $filters['source']);
        }

        return TechnologyAdvisoryResource::collection(
            $query->paginate($perPage)->withQueryString()
        )->additional([
            'meta' => [
                'disclaimer' => 'Advisory matches are conservative review signals, '
                    .'not confirmed vulnerabilities.',
            ],
        ]);
    }
}
