<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Canonical technology catalog entry (Module 03). */
class TechnologyCatalogEntry extends Model
{
    public const CATEGORIES = [
        'WEB_SERVER', 'BACKEND_FRAMEWORK', 'FRONTEND_FRAMEWORK', 'JAVASCRIPT_LIBRARY',
        'CMS', 'CDN_EDGE', 'WAF', 'CLOUD_PLATFORM', 'DATABASE', 'API_TECHNOLOGY',
        'AUTHENTICATION', 'LANGUAGE_RUNTIME',
    ];

    protected $connection = 'mongodb';

    protected $collection = 'technology_catalog';

    public $timestamps = false;

    protected $casts = [
        'first_observed' => 'datetime',
        'last_observed' => 'datetime',
    ];
}
