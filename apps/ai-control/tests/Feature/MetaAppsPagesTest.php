<?php

namespace Tests\Feature;

use App\Filament\Pages\Channels;
use App\Filament\Pages\MetaAppDetails;
use App\Filament\Pages\MetaApps;
use App\Models\MetaApp;
use App\Models\MetaAppAccess;
use App\Models\Tenant;
use App\Models\User;
use App\Models\VaultSecret;
use App\Models\WhatsappAccount;
use App\Services\ChannelService;
use App\Services\FeatureService;
use App\Services\MetaAppService;
use Filament\Actions\Testing\TestAction;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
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
        $this->emptyChannelStatus();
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

    /** P2, FR-1406: from every organisation, and only these. */
    public function test_the_accounts_that_wait_are_confirmed_here(): void
    {
        $manager = $this->managerOf($this->tenant);
        $app = $this->app_($this->tenant, $manager);
        [$first, $second] = [$this->account($manager, $this->tenant, $app, 'Waiting one'), $this->account($manager, $this->tenant, $app, 'Waiting two')];
        $this->number($manager, $this->tenant, $first, 'Admissions');
        $this->list()->assertSee('Waiting for confirmation')->assertSeeInOrder(['Waiting one', 'Waiting two'])->assertSee($first->waba_id)->assertSee($this->tenant->name)
            ->mountAction(TestAction::make('confirm_account')->arguments(['account' => $first->id, 'waba_id' => $first->waba_id]))
            ->assertMountedActionModalSee([$first->waba_id, "Compare the WABA ID with the one in {$this->tenant->name}'s Meta business.",
                'This cannot be undone: the account stays with this organisation for good, and no other one can ever have it.'])
            ->callMountedAction()->assertDontSee('Waiting one')->assertSee('Waiting two');
        $this->assertSame([true, false], [$first->refresh()->isConfirmed(), $second->refresh()->isConfirmed()]);
        $this->assertSame($this->superAdmin->id, $first->confirmed_by_user_id);
        $this->list()->assertDontSee('Waiting one')->assertSee('Waiting two');
    }

    /** A10 (review P2): while a super admin compares the ID in Meta, the organisation types another one. */
    public function test_only_the_id_that_was_compared_is_confirmed(): void
    {
        $manager = $this->managerOf($this->tenant);
        $account = $this->account($manager, $this->tenant, $this->app_($this->tenant, $manager));
        $compared = $account->waba_id;
        $open = $this->list()->mountAction(TestAction::make('confirm_account')->arguments(['account' => $account->id, 'waba_id' => $compared]))
            ->assertMountedActionModalSee($compared);
        app(ChannelService::class)->changeAccount($manager, $this->tenant, $account->id, 'Main account', $another = $this->metaId());
        $this->nextRequest();
        // The question shows what will be confirmed, also when it is drawn again.
        $open->call('$refresh')->assertMountedActionModalSee($compared)->assertMountedActionModalDontSee($another);
        $this->nextRequest();
        $open->callMountedAction()->assertNotified('The ID was changed in the meantime. Compare it again.')->assertSee($another);
        $this->assertFalse($account->refresh()->isConfirmed());
        // The button on the page has the ID that stands beside it.
        $this->list()->assertSeeHtml($another)
            ->mountAction(TestAction::make('confirm_account')->arguments(['account' => $account->id]))->callMountedAction()
            ->assertNotified('The ID was changed in the meantime. Compare it again.');
        $this->assertFalse($account->refresh()->isConfirmed());
    }

    /** P2 (review P5): one organisation can add as many as it likes. The others' must not vanish without a word. */
    public function test_a_long_list_of_waiting_accounts_says_so(): void
    {
        $manager = $this->managerOf($this->tenant);
        $app = $this->app_($this->tenant, $manager);
        $first = $this->account($manager, $this->tenant, $app, 'Waiting 0');
        $more = 'The oldest 100 of 101 are shown. The others are on the pages of their organisations.';
        $row = collect((array) DB::table('whatsapp_accounts')->find($first->id))->only(['tenant_id', 'created_by_user_id']);
        DB::table('whatsapp_accounts')->insert(array_map(
            fn (int $n): array => [...$row, 'waba_id' => (string) (10 ** 14 + $n), 'name' => "Waiting {$n}"], range(1, 99)));
        $this->list()->assertSee('Waiting 99')->assertDontSee('are shown');
        $last = $this->account($manager, $this->tenant, $app, 'The last one');
        $this->list()->assertSee('Waiting 99')->assertSee($more)->assertDontSee($last->waba_id);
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
        foreach (['make_verify_token', 'revoke_verify_token', 'switch_webhook_address', 'look_for_owner_again'] as $action) {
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
