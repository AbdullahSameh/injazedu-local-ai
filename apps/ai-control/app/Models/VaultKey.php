<?php

namespace App\Models;

/** The public half of a key. The key script makes them; the panel seals for the current one (PF-M4b, contracts/vault.md K3). */
class VaultKey extends ReportedRow
{
    protected $table = 'vault_keys';
}
