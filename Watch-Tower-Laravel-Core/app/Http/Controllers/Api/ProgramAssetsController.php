<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\AssetResource;
use App\Models\Asset;
use App\Models\AssetProgram;
use App\Models\Program;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/** Assets associated with one Bug Bounty program. */
class ProgramAssetsController extends Controller
{
    public function index(Request $request, string $id)
    {
        $program = $this->findProgram($id);
        $filters = $request->validate([
            'type' => ['nullable', Rule::in(Asset::TYPES)],
            'scope' => ['nullable', Rule::in(Asset::SCOPE_STATUSES)],
            'status' => ['nullable', Rule::in(Asset::STATUSES)],
            'q' => ['nullable', 'string', 'max:253'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = Asset::query()->whereIn('program_ids', Mongo::idVariants((string) $program->id));

        if (isset($filters['type'])) {
            $query->where('asset_type', $filters['type']);
        }
        if (isset($filters['scope'])) {
            $query->where('scope_status', $filters['scope']);
        }
        if (isset($filters['status'])) {
            $query->where('status', $filters['status']);
        }
        $search = trim($filters['q'] ?? '');
        if ($search !== '') {
            $query->where('canonical_value', 'regex', '/'.Mongo::regexSafe($search).'/i');
        }

        $assets = $query->orderByDesc('last_seen')->orderBy('canonical_value')
            ->paginate($perPage)->withQueryString();

        return AssetResource::collection($assets);
    }

    public function statistics(string $id)
    {
        $program = $this->findProgram($id);
        $variants = Mongo::idVariants((string) $program->id);

        $base = fn () => Asset::query()->whereIn('program_ids', $variants);

        $byType = [];
        foreach (Asset::TYPES as $type) {
            $count = $base()->where('asset_type', $type)->count();
            if ($count > 0) {
                $byType[$type] = $count;
            }
        }

        $byScope = [];
        foreach (Asset::SCOPE_STATUSES as $scope) {
            $count = $base()->where('scope_status', $scope)->count();
            if ($count > 0) {
                $byScope[$scope] = $count;
            }
        }

        return response()->json([
            'data' => [
                'program_id' => (string) $program->id,
                'source' => $program->source,
                'slug' => $program->slug,
                'total_assets' => $base()->count(),
                'active_assets' => $base()->where('status', 'ACTIVE')->count(),
                'new_24h' => $base()->where('first_seen', '>=', now()->subDay())->count(),
                'by_type' => (object) $byType,
                'by_scope' => (object) $byScope,
                'associations' => AssetProgram::query()
                    ->whereIn('program_id', $variants)->count(),
                'generated_at' => now()->toIso8601String(),
            ],
        ]);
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
