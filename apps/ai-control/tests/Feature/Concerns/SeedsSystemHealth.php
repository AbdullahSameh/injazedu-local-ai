<?php

namespace Tests\Feature\Concerns;

use Illuminate\Support\Facades\DB;

/**
 * `ai_control` may only read `system_health` (PF-M3.2, data-model §3), so a test cannot write a report into it. A
 * temporary copy with the same columns and checks stands in front of it, and goes with the test's transaction.
 */
trait SeedsSystemHealth
{
    /** Amended by CM-M1 (2026-12-26, 020 FR-1235): `messaging`. Amended by PF-M4a (2026-12-27, 021 FR-1323): `ingress`.
     *  Amended by CM-M2 (2026-12-30, 023 Panel S1): `files`. */
    protected const PARTS = ['database', 'redis', 'worker', 'classifier', 'scheduler', 'queues', 'model', 'telegram', 'ingress', 'messaging', 'files'];

    protected function emptyHealthReport(): void
    {
        DB::statement('DROP TABLE IF EXISTS pg_temp.system_health');
        DB::statement('CREATE TEMP TABLE system_health (LIKE public.system_health INCLUDING ALL)');
    }

    /**
     * A report of all the parts, checked $age seconds ago. $parts gives a part its word and notes; the others work.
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
