<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class DiscoveryJobResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'program_id' => $this->program_id !== null ? (string) $this->program_id : null,
            'source' => $this->source,
            'slug' => $this->slug,
            'target' => $this->target,
            'providers' => array_values((array) ($this->providers ?? [])),
            'status' => $this->status,
            'progress' => (object) ($this->progress ?? []),
            'discovered_count' => (int) ($this->discovered_count ?? 0),
            'errors' => array_values((array) ($this->errors ?? [])),
            'created_at' => optional($this->created_at)->toIso8601String(),
            'updated_at' => optional($this->updated_at)->toIso8601String(),
            'started_at' => optional($this->started_at)->toIso8601String(),
            'finished_at' => optional($this->finished_at)->toIso8601String(),
        ];
    }
}
