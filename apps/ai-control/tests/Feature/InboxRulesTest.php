<?php

namespace Tests\Feature;

use App\Models\ChannelNumber;
use App\Models\InboxLabel;
use App\Models\QuickReply;
use App\Models\Tenant;
use App\Models\TenantMembership;
use App\Models\User;
use App\Services\InboxRefused;
use App\Services\InboxRules;
use App\Services\LockedConversation;
use App\Support\InboxWords;
use App\Support\Permission;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Log;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsInbox;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * CM-M3 T1717 (FR-1618…FR-1620, FR-1648, FR-1651; specs/024 contracts/working-together.md H, S): the order in which every act of the inbox
 * runs, whose conversation it may touch, and what a refusal says and does not say.
 */
class InboxRulesTest extends TestCase
{
    use DatabaseTransactions;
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
        $this->manager = $this->managerOf($this->tenant);
        $this->agent = $this->agent('Omar');
        $this->colleague = $this->agent('Sara');
        $this->number = $this->number($this->manager, $this->tenant, $this->connectedAccount($this->manager, $this->tenant, $this->app_($this->tenant, $this->manager)));
        $this->inOrganisation($this->tenant);
    }

    private function agent(string $name): User
    {
        $user = User::factory()->create(['name' => $name]);
        $this->addMember($this->tenant, $user);

        return $user;
    }

    private function leaves(User $user): void
    {
        TenantMembership::withoutEvents(fn () => TenantMembership::query()->withoutGlobalScopes()->where('user_id', $user->id)->sole()
            ->forceFill(['status' => 'ended', 'ended_at' => now()])->saveOrFail());
    }

    private function act(User $actor, int $conversation, ?\Closure $act = null, Permission $permission = Permission::InboxReply, ?Tenant $tenant = null): mixed
    {
        return InboxRules::act($actor, $tenant ?? $this->tenant, $conversation, $permission, $act ?? fn (LockedConversation $here): int => $here->id);
    }

    private function assertRefused(\Closure $act, string $why, string $sentence): void
    {
        try {
            $act();
            $this->fail("Not refused: {$why}");
        } catch (InboxRefused $e) {
            $this->assertSame([$why, $sentence], [$e->why, $e->getMessage()]);
            $this->assertNull($e->getPrevious());
        }
    }

    /** H3, H4. */
    public function test_whose_conversation_one_may_act_in(): void
    {
        $free = $this->talk($this->number)['conversation'];
        $mine = $this->talk($this->number, holder: $this->agent)['conversation'];
        $theirs = $this->talk($this->number, holder: $this->colleague)['conversation'];
        $resolved = $this->talk($this->number, status: 'resolved', holder: $this->colleague)['conversation'];
        foreach ([$free, $mine, $resolved] as $conversation) {
            $this->assertSame($conversation, $this->act($this->agent, $conversation));
        }
        $this->assertRefused(fn () => $this->act($this->agent, $theirs), 'already_assigned', "\u{2068}Sara\u{2069} has this conversation.");
        $this->assertSame($theirs, $this->act($this->manager, $theirs));
        $this->assertSame($theirs, $this->act($this->superAdmin(), $theirs));

        // Who left, or may not reply any more, has none.
        $this->leaves($this->colleague);
        $this->assertSame($theirs, $this->act($this->agent, $theirs));
    }

    /** A mark may be put into every conversation (FR-1636), and the act learns whose it is. */
    public function test_an_act_in_anyones_conversation(): void
    {
        $theirs = $this->talk($this->number, holder: $this->colleague)['conversation'];
        $seen = fn (User $actor): array => InboxRules::actInAnyones($actor, $this->tenant, $theirs, Permission::InboxReply,
            fn (LockedConversation $here): array => [$here->holderId, $here->isTheirTurn(), $here->may(Permission::InboxAssign)]);
        $this->assertSame([$this->colleague->id, false, false], $seen($this->agent));
        $this->assertSame([$this->colleague->id, true, false], $seen($this->colleague));
        $this->assertSame([$this->colleague->id, true, true], $seen($this->manager));
    }

    public function test_each_act_needs_its_permission_now(): void
    {
        $free = $this->talk($this->number)['conversation'];
        $sentence = 'You cannot do this here.';
        $only = $this->signInWith(['inbox.view'], $this->tenant);
        $this->assertRefused(fn () => $this->act($only, $free), 'not_allowed', $sentence);
        $this->assertRefused(fn () => $this->act($this->agent, $free, permission: Permission::InboxAgreements), 'not_allowed', $sentence);
        $this->assertRefused(fn () => $this->act(User::factory()->create(), $free), 'not_allowed', $sentence);

        // The panel knows a person's permissions once per request. An act asks again.
        $this->assertContains('inbox.reply', $this->agent->capabilitiesIn($this->tenant));
        $this->leaves($this->agent);
        $this->assertContains('inbox.reply', $this->agent->capabilitiesIn($this->tenant));
        $this->assertRefused(fn () => $this->act($this->agent, $free), 'not_allowed', $sentence);
    }

    /** S2: the same answer, whether it exists elsewhere or not. */
    public function test_a_conversation_of_another_organisation_is_not_here(): void
    {
        $other = $this->tenant();
        $boss = $this->managerOf($other);
        $theirs = $this->talk($this->number($boss, $other, $this->connectedAccount($boss, $other, $this->app_($other, $boss))))['conversation'];
        $this->addMember($this->tenant, $boss, 'admin');
        foreach ([$theirs, 2_000_000_000, 0, -1] as $conversation) {
            $this->assertRefused(fn () => $this->act($boss, $conversation), 'conversation_not_found', 'This conversation is not here.');
        }
    }

    /** S1: the lock comes first, then the permissions, then whose it is, then the act. */
    public function test_the_order(): void
    {
        $free = $this->talk($this->number)['conversation'];
        $asked = [];
        DB::listen(function ($query) use (&$asked): void {
            $asked[] = match (true) {
                str_contains($query->sql, 'from "conversations"') && str_contains($query->sql, 'for update') => 'lock',
                str_contains($query->sql, 'tenant_member_capabilities') => 'permissions',
                str_contains($query->sql, 'conversation_holder') => 'holder',
                str_contains($query->sql, 'take_conversation') => 'act',
                default => $query->sql,
            };
        });
        $this->act($this->agent, $free, fn () => DB::scalar('SELECT take_conversation(?, ?, ?)', [$this->tenant->id, $free, $this->agent->id]));
        $this->assertSame(['lock', 'permissions', 'holder', 'act'], $asked);
    }

    public function test_what_is_refused_leaves_nothing_behind(): void
    {
        $free = $this->talk($this->number)['conversation'];
        $this->assertRefused(fn () => $this->act($this->agent, $free, function () use ($free): void {
            DB::select('SELECT take_conversation(?, ?, ?)', [$this->tenant->id, $free, $this->agent->id]);
            throw InboxRefused::because('newer_message');
        }), 'newer_message', 'A new message has arrived. Read it before you resolve.');
        $this->assertNull(DB::table('conversations')->where('id', $free)->value('assignee_user_id'));
        $this->assertSame(0, DB::table('conversation_events')->where('conversation_id', $free)->where('kind', 'assigned')->count());
    }

    /** S3: the codes of the real functions. */
    public function test_a_code_of_the_database_becomes_a_sentence(): void
    {
        $talk = $this->talk($this->number);
        $run = fn (string $sql, array $values) => fn () => $this->act($this->manager, $talk['conversation'], fn () => DB::select($sql, [$this->tenant->id, $talk['conversation'], ...$values]));
        $archived = InboxLabel::forceCreate(['tenant_id' => $this->tenant->id, 'name' => 'Former', 'color' => 'gray', 'archived_at' => now()]);
        $boss = $this->manager->id;
        Log::spy();
        $this->assertRefused($run("SELECT set_conversation_status(?, ?, 'resolved', ?, ?)", [$boss, 0]), 'newer_message', 'A new message has arrived. Read it before you resolve.');
        $this->assertRefused($run('SELECT apply_label(?, ?, ?, ?)', [$archived->id, $boss]), 'label_not_found', 'This label is archived.');
        $this->assertRefused($run('SELECT assign_conversation(?, ?, ?, ?)', [User::factory()->create()->id, $boss]), 'not_a_member', 'You cannot do this here.');
        Log::shouldNotHaveReceived('error');

        // Somebody was faster: the function says so, and the name is looked up afterwards.
        $theirs = $this->talk($this->number, holder: $this->colleague)['conversation'];
        $take = fn () => InboxRules::actInAnyones($this->agent, $this->tenant, $theirs, Permission::InboxReply,
            fn () => DB::select('SELECT take_conversation(?, ?, ?)', [$this->tenant->id, $theirs, $this->agent->id]));
        $this->assertRefused($take, 'already_assigned', "\u{2068}Sara\u{2069} has this conversation.");
    }

    /** As in the history (018 W2): an organisation does not learn who works for the platform. */
    public function test_a_super_admin_who_is_no_member_is_the_platform(): void
    {
        $theirs = $this->talk($this->number, holder: $this->superAdmin())['conversation'];
        $this->assertRefused(fn () => $this->act($this->agent, $theirs), 'already_assigned', 'Platform has this conversation.');
    }

    /** N4: what was typed is in the error of the database, and nowhere else. */
    public function test_a_fault_says_nothing_of_what_was_typed(): void
    {
        $free = $this->talk($this->number)['conversation'];
        $logged = [];
        Log::shouldReceive('error')->andReturnUsing(function (string $text, array $context) use (&$logged): void {
            $logged[] = [$text, $context];
        });
        $note = fn (string $body) => fn () => $this->act($this->agent, $free, fn () => DB::table('conversation_notes')->insert([
            'tenant_id' => $this->tenant->id, 'conversation_id' => $free, 'body' => $body, 'author_user_id' => -1,
        ]));
        $nothing = InboxWords::REFUSALS[InboxWords::NOT_SAVED];
        $this->assertRefused($note('newer_message, and +966500000001'), InboxWords::NOT_SAVED, $nothing);
        $this->assertRefused(fn () => $this->act($this->agent, $free, fn () => DB::select("SELECT 'a secret word'::bigint")), InboxWords::NOT_SAVED, $nothing);
        $this->assertSame([
            ['An act in the inbox was not saved.', ['sqlstate' => '23503', 'rule' => 'conversation_notes_author_user_id_fkey']],
            ['An act in the inbox was not saved.', ['sqlstate' => '22P02', 'rule' => null]],
        ], $logged);
    }

    public function test_labels_and_quick_replies(): void
    {
        $label = InboxLabel::forceCreate(['tenant_id' => $this->tenant->id, 'name' => 'VIP', 'color' => 'green']);
        $elsewhere = QuickReply::forceCreate(['tenant_id' => $this->tenant()->id, 'title' => 'Hours', 'body' => 'We are open until five.']);
        $rename = fn (User $actor) => fn () => InboxRules::manage($actor, $this->tenant, fn () => InboxRules::row(InboxLabel::class, $this->tenant, $label->id)
            ->forceFill(['name' => 'Important'])->save());
        $this->assertRefused($rename($this->agent), 'not_allowed', 'You cannot do this here.');
        $this->assertSame('VIP', $label->refresh()->name);
        $this->assertTrue($rename($this->manager)());
        $this->assertSame('Important', $label->refresh()->name);

        foreach ([$elsewhere->id, 2_000_000_000] as $id) {
            $this->assertRefused(fn () => InboxRules::manage($this->manager, $this->tenant, fn () => InboxRules::row(QuickReply::class, $this->tenant, $id)), 'not_allowed', 'You cannot do this here.');
        }
        $this->assertRefused(fn () => InboxRules::manage($this->manager, $this->tenant, fn () => InboxLabel::forceCreate(['tenant_id' => $this->tenant->id, 'name' => 'x', 'color' => 'black'])),
            InboxWords::NOT_SAVED, InboxWords::REFUSALS[InboxWords::NOT_SAVED]);
        $this->expectException(\LogicException::class);
        $label->delete();
    }
}
