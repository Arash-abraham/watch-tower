<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/**
 * Unified asset inventory written by the Python Asset Intelligence
 * Engine. Identity is (asset_type, canonical_value); the API is
 * read-only and never mutates inventory documents.
 */
class Asset extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'assets';

    public $timestamps = false;

    public const TYPES = [
        'DOMAIN', 'SUBDOMAIN', 'IP', 'ASN', 'CERTIFICATE', 'SERVICE',
        'TECHNOLOGY', 'CLOUD_PROVIDER', 'URL', 'DISCOVERY_SOURCE',
    ];

    public const SCOPE_STATUSES = ['IN_SCOPE', 'OUT_OF_SCOPE', 'UNKNOWN', 'PENDING_REVIEW', 'CONFLICT'];

    public const STATUSES = ['ACTIVE', 'INACTIVE', 'UNREACHABLE', 'UNKNOWN'];

    protected $casts = [
        'metadata' => 'array',
        'providers' => 'array',
        'program_ids' => 'array',
        'confidence' => 'float',
        'first_seen' => 'datetime',
        'last_seen' => 'datetime',
        'created_at' => 'datetime',
        'updated_at' => 'datetime',
    ];
}
