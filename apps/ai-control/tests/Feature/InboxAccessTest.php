<?php

namespace Tests\Feature;

use App\Livewire\InboxConversation;
use App\Models\ChannelNumber;
use App\Models\Tenant;
use App\Models\User;
use App\Services\ChannelService;
use App\Services\FeatureService;
use Closure;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Storage;
use Illuminate\Support\Str;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsInbox;
use Tests\Support\AccessMap;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * CM-M3 T1731 (FR-1618…FR-1620, FR-1630, FR-1646, FR-1651, SC-1603; specs/024 contracts/working-together.md H3, H4, C1): every act of the open
 * conversation, each once, with its permission and without it, in a colleague's conversation and in another organisation. An act is called as a
 * browser can call it, whether the page has a button for it or not. A new act of the page needs its line here.
 */
class InboxAccessTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use SeedsInbox;
    use SignsIn;

    private const INBOX = ['inbox.view', 'inbox.reply', 'inbox.assign', 'inbox.agreements', 'inbox.marked_documents', 'inbox.manage'];

    /** Methods of the part that change nothing. An address for a file is given to whoever reads, and `GuardUploads` asks who uses it. */
    private const NO_ACTS = ['boot', 'mount', 'showEarlier', 'templates', 'uploadAddress', 'render'];

    private Tenant $tenant;

    private User $manager;

    private User $colleague;

    private ChannelNumber $number;

    protected function setUp(): void
    {
        parent::setUp();
        Storage::fake('media');
        $this->tenant = $this->tenant('leakage-two');
        app(FeatureService::class)->switchOrganisation($this->superAdmin(), $this->tenant, 'inbox', true);
        $this->manager = $this->managerOf($this->tenant);
        $this->addMember($this->tenant, $this->colleague = User::factory()->create(['name' => 'Sara']));
        $this->number = $this->number($this->manager, $this->tenant, $this->connectedAccount($this->manager, $this->tenant, $this->app_($this->tenant, $this->manager)));
        app(ChannelService::class)->switchSending($this->manager, $this->tenant, $this->number->id, true);
    }

    /**
     * Each act: the permissions of which one is enough, what an agent is told in a colleague's conversation (nothing, if whoever may do it may do it
     * there too), and its values for a conversation with a reply of somebody that waits. The last one: why a number of another organisation is refused.
     *
     * @return array<string, array{list<string>, string|null, Closure(array<string, int>, int): list<mixed>, string|null}>
     */
    private function acts(): array
    {
        return [
            'send' => [['inbox.reply'], 'already_assigned', fn (array $talk): array => ['Planted answer', (string) Str::uuid(), $talk['message']], 'message_not_here'],
            'sendTemplate' => [['inbox.reply'], 'already_assigned', fn (array $talk): array => [$talk['template'], [], (string) Str::uuid()], 'TEMPLATE_VALID'],
            'setState' => [['inbox.reply'], 'already_assigned', fn (array $talk): array => ['resolved', $talk['message']], null],
            'take' => [['inbox.reply'], 'already_assigned', fn (): array => [], null],
            'assign' => [['inbox.assign'], null, fn (array $talk): array => [$talk['somebody']], 'cannot_have_it'],
            // C1: their own, or anybody's with `inbox.assign`. Here the reply is the colleague's.
            'cancel' => [['inbox.reply', 'inbox.assign'], 'not_allowed', fn (array $talk, int $reply): array => [$reply], 'message_not_here'],
            // Files M1, M6: marked by whoever may reply, cleared only with the permission, and both in anybody's conversation.
            'mark' => [['inbox.reply'], null, fn (array $talk): array => [$talk['file'], 'identity_document'], 'document_not_found'],
            'clearMark' => [['inbox.marked_documents'], null, fn (array $talk): array => [$talk['marked']], 'document_not_found'],
        ];
    }

    /** @param array<string, int> $talk */
    private function open(User $as, array $talk): Testable
    {
        $this->nextRequest();
        $this->openPanel($as, $this->tenant);
        $this->inOrganisation($this->tenant);

        return Livewire::test(InboxConversation::class, ['conversation' => $talk['conversation']])->assertOk();
    }

    /** @return array{array<string, int>, int} a conversation in which a reply of this person waits */
    private function planted(ChannelNumber $number, User $author, ?User $holder = null): array
    {
        $talk = $this->talk($number, holder: $holder);
        $this->addMember(Tenant::findOrFail($number->tenant_id), $somebody = User::factory()->create());
        $template = $this->messageTemplate($number, ['name' => "notice_{$talk['conversation']}", 'components' => [['type' => 'BODY', 'text' => 'Your place is kept.']]]);

        $file = $this->sentFile($talk);
        $marked = $this->sentFile($talk, more: ['sensitive_kind' => 'payment_receipt', 'marked_by_user_id' => $author->id, 'marked_at' => $this->ago(0)]);

        return [
            ['somebody' => $somebody->id, 'template' => $template->id, 'file' => $file['attachment'], 'marked' => $marked['attachment'], 'message' => $marked['message']] + $talk,
            $this->replied($talk, $author, 'queued'),
        ];
    }

    /** All that an act could change. */
    private function stored(array $talk): string
    {
        return json_encode(array_map(fn (string $table): array => DB::table($table)->where($table === 'conversations' ? 'id' : 'conversation_id', $talk['conversation'])->orderBy('id')->get()->all(),
            ['conversations', 'outbound_messages', 'conversation_events']), JSON_THROW_ON_ERROR);
    }

    public function test_every_act_is_in_the_table(): void
    {
        $this->assertEqualsCanonicalizing(array_diff(AccessMap::METHODS[InboxConversation::class], self::NO_ACTS), array_keys($this->acts()));
    }

    public function test_an_act_needs_its_permission(): void
    {
        foreach ($this->acts() as $act => [$enough, , $values]) {
            foreach ($enough as $permission) {
                $person = $this->signInWith(['inbox.view', $permission], $this->tenant);
                [$talk, $reply] = $this->planted($this->number, $person);
                $before = $this->stored($talk);
                $this->open($person, $talk)->call($act, ...$values($talk, $reply))->assertReturned(['why' => null, 'says' => null, 'goesTo' => null]);
                $this->assertNotSame($before, $this->stored($talk), "{$act} with {$permission}");
            }
            $person = $this->signInWith(array_values(array_diff(self::INBOX, $enough)), $this->tenant);
            [$talk, $reply] = $this->planted($this->number, $person);
            $before = $this->stored($talk);
            $this->assertSame('not_allowed', $this->open($person, $talk)->call($act, ...$values($talk, $reply))->effects['returns'][0]['why'], "{$act} without it");
            $this->assertSame($before, $this->stored($talk), "{$act} without it");
        }
        // The templates that fit are read by a press as well. Only who may reply is offered them.
        foreach (['inbox.reply' => true, 'inbox.assign' => false] as $permission => $isOffered) {
            [$talk] = $this->planted($this->number, $this->colleague);
            $offered = $this->open($this->signInWith(['inbox.view', $permission], $this->tenant), $talk)->call('templates')->effects['returns'][0];
            $this->assertSame($isOffered, $offered !== [], "templates with {$permission}");
        }
    }

    public function test_an_act_in_a_colleagues_conversation(): void
    {
        foreach ($this->acts() as $act => [$enough, $why, $values]) {
            foreach ([[$enough[0], $why], ['inbox.assign', $act === 'take' ? 'already_assigned' : null]] as [$permission, $expected]) {
                $person = $this->signInWith(array_values(array_unique(['inbox.view', $enough[0], $permission])), $this->tenant);
                [$talk, $reply] = $this->planted($this->number, $this->colleague, $this->colleague);
                $before = $this->stored($talk);
                $this->assertSame($expected, $this->open($person, $talk)->call($act, ...$values($talk, $reply))->effects['returns'][0]['why'], "{$act} with {$permission}");
                $this->assertSame($expected !== null, $before === $this->stored($talk), "{$act} with {$permission}");
            }
        }
    }

    /** FR-1651: neither a foreign conversation nor, in one's own, a foreign number. */
    public function test_an_act_reaches_no_other_organisation(): void
    {
        $other = $this->tenant();
        $boss = $this->managerOf($other);
        $foreign = $this->number($boss, $other, $this->connectedAccount($boss, $other, $this->app_($other, $boss)));
        // Somebody who may do everything in both.
        $this->addMember($this->tenant, $boss, 'admin');
        foreach ($this->acts() as $act => [, , $values, $why]) {
            [$theirs, $reply] = $this->planted($foreign, $boss);
            $before = $this->stored($theirs);
            $this->assertSame('conversation_not_found', $this->open($boss, $theirs)->call($act, ...$values($theirs, $reply))->effects['returns'][0]['why'], $act);
            if ($why !== null) {
                [$ours] = $this->planted($this->number, $boss);
                $mine = $this->stored($ours);
                $this->assertSame($why, $this->open($boss, $ours)->call($act, ...$values($theirs, $reply))->effects['returns'][0]['why'], $act);
                $this->assertSame($mine, $this->stored($ours), $act);
            }
            $this->assertSame($before, $this->stored($theirs), $act);
        }
    }
}
