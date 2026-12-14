<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class TechnologyVersionResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'asset_id' => (string) $this->asset_id,
            'technology' => $this->technology,
            'version' => $this->version,
            'precision' => $this->precision,
            'confidence' => (float) ($this->confidence ?? 0),
            'detection_method' => $this->detection_method,
            'provider' => $this->provider,
            'evidence' => $this->evidence ?? [],
            'active' => (bool) ($this->active ?? false),
            'first_seen' => optional($this->first_seen)->toIso8601String(),
            'last_seen' => optional($this->last_seen)->toIso8601String(),
        ];
    }
}
