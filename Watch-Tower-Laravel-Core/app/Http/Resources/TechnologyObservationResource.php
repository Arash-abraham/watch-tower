<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class TechnologyObservationResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'asset_id' => (string) $this->asset_id,
            'program_id' => $this->program_id ? (string) $this->program_id : null,
            'hostname' => $this->hostname,
            'technology' => $this->technology,
            'display_name' => $this->display_name,
            'category' => $this->category,
            'version' => $this->version,
            'version_precision' => $this->version_precision,
            'confidence' => (float) ($this->confidence ?? 0),
            'confidence_breakdown' => $this->confidence_breakdown ?? [],
            'conflict' => $this->conflict,
            'evidence' => $this->evidence ?? [],
            'providers' => $this->providers ?? [],
            'signature_ids' => $this->signature_ids ?? [],
            'auth_kind' => $this->auth_kind,
            'detection_method' => $this->detection_method,
            'scope_status_at_observation' => $this->scope_status_at_observation,
            'status' => $this->status,
            'miss_count' => (int) ($this->miss_count ?? 0),
            'exposure' => $this->exposure,
            'first_seen' => optional($this->first_seen)->toIso8601String(),
            'last_seen' => optional($this->last_seen)->toIso8601String(),
        ];
    }
}
