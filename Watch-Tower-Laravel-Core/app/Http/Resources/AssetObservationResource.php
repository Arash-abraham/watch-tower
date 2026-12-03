<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class AssetObservationResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'asset_id' => (string) $this->asset_id,
            'provider' => $this->provider,
            'observation_type' => $this->observation_type,
            'observed_value' => $this->observed_value,
            'confidence' => (float) ($this->confidence ?? 0),
            'metadata' => (object) ($this->metadata ?? []),
            'observed_at' => optional($this->observed_at)->toIso8601String(),
        ];
    }
}
