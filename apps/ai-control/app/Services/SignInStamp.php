<?php

namespace App\Services;

use App\Models\User;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Cookie;

/**
 * How this browser signed in (PF-M3.1 T953, D-PF-76, contract S8, S9). The method passed is kept in the session. With
 * "Remember me", an encrypted cookie keeps it for as long as the browser stays signed in, bound to the person, their
 * remember token and their password hash, so a cookie of another person, or from before a password change, counts for
 * nothing. A session without the value reads the cookie, and otherwise counts as password only.
 */
final class SignInStamp
{
    public const SESSION_METHOD = 'sign_in.method';

    public const SESSION_MUST_SET_UP = 'sign_in.must_set_up';

    public const COOKIE = 'panel_sign_in';

    /** As long as "Remember me" (400 days). */
    private const COOKIE_MINUTES = 400 * 24 * 60;

    public function write(Request $request, User $user, string $method, bool $remember, bool $mustSetUp = false): void
    {
        $this->session($request)->put(self::SESSION_METHOD, $method);
        $mustSetUp
            ? $this->session($request)->put(self::SESSION_MUST_SET_UP, true)
            : $this->session($request)->forget(self::SESSION_MUST_SET_UP);

        $remember ? $this->queueCookie($user, $method) : Cookie::queue(Cookie::forget(self::COOKIE));
    }

    /** The method this browser passed. */
    public function method(Request $request, User $user): string
    {
        $session = $this->session($request)->get(self::SESSION_METHOD);
        if (is_string($session)) {
            return $session;
        }

        return $this->fromCookie($request, $user) ?? SignInSecurity::PASSWORD;
    }

    public function markedMustSetUp(Request $request): bool
    {
        return (bool) $this->session($request)->get(self::SESSION_MUST_SET_UP, false);
    }

    /** The person has just passed a stronger method (an authenticator saved). Never lowers a method. */
    public function raise(Request $request, User $user, string $method): void
    {
        if (SignInSecurity::rank($method) > SignInSecurity::rank($this->method($request, $user))) {
            $this->session($request)->put(self::SESSION_METHOD, $method);
            if ($this->fromCookie($request, $user) !== null) {
                $this->queueCookie($user, $method);
            }
        }
        $this->session($request)->forget(self::SESSION_MUST_SET_UP);
    }

    public function forget(Request $request): void
    {
        $this->session($request)->forget([self::SESSION_METHOD, self::SESSION_MUST_SET_UP]);
        Cookie::queue(Cookie::forget(self::COOKIE));
    }

    /** The request's session, or the application's own where a component runs outside a real request. */
    private function session(Request $request): \Illuminate\Contracts\Session\Session
    {
        return $request->hasSession() ? $request->session() : app('session.store');
    }

    private function queueCookie(User $user, string $method): void
    {
        Cookie::queue(Cookie::make(
            self::COOKIE, $this->cookieValue($user, $method), self::COOKIE_MINUTES, '/', null,
            (bool) config('session.secure'), true, false, 'lax',
        ));
    }

    private function fromCookie(Request $request, User $user): ?string
    {
        $value = $request->cookie(self::COOKIE);
        if (! is_string($value) || substr_count($value, '.') !== 2) {
            return null;
        }
        [$method, $id, $mac] = explode('.', $value);
        if (! isset(['password' => 1, 'email_code' => 1, 'app' => 1][$method]) || $id !== (string) $user->getKey()) {
            return null;
        }

        return hash_equals($this->mac($user, $method), $mac) ? $method : null;
    }

    /** The value of the cookie. Public so a test can hold a browser's cookie. */
    public function cookieValue(User $user, string $method): string
    {
        return $method.'.'.$user->getKey().'.'.$this->mac($user, $method);
    }

    private function mac(User $user, string $method): string
    {
        return hash_hmac(
            'sha256',
            implode('|', [$user->getKey(), $method, (string) $user->getRememberToken(), $user->getAuthPassword()]),
            (string) config('app.key'),
        );
    }
}
