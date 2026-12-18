<?php

namespace Tests\Feature;

use App\Models\ProgramAccessGrant;
use App\Models\User;
use Tests\TestCase;

/**
 * Authentication, token abilities and operator-only grant administration.
 *
 * Guest/ability checks run everywhere; login and grant flows need MongoDB
 * (users and tokens live there) and follow the requireMongo() contract.
 */
class AuthApiTest extends TestCase
{
    /** @var array<int, mixed> */
    private array $cleanup = [];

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

        parent::tearDown();
    }

    private function makeUser(string $email, string $password = 'password-123', ?string $systemRole = null): User
    {
        $user = new User();
        $user->forceFill([
            'name' => explode('@', $email)[0],
            'email' => $email,
            'password' => $password,
            'system_role' => $systemRole,
        ]);
        $user->save();
        $this->cleanup[] = $user;

        return $user;
    }

    public function test_guest_cannot_use_me_logout_or_findings(): void
    {
        $this->getJson('/api/v2.1/auth/me')->assertUnauthorized();
        $this->postJson('/api/v2.1/auth/logout')->assertUnauthorized();
        $this->getJson('/api/v2.1/findings')->assertUnauthorized();
    }

    public function test_login_rejects_unknown_or_wrong_password(): void
    {
        $this->requireMongo();
        $this->makeUser('analyst@example.com', 'correct-horse');

        $this->postJson('/api/v2.1/auth/login', [
            'email' => 'analyst@example.com',
            'password' => 'wrong-password',
        ])->assertStatus(401);

        $this->postJson('/api/v2.1/auth/login', [
            'email' => 'nobody@example.com',
            'password' => 'whatever-123',
        ])->assertStatus(401);
    }

    public function test_login_returns_bearer_token_and_me_works(): void
    {
        $this->requireMongo();
        $this->makeUser('analyst@example.com', 'correct-horse');

        $login = $this->postJson('/api/v2.1/auth/login', [
            'email' => 'analyst@example.com',
            'password' => 'correct-horse',
        ])->assertOk()->assertJsonStructure([
            'data' => ['token', 'token_type', 'user' => ['id', 'email']],
        ]);

        $token = $login->json('data.token');
        $this->assertIsString($token);

        $this->withToken($token)->getJson('/api/v2.1/auth/me')
            ->assertOk()
            ->assertJsonPath('data.email', 'analyst@example.com')
            ->assertJsonPath('data.system_role', null);

        $this->withToken($token)->postJson('/api/v2.1/auth/logout')->assertOk();

        // Revocation is immediate.
        $this->withToken($token)->getJson('/api/v2.1/auth/me')->assertUnauthorized();
    }

    public function test_token_without_api_ability_is_rejected(): void
    {
        $this->requireMongo();
        $user = $this->makeUser('limited@example.com');
        $token = $user->createToken('limited', ['other-ability'])->plainTextToken;

        $this->withToken($token)->getJson('/api/v2.1/auth/me')->assertForbidden();
        $this->withToken($token)->getJson('/api/v2.1/findings')->assertForbidden();
        // logout is also gated on the ability.
        $this->withToken($token)->postJson('/api/v2.1/auth/logout')->assertForbidden();
    }

    public function test_grant_administration_requires_operator_role(): void
    {
        $this->requireMongo();
        $researcher = $this->makeUser('researcher@example.com');
        $researcherToken = $researcher->createToken('api', ['api'])->plainTextToken;

        $this->withToken($researcherToken)->getJson('/api/v2.1/admin/access-grants')->assertForbidden();
        $this->withToken($researcherToken)->postJson('/api/v2.1/admin/access-grants', [
            'email' => 'someone@example.com',
            'program_id' => 'p1',
            'role' => 'viewer',
        ])->assertForbidden();
    }

    public function test_operator_can_grant_and_revoke_program_access(): void
    {
        $this->requireMongo();
        $operator = $this->makeUser('operator@example.com', 'password-123', 'operator');
        $subject = $this->makeUser('subject@example.com');
        $operatorToken = $operator->createToken('api', ['api'])->plainTextToken;

        $nonce = bin2hex(random_bytes(6));
        $programId = 'prog-'.$nonce;

        // Nonexistent program is rejected (grants reference real programs).
        $this->withToken($operatorToken)->postJson('/api/v2.1/admin/access-grants', [
            'email' => 'subject@example.com',
            'program_id' => $programId,
            'role' => 'researcher',
        ])->assertNotFound();

        $program = new \App\Models\Program();
        $program->forceFill([
            'source' => 'local',
            'slug' => 'test-'.$nonce,
            'program_name' => 'Test '.$nonce,
            'scopes' => ['https://example.com/'],
            'active' => true,
        ]);
        $program->save();
        $this->cleanup[] = $program;

        $created = $this->withToken($operatorToken)->postJson('/api/v2.1/admin/access-grants', [
            'email' => 'subject@example.com',
            'program_id' => (string) $program->_id,
            'role' => 'researcher',
        ])->assertCreated();

        $grantId = $created->json('data.id');
        $this->assertNotEmpty($grantId);

        // The grantee now sees the grant on /auth/me.
        $subjectToken = $subject->createToken('api', ['api'])->plainTextToken;
        $this->withToken($subjectToken)->getJson('/api/v2.1/auth/me')
            ->assertOk()
            ->assertJsonPath('data.programs.'.(string) $program->_id, 'researcher');

        // Revocation takes effect on the next request.
        $this->withToken($operatorToken)->deleteJson('/api/v2.1/admin/access-grants/'.$grantId)->assertOk();
        $this->withToken($subjectToken)->getJson('/api/v2.1/auth/me')
            ->assertOk()
            ->assertJsonPath('data.programs', []);
    }

    public function test_revoked_grant_stops_working_immediately(): void
    {
        $this->requireMongo();
        $user = $this->makeUser('temp@example.com');
        $token = $user->createToken('api', ['api'])->plainTextToken;
        $nonce = bin2hex(random_bytes(6));

        $grant = new ProgramAccessGrant();
        $grant->forceFill([
            'user_id' => (string) $user->getAuthIdentifier(),
            'program_id' => 'prog-'.$nonce,
            'role' => 'researcher',
            'revoked_at' => null,
        ]);
        $grant->save();
        $this->cleanup[] = $grant;

        $this->withToken($token)->getJson('/api/v2.1/auth/me')
            ->assertJsonPath('data.programs.prog-'.$nonce, 'researcher');

        $grant->forceFill(['revoked_at' => now()->toIso8601String()]);
        $grant->save();

        $this->withToken($token)->getJson('/api/v2.1/auth/me')
            ->assertJsonPath('data.programs', []);
    }
}
