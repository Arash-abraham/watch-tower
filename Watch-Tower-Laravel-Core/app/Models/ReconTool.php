<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** Tool adapter health snapshot (written by `recon.py tools --check`). */
class ReconTool extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'recon_tool_registry';

    public $timestamps = false;

    protected $casts = [
        'installed' => 'boolean',
        'internal' => 'boolean',
        'last_health_check' => 'datetime',
        'first_health_check' => 'datetime',
    ];
}
