<?php

namespace Tests\Feature;

use App\Models\Program;
use App\Models\ScopeChangeEvent;
use App\Models\ScopeConflict;
use App\Models\ScopeSnapshot;
use App\Support\ScopeMatcher;
use Tests\TestCase;

/**
 * Feature tests for the Scope & Change Intelligence API.
 *
 * Validation and matcher tests run everywhere. Data-backed tests
 * require a reachable MongoDB and are skipped otherwise, mirroring
 * AssetIntelligenceApiTest.
 */
class ScopeIntelligenceApiTest extends TestCase
{
    private bool $mongo = false;

    /** @var array<int, \MongoDB\Laravel\Eloquent\Model> */
    private array $created = [];

    protected function setUp(): void
    {
        parent::setUp();

        try {
            ScopeSnapshot::query()->limit(1)->get();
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

    // ------------------------------------------------------------------
    // Validation (no database access required)
    // ------------------------------------------------------------------

    public function test_scope_changes_rejects_unknown_event_type(): void
    {
        $this->getJson('/api/v2.1/scope-changes?event_type=NOT_AN_EVENT')->assertStatus(422);
    }

    public function test_scope_changes_rejects_unknown_priority(): void
    {
        $this->getJson('/api/v2.1/scope-changes?priority=URGENT')->assertStatus(422);
    }

    public function test_evaluate_requires_payload(): void
    {
        $this->postJson('/api/v2.1/scope/evaluate', [])->assertStatus(422);
        $this->postJson('/api/v2.1/scope/evaluate', [
            'program_id' => 'x',
            'asset' => 'www.example.com',
            'asset_type' => 'SPACESHIP',
        ])->assertStatus(422);
    }

    public function test_evaluate_batch_limits_size(): void
    {
        $assets = array_fill(0, 501, ['asset' => 'a.example.com']);
        $this->postJson('/api/v2.1/scope/evaluate/batch', [
            'program_id' => 'x',
            'assets' => $assets,
        ])->assertStatus(422);
    }

    public function test_conflict_resolution_requires_actor_and_resolution(): void
    {
        $this->postJson('/api/v2.1/scope-conflicts/000000000000000000000000/resolve', [])
            ->assertStatus(422);
    }

    public function test_collection_jobs_rejects_unknown_status(): void
    {
        $this->getJson('/api/v2.1/scope-collection/jobs?status=EXPLODED')->assertStatus(422);
    }

    // ------------------------------------------------------------------
    // ScopeMatcher semantics (mirror of the Python evaluator)
    // ------------------------------------------------------------------

    private function matcher(array $rules): ScopeMatcher
    {
        $normalized = [];
        foreach ($rules as $i => [$type, $inclusion, $value]) {
            $normalized[] = [
                'rule_id' => 'rule-'.$i,
                'value' => $value,
                'normalized_value' => $value,
                'rule_type' => $type,
                'inclusion' => $inclusion,
                'valid' => true,
            ];
        }

        return new ScopeMatcher($normalized, 1);
    }

    public function test_wildcard_never_matches_apex(): void
    {
        $matcher = $this->matcher([['WILDCARD_DOMAIN', 'INCLUDE', '*.example.com']]);

        $this->assertSame('UNKNOWN', $matcher->evaluate('example.com', 'DOMAIN')['scope_status']);
        $this->assertSame('IN_SCOPE', $matcher->evaluate('www.example.com', 'SUBDOMAIN')['scope_status']);
    }

    public function test_exact_never_matches_subdomains(): void
    {
        $matcher = $this->matcher([['EXACT_DOMAIN', 'INCLUDE', 'example.com']]);

        $this->assertSame('IN_SCOPE', $matcher->evaluate('example.com', 'DOMAIN')['scope_status']);
        $this->assertSame('UNKNOWN', $matcher->evaluate('www.example.com', 'SUBDOMAIN')['scope_status']);
    }

    public function test_specific_exclusion_beats_broad_inclusion(): void
    {
        $matcher = $this->matcher([
            ['WILDCARD_DOMAIN', 'INCLUDE', '*.example.com'],
            ['EXACT_DOMAIN', 'EXCLUDE', 'admin.example.com'],
        ]);

        $this->assertSame('OUT_OF_SCOPE', $matcher->evaluate('admin.example.com', 'SUBDOMAIN')['scope_status']);
        $this->assertSame('IN_SCOPE', $matcher->evaluate('app.example.com', 'SUBDOMAIN')['scope_status']);
    }

    public function test_equal_specificity_is_conflict(): void
    {
        $matcher = $this->matcher([
            ['EXACT_DOMAIN', 'INCLUDE', 'api.example.com'],
            ['EXACT_DOMAIN', 'EXCLUDE', 'api.example.com'],
        ]);

        $this->assertSame('CONFLICT', $matcher->evaluate('api.example.com', 'SUBDOMAIN')['scope_status']);
    }

    public function test_cidr_membership(): void
    {
        $matcher = $this->matcher([['CIDR_RANGE', 'INCLUDE', '192.0.2.0/24']]);

        $this->assertSame('IN_SCOPE', $matcher->evaluate('192.0.2.200', 'IP')['scope_status']);
        $this->assertSame('UNKNOWN', $matcher->evaluate('192.0.3.1', 'IP')['scope_status']);
        $this->assertTrue(ScopeMatcher::cidrContains('2001:db8::/64', '2001:db8::1'));
        $this->assertFalse(ScopeMatcher::cidrContains('2001:db8::/64', '2001:db9::1'));
    }

    public function test_url_rule_host_and_path_prefix(): void
    {
        $matcher = $this->matcher([['URL', 'INCLUDE', 'https://app.example.com:443/api']]);

        $this->assertSame('IN_SCOPE', $matcher->evaluate('https://app.example.com:443/api/v2', 'URL')['scope_status']);
        $this->assertSame('UNKNOWN', $matcher->evaluate('https://app.example.com:443/other', 'URL')['scope_status']);
        $this->assertSame('IN_SCOPE', $matcher->evaluate('app.example.com', 'SUBDOMAIN')['scope_status']);
    }

    public function test_every_result_is_explainable(): void
    {
        $matcher = $this->matcher([['WILDCARD_DOMAIN', 'INCLUDE', '*.example.com']]);
        $result = $matcher->evaluate('www.example.com', 'SUBDOMAIN');

        $this->assertNotEmpty($result['reason']);
        $this->assertSame('rule-0', $result['matching_rule']['rule_id']);
        $this->assertSame(1, $result['scope_version']);
    }

    // ------------------------------------------------------------------
    // Data-backed behaviour (requires MongoDB)
    // ------------------------------------------------------------------

    private function makeProgram(): Program
    {
        $program = new Program();
        $program->forceFill([
            'source' => 'hackerone',
            'slug' => 'phpunit-scope-'.uniqid(),
            'program_name' => 'PHPUnit Scope Program',
            'scopes' => ['*.example.com'],
            'outScopes' => [],
            'scope_details' => ['in' => [], 'out' => []],
            'active' => true,
        ]);
        $program->save();

        return $this->remember($program);
    }

    private function makeSnapshot(Program $program, int $version, array $rules): ScopeSnapshot
    {
        $snapshot = new ScopeSnapshot();
        $snapshot->forceFill([
            'program_id' => $program->id,
            'source' => $program->source,
            'slug' => $program->slug,
            'program_name' => $program->program_name,
            'version_number' => $version,
            'normalized_scope_hash' => hash('sha256', $program->slug.'|'.$version),
            'source_hash' => hash('sha256', 'raw-'.$version),
            'raw_hashes' => [],
            'raw_scope' => ['scopes' => [], 'outScopes' => [], 'scope_details' => []],
            'normalized_scope' => $rules,
            'rule_count' => count($rules),
            'collection_status' => 'SUCCESS',
            'collected_at' => now()->utc(),
            'created_at' => now()->utc(),
        ]);
        $snapshot->save();

        return $this->remember($snapshot);
    }

    private function rule(string $type, string $inclusion, string $value): array
    {
        return [
            'rule_id' => hash('sha256', $type.'|'.$inclusion.'|'.$value),
            'value' => $value,
            'normalized_value' => $value,
            'rule_type' => $type,
            'inclusion' => $inclusion,
            'category' => 'unknown',
            'originals' => [$value],
            'restrictions' => [],
            'eligibility' => [],
            'valid' => true,
        ];
    }

    public function test_current_scope_versions_and_compare(): void
    {
        $this->requireMongo();
        $program = $this->makeProgram();
        $this->makeSnapshot($program, 1, [$this->rule('EXACT_DOMAIN', 'INCLUDE', 'api.example.com')]);
        $this->makeSnapshot($program, 2, [$this->rule('WILDCARD_DOMAIN', 'INCLUDE', '*.api.example.com')]);

        $this->getJson("/api/v2.1/programs/{$program->id}/scope/current")
            ->assertOk()
            ->assertJsonPath('data.version_number', 2);

        $this->getJson("/api/v2.1/programs/{$program->id}/scope/versions")
            ->assertOk()
            ->assertJsonCount(2, 'data');

        $this->getJson("/api/v2.1/programs/{$program->id}/scope/versions/1")
            ->assertOk()
            ->assertJsonPath('data.version_number', 1);

        $compare = $this->getJson("/api/v2.1/programs/{$program->id}/scope/compare?from=1&to=2")
            ->assertOk()
            ->json('data');
        $this->assertCount(1, $compare['added']);
        $this->assertCount(1, $compare['removed']);
        $this->assertSame('*.api.example.com', $compare['added'][0]['value']);
    }

    public function test_compare_rejects_identical_versions(): void
    {
        $this->requireMongo();
        $program = $this->makeProgram();
        $this->makeSnapshot($program, 1, []);

        $this->getJson("/api/v2.1/programs/{$program->id}/scope/compare?from=1&to=1")
            ->assertStatus(422);
    }

    public function test_evaluate_endpoint_uses_latest_snapshot(): void
    {
        $this->requireMongo();
        $program = $this->makeProgram();
        $this->makeSnapshot($program, 1, [
            $this->rule('WILDCARD_DOMAIN', 'INCLUDE', '*.example.com'),
            $this->rule('EXACT_DOMAIN', 'EXCLUDE', 'admin.example.com'),
        ]);

        $this->postJson('/api/v2.1/scope/evaluate', [
            'program_id' => (string) $program->id,
            'asset' => 'admin.example.com',
            'asset_type' => 'SUBDOMAIN',
        ])->assertOk()->assertJsonPath('data.scope_status', 'OUT_OF_SCOPE');

        $this->postJson('/api/v2.1/scope/evaluate', [
            'program_id' => (string) $program->id,
            'asset' => 'example.com',
            'asset_type' => 'DOMAIN',
        ])->assertOk()->assertJsonPath('data.scope_status', 'UNKNOWN');
    }

    public function test_refresh_queues_an_audited_request_once(): void
    {
        $this->requireMongo();
        $program = $this->makeProgram();

        $first = $this->postJson("/api/v2.1/programs/{$program->id}/scope/refresh");
        $first->assertStatus(201)->assertJsonPath('data.status', 'QUEUED');
        $jobId = $first->json('data.id');
        $this->remember(\App\Models\ScopeCollectionJob::query()->find($jobId));

        // Idempotent: a second request returns the queued job.
        $this->postJson("/api/v2.1/programs/{$program->id}/scope/refresh")
            ->assertStatus(200)
            ->assertJsonPath('data.id', $jobId);
    }

    public function test_scope_changes_listing_and_show(): void
    {
        $this->requireMongo();
        $program = $this->makeProgram();

        $event = new ScopeChangeEvent();
        $event->forceFill([
            'program_id' => $program->id,
            'source' => $program->source,
            'slug' => $program->slug,
            'program_name' => $program->program_name,
            'event_type' => 'SCOPE_EXPANDED',
            'impact' => 'EXPANSION',
            'confidence' => 'HIGH',
            'priority' => 'HIGH',
            'priority_score' => 60.0,
            'priority_factors' => [['factor' => 'expansion', 'points' => 30, 'detail' => 'test']],
            'detail' => ['kind' => 'wildcard_broadened'],
            'old_version' => 1,
            'new_version' => 2,
            'notified' => false,
            'detected_at' => now()->utc(),
        ]);
        $event->save();
        $this->remember($event);

        $this->getJson('/api/v2.1/scope-changes?program='.$program->id)
            ->assertOk()
            ->assertJsonPath('data.0.event_type', 'SCOPE_EXPANDED');

        $this->getJson('/api/v2.1/scope-changes/'.$event->id)
            ->assertOk()
            ->assertJsonPath('data.priority', 'HIGH')
            ->assertJsonPath('data.old_version', 1)
            ->assertJsonPath('data.new_version', 2);

        $this->getJson('/api/v2.1/scope-changes/statistics')->assertOk();
    }

    public function test_conflict_resolution_is_audited(): void
    {
        $this->requireMongo();
        $program = $this->makeProgram();

        $conflict = new ScopeConflict();
        $conflict->forceFill([
            'program_id' => $program->id,
            'source' => $program->source,
            'slug' => $program->slug,
            'program_name' => $program->program_name,
            'rule_id' => 'phpunit-conflict-'.uniqid(),
            'value' => 'api.example.com',
            'in_rule' => ['value' => 'api.example.com'],
            'out_rule' => ['value' => 'api.example.com'],
            'resolved' => false,
            'first_seen' => now()->utc(),
            'last_seen' => now()->utc(),
        ]);
        $conflict->save();
        $this->remember($conflict);

        $this->postJson("/api/v2.1/scope-conflicts/{$conflict->id}/resolve", [
            'resolution' => 'Program owner confirmed the exclusion wins.',
            'actor' => 'phpunit',
        ])->assertOk()->assertJsonPath('data.resolved', true);

        $log = \App\Models\ScopeAuditLog::query()
            ->where('details.conflict_id', (string) $conflict->id)
            ->first();
        $this->assertNotNull($log);
        $this->remember($log);

        // Second resolution attempt is rejected.
        $this->postJson("/api/v2.1/scope-conflicts/{$conflict->id}/resolve", [
            'resolution' => 'Trying again should fail.',
            'actor' => 'phpunit',
        ])->assertStatus(409);
    }
}
