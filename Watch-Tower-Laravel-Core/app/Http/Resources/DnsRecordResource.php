<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class DnsRecordResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'hostname' => $this->hostname,
            'record_type' => $this->record_type,
            'value' => $this->value,
            'ttl' => $this->ttl,
            'provider' => $this->provider,
            'asset_id' => $this->asset_id !== null ? (string) $this->asset_id : null,
            'observed_at' => optional($this->observed_at)->toIso8601String(),
        ];
    }
}
