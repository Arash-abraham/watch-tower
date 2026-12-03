<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class IntelligenceFeedbackResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return [
            'id' => (string) $this->id,
            'incident_id' => $this->incident_id ? (string) $this->incident_id : null,
            'user_id' => $this->user_id,
            'feedback_type' => $this->feedback_type,
            'comment' => $this->comment,
            'incident_category' => $this->incident_category,
            'program_id' => $this->program_id ? (string) $this->program_id : null,
            'created_at' => optional($this->created_at)->toIso8601String(),
        ];
    }
}
