<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Models\WorkflowArtifact;
use App\Http\Resources\WorkflowArtifactResource;
use App\Support\Mongo;
use App\Support\Recon;
use App\Security\ProgramAccess;
use Carbon\CarbonImmutable;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/** Artifact explorer across runs (Module 05). */
class ReconArtifactsController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'artifact_type' => ['nullable', Rule::in(WorkflowArtifact::TYPES)],
            'program' => ['nullable', 'string', 'max:64'],
            'run_id' => ['nullable', 'string', 'max:64'],
            'asset_id' => ['nullable', 'string', 'max:64'],
            'since_hours' => ['nullable', 'integer', 'min:1', 'max:8760'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $access = app(ProgramAccess::class);
        $allowed = $access->variants($request->user(), 'evidence');
        if (! $allowed) {
            Recon::audit('ARTIFACT_READ', (string) $request->user()->getAuthIdentifier(), ['decision' => 'DENIED']);
            abort(403, 'No program evidence access.');
        }
        if (! empty($filters['program']) && ! $access->allows($request->user(), $filters['program'], 'evidence')) {
            Recon::audit('ARTIFACT_READ', (string) $request->user()->getAuthIdentifier(), ['decision' => 'DENIED']);
            abort(404);
        }
        Recon::audit('ARTIFACT_READ', (string) $request->user()->getAuthIdentifier(), ['decision' => 'ALLOWED']);
        $query = WorkflowArtifact::query()->whereIn('program_id', $allowed)->orderByDesc('created_at');
        if (! empty($filters['artifact_type'])) {
            $query->where('artifact_type', $filters['artifact_type']);
        }
        if (! empty($filters['program'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program']));
        }
        if (! empty($filters['run_id'])) {
            $query->whereIn('run_id', Mongo::idVariants($filters['run_id']));
        }
        if (! empty($filters['asset_id'])) {
            $query->whereIn('asset_id', Mongo::idVariants($filters['asset_id']));
        }
        if (! empty($filters['since_hours'])) {
            $query->where('created_at', '>=', CarbonImmutable::now()->subHours((int) $filters['since_hours']));
        }

        return WorkflowArtifactResource::collection($query->paginate($perPage)->withQueryString());
    }
}
