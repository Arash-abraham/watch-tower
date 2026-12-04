<?php

namespace App\Support;

/**
 * Deterministic, scope-respecting review recommendations.
 * Mirrors core/intelligence/recommendations.py — keep both in sync.
 */
class IntelligenceRecommendations
{
    private const BASE = [
        'ASSET_DISCOVERY' => [
            'Review the newly observed hostname and confirm it belongs to the program.',
            'Check whether related assets are already in the inventory.',
        ],
        'SCOPE_CHANGE' => [
            'Read the current program scope rules and restrictions before anything else.',
            'Compare the previous and the new scope version in the diff viewer.',
        ],
        'DNS_CHANGE' => [
            'Compare the previous and current DNS records for the asset.',
            'Check whether the new DNS target points to known program infrastructure.',
        ],
        'CERTIFICATE_CHANGE' => [
            'Compare the previous and current certificate (issuer, SANs, validity).',
            'Check whether new SAN entries reveal hosts already known to the inventory.',
        ],
        'INFRASTRUCTURE_CHANGE' => [
            'Review the infrastructure change (IP, hosting, CDN attribution) and its evidence.',
        ],
        'ASSET_RELATIONSHIP_CHANGE' => [
            'Inspect the updated asset relationship in the graph view.',
        ],
        'TECHNOLOGY_CHANGE' => [
            'Inspect the technology change evidence (headers, HTML, scripts).',
            'Verify the detected version against the stored evidence — detection is conservative.',
        ],
        'TECHNOLOGY_EXPOSURE' => [
            'Manually verify the advisory or end-of-life match before drawing any conclusion.',
            'Treat the match as a review lead: version detection and advisory ranges are conservative.',
        ],
        'PROGRAM_CHANGE' => [
            "Review the program's current status and policy page.",
        ],
        'PROVIDER_HEALTH' => [
            'Check collector/provider health; this is observability, not an asset change.',
        ],
    ];

    private const SCOPE_NOTES = [
        'IN_SCOPE' => 'The observed scope status was IN_SCOPE at event time; re-check current scope before any authorized active assessment.',
        'OUT_OF_SCOPE' => 'The asset was OUT_OF_SCOPE at event time: passive review only — no active testing.',
        'UNKNOWN' => 'Scope status is UNKNOWN: treat as unauthorized until the scope evaluator confirms otherwise — passive review only.',
        'CONFLICT' => 'Scope rules conflict for this asset: resolve the conflict before any active work — passive review only.',
    ];

    public static function forIncident(array $incident): array
    {
        $categories = $incident['categories'] ?? [];
        if (empty($categories) && ! empty($incident['category'])) {
            $categories = [$incident['category']];
        }
        $steps = [];
        $seen = [];
        foreach ($categories as $category) {
            foreach (self::BASE[$category] ?? [] as $text) {
                if (! isset($seen[$text])) {
                    $seen[$text] = true;
                    $steps[] = ['category' => $category, 'text' => $text, 'kind' => 'passive_review'];
                }
            }
        }

        $statuses = $incident['impact']['assets']['scope_statuses_observed'] ?? [];
        $noteStatus = 'UNKNOWN';
        foreach (['OUT_OF_SCOPE', 'CONFLICT', 'UNKNOWN', 'IN_SCOPE'] as $candidate) {
            if (in_array($candidate, $statuses, true)) {
                $noteStatus = $candidate; // most restrictive note wins
                break;
            }
        }
        $steps[] = ['category' => 'SCOPE', 'text' => self::SCOPE_NOTES[$noteStatus], 'kind' => 'authorization_note'];
        $steps[] = [
            'category' => 'GENERAL',
            'text' => 'No recommendation implies a vulnerability exists; prioritize, verify evidence, and respect the program policy.',
            'kind' => 'disclaimer',
        ];

        return $steps;
    }
}
