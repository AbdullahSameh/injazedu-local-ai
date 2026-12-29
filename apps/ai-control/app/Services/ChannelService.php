<?php

namespace App\Services;

use App\Models\AuditEvent;
use App\Models\ChannelNumber;
use App\Models\ChannelToken;
use App\Models\Tenant;
use App\Models\User;
use App\Models\VaultSecret;
use App\Models\WhatsappAccount;
use App\Models\WhatsappConnection;
use App\Support\Audit;
use Illuminate\Support\Facades\DB;
use SensitiveParameter;

/**
 * An organisation's WhatsApp accounts, their connections and access tokens, and its numbers (PF-M4b FR-1405…FR-1411, specs/022
 * contracts/channels-panel.md A). Every row is looked up by its organisation, and every use of an app or a token is held to the
 * organisation by a foreign key as well.
 *
 * Each act locks the account it changes, then the number, so two people wait for each other (A9). A number follows its account in
 * the database itself: whether it is confirmed, and whether it is suspended.
 */
final class ChannelService
{
    public function __construct(private readonly SecretService $secrets) {}

    /** A3: the account, and the connection that sends. What a super admin adds is confirmed at once, for ever. */
    public function addAccount(User $actor, Tenant $tenant, string $name, string $wabaId, int $appId, ?int $tokenId = null): WhatsappAccount
    {
        $name = ChannelRules::name($name);
        $wabaId = ChannelRules::metaId($wabaId, 'waba_id');

        return ChannelRules::act(function () use ($actor, $tenant, $name, $wabaId, $appId, $tokenId): WhatsappAccount {
            ChannelRules::requireManager($actor, $tenant);
            ChannelRules::requireApp($tenant, $appId);
            $this->refuseTakenAccount($wabaId, $tenant);
            $account = new WhatsappAccount;
            $account->tenant_id = $tenant->getKey();
            $account->waba_id = $wabaId;
            $account->name = $name;
            $account->created_by_user_id = $actor->getKey();
            $account->saveOrFail();
            if ($actor->isSuperAdmin()) {
                $this->confirm($account, $actor);
            }
            $this->connection($actor, $account, $appId, $tokenId, true);
            $this->record('whatsapp_account.added', $tenant->getKey(), $actor, 'whatsapp_account', $account->getKey(), [
                'app_id' => $appId, 'confirmed' => $actor->isSuperAdmin(),
            ]);

            return $account->refresh();
        });
    }

    /** A5: the ID only while the account is not confirmed. Returns null when nothing changed. */
    public function changeAccount(User $actor, Tenant $tenant, int $accountId, string $name, string $wabaId): ?AuditEvent
    {
        $name = ChannelRules::name($name);
        $wabaId = ChannelRules::metaId($wabaId, 'waba_id');

        return ChannelRules::act(function () use ($actor, $tenant, $accountId, $name, $wabaId): ?AuditEvent {
            $account = $this->account($actor, $tenant, $accountId);
            $changed = array_filter(['renamed' => $account->name !== $name, 'waba_id' => $account->waba_id !== $wabaId]);
            if ($changed === []) {
                return null;
            }
            if (isset($changed['waba_id'])) {
                if ($account->isConfirmed()) {
                    throw new ChannelRefused(__('The ID of a confirmed account cannot be changed.'), 'waba_id');
                }
                $this->refuseTakenAccount($wabaId, $tenant);
            }
            $account->name = $name;
            $account->waba_id = $wabaId;
            $account->saveOrFail();

            return $this->record('whatsapp_account.changed', $tenant->getKey(), $actor, 'whatsapp_account', $account->getKey(), $changed);
        });
    }

    /**
     * FR-1406, EC-4, A10: a super admin has compared `$shownWabaId` with the one in the organisation's Meta business, so only
     * that one is confirmed. The database lets one organisation in the whole system have it, for ever (D-PF-161).
     */
    public function confirmAccount(User $actor, WhatsappAccount $account, string $shownWabaId): AuditEvent
    {
        return ChannelRules::act(function () use ($actor, $account, $shownWabaId): AuditEvent {
            if (! $actor->isSuperAdmin()) {
                throw new ChannelRefused(__('Only a super admin can confirm an account.'));
            }
            $row = $this->locked($account);
            if ($row->isConfirmed()) {
                throw new ChannelRefused(__('This account is already confirmed.'));
            }
            if ($row->waba_id !== $shownWabaId) {
                throw new ChannelRefused(__('The ID was changed in the meantime. Compare it again.'));
            }
            // Its numbers change with it, so they are taken in the order of all other acts.
            ChannelRules::awaitNumbers($row->tenant_id);
            $this->confirm($row, $actor);
            ChannelRules::lookAgain($row->tenant_id);

            return $this->record('whatsapp_account.confirmed', $row->tenant_id, $actor, 'whatsapp_account', $row->getKey());
        });
    }

    /**
     * FR-1446: from this moment nothing is stored for the account, and no reply is begun. One that is being sent may still arrive.
     * The account stays the organisation's.
     */
    public function suspendAccount(User $actor, WhatsappAccount $account): AuditEvent
    {
        return $this->setSuspended($actor, $account, true);
    }

    public function resumeAccount(User $actor, WhatsappAccount $account): AuditEvent
    {
        return $this->setSuspended($actor, $account, false);
    }

    /** A7: a second app for the same account. It sends only if no other connection does. */
    public function connect(User $actor, Tenant $tenant, int $accountId, int $appId, ?int $tokenId = null): AuditEvent
    {
        return ChannelRules::act(function () use ($actor, $tenant, $accountId, $appId, $tokenId): AuditEvent {
            $account = $this->account($actor, $tenant, $accountId);
            ChannelRules::requireApp($tenant, $appId);
            $sends = ! $this->open($account)->where('for_sending', true)->exists();
            $connection = $this->connection($actor, $account, $appId, $tokenId, $sends);
            ChannelRules::lookAgain($tenant->getKey());

            return $this->recordConnection('whatsapp_connection.added', $connection, $actor);
        });
    }

    /** With null the connection has no access token any more. Returns null when nothing changed. */
    public function chooseToken(User $actor, Tenant $tenant, int $connectionId, ?int $tokenId): ?AuditEvent
    {
        return ChannelRules::act(function () use ($actor, $tenant, $connectionId, $tokenId): ?AuditEvent {
            $connection = $this->openConnection($actor, $tenant, $connectionId);
            if ($connection->token_id === $tokenId) {
                return null;
            }
            $this->requireToken($tenant, $connection->app_id, $tokenId);
            $connection->token_id = $tokenId;
            $connection->saveOrFail();
            $value = $tokenId === null ? null
                : VaultSecret::query()->where('tenant_id', $tenant->getKey())->where('token_id', $tokenId)->current()->value('fingerprint');

            return $this->recordConnection('whatsapp_connection.token_changed', $connection, $actor,
                $value === null ? [] : ['fingerprint' => $value]);
        });
    }

    /** A7: exactly one open connection sends. Returns null when it already was this one. */
    public function chooseSending(User $actor, Tenant $tenant, int $connectionId): ?AuditEvent
    {
        return ChannelRules::act(function () use ($actor, $tenant, $connectionId): ?AuditEvent {
            $connection = $this->openConnection($actor, $tenant, $connectionId);
            if ($connection->for_sending) {
                return null;
            }
            $this->sendThrough($connection);

            return $this->recordConnection('whatsapp_connection.sending_chosen', $connection, $actor);
        });
    }

    /** A7: if the one that sends ends beside others, the person says which of them sends from then on. */
    public function endConnection(User $actor, Tenant $tenant, int $connectionId, ?int $nextId = null): AuditEvent
    {
        return ChannelRules::act(function () use ($actor, $tenant, $connectionId, $nextId): AuditEvent {
            $connection = $this->openConnection($actor, $tenant, $connectionId);
            ChannelRules::awaitNumbers($tenant->getKey());
            $others = $this->open($connection->account)->whereKeyNot($connection->getKey());
            if ($connection->for_sending && (clone $others)->exists()) {
                $next = $nextId === null ? null : (clone $others)->find($nextId);
                $this->sendThrough($next ?? throw new ChannelRefused(__('Choose first through which other app it sends.'), 'next_id'));
                $this->recordConnection('whatsapp_connection.sending_chosen', $next, $actor);
            }
            WhatsappConnection::query()->whereKey($connection->getKey())
                ->update(['for_sending' => false, 'ended_at' => DB::raw('now()'), 'ended_by_user_id' => $actor->getKey()]);

            return $this->recordConnection('whatsapp_connection.ended', $connection, $actor);
        });
    }

    /** FR-1407: the place of a token, with its first value. Its connections are chosen afterwards. */
    public function addToken(
        User $actor,
        Tenant $tenant,
        int $appId,
        #[SensitiveParameter] string $typed,
        ?string $expiresOn = null,
    ): ChannelToken {
        SecretService::cleaned($typed);

        return ChannelRules::act(function () use ($actor, $tenant, $appId, $typed, $expiresOn): ChannelToken {
            ChannelRules::requireManager($actor, $tenant);
            ChannelRules::requireApp($tenant, $appId);
            $token = new ChannelToken;
            $token->tenant_id = $tenant->getKey();
            $token->app_id = $appId;
            $token->created_by_user_id = $actor->getKey();
            $token->saveOrFail();
            $this->secrets->set($actor, $tenant, $token, $typed, expiresOn: $expiresOn);

            return $token;
        });
    }

    /** A4: sending is off, and cannot be switched on before CM-M2. */
    public function addNumber(User $actor, Tenant $tenant, string $name, string $externalId, int $accountId, string $timezone): ChannelNumber
    {
        $name = ChannelRules::name($name);
        $externalId = ChannelRules::metaId($externalId, 'external_id');
        self::checkTimezone($timezone);

        return ChannelRules::act(function () use ($actor, $tenant, $name, $externalId, $accountId, $timezone): ChannelNumber {
            $account = $this->account($actor, $tenant, $accountId);
            $this->refuseTakenNumber($externalId, $tenant);
            $number = new ChannelNumber;
            $number->tenant_id = $tenant->getKey();
            $number->provider = ChannelNumber::PROVIDER;
            $number->external_id = $externalId;
            $number->display_name = $name;
            $number->timezone = $timezone;
            $number->whatsapp_account_id = $account->getKey();
            $number->account_in_use = $account->in_use;
            $number->saveOrFail();
            ChannelRules::lookAgain($tenant->getKey());
            $this->recordNumber('channel_number.added', $number, $actor, ['account_id' => $account->getKey()]);

            return $number->refresh();
        });
    }

    /** A5: the ID only while the number has no conversation. Returns null when nothing changed. */
    public function changeNumber(User $actor, Tenant $tenant, int $numberId, string $name, string $externalId, int $accountId, string $timezone): ?AuditEvent
    {
        $name = ChannelRules::name($name);
        $externalId = ChannelRules::metaId($externalId, 'external_id');
        self::checkTimezone($timezone);

        return ChannelRules::act(function () use ($actor, $tenant, $numberId, $name, $externalId, $accountId, $timezone): ?AuditEvent {
            $account = $this->account($actor, $tenant, $accountId);
            $number = $this->number($actor, $tenant, $numberId);
            $changed = array_filter([
                'renamed' => $number->display_name !== $name,
                'external_id' => $number->external_id !== $externalId,
                'account_id' => $number->whatsapp_account_id !== $account->getKey(),
                'timezone' => $number->timezone !== $timezone,
            ]);
            if ($changed === []) {
                return null;
            }
            if (isset($changed['external_id'])) {
                if (DB::table('channel_threads')->where('tenant_id', $tenant->getKey())->where('channel_account_id', $numberId)->exists()) {
                    throw new ChannelRefused(__('This number has conversations, so its ID cannot be changed.'), 'external_id');
                }
                $this->refuseTakenNumber($externalId, $tenant);
            }
            $number->display_name = $name;
            $number->external_id = $externalId;
            $number->whatsapp_account_id = $account->getKey();
            $number->account_in_use = $account->in_use;
            $number->timezone = $timezone;
            $number->saveOrFail();
            if (isset($changed['external_id']) || isset($changed['account_id'])) {
                ChannelRules::lookAgain($tenant->getKey());
            }

            return $this->recordNumber('channel_number.changed', $number, $actor,
                isset($changed['account_id']) ? [...$changed, 'account_id' => $account->getKey()] : $changed);
        });
    }

    /** FR-1410: only sending stops. */
    public function pause(User $actor, Tenant $tenant, int $numberId): AuditEvent
    {
        return $this->setStatus($actor, $tenant, $numberId, ['active'], 'paused', 'channel_number.paused');
    }

    public function resume(User $actor, Tenant $tenant, int $numberId): AuditEvent
    {
        return $this->setStatus($actor, $tenant, $numberId, ['paused'], 'active', 'channel_number.resumed');
    }

    /** FR-1410: it neither sends nor receives. Its conversations stay. */
    public function disconnect(User $actor, Tenant $tenant, int $numberId): AuditEvent
    {
        return $this->setStatus($actor, $tenant, $numberId, ['active', 'paused', 'restricted'], 'disconnected', 'channel_number.disconnected');
    }

    public function connectAgain(User $actor, Tenant $tenant, int $numberId): AuditEvent
    {
        return $this->setStatus($actor, $tenant, $numberId, ['disconnected'], 'active', 'channel_number.connected');
    }

    private function setSuspended(User $actor, WhatsappAccount $account, bool $suspended): AuditEvent
    {
        return ChannelRules::act(function () use ($actor, $account, $suspended): AuditEvent {
            ChannelRules::requireSuperAdmin($actor);
            $row = $this->locked($account);
            if (! $row->isConfirmed()) {
                throw new ChannelRefused(__('This account is not confirmed.'));
            }
            if ($row->isSuspended() === $suspended) {
                throw new ChannelRefused($suspended ? __('This account is already suspended.') : __('This account is not suspended.'));
            }
            ChannelRules::awaitNumbers($row->tenant_id);
            // Its numbers follow in the same statement (research F114), so none of them receives in between.
            WhatsappAccount::query()->whereKey($row->getKey())->update(['suspended_at' => $suspended ? DB::raw('now()') : null]);
            if (! $suspended) {
                ChannelRules::lookAgain($row->tenant_id);
            }

            return $this->record($suspended ? 'whatsapp_account.suspended' : 'whatsapp_account.resumed', $row->tenant_id, $actor,
                'whatsapp_account', $row->getKey());
        });
    }

    /** Of any organisation: for the acts of a super admin. */
    private function locked(WhatsappAccount $account): WhatsappAccount
    {
        return WhatsappAccount::query()->whereKey($account->getKey())->lock('for no key update')->firstOrFail();
    }

    private function confirm(WhatsappAccount $account, User $by): void
    {
        WhatsappAccount::query()->whereKey($account->getKey())->update([
            'confirmed_at' => DB::raw('now()'), 'confirmed_by' => 'super_admin', 'confirmed_by_user_id' => $by->getKey(),
        ]);
    }

    /** @param list<string> $from */
    private function setStatus(User $actor, Tenant $tenant, int $numberId, array $from, string $to, string $action): AuditEvent
    {
        return ChannelRules::act(function () use ($actor, $tenant, $numberId, $from, $to, $action): AuditEvent {
            $number = $this->number($actor, $tenant, $numberId);
            if (! in_array($number->status, $from, true)) {
                throw new ChannelRefused(__('The number is :state now.', ['state' => $number->stateLabel()]));
            }
            $received = $number->status !== 'disconnected';
            $number->status = $to;
            $number->saveOrFail();
            if (! $received) {
                ChannelRules::lookAgain($tenant->getKey());
            }

            return $this->recordNumber($action, $number, $actor);
        });
    }

    /** Locked, and only if it is this organisation's. */
    private function account(User $actor, Tenant $tenant, int $id): WhatsappAccount
    {
        ChannelRules::requireManager($actor, $tenant);

        return WhatsappAccount::query()->where('tenant_id', $tenant->getKey())->whereKey($id)->lock('for no key update')->first()
            ?? throw new ChannelRefused(__('You cannot manage channels here.'));
    }

    private function number(User $actor, Tenant $tenant, int $id): ChannelNumber
    {
        ChannelRules::requireManager($actor, $tenant);

        return ChannelNumber::query()->where('tenant_id', $tenant->getKey())->where('provider', ChannelNumber::PROVIDER)
            ->whereKey($id)->lock('for no key update')->first()
            ?? throw new ChannelRefused(__('You cannot manage channels here.'));
    }

    /** An open connection, with its account locked, so that the choice of the one that sends has one writer. */
    private function openConnection(User $actor, Tenant $tenant, int $id): WhatsappConnection
    {
        $accountId = WhatsappConnection::query()->where('tenant_id', $tenant->getKey())->whereKey($id)->value('whatsapp_account_id');
        $account = $this->account($actor, $tenant, (int) $accountId);

        return $this->open($account)->find($id) ?? throw new ChannelRefused(__('This connection has ended.'));
    }

    /** @return \Illuminate\Database\Eloquent\Builder<WhatsappConnection> */
    private function open(WhatsappAccount $account): \Illuminate\Database\Eloquent\Builder
    {
        return WhatsappConnection::query()->where('tenant_id', $account->tenant_id)
            ->where('whatsapp_account_id', $account->getKey())->whereNull('ended_at');
    }

    private function connection(User $actor, WhatsappAccount $account, int $appId, ?int $tokenId, bool $sends): WhatsappConnection
    {
        $this->requireToken(Tenant::query()->findOrFail($account->tenant_id), $appId, $tokenId);
        $connection = new WhatsappConnection;
        $connection->tenant_id = $account->tenant_id;
        $connection->whatsapp_account_id = $account->getKey();
        $connection->app_id = $appId;
        $connection->token_id = $tokenId;
        $connection->for_sending = $sends;
        $connection->created_by_user_id = $actor->getKey();
        $connection->saveOrFail();

        return $connection;
    }

    private function sendThrough(WhatsappConnection $connection): void
    {
        WhatsappConnection::query()->where('tenant_id', $connection->tenant_id)
            ->where('whatsapp_account_id', $connection->whatsapp_account_id)->whereNull('ended_at')->where('for_sending', true)
            ->update(['for_sending' => false]);
        WhatsappConnection::query()->whereKey($connection->getKey())->update(['for_sending' => true]);
    }

    private function requireToken(Tenant $tenant, int $appId, ?int $tokenId): void
    {
        if ($tokenId !== null && ! ChannelToken::query()->whereKey($tokenId)
            ->where('tenant_id', $tenant->getKey())->where('app_id', $appId)->exists()) {
            throw new ChannelRefused(__('This access token belongs to another app.'), 'token_id');
        }
    }

    /** A6: an ID that another organisation has, confirmed. The person is not told where it is. */
    private function refuseTakenAccount(string $wabaId, Tenant $tenant): void
    {
        if (WhatsappAccount::query()->where('waba_id', $wabaId)
            ->where(fn ($query) => $query->whereNotNull('confirmed_at')->orWhere('tenant_id', $tenant->getKey()))->exists()) {
            throw new ChannelRefused(__('This account is already registered.'), 'waba_id');
        }
    }

    /** Only within the organisation: nobody checks a number, so one typed elsewhere says nothing (FR-1406). */
    private function refuseTakenNumber(string $externalId, Tenant $tenant): void
    {
        if (ChannelNumber::query()->where('tenant_id', $tenant->getKey())->where('provider', ChannelNumber::PROVIDER)
            ->where('external_id', $externalId)->exists()) {
            throw new ChannelRefused(__('This number is already registered.'), 'external_id');
        }
    }

    private static function checkTimezone(string $timezone): void
    {
        if (! in_array($timezone, timezone_identifiers_list(), true)) {
            throw new ChannelRefused(__('Unknown time zone.'), 'timezone');
        }
    }

    /** @param array<string, mixed> $metadata */
    private function record(string $action, int $tenantId, User $actor, string $subject, int $subjectId, array $metadata = []): AuditEvent
    {
        return Audit::record($action, $tenantId, $actor, 'user', $subject, $subjectId, $metadata);
    }

    /** @param array<string, mixed> $more */
    private function recordConnection(string $action, WhatsappConnection $connection, User $actor, array $more = []): AuditEvent
    {
        return $this->record($action, $connection->tenant_id, $actor, 'whatsapp_connection', $connection->getKey(), [
            'account_id' => $connection->whatsapp_account_id, 'app_id' => $connection->app_id, ...$more,
        ]);
    }

    /** @param array<string, mixed> $metadata */
    private function recordNumber(string $action, ChannelNumber $number, User $actor, array $metadata = []): AuditEvent
    {
        return $this->record($action, $number->tenant_id, $actor, 'channel_number', $number->getKey(), $metadata);
    }
}
