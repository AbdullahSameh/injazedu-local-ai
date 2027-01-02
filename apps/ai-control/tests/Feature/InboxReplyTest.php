<?php

namespace Tests\Feature;

use App\Livewire\InboxConversation;
use App\Models\ChannelNumber;
use App\Models\OutboundMessage;
use App\Models\Tenant;
use App\Models\User;
use App\Services\ChannelService;
use App\Services\FeatureService;
use App\Support\ReplyResult;
use Dom\HTMLDocument;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Storage;
use Illuminate\Support\Str;
use Livewire\Features\SupportFileUploads\TemporaryUploadedFile;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsInbox;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * CM-M3 T1723 (FR-1621…FR-1624; specs/024 contracts/working-together.md T4–T6, Z1): what somebody writes reaches the customer once, or the browser
 * learns that it did not and keeps the text. Two agents on one conversation stand here too (T1732, US2), and what may leave at all (T1735, T1736, US3).
 * The browser's own part is tried by hand (T1730, T1734, T1739).
 */
class InboxReplyTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use SeedsInbox;
    use SignsIn;

    private const DONE = ['why' => null, 'says' => null, 'goesTo' => null];

    private Tenant $tenant;

    private User $agent;

    private ChannelNumber $number;

    protected function setUp(): void
    {
        parent::setUp();
        $this->tenant = $this->tenant('leakage-two');
        app(FeatureService::class)->switchOrganisation($this->superAdmin(), $this->tenant, 'inbox', true);
        $manager = $this->managerOf($this->tenant);
        $this->agent = User::factory()->create(['name' => 'Omar']);
        $this->addMember($this->tenant, $this->agent);
        $this->number = $this->number($manager, $this->tenant, $this->connectedAccount($manager, $this->tenant, $this->app_($this->tenant, $manager)));
        app(ChannelService::class)->switchSending($manager, $this->tenant, $this->number->id, true);
    }

    private function colleague(string $name): User
    {
        $this->addMember($this->tenant, $colleague = User::factory()->create(['name' => $name]));

        return $colleague;
    }

    /** @param array<string, int> $talk */
    private function open(array $talk): Testable
    {
        $this->nextRequest();
        $this->openPanel($this->agent, $this->tenant);
        $this->inOrganisation($this->tenant);

        return Livewire::test(InboxConversation::class, ['conversation' => $talk['conversation']])->assertOk();
    }

    /** The last message that the page has drawn, as its script reads it. */
    private static function drawn(Testable $page): int
    {
        return (int) HTMLDocument::createFromString($page->html(), LIBXML_NOERROR)->querySelector('[data-part]')->getAttribute('data-last');
    }

    private static function refused(string $why, string $says, ?int $goesTo = null): array
    {
        return ['why' => $why, 'says' => $says, 'goesTo' => $goesTo];
    }

    /** @return list<string> */
    private function replies(array $talk): array
    {
        return OutboundMessage::query()->where('conversation_id', $talk['conversation'])->orderBy('id')->pluck('body')->all();
    }

    /** @return array{string, int|null} */
    private function stateOf(array $talk): array
    {
        $row = DB::table('conversations')->where('id', $talk['conversation'])->first();

        return [$row->status, $row->assignee_user_id];
    }

    /** T4: one request is one reply. If its text was changed after an answer that got lost, the new text is not taken for sent. */
    public function test_one_request_is_one_reply(): void
    {
        $talk = $this->talk($this->number);
        $page = $this->open($talk);
        $request = (string) Str::uuid();
        $page->call('send', 'Planted reply', $request, $talk['message'])->assertReturned(self::DONE)->assertSee('Planted reply');
        $page->call('send', 'Planted reply', $request, $talk['message'])->assertReturned(self::DONE);
        $page->call('send', 'Planted reply, and more', $request, $talk['message'])
            ->assertReturned(self::refused('sent_before', 'An earlier version of this text is already on its way. Press Send again to send this one too.'));
        $this->assertSame(['Planted reply'], $this->replies($talk));
        $this->assertSame(['open', $this->agent->id], $this->stateOf($talk));
    }

    public function test_a_refused_reply_leaves_nothing_behind(): void
    {
        $talk = $this->talk($this->number, status: 'resolved');
        $other = $this->talk($this->number);
        $page = $this->open($talk);
        $page->call('send', str_repeat('ع', 4_097), (string) Str::uuid())->assertReturned(self::refused('too_long', 'The message has more than 4,096 characters.'));
        $page->call('send', 'Planted reply', $request = (string) Str::uuid(), $other['message'])->assertReturned(self::refused('message_not_here', 'You cannot do this here.'));
        $this->assertSame([[], ['resolved', null]], [$this->replies($talk), $this->stateOf($talk)]);

        // The browser kept the text and its request. Without what was wrong, it is stored.
        $page->call('send', 'Planted reply', $request)->assertReturned(self::DONE);
        $page->call('send', $longest = str_repeat('ع', 4_096), (string) Str::uuid())->assertReturned(self::DONE);
        $this->assertSame([['Planted reply', $longest], ['open', $this->agent->id]], [$this->replies($talk), $this->stateOf($talk)]);
    }

    /** Z1, US1-4. */
    public function test_nobody_resolves_a_message_that_was_not_drawn(): void
    {
        $talk = $this->talk($this->number);
        $page = $this->open($talk);
        $seen = self::drawn($page);
        $this->wrote($talk, 'One more question', ago: 1);
        $page->call('setState', 'resolved', $seen)->assertReturned(self::refused('newer_message', 'A new message has arrived. Read it before you resolve.'))->assertSee('One more question');
        $this->assertSame('open', $this->stateOf($talk)[0]);

        $page->call('setState', 'resolved', self::drawn($page))->assertReturned(self::DONE);
        $this->assertSame('resolved', $this->stateOf($talk)[0]);
    }

    /** T5, US1-5: the page is told where to go. The same request is stored there. */
    public function test_the_customer_has_a_newer_open_conversation(): void
    {
        $former = $this->talk($this->number, status: 'resolved');
        $newer = ['conversation' => $this->writeRow('conversations', ['tenant_id' => $former['tenant'], 'thread_id' => $former['thread'], 'opened_at' => now()])['id']] + $former;
        $page = $this->open($former);
        $page->call('send', 'Planted reply', $request = (string) Str::uuid())->assertReturned(
            self::refused('another_conversation_open', 'The customer has a newer open conversation. Your text is there now.', $newer['conversation']));
        $page->call('setState', 'open', self::drawn($page))->assertReturned(
            self::refused('another_conversation_open', 'The customer has a newer open conversation.', $newer['conversation']));
        $this->assertSame([[], ['resolved', null]], [$this->replies($former), $this->stateOf($former)]);

        $this->open($newer)->call('send', 'Planted reply', $request)->assertReturned(self::DONE);
        $this->assertSame([['Planted reply'], ['open', $this->agent->id]], [$this->replies($newer), $this->stateOf($newer)]);
    }

    /** T3, US2-1, E5: the slower one is told who was faster, and nothing of theirs is stored. Nothing on the page offers an act that would be refused. */
    public function test_the_slower_colleague_keeps_the_text(): void
    {
        $talk = $this->talk($this->number);
        $sara = $this->colleague('Sara');
        $page = $this->open($talk);
        $offers = function (Testable $page): array {
            $part = HTMLDocument::createFromString($page->html(), LIBXML_NOERROR);

            return [$part->querySelector('[data-writing]')->hasAttribute('data-closed'), $part->querySelectorAll('[data-sets], [data-takes], [data-gives], [data-answers-it]')->length];
        };
        $this->assertSame([false, 5], $offers($page), 'Three states, Take, and the message that can be answered.');

        $this->changeRow('conversations', $talk['conversation'], ['assignee_user_id' => $sara->id]);
        $page->call('send', 'Planted reply', $request = (string) Str::uuid())
            ->assertReturned(self::refused('already_assigned', "\u{2068}Sara\u{2069} was faster and has this conversation now. Your text is still here."));
        $page->call('take')->assertReturned(self::refused('already_assigned', "\u{2068}Sara\u{2069} has this conversation."));
        $this->assertSame([[], ['open', $sara->id]], [$this->replies($talk), $this->stateOf($talk)]);
        $this->assertSame([true, 0], $offers($page));

        // Free again, and the browser still has the text with its request.
        $this->changeRow('conversations', $talk['conversation'], ['assignee_user_id' => null]);
        $page->call('send', 'Planted reply', $request)->assertReturned(self::DONE);
        $this->assertSame([['Planted reply'], ['open', $this->agent->id]], [$this->replies($talk), $this->stateOf($talk)]);
    }

    /** G1, FR-1619: the list may be old when somebody is chosen from it. */
    public function test_only_who_can_reply_now_is_given_a_conversation(): void
    {
        $talk = $this->talk($this->number, holder: $this->agent);
        [$sara, $lina] = [$this->colleague('Sara'), $this->colleague('Lina')];
        $this->superAdmin();
        $boss = User::factory()->create(['name' => 'Boss']);
        $this->addMember($this->tenant, $boss, 'admin');
        $this->agent = $boss;
        $chosen = fn (Testable $page): array => array_map(fn ($button): string => $button->getAttribute('data-gives'),
            iterator_to_array(HTMLDocument::createFromString($page->html(), LIBXML_NOERROR)->querySelectorAll('[data-gives]')));
        $page = $this->open($talk);
        $this->assertContains((string) $sara->id, $chosen($page));
        $this->assertSame([], array_diff($chosen($page), ['', ...DB::table('tenant_memberships')->where('tenant_id', $this->tenant->id)->pluck('user_id')->map(strval(...))]), 'Nobody from elsewhere, and not the platform.');

        DB::table('tenant_memberships')->where('tenant_id', $this->tenant->id)->where('user_id', $sara->id)->update(['status' => 'ended', 'ended_at' => now()]);
        $before = $this->stateOf($talk);
        $refusal = self::refused('cannot_have_it', 'This person cannot reply here any more. Choose somebody else.');
        $page->call('assign', $sara->id)->assertReturned($refusal);
        $this->setRolePermission($this->tenant, 'agent', 'inbox.reply', false);
        $page->call('assign', $lina->id)->assertReturned($refusal);
        $this->assertSame($before, $this->stateOf($talk));
        $this->assertSame([], array_intersect([(string) $sara->id, (string) $lina->id], $chosen($page)));

        $page->call('assign', $boss->id)->assertReturned(self::DONE);
        $this->assertSame(['open', $boss->id], $this->stateOf($talk));
        $page->call('assign', null)->assertReturned(self::DONE);
        $this->assertSame(['open', null], $this->stateOf($talk));
    }

    /** @return list<int> the templates that the page offers */
    private static function offered(Testable $page): array
    {
        return array_column($page->call('templates')->effects['returns'][0], 'id');
    }

    /** FR-1629, SC-1605, Page E8: it may have arrived, so nobody sends it twice. A refused one did not, and can be written again. */
    public function test_a_reply_that_is_not_confirmed_is_not_sent_again(): void
    {
        $talk = $this->talk($this->number, ago: 900, holder: $this->agent);
        $unknown = $this->replied($talk, $this->agent, 'unknown', more: ['client_request_id' => $request = (string) Str::uuid()]);
        $refused = $this->replied($talk, $this->agent, 'rejected', text: 'Planted again', more: ['error_code' => '131026']);
        $page = $this->open($talk);
        $buttons = fn (int $reply): array => array_map(fn ($button): string => trim($button->textContent),
            iterator_to_array(HTMLDocument::createFromString($page->html(), LIBXML_NOERROR)->querySelectorAll("[data-item=reply-{$reply}] button")));
        $this->assertSame([[], ['Write again']], [$buttons($unknown), $buttons($refused)]);

        $stored = fn (): string => OutboundMessage::query()->where('conversation_id', $talk['conversation'])->orderBy('id')->get()->toJson();
        $before = $stored();
        $page->call('send', 'Planted reply', $request)->assertReturned(self::DONE);
        $page->call('cancel', $unknown)->assertReturned(self::refused('too_late', 'Too late: this reply is already being sent.'));
        $this->assertSame($before, $stored());
    }

    /** FR-1626, E5, T7: WhatsApp takes nothing else then. The text on the page before is the one that leaves, and one request is one message. */
    public function test_after_24_hours_only_a_template_leaves(): void
    {
        $talk = $this->talk($this->number, ago: 86_500);
        $template = $this->messageTemplate($this->number, ['components' => [
            ['type' => 'HEADER', 'format' => 'TEXT', 'text' => 'Hello {{1}}'], ['type' => 'BODY', 'text' => 'Your visit on {{2}} at {{1}}.'], ['type' => 'FOOTER', 'text' => 'The {{1}} team'],
        ]]);
        $this->messageTemplate($this->number, ['name' => 'paused_one', 'status' => 'PAUSED']);
        $page = $this->open($talk);
        $sentence = 'The customer wrote more than 24 hours ago. WhatsApp allows only approved templates now.';
        $this->assertStringContainsString($sentence, HTMLDocument::createFromString($page->html(), LIBXML_NOERROR)->querySelector('[data-closed]')->textContent);
        $page->call('send', 'Planted reply', (string) Str::uuid())->assertReturned(self::refused('WINDOW', $sentence));
        $this->assertSame([$template->id], self::offered($page));

        $typed = ['header' => 'Sara', 'body_0' => ' nine ', 'body_1' => 'Sunday'];
        $request = (string) Str::uuid();
        $page->call('sendTemplate', $template->id, ['body_1' => ' '] + $typed, $request)->assertReturned(self::refused('TEMPLATE_VALID', ReplyResult::RULES['TEMPLATE_VALID']));
        $this->assertSame([[], ['open', null]], [$this->replies($talk), $this->stateOf($talk)]);

        $pieces = $page->call('templates')->effects['returns'][0][0]['pieces'];
        $seen = implode('', array_map(fn (string|array $piece): string => is_string($piece) ? $piece : trim($typed[$piece['field']]), $pieces));
        $page->call('sendTemplate', $template->id, $typed, $request)->assertReturned(self::DONE);
        $page->call('sendTemplate', $template->id, $typed, $request)->assertReturned(self::DONE);
        $page->call('sendTemplate', $template->id, ['header' => 'Lina'] + $typed, $request)->assertReturned(
            self::refused('sent_before', 'An earlier version of this text is already on its way. Press Send again to send this one too.'));
        $reply = OutboundMessage::query()->where('conversation_id', $talk['conversation'])->sole();
        $this->assertSame(['template', $template->id, 'service', $this->agent->id], [$reply->kind, $reply->message_template_id, $reply->purpose, $reply->author_user_id]);
        $this->assertSame("Hello Sara\n\nYour visit on Sunday at nine.\n\nThe {{1}} team", $seen);
        $this->assertSame($seen, HTMLDocument::createFromString($page->html(), LIBXML_NOERROR)->querySelector("[data-item=reply-{$reply->id}] [data-text]")->textContent);
    }

    /** FR-1624, FR-1632, T4, T6 (T1745): a file is part of its request, and only one that was uploaded here is taken. */
    public function test_a_file_is_part_of_its_request(): void
    {
        Storage::fake('media');
        Storage::fake('uploads');
        $talk = $this->talk($this->number);
        $page = $this->open($talk);
        $send = fn (?string $file, string $request, string $text = ''): Testable => $page->call('send', $text, $request, null, $file);
        [$plan, $other] = [$this->uploaded('plan.pdf', '%PDF-1.7 one'), $this->uploaded('plan.pdf', '%PDF-1.7 two')];
        $name = explode(':', $plan)[1];
        foreach (["00000000:{$name}", $name, '../../etc/passwd', ''] as $forged) {
            $send($forged, (string) Str::uuid())->assertReturned(self::refused('file', 'The file is not here any more. Choose it again.'));
        }
        $send($this->uploaded('photo.jpg', '<script>'), (string) Str::uuid())->assertReturned(self::refused('file', 'WhatsApp does not take this kind of file.'));
        $send($plan, (string) Str::uuid(), str_repeat('ع', 1_025))->assertReturned(self::refused('caption_too_long', 'A text beside a file may have up to 1,024 characters.'));
        $this->assertSame([], $this->replies($talk));

        $request = (string) Str::uuid();
        $send($plan, $request, $longest = str_repeat('ع', 1_024))->assertReturned(self::DONE);
        $send($plan, $request, $longest)->assertReturned(self::DONE);
        foreach ([$other, null] as $changed) {
            $send($changed, $request, $longest)->assertReturned(self::refused('sent_before', 'An earlier version of this text is already on its way. Press Send again to send this one too.'));
        }
        $reply = OutboundMessage::query()->where('conversation_id', $talk['conversation'])->sole();
        $this->assertSame(['media', $longest, 'plan.pdf', hash('sha256', '%PDF-1.7 one')], [$reply->kind, $reply->body, $reply->media_file_name, basename($reply->media_storage_key)]);

        // E7: a template with a picture is offered with the kind of its file, and leaves only with one.
        $template = $this->messageTemplate($this->number, ['components' => [['type' => 'HEADER', 'format' => 'IMAGE'], ['type' => 'BODY', 'text' => 'The plan.']]]);
        $this->assertSame([[$template->id, 'image']], array_map(fn (array $offer): array => [$offer['id'], $offer['file']], $page->call('templates')->effects['returns'][0]));
        $sendTemplate = fn (?string $file): Testable => $page->call('sendTemplate', $template->id, [], (string) Str::uuid(), $file);
        $sendTemplate(null)->assertReturned(self::refused('file', 'The file is not here any more. Choose it again.'));
        $sendTemplate($plan)->assertReturned(self::refused('file', 'WhatsApp does not take this kind of file.'));
        $sendTemplate($this->uploaded('photo.jpg', "\xFF\xD8\xFF planted"))->assertReturned(self::DONE);
        $this->assertSame([null, 'image/jpeg'], [OutboundMessage::query()->where('message_template_id', $template->id)->sole()->body, OutboundMessage::query()->where('message_template_id', $template->id)->sole()->media_mime_type]);
    }

    /** What the browser gets for a file that it has uploaded. */
    private function uploaded(string $name, string $content): string
    {
        return TemporaryUploadedFile::signPath($this->chosenFile($name, $content)->getFilename());
    }

    /** FR-1626, T7: the page does not offer it, and the service asks again. */
    public function test_an_offer_needs_an_agreement(): void
    {
        $talk = $this->talk($this->number, ago: 90_000);
        $offer = $this->messageTemplate($this->number, ['name' => 'new_courses', 'category' => 'marketing', 'components' => [['type' => 'BODY', 'text' => 'The new courses are here.']]]);
        $notice = $this->messageTemplate($this->number, ['name' => 'notice', 'components' => [['type' => 'BODY', 'text' => 'Your place is kept.']]]);
        $page = $this->open($talk);
        $send = fn (int $template): Testable => $page->call('sendTemplate', $template, [], (string) Str::uuid());
        $this->assertSame([$notice->id], self::offered($page));
        $send($offer->id)->assertReturned(self::refused('OPT_IN', ReplyResult::RULES['OPT_IN']));
        $this->assertSame([], $this->replies($talk));

        $this->said($talk, 'opt_in', ago: 80_000);
        $this->assertSame([$offer->id, $notice->id], self::offered($page));
        $send($offer->id)->assertReturned(self::DONE);
        $this->assertSame('marketing', OutboundMessage::query()->where('conversation_id', $talk['conversation'])->sole()->purpose);
        $this->said($talk, ago: 70_000);
        $this->assertSame([$notice->id], self::offered($page));
        $send($offer->id)->assertReturned(self::refused('OPT_OUT', ReplyResult::RULES['OPT_OUT']));
    }

    /** FR-1627, E5: after a stop of everything nothing leaves until they write again, and then no template. */
    public function test_a_stop_of_everything_holds(): void
    {
        $talk = $this->talk($this->number);
        $notice = $this->messageTemplate($this->number, ['components' => [['type' => 'BODY', 'text' => 'Your place is kept.']]]);
        foreach (['service', 'utility', 'marketing'] as $purpose) {
            $this->said($talk, purpose: $purpose);
        }
        $page = $this->open($talk);
        $stopped = self::refused('STOPPED', ReplyResult::RULES['STOPPED']);
        $page->call('send', 'Planted reply', $request = (string) Str::uuid())->assertReturned($stopped);
        $page->call('sendTemplate', $notice->id, [], (string) Str::uuid())->assertReturned($stopped);
        $this->assertSame([[], []], [self::offered($page), $this->replies($talk)]);

        $this->wrote($talk, ago: 10);
        $page->call('sendTemplate', $notice->id, [], (string) Str::uuid())->assertReturned($stopped);
        $this->assertSame([], self::offered($page));
        $page->call('send', 'Planted reply', $request)->assertReturned(self::DONE);
        $this->assertSame(['Planted reply'], $this->replies($talk));
    }
}
