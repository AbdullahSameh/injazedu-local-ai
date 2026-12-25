<?php

namespace Tests\Feature\Concerns;

use Illuminate\Support\Facades\DB;

/**
 * `ai_control` may only read `system_health` (PF-M3.2, data-model §3), so a test cannot write a report into it. A
 * temporary copy with the same columns and checks stands in front of it, and goes with the test's transaction.
 */
trait SeedsSystemHealth
{
    protected const PARTS = ['database', 'redis', 'worker', 'classifier', 'scheduler', 'queues', 'model', 'telegram'];

    protected function emptyHealthReport(): void
    {
        DB::statement('DROP TABLE IF EXISTS pg_temp.system_health');
        DB::statement('CREATE TEMP TABLE system_health (LIKE public.system_health INCLUDING ALL)');
    }

    /**
     * A report of all eight parts, checked $age seconds ago. $parts gives a part its word and notes; the others work.
     *
     * @param  array<string, array{0: string, 1?: list<array<string, mixed>>}>  $parts
     */
    protected function healthReport(array $parts = [], int $age = 0, int $freshFor = 90): void
    {
        $this->emptyHealthReport();
        foreach (array_unique([...self::PARTS, ...array_keys($parts)]) as $part) {
            [$state, $notes] = [...($parts[$part] ?? ['working']), []];
            $this->healthPart($part, $state, $notes, $age, $freshFor);
        }
    }

    /** @param list<array<string, mixed>> $notes */
    protected function healthPart(string $part, string $state, array $notes = [], int $age = 0, int $freshFor = 90): void
    {
        DB::insert(<<<'SQL'
            INSERT INTO system_health (part, state, notes, since, checked_at, fresh_until)
            VALUES (?, ?, ?, now() - make_interval(secs => ?) - interval '2 hours', now() - make_interval(secs => ?), now() - make_interval(secs => ?))
            SQL, [$part, $state, json_encode($notes), $age, $age, $age - $freshFor]);
    }
}
