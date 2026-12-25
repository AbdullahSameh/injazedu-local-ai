<?php

namespace Tests\Feature;

use App\Filament\Pages\LabelRounds;
use App\Models\AuditEvent;
use App\Models\LabelRound;
use App\Models\TelegramChat;
use App\Models\Tenant;
use App\Models\User;
use App\Services\LabelRefused;
use App\Services\LabelRoundService;
use App\Support\LabellingGuide;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Carbon;
use Livewire\Livewire;
use Tests\Feature\Concerns\SeedsLabelRounds;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * DE-M1a T1114 (FR-1101, FR-1102, FR-1104, FR-1128; contracts/labelling.md D1): starting a round. The form's limits are
 * checked again by the service, one round is open at a time, and a refusal leaves neither a round nor an audit event.
 */
class LabelRoundStartTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsLabelRounds;
    use SignsIn;

    private TelegramChat $group;

    protected function setUp(): void
    {
        parent::setUp();
        // 01:30 on the 25th in Riyadh is still the 24th in UTC: the days are Riyadh's.
        Carbon::setTestNow(Carbon::parse('2026-12-24 22:30:00', 'UTC'));
        TelegramChat::query()->update(['is_monitored' => false]);
        $this->group = $this->labelGroup();
    }

    protected function tearDown(): void
    {
        Carbon::setTestNow();
        parent::tearDown();
    }

    private function start(array $settings = [], ?User $actor = null, ?Tenant $tenant = null): LabelRound
    {
        return app(LabelRoundService::class)->start(
            $actor ?? auth()->user(), $tenant ?? $this->tenant(),
            ...[
                'groupId' => $this->group->id, 'lastDay' => '2026-12-23', 'weeks' => 4,
                'sizeOpen' => 100, 'sizeDeclined' => 100, 'twiceEach' => 20, ...$settings,
            ],
        );
    }

    /** @return array{0: int, 1: int} rounds and round events */
    private function written(): array
    {
        return [LabelRound::count(), AuditEvent::where('action', 'like', 'label_round.%')->count()];
    }

    private function assertRefused(callable $start, string $message): void
    {
        $before = $this->written();
        try {
            $start();
            $this->fail('A round was started.');
        } catch (LabelRefused $e) {
            $this->assertSame($message, $e->getMessage());
        }
        $this->assertSame($before, $this->written());
    }

    public function test_the_form_opens_with_the_defaults_and_starts_a_round(): void
    {
        $user = $this->signInWith(['label_rounds.manage']);
        $page = Livewire::test(LabelRounds::class)->mountAction('start_label_round');
        $page->assertActionDataSet([
            'group' => $this->group->id, 'last_day' => '2026-12-23', 'weeks' => 4,
            'size_open' => 100, 'size_declined' => 100, 'twice_each' => 20,
        ]);
        $page->callMountedAction()->assertHasNoActionErrors()->assertNotified('The round will be drawn within about two minutes.');

        $round = LabelRound::where('tenant_id', $this->tenant()->id)->sole();
        $this->assertSame([1, 'requested', '2026-11-26', '2026-12-23', 100, 100, 20], [
            $round->number, $round->status, $round->first_day->format('Y-m-d'), $round->last_day->format('Y-m-d'),
            $round->size_open, $round->size_declined, $round->twice_each,
        ]);
        $this->assertSame(['D_prime', LabellingGuide::VERSION, $user->id], [$round->policy, $round->guide_version, $round->requested_by_user_id]);
        $this->assertGreaterThan(0, $round->seed);
        $this->assertLessThan(2 ** 53, $round->seed);
        $this->assertNull($round->drawn_at);

        $event = AuditEvent::where('action', 'label_round.started')->sole();
        $this->assertSame([$this->tenant()->id, $user->id, 'label_round', $round->id], [$event->tenant_id, $event->actor_user_id, $event->subject_type, $event->subject_id]);
        $this->assertSame(['number' => 1], $event->metadata);
    }

    public function test_with_two_monitored_groups_none_is_chosen_and_others_are_not_offered(): void
    {
        $second = $this->labelGroup(['title' => 'Second']);
        $hidden = $this->labelGroup(['title' => 'Unmonitored', 'is_monitored' => false]);
        $this->signInWith(['label_rounds.manage']);

        Livewire::test(LabelRounds::class)->mountAction('start_label_round')->assertActionDataSet(['group' => null])
            ->callMountedAction()->assertHasActionErrors(['group' => 'required']);
        foreach ([$hidden->id => false, $second->id => true] as $id => $allowed) {
            $page = Livewire::test(LabelRounds::class)->callAction('start_label_round', ['group' => $id]);
            $allowed ? $page->assertHasNoActionErrors() : $page->assertHasActionErrors(['group']);
        }
        $this->assertSame($second->id, LabelRound::sole()->group_id);
    }

    public function test_the_form_refuses_each_value_outside_its_limits(): void
    {
        $this->signInWith(['label_rounds.manage']);
        $before = $this->written();

        foreach ([
            ['last_day', '2026-12-24'], ['last_day', null], ['weeks', 0], ['weeks', 5],
            ['size_open', 49], ['size_open', 201], ['size_open', 99.5], ['size_declined', 49], ['size_declined', 201],
            ['twice_each', -1], ['twice_each', 51], ['twice_each', null],
        ] as [$field, $value]) {
            Livewire::test(LabelRounds::class)->callAction('start_label_round', [$field => $value])->assertHasActionErrors([$field]);
        }
        $page = Livewire::test(LabelRounds::class)->callAction('start_label_round', ['last_day' => '2026-12-24']);
        $this->assertStringContainsString('at least one full day ago', implode(' ', $page->errors()->all()));
        $this->assertSame($before, $this->written());
    }

    public function test_the_service_refuses_the_same_values_when_the_form_is_passed_by(): void
    {
        $this->signInWith(['label_rounds.manage']);
        $this->assertRefused(fn () => $this->start(['lastDay' => '2026-12-24']), 'The last day must be at least one full day ago, so that replies have had time.');

        $unmonitored = $this->labelGroup(['is_monitored' => false])->id;
        foreach ([
            ['lastDay' => '23/12/2026'], ['lastDay' => ''], ['weeks' => 0], ['weeks' => 5], ['sizeOpen' => 49], ['sizeOpen' => 201],
            ['sizeDeclined' => 49], ['sizeDeclined' => 201], ['twiceEach' => -1], ['twiceEach' => 51],
            ['groupId' => $unmonitored], ['groupId' => 0],
        ] as $settings) {
            $this->assertRefused(fn () => $this->start($settings), 'These settings are not allowed.');
        }
    }

    public function test_each_limit_itself_is_allowed(): void
    {
        $this->signInWith(['label_rounds.manage']);
        foreach ([
            [['weeks' => 1, 'sizeOpen' => 50, 'sizeDeclined' => 50, 'twiceEach' => 0], '2026-12-17'],
            [['weeks' => 4, 'sizeOpen' => 200, 'sizeDeclined' => 200, 'twiceEach' => 50, 'lastDay' => '2026-01-31'], '2026-01-04'],
        ] as [$settings, $firstDay]) {
            $round = $this->start($settings);
            $this->assertSame($firstDay, $round->first_day->format('Y-m-d'));
            $round->forceFill(['status' => 'failed', 'failure' => 'error'])->saveOrFail();
        }
    }

    public function test_a_second_open_round_is_refused_and_the_number_goes_on_after_a_closed_and_a_failed_one(): void
    {
        $user = $this->signInWith(['label_rounds.manage']);
        $first = $this->start();
        $open = 'A round is already open. Close it first.';
        $this->assertRefused(fn () => $this->start(), $open);
        Livewire::test(LabelRounds::class)->callAction('start_label_round')->assertNotified($open);

        $first->forceFill([
            'status' => 'ready', 'drawn_at' => now(), 'rule_version' => 1, 'burst_gap_s' => 90, 'without_text' => 0, 'acknowledgements' => 0,
        ])->saveOrFail();
        $this->assertRefused(fn () => $this->start(), $open);

        $first->forceFill(['status' => 'closed', 'closed_at' => now(), 'closed_by_user_id' => $user->id])->saveOrFail();
        $second = $this->start();
        $second->forceFill(['status' => 'failed', 'failure' => 'nothing_to_label'])->saveOrFail();
        $this->assertSame([1, 2, 3], [$first->number, $second->number, $this->start()->number]);
    }

    public function test_only_a_holder_starts_one_and_never_for_another_organisation(): void
    {
        $refused = 'You cannot manage label rounds here.';
        $this->signInWith(['labels.create', 'incidents.view']);
        $this->assertRefused(fn () => $this->start(), $refused);

        // Not even a super admin starts one where the messages are not the organisation's own (X2).
        $this->signInAsSuperAdmin();
        $this->assertRefused(fn () => $this->start(tenant: $this->tenant('leakage-two')), $refused);
        $this->assertSame(1, $this->start()->number);
    }

    public function test_two_rounds_have_different_seeds(): void
    {
        $this->signInWith(['label_rounds.manage']);
        $first = $this->start();
        $first->forceFill(['status' => 'failed', 'failure' => 'error'])->saveOrFail();
        $this->assertNotSame($first->seed, $this->start()->seed);
    }
}
