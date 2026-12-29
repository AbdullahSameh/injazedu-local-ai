<?php

namespace App\Models;

/** How receiving at one address is, as `ai-api` last saw it (PF-M4b FR-1434). */
class WebhookAddressStatus extends ReportedRow
{
    protected $table = 'webhook_address_status';

    protected $primaryKey = 'address_id';

    protected function casts(): array
    {
        return ['verified_at' => 'datetime', 'last_delivery_at' => 'datetime', 'checked_at' => 'datetime'];
    }
}
