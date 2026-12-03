<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Models\ReconAuditLog;
use App\Http\Resources\ReconAuditLogResource;
use App\Support\Mongo;
use Carbon\CarbonImmutable;
use Illuminate\Http\Request;

/** Searchable authorization/execution audit trail (Module 05). */
class ReconAuditLogsController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'action' => ['nullable', 'string', 'max:64'],
            'decision' => ['nullable', 'string', 'max:64'],
            'actor' => ['nullable', 'string', 'max:64'],
            'program' => ['nullable', 'string', 'max:64'],
            'run_id' => ['nullable', 'string', 'max:64'],
            'since_hours' => ['nullable', 'integer', 'min:1', 'max:8760'],
            'q' => ['nullable', 'string', 'max:128'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = ReconAuditLog::query()->orderByDesc('timestamp');
        foreach (['action', 'decision', 'actor'] as $field) {
            if (! empty($filters[$field])) {
                $query->where($field, $filters[$field]);
            }
        }
        if (! empty($filters['program'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program']));
        }
        if (! empty($filters['run_id'])) {
            $variants = Mongo::idVariants($filters['run_id']);
            $query->where(function ($inner) use ($variants, $filters) {
                $inner->whereIn('run_id', $variants)->orWhere('run_id', $filters['run_id']);
            });
        }
        if (! empty($filters['since_hours'])) {
            $query->where('timestamp', '>=', CarbonImmutable::now()->subHours((int) $filters['since_hours']));
        }
        if (($filters['q'] ?? '') !== '') {
            $regex = '/'.Mongo::regexSafe($filters['q']).'/i';
            $query->where('target', 'regex', $regex);
        }

        return ReconAuditLogResource::collection($query->paginate($perPage)->withQueryString());
    }
}
