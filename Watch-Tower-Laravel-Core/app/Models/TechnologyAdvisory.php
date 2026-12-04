<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Advisory reference data (OSV/GHSA/NVD) with freshness metadata. */
class TechnologyAdvisory extends Model
{
    public const SOURCES = ['osv', 'ghsa', 'nvd'];

    protected $connection = 'mongodb';

    protected $collection = 'technology_advisories';

    public $timestamps = false;

    protected $casts = [
        'fetched_at' => 'datetime',
    ];
}
