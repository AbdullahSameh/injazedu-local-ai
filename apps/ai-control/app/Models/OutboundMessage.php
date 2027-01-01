<?php

namespace App\Models;

/**
 * A reply on its way out (CM-M1, `outbound_messages`). The function `enqueue_outbound` adds it and the worker says what became of
 * it, so the panel only reads it here. Whoever asks for one names the organisation.
 */
class OutboundMessage extends ChannelRow
{
    protected $table = 'outbound_messages';

    protected function casts(): array
    {
        return ['created_at' => 'datetime', 'finished_at' => 'datetime', 'waiting_since' => 'datetime'];
    }
}
