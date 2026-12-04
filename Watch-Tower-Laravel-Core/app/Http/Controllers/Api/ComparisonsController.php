<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\ProgramComparisonResource;
use App\Models\Program;
use App\Models\ProgramComparison;
use App\Models\ProgramIntelligenceProfile;
use App\Models\ProgramPriorityScore;
use App\Models\ResearchRecommendation;
use App\Support\Mongo;
use Illuminate\Http\Request;

/**
 * Program comparison (Module 06) — stored facts only.
 *
 * Comparisons contain evidence and stored attributes, never win/loss
 * claims, never payout probabilities, never "expected value". A stored
 * comparison may be compared side by side; probabilities are not
 * asserted anywhere in this payload.
 */
class ComparisonsController extends Controller
{
    /** Compare live state of 2..6 programs (stored fields only). */
    public function compare(Request $request)
    {
        $data = $request->validate([
            'program_ids' => ['required', 'array', 'min:2', 'max:6'],
            'program_ids.*' => ['string', 'max:64'],
        ]);
        $programIds = array_values(array_unique($data['program_ids']));
        if (count($programIds) < 2) {
            return response()->json(['data' => null, 'message' => 'Select at least two distinct programs.'], 422);
        }

        $rows = [];
        foreach ($programIds as $id) {
            $program = Program::query()->find($id);
            if ($program === null) {
                return response()->json(['data' => null, 'message' => "Program not found: {$id}"], 404);
            }
            $profile = ProgramIntelligenceProfile::query()
                ->whereIn('program_id', Mongo::idVariants((string) $program->_id))->first();
            $score = ProgramPriorityScore::query()
                ->whereIn('program_id', Mongo::idVariants((string) $program->_id))
                ->orderByDesc('computed_at')->first();
            $openRecs = ResearchRecommendation::query()
                ->whereIn('program_id', Mongo::idVariants((string) $program->_id))
                ->where('status', 'OPEN')->count();

            $rows[] = [
                'program_id' => (string) $program->_id,
                'program_name' => $program->program_name ?? $program->slug,
                'source' => $program->source,
                'slug' => $program->slug,
                'active' => (bool) ($program->active ?? false),
                'offers_bounties' => (bool) (($profile->offers_bounties ?? null) ?? ($program->offersBounties ?? false)),
                'max_bounty' => $profile->max_bounty ?? null,
                'currency' => $profile->currency ?? null,
                'reward_range' => (array) ($profile->reward ?? []),
                'scope_entry_count' => $profile->scope_summary['scopes'] ?? null,
                'technology_count' => $profile->analysis['technology_analysis']['distinct_technologies'] ?? null,
                'total_in_scope_assets' => $profile->analysis['coverage']['total_in_scope_entries'] ?? null,
                'covered' => $profile->analysis['coverage']['covered_entries'] ?? null,
                'coverage_pct' => $profile->analysis['coverage']['coverage_pct'] ?? null,
                'open_recommendations' => $openRecs,
                'priority_total' => $score->total ?? null,
                'priority_category' => $score->category ?? null,
                'confidence' => $score->confidence ?? null,
                'data_quality' => $profile->data_quality ?? null,
            ];
        }

        return response()->json(['data' => [
            'rows' => $rows,
            'generated_at' => now()->utc()->toISOString(),
            'disclaimer' => 'Comparison rows contain stored facts and evidence only. No '
                . 'win/loss prediction, payout probability, or expected value is asserted. '
                . 'Bounty ranges come from advertised program data.',
        ]]);
    }

    public function index(Request $request)
    {
        $perPage = min(max((int) $request->query('per_page', 15), 1), 100);
        $query = ProgramComparison::query()->orderByDesc('created_at');
        return ProgramComparisonResource::collection($query->paginate($perPage));
    }

    public function store(Request $request)
    {
        $data = $request->validate([
            'program_ids' => ['required', 'array', 'min:2', 'max:6'],
            'program_ids.*' => ['string', 'max:64'],
            'note' => ['nullable', 'string', 'max:500'],
        ]);
        $programIds = array_values(array_unique($data['program_ids']));

        if (count($programIds) < 2) {
            return response()->json(['data' => null, 'message' => 'Select at least two distinct programs.'], 422);
        }
        $response = $this->compare($request);
        if ($response->getStatusCode() !== 200) {
            return $response;
        }
        $rows = $response->getData(true)['data']['rows'];

        $comparison = ProgramComparison::create([
            'program_ids' => array_map('strval', $programIds),
            'rows' => $rows,
            'note' => $data['note'] ?? null,
            'created_by' => $this->actor($request),
            'created_at' => now()->utc(),
        ]);

        return (new ProgramComparisonResource($comparison))->response()->setStatusCode(201);
    }

    public function show(string $id)
    {
        foreach (Mongo::idVariants($id) as $variant) {
            $comparison = ProgramComparison::query()->where('_id', $variant)->first();
            if ($comparison) {
                return new ProgramComparisonResource($comparison);
            }
        }
        return response()->json(['data' => null, 'message' => "Comparison not found: {$id}"], 404);
    }

    public function destroy(string $id)
    {
        $comparison = null;
        foreach (Mongo::idVariants($id) as $variant) {
            $comparison = ProgramComparison::query()->where('_id', $variant)->first();
            if ($comparison) {
                break;
            }
        }
        if ($comparison === null) {
            return response()->json(['data' => null, 'message' => "Comparison not found: {$id}"], 404);
        }
        $comparison->delete();
        return response()->json(['data' => ['deleted' => true, 'id' => $id]]);
    }

    private function actor(Request $request): string
    {
        return substr((string) ($request->header('X-Actor-Name') ?: 'api-admin'), 0, 64);
    }
}
