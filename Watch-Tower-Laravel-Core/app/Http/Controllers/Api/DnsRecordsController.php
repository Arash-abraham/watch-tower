<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\DnsRecordResource;
use App\Models\DnsRecord;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/** Read-only DNS observation history. */
class DnsRecordsController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'hostname' => ['nullable', 'string', 'max:253'],
            'record_type' => ['nullable', Rule::in(DnsRecord::RECORD_TYPES)],
            'q' => ['nullable', 'string', 'max:253'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = DnsRecord::query()->orderByDesc('observed_at');

        if (isset($filters['hostname'])) {
            $query->where('hostname', strtolower(trim($filters['hostname'])));
        }
        if (isset($filters['record_type'])) {
            $query->where('record_type', $filters['record_type']);
        }
        $search = trim($filters['q'] ?? '');
        if ($search !== '') {
            $pattern = '/'.Mongo::regexSafe($search).'/i';
            $query->where(function ($q) use ($pattern) {
                $q->where('hostname', 'regex', $pattern)->orWhere('value', 'regex', $pattern);
            });
        }

        return DnsRecordResource::collection($query->paginate($perPage)->withQueryString());
    }
}
