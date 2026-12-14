<?php

namespace App\Security;

use App\Models\ProgramAccessGrant;
use App\Support\Mongo;
use Illuminate\Contracts\Auth\Authenticatable;

/** Explicit per-program grants, no global implicit administrator bypass. */
class ProgramAccess
{
    private const ROLES = [
        'read' => ['viewer', 'researcher', 'admin'],
        'evidence' => ['researcher', 'admin'],
        'review' => ['researcher', 'admin'],
        'admin' => ['admin'],
    ];

    /** @return array<int, string> */
    public function programIds(?Authenticatable $user, string $ability): array
    {
        $roles = self::ROLES[$ability] ?? [];
        if ($user === null || ! $roles || ! $user->getAuthIdentifier()) {
            return [];
        }
        return ProgramAccessGrant::query()
            ->where('user_id', (string) $user->getAuthIdentifier())
            ->whereIn('role', $roles)
            ->whereNull('revoked_at')
            ->get(['program_id'])
            ->pluck('program_id')
            ->filter(fn ($id) => is_string($id) && $id !== '')
            ->unique()->values()->all();
    }

    public function allows(?Authenticatable $user, string $programId, string $ability): bool
    {
        return $programId !== '' && in_array($programId, $this->programIds($user, $ability), true);
    }

    /** @return array<int, mixed> IDs may be stored as BSON ObjectId or strings. */
    public function variants(?Authenticatable $user, string $ability): array
    {
        $ids = [];
        foreach ($this->programIds($user, $ability) as $id) {
            array_push($ids, ...Mongo::idVariants($id));
        }
        return $ids;
    }
}
