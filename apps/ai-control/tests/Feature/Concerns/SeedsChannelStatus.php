<?php

namespace Tests\Feature\Concerns;

use Illuminate\Support\Facades\DB;

/**
 * What the services report about addresses and secrets (PF-M4b FR-1434, FR-1435). `ai_control` may only read these two tables,
 * so temporary copies stand in front of them, as in `SeedsSystemHealth`, and the view of a number's steps is made again over
 * them. They go with the test's transaction.
 */
trait SeedsChannelStatus
{
    protected function emptyChannelStatus(): void
    {
        $view = DB::scalar("SELECT pg_get_viewdef('public.channel_readiness'::regclass)");
        foreach (['webhook_address_status', 'vault_checks'] as $table) {
            DB::statement("DROP TABLE IF EXISTS pg_temp.{$table} CASCADE");
            DB::statement("CREATE TEMP TABLE {$table} (LIKE public.{$table} INCLUDING ALL)");
        }
        DB::statement("CREATE TEMP VIEW channel_readiness AS {$view}");
    }

    /** @param array<string, int|string|null> $more */
    protected function addressStatus(int $addressId, int $age = 0, bool $verified = true, array $more = []): void
    {
        DB::table('webhook_address_status')->where('address_id', $addressId)->delete();
        DB::table('webhook_address_status')->insert([
            'address_id' => $addressId,
            'verified_at' => $verified ? now()->subHour() : null,
            'checked_at' => now()->subSeconds($age),
            ...$more,
        ]);
    }

    protected function vaultCheck(int $secretId, string $reader, bool $opens = true, int $age = 0): void
    {
        DB::table('vault_checks')->where('secret_id', $secretId)->where('reader', $reader)->delete();
        DB::table('vault_checks')->insert([
            'secret_id' => $secretId, 'reader' => $reader, 'opens' => $opens, 'checked_at' => now()->subSeconds($age),
        ]);
    }
}
