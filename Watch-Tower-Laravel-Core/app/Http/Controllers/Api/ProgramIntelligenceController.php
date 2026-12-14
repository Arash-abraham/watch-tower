<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\ProgramIntelligenceProfileResource;
use App\Http\Resources\PriorityScoreResource;
use App\Http\Resources\ScopeVersionResource;
use App\Models\Program;
use App\Models\ProgramIntelligenceProfile;
use App\Models\ProgramPriorityScore;
use App\Models\ResearchRecommendation;
use App\Models\ResearchPlan;
use App\Models\AdvisoryIntelligence;
use App\Models\ScopeSnapshot;
use App\Models\ScopeCollectionJob;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/**
 * Program Intelligence overview, profiles and per-program detail (Module 06).
 *
 * The Python engine owns profile computation; this API serves the stored
 * results. Sync is queued as an audited request — this API never computes
 * provider fetches itself.
 */
class ProgramIntelligenceController extends Controller
{
    private const SORTABLE = [
        'name' => 'program_name',
        'updated' => 'updated_at',
        'max_bounty' => 'max_bounty',
        'priority' => null, // resolved after fetching latest scores
    ];

    public function overview()
    {
        $profiles = ProgramIntelligenceProfile::query()->count();
        $openRecommendations = ResearchRecommendation::query()->where('status', 'OPEN')->count();
        $acceptedRecommendations = ResearchRecommendation::query()->where('status', 'ACCEPTED')->count();

        $byCategory = [];
        foreach (ResearchRecommendation::CATEGORIES as $category) {
            $count = ResearchRecommendation::query()->where('status', 'OPEN')
                ->where('category', $category)->count();
            if ($count > 0) {
                $byCategory[$category] = $count;
            }
        }

        $activePlans = ResearchPlan::query()
            ->whereIn('status', ['DRAFT', 'READY', 'IN_PROGRESS', 'PAUSED'])->count();
        $completedPlans = ResearchPlan::query()->where('status', 'COMPLETED')->count();
        $advisories = AdvisoryIntelligence::query()->count();
        $kevAdvisories = AdvisoryIntelligence::query()->where('kev_listed', true)->count();

        $topPriorityPrograms = [];
        $seen = [];
        foreach (ProgramPriorityScore::query()->orderByDesc('computed_at')->limit(100)->get() as $score) {
            $pid = (string) $score->program_id;
            if ($pid === '' || isset($seen[$pid])) {
                continue;
            }
            $seen[$pid] = true;
            $program = Program::query()->find($pid);
            $topPriorityPrograms[] = [
                'program_id' => $pid,
                'program_name' => $program?->program_name ?? $pid,
                'source' => $program?->source,
                'slug' => $program?->slug,
                'total' => $score->total,
                'category' => $score->category,
                'confidence' => $score->confidence,
                'computed_at' => $score->computed_at,
            ];
            if (count($topPriorityPrograms) >= 5) {
                break;
            }
        }
        usort($topPriorityPrograms, fn ($a, $b) => ($b['total'] ?? 0) <=> ($a['total'] ?? 0));

        return response()->json(['data' => [
            'profiles' => $profiles,
            'recommendation_summary' => [
                'open' => $openRecommendations,
                'accepted' => $acceptedRecommendations,
                'by_category' => $byCategory,
            ],
            'active_plans' => $activePlans,
            'completed_plans' => $completedPlans,
            'advisories_tracked' => $advisories,
            'kev_advisories' => $kevAdvisories,
            'top_priority_programs' => $topPriorityPrograms,
        ]]);
    }

    public function index(Request $request)
    {
        $filters = $request->validate([
            'source' => ['nullable', 'string', 'max:32'],
            'active' => ['nullable', 'string', Rule::in(['true', 'false'])],
            'bounty_only' => ['nullable', 'string', Rule::in(['true', 'false'])],
            'q' => ['nullable', 'string', 'max:100'],
            'sort' => ['nullable', 'string', Rule::in(array_keys(self::SORTABLE))],
            'direction' => ['nullable', 'string', Rule::in(['asc', 'desc'])],
        ]);
        $perPage = min(max((int) $request->query('per_page', 15), 1), 100);
        $sortKey = $filters['sort'] ?? 'name';
        $direction = ($filters['direction'] ?? 'asc') === 'desc' ? 'desc' : 'asc';
        $sortField = self::SORTABLE[$sortKey] ?: 'program_name';

        $query = ProgramIntelligenceProfile::query();
        if (! empty($filters['source'])) {
            $query->where('source', $filters['source']);
        }
        if (isset($filters['active']) && $filters['active'] !== '') {
            $query->where('active', $filters['active'] === 'true');
        }
        if (isset($filters['bounty_only']) && $filters['bounty_only'] === 'true') {
            $query->where('offers_bounties', true);
        }
        if (! empty($filters['q'])) {
            $term = Mongo::regexSafe($filters['q']);
            $query->where(function ($q) use ($term) {
                $q->where('program_name', 'regex', '/' . $term . '/i')
                    ->orWhere('slug', 'regex', '/' . $term . '/i');
            });
        }
        $query->orderBy($sortField, $direction);

        return ProgramIntelligenceProfileResource::collection(
            $query->paginate($perPage)->withQueryString()
        );
    }

    public function show(string $programId)
    {
        $profile = $this->findProfile($programId);
        if ($profile === null) {
            return $this->notFound($programId);
        }
        return response()->json(['data' => [
            'profile' => new ProgramIntelligenceProfileResource($profile),
            'analysis' => (array) ($profile->analysis ?? []),
            'analysis_computed_at' => $profile->analysis_computed_at,
        ]]);
    }

    public function profile(string $programId)
    {
        $profile = $this->findProfile($programId);
        if ($profile === null) {
            return $this->notFound($programId);
        }
        return new ProgramIntelligenceProfileResource($profile);
    }

    /** Queue an audited sync request; the Python collector executes it. */
    public function sync(string $programId)
    {
        try {
            $program = Program::query()->find($programId);
        } catch (\Throwable) {
            $program = null;
        }
        if ($program === null) {
            return $this->notFound($programId);
        }
        $existing = ScopeCollectionJob::query()
            ->whereIn('program_id', Mongo::idVariants((string) $program->_id))
            ->where('scope', 'program_intelligence_sync_request')
            ->where('status', 'QUEUED')
            ->first();
        if ($existing) {
            return response()->json(['data' => $existing, 'message' => 'Sync already queued.'], 200);
        }
        $job = ScopeCollectionJob::create([
            'scope' => 'program_intelligence_sync_request',
            'source' => $program->source,
            'slug' => $program->slug,
            'program_id' => (string) $program->_id,
            'status' => 'QUEUED',
            'requested_via' => 'api',
            'queued_at' => now()->utc(),
            'finished_at' => null,
        ]);
        return response()->json(['data' => $job,
            'message' => 'Sync queued; the collector computes profiles on its next pass.'], 202);
    }

    public function scopeAnalysis(string $programId)
    {
        $profile = $this->findProfile($programId);
        if ($profile === null) {
            return $this->notFound($programId);
        }
        $analysis = (array) ($profile->analysis['scope_analysis'] ?? []);
        return response()->json(['data' => [
            'program_id' => $programId,
            'available' => $analysis !== [],
            'analysis' => $analysis,
            'computed_at' => $profile->analysis_computed_at,
        ]]);
    }

    public function scopeHistory(string $programId)
    {
        try {
            $program = Program::query()->find($programId);
        } catch (\Throwable) {
            $program = null;
        }
        if ($program === null) {
            return $this->notFound($programId);
        }
        $versions = ScopeSnapshot::query()
            ->whereIn('program_id', Mongo::idVariants((string) $program->_id))
            ->orderByDesc('version_number')
            ->limit(25)
            ->get();
        return ScopeVersionResource::collection($versions);
    }

    public function coverage(string $programId)
    {
        $profile = $this->findProfile($programId);
        if ($profile === null) {
            return $this->notFound($programId);
        }
        $coverage = (array) ($profile->analysis['coverage'] ?? []);
        return response()->json(['data' => [
            'program_id' => $programId,
            'available' => $coverage !== [],
            'coverage' => $coverage,
            'computed_at' => $profile->analysis_computed_at,
        ]]);
    }

    public function priority(string $programId)
    {
        $score = ProgramPriorityScore::query()
            ->whereIn('program_id', Mongo::idVariants($programId))
            ->orderByDesc('computed_at')
            ->first();
        if ($score === null) {
            return response()->json(['data' => null,
                'message' => 'No priority score yet for this program (run a program intelligence sync first).'], 200);
        }
        return new PriorityScoreResource($score);
    }

    private function findProfile(string $programId): ?ProgramIntelligenceProfile
    {
        return ProgramIntelligenceProfile::query()
            ->whereIn('program_id', Mongo::idVariants($programId))
            ->first();
    }

    private function notFound(string $programId)
    {
        return response()->json(['data' => null, 'message' => "Program not found: {$programId}"], 404);
    }
}
