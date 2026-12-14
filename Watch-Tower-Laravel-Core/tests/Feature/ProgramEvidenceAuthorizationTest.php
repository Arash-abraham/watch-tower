<?php

namespace Tests\Feature;

use App\Models\User;
use App\Models\ProgramAccessGrant;
use App\Models\WorkflowArtifact;
use App\Models\WorkflowRun;
use App\Security\ProgramAccess;
use Mockery;
use Tests\TestCase;

/** These tests require Laravel dependencies but do not require a MongoDB server. */
class ProgramEvidenceAuthorizationTest extends TestCase
{
    public function test_guest_cannot_list_artifacts_or_access_run_artifacts(): void
    {
        $this->getJson('/api/v2.1/recon/artifacts')->assertUnauthorized();
        $this->getJson('/api/v2.1/workflow-runs/unknown/artifacts')->assertUnauthorized();
    }

    public function test_user_without_evidence_grants_is_denied_before_query(): void
    {
        $user = new User();
        $user->id = 1;
        $access = Mockery::mock(ProgramAccess::class);
        $access->shouldReceive('variants')->once()->andReturn([]);
        $this->app->instance(ProgramAccess::class, $access);
        $this->actingAs($user, 'sanctum')->getJson('/api/v2.1/recon/artifacts')->assertForbidden();
    }

    public function test_cross_program_filter_is_denied_before_query(): void
    {
        $user = new User();
        $user->id = 1;
        $access = Mockery::mock(ProgramAccess::class);
        $access->shouldReceive('variants')->once()->andReturn(['program-a']);
        $access->shouldReceive('allows')->once()->andReturn(false);
        $this->app->instance(ProgramAccess::class, $access);
        $this->actingAs($user, 'sanctum')->getJson('/api/v2.1/recon/artifacts?program=program-b')->assertNotFound();
    }
    public function test_mongo_grants_isolate_artifacts_between_programs_and_users(): void
    {
        try {
            WorkflowArtifact::query()->limit(1)->get();
        } catch (\Throwable) {
            $this->markTestSkipped('MongoDB is not reachable.');
        }
        $nonce = bin2hex(random_bytes(8));
        $programA = 'test-a-'.$nonce;
        $programB = 'test-b-'.$nonce;
        $userA = new User();
        $userA->id = 'user-a-'.$nonce;
        $userB = new User();
        $userB->id = 'user-b-'.$nonce;
        $created = [];
        try {
            foreach ([[$userA, $programA, 'researcher'], [$userB, $programB, 'viewer']] as [$user, $program, $role]) {
                $grant = new ProgramAccessGrant();
                $grant->forceFill(['user_id' => (string) $user->id, 'program_id' => $program, 'role' => $role, 'revoked_at' => null]);
                $grant->save();
                $created[] = $grant;
            }
            foreach ([$programA, $programB] as $program) {
                $run = new WorkflowRun();
                $run->forceFill(['program_id' => $program, 'status' => 'COMPLETED']);
                $run->save();
                $created[] = $run;
                $artifact = new WorkflowArtifact();
                $artifact->forceFill(['program_id' => $program, 'run_id' => $run->_id,
                    'artifact_type' => 'safe_check_findings', 'records' => [['sample' => $program]], 'created_at' => now()]);
                $artifact->save();
                $created[] = $artifact;
                if ($program === $programB) {
                    $runB = $run;
                }
            }
            $this->actingAs($userA, 'sanctum')->getJson('/api/v2.1/recon/artifacts?program='.$programA)
                ->assertOk()->assertJsonFragment(['program_id' => $programA])->assertJsonMissing(['program_id' => $programB]);
            $this->getJson('/api/v2.1/recon/artifacts?program='.$programB)->assertNotFound();
            $this->getJson('/api/v2.1/workflow-runs/'.$runB->_id.'/artifacts')->assertNotFound();
            $this->actingAs($userB, 'sanctum')->getJson('/api/v2.1/recon/artifacts')->assertForbidden();
        } finally {
            foreach (array_reverse($created) as $model) {
                $model->delete();
            }
        }
    }

}
