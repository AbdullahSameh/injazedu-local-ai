<?php

namespace App\Providers;

use App\Listeners\RecordSignIn;
use App\Models\User;
use App\Observers\UserMultiFactorObserver;
use App\Support\OrganisationAccess;
use App\Support\Permission;
use Illuminate\Auth\Events\Failed;
use Illuminate\Auth\Events\Login;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Event;
use Illuminate\Support\Facades\Gate;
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

        // D-PF-70: every ability with a dot is a permission, and OrganisationAccess alone answers it. It never
        // passes such a question on. The ability `platform` is the super admin mark (P1).
        Gate::before(fn (?User $user, string $ability): ?bool => str_contains($ability, '.')
            ? OrganisationAccess::allows($user, $ability)
            : null);
        Gate::define('platform', fn (User $user): bool => $user->isSuperAdmin());
        // Strict authorization needs every ability an action names to be registered. Gate::before answers first.
        foreach (Permission::cases() as $permission) {
            Gate::define($permission->value, fn (User $user): bool => OrganisationAccess::allows($user, $permission->value));
        }

        User::observe(UserMultiFactorObserver::class);
        Event::listen([Login::class, Failed::class], [RecordSignIn::class, 'record']);
    }
}
