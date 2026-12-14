<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class ResearchPlanResource extends JsonResource
{
    public function toArray($request): array
    {
        return [
            'id' => (string) $this->_id,
            'program_id' => $this->program_id ? (string) $this->program_id : null,
            'title' => $this->title,
            'objective' => $this->objective,
            'asset_ids' => array_map('strval', (array) ($this->asset_ids ?? [])),
            'recommendation_ids' => array_map('strval', (array) ($this->recommendation_ids ?? [])),
            'evidence' => (array) ($this->evidence ?? []),
            'technologies' => (array) ($this->technologies ?? []),
            'suggested_workflows' => (array) ($this->suggested_workflows ?? []),
            'manual_review_areas' => (array) ($this->manual_review_areas ?? []),
            'priority_score' => $this->priority_score,
            'confidence' => $this->confidence,
            'permissions' => (array) ($this->permissions ?? []),
            'status' => $this->status,
            'owner' => $this->owner,
            'created_at' => $this->created_at,
            'updated_at' => $this->updated_at,
            'completed_at' => $this->completed_at,
            'history' => (array) ($this->history ?? []),
            'note' => 'A plan is research guidance only — it never grants authorization and never launches workflows.',
        ];
    }
}
