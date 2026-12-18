<?php

namespace App\Models;

// use Illuminate\Contracts\Auth\MustVerifyEmail;
use Database\Factories\UserFactory;
use Illuminate\Database\Eloquent\Attributes\Fillable;
use Illuminate\Database\Eloquent\Attributes\Hidden;
use Illuminate\Database\Eloquent\Factories\HasFactory;
// Mongo-backed auth base: Illuminate's stock model builds a PDO query
// builder that cannot run on the mongodb driver (prepare() on null). The
// mongo Auth\User keeps every Authenticatable contract but swaps in
// MongoDB\Laravel\Query\Builder via the DocumentModel trait.
use MongoDB\Laravel\Auth\User as Authenticatable;
use Illuminate\Notifications\Notifiable;
use Laravel\Sanctum\HasApiTokens;

#[Fillable(['name', 'email', 'password'])]
#[Hidden(['password', 'remember_token'])]
class User extends Authenticatable
{
    /** @use HasFactory<UserFactory> */
    use HasApiTokens, HasFactory, Notifiable;

    /** Users always live in MongoDB, regardless of the default connection. */
    protected $connection = 'mongodb';

    protected $collection = 'users';

    public $timestamps = true;

    /**
     * Server-managed system role ('operator' or null). Never mass assignable;
     * only artisan provisioning may set it. Program access is granted through
     * ProgramAccessGrant, not through this field.
     */
    protected $fillable = ['name', 'email', 'password'];

    /**
     * Get the attributes that should be cast.
     *
     * @return array<string, string>
     */
    protected function casts(): array
    {
        return [
            'email_verified_at' => 'datetime',
            'password' => 'hashed',
        ];
    }

    /** System operator: may administer program access grants. */
    public function isOperator(): bool
    {
        return ($this->system_role ?? null) === 'operator';
    }

    /** @return array<string, string> program_id => role for non-revoked grants */
    public function programGrants(): array
    {
        return ProgramAccessGrant::query()
            ->where('user_id', (string) $this->getAuthIdentifier())
            ->whereNull('revoked_at')
            ->get(['program_id', 'role'])
            ->reduce(function (array $carry, $grant): array {
                if (is_string($grant->program_id ?? null) && $grant->program_id !== '') {
                    $carry[$grant->program_id] = (string) ($grant->role ?? '');
                }

                return $carry;
            }, []);
    }
}
