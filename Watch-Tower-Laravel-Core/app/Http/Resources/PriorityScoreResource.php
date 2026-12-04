<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class PriorityScoreResource extends JsonResource
{
    public function toArray($request): array
    {
        return [
            'id' => (string) $this->_id,
            'program_id' => $this->program_id ? (string) $this->program_id : null,
            'asset_id' => $this->asset_id ? (string) $this->asset_id : null,
            'total' => $this->total,
            'category' => $this->category,
            'confidence' => $this->confidence,
            'gate' => (array) ($this->gate ?? []),
            'breakdown' => (array) ($this->breakdown ?? []),
            'missing_info' => (array) ($this->missing_info ?? []),
            'increased' => (array) ($this->increased ?? []),
            'decreased' => (array) ($this->decreased ?? []),
            'weights' => (array) ($this->weights ?? []),
            'computed_at' => $this->computed_at,
            'note' => 'Research priority is NOT a vulnerability probability.',
        ];
    }
}
