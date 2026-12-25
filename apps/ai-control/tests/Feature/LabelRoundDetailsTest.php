<?php

namespace Tests\Feature;

use App\Filament\Pages\LabelRoundDetails;
use App\Filament\Pages\LabelRounds;
use App\Models\AuditEvent;
use App\Models\DecisionLabel;
use App\Models\LabelRound;
use App\Models\LabelSample;
use App\Models\User;
use App\Services\LabelRefused;
use App\Services\LabelRoundService;
use App\Services\LabelService;
use App\Support\LabelCounts;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use Tests\Feature\Concerns\SeedsLabelRounds;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * DE-M1a T1132 (US4, FR-1123…FR-1125, SC-1108, SC-1110; contracts/labelling.md D2, D4, D5, E, N1, N2). A small round is
 * labelled completely by hand, and its counts are compared with a count made on paper.
 */
class LabelRoundDetailsTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsLabelRounds;
    use SignsIn;

    private const HEADER = 'round,group_id,first_day,last_day,stratum,week,population,sampled,labelled,yes,no,unclear,harm,waiting,disagreed,labelled_twice,agreed_twice';

    private LabelRound $round;

    protected function setUp(): void
    {
        parent::setUp();
        $this->shadowLabelTables();
        $this->round = $this->labelRound('ready', [
            'group_id' => $this->labelGroup(['title' => 'GROUPTITLE'])->id, 'without_text' => 12, 'acknowledgements' => 7,
        ]);
    }

    /**
     * Labels as [need, harm] by one person each. The paper count, by stratum and week:
     *   open_rest 1: N 10, n 3 → yes+harm, yes, no                         labelled 3
     *   open_rest 2: N 4,  n 2 → two agree on no, two disagree             labelled 2, twice 2, agree 1, disagreed 1
     *   declined_rest 1: N 30, n 2 → unclear, and one that waits after one of two labels
     *   declined_ack 1: N 0, n 0
     */
    private function labelledRound(): void
    {
        $people = [User::factory()->create(['name' => 'FIRSTLABELLER']), User::factory()->create(['name' => 'SECONDLABELLER'])];
        $group = $this->labelGroup();
        $burst = function (int $stratum, array $labels, int $needed = 1) use ($people, $group): void {
            $message = $this->labelMessage($group, $this->labelPerson(['display_name' => 'WRITERNAME']), '2026-12-10', 'BURSTTEXT');
            $sample = $this->labelSample($this->round, $stratum, [$message], needed: $needed);
            foreach ($labels as $i => [$need, $harm]) {
                $this->plantLabel($sample, $people[$i], $need, $harm);
            }
        };
        // Written out of order, so the page and the file must sort them.
        $declined = $this->labelStratum($this->round, 'declined_rest', 1, 2, 30);
        $second = $this->labelStratum($this->round, 'open_rest', 2, 2, 4);
        $first = $this->labelStratum($this->round, 'open_rest', 1, 3, 10);
        $this->labelStratum($this->round, 'declined_ack', 1, 0, 0);
        $burst($first, [['yes', true]]);
        $burst($first, [['yes', false]]);
        $burst($first, [['no', null]]);
        $burst($second, [['no', null], ['no', null]], 2);
        $burst($second, [['yes', true], ['yes', false]], 2);
        $burst($declined, [['unclear', null]]);
        $burst($declined, [['no', null]], 2);
    }

    private function page(): Testable
    {
        return Livewire::test(LabelRoundDetails::class, ['round' => (string) $this->round->number]);
    }

    /** @return list<list<string>> the cells of the counts table, row by row */
    private function countsOn(string $html): array
    {
        preg_match('~<tbody>(.*?)</tbody>~s', $html, $body);
        preg_match_all('~<tr[^>]*>(.*?)</tr>~s', $body[1], $rows);

        return array_map(function (string $row): array {
            preg_match_all('~<td[^>]*>(.*?)</td>~s', $row, $cells);

            return array_map('trim', $cells[1]);
        }, $rows[1]);
    }

    private function file(): string
    {
        $round = $this->round;

        return implode("\n", [
            self::HEADER,
            ...array_map(fn (string $line): string => "{$round->number},{$round->group_id},2026-11-26,2026-12-23,{$line}", [
                'open_rest,1,10,3,3,2,1,0,1,0,0,0,0',
                'open_rest,2,4,2,2,0,1,0,0,0,1,2,1',
                'declined_ack,1,0,0,0,0,0,0,0,0,0,0,0',
                'declined_rest,1,30,2,1,0,0,1,0,1,0,0,0',
            ]),
        ])."\n";
    }

    public function test_the_page_and_the_file_equal_the_paper_count(): void
    {
        $this->labelledRound();
        $this->signInWith(['label_rounds.manage']);
        $page = $this->page();

        $this->assertSame([
            // In the period, drawn, labelled, yes, no, not clear, harm
            ['Rules open: the rest', '14', '5', '5', '2', '2', '0', '1'],
            ['Rules decline: acknowledgement to a moderator', '0', '0', '0', '0', '0', '0', '0'],
            ['Rules decline: the rest', '30', '2', '1', '0', '0', '1', '0'],
            ['Total', '44', '7', '6', '2', '2', '1', '1'],
        ], $this->countsOn($page->html()));
        $page->assertSee('Left out: 12 without text, 7 acknowledgements')->assertSee('Labelled by two people: 1 of 2 agree');

        $page->callAction('export_label_counts')->assertFileDownloaded("label-round-{$this->round->number}.csv", $this->file(), 'text/csv; charset=UTF-8');
        foreach (['GROUPTITLE', 'FIRSTLABELLER', 'WRITERNAME', 'BURSTTEXT', '%'] as $never) {
            $this->assertStringNotContainsString($never, $this->file());
        }
    }

    public function test_every_burst_is_counted_exactly_once(): void
    {
        $this->labelledRound();
        foreach (LabelCounts::of($this->round)->cells as $cell) {
            $this->assertSame($cell->sampled, $cell->labelled + $cell->waiting);
            $this->assertSame($cell->labelled, $cell->yes + $cell->no + $cell->unclear + $cell->disagreed);
            $this->assertLessThanOrEqual($cell->yes, $cell->harm);
        }
    }

    public function test_no_screen_shows_a_percentage_an_average_a_score_or_a_person(): void
    {
        $this->labelledRound();
        $this->signInWith(['label_rounds.manage']);
        foreach (['en', 'ar'] as $locale) {
            app()->setLocale($locale);
            foreach ([$this->page(), Livewire::test(LabelRounds::class)] as $page) {
                $text = preg_replace('~<(script|style)\b.*?</\1>|<[^>]*>~s', ' ', $page->html());
                $this->assertDoesNotMatchRegularExpression('~%|٪|average|score|متوسط|FIRSTLABELLER|SECONDLABELLER|WRITERNAME|BURSTTEXT~iu', $text);
            }
        }
    }

    public function test_closing_says_what_is_missing_and_ends_the_round(): void
    {
        $this->labelledRound();
        $manager = $this->signInWith(['label_rounds.manage']);
        $page = $this->page()->mountAction('close_label_round');
        $this->assertSame(
            '1 bursts still need a label, and 1 disagreements are open. A closed round takes no more labels and cannot be reopened.',
            $page->instance()->getMountedAction()->getModalDescription(),
        );
        $this->assertSame('ready', $this->round->refresh()->status);

        $page->callMountedAction()->assertNotified('Round closed')->assertSee('Closed')->assertActionHidden('close_label_round');
        $this->round->refresh();
        $this->assertSame(['closed', $manager->id], [$this->round->status, $this->round->closed_by_user_id]);
        $this->assertNotNull($this->round->closed_at);
        $event = AuditEvent::where('action', 'label_round.closed')->sole();
        $this->assertSame([$manager->id, $this->round->id, ['number' => $this->round->number]], [$event->actor_user_id, $event->subject_id, $event->metadata]);

        // The counts and the export stay; labels and settlements do not go on.
        $before = DecisionLabel::count();
        $page->assertSee('Labelled by two people: 1 of 2 agree')->assertActionVisible('export_label_counts');
        $sample = LabelSample::where('round_id', $this->round->id)->orderByDesc('id')->first();
        $answers = ['needs_team' => 'no', 'function' => 'social', 'addressee' => 'unclear'];
        $service = app(LabelService::class);
        $admin = $this->signInAsModerator();
        foreach ([fn () => $service->save($admin, $this->tenant(), $sample->id, $answers), fn () => $service->settle($admin, $this->tenant(), $sample->id, $answers)] as $write) {
            try {
                $write();
                $this->fail('A closed round took a row.');
            } catch (LabelRefused) {
                $this->assertSame($before, DecisionLabel::count());
            }
        }
        $this->assertNull($service->readyRound($this->tenant()));
    }

    public function test_a_round_is_closed_once_and_only_by_a_holder(): void
    {
        $service = app(LabelRoundService::class);
        $refused = function (User $user, int $number, string $message) use ($service): void {
            try {
                $service->close($user, $this->tenant(), $number);
                $this->fail('Closed.');
            } catch (LabelRefused $e) {
                $this->assertSame($message, $e->getMessage());
            }
        };
        $refused($this->signInWith(['labels.create']), $this->round->number, 'You cannot manage label rounds here.');
        $manager = $this->signInWith(['label_rounds.manage']);
        $refused($manager, 9999, 'This round is not open.');
        $service->close($manager, $this->tenant(), $this->round->number);
        $refused($manager, $this->round->number, 'This round is not open.');
        $failed = $this->labelRound('failed');
        $refused($manager, $failed->number, 'This round is not open.');
        $this->assertSame(1, AuditEvent::where('action', 'label_round.closed')->count());
        // One that still waits to be drawn can be given up.
        $service->close($manager, $this->tenant(), $this->labelRound('requested')->number);
    }

    public function test_a_round_that_was_not_drawn_shows_no_counts(): void
    {
        $this->round->forceFill(['status' => 'closed', 'closed_at' => now(), 'closed_by_user_id' => User::factory()->create()->id])->saveOrFail();
        $this->round = $this->labelRound('requested');
        $this->signInWith(['label_rounds.manage']);
        $this->page()->assertSee('Waiting to be drawn')->assertDontSee('Stratum')->assertDontSee('Disagreements')
            ->assertActionHidden('export_label_counts')->assertActionVisible('close_label_round');
    }

    public function test_the_address_opens_the_organisations_own_round_only(): void
    {
        $address = '/admin/injazedu/label-rounds/';
        $theirs = $this->labelRound('closed', ['tenant_id' => $this->tenant('leakage-two')->id, 'number' => 77]);
        $this->signInWith(['label_rounds.manage']);
        $this->get($address.$this->round->number)->assertOk()->assertSee("Round {$this->round->number}")->assertSee('GROUPTITLE');
        foreach ([$theirs->number, 9999, 0, 'abc', '99999999999999999999'] as $other) {
            $this->get($address.$other)->assertNotFound();
        }
        Livewire::test(LabelRounds::class)->assertSeeHtml($address.$this->round->number);
        $this->signInWith(['labels.create']);
        $this->get($address.$this->round->number)->assertForbidden();
    }
}
