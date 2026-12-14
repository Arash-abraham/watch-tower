<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Models\WorkflowRun;
use App\Models\WorkflowStep;
use App\Models\WorkflowArtifact;
use App\Models\ReconAuditLog;
use App\Http\Resources\WorkflowRunResource;
use App\Http\Resources\WorkflowStepResource;
use App\Http\Resources\WorkflowArtifactResource;
use App\Support\Mongo;
use App\Security\ProgramAccess;
use App\Support\Recon;
use Carbon\CarbonImmutable;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;
use Illuminate\Support\Facades\DB;

/** Execution monitoring, cancellation and artifacts (Module 05). */
class WorkflowRunsController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'status' => ['nullable', Rule::in(WorkflowRun::STATUSES)],
            'trigger' => ['nullable', Rule::in(['MANUAL', 'SCHEDULED', 'EVENT'])],
            'program' => ['nullable', 'string', 'max:64'],
            'workflow' => ['nullable', 'string', 'max:64'],
            'since_hours' => ['nullable', 'integer', 'min:1', 'max:8760'],
        ]);
        $query = WorkflowRun::query()->orderByDesc('created_at');
        if (isset($filters['status'])) {
            $query->where('status', $filters['status']);
        }
        if (isset($filters['trigger'])) {
            $query->where('trigger', $filters['trigger']);
        }
        if (isset($filters['program'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program']));
        }
        if (isset($filters['workflow'])) {
            $query->where(function ($inner) use ($filters) {
                $inner->where('workflow_key', $filters['workflow']);
                foreach (Mongo::idVariants($filters['workflow']) as $variant) {
                    if (is_object($variant)) {
                        $inner->orWhere('workflow_id', $variant);
                    }
                }
            });
        }
        if (isset($filters['since_hours'])) {
            $query->where('created_at', '>=', CarbonImmutable::now()->subHours((int) $filters['since_hours']));
        }
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        return WorkflowRunResource::collection($query->paginate($perPage)->withQueryString());
    }

    public function show(string $id)
    {
        return new WorkflowRunResource($this->findRun($id));
    }

    /** Request cancellation; the Python engine performs safe cancellation. */
    public function cancel(Request $request, string $id)
    {
        $run = $this->findRun($id);
        if (in_array($run->status, WorkflowRun::TERMINAL_STATUSES, true)) {
            return response()->json(['message' => 'Run already finished.', 'status' => $run->status], 409);
        }
        $run->cancel_requested = true;
        $run->updated_at = CarbonImmutable::now();
        $run->save();
        Recon::audit('WORKFLOW_RUN_CANCELLED', $request->input('actor', 'api'),
            ['run_id' => (string) $run->_id, 'program_id' => $run->program_id ? (string) $run->program_id : null,
             'decision' => 'CANCEL_REQUESTED']);

        return response()->json(['data' => ['run_id' => (string) $run->_id, 'cancel_requested' => true]]);
    }

    /** Request pause at the next step boundary. */
    public function pause(Request $request, string $id)
    {
        $run = $this->findRun($id);
        if ($run->status !== 'RUNNING') {
            return response()->json(['message' => 'Only running runs can be paused.', 'status' => $run->status], 409);
        }
        $run->pause_requested = true;
        $run->updated_at = CarbonImmutable::now();
        $run->save();
        Recon::audit('WORKFLOW_RUN_PAUSED', $request->input('actor', 'api'),
            ['run_id' => (string) $run->_id, 'decision' => 'PAUSE_REQUESTED']);

        return response()->json(['data' => ['run_id' => (string) $run->_id, 'pause_requested' => true]]);
    }

    /** Resume a paused run (re-queued; completed steps are not re-run). */
    public function resume(Request $request, string $id)
    {
        $run = $this->findRun($id);
        if ($run->status !== 'PAUSED') {
            return response()->json(['message' => 'Only paused runs can be resumed.', 'status' => $run->status], 409);
        }
        $killSwitch = DB::connection('mongodb')->getMongoDB()->selectCollection('recon_control')->findOne(['_id' => 'global']);
        if (! empty($killSwitch['kill_switch'])) {
            return response()->json(['message' => 'The recon kill switch is engaged.'], 409);
        }
        $run->status = 'QUEUED';
        $run->pause_requested = false;
        $run->started_at = null;
        $run->updated_at = CarbonImmutable::now();
        $run->save();
        Recon::audit('WORKFLOW_RUN_RESUMED', $request->input('actor', 'api'),
            ['run_id' => (string) $run->_id, 'decision' => 'RESUMED']);

        return new WorkflowRunResource($run);
    }

    public function steps(Request $request, string $id)
    {
        $run = $this->findRun($id);

        return WorkflowStepResource::collection(
            WorkflowStep::query()->where('run_id', $run->_id)->orderBy('index')->get()
        );
    }

    public function artifacts(Request $request, string $id)
    {
        $run = $this->findRun($id);
        $programId = (string) ($run->program_id ?? '');
        $allowed = app(ProgramAccess::class)->allows($request->user(), $programId, 'evidence');
        Recon::audit('ARTIFACT_READ', (string) $request->user()->getAuthIdentifier(), [
            'decision' => $allowed ? 'ALLOWED' : 'DENIED', 'run_id' => (string) $run->_id,
            'program_id' => $allowed ? $programId : null,
        ]);
        abort_unless($allowed, 404);
        $filters = $request->validate([
            'artifact_type' => ['nullable', Rule::in(WorkflowArtifact::TYPES)],
        ]);
        $query = WorkflowArtifact::query()->where('run_id', $run->_id)
            ->whereIn('program_id', Mongo::idVariants($programId))->orderByDesc('created_at');
        if (isset($filters['artifact_type'])) {
            $query->where('artifact_type', $filters['artifact_type']);
        }

        return WorkflowArtifactResource::collection($query->get());
    }

    private function findRun(string $id): WorkflowRun
    {
        $run = WorkflowRun::query()->whereIn('_id', Mongo::idVariants($id))->first();
        abort_if($run === null, 404, 'Run not found');

        return $run;
    }
}
