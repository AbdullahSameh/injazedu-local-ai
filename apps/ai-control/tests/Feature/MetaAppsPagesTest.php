<?php

namespace Tests\Feature;

use App\Filament\Pages\Channels;
use App\Filament\Pages\MetaAppDetails;
use App\Filament\Pages\MetaApps;
use App\Models\MetaApp;
use App\Models\MetaAppAccess;
use App\Models\MetaAppLoad;
use App\Models\Tenant;
use App\Models\User;
use App\Models\VaultSecret;
use App\Models\WhatsappAccount;
use App\Services\FeatureService;
use App\Services\MetaAppService;
use Filament\Actions\Testing\TestAction;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsChannelStatus;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * PF-M4b T1441 (FR-1402, FR-1404, FR-1406, FR-1446; specs/022 contracts/channels-panel.md P2–P4): the platform's apps, whose they
 * are, who uses them, and the accounts that wait for a super admin.
 */
class MetaAppsPagesTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use SeedsChannelStatus;
    use SignsIn;

    private Tenant $tenant;

    private Tenant $other;

    private User $superAdmin;

    protected function setUp(): void
    {
        parent::setUp();
        $this->tenant = $this->tenant('leakage-two');
        $this->other = $this->tenant();
        $this->superAdmin = $this->superAdmin();
        app(FeatureService::class)->switchOrganisation($this->superAdmin, $this->tenant, 'channels', true);
        $this->openPanel($this->superAdmin, $this->other);
        $this->nextRequest();
    }

    private function list(): Testable
    {
        $this->nextRequest();

        return Livewire::test(MetaApps::class);
    }

    private function details(MetaApp $app): Testable
    {
        $this->nextRequest();

        return Livewire::test(MetaAppDetails::class, ['app' => (string) $app->id]);
    }

    /** P2. */
    public function test_the_list_names_every_app_and_its_owner(): void
    {
        $shared = $this->app_(null, $this->superAdmin, 'Shared app');
        $own = $this->app_($this->tenant, name: 'Their own app');
        app(MetaAppService::class)->give($this->superAdmin, $shared, $this->tenant);
        app(MetaAppService::class)->give($this->superAdmin, $shared, $this->other);
        $page = $this->list()->assertCanSeeTableRecords([$shared, $own])
            ->assertTableColumnStateSet('owner_tenant_id', 'the platform', $shared)->assertTableColumnStateSet('owner_tenant_id', $this->tenant->name, $own)
            ->assertTableColumnStateSet('organisations', 2, $shared)->assertTableColumnStateSet('organisations', 1, $own);
        // A platform app opens its own page, an organisation's app the page of its organisation.
        $page->assertSeeHtml(MetaAppDetails::getUrl(['app' => $shared->id]))
            ->assertSeeHtml(Channels::getUrl(tenant: $this->tenant))->assertDontSeeHtml("meta-apps/{$own->id}\"");
        foreach (VaultSecret::whereIn('app_id', [$shared->id, $own->id])->pluck('fingerprint') as $fingerprint) {
            $page->assertDontSee($fingerprint);
        }
    }

    public function test_a_platform_app_is_added(): void
    {
        $page = $this->submit($this->list()->assertSee('No Meta app yet'), 'add_platform_app',
            ['name' => 'Shared app', 'meta_app_id' => $id = $this->metaId(), 'value' => self::APP_SECRET]);
        $page->assertHasNoErrors()->assertDispatched('verify-token-made');
        $app = MetaApp::where('meta_app_id', $id)->sole();
        $this->assertTrue($app->isPlatforms());
        $page = $this->submit($this->list(), 'add_platform_app', ['name' => 'Again', 'meta_app_id' => $id, 'value' => self::APP_SECRET]);
        $this->assertRefusedAt($page, 'meta_app_id', 'This App ID is already registered.');
    }

    /** C (review P8): each organisation is on a line of its own, so a name cannot pass for somebody else's account. */
    public function test_what_stops_is_listed_by_organisation(): void
    {
        $shared = $this->app_(null, $this->superAdmin, 'Shared app');
        foreach ([$this->tenant, $this->other] as $organisation) {
            app(MetaAppService::class)->give($this->superAdmin, $shared, $organisation);
            $manager = $this->managerOf($organisation);
            $this->number($manager, $organisation, $this->account($manager, $organisation, $shared, 'One <b>'), "Theirs, {$this->other->name}: Main");
            $this->account($manager, $organisation, $shared, 'Two');
        }
        $page = $this->details($shared)->mountAction(TestAction::make('switch_meta_app')->arguments(['app' => $shared->id, 'on' => false]));
        $html = str_replace(["\u{2068}", "\u{2069}"], '', $page->instance()->getMountedAction()->getModalDescription()->toHtml());
        [$first, $second] = [e($this->tenant->name), e($this->other->name)];
        $lines = array_map(trim(...), explode('<br />', $html));
        $of = fn (string $name): string => "{$name}: One &lt;b&gt; (Theirs, {$second}: Main), Two";
        $this->assertStringEndsWith('This stops:', $lines[0]);
        $this->assertEqualsCanonicalizing([$of($first), $of($second)], array_slice($lines, 1));
    }

    /** P3, FR-1404. */
    public function test_an_app_is_given_and_withdrawn(): void
    {
        $shared = $this->app_(null, $this->superAdmin, 'Shared app');
        $this->details($shared)->assertSee('Shared app')->assertSee($shared->meta_app_id)->assertSee($shared->mainAddress->url())
            ->assertSee('No organisation uses it yet')->assertSee('Set by')->assertSee($this->superAdmin->name);
        $this->submit($this->details($shared), 'give_app', ['organisation' => $this->tenant->id])->assertHasNoErrors()
            ->assertSee($this->tenant->name)->assertDontSee('No organisation uses it yet');
        // It has it already, so it cannot be chosen again; suspended organisations cannot be chosen at all.
        $this->submit($this->details($shared), 'give_app', ['organisation' => $this->tenant->id])->assertHasErrors('mountedActions.0.data.organisation');
        $this->submit($this->details($shared), 'give_app', ['organisation' => $this->tenant('leakage-suspended')->id])->assertHasErrors('mountedActions.0.data.organisation');

        $manager = $this->managerOf($this->tenant);
        $this->number($manager, $this->tenant, $this->account($manager, $this->tenant, $shared, 'Their account'), 'Their number');
        $elsewhere = app(MetaAppService::class)->give($this->superAdmin, $shared, $this->other);
        $this->number($this->superAdmin, $this->other, $this->account($this->superAdmin, $this->other, $shared, 'Another account'), 'Another number');
        // What stops is what this organisation has on it, and nothing of the other's.
        $this->details($shared)->mountAction(TestAction::make('withdraw_app')->arguments(['organisation' => $this->tenant->id]))
            ->assertMountedActionModalSee([$this->tenant->name, 'can no longer use this app', 'Their account', 'Their number'])
            ->assertMountedActionModalDontSee(['Another account', 'Another number'])->callMountedAction();
        $this->assertSame([$this->other->id], MetaAppAccess::where('app_id', $shared->id)->whereNull('ended_at')->pluck('tenant_id')->all());
        // Switching the app off stops both.
        $this->details($shared)->mountAction(TestAction::make('switch_meta_app')->arguments(['app' => $shared->id, 'on' => false]))
            ->assertMountedActionModalSee(['After that the messages are lost.', 'Another account', 'Another number'])->callMountedAction();
        $this->assertFalse($shared->refresh()->enabled);
    }

    /** 023 P4, A, C: receiving of a platform app is a super admin's. */
    public function test_receiving_of_a_platform_app_is_switched_here(): void
    {
        $shared = $this->app_(null, $this->superAdmin, 'Shared app');
        app(MetaAppService::class)->give($this->superAdmin, $shared, $this->tenant);
        $manager = $this->managerOf($this->tenant);
        $this->number($manager, $this->tenant, $this->account($manager, $this->tenant, $shared, 'Their account'), 'Their number');
        $switch = fn (bool $on): Testable => $this->details($shared)
            ->mountAction(TestAction::make('switch_receiving')->arguments(['address' => $shared->mainAddress->id, 'on' => $on]));
        $switch(true)->assertMountedActionModalSee(['Receive messages at this address?', 'Messages of customers are stored from now on'])
            ->callMountedAction()->assertNotified('The app secret and the verify token must be in use first.');
        foreach (VaultSecret::where('app_id', $shared->id)->orWhere('address_id', $shared->mainAddress->id)->get() as $secret) {
            $this->vaultCheck($secret->id, 'ingress');
        }
        $switch(true)->callMountedAction()->assertNotified('Saved');
        $this->assertTrue($shared->mainAddress->refresh()->receiving);
        $switch(false)->assertMountedActionModalSee(['Stop receiving?', 'Meta tries again for up to 7 days.', 'Their account', 'Their number'])->callMountedAction();
        $this->assertFalse($shared->mainAddress->refresh()->receiving);
    }

    /** 023 R6, FR-1521: what an app sent in a day, and that it is over its limit. */
    public function test_the_load_of_an_app(): void
    {
        $shared = $this->app_(null, $this->superAdmin, 'Shared app');
        $this->details($shared)->assertDontSee('Last 24 hours');
        $load = fn (array $more): array => $this->writeRow('meta_app_load', [
            'app_id' => $shared->id, 'deliveries_24h' => 1234, 'bytes_24h' => 5 * 1024 ** 2, 'over_since' => null, 'checked_at' => $this->ago(10), ...$more,
        ], 'app_id');
        $load([]);
        $this->details($shared)->assertSee('Last 24 hours: 1,234 of 50,000 deliveries, 5.0 MB of 1 GB')->assertDontSee('Over its limit');
        $load(['deliveries_24h' => 50_001, 'over_since' => '2026-12-30 09:15:00+00']);
        $this->details($shared)->assertSee('Over its limit since 2026-12-30 12:15.');
        // An old count is no news, and limits nobody any more.
        $load(['over_since' => $this->ago(3600), 'checked_at' => $this->ago(900)]);
        $this->details($shared)->assertSee('Last 24 hours: Not checked for 15 minutes')->assertDontSee('Over its limit');
    }

    /** The limits stand in the worker's file; the page only names them. */
    public function test_the_limits_are_the_workers(): void
    {
        $worker = file_get_contents(base_path('../ai-api/app/application/communication/upkeep.py'));
        $this->assertStringContainsString('MOST_DELIVERIES = 50_000', $worker);
        $this->assertStringContainsString('MOST_BYTES = 1024**3', $worker);
        $this->assertSame([50_000, 1024 ** 3], [MetaAppLoad::MOST_DELIVERIES, MetaAppLoad::MOST_BYTES]);
    }

    /** P4, U6, FR-1446: the counts for nobody, and the button. */
    public function test_the_deliveries_that_belong_to_nobody(): void
    {
        $shared = $this->app_(null, $this->superAdmin, 'Shared app');
        $this->addressStatus($shared->mainAddress->id, more: ['unknown_account_7d' => 3, 'unknown_number_7d' => 4, 'not_connected_7d' => 5, 'unowned_kept' => 77]);
        $this->details($shared)->assertSee('Last 7 days, for nobody here: 3 unknown account, 4 unknown number, 5 not connected to this app')
            ->assertSee('Kept, for nobody here: 77')
            ->mountAction(TestAction::make('look_for_owner_again')->arguments(['address' => $shared->mainAddress->id]))
            ->assertMountedActionModalSee(['77 deliveries', 'with the time the customer wrote them'])->callMountedAction()->assertSee('The search was asked for');
        $this->assertNotNull($shared->mainAddress->refresh()->recheck_requested_at);
    }

    /** P3: the platform's page manages the platform's apps, whatever the browser names. */
    public function test_an_organisations_app_is_not_found_here(): void
    {
        $own = $this->app_($this->tenant);
        $shared = $this->app_(null, $this->superAdmin);
        foreach ([(string) $own->id, '999999999', 'abc', '1e3', '99999999999999999999'] as $id) {
            $this->nextRequest();
            $this->get("/admin/{$this->other->slug}/meta-apps/{$id}")->assertNotFound();
        }
        $this->nextRequest();
        $this->get("/admin/{$this->other->slug}/meta-apps/{$shared->id}")->assertOk();
        $before = $this->lastEvent();
        foreach (['rename_meta_app', 'switch_meta_app', 'set_app_secret', 'end_former_secret', 'revoke_app_secret'] as $action) {
            $this->assertRowNotFound($this->details($shared), $action, ['app' => $own->id, 'on' => true], ['name' => 'Mine', 'value' => 'mine']);
        }
        foreach (['make_verify_token', 'revoke_verify_token', 'switch_webhook_address', 'switch_receiving', 'look_for_owner_again'] as $action) {
            $this->assertRowNotFound($this->details($shared), $action, ['address' => $own->mainAddress->id, 'on' => true]);
        }
        $this->assertSame($before, $this->lastEvent());
    }

    /** FR-1437. */
    public function test_only_a_super_admin_opens_these_pages(): void
    {
        $shared = $this->app_(null, $this->superAdmin);
        $account = $this->account($manager = $this->managerOf($this->tenant), $this->tenant, $this->app_($this->tenant, $manager));
        $owner = User::factory()->create();
        $this->addMember($this->tenant, $owner, 'owner');
        foreach ([$manager, $owner] as $member) {
            $this->openPanel($member, $this->tenant);
            foreach (['meta-apps', "meta-apps/{$shared->id}"] as $path) {
                $this->nextRequest();
                $this->get("/admin/leakage-two/{$path}")->assertForbidden();
            }
            $this->nextRequest();
            Livewire::test(MetaApps::class)->assertForbidden();
            Livewire::test(MetaAppDetails::class, ['app' => (string) $shared->id])->assertForbidden();
        }
        $this->assertFalse($account->refresh()->isConfirmed());
        $this->assertSame(1, WhatsappAccount::where('tenant_id', $this->tenant->id)->count());
    }
}
