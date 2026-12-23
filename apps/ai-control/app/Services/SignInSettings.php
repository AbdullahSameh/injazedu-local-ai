<?php

namespace App\Services;

use App\Models\AuditEvent;
use App\Models\PlatformSecuritySettings;
use App\Models\Tenant;
use App\Models\TenantSecuritySettings;
use App\Models\User;
use App\Support\Audit;
use App\Support\Permission;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Hash;

/**
 * Every change to the sign-in settings, from the screens and from `app:mfa-method` (PF-M3.1 T955, T956, FR-934,
 * FR-938…FR-940, FR-943, S2, S10, S12, S13, M4). Switching a method off asks the super admin's password (not the command,
 * which runs on the server with no one signed in). Email codes go on only while the confirmed mail test is the current
 * one. An organisation's own minimum never goes below the platform's. Each change writes its audit event in the same
 * transaction. Raising a minimum or switching a method on signs out only sessions that fall below, and `RequireSignInLevel`
 * does that on the next request, so nothing here touches a session (S10).
 */
final class SignInSettings
{
    public function __construct(private readonly MailTest $mail, private readonly SignInSecurity $security) {}

    /**
     * Switch a method. $actor is null for the server command, which needs no password.
     *
     * @param  string  $method  'email_code' or 'app'
     */
    public function switchMethod(?User $actor, string $method, bool $on, ?string $password = null): ?AuditEvent
    {
        if (! in_array($method, [SignInSecurity::EMAIL_CODE, SignInSecurity::APP], true)) {
            throw new SignInRefused(__('Unknown method.'));
        }
        if ($actor !== null && ! $actor->isSuperAdmin()) {
            throw new SignInRefused(__('Only a super admin can switch a sign-in method.'));
        }
        if ($actor !== null && ! $on && ! $this->passwordIsRight($actor, $password)) {
            throw new SignInRefused(__('The password is not right.'), 'password');
        }

        return DB::transaction(function () use ($actor, $method, $on): ?AuditEvent {
            $row = PlatformSecuritySettings::query()->whereKey(1)->lockForUpdate()->firstOrFail();
            $column = $method === SignInSecurity::APP ? 'app_enabled' : 'email_code_enabled';
            if ((bool) $row->{$column} === $on) {
                return null;
            }
            if ($on && $method === SignInSecurity::EMAIL_CODE) {
                if ($this->mail->refusal() !== null) {
                    throw new SignInRefused($this->mail->refusal());
                }
                if (! $this->mail->isConfirmed()) {
                    throw new SignInRefused(__('Send a test email and type its code first. Email codes are switched on only after that.'));
                }
            }
            $row->{$column} = $on;
            $row->updated_by_user_id = $actor?->getKey();
            $row->updated_at = now();
            $row->save();

            return Audit::record(
                'sign_in_method.switched', null, $actor, $actor ? 'user' : 'system', null, null,
                ['method' => $method, 'enabled' => $on],
            );
        });
    }

    /**
     * The organisations whose sign-in changes if a method goes off, with their members (S12).
     *
     * @return list<array{id: int, name: string, members: int}>
     */
    public function affected(string $method): array
    {
        $email = $this->security->emailCodeEnabled();
        $rows = DB::table('tenants as t')
            ->leftJoin('tenant_security_settings as s', 's.tenant_id', '=', 't.id')
            ->where('t.status', 'active')
            ->select([
                't.id', 't.name', 's.platform_min_level', 's.own_min_level',
                DB::raw("(select count(*) from tenant_memberships m where m.tenant_id = t.id and m.status = 'active') as members"),
            ])
            ->orderBy('t.id')->get();

        $affected = [];
        foreach ($rows as $row) {
            $level = $row->platform_min_level === null ? 2 : max((int) $row->platform_min_level, (int) ($row->own_min_level ?? 0));
            $changes = $method === SignInSecurity::EMAIL_CODE ? $level >= 2 : ($level >= 3 || ($level === 2 && ! $email));
            if ($changes) {
                $affected[] = ['id' => (int) $row->id, 'name' => $row->name, 'members' => (int) $row->members];
            }
        }

        return $affected;
    }

    /** The super admins' own minimum (S3). */
    public function setSuperAdminMinimum(User $actor, int $level): ?AuditEvent
    {
        $this->requireSuperAdmin($actor);
        $this->requireLevel($level);

        return DB::transaction(function () use ($actor, $level): ?AuditEvent {
            $row = PlatformSecuritySettings::query()->whereKey(1)->lockForUpdate()->firstOrFail();
            $from = (int) $row->super_admin_min_level;
            if ($from === $level) {
                return null;
            }
            $row->super_admin_min_level = $level;
            $row->updated_by_user_id = $actor->getKey();
            $row->updated_at = now();
            $row->save();

            return Audit::record('sign_in_minimum.changed', null, $actor, 'user', null, null,
                ['scope' => 'super_admins', 'from' => $from, 'to' => $level]);
        });
    }

    /** The platform's choice for an organisation, set by a super admin (FR-913, FR-934). */
    public function setPlatformMinimum(User $actor, Tenant $tenant, int $level): ?AuditEvent
    {
        $this->requireSuperAdmin($actor);
        $this->requireLevel($level);

        return DB::transaction(function () use ($actor, $tenant, $level): ?AuditEvent {
            $row = $this->settingsRow($tenant);
            $from = (int) $row->platform_min_level;
            if ($from === $level) {
                return null;
            }
            $row->platform_min_level = $level;
            $row->updated_by_user_id = $actor->getKey();
            $row->updated_at = now();
            $row->save();

            return Audit::record('sign_in_minimum.changed', $tenant->getKey(), $actor, 'user', 'tenant', $tenant->getKey(),
                ['scope' => 'platform', 'from' => $from, 'to' => $level]);
        });
    }

    /**
     * The organisation's own choice, set by someone who holds `security.manage` there (FR-934). It can be raised and
     * lowered, and never goes below the platform's. null takes the choice away.
     */
    public function setOwnMinimum(User $actor, Tenant $tenant, ?int $level): ?AuditEvent
    {
        if ($level !== null) {
            $this->requireLevel($level);
        }

        return DB::transaction(function () use ($actor, $tenant, $level): ?AuditEvent {
            if (! in_array(Permission::SecurityManage->value, $actor->capabilitiesNow($tenant), true)) {
                throw new SignInRefused(__('You may not change this organisation\'s sign-in security.'));
            }
            $row = $this->settingsRow($tenant);
            if ($level !== null && $level < (int) $row->platform_min_level) {
                throw new SignInRefused(
                    __('The platform requires at least level :level for this organisation. Your choice cannot be lower.', ['level' => $row->platform_min_level]),
                    'own_min_level',
                );
            }
            $from = (int) ($row->own_min_level ?? 0);
            if ($from === (int) ($level ?? 0)) {
                return null;
            }
            $row->own_min_level = $level;
            $row->updated_by_user_id = $actor->getKey();
            $row->updated_at = now();
            $row->save();

            return Audit::record('sign_in_minimum.changed', $tenant->getKey(), $actor, 'user', 'tenant', $tenant->getKey(),
                ['scope' => 'own', 'from' => $from, 'to' => (int) ($level ?? 0)]);
        });
    }

    private function settingsRow(Tenant $tenant): TenantSecuritySettings
    {
        return TenantSecuritySettings::query()->where('tenant_id', $tenant->getKey())->lockForUpdate()->firstOrFail();
    }

    private function requireSuperAdmin(User $actor): void
    {
        if (! $actor->isSuperAdmin()) {
            throw new SignInRefused(__('Only a super admin can change the platform\'s sign-in security.'));
        }
    }

    private function requireLevel(int $level): void
    {
        if ($level < 1 || $level > 3) {
            throw new SignInRefused(__('The level is 1, 2 or 3.'));
        }
    }

    private function passwordIsRight(User $actor, ?string $password): bool
    {
        return is_string($password) && $password !== '' && Hash::check($password, $actor->getAuthPassword());
    }
}
