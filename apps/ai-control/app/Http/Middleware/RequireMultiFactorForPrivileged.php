<?php

namespace App\Http\Middleware;

use Closure;
use Filament\Auth\MultiFactor\MultiFactorChallenge;
use Filament\Facades\Filament;
use Illuminate\Http\Request;
use Livewire\Livewire;
use Symfony\Component\HttpFoundation\Response;

class RequireMultiFactorForPrivileged
{
    public function handle(Request $request, Closure $next): Response
    {
        $user = Filament::auth()->user();
        if (MultiFactorChallenge::make()->hasEnabledProviders($user)) {
            return $next($request);
        }

        // The Members resource scopes memberships to the current tenant. S1 is person-wide.
        $privileged = $user->is_panel_operator || $user->memberships()->withoutGlobalScopes()
            ->where('status', 'active')
            ->whereIn('role', ['owner', 'admin'])
            ->whereRelation('tenant', 'status', 'active')
            ->exists();

        if (! $privileged) {
            return $next($request);
        }

        abort_if(Livewire::isLivewireRequest(), 403);

        return redirect()->guest(Filament::getSetUpRequiredMultiFactorAuthenticationUrl());
    }
}
