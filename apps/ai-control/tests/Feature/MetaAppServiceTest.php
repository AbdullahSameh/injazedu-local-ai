<?php

namespace Tests\Feature;

use App\Models\MetaApp;
use App\Models\MetaAppAccess;
use App\Models\Tenant;
use App\Models\User;
use App\Models\VaultSecret;
use App\Models\WebhookAddress;
use App\Services\MetaAppService;
use App\Support\Vault;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsChannelStatus;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

/** PF-M4b T1435 and T1481 (FR-1401…FR-1404, FR-1439, FR-1445; specs/022 contracts/channels-panel.md A2, A6, H2). */
class MetaAppServiceTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use SeedsChannelStatus;
    use UsesTenancyFixtures;

    private MetaAppService $apps;

    private Tenant $tenant;

    private User $actor;

    private User $superAdmin;

    protected function setUp(): void
    {
        parent::setUp();
        $this->watchTheVault();
        $this->apps = app(MetaAppService::class);
        $this->tenant = $this->tenant();
        $this->actor = $this->managerOf($this->tenant);
        $this->superAdmin = $this->superAdmin();
    }

    public function test_adding_an_app_makes_everything_it_needs(): void
    {
        $before = $this->lastEvent();
        [$app, $token] = $this->apps->add($this->actor, $this->tenant, "  Our \n app ", ' 123456789012345 ', ' secret-1 ');

        $this->assertSame(['Our app', '123456789012345', $this->tenant->id, true, $this->actor->id],
            [$app->name, $app->meta_app_id, $app->owner_tenant_id, $app->enabled, $app->created_by_user_id]);
        $this->assertSame([$this->tenant->id], $app->access()->whereNull('ended_at')->pluck('tenant_id')->all());
        $address = $app->addresses()->sole();
        $this->assertNull($address->tenant_id);
        $this->assertTrue($address->enabled);
        $this->assertFalse($address->receiving);
        $this->assertMatchesRegularExpression('#\Ahttps://[^/]+/webhooks/whatsapp_cloud/[A-Za-z0-9]{32}\z#', $address->url());
        $secret = VaultSecret::where('app_id', $app->id)->sole();
        $verify = VaultSecret::where('address_id', $address->id)->sole();
        $this->assertSame(['ingress' => 'secret-1', 'worker' => 'secret-1'], $this->openedOf($secret->id));
        $this->assertSame(['ingress' => $token], $this->openedOf($verify->id));
        $this->assertSame([$this->tenant->id, $this->tenant->id], [$secret->tenant_id, $verify->tenant_id]);
        $this->assertOneEvent($before, 'meta_app.added', $this->tenant->id, ['fingerprint' => Vault::fingerprint('secret-1')]);
    }

    public function test_a_platform_app_has_no_owner_and_no_access_yet(): void
    {
        $before = $this->lastEvent();
        [$app] = $this->apps->add($this->superAdmin, null, 'Shared', $this->metaId(), 'secret-1');
        $this->assertTrue($app->isPlatforms());
        $this->assertSame(0, $app->access()->count());
        $this->assertNull(VaultSecret::where('app_id', $app->id)->sole()->tenant_id);
        $this->assertOneEvent($before, 'meta_app.added', null, ['fingerprint' => Vault::fingerprint('secret-1')]);
    }

    public function test_what_is_not_allowed_leaves_nothing(): void
    {
        [$app] = $this->apps->add($this->actor, $this->tenant, 'Our app', $id = $this->metaId(), 'secret-1');
        $counts = fn (): array => [MetaApp::count(), WebhookAddress::count(), VaultSecret::count(), MetaAppAccess::count()];
        $before = $counts();
        $add = fn (array $with): callable => fn () => $this->apps->add(...[
            'actor' => $this->actor, 'tenant' => $this->tenant, 'name' => 'Another', 'metaAppId' => $this->metaId(), 'typedSecret' => 'secret-2', ...$with,
        ]);
        $other = $this->tenant('leakage-two');
        $this->assertChannelRefused($add(['metaAppId' => $id]), 'This App ID is already registered.', 'meta_app_id');
        $this->assertChannelRefused($add(['actor' => $this->managerOf($other), 'tenant' => $other, 'metaAppId' => $id]),
            'This App ID is already registered.', 'meta_app_id');
        foreach (['', '1234', str_repeat('1', 26), '12345a', '١٢٣٤٥٦'] as $bad) {
            $this->assertChannelRefused($add(['metaAppId' => $bad]), 'Enter the ID as Meta shows it: 5 to 25 digits.', 'meta_app_id');
        }
        foreach ([' ', str_repeat('ا', 81)] as $bad) {
            $this->assertChannelRefused($add(['name' => $bad]), 'The name must be 1 to 80 characters.', 'name');
        }
        $this->assertChannelRefused($add(['typedSecret' => 'two words']), 'The value is empty, too long, or has a space inside.', 'value');
        $member = User::factory()->create();
        $this->addMember($this->tenant, $member, 'agent');
        $this->assertChannelRefused($add(['actor' => $member]), 'You cannot manage channels here.');
        $this->assertChannelRefused($add(['tenant' => $other]), 'You cannot manage channels here.');
        $this->assertChannelRefused($add(['tenant' => null]), 'Only a super admin can do this.');
        $this->assertSame($before, $counts());
    }

    public function test_renaming_and_switching(): void
    {
        $app = $this->app_($this->tenant, $this->actor);
        $before = $this->lastEvent();
        $this->assertNull($this->apps->rename($this->actor, $this->tenant, $app, ' Our app '));
        $this->assertNull($this->apps->switch($this->actor, $this->tenant, $app, true));
        $this->assertNull($this->apps->switchAddress($this->actor, $this->tenant, $app->mainAddress, true));
        $this->assertSame($before, $this->lastEvent());

        $this->apps->rename($this->actor, $this->tenant, $app, 'New name');
        $this->assertOneEvent($before, 'meta_app.renamed', $this->tenant->id, []);
        $before = $this->lastEvent();
        $this->apps->switch($this->actor, $this->tenant, $app, false);
        $this->assertOneEvent($before, 'meta_app.switched', $this->tenant->id, ['enabled' => false]);
        $before = $this->lastEvent();
        $this->apps->switchAddress($this->actor, $this->tenant, $app->mainAddress, false);
        $this->assertOneEvent($before, 'webhook_address.switched', $this->tenant->id, ['app_id' => $app->id, 'enabled' => false]);
        $app->refresh();
        $this->assertSame(['New name', false, false], [$app->name, $app->enabled, $app->mainAddress()->sole()->enabled]);
    }

    /** FR-1401, L5 (review P4): whoever typed an App ID first does not keep it from its owner for ever. */
    public function test_an_app_that_is_off_frees_its_id(): void
    {
        [$first] = $this->apps->add($this->actor, $this->tenant, 'Typed first', $id = $this->metaId(), 'secret-1');
        $add = fn () => $this->apps->add($this->superAdmin, null, 'The real one', $id, 'secret-2')[0];
        $this->assertChannelRefused($add, 'This App ID is already registered.', 'meta_app_id');
        // A super admin can do it on the organisation's own page.
        $this->apps->switch($this->superAdmin, $this->tenant, $first, false);
        $second = $add();
        $this->assertChannelRefused(fn () => $this->apps->switch($this->actor, $this->tenant, $first, true), 'This App ID is already registered.');
        $this->assertSame([false, true], [$first->refresh()->enabled, $second->enabled]);
    }

    /** Several organisations may use it, so nobody may take its ID while it is off for a while (review, 2026-12-28, N-2). */
    public function test_a_platform_app_that_is_off_keeps_its_id(): void
    {
        $app = $this->app_(null, $this->superAdmin);
        $this->apps->switch($this->superAdmin, null, $app, false);
        $this->assertChannelRefused(fn () => $this->apps->add($this->actor, $this->tenant, 'Mine', $app->meta_app_id, 'secret'),
            'This App ID is already registered.', 'meta_app_id');
        $this->apps->switch($this->superAdmin, null, $app, true);
        $this->assertTrue($app->refresh()->enabled);
    }

    public function test_a_platform_app_is_given_withdrawn_and_given_again(): void
    {
        $app = $this->app_(null, $this->superAdmin);
        $other = $this->tenant('leakage-two');
        $before = $this->lastEvent();
        $this->apps->give($this->superAdmin, $app, $this->tenant);
        $this->assertOneEvent($before, 'meta_app.given', $this->tenant->id, []);
        $this->apps->give($this->superAdmin, $app, $other);
        $this->assertChannelRefused(fn () => $this->apps->give($this->superAdmin, $app, $other), 'This organisation already has the app.');

        $before = $this->lastEvent();
        $this->apps->withdraw($this->superAdmin, $app, $other);
        $this->assertOneEvent($before, 'meta_app.withdrawn', $other->id, []);
        $this->assertSame([$this->tenant->id], $app->access()->whereNull('ended_at')->pluck('tenant_id')->all());
        $this->assertChannelRefused(fn () => $this->apps->withdraw($this->superAdmin, $app, $other), 'This organisation does not have the app.');

        $this->apps->give($this->superAdmin, $app, $other);
        $row = $app->access()->where('tenant_id', $other->id)->sole();
        $this->assertSame([null, null, $this->superAdmin->id], [$row->ended_at, $row->ended_by_user_id, $row->given_by_user_id]);
    }

    public function test_an_organisation_cannot_act_on_a_platform_app_or_on_anothers(): void
    {
        $platform = $this->app_(null, $this->superAdmin);
        $this->apps->give($this->superAdmin, $platform, $this->tenant);
        $other = $this->tenant('leakage-two');
        $theirs = $this->app_($other);
        $rows = fn (): array => [
            MetaApp::whereIn('id', [$platform->id, $theirs->id])->orderBy('id')->get()->toArray(),
            WebhookAddress::whereIn('app_id', [$platform->id, $theirs->id])->orderBy('id')->get()->toArray(),
        ];
        $before = $rows();
        foreach ([$platform, $theirs] as $app) {
            foreach ([
                fn () => $this->apps->rename($this->actor, $this->tenant, $app, 'Mine'),
                fn () => $this->apps->switch($this->actor, $this->tenant, $app, false),
                fn () => $this->apps->switchAddress($this->actor, $this->tenant, $app->mainAddress, false),
            ] as $act) {
                $this->assertChannelRefused($act, 'You cannot manage channels here.');
            }
        }
        $address = $this->app_($this->tenant, $this->actor)->mainAddress;
        foreach ([
            fn () => $this->apps->rename($this->actor, null, $platform, 'Mine'),
            fn () => $this->apps->give($this->actor, $platform, $this->tenant),
            fn () => $this->apps->withdraw($this->actor, $platform, $this->tenant),
            fn () => $this->apps->requestRecheck($this->actor, $address),
        ] as $act) {
            $this->assertChannelRefused($act, 'Only a super admin can do this.');
        }
        // An organisation's own app belongs to it alone, whoever asks.
        $this->assertChannelRefused(fn () => $this->apps->give($this->superAdmin, $theirs, $this->tenant), 'You cannot manage channels here.');
        $this->assertChannelRefused(fn () => $this->apps->withdraw($this->superAdmin, $theirs, $other), 'You cannot manage channels here.');
        $this->assertSame($before, $rows());
    }

    /** T1481, FR-1445: the panel writes the time and nothing else; it may not even read a delivery's part. */
    public function test_a_super_admin_asks_for_another_look(): void
    {
        foreach ([$this->app_(null, $this->superAdmin), $this->app_($this->tenant, $this->actor)] as $app) {
            $before = $this->lastEvent();
            $this->apps->requestRecheck($this->superAdmin, $app->mainAddress);
            $this->assertNotNull($app->mainAddress()->sole()->recheck_requested_at);
            $this->assertOneEvent($before, 'webhook_address.rechecked', $app->owner_tenant_id, ['app_id' => $app->id]);
        }
        try {
            DB::transaction(fn () => DB::table('inbound_event_parts')->count());
            $this->fail('The panel may read parts of deliveries.');
        } catch (\Illuminate\Database\QueryException $e) {
            $this->assertSame('42501', (string) $e->getCode());
        }
    }

    /** CM-M2 FR-1512, FR-1513: only an address whose service can open both secrets, of an app that is on. */
    public function test_receiving_is_switched(): void
    {
        $app = $this->app_($this->tenant, $this->actor);
        $address = $app->mainAddress;
        $switch = fn (bool $on, ?User $who = null) => $this->apps->switchReceiving($who ?? $this->actor, $this->tenant, $address, $on);
        $sentence = 'The app secret and the verify token must be in use first.';
        $this->assertNull($switch(false));
        $this->assertChannelRefused(fn () => $switch(true), $sentence);
        $this->vaultCheck(VaultSecret::where('app_id', $app->id)->sole()->id, 'ingress');
        $this->assertChannelRefused(fn () => $switch(true), $sentence);
        $this->vaultCheck($verify = VaultSecret::where('address_id', $address->id)->sole()->id, 'ingress', opens: false);
        $this->assertChannelRefused(fn () => $switch(true), $sentence);
        $this->vaultCheck($verify, 'ingress');
        $this->apps->switch($this->actor, $this->tenant, $app, false);
        $this->assertChannelRefused(fn () => $switch(true), $sentence);
        $this->apps->switch($this->actor, $this->tenant, $app, true);
        foreach ([true, false] as $on) {
            $before = $this->lastEvent();
            $switch($on);
            $this->assertSame($on, $address->refresh()->receiving);
            $this->assertOneEvent($before, 'webhook_address.receiving_switched', $this->tenant->id, ['app_id' => $app->id, 'enabled' => $on]);
            $this->assertNull($switch($on));
        }
        $this->assertChannelRefused(fn () => $switch(true, $this->managerOf($this->tenant('leakage-two'))), 'You cannot manage channels here.');

        // A platform app's address is a super admin's (023 A).
        $shared = $this->app_(null, $this->superAdmin);
        $this->apps->give($this->superAdmin, $shared, $this->tenant);
        $this->assertChannelRefused(fn () => $this->apps->switchReceiving($this->actor, $this->tenant, $shared->mainAddress, true), 'You cannot manage channels here.');
        $this->assertChannelRefused(fn () => $this->apps->switchReceiving($this->actor, null, $shared->mainAddress, true), 'Only a super admin can do this.');
    }
}
