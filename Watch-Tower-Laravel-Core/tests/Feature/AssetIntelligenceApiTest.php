<?php

namespace Tests\Feature;

use App\Models\Asset;
use App\Models\AssetEvent;
use App\Models\AssetRelationship;
use App\Models\DiscoveryJob;
use App\Models\Program;
use Tests\TestCase;

/**
 * Feature tests for the Asset Intelligence API.
 *
 * Validation tests run everywhere. Data-backed tests require a
 * reachable MongoDB (MONGODB_URI / config database.connections.mongodb)
 * and are skipped otherwise, mirroring how the collector owns the
 * MongoDB fixtures in CI.
 */
class AssetIntelligenceApiTest extends TestCase
{
    private bool $mongo = false;

    /** @var array<int, \MongoDB\Laravel\Eloquent\Model> */
    private array $created = [];

    protected function setUp(): void
    {
        parent::setUp();

        try {
            Asset::query()->limit(1)->get();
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

    private function makeAsset(array $overrides = []): Asset
    {
        $asset = new Asset();
        $asset->forceFill(array_merge([
            'asset_type' => 'SUBDOMAIN',
            'canonical_value' => 'phpunit-'.uniqid().'.example.com',
            'normalized_value' => 'phpunit.example.com',
            'display_value' => 'phpunit.example.com',
            'status' => 'ACTIVE',
            'scope_status' => 'UNKNOWN',
            'confidence' => 0.9,
            'providers' => ['crtsh'],
            'program_ids' => [],
            'metadata' => [],
            'first_seen' => now()->utc(),
            'last_seen' => now()->utc(),
        ], $overrides));
        $asset->save();

        return $this->remember($asset);
    }

    // ------------------------------------------------------------------
    // Validation (no database access required)
    // ------------------------------------------------------------------

    public function test_asset_index_rejects_unknown_type_filter(): void
    {
        $this->getJson('/api/v2.1/assets?type=NOT_A_TYPE')->assertStatus(422);
    }

    public function test_asset_index_rejects_unknown_scope_filter(): void
    {
        $this->getJson('/api/v2.1/assets?scope=MAYBE')->assertStatus(422);
    }

    public function test_graph_requires_asset_id(): void
    {
        $this->getJson('/api/v2.1/relationships/graph')->assertStatus(422);
    }

    public function test_graph_rejects_excessive_depth(): void
    {
        $this->getJson('/api/v2.1/relationships/graph?asset_id=abc&depth=9')->assertStatus(422);
    }

    public function test_job_creation_requires_valid_payload(): void
    {
        $this->postJson('/api/v2.1/discovery/jobs', [])->assertStatus(422);
        $this->postJson('/api/v2.1/discovery/jobs', [
            'program_id' => 'x',
            'target' => 'not a hostname',
            'providers' => ['crtsh'],
        ])->assertStatus(422);
        $this->postJson('/api/v2.1/discovery/jobs', [
            'program_id' => 'x',
            'target' => 'example.com',
            'providers' => ['dns'], // active provider: never allowed via API
        ])->assertStatus(422);
    }

    public function test_event_index_rejects_unknown_event_type(): void
    {
        $this->getJson('/api/v2.1/asset-events?event_type=NOT_AN_EVENT')->assertStatus(422);
    }

    // ------------------------------------------------------------------
    // Data-backed behaviour (requires MongoDB)
    // ------------------------------------------------------------------

    public function test_asset_listing_filtering_and_pagination(): void
    {
        $this->requireMongo();
        $asset = $this->makeAsset(['scope_status' => 'IN_SCOPE']);

        $response = $this->getJson('/api/v2.1/assets?scope=IN_SCOPE&type=SUBDOMAIN&per_page=5');
        $response->assertStatus(200)
            ->assertJsonStructure(['data', 'links', 'meta'])
            ->assertJsonFragment(['canonical_value' => $asset->canonical_value]);

        $this->getJson('/api/v2.1/assets?scope=OUT_OF_SCOPE&q='.$asset->canonical_value)
            ->assertStatus(200)
            ->assertJsonMissing(['canonical_value' => $asset->canonical_value]);
    }

    public function test_asset_detail_and_missing_asset(): void
    {
        $this->requireMongo();
        $asset = $this->makeAsset();

        $this->getJson('/api/v2.1/assets/'.$asset->id)
            ->assertStatus(200)
            ->assertJsonPath('data.id', (string) $asset->id)
            ->assertJsonPath('data.asset_type', 'SUBDOMAIN');

        $this->getJson('/api/v2.1/assets/ffffffffffffffffffffffff')->assertStatus(404);
        $this->getJson('/api/v2.1/assets/not-a-real-id')->assertStatus(404);
    }

    public function test_asset_history_returns_events(): void
    {
        $this->requireMongo();
        $asset = $this->makeAsset();
        $event = new AssetEvent();
        $event->forceFill([
            'event_type' => 'ASSET_DISCOVERED',
            'asset_id' => $asset->getKey(),
            'program_id' => null,
            'previous_value' => null,
            'new_value' => ['canonical_value' => $asset->canonical_value],
            'source' => 'crtsh',
            'confidence' => 0.9,
            'metadata' => [],
            'timestamp' => now()->utc(),
            'notification_pending' => false,
        ]);
        $event->save();
        $this->remember($event);

        $this->getJson('/api/v2.1/assets/'.$asset->id.'/history')
            ->assertStatus(200)
            ->assertJsonFragment(['event_type' => 'ASSET_DISCOVERED']);
    }

    public function test_relationship_graph_is_bounded(): void
    {
        $this->requireMongo();
        $a = $this->makeAsset();
        $b = $this->makeAsset(['asset_type' => 'IP', 'canonical_value' => '192.0.2.'.random_int(1, 254)]);

        $edge = new AssetRelationship();
        $edge->forceFill([
            'source_asset_id' => $a->getKey(),
            'target_asset_id' => $b->getKey(),
            'relationship_type' => 'RESOLVES_TO',
            'evidence' => 'phpunit',
            'provider' => 'test',
            'confidence' => 1.0,
            'status' => 'ACTIVE',
            'first_seen' => now()->utc(),
            'last_seen' => now()->utc(),
        ]);
        $edge->save();
        $this->remember($edge);

        $response = $this->getJson('/api/v2.1/relationships/graph?asset_id='.$a->id.'&depth=2');
        $response->assertStatus(200)
            ->assertJsonPath('data.root_id', (string) $a->id)
            ->assertJsonPath('data.truncated', false);
        $this->assertGreaterThanOrEqual(2, count($response->json('data.nodes')));
    }

    public function test_program_assets_and_statistics(): void
    {
        $this->requireMongo();
        $program = new Program();
        $program->forceFill([
            'source' => 'local',
            'slug' => 'phpunit-'.uniqid(),
            'program_name' => 'PHPUnit Program',
            'scopes' => ['*.example.com'],
            'outScopes' => [],
            'active' => true,
        ]);
        $program->save();
        $this->remember($program);

        $asset = $this->makeAsset(['program_ids' => [(string) $program->id]]);

        $this->getJson('/api/v2.1/programs/'.$program->id.'/assets')
            ->assertStatus(200)
            ->assertJsonFragment(['canonical_value' => $asset->canonical_value]);

        $this->getJson('/api/v2.1/programs/'.$program->id.'/assets/statistics')
            ->assertStatus(200)
            ->assertJsonPath('data.total_assets', 1);

        $this->getJson('/api/v2.1/programs/ffffffffffffffffffffffff/assets')->assertStatus(404);
    }

    public function test_discovery_job_lifecycle_and_scope_guard(): void
    {
        $this->requireMongo();
        $program = new Program();
        $program->forceFill([
            'source' => 'local',
            'slug' => 'phpunit-'.uniqid(),
            'program_name' => 'PHPUnit Jobs',
            'scopes' => ['*.jobs-example.com'],
            'outScopes' => [],
            'active' => true,
        ]);
        $program->save();
        $this->remember($program);

        // Out-of-scope target rejected.
        $this->postJson('/api/v2.1/discovery/jobs', [
            'program_id' => (string) $program->id,
            'target' => 'unrelated-domain.com',
            'providers' => ['crtsh'],
        ])->assertStatus(422);

        // Authorized root accepted; creation is idempotent.
        $payload = [
            'program_id' => (string) $program->id,
            'target' => 'jobs-example.com',
            'providers' => ['crtsh'],
        ];
        $first = $this->postJson('/api/v2.1/discovery/jobs', $payload);
        $first->assertStatus(201)->assertJsonPath('data.status', 'QUEUED');
        $jobId = $first->json('data.id');
        $this->remember(DiscoveryJob::query()->find($jobId));

        $this->postJson('/api/v2.1/discovery/jobs', $payload)
            ->assertStatus(200)
            ->assertJsonPath('data.id', $jobId);

        // Cancel, then cancelling again conflicts.
        $this->postJson('/api/v2.1/discovery/jobs/'.$jobId.'/cancel')
            ->assertStatus(200)
            ->assertJsonPath('data.status', 'CANCELLED');
        $this->postJson('/api/v2.1/discovery/jobs/'.$jobId.'/cancel')->assertStatus(409);
    }

    public function test_existing_endpoints_still_respond(): void
    {
        $this->requireMongo();
        $this->getJson('/api/v2.1/stats')->assertStatus(200);
        $this->getJson('/api/v2.1/programs')->assertStatus(200);
        $this->getJson('/api/v2.1/subdomains')->assertStatus(200);
    }
}
