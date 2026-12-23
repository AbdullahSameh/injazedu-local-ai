<?php

namespace App\Http\Middleware;

use App\Services\SignInSecurity;
use App\Services\SignInStamp;
use Closure;
use Filament\Facades\Filament;
use Illuminate\Http\Request;
use Livewire\Livewire;
use Symfony\Component\HttpFoundation\Response;

/**
 * The one check of a session's sign-in method (PF-M3.1 T953, D-PF-76, D-PF-77, contract S6, S8–S10). It replaces
 * `RequireMultiFactorForPrivileged`, in the same place: on every page and on every update. A session whose method
 * ranks below the person's effective level is signed out in this browser only, and returns to its address after
 * signing in again. Lowering a minimum, or switching a method off, lowers the level, so nobody is signed out by it.
 */
class RequireSignInLevel
{
    public function __construct(private readonly SignInSecurity $security, private readonly SignInStamp $stamp) {}

    public function handle(Request $request, Closure $next): Response
    {
        $user = Filament::auth()->user();
        if ($user === null) {
            return $next($request);
        }

        $plan = $this->security->plan($user);
        if (SignInSecurity::rank($this->stamp->method($request, $user)) >= $plan['effective']) {
            return $next($request);
        }

        // The password signed this person in, and only an authenticator can raise it (S6, D-PF-77).
        if ($plan['must_set_up'] && $this->stamp->markedMustSetUp($request)) {
            abort_if(Livewire::isLivewireRequest(), 403);

            return redirect()->guest(Filament::getSetUpRequiredMultiFactorAuthenticationUrl());
        }

        // Sign out this browser only (F34). `logoutCurrentDevice` leaves the person's other browsers alone.
        $intended = $request->isMethod('GET') && ! Livewire::isLivewireRequest() ? $request->fullUrl() : null;
        Filament::auth()->logoutCurrentDevice();
        $this->stamp->forget($request);
        $request->session()->invalidate();
        $request->session()->regenerateToken();

        // An open page's update gets 419, which offers to refresh and then reaches the login page (F35).
        abort_if(Livewire::isLivewireRequest(), 419);

        if ($intended !== null) {
            $request->session()->put('url.intended', $intended);
        }
        $request->session()->flash('sign_in_again', true);

        return redirect()->to(Filament::getLoginUrl());
    }
}
