<?php

namespace Tests\Feature;

use App\Filament\Pages\LabelRoundDetails;
use App\Models\DecisionLabel;
use App\Models\LabelRound;
use App\Models\LabelSample;
use App\Models\User;
use App\Services\LabelRefused;
use App\Services\LabelService;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use Tests\Feature\Concerns\SeedsLabelRounds;
use Tests\Support\SignsIn;
use Tests\TestCase;

/** DE-M1a T1131 (US3, FR-1121, FR-1122; contracts/labelling.md D3): the bursts that two people read differently. */
class LabelSettlementTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsLabelRounds;
    use SignsIn;

    private const GONE = 'This disagreement is no longer open. Nothing was saved.';

    private const DECISION = ['needs_team' => 'yes', 'harm_if_missed' => 'yes', 'function' => 'asking', 'addressee' => 'the_team'];

    private LabelRound $round;

    private int $stratum;

    private User $one;

    private User $two;

    protected function setUp(): void
    {
        parent::setUp();
        $this->shadowLabelTables();
        $this->round = $this->labelRound('ready', ['group_id' => $this->labelGroup()->id]);
        $this->stratum = $this->labelStratum($this->round, sampled: 50);
        $this->one = User::factory()->create(['name' => 'FIRSTLABELLER']);
        $this->two = User::factory()->create(['name' => 'SECONDLABELLER']);
    }

    /**
     * A burst labelled by both people.
     *
     * @param  array{0: string, 1?: ?bool, 2?: array<string, string>}  $a
     * @param  array{0: string, 1?: ?bool, 2?: array<string, string>}  $b
     */
    private function twice(array $a, array $b, string $text = 'BURSTTEXT', ?LabelRound $round = null, ?int $stratum = null): LabelSample
    {
        $message = $this->labelMessage($this->labelGroup(), $this->labelPerson(['display_name' => 'WRITERNAME']), '2026-12-10 10:00', $text);
        $sample = $this->labelSample($round ?? $this->round, $stratum ?? $this->stratum, [$message], needed: 2);
        $this->plantLabel($sample, $this->one, $a[0], $a[1] ?? null, $a[2] ?? []);
        $this->plantLabel($sample, $this->two, $b[0], $b[1] ?? null, $b[2] ?? []);

        return $sample;
    }

    private function page(): Testable
    {
        return Livewire::test(LabelRoundDetails::class, ['round' => (string) $this->round->number]);
    }

    private function stateOf(LabelSample $sample): object
    {
        return DB::table('decision_label_results')->where('sample_id', $sample->id)->first(['state', 'needs_team', 'harm_if_missed', 'labels', 'answers']);
    }

    public function test_a_different_need_or_harm_is_listed_and_nothing_else_is(): void
    {
        $need = $this->twice(['yes', true], ['no']);
        $harm = $this->twice(['yes', true], ['yes', false]);
        $unclear = $this->twice(['no'], ['unclear']);
        $function = $this->twice(['no', null, ['function' => 'social']], ['no', null, ['function' => 'other']]);
        $addressee = $this->twice(['yes', true, ['addressee' => 'the_team']], ['yes', true, ['addressee' => 'unclear']]);
        $waiting = $this->labelSample($this->round, $this->stratum, [$this->labelMessage($this->labelGroup(), $this->labelPerson(), '2026-12-10', 'x')], needed: 2);
        $this->plantLabel($waiting, $this->one);
        $this->signInWith(['label_rounds.manage']);

        $this->page()->assertCanSeeTableRecords([$need, $harm, $unclear])->assertCanNotSeeTableRecords([$function, $addressee, $waiting])->assertCountTableRecords(3);
    }

    public function test_the_burst_is_shown_with_both_labels_and_no_name(): void
    {
        $sample = $this->twice(['yes', true], ['no', null, ['function' => 'social', 'addressee' => 'a_member']]);
        $this->signInWith(['label_rounds.manage']);
        $words = ['Yes · Harm if missed · Asking or requesting · The team', 'No · Greeting, thanks or chat · Another member'];

        $page = $this->page()->mountTableAction('settle_disagreement', $sample);
        $page->assertMountedActionModalSee([...$words, 'BURSTTEXT', 'Label A', 'Label B', 'Does this need the team?'])
            ->assertMountedActionModalDontSee(['FIRSTLABELLER', 'SECONDLABELLER', 'WRITERNAME', '2026-12-10']);
        $data = json_encode($page->snapshot['data']);
        $this->assertStringNotContainsString('BURSTTEXT', $data);
    }

    public function test_label_a_is_not_always_the_first_person(): void
    {
        $firstIsA = 0;
        foreach (range(1, 20) as $i) {
            $sample = $this->twice(['yes', true], ['no']);
            $labels = app(LabelService::class)->labelsOf($this->round, [$sample])[$sample->id];
            $this->assertCount(2, $labels);
            $this->assertNull($labels[0]->labeller_user_id, 'The person never leaves the service.');
            $firstIsA += $labels[0]->needs_team === 'yes' ? 1 : 0;
            $again = app(LabelService::class)->labelsOf($this->round, [$sample])[$sample->id];
            $this->assertSame($labels[0]->id, $again[0]->id, 'The order is stable.');
        }
        $this->assertGreaterThan(0, $firstIsA);
        $this->assertLessThan(20, $firstIsA);
    }

    public function test_only_a_persons_newest_label_is_shown(): void
    {
        $sample = $this->twice(['yes', true], ['no']);
        $this->plantLabel($sample, $this->one, 'unclear');
        $labels = app(LabelService::class)->labelsOf($this->round, [$sample])[$sample->id];
        $this->assertEqualsCanonicalizing(['no', 'unclear'], array_column($labels, 'needs_team'));
    }

    public function test_a_settlement_decides_the_answer_and_both_labels_and_the_agreement_count_stay(): void
    {
        $sample = $this->twice(['yes', true], ['no']);
        $this->twice(['no'], ['no']);
        $manager = $this->signInWith(['label_rounds.manage']);
        $page = $this->page()->assertSee('Labelled by two people: 1 of 2 agree');
        $page->callTableAction('settle_disagreement', $sample, ['needs_team' => 'yes'])->assertHasTableActionErrors(['harm_if_missed', 'function', 'addressee']);
        $this->assertSame('disagreed', $this->stateOf($sample)->state);

        $page = $this->page()->callTableAction('settle_disagreement', $sample, self::DECISION)->assertHasNoTableActionErrors()->assertNotified('Settled');
        $this->assertEquals((object) ['state' => 'settled', 'needs_team' => 'yes', 'harm_if_missed' => true, 'labels' => 2, 'answers' => 2], $this->stateOf($sample));
        $row = DecisionLabel::where('kind', 'settlement')->sole();
        $this->assertSame([$sample->id, $manager->id], [$row->sample_id, $row->labeller_user_id]);
        $this->assertSame(2, DecisionLabel::where('sample_id', $sample->id)->where('kind', 'label')->count());
        $page->assertCountTableRecords(0)->assertSee('No disagreement is open')->assertSee('Labelled by two people: 1 of 2 agree');
    }

    public function test_what_is_not_a_disagreement_is_refused(): void
    {
        $user = $this->signInWith(['label_rounds.manage']);
        $settled = $this->twice(['yes', true], ['no']);
        $service = app(LabelService::class);
        $service->settle($user, $this->tenant(), $settled->id, self::DECISION);
        $waiting = $this->labelSample($this->round, $this->stratum, [$this->labelMessage($this->labelGroup(), $this->labelPerson(), '2026-12-10', 'x')], needed: 2);
        $theirs = $this->labelRound('ready', ['tenant_id' => $this->tenant('leakage-two')->id]);
        $foreign = $this->twice(['yes', true], ['no'], 'x', $theirs, $this->labelStratum($theirs));
        $agreed = $this->twice(['no'], ['no']);
        $before = DecisionLabel::count();

        foreach ([$settled->id, $waiting->id, $agreed->id, $foreign->id, 2_000_000_000] as $id) {
            try {
                $service->settle($user, $this->tenant(), $id, self::DECISION);
                $this->fail("Settled {$id}.");
            } catch (LabelRefused $e) {
                $this->assertSame(self::GONE, $e->getMessage());
            }
        }
        $this->assertSame($before, DecisionLabel::count());
        $this->page()->mountTableAction('settle_disagreement', $foreign)->assertActionNotMounted();
        $this->assertSame($before, DecisionLabel::count());
    }

    public function test_a_settlement_that_lost_the_race_says_so(): void
    {
        $sample = $this->twice(['yes', true], ['no']);
        $user = $this->signInWith(['label_rounds.manage']);
        $page = $this->page()->mountTableAction('settle_disagreement', $sample)->setTableActionData(self::DECISION);
        $this->round->forceFill(['status' => 'closed', 'closed_at' => now(), 'closed_by_user_id' => $user->id])->saveOrFail();
        $page->callMountedTableAction();
        $this->assertSame(0, DecisionLabel::where('kind', 'settlement')->count());
    }

    public function test_a_labeller_cannot_settle(): void
    {
        $sample = $this->twice(['yes', true], ['no']);
        $labeller = $this->signInWith(['labels.create']);
        $this->page()->assertForbidden();
        $this->expectExceptionObject(new LabelRefused('You cannot label messages here.'));
        app(LabelService::class)->settle($labeller, $this->tenant(), $sample->id, self::DECISION);
    }

    public function test_the_page_reads_nothing_that_moderation_did(): void
    {
        $sample = $this->twice(['yes', true], ['no']);
        $this->signInWith(['label_rounds.manage']);
        DB::flushQueryLog();
        DB::enableQueryLog();
        $this->page()->callTableAction('settle_disagreement', $sample, self::DECISION);
        $queries = strtolower(implode("\n", array_column(DB::getQueryLog(), 'query')));
        DB::disableQueryLog();
        $this->assertStringContainsString('label_strata', $queries);
        foreach (['attention_items', 'moderation_incidents', 'moderation_actions', 'message_classifications', 'message_attention_judgements', '"alerts"', 'model_runs'] as $table) {
            $this->assertStringNotContainsString($table, $queries);
        }
    }
}
