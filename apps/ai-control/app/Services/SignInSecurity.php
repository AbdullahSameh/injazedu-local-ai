<?php

namespace App\Services;

use App\Models\PlatformSecuritySettings;
use App\Models\User;
use Illuminate\Support\Facades\DB;

/**
 * The one place that answers "what must this person pass to sign in?" (PF-M3.1 T953, D-PF-75, contract S1–S5, N3).
 * Nothing else decides a sign-in rule: the middleware, both methods, the login page and the screens ask this class,
 * and the answer is read from the settings on every call, so a switch needs no restart.
 *
 * Levels: 1 password; 2 password and email code; 3 password and authenticator. A method ranks by the level it meets.
 */
final class SignInSecurity
{
    public const PASSWORD = 'password';

    public const EMAIL_CODE = 'email_code';

    public const APP = 'app';

    /** The level each method meets. */
    private const RANK = [self::PASSWORD => 1, self::EMAIL_CODE => 2, self::APP => 3];

    /** A missing settings row counts as level 2 (D-PF-75). */
    private const MISSING_LEVEL = 2;

    public static function rank(string $method): int
    {
        return self::RANK[$method] ?? 1;
    }

    /** An organisation's minimum: the stricter of the platform's and its own choice (S2), and level 2 with no settings row. */
    public static function minimumOf(?int $platform, ?int $own): int
    {
        return $platform === null ? self::MISSING_LEVEL : max($platform, $own ?? 0);
    }

    public function appEnabled(): bool
    {
        return $this->switches()['app'];
    }

    public function emailCodeEnabled(): bool
    {
        return $this->switches()['email_code'];
    }

    /** @return array{app: bool, email_code: bool, super_admin_min_level: int} */
    public function switches(): array
    {
        $row = PlatformSecuritySettings::query()->find(1);

        return [
            'app' => $row ? (bool) $row->app_enabled : true,
            'email_code' => $row ? (bool) $row->email_code_enabled : false,
            'super_admin_min_level' => $row ? (int) $row->super_admin_min_level : 1,
        ];
    }

    public function hasAuthenticator(User $user): bool
    {
        return filled($user->getRawOriginal('app_authentication_secret'));
    }

    /** The strictest minimum among the person's active memberships in active organisations and, for a super admin, theirs (S3). */
    public function level(User $user): int
    {
        return $this->levelWith($user, $this->switches());
    }

    /**
     * @param  array{app: bool, email_code: bool, super_admin_min_level: int}  $switches  already read, so one request reads the settings once
     */
    private function levelWith(User $user, array $switches): int
    {
        $rows = DB::table('tenant_memberships as m')
            ->join('tenants as t', 't.id', '=', 'm.tenant_id')
            ->leftJoin('tenant_security_settings as s', 's.tenant_id', '=', 'm.tenant_id')
            ->where('m.user_id', $user->getKey())->where('m.status', 'active')->where('t.status', 'active')
            ->get(['s.platform_min_level', 's.own_min_level']);

        $levels = [1];
        foreach ($rows as $row) {
            $levels[] = self::minimumOf(
                $row->platform_min_level === null ? null : (int) $row->platform_min_level,
                $row->own_min_level === null ? null : (int) $row->own_min_level,
            );
        }
        if ($user->isSuperAdmin()) {
            $levels[] = $switches['super_admin_min_level'];
        }

        return max($levels);
    }

    /** The level, limited by the system switches (S4). */
    public function effectiveLevel(User $user): int
    {
        return $this->plan($user)['effective'];
    }

    /**
     * What sign-in asks for after the password, in the order they are shown (S5).
     *
     * @return list<string> 'app' and 'email_code'
     */
    public function offered(User $user): array
    {
        return $this->plan($user)['offered'];
    }

    /** The password signs the person in and nothing else is open until an authenticator is set up (S6). */
    public function mustSetUp(User $user): bool
    {
        return $this->plan($user)['must_set_up'];
    }

    /**
     * The whole answer in one read.
     *
     * @return array{level: int, effective: int, offered: list<string>, must_set_up: bool, needs_authenticator: bool}
     */
    public function plan(User $user): array
    {
        $switches = $this->switches();
        $app = $switches['app'];
        $email = $switches['email_code'];
        $hasApp = $this->hasAuthenticator($user);

        $level = $this->levelWith($user, $switches);
        $effective = ! $app && ! $email ? 1 : ($level === 3 && ! $app ? 2 : $level);

        $offered = [];
        if ($effective === 1) {
            // Level 1 asks for nothing, but an authenticator that exists is used, and an email code may stand in for it (EC-3).
            if ($app && $hasApp) {
                $offered[] = self::APP;
                if ($email) {
                    $offered[] = self::EMAIL_CODE;
                }
            }
        } elseif ($effective === 2) {
            if ($app && $hasApp) {
                $offered[] = self::APP;
            }
            if ($email) {
                $offered[] = self::EMAIL_CODE;
            }
        } elseif ($app && $hasApp) {
            $offered[] = self::APP;
        }

        return [
            'level' => $level,
            'effective' => $effective,
            'offered' => $offered,
            'must_set_up' => $effective >= 2 && $offered === [],
            // Removal of the authenticator is refused while this holds (S14): nothing else would meet the level.
            'needs_authenticator' => $effective === 3 || ($effective === 2 && ! $email),
        ];
    }
}
