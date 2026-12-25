<?php

namespace Tests\Feature;

use App\Filament\Pages\Labelling;
use App\Models\DecisionLabel;
use App\Models\LabelRound;
use App\Models\LabelSample;
use App\Models\TelegramChat;
use App\Models\TelegramUser;
use App\Models\User;
use App\Services\LabelRefused;
use App\Services\LabelService;
use App\Support\LabelBurst;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use InvalidArgumentException;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use LogicException;
use Tests\Feature\Concerns\SeedsLabelRounds;
use Tests\Support\SignsIn;
use Tests\TestCase;

/** DE-M1a T1125 (FR-1113…FR-1120, SC-1106; contracts/labelling.md B3–B5, Q, V): what the page shows, asks and writes. */
class LabellingPageTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsLabelRounds;
    use SignsIn;

    private const NO = ['needs_team' => 'no', 'function' => 'social', 'addressee' => 'unclear'];

    private const CLOSED = 'The round was closed. Your label was not saved.';

    private TelegramChat $group;

    private TelegramUser $writer;

    private LabelRound $round;

    private int $stratum;

    protected function setUp(): void
    {
        parent::setUp();
        $this->shadowLabelTables();
        $this->group = $this->labelGroup();
        $this->writer = $this->labelPerson();
        $this->round = $this->labelRound('ready', ['group_id' => $this->group->id]);
        $this->stratum = $this->labelStratum($this->round, sampled: 50);
    }

    private function burst(string $text = 'سؤال', int $needed = 1, ?LabelRound $round = null, ?int $stratum = null): LabelSample
    {
        return $this->labelSample($round ?? $this->round, $stratum ?? $this->stratum, [$this->labelMessage($this->group, $this->writer, '2026-12-10 10:00', $text)], needed: $needed);
    }

    private function page(): Testable
    {
        return Livewire::test(Labelling::class);
    }

    private function service(): LabelService
    {
        return app(LabelService::class);
    }

    private function closeRound(): void
    {
        $this->round->forceFill(['status' => 'closed', 'closed_at' => now(), 'closed_by_user_id' => User::factory()->create()->id])->saveOrFail();
    }

    private function assertRefused(callable $save, string $message): void
    {
        $before = DecisionLabel::count();
        try {
            $save();
            $this->fail('A label was saved.');
        } catch (LabelRefused $e) {
            $this->assertSame($message, $e->getMessage());
        }
        $this->assertSame($before, DecisionLabel::count());
    }

    public function test_the_messages_stand_in_order_with_role_minutes_and_text(): void
    {
        $say = fn (?TelegramUser $who, string $at, ?string $text, array $more = []) => $this->labelMessage($this->group, $who, $at, $text, $more);
        $moderator = $say($this->labelPerson(), '2026-12-07 10:00', 'old answer', ['is_from_moderator' => true]);
        $earlier = [
            $say($this->labelPerson(['is_bot' => true]), '2026-12-10 09:51:30', 'from a bot'),
            $say(null, '2026-12-10 09:52', 'from the channel'),
            $say($this->writer, '2026-12-10 09:58:01', 'from the writer'),
            $say($this->labelPerson(), '2026-12-10 09:59:30', 'from a member'),
        ];
        $burst = [$say($this->writer, '2026-12-10 10:00', 'first'), $say($this->writer, '2026-12-10 10:01', 'second')];
        $this->labelSample($this->round, $this->stratum, $burst, [$moderator], $earlier);
        $this->signInWith(['labels.create']);

        $this->page()->assertSeeInOrder([
            'What was said before', 'Bot', '8 min before', 'from a bot', 'Member', '8 min before', 'from the channel',
            'Writer', '1 min before', 'from the writer', 'Member', '0 min before', 'from a member',
            'It replies to', 'Moderator', '4320 min before', 'old answer',
            'The messages to label', 'Writer', 'first', 'Writer', 'second',
        ]);
    }

    public function test_a_reply_to_something_written_during_the_burst_is_never_a_negative_number(): void
    {
        $first = $this->labelMessage($this->group, $this->writer, '2026-12-10 10:00', 'one');
        $between = $this->labelMessage($this->group, $this->labelPerson(), '2026-12-10 10:01', 'between');
        $second = $this->labelMessage($this->group, $this->writer, '2026-12-10 10:01:20', 'two');
        $burst = LabelBurst::of($this->labelSample($this->round, $this->stratum, [$first, $second], [$between]));
        $this->assertSame([0], array_column($burst->repliedTo, 'minutes'));
        $this->assertSame([null, null], array_column($burst->messages, 'minutes'));
    }

    public function test_media_and_removed_text_are_said_in_words(): void
    {
        foreach ([
            ['photo', 'Photo (not shown)'], ['video', 'Video (not shown)'], ['animation', 'Video (not shown)'], ['voice', 'Voice note (not shown)'],
            ['document', 'File (not shown)'], ['sticker', 'Sticker (not shown)'], ['poll', 'Attachment (not shown)'], ['other', 'Attachment (not shown)'],
        ] as [$kind, $words]) {
            $burst = LabelBurst::of($this->labelSample($this->round, $this->stratum, [$this->labelMessage($this->group, $this->writer, '2026-12-10', 'a caption', ['media_kind' => $kind])]));
            $this->assertSame([$words, 'a caption'], [$burst->messages[0]['note'], $burst->messages[0]['text']], $kind);
        }
        foreach ([null, 'photo'] as $kind) {
            $removed = $this->labelMessage($this->group, $this->writer, '2026-12-10', null, ['media_kind' => $kind, 'text_purged_at' => now()]);
            $burst = LabelBurst::of($this->labelSample($this->round, $this->stratum, [$removed]));
            $this->assertSame(['Text removed', null], [$burst->messages[0]['note'], $burst->messages[0]['text']]);
        }
    }

    public function test_text_is_escaped_keeps_its_lines_and_direction_and_links_nothing(): void
    {
        $this->burst("<script>alert('x')</script>\nhttps://example.test/a");
        $this->signInWith(['labels.create']);
        $html = $this->page()->html();
        $this->assertStringContainsString("&lt;script&gt;alert(&#039;x&#039;)&lt;/script&gt;\nhttps://example.test/a</div>", $html);
        $this->assertStringContainsString('<div dir="auto" style="white-space: pre-wrap;', $html);
        $this->assertStringNotContainsString('href="https://example.test', $html);
    }

    public function test_nothing_is_chosen_and_every_shown_question_is_required(): void
    {
        $this->burst();
        $this->signInWith(['labels.create']);
        $page = $this->page()->assertFormFieldHidden('harm_if_missed');
        $this->assertSame([], array_filter($page->get('answers')));

        $page->call('save')->assertHasFormErrors(['needs_team' => 'required', 'function' => 'required', 'addressee' => 'required']);
        $page->fillForm(['needs_team' => 'yes', 'function' => 'asking', 'addressee' => 'the_team'])->call('save')
            ->assertHasFormErrors(['harm_if_missed' => 'required']);
        $page->fillForm(['function' => 'made_up'])->call('save')->assertHasFormErrors(['function']);
        $this->assertSame(0, DecisionLabel::count());
    }

    public function test_harm_is_asked_after_yes_with_its_meaning_beside_it_and_emptied_when_the_answer_changes(): void
    {
        $sample = $this->burst();
        $this->signInWith(['labels.create']);
        $page = $this->page()->set('answers.needs_team', 'yes')->assertFormFieldVisible('harm_if_missed');
        $this->assertSame(2, substr_count($page->html(), 'Imagine that nobody answers for a day'), 'Once in the guide, once beside the question.');
        $page->set('answers.harm_if_missed', 'yes')->set('answers.needs_team', 'unclear')->assertFormFieldHidden('harm_if_missed');
        $this->assertNull($page->get('answers')['harm_if_missed'] ?? null);

        // A harm that a browser sends without a Yes is dropped.
        $page->set('answers.harm_if_missed', 'yes')->set('answers.function', 'asking')->set('answers.addressee', 'the_team')->call('save')->assertHasNoFormErrors();
        $label = DecisionLabel::sole();
        $this->assertSame([$sample->id, 'label', 'unclear', null, 'asking', 'the_team'], [$label->sample_id, $label->kind, $label->needs_team, $label->harm_if_missed, $label->function, $label->addressee]);
    }

    public function test_a_save_writes_one_row_and_moves_to_the_next_burst_with_nothing_chosen(): void
    {
        [$a, $b] = [$this->burst('one'), $this->burst('two')];
        $user = $this->signInWith(['labels.create']);
        $page = $this->page()->assertSee('You have labelled 0 in this round.')->assertSee('Still waiting for a label: 2');
        $first = $page->get('sampleId');

        $page->fillForm(['needs_team' => 'yes', 'harm_if_missed' => 'yes', 'function' => 'informing', 'addressee' => 'the_team'])->call('save');
        $label = DecisionLabel::sole();
        $this->assertSame([$first, $user->id, true, $this->tenant()->id], [$label->sample_id, $label->labeller_user_id, $label->harm_if_missed, $label->tenant_id]);
        $page->assertSee('You have labelled 1 in this round.')->assertSee('Still waiting for a label: 1');
        $this->assertSame($first === $a->id ? $b->id : $a->id, $page->get('sampleId'));
        $this->assertSame([], array_filter($page->get('answers')));

        $page->fillForm(self::NO)->call('save')->assertSee('Nothing is left for you');
        $this->assertSame(2, DecisionLabel::count());
    }

    public function test_the_order_is_stable_for_one_person_and_differs_between_people(): void
    {
        foreach (range(1, 12) as $i) {
            $this->burst("text {$i}");
        }
        $order = function (User $user): array {
            $all = [];
            while ($next = $this->service()->next($user, $this->round)) {
                $this->assertSame($next->id, $this->service()->next($user, $this->round)->id);
                $all[] = $next->id;
                $this->plantLabel($next, $user);
            }
            DecisionLabel::query()->toBase()->where('labeller_user_id', $user->id)->delete();

            return $all;
        };
        [$one, $two] = [User::factory()->create(), User::factory()->create()];
        $this->assertCount(12, $order($one));
        $this->assertSame($order($one), $order($one));
        $this->assertNotSame($order($one), $order($two));
        $this->assertEqualsCanonicalizing($order($one), $order($two));
    }

    public function test_a_burst_that_needs_two_is_offered_to_a_second_person_and_not_to_a_third(): void
    {
        $single = $this->burst('single');
        $double = $this->burst('double', needed: 2);
        $people = User::factory()->count(3)->create();
        $this->plantLabel($single, $people[0]);
        $this->plantLabel($double, $people[0]);
        $this->assertNull($this->service()->next($people[0], $this->round));
        $this->assertSame($double->id, $this->service()->next($people[1], $this->round)->id);
        $this->assertSame(['mine' => 2, 'waiting' => 1], $this->service()->progress($people[0], $this->round));
        // The same person twice is still one person.
        $this->plantLabel($double, $people[0], 'yes', true);
        $this->assertSame($double->id, $this->service()->next($people[1], $this->round)->id);
        $this->plantLabel($double, $people[1]);
        $this->assertNull($this->service()->next($people[2], $this->round));
    }

    public function test_two_people_who_save_the_same_burst_both_keep_their_label(): void
    {
        $this->burst();
        $first = $this->signInWith(['labels.create']);
        $theirs = $this->page()->fillForm(self::NO);
        $second = $this->signInWith(['labels.create']);
        $this->page()->fillForm(self::NO)->call('save');
        $this->actingAs($first);
        $theirs->call('save')->assertSee('Nothing is left for you');
        $this->assertEqualsCanonicalizing([$first->id, $second->id], DecisionLabel::pluck('labeller_user_id')->all());
    }

    public function test_the_last_label_is_corrected_with_a_new_row(): void
    {
        [$a, $b] = [$this->burst('one'), $this->burst('two')];
        $user = $this->signInWith(['labels.create']);
        $page = $this->page()->assertActionHidden('correct_last_label');
        $first = $page->get('sampleId');
        $page->fillForm(['needs_team' => 'yes', 'harm_if_missed' => 'no', 'function' => 'asking', 'addressee' => 'the_team'])->call('save');

        $page->callAction('correct_last_label');
        $this->assertSame($first, $page->get('sampleId'));
        $page->assertFormSet(['needs_team' => 'yes', 'harm_if_missed' => 'no', 'function' => 'asking', 'addressee' => 'the_team']);
        $page->set('answers.needs_team', 'no')->call('save')->assertHasNoFormErrors();
        $this->assertSame(['yes', 'no'], DecisionLabel::where('sample_id', $first)->orderBy('id')->pluck('needs_team')->all());
        $this->assertSame($first === $a->id ? $b->id : $a->id, $page->get('sampleId'), 'It goes on with what is left.');
        $page->assertSee('You have labelled 1 in this round.');
        $this->assertSame('no', $this->service()->correctable($user, $this->round)->needs_team);
    }

    public function test_a_settled_burst_is_neither_offered_nor_corrected_nor_labelled(): void
    {
        $sample = $this->burst(needed: 2);
        $user = $this->signInWith(['labels.create']);
        $page = $this->page()->fillForm(self::NO);
        $this->plantLabel($sample, $user);
        $this->assertNotNull($this->service()->correctable($user, $this->round));
        $this->plantLabel($sample, User::factory()->create(), attributes: ['kind' => 'settlement']);

        $this->assertNull($this->service()->correctable($user, $this->round));
        $this->assertNull($this->service()->next(User::factory()->create(), $this->round));
        $page->call('save')->assertNotified('These messages need no label any more. Your label was not saved.')->assertActionHidden('correct_last_label');
        $this->assertSame(2, DecisionLabel::count());
    }

    public function test_a_round_closed_meanwhile_takes_nothing_and_says_so(): void
    {
        $this->burst();
        $this->signInWith(['labels.create']);
        $page = $this->page()->fillForm(self::NO);
        $this->closeRound();
        $page->call('save')->assertNotified(self::CLOSED)->assertSee('No round is open');
        $this->assertSame(0, DecisionLabel::count());
    }

    public function test_an_id_of_another_round_another_organisation_or_none_is_refused_alike(): void
    {
        $user = $this->signInWith(['labels.create']);
        $old = $this->labelRound('closed', ['number' => 90]);
        $theirs = $this->labelRound('ready', ['tenant_id' => $this->tenant('leakage-two')->id]);
        $ids = [
            $this->burst(round: $old, stratum: $this->labelStratum($old))->id,
            $this->burst(round: $theirs, stratum: $this->labelStratum($theirs))->id,
            2_000_000_000, 0,
        ];
        foreach ($ids as $id) {
            $this->assertRefused(fn () => $this->service()->save($user, $this->tenant(), $id, self::NO), self::CLOSED);
        }
    }

    public function test_the_service_asks_for_the_permission_and_the_organisation_again(): void
    {
        $id = $this->burst()->id;
        $refused = 'You cannot label messages here.';
        $this->assertRefused(fn () => $this->service()->save($this->signInWith(['label_rounds.manage']), $this->tenant(), $id, self::NO), $refused);
        $this->assertRefused(fn () => $this->service()->save($this->signInAsSuperAdmin(), $this->tenant('leakage-two'), $id, self::NO), $refused);
    }

    public function test_an_incomplete_label_never_passes_the_service(): void
    {
        $id = $this->burst()->id;
        $user = $this->signInWith(['labels.create']);
        foreach ([[], ['needs_team' => 'yes', 'function' => 'asking', 'addressee' => 'the_team'], [...self::NO, 'function' => 'spam'], [...self::NO, 'addressee' => null]] as $answers) {
            try {
                $this->service()->save($user, $this->tenant(), $id, $answers);
                $this->fail('Saved: '.json_encode($answers));
            } catch (InvalidArgumentException) {
                $this->assertSame(0, DecisionLabel::count());
            }
        }
    }

    public function test_the_two_empty_states(): void
    {
        $this->signInWith(['labels.create']);
        $this->page()->assertSee('Nothing is left for you')->assertSee('What still waits needs another person');
        $this->closeRound();
        $this->page()->assertSee('No round is open')->assertSee('When a manager starts a round');
        $this->round = $this->labelRound('requested');
        $this->page()->assertSee('No round is open');
    }

    public function test_the_guide_is_open_on_the_first_visit_of_a_session_only(): void
    {
        $this->burst();
        $this->signInWith(['labels.create']);
        $this->page()->assertSeeHtml('<details  open >')->assertSee('How to label');
        $this->page()->assertDontSeeHtml('<details  open >')->assertSee('How to label');
    }

    public function test_a_label_is_never_changed_or_deleted_in_code(): void
    {
        $this->plantLabel($this->burst(), User::factory()->create());
        $label = DecisionLabel::sole();
        foreach ([fn () => $label->forceFill(['needs_team' => 'unclear'])->save(), fn () => $label->delete()] as $change) {
            try {
                $change();
                $this->fail('A label changed.');
            } catch (LogicException $e) {
                $this->assertSame('decision_labels is append-only', $e->getMessage());
            }
        }
    }
}
