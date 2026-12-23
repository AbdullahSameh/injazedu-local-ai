<?php

namespace App\Http\Middleware;

use App\Models\Tenant;
use App\Models\User;
use App\Support\Audit;
use Closure;
use Filament\Facades\Filament;
use Illuminate\Http\Request;
use Symfony\Component\HttpFoundation\Response;

/**
 * PF-M3.1 T940 (FR-912, P3, EC-7, D8). A super admin who opens an organisation they are not an active member of leaves one
 * `tenant.opened` event per sign-in session and organisation, not one per page. It is persistent middleware, so a
 * remembered browser whose first request is a Livewire update is recorded as well. Nothing is blocked.
 * L7: two first requests that arrive together may write it twice.
 */
class RecordOrganisationOpened
{
    public function handle(Request $request, Closure $next): Response
    {
        $user = $request->user();
        $tenant = Filament::getTenant();

        if ($user instanceof User && $user->isSuperAdmin() && $tenant instanceof Tenant && ! $this->isMember($user, $tenant)) {
            $key = 'organisation_opened.'.$tenant->getKey();
            if (! $request->session()->has($key)) {
                Audit::record('tenant.opened', $tenant->getKey(), $user, 'user', 'tenant', $tenant->getKey(), []);
                $request->session()->put($key, true);
            }
        }

        return $next($request);
    }

    private function isMember(User $user, Tenant $tenant): bool
    {
        return $user->memberships()
            ->withoutGlobalScope(Filament::getPanel('admin')->getTenancyScopeName())
            ->where('tenant_id', $tenant->getKey())->where('status', 'active')->exists();
    }
}
