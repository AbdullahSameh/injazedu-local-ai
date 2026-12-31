<?php

namespace App\Support;

use App\Models\ChannelNumber;
use App\Models\ChannelToken;
use App\Models\MessageTemplate;
use App\Models\MetaApp;
use App\Models\MetaAppAccess;
use App\Models\MetaAppLoad;
use App\Models\MetaConnectionState;
use App\Models\MetaNumber;
use App\Models\MetaQuestion;
use App\Models\Tenant;
use App\Models\User;
use App\Models\VaultSecret;
use App\Models\WebhookAddress;
use App\Models\WhatsappAccount;
use App\Models\WhatsappConnection;
use Illuminate\Support\Collection;
use Illuminate\Support\Facades\DB;

/**
 * Everything the pages of the channels show, read once per request with a fixed number of queries (PF-M4b, specs/022
 * contracts/channels-panel.md P, R). It reads the database only.
 *
 * With an organisation it holds that organisation's rows. Of a platform app it then says the name, the App ID and whether it
 * works, and nothing about its secrets or its other organisations (R7).
 */
final class ChannelsOverview
{
    /** @var Collection<int, MetaApp> by id */
    private Collection $apps;

    /** @var array<int, bool> app id => the organisation may use it now */
    private array $given = [];

    /** @var Collection<int, WebhookAddress> */
    private Collection $addresses;

    /** @var Collection<int, VaultSecret> what is not over */
    private Collection $secrets;

    /** @var array<int, string> */
    private array $people = [];

    private function __construct(private readonly ?Tenant $tenant) {}

    public static function ofOrganisation(Tenant $tenant): self
    {
        $overview = new self($tenant);
        $access = MetaAppAccess::query()->where('tenant_id', $tenant->getKey())->with('app')->orderBy('id')->get();
        $overview->apps = $access->pluck('app')->keyBy('id');
        $overview->given = $access->mapWithKeys(fn (MetaAppAccess $row): array => [$row->app_id => $row->ended_at === null])->all();
        $overview->readAddressesAndSecrets();

        return $overview;
    }

    public static function ofPlatformApp(MetaApp $app): self
    {
        $overview = new self(null);
        $overview->apps = collect([$app->getKey() => $app]);
        $overview->given = [$app->getKey() => true];
        $overview->readAddressesAndSecrets();

        return $overview;
    }

    private function readAddressesAndSecrets(): void
    {
        $apps = $this->apps->keys()->all();
        $this->addresses = WebhookAddress::query()->whereIn('app_id', $apps)
            ->when($this->tenant, fn ($query) => $query->where(
                fn ($query) => $query->whereNull('tenant_id')->orWhere('tenant_id', $this->tenant->getKey())))
            ->with('status')->orderByRaw('tenant_id NULLS FIRST')->orderBy('id')->get()
            ->each(fn (WebhookAddress $address) => $address->setRelation('app', $this->apps[$address->app_id]));
        $this->secrets = VaultSecret::query()->whereNull('ended_at')
            ->where(fn ($query) => $query->whereNull('valid_until')->orWhereRaw('valid_until > now()'))
            ->where(fn ($query) => $query->whereIn('app_id', $apps)
                ->orWhereIn('address_id', $this->addresses->modelKeys())
                ->when($this->tenant, fn ($query) => $query->orWhere(
                    fn ($query) => $query->where('tenant_id', $this->tenant->getKey())->whereNotNull('token_id'))))
            ->with('checks')->get();
        $this->people = User::query()->whereKey($this->secrets->pluck('set_by_user_id')->filter()->unique()->all())
            // Somebody from outside is "Platform" to the organisation, as in its history (018 W2).
            ->when($this->tenant, fn ($query) => $query->whereIn('id', AuditNames::membersOf($this->tenant)))
            ->pluck('name', 'id')->all();
    }

    /**
     * One card per app: whether it works, and, if it is managed on this page, its secrets and addresses. An app that was
     * withdrawn is listed while an account still names it.
     *
     * @return list<array<string, mixed>>
     */
    public function apps(): array
    {
        $cards = [];
        foreach ($this->apps as $id => $app) {
            if (! $this->given[$id] && ! $this->connections()->contains('app_id', $id)) {
                continue;
            }
            $managed = $app->owner_tenant_id === $this->tenant?->getKey();
            $secret = $this->current('app_id', $id);
            $cards[] = [
                'app' => $app,
                'managed' => $managed,
                'state' => ChannelStatus::ofApp($app->enabled, $this->given[$id], $secret),
                'secret' => $managed ? $secret : null,
                'former' => $managed ? $this->secrets->where('app_id', $id)->whereNotNull('valid_until')->first() : null,
                'addresses' => $managed ? $this->addressesOf($app) : [],
                'load' => $managed ? $this->loads()->get($id) : null,
                'looked_at' => $this->isLookedAt($app),
            ];
        }

        return $cards;
    }

    /** @return Collection<int, MetaAppLoad> by app; of a platform app only on its own page (R7) */
    private function loads(): Collection
    {
        return $this->once('loads', fn (): Collection => MetaAppLoad::query()
            ->whereKey($this->apps->where('owner_tenant_id', $this->tenant?->getKey())->keys()->all())->get()->keyBy('app_id'));
    }

    /** @return list<array<string, mixed>> */
    private function addressesOf(MetaApp $app): array
    {
        return $this->addresses->where('app_id', $app->getKey())->map(fn (WebhookAddress $address): array => [
            'address' => $address,
            'token' => $this->current('address_id', $address->getKey()),
            'looked_at' => $app->enabled && $address->enabled,
        ])->values()->all();
    }

    /** The public service looks only at the secrets of an address that is on. */
    private function isLookedAt(MetaApp $app): bool
    {
        return $app->enabled && $this->addresses->where('app_id', $app->getKey())->contains('enabled', true);
    }

    /** @return Collection<int, WhatsappConnection> the open ones, by account and with the one that sends first */
    public function connections(): Collection
    {
        return $this->once('connections', fn (): Collection => WhatsappConnection::query()->where('tenant_id', $this->tenant?->getKey())
            ->whereNull('ended_at')->orderByDesc('for_sending')->orderBy('id')->get());
    }

    /** @return Collection<int, WhatsappAccount> by id */
    public function accounts(): Collection
    {
        return $this->once('accounts', fn (): Collection => WhatsappAccount::query()->where('tenant_id', $this->tenant?->getKey())
            ->orderBy('id')->get()->keyBy('id'));
    }

    /** @return Collection<int, ChannelNumber> each with `ready`, its row of `channel_readiness`, and `steps` */
    public function numbers(): Collection
    {
        return $this->once('numbers', function (): Collection {
            $readiness = DB::table('channel_readiness')->where('tenant_id', $this->tenant?->getKey())->get()->keyBy('channel_account_id');

            return ChannelNumber::query()->where('tenant_id', $this->tenant?->getKey())->where('provider', ChannelNumber::PROVIDER)
                ->orderBy('id')->get()
                ->each(function (ChannelNumber $number) use ($readiness): void {
                    $ready = $readiness[$number->getKey()];
                    $number->setRelation('ready', $ready);
                    $number->setRelation('steps', ChannelStatus::steps($ready, (bool) $this->states()->get($ready->connection_id)?->subscribed));
                });
        });
    }

    /**
     * 023 R7: how much came in and went out in the last 24 hours. Counts only, and no word of anybody (N2).
     *
     * @return array{in: array<string, int>, files: array<string, int>, out: array<string, int>}
     */
    public function lastDay(ChannelNumber $number): array
    {
        $rows = DB::select(<<<'SQL'
            WITH came AS (
                SELECT id, kind FROM messages
                WHERE tenant_id = :t AND channel_account_id = :n AND direction = 'in' AND received_at > now() - interval '24 hours')
            SELECT 'in' AS part, kind AS word, count(*) AS n FROM came GROUP BY kind
            UNION ALL
            SELECT 'files', a.download_state, count(*) FROM came JOIN message_attachments a ON a.tenant_id = :t2 AND a.message_id = came.id
            GROUP BY a.download_state
            UNION ALL
            SELECT 'out', send_state, count(*) FROM outbound_messages
            WHERE tenant_id = :t3 AND channel_account_id = :n2 AND created_at > now() - interval '24 hours' GROUP BY send_state
            SQL, ['t' => $number->tenant_id, 't2' => $number->tenant_id, 't3' => $number->tenant_id, 'n' => $number->getKey(), 'n2' => $number->getKey()]);
        $counts = ['in' => [], 'files' => [], 'out' => []];
        foreach ($rows as $row) {
            $counts[$row->part][$row->word] = $row->n;
        }

        return $counts;
    }

    // --- What Meta says (CM-M2, 023 R2) ---

    /** @return Collection<int, MetaConnectionState> by connection */
    private function states(): Collection
    {
        return $this->once('states', fn (): Collection => MetaConnectionState::query()->where('tenant_id', $this->tenant?->getKey())
            ->get()->keyBy('connection_id'));
    }

    /** @return Collection<int, MetaQuestion> for each connection and kind the one that waits, and the last answered one */
    private function questions(): Collection
    {
        return $this->once('questions', fn (): Collection => MetaQuestion::query()->where('tenant_id', $this->tenant?->getKey())
            ->distinct(['connection_id', 'kind', 'channel_account_id', DB::raw('answered_at IS NULL')])
            ->orderBy('connection_id')->orderBy('kind')->orderBy('channel_account_id')->orderByRaw('answered_at IS NULL, answered_at DESC, asked_by_user_id IS NULL, taken_at')
            ->get());
    }

    public function answer(WhatsappConnection $connection): MetaAnswer
    {
        $secret = $connection->token_id === null ? null : $this->current('token_id', $connection->token_id);

        return MetaAnswer::of($this->accounts()[$connection->whatsapp_account_id], $secret?->getKey(), $this->states()->get($connection->getKey()),
            $this->questions()->where('connection_id', $connection->getKey())->where('kind', '<>', MetaQuestion::REGISTER));
    }

    /** The connection that decides about an account, if one sends. */
    public function sendingAnswer(WhatsappAccount $account): ?MetaAnswer
    {
        $connection = $this->connections()->where('whatsapp_account_id', $account->getKey())->firstWhere('for_sending', true);

        return $connection === null ? null : $this->answer($connection);
    }

    /** P6: an answer is on its way, so the page looks again soon. */
    public function isAsking(): bool
    {
        return $this->questions()->contains(fn (MetaQuestion $question): bool => $question->isBeingAsked());
    }

    /** @return array{waiting: bool, last: ?MetaQuestion} the registration of a number */
    public function registration(ChannelNumber $number): array
    {
        $asked = $this->questions()->where('kind', MetaQuestion::REGISTER)->where('channel_account_id', $number->getKey());

        return ['waiting' => $asked->contains(fn (MetaQuestion $question): bool => $question->isBeingAsked()), 'last' => $asked->firstWhere('answered_at', '!=', null)];
    }

    /** @return array{waiting: bool, last: ?MetaQuestion} the reading of the templates through a connection */
    public function templatesReading(WhatsappConnection $connection): array
    {
        $asked = $this->questions()->where('kind', MetaQuestion::TEMPLATES)->where('connection_id', $connection->getKey());

        return ['waiting' => $asked->contains(fn (MetaQuestion $question): bool => $question->isBeingAsked()), 'last' => $asked->firstWhere('answered_at', '!=', null)];
    }

    /**
     * 023 R8: the current version of each template, and last those that Meta has no more.
     *
     * @return array{shown: Collection<int, MessageTemplate>, all: int}
     */
    public function templates(WhatsappAccount $account, int $most): array
    {
        $shown = MessageTemplate::query()->where('tenant_id', $account->tenant_id)->where('whatsapp_account_id', $account->getKey())
            ->whereNull('replaced_at')->select('*')->selectRaw('count(*) OVER () AS in_all')
            ->orderByRaw("status = 'DELETED', name, language")->limit($most)->get();

        return ['shown' => $shown, 'all' => (int) ($shown->first()->in_all ?? 0)];
    }

    /** 023 W1: how many people may be written to first in a day. Null while Meta has not said it. */
    public function limitOf(MetaNumber $meta): ?string
    {
        return match (true) {
            $meta->unlimited => __('No limit'),
            $meta->people_limit === null => null,
            default => __('Limit :limit people a day, :used used', ['limit' => number_format($meta->people_limit), 'used' => number_format($this->peopleToday())]),
        };
    }

    /** 023 P8, the same people as the rules count (`rules.py`): outside their 24 hours, within the last day, for the whole organisation. */
    private function peopleToday(): int
    {
        return $this->once('people_today', fn (): int => (int) DB::scalar(<<<'SQL'
            SELECT count(DISTINCT i.contact_id) FROM outbound_messages s
            JOIN conversations c ON c.tenant_id = s.tenant_id AND c.id = s.conversation_id
            JOIN channel_threads t ON t.tenant_id = c.tenant_id AND t.id = c.thread_id
            JOIN contact_identities i ON i.tenant_id = t.tenant_id AND i.id = t.contact_identity_id
            WHERE s.tenant_id = ? AND s.outside_window AND s.claimed_at > now() - interval '24 hours'
              AND s.send_state IN ('sending', 'accepted', 'unknown')
            SQL, [$this->tenant?->getKey()]));
    }

    /** @return Collection<int, MetaNumber> Meta's list of an account, without what is not on it any more */
    public function listedNumbers(WhatsappAccount $account): Collection
    {
        return $this->metaNumbers()->where('whatsapp_account_id', $account->getKey())->where('listed', true);
    }

    /** @return array<string, string> the numbers of Meta's list that are not here yet (023 A3) */
    public function numberOptions(?int $accountId): array
    {
        $here = $this->numbers()->pluck('external_id')->all();

        return $this->metaNumbers()->where('whatsapp_account_id', $accountId)->where('listed', true)->whereNotIn('external_id', $here)
            ->mapWithKeys(fn (MetaNumber $number): array => [$number->external_id => $number->title()])->all();
    }

    /** @return array<int, string> the accounts for which Meta lists this number */
    public function accountsOf(ChannelNumber $number): array
    {
        $listing = $this->metaNumbers()->where('external_id', $number->external_id)->where('listed', true)->pluck('whatsapp_account_id')->all();

        return $this->accounts()->filter(fn (WhatsappAccount $account): bool => $account->id === $number->whatsapp_account_id
            || $account->isConnected() && in_array($account->id, $listing, true))->map(self::accountTitle(...))->all();
    }

    /** @return array<int, string> the accounts that can take a number: Meta has confirmed them (D-CM-79) */
    public function accountOptions(): array
    {
        return $this->accounts()->filter(fn (WhatsappAccount $account): bool => $account->isConnected())->map(self::accountTitle(...))->all();
    }

    private static function accountTitle(WhatsappAccount $account): string
    {
        return "{$account->name} · {$account->waba_id}";
    }

    /** What Meta says about a number of ours. */
    public function metaNumber(ChannelNumber $number): ?MetaNumber
    {
        return $this->metaNumbers()->where('whatsapp_account_id', $number->whatsapp_account_id)->firstWhere('external_id', $number->external_id);
    }

    /** @return Collection<int, MetaNumber> */
    private function metaNumbers(): Collection
    {
        return $this->once('meta_numbers', fn (): Collection => MetaNumber::query()->where('tenant_id', $this->tenant?->getKey())
            ->orderBy('display_phone')->orderBy('id')->get());
    }

    /** @return list<array{token: ChannelToken, secret: ?VaultSecret}> */
    public function tokens(): array
    {
        return $this->once('tokens', fn (): array => ChannelToken::query()->where('tenant_id', $this->tenant?->getKey())
            ->orderBy('id')->get()->map(fn (ChannelToken $token): array => [
                'token' => $token, 'secret' => $this->current('token_id', $token->getKey()),
            ])->all());
    }

    public function app(int $id): MetaApp
    {
        return $this->apps[$id];
    }

    /** An access token is known by the fingerprint of its value. */
    public function tokenName(?int $tokenId): string
    {
        return ($tokenId === null ? null : $this->current('token_id', $tokenId)?->fingerprint) ?? __('Not set');
    }

    public function setBy(VaultSecret $secret): string
    {
        return __('Set by :person, :date', [
            'person' => isset($this->people[$secret->set_by_user_id]) ? AuditNames::isolated($this->people[$secret->set_by_user_id]) : __('Platform'),
            'date' => $secret->set_at->copy()->timezone('Asia/Riyadh')->format('Y-m-d'),
        ]);
    }

    /** @return array<int, string> the apps that the organisation may use now */
    public function appOptions(): array
    {
        return $this->apps->filter(fn (MetaApp $app): bool => $this->given[$app->getKey()])
            ->map(fn (MetaApp $app): string => $app->name." · {$app->meta_app_id}")->all();
    }

    /** @return array<int, string> the access tokens for one app that have a value */
    public function tokenOptions(?int $appId): array
    {
        $options = [];
        foreach ($this->tokens() as ['token' => $token, 'secret' => $secret]) {
            if ($token->app_id === $appId && $secret !== null) {
                $options[$token->getKey()] = $secret->fingerprint.' · '.ChannelStatus::tokenEnd($token, $secret)['text'];
            }
        }

        return $options;
    }

    private function current(string $column, int $id): ?VaultSecret
    {
        return $this->secrets->where($column, $id)->whereNull('valid_until')->first();
    }

    /** @var array<string, mixed> */
    private array $read = [];

    private function once(string $key, callable $read): mixed
    {
        return $this->read[$key] ??= $read();
    }
}
