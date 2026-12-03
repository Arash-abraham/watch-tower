<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class AssetResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'asset_type' => $this->asset_type,
            'canonical_value' => $this->canonical_value,
            'display_value' => $this->display_value,
            'status' => $this->status,
            'scope_status' => $this->scope_status,
            'confidence' => (float) ($this->confidence ?? 0),
            'providers' => array_values((array) ($this->providers ?? [])),
            'program_ids' => array_map('strval', (array) ($this->program_ids ?? [])),
            'metadata' => (object) ($this->metadata ?? []),
            'first_seen' => optional($this->first_seen)->toIso8601String(),
            'last_seen' => optional($this->last_seen)->toIso8601String(),
            'created_at' => optional($this->created_at)->toIso8601String(),
            'updated_at' => optional($this->updated_at)->toIso8601String(),
        ];
    }
}
