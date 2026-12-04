<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\ScopeRuleResource;
use App\Models\ScopeRule;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/** Cross-program scope rule explorer (read-only). */
class ScopeRulesController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'inclusion' => ['nullable', Rule::in(ScopeRule::INCLUSIONS)],
            'rule_type' => ['nullable', Rule::in(ScopeRule::RULE_TYPES)],
            'source' => ['nullable', 'string', 'max:64'],
            'program' => ['nullable', 'string', 'max:64'],
            'active' => ['nullable', 'in:true,false,1,0'],
            'valid' => ['nullable', 'in:true,false,1,0'],
            'q' => ['nullable', 'string', 'max:253'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = ScopeRule::query();
        if (isset($filters['inclusion'])) {
            $query->where('inclusion', $filters['inclusion']);
        }
        if (isset($filters['rule_type'])) {
            $query->where('rule_type', $filters['rule_type']);
        }
        if (isset($filters['source'])) {
            $query->where('source', $filters['source']);
        }
        if (isset($filters['program'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program']));
        }
        if (array_key_exists('active', $filters) && $filters['active'] !== null) {
            $query->where('active', in_array($filters['active'], ['true', '1'], true));
        }
        if (array_key_exists('valid', $filters) && $filters['valid'] !== null) {
            $query->where('valid', in_array($filters['valid'], ['true', '1'], true));
        }
        $search = trim($filters['q'] ?? '');
        if ($search !== '') {
            $query->where('value', 'regex', '/'.Mongo::regexSafe($search).'/i');
        }

        $sort = $request->query('sort') === 'value' ? 'value' : 'last_seen';
        $direction = $request->query('direction') === 'asc' ? 'asc' : 'desc';

        return ScopeRuleResource::collection(
            $query->orderBy($sort, $direction)->paginate($perPage)->withQueryString()
        );
    }

    public function statistics()
    {
        $byType = [];
        foreach (ScopeRule::RULE_TYPES as $type) {
            $count = ScopeRule::query()->where('rule_type', $type)->where('active', true)->count();
            if ($count > 0) {
                $byType[$type] = $count;
            }
        }

        return response()->json([
            'data' => [
                'total' => ScopeRule::query()->count(),
                'active' => ScopeRule::query()->where('active', true)->count(),
                'inactive' => ScopeRule::query()->where('active', false)->count(),
                'invalid' => ScopeRule::query()->where('valid', false)->count(),
                'include' => ScopeRule::query()->where('inclusion', 'INCLUDE')->where('active', true)->count(),
                'exclude' => ScopeRule::query()->where('inclusion', 'EXCLUDE')->where('active', true)->count(),
                'by_type' => (object) $byType,
            ],
        ]);
    }
}
