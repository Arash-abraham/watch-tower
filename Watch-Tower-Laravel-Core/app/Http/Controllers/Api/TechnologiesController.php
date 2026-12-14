<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\TechnologyResource;
use App\Models\Technology;
use App\Support\Mongo;
use Illuminate\Http\Request;

/** Read-only technology observation inventory. */
class TechnologiesController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'category' => ['nullable', 'string', 'max:64'],
            'q' => ['nullable', 'string', 'max:128'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = Technology::query()->orderByDesc('last_seen');

        if (isset($filters['category'])) {
            $query->where('category', $filters['category']);
        }
        $search = trim($filters['q'] ?? '');
        if ($search !== '') {
            $query->where('name', 'regex', '/'.Mongo::regexSafe($search).'/i');
        }

        return TechnologyResource::collection($query->paginate($perPage)->withQueryString());
    }
}
