<?php

namespace Tests\Feature;

use App\Filament\Pages\LabelRounds;
use App\Models\LabelRound;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Livewire\Livewire;
use LogicException;
use Tests\Feature\Concerns\SeedsLabelRounds;
use Tests\Support\SignsIn;
use Tests\TestCase;

/** DE-M1a T1115 (US1, FR-1103, X1): the list of rounds, each state in words, and who may open it. */
class LabelRoundsPageTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsLabelRounds;
    use SignsIn;

    private const ADDRESS = '/admin/injazedu/label-rounds';

    public function test_every_state_and_reason_is_in_words_in_both_languages(): void
    {
        $this->signInWith(['label_rounds.manage']);
        $group = $this->labelGroup(['title' => 'دورة التجربة']);
        foreach ([
            ['closed', [], 'Closed', 'مغلقة'],
            ['failed', ['failure' => 'nothing_to_label'], 'Failed: nothing to label in this period', 'فشلت: لا يوجد ما يُوسم في هذه الفترة'],
            ['failed', ['failure' => 'error'], 'Failed: an error. Start a new round.', 'فشلت: حدث خطأ. ابدأ جولة جديدة.'],
            ['requested', [], 'Waiting to be drawn', 'بانتظار السحب'],
        ] as [$status, $attributes, $english, $arabic]) {
            $round = $this->labelRound($status, ['group_id' => $group->id, ...$attributes]);
            foreach (['en' => $english, 'ar' => $arabic] as $locale => $words) {
                app()->setLocale($locale);
                Livewire::test(LabelRounds::class)->assertTableColumnFormattedStateSet('status', $words, $round)
                    ->assertSee('دورة التجربة')->assertSee('2026-11-26 – 2026-12-23');
            }
        }
        $round->forceFill(['status' => 'ready', 'drawn_at' => now(), 'rule_version' => 1, 'burst_gap_s' => 90, 'without_text' => 0, 'acknowledgements' => 0])->saveOrFail();
        app()->setLocale('en');
        Livewire::test(LabelRounds::class)->assertTableColumnFormattedStateSet('status', 'Ready', $round->refresh())->assertSee("Round {$round->number}");
    }

    public function test_the_list_looks_again_only_while_a_round_waits(): void
    {
        $this->signInWith(['label_rounds.manage']);
        Livewire::test(LabelRounds::class)->assertDontSeeHtml('wire:poll');
        $round = $this->labelRound('requested');
        Livewire::test(LabelRounds::class)->assertSeeHtml('wire:poll.10s');
        $round->forceFill(['status' => 'failed', 'failure' => 'error'])->saveOrFail();
        Livewire::test(LabelRounds::class)->assertDontSeeHtml('wire:poll');
    }

    public function test_an_empty_list_says_what_a_round_is(): void
    {
        $this->signInWith(['label_rounds.manage']);
        Livewire::test(LabelRounds::class)->assertSee('No rounds yet')->assertSee('A round is a fair sample');
    }

    public function test_a_labeller_without_the_permission_is_refused_and_does_not_see_the_menu_item(): void
    {
        $this->signInWith(['labels.create', 'incidents.view']);
        $this->get(self::ADDRESS)->assertForbidden();
        Livewire::test(LabelRounds::class)->assertForbidden();
        $this->get('/admin/injazedu')->assertOk()->assertDontSee(self::ADDRESS);
    }

    public function test_a_holder_sees_the_menu_item(): void
    {
        $this->signInWith(['label_rounds.manage']);
        $this->get('/admin/injazedu')->assertOk()->assertSee(self::ADDRESS);
        $this->get(self::ADDRESS)->assertOk();
    }

    public function test_another_organisations_round_is_not_listed(): void
    {
        $theirs = $this->labelRound('closed', ['tenant_id' => $this->tenant('leakage-two')->id]);
        $ours = $this->labelRound('closed');
        $this->signInWith(['label_rounds.manage']);
        Livewire::test(LabelRounds::class)->assertCanSeeTableRecords([$ours])->assertCanNotSeeTableRecords([$theirs]);
    }

    public function test_a_round_is_never_deleted(): void
    {
        $round = $this->labelRound('closed');
        $this->expectException(LogicException::class);
        LabelRound::findOrFail($round->id)->delete();
    }
}
