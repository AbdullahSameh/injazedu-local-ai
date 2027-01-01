<?php

namespace Tests\Feature;

use App\Filament\Pages\Inbox;
use App\Models\ChannelNumber;
use App\Models\Tenant;
use App\Models\TenantMembership;
use App\Models\User;
use App\Services\FeatureService;
use App\Support\InitialsAvatar;
use Dom\HTMLDocument;
use Filament\Navigation\NavigationManager;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Carbon;
use Illuminate\Support\Facades\DB;
use Livewire\Features\SupportLockedProperties\CannotUpdateLockedPropertyException;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsInbox;
use Tests\Support\LivewireRequests;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * CM-M3 T1721 (FR-1601…FR-1605, SC-1613; specs/024 contracts/inbox-page.md P1–P3, P5, F1–F5, F7): who opens the inbox, which conversations
 * stand in it, in which order, and what a row says.
 */
class InboxListTest extends TestCase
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
        $this->tenant = $this->tenant('leakage-two');
        app(FeatureService::class)->switchOrganisation($this->superAdmin(), $this->tenant, 'inbox', true);
        $this->manager = $this->managerOf($this->tenant);
        $this->agent = $this->agent('Omar');
        $this->colleague = $this->agent('Sara');
        $this->number = $this->number($this->manager, $this->tenant, $this->connectedAccount($this->manager, $this->tenant, $this->app_($this->tenant, $this->manager)));
    }

    private function agent(string $name): User
    {
        $user = User::factory()->create(['name' => $name]);
        $this->addMember($this->tenant, $user);

        return $user;
    }

    /** @param array<string, mixed> $address */
    private function inbox(array $address = [], ?User $as = null): Testable
    {
        $this->nextRequest();
        $this->openPanel($as ?? $this->agent, $this->tenant);
        $this->inOrganisation($this->tenant);

        return Livewire::withQueryParams($address)->test(Inbox::class)->assertOk();
    }

    private function document(Testable $page): HTMLDocument
    {
        return HTMLDocument::createFromString($page->html(), LIBXML_NOERROR);
    }

    private static function words(string $text): string
    {
        return trim(preg_replace('/\s+/u', ' ', str_replace(["\u{2068}", "\u{2069}"], '', $text)));
    }

    /** @return array<int, string> each row's words, by the conversation, in the order of the page */
    private function rows(Testable $page): array
    {
        $rows = [];
        foreach ($this->document($page)->querySelectorAll('[data-row]') as $row) {
            $rows[(int) $row->getAttribute('data-row')] = self::words($row->textContent);
        }

        return $rows;
    }

    private function row(Testable $page, array $talk): string
    {
        return $this->rows($page)[$talk['conversation']] ?? $this->fail('The conversation is not in the list.');
    }

    /** @return array<string, int> the tabs with their numbers */
    private function tabs(Testable $page): array
    {
        $tabs = [];
        foreach ($this->document($page)->querySelectorAll('[data-tab]') as $tab) {
            $this->assertSame(1, preg_match('/^(.+) (\d+)$/u', self::words($tab->textContent), $found), $tab->textContent);
            $tabs[$found[1]] = (int) $found[2];
        }

        return $tabs;
    }

    /** P1, P2. */
    public function test_who_may_open_it(): void
    {
        $address = "/admin/{$this->tenant->slug}/inbox";
        $opens = function (User $person, bool $may) use ($address): void {
            $this->actingAs($person);
            $this->get($address)->assertStatus($may ? 200 : 403);
            $this->app->forgetInstance(NavigationManager::class); // In a browser each page builds its menu anew.
            $home = $this->get("/admin/{$this->tenant->slug}")->assertOk();
            $may ? $home->assertSee($address) : $home->assertDontSee($address);
        };
        $opens($this->agent, true);
        $opens($this->signInWith(['inbox.reply', 'inbox.manage'], $this->tenant), false);

        $this->actingAs($this->agent);
        $snapshot = $this->snapshotAt($address, Inbox::class);
        app(FeatureService::class)->switchOrganisation($this->superAdmin(), $this->tenant, 'inbox', false);
        $opens($this->agent, false);
        $this->updateWith($snapshot, 'showMore')->assertForbidden();
    }

    /** F3, for open conversations. */
    public function test_who_waits_longest_is_first_and_then_who_wrote_last(): void
    {
        $answered = $this->talk($this->number, ago: 9_000, name: 'Answered');
        $this->replied($answered, $this->agent, ago: 400);
        $laterAnswered = $this->talk($this->number, ago: 8_000, name: 'Answered later');
        $this->replied($laterAnswered, $this->agent, ago: 300);
        $short = $this->talk($this->number, ago: 100, name: 'Short');
        $long = $this->talk($this->number, ago: 5_000, name: 'Long');
        $this->wrote($long, ago: 10);
        $refused = $this->talk($this->number, ago: 3_000, name: 'Refused');
        $this->replied($refused, $this->agent, 'rejected', ago: 200);

        $page = $this->inbox(['tab' => 'all']);
        $this->assertSame(array_column([$long, $refused, $short, $laterAnswered, $answered], 'conversation'), array_keys($this->rows($page)));
        $this->assertStringContainsString('answered', $this->row($page, $answered));

        // The clock runs in the browser, from the time that the database gave (N4).
        $waits = [];
        foreach ($this->document($page)->querySelectorAll('[data-row] time[data-waits]') as $time) {
            $waits[] = (int) round(Carbon::parse($time->getAttribute('datetime'))->diffInSeconds(now()));
            $this->assertSame('waits :time', $time->getAttribute('data-waits'));
        }
        $this->assertEqualsWithDelta([5_000, 3_000, 100], $waits, 20);
    }

    /** F3, for the other two states, and F2. */
    public function test_pending_and_resolved_ones(): void
    {
        $open = $this->talk($this->number);
        $quiet = $this->talk($this->number, ago: 900, status: 'pending');
        $recent = $this->talk($this->number, ago: 5_000, status: 'pending');
        $this->replied($recent, $this->agent, ago: 100);
        $resolved = $this->talk($this->number, ago: 50, status: 'resolved');
        $this->changeRow('conversations', $resolved['conversation'], ['resolved_at' => $this->ago(40)]);
        $laterResolved = $this->talk($this->number, ago: 9_000, status: 'resolved');
        $this->changeRow('conversations', $laterResolved['conversation'], ['resolved_at' => $this->ago(20)]);

        $rows = fn (string $state): array => array_keys($this->rows($this->inbox(['tab' => 'all', 'state' => $state])));
        $this->assertSame([$open['conversation']], $rows('open'));
        $this->assertSame([$recent['conversation'], $quiet['conversation']], $rows('pending'));
        $this->assertSame([$laterResolved['conversation'], $resolved['conversation']], $rows('resolved'));
        foreach (['pending', 'resolved'] as $state) {
            $page = $this->inbox(['tab' => 'all', 'state' => $state])->assertDontSeeHtml('data-waits');
            $this->assertStringNotContainsString('answered', implode($this->rows($page)));
        }

        $page = $this->inbox(['tab' => 'all'])->set('state', 'pending');
        $this->assertCount(2, $this->rows($page));
    }

    /** F1. Who left, or may no longer reply, has none (H2). */
    public function test_the_tabs_and_their_numbers(): void
    {
        $mine = $this->talk($this->number, holder: $this->agent);
        $theirs = $this->talk($this->number, holder: $this->colleague);
        $gone = $this->agent('Gone');
        $left = $this->talk($this->number, ago: 70, holder: $gone);
        $free = $this->talk($this->number, ago: 50);
        $this->talk($this->number, status: 'resolved', holder: $this->agent);
        TenantMembership::withoutEvents(fn () => TenantMembership::query()->withoutGlobalScopes()->where('user_id', $gone->id)->sole()
            ->forceFill(['status' => 'ended', 'ended_at' => now()])->saveOrFail());

        $page = $this->inbox();
        $this->assertSame(['Mine' => 1, 'Unassigned' => 2, 'All' => 4], $this->tabs($page));
        $this->assertSame([$mine['conversation']], array_keys($this->rows($page)), 'An agent begins with their own.');
        $this->assertSame([$left['conversation'], $free['conversation']], array_keys($this->rows($page->set('tab', 'unassigned'))));
        $this->assertCount(4, $this->rows($page->set('tab', 'all')));
        $this->assertSame(['Mine' => 0, 'Unassigned' => 1, 'All' => 1], $this->tabs($page->set('state', 'resolved')));

        // Whoever may assign begins with everybody's.
        $page = $this->inbox(as: $this->manager);
        $this->assertCount(4, $this->rows($page));
        $this->assertStringContainsString('Sara', $this->row($page, $theirs));
        $this->assertStringContainsString('Nobody', $this->row($page, $left));
        $this->assertStringNotContainsString('Gone', $this->row($page, $left));

        // Who has it stands in the tab All only.
        $this->assertStringNotContainsString('Omar', $this->row($this->inbox(['tab' => 'mine']), $mine));
    }

    /** F2. */
    public function test_the_filters(): void
    {
        $one = $this->talk($this->number, name: 'One');
        $page = $this->inbox(['tab' => 'all'])->assertDontSeeHtml('wire:model.live="number"')->assertDontSee('Support');
        $this->assertStringNotContainsString('Support', $this->row($page, $one));

        $second = $this->number($this->manager, $this->tenant, $this->number->account, 'Sales');
        $this->inOrganisation($this->tenant);
        $two = $this->talk($second, ago: 50, name: 'Two');
        $label = $this->labelled($two, $this->agent, 'Urgent', 'red');
        $archived = $this->labelled($one, $this->agent, 'Former', 'gray');
        $this->changeRow('labels', $archived, ['archived_at' => $this->ago(0)]);

        $page = $this->inbox(['tab' => 'all'])->assertSeeHtml('wire:model.live="number"');
        $this->assertStringContainsString('Support', $this->row($page, $one));
        $this->assertStringContainsString('Sales', $this->row($page, $two));
        $this->assertStringContainsString('Urgent', $this->row($page, $two));
        $this->assertStringContainsString('Former', $this->row($page, $one), 'A conversation keeps an archived label.');
        $options = fn (Testable $page): array => array_map(fn ($option): string => self::words($option->textContent),
            iterator_to_array($this->document($page)->querySelectorAll('select[wire\:model\.live="label"] option')));
        $this->assertSame(['All labels', 'Urgent'], $options($page));

        foreach ([['label' => $label], ['number' => $second->id], ['label' => $label, 'number' => $second->id]] as $filter) {
            $page = $this->inbox(['tab' => 'all'] + $filter);
            $this->assertSame([$two['conversation']], array_keys($this->rows($page)));
            $this->assertSame(['Mine' => 0, 'Unassigned' => 1, 'All' => 1], $this->tabs($page), 'A number is what its tab shows.');
        }
        $this->assertSame([], $this->rows($this->inbox(['tab' => 'all', 'label' => $label, 'number' => $this->number->id])));
        // One that was in the address when somebody archived it stays chosen.
        $page = $this->inbox(['tab' => 'all', 'label' => $archived]);
        $this->assertSame([$one['conversation']], array_keys($this->rows($page)));
        $this->assertSame(['All labels', 'Former', 'Urgent'], $options($page));
    }

    /** FR-1651, P3. */
    public function test_another_organisation_is_not_in_it(): void
    {
        $own = $this->talk($this->number);
        $other = $this->tenant();
        $boss = $this->managerOf($other);
        $theirNumber = $this->number($boss, $other, $this->connectedAccount($boss, $other, $this->app_($other, $boss)), 'Foreign number');
        $theirs = $this->talk($theirNumber, name: 'Foreign customer');
        $label = $this->labelled($theirs, $boss, 'Foreign label');

        // Neither by the list nor by a forged number: those of the filters are as if they were not there.
        foreach ([[], ['label' => $label], ['number' => $theirNumber->id], ['conversation' => $theirs['conversation']]] as $address) {
            $page = $this->inbox(['tab' => 'all'] + $address)->assertDontSee('Foreign');
            $this->assertSame([$own['conversation']], array_keys($this->rows($page)));
            $this->assertSame(['Mine' => 0, 'Unassigned' => 1, 'All' => 1], $this->tabs($page), 'Nor does a number tell of them.');
        }
        foreach ([$theirs['conversation'], '2000000000', '99999999999999999999', '0', '-1', 'abc', '1e3', '8 OR 1=1'] as $conversation) {
            $this->inbox(['conversation' => $conversation])->assertSee('This conversation is not here.');
        }
        $this->inbox()->assertSee('Choose a conversation.')->assertDontSee('This conversation is not here.');
    }

    public function test_an_address_that_nobody_wrote_by_hand(): void
    {
        $own = $this->talk($this->number, holder: $this->agent);
        foreach ([
            ['tab' => 'x', 'state' => 'x', 'label' => 'x', 'number' => 'x'], ['tab' => ['all'], 'state' => ['open'], 'label' => ['1'], 'number' => ['a' => 'b'], 'conversation' => ['1']],
            ['tab' => '', 'state' => '', 'label' => '', 'number' => '', 'conversation' => ''], ['tab' => 'null', 'state' => 'true', 'label' => '99999999999999999999'],
        ] as $address) {
            $this->assertSame([$own['conversation']], array_keys($this->rows($this->inbox($address))));
        }
    }

    /** P3: a conversation has its own address. */
    public function test_a_conversation_is_chosen(): void
    {
        $one = $this->talk($this->number, name: 'One');
        $two = $this->talk($this->number, ago: 50, name: 'Two');
        $page = $this->inbox(['tab' => 'all', 'conversation' => $two['conversation']]);
        $current = fn (Testable $page): array => array_map(fn ($row): string => $row->getAttribute('data-row'),
            iterator_to_array($this->document($page)->querySelectorAll('[data-row][aria-current="true"]')));
        $this->assertSame([(string) $two['conversation']], $current($page));
        $this->assertSame([(string) $one['conversation']], $current($page->set('conversation', (string) $one['conversation'])));

        $address = $this->document($page)->querySelector("[data-row=\"{$two['conversation']}\"]")->getAttribute('href');
        parse_str((string) parse_url($address, PHP_URL_QUERY), $query);
        $this->assertSame(['tab' => 'all', 'conversation' => (string) $two['conversation']], $query);

        // It need not stand in the list that is shown.
        $resolved = $this->talk($this->number, name: 'Former', status: 'resolved');
        $this->inbox(['conversation' => $resolved['conversation']])->assertSee('Former')->assertDontSee('Choose a conversation.');
    }

    /** F4: before a reply stands who wrote it, and a file has its kind. */
    public function test_the_last_message_in_one_line(): void
    {
        $line = function (\Closure $last, ?User $as = null): string {
            $talk = $this->talk($this->number, ago: 9_000, name: 'N', text: 'First words');
            $last($talk);
            $page = $this->inbox(['tab' => 'all'], $as);

            return self::words($this->document($page)->querySelector("[data-row=\"{$talk['conversation']}\"] [data-line]")->textContent);
        };
        $wrote = fn (string $kind, ?string $text = null, array $more = []) => fn (array $talk) => $this->wrote($talk, kind: $kind, more: ['text' => $text] + $more);
        $replied = fn (?User $by, array $more = [], string $state = 'accepted') => fn (array $talk) => $this->replied($talk, $by, $state, more: $more);

        $this->assertSame('First words', $line(fn () => null));
        $this->assertSame('Two lines in one', $line($wrote('text', "Two lines\n\n  in\tone\u{202E}")));
        $this->assertSame('<b>bold</b> & more', $line($wrote('text', '<b>bold</b> & more')));
        $this->assertSame('First words', $line($wrote('reaction', '👍')), 'A reaction is no message (FR-1607).');
        foreach (['image' => 'Picture', 'audio' => 'Voice message or audio', 'video' => 'Video', 'document' => 'Document', 'sticker' => 'Sticker'] as $kind => $word) {
            $this->assertSame($word, $line($wrote($kind)));
        }
        $this->assertSame('With a caption', $line($wrote('image', 'With a caption')));
        $this->assertSame('Place', $line($wrote('location', "Office\n24.7, 46.6")));
        $this->assertSame('Contact card', $line($wrote('contacts', 'Somebody +966500000009')));
        $this->assertSame('Pressed: Yes', $line($wrote('button', 'Yes')));
        $this->assertSame('This kind of message cannot be shown.', $line($wrote('unsupported', null, ['unsupported_type' => 'order'])));
        $this->assertSame('The customer edited a message. WhatsApp does not send us the new text.', $line($wrote('unsupported', null, ['unsupported_type' => 'edit'])));

        $this->assertSame('You: Planted reply', $line($replied($this->agent)));
        $this->assertSame('Sara: Planted reply', $line($replied($this->colleague)));
        $this->assertSame('Omar: Planted reply', $line($replied($this->agent), $this->manager));
        $this->assertSame('Platform: Planted reply', $line($replied($this->superAdmin())));
        $this->assertSame('Automatic message: Planted reply', $line($replied(null)));
        $file = fn (string $type, ?string $caption = null): array => ['kind' => 'media', 'body' => $caption, 'media_storage_key' => 'planted', 'media_mime_type' => $type];
        $this->assertSame('You: Picture', $line($replied($this->agent, $file('image/png'))));
        $this->assertSame('You: Document', $line($replied($this->agent, $file('application/pdf'))));
        $this->assertSame('You: See this', $line($replied($this->agent, $file('application/pdf', 'See this'))));
        $template = $this->messageTemplate($this->number);
        $this->assertSame('You: Template course_start', $line($replied($this->agent, [
            'kind' => 'template', 'body' => null, 'message_template_id' => $template->id, 'template_params' => ['1' => 'a', '2' => 'b'],
        ])));
        // What was cancelled never left, and says nothing.
        $this->assertSame('First words', $line($replied($this->agent, state: 'cancelled')));
        // A customer's message after a reply is the last one again.
        $this->assertSame('And then', $line(function (array $talk): void {
            $this->replied($talk, $this->agent, ago: 60);
            $this->wrote($talk, 'And then', ago: 30);
        }));
    }

    /** F4: a sign for what somebody has to look at, and none for what went well. */
    public function test_the_sign_of_the_last_reply(): void
    {
        $signs = [];
        $cases = [
            'refused' => [['rejected']], 'blocked' => [['blocked']], 'failed' => [['accepted', 'failed']], 'unknown' => [['unknown']],
            'held' => [['queued', 'none', ['waiting_rule' => 'THROUGHPUT', 'waiting_since' => $this->ago(5)]]], 'on its way' => [['queued']], 'being sent' => [['sending']],
            'sent' => [['accepted']], 'read' => [['accepted', 'read']], 'cancelled' => [['cancelled']],
            'refused and then sent' => [['rejected'], ['accepted', 'delivered']], 'refused, and the next cancelled' => [['rejected'], ['cancelled']],
        ];
        foreach ($cases as $name => $replies) {
            $talk = $this->talk($this->number, ago: 9_000, holder: $this->agent);
            foreach ($replies as $place => $reply) {
                $this->replied($talk, $this->agent, $reply[0], $reply[1] ?? 'none', ago: 60 - $place, more: $reply[2] ?? []);
            }
            $signs[$name] = $talk['conversation'];
        }
        $talk = $this->talk($this->number, ago: 9_000, holder: $this->agent);
        $this->replied($talk, null, 'rejected');
        $signs["the system's own"] = $talk['conversation'];

        $document = $this->document($this->inbox());
        $seen = array_map(fn (int $id): ?string => ($sign = $document->querySelector("[data-row=\"{$id}\"] [data-sign]")) === null ? null : self::words($sign->textContent), $signs);
        $this->assertSame([
            'refused' => 'Refused', 'blocked' => 'Refused', 'failed' => 'Refused', 'unknown' => 'Not confirmed', 'held' => 'Waiting to be sent',
            'refused, and the next cancelled' => 'Refused',
        ], array_intersect_key(array_filter($seen), $cases));
        $this->assertNull($seen["the system's own"]);
    }

    /** F5. */
    public function test_the_name(): void
    {
        $name = function (?string $profile, array $phones = []): string {
            $talk = $this->talk($this->number, name: $profile);
            foreach ($phones as $digits => $former) {
                $this->phone($talk, (string) $digits, $former);
            }
            $page = $this->inbox(['tab' => 'all']);

            return str_replace((string) $talk['contact'], 'ID', trim($this->document($page)->querySelector("[data-row=\"{$talk['conversation']}\"] [data-name]")->textContent));
        };
        $this->assertSame('أحمد Ali', $name('أحمد Ali'));
        $this->assertSame('<script>alert(1)</script>', $name('<script>alert(1)</script>'));
        $this->assertSame('In one line', $name("  In\none\r\n\u{0007}line\u{2028} "));
        $this->assertSame('moc.elpmaxe', $name("\u{202E}moc\u{200B}.elp\u{2066}maxe\u{FEFF}"), 'Letters that turn the direction are gone.');
        $this->assertSame(str_repeat('ع', 59).'…', $name(str_repeat('ع', 200)));
        $this->assertSame(str_repeat('a', 60), $name(str_repeat('a', 60)));
        foreach ([null, '', "\u{200B}\u{200F}", "\u{3164}\u{2800}", "\u{00A0}"] as $place => $empty) {
            $this->assertSame("+96650000000{$place}", $name($empty, ["96650000000{$place}" => false]));
            $this->assertSame('Customer ID', $name($empty));
        }
        $this->assertSame('Customer ID', $name(null, ['966500000010' => true]), 'A former number may be somebody else’s.');
    }

    /** FR-1607. */
    public function test_the_mark_for_new(): void
    {
        $talk = $this->talk($this->number);
        $resolved = $this->talk($this->number, status: 'resolved');
        $this->assertStringContainsString('New message', $this->row($this->inbox(['tab' => 'all']), $talk));
        DB::select('SELECT mark_conversation_read(?, ?, ?, ?)', [$this->tenant->id, $talk['conversation'], $this->agent->id, $talk['message']]);
        $this->assertStringNotContainsString('New message', $this->row($this->inbox(['tab' => 'all']), $talk));
        $this->assertStringContainsString('New message', $this->row($this->inbox(['tab' => 'all'], $this->colleague), $talk), 'Each person has their own.');
        $this->assertStringNotContainsString('New message', $this->row($this->inbox(['tab' => 'all', 'state' => 'resolved'], $this->colleague), $resolved));
    }

    /** F7, W1. */
    public function test_when_nothing_is_there(): void
    {
        $this->inbox()->assertSee('When a customer writes to one of your numbers, the conversation appears here.')->assertDontSee('Nothing waits here.');
        $this->talk($this->number);
        $this->inbox(['tab' => 'mine'])->assertSee('Nothing waits here.')->assertDontSee('When a customer writes');
        $this->inbox(['tab' => 'all'])->assertDontSee('Nothing waits here.');
    }

    public function test_without_a_number(): void
    {
        $this->changeRow('channel_accounts', $this->number->id, ['status' => 'disconnected']);
        $this->inbox()->assertSee('No number is connected yet.')->assertDontSee('When a customer writes');
    }

    /** F3: 30, then "Show more". SC-1613, P5: the same number of questions. */
    public function test_ten_and_a_thousand_cost_the_same(): void
    {
        $questions = function (int $expected, int $all): int {
            $this->nextRequest();
            $this->openPanel($this->agent, $this->tenant);
            $this->inOrganisation($this->tenant);
            DB::flushQueryLog();
            DB::enableQueryLog();
            $page = Livewire::withQueryParams(['tab' => 'all'])->test(Inbox::class);
            $count = count(DB::getQueryLog());
            DB::disableQueryLog();
            $this->assertCount($expected, $this->rows($page));
            $this->assertSame($all, $this->tabs($page)['All']);

            return $count;
        };
        $this->manyTalks($this->number, 10, $this->colleague);
        $few = $questions(10, 10);
        $this->manyTalks($this->number, 990, $this->colleague);
        $this->assertSame($few, $questions(30, 1_000));

        $page = $this->inbox(['tab' => 'all'])->assertSee('Show more')->call('showMore');
        $this->assertCount(60, $this->rows($page));
        $this->assertCount(60, array_unique(array_keys($this->rows($page))));
        $this->assertCount(30, $this->rows($page->set('state', 'open')->set('tab', 'all')->set('tab', 'unassigned')->set('tab', 'all')), 'Another list begins at its top.');
    }

    /** The browser cannot ask for a thousand rows at once. */
    public function test_how_many_rows_is_not_the_browsers_to_say(): void
    {
        $page = $this->inbox();
        $this->expectException(CannotUpdateLockedPropertyException::class);
        $page->set('shown', 1_000);
    }

    /** News J3: a message that comes between the two is then new to the browser. The other way round it would be missed until the next one. */
    public function test_the_marks_are_read_before_the_rows(): void
    {
        $this->talk($this->number, holder: $this->agent);
        DB::flushQueryLog();
        DB::enableQueryLog();
        $page = $this->inbox();
        $first = array_column(DB::getQueryLog(), 'query');
        DB::flushQueryLog();
        $page->call('$refresh');
        $later = array_column(DB::getQueryLog(), 'query');
        DB::disableQueryLog();

        $place = fn (string $part): int => array_key_first(array_filter($first, fn (string $query): bool => str_contains($query, $part))) ?? $this->fail("No question with {$part}.");
        $this->assertLessThan($place('FROM conversations c'), $place('inbox_pulse('));
        $this->assertSame([], array_filter($later, fn (string $query): bool => str_contains($query, 'inbox_pulse(')), 'Later the browser has them from its own question.');
    }

    public function test_show_more_ends(): void
    {
        $this->manyTalks($this->number, 31);
        $page = $this->inbox(['tab' => 'all'])->assertSee('Show more')->call('showMore')->assertDontSee('Show more');
        $this->assertCount(31, $this->rows($page));
    }

    /** N1, SC-1611: nothing on the page is fetched from another server. Filament's own picture of a person's initials was (F196). */
    public function test_the_page_asks_no_other_server(): void
    {
        $this->talk($this->number, text: 'https://example.com/picture.png <img src="https://example.com/a.png">');
        $this->agent->update(['name' => '[Night] <b>omar</b> & سارة']);
        $html = $this->actingAs($this->agent)->get("/admin/{$this->tenant->slug}/inbox?tab=all")->assertOk()->getContent();
        $document = HTMLDocument::createFromString($html, LIBXML_NOERROR);
        $addresses = [];
        foreach ($document->querySelectorAll('[src], link[href], [srcset], [poster], [style*="url("]') as $element) {
            $addresses[] = $element->getAttribute('src') ?? $element->getAttribute('href') ?? $element->getAttribute('srcset') ?? $element->getAttribute('poster') ?? $element->getAttribute('style');
        }
        $this->assertGreaterThan(5, count($addresses));
        $own = '~^(?:'.preg_quote(url('/'), '~').'/|/(?!/)|data:)~';
        $this->assertSame([], array_values(array_filter($addresses, fn (string $address): bool => preg_match($own, $address) !== 1)));

        $pictures = array_map(fn (string $name): string => simplexml_load_string(base64_decode(substr((new InitialsAvatar)->get(new User(['name' => $name])), 26)))->text->__toString(),
            ['omar', '[Night] <b>omar</b> & سارة', 'سارة علي الأحمد', '&', '']);
        $this->assertSame(['O', 'NB', 'سع', '', ''], $pictures);
    }

    public function test_in_arabic(): void
    {
        app()->setLocale('ar');
        $talk = $this->talk($this->number, name: 'سارة');
        $this->replied($talk, $this->agent, 'rejected');
        $page = $this->inbox(['tab' => 'all'])->assertSee('صندوق الوارد')->assertSee('بانتظار العميل')->assertSee('كل التصنيفات');
        $this->assertSame(['الخاصة بي' => 0, 'غير مُسندة' => 1, 'الكل' => 1], $this->tabs($page));
        $row = $this->row($page, $talk);
        foreach (['سارة', 'أنت:', 'رُفض', 'رسالة جديدة', 'لا أحد'] as $word) {
            $this->assertStringContainsString($word, $row);
        }
        $page->assertSeeHtml('data-waits="ينتظر منذ :time"');
    }
}
