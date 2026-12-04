<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Models\IntelligenceEvent;
use App\Models\IntelligenceIncident;
use Carbon\CarbonImmutable;

/** Aggregated statistics for the Smart Intelligence dashboard (Module 04). */
class IntelligenceOverviewController extends Controller
{
    public function overview()
    {
        $now = CarbonImmutable::now();
        $daySince = $now->subDay();
        $weekSince = $now->subWeek();

        $openStatuses = ['OPEN', 'ACKNOWLEDGED', 'INVESTIGATING', 'REOPENED'];

        $byPriority = [];
        foreach (IntelligenceIncident::PRIORITIES as $priority) {
            $count = IntelligenceIncident::query()
                ->whereIn('status', $openStatuses)
                ->where('priority', $priority)
                ->count();
            if ($count > 0) {
                $byPriority[$priority] = $count;
            }
        }

        $byCategory = [];
        foreach (IntelligenceEvent::CATEGORIES as $category) {
            $count = IntelligenceEvent::query()
                ->where('event_category', $category)
                ->where('occurred_at', '>=', $weekSince)
                ->where('noise', '!=', true)
                ->count();
            if ($count > 0) {
                $byCategory[$category] = $count;
            }
        }

        $recent = IntelligenceIncident::query()
            ->whereIn('status', $openStatuses)
            ->orderByDesc('priority_score')
            ->limit(8)
            ->get()
            ->map(fn ($incident) => [
                'id' => (string) $incident->id,
                'title' => $incident->title,
                'category' => $incident->category,
                'priority' => $incident->priority,
                'priority_score' => (float) $incident->priority_score,
                'status' => $incident->status,
                'event_count' => (int) ($incident->event_count ?? 0),
                'last_seen' => optional($incident->last_seen)->toIso8601String(),
            ]);

        return response()->json([
            'data' => [
                'events_total' => IntelligenceEvent::query()->count(),
                'events_24h' => IntelligenceEvent::query()
                    ->where('occurred_at', '>=', $daySince)->count(),
                'noise_filtered' => IntelligenceEvent::query()
                    ->where('noise', true)->count(),
                'dead_letters' => IntelligenceEvent::query()
                    ->where('processing_status', 'DEAD_LETTER')->count(),
                'incidents_total' => IntelligenceIncident::query()->count(),
                'incidents_open' => IntelligenceIncident::query()
                    ->whereIn('status', $openStatuses)->count(),
                'incidents_critical' => IntelligenceIncident::query()
                    ->whereIn('status', $openStatuses)
                    ->where('priority', 'CRITICAL')->count(),
                'incidents_high' => IntelligenceIncident::query()
                    ->whereIn('status', $openStatuses)
                    ->where('priority', 'HIGH')->count(),
                'open_by_priority' => $byPriority,
                'events_7d_by_category' => $byCategory,
                'recent_incidents' => $recent,
            ],
        ]);
    }

    public function statistics()
    {
        $byStatus = [];
        foreach (IntelligenceIncident::STATUSES as $status) {
            $count = IntelligenceIncident::query()->where('status', $status)->count();
            if ($count > 0) {
                $byStatus[$status] = $count;
            }
        }

        $bySource = [];
        foreach (IntelligenceEvent::SOURCE_MODULES as $module) {
            $count = IntelligenceEvent::query()->where('source_module', $module)->count();
            if ($count > 0) {
                $bySource[$module] = $count;
            }
        }

        return response()->json([
            'data' => [
                'events_total' => IntelligenceEvent::query()->count(),
                'events_by_source_module' => $bySource,
                'incidents_by_status' => $byStatus,
            ],
        ]);
    }
}
