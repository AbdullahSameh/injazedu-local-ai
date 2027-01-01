<?php

namespace Tests\Feature;

use App\Models\ChannelNumber;
use App\Models\MetaApp;
use App\Models\OutboundMessage;
use App\Models\Tenant;
use App\Models\User;
use App\Models\WhatsappAccount;
use App\Services\ChannelService;
use App\Services\TestMessageService;
use App\Support\ReplyResult;
use App\Support\UploadRoom;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Storage;
use Illuminate\Support\Str;
use Livewire\Features\SupportFileUploads\TemporaryUploadedFile;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsMessages;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * CM-M2 T1550 (FR-1543, FR-1557; specs/023 contracts/channels-panel.md A5–A8, D): a test message is an ordinary reply of the person who
 * sends it. It can go only to somebody of this number and this organisation, and once.
 */
class TestMessageServiceTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use SeedsMessages;
    use SignsIn;

    private const PNG = "\x89PNG\r\n\x1a\nplanted picture";

    private Tenant $tenant;

    private User $manager;

    private MetaApp $app_;

    private WhatsappAccount $account;

    private ChannelNumber $number;

    protected function setUp(): void
    {
        parent::setUp();
        Storage::fake('uploads');
        $this->tenant = $this->tenant('leakage-two');
        $this->manager = $this->managerOf($this->tenant);
        $this->app_ = $this->app_($this->tenant, $this->manager);
        $this->account = $this->connectedAccount($this->manager, $this->tenant, $this->app_);
        $this->number = $this->sending('Support');
        $this->inOrganisation($this->tenant);
    }

    private function sending(string $name): ChannelNumber
    {
        $number = $this->number($this->manager, $this->tenant, $this->account, $name);
        app(ChannelService::class)->switchSending($this->manager, $this->tenant, $number->id, true);

        return $number->refresh();
    }

    private function messages(): TestMessageService
    {
        return app(TestMessageService::class);
    }

    private function send(int $contact, array $message = [], ?string $request = null, ?User $actor = null, ?ChannelNumber $number = null): OutboundMessage
    {
        return $this->messages()->send($actor ?? $this->manager, $this->tenant, ($number ?? $this->number)->id, $request ?? (string) Str::uuid(),
            ['kind' => TestMessageService::TEXT, 'contact' => $contact, 'text' => 'Planted test', ...$message]);
    }

    /** A5: those who wrote in the last 24 hours, the latest first, and nothing that they wrote. */
    public function test_who_can_be_chosen(): void
    {
        $early = $this->came($this->number, ago: 7200, name: 'Sara')['contact'];
        $late = $this->came($this->number, ago: 60, name: null)['contact'];
        $yesterday = $this->came($this->number, ago: 90_000, name: 'Omar 0%')['contact'];
        $elsewhere = $this->came($this->sending('Other number'), name: 'Elsewhere')['contact'];
        foreach (['deleted_at' => $this->ago(1), 'erased_at' => $this->ago(1), 'merged_into_id' => $early] as $column => $value) {
            $this->changeRow('contacts', $this->came($this->number, name: "Gone {$column}")['contact'], [$column => $value]);
        }
        $people = $this->messages()->people($this->number, withTemplate: false);
        $this->assertSame([$late => "Customer {$late} — wrote 1 minute ago", $early => "\u{2068}Sara\u{2069} — wrote 2 hours ago"], $people);

        // A template can go to everybody whom this number knows.
        $all = $this->messages()->people($this->number, withTemplate: true);
        $this->assertSame([$late, $early, $yesterday], array_keys($all));
        $this->assertArrayNotHasKey($elsewhere, $all);
        foreach (['sar' => [$early], '0%' => [$yesterday], '%' => [$yesterday], '_' => [], (string) $late => [$late], "Customer {$late}" => [$late], 'planted-' => []] as $search => $found) {
            $this->assertSame($found, array_keys($this->messages()->people($this->number, true, (string) $search)), (string) $search);
        }
        $this->assertSame($people[$early], $this->messages()->personName($this->number, $early));
        $this->assertNull($this->messages()->personName($this->number, $elsewhere));
    }

    public function test_at_most_fifty_people(): void
    {
        $first = $this->came($this->number, ago: 500)['contact'];
        for ($i = 0; $i < 50; $i++) {
            $this->came($this->number, ago: 100 + $i);
        }
        $people = $this->messages()->people($this->number, withTemplate: false);
        $this->assertCount(50, $people);
        $this->assertArrayNotHasKey($first, $people);
    }

    /** One contact with two identities on the number is one person, by where they wrote last. */
    public function test_a_person_stands_once_in_the_list(): void
    {
        $first = $this->came($this->number, ago: 90_000);
        $second = $this->came($this->number, ago: 60);
        $identity = DB::table('channel_threads')->where('id', $second['thread'])->value('contact_identity_id');
        $this->changeRow('contact_identities', $identity, ['contact_id' => $first['contact']]);
        $this->assertSame([$first['contact']], array_keys($this->messages()->people($this->number, withTemplate: false)));
        $this->assertSame($second['conversation'], $this->send($first['contact'])->conversation_id);
    }

    /** FR-1543: with the person as its author, waiting for the worker, and one event without a text. */
    public function test_a_text_is_a_reply_of_the_person(): void
    {
        $came = $this->came($this->number);
        $before = $this->lastEvent();
        $reply = $this->send($came['contact'], ['text' => '  Planted test  ']);
        $this->assertSame(
            ['agent', $this->manager->id, 'service', 'text', 'Planted test', 'queued', $came['conversation'], $this->number->id],
            [$reply->origin, $reply->author_user_id, $reply->purpose, $reply->kind, $reply->body, $reply->send_state, $reply->conversation_id, $reply->channel_account_id],
        );
        $event = $this->assertOneEvent($before, 'test_message.sent', $this->tenant->id, ['message_kind' => 'text']);
        $this->assertSame(['channel_number', (string) $this->number->id], [$event->subject_type, (string) $event->subject_id]);
    }

    public function test_pressing_twice_sends_once(): void
    {
        $contact = $this->came($this->number)['contact'];
        $request = (string) Str::uuid();
        $first = $this->send($contact, request: $request);
        $before = $this->lastEvent();
        $this->assertSame($first->id, $this->send($contact, ['text' => 'Something else'], $request)->id);
        // Also when the rules have changed meanwhile: it was sent.
        app(ChannelService::class)->switchSending($this->manager, $this->tenant, $this->number->id, false);
        $this->assertSame($first->id, $this->send($contact, request: $request)->id);
        $this->assertSame(1, OutboundMessage::query()->where('channel_account_id', $this->number->id)->count());
        $this->assertSame(0, DB::table('audit_events')->where('id', '>', $before)->where('action', 'test_message.sent')->count());
    }

    public function test_a_resolved_conversation_is_opened_again(): void
    {
        $came = $this->came($this->number);
        $this->changeRow('conversations', $came['conversation'], ['status' => 'resolved', 'resolved_at' => $this->ago(5)]);
        $this->assertSame($came['conversation'], $this->send($came['contact'])->conversation_id);
        $this->assertSame('open', DB::table('conversations')->where('id', $came['conversation'])->value('status'));
        $this->assertSame([$this->manager->id], DB::table('conversation_events')->where('conversation_id', $came['conversation'])->pluck('actor_user_id')->all());
    }

    /** FR-1557: another organisation's, another number's, or none. */
    public function test_nobody_else_can_be_written_to(): void
    {
        $other = $this->tenant();
        $boss = $this->managerOf($other);
        $theirs = $this->number($boss, $other, $this->connectedAccount($boss, $other, $this->app_($other, $boss)), 'Their number');
        foreach ([$this->came($theirs)['contact'], $this->came($this->sending('Other number'))['contact'], 0] as $contact) {
            $this->assertChannelRefused(fn () => $this->send($contact), 'Choose who gets the message.', 'to');
        }
        $mine = $this->came($this->number)['contact'];
        $this->assertChannelRefused(fn () => $this->send($mine, number: $theirs), 'You cannot manage channels here.');
        $agent = User::factory()->create();
        $this->addMember($this->tenant, $agent, 'agent');
        $this->assertChannelRefused(fn () => $this->send($mine, actor: $agent), 'You cannot manage channels here.');
        $this->assertChannelRefused(fn () => $this->send($mine, actor: $boss), 'You cannot manage channels here.');
        $this->assertSame(0, OutboundMessage::query()->whereIn('tenant_id', [$this->tenant->id, $other->id])->count());
    }

    /** A7: and the page says why. */
    public function test_a_number_that_cannot_send(): void
    {
        $contact = $this->came($this->number)['contact'];
        $channels = app(ChannelService::class);
        $refused = function (string $rule) use ($contact): void {
            $ready = DB::table('channel_readiness')->where('channel_account_id', $this->number->id)->first();
            $this->assertSame(ReplyResult::RULES[$rule], TestMessageService::whyNot($this->number->refresh(), $ready));
            $this->assertChannelRefused(fn () => $this->send($contact), ReplyResult::RULES[$rule]);
        };
        $channels->switchSending($this->manager, $this->tenant, $this->number->id, false);
        $refused('ACCOUNT');
        $channels->switchSending($this->manager, $this->tenant, $this->number->id, true);
        $this->metaLists($this->account, $this->number->external_id, ['listed' => false]);
        $refused('META_BLOCKED');
        $this->metaLists($this->account, $this->number->external_id);
        $channels->pause($this->manager, $this->tenant, $this->number->id);
        $refused('ACCOUNT');
        $channels->resume($this->manager, $this->tenant, $this->number->id);
        $this->send($contact);
        $channels->suspendAccount($this->superAdmin(), $this->account);
        $refused('ACCOUNT');
    }

    /** Without a template only within the 24 hours; the list may have been open for a while. */
    public function test_after_24_hours_only_a_template(): void
    {
        $contact = $this->came($this->number, ago: 90_000)['contact'];
        $this->assertChannelRefused(fn () => $this->send($contact), ReplyResult::RULES['WINDOW'], 'to');
        $template = $this->messageTemplate($this->number);
        $before = $this->lastEvent();
        $reply = $this->send($contact, ['kind' => 'template', 'text' => null, 'template' => $template->id, 'values' => ['body_0' => ' Sara ', 'body_1' => 'Arabic']]);
        $this->assertSame(['template', $template->id, 'service', null], [$reply->kind, $reply->message_template_id, $reply->purpose, $reply->body]);
        $this->assertSame(['body' => ['Sara', 'Arabic']], json_decode($reply->template_params, true));
        $this->assertOneEvent($before, 'test_message.sent', $this->tenant->id, ['message_kind' => 'template']);
    }

    public function test_which_templates_are_offered_and_taken(): void
    {
        $contact = $this->came($this->number)['contact'];
        $good = $this->messageTemplate($this->number);
        $marketing = $this->messageTemplate($this->number, ['name' => 'an_offer', 'category' => 'marketing', 'components' => [['type' => 'BODY', 'text' => 'An offer.']]]);
        $other = $this->account($this->manager, $this->tenant, $this->app_, 'Second account');
        $bad = [
            $this->messageTemplate($this->number, ['name' => 'paused', 'status' => 'PAUSED']),
            $this->messageTemplate($this->number, ['name' => 'code', 'category' => 'authentication']),
            $this->messageTemplate($this->number, ['name' => 'a_video', 'components' => [['type' => 'HEADER', 'format' => 'VIDEO'], ['type' => 'BODY', 'text' => 'See.']]]),
            $this->messageTemplate($this->number, ['name' => 'old', 'replaced_at' => $this->ago(60)]),
            $this->messageTemplate($this->number, ['name' => 'of_another_account', 'whatsapp_account_id' => $other->id]),
        ];
        $this->assertSame([$marketing->id, $good->id], $this->messages()->templates($this->number)->keys()->all());
        foreach ($bad as $template) {
            $this->assertChannelRefused(fn () => $this->send($contact, ['kind' => 'template', 'template' => $template->id]), ReplyResult::RULES['TEMPLATE_VALID'], 'template');
        }
        foreach ([[], ['body_0' => 'Sara'], ['body_0' => 'Sara', 'body_1' => ' '], ['body_0' => 'Sara', 'body_1' => str_repeat('x', 1025)]] as $values) {
            $this->assertChannelRefused(fn () => $this->send($contact, ['kind' => 'template', 'template' => $good->id, 'values' => $values]),
                'This template needs a value for every field.', 'template');
        }
        $this->assertSame('marketing', $this->send($contact, ['kind' => 'template', 'template' => $marketing->id])->purpose);
    }

    /** Sending U1: under the key that the media store will use, and never half a file. */
    public function test_a_file_waits_in_the_folder_between(): void
    {
        $contact = $this->came($this->number)['contact'];
        $before = $this->lastEvent();
        $reply = $this->send($contact, ['kind' => 'file', 'text' => 'A caption', 'file' => $this->chosenFile('خطة الدورة.PNG', self::PNG)]);
        $sha = hash('sha256', self::PNG);
        $this->assertSame(
            ['media', 'A caption', "tenants/{$this->tenant->id}/media/".substr($sha, 0, 2)."/{$sha}", 'image/png', 'خطة الدورة.PNG', strlen(self::PNG)],
            [$reply->kind, $reply->body, $reply->media_storage_key, $reply->media_mime_type, $reply->media_file_name, $reply->media_size_bytes],
        );
        $this->assertSame(["{$this->tenant->id}/{$sha}"], Storage::disk('uploads')->allFiles());
        $this->assertSame(self::PNG, Storage::disk('uploads')->get("{$this->tenant->id}/{$sha}"));
        $this->assertOneEvent($before, 'test_message.sent', $this->tenant->id, ['message_kind' => 'file']);
        $this->assertNull($this->send($contact, ['kind' => 'file', 'text' => ' ', 'file' => $this->chosenFile('a.png', self::PNG)])->body);
    }

    /** What a file is called reaches a customer, so it holds no path and nothing that nobody sees. */
    public function test_the_name_of_a_file(): void
    {
        $contact = $this->came($this->number)['contact'];
        foreach ([
            "C:\\fakepath\\plan\u{202E}.png" => 'plan .png',
            str_repeat('ص', 300).'.png' => str_repeat('ص', 196).'.png',
        ] as $chosen => $name) {
            $file = $this->chosenFile('a.png', self::PNG);
            $path = \Closure::bind(fn (): string => $this->path, $file, $file)();
            Storage::disk('tmp-for-tests')->put("{$path}.json", json_encode(['name' => $chosen, 'type' => 'image/png', 'size' => strlen(self::PNG), 'hash' => 'x']));
            $file = TemporaryUploadedFile::createFromLivewire(basename($path));
            $this->assertSame($name, $this->send($contact, ['kind' => 'file', 'text' => null, 'file' => $file])->media_file_name);
        }
    }

    public function test_a_file_that_is_too_large_wrong_or_gone(): void
    {
        $contact = $this->came($this->number)['contact'];
        $send = fn ($file, array $more = []) => fn () => $this->send($contact, ['kind' => 'file', 'text' => null, 'file' => $file, ...$more]);
        $wrong = 'WhatsApp does not take this kind of file.';
        foreach (['a.exe' => 'MZ', 'a.png' => 'no picture', 'a.pdf' => self::PNG, 'png' => self::PNG, 'a.txt' => "a\0b"] as $name => $content) {
            $this->assertChannelRefused($send($this->chosenFile($name, $content)), $wrong, 'file');
        }
        $this->assertChannelRefused($send($this->chosenFile('a.png', self::PNG.str_repeat('x', 5 * 1024 ** 2))),
            'The file is too large. Images may have 5 MB, documents 100 MB.', 'file');
        $gone = $this->chosenFile('a.png', self::PNG);
        $gone->delete();
        $this->assertChannelRefused($send($gone), 'The file is not here any more. Choose it again.', 'file');
        $this->assertChannelRefused($send(null), 'The file is not here any more. Choose it again.', 'file');

        // A template with a picture as its title takes a picture and nothing else.
        $template = $this->messageTemplate($this->number, ['components' => [['type' => 'HEADER', 'format' => 'IMAGE'], ['type' => 'BODY', 'text' => 'See.']]]);
        $kind = ['kind' => 'template', 'template' => $template->id];
        $this->assertChannelRefused($send($this->chosenFile('a.pdf', '%PDF-1.7 planted'), $kind), $wrong, 'file');
        $reply = $send($this->chosenFile('a.png', self::PNG), $kind)();
        $this->assertSame(['template', 'image/png', '{}'], [$reply->kind, $reply->media_mime_type, $reply->template_params]);
    }

    /** U1: no file is kept for a message that cannot leave, or when the disk is nearly full. */
    public function test_nothing_is_kept_for_a_message_that_cannot_leave(): void
    {
        ['contact' => $late] = $this->came($this->number, ago: 90_000);
        $contact = $this->came($this->number)['contact'];
        $send = fn (int $to) => fn () => $this->send($to, ['kind' => 'file', 'text' => null, 'file' => $this->chosenFile('a.png', self::PNG)]);
        $this->assertChannelRefused($send($late), ReplyResult::RULES['WINDOW'], 'to');
        $this->assertChannelRefused($send(0), 'Choose who gets the message.', 'to');
        $this->app->instance(UploadRoom::class, new UploadRoom(PHP_INT_MAX));
        $this->assertChannelRefused($send($contact), 'There is no room for files at the moment. Tell the operator.', 'file');
        $this->app->instance(UploadRoom::class, new UploadRoom(0, 0));
        app(ChannelService::class)->switchSending($this->manager, $this->tenant, $this->number->id, false);
        $this->assertChannelRefused($send($contact), ReplyResult::RULES['ACCOUNT']);
        $this->assertSame([], Storage::disk('uploads')->allFiles());
    }

    /** A8: what the database refuses is a sentence, and nothing stays behind. */
    public function test_what_the_form_would_not_have_sent(): void
    {
        $contact = $this->came($this->number)['contact'];
        $nothing = 'It could not be saved. Nothing was changed.';
        $this->assertChannelRefused(fn () => $this->send($contact, ['text' => ' ']), $nothing);
        $this->assertChannelRefused(fn () => $this->send($contact, ['text' => str_repeat('x', 4097)]), $nothing);
        $this->assertChannelRefused(fn () => $this->send($contact, request: 'no-uuid'), $nothing);
    }
}
