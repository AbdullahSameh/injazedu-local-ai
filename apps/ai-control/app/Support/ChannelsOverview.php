<?php

namespace App\Support;

use App\Models\ChannelNumber;
use App\Models\ChannelToken;
use App\Models\MetaApp;
use App\Models\MetaAppAccess;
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
                'looked_at' => $this->isLookedAt($app),
            ];
        }

        return $cards;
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

    /** @return Collection<int, ChannelNumber> each with `steps` */
    public function numbers(): Collection
    {
        return $this->once('numbers', function (): Collection {
            $readiness = DB::table('channel_readiness')->where('tenant_id', $this->tenant?->getKey())->get()->keyBy('channel_account_id');

            return ChannelNumber::query()->where('tenant_id', $this->tenant?->getKey())->where('provider', ChannelNumber::PROVIDER)
                ->orderBy('id')->get()
                ->each(fn (ChannelNumber $number) => $number->setRelation('steps', ChannelStatus::steps($readiness[$number->getKey()])));
        });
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
                $options[$token->getKey()] = $secret->fingerprint.' · '.ChannelStatus::endDate($secret->expires_on);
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
