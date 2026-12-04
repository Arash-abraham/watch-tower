<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\PrioritySettingResource;
use App\Models\PrioritySetting;
use Illuminate\Http\Request;

/**
 * Scoring weight settings (Module 06) — audited, accumulate-onto-persisted
 * semantics identical to the Python `save_weights`.
 */
class PrioritySettingsController extends Controller
{
    public function show()
    {
        return new PrioritySettingResource($this->current());
    }

    public function update(Request $request)
    {
        $data = $request->validate([
            'weights' => ['required', 'array'],
            'weights.*' => ['numeric', 'min:0', 'max:100'],
            'note' => ['nullable', 'string', 'max:300'],
        ]);
        $weights = $data['weights'];
        $unknown = array_diff(array_keys($weights), array_keys(PrioritySetting::FACTORS));
        if ($unknown !== []) {
            return response()->json(['data' => null,
                'message' => 'Unknown factor(s): ' . implode(', ', $unknown)], 422);
        }

        $previous = PrioritySetting::query()
            ->where('settings_id', PrioritySetting::SETTINGS_ID)->first();

        $base = PrioritySetting::FACTORS;
        if ($previous && is_array($previous->weights)) {
            try {
                $base = $this->validateWeights(array_merge(PrioritySetting::FACTORS, $previous->weights));
            } catch (\InvalidArgumentException) {
                $base = PrioritySetting::FACTORS;
            }
        }
        try {
            $merged = $this->validateWeights(array_merge($base, $weights));
        } catch (\InvalidArgumentException $e) {
            return response()->json(['data' => null, 'message' => $e->getMessage()], 422);
        }

        $now = now()->utc();
        $actor = $this->actor($request);
        $doc = PrioritySetting::query()->updateOrCreate(
            ['settings_id' => PrioritySetting::SETTINGS_ID],
            [
                'weights' => $merged,
                'previous_weights' => $previous?->weights,
                'updated_at' => $now,
                'updated_by' => $actor,
            ]
        );

        return response()->json(['data' => [
            'settings_id' => $doc->settings_id,
            'weights' => $merged,
            'previous_weights' => $previous?->weights,
            'updated_by' => $actor,
            'note' => 'Weights accumulate onto the persisted configuration. Audit: '
                . 'previous_weights is retained here (module-level audit trail; no separate audit '
                . 'collection exists for settings).',
        ]]);
    }

    private function current(): PrioritySetting
    {
        $doc = PrioritySetting::query()
            ->where('settings_id', PrioritySetting::SETTINGS_ID)->first();
        if ($doc === null) {
            $doc = new PrioritySetting([
                'settings_id' => PrioritySetting::SETTINGS_ID,
                'weights' => PrioritySetting::FACTORS,
                'previous_weights' => null,
                'updated_at' => null,
                'updated_by' => null,
            ]);
        }
        return $doc;
    }

    /** @param array<string, float> $weights */
    private function validateWeights(array $weights): array
    {
        $cleaned = [];
        foreach (PrioritySetting::FACTORS as $key => $default) {
            $value = $weights[$key] ?? $default;
            $value = (float) $value;
            if ($value < 0.0 || $value > 100.0) {
                throw new \InvalidArgumentException("weight for {$key} must be between 0 and 100");
            }
            $cleaned[$key] = $value;
        }
        $total = array_sum($cleaned);
        if ($total < 20.0) {
            throw new \InvalidArgumentException('total weight must be at least 20');
        }
        return $cleaned;
    }

    private function actor(Request $request): string
    {
        return substr((string) ($request->header('X-Actor-Name') ?: 'api-admin'), 0, 64);
    }
}
