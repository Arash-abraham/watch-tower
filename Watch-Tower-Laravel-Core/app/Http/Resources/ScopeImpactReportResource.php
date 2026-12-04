<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class ScopeImpactReportResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'program_id' => (string) $this->program_id,
            'source' => $this->source,
            'slug' => $this->slug,
            'program_name' => $this->program_name,
            'old_version' => $this->old_version !== null ? (int) $this->old_version : null,
            'new_version' => $this->new_version !== null ? (int) $this->new_version : null,
            'status' => $this->status,
            'counts' => (object) ($this->counts ?? []),
            'samples' => (object) ($this->samples ?? []),
            'error' => $this->error,
            'queued_at' => optional($this->queued_at)->toIso8601String(),
            'computed_at' => optional($this->computed_at)->toIso8601String(),
        ];
    }
}
