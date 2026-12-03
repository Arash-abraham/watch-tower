<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Models\WorkflowDefinition;
use App\Models\WorkflowRun;
use App\Http\Resources\WorkflowDefinitionResource;

use App\Support\Mongo;
use App\Support\Recon;
use Carbon\CarbonImmutable;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;
use Illuminate\Support\Facades\DB;

/** Workflow catalog management + execution enqueue (Module 05). */
class WorkflowsController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'enabled' => ['nullable', 'boolean'],
            'trigger' => ['nullable', Rule::in(WorkflowDefinition::TRIGGERS)],
            'builtin' => ['nullable', 'boolean'],
            'q' => ['nullable', 'string', 'max:128'],
        ]);
        $query = WorkflowDefinition::query()->orderBy('builtin_key')->orderBy('key');
        if ($request->has('enabled')) {
            $query->where('enabled', $request->boolean('enabled'));
        }
        if (isset($filters['trigger'])) {
            $query->where('trigger', $filters['trigger']);
        }
        if ($request->has('builtin')) {
            $request->boolean('builtin')
                ? $query->whereNotNull('builtin_key')
                : $query->whereNull('builtin_key');
        }
        if (($filters['q'] ?? '') !== '') {
            $regex = '/'.Mongo::regexSafe($filters['q']).'/i';
            $query->where('name', 'regex', $regex);
        }
        $perPage = min(max((int) $request->query('per_page', 50), 1), 100);

        return WorkflowDefinitionResource::collection($query->paginate($perPage)->withQueryString());
    }

    /** Aggregated counts for the workflows dashboard cards. */
    public function statistics()
    {
        $total = \App\Models\WorkflowDefinition::query()->count();
        $enabled = \App\Models\WorkflowDefinition::query()->where('enabled', true)->count();
        $builtin = \App\Models\WorkflowDefinition::query()->whereNotNull('builtin_key')->count();
        $byTrigger = [];
        foreach (\App\Models\WorkflowDefinition::query()->get() as $definition) {
            $trigger = $definition->trigger ?? 'MANUAL';
            $byTrigger[$trigger] = ($byTrigger[$trigger] ?? 0) + 1;
        }

        return response()->json(['data' => [
            'total_definitions' => $total,
            'enabled' => $enabled,
            'disabled' => $total - $enabled,
            'builtin' => $builtin,
            'custom' => $total - $builtin,
            'by_trigger' => (object) $byTrigger,
        ]]);
    }

    public function show(string $id)
    {
        return new WorkflowDefinitionResource($this->findDefinition($id));
    }

    public function store(Request $request)
    {
        $payload = $this->validateDefinitionPayload($request);
        $problems = $this->definitionProblems($payload);
        if ($problems) {
            return response()->json(['message' => implode('; ', $problems), 'problems' => $problems], 422);
        }
        $now = CarbonImmutable::now();
        $definition = new WorkflowDefinition;
        $definition->fill([]);
        foreach (['key', 'name', 'description', 'version', 'trigger', 'steps',
                  'target_selection', 'execution_policy', 'notifications', 'tags'] as $field) {
            $definition->{$field} = $payload[$field] ?? null;
        }
        $definition->builtin_key = null;
        $definition->enabled = (bool) ($payload['enabled'] ?? true);
        $definition->schema_version = 1;
        $definition->created_at = $now;
        $definition->updated_at = $now;
        $definition->created_by = $request->input('actor', 'api');
        $definition->save();
        Recon::audit('WORKFLOW_DEFINITION_CHANGED', $request->input('actor', 'api'),
            ['workflow_id' => (string) $definition->id, 'decision' => 'CREATED',
             'details' => ['key' => $definition->key]]);

        return (new WorkflowDefinitionResource($definition))->response()->setStatusCode(201);
    }

    public function update(Request $request, string $id)
    {
        $definition = $this->findDefinition($id);
        if ($definition->builtin_key) {
            return response()->json([
                'message' => 'Built-in workflows cannot be edited; duplicate the workflow instead.',
            ], 409);
        }
        $payload = $this->validateDefinitionPayload($request, partial: true);
        $merged = array_merge($definition->toArray(), $payload);
        $problems = $this->definitionProblems($merged);
        if ($problems) {
            return response()->json(['message' => implode('; ', $problems), 'problems' => $problems], 422);
        }
        foreach ($payload as $field => $value) {
            if (in_array($field, ['_id', 'builtin_key', 'created_at', 'created_by'], true)) {
                continue;
            }
            $definition->{$field} = $value;
        }
        $definition->updated_at = CarbonImmutable::now();
        $definition->updated_by = $request->input('actor', 'api');
        $definition->save();
        Recon::audit('WORKFLOW_DEFINITION_CHANGED', $request->input('actor', 'api'),
            ['workflow_id' => (string) $definition->id, 'decision' => 'UPDATED',
             'details' => ['key' => $definition->key]]);

        return new WorkflowDefinitionResource($definition);
    }

    public function destroy(Request $request, string $id)
    {
        $definition = $this->findDefinition($id);
        if ($definition->builtin_key) {
            return response()->json(['message' => 'Built-in workflows cannot be deleted.'], 409);
        }
        $key = $definition->key;
        $definition->delete();
        Recon::audit('WORKFLOW_DEFINITION_CHANGED', $request->input('actor', 'api'),
            ['decision' => 'DELETED', 'details' => ['key' => $key]]);

        return response()->json(['data' => ['deleted' => true]]);
    }

    public function duplicate(Request $request, string $id)
    {
        $definition = $this->findDefinition($id);
        $now = CarbonImmutable::now();
        $copy = new WorkflowDefinition;
        $copy->fill([]);
        foreach (['name', 'description', 'version', 'trigger', 'steps', 'target_selection',
                  'execution_policy', 'notifications', 'tags'] as $field) {
            $copy->{$field} = $definition->{$field};
        }
        $copy->key = $this->uniqueKey(($definition->key ?? 'workflow').'-copy');
        $copy->builtin_key = null;
        $copy->name = mb_substr($definition->name.' (copy)', 0, 200);
        $copy->enabled = false; // duplicates start disabled: explicit review gate
        $copy->schema_version = 1;
        $copy->created_at = $now;
        $copy->updated_at = $now;
        $copy->created_by = $request->input('actor', 'api');
        $copy->save();
        Recon::audit('WORKFLOW_DEFINITION_CHANGED', $request->input('actor', 'api'),
            ['workflow_id' => (string) $copy->id, 'decision' => 'DUPLICATED',
             'details' => ['source' => (string) $definition->_id, 'key' => $copy->key]]);

        return (new WorkflowDefinitionResource($copy))->response()->setStatusCode(201);
    }

    public function enable(Request $request, string $id)
    {
        return $this->setEnabled($id, true, $request);
    }

    public function disable(Request $request, string $id)
    {
        return $this->setEnabled($id, false, $request);
    }

    public function validateDefinition(Request $request, string $id)
    {
        $definition = $this->findDefinition($id);
        $problems = $this->definitionProblems($definition->toArray());

        return response()->json(['data' => ['valid' => $problems === [], 'problems' => $problems]]);
    }

    /** Resolve the target list that would be used (no execution). */
    public function preview(Request $request, string $id)
    {
        $definition = $this->findDefinition($id);
        $payload = $request->validate([
            'program_id' => ['nullable', 'string', 'max:64'],
        ]);
        $selection = $definition->target_selection['policy'] ?? 'program_in_scope';
        $policy = Recon::effectivePolicy();
        $cap = (int) (($definition->execution_policy['max_targets_per_execution'] ?? null)
            ?: $policy['max_targets_per_execution']);

        $targets = [];
        if ($selection === 'custom_targets') {
            foreach (($definition->target_selection['targets'] ?? []) as $raw) {
                $host = strtolower(trim((string) $raw));
                if ($host !== '') {
                    $targets[] = ['target' => $host, 'asset_type' => 'SUBDOMAIN', 'source' => 'custom'];
                }
            }
        } elseif ($selection === 'asset_ids') {
            $ids = array_values(array_filter(array_map(
                fn ($rid) => $this->objectIdOrNull((string) $rid),
                $definition->target_selection['asset_ids'] ?? []
            )));
            foreach (\App\Models\Asset::query()->whereIn('_id', $ids)->limit($cap)->get() as $asset) {
                $targets[] = $this->targetFromAsset($asset);
            }
        } else { // program_in_scope
            $query = \App\Models\Asset::query()
                ->whereIn('asset_type', ['DOMAIN', 'SUBDOMAIN'])
                ->where('status', 'ACTIVE')
                ->where('scope_status', 'IN_SCOPE')
                ->limit($cap);
            if (! empty($payload['program_id'])) {
                $query->whereIn('program_ids', Mongo::idVariants($payload['program_id']));
            }
            foreach ($query->get() as $asset) {
                $targets[] = $this->targetFromAsset($asset);
            }
        }

        return response()->json(['data' => [
            'selection' => $selection,
            'cap' => $cap,
            'count' => count($targets),
            'targets' => array_slice($targets, 0, 50),
            'truncated_preview' => count($targets) > 50,
        ]]);
    }

    /** Enqueue an execution run (the Python engine performs it). */
    public function execute(Request $request, string $id)
    {
        $definition = $this->findDefinition($id);
        if (! $definition->enabled) {
            return response()->json(['message' => 'Workflow is disabled.'], 409);
        }
        $payload = $request->validate([
            'program_id' => ['required', 'string', 'max:64'],
            'owner' => ['nullable', 'string', 'max:64'],
        ]);
        $owner = $payload['owner'] ?? 'api';

        $killSwitch = DB::connection('mongodb')->getMongoDB()->selectCollection('recon_control')->findOne(['_id' => 'global']);
        if (! empty($killSwitch['kill_switch'])) {
            return response()->json(['message' => 'The recon kill switch is engaged — new runs are not accepted.'], 409);
        }

        // Duplicate-run prevention: one active run per workflow+program.
        $programVariants = Mongo::idVariants($payload['program_id']);
        $active = WorkflowRun::query()
            ->where('workflow_id', $definition->_id)
            ->whereIn('program_id', $programVariants)
            ->whereIn('status', WorkflowRun::ACTIVE_STATUSES)
            ->first();
        if ($active) {
            return response()->json(['data' => ['run_id' => (string) $active->_id, 'deduplicated' => true]]);
        }

        // Per-program quota (default 10 runs/hour).
        $policy = Recon::effectivePolicy();
        $quota = (int) ($policy['max_runs_per_program_per_hour'] ?? 10);
        if ($quota > 0) {
            $recent = WorkflowRun::query()
                ->whereIn('program_id', $programVariants)
                ->where('created_at', '>=', CarbonImmutable::now()->subHour())
                ->count();
            if ($recent >= $quota) {
                return response()->json(['message' => "Per-program execution quota exceeded ({$quota} runs per hour)."], 429);
            }
        }

        $now = CarbonImmutable::now();
        $run = new WorkflowRun;
        $run->fill([]);
        $run->workflow_id = $definition->_id;
        $run->workflow_key = $definition->builtin_key ?? $definition->key;
        $run->workflow_name = $definition->name;
        $run->program_id = $this->objectIdOrNull($payload['program_id']) ?? $payload['program_id'];
        $run->owner = $owner;
        $run->trigger = 'MANUAL';
        $run->idempotency_key = 'api:'.$definition->_id.':'.$payload['program_id'].':'.$now->timestamp;
        $run->status = 'QUEUED';
        $run->progress = 0.0;
        $run->target_count = 0;
        $run->succeeded_targets = 0;
        $run->failed_targets = 0;
        $run->discovered_assets = 0;
        $run->artifact_count = 0;
        $run->errors = [];
        $run->warnings = [];
        $run->cancel_requested = false;
        $run->pause_requested = false;
        $run->active_pids = [];
        $run->recovery_count = 0;
        $run->created_at = $now;
        $run->updated_at = $now;
        try {
            $run->save();
        } catch (\Throwable $e) {
            if (str_contains($e->getMessage(), 'E11000') || str_contains($e->getMessage(), 'duplicate key')) {
                return response()->json(['data' => ['run_id' => null, 'deduplicated' => true]], 200);
            }
            throw $e;
        }
        Recon::audit('WORKFLOW_RUN_CREATED', $owner,
            ['run_id' => (string) $run->_id, 'workflow_id' => (string) $definition->_id,
             'program_id' => $payload['program_id'], 'decision' => 'QUEUED',
             'details' => ['trigger' => 'MANUAL']]);

        return response()->json(['data' => ['run_id' => (string) $run->_id, 'deduplicated' => false,
                                              'status' => $run->status]], 201);
    }

    // -- helpers ----------------------------------------------------------

    private function setEnabled(string $id, bool $enabled, Request $request)
    {
        $definition = $this->findDefinition($id);
        $definition->enabled = $enabled;
        $definition->updated_at = CarbonImmutable::now();
        $definition->save();
        Recon::audit('WORKFLOW_DEFINITION_CHANGED', $request->input('actor', 'api'),
            ['workflow_id' => (string) $definition->id,
             'decision' => $enabled ? 'ENABLED' : 'DISABLED',
             'details' => ['key' => $definition->key]]);

        return new WorkflowDefinitionResource($definition);
    }

    private function findDefinition(string $id): WorkflowDefinition
    {
        $variants = Mongo::idVariants($id);
        $definition = WorkflowDefinition::query()
            ->where(function ($query) use ($variants, $id) {
                $query->whereIn('_id', $variants)
                    ->orWhere('key', $id)
                    ->orWhere('builtin_key', $id);
            })
            ->first();
        abort_if($definition === null, 404, 'Workflow not found');

        return $definition;
    }

    private function objectIdOrNull(string $id)
    {
        foreach (Mongo::idVariants($id) as $variant) {
            if (is_object($variant)) {
                return $variant;
            }
        }

        return null;
    }

    /** Server-side validation mirroring the Python validator's hard rules. */
    private function validateDefinitionPayload(Request $request, bool $partial = false): array
    {
        $rules = [
            'key' => [$partial ? 'sometimes' : 'required', 'string', 'max:64', 'regex:/^[a-z0-9][a-z0-9-]{1,63}$/'],
            'name' => [$partial ? 'sometimes' : 'required', 'string', 'max:200'],
            'description' => ['nullable', 'string', 'max:2000'],
            'version' => [$partial ? 'sometimes' : 'required', 'string', 'max:40', 'regex:/^\d+\.\d+\.\d+/'],
            'enabled' => ['nullable', 'boolean'],
            'trigger' => [$partial ? 'sometimes' : 'required', Rule::in(WorkflowDefinition::TRIGGERS)],
            'target_selection' => ['nullable', 'array'],
            'target_selection.policy' => ['nullable', Rule::in(WorkflowDefinition::TARGET_POLICIES)],
            'steps' => [$partial ? 'sometimes' : 'required', 'array', 'min:1', 'max:50'],
            'steps.*.id' => ['required_with:steps', 'string', 'max:64', 'regex:/^[a-z0-9][a-z0-9_.-]{0,63}$/'],
            'steps.*.type' => ['required_with:steps', 'string', 'max:64'],
            'steps.*.name' => ['required_with:steps', 'string', 'max:200'],
            'steps.*.depends_on' => ['nullable', 'array'],
            'steps.*.depends_on.*' => ['string', 'max:64'],
            'steps.*.optional' => ['nullable', 'boolean'],
            'steps.*.timeout_seconds' => ['nullable', 'numeric', 'min:1', 'max:3600'],
            'steps.*.config' => ['nullable', 'array'],
            'execution_policy' => ['nullable', 'array'],
            'notifications' => ['nullable', 'array'],
            'tags' => ['nullable', 'array'],
            'tags.*' => ['string', 'max:64'],
            'actor' => ['nullable', 'string', 'max:64'],
        ];

        return $request->validate($rules);
    }

    /** Reject unsafe configurations — mirrors the Python validator. */
    private function definitionProblems(array $definition): array
    {
        $problems = [];
        $steps = $definition['steps'] ?? [];
        if (! is_array($steps) || count($steps) === 0) {
            return ['at least one step is required'];
        }
        $ids = [];
        $policy = Recon::effectivePolicy();
        foreach ($steps as $index => $step) {
            $id = $step['id'] ?? null;
            if ($id === null) {
                $problems[] = "step #{$index}: id is required";
                continue;
            }
            if (isset($ids[$id])) {
                $problems[] = "duplicate step id {$id}";
            }
            $ids[$id] = true;
            $config = (array) ($step['config'] ?? []);
            foreach (['command', 'shell', 'argv', 'exec', 'script', 'binary_path', 'path'] as $forbidden) {
                if (array_key_exists($forbidden, $config)) {
                    $problems[] = "step {$id}: config key {$forbidden} is not allowed";
                }
            }
            if (($step['type'] ?? null) === 'safe_checks' && empty($policy['nuclei_enabled'])) {
                $problems[] = "step {$id}: nuclei is disabled in the execution policy";
            }
            $tool = $step['tool'] ?? ($config['tool'] ?? null);
            if ($tool && ! in_array($tool, $policy['allowed_tools'] ?? [], true)) {
                $problems[] = "step {$id}: tool {$tool} is not allowed by the execution policy";
            }
            $retry = $step['retry'] ?? [];
            if (isset($retry['max_attempts']) && (int) $retry['max_attempts'] > 5) {
                $problems[] = "step {$id}: retry.max_attempts may not exceed 5";
            }
        }
        foreach ($steps as $step) {
            foreach (($step['depends_on'] ?? []) as $dep) {
                if (! isset($ids[$dep])) {
                    $problems[] = "step {$step['id']}: depends_on references unknown step {$dep}";
                }
            }
        }

        return $problems;
    }

    private function targetFromAsset($asset): array
    {
        return [
            'target' => $asset->canonical_value,
            'asset_type' => $asset->asset_type ?? 'SUBDOMAIN',
            'asset_id' => (string) $asset->_id,
            'source' => 'inventory',
            'scope_status' => $asset->scope_status,
        ];
    }

    private function uniqueKey(string $base): string
    {
        $base = mb_substr(rtrim($base, '-'), 0, 56);
        $candidate = $base.'-1';
        $counter = 1;
        while (WorkflowDefinition::query()->where('key', $candidate)->exists()) {
            $counter += 1;
            $candidate = $base.'-'.$counter;
        }

        return $candidate;
    }
}
