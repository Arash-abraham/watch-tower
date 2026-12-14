<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\ScopeConflictResource;
use App\Models\ScopeAuditLog;
use App\Models\ScopeConflict;
use App\Support\Mongo;
use Illuminate\Http\Request;

/**
 * Scope rule conflicts (same value both included and excluded).
 * Resolution is an explicit, audited manual action: it marks the
 * conflict reviewed but never promotes the asset state to IN_SCOPE
 * automatically — the Python evaluator keeps returning CONFLICT
 * until the program data itself changes.
 */
class ScopeConflictsController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'resolved' => ['nullable', 'in:true,false,1,0'],
            'program' => ['nullable', 'string', 'max:64'],
            'source' => ['nullable', 'string', 'max:64'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = ScopeConflict::query()->orderByDesc('last_seen');
        if (array_key_exists('resolved', $filters) && $filters['resolved'] !== null) {
            $query->where('resolved', in_array($filters['resolved'], ['true', '1'], true));
        } else {
            $query->where('resolved', false);
        }
        if (isset($filters['program'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program']));
        }
        if (isset($filters['source'])) {
            $query->where('source', $filters['source']);
        }

        return ScopeConflictResource::collection(
            $query->paginate($perPage)->withQueryString()
        );
    }

    public function resolve(Request $request, string $id)
    {
        $data = $request->validate([
            'resolution' => ['required', 'string', 'min:5', 'max:2000'],
            'actor' => ['required', 'string', 'min:2', 'max:128'],
        ]);

        try {
            $conflict = ScopeConflict::query()->findOrFail($id);
        } catch (\Throwable) {
            abort(404, 'Scope conflict not found.');
        }

        if ($conflict->resolved) {
            return response()->json(['message' => 'Conflict is already resolved.'], 409);
        }

        $now = now()->utc();
        $conflict->resolved = true;
        $conflict->resolution = $data['resolution'];
        $conflict->resolved_by = $data['actor'];
        $conflict->resolved_at = $now;
        $conflict->save();

        ScopeAuditLog::create([
            'action' => 'scope_conflict_resolved',
            'program_id' => $conflict->program_id !== null ? (string) $conflict->program_id : null,
            'actor' => $data['actor'],
            'details' => [
                'conflict_id' => (string) $conflict->id,
                'value' => $conflict->value,
                'resolution' => $data['resolution'],
            ],
            'timestamp' => $now,
        ]);

        return new ScopeConflictResource($conflict->fresh());
    }
}
