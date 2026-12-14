<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Models\IntelligenceIncident;
use App\Models\IntelligencePreference;
use Carbon\CarbonImmutable;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/**
 * Per-user intelligence preferences (Module 04): priority floor,
 * digest frequency and reversible feed mutes created by feedback.
 */
class IntelligencePreferencesController extends Controller
{
    public function show(Request $request)
    {
        $userId = (string) $request->query('user_id', 'api');
        $doc = IntelligencePreference::query()->where('user_id', $userId)->first();

        return response()->json([
            'data' => [
                'user_id' => $userId,
                'min_priority' => $doc->min_priority ?? null,
                'digest_frequency' => $doc->digest_frequency ?? null,
                'mutes' => $doc->mutes ?? (object) [],
                'updated_at' => optional($doc?->updated_at)->toIso8601String(),
            ],
        ]);
    }

    public function update(Request $request)
    {
        $payload = $request->validate([
            'user_id' => ['nullable', 'string', 'max:64'],
            'min_priority' => ['nullable', Rule::in(IntelligenceIncident::PRIORITIES)],
            'digest_frequency' => ['nullable', Rule::in(['daily', 'weekly', 'off'])],
            'clear_mutes' => ['nullable', 'array', 'max:50'],
            'clear_mutes.*' => ['string', 'max:128'],
        ]);
        $userId = $payload['user_id'] ?? 'api';
        $now = CarbonImmutable::now();

        $doc = IntelligencePreference::query()->where('user_id', $userId)->first();
        if ($doc === null) {
            $doc = new IntelligencePreference;
            $doc->user_id = $userId;
            $doc->mutes = [];
        }
        if (array_key_exists('min_priority', $payload)) {
            $doc->min_priority = $payload['min_priority'];
        }
        if (array_key_exists('digest_frequency', $payload)) {
            $doc->digest_frequency = $payload['digest_frequency'];
        }
        $mutes = (array) ($doc->mutes ?? []);
        foreach ($payload['clear_mutes'] ?? [] as $key) {
            unset($mutes[$key]);
        }
        $doc->mutes = $mutes;
        $doc->updated_at = $now;
        $doc->save();

        return $this->show(new Request(['user_id' => $userId]));
    }
}
