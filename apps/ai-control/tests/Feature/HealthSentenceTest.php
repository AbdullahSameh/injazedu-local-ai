<?php

namespace Tests\Feature;

use App\Support\HealthSentence;
use Illuminate\Support\Carbon;
use Tests\TestCase;

/**
 * PF-M3.2 T1018 (D-PF-88, H1–H4): every part, word, note code, queue and job that `ai-api` can report has an English and an
 * Arabic text here. The lists are read from the Python file that writes the report, so a new code without a sentence fails
 * this test and is named.
 *
 * It needs no database. It is a Feature test because `make check` runs only that suite.
 */
class HealthSentenceTest extends TestCase
{
    private function python(): string
    {
        return file_get_contents(base_path('../ai-api/app/application/health_parts.py'));
    }

    /**
     * The names in one constant of the Python file: the strings of a tuple, or the keys of a dict. A constant given as a
     * name (`STATES` holds `WORKING`, …) is read through that name.
     *
     * @return list<string>
     */
    private function names(string $source, string $constant): array
    {
        $found = preg_match('~^'.$constant.': [^=\n]+ = ([({])(.*?)[)}]\n~ms', $source, $match);
        $this->assertSame(1, $found, "{$constant} was not found in health_parts.py.");
        if ($match[1] === '{') {
            preg_match_all('~^    "([a-z_]+)":~m', $match[2], $keys);

            return $keys[1];
        }
        preg_match_all('~"([a-z_]+)"|\b([A-Z]+)\b~', $match[2], $items, PREG_SET_ORDER);

        return array_map(function (array $item) use ($source): string {
            if ($item[1] !== '') {
                return $item[1];
            }
            $this->assertSame(1, preg_match('~^'.$item[2].' = "([a-z_]+)"$~m', $source, $value), $item[2]);

            return $value[1];
        }, $items);
    }

    /** @return list<string> what the API can report and this panel has no words for, and the other way round */
    private function findings(string $source): array
    {
        $found = [];
        foreach ([
            'PARTS' => HealthSentence::PARTS,
            'STATES' => HealthSentence::STATES,
            'QUEUES' => HealthSentence::QUEUES,
            'JOBS' => HealthSentence::JOBS,
            'NOTE_FIELDS' => HealthSentence::SENTENCES,
        ] as $constant => $words) {
            $names = $this->names($source, $constant);
            foreach (array_diff($names, array_keys($words)) as $name) {
                $found[] = "{$constant}: {$name} has no words";
            }
            foreach (array_diff(array_keys($words), $names) as $name) {
                $found[] = "{$constant}: {$name} is never reported";
            }
        }

        return $found;
    }

    public function test_everything_the_api_can_report_has_words_in_both_languages(): void
    {
        $this->assertSame([], $this->findings($this->python()));

        $arabic = json_decode(file_get_contents(lang_path('ar.json')), true, flags: JSON_THROW_ON_ERROR);
        foreach ([HealthSentence::PARTS, HealthSentence::STATES, HealthSentence::QUEUES, HealthSentence::JOBS, HealthSentence::SENTENCES] as $words) {
            foreach ($words as $code => $english) {
                $this->assertNotSame('', trim($arabic[$english] ?? ''), "{$code} has no Arabic.");
            }
        }
        $this->assertSame(array_keys(HealthSentence::STATES), array_keys(HealthSentence::COLORS));
    }

    public function test_the_order_of_the_parts_and_the_words_is_the_apis(): void
    {
        $this->assertSame($this->names($this->python(), 'PARTS'), array_keys(HealthSentence::PARTS));
        $this->assertSame($this->names($this->python(), 'STATES'), array_keys(HealthSentence::STATES));
    }

    public function test_a_planted_code_part_queue_and_job_are_named(): void
    {
        $planted = strtr($this->python(), [
            "    \"no_answer\": (),\n" => "    \"no_answer\": (),\n    \"disk_full\": (\"count\",),\n",
            // Amended by CM-M1 (2026-12-26, 020 FR-1235): a ninth part, two more queues and a third job.
            // Amended by CM-M2 (2026-12-30, 023 Panel S1): the files are the last part.
            "    \"files\",\n)" => "    \"files\",\n    \"backups\",\n)",
            "    \"moderation_classify\",\n)" => "    \"moderation_classify\",\n    \"generation\",\n)",
            // Amended by DE-M1a (2026-12-25, FR-1132): the scheduler has two jobs.
            // Amended by PF-M4b (2026-12-28, FR-1436): it has four. Amended by CM-M2 (2026-12-30, Panel S2): six.
            "    \"channel_tidy\",\n)" => "    \"channel_tidy\",\n    \"weekly_report\",\n)",
        ]);

        $this->assertSame([
            'PARTS: backups has no words',
            'QUEUES: generation has no words',
            'JOBS: weekly_report has no words',
            'NOTE_FIELDS: disk_full has no words',
        ], $this->findings($planted));
    }

    /** The placeholders of each sentence are filled by the fields the API sends with that code (H3, H4). */
    public function test_each_sentence_uses_exactly_the_fields_its_note_carries(): void
    {
        preg_match('~^NOTE_FIELDS: [^=\n]+ = \{(.*?)^\}$~ms', $this->python(), $block);
        preg_match_all('~^    "([a-z_]+)": \(([^)]*)\),$~m', $block[1], $lines, PREG_SET_ORDER);
        $this->assertCount(count(HealthSentence::SENTENCES), $lines);

        $uses = ['count' => ['count'], 'queue' => ['queue'], 'job' => ['job'], 'age_s' => ['ago', 'duration'], 'oldest_s' => ['duration']];
        foreach ($lines as [, $code, $fields]) {
            preg_match_all('~"([a-z_]+)"~', $fields, $names);
            preg_match_all('~:([a-z]+)~', HealthSentence::SENTENCES[$code], $placeholders);
            foreach ($names[1] as $field) {
                // One pause is like another, so this sentence leaves its number out (the contract's text).
                if ($code !== 'calls_paused') {
                    $this->assertNotSame([], array_intersect($uses[$field], $placeholders[1]), "{$code} does not show {$field}.");
                }
            }
            $filled = array_merge([], ...array_map(fn (string $field): array => $uses[$field], $names[1]));
            $this->assertSame([], array_diff($placeholders[1], $filled), "{$code} has a placeholder without a field.");
        }
    }

    public function test_the_sentences_read_as_the_contract_writes_them(): void
    {
        Carbon::setTestNow('2026-12-24 12:00:00');
        $checkedAt = now()->subSeconds(20);
        $of = fn (array $note): string => HealthSentence::of($note, $checkedAt);

        $this->assertSame('Processes running: 2', $of(['code' => 'processes', 'count' => 2]));
        // The age was measured at the check, 20 seconds ago.
        $this->assertSame('Last asked Telegram 33 seconds ago', $of(['code' => 'last_poll', 'age_s' => 13]));
        $this->assertSame('Daily retention count: last started 16 hours ago', $of(['code' => 'job_started', 'job' => 'retention_daily', 'age_s' => 57890]));
        $this->assertSame('Classification: failed tasks kept for review: 167', $of(['code' => 'tasks_failed', 'queue' => 'moderation_classify', 'count' => 167]));
        $this->assertSame('Main queue: waiting: 3, oldest 20m', $of(['code' => 'tasks_waiting', 'queue' => 'default', 'count' => 3, 'oldest_s' => 1200]));
        $this->assertSame('One call has been running for 6m 40s.', $of(['code' => 'call_stuck', 'age_s' => 400]));

        app()->setLocale('ar');
        $this->assertSame('العمليات العاملة: 2', $of(['code' => 'processes', 'count' => 2]));
        $this->assertSame('التصنيف: مهام فشلت ومحفوظة للمراجعة: 167', $of(['code' => 'tasks_failed', 'queue' => 'moderation_classify', 'count' => 167]));
        $this->assertStringStartsWith('آخر طلب من تيليجرام منذ ', $of(['code' => 'last_poll', 'age_s' => 13]));
    }

    public function test_a_code_from_a_newer_api_is_shown_as_it_is(): void
    {
        $this->assertSame('disk_full', HealthSentence::of(['code' => 'disk_full', 'count' => 3], now()));
        $this->assertSame('backups', HealthSentence::part('backups'));
        $this->assertSame('paused', HealthSentence::state('paused'));
        $this->assertSame('', HealthSentence::of([], now()));
    }

    public function test_the_worst_word_wins_and_a_word_nobody_knows_is_never_working(): void
    {
        $this->assertSame('working', HealthSentence::worst(['working', 'working']));
        $this->assertSame('unknown', HealthSentence::worst(['working', 'unknown', 'working']));
        $this->assertSame('attention', HealthSentence::worst(['unknown', 'attention', 'working']));
        $this->assertSame('stopped', HealthSentence::worst(['stopped', 'attention', 'unknown']));
        $this->assertSame('paused', HealthSentence::worst(['working', 'paused']));
    }
}
