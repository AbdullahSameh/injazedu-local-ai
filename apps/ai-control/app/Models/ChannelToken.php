<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Relations\BelongsTo;

/**
 * The place of one access token, of one organisation and one app. A new value keeps the place (PF-M4b FR-1407). When it ends is
 * what Meta said about the value `checked_secret_id` (CM-M2 FR-1554); the worker writes it.
 */
class ChannelToken extends ChannelRow
{
    protected $table = 'channel_tokens';

    protected function casts(): array
    {
        return ['tenant_id' => 'integer', 'created_at' => 'datetime', 'checked_at' => 'datetime', 'expires_at' => 'datetime', 'never_ends' => 'boolean'];
    }

    public function app(): BelongsTo
    {
        return $this->belongsTo(MetaApp::class, 'app_id');
    }
}
