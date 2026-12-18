<?php

namespace App\Console\Commands;

use App\Models\ProgramAccessGrant;
use App\Models\User;
use Illuminate\Console\Command;
use Illuminate\Support\Facades\Hash;
use Illuminate\Support\Str;

/**
 * Provision users and program grants without an open registration endpoint.
 *
 *   php artisan watchtower:user analyst@example.com --name="Analyst" --password=... [--operator]
 *   php artisan watchtower:grant analyst@example.com <program_id> researcher
 */
class ProvisionUser extends Command
{
    protected $signature = 'watchtower:user
        {email : Login e-mail address}
        {--name= : Display name}
        {--password= : Password (prompted when omitted)}
        {--operator : Grant system operator rights (grant administration)}';

    protected $description = 'Create or update a Watch Tower user account (no self-registration exists)';

    public function handle(): int
    {
        $email = strtolower(trim((string) $this->argument('email')));
        if (! filter_var($email, FILTER_VALIDATE_EMAIL)) {
            $this->error('Invalid e-mail address.');

            return self::FAILURE;
        }

        $password = (string) $this->option('password');
        if ($password === '') {
            if (! $this->input->isInteractive()) {
                $this->error('--password is required in non-interactive mode.');

                return self::FAILURE;
            }
            $password = (string) $this->secret('Password');
            if (strlen($password) < 8) {
                $this->error('Password must be at least 8 characters.');

                return self::FAILURE;
            }
        }

        $name = trim((string) ($this->option('name') ?: explode('@', $email)[0]));
        $operator = (bool) $this->option('operator');

        $user = User::query()->where('email', $email)->first();
        if ($user === null) {
            $user = new User();
            $user->forceFill([
                'name' => $name,
                'email' => $email,
                'password' => Hash::make($password),
                'email_verified_at' => now()->toIso8601String(),
            ]);
            $user->save();
            $this->info("Created user {$email}.");
        } else {
            $user->forceFill(['name' => $name, 'password' => Hash::make($password)]);
            $user->save();
            $this->info("Updated existing user {$email}.");
        }

        if ($operator && ! $user->isOperator()) {
            $user->forceFill(['system_role' => 'operator']);
            $user->save();
            $this->info('Granted system operator role.');
        } elseif (! $operator && $user->isOperator()) {
            $this->comment('User already has the operator role (unchanged; pass --operator to confirm on re-create).');
        }

        $id = (string) $user->getAuthIdentifier();
        $grants = ProgramAccessGrant::query()->where('user_id', $id)->whereNull('revoked_at')->count();
        $this->line("User id: {$id} · active grants: {$grants}");

        return self::SUCCESS;
    }
}
