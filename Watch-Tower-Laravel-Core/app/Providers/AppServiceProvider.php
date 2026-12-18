<?php

namespace App\Providers;

use App\Models\PersonalAccessToken;
use Illuminate\Support\ServiceProvider;
use Laravel\Sanctum\Sanctum;

class AppServiceProvider extends ServiceProvider
{
    /**
     * Register any application services.
     */
    public function register(): void
    {
        //
    }

    /**
     * Bootstrap any application services.
     */
    public function boot(): void
    {
        // Tokens live in MongoDB; the stock Sanctum model cannot query it
        // (PDO prepare on the mongodb driver fails).
        Sanctum::usePersonalAccessTokenModel(PersonalAccessToken::class);
    }
}
