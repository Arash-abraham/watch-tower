<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Append-only historical event stream for assets. */
class AssetEvent extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'asset_events';

    public $timestamps = false;

    public const TYPES = [
        'ASSET_DISCOVERED', 'ASSET_REDISCOVERED', 'ASSET_REMOVED_FROM_OBSERVATION',
        'DNS_RECORD_ADDED', 'DNS_RECORD_REMOVED', 'DNS_RECORD_CHANGED', 'IP_CHANGED',
        'CERTIFICATE_DISCOVERED', 'CERTIFICATE_EXPIRING', 'CERTIFICATE_REPLACED',
        'TECHNOLOGY_CHANGED', 'SCOPE_CLASSIFICATION_CHANGED', 'ASSET_ASSOCIATION_CHANGED',
    ];

    protected $casts = [
        'previous_value' => 'array',
        'new_value' => 'array',
        'metadata' => 'array',
        'confidence' => 'float',
        'notification_pending' => 'boolean',
        'timestamp' => 'datetime',
    ];
}
