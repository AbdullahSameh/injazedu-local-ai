<?php

namespace App\Models;

/**
 * A label that an organisation puts on its conversations (CM-M3 FR-1641, `labels`). Its name is unique, also among archived ones. It is
 * archived and never deleted, because conversations keep it. Whoever reads names the organisation.
 */
class InboxLabel extends ChannelRow
{
    protected $table = 'labels';

    protected function casts(): array
    {
        return ['archived_at' => 'datetime'];
    }
}
