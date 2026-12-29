<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Relations\BelongsTo;
use Illuminate\Database\Eloquent\Relations\HasMany;

/**
 * A WhatsApp Business Account of one organisation (PF-M4b FR-1406). It counts only when a super admin has confirmed it. From then
 * on it belongs to this organisation for ever: the database refuses to change whose it is, its ID and its confirmation
 * (D-PF-161). It can be suspended. `in_use`, which the database works out, is confirmed and not suspended.
 */
class WhatsappAccount extends ChannelRow
{
    protected $table = 'whatsapp_accounts';

    protected function casts(): array
    {
        return ['in_use' => 'boolean', 'confirmed_at' => 'datetime', 'suspended_at' => 'datetime', 'created_at' => 'datetime'];
    }

    public function isConfirmed(): bool
    {
        return $this->confirmed_at !== null;
    }

    public function isSuspended(): bool
    {
        return $this->suspended_at !== null;
    }

    public function tenant(): BelongsTo
    {
        return $this->belongsTo(Tenant::class);
    }

    public function numbers(): HasMany
    {
        return $this->hasMany(ChannelNumber::class, 'whatsapp_account_id');
    }

    public function connections(): HasMany
    {
        return $this->hasMany(WhatsappConnection::class, 'whatsapp_account_id');
    }
}
