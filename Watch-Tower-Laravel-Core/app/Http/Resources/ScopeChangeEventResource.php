<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class ScopeChangeEventResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'program_id' => $this->program_id !== null ? (string) $this->program_id : null,
            'source' => $this->source,
            'slug' => $this->slug,
            'program_name' => $this->program_name,
            'event_type' => $this->event_type,
            'impact' => $this->impact,
            'confidence' => $this->confidence,
            'priority' => $this->priority,
            'priority_score' => (float) ($this->priority_score ?? 0),
            'priority_factors' => array_values((array) ($this->priority_factors ?? [])),
            'detail' => (object) ($this->detail ?? []),
            'old_version' => $this->old_version !== null ? (int) $this->old_version : null,
            'new_version' => $this->new_version !== null ? (int) $this->new_version : null,
            'snapshot_id' => $this->snapshot_id !== null ? (string) $this->snapshot_id : null,
            'notified' => (bool) $this->notified,
            'detected_at' => optional($this->detected_at)->toIso8601String(),
        ];
    }
}
