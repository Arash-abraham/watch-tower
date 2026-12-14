<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class FingerprintJobResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'job_type' => $this->job_type,
            'asset_id' => $this->asset_id ? (string) $this->asset_id : null,
            'program_id' => $this->program_id ? (string) $this->program_id : null,
            'status' => $this->status,
            'priority' => (int) ($this->priority ?? 0),
            'requested_by' => $this->requested_by,
            'attempts' => (int) ($this->attempts ?? 0),
            'max_attempts' => (int) ($this->max_attempts ?? 0),
            'error' => $this->error,
            'result_summary' => $this->result_summary,
            'created_at' => optional($this->created_at)->toIso8601String(),
            'started_at' => optional($this->started_at)->toIso8601String(),
            'finished_at' => optional($this->finished_at)->toIso8601String(),
        ];
    }
}
