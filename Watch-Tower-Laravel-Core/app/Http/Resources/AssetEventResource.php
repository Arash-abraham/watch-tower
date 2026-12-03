<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class AssetEventResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'event_type' => $this->event_type,
            'asset_id' => $this->asset_id !== null ? (string) $this->asset_id : null,
            'program_id' => $this->program_id !== null ? (string) $this->program_id : null,
            'previous_value' => $this->previous_value,
            'new_value' => $this->new_value,
            'source' => $this->source,
            'confidence' => (float) ($this->confidence ?? 0),
            'metadata' => (object) ($this->metadata ?? []),
            'timestamp' => optional($this->timestamp)->toIso8601String(),
        ];
    }
}
