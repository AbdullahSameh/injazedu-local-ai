<?php

namespace Tests\Feature;

use App\Filament\Pages\Labelling;
use App\Models\LabelSample;
use App\Models\ModelProfile;
use App\Models\TelegramChat;
use App\Models\TelegramMessage;
use App\Models\User;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Livewire\Features\SupportLockedProperties\CannotUpdateLockedPropertyException;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use ReflectionClass;
use ReflectionProperty;
use Tests\Feature\Concerns\SeedsLabelRounds;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * DE-M1a T1124 (FR-1115, SC-1104; contracts/labelling.md B1–B6). Everything the system did with a burst is planted around it,
 * with words nobody would write. None of them is in the page, in the data a browser holds, or in a query of the page.
 */
class LabellingBlindTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsLabelRounds;
    use SignsIn;

    /** B6. `label_strata` as well: the stratum says what the rules did. */
    private const FORBIDDEN = [
        'attention_items', 'moderation_incidents', 'moderation_actions', 'message_classifications',
        'message_attention_judgements', 'alerts', 'model_runs', 'label_strata',
    ];

    private TelegramChat $group;

    private TelegramMessage $question;

    private LabelSample $sample;

    /** @var list<string> what no page may carry */
    private array $hints = [
        'LATERTEXT', 'WRITERNAME', 'writer_handle', 'MODNAME', 'mod_handle', 'GROUPTITLE', 'SECONDLABELLER', 'PROBECATEGORY', 'classify_probe', 'attention_probe',
        'open_exchange', 'open_rest', 'Rules open', 'MODELNAME',
    ];

    protected function setUp(): void
    {
        parent::setUp();
        $this->shadowLabelTables();
        $this->group = $this->labelGroup(['title' => 'GROUPTITLE']);
        $writer = $this->labelPerson(['display_name' => 'WRITERNAME', 'username' => 'writer_handle']);
        $moderator = $this->labelPerson(['display_name' => 'MODNAME', 'username' => 'mod_handle']);
        $before = $this->labelMessage($this->group, $moderator, '2026-12-10 09:55', 'EARLIERTEXT', ['is_from_moderator' => true]);
        $this->question = $this->labelMessage($this->group, $writer, '2026-12-10 10:00', 'BURSTTEXT');
        $this->labelMessage($this->group, $moderator, '2026-12-10 10:03', 'LATERTEXT', ['is_from_moderator' => true, 'reply_to_message_id' => $this->question->message_id]);
        $round = $this->labelRound('ready', ['group_id' => $this->group->id]);
        $stratum = $this->labelStratum($round, 'open_exchange', sampled: 2);
        $this->sample = $this->labelSample($round, $stratum, [$this->question], earlier: [$before], needed: 2);
        $this->plantOutcomes($this->sample);
        // Someone else's label on it, which the burst still waits after.
        $this->plantLabel($this->sample, User::factory()->create(['name' => 'SECONDLABELLER']), 'unclear', attributes: ['function' => 'offering']);
    }

    /** What the system did with the message: an item, an incident with an action, a classification and a judgement. */
    private function plantOutcomes(LabelSample $sample): void
    {
        $message = ['telegram_chat_id' => $this->group->id, 'telegram_message_id' => $this->question->message_id];
        $profile = fn (string $role): int => ModelProfile::forceCreate([
            'name' => 'MODELNAME-'.$role, 'provider' => 'fake', 'model' => 'MODELNAME', 'role' => $role, 'params' => '[]', 'is_active' => false,
        ])->id;
        DB::table('attention_items')->insert([...$message, 'opened_at' => $this->question->sent_at, 'source' => 'rule', 'rule_version' => 1, 'status' => 'dismissed', 'closed_at' => now(), 'close_reason' => 'member_discussion']);
        $incident = DB::table('moderation_incidents')->insertGetId([...$message, 'source' => 'operator', 'category' => 'SPAM_OR_AD', 'severity' => 'high', 'detected_at' => now(), 'opened_at' => now(), 'opened_by_user_id' => User::factory()->create()->id]);
        $rule = DB::table('alert_rules')->insertGetId(['trigger' => 'incident_flagged', 'telegram_chat_id' => $this->group->id, 'is_enabled' => false]);
        DB::table('alerts')->insert([
            'alert_rule_id' => $rule, 'trigger' => 'incident_flagged', 'telegram_chat_id' => $this->group->id, 'subject_type' => 'incident', 'subject_id' => $incident,
            'repeat_index' => 0, 'dedupe_key' => "probe:{$incident}", 'rule_values' => '[]', 'qualified_at' => now(), 'delivery_status' => 'sent',
            'sent_chat_id' => -1, 'sent_message_id' => 1,
        ]);
        DB::table('message_classifications')->insert([
            ...$message, 'model_profile_id' => $profile('moderation'), 'prompt_version' => 'classify_probe', 'taxonomy_version' => 1, 'category' => 'QUESTION_COURSE',
            'needs_response' => true, 'needs_moderation' => false, 'severity' => 'none', 'confidence' => '0.937', 'path' => 'live', 'route' => 'none',
            'confidence_floor' => '0.600', 'incident_threshold' => '0.850', 'is_current' => true,
        ]);
        DB::table('message_attention_judgements')->insert([
            ...$message, 'model_profile_id' => $profile('attention'), 'prompt_version' => 'attention_probe', 'intent' => 'asking', 'needs_response' => true,
            'path' => 'live', 'is_current' => true, 'created_at' => now(),
        ]);
    }

    /** @return list<string> the forbidden tables and hints one step of the page touched */
    private function findings(callable $step): array
    {
        DB::flushQueryLog();
        DB::enableQueryLog();
        /** @var Testable $page */
        $page = $step();
        $queries = strtolower(implode("\n", array_column(DB::getQueryLog(), 'query')));
        DB::disableQueryLog();

        $data = json_encode($page->snapshot['data'], JSON_UNESCAPED_UNICODE);
        $found = array_filter(self::FORBIDDEN, fn (string $table): bool => str_contains($queries, $table));
        foreach ($this->hints as $hint) {
            if (str_contains($page->html(), $hint) || str_contains($data, $hint)) {
                $found[] = $hint;
            }
        }
        foreach (['BURSTTEXT', 'EARLIERTEXT'] as $text) {
            if (str_contains($data, $text)) {
                $found[] = "{$text} in the snapshot";
            }
        }

        return array_values($found);
    }

    public function test_no_step_of_the_page_shows_carries_or_reads_a_hint(): void
    {
        $this->signInWith(['labels.create', 'attention.view', 'incidents.view', 'label_rounds.manage']);
        $page = null;

        $this->assertSame([], $this->findings(function () use (&$page): Testable {
            return $page = Livewire::test(Labelling::class)->assertSee('BURSTTEXT')->assertSee('EARLIERTEXT');
        }), 'opening');
        $this->assertSame([], $this->findings(fn (): Testable => $page->set('answers.needs_team', 'yes')), 'an answer');
        $this->assertSame([], $this->findings(fn (): Testable => $page->call('save')->assertHasFormErrors(['harm_if_missed', 'function', 'addressee'])), 'a validation error');
        $this->assertSame([], $this->findings(fn (): Testable => $page
            ->fillForm(['needs_team' => 'yes', 'harm_if_missed' => 'no', 'function' => 'asking', 'addressee' => 'the_team'])->call('save')->assertHasNoFormErrors()), 'a save');
        $this->assertSame(2, DB::table('decision_labels')->count());
        // Its two labels now differ. The page says nothing of it.
        $this->assertSame('disagreed', DB::table('decision_label_results')->where('sample_id', $this->sample->id)->value('state'));
        $page->assertSee('Nothing is left for you');
        $this->assertSame([], $this->findings(fn (): Testable => $page->callAction('correct_last_label')->assertSee('BURSTTEXT')), 'a correction');
    }

    public function test_the_whole_document_carries_no_hint_either(): void
    {
        $this->signInWith(['labels.create']);
        $html = $this->get('/admin/injazedu/labelling')->assertOk()->assertSee('BURSTTEXT')->getContent();
        foreach ($this->hints as $hint) {
            $this->assertStringNotContainsString($hint, $html);
        }
        $this->assertStringNotContainsString('2026-12-10', $html, 'B4: no date');
        $this->assertStringNotContainsString('10:00', $html, 'B4: no clock');
    }

    /** The finder itself works: a page that read an item, or printed a hint, would be named. */
    public function test_a_planted_leak_is_named(): void
    {
        $this->signInWith(['labels.create']);
        $this->hints[] = 'BURSTTEXT';
        $this->assertSame(['attention_items', 'BURSTTEXT'], $this->findings(function (): Testable {
            DB::table('attention_items')->count();

            return Livewire::test(Labelling::class);
        }));
    }

    public function test_the_page_declares_only_the_sample_and_the_answers_as_data(): void
    {
        $own = array_filter(
            (new ReflectionClass(Labelling::class))->getProperties(ReflectionProperty::IS_PUBLIC),
            fn (ReflectionProperty $p): bool => ! $p->isStatic() && $p->getDeclaringClass()->getName() === Labelling::class
                && ! collect(class_uses_recursive(Labelling::class))->contains(fn (string $trait): bool => property_exists($trait, $p->getName())),
        );
        $this->assertSame(['sampleId', 'answers'], array_values(array_map(fn (ReflectionProperty $p): string => $p->getName(), $own)));
    }

    public function test_a_browser_cannot_change_which_burst_it_labels(): void
    {
        $this->signInWith(['labels.create']);
        $this->expectException(CannotUpdateLockedPropertyException::class);
        Livewire::test(Labelling::class)->set('sampleId', $this->sample->id + 1);
    }
}
