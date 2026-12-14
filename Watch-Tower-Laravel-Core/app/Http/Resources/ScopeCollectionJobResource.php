<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class ScopeCollectionJobResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'scope' => $this->scope,
            'source' => $this->source,
            'slug' => $this->slug,
            'program_id' => $this->program_id !== null ? (string) $this->program_id : null,
            'status' => $this->status,
            'programs' => $this->programs !== null ? (int) $this->programs : null,
            'detail' => (object) ($this->detail ?? []),
            'error' => $this->error,
            'requested_via' => $this->requested_via,
            'queued_at' => optional($this->queued_at)->toIso8601String(),
            'finished_at' => optional($this->finished_at)->toIso8601String(),
        ];
    }
}
