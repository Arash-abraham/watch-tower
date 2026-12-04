<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Current-state scope rule view maintained by the Python engine. */
class ScopeRule extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'scope_rules';

    public $timestamps = false;

    public const RULE_TYPES = [
        'EXACT_DOMAIN', 'WILDCARD_DOMAIN', 'IP_ADDRESS', 'CIDR_RANGE',
        'URL', 'URL_PATTERN', 'MOBILE_APPLICATION', 'ANDROID_PACKAGE',
        'IOS_APPLICATION', 'SOURCE_CODE_REPOSITORY', 'OTHER',
    ];

    public const INCLUSIONS = ['INCLUDE', 'EXCLUDE'];

    protected $casts = [
        'originals' => 'array',
        'restrictions' => 'array',
        'eligibility' => 'array',
        'valid' => 'boolean',
        'active' => 'boolean',
        'first_version' => 'integer',
        'last_version' => 'integer',
        'first_seen' => 'datetime',
        'last_seen' => 'datetime',
    ];
}
