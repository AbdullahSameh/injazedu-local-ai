<?php

namespace App\Models;

/** A number on Meta's list of an account (CM-M2 FR-1505). The worker writes it and the panel only reads it. */
class MetaNumber extends ChannelRow
{
    protected $table = 'meta_numbers';

    protected function casts(): array
    {
        return [
            'unlimited' => 'boolean', 'registered' => 'boolean', 'listed' => 'boolean', 'blocked_since' => 'datetime',
            'seen_at' => 'datetime',
        ];
    }

    /** As Meta shows it. Its name there is only a help, so it stands behind. */
    public function title(): string
    {
        return implode(' · ', array_filter([$this->display_phone ?? $this->external_id, $this->verified_name], filled(...)));
    }

    public function isBlocked(): bool
    {
        return $this->blocked_reason !== null || ! $this->listed;
    }
}
