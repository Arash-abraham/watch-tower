<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\AssetRelationshipResource;
use App\Http\Resources\AssetResource;
use App\Models\Asset;
use App\Models\AssetRelationship;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/** Relationship listing and bounded graph traversal. */
class RelationshipsController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'type' => ['nullable', Rule::in(AssetRelationship::TYPES)],
            'provider' => ['nullable', 'string', 'max:64'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = AssetRelationship::query()->orderByDesc('last_seen');
        if (isset($filters['type'])) {
            $query->where('relationship_type', $filters['type']);
        }
        if (isset($filters['provider'])) {
            $query->where('provider', $filters['provider']);
        }

        return AssetRelationshipResource::collection($query->paginate($perPage)->withQueryString());
    }

    /**
     * Bounded breadth-first traversal around one asset. Depth is
     * capped at 3 and edges at 300 so the graph endpoint can never
     * return an unlimited graph.
     */
    public function graph(Request $request)
    {
        $data = $request->validate([
            'asset_id' => ['required', 'string', 'max:64'],
            'depth' => ['nullable', 'integer', 'min:1', 'max:3'],
            'limit' => ['nullable', 'integer', 'min:1', 'max:300'],
            'type' => ['nullable', Rule::in(AssetRelationship::TYPES)],
        ]);

        try {
            $root = Asset::query()->findOrFail($data['asset_id']);
        } catch (\Throwable) {
            abort(404, 'Asset not found.');
        }

        $depth = (int) ($data['depth'] ?? 2);
        $limit = (int) ($data['limit'] ?? 150);

        $seen = [(string) $root->id => true];
        $frontier = [(string) $root->id];
        $edges = collect();
        $truncated = false;

        for ($level = 0; $level < $depth && $frontier !== []; $level++) {
            // One query per level (bounded by depth<=3), not per node.
            $variants = collect($frontier)->flatMap(fn ($id) => Mongo::idVariants($id))->all();

            $query = AssetRelationship::query()
                ->where(function ($q) use ($variants) {
                    $q->whereIn('source_asset_id', $variants)->orWhereIn('target_asset_id', $variants);
                });
            if (isset($data['type'])) {
                $query->where('relationship_type', $data['type']);
            }
            $levelEdges = $query->limit($limit - $edges->count() + 1)->get();

            $next = [];
            foreach ($levelEdges as $edge) {
                if ($edges->count() >= $limit) {
                    $truncated = true;
                    break;
                }
                $edgeKey = (string) $edge->id;
                if ($edges->has($edgeKey)) {
                    continue;
                }
                $edges->put($edgeKey, $edge);
                foreach ([(string) $edge->source_asset_id, (string) $edge->target_asset_id] as $endpoint) {
                    if (! isset($seen[$endpoint])) {
                        $seen[$endpoint] = true;
                        $next[] = $endpoint;
                    }
                }
            }
            if ($truncated) {
                break;
            }
            $frontier = $next;
        }

        $nodeIds = collect(array_keys($seen))->flatMap(fn ($id) => Mongo::idVariants($id))->all();
        $nodes = Asset::query()->whereIn('_id', $nodeIds)->limit(count($seen))->get();

        return response()->json([
            'data' => [
                'root_id' => (string) $root->id,
                'nodes' => AssetResource::collection($nodes),
                'edges' => AssetRelationshipResource::collection($edges->values()),
                'truncated' => $truncated,
                'depth' => $depth,
            ],
        ]);
    }
}
