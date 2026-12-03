<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\ScopeImpactReportResource;
use App\Http\Resources\ScopeRuleResource;
use App\Http\Resources\ScopeSnapshotResource;
use App\Http\Resources\ScopeVersionResource;
use App\Models\Program;
use App\Models\ScopeAuditLog;
use App\Models\ScopeCollectionJob;
use App\Models\ScopeImpactReport;
use App\Models\ScopeRule;
use App\Models\ScopeSnapshot;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/**
 * Program scope API: current normalized scope, immutable version
 * history, arbitrary version comparison, refresh requests and
 * impact reports. All scope data is written by the Python Scope
 * Intelligence Engine; this API never mutates snapshots.
 */
class ProgramScopeController extends Controller
{
    public function current(string $id)
    {
        $program = $this->findProgram($id);
        $snapshot = $this->latestSnapshot($program);

        if ($snapshot === null) {
            return response()->json([
                'data' => null,
                'message' => 'No scope snapshot yet for this program (the collector has not processed it).',
            ], 200);
        }

        return new ScopeSnapshotResource($snapshot);
    }

    public function rules(Request $request, string $id)
    {
        $program = $this->findProgram($id);
        $filters = $request->validate([
            'inclusion' => ['nullable', Rule::in(ScopeRule::INCLUSIONS)],
            'rule_type' => ['nullable', Rule::in(ScopeRule::RULE_TYPES)],
            'active' => ['nullable', 'in:true,false,1,0'],
            'q' => ['nullable', 'string', 'max:253'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 50), 1), 200);

        $query = ScopeRule::query()->whereIn('program_id', Mongo::idVariants((string) $program->id));
        if (isset($filters['inclusion'])) {
            $query->where('inclusion', $filters['inclusion']);
        }
        if (isset($filters['rule_type'])) {
            $query->where('rule_type', $filters['rule_type']);
        }
        if (array_key_exists('active', $filters) && $filters['active'] !== null) {
            $query->where('active', in_array($filters['active'], ['true', '1'], true));
        }
        $search = trim($filters['q'] ?? '');
        if ($search !== '') {
            $query->where('value', 'regex', '/'.Mongo::regexSafe($search).'/i');
        }

        return ScopeRuleResource::collection(
            $query->orderBy('inclusion')->orderBy('value')->paginate($perPage)->withQueryString()
        );
    }

    public function versions(Request $request, string $id)
    {
        $program = $this->findProgram($id);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $versions = ScopeSnapshot::query()
            ->whereIn('program_id', Mongo::idVariants((string) $program->id))
            ->orderByDesc('version_number')
            ->paginate($perPage)->withQueryString();

        return ScopeVersionResource::collection($versions);
    }

    public function version(string $id, int $versionNumber)
    {
        $program = $this->findProgram($id);
        $snapshot = $this->findSnapshot($program, $versionNumber);

        return new ScopeSnapshotResource($snapshot);
    }

    /**
     * Rule-level diff between two arbitrary versions. Semantic change
     * classification (wildcard broadened, CIDR widened, ...) is
     * produced by the Python engine and exposed as scope change
     * events; for adjacent versions those events are included here.
     */
    public function compare(Request $request, string $id)
    {
        $data = $request->validate([
            'from' => ['required', 'integer', 'min:1'],
            'to' => ['required', 'integer', 'min:1', 'different:from'],
        ]);

        $program = $this->findProgram($id);
        $old = $this->findSnapshot($program, (int) $data['from']);
        $new = $this->findSnapshot($program, (int) $data['to']);

        $oldRules = $this->indexRules($old);
        $newRules = $this->indexRules($new);

        $added = array_values(array_diff_key($newRules, $oldRules));
        $removed = array_values(array_diff_key($oldRules, $newRules));

        $modified = [];
        $unchanged = [];
        foreach (array_intersect_key($newRules, $oldRules) as $ruleId => $newRule) {
            $oldRule = $oldRules[$ruleId];
            $changes = [];
            foreach (['restrictions', 'eligibility', 'category', 'description'] as $field) {
                $before = $oldRule[$field] ?? null;
                $after = $newRule[$field] ?? null;
                if (json_encode($before) !== json_encode($after)) {
                    $changes[$field] = ['old' => $before, 'new' => $after];
                }
            }
            if ($changes !== []) {
                $modified[] = ['rule' => $newRule, 'changes' => $changes];
            } else {
                $unchanged[] = $newRule;
            }
        }

        $expansion = count(array_filter($added, fn ($r) => ($r['inclusion'] ?? '') === 'INCLUDE'))
            + count(array_filter($removed, fn ($r) => ($r['inclusion'] ?? '') === 'EXCLUDE'));
        $restriction = count(array_filter($added, fn ($r) => ($r['inclusion'] ?? '') === 'EXCLUDE'))
            + count(array_filter($removed, fn ($r) => ($r['inclusion'] ?? '') === 'INCLUDE'));

        $events = \App\Models\ScopeChangeEvent::query()
            ->whereIn('program_id', Mongo::idVariants((string) $program->id))
            ->where('old_version', (int) $data['from'])
            ->where('new_version', (int) $data['to'])
            ->orderByDesc('priority_score')
            ->limit(200)
            ->get();

        return response()->json([
            'data' => [
                'program_id' => (string) $program->id,
                'from' => (int) $data['from'],
                'to' => (int) $data['to'],
                'added' => $added,
                'removed' => $removed,
                'modified' => $modified,
                'unchanged_count' => count($unchanged),
                'expansion_count' => $expansion,
                'restriction_count' => $restriction,
                'events' => \App\Http\Resources\ScopeChangeEventResource::collection($events),
            ],
        ]);
    }

    /**
     * Queue a scope refresh request. The Python collector performs
     * the actual collection on its next run; the API only records
     * the audited request — it never fetches provider data itself.
     */
    public function refresh(Request $request, string $id)
    {
        $program = $this->findProgram($id);

        $existing = ScopeCollectionJob::query()
            ->whereIn('program_id', Mongo::idVariants((string) $program->id))
            ->where('scope', 'refresh_request')
            ->where('status', 'QUEUED')
            ->first();
        if ($existing) {
            return (new \App\Http\Resources\ScopeCollectionJobResource($existing))
                ->response()->setStatusCode(200);
        }

        $job = ScopeCollectionJob::create([
            'scope' => 'refresh_request',
            'source' => $program->source,
            'slug' => $program->slug,
            'program_id' => (string) $program->id,
            'status' => 'QUEUED',
            'requested_via' => 'api',
            'queued_at' => now()->utc(),
            'finished_at' => null,
        ]);

        ScopeAuditLog::create([
            'action' => 'scope_refresh_requested',
            'program_id' => (string) $program->id,
            'actor' => 'api',
            'details' => ['source' => $program->source, 'slug' => $program->slug],
            'timestamp' => now()->utc(),
        ]);

        return (new \App\Http\Resources\ScopeCollectionJobResource($job))
            ->response()->setStatusCode(201);
    }

    public function impact(Request $request, string $id)
    {
        $program = $this->findProgram($id);
        $perPage = min(max((int) $request->query('per_page', 10), 1), 50);

        $reports = ScopeImpactReport::query()
            ->whereIn('program_id', Mongo::idVariants((string) $program->id))
            ->orderByDesc('new_version')
            ->paginate($perPage)->withQueryString();

        return ScopeImpactReportResource::collection($reports);
    }

    private function findProgram(string $id): Program
    {
        try {
            return Program::query()->findOrFail($id);
        } catch (\Throwable) {
            abort(404, 'Program not found.');
        }
    }

    private function latestSnapshot(Program $program): ?ScopeSnapshot
    {
        return ScopeSnapshot::query()
            ->whereIn('program_id', Mongo::idVariants((string) $program->id))
            ->orderByDesc('version_number')
            ->first();
    }

    private function findSnapshot(Program $program, int $versionNumber): ScopeSnapshot
    {
        $snapshot = ScopeSnapshot::query()
            ->whereIn('program_id', Mongo::idVariants((string) $program->id))
            ->where('version_number', $versionNumber)
            ->first();

        if ($snapshot === null) {
            abort(404, "Scope version {$versionNumber} not found for this program.");
        }

        return $snapshot;
    }

    /** @return array<string, array<string, mixed>> */
    private function indexRules(ScopeSnapshot $snapshot): array
    {
        $indexed = [];
        foreach ((array) ($snapshot->normalized_scope ?? []) as $rule) {
            $rule = (array) $rule;
            if (isset($rule['rule_id'])) {
                $indexed[(string) $rule['rule_id']] = $rule;
            }
        }

        return $indexed;
    }
}
