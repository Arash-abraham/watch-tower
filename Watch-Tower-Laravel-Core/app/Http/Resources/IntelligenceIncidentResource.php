<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class IntelligenceIncidentResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'title' => $this->title,
            'summary' => $this->summary,
            'category' => $this->category,
            'categories' => $this->categories ?? [],
            'correlation_key' => $this->correlation_key,
            'correlation_evidence' => $this->correlation_evidence ?? [],
            'program_id' => $this->program_id ? (string) $this->program_id : null,
            'primary_asset_id' => $this->primary_asset_id ? (string) $this->primary_asset_id : null,
            'related_asset_ids' => array_map('strval', (array) ($this->related_asset_ids ?? [])),
            'related_event_ids' => array_map('strval', (array) ($this->related_event_ids ?? [])),
            'event_count' => (int) ($this->event_count ?? 0),
            'status' => $this->status,
            'status_history' => $this->status_history ?? [],
            'assigned_to' => $this->assigned_to,
            'notes' => $this->notes ?? [],
            'tags' => $this->tags ?? [],
            'impact' => $this->impact ?? [],
            'priority' => $this->priority,
            'priority_score' => (float) ($this->priority_score ?? 0),
            'score_explanation' => $this->score_explanation ?? [],
            'confidence' => (float) ($this->confidence ?? 0),
            'notified' => (bool) ($this->notified ?? false),
            'first_seen' => optional($this->first_seen)->toIso8601String(),
            'last_seen' => optional($this->last_seen)->toIso8601String(),
            'created_at' => optional($this->created_at)->toIso8601String(),
            'updated_at' => optional($this->updated_at)->toIso8601String(),
        ];
    }
}
