<?php

namespace App\Console\Commands;

use App\Models\AccessGrant;
use App\Models\Program;
use App\Models\User;
use Illuminate\Console\Command;
use Illuminate\Support\Carbon;

class WatchtowerGrant extends Command
{
    protected $signature = 'watchtower:grant {email : User e-mail} {program_id : Program id} {role=researcher : admin|researcher|viewer}';

    protected $description = 'Grant program access (admin-only console equivalent of POST /auth/access-grants)';

    public function handle(): int
    {
        $email = strtolower(trim((string) $this->argument('email')));
        $programId = trim((string) $this->argument('program_id'));
        $role = (string) $this->argument('role');

        if (! in_array($role, ['admin', 'researcher', 'viewer'], true)) {
            $this->error('Role must be admin, researcher or viewer.');

            return self::INVALID;
        }
        if ($email === '' || $programId === '') {
            $this->error('E-mail and program id are required.');

            return self::INVALID;
        }

        $user = User::query()->where('email', $email)->first();
        if ($user === null) {
            $this->error('User not found: '.$email);

            return self::FAILURE;
        }
        if (Program::query()->whereIn('_id', \App\Support\Mongo::idVariants($programId))->first() === null) {
            $this->error('Program not found: '.$programId);

            return self::FAILURE;
        }

        $now = Carbon::now()->toIso8601String();
        $existing = AccessGrant::query()
            ->where('user_id', (string) $user->getAuthIdentifier())
            ->where('program_id', $programId)
            ->first();

        if ($existing !== null) {
            $existing->forceFill([
                'role' => $role,
                'granted_by' => 'console:watchtower:grant',
                'granted_at' => $now,
                'revoked_at' => null,
            ])->save();
            $this->info("Updated {$role} grant on {$programId} for {$email}.");

            return self::SUCCESS;
        }

        $grant = new AccessGrant();
        $grant->forceFill([
            'user_id' => (string) $user->getAuthIdentifier(),
            'program_id' => $programId,
            'role' => $role,
            'granted_by' => 'console:watchtower:grant',
            'granted_at' => $now,
            'revoked_at' => null,
        ]);
        $grant->save();
        $this->info("Granted {$role} on {$programId} to {$email}.");

        return self::SUCCESS;
    }
}
