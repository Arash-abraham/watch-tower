<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Models\WorkflowSchedule;
use App\Http\Resources\WorkflowScheduleResource;
use App\Support\Mongo;
use App\Support\Recon;
use App\Support\ScheduleCalculator;
use Carbon\CarbonImmutable;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/** Schedule management. Execution is performed by the Python scheduler. */
class WorkflowSchedulesController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'enabled' => ['nullable', 'boolean'],
            'program' => ['nullable', 'string', 'max:64'],
        ]);
        $query = WorkflowSchedule::query()->orderBy('next_run_at');
        if ($request->has('enabled')) {
            $query->where('enabled', $request->boolean('enabled'));
        }
        if (isset($filters['program'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program']));
        }

        return WorkflowScheduleResource::collection($query->get());
    }

    public function store(Request $request)
    {
        $payload = $this->validatePayload($request);
        $workflow = \App\Models\WorkflowDefinition::query()
            ->where(function ($query) use ($payload) {
                $variants = Mongo::idVariants($payload['workflow_id']);
                $query->whereIn('_id', $variants)
                    ->orWhere('key', $payload['workflow_id'])
                    ->orWhere('builtin_key', $payload['workflow_id']);
            })->first();
        abort_if($workflow === null, 404, 'Workflow not found');

        $now = CarbonImmutable::now();
        $schedule = new WorkflowSchedule;
        $schedule->fill([]);
        $schedule->workflow_id = $workflow->_id;
        $schedule->workflow_key = $workflow->builtin_key ?? $workflow->key;
        $schedule->workflow_name = $workflow->name;
        $schedule->program_id = $this->objectIdOrNull($payload['program_id']) ?? $payload['program_id'];
        $schedule->owner = $payload['owner'] ?? 'api';
        $schedule->schedule_type = $payload['schedule_type'];
        $schedule->timezone = $payload['timezone'] ?? 'UTC';
        $schedule->hour = (int) ($payload['hour'] ?? 6);
        $schedule->minute = (int) ($payload['minute'] ?? 0);
        $schedule->day_of_week = (int) ($payload['day_of_week'] ?? 0);
        $schedule->cron = $payload['schedule_type'] === 'cron' ? ($payload['cron'] ?? '') : null;
        $schedule->enabled = (bool) ($payload['enabled'] ?? true);
        $schedule->next_run_at = ScheduleCalculator::computeNextRun([
            'schedule_type' => $schedule->schedule_type,
            'timezone' => $schedule->timezone,
            'hour' => $schedule->hour,
            'minute' => $schedule->minute,
            'day_of_week' => $schedule->day_of_week,
            'cron' => $schedule->cron,
        ], $now);
        if ($schedule->next_run_at === null) {
            return response()->json([
                'message' => 'This schedule never fires (no occurrence within 6 years) — check the cron expression.',
            ], 422);
        }
        $schedule->created_at = $now;
        $schedule->updated_at = $now;
        $schedule->created_by = $payload['owner'] ?? 'api';
        try {
            $schedule->save();
        } catch (\Throwable $e) {
            return response()->json(['message' => 'A schedule already exists for this workflow and program.'], 409);
        }
        Recon::audit('SCHEDULE_ENQUEUED', $schedule->owner,
            ['workflow_id' => (string) $workflow->_id,
             'program_id' => (string) $schedule->program_id,
             'decision' => 'CREATED',
             'details' => ['schedule_type' => $schedule->schedule_type]]);

        return (new WorkflowScheduleResource($schedule))->response()->setStatusCode(201);
    }

    public function update(Request $request, string $id)
    {
        $schedule = $this->findSchedule($id);
        $payload = $this->validatePayload($request, partial: true);
        foreach (['schedule_type', 'timezone', 'hour', 'minute', 'day_of_week', 'cron', 'owner'] as $field) {
            if (array_key_exists($field, $payload)) {
                $schedule->{$field} = $payload[$field];
            }
        }
        if (array_key_exists('enabled', $payload)) {
            $schedule->enabled = (bool) $payload['enabled'];
        }
        if ($schedule->schedule_type !== 'cron') {
            $schedule->cron = null;
        }
        $schedule->updated_at = CarbonImmutable::now();
        if ($schedule->enabled) {
            // recompute so field changes take effect from now (mirrors Python _set_enabled)
            $next = ScheduleCalculator::computeNextRun($schedule->toArray(), CarbonImmutable::now());
            if ($next === null) {
                return response()->json([
                    'message' => 'This schedule never fires — check the cron expression.',
                ], 422);
            }
            $schedule->next_run_at = $next;
        }
        $schedule->save();
        Recon::audit('SCHEDULE_ENQUEUED', $request->input('actor', 'api'),
            ['workflow_id' => (string) $schedule->workflow_id,
             'program_id' => $schedule->program_id ? (string) $schedule->program_id : null,
             'decision' => 'UPDATED', 'details' => $payload]);

        return new WorkflowScheduleResource($schedule);
    }

    public function destroy(Request $request, string $id)
    {
        $schedule = $this->findSchedule($id);
        $workflowId = (string) $schedule->workflow_id;
        $programId = $schedule->program_id ? (string) $schedule->program_id : null;
        $schedule->delete();
        Recon::audit('SCHEDULE_ENQUEUED', $request->input('actor', 'api'),
            ['workflow_id' => $workflowId, 'program_id' => $programId, 'decision' => 'DELETED']);

        return response()->json(['data' => ['deleted' => true]]);
    }

    private function findSchedule(string $id): WorkflowSchedule
    {
        $schedule = WorkflowSchedule::query()->whereIn('_id', Mongo::idVariants($id))->first();
        abort_if($schedule === null, 404, 'Schedule not found');

        return $schedule;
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

    private function validatePayload(Request $request, bool $partial = false): array
    {
        $rules = [
            'workflow_id' => [$partial ? 'sometimes' : 'required', 'string', 'max:64'],
            'program_id' => [$partial ? 'sometimes' : 'required', 'string', 'max:64'],
            'owner' => ['nullable', 'string', 'max:64'],
            'schedule_type' => [$partial ? 'sometimes' : 'required', Rule::in(WorkflowSchedule::TYPES)],
            'timezone' => ['nullable', 'string', 'max:64'],
            'hour' => ['nullable', 'integer', 'min:0', 'max:23'],
            'minute' => ['nullable', 'integer', 'min:0', 'max:59'],
            'day_of_week' => ['nullable', 'integer', 'min:0', 'max:6'],
            'cron' => ['nullable', 'string', 'max:64', 'regex:/^[0-9*,\/\- ]{5,64}$/'],
            'enabled' => ['nullable', 'boolean'],
            'actor' => ['nullable', 'string', 'max:64'],
        ];
        $payload = $request->validate($rules);
        $cronProvided = array_key_exists('cron', $payload) && $payload['cron'] !== null;
        if (($payload['schedule_type'] ?? null) === 'cron' && ! $cronProvided && ! $partial) {
            abort(422, 'cron expression is required for schedule_type=cron');
        }
        if ($cronProvided) {
            $error = ScheduleCalculator::validateCron((string) $payload['cron']);
            if ($error !== null) {
                abort(422, 'invalid cron expression: '.$error);
            }
        }

        return $payload;
    }
}
