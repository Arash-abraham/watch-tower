<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** One edge of the asset relationship graph. */
class AssetRelationship extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'asset_relationships';

    public $timestamps = false;

    public const TYPES = [
        'HAS_SUBDOMAIN', 'RESOLVES_TO', 'HOSTED_ON', 'ANNOUNCED_BY_ASN',
        'USES_CERTIFICATE', 'USES_TECHNOLOGY', 'DISCOVERED_BY',
        'ASSOCIATED_WITH_PROGRAM', 'REDIRECTS_TO',
    ];

    protected $casts = [
        'confidence' => 'float',
        'first_seen' => 'datetime',
        'last_seen' => 'datetime',
    ];
}
