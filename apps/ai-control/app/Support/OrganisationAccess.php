<?php

namespace App\Support;

use App\Models\Tenant;
use App\Models\User;
use Filament\Facades\Filament;
use Illuminate\Support\Facades\DB;

/**
 * The one way to ask "may they?" (D-PF-70, X4). `Gate::before` sends every ability with a dot here, and
 * nothing else decides. It says yes only if all of these hold:
 *   1. an organisation is open (no organisation, no answer, a super admin included);
 *   2. the person's set in `tenant_member_capabilities` holds the permission;
 *   3. a permission of a feature needs that feature on for the system and for the organisation;
 *   4. a feature that shows InjazEdu's Telegram data is InjazEdu's alone for now (FR-909).
 *
 * The person's set and the feature switches are read once per request, so a change applies on the next one (X9).
 */
final class OrganisationAccess
{
    /**
     * The features whose screens show InjazEdu's Telegram messages, which have no organisation of their own until PF-M7
     * (FR-909; DE-M1a FR-1127 adds labelling).
     */
    public const INJAZEDU_FEATURES = ['telegram_moderation', 'labelling'];

    public static function allows(?User $user, string $permission): bool
    {
        $tenant = Filament::getTenant();
        if (! $user instanceof User || ! $tenant instanceof Tenant) {
            return false;
        }
        if (! in_array($permission, $user->capabilitiesIn($tenant), true)) {
            return false;
        }
        $feature = self::featureOf($permission);
        if ($feature === null) {
            return true;
        }
        if (! self::availableTo($tenant, $feature)) {
            return false;
        }

        return self::featureIsOn($tenant, $feature);
    }

    /**
     * Whether a feature is offered to the organisation at all. The features above are InjazEdu's alone until PF-M7
     * (FR-909), which removes this one guard. The Features screen shows "not available yet" and no switch otherwise (F3).
     */
    public static function availableTo(Tenant $tenant, string $feature): bool
    {
        return $tenant->slug === 'injazedu' || ! in_array($feature, self::INJAZEDU_FEATURES, true);
    }

    /** The feature a permission belongs to, or null. Read once per request. */
    private static function featureOf(string $permission): ?string
    {
        return self::memo('permission_features', fn (): array => DB::table('capabilities')
            ->pluck('feature_key', 'key')->all())[$permission] ?? null;
    }

    private static function featureIsOn(Tenant $tenant, string $feature): bool
    {
        $on = self::memo("features.{$tenant->getKey()}", fn (): array => DB::table('features as f')
            ->join('tenant_features as t', fn ($join) => $join->on('t.feature_key', 'f.key')->where('t.tenant_id', $tenant->getKey()))
            ->where('f.enabled', true)->where('t.enabled', true)
            ->pluck('f.key')->all());

        return in_array($feature, $on, true);
    }

    /** @param  callable(): array<int|string, mixed>  $load */
    private static function memo(string $key, callable $load): array
    {
        $bag = request()->attributes;
        if (! $bag->has("organisation_access.{$key}")) {
            $bag->set("organisation_access.{$key}", $load());
        }

        return $bag->get("organisation_access.{$key}");
    }
}
