<?php

namespace Tests\Feature;

use App\Models\IntelligenceEvent;
use App\Models\IntelligenceIncident;
use Carbon\CarbonImmutable;
use Tests\TestCase;

/**
 * Feature tests for the Smart Intelligence API (Module 04).
 *
 * Validation tests run everywhere. Data-backed tests require a
 * reachable MongoDB and are skipped otherwise, mirroring
 * ScopeIntelligenceApiTest.
 */
class SmartIntelligenceApiTest extends TestCase
{
    private bool $mongo = false;

    /** @var array<int, \MongoDB\Laravel\Eloquent\Model> */
    private array $created = [];

    protected function setUp(): void
    {
        parent::setUp();

        try {
            IntelligenceIncident::query()->limit(1)->get();
            $this->mongo = true;
        } catch (\Throwable) {
            $this->mongo = false;
        }
    }

    protected function tearDown(): void
    {
        foreach ($this->created as $model) {
            try {
                $model->delete();
            } catch (\Throwable) {
                // best effort cleanup
            }
        }
        $this->created = [];

        parent::tearDown();
    }

    private function remember($model)
    {
        $this->created[] = $model;

        return $model;
    }

    private function makeIncident(array $overrides = []): IntelligenceIncident
    {
        $now = CarbonImmutable::now();
        $incident = new IntelligenceIncident;
        foreach (array_merge([
            'title' => 'Multi Signal Change: api.example.com',
            'summary' => '2 correlated event(s).',
            'category' => 'MULTI_SIGNAL_CHANGE',
            'categories' => ['ASSET_DISCOVERY', 'TECHNOLOGY_CHANGE'],
            'correlation_key' => 'asset:test-'.uniqid(),
            'correlation_evidence' => [['dimension' => 'asset', 'detail' => 'shared asset']],
            'program_id' => null,
            'primary_asset_id' => null,
            'related_asset_ids' => [],
            'related_event_ids' => [],
            'event_count' => 2,
            'status' => 'OPEN',
            'status_history' => [['status' => 'OPEN', 'actor' => 'engine', 'note' => null, 'at' => $now]],
            'assigned_to' => null,
            'notes' => [],
            'tags' => [],
            'impact' => ['assets' => ['scope_statuses_observed' => ['UNKNOWN']]],
            'priority' => 'HIGH',
            'priority_score' => 61.5,
            'score_explanation' => [
                'score' => 61.5, 'priority' => 'HIGH',
                'factors' => [['factor' => 'scope_expansion', 'weight' => 20, 'points' => 10.0]],
                'model_version' => 'intel-scoring-1.0',
            ],
            'confidence' => 0.8,
            'notified' => false,
            'first_seen' => $now,
            'last_seen' => $now,
            'created_at' => $now,
            'updated_at' => $now,
        ], $overrides) as $key => $value) {
            $incident->{$key} = $value;
        }
        $incident->save();

        return $this->remember($incident);
    }

    // -- validation (always runs) ---------------------------------------

    public function test_events_rejects_bad_category(): void
    {
        $this->getJson('/api/v2.1/intelligence/events?event_category=NOPE')
            ->assertStatus(422);
    }

    public function test_incidents_rejects_bad_status(): void
    {
        $this->getJson('/api/v2.1/intelligence/incidents?status=NOPE')
            ->assertStatus(422);
    }

    public function test_feedback_requires_valid_type(): void
    {
        $this->postJson('/api/v2.1/intelligence/incidents/000000000000000000000000/feedback',
            ['feedback_type' => 'MEH'])->assertStatus(422);
    }

    public function test_scoring_model_is_public_and_explainable(): void
    {
        $response = $this->getJson('/api/v2.1/intelligence/scoring-model')
            ->assertOk()
            ->json('data');
        $this->assertSame('intel-scoring-1.0', $response['model_version']);
        $this->assertCount(8, $response['factors']);
        $this->assertStringContainsString('not exploitability',
            strtolower(implode(' ', $response['principles'])));
    }

    // -- data-backed (requires MongoDB) ----------------------------------

    public function test_overview_and_statistics(): void
    {
        if (! $this->mongo) {
            $this->markTestSkipped('MongoDB not available.');
        }
        $this->makeIncident();
        $data = $this->getJson('/api/v2.1/intelligence/overview')->assertOk()->json('data');
        $this->assertGreaterThanOrEqual(1, $data['incidents_open']);
        $this->getJson('/api/v2.1/intelligence/statistics')->assertOk();
    }

    public function test_incident_lifecycle_with_audit(): void
    {
        if (! $this->mongo) {
            $this->markTestSkipped('MongoDB not available.');
        }
        $incident = $this->makeIncident();
        $id = (string) $incident->id;

        $this->postJson("/api/v2.1/intelligence/incidents/{$id}/acknowledge",
            ['actor' => 'alice'])->assertOk()->assertJsonPath('data.status', 'ACKNOWLEDGED');
        $this->postJson("/api/v2.1/intelligence/incidents/{$id}/assign",
            ['assignee' => 'bob', 'actor' => 'alice'])
            ->assertOk()->assertJsonPath('data.assigned_to', 'bob');
        $this->postJson("/api/v2.1/intelligence/incidents/{$id}/resolve",
            ['actor' => 'bob'])->assertOk()->assertJsonPath('data.status', 'RESOLVED');
        // invalid transition: resolve again -> 409
        $this->postJson("/api/v2.1/intelligence/incidents/{$id}/resolve")
            ->assertStatus(409);

        $history = $this->getJson("/api/v2.1/intelligence/incidents/{$id}/history")
            ->assertOk()->json('data');
        $this->assertGreaterThanOrEqual(3, count($history['status_history']));
        $this->assertNotEmpty($history['audit_log']);
    }

    public function test_recommendations_respect_unknown_scope(): void
    {
        if (! $this->mongo) {
            $this->markTestSkipped('MongoDB not available.');
        }
        $incident = $this->makeIncident();
        $response = $this->getJson('/api/v2.1/intelligence/incidents/'
            .$incident->id.'/recommendations')->assertOk()->json();
        $texts = implode(' ', array_column($response['data'], 'text'));
        $this->assertStringContainsString('passive review only', $texts);
        $this->assertStringContainsString('NOT', $response['meta']['disclaimer']);
    }

    public function test_feedback_stored(): void
    {
        if (! $this->mongo) {
            $this->markTestSkipped('MongoDB not available.');
        }
        $incident = $this->makeIncident();
        $this->postJson('/api/v2.1/intelligence/incidents/'.$incident->id.'/feedback', [
            'feedback_type' => 'NOT_USEFUL', 'user_id' => 'tester', 'comment' => 'noisy',
        ])->assertStatus(201)->assertJsonPath('data.feedback_type', 'NOT_USEFUL');
    }

    public function test_events_feed_filters(): void
    {
        if (! $this->mongo) {
            $this->markTestSkipped('MongoDB not available.');
        }
        $now = CarbonImmutable::now();
        $event = new IntelligenceEvent;
        $event->event_type = 'ASSET_DISCOVERED';
        $event->event_category = 'ASSET_DISCOVERY';
        $event->source_module = 'asset_intelligence';
        $event->source_collection = 'asset_events';
        $event->source_id = 'feature-test-'.uniqid();
        $event->confidence = 0.8;
        $event->noise = false;
        $event->occurrences = 1;
        $event->processing_status = 'NORMALIZED';
        $event->occurred_at = $now;
        $event->last_occurred_at = $now;
        $event->ingested_at = $now;
        $event->save();
        $this->remember($event);

        $rows = $this->getJson('/api/v2.1/intelligence/events?event_category=ASSET_DISCOVERY&per_page=5')
            ->assertOk()->json('data');
        $this->assertNotEmpty($rows);
        $this->getJson('/api/v2.1/intelligence/events/statistics')->assertOk();
    }

    public function test_manual_incident_creation(): void
    {
        if (! $this->mongo) {
            $this->markTestSkipped('MongoDB not available.');
        }
        $response = $this->postJson('/api/v2.1/intelligence/incidents', [
            'title' => 'Manual check of edge infrastructure',
            'category' => 'INFRASTRUCTURE_CHANGE',
            'actor' => 'alice',
        ])->assertStatus(201)->json('data');
        $this->assertSame('OPEN', $response['status']);
        $this->assertContains('manual', $response['tags']);
        $incident = IntelligenceIncident::query()->find($response['id']);
        $this->assertNotNull($incident);
        $this->remember($incident);
    }

    public function test_preferences_roundtrip(): void
    {
        if (! $this->mongo) {
            $this->markTestSkipped('MongoDB not available.');
        }
        $this->patchJson('/api/v2.1/intelligence/preferences', [
            'user_id' => 'pref-tester', 'min_priority' => 'HIGH',
            'digest_frequency' => 'daily',
        ])->assertOk()->assertJsonPath('data.min_priority', 'HIGH');
        $this->getJson('/api/v2.1/intelligence/preferences?user_id=pref-tester')
            ->assertOk()->assertJsonPath('data.digest_frequency', 'daily');
    }
}
