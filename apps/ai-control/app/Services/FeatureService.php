<?php

namespace App\Services;

use App\Models\AuditEvent;
use App\Models\Feature;
use App\Models\Tenant;
use App\Models\User;
use App\Support\Audit;
use App\Support\OrganisationAccess;
use Illuminate\Support\Collection;
use Illuminate\Support\Facades\DB;

/**
 * Every change to a feature switch (PF-M3.1 T962, E6, FR-931, FR-932, F1–F3). A feature is on in an organisation when
 * the system switch and the organisation's own row are both on; no row means off. Off for the system wins, and it never
 * touches the organisation rows, so switching the system back on brings each organisation back as it was.
 *
 * Only the super admin switches. A switch hides screens: ingestion, incident opening, alerts and the workers never read
 * it (N1), and nothing here talks to them. Each change writes its `feature.switched` event in the same transaction, and
 * a switch that changes nothing writes nothing.
 */
final class FeatureService
{
    public const ON = 'on';

    public const OFF = 'off';

    /** Off for the whole system, whatever the organisation chose. */
    public const SYSTEM_OFF = 'system_off';

    /** Not offered to this organisation yet (F3): it shows no switch. */
    public const UNAVAILABLE = 'unavailable';

    /** @return Collection<int, Feature> the registered features, in their order */
    public function features(): Collection
    {
        return Feature::query()->orderBy('sort_order')->orderBy('key')->get();
    }

    public function systemIsOn(string $feature): bool
    {
        return (bool) Feature::query()->whereKey($feature)->value('enabled');
    }

    /** The organisation's own row alone: `true`, `false`, or null when it has none (which reads as off). */
    public function organisationRow(Tenant $tenant, string $feature): ?bool
    {
        $value = DB::table('tenant_features')->where('tenant_id', $tenant->getKey())->where('feature_key', $feature)->value('enabled');

        return $value === null ? null : (bool) $value;
    }

    /** One of the four states above, for the screen. */
    public function stateOf(Tenant $tenant, string $feature): string
    {
        if (! OrganisationAccess::availableTo($tenant, $feature)) {
            return self::UNAVAILABLE;
        }
        if (! $this->systemIsOn($feature)) {
            return self::SYSTEM_OFF;
        }

        return $this->organisationRow($tenant, $feature) === true ? self::ON : self::OFF;
    }

    /** Switch a feature for the whole system. Returns null when it already was so. */
    public function switchSystem(User $actor, string $feature, bool $on): ?AuditEvent
    {
        $this->requireSuperAdmin($actor);

        return DB::transaction(function () use ($actor, $feature, $on): ?AuditEvent {
            $row = $this->lockedFeature($feature);
            if ((bool) $row->enabled === $on) {
                return null;
            }
            $row->enabled = $on;
            $row->updated_by_user_id = $actor->getKey();
            $row->updated_at = now();
            $row->saveOrFail();

            return Audit::record('feature.switched', null, $actor, 'user', null, null, ['feature' => $feature, 'enabled' => $on]);
        });
    }

    /** Switch a feature for one organisation. Returns null when its row already says so (no row reads as off). */
    public function switchOrganisation(User $actor, Tenant $tenant, string $feature, bool $on): ?AuditEvent
    {
        $this->requireSuperAdmin($actor);
        if (! OrganisationAccess::availableTo($tenant, $feature)) {
            throw new FeatureRefused(__('This feature is not available to this organisation yet.'));
        }

        return DB::transaction(function () use ($actor, $tenant, $feature, $on): ?AuditEvent {
            // One lock per feature, so two switches never race to insert the organisation's row.
            $this->lockedFeature($feature);
            $row = DB::table('tenant_features')->where('tenant_id', $tenant->getKey())->where('feature_key', $feature)->lockForUpdate()->first();
            if (($row !== null && (bool) $row->enabled === $on) || ($row === null && ! $on)) {
                return null;
            }
            $now = now();
            if ($row === null) {
                DB::table('tenant_features')->insert([
                    'tenant_id' => $tenant->getKey(), 'feature_key' => $feature, 'enabled' => true,
                    'updated_by_user_id' => $actor->getKey(), 'updated_at' => $now,
                ]);
            } else {
                DB::table('tenant_features')->where('id', $row->id)
                    ->update(['enabled' => $on, 'updated_by_user_id' => $actor->getKey(), 'updated_at' => $now]);
            }

            return Audit::record('feature.switched', $tenant->getKey(), $actor, 'user', null, null, ['feature' => $feature, 'enabled' => $on]);
        });
    }

    private function lockedFeature(string $feature): Feature
    {
        $row = Feature::query()->whereKey($feature)->lockForUpdate()->first();
        if (! $row instanceof Feature) {
            throw new FeatureRefused(__('Unknown feature.'));
        }

        return $row;
    }

    private function requireSuperAdmin(User $actor): void
    {
        if (! $actor->isSuperAdmin()) {
            throw new FeatureRefused(__('Only a super admin can switch a feature.'));
        }
    }
}
