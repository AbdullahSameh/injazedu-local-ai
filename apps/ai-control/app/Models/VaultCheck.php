<?php

namespace App\Models;

/** Whether a service could open a secret when it last tried (PF-M4b FR-1435). */
class VaultCheck extends ReportedRow
{
    protected $table = 'vault_checks';

    protected $primaryKey = 'secret_id';

    protected function casts(): array
    {
        return ['opens' => 'boolean', 'checked_at' => 'datetime'];
    }
}
