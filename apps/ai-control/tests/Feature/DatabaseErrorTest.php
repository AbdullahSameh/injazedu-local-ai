<?php

namespace Tests\Feature;

use App\Models\ChannelNumber;
use App\Services\TestMessageService;
use App\Support\DatabaseError;
use ErrorException;
use Illuminate\Contracts\Debug\ExceptionHandler;
use Illuminate\Database\QueryException;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Log\Events\MessageLogged;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Event;
use RuntimeException;
use Tests\TestCase;
use Throwable;

/**
 * CM-M3 T1717 (FR-1648, F195, D-CM-118; specs/024 contracts/working-together.md S3). An error of the database holds what somebody typed or
 * looked for, and Laravel would write it into the log.
 */
class DatabaseErrorTest extends TestCase
{
    use DatabaseTransactions;

    private const WORD = '+966500000001';

    private function failing(string $sql, array $values = []): QueryException
    {
        try {
            DB::transaction(fn () => DB::select($sql, $values));
        } catch (QueryException $e) {
            return $e;
        }
        $this->fail('The database took it.');
    }

    /** @return list<array{0: string, 1: array<string, mixed>}> */
    private function logged(Throwable $e): array
    {
        $lines = [];
        Event::listen(function (MessageLogged $line) use (&$lines): void {
            $lines[] = [$line->message, $line->context];
        });
        app(ExceptionHandler::class)->report($e);

        return $lines;
    }

    public function test_the_log_gets_the_kind_and_the_place_and_no_word_of_it(): void
    {
        $e = $this->failing('SELECT ?::bigint', [self::WORD.'x']);
        $this->assertStringContainsString(self::WORD, $e->getMessage());
        foreach ([$e, new ErrorException($e->getMessage().' (View: inbox.blade.php)', previous: $e)] as $thrown) {
            $lines = $this->logged($thrown);
            $this->assertCount(1, $lines);
            $this->assertSame('The database refused or failed.', $lines[0][0]);
            $this->assertSame(['sqlstate' => '22P02', 'rule' => null, 'kind' => $thrown::class], array_slice($lines[0][1], 0, 3));
            $this->assertStringNotContainsString(self::WORD, json_encode($lines, JSON_THROW_ON_ERROR));
        }
    }

    /** The place is the line of ours that asked. */
    public function test_a_search_that_fails_does_not_name_whom_somebody_looked_for(): void
    {
        $number = (new ChannelNumber)->forceFill(['id' => 1, 'tenant_id' => 1]);
        try {
            DB::transaction(fn () => app(TestMessageService::class)->people($number, true, self::WORD."\xff"));
            $this->fail('The database took it.');
        } catch (QueryException $e) {
            [[$text, $context]] = $this->logged($e);
        }
        $this->assertSame('The database refused or failed.', $text);
        $this->assertMatchesRegularExpression('~\Aapp/Services/TestMessageService\.php:\d+\z~', $context['at']);
        $this->assertStringNotContainsString(self::WORD, json_encode($context, JSON_THROW_ON_ERROR));
    }

    public function test_every_other_exception_is_logged_as_before(): void
    {
        $lines = $this->logged($e = new RuntimeException('Something else'));
        $this->assertSame([['Something else', ['exception' => $e]]], $lines);
    }

    public function test_only_the_name_of_our_rule_is_taken_out(): void
    {
        $raise = fn (string $text): ?string => DatabaseError::ruleOf($this->failing("DO $$ BEGIN RAISE EXCEPTION '{$text}'; END $$"));
        $this->assertSame('newer_message', $raise('newer_message'));
        $this->assertNull($raise('The customer wrote newer_message'));
        $label = 'INSERT INTO labels (tenant_id, name, color) VALUES (1, ?, ?)';
        $this->assertSame('labels_color_check', DatabaseError::ruleOf($this->failing($label, ['violates check constraint "newer_message"', 'black'])));
        $this->assertSame('uq_label_name', DatabaseError::ruleOf($this->failing("{$label}, (1, ?, ?)", ['newer_message', 'red', 'newer_message', 'red'])));
        $this->assertNull(DatabaseError::ruleOf($this->failing('SELECT no_such_function(?)', ['newer_message'])));
    }
}
