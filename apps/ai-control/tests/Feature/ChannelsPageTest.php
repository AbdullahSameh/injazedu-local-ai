<?php

namespace Tests\Feature;

use App\Filament\Pages\Channels;
use App\Models\ChannelNumber;
use App\Models\ChannelToken;
use App\Models\MetaApp;
use App\Models\Tenant;
use App\Models\User;
use App\Models\VaultSecret;
use App\Models\WebhookAddress;
use App\Models\WhatsappAccount;
use App\Models\WhatsappConnection;
use App\Services\ChannelService;
use App\Services\FeatureService;
use App\Services\MetaAppService;
use App\Services\SecretService;
use App\Support\ChannelStatus;
use Filament\Actions\Testing\TestAction;
use Filament\Facades\Filament;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Carbon;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use PHPUnit\Framework\Attributes\DataProvider;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsChannelStatus;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * PF-M4b T1440, T1455 (FR-1409…FR-1411, FR-1421, FR-1427, FR-1434, FR-1435, FR-1437, FR-1438, SC-1401; specs/022
 * contracts/channels-panel.md P1, P4, R1–R7 and contracts/vault.md C3).
 */
class ChannelsPageTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use SeedsChannelStatus;
    use SignsIn;

    private Tenant $tenant;

    private Tenant $other;

    protected function setUp(): void
    {
        parent::setUp();
        $this->tenant = $this->tenant('leakage-two');
        $this->other = $this->tenant();
        $this->emptyChannelStatus();
        app(FeatureService::class)->switchOrganisation($this->superAdmin(), $this->tenant, 'channels', true);
    }

    private function signInHere(?User $user = null): User
    {
        $user ??= $this->managerOf($this->tenant);
        $this->openPanel($user, $this->tenant);
        $this->nextRequest();

        return $user;
    }

    private function page(): Testable
    {
        $this->nextRequest();

        return Livewire::test(Channels::class);
    }

    private function row(string $action, array $arguments): TestAction
    {
        return TestAction::make($action)->arguments($arguments);
    }

    /** SC-1401, US1: from an empty page to a number with every step done that this release has. */
    public function test_an_organisation_connects_itself(): void
    {
        $owner = $this->signInHere();
        $empty = $this->page()->assertSee('Start with a Meta app: add your own, or ask the platform for a shared one.')->assertSee('No number yet');
        $this->submit($empty, 'add_own_app', ['name' => 'Our app', 'meta_app_id' => $appId = $this->metaId(), 'value' => self::APP_SECRET])
            ->assertHasNoErrors()->assertDispatched('verify-token-made')
            ->assertSee($appId)->assertSee('Main address')->assertSee('Not confirmed by Meta yet');
        $app = MetaApp::where('meta_app_id', $appId)->sole();
        $this->assertSame([$this->tenant->id, $owner->id], [$app->owner_tenant_id, $app->created_by_user_id]);
        $this->page()->assertSee($app->mainAddress->url())
            ->assertSee('Enter this address and the verify token', false);

        $this->submit($this->page(), 'add_access_token', ['app_id' => $app->id, 'value' => self::ACCESS_TOKEN])->assertHasNoErrors();
        $token = ChannelToken::where('tenant_id', $this->tenant->id)->sole();
        $this->submit($this->page(), 'add_whatsapp_account', [
            'name' => 'Main account', 'waba_id' => $waba = $this->metaId(), 'app_id' => $app->id, 'token_id' => $token->id,
        ])->assertHasNoErrors()->assertSee($waba)->assertSee('Not confirmed yet');
        $account = WhatsappAccount::where('waba_id', $waba)->sole();
        $this->submit($this->page(), 'add_number', [
            'name' => 'Support', 'external_id' => $external = $this->metaId(), 'account' => $account->id, 'timezone' => 'Asia/Riyadh',
        ])->assertHasNoErrors()->assertSee($external)->assertSee('Active')->assertSee('2 of 5 steps')
            ->assertSee('Sending messages: Comes with the next release');
        $number = ChannelNumber::where('external_id', $external)->sole();
        $this->assertFalse($number->sending_enabled);

        // The platform compares the ID, and Meta calls the address.
        app(ChannelService::class)->confirmAccount($this->superAdmin(), $account, $account->waba_id);
        $this->addressStatus($app->mainAddress->id);
        $this->page()->assertSee('4 of 5 steps')->assertSee('Confirmed by Meta')
            ->mountAction($this->row('number_steps', ['number' => $number->id]))
            ->assertSeeInOrder([
                'Set the app secret', 'Done', 'Enter the webhook address in Meta', 'Done', 'The account is confirmed by the platform, and not suspended', 'Done',
                'Choose an access token', 'Done', 'Connect to WhatsApp', 'Comes with the next release',
            ]);
    }

    /** US1.3. */
    public function test_two_accounts_and_three_numbers_share_one_token(): void
    {
        $actor = $this->signInHere();
        $app = $this->app_($this->tenant, $actor);
        $token = app(ChannelService::class)->addToken($actor, $this->tenant, $app->id, self::ACCESS_TOKEN);
        $first = $this->account($actor, $this->tenant, $app, 'First', $token->id);
        $second = $this->account($actor, $this->tenant, $app, 'Second', $token->id);
        $this->number($actor, $this->tenant, $first, 'Support');
        $this->number($actor, $this->tenant, $first, 'Admissions');
        $this->number($actor, $this->tenant, $second, 'Alumni');
        $html = $this->page()->assertSeeInOrder(['Support', 'First', 'Admissions', 'First', 'Alumni', 'Second'])->html();
        $fingerprint = VaultSecret::where('token_id', $token->id)->value('fingerprint');
        $this->assertSame(3, substr_count(strip_tags($html), $fingerprint), 'beside each account, and in the list of tokens');
    }

    /** FR-1410, A5. */
    public function test_a_number_is_changed_paused_and_disconnected(): void
    {
        $actor = $this->signInHere();
        $account = $this->account($actor, $this->tenant, $this->app_($this->tenant, $actor));
        $number = $this->number($actor, $this->tenant, $account);
        $row = fn (string $action): TestAction => $this->row($action, ['number' => $number->id]);
        $act = fn (string $action, array $data = []): Testable => $this->submit($this->page(), $action, $data, ['number' => $number->id]);

        $act('edit_number', ['name' => 'Help desk'])->assertHasNoErrors()->assertSee('Help desk');
        $this->page()->mountAction($row('pause_number'))->assertMountedActionModalSee('Nothing is sent from it any more.')->callMountedAction()->assertSee('Paused');
        $act('resume_number')->assertSee('Active');
        $this->page()->mountAction($row('disconnect_number'))->assertMountedActionModalSee('Its conversations stay')->callMountedAction()->assertSee('Disconnected');
        $act('reconnect_number')->assertSee('Active');
        $this->assertSame(['Help desk', 'active'], [$number->refresh()->display_name, $number->status]);
        // Somebody was faster: the sentence, and nothing changes.
        $act('resume_number')->assertNotified('The number is Active now.');
    }

    /** A7, C. */
    public function test_an_account_moves_from_one_app_to_another(): void
    {
        $actor = $this->signInHere();
        [$old, $new] = [$this->app_($this->tenant, $actor, 'Old app'), $this->app_($this->tenant, $actor, 'New app')];
        $account = $this->account($actor, $this->tenant, $old);
        $this->number($actor, $this->tenant, $account);
        $this->submit($this->page(), 'connect_through_app', ['app_id' => $new->id], ['account' => $account->id])
            ->assertHasNoErrors()->assertSeeInOrder(['Old app', 'Sends through this app', 'New app', 'Receives only']);
        $sending = WhatsappConnection::where('whatsapp_account_id', $account->id)->where('for_sending', true)->sole();
        $next = WhatsappConnection::where('whatsapp_account_id', $account->id)->where('for_sending', false)->sole();

        $end = fn (array $data = []): Testable => $this->submit($this->page(), 'end_connection', $data, ['connection' => $sending->id]);
        $end()->assertMountedActionModalSee(['are refused from now on', 'Main account', 'Support'])
            ->assertHasErrors(['mountedActions.0.data.next_id' => 'required']);
        $end(['next_id' => $next->id])->assertHasNoErrors();
        $this->assertTrue($next->refresh()->for_sending);
        $this->assertNotNull($sending->refresh()->ended_at);
        // The last one can end too, and nothing has to be chosen.
        $this->submit($this->page(), 'end_connection', [], ['connection' => $next->id])->assertHasNoErrors();
        $this->assertNotNull($next->refresh()->ended_at);
    }

    /** US1.5, N2: beside the field, and without a word about the other organisation. */
    public function test_an_id_of_another_organisation_is_refused_beside_its_field(): void
    {
        $theirs = $this->account($superAdmin = $this->superAdmin(), $this->other, $this->app_($this->other, $superAdmin), 'Their secret name');
        $theirNumber = $this->number($superAdmin, $this->other, $theirs, 'Their number');
        $actor = $this->signInHere();
        $app = $this->app_($this->tenant, $actor);
        $account = $this->account($actor, $this->tenant, $app);
        $page = $this->submit($this->page(), 'add_whatsapp_account', ['name' => 'Mine', 'waba_id' => $theirs->waba_id, 'app_id' => $app->id])
            ->assertDontSee($this->other->name)->assertDontSee('Their');
        $this->assertRefusedAt($page, 'waba_id', 'This account is already registered.');
        // Nobody checks a number, so one that is typed elsewhere is no obstacle, and nothing says that it is (FR-1406).
        foreach ([false, true] as $again) {
            $page = $this->submit($this->page(), 'add_number', ['name' => 'Mine', 'external_id' => $theirNumber->external_id, 'account' => $account->id, 'timezone' => 'Asia/Riyadh'])
                ->assertDontSee($this->other->name)->assertDontSee('Their');
            $again ? $this->assertRefusedAt($page, 'external_id', 'This number is already registered.') : $page->assertHasNoErrors();
        }
    }

    /** US2.6, R7. */
    public function test_of_a_platform_app_only_the_name_and_whether_it_works(): void
    {
        $superAdmin = $this->superAdmin();
        $shared = $this->app_(null, $superAdmin, 'Shared app');
        foreach ([$this->tenant, $this->other] as $tenant) {
            app(MetaAppService::class)->give($superAdmin, $shared, $tenant);
        }
        $secrets = VaultSecret::where('app_id', $shared->id)->orWhere('address_id', $shared->mainAddress->id)->get();
        $this->assertCount(2, $secrets);
        $actor = $this->signInHere();
        $this->account($actor, $this->tenant, $shared);
        $page = $this->page()->assertSee('Shared app')->assertSee($shared->meta_app_id)->assertSee('Managed by the platform')->assertSee('Works')
            ->assertDontSee($shared->mainAddress->path_key)->assertDontSee('Main address')
            ->assertDontSee($this->other->name)->assertDontSee($superAdmin->name);
        foreach ($secrets as $secret) {
            $page->assertDontSee($secret->fingerprint);
        }
        // Nor may the member act on it, whatever the browser sends.
        foreach (['rename_meta_app', 'switch_meta_app', 'set_app_secret', 'revoke_app_secret'] as $action) {
            $this->assertRowNotFound($this->page(), $action, ['app' => $shared->id], ['name' => 'Mine', 'value' => 'mine']);
        }
        $this->assertRowNotFound($this->page(), 'make_verify_token', ['address' => $shared->mainAddress->id]);

        app(MetaAppService::class)->withdraw($superAdmin, $shared, $this->tenant);
        $this->page()->assertSee('Withdrawn by the platform');
        $this->page()->mountAction('add_whatsapp_account')->assertMountedActionModalDontSee("Shared app · {$shared->meta_app_id}");
    }

    /** N2, FR-1437: an id from another organisation, in every action that takes one. */
    public function test_no_action_finds_another_organisations_row(): void
    {
        $superAdmin = $this->superAdmin();
        $app = $this->app_($this->other, $superAdmin);
        $token = app(ChannelService::class)->addToken($superAdmin, $this->other, $app->id, 'theirs');
        $account = $this->account($superAdmin, $this->other, $app, token: $token->id);
        $number = $this->number($superAdmin, $this->other, $account);
        $connection = $account->connections()->sole();
        $rows = [
            'number' => $number->id, 'account' => $account->id, 'connection' => $connection->id, 'token' => $token->id,
            'app' => $app->id, 'address' => $app->mainAddress->id,
        ];
        $this->signInHere();
        $before = $this->lastEvent();
        $tried = 0;
        foreach ($this->rowActionsOf(Channels::class) as $name) {
            if (in_array($name, ['add_number', 'add_whatsapp_account', 'add_access_token', 'add_own_app', 'confirm_account', 'suspend_account', 'resume_account', 'look_for_owner_again'], true)) {
                continue; // Without a row, or a super admin's (below).
            }
            $this->assertRowNotFound($this->page(), $name, [...$rows, 'on' => true], [
                'name' => 'Mine', 'value' => 'mine', 'external_id' => '12345', 'waba_id' => '12345', 'timezone' => 'UTC',
            ]);
            $tried++;
        }
        $this->assertSame(21, $tried);
        $this->assertSame($before, $this->lastEvent());
        foreach (['confirm_account', 'suspend_account', 'resume_account', 'look_for_owner_again'] as $name) {
            $this->page()->assertActionHidden($this->row($name, $rows));
        }
    }

    /** Everything of the last answer: the page, its state and what an act returned. */
    private function answerOf(Testable $page): string
    {
        $state = (new \ReflectionProperty($page, 'lastState'))->getValue($page);

        return html_entity_decode($state->getResponse()->getContent().$state->getHtml().json_encode([$state->getSnapshot(), $state->getEffects()], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES), ENT_QUOTES);
    }

    /** N2 (review P1): the browser names the question of a super admin's act, which it was never offered. */
    #[DataProvider('waysToOpenAnAct')]
    public function test_a_member_cannot_draw_a_super_admins_question(string $how): void
    {
        $theirs = $this->managerOf($this->other);
        $app = $this->app_($this->other, $theirs);
        $account = $this->account($theirs, $this->other, $app, 'THEIR-ACCOUNT');
        $this->number($theirs, $this->other, $account, 'THEIR-NUMBER');
        $manager = $this->signInHere();
        $own = $this->app_($this->tenant, $manager);
        $this->addressStatus($own->mainAddress->id, more: ['unowned_kept' => 77_881]);
        foreach (['confirm_account', 'suspend_account', 'resume_account', 'look_for_owner_again'] as $name) {
            $this->signInHere($manager);
            $page = $this->page();
            $arguments = ['account' => $account->id, 'address' => $own->mainAddress->id];
            $forged = ['mountedActions' => [['name' => $name, 'arguments' => $arguments, 'context' => []]]];
            match ($how) {
                'as state' => $page->update(updates: $forged),
                'as state, and pressed' => $page->update(calls: [['path' => '', 'method' => 'callMountedAction', 'params' => []]], updates: $forged),
                'as state, and closed' => $page->update(calls: [['path' => '', 'method' => 'forceRender', 'params' => []]], updates: $forged),
                'by its name' => $page->call('mountAction', $name, $arguments),
            };
            $how === 'by its name' ? $page->assertOk() : $page->assertForbidden();
            foreach ([$account->waba_id, "{$this->other->name}'s Meta", 'THEIR-ACCOUNT', 'THEIR-NUMBER', '77881'] as $theirs_) {
                $this->assertStringNotContainsString($theirs_, $this->answerOf($page), "{$name}, {$how}");
            }
        }
        $this->assertFalse($account->refresh()->isConfirmed());
        $this->assertNull($own->mainAddress->refresh()->recheck_requested_at);
    }

    /** @return array<string, array{string}> */
    public static function waysToOpenAnAct(): array
    {
        return array_map(fn (string $how): array => [$how], array_combine($all = [
            'as state', 'as state, and pressed', 'as state, and closed', 'by its name',
        ], $all));
    }

    /** Review P6: what an act made is a row with columns that the page does not show. */
    public function test_an_act_returns_nothing_to_the_browser(): void
    {
        $manager = $this->signInHere();
        $shared = $this->app_(null, $platform = $this->superAdmin());
        app(MetaAppService::class)->give($platform, $shared, $this->tenant);
        $own = $this->app_($this->tenant, $manager);
        $acts = [
            ['add_access_token', ['app_id' => $shared->id, 'value' => 'a-new-token'], []],
            ['set_app_secret', ['value' => 'a-new-secret', 'leaked' => 'no'], ['app' => $own->id, 'replace' => true]],
            ['rename_meta_app', ['name' => 'New'], ['app' => $own->id]],
            ['make_verify_token', [], ['address' => $own->mainAddress->id]],
            ['add_own_app', ['name' => 'Next', 'meta_app_id' => $this->metaId(), 'value' => 'its-secret'], []],
        ];
        foreach ($acts as [$name, $data, $arguments]) {
            $page = $this->submit($this->page(), $name, $data, $arguments)->assertHasNoErrors();
            $state = (new \ReflectionProperty($page, 'lastState'))->getValue($page);
            $this->assertSame([], array_filter($state->getEffects()['returns'] ?? []), $name);
        }
    }

    /** Review P7, EC-6: the page still says "Set a value", and somebody has set one since. */
    public function test_an_old_page_does_not_skip_the_question_of_a_leak(): void
    {
        $manager = $this->signInHere();
        $app = $this->app_($this->tenant, $manager);
        $secrets = app(SecretService::class);
        $secrets->revoke($manager, $this->tenant, $app);
        $old = $this->page();
        $current = $secrets->set($manager, $this->tenant, $app, 'set-by-somebody');
        $page = $this->submit($old, 'set_app_secret', ['value' => 'mine'], ['app' => $app->id, 'replace' => false]);
        $this->assertRefusedAt($page, 'value', 'Somebody has set a value in the meantime. Close this form and choose "Replace".');
        $this->assertSame([$current->id], VaultSecret::where('app_id', $app->id)->whereNull('ended_at')->pluck('id')->all());
    }

    /** @return list<string> */
    private function rowActionsOf(string $page): array
    {
        $actions = (new \ReflectionMethod($page, 'rowActions'))->invoke(Livewire::test($page)->instance());

        return array_map(fn ($action): string => $action->getName(), $actions);
    }

    /** P4. */
    public function test_a_super_admin_confirms_and_sees_what_belongs_to_nobody(): void
    {
        $actor = $this->managerOf($this->tenant);
        $app = $this->app_($this->tenant, $actor);
        $account = $this->account($actor, $this->tenant, $app);
        $this->number($actor, $this->tenant, $account);
        $this->addressStatus($app->mainAddress->id, more: ['unknown_account_7d' => 3, 'unknown_number_7d' => 4, 'not_connected_7d' => 5, 'unowned_kept' => 77]);
        $counts = 'Last 7 days, for nobody here: 3 unknown account, 4 unknown number, 5 not connected to this app';

        $this->signInHere($actor);
        $this->page()->assertDontSee('for nobody here')->assertDontSee('Confirm the account')->assertDontSee('Look for the owner again');

        $this->signInHere($this->superAdmin());
        $this->page()->assertSee($counts)->assertSee('Kept, for nobody here: 77')
            ->mountAction($this->row('confirm_account', ['account' => $account->id, 'waba_id' => $account->waba_id]))
            ->assertMountedActionModalSee([$account->waba_id, $this->tenant->name])
            ->assertMountedActionModalSee('This cannot be undone')
            ->callMountedAction()->assertDontSee('Confirm the account');
        $this->assertTrue($account->refresh()->isConfirmed());
        $this->page()->mountAction($this->row('suspend_account', ['account' => $account->id]))
            ->assertMountedActionModalSee(['Support', 'It stays with this organisation'])->callMountedAction()->assertSee('Account suspended');
        $this->assertTrue($account->refresh()->isSuspended());
        $this->page()->callAction($this->row('resume_account', ['account' => $account->id]))->assertDontSee('Account suspended');
        $this->assertTrue($account->refresh()->in_use);

        $look = $this->row('look_for_owner_again', ['address' => $app->mainAddress->id]);
        $this->page()->mountAction($look)->assertMountedActionModalSee('77 deliveries')->callMountedAction()->assertSee('The search was asked for');
        $this->assertNotNull($app->mainAddress->refresh()->recheck_requested_at);
    }

    /** A3, D-PF-161: what a super admin adds is confirmed at once, so the form says it before. */
    public function test_a_super_admin_reads_that_adding_is_for_ever(): void
    {
        $sentence = 'What you add here is confirmed at once. This cannot be undone';
        $this->signInHere();
        $this->page()->mountAction('add_whatsapp_account')->assertMountedActionModalDontSee($sentence);
        $this->signInHere($this->superAdmin());
        $this->page()->mountAction('add_whatsapp_account')->assertMountedActionModalSee($sentence);
    }

    /** US4, C: what stops is said by name, and "it leaked" has no default. */
    public function test_the_app_secret_is_replaced_and_revoked(): void
    {
        $actor = $this->signInHere();
        $app = $this->app_($this->tenant, $actor);
        $this->number($actor, $this->tenant, $this->account($actor, $this->tenant, $app));
        $replace = fn (string $value, array $more = []): Testable => $this->submit($this->page(), 'set_app_secret',
            ['value' => $value, ...$more], ['app' => $app->id, 'replace' => true]);
        $replace('next-value')->assertHasErrors(['mountedActions.0.data.leaked' => 'required']);
        $replace('next-value', ['leaked' => 'no'])->assertHasNoErrors()->assertSee('is still accepted for receiving until');
        $this->assertRefusedAt($replace('next-value', ['leaked' => 'no']), 'value', 'This is the value already in use. Nothing was changed.');
        $this->submit($this->page(), 'end_former_secret', [], ['app' => $app->id])->assertDontSee('is still accepted for receiving until');
        $replace('third-value', ['leaked' => 'yes'])->assertDontSee('is still accepted for receiving until');
        $this->assertSame('leaked', VaultSecret::where('app_id', $app->id)->whereNotNull('ended_at')->latest('id')->value('end_reason'));

        $this->page()->mountAction($this->row('revoke_app_secret', ['app' => $app->id]))
            ->assertMountedActionModalSee(['This stops:', 'Main account', 'Support'])
            ->callMountedAction()->assertSee('The app secret is missing')->assertSee('Set a value');
        $this->submit($this->page(), 'set_app_secret', ['value' => 'fourth-value'], ['app' => $app->id])->assertHasNoErrors()->assertSee('Works');
    }

    public function test_the_app_and_its_address_are_switched(): void
    {
        $actor = $this->signInHere();
        $app = $this->app_($this->tenant, $actor);
        $address = $app->mainAddress;
        $this->number($actor, $this->tenant, $this->account($actor, $this->tenant, $app));
        $this->page()->mountAction($this->row('switch_meta_app', ['app' => $app->id, 'on' => false]))
            ->assertMountedActionModalSee(['After that the messages are lost.', 'Main account'])->callMountedAction()->assertSee('Switched off');
        $this->assertFalse($app->refresh()->enabled);
        $this->submit($this->page(), 'switch_meta_app', [], ['app' => $app->id, 'on' => true])->assertSee('Works');
        $this->page()->mountAction($this->row('switch_webhook_address', ['address' => $address->id, 'on' => false]))
            ->assertMountedActionModalSee(['After that the messages are lost.', 'Support'])->callMountedAction();
        $this->assertFalse($address->refresh()->enabled);
        $this->page()->mountAction($this->row('revoke_verify_token', ['address' => $address->id]))
            ->assertMountedActionModalSee('until you make a new token')->callMountedAction();
        $this->assertSame(0, VaultSecret::where('address_id', $address->id)->current()->count());
        $this->submit($this->page(), 'make_verify_token', [], ['address' => $address->id])->assertDispatched('verify-token-made');
        $this->submit($this->page(), 'rename_meta_app', ['name' => 'New name'], ['app' => $app->id])->assertSee('New name');
    }

    /** R6. */
    public function test_after_a_token_is_replaced_the_page_reminds_of_meta(): void
    {
        $actor = $this->signInHere();
        $app = $this->app_($this->tenant, $actor);
        $token = app(ChannelService::class)->addToken($actor, $this->tenant, $app->id, self::ACCESS_TOKEN);
        $reminder = 'Revoke the former token in Meta too. We cannot do that.';
        $page = $this->submit($this->page()->assertDontSee($reminder), 'set_access_token', ['value' => 'another-token'], ['token' => $token->id, 'replace' => true])
            ->assertHasNoErrors()->assertSee($reminder);
        $page->call('$refresh')->assertSee($reminder);
        $this->page()->assertDontSee($reminder);
        $this->submit($this->page(), 'revoke_access_token', [], ['token' => $token->id])->assertSee($reminder);
        $this->submit($this->page(), 'set_access_token', ['value' => 'third-token'], ['token' => $token->id])->assertDontSee($reminder);
    }

    /** R6, contracts/vault.md A8: after a lost key the same token is entered again. It is the one in use, so nobody may revoke it in Meta. */
    public function test_the_same_token_entered_again_is_no_former_one(): void
    {
        $actor = $this->signInHere();
        $token = app(ChannelService::class)->addToken($actor, $this->tenant, $this->app_($this->tenant, $actor)->id, self::ACCESS_TOKEN);
        $this->vaultCheck(VaultSecret::where('token_id', $token->id)->sole()->id, 'worker', false);
        $reminder = 'Revoke the former token in Meta too. We cannot do that.';
        $row = ['token' => $token->id, 'replace' => true];
        $this->submit($this->page(), 'set_access_token', ['value' => self::ACCESS_TOKEN], $row)->assertNotified('Saved')->assertDontSee($reminder);
        $this->submit($this->page(), 'set_access_token', ['value' => 'another-token'], $row)->assertNotified('Saved')->assertSee($reminder);
    }

    /** N3, R4: shown, locked, and the database's login has no right to it. */
    public function test_receiving_and_sending_are_locked(): void
    {
        $actor = $this->signInHere();
        $app = $this->app_($this->tenant, $actor);
        $number = $this->number($actor, $this->tenant, $this->account($actor, $this->tenant, $app));
        $this->page()->assertSee('Receiving messages: Comes with the next release')->assertSee('Sending messages: Comes with the next release');
        foreach ([[WebhookAddress::class, $app->mainAddress->id, 'receiving'], [ChannelNumber::class, $number->id, 'sending_enabled']] as [$model, $id, $column]) {
            $this->assertDatabaseRefuses(fn () => $model::query()->whereKey($id)->update([$column => true]));
        }
    }

    private function assertDatabaseRefuses(callable $act): void
    {
        try {
            \Illuminate\Support\Facades\DB::transaction($act);
        } catch (\Illuminate\Database\QueryException $e) {
            $this->assertStringContainsString('permission denied', $e->getMessage());

            return;
        }
        $this->fail('The database allowed it.');
    }

    /** FR-1438, FR-1437. */
    public function test_without_the_feature_or_the_permission_there_is_no_page(): void
    {
        $this->signInHere();
        $this->get('/admin/leakage-two/channels')->assertOk();
        app(FeatureService::class)->switchOrganisation($this->superAdmin(), $this->tenant, 'channels', false);
        $this->nextRequest();
        $this->get('/admin/leakage-two/channels')->assertForbidden();
        app(FeatureService::class)->switchOrganisation($this->superAdmin(), $this->tenant, 'channels', true);

        $agent = User::factory()->create();
        $this->addMember($this->tenant, $agent, 'agent');
        $this->signInHere($agent);
        $this->get('/admin/leakage-two/channels')->assertForbidden();
        Livewire::test(Channels::class)->assertForbidden();
    }

    // --- How it is (T1455) ---

    /**
     * Vault C3. The checks of the app secret by the two services: opens or not, and its age.
     *
     * @return array<string, array{0: array<string, array{0: bool, 1: int}>, 1: string}>
     */
    public static function checks(): array
    {
        return [
            'both open it' => [['ingress' => [true, 0], 'worker' => [true, 299]], 'In use'],
            'one has not answered' => [['ingress' => [true, 0]], 'Waiting for the service'],
            'nobody has answered' => [[], 'Waiting for the service'],
            'one answer is old' => [['ingress' => [true, 0], 'worker' => [true, 301]], 'Waiting for the service'],
            'one cannot' => [['ingress' => [true, 0], 'worker' => [false, 0]], 'Cannot be opened'],
            'one could not, long ago' => [['ingress' => [false, 9999]], 'Cannot be opened'],
        ];
    }

    #[DataProvider('checks')]
    public function test_the_state_of_a_secret(array $checks, string $word): void
    {
        $actor = $this->signInHere();
        $app = $this->app_($this->tenant, $actor);
        $secret = VaultSecret::where('app_id', $app->id)->sole();
        foreach ($checks as $reader => [$opens, $age]) {
            $this->vaultCheck($secret->id, $reader, $opens, $age);
        }
        $this->assertSame($word, ChannelStatus::SECRET_STATES[ChannelStatus::ofSecret($secret->load('checks'))]);
        // Beside the secret itself.
        $this->page()->assertSeeInOrder(['App secret', $word, $secret->fingerprint]);
    }

    /** The public service does not look at the secrets of an address that is off, so its silence says nothing. */
    public function test_a_secret_of_an_app_that_is_off(): void
    {
        $actor = $this->signInHere();
        $app = $this->app_($this->tenant, $actor);
        $secret = VaultSecret::where('app_id', $app->id)->sole();
        app(MetaAppService::class)->switch($actor, $this->tenant, $app, false);
        $this->page()->assertSee('Not checked while it is off')->assertDontSee('Waiting for the service');
        app(MetaAppService::class)->switch($actor, $this->tenant, $app, true);
        app(MetaAppService::class)->switchAddress($actor, $this->tenant, $app->mainAddress, false);
        $this->page()->assertSee('Not checked while it is off')->assertDontSee('Waiting for the service');
        $this->vaultCheck($secret->id, 'worker', false);
        $this->page()->assertSee('Cannot be opened')->assertSee('Its service cannot open the app secret');
    }

    /** R3, T4. */
    public function test_the_state_of_an_address(): void
    {
        $actor = $this->signInHere();
        $id = $this->app_($this->tenant, $actor)->mainAddress->id;
        $this->page()->assertSee('Not confirmed by Meta yet')->assertSee('No delivery yet')->assertDontSee('Last hour')->assertDontSee('Not checked for');
        $counts = ['signatures_refused_1h' => 6, 'unreadable_1h' => 7, 'last_delivery_at' => now()->subMinutes(5)];
        $this->addressStatus($id, age: 110, more: $counts);
        $this->page()->assertSee('Confirmed by Meta '.ChannelStatus::time(now()->subHour()))->assertSee('Last delivery 5 minutes ago')
            ->assertSee('Last hour: 6 with a wrong signature, 7 not readable')->assertDontSee('Not checked for');
        // An old number is not shown as if it were fresh.
        $this->addressStatus($id, age: 600, more: $counts);
        $this->page()->assertSee('Not checked for 10 minutes')->assertDontSee('Last hour')->assertSee('Confirmed by Meta');
    }

    /** FR-1421, R5. The last day still counts. @return array<string, array{0: ?int, 1: string, 2: bool}> */
    public static function ends(): array
    {
        return [
            'no end' => [null, 'No end date', false],
            '15 days' => [15, 'Ends in 15 days', false],
            '14 days' => [14, 'Ends in 14 days', true],
            'today' => [0, 'Ends in 0 days', true],
            'yesterday' => [-1, 'Ended on ', true],
        ];
    }

    #[DataProvider('ends')]
    public function test_a_token_that_ends(?int $days, string $word, bool $marked): void
    {
        $actor = $this->signInHere();
        $app = $this->app_($this->tenant, $actor);
        $date = $days === null ? null : Carbon::today('Asia/Riyadh')->addDays($days)->format('Y-m-d');
        $this->submit($this->page(), 'add_access_token', ['app_id' => $app->id, 'value' => self::ACCESS_TOKEN, 'expires_on' => $date])->assertHasNoErrors();
        $secret = VaultSecret::where('kind', 'access_token')->where('tenant_id', $this->tenant->id)->sole();
        $this->assertSame($date, $secret->expires_on?->format('Y-m-d'));
        $this->assertSame($marked, ChannelStatus::ending($secret->expires_on) !== null);
        $this->page()->assertSee($word);
    }

    /** FR-1421: Meta can give a System User's token an end date, so the page may not say that it has none. */
    public function test_the_page_asks_for_the_end_date_that_meta_gives(): void
    {
        $this->app_($this->tenant, $this->signInHere());
        $says = 'Use a token of a System User. If it has an end date in Meta, enter it here.';
        $this->page()->assertSee($says)->assertDontSee('It has no end date')
            ->mountAction('add_access_token')->assertMountedActionModalSee($says);
        $this->assertStringContainsString('إذا كان له تاريخ انتهاء في Meta', trans($says, locale: 'ar'));
    }

    /** S7: a person from outside the organisation is "Platform", as in its history. */
    public function test_who_set_a_secret(): void
    {
        $actor = $this->managerOf($this->tenant);
        $app = $this->app_($this->tenant, $actor);
        app(SecretService::class)->set($superAdmin = $this->superAdmin(), $this->tenant, $app, 'by-the-platform', leaked: false);
        $this->signInHere($actor);
        $this->page()->assertSee('Set by Platform, ')->assertSee($actor->name)->assertDontSee($superAdmin->name);
    }

    /** P6. */
    public function test_it_looks_again_by_itself_but_not_over_an_open_form(): void
    {
        $this->signInHere();
        $this->page()->assertSeeHtml('($wire.mountedActions ?? []).length')->assertDontSeeHtml('wire:poll');
    }

    protected function tearDown(): void
    {
        Filament::setTenant(null);
        parent::tearDown();
    }
}
