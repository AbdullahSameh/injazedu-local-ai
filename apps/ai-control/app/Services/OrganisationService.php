<?php

namespace App\Services;

use App\Models\AuditEvent;
use App\Models\Tenant;
use App\Models\User;
use App\Support\Audit;
use Illuminate\Database\QueryException;
use Illuminate\Support\Facades\DB;

/**
 * Organisations, from the Platform screen (PF-M3.1 T941, FR-913…FR-915, P4, P5). The database does the refusing, whatever the
 * route: a real organisation waits for row-level security, a reserved address is a CHECK, and an unknown time zone fails in
 * `tenant_checked`. This service turns each into a message and writes the audit event in the same transaction. The
 * panel's database user can add an organisation and change its name, status, language and time zone, and nothing else.
 * There is no delete, and the address never changes.
 */
final class OrganisationService
{
    public function create(User $actor, string $slug, string $name, string $locale, string $timezone, bool $synthetic): Tenant
    {
        $this->checkActor($actor);

        return $this->guarded(function () use ($actor, $slug, $name, $locale, $timezone, $synthetic) {
            return DB::transaction(function () use ($actor, $slug, $name, $locale, $timezone, $synthetic) {
                $tenant = new Tenant;
                $tenant->slug = $slug;
                $tenant->name = trim($name);
                $tenant->default_locale = $locale;
                $tenant->timezone = $timezone;
                $tenant->is_synthetic = $synthetic;
                $tenant->saveOrFail();
                // The starting roles, their permissions and the sign-in settings come from the database (`tenant_started`).
                $this->record('tenant.created', $tenant, $actor, ['synthetic' => $synthetic]);

                return $tenant->refresh();
            });
        });
    }

    /**
     * @param  array{name?: string, default_locale?: string, timezone?: string}  $changes
     * @return AuditEvent|null null when nothing changed
     */
    public function update(User $actor, Tenant $tenant, array $changes): ?AuditEvent
    {
        $this->checkActor($actor);

        return $this->guarded(fn () => DB::transaction(function () use ($actor, $tenant, $changes) {
            $row = Tenant::whereKey($tenant->getKey())->lockForUpdate()->firstOrFail();
            if (isset($changes['name'])) {
                $changes['name'] = trim($changes['name']);
            }
            $changed = [];
            foreach (['name', 'default_locale', 'timezone'] as $field) {
                if (array_key_exists($field, $changes) && $row->{$field} !== $changes[$field]) {
                    $row->{$field} = $changes[$field];
                    $changed[$field] = true;
                }
            }
            if ($changed === []) {
                return null;
            }
            $row->saveOrFail();

            return $this->record('tenant.updated', $row, $actor, $changed);
        }));
    }

    public function suspend(User $actor, Tenant $tenant): AuditEvent
    {
        return $this->setStatus($actor, $tenant, 'active', 'suspended');
    }

    public function reactivate(User $actor, Tenant $tenant): AuditEvent
    {
        return $this->setStatus($actor, $tenant, 'suspended', 'active');
    }

    /** The people who would be refused on their next request. */
    public function activeMembers(Tenant $tenant): int
    {
        return DB::table('tenant_memberships')->where('tenant_id', $tenant->getKey())->where('status', 'active')->count();
    }

    private function setStatus(User $actor, Tenant $tenant, string $from, string $to): AuditEvent
    {
        $this->checkActor($actor);

        return DB::transaction(function () use ($actor, $tenant, $from, $to) {
            $row = Tenant::whereKey($tenant->getKey())->lockForUpdate()->firstOrFail();
            if ($row->status !== $from) {
                throw new OrganisationRefused($to === 'suspended'
                    ? __('This organisation is already suspended.')
                    : __('This organisation is already active.'));
            }
            $row->status = $to;
            $row->saveOrFail();

            return $this->record('tenant.status_changed', $row, $actor, ['from' => $from, 'to' => $to]);
        });
    }

    private function checkActor(User $actor): void
    {
        if (! $actor->isSuperAdmin()) {
            throw new OrganisationRefused(__('Only a super admin can manage organisations.'));
        }
    }

    private function record(string $action, Tenant $tenant, User $actor, array $metadata): AuditEvent
    {
        return Audit::record($action, $tenant->getKey(), $actor, 'user', 'tenant', $tenant->getKey(), $metadata);
    }

    /** Turn the database's refusals into messages. Nothing the database says is shown as it is. */
    private function guarded(callable $change): mixed
    {
        try {
            return $change();
        } catch (QueryException $e) {
            $message = $e->getMessage();
            if (str_contains($message, 'tenant_rls_missing')) {
                throw new OrganisationRefused(
                    __('A real organisation cannot be created until row-level security exists (PF-M5). Create a test organisation.'),
                    'is_synthetic',
                );
            }
            if (str_contains($message, 'ck_tenant_slug_reserved')) {
                throw new OrganisationRefused(__('This address is reserved. Choose another.'), 'slug');
            }
            if (str_contains($message, 'tenants_slug_key')) {
                throw new OrganisationRefused(__('This address is already used.'), 'slug');
            }
            if (str_contains($message, 'tenants_slug_check')) {
                throw new OrganisationRefused(__('The address uses 3 to 40 lowercase letters, digits and single hyphens.'), 'slug');
            }
            if (str_contains($message, 'tenants_name_check')) {
                throw new OrganisationRefused(__('The name must be 1 to 120 characters.'), 'name');
            }
            if (str_contains($message, 'time zone') || str_contains($message, 'timezone')) {
                throw new OrganisationRefused(__('Unknown time zone.'), 'timezone');
            }

            throw $e;
        }
    }
}
