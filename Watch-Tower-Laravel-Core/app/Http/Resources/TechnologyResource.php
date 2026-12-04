<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class TechnologyResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'asset_id' => (string) $this->asset_id,
            'name' => $this->name,
            'category' => $this->category,
            'version' => $this->version !== '' ? $this->version : null,
            'detection_method' => $this->detection_method,
            'evidence' => $this->evidence,
            'confidence' => (float) ($this->confidence ?? 0),
            'first_seen' => optional($this->first_seen)->toIso8601String(),
            'last_seen' => optional($this->last_seen)->toIso8601String(),
        ];
    }
}
