<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Models\IntelligenceScore;

/**
 * Scoring model transparency (Module 04). The definitions mirror
 * core/intelligence/priority.py — scores are computed by the Python
 * engine; this endpoint explains them.
 */
class IntelligenceScoringController extends Controller
{
    private const MODEL_VERSION = 'intel-scoring-1.0';

    private const FACTORS = [
        ['factor' => 'scope_expansion', 'default_weight' => 20,
            'definition' => 'Scope expansion events (Module 02 impact=EXPANSION) in the incident.'],
        ['factor' => 'new_asset_significance', 'default_weight' => 15,
            'definition' => 'New/rediscovered assets, weighted by scope status at observation (IN_SCOPE 1.0, UNKNOWN/CONFLICT 0.4 — caution, OUT_OF_SCOPE 0.1).'],
        ['factor' => 'technology_change', 'default_weight' => 15,
            'definition' => 'Technology changes; version/category/first-seen changes count fully, others at half weight.'],
        ['factor' => 'advisory_relevance', 'default_weight' => 15,
            'definition' => 'Advisory / end-of-life review signals — leads, never confirmed vulnerabilities.'],
        ['factor' => 'infrastructure_change', 'default_weight' => 10,
            'definition' => 'DNS, IP, certificate and relationship changes (saturates at 3 events).'],
        ['factor' => 'affected_assets', 'default_weight' => 10,
            'definition' => 'Unique affected assets, counted once each (saturates at 10).'],
        ['factor' => 'observation_confidence', 'default_weight' => 10,
            'definition' => 'Mean confidence of the unique events; missing evidence contributes zero.'],
        ['factor' => 'program_context', 'default_weight' => 5,
            'definition' => 'Events attributed to a known program.'],
    ];

    public function model()
    {
        return response()->json([
            'data' => [
                'model_version' => self::MODEL_VERSION,
                'score_range' => [0, 100],
                'priority_bands' => [
                    'CRITICAL' => '>= 80', 'HIGH' => '>= 60',
                    'MEDIUM' => '>= 40', 'LOW' => '>= 20', 'INFO' => '< 20',
                ],
                'factors' => self::FACTORS,
                'principles' => [
                    'Duplicate occurrences never inflate the score (unique events only).',
                    'Missing evidence contributes zero, never a boost.',
                    'UNKNOWN scope is treated with caution, never promoted.',
                    'A score ranks investigation priority — it is not exploitability and never grants authorization.',
                ],
            ],
        ]);
    }

    public function rules()
    {
        $recent = IntelligenceScore::query()
            ->orderByDesc('calculated_at')
            ->limit(25)
            ->get()
            ->map(fn ($score) => [
                'incident_id' => $score->incident_id ? (string) $score->incident_id : null,
                'score' => (float) $score->score,
                'priority' => $score->priority,
                'model_version' => $score->model_version,
                'weights' => $score->weights ?? [],
                'factors' => $score->factors ?? [],
                'calculated_at' => optional($score->calculated_at)->toIso8601String(),
            ]);

        return response()->json([
            'data' => [
                'model_version' => self::MODEL_VERSION,
                'configurable_via' => 'INTEL_WEIGHT_* environment variables (Python collector)',
                'recent_calculations' => $recent,
            ],
        ]);
    }
}
