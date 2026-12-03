<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Models\Program;
use App\Models\ScopeSnapshot;
use App\Support\Mongo;
use App\Support\ScopeMatcher;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/**
 * Synchronous scope evaluation against the latest stored snapshot.
 *
 * Matching semantics mirror the authoritative Python evaluator
 * (conservative: wildcard excludes apex, exact excludes subdomains,
 * exclusions win by specificity, ambiguity => CONFLICT, no match =>
 * UNKNOWN — never IN_SCOPE on ambiguity).
 */
class ScopeEvaluationController extends Controller
{
    private const ASSET_TYPES = ['DOMAIN', 'SUBDOMAIN', 'HOSTNAME', 'IP', 'URL'];

    public function evaluate(Request $request)
    {
        $data = $request->validate([
            'program_id' => ['required', 'string', 'max:64'],
            'asset' => ['required', 'string', 'max:2048'],
            'asset_type' => ['nullable', Rule::in(self::ASSET_TYPES)],
        ]);

        [$matcher, $program] = $this->matcherFor($data['program_id']);

        $result = $matcher->evaluate($data['asset'], $data['asset_type'] ?? 'SUBDOMAIN');
        $result['program_id'] = (string) $program->id;
        $result['program_name'] = $program->program_name;

        return response()->json(['data' => $result]);
    }

    public function evaluateBatch(Request $request)
    {
        $data = $request->validate([
            'program_id' => ['required', 'string', 'max:64'],
            'assets' => ['required', 'array', 'min:1', 'max:500'],
            'assets.*.asset' => ['required', 'string', 'max:2048'],
            'assets.*.asset_type' => ['nullable', Rule::in(self::ASSET_TYPES)],
        ]);

        [$matcher, $program] = $this->matcherFor($data['program_id']);

        $results = [];
        foreach ($data['assets'] as $item) {
            $results[] = $matcher->evaluate($item['asset'], $item['asset_type'] ?? 'SUBDOMAIN');
        }

        return response()->json([
            'data' => [
                'program_id' => (string) $program->id,
                'program_name' => $program->program_name,
                'count' => count($results),
                'results' => $results,
            ],
        ]);
    }

    /** @return array{0: ScopeMatcher, 1: Program} */
    private function matcherFor(string $programId): array
    {
        try {
            $program = Program::query()->findOrFail($programId);
        } catch (\Throwable) {
            abort(404, 'Program not found.');
        }

        $snapshot = ScopeSnapshot::query()
            ->whereIn('program_id', Mongo::idVariants((string) $program->id))
            ->orderByDesc('version_number')
            ->first();

        if ($snapshot === null) {
            abort(409, 'No scope snapshot yet for this program; run the collector first.');
        }

        return [ScopeMatcher::fromSnapshot($snapshot->toArray()), $program];
    }
}
