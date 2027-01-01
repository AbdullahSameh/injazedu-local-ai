<?php

namespace Tests\Feature\Concerns;

/**
 * What the services report about addresses and secrets (PF-M4b FR-1434, FR-1435). `ai_control` may only read these two tables.
 *
 * Amended by CM-M2 (2026-12-30): the rows go into the real tables, because the lock on receiving reads them there.
 */
trait SeedsChannelStatus
{
    use WritesForOthers;

    /** @param array<string, int|string|null> $more */
    protected function addressStatus(int $addressId, int $age = 0, bool $verified = true, array $more = []): void
    {
        $this->writeRow('webhook_address_status', [
            'address_id' => $addressId,
            'verified_at' => $verified ? $this->ago(3600) : null,
            'checked_at' => $this->ago($age),
            ...$more,
        ], 'address_id');
    }

    protected function vaultCheck(int $secretId, string $reader, bool $opens = true, int $age = 0): void
    {
        $this->writeRow('vault_checks', [
            'secret_id' => $secretId, 'reader' => $reader, 'opens' => $opens, 'checked_at' => $this->ago($age),
        ], 'secret_id, reader');
    }
}
