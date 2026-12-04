<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class PrioritySettingResource extends JsonResource
{
    public function toArray($request): array
    {
        return [
            'settings_id' => $this->settings_id,
            'weights' => (array) ($this->weights ?? []),
            'previous_weights' => $this->previous_weights !== null ? (array) $this->previous_weights : null,
            'updated_at' => $this->updated_at,
            'updated_by' => $this->updated_by,
            'note' => 'Weights are relative; totals are reported on a 0-100 scale. '
                . 'Changing weights is audited here in-place (previous_weights + updated_by).',
        ];
    }
}
