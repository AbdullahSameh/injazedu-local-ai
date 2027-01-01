<?php

namespace App\Models;

/**
 * What Meta last said about an account, asked with the access token of one connection (CM-M2, 023 data-model.md §1). The worker
 * writes it and the panel only reads it.
 */
class MetaConnectionState extends ChannelRow
{
    protected $table = 'meta_connection_state';

    protected function casts(): array
    {
        return [
            'answered_at' => 'datetime', 'tried_at' => 'datetime', 'subscribed' => 'boolean', 'subscribed_at' => 'datetime',
            'blocked_since' => 'datetime', 'payment_needed_since' => 'datetime', 'templates_read_at' => 'datetime',
        ];
    }
}
