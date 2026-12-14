<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Canonical normalized cross-module event (Module 04). */
class IntelligenceEvent extends Model
{
    public const CATEGORIES = [
        'ASSET_DISCOVERY', 'SCOPE_CHANGE', 'INFRASTRUCTURE_CHANGE',
        'DNS_CHANGE', 'CERTIFICATE_CHANGE', 'TECHNOLOGY_CHANGE',
        'TECHNOLOGY_EXPOSURE', 'PROGRAM_CHANGE', 'PROVIDER_HEALTH',
        'ASSET_RELATIONSHIP_CHANGE', 'MULTI_SIGNAL_CHANGE',
    ];

    public const SOURCE_MODULES = [
        'asset_intelligence', 'scope_intelligence',
        'technology_intelligence', 'platform',
    ];

    public const PROCESSING_STATUSES = ['NORMALIZED', 'CORRELATED', 'DEAD_LETTER'];

    protected $connection = 'mongodb';

    protected $collection = 'intelligence_events';

    public $timestamps = false;

    protected $casts = [
        'noise' => 'boolean',
        'confidence' => 'float',
        'occurrences' => 'integer',
        'occurred_at' => 'datetime',
        'observed_at' => 'datetime',
        'last_occurred_at' => 'datetime',
        'ingested_at' => 'datetime',
    ];
}
