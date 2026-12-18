<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Users and Sanctum personal access tokens live in MongoDB (the default
 * connection). The User model is server-managed: system_role is never
 * mass assignable and is provisioned only through artisan commands.
 */
return new class extends Migration
{
    public function up(): void
    {
        $schema = Schema::connection('mongodb');

        if (! $schema->hasCollection('users')) {
            $schema->create('users', function (Blueprint $collection) {
                $collection->unique('email');
                $collection->index('system_role');
                $collection->index('created_at');
            });
        }

        if (! $schema->hasCollection('personal_access_tokens')) {
            $schema->create('personal_access_tokens', function (Blueprint $collection) {
                $collection->unique('token');
                $collection->index(['tokenable_type', 'tokenable_id']);
                $collection->index('expires_at');
            });
        }
    }

    public function down(): void
    {
        $schema = Schema::connection('mongodb');
        $schema->dropIfExists('users');
        $schema->dropIfExists('personal_access_tokens');
    }
};
