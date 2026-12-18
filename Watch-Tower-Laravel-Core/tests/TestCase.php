<?php

namespace Tests;

use Illuminate\Foundation\Testing\TestCase as BaseTestCase;

abstract class TestCase extends BaseTestCase
{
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
