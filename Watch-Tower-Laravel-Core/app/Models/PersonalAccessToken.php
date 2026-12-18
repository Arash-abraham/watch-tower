<?php

namespace App\Models;

use Laravel\Sanctum\PersonalAccessToken as SanctumPersonalAccessToken;
use MongoDB\Laravel\Eloquent\DocumentModel;

/**
 * Sanctum personal access tokens stored in MongoDB.
 *
 * Extends the stock Sanctum model — NewAccessToken's constructor type-hints
 * it — but mixes in DocumentModel so every query runs through
 * MongoDB\Laravel\Query\Builder. The stock model's PDO-based builder cannot
 * run on the mongodb driver (prepare() on null). Registered in
 * AppServiceProvider::boot via Sanctum::usePersonalAccessTokenModel().
 */
class PersonalAccessToken extends SanctumPersonalAccessToken
{
    use DocumentModel;

    /** Tokens live in MongoDB, regardless of the default connection. */
    protected $connection = 'mongodb';

    protected $keyType = 'string';
}
