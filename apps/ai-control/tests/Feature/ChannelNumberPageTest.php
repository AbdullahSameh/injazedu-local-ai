<?php

namespace Tests\Feature;

use App\Filament\Pages\ChannelNumberDetails;
use App\Models\ChannelNumber;
use App\Models\MetaApp;
use App\Models\MetaQuestion;
use App\Models\OutboundMessage;
use App\Models\Tenant;
use App\Models\User;
use App\Models\VaultSecret;
use App\Models\WebhookAddress;
use App\Models\WhatsappAccount;
use App\Services\ChannelService;
use App\Services\FeatureService;
use App\Services\MetaAppService;
use App\Services\SecretService;
use App\Support\ChannelStatus;
use App\Support\MetaWords;
use App\Support\ReplyResult;
use Filament\Actions\Testing\TestAction;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Storage;
use Illuminate\Support\Str;
use Livewire\Features\SupportFileUploads\FileUploadConfiguration;
use Livewire\Features\SupportLockedProperties\CannotUpdateLockedPropertyException;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsChannelStatus;
use Tests\Feature\Concerns\SeedsMessages;
use Tests\Support\LivewireRequests;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * CM-M2 T1521, T1542, T1550 (FR-1507, FR-1509…FR-1514, FR-1543, FR-1557; specs/023 contracts/channels-panel.md P2, P5, A5–A7, C, D,
 * R1–R3, R9, W3–W5): the page of one number, from its first step to both switches and a test message.
 */
class ChannelNumberPageTest extends TestCase
{
    use DatabaseTransactions;
    use LivewireRequests;
    use SeedsChannels;
    use SeedsChannelStatus;
    use SeedsMessages;
    use SignsIn;

    private Tenant $tenant;

    private User $manager;

    private User $platform;

    private MetaApp $app_;

    private WhatsappAccount $account;

    private ChannelNumber $number;

    /** Everything done. */
    protected function setUp(): void
    {
        parent::setUp();
        $this->tenant = $this->tenant('leakage-two');
        $this->platform = $this->superAdmin();
        app(FeatureService::class)->switchOrganisation($this->platform, $this->tenant, 'channels', true);
        $this->manager = $this->managerOf($this->tenant);
        $this->app_ = $this->app_($this->tenant, $this->manager);
        $this->account = $this->connectedAccount($this->manager, $this->tenant, $this->app_);
        $this->number = $this->number($this->manager, $this->tenant, $this->account);
        $this->receivingCanStart($this->app_);
        app(MetaAppService::class)->switchReceiving($this->manager, $this->tenant, $this->app_->mainAddress, true);
        app(ChannelService::class)->switchSending($this->manager, $this->tenant, $this->number->id, true);
        MetaQuestion::whereNull('answered_at')->get()->each(fn (MetaQuestion $q) => $this->metaAnswered($q->id, 'ok', ago: 60));
        $this->openPanel($this->manager, $this->tenant);
    }

    private function receivingCanStart(MetaApp $app): void
    {
        $this->addressStatus($app->mainAddress->id);
        foreach (VaultSecret::where('app_id', $app->id)->orWhere('address_id', $app->mainAddress->id)->get() as $secret) {
            $this->vaultCheck($secret->id, 'ingress');
        }
    }

    private function page(?ChannelNumber $number = null): Testable
    {
        $this->nextRequest();

        return Livewire::test(ChannelNumberDetails::class, ['number' => (string) ($number ?? $this->number)->id]);
    }

    private function act(string $action, array $more = []): TestAction
    {
        return TestAction::make($action)->arguments(['number' => $this->number->id, 'address' => $this->app_->mainAddress->id, ...$more]);
    }

    /** @return list<string> the steps that are missing */
    private function missing(): array
    {
        $steps = $this->page()->instance();
        $overview = (new \ReflectionMethod($steps, 'overview'))->invoke($steps);

        return array_keys($overview->numbers()->firstWhere('id', $this->number->id)->steps, false, true);
    }

    /** R1: each step missing on its own, and the page says the same. */
    public function test_each_step(): void
    {
        $this->assertSame([], $this->missing());
        $this->page()->assertSee('8 of 8 steps')->assertDontSee('Missing');
        [$channels, $apps, $secrets] = [app(ChannelService::class), app(MetaAppService::class), app(SecretService::class)];
        [$who, $here] = [$this->manager, $this->tenant];
        $connection = $this->account->connections()->sole();
        $token = $connection->token_id;
        $listed = fn (array $more = []): string => $this->metaLists($this->account, $this->number->external_id, $more);
        foreach ([
            'address' => [fn () => $this->addressStatus($this->app_->mainAddress->id, verified: false), fn () => $this->addressStatus($this->app_->mainAddress->id)],
            'token' => [fn () => $channels->chooseToken($who, $here, $connection->id, null), fn () => $channels->chooseToken($who, $here, $connection->id, $token)],
            'registered' => [fn () => $listed(['registered' => false]), fn () => $listed()],
            'receiving' => [fn () => $apps->switchReceiving($who, $here, $this->app_->mainAddress, false), fn () => $apps->switchReceiving($who, $here, $this->app_->mainAddress, true)],
            'sending' => [fn () => $channels->switchSending($who, $here, $this->number->id, false), fn () => $channels->switchSending($who, $here, $this->number->id, true)],
        ] as $step => [$undo, $do]) {
            $undo();
            $this->assertSame([$step], $this->missing());
            $this->page()->assertSee('7 of 8 steps')->assertSeeInOrder([ChannelStatus::STEPS[$step], 'Missing']);
            $do();
            $this->assertSame([], $this->missing(), $step);
        }
        // An account is connected, not suspended, and Meta lists our app.
        $channels->suspendAccount($this->platform, $this->account);
        $this->assertContains('account', $this->missing());
        $channels->resumeAccount($this->platform, $this->account);
        $this->metaAnswers($this->account, ['subscribed' => false]);
        $this->assertSame(['account'], $this->missing());
        $this->metaAnswers($this->account);

        // Without its app secret nothing can arrive either, but the switch stays as the person left it.
        $secrets->revoke($who, $here, $this->app_);
        $this->assertSame(['secret'], $this->missing());
    }

    /** C, D: both switches, with their question and their refusals. */
    public function test_the_two_switches(): void
    {
        $this->page()->mountAction($this->act('switch_sending', ['on' => false]))
            ->assertMountedActionModalSee(['Stop sending from this number?', 'Waiting replies are refused and not sent later.'])->callMountedAction()->assertNotified('Saved');
        $this->assertFalse($this->number->refresh()->sending_enabled);
        $this->page()->mountAction($this->act('switch_sending', ['on' => true]))
            ->assertMountedActionModalSee(['Send from this number?', "if WhatsApp's rules allow them."])->callMountedAction()->assertNotified('Saved');
        $this->assertTrue($this->number->refresh()->sending_enabled);

        $this->page()->mountAction($this->act('switch_receiving', ['on' => false]))
            ->assertMountedActionModalSee(['Stop receiving?', 'After that the messages are lost.', 'Main account', 'Support'])->callMountedAction();
        $this->assertFalse($this->app_->mainAddress->refresh()->receiving);
        $this->page()->mountAction($this->act('switch_receiving', ['on' => true]))
            ->assertMountedActionModalSee(['Receive messages at this address?', 'for every connected number of this app'])->callMountedAction()->assertNotified('Saved');
        $this->assertTrue($this->app_->mainAddress->refresh()->receiving);

        $waiting = $this->connectedAccount($this->manager, $this->tenant, $this->app_, 'Waiting');
        $early = $this->number($this->manager, $this->tenant, $waiting, 'Early');
        app(ChannelService::class)->suspendAccount($this->platform, $waiting);
        $this->page($early)->callAction(TestAction::make('switch_sending')->arguments(['number' => $early->id, 'on' => true]))
            ->assertNotified('Connect the account and the number first.');
        $this->assertFalse($early->refresh()->sending_enabled);
    }

    /** A, 022 R7: of a platform app the page says whether it receives, and has no switch for it. */
    public function test_a_platform_app_is_not_switched_here(): void
    {
        $shared = $this->app_(null, $this->platform, 'Shared app');
        app(MetaAppService::class)->give($this->platform, $shared, $this->tenant);
        $account = $this->connectedAccount($this->manager, $this->tenant, $shared, 'On the shared app');
        $number = $this->number($this->manager, $this->tenant, $account, 'Shared number');
        $this->page($number)->assertSee('Shared app')->assertSee('Managed by the platform')->assertSee('Receiving messages: Off')
            ->assertDontSeeHtml('switch_receiving')->assertDontSee($shared->mainAddress->path_key);
        $this->assertRowNotFound($this->page($number), 'switch_receiving', ['address' => $shared->mainAddress->id, 'on' => true]);
        $this->receivingCanStart($shared);
        app(MetaAppService::class)->switchReceiving($this->platform, null, $shared->mainAddress, true);
        $this->page($number)->assertSee('Receiving messages: On');
        $this->assertTrue(WebhookAddress::findOrFail($shared->mainAddress->id)->receiving);
    }

    /** FR-1509…FR-1511, W5. */
    public function test_a_number_is_registered(): void
    {
        $this->page()->assertDontSee('Register this number')->assertDontSee('tries left');
        $this->metaLists($this->account, $this->number->external_id, ['registered' => false, 'status' => 'PENDING']);
        $register = fn (string $pin): Testable => $this->submit($this->page(), 'register_number', ['value' => $pin], ['number' => $this->number->id]);
        $this->page()->assertSee('10 of 10 tries left')->mountAction($this->act('register_number'))
            ->assertMountedActionModalSee(['Register this number with WhatsApp?', 'Write it down: we use it once and cannot show it again.', '10 of 10 tries left']);
        $this->assertRefusedAt($register('12345'), 'value', 'The PIN has 6 digits.');
        $register('482915')->assertHasNoErrors()->assertNotified('Asking Meta…')->assertSee('Asking Meta…');
        foreach (['133005', '133009', '133006', '133000', 'no_answer', 'ok'] as $code) {
            $this->metaAnswered(MetaQuestion::where('kind', 'register')->sole()->id, $code, ago: 60);
            $this->page()->assertSee(MetaWords::registered($code))->assertSee('1 minute ago')->assertSee('9 of 10 tries left');
        }
        // A code that we do not know is an error that we do not know.
        $this->metaAnswered(MetaQuestion::where('kind', 'register')->sole()->id, '99', ago: 60);
        $this->page()->assertSee(MetaWords::FOUND['other']);
        $this->metaLists($this->account, $this->number->external_id);
        $register('482915')->assertNotified('The number is registered.');
    }

    /** R2, R3: Meta's words beside ours. */
    public function test_what_meta_says_about_a_number(): void
    {
        $this->metaAnswers($this->account, ago: 720);
        $this->page()->assertSee('+966 50 000 0000')->assertSee('Verified name')->assertSee('CONNECTED')->assertSee('Quality high')
            ->assertSee('Meta says (12 minutes ago):')->assertDontSee('Blocked by WhatsApp');
        foreach (['YELLOW' => 'Quality medium', 'RED' => 'Quality low', 'UNKNOWN' => 'Quality not known'] as $quality => $words) {
            $this->metaLists($this->account, $this->number->external_id, ['quality' => $quality]);
            $this->page()->assertSee($words);
        }
        $this->metaLists($this->account, $this->number->external_id, ['listed' => false]);
        $this->page()->assertSee('Blocked by WhatsApp')->assertSee('Active');
        $this->page()->callAction($this->act('pause_number'))->assertSee('Paused')->assertSee('Blocked by WhatsApp');
    }

    /** T1568: FR-1548, W1, P8. */
    public function test_the_limit_of_a_day_and_its_use(): void
    {
        $this->metaLists($this->account, $this->number->external_id, ['people_limit' => null]);
        $this->page()->assertDontSee('Limit ')->assertDontSee('No limit');
        $this->metaLists($this->account, $this->number->external_id, ['people_limit' => 1000]);
        $this->page()->assertSee('Limit 1,000 people a day, 0 used');

        $second = $this->number($this->manager, $this->tenant, $this->account, 'The other number');
        $out = fn (int $conversation, ChannelNumber $number, array $more = []): array => $this->writeRow('outbound_messages', [
            'tenant_id' => $this->tenant->id, 'conversation_id' => $conversation, 'channel_account_id' => $number->id,
            'client_request_id' => (string) Str::uuid(), 'origin' => 'system', 'purpose' => 'service', 'kind' => 'text', 'body' => 'Planted reply',
            'send_state' => 'unknown', 'outside_window' => true, 'claimed_at' => $this->ago(60), ...$more,
        ]);
        [$one, $two, $three] = [$this->came($this->number, 'text'), $this->came($this->number, 'text'), $this->came($second, 'text')];
        // The same person twice is one; the limit is the organisation's, so the other number's count too.
        $out($one['conversation'], $this->number);
        $out($one['conversation'], $this->number);
        $out($three['conversation'], $second);
        // An answer within the 24 hours, one of yesterday, and one that never left.
        $out($two['conversation'], $this->number, ['outside_window' => false]);
        $out($two['conversation'], $this->number, ['claimed_at' => $this->ago(90_000)]);
        $out($two['conversation'], $this->number, ['send_state' => 'rejected']);
        $this->page()->assertSee('Limit 1,000 people a day, 2 used');

        $this->metaLists($this->account, $this->number->external_id, ['people_limit' => null, 'unlimited' => true]);
        $this->page()->assertSee('No limit')->assertDontSee('Limit 1,000');
    }

    /** R7, N2: counts of one number and one day, and nobody's words or name. */
    public function test_the_last_24_hours(): void
    {
        $this->page()->assertSeeInOrder(['Last 24 hours', 'Messages received', '0', 'Files received', '0', 'Replies', '0', 'Meta says']);
        $second = $this->number($this->manager, $this->tenant, $this->account, 'The other number');
        $conversation = $this->came($this->number, 'text')['conversation'];
        $this->came($this->number, 'text');
        $this->came($this->number, 'image', file: 'stored');
        $this->came($this->number, 'document', file: 'pending');
        $this->came($this->number, 'audio', file: 'expired');
        // Neither another number's nor yesterday's.
        $this->came($second, 'text');
        $this->came($this->number, 'text', ago: 90_000);
        foreach (['accepted', 'accepted', 'queued', 'rejected', 'unknown'] as $i => $state) {
            $this->writeRow('outbound_messages', [
                'tenant_id' => $this->tenant->id, 'conversation_id' => $conversation, 'channel_account_id' => $this->number->id,
                'client_request_id' => (string) Str::uuid(), 'origin' => 'system', 'purpose' => 'service', 'kind' => 'text', 'body' => 'Planted reply',
                'send_state' => $state, 'provider_message_id' => $state === 'accepted' ? "wamid.out{$i}" : null,
            ]);
        }
        $this->page()->assertSee('5 · Texts: 2 · Images: 1 · Voice and audio: 1 · Documents: 1')
            ->assertSee('3 · Stored: 1 · Not fetched yet: 1 · No longer available: 1')
            ->assertSee('5 · Sent: 2 · Not sent yet: 1 · Refused: 1 · Not confirmed: 1')
            ->assertDontSee('Planted');
        $this->page($second)->assertSee('1 · Texts: 1')->assertDontSee('Images');
    }

    /** A5: the form offers people without their words, and each kind has its own fields. */
    public function test_the_form_of_a_test_message(): void
    {
        $sara = $this->came($this->number, name: 'Sara')['contact'];
        $yesterday = $this->came($this->number, ago: 90_000, name: 'Omar')['contact'];
        $template = $this->messageTemplate($this->number);
        $page = $this->page()->assertSee('Send a test message')->mountAction($this->act('send_test_message'))
            ->assertMountedActionModalSee(['Kind', 'To', 'Message', 'Sara', 'wrote 1 minute ago'])->assertMountedActionModalDontSee(['Omar', 'Planted', 'Caption']);
        $page->set('mountedActions.0.data.kind', 'template')->set('mountedActions.0.data.template', $template->id)
            ->assertMountedActionModalSee(['course_start', 'Dear {{1}}, your course {{2}} starts.', '{{1}}', '{{2}}', 'Omar'])
            ->assertMountedActionModalDontSee('Caption');
        $page->set('mountedActions.0.data.to', $yesterday)->call('callMountedAction');
        $this->assertSame(['mountedActions.0.data.values.body_0', 'mountedActions.0.data.values.body_1'], array_keys($page->errors()->messages()));
        $page->set('mountedActions.0.data.kind', 'file')->assertMountedActionModalSee(['Image or document', 'Caption'])->assertMountedActionModalDontSee(['Omar', '{{1}}']);
        // What was chosen for one kind does not go on to another.
        $this->assertNull($page->get('mountedActions.0.data.to'));
        $this->assertNotNull($sara);
    }

    /** A5, A6, R9: sent once, and the page shows what becomes of it. */
    public function test_a_test_message_and_its_result(): void
    {
        Storage::fake('uploads');
        $this->inOrganisation($this->tenant);
        $sara = $this->came($this->number, name: 'Sara')['contact'];
        $page = $this->submit($this->page(), 'send_test_message', ['to' => $sara, 'text' => 'Planted test']);
        $page->assertHasNoErrors()->assertNotified('Waiting to be sent')->assertSee('Waiting to be sent')->assertDontSee('Planted test')->assertSeeHtml('data-answer-on-its-way ');
        $reply = OutboundMessage::query()->where('channel_account_id', $this->number->id)->sole();
        $this->assertSame([$this->manager->id, 'Planted test', 'queued'], [$reply->author_user_id, $reply->body, $reply->send_state]);

        $become = function (array $row) use ($reply, $page): Testable {
            $this->changeRow('outbound_messages', $reply->id, $row);

            return $page->call('$refresh');
        };
        $become(['waiting_rule' => 'PAIR_RATE', 'waiting_since' => $this->ago(5)])
            ->assertSee('Waiting to be sent')->assertSee('Sending a little later: messages to this customer are too close together.');
        $become(['send_state' => 'sending', 'waiting_rule' => null, 'waiting_since' => null])->assertSee('Being sent');
        $become(['send_state' => 'accepted', 'provider_message_id' => 'wamid.planted', 'finished_at' => '2026-12-30 09:15:00+00'])->assertSee('Sent: ')->assertSee('2026-12-30 12:15');
        $became = fn (string $status, string $at): array => $this->writeRow('message_status_events', [
            'tenant_id' => $this->tenant->id, 'channel_account_id' => $this->number->id, 'outbound_message_id' => $reply->id,
            'provider_message_id' => 'wamid.planted', 'status' => $status, 'provider_ts' => $at,
        ]);
        $became('delivered', '2026-12-30 09:16:00+00');
        $become(['delivery_state' => 'delivered'])->assertSeeInOrder(['Delivered', 'Sent: ', '12:15', 'Delivered: ', '12:16'])->assertDontSeeHtml('data-answer-on-its-way ');
        $became('read', '2026-12-30 09:17:00+00');
        $become(['delivery_state' => 'read'])->assertSeeInOrder(['Read', 'Delivered: ', '12:16', 'Read: ', '12:17']);
        // Another page of the same number does not show it, and nobody can ask for another reply's.
        $this->page()->assertDontSeeHtml('data-test-message');
        $this->expectException(CannotUpdateLockedPropertyException::class);
        $page->set('testMessageId', 1);
    }

    /** R9, W3, W4: why a reply was refused, in the words of the rule or of Meta's code. */
    public function test_why_a_test_message_was_refused(): void
    {
        $this->inOrganisation($this->tenant);
        $sara = $this->came($this->number, name: 'Sara')['contact'];
        $page = $this->submit($this->page(), 'send_test_message', ['to' => $sara, 'text' => 'Planted test']);
        $id = OutboundMessage::query()->where('channel_account_id', $this->number->id)->sole()->id;
        $refused = function (array $row) use ($page, $id): Testable {
            $this->changeRow('outbound_messages', $id, ['finished_at' => $this->ago(1), ...$row]);

            return $page->call('$refresh')->assertSee('Refused');
        };
        $refused(['send_state' => 'blocked', 'error_code' => 'WINDOW'])->assertSee(ReplyResult::RULES['WINDOW'])->assertDontSeeHtml('data-answer-on-its-way ');
        $refused(['error_code' => 'OPT_OUT'])->assertSee(ReplyResult::RULES['OPT_OUT']);
        $this->writeRow('policy_decisions', [
            'tenant_id' => $this->tenant->id, 'outbound_message_id' => $id, 'policy_version' => 'policy_v2', 'verdict' => 'deny', 'rule_codes' => ['OPT_OUT'],
            'facts' => ['stopped' => true],
        ]);
        $refused(['error_code' => 'OPT_OUT'])->assertSee(ReplyResult::RULES['STOPPED']);
        $refused(['send_state' => 'rejected', 'error_code' => '131030'])->assertSee('A test number can only write to people on its list in Meta.');
        $refused(['error_code' => '190'])->assertSee('WhatsApp does not accept our access any more.');
        $refused(['error_code' => 'no_answer'])->assertSee('WhatsApp was not available. Nothing was sent.');
        $refused(['error_code' => '424242'])->assertSee('WhatsApp refused the message')->assertSee('424242');
        $refused(['send_state' => 'accepted', 'provider_message_id' => 'wamid.planted', 'delivery_state' => 'failed', 'error_code' => '131026'])
            ->assertSee('This person cannot be reached on WhatsApp');
        $this->changeRow('outbound_messages', $id, ['send_state' => 'unknown', 'delivery_state' => 'none', 'error_code' => 'no_answer']);
        $page->call('$refresh')->assertSee('Not confirmed: it may have arrived. It is not sent again.')->assertDontSee('Refused');
    }

    /** A6: the copy that Livewire made of the file goes with the button. After a refusal it stays for the next try. */
    public function test_a_file_is_sent_and_its_copy_is_gone(): void
    {
        Storage::fake('uploads');
        $this->inOrganisation($this->tenant);
        $sara = $this->came($this->number, name: 'Sara')['contact'];
        $send = function (string $name, string $content) use ($sara): Testable {
            $page = $this->page()->mountAction($this->act('send_test_message'))->set('mountedActions.0.data.kind', 'file')
                ->set('mountedActions.0.data.to', $sara)->set('mountedActions.0.data.caption', 'A caption')
                ->set('mountedActions.0.data.file', [UploadedFile::fake()->createWithContent($name, $content)]);

            return $page->call('callMountedAction');
        };
        $this->assertRefusedAt($send('a.png', 'no picture'), 'file', 'WhatsApp does not take this kind of file.');
        FileUploadConfiguration::storage()->deleteDirectory(FileUploadConfiguration::path());
        $send('a.png', "\x89PNG\r\n\x1a\nplanted")->assertHasNoErrors()->assertSee('Waiting to be sent');
        $reply = OutboundMessage::query()->where('channel_account_id', $this->number->id)->sole();
        $this->assertSame(['media', 'A caption', 'a.png'], [$reply->kind, $reply->body, $reply->media_file_name]);
        $this->assertCount(1, Storage::disk('uploads')->allFiles());
        $this->assertSame([], FileUploadConfiguration::storage()->allFiles());
    }

    /** A7. */
    public function test_a_number_that_cannot_send_offers_no_test(): void
    {
        $this->page()->assertSee('Send a test message');
        $why = 'Sending from this number is switched off or paused.';
        $this->page()->callAction($this->act('pause_number'));
        $this->page()->assertDontSee('Send a test message')->assertSee($why);
        $this->page()->callAction($this->act('resume_number'));
        $this->metaLists($this->account, $this->number->external_id, ['listed' => false]);
        $this->page()->assertDontSee('Send a test message')->assertSee('Nothing is sent until that ends.');
    }

    /** The whole way of a browser, with the middleware that names the organisation to the database. */
    public function test_a_real_request_sends_it(): void
    {
        $sara = $this->came($this->number, name: 'Sara')['contact'];
        $this->nextRequest();
        $snapshot = $this->snapshotAt("/admin/leakage-two/channels/numbers/{$this->number->id}", ChannelNumberDetails::class);
        $next = fn ($response): array => json_decode($response->assertOk()->json('components.0.snapshot'), true);
        $snapshot = $next($this->updateWith($snapshot, 'mountAction', ['send_test_message', ['number' => $this->number->id]]));
        $this->nextRequest();
        $this->updateWith($snapshot, 'callMountedAction', updates: ['mountedActions.0.data.to' => $sara, 'mountedActions.0.data.text' => 'Planted test'])->assertOk();
        $this->assertSame('Planted test', OutboundMessage::query()->where('channel_account_id', $this->number->id)->sole()->body);
    }

    /** R7: each word that the database allows has its name, or its count would be missing from the line. */
    public function test_every_kind_and_state_has_a_word(): void
    {
        foreach (['in' => ['messages', 'kind', ['template']], 'files' => ['message_attachments', 'download_state', []], 'out' => ['outbound_messages', 'send_state', []]] as $part => [$table, $column, $never]) {
            $rule = DB::selectOne('SELECT pg_get_constraintdef(oid) AS rule FROM pg_constraint WHERE conrelid = ?::regclass AND conname = ?', ["public.{$table}", "{$table}_{$column}_check"])->rule;
            preg_match_all("/'([a-z_]+)'::text/", $rule, $allowed);
            $this->assertEqualsCanonicalizing(array_diff($allowed[1], $never), array_keys(ChannelStatus::LAST_DAY[$part]), $table);
        }
    }

    /** P5, FR-1557. */
    public function test_who_opens_it(): void
    {
        $url = fn (int|string $id): string => "/admin/leakage-two/channels/numbers/{$id}";
        $other = $this->tenant();
        $theirs = $this->number($this->platform, $other, $this->account($this->platform, $other, $this->app_($other, $this->platform)), 'Their number');
        $this->nextRequest();
        $this->get($url($this->number->id))->assertOk();
        foreach ([$theirs->id, 0, 'abc', '1e3', '99999999999999999999'] as $id) {
            $this->nextRequest();
            $this->get($url($id))->assertNotFound()->assertDontSee('Their number');
        }
        $agent = User::factory()->create();
        $this->addMember($this->tenant, $agent, 'agent');
        $this->openPanel($agent, $this->tenant);
        $this->nextRequest();
        $this->get($url($this->number->id))->assertForbidden();
        app(FeatureService::class)->switchOrganisation($this->platform, $this->tenant, 'channels', false);
        $this->openPanel($this->manager, $this->tenant);
        $this->nextRequest();
        $this->get($url($this->number->id))->assertForbidden();
    }
}
