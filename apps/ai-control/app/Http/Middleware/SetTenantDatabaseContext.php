<?php

namespace App\Http\Middleware;

use Closure;
use Filament\Facades\Filament;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Symfony\Component\HttpFoundation\Response;

class SetTenantDatabaseContext
{
    public function handle(Request $request, Closure $next, string $scope = 'tenant'): Response
    {
        if ($scope === 'cleanup' && ! $request->routeIs('*livewire.update')) {
            return $next($request);
        }

        if ($scope === 'tenant') {
            AssertNoTenantDatabaseContext::assertEmpty();
            $id = Filament::getTenant()->getKey();
            DB::select('SELECT set_config(?, ?, false)', [AssertNoTenantDatabaseContext::SETTING, (string) $id]);

            // Livewire replays the page middleware on a duplicate request before hydration.
            // Only the real HTTP request surrounds the component action and render.
            request()->attributes->set(self::class, true);
        }

        try {
            return $next($request);
        } finally {
            if ($request->attributes->has(self::class)) {
                $request->attributes->remove(self::class);
                DB::statement('RESET '.AssertNoTenantDatabaseContext::SETTING);
            }
        }
    }
}
