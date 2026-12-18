<?php

namespace Tests\Feature;

use App\Models\Asset;
use App\Models\FingerprintJob;
use App\Models\Program;
use App\Models\TechnologyAdvisory;
use App\Models\TechnologyCatalogEntry;
use App\Models\TechnologyEvent;
use App\Models\TechnologyObservation;
use Tests\TestCase;

/**
 * Feature tests for the Technology Intelligence API.
 *
 * Validation tests run everywhere. Data-backed tests require a
 * reachable MongoDB and are skipped otherwise, mirroring
 * ScopeIntelligenceApiTest.
 */
class TechnologyIntelligenceApiTest extends TestCase
{
    private bool $mongo = false;

    /** @var array<int, \MongoDB\Laravel\Eloquent\Model> */
    private array $created = [];

    protected function setUp(): void
    {
        parent::setUp();

        try {
            TechnologyObservation::query()->limit(1)->get();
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

    protected function requireMongo(): void
    {
        if (! $this->mongo) {
            $this->markTestSkipped('MongoDB is not reachable in this environment.');
        }
    }

    // --- validation (always runs) --------------------------------------

    public function test_observation_filters_are_validated(): void
    {
        $this->requireMongo();
        $this->getJson('/api/v2.1/technologies/observations?category=NOPE')
            ->assertStatus(422);
        $this->getJson('/api/v2.1/technologies/observations?status=NOPE')
            ->assertStatus(422);
        $this->getJson('/api/v2.1/technologies/observations?label=VULNERABLE')
            ->assertStatus(422);
    }

    public function test_event_filters_are_validated(): void
    {
        $this->requireMongo();
        $this->getJson('/api/v2.1/technology-events?event_type=TECHNOLOGY_EXPLODED')
            ->assertStatus(422);
    }

    public function test_job_filters_are_validated(): void
    {
        $this->requireMongo();
        $this->getJson('/api/v2.1/fingerprinting/jobs?status=NOPE')
            ->assertStatus(422);
    }

    // --- data-backed -----------------------------------------------------

    public function test_catalog_and_detail_and_advisories(): void
    {
        $this->requireMongo();

        $entry = $this->remember(TechnologyCatalogEntry::query()->create([
            'name' => 'testtech-m03', 'display_name' => 'TestTech',
            'category' => 'WEB_SERVER', 'versions_seen' => ['1.0.0'],
        ]));
        $this->remember(TechnologyAdvisory::query()->create([
            'source' => 'osv', 'advisory_id' => 'TEST-M03-1',
            'technology' => 'testtech-m03', 'summary' => 'test advisory',
            'affected' => [['introduced' => '0.1', 'fixed' => '1.1']],
            'url' => 'https://osv.dev/vulnerability/TEST-M03-1',
            'fetched_at' => now()->utc(),
        ]));

        $this->getJson('/api/v2.1/technologies/catalog?q=testtech-m03')
            ->assertOk()
            ->assertJsonPath('data.0.name', 'testtech-m03');

        $this->getJson('/api/v2.1/technologies/testtech-m03')
            ->assertOk()
            ->assertJsonPath('data.category', 'WEB_SERVER');

        $this->getJson('/api/v2.1/technologies/testtech-m03/advisories')
            ->assertOk()
            ->assertJsonPath('data.0.advisory_id', 'TEST-M03-1');
    }

    public function test_statistics_and_categories_endpoints(): void
    {
        $this->requireMongo();

        $this->getJson('/api/v2.1/technologies/statistics')
            ->assertOk()
            ->assertJsonStructure(['data' => ['catalog_total', 'observations_total',
                'by_category', 'by_status', 'top_technologies']]);

        $this->getJson('/api/v2.1/technologies/categories')
            ->assertOk()
            ->assertJsonCount(12, 'data');
    }

    public function test_asset_technology_endpoints_and_fingerprint_job(): void
    {
        $this->requireMongo();

        $program = $this->remember(Program::query()->create([
            'source' => 'hackerone', 'slug' => 'm03-test', 'program_name' => 'M03 Test',
            'scopes' => ['*.m03test.example'], 'outScopes' => [], 'active' => true,
        ]));
        $asset = $this->remember(Asset::query()->create([
            'asset_type' => 'SUBDOMAIN', 'canonical_value' => 'shop.m03test.example',
            'display_value' => 'shop.m03test.example', 'status' => 'ACTIVE',
            'program_ids' => [$program->getRawOriginal('_id') ?? $program->id],
        ]));
        $this->remember(TechnologyObservation::query()->create([
            'asset_id' => $asset->getRawOriginal('_id') ?? $asset->id,
            'hostname' => 'shop.m03test.example', 'technology' => 'nginx',
            'display_name' => 'nginx', 'category' => 'WEB_SERVER',
            'version' => '1.24.0', 'version_precision' => 'EXACT',
            'confidence' => 0.9, 'status' => 'ACTIVE',
            'exposure' => ['labels' => ['OUTDATED_TECHNOLOGY'], 'matches' => [],
                'notes' => [], 'disclaimer' => 'not confirmed'],
            'first_seen' => now()->utc(), 'last_seen' => now()->utc(),
        ]));

        $assetId = (string) $asset->id;

        $this->getJson("/api/v2.1/assets/{$assetId}/technology-observations")
            ->assertOk()
            ->assertJsonPath('data.0.technology', 'nginx');

        $this->getJson("/api/v2.1/assets/{$assetId}/technology-exposure")
            ->assertOk()
            ->assertJsonPath('data.0.exposure.labels.0', 'OUTDATED_TECHNOLOGY')
            ->assertJsonPath('meta.disclaimer', fn ($value) => str_contains($value, 'NOT confirmed'));

        $first = $this->postJson("/api/v2.1/assets/{$assetId}/fingerprint", []);
        $first->assertStatus(201)->assertJsonPath('data.status', 'QUEUED');
        $jobId = $first->json('data.id');
        $this->remember(FingerprintJob::query()->findOrFail($jobId));

        // idempotent: second request returns the queued job
        $this->postJson("/api/v2.1/assets/{$assetId}/fingerprint", [])
            ->assertStatus(200)
            ->assertJsonPath('data.id', $jobId);

        // cancel it through the jobs API
        $this->postJson("/api/v2.1/fingerprinting/jobs/{$jobId}/cancel")
            ->assertOk()
            ->assertJsonPath('data.status', 'CANCELLED');

        // cancelling again conflicts
        $this->postJson("/api/v2.1/fingerprinting/jobs/{$jobId}/cancel")
            ->assertStatus(409);
    }

    public function test_events_endpoint(): void
    {
        $this->requireMongo();

        $this->remember(TechnologyEvent::query()->create([
            'event_type' => 'TECHNOLOGY_VERSION_CHANGED', 'technology' => 'nginx-m03',
            'hostname' => 'shop.m03test.example', 'priority' => 'HIGH',
            'old' => ['version' => '1.24.0'], 'new' => ['version' => '1.25.1'],
            'notified' => false, 'created_at' => now()->utc(),
        ]));

        $this->getJson('/api/v2.1/technology-events?technology=nginx-m03')
            ->assertOk()
            ->assertJsonPath('data.0.event_type', 'TECHNOLOGY_VERSION_CHANGED');
    }

    public function test_program_fingerprint_requires_existing_program(): void
    {
        $this->requireMongo();

        $this->postJson('/api/v2.1/programs/000000000000000000000000/fingerprint', [])
            ->assertStatus(404);
    }
}
