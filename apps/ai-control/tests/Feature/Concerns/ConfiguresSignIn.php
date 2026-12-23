<?php

namespace Tests\Feature\Concerns;

use App\Models\Tenant;
use App\Models\User;
use App\Services\MailTest;
use Illuminate\Support\Facades\DB;

/**
 * Sets the sign-in settings of PF-M3.1 directly, as the tests of the levels, the sessions and the mail need them (SC-908).
 * Every write rolls back with the test's transaction. The settings are read from the database on each request, so no
 * cache needs clearing.
 */
trait ConfiguresSignIn
{
    use UsesTenancyFixtures;

    /** The two system switches. Email codes on need a confirmed test (the database refuses otherwise), so one is recorded. */
    private function switches(bool $app, bool $email): void
    {
        DB::table('platform_security_settings')->where('id', 1)->update([
            'app_enabled' => $app,
            'email_code_enabled' => $email,
            'mail_confirmed_at' => now(),
            'mail_settings_hmac' => app(MailTest::class)->currentHmac(),
        ]);
    }

    /** An organisation's platform minimum and its own choice. */
    private function minimum(Tenant $tenant, int $platform, ?int $own = null): void
    {
        DB::table('tenant_security_settings')->where('tenant_id', $tenant->getKey())
            ->update(['platform_min_level' => $platform, 'own_min_level' => $own]);
    }

    private function superAdminMinimum(int $level): void
    {
        DB::table('platform_security_settings')->where('id', 1)->update(['super_admin_min_level' => $level]);
    }

    /** A member of InjazEdu, at the level its platform minimum gives (1 unless the test raised it). */
    private function member(string $role = 'agent', bool $withAuthenticator = false): User
    {
        $user = ($withAuthenticator ? User::factory()->withAuthenticator() : User::factory())->create();
        $this->addMember($this->tenant(), $user, $role);

        return $user;
    }
}
