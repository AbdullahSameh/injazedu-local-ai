<?php

namespace Tests\Feature;

use App\Filament\Pages\WhatsappAccountDetails;
use App\Models\MetaQuestion;
use App\Models\Tenant;
use App\Models\User;
use App\Models\WhatsappAccount;
use App\Services\ChannelService;
use App\Services\FeatureService;
use App\Services\SecretService;
use App\Support\MetaWords;
use Filament\Actions\Testing\TestAction;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use PHPUnit\Framework\Attributes\DataProvider;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * CM-M2 T1521 (FR-1501, FR-1503…FR-1505, FR-1507, FR-1557, SC-1508; specs/023 contracts/channels-panel.md P3, P5, A3, C, R2, W2): the
 * page of one WhatsApp account. It shows what the worker has stored, and calls nobody.
 *
 * T1568 (FR-1547; R8): its templates.
 */
class WhatsappAccountPageTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use SignsIn;

    private Tenant $tenant;

    private User $manager;

    private WhatsappAccount $account;

    protected function setUp(): void
    {
        parent::setUp();
        $this->tenant = $this->tenant('leakage-two');
        app(FeatureService::class)->switchOrganisation($this->superAdmin(), $this->tenant, 'channels', true);
        $this->manager = $this->managerOf($this->tenant);
        $app = $this->app_($this->tenant, $this->manager);
        $token = app(ChannelService::class)->addToken($this->manager, $this->tenant, $app->id, self::ACCESS_TOKEN);
        $this->account = $this->account($this->manager, $this->tenant, $app, token: $token->id);
        $this->answered();
        $this->openPanel($this->manager, $this->tenant);
    }

    private function answered(string $code = 'ok', array $details = []): void
    {
        MetaQuestion::whereNull('answered_at')->get()->each(fn (MetaQuestion $q) => $this->metaAnswered($q->id, $code, ago: 60, details: $details));
    }

    private function page(?WhatsappAccount $account = null): Testable
    {
        $this->nextRequest();

        return Livewire::test(WhatsappAccountDetails::class, ['account' => (string) ($account ?? $this->account)->id]);
    }

    /** SC-1508: each result in its own words, and "Connect" only after a good one. */
    public function test_each_result_of_a_test(): void
    {
        $this->page()->assertSee('Meta says:')->assertSee('Not asked yet')->assertDontSee('Connect this account');
        $blocks = [];
        foreach (['ok', 'token_invalid', 'wrong_app', 'no_access', 'wrong_app_secret', 'account_restricted', 'account_disabled', 'no_secret', 'too_fast', 'other'] as $code) {
            $blocked = in_array($code, MetaWords::BLOCKS, true) ? $code : null;
            $this->metaAnswers($this->account, ['code' => $code, 'blocked_reason' => $blocked, 'blocked_since' => $blocked ? $this->ago(60) : null], ago: 60);
            $page = $this->page()->assertSee('Meta says (1 minute ago):')->assertSee(MetaWords::FOUND[$code]);
            $code === 'ok' ? $page->assertSee('Connect this account') : $page->assertDontSee('Connect this account');
            $blocks[$code] = str_contains($page->html(), 'Blocked by WhatsApp');
        }
        $this->assertSame(MetaWords::BLOCKS, array_values(array_filter(MetaWords::BLOCKS, fn (string $code): bool => $blocks[$code] ?? $code === 'missing_permission')));
        $this->assertSame([false, false, false, false], [$blocks['ok'], $blocks['no_secret'], $blocks['too_fast'], $blocks['other']]);
        $this->assertCount(10, array_unique(array_intersect_key(MetaWords::FOUND, $blocks)));
    }

    /** W2: which right is missing. */
    #[DataProvider('permissions')]
    public function test_the_missing_permission_is_named(array $missing, array $named, array $not): void
    {
        $this->metaAnswers($this->account, ['code' => 'missing_permission', 'blocked_reason' => 'missing_permission', 'blocked_since' => $this->ago(0)]);
        $this->writeRow('meta_questions', [
            'tenant_id' => $this->tenant->id, 'connection_id' => $this->account->connections()->sole()->id, 'kind' => 'connection',
            'taken_at' => $this->ago(0), 'answered_at' => $this->ago(0), 'code' => 'missing_permission', 'details' => $missing,
        ]);
        $page = $this->page()->assertSee('The access token has no right to '.implode(', ', $named).'.');
        foreach ($not as $other) {
            $page->assertDontSee($other);
        }
    }

    /** @return array<string, array{0: list<string>, 1: list<string>, 2: list<string>}> */
    public static function permissions(): array
    {
        [$manage, $write] = ['whatsapp_business_management', 'whatsapp_business_messaging'];

        return [
            'one' => [[$write], [$write], [$manage]],
            'both' => [[$manage, $write], [$manage, $write], []],
            'something else that a row holds' => [['a_new_right'], [$manage, $write], ['a_new_right']],
        ];
    }

    /** R2: what Meta said before a try without an answer still counts, and a new token makes it say nothing. */
    public function test_a_try_without_an_answer(): void
    {
        $this->metaAnswers($this->account, ['tried_at' => $this->ago(120), 'tried_code' => 'no_answer'], ago: 600);
        $this->page()->assertSee('Meta says (10 minutes ago):')->assertSee(MetaWords::FOUND['ok'])
            ->assertSee('Meta did not answer the last question, 2 minutes ago.')->assertSee('Connect this account');
        // Older than 15 minutes, so somebody has to test again.
        $this->metaAnswers($this->account, ago: 901);
        $this->page()->assertSee(MetaWords::FOUND['ok'])->assertDontSee('Connect this account')->assertDontSee('did not answer');
        // Never answered.
        $this->metaAnswers($this->account, ['code' => null, 'secret_id' => null, 'waba_id' => null, 'answered_at' => null, 'tried_code' => 'no_answer', 'subscribed' => false]);
        $this->page()->assertSee('Meta says:')->assertSee('Not asked yet')->assertSee('Meta did not answer the last question');

        $this->metaAnswers($this->account, ago: 60);
        app(SecretService::class)->set($this->manager, $this->tenant, $this->account->connections()->sole()->token, 'another-token');
        $this->page()->assertSee('Not asked yet')->assertSee('Asking Meta…')->assertDontSee(MetaWords::FOUND['ok']);
        $this->answered('interrupted');
        $this->page()->assertSee(MetaWords::FOUND['interrupted'])->assertDontSee('Asking Meta…');
    }

    /** FR-1501, Q6. */
    public function test_the_button_asks_once(): void
    {
        $test = TestAction::make('test_connection')->arguments(['connection' => $this->account->connections()->sole()->id]);
        $this->page()->callAction($test)->assertNotified('Asking Meta…')->assertSee('Asking Meta…');
        $this->page()->callAction($test)->assertNotified('Wait 10 seconds before the next question.');
        $this->assertSame(1, MetaQuestion::whereNull('answered_at')->count());
    }

    /** C5: a button, because somebody may have removed the app in Meta on purpose. */
    public function test_meta_does_not_deliver_to_us(): void
    {
        $this->connectIt($this->manager, $this->account);
        $this->answered();
        $this->page()->assertDontSee('Subscribe again');
        $this->metaAnswers($this->account, ['subscribed' => false]);
        $this->page()->assertSee('Subscribe again')
            ->mountAction(TestAction::make('subscribe_again')->arguments(['connection' => $this->account->connections()->sole()->id]))
            ->assertMountedActionModalSee(['Ask Meta to deliver to us again?', 'Ask first if you are not sure.'])->callMountedAction()->assertNotified('Asking Meta…');
        $this->assertSame(['subscribe'], MetaQuestion::whereNull('answered_at')->pluck('kind')->all());
    }

    /** A3, P3: what Meta lists, with "Add" beside each that is not here yet. */
    public function test_metas_list_of_numbers(): void
    {
        $this->page()->assertSee('Numbers in Meta')->assertSee('No number yet');
        $this->metaLists($this->account, $first = $this->metaId());
        $this->page()->assertSee('Connect the account first.')->assertDontSeeHtml("'add_number'")->assertDontSee('Add number'); // D-CM-79
        $this->metaLists($this->account, $first, ['listed' => false]);
        $here = $this->number($this->manager, $this->tenant, $this->account, 'Support');
        $free = $this->metaLists($this->account, more: ['display_phone' => '+966 50 111 1111', 'verified_name' => 'Admissions office', 'quality' => 'RED', 'status' => 'FLAGGED']);
        $gone = $this->metaLists($this->account, more: ['listed' => false]);
        $page = $this->page()->assertDontSee('Connect the account first.')->assertSee('Add number')->assertSee($here->external_id)->assertSeeHtml("/admin/leakage-two/channels/numbers/{$here->id}")
            ->assertSee('Admissions office')->assertSee('Quality low')->assertSee('FLAGGED')->assertDontSee($gone);
        $add = ['account' => $this->account->id, 'external_id' => $free];
        $page->mountAction(TestAction::make('add_number')->arguments($add))
            ->assertSet('mountedActions.0.data.external_id', $free)->assertSet('mountedActions.0.data.account', $this->account->id)
            ->assertSet('mountedActions.0.data.name', 'Admissions office')->assertSet('mountedActions.0.data.timezone', $this->tenant->timezone)
            ->callMountedAction()->assertHasNoErrors()->assertNotified('Saved');
        $this->assertSame([$here->external_id, $free], $this->account->numbers()->orderBy('id')->pluck('external_id')->all());
    }

    /** @param array<string, mixed> $more */
    private function template(string $name, array $more = [], ?WhatsappAccount $account = null): void
    {
        $account ??= $this->account;
        $this->writeRow('message_templates', [
            'tenant_id' => $account->tenant_id, 'whatsapp_account_id' => $account->id, 'meta_template_id' => $this->metaId(), 'name' => $name,
            'language' => 'ar', 'category' => 'utility', 'components' => [['type' => 'BODY', 'text' => "The text of {$name}"]],
            'content_hash' => hash('sha256', $name), 'status' => 'APPROVED', 'synced_at' => $this->ago(720), ...$more,
        ]);
    }

    /** T1568: FR-1547, R8. */
    public function test_the_templates(): void
    {
        $this->page()->assertSee('Message templates')->assertSee('No template yet. Templates are made in Meta.');
        $this->template('welcome', ['quality' => 'GREEN']);
        $this->template('a_deleted_one', ['status' => 'DELETED', 'synced_at' => $this->ago(90)]);
        $this->template('spring_offer', ['language' => 'en_US', 'category' => 'marketing', 'status' => 'PAUSED', 'quality' => 'RED']);
        // A former version, and another account's.
        $this->template('spring_offer', ['language' => 'en_US', 'replaced_at' => $this->ago(60), 'components' => [['type' => 'BODY', 'text' => 'The former words']]]);
        $other = $this->account($this->manager, $this->tenant, $this->app_($this->tenant, $this->manager, 'Another app'), 'Another account');
        $this->template('of_another_account', account: $other);

        $this->page()->assertDontSee('No template yet')->assertDontSee('The former words')->assertDontSee('of_another_account')->assertDontSee('Show more')
            ->assertSeeInOrder([
                'Message templates', 'Read the templates now',
                'spring_offer', 'PAUSED', 'Quality low', 'en_US', 'MARKETING', 'Read from Meta 12 minutes ago', 'The text of spring_offer',
                'welcome', 'APPROVED', 'Quality high', 'ar', 'UTILITY', 'Read from Meta 12 minutes ago', 'The text of welcome',
                'a_deleted_one', 'DELETED', 'Read from Meta 1 minute ago',
            ]);
    }

    /** R8: Meta allows thousands, and the page refreshes by itself. */
    public function test_many_templates(): void
    {
        foreach (range(101, 153) as $i) {
            $this->template("template_{$i}");
        }
        $page = $this->page()->assertSee('template_150')->assertDontSee('template_151')->assertSee('50 of 53');
        $page->callAction('more_templates')->assertSee('template_153')->assertDontSee('Show more');
    }

    /** FR-1547, Q6. */
    public function test_the_templates_are_read_now(): void
    {
        $connection = $this->account->connections()->sole();
        $read = TestAction::make('read_templates')->arguments(['connection' => $connection->id]);
        $before = $this->lastEvent();
        $this->page()->callAction($read)->assertNotified('Asking Meta…')->assertSee('Asking Meta…');
        $this->assertOneEvent($before, 'message_templates.asked', $this->tenant->id, []);
        $question = MetaQuestion::whereNull('answered_at')->sole();
        $this->assertSame(['templates', $connection->id, $this->manager->id], [$question->kind, $question->connection_id, $question->asked_by_user_id]);
        $this->page()->callAction($read)->assertNotified('Wait 10 seconds before the next question.');
        // The other question has its own pause.
        $this->page()->callAction(TestAction::make('test_connection')->arguments(['connection' => $connection->id]))->assertNotified('Asking Meta…');

        $this->metaAnswered($question->id, 'too_fast', ago: 9);
        $this->answered();
        $this->page()->assertSee(MetaWords::FOUND['too_fast'])->callAction($read)->assertNotified('Wait 10 seconds before the next question.');
        $this->metaAnswered($question->id, 'too_fast', ago: 11);
        $this->page()->callAction($read)->assertNotified('Asking Meta…');
        $this->metaAnswered(MetaQuestion::whereNull('answered_at')->sole()->id, 'ok');
        $this->page()->assertDontSee(MetaWords::FOUND['too_fast'])->assertDontSee('Asking Meta…');
    }

    /** P5, FR-1557. */
    public function test_who_opens_it(): void
    {
        $url = fn (int|string $id): string => "/admin/leakage-two/channels/accounts/{$id}";
        $other = $this->tenant();
        $theirs = $this->account($superAdmin = $this->superAdmin(), $other, $this->app_($other, $superAdmin), 'Their account');
        $this->nextRequest();
        $this->get($url($this->account->id))->assertOk();
        foreach ([$theirs->id, 0, 'abc', '1e3', '99999999999999999999'] as $id) {
            $this->nextRequest();
            $this->get($url($id))->assertNotFound()->assertDontSee('Their account');
        }
        $agent = User::factory()->create();
        $this->addMember($this->tenant, $agent, 'agent');
        $this->openPanel($agent, $this->tenant);
        $this->nextRequest();
        $this->get($url($this->account->id))->assertForbidden();
        app(FeatureService::class)->switchOrganisation($superAdmin, $this->tenant, 'channels', false);
        $this->openPanel($this->manager, $this->tenant);
        $this->nextRequest();
        $this->get($url($this->account->id))->assertForbidden();
    }
}
