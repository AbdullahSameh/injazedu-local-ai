<?php

namespace App\Services;

use App\Models\ChannelNumber;
use App\Models\MetaApp;
use App\Models\MetaAppAccess;
use App\Models\Tenant;
use App\Models\User;
use App\Models\WebhookAddress;
use App\Models\WhatsappAccount;
use App\Models\WhatsappConnection;
use App\Support\Permission;
use App\Support\VaultHasNoKey;
use Illuminate\Database\Eloquent\Builder;
use Illuminate\Database\QueryException;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Log;

/**
 * What the services of the channels share (PF-M4b, specs/022 contracts/channels-panel.md A; CM-M2, 023 D): who may act on whose
 * things, and how a refusal of the database is said.
 */
final class ChannelRules
{
    /** What the database calls it, the sentence, and the field, if it belongs to one. */
    private const REFUSALS = [
        'uq_meta_app"' => ['This App ID is already registered.', 'meta_app_id'],
        'uq_whatsapp_account_own' => ['This account is already registered.', 'waba_id'],
        'uq_whatsapp_account_confirmed' => ['This account is already registered.', 'waba_id'],
        'uq_channel_account_own' => ['This number is already registered.', 'external_id'],
        'uq_channel_number_confirmed' => ['This number is already registered.', 'external_id'],
        'not_confirmed_by_meta' => ['Test the connection first. Meta must confirm the account, at most 15 minutes ago.', null],
        'number_not_listed' => ['Meta does not list this number for the account. Test the connection to read the list again.', 'external_id'],
        'number_not_connected' => ['Connect the account and the number first.', null],
        'account_not_connected' => ['Connect the account first.', 'account'],
        'address_not_ready' => ['The app secret and the verify token must be in use first.', null],
        'uq_meta_question_open' => ['Wait 10 seconds before the next question.', null],
        'confirmed_account_fixed' => ['The ID of a confirmed account cannot be changed.', 'waba_id'],
        'uq_whatsapp_connection"' => ['The account is already connected through this app.', 'app_id'],
    ];

    public static function requireSuperAdmin(User $actor): void
    {
        if (! $actor->isSuperAdmin()) {
            throw new ChannelRefused(__('Only a super admin can do this.'));
        }
    }

    /**
     * The person may act on something of `$ownerId`, on the page of `$tenant`. Without an organisation it is the platform's,
     * and a super admin's alone. Something of another organisation gets the same answer as something that does not exist.
     */
    public static function requireOwner(User $actor, ?Tenant $tenant, ?int $ownerId): void
    {
        if ($tenant === null) {
            self::requireSuperAdmin($actor);
        }
        if ($tenant?->getKey() !== $ownerId
            || ($tenant !== null && ! in_array(Permission::ChannelsManage->value, $actor->capabilitiesNow($tenant), true))) {
            throw new ChannelRefused(__('You cannot manage channels here.'));
        }
    }

    public static function requireManager(User $actor, Tenant $tenant): void
    {
        self::requireOwner($actor, $tenant, $tenant->getKey());
    }

    /** Locked, and only if it is this organisation's. */
    public static function account(User $actor, Tenant $tenant, int $id): WhatsappAccount
    {
        self::requireManager($actor, $tenant);

        return WhatsappAccount::query()->where('tenant_id', $tenant->getKey())->whereKey($id)->lock('for no key update')->first()
            ?? throw new ChannelRefused(__('You cannot manage channels here.'));
    }

    /** The same for a number. */
    public static function number(User $actor, Tenant $tenant, int $id): ChannelNumber
    {
        self::requireManager($actor, $tenant);

        return ChannelNumber::query()->where('tenant_id', $tenant->getKey())->where('provider', ChannelNumber::PROVIDER)
            ->whereKey($id)->lock('for no key update')->first()
            ?? throw new ChannelRefused(__('You cannot manage channels here.'));
    }

    /** An open connection, with its account locked, so that acts on one account run one after the other. */
    public static function openConnection(User $actor, Tenant $tenant, int $id): WhatsappConnection
    {
        $accountId = WhatsappConnection::query()->where('tenant_id', $tenant->getKey())->whereKey($id)->value('whatsapp_account_id');
        $account = self::account($actor, $tenant, (int) $accountId);

        return self::openOf($account)->find($id)?->setRelation('account', $account)
            ?? throw new ChannelRefused(__('This connection has ended.'));
    }

    /** @return Builder<WhatsappConnection> */
    public static function openOf(WhatsappAccount $account): Builder
    {
        return WhatsappConnection::query()->where('tenant_id', $account->tenant_id)
            ->where('whatsapp_account_id', $account->getKey())->whereNull('ended_at');
    }

    /**
     * A9: acts on one app and its secrets run one after the other. Not `FOR UPDATE`: a delivery that is being stored refers to
     * the app's row, and would have to wait.
     */
    public static function locked(MetaApp $app): MetaApp
    {
        return MetaApp::query()->whereKey($app->getKey())->lock('for no key update')->firstOrFail();
    }

    /** The organisation may use the app now. */
    public static function requireApp(Tenant $tenant, int $appId): MetaApp
    {
        $app = MetaApp::query()->whereKey($appId)
            ->whereHas('access', fn ($query) => $query->where('tenant_id', $tenant->getKey())->whereNull('ended_at'))
            ->first();

        return $app ?? throw new ChannelRefused(__('Your organisation cannot use this app.'), 'app_id');
    }

    /**
     * A9, FR-1446: the workers lock a number while they store its messages. Whoever changes whose a message is takes the numbers
     * first: so those on their way are finished, and one that comes later waits and sees the change. All numbers of the
     * organisation, because its messages may come through another account than the number's own (contracts/deliveries.md F6).
     */
    public static function awaitNumbers(int $tenantId): void
    {
        ChannelNumber::query()->where('tenant_id', $tenantId)->orderBy('id')->lock('for no key update')->pluck('id');
    }

    /**
     * U3 (review S1): this organisation can receive again, so what waited is looked at in the next seconds, whatever its age. It may
     * hold a customer's "stop". Only the addresses its own apps and the shared ones have for it.
     */
    public static function lookAgain(int $tenantId): void
    {
        $ids = WebhookAddress::query()
            ->whereIn('app_id', MetaAppAccess::query()->where('tenant_id', $tenantId)->whereNull('ended_at')->select('app_id'))
            ->where(fn ($query) => $query->whereNull('tenant_id')->orWhere('tenant_id', $tenantId))
            ->orderBy('id')->lock('for no key update')->pluck('id');
        WebhookAddress::query()->whereKey($ids)->update(['recheck_requested_at' => DB::raw('clock_timestamp()')]);
    }

    /**
     * Without what nobody can see: it could make two names look the same, or end a name's isolation and go on as another's. The
     * two joiners stay, for Persian and for faces.
     */
    public static function name(string $typed): string
    {
        $seen = preg_replace(['/\s+/u', '/(?![\x{200C}\x{200D}])[\p{Cc}\p{Cf}\x{115F}\x{1160}\x{2800}\x{3164}\x{FFA0}]/u'], [' ', ''], $typed) ?? '';
        $name = trim($seen);
        if (preg_match('/[\p{L}\p{N}\p{P}\p{S}]/u', $name) !== 1 || mb_strlen($name) > 80) {
            throw new ChannelRefused(__('The name must be 1 to 80 characters.'), 'name');
        }

        return $name;
    }

    public static function metaId(string $typed, string $field): string
    {
        $id = trim($typed);
        if (preg_match('/\A[0-9]{5,25}\z/', $id) !== 1) {
            throw new ChannelRefused(__('Enter the ID as Meta shows it: 5 to 25 digits.'), $field);
        }

        return $id;
    }

    /**
     * One act, one transaction. What the database refuses becomes a sentence, and its own text goes nowhere, because it can
     * hold a sealed value or say that another organisation has an ID (S4, N2).
     *
     * @template T
     *
     * @param  callable(): T  $act
     * @return T
     */
    public static function act(callable $act): mixed
    {
        try {
            return DB::transaction($act);
        } catch (VaultHasNoKey) {
            throw new ChannelRefused(__('The server has no key for this secret yet, so it cannot be saved. The operator creates it with the key script.'));
        } catch (QueryException $e) {
            throw self::refusalOf($e); // Without the database's error as the previous one.
        }
    }

    private static function refusalOf(QueryException $e): ChannelRefused
    {
        foreach (self::REFUSALS as $name => [$sentence, $field]) {
            if (str_contains($e->getMessage(), $name)) {
                return new ChannelRefused(__($sentence), $field);
            }
        }
        Log::error('An act on a channel was not saved.', ['sqlstate' => (string) $e->getCode()]);

        return new ChannelRefused(__('It could not be saved. Nothing was changed.'));
    }
}
