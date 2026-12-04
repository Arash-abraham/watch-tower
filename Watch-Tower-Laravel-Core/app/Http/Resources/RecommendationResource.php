<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class RecommendationResource extends JsonResource
{
    public function toArray($request): array
    {
        return [
            'id' => (string) $this->_id,
            'program_id' => $this->program_id ? (string) $this->program_id : null,
            'asset_id' => $this->asset_id ? (string) $this->asset_id : null,
            'category' => $this->category,
            'title' => $this->title,
            'explanation' => $this->explanation,
            'recommended_next_action' => $this->recommended_next_action,
            'evidence' => (array) ($this->evidence ?? []),
            'authorization' => $this->authorization,
            'priority_score' => $this->priority_score,
            'confidence' => $this->confidence,
            'gate' => (array) ($this->gate ?? []),
            'status' => $this->status,
            'seen_count' => (int) ($this->seen_count ?? 1),
            'created_at' => $this->created_at,
            'updated_at' => $this->updated_at,
            'expires_at' => $this->expires_at,
            'last_seen' => $this->last_seen,
            'reviewed_by' => $this->reviewed_by,
            'reviewed_at' => $this->reviewed_at,
        ];
    }
}
