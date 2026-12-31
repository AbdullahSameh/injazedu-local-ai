<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Relations\BelongsTo;

/**
 * A WhatsApp number (PF-M4b FR-1409): a row of `channel_accounts` of CM-M1, which holds the numbers of every channel. What Meta
 * says about it is a `MetaNumber`; `status` is what a person decided (CM-M2 EC-4).
 */
class ChannelNumber extends ChannelRow
{
    public const PROVIDER = 'whatsapp_cloud';

    /** `restricted` is WhatsApp's word, which only WhatsApp gives. */
    public const STATES = [
        'active' => 'Active', 'paused' => 'Paused', 'restricted' => 'Restricted by WhatsApp', 'disconnected' => 'Disconnected',
    ];

    protected $table = 'channel_accounts';

    protected function casts(): array
    {
        return ['account_in_use' => 'boolean', 'sending_enabled' => 'boolean', 'confirmed_at' => 'datetime', 'created_at' => 'datetime'];
    }

    public function account(): BelongsTo
    {
        return $this->belongsTo(WhatsappAccount::class, 'whatsapp_account_id');
    }

    public function stateLabel(): string
    {
        return __(self::STATES[$this->status] ?? $this->status);
    }
}
