<?php

namespace App\Models;

/** A text that an organisation keeps ready for its replies (CM-M3 FR-1642, `quick_replies`). Archived, never deleted. */
class QuickReply extends ChannelRow
{
    protected $table = 'quick_replies';

    protected function casts(): array
    {
        return ['archived_at' => 'datetime'];
    }
}
