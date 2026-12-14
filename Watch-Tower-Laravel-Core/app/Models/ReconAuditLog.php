<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Audit trail for authorization decisions and administrative actions. */
class ReconAuditLog extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'execution_audit_logs';

    public $timestamps = false;

    protected $casts = [
        'details' => 'array',
        'timestamp' => 'datetime',
    ];
}
