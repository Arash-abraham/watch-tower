<?php

namespace App\Http\Resources;

use Illuminate\Http\Resources\Json\JsonResource;

class AdvisoryResource extends JsonResource
{
    public function toArray($request): array
    {
        return [
            'id' => (string) $this->_id,
            'cve_id' => $this->cve_id,
            'source' => $this->source,
            'source_url' => $this->source_url,
            'product' => $this->product,
            'vendor_project' => $this->vendor_project,
            'vulnerability_name' => $this->vulnerability_name,
            'summary' => $this->summary,
            'severity' => $this->severity,
            'kev_listed' => (bool) ($this->kev_listed ?? false),
            'date_added' => $this->date_added,
            'required_action' => $this->required_action,
            'kev_known_ransomware_use' => $this->known_ransomware_use ?? null,
            'affected' => (array) ($this->affected ?? []),
            'published_at' => $this->published_at,
            'retrieved_at' => $this->retrieved_at,
            'disclaimer' => 'Advisory records describe known issues; applicability to any asset '
                . 'requires version evidence and current scope authorization. Exploitability is never asserted.',
        ];
    }
}
