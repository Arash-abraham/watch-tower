<?php

namespace Tests;

use Illuminate\Foundation\Testing\TestCase as BaseTestCase;

abstract class TestCase extends BaseTestCase
{
    /**
     * Re-resolve the auth guard for every request in a test.
     *
     * RequestGuard caches the resolved user on the guard singleton, and the
     * singleton outlives the individual requests a single test makes — so a
     * second request with a different bearer token would otherwise still see
     * the first request's user. Production handles one request per process;
     * tests must flush between calls.
     */
    public function call($method, $uri, $parameters = [], $cookies = [], $files = [], $server = [], $content = null)
    {
        // Only flush when the request authenticates by bearer token — that is
        // the path whose cached user goes stale. Requests authenticated via
        // actingAs() depend on the guard state and must keep it.
        $authorization = $server['HTTP_AUTHORIZATION']
            ?? $this->defaultHeaders['Authorization']
            ?? null;
        if ($authorization !== null) {
            $this->app['auth']->forgetGuards();
        }

        return parent::call($method, $uri, $parameters, $cookies, $files, $server, $content);
    }

    /**
     * Data-backed tests need a reachable MongoDB. They skip when none is
     * available — unless WATCHTOWER_REQUIRE_MONGO=1 (the security CI job),
     * where a missing server must fail loudly instead of skipping.
     */
    protected function requireMongo(): void
    {
        try {
            \App\Models\Program::query()->limit(1)->get();
        } catch (\Throwable $e) {
            if (filter_var(env('WATCHTOWER_REQUIRE_MONGO', false), FILTER_VALIDATE_BOOLEAN)) {
                $this->fail('WATCHTOWER_REQUIRE_MONGO=1 but MongoDB is not reachable: '.$e->getMessage());
            }
            $this->markTestSkipped('MongoDB is not reachable.');
        }
    }
}
