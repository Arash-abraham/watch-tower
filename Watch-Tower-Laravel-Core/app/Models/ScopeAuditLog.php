<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Append-only audit trail for manual scope actions. */
class ScopeAuditLog extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'scope_audit_logs';

    public $timestamps = false;

    protected $casts = [
        'details' => 'array',
        'timestamp' => 'datetime',
    ];
}
