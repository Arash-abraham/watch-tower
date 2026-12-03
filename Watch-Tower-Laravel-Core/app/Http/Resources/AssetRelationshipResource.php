<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class AssetRelationshipResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'source_asset_id' => (string) $this->source_asset_id,
            'target_asset_id' => (string) $this->target_asset_id,
            'relationship_type' => $this->relationship_type,
            'evidence' => $this->evidence,
            'provider' => $this->provider,
            'confidence' => (float) ($this->confidence ?? 0),
            'status' => $this->status,
            'first_seen' => optional($this->first_seen)->toIso8601String(),
            'last_seen' => optional($this->last_seen)->toIso8601String(),
        ];
    }
}
