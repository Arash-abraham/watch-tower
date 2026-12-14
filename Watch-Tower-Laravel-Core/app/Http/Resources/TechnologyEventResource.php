<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class TechnologyEventResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'event_type' => $this->event_type,
            'asset_id' => $this->asset_id ? (string) $this->asset_id : null,
            'program_id' => $this->program_id ? (string) $this->program_id : null,
            'technology' => $this->technology,
            'hostname' => $this->hostname,
            'old' => $this->old,
            'new' => $this->new,
            'detail' => $this->detail ?? [],
            'provider' => $this->provider,
            'priority' => $this->priority,
            'notified' => (bool) ($this->notified ?? false),
            'created_at' => optional($this->created_at)->toIso8601String(),
        ];
    }
}
