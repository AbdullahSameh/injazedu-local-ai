<?php

namespace App\Support;

use App\Models\ChannelNumber;
use App\Models\WebhookAddress;
use App\Models\WhatsappAccount;
use App\Models\WhatsappConnection;
use Illuminate\Database\Eloquent\Builder;
use Illuminate\Support\Collection;

/**
 * What an act on a channel would stop, by name, for the question before it (PF-M4b FR-1404, specs/022
 * contracts/channels-panel.md C): the accounts that use it now, each with its numbers. For several organisations each has a line
 * of its own, because an account's name is what its owner typed, and could look like another organisation's.
 */
final class ChannelImpact
{
    /** Of one organisation, or of all of them when a super admin acts on a platform app. */
    public static function ofApp(int $appId, ?int $tenantId = null): string
    {
        $accounts = WhatsappAccount::query()
            ->whereHas('connections', fn (Builder $query) => $query->where('app_id', $appId)->whereNull('ended_at')
                ->whereExists(fn ($query) => $query->from('meta_app_access as x')->whereColumn('x.app_id', 'whatsapp_connections.app_id')
                    ->whereColumn('x.tenant_id', 'whatsapp_connections.tenant_id')->whereNull('x.ended_at')))
            ->when($tenantId, fn (Builder $query) => $query->where('tenant_id', $tenantId))
            ->with(['numbers' => self::living(...), 'tenant'])->orderBy('tenant_id')->orderBy('id')->get();

        return self::listed($accounts, withOrganisation: $tenantId === null);
    }

    /** A dedicated address belongs to one organisation; the main one serves everybody on the app. */
    public static function ofAddress(WebhookAddress $address): string
    {
        return self::ofApp($address->app_id, $address->ownerId());
    }

    public static function ofConnection(WhatsappConnection $connection): string
    {
        return self::ofAccount($connection->account);
    }

    public static function ofAccount(WhatsappAccount $account): string
    {
        return self::listed(collect([$account->load(['numbers' => self::living(...)])]));
    }

    private static function living($query): void
    {
        $query->where('status', '<>', 'disconnected')->orderBy('id');
    }

    /** @param Collection<int, WhatsappAccount> $accounts */
    private static function listed(Collection $accounts, bool $withOrganisation = false): string
    {
        $comma = app()->isLocale('ar') ? '، ' : ', ';
        if ($accounts->isEmpty()) {
            return __('nothing yet');
        }
        $named = fn (Collection $some): string => $some->map(function (WhatsappAccount $account) use ($comma): string {
            $numbers = $account->numbers->map(fn (ChannelNumber $number): string => AuditNames::isolated($number->display_name))->implode($comma);

            return AuditNames::isolated($account->name).($numbers === '' ? '' : " ({$numbers})");
        })->implode($comma);

        return ! $withOrganisation ? $named($accounts) : $accounts->groupBy('tenant_id')
            ->map(fn (Collection $theirs): string => "\n".AuditNames::isolated($theirs[0]->tenant->name).': '.$named($theirs))->implode('');
    }
}
