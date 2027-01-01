<?php

namespace Tests\Feature;

use App\Models\ChannelNumber;
use App\Models\Tenant;
use App\Models\TenantMembership;
use App\Models\User;
use App\Services\FeatureService;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Testing\TestResponse;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsInbox;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * CM-M3 T1724 (FR-1607, FR-1610, FR-1651; specs/024 contracts/news-and-load.md Q, working-together.md R): the small question that an open inbox
 * asks every 4 seconds. What changes a mark is proved beside the function (`test_inbox_pulse.py`).
 */
class InboxNewsTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use SeedsInbox;
    use SignsIn;

    /** Measured on 2027-01-01: the panel's own checks (organisation, person, sign-in level, permissions, feature), and the question itself. */
    private const QUESTIONS = 12;

    private Tenant $tenant;

    private User $manager;

    private User $agent;

    private ChannelNumber $number;

    protected function setUp(): void
    {
        parent::setUp();
        $this->tenant = $this->tenant('leakage-two');
        app(FeatureService::class)->switchOrganisation($this->superAdmin(), $this->tenant, 'inbox', true);
        $this->manager = $this->managerOf($this->tenant);
        $this->agent = User::factory()->create();
        $this->addMember($this->tenant, $this->agent);
        $this->number = $this->number($this->manager, $this->tenant, $this->connectedAccount($this->manager, $this->tenant, $this->app_($this->tenant, $this->manager)));
    }

    /** @param array<string, mixed> $about */
    private function news(array $about = [], ?User $as = null, string $organisation = 'leakage-two'): TestResponse
    {
        $this->app['auth']->forgetGuards();

        return $this->actingAs($as ?? $this->agent)->postJson("/admin/{$organisation}/inbox/news", $about);
    }

    /** @return list<array{int, int}> who was shown what */
    private function shown(array $talk): array
    {
        return DB::table('conversation_reads')->where('conversation_id', $talk['conversation'])->orderBy('id')->get()
            ->map(fn (object $row): array => [$row->user_id, $row->last_message_id])->all();
    }

    /** Q2. */
    public function test_two_marks_and_a_number(): void
    {
        $talk = $this->talk($this->number);
        $this->talk($this->number, text: 'Secret words', name: 'Secret name');
        $answer = $this->news(['conversation' => $talk['conversation']])->assertOk();
        $this->assertSame(['list', 'conversation', 'new'], array_keys($answer->json()));
        $this->assertMatchesRegularExpression('/^[0-9a-f]{32}$/', $answer->json('list'));
        $this->assertMatchesRegularExpression('/^[0-9a-f]{32}$/', $answer->json('conversation'));
        $this->assertSame(2, $answer->json('new'));
        $this->assertStringContainsString('no-store', $answer->headers->get('Cache-Control'));

        $this->assertSame($answer->json(), $this->news(['conversation' => $talk['conversation']])->json(), 'Nothing changed.');
        $this->wrote($talk);
        $later = $this->news(['conversation' => $talk['conversation']]);
        $this->assertNotSame($answer->json('list'), $later->json('list'));
        $this->assertNotSame($answer->json('conversation'), $later->json('conversation'));

        $this->assertNull($this->news()->json('conversation'), 'No conversation is open.');
    }

    /** R1: what was drawn in a visible tab was shown, and nothing else. */
    public function test_what_was_shown_is_recorded(): void
    {
        $talk = $this->talk($this->number);
        $this->assertSame(1, $this->news(['conversation' => $talk['conversation']])->json('new'));
        $this->assertSame([], $this->shown($talk), 'A hidden tab, or nothing drawn yet.');

        // The same answer knows it already.
        $this->assertSame(0, $this->news(['conversation' => $talk['conversation'], 'message' => $talk['message']])->json('new'));
        $this->assertSame([[$this->agent->id, $talk['message']]], $this->shown($talk));

        $later = $this->wrote($talk);
        $this->assertSame(1, $this->news(['conversation' => $talk['conversation'], 'message' => $talk['message']])->json('new'));
        $this->news(['conversation' => $talk['conversation'], 'message' => $later]);
        $this->news(['conversation' => $talk['conversation'], 'message' => $talk['message']]);
        $this->assertSame([[$this->agent->id, $later]], $this->shown($talk), 'It never goes back.');

        // R2: nothing else is written, and nothing leaves.
        $this->assertSame(0, DB::table('outbound_messages')->where('conversation_id', $talk['conversation'])->count());
        $this->assertSame(0, DB::table('conversation_events')->where('conversation_id', $talk['conversation'])->count());
        $this->assertSame(1, $this->news(as: $this->manager)->json('new'), 'Each person has their own.');
    }

    /** FR-1651, Q2. */
    public function test_another_organisations_conversation(): void
    {
        $other = $this->tenant();
        $boss = $this->managerOf($other);
        $theirs = $this->talk($this->number($boss, $other, $this->connectedAccount($boss, $other, $this->app_($other, $boss))));
        $own = $this->talk($this->number);

        $answer = $this->news(['conversation' => $theirs['conversation'], 'message' => $theirs['message']])->assertOk();
        $this->assertNull($answer->json('conversation'));
        $this->assertSame(1, $answer->json('new'));
        $this->assertSame($answer->json(), $this->news(['conversation' => 2_000_000_000, 'message' => 1])->json(), 'As one that does not exist.');
        $this->news(['conversation' => $own['conversation'], 'message' => $theirs['message']])->assertOk();
        $this->assertSame([[], []], [$this->shown($theirs), $this->shown($own)]);

        $this->news(organisation: 'injazedu')->assertNotFound();
    }

    public function test_what_nobody_typed(): void
    {
        $talk = $this->talk($this->number);
        foreach (['abc', '', -1, 0, 1.5, true, [1], ['a' => 1], '99999999999999999999', 9.9e30, null] as $odd) {
            $this->assertNull($this->news(['conversation' => $odd, 'message' => $odd])->assertOk()->json('conversation'));
            $this->news(['conversation' => $talk['conversation'], 'message' => $odd])->assertOk();
        }
        $this->assertNull($this->news(['conversation' => (string) $talk['conversation'], 'message' => (string) $talk['message']])->json('conversation'), 'Nor a number that is a text.');
        $this->assertSame([], $this->shown($talk));
    }

    /** Q1: the same checks as every page. */
    public function test_who_may_ask(): void
    {
        $this->news(as: $this->manager)->assertOk();
        $this->news(as: $this->superAdmin())->assertOk();
        $this->actingAs($this->agent)->get('/admin/leakage-two/inbox/news')->assertStatus(405);

        $without = $this->signInWith(['inbox.reply', 'inbox.manage'], $this->tenant);
        $this->news(as: $without)->assertForbidden();

        app(FeatureService::class)->switchOrganisation($this->superAdmin(), $this->tenant, 'inbox', false);
        $this->news()->assertForbidden();
        app(FeatureService::class)->switchOrganisation($this->superAdmin(), $this->tenant, 'inbox', true);
        $this->news()->assertOk();

        TenantMembership::withoutEvents(fn () => TenantMembership::query()->withoutGlobalScopes()->where('user_id', $this->agent->id)->sole()
            ->forceFill(['status' => 'ended', 'ended_at' => now()])->saveOrFail());
        $this->news()->assertNotFound();

        $this->app['auth']->forgetGuards();
        $this->app['session']->flush();
        $this->postJson('/admin/leakage-two/inbox/news')->assertUnauthorized();
    }

    /** Q4. It runs every 4 seconds for everybody, so each question more counts. */
    public function test_what_it_costs(): void
    {
        $this->manyTalks($this->number, 50);
        $talk = $this->talk($this->number);
        $this->news();
        DB::flushQueryLog();
        DB::enableQueryLog();
        $this->news(['conversation' => $talk['conversation'], 'message' => $talk['message']])->assertOk();
        $asked = DB::getQueryLog();
        DB::disableQueryLog();
        $this->assertCount(self::QUESTIONS, $asked, implode("\n", array_column($asked, 'query')));
    }
}
