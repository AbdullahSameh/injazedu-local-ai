<?php

namespace App\Services;

use App\Models\AuditEvent;
use App\Models\MetaApp;
use App\Models\MetaAppAccess;
use App\Models\Tenant;
use App\Models\User;
use App\Models\WebhookAddress;
use App\Support\Audit;
use App\Support\Vault;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Str;
use SensitiveParameter;

/**
 * Meta apps and their webhook addresses (PF-M4b FR-1401…FR-1404, FR-1445, specs/022 contracts/channels-panel.md A). `$tenant` is
 * the organisation whose page is open, or null on the platform's pages: a platform app is a super admin's alone.
 */
final class MetaAppService
{
    public function __construct(private readonly SecretService $secrets) {}

    /**
     * A2: the app, its owner's access, its main address and both secrets, in one step.
     *
     * @return array{0: MetaApp, 1: string} the app, and the verify token to show once
     */
    public function add(
        User $actor,
        ?Tenant $tenant,
        string $name,
        string $metaAppId,
        #[SensitiveParameter] string $typedSecret,
    ): array {
        ChannelRules::requireOwner($actor, $tenant, $tenant?->getKey());
        $name = ChannelRules::name($name);
        $metaAppId = ChannelRules::metaId($metaAppId, 'meta_app_id');
        $value = SecretService::cleaned($typedSecret);
        $token = Vault::newVerifyToken();

        $app = ChannelRules::act(function () use ($actor, $tenant, $name, $metaAppId, $value, $token): MetaApp {
            ChannelRules::requireOwner($actor, $tenant, $tenant?->getKey());
            $app = new MetaApp;
            $app->meta_app_id = $metaAppId;
            $app->name = $name;
            $app->owner_tenant_id = $tenant?->getKey();
            $app->created_by_user_id = $actor->getKey();
            $app->saveOrFail();
            if ($tenant !== null) {
                $this->access($actor, $app, $tenant);
            }
            $address = new WebhookAddress;
            $address->app_id = $app->getKey();
            $address->path_key = Str::random(32);
            $address->created_by_user_id = $actor->getKey();
            $address->saveOrFail();
            $address->setRelation('app', $app);

            $secret = $this->secrets->first($actor, $app, $value);
            $this->secrets->first($actor, $address, $token);
            $this->record('meta_app.added', $app, $actor, ['fingerprint' => $secret->fingerprint]);

            return $app->refresh();
        });

        return [$app, $token];
    }

    /** Returns null when it already has this name. */
    public function rename(User $actor, ?Tenant $tenant, MetaApp $app, string $name): ?AuditEvent
    {
        $name = ChannelRules::name($name);

        return ChannelRules::act(function () use ($actor, $tenant, $app, $name): ?AuditEvent {
            ChannelRules::requireOwner($actor, $tenant, $app->owner_tenant_id);
            $row = ChannelRules::locked($app);
            if ($row->name === $name) {
                return null;
            }
            $row->name = $name;
            $row->saveOrFail();

            return $this->record('meta_app.renamed', $row, $actor);
        });
    }

    /**
     * FR-1404: all addresses of an app that is off answer "not found", and its App ID is free for another owner (FR-1401), so it
     * can be on only once. Returns null when it already was so.
     */
    public function switch(User $actor, ?Tenant $tenant, MetaApp $app, bool $on): ?AuditEvent
    {
        return ChannelRules::act(function () use ($actor, $tenant, $app, $on): ?AuditEvent {
            ChannelRules::requireOwner($actor, $tenant, $app->owner_tenant_id);
            $row = ChannelRules::locked($app);
            if ($row->enabled === $on) {
                return null;
            }
            $row->enabled = $on;
            $row->saveOrFail();

            return $this->record('meta_app.switched', $row, $actor, ['enabled' => $on]);
        });
    }

    /** FR-1402: let an organisation use a platform app, for the first time or again. */
    public function give(User $actor, MetaApp $app, Tenant $to): AuditEvent
    {
        return ChannelRules::act(function () use ($actor, $app, $to): AuditEvent {
            ChannelRules::requireOwner($actor, null, $app->owner_tenant_id);
            ChannelRules::locked($app);
            $this->access($actor, $app, $to);
            ChannelRules::lookAgain($to->getKey());

            return $this->record('meta_app.given', $app, $actor, [], $to->getKey());
        });
    }

    /** FR-1402, US2.7: its accounts on the app stop. Nothing of them is changed, so giving it again brings them back. */
    public function withdraw(User $actor, MetaApp $app, Tenant $from): AuditEvent
    {
        return ChannelRules::act(function () use ($actor, $app, $from): AuditEvent {
            ChannelRules::requireOwner($actor, null, $app->owner_tenant_id);
            ChannelRules::locked($app);
            ChannelRules::awaitNumbers($from->getKey());
            $ended = MetaAppAccess::query()->where('app_id', $app->getKey())->where('tenant_id', $from->getKey())
                ->whereNull('ended_at')->update(['ended_at' => DB::raw('now()'), 'ended_by_user_id' => $actor->getKey()]);
            if ($ended === 0) {
                throw new ChannelRefused(__('This organisation does not have the app.'));
            }

            return $this->record('meta_app.withdrawn', $app, $actor, [], $from->getKey());
        });
    }

    /** Returns null when it already was so. */
    public function switchAddress(User $actor, ?Tenant $tenant, WebhookAddress $address, bool $on): ?AuditEvent
    {
        return ChannelRules::act(function () use ($actor, $tenant, $address, $on): ?AuditEvent {
            ChannelRules::requireOwner($actor, $tenant, $address->ownerId());
            ChannelRules::locked($address->app);
            if (WebhookAddress::query()->whereKey($address->getKey())->where('enabled', ! $on)->update(['enabled' => $on]) === 0) {
                return null;
            }

            return Audit::record('webhook_address.switched', $address->ownerId(), $actor, 'user', 'webhook_address',
                $address->getKey(), ['app_id' => $address->app_id, 'enabled' => $on]);
        });
    }

    /**
     * CM-M2 FR-1512, FR-1513: the database asks for an app that is on, with a secret and a verify token that the service can open.
     * While it is off Meta gets an error and tries again. Returns null when it already was so.
     */
    public function switchReceiving(User $actor, ?Tenant $tenant, WebhookAddress $address, bool $on): ?AuditEvent
    {
        return ChannelRules::act(function () use ($actor, $tenant, $address, $on): ?AuditEvent {
            ChannelRules::requireOwner($actor, $tenant, $address->ownerId());
            ChannelRules::locked($address->app);
            if (WebhookAddress::query()->whereKey($address->getKey())->where('receiving', ! $on)->update(['receiving' => $on]) === 0) {
                return null;
            }

            return Audit::record('webhook_address.receiving_switched', $address->ownerId(), $actor, 'user', 'webhook_address',
                $address->getKey(), ['app_id' => $address->app_id, 'enabled' => $on]);
        });
    }

    /**
     * FR-1445, contracts/deliveries.md U6: ask for another look at every kept delivery of this address that belongs to nobody,
     * however old. Only the time is written; the dispatcher does the work.
     */
    public function requestRecheck(User $actor, WebhookAddress $address): AuditEvent
    {
        return ChannelRules::act(function () use ($actor, $address): AuditEvent {
            ChannelRules::requireSuperAdmin($actor);
            WebhookAddress::query()->whereKey($address->getKey())->update(['recheck_requested_at' => DB::raw('now()')]);

            return Audit::record('webhook_address.rechecked', $address->ownerId(), $actor, 'user', 'webhook_address',
                $address->getKey(), ['app_id' => $address->app_id]);
        });
    }

    private function access(User $actor, MetaApp $app, Tenant $tenant): void
    {
        $row = MetaAppAccess::query()->where('app_id', $app->getKey())->where('tenant_id', $tenant->getKey())->first();
        if ($row === null) {
            $row = new MetaAppAccess;
            $row->tenant_id = $tenant->getKey();
            $row->app_id = $app->getKey();
            $row->given_by_user_id = $actor->getKey();
            $row->saveOrFail();
        } elseif ($row->ended_at === null) {
            throw new ChannelRefused(__('This organisation already has the app.'));
        } else {
            MetaAppAccess::query()->whereKey($row->getKey())->update([
                'given_at' => DB::raw('now()'), 'given_by_user_id' => $actor->getKey(), 'ended_at' => null, 'ended_by_user_id' => null,
            ]);
        }
    }

    /** H2: an event belongs to the app's owner. "Given" and "withdrawn" belong to the organisation that got or lost it. */
    private function record(string $action, MetaApp $app, User $actor, array $metadata = [], ?int $tenantId = null): AuditEvent
    {
        return Audit::record($action, $tenantId ?? $app->owner_tenant_id, $actor, 'user', 'meta_app', $app->getKey(), $metadata);
    }
}
