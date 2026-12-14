<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\CertificateResource;
use App\Models\Certificate;
use App\Support\Mongo;
use Illuminate\Http\Request;

/** Read-only certificate inventory (deduplicated on fingerprint). */
class CertificatesController extends Controller
{
    public function index(Request $request)
    {
        $filters = $request->validate([
            'q' => ['nullable', 'string', 'max:253'],
            'expiring_days' => ['nullable', 'integer', 'min:1', 'max:365'],
        ]);
        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);

        $query = Certificate::query()->orderByDesc('last_seen');

        $search = trim($filters['q'] ?? '');
        if ($search !== '') {
            $pattern = '/'.Mongo::regexSafe($search).'/i';
            $query->where(function ($q) use ($pattern) {
                $q->where('common_name', 'regex', $pattern)
                    ->orWhere('sans', 'regex', $pattern)
                    ->orWhere('fingerprint', 'regex', $pattern);
            });
        }

        if (isset($filters['expiring_days'])) {
            $query->whereBetween('valid_to', [now(), now()->addDays((int) $filters['expiring_days'])]);
        }

        return CertificateResource::collection($query->paginate($perPage)->withQueryString());
    }

    public function show(string $id)
    {
        try {
            $certificate = Certificate::query()->findOrFail($id);
        } catch (\Throwable) {
            abort(404, 'Certificate not found.');
        }

        return new CertificateResource($certificate);
    }
}
