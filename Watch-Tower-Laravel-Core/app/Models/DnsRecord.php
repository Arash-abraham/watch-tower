<?php

namespace App\Models;

use MongoDB\Laravel\Eloquent\Model;

/** One observed DNS record (snapshots are append-only history). */
class DnsRecord extends Model
{
    protected $connection = 'mongodb';

    protected $collection = 'dns_records';

    public $timestamps = false;

    public const RECORD_TYPES = ['A', 'AAAA', 'CNAME', 'MX', 'NS', 'TXT', 'SOA', 'CAA'];

    protected $casts = [
        'ttl' => 'integer',
        'observed_at' => 'datetime',
    ];
}
