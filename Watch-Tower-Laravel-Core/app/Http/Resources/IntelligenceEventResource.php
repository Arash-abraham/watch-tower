<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class IntelligenceEventResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'event_type' => $this->event_type,
            'event_category' => $this->event_category,
            'source_module' => $this->source_module,
            'source_collection' => $this->source_collection,
            'source_id' => $this->source_id ? (string) $this->source_id : null,
            'source_provider' => $this->source_provider,
            'program_id' => $this->program_id ? (string) $this->program_id : null,
            'asset_id' => $this->asset_id ? (string) $this->asset_id : null,
            'related_asset_ids' => array_map('strval', (array) ($this->related_asset_ids ?? [])),
            'incident_id' => $this->incident_id ? (string) $this->incident_id : null,
            'previous_value' => $this->previous_value,
            'new_value' => $this->new_value,
            'evidence' => $this->evidence ?? [],
            'confidence' => (float) ($this->confidence ?? 0),
            'scope_status_at_event' => $this->scope_status_at_event,
            'noise' => (bool) ($this->noise ?? false),
            'noise_reason' => $this->noise_reason,
            'occurrences' => (int) ($this->occurrences ?? 1),
            'processing_status' => $this->processing_status,
            'error' => $this->error,
            'deduplication_key' => $this->deduplication_key,
            'occurred_at' => optional($this->occurred_at)->toIso8601String(),
            'observed_at' => optional($this->observed_at)->toIso8601String(),
            'last_occurred_at' => optional($this->last_occurred_at)->toIso8601String(),
            'ingested_at' => optional($this->ingested_at)->toIso8601String(),
        ];
    }
}
