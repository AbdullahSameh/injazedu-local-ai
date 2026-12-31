<?php

namespace Tests\Feature\Concerns;

use Illuminate\Support\Facades\DB;

/**
 * Rows that only the worker or the public service may write, in the test's own transaction (CM-M2 T1511). The two functions exist
 * in the test database alone: `php_seed` adds them as the migrator, and pytest takes them away before it starts.
 */
trait WritesForOthers
{
    /**
     * @param  array<string, mixed>  $row
     * @param  string|null  $key  the columns of a unique key: a row that has them already is changed
     * @return array<string, mixed> the whole row
     */
    protected function writeRow(string $table, array $row, ?string $key = null): array
    {
        return json_decode(DB::selectOne('SELECT test_put(?::regclass, ?::jsonb, ?) AS row', [
            "public.{$table}", json_encode($row, JSON_THROW_ON_ERROR), $key,
        ])->row, true);
    }

    /** @param array<string, mixed> $row */
    protected function changeRow(string $table, int $id, array $row): void
    {
        DB::selectOne('SELECT test_change(?::regclass, ?, ?::jsonb)', ["public.{$table}", $id, json_encode($row, JSON_THROW_ON_ERROR)]);
    }

    protected function ago(int $seconds): string
    {
        return now()->subSeconds($seconds)->format('Y-m-d H:i:s.uP');
    }
}
