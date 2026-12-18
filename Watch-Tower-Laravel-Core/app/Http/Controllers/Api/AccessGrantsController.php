<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Models\Program;
use App\Models\ProgramAccessGrant;
use App\Models\User;
use App\Support\Mongo;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/**
 * Program access grant administration — operator (system_role) only.
 *
 * Grants are the single source of truth for per-program authorization;
 * a program admin is never a system admin. Revocation takes effect on the
 * next request because ProgramAccess re-queries grants per request.
 */
class AccessGrantsController extends Controller
{
    private const ROLES = ['viewer', 'researcher', 'admin'];

    public function index(Request $request)
    {
        $this->requireOperator($request);

        $filters = $request->validate([
            'program' => ['nullable', 'string', 'max:64'],
            'user' => ['nullable', 'string', 'max:254'],
            'role' => ['nullable', Rule::in(self::ROLES)],
            'include_revoked' => ['nullable', 'boolean'],
        ]);

        $query = ProgramAccessGrant::query();

        if (! empty($filters['program'])) {
            $query->whereIn('program_id', Mongo::idVariants($filters['program']));
        }
        if (! empty($filters['user'])) {
            $query->where('user_id', $filters['user']);
        }
        if (! empty($filters['role'])) {
            $query->where('role', $filters['role']);
        }
        if (empty($filters['include_revoked'])) {
            $query->whereNull('revoked_at');
        }

        $perPage = min(max((int) $request->query('per_page', 25), 1), 100);
        $page = $query->orderBy('program_id')->orderBy('user_id')->paginate($perPage)->withQueryString();

        // Enrich with user e-mails in one extra query (no N+1).
        $userIds = collect($page->items())->pluck('user_id')->filter()->unique()->values();
        $emails = $userIds->isEmpty() ? [] : User::query()
            ->whereIn('_id', collect($userIds)->flatMap(fn ($id) => Mongo::idVariants((string) $id))->all())
            ->get(['email'])
            ->reduce(function (array $carry, $user): array {
                $carry[(string) $user->_id] = (string) ($user->email ?? '');

                return $carry;
            }, []);

        $items = collect($page->items())->map(function ($grant) use ($emails): array {
            $userId = (string) ($grant->user_id ?? '');

            return [
                'id' => (string) $grant->_id,
                'user_id' => $userId,
                'user_email' => $emails[$userId] ?? null,
                'program_id' => (string) ($grant->program_id ?? ''),
                'role' => (string) ($grant->role ?? ''),
                'revoked_at' => $grant->revoked_at ?? null,
                'created_at' => $grant->created_at ?? null,
            ];
        })->values();

        return response()->json([
            'data' => $items,
            'meta' => [
                'current_page' => $page->currentPage(),
                'last_page' => $page->lastPage(),
                'per_page' => $page->perPage(),
                'total' => $page->total(),
            ],
        ]);
    }

    public function store(Request $request)
    {
        $this->requireOperator($request);

        $data = $request->validate([
            'user_id' => ['nullable', 'string', 'max:64'],
            'email' => ['nullable', 'email', 'max:254'],
            'program_id' => ['required', 'string', 'max:64'],
            'role' => ['required', Rule::in(self::ROLES)],
        ]);

        if (empty($data['user_id']) && empty($data['email'])) {
            abort(422, 'user_id or email is required.');
        }

        $user = ! empty($data['user_id'])
            ? User::query()->whereIn('_id', Mongo::idVariants($data['user_id']))->first()
            : User::query()->where('email', $data['email'])->first();
        if ($user === null) {
            abort(404, 'User not found.');
        }

        // Grants may only reference programs that exist.
        $programExists = Program::query()
            ->whereIn('_id', Mongo::idVariants($data['program_id']))
            ->exists();
        if (! $programExists) {
            abort(404, 'Program not found.');
        }

        $userId = (string) $user->getAuthIdentifier();
        $grant = ProgramAccessGrant::query()
            ->where('user_id', $userId)
            ->whereIn('program_id', Mongo::idVariants($data['program_id']))
            ->first();

        $now = now()->toIso8601String();
        if ($grant === null) {
            $grant = new ProgramAccessGrant();
            $grant->forceFill([
                'user_id' => $userId,
                'program_id' => $data['program_id'],
                'role' => $data['role'],
                'revoked_at' => null,
                'created_at' => $now,
                'updated_at' => $now,
            ]);
            $grant->save();
        } else {
            $grant->forceFill([
                'role' => $data['role'],
                'revoked_at' => null,
                'updated_at' => $now,
            ]);
            $grant->save();
        }

        return response()->json([
            'data' => [
                'id' => (string) $grant->_id,
                'user_id' => $userId,
                'user_email' => (string) ($user->email ?? ''),
                'program_id' => (string) $data['program_id'],
                'role' => (string) $data['role'],
                'revoked_at' => null,
            ],
        ], 201);
    }

    public function revoke(Request $request, string $id)
    {
        $this->requireOperator($request);

        $grant = ProgramAccessGrant::query()
            ->whereIn('_id', Mongo::idVariants($id))
            ->first();
        if ($grant === null) {
            abort(404, 'Grant not found.');
        }

        $grant->forceFill([
            'revoked_at' => now()->toIso8601String(),
            'updated_at' => now()->toIso8601String(),
        ]);
        $grant->save();

        return response()->json([
            'data' => [
                'id' => (string) $grant->_id,
                'revoked_at' => $grant->revoked_at,
            ],
        ]);
    }

    private function requireOperator(Request $request): void
    {
        $user = $request->user();
        if ($user === null) {
            abort(401, 'Unauthenticated.');
        }
        if (! $user->isOperator()) {
            abort(403, 'Only a system operator may administer program grants.');
        }
    }
}
