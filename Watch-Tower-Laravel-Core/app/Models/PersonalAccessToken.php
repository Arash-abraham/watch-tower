<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Relations\MorphTo;
use Laravel\Sanctum\Contracts\HasAbilities;
use MongoDB\Laravel\Eloquent\Model;

/**
 * Sanctum personal access tokens stored in MongoDB.
 *
 * Sanctum's stock model extends Illuminate's base model, whose query builder
 * issues PDO prepares — unusable on the mongodb driver. Extending the mongo
 * model swaps in MongoDB\Laravel\Query\Builder for every query. Registered
 * in AppServiceProvider::boot via Sanctum::usePersonalAccessTokenModel().
 */
class PersonalAccessToken extends Model implements HasAbilities
{
    protected $connection = 'mongodb';

    protected $table = 'personal_access_tokens';

    /** @var array<string, string> */
    protected $casts = [
        'abilities' => 'json',
        'last_used_at' => 'datetime',
        'expires_at' => 'datetime',
    ];

    /** @var list<string> */
    protected $fillable = [
        'name',
        'token',
        'abilities',
        'expires_at',
    ];

    /** @var list<string> */
    protected $hidden = [
        'token',
    ];

    public function tokenable(): MorphTo
    {
        return $this->morphTo('tokenable');
    }

    /**
     * Find the token instance matching the given token.
     *
     * @param  string  $token
     * @return static|null
     */
    public static function findToken($token)
    {
        if (strpos($token, '|') === false) {
            return static::where('token', hash('sha256', $token))->first();
        }

        [$id, $token] = explode('|', $token, 2);

        if ($instance = static::find($id)) {
            return hash_equals($instance->token, hash('sha256', $token)) ? $instance : null;
        }

        return null;
    }

    /**
     * Determine if the token has a given ability.
     *
     * @param  string  $ability
     * @return bool
     */
    public function can($ability)
    {
        return in_array('*', $this->abilities, true) ||
            in_array($ability, $this->abilities, true);
    }

    /**
     * Determine if the token is missing a given ability.
     *
     * @param  string  $ability
     * @return bool
     */
    public function cant($ability)
    {
        return ! $this->can($ability);
    }
}
