<?php

namespace App\Providers;

use App\Listeners\RecordSignIn;
use App\Models\User;
use App\Observers\UserMultiFactorObserver;
use Illuminate\Auth\Events\Failed;
use Illuminate\Auth\Events\Login;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Event;
use Illuminate\Support\ServiceProvider;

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
        // Alembic owns this schema (research D-07) — Laravel must never migrate:fresh/reset/wipe it.
        DB::prohibitDestructiveCommands(! $this->app->environment('testing'));

        User::observe(UserMultiFactorObserver::class);
        Event::listen([Login::class, Failed::class], [RecordSignIn::class, 'record']);
    }
}
