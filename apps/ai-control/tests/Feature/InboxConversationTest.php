<?php

namespace Tests\Feature;

use App\Filament\Pages\Inbox;
use App\Livewire\InboxConversation;
use App\Models\ChannelNumber;
use App\Models\Tenant;
use App\Models\User;
use App\Services\FeatureService;
use App\Support\InboxTimeline;
use Dom\Element;
use Dom\HTMLDocument;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Carbon;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Storage;
use Livewire\Features\SupportLockedProperties\CannotUpdateLockedPropertyException;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsInbox;
use Tests\Support\LivewireRequests;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * CM-M3 T1722 (FR-1611…FR-1616, FR-1643, SC-1605; specs/024 contracts/inbox-page.md C1–C6, C8, K, P4): what stands in a conversation and
 * beside it, and that nothing a stranger wrote is more than text. What one does in it comes with the later groups.
 */
class InboxConversationTest extends TestCase
{
    use DatabaseTransactions;
    use LivewireRequests;
    use SeedsChannels;
    use SeedsInbox;
    use SignsIn;

    private Tenant $tenant;

    private User $manager;

    private User $agent;

    private User $colleague;

    private ChannelNumber $number;

    protected function setUp(): void
    {
        parent::setUp();
        Storage::fake('media');
        $this->travelTo(Carbon::parse('2027-01-10 12:00:00', 'UTC'));
        $this->tenant = $this->tenant('leakage-two');
        app(FeatureService::class)->switchOrganisation($this->superAdmin(), $this->tenant, 'inbox', true);
        $this->manager = $this->managerOf($this->tenant);
        $this->agent = $this->agent('Omar');
        $this->colleague = $this->agent('Sara');
        $this->number = $this->number($this->manager, $this->tenant, $this->connectedAccount($this->manager, $this->tenant, $this->app_($this->tenant, $this->manager)), 'Front desk');
    }

    private function agent(string $name): User
    {
        $user = User::factory()->create(['name' => $name]);
        $this->addMember($this->tenant, $user);

        return $user;
    }

    /** @param array<string, int>|int $talk */
    private function open(array|int $talk, ?User $as = null): Testable
    {
        $this->nextRequest();
        $this->openPanel($as ?? $this->agent, $this->tenant);
        $this->inOrganisation($this->tenant);

        return Livewire::test(InboxConversation::class, ['conversation' => is_int($talk) ? $talk : $talk['conversation']])->assertOk();
    }

    private static function document(Testable $page): HTMLDocument
    {
        return HTMLDocument::createFromString($page->html(), LIBXML_NOERROR);
    }

    private static function words(?string $text): string
    {
        return trim(preg_replace('/\s+/u', ' ', str_replace(["\u{2068}", "\u{2069}"], '', $text ?? '')));
    }

    /** @return array<string, Element> the items by their keys, from top to bottom */
    private static function items(Testable $page): array
    {
        $items = [];
        foreach (self::document($page)->querySelectorAll('[data-item]') as $item) {
            $items[$item->getAttribute('data-item')] = $item;
        }

        return $items;
    }

    private function item(Testable $page, string $key): Element
    {
        return self::items($page)[$key] ?? $this->fail("{$key} is not in the conversation.");
    }

    /** What one part of an item says: word, text, file, answers, writer, state, reaction. */
    private static function part(Element $item, string $part): ?string
    {
        $found = $item->querySelector("[data-{$part}]");

        return $found === null ? null : self::words($found->textContent);
    }

    private function customer(Testable $page): string
    {
        return self::words(self::document($page)->querySelector('[data-about]')?->textContent);
    }

    /** FR-1611, C1, C2: one column in the order of time, whoever wrote. */
    public function test_one_column_in_the_order_of_time(): void
    {
        $talk = $this->talk($this->number, 500, 'Lina', text: 'The first');
        $reply = $this->replied($talk, $this->agent, 'accepted', 'read', 400, 'Our answer');
        $note = $this->noted($talk, $this->colleague, 'Be careful', 300);
        $system = $this->replied($talk, null, ago: 200, text: 'We are closed');
        $second = $this->wrote($talk, 'The second', 100);
        $theirs = $this->replied($talk, $this->colleague, 'queued', ago: 50, text: 'And hers');
        $page = $this->open($talk);

        $this->assertSame(["message-{$talk['message']}", "reply-{$reply}", "note-{$note}", "reply-{$system}", "message-{$second}", "reply-{$theirs}"], array_keys(self::items($page)));
        $this->assertStringContainsString('inbox-item-customer', $this->item($page, "message-{$second}")->className);
        $this->assertStringContainsString('inbox-item-reply', $this->item($page, "reply-{$reply}")->className);

        $said = fn (string $key): array => array_map(fn (string $part): ?string => self::part($this->item($page, $key), $part), ['writer', 'text', 'state']);
        $this->assertSame(['Lina:', 'The first', null], $said("message-{$talk['message']}"));
        $this->assertSame(['You:', 'Our answer', 'Read'], $said("reply-{$reply}"));
        $this->assertSame(['Automatic message', 'We are closed', 'Sent'], $said("reply-{$system}"));
        $this->assertSame(['Sara:', 'And hers', 'Waiting to be sent'], $said("reply-{$theirs}"));
        $this->assertSame(['Sara:', 'Be careful', null], $said("note-{$note}"));
        $this->assertStringContainsString('Note · only your team sees this', self::words($this->item($page, "note-{$note}")->textContent));

        // The last message of the customer that is drawn here: what "anything new?" says was shown.
        $this->assertSame((string) $second, self::document($page)->querySelector('[data-part]')->getAttribute('data-last'));
    }

    /** SC-1605: each state has its word, and for "not confirmed" no page offers to send again. */
    public function test_the_state_of_a_reply(): void
    {
        $talk = $this->talk($this->number, 900);
        foreach ([
            ['queued', 'none', 'Waiting to be sent'], ['sending', 'none', 'Being sent'], ['accepted', 'none', 'Sent'], ['accepted', 'sent', 'Sent'],
            ['accepted', 'delivered', 'Delivered'], ['accepted', 'read', 'Read'], ['accepted', 'failed', 'Refused'], ['rejected', 'none', 'Refused'],
            ['blocked', 'none', 'Refused'], ['unknown', 'none', 'Not confirmed: it may have arrived. It is not sent again.'], ['cancelled', 'none', 'Cancelled'],
        ] as [$state, $delivery, $word]) {
            $reply = $this->replied($talk, $this->agent, $state, $delivery);
            $this->assertSame($word, self::part($this->item($this->open($talk), "reply-{$reply}"), 'state'), "{$state}, {$delivery}");
        }
        $this->assertStringNotContainsString('Send again', self::document($this->open($talk))->querySelector('[data-talk]')->textContent);
    }

    /** FR-1613, C5: every kind that CM-M2 stores. */
    public function test_each_kind_of_message(): void
    {
        $talk = $this->talk($this->number, 900);
        $shown = function (string $kind, ?string $text = null, array $more = []) use ($talk): array {
            $message = $this->wrote($talk, kind: $kind, more: ['text' => $text] + $more);
            $item = $this->item($this->open($talk), "message-{$message}");

            return [self::part($item, 'word'), self::part($item, 'text')];
        };
        $this->assertSame([null, 'Words'], $shown('text', 'Words'));
        foreach (['image' => 'Picture', 'audio' => 'Voice message or audio', 'video' => 'Video', 'document' => 'Document', 'sticker' => 'Sticker'] as $kind => $word) {
            $this->assertSame([$word, null], $shown($kind));
        }
        $this->assertSame(['Picture', 'With a caption'], $shown('image', 'With a caption'));
        $this->assertSame(['Contact card', 'Huda: +966500000009 Ali: +966500000008'], $shown('contacts', "Huda: +966500000009\nAli: +966500000008"));
        $this->assertSame(['Pressed: Yes, please', null], $shown('button', 'Yes, please'));
        $this->assertSame(['This kind of message cannot be shown.', null], $shown('unsupported', null, ['unsupported_type' => 'order']));
        $this->assertSame(['The customer edited a message. WhatsApp does not send us the new text.', null], $shown('unsupported', null, ['unsupported_type' => 'edit']));
        $this->assertSame([null, 'This text is no longer kept.'], $shown('text', null, ['text_purged_at' => $this->ago(0)]));

        $file = $this->sentFile($talk, 'document', 'application/pdf', fileName: "../../in\u{202E}voice.pdf");
        $this->assertSame('invoice.pdf', self::part($this->item($this->open($talk), "message-{$file['message']}"), 'file'));

        // A place has its coordinates on a map, and only real coordinates.
        foreach (["Office\nKing Road 5\n24.7136, 46.6753" => '24.7136,46.6753', '-33.5, -70' => '-33.5,-70', "Office\nno numbers" => null, "1, 2\nOffice" => null, '91, 10' => null, '10, 181' => null] as $text => $at) {
            $message = $this->wrote($talk, kind: 'location', more: ['text' => $text]);
            $item = $this->item($this->open($talk), "message-{$message}");
            $this->assertSame(['Place', self::words($text)], [self::part($item, 'word'), self::part($item, 'text')]);
            $link = $item->querySelector('a[data-map]');
            $this->assertSame($at === null ? null : 'https://www.google.com/maps/search/?api=1&query='.urlencode($at), $link?->getAttribute('href'));
            $this->assertSame($at === null ? null : 'noopener noreferrer', $link?->getAttribute('rel'));
        }
    }

    /** C2: a reaction stands on its message, the latest one, and none that was taken back. It is no line and no message. */
    public function test_a_reaction_stands_on_its_message(): void
    {
        $talk = $this->talk($this->number, 900);
        $reply = $this->replied($talk, $this->agent, ago: 800);
        $sent = DB::table('messages')->where('outbound_message_id', $reply)->value('id');
        $reacts = fn (int $to, ?string $emoji, int $ago): int => $this->wrote($talk, kind: 'reaction', ago: $ago, more: ['text' => $emoji, 'reply_to_message_id' => $to]);
        $reacts($sent, '👍', 700);
        $last = $reacts($sent, '❤️', 600);
        $reacts($talk['message'], '😀', 500);
        $reacts($talk['message'], null, 400);

        $page = $this->open($talk);
        $this->assertSame(["message-{$talk['message']}", "reply-{$reply}"], array_keys(self::items($page)));
        $this->assertSame('Reaction: ❤️', self::part($this->item($page, "reply-{$reply}"), 'reaction'));
        $this->assertNull(self::part($this->item($page, "message-{$talk['message']}"), 'reaction'));
        $this->assertLessThan($last, (int) self::document($page)->querySelector('[data-part]')->getAttribute('data-last'));
    }

    /** C3: which message was answered, by either side. One that is not on the page cannot be gone to. */
    public function test_an_answer_shows_what_it_answers(): void
    {
        $talk = $this->talk($this->number, 9_000, 'Lina', text: "How much?\nAnd when?");
        $reply = $this->replied($talk, $this->colleague, ago: 800, text: 'Ten', more: ['reply_to_message_id' => $talk['message']]);
        $sent = DB::table('messages')->where('outbound_message_id', $reply)->value('id');
        $answer = $this->wrote($talk, 'Thank you', 700, more: ['reply_to_message_id' => $sent]);
        $picture = $this->wrote($talk, kind: 'image', ago: 600);
        $later = $this->wrote($talk, 'This one', 500, more: ['reply_to_message_id' => $picture]);
        $page = $this->open($talk);

        $quote = fn (Testable $page, string $key): array => [self::part($this->item($page, $key), 'answers'), $this->item($page, $key)->querySelector('button[data-goes-to]')?->getAttribute('data-goes-to')];
        $this->assertSame(['Lina: How much? And when?', "message-{$talk['message']}"], $quote($page, "reply-{$reply}"));
        $this->assertSame(['Sara: Ten', "reply-{$reply}"], $quote($page, "message-{$answer}"));
        $this->assertSame(['Lina: Picture', "message-{$picture}"], $quote($page, "message-{$later}"));
        $this->assertSame([null, null], $quote($page, "message-{$picture}"));

        foreach (range(1, InboxTimeline::PAGE - 1) as $n) {
            $this->wrote($talk, "Later {$n}", 400 - $n);
        }
        $this->assertSame(['Lina: Picture', null], $quote($this->open($talk), "message-{$later}"));
    }

    /** C6: the text that was sent, from the version that was used. A value is never read as the name of another. */
    public function test_a_template_with_its_values(): void
    {
        $talk = $this->talk($this->number, 900);
        $sent = function (array $components, ?array $params, array $more = []) use ($talk): array {
            $template = $this->messageTemplate($this->number, ['components' => $components, 'name' => 'visit']);
            $reply = $this->replied($talk, null, more: ['kind' => 'template', 'body' => null, 'message_template_id' => $template->id, 'template_params' => $params] + $more);
            $this->changeRow('message_templates', $template->id, ['replaced_at' => $this->ago(0)]);
            $item = $this->item($this->open($talk), "reply-{$reply}");

            return [self::part($item, 'word'), $item->querySelector('[data-text]')?->textContent];
        };
        $body = fn (string $text): array => ['type' => 'BODY', 'text' => $text];
        $this->assertSame(['Template visit', "Hello Huda\n\nOn Sunday at 5 for {{1}}.\n\nSee you"], $sent(
            [['type' => 'HEADER', 'format' => 'TEXT', 'text' => 'Hello {{1}}'], $body('On {{2}} at {{10}} for {{1}}.'), ['type' => 'FOOTER', 'text' => 'See you']],
            ['header' => ['Huda'], 'body' => ['{{1}}', 'Sunday', '5']]));
        $this->assertSame(['Template visit', 'Dear Huda, <b>10</b>'], $sent([$body('Dear {{ name }}, {{price}}')], ['body' => ['price' => '<b>10</b>', 'name' => 'Huda']]));
        $this->assertSame(['Template visit', 'Nothing to fill'], $sent([$body('Nothing to fill')], null));
        $this->assertSame(['Template visit', 'This text is no longer kept.'], $sent([$body('Dear {{1}}')], null, ['body_purged_at' => $this->ago(0)]));
    }

    /** C2, W2: what happened, in a sentence, with today's names. */
    public function test_what_happened(): void
    {
        $talk = $this->talk($this->number, 900);
        $label = $this->labelled($talk, $this->agent, 'Urgent');
        $outsider = $this->superAdmin();
        $happened = function (string $kind, array $payload = [], ?User $by = null) use ($talk): string {
            $event = $this->writeRow('conversation_events', [
                'tenant_id' => $talk['tenant'], 'conversation_id' => $talk['conversation'], 'kind' => $kind, 'actor_kind' => $by === null ? 'customer' : 'user',
                'actor_user_id' => $by?->id, 'payload' => (object) $payload, 'occurred_at' => $this->ago(10),
            ])['id'];

            return self::part($this->item($this->open($talk), "event-{$event}"), 'event');
        };
        $this->assertSame('Opened', $happened('opened'));
        $this->assertSame('Opened again', $happened('reopened'));
        $this->assertSame('Omar took the conversation', $happened('assigned', ['from' => null, 'to' => $this->agent->id], $this->agent));
        $this->assertSame('Omar gave the conversation to Sara', $happened('assigned', ['from' => null, 'to' => $this->colleague->id], $this->agent));
        $this->assertSame('Platform set the conversation free', $happened('assigned', ['from' => $this->agent->id, 'to' => null], $outsider));
        $this->assertSame('Sara set it to: Pending customer', $happened('status_changed', ['from' => 'open', 'to' => 'pending'], $this->colleague));
        $this->assertSame('Sara set it to: Resolved', $happened('status_changed', ['from' => 'open', 'to' => 'resolved'], $this->colleague));
        $this->assertSame('Omar added the label Urgent', $happened('label_applied', ['label_id' => $label], $this->agent));
        $this->assertSame('Omar removed the label Urgent', $happened('label_removed', ['label_id' => $label], $this->agent));
        $this->assertSame('Omar cancelled a reply', $happened('reply_cancelled', ['outbound_id' => 1], $this->agent));
        $this->assertSame('Omar marked a document', $happened('document_marked', ['attachment_id' => 1, 'kind' => 'identity_document'], $this->agent));
        $this->assertSame('Omar removed a mark', $happened('mark_cleared', ['attachment_id' => 1], $this->agent));

        // What the page shows as a message, a reply or a note is no line of its own.
        $before = count(self::items($this->open($talk)));
        foreach (['message_received', 'message_sent', 'note_added'] as $kind) {
            $this->writeRow('conversation_events', ['tenant_id' => $talk['tenant'], 'conversation_id' => $talk['conversation'], 'kind' => $kind, 'actor_kind' => 'system', 'occurred_at' => $this->ago(5)]);
        }
        $this->assertCount($before, self::items($this->open($talk)));
    }

    /** The stop of everything is one line, not one for each kind of message that it stops. */
    public function test_a_stop_is_one_line(): void
    {
        $records = function (array $purposes, string $action, ?User $by = null, string $source = 'keyword', int $ago = 60): array {
            $talk = $this->talk($this->number, 900);
            foreach ($purposes as $purpose) {
                DB::select('SELECT record_consent(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', [$talk['tenant'], $talk['contact'], $talk['number'], $purpose, $action,
                    $by === null ? $source : 'agent', "message:{$talk['message']}", $this->ago($ago), $by?->id, $talk['conversation']]);
            }

            return array_values(array_map(fn (Element $item): ?string => self::part($item, 'event'),
                array_filter(self::items($this->open($talk)), fn (string $key): bool => str_starts_with($key, 'event-'), ARRAY_FILTER_USE_KEY)));
        };
        $this->inOrganisation($this->tenant);
        $all = ['service', 'utility', 'marketing'];
        $at = '10 January 2027 14:59';
        $this->assertSame(["Everything stopped · {$at}, written by the customer"], $records($all, 'opt_out'));
        $this->assertSame(["Everything stopped · {$at}, recorded by Sara"], $records(array_reverse($all), 'opt_out', $this->colleague));
        $this->assertSame(["Offers stopped · {$at}, with a button"], $records(['marketing'], 'opt_out', source: 'template_button'));
        $this->assertSame(["Offers stopped · {$at}, in WhatsApp's settings"], $records(['marketing'], 'opt_out', source: 'channel_setting'));
        $this->assertSame(["Messages allowed again · {$at}, written by the customer"], $records(['service', 'utility'], 'opt_in'));
        $this->assertSame(["Agreed to offers · {$at}, recorded by Sara"], $records(['marketing'], 'opt_in', $this->colleague));
        $this->assertSame(["Stop taken back: it was a mistake · {$at}, recorded by Sara"], $records($all, 'cleared', $this->colleague));
    }

    /** C4, N1, US4: escaped, with its lines and its own direction. Only http and https become links. */
    public function test_a_strangers_text_is_only_text(): void
    {
        $talk = $this->talk($this->number, 900, name: '<img src=x onerror=alert(1)>', text: '<script>alert(1)</script>');
        $written = [
            "First line\n\n  second\tline" => [],
            '<a href="https://evil.example">here</a> <style>*{display:none}</style>' => ['https://evil.example'],
            'javascript:alert(1) data:text/html,x ftp://a.example //b.example www.c.example vbscript:x' => [],
            'See https://a.example/x?y=1&z=%20#part, or (http://b.example/a_(b)). HTTPS://C.EXAMPLE!' => ['https://a.example/x?y=1&z=%20#part', 'http://b.example/a_(b)', 'HTTPS://C.EXAMPLE'],
            "https://a.example/\u{202E}gnp.exe" => ['https://a.example/gnp.exe'], // the letter that would turn it is gone, so it reads as it is
            'https://a.example/"onmouseover="alert(1)' => ['https://a.example/'],
            'https:// http://' => [],
            'https://a.example/?a=1&lt;b&copy=2' => ['https://a.example/?a=1&lt;b&copy=2'],
            'انظر https://a.example/مرحبا؟ شكرا' => ['https://a.example/مرحبا'],
        ];
        foreach ($written as $text => $links) {
            $id = $this->wrote($talk, $text, 10);
            $item = $this->item($this->open($talk), "message-{$id}");
            $shown = $item->querySelector('[data-text]');
            $this->assertSame(str_replace("\u{202E}", '', $text), $shown->textContent);
            $this->assertSame('auto', $shown->getAttribute('dir'));
            $found = iterator_to_array($shown->querySelectorAll('*'));
            $this->assertSame($links, array_map(fn (Element $link): string => $link->getAttribute('href'), $found));
            $this->assertSame($links, array_map(fn (Element $link): string => $link->textContent, $found), 'The address is its own text.');
            foreach ($found as $link) {
                $this->assertSame(['A', 'noopener noreferrer', '_blank'], [$link->tagName, $link->getAttribute('rel'), $link->getAttribute('target')]);
                $this->assertSame(['href', 'target', 'rel'], array_keys(iterator_to_array($link->attributes)));
            }
        }
        $page = self::document($this->open($talk));
        $this->assertCount(0, $page->querySelectorAll('script, img, style, iframe, object, form:not([data-field], [data-template])'));
        $this->assertSame('<img src=x onerror=alert(1)>', self::words($page->querySelector('h2')->textContent));
    }

    /** C1, FR-1612, EC-10: fifty, then earlier ones, and then the former conversations of this customer on this number. */
    public function test_earlier_messages_and_former_conversations(): void
    {
        $talk = $this->talk($this->number, 90_000, 'Lina', 'resolved', text: 'Long ago');
        $elsewhere = $this->number($this->manager, $this->tenant, $this->number->account, 'Another number');
        $this->talk($elsewhere, 80_000, 'Lina', text: 'On another number');
        $this->talk($this->number, 80_000, 'Somebody else', text: 'Of another customer');
        $now = $this->writeRow('conversations', ['tenant_id' => $talk['tenant'], 'thread_id' => $talk['thread'], 'opened_at' => $this->ago(5_000)])['id'];
        $current = ['conversation' => $now] + $talk;
        $ids = array_map(fn (int $n): int => $this->wrote($current, "Words {$n}", 4_000 - $n), range(1, 70));
        $later = ['conversation' => $this->writeRow('conversations', ['tenant_id' => $talk['tenant'], 'thread_id' => $talk['thread'], 'opened_at' => $this->ago(100), 'status' => 'resolved', 'resolved_at' => $this->ago(5)])['id']] + $talk;
        $this->wrote($later, 'After it', 90);
        $late = $this->wrote($talk, 'Came late', 89_000); // stored after all the others, and still of the former one

        $page = $this->open($now)->assertSee('Show earlier');
        $this->assertSame(array_map(fn (int $id): string => "message-{$id}", array_slice($ids, 20)), array_keys(self::items($page)));
        $this->assertSame((string) end($ids), self::document($page)->querySelector('[data-part]')->getAttribute('data-last'));

        $page->call('showEarlier')->assertDontSee('Show earlier')->assertSee('Long ago');
        $this->assertSame(["message-{$talk['message']}", "message-{$late}", ...array_map(fn (int $id): string => "message-{$id}", $ids)], array_keys(self::items($page)));
        $this->assertCount(1, self::document($page)->querySelectorAll('.inbox-border'), 'A line between two conversations.');
        $page->assertDontSee('On another number')->assertDontSee('Of another customer')->assertDontSee('After it');
        $this->assertSame((string) end($ids), self::document($page)->querySelector('[data-part]')->getAttribute('data-last'), 'Not one of a former conversation.');

        // The one before it has nothing earlier, and a short one offers the former ones at once.
        $this->open($talk)->assertDontSee('Show earlier');
        $this->open($later)->assertSee('Show earlier')->call('showEarlier')->assertSee('After it')->assertSee('Words 70')->assertSee('Show earlier')->assertDontSee('Long ago');
    }

    /** C8: who it is, who has it and its state. Amended by group 8 (2027-01-02, US2-2): a free one can be taken, and a colleague's only be read. */
    public function test_what_stands_above(): void
    {
        $above = function (array $talk): string {
            $header = self::document($this->open($talk))->querySelector('[data-above]');
            $state = self::words($header->querySelector('[aria-pressed=true]')?->textContent);
            $header->querySelector('[role=group]')?->remove();

            return self::words($header->textContent)." · {$state}";
        };
        $this->assertSame('Back Lina Nobody Take Customer · Open', $above($this->talk($this->number, name: 'Lina')));
        $this->assertSame('Back Lina Omar Customer · Pending customer', $above($this->talk($this->number, name: 'Lina', status: 'pending', holder: $this->agent)));
        $this->assertSame('Back Lina Sara Pending customer Customer · ', $above($this->talk($this->number, name: 'Lina', status: 'pending', holder: $this->colleague)));

        $resolved = $this->talk($this->number, name: 'Lina', status: 'resolved', holder: $this->colleague);
        $this->changeRow('conversations', $resolved['conversation'], ['resolved_at' => $this->ago(3_600)]);
        foreach ([[$this->agent, 9_000], [$this->colleague, 3_600]] as [$by, $ago]) {
            $this->writeRow('conversation_events', ['tenant_id' => $resolved['tenant'], 'conversation_id' => $resolved['conversation'], 'kind' => 'status_changed', 'actor_kind' => 'user',
                'actor_user_id' => $by->id, 'payload' => ['from' => 'open', 'to' => 'resolved'], 'occurred_at' => $this->ago($ago)]);
        }
        $this->assertSame('Back Lina Resolved by Sara, 10 January 2027 14:00 Customer · Resolved', $above($resolved), 'In the organisation\'s own time.');
    }

    /** K1, FR-1615, FR-1616. */
    public function test_the_customer(): void
    {
        $talk = $this->talk($this->number, 900, 'Lina');
        $this->changeRow('contacts', $talk['contact'], ['created_at' => '2026-12-31 22:30:00+00']);
        $about = $this->customer($this->open($talk));
        foreach (['Lina', 'WhatsApp gave no number', 'Wrote to: Front desk', 'Customer since 1 January 2027'] as $part) {
            $this->assertStringContainsString($part, $about);
        }
        foreach (['Earlier conversations', 'stopped', 'Another customer', 'Labels'] as $part) {
            $this->assertStringNotContainsString($part, $about);
        }

        $this->phone($talk, '966500000001', former: true);
        $this->assertStringContainsString('WhatsApp gave no number', $this->customer($this->open($talk)), 'One that is not theirs any more is none.');
        $this->phone($talk, '966500000002');
        $this->labelled($talk, $this->agent, 'Urgent', 'red');
        $former = $this->writeRow('conversations', ['tenant_id' => $talk['tenant'], 'thread_id' => $talk['thread'], 'opened_at' => $this->ago(5), 'status' => 'resolved', 'resolved_at' => $this->ago(5)]);
        $page = $this->open($former['id']);
        $about = $this->customer($page);
        $this->assertStringContainsString('+966500000002', $about);
        $this->assertStringNotContainsString('966500000001', $about);
        $this->assertStringContainsString('Earlier conversations: 1', $about);
        $this->assertSame('+966500000002', self::document($page)->querySelector('[data-about] [data-copy]')->getAttribute('data-copy'));
        $this->assertStringContainsString('Urgent', $this->customer($this->open($talk)));
    }

    /** K1, FR-1643: the one definition of 023, with who said it and when, for every number of the organisation. */
    public function test_what_the_customer_stopped(): void
    {
        $talk = $this->talk($this->number, 9_000);
        $stops = fn (): array => array_map(fn (Element $stop): string => self::words($stop->textContent), iterator_to_array(self::document($this->open($talk))->querySelectorAll('[data-stop]')));
        $this->assertSame([], $stops());
        $this->said($talk, 'opt_in', ago: 8_000);
        $this->assertSame([], $stops(), 'An agreement is no stop.');
        $this->said($talk, ago: 3_600);
        $this->assertSame(['Offers stopped 10 January 2027 14:00, written by the customer'], $stops());
        foreach (['service', 'utility', 'marketing'] as $purpose) {
            $this->said($talk, 'opt_out', $purpose, $this->colleague, 60);
        }
        $this->assertSame(['Everything stopped 10 January 2027 14:59, recorded by Sara'], $stops());
        $this->said($talk, 'opt_in', 'service', ago: 30);
        $this->assertSame(['Offers stopped 10 January 2027 14:59, recorded by Sara'], $stops());
        $this->said($talk, 'cleared', 'marketing', $this->colleague, 20);
        $this->assertSame([], $stops());

        // The same person on another number: the stop is the person's.
        $elsewhere = $this->number($this->manager, $this->tenant, $this->number->account, 'Another number');
        $there = $this->talk($elsewhere, 900);
        $this->phone($talk, '966500000003');
        $this->phone($there, '966500000003');
        $this->said($there, ago: 10);
        $this->assertSame(['Offers stopped 10 January 2027 14:59, written by the customer'], $stops());
        $this->assertStringNotContainsString('Another customer', $this->customer($this->open($talk)), 'One person with two numbers of ours is not two customers.');
    }

    /** K2, EC-12. */
    public function test_another_customer_had_the_same_number(): void
    {
        $former = $this->talk($this->number, 9_000, 'Old owner', 'resolved');
        $latest = $this->writeRow('conversations', ['tenant_id' => $former['tenant'], 'thread_id' => $former['thread'], 'opened_at' => $this->ago(5_000)])['id'];
        $this->phone($former, '966500000004', former: true);
        $talk = $this->talk($this->number, 900, 'New owner');
        $this->phone($talk, '966500000004');

        $page = $this->open($talk)->assertSee('Another customer had the same phone number. It may be a different person.');
        $link = self::document($page)->querySelector('[data-twin]');
        $this->assertSame('Old owner', self::words($link->textContent));
        parse_str((string) parse_url($link->getAttribute('href'), PHP_URL_QUERY), $query);
        $this->assertSame(['conversation' => (string) $latest], $query);
    }

    /** P3, FR-1651: neither an address nor a forged call reaches another organisation's conversation. */
    public function test_another_organisations_conversation(): void
    {
        $other = $this->tenant();
        $boss = $this->managerOf($other);
        $theirs = $this->talk($this->number($boss, $other, $this->connectedAccount($boss, $other, $this->app_($other, $boss)), 'Foreign number'), name: 'Foreign customer', text: 'Foreign words');
        $this->phone($theirs, '966500000005', former: true);
        foreach ([$theirs['conversation'], 2_000_000_000] as $id) {
            $page = $this->open($id)->assertSee('This conversation is not here.')->assertDontSee('Foreign')->call('showEarlier')->assertDontSee('Foreign');
            $this->assertSame([], self::items($page));
            $this->assertSame('', (string) self::document($page)->querySelector('[data-part]')->getAttribute('data-last'));
        }
        // A phone number that both have joins nothing.
        $own = $this->talk($this->number);
        $this->phone($own, '966500000005');
        $this->open($own)->assertDontSee('Foreign')->assertDontSee('Another customer');

        $page = $this->open($own);
        $this->expectException(CannotUpdateLockedPropertyException::class);
        $page->set('conversation', $theirs['conversation']);
    }

    /** P4, F183: the panel asks a part only whether somebody is signed in. So the part asks for the rest itself, at every call. */
    public function test_each_call_asks_for_the_permission_again(): void
    {
        $talk = $this->talk($this->number, holder: $this->agent, text: 'Private words');
        $this->actingAs($this->agent);
        $snapshot = $this->snapshotAt("/admin/{$this->tenant->slug}/inbox?conversation={$talk['conversation']}", InboxConversation::class);
        $this->updateWith($snapshot, 'showEarlier')->assertOk()->assertSee('Private words');
        $this->updateWith($snapshot, '$refresh')->assertOk();

        $this->nextRequest();
        app(FeatureService::class)->switchOrganisation($this->superAdmin(), $this->tenant, 'inbox', false);
        $this->nextRequest();
        $this->actingAs($this->agent);
        $this->updateWith($snapshot, 'showEarlier')->assertForbidden()->assertDontSee('Private words');

        $this->nextRequest();
        app(FeatureService::class)->switchOrganisation($this->superAdmin(), $this->tenant, 'inbox', true);
        $this->nextRequest();
        $this->actingAs($this->agent);
        $this->updateWith($snapshot, 'showEarlier')->assertOk();
        DB::table('tenant_memberships')->where('tenant_id', $this->tenant->id)->where('user_id', $this->agent->id)->update(['status' => 'ended', 'ended_at' => now()]);
        $this->nextRequest();
        $this->actingAs($this->agent->fresh());
        $status = $this->updateWith($snapshot, '$refresh')->assertDontSee('Private words')->getStatusCode();
        $this->assertContains($status, [403, 404]);
    }

    /** News J3: the mark is read before the messages, and only by the first drawing. */
    public function test_the_mark_is_read_before_the_messages(): void
    {
        $talk = $this->talk($this->number);
        DB::flushQueryLog();
        DB::enableQueryLog();
        $page = $this->open($talk);
        $first = array_column(DB::getQueryLog(), 'query');
        $this->assertMatchesRegularExpression('/^[0-9a-f]{32}$/', self::document($page)->querySelector('[data-part]')->getAttribute('data-mark'));
        DB::flushQueryLog();
        $page->call('$refresh');
        $later = array_column(DB::getQueryLog(), 'query');
        DB::disableQueryLog();
        $place = fn (string $part): int => array_key_first(array_filter($first, fn (string $query): bool => str_contains($query, $part))) ?? $this->fail("No question with {$part}.");
        $this->assertLessThan($place('conversation_timeline'), $place('inbox_pulse('));
        $this->assertSame([], array_filter($later, fn (string $query): bool => str_contains($query, 'inbox_pulse(')));
    }

    /** T1726, P5: a fixed number of questions, whatever stands in the conversation. */
    public function test_many_messages_cost_the_same(): void
    {
        $cost = function (int $times): int {
            $talk = $this->talk($this->number, 9_000, holder: $this->agent);
            $template = $this->messageTemplate($this->number, ['name' => "visit_{$times}"]);
            for ($n = 1; $n <= $times; $n++) {
                $person = $this->agent("Person {$times} {$n}");
                $reply = $this->replied($talk, $person, ago: 800 - $n);
                $this->replied($talk, null, ago: 700 - $n, more: ['kind' => 'template', 'body' => null, 'message_template_id' => $template->id, 'template_params' => ['body' => ['a', 'b']]]);
                $sent = DB::table('messages')->where('outbound_message_id', $reply)->value('id');
                $this->wrote($talk, 'Answer', 600 - $n, more: ['reply_to_message_id' => $sent]);
                $this->wrote($talk, kind: 'reaction', ago: 500 - $n, more: ['text' => '👍', 'reply_to_message_id' => $sent]);
                $this->sentFile($talk, 'document', 'application/pdf', fileName: 'a.pdf');
                $this->noted($talk, $person);
                $this->labelled($talk, $person, "Label {$times} {$n}");
                $this->writeRow('conversation_events', ['tenant_id' => $talk['tenant'], 'conversation_id' => $talk['conversation'], 'kind' => 'assigned', 'actor_kind' => 'user',
                    'actor_user_id' => $person->id, 'payload' => ['from' => null, 'to' => $person->id], 'occurred_at' => $this->ago(400 - $n)]);
            }
            DB::flushQueryLog();
            DB::enableQueryLog();
            $this->open($talk);
            $count = count(DB::getQueryLog());
            DB::disableQueryLog();

            return $count;
        };
        $this->assertSame($cost(1), $cost(8));
    }

    /** P3, D-CM-94: the page holds the part, and the address names the conversation. */
    public function test_the_page_holds_the_conversation(): void
    {
        $one = $this->talk($this->number, name: 'One', text: 'Words of one');
        $two = $this->talk($this->number, name: 'Two', text: 'Words of two');
        $this->nextRequest();
        $this->openPanel($this->agent, $this->tenant);
        $this->inOrganisation($this->tenant);
        $page = Livewire::withQueryParams(['tab' => 'all', 'conversation' => (string) $one['conversation']])->test(Inbox::class)->assertOk();
        $shown = fn (): array => [self::document($page)->querySelector('[data-inbox]')->getAttribute('data-conversation'), self::words(self::document($page)->querySelector('[data-part] h2')?->textContent)];
        $this->assertSame([(string) $one['conversation'], 'One'], $shown());
        $page->set('conversation', (string) $two['conversation']);
        $this->assertSame([(string) $two['conversation'], 'Two'], $shown());
        $page->set('conversation', null)->assertSee('Choose a conversation.');
        $this->assertNull(self::document($page)->querySelector('[data-part]'));
    }

    /** FR-1655, M4. */
    public function test_in_arabic(): void
    {
        $talk = $this->talk($this->number, 900, 'Lina', holder: $this->colleague);
        $this->labelled($talk, $this->agent);
        $this->noted($talk, $this->colleague);
        $this->said($talk, ago: 3_600);
        $this->writeRow('conversation_events', ['tenant_id' => $talk['tenant'], 'conversation_id' => $talk['conversation'], 'kind' => 'assigned', 'actor_kind' => 'user',
            'actor_user_id' => $this->colleague->id, 'payload' => ['from' => null, 'to' => $this->colleague->id], 'occurred_at' => $this->ago(400)]);
        app()->setLocale('ar');
        $page = $this->open($talk);
        $words = self::words(self::document($page)->body->textContent);
        foreach (['Sara استلم المحادثة', 'ملاحظة · يراها فريقك فقط', 'العروض متوقفة', '10 يناير 2027 14:00، كتبه العميل', 'كتب إلى: Front desk', 'لم يعطِ واتساب رقماً', 'عميل منذ', 'العميل'] as $sentence) {
            $this->assertStringContainsString($sentence, $words);
        }
    }
}
