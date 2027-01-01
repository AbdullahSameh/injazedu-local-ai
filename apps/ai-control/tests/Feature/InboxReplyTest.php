<?php

namespace Tests\Feature;

use App\Livewire\InboxConversation;
use App\Models\ChannelNumber;
use App\Models\OutboundMessage;
use App\Models\Tenant;
use App\Models\User;
use App\Services\FeatureService;
use Dom\HTMLDocument;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Str;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsInbox;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * CM-M3 T1723 (FR-1621…FR-1624; specs/024 contracts/working-together.md T4–T6, Z1): what somebody writes reaches the customer once, or the browser
 * learns that it did not and keeps the text. The browser's own part is tried by hand (T1730).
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
}
