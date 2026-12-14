<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class WorkflowDefinitionResource extends JsonResource
{
    public function toArray($request): array
    {
        return [
            'id' => (string) $this->_id,
            'key' => $this->key,
            'builtin_key' => $this->builtin_key,
            'name' => $this->name,
            'description' => $this->description,
            'version' => $this->version,
            'enabled' => (bool) $this->enabled,
            'trigger' => $this->trigger,
            'target_selection' => $this->target_selection ?? ['policy' => 'program_in_scope'],
            'steps' => $this->steps ?? [],
            'execution_policy' => $this->execution_policy ?? new \stdClass(),
            'notifications' => $this->notifications ?? new \stdClass(),
            'tags' => $this->tags ?? [],
            'created_at' => $this->created_at,
            'updated_at' => $this->updated_at,
            'created_by' => $this->created_by,
        ];
    }
}
