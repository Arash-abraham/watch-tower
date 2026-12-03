<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Capped inline artifact records (subdomains, dns records, services, ...). */
class WorkflowArtifact extends Model
{
    public const TYPES = [
        'subdomains', 'dns_records', 'http_services', 'urls',
        'endpoints', 'technologies', 'safe_check_findings',
    ];

    protected $connection = 'mongodb';

    protected $collection = 'workflow_artifacts';

    public $timestamps = false;

    protected $casts = [
        'record_count' => 'integer',
        'stored_records' => 'integer',
        'truncated' => 'boolean',
        'inline_bytes' => 'integer',
        'records' => 'array',
        'created_at' => 'datetime',
    ];
}
