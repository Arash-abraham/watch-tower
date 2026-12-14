<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class CertificateResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'fingerprint' => $this->fingerprint,
            'common_name' => $this->common_name,
            'sans' => array_values((array) ($this->sans ?? [])),
            'issuer' => $this->issuer,
            'serial_number' => $this->serial_number,
            'valid_from' => optional($this->valid_from)->toIso8601String(),
            'valid_to' => optional($this->valid_to)->toIso8601String(),
            'asset_ids' => array_map('strval', (array) ($this->asset_ids ?? [])),
            'first_seen' => optional($this->first_seen)->toIso8601String(),
            'last_seen' => optional($this->last_seen)->toIso8601String(),
        ];
    }
}
