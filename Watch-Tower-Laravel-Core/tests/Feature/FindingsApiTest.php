<?php

namespace Tests\Feature;

use App\Models\Finding;
use App\Models\FindingRecommendation;
use App\Models\Program;
use App\Models\ProgramAccessGrant;
use App\Models\ScopeSnapshot;
use App\Models\User;
use Tests\TestCase;

/**
 * End-to-end authorization and lifecycle tests for the Module 7 findings API.
 *
 * Everything data-backed requires MongoDB; with WATCHTOWER_REQUIRE_MONGO=1
 * (the security CI job) an unreachable server fails instead of skipping.
 */
class FindingsApiTest extends TestCase
{
    private ?User $researcher = null;
    private ?User $viewer = null;
    private ?User $outsider = null;
    private ?string $researcherToken = null;
    private ?string $viewerToken = null;
    private ?string $outsiderToken = null;
    private ?string $programA = null;
    private ?string $programB = null;

    /** @var array<int, mixed> */
    private array $cleanup = [];

    protected function setUp(): void
    {
        parent::setUp();
        $this->requireMongo();

        $nonce = bin2hex(random_bytes(5));

        $this->researcher = $this->makeUser('researcher-'.$nonce.'@example.com');
        $this->viewer = $this->makeUser('viewer-'.$nonce.'@example.com');
        $this->outsider = $this->makeUser('outsider-'.$nonce.'@example.com');
        $this->researcherToken = $this->researcher->createToken('api', ['api'])->plainTextToken;
        $this->viewerToken = $this->viewer->createToken('api', ['api'])->plainTextToken;
        $this->outsiderToken = $this->outsider->createToken('api', ['api'])->plainTextToken;

        $this->programA = $this->makeProgram('a-'.$nonce, 'https://example.com/');
        $this->programB = $this->makeProgram('b-'.$nonce, 'https://other.example/');
        $this->makeSnapshot($this->programA, 'https://example.com/');
        $this->makeSnapshot($this->programB, 'https://other.example/');

        $this->grant($this->researcher, $this->programA, 'researcher');
        $this->grant($this->viewer, $this->programA, 'viewer');
    }

    protected function tearDown(): void
    {
        foreach (array_reverse($this->cleanup) as $item) {
            try {
                $item->delete();
            } catch (\Throwable) {
                // best effort
            }
        }
        $this->cleanup = [];
        $this->researcher = $this->viewer = $this->outsider = null;

        parent::tearDown();
    }

    // ------------------------------------------------------------------
    // Access control
    // ------------------------------------------------------------------

    public function test_guest_and_outsider_are_rejected(): void
    {
        $this->getJson('/api/v2.1/findings')->assertUnauthorized();
        $this->getJson('/api/v2.1/findings/0123456789abcdef01234567')->assertUnauthorized();

        // Authenticated but no grants at all.
        $this->withToken($this->outsiderToken)->getJson('/api/v2.1/findings')->assertForbidden();
        $this->withToken($this->outsiderToken)->getJson('/api/v2.1/findings/0123456789abcdef01234567')->assertNotFound();
    }

    public function test_viewer_can_read_but_not_write(): void
    {
        $findingId = $this->ingest($this->researcherToken, 'https://example.com/viewer-test');

        $this->withToken($this->viewerToken)->getJson('/api/v2.1/findings')->assertOk();
        $this->withToken($this->viewerToken)->getJson('/api/v2.1/findings/'.$findingId)->assertOk();

        $this->withToken($this->viewerToken)->postJson('/api/v2.1/findings', [
            'program_id' => $this->programA,
            'endpoint' => 'https://example.com/nope',
            'title' => 'viewer ingest',
        ])->assertForbidden();

        $this->withToken($this->viewerToken)->postJson("/api/v2.1/findings/{$findingId}/transition", [
            'to_status' => 'NEEDS_TRIAGE', 'reason' => 'viewer should not',
        ])->assertForbidden();

        $this->withToken($this->viewerToken)->postJson("/api/v2.1/findings/{$findingId}/evidence", [
            'type' => 'status_code', 'content' => ['status_code' => 200],
        ])->assertForbidden();

        $this->withToken($this->viewerToken)->getJson("/api/v2.1/findings/{$findingId}/notes")->assertForbidden();
        $this->withToken($this->viewerToken)->postJson("/api/v2.1/findings/{$findingId}/notes", [
            'note' => 'hello',
        ])->assertForbidden();
    }

    public function test_cross_program_isolation(): void
    {
        // A finding inside program B, created through its own researcher.
        $otherResearcher = $this->makeUser('other-'.bin2hex(random_bytes(4)).'@example.com');
        $otherToken = $otherResearcher->createToken('api', ['api'])->plainTextToken;
        $this->grant($otherResearcher, $this->programB, 'researcher');

        $findingId = $this->ingest($otherToken, 'https://other.example/secret', 'program-b-only', 'Program B finding', $this->programB);

        // Researcher on A cannot see it, filter to it, or act on it.
        $this->withToken($this->researcherToken)->getJson('/api/v2.1/findings/'.$findingId)->assertNotFound();
        $this->withToken($this->researcherToken)->getJson('/api/v2.1/findings?program='.$this->programB)->assertNotFound();
        $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/transition", [
            'to_status' => 'NEEDS_TRIAGE', 'reason' => 'cross program',
        ])->assertNotFound();
        $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/merge", [
            'target_id' => $findingId, 'reason' => 'cross program',
        ])->assertNotFound();

        // And the list for A never contains B's finding.
        $listed = $this->withToken($this->this_researcher_token())->getJson('/api/v2.1/findings?per_page=100');
        $ids = array_column($listed->json('data'), 'id');
        $this->assertNotContains($findingId, $ids);
    }

    // ------------------------------------------------------------------
    // Ingest: scope, idempotency, normalization
    // ------------------------------------------------------------------

    public function test_manual_ingest_is_scope_gated_and_idempotent(): void
    {
        $payload = [
            'program_id' => $this->programA,
            'endpoint' => 'https://example.com/api?token=secret-should-not-store',
            'title' => 'Open admin panel',
            'category' => 'ACCESS_CONTROL',
            'source_id' => 'manual-test-1',
        ];

        $first = $this->withToken($this->researcherToken)
            ->postJson('/api/v2.1/findings', $payload)->assertCreated();
        $findingId = $first->json('data.id');
        $this->assertNotEmpty($findingId);

        // Same source_id is idempotent and returns the same finding.
        $second = $this->withToken($this->researcherToken)
            ->postJson('/api/v2.1/findings', $payload)->assertOk();
        $this->assertSame($findingId, $second->json('data.id'));

        $doc = Finding::query()->whereIn('_id', \App\Support\Mongo::idVariants($findingId))->first();
        $this->assertSame('https://example.com/api', $doc->endpoint, 'query string must not be stored');
        $this->assertSame('NEW', $doc->status);

        // Out-of-scope and non-HTTP endpoints fail closed.
        $this->withToken($this->researcherToken)->postJson('/api/v2.1/findings', [
            'program_id' => $this->programA,
            'endpoint' => 'https://evil.example.org/api',
            'title' => 'out of scope',
        ])->assertStatus(422);

        $this->withToken($this->researcherToken)->postJson('/api/v2.1/findings', [
            'program_id' => $this->programA,
            'endpoint' => 'ftp://example.com/api',
            'title' => 'bad scheme',
        ])->assertStatus(422);
    }

    public function test_list_filters_and_search(): void
    {
        $this->ingest($this->researcherToken, 'https://example.com/search-one', 'needle-finding');

        $ok = $this->withToken($this->researcherToken)->getJson('/api/v2.1/findings?q=needle-finding')->assertOk();
        $this->assertNotEmpty($ok->json('data'));

        $none = $this->withToken($this->researcherToken)->getJson('/api/v2.1/findings?q=no-such-title-xyz')->assertOk();
        $this->assertSame([], $none->json('data'));

        $this->withToken($this->researcherToken)->getJson('/api/v2.1/findings?severity=BOGUS')->assertStatus(422);
    }

    // ------------------------------------------------------------------
    // Lifecycle gates
    // ------------------------------------------------------------------

    public function test_lifecycle_requires_evidence_and_report_for_confirmation_states(): void
    {
        $findingId = $this->ingest($this->researcherToken, 'https://example.com/lifecycle');

        // Invalid jump straight to VALIDATED is rejected by the table AND the gate.
        $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/transition", [
            'to_status' => 'VALIDATED', 'reason' => 'shortcut attempt',
        ])->assertStatus(422);

        $this->transition($findingId, 'NEEDS_TRIAGE', 'triaging');
        $this->transition($findingId, 'UNDER_REVIEW', 'reviewing');

        // VALIDATED without evidence fails closed.
        $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/transition", [
            'to_status' => 'VALIDATED', 'reason' => 'no evidence yet',
        ])->assertStatus(422);

        $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/evidence", [
            'type' => 'status_code',
            'content' => ['status_code' => 200],
            'summary' => 'admin panel reachable',
        ])->assertCreated();

        $this->transition($findingId, 'VALIDATED', 'evidence reviewed');

        // REPORT_READY needs a complete, researcher-verified report.
        $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/transition", [
            'to_status' => 'REPORT_READY', 'reason' => 'no report yet',
        ])->assertStatus(422);

        $report = $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/reports", [
            'fields' => ['title' => 'Open admin panel'],
            'reproduction_verified' => false,
        ])->assertCreated();

        $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/transition", [
            'to_status' => 'REPORT_READY', 'reason' => 'incomplete report',
        ])->assertStatus(422);

        $reportId = $report->json('data.id');
        $this->withToken($this->researcherToken)->patchJson('/api/v2.1/reports/'.$reportId, [
            'version' => 1,
            'fields' => [
                'title' => 'Open admin panel',
                'summary' => 'Unauthenticated access to /admin.',
                'description' => 'The admin panel loads without a session.',
                'reproduction_steps' => '1. Visit https://example.com/admin',
                'expected_behavior' => 'Redirect to login.',
                'actual_behavior' => 'Dashboard rendered.',
                'impact' => 'Full administrative access.',
            ],
            'reproduction_verified' => true,
        ])->assertCreated();

        $this->transition($findingId, 'REPORT_READY', 'report complete, scope verified');
        $this->transition($findingId, 'SUBMITTED', 'submitted via platform UI');
        $this->transition($findingId, 'ACCEPTED', 'platform accepted the report');

        $history = $this->withToken($this->researcherToken)
            ->getJson("/api/v2.1/findings/{$findingId}/history")->assertOk();
        $this->assertCount(6, $history->json('data'));
    }

    public function test_validation_endpoint_gates_and_history(): void
    {
        $findingId = $this->ingest($this->researcherToken, 'https://example.com/validation');

        // Researcher confirmation requires evidence.
        $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/validate", [
            'validation_status' => 'CONFIRMED_BY_RESEARCHER',
            'method' => 'RESEARCHER_REVIEW',
            'explanation' => 'Reproduced manually with a session cookie.',
        ])->assertStatus(422);

        $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/evidence", [
            'type' => 'researcher_note',
            'content' => ['text' => 'Reproduced twice from a clean profile.'],
        ])->assertCreated();

        $record = $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/validate", [
            'validation_status' => 'CONFIRMED_BY_RESEARCHER',
            'method' => 'RESEARCHER_REVIEW',
            'explanation' => 'Reproduced twice from a clean profile.',
            'confidence' => 90,
        ])->assertCreated();

        $this->assertSame('CONFIRMED_BY_RESEARCHER', $record->json('record.validation_status'));
        $this->assertSame(90, $record->json('record.confidence'));

        $history = $this->withToken($this->this_researcher_token())
            ->getJson("/api/v2.1/findings/{$findingId}/validation-history")->assertOk();
        $this->assertNotEmpty($history->json('data'));

        // Viewer cannot validate.
        $this->withToken($this->viewerToken)->postJson("/api/v2.1/findings/{$findingId}/validate", [
            'validation_status' => 'INCONCLUSIVE',
            'method' => 'PASSIVE_METADATA',
            'explanation' => 'viewer attempt',
        ])->assertForbidden();
    }

    // ------------------------------------------------------------------
    // Evidence: allowlist, redaction, archive
    // ------------------------------------------------------------------

    public function test_evidence_allowlist_redaction_and_archive(): void
    {
        $findingId = $this->ingest($this->researcherToken, 'https://example.com/evidence');

        // Header VALUES are rejected outright (names only).
        $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/evidence", [
            'type' => 'header_names',
            'content' => ['header_names' => ['Authorization: Bearer secret']],
        ])->assertStatus(422);

        // Secrets inside free text are redacted before persistence.
        $note = $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/evidence", [
            'type' => 'researcher_note',
            'content' => ['text' => 'Request carried Authorization: Bearer abcdef1234567890 and api_key=deadbeef1234.'],
        ])->assertCreated();
        $this->assertSame('APPLIED', $note->json('data.redaction_status'));
        $this->assertGreaterThan(0, $note->json('data.redaction_count'));
        $stored = json_encode($note->json('data.content'));
        $this->assertStringNotContainsString('abcdef1234567890', $stored);
        $this->assertStringContainsString('[REDACTED]', $stored);

        // Valid header names and status codes pass.
        $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/evidence", [
            'type' => 'header_names',
            'content' => ['header_names' => ['Content-Type', 'X-Frame-Options']],
        ])->assertCreated();
        $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/evidence", [
            'type' => 'status_code',
            'content' => ['status_code' => 999],
        ])->assertStatus(422);

        // Evidence requires the researcher role: viewer gets 403 on read too.
        $this->withToken($this->viewerToken)
            ->getJson("/api/v2.1/findings/{$findingId}/evidence")->assertForbidden();

        $list = $this->withToken($this->researcherToken)
            ->getJson("/api/v2.1/findings/{$findingId}/evidence")->assertOk();
        $this->assertCount(2, $list->json('data'));
        $evidenceId = $list->json('data.0.id');

        // Delete is a soft archive; content remains auditable but hidden.
        $this->withToken($this->viewerToken)
            ->deleteJson("/api/v2.1/findings/{$findingId}/evidence/{$evidenceId}")
            ->assertForbidden();
        $this->withToken($this->researcherToken)
            ->deleteJson("/api/v2.1/findings/{$findingId}/evidence/{$evidenceId}")->assertOk();

        $after = $this->withToken($this->researcherToken)
            ->getJson("/api/v2.1/findings/{$findingId}/evidence")->assertOk();
        $this->assertCount(1, $after->json('data'));
    }

    // ------------------------------------------------------------------
    // Reports: versions, conflicts, export
    // ------------------------------------------------------------------

    public function test_reports_version_conflict_and_safe_export(): void
    {
        $findingId = $this->ingest($this->researcherToken, 'https://example.com/reporting');

        $created = $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/reports", [
            'fields' => ['title' => 'Draft title', 'summary' => 'Draft summary'],
        ])->assertCreated();
        $reportId = $created->json('data.id');
        $this->assertSame(1, $created->json('data.version'));

        // Only one draft at creation time.
        $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/reports", [
            'fields' => ['title' => 'Second'],
        ])->assertStatus(409);

        // Optimistic locking: stale version is rejected with the current one.
        $this->withToken($this->researcherToken)->patchJson('/api/v2.1/reports/'.$reportId, [
            'version' => 99, 'fields' => ['title' => 'Stale'],
        ])->assertStatus(409)->assertJsonPath('current_version', 1);

        $next = $this->withToken($this->researcherToken)->patchJson('/api/v2.1/reports/'.$reportId, [
            'version' => 1,
            'fields' => ['title' => 'Draft title v2'],
        ])->assertCreated();
        $this->assertSame(2, $next->json('data.version'));

        // Unknown report fields are rejected.
        $this->withToken($this->researcherToken)->patchJson('/api/v2.1/reports/'.$reportId, [
            'version' => 2, 'fields' => ['evil_field' => 'x'],
        ])->assertStatus(422);

        // Viewer cannot export; researcher can, with safe download headers.
        $this->withToken($this->viewerToken)
            ->getJson('/api/v2.1/reports/'.$reportId.'/export?format=markdown')->assertForbidden();

        $export = $this->withToken($this->researcherToken)
            ->get('/api/v2.1/reports/'.$reportId.'/export?format=markdown');
        $export->assertOk();
        $this->assertStringContainsString('attachment;', (string) $export->headers->get('Content-Disposition'));
        $this->assertSame('nosniff', $export->headers->get('X-Content-Type-Options'));
        $this->assertStringContainsString('[Not provided — unverified]', $export->getContent());
        $this->assertStringContainsString('# Draft title v2', $export->getContent());

        $jsonExport = $this->withToken($this->researcherToken)
            ->getJson('/api/v2.1/reports/'.$reportId.'/export?format=json')->assertOk();
        $this->assertNotEmpty($jsonExport->json('report.warnings'));
    }

    // ------------------------------------------------------------------
    // Duplicates: candidates, merge, separate
    // ------------------------------------------------------------------

    public function test_duplicate_merge_and_separate_preserve_provenance(): void
    {
        $one = $this->ingest($this->researcherToken, 'https://example.com/dup', 'dup-source-1', 'First report');
        $two = $this->ingest($this->researcherToken, 'https://example.com/dup', 'dup-source-2', 'First report');

        $candidates = $this->withToken($this->researcherToken)
            ->getJson("/api/v2.1/findings/{$one}/duplicates")->assertOk();
        $ids = array_column($candidates->json('data'), 'id');
        $this->assertContains($two, $ids);

        $merged = $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$two}/merge", [
            'target_id' => $one, 'reason' => 'same endpoint and title',
        ])->assertCreated();
        $relationshipId = $merged->json('data.id');
        $this->assertSame('MERGED_INTO', $merged->json('data.kind'));

        $dupDoc = Finding::query()->whereIn('_id', \App\Support\Mongo::idVariants($two))->first();
        $this->assertSame('DUPLICATE', $dupDoc->status);
        $this->assertSame($one, (string) $dupDoc->merged_into);

        // Merging again is a conflict.
        $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$two}/merge", [
            'target_id' => $one, 'reason' => 'again',
        ])->assertStatus(409);

        // Separate restores status and moves observations back.
        $separated = $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$two}/separate", [
            'relationship_id' => $relationshipId, 'reason' => 'they are distinct findings',
        ])->assertOk();
        $this->assertSame('SEPARATED', $separated->json('data.status'));

        $restored = Finding::query()->whereIn('_id', \App\Support\Mongo::idVariants($two))->first();
        $this->assertNotSame('DUPLICATE', $restored->status);
        $this->assertNull($restored->merged_into);

        // Self-merge is rejected; cross-program targets 404 (covered elsewhere).
        $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$one}/merge", [
            'target_id' => $one, 'reason' => 'self',
        ])->assertStatus(422);
    }

    // ------------------------------------------------------------------
    // Assignment & recommendations
    // ------------------------------------------------------------------

    public function test_assign_requires_active_grant_and_recommendations_scoping(): void
    {
        $findingId = $this->ingest($this->researcherToken, 'https://example.com/assign');

        // Outsider holds no grant on the program.
        $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/assign", [
            'assignee_id' => (string) $this->outsider->getAuthIdentifier(),
        ])->assertStatus(422);

        // Viewer holds a grant, so assignment succeeds.
        $this->withToken($this->researcherToken)->postJson("/api/v2.1/findings/{$findingId}/assign", [
            'assignee_id' => (string) $this->viewer->getAuthIdentifier(),
        ])->assertOk()
            ->assertJsonPath('data.assigned_to', (string) $this->viewer->getAuthIdentifier());

        // Recommendations are scoped to the finding; dismissal is reviewer-only.
        $rec = new FindingRecommendation();
        $rec->forceFill([
            'finding_id' => $findingId,
            'program_id' => $this->programA,
            'category' => 'COVERAGE_GAP',
            'title' => 'Check adjacent admin routes',
            'reason' => 'Related surface observed',
            'status' => 'OPEN',
            'created_at' => now()->toIso8601String(),
        ]);
        $rec->save();
        $this->cleanup[] = $rec;

        $list = $this->withToken($this->viewerToken)
            ->getJson("/api/v2.1/findings/{$findingId}/recommendations")->assertOk();
        $this->assertCount(1, $list->json('data'));

        $this->withToken($this->viewerToken)->postJson(
            "/api/v2.1/findings/{$findingId}/recommendations/".(string) $rec->_id.'/dismiss',
            ['reason' => 'not relevant']
        )->assertForbidden();

        $this->withToken($this->researcherToken)->postJson(
            "/api/v2.1/findings/{$findingId}/recommendations/".(string) $rec->_id.'/dismiss',
            ['reason' => 'not relevant']
        )->assertOk();

        $this->withToken($this->researcherToken)->postJson(
            "/api/v2.1/findings/{$findingId}/recommendations/".(string) $rec->_id.'/dismiss',
            ['reason' => 'again']
        )->assertStatus(409);
    }

    // ------------------------------------------------------------------
    // Helpers
    // ------------------------------------------------------------------

    private function this_researcher_token(): string
    {
        return (string) $this->researcherToken;
    }

    private function makeUser(string $email): User
    {
        $user = new User();
        $user->forceFill([
            'name' => explode('@', $email)[0],
            'email' => $email,
            'password' => 'password-123',
        ]);
        $user->save();
        $this->cleanup[] = $user;

        return $user;
    }

    private function makeProgram(string $slug, string $scope): string
    {
        $program = new Program();
        $program->forceFill([
            'source' => 'local',
            'slug' => 'test-'.$slug,
            'program_name' => 'Test '.$slug,
            'scopes' => [$scope],
            'outScopes' => [],
            'active' => true,
        ]);
        $program->save();
        $this->cleanup[] = $program;

        return (string) $program->_id;
    }

    private function makeSnapshot(string $programId, string $scope): void
    {
        $snapshot = new ScopeSnapshot();
        $snapshot->forceFill([
            'program_id' => $programId,
            'version_number' => 1,
            'raw_scope' => [$scope],
            'normalized_scope' => [[
                'rule_id' => 'test-rule-'.substr($programId, -6),
                'value' => $scope,
                'normalized_value' => $scope,
                'rule_type' => 'URL',
                'inclusion' => 'INCLUDE',
                'valid' => true,
            ]],
            'created_at' => now()->toIso8601String(),
        ]);
        $snapshot->save();
        $this->cleanup[] = $snapshot;
    }

    private function grant(User $user, string $programId, string $role): void
    {
        $grant = new ProgramAccessGrant();
        $grant->forceFill([
            'user_id' => (string) $user->getAuthIdentifier(),
            'program_id' => $programId,
            'role' => $role,
            'revoked_at' => null,
        ]);
        $grant->save();
        $this->cleanup[] = $grant;
    }

    private function ingest(string $token, string $endpoint, ?string $sourceId = null, ?string $title = null, ?string $programId = null): string
    {
        $response = $this->withToken($token)->postJson('/api/v2.1/findings', [
            'program_id' => $programId ?? $this->programA,
            'endpoint' => $endpoint,
            'title' => $title ?? ('Finding for '.$endpoint),
            'category' => 'MISCONFIGURATION',
            'source_id' => $sourceId ?? ('src-'.bin2hex(random_bytes(8))),
        ]);
        $response->assertCreated();

        return (string) $response->json('data.id');
    }

    private function transition(string $findingId, string $to, string $reason): void
    {
        $this->withToken($this->researcherToken)
            ->postJson("/api/v2.1/findings/{$findingId}/transition", [
                'to_status' => $to,
                'reason' => $reason,
            ])
            ->assertOk();
    }
}
