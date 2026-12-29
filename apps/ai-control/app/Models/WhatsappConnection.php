<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Relations\BelongsTo;

/** An account through an app, with the access token for it (PF-M4b FR-1407, FR-1408). */
class WhatsappConnection extends ChannelRow
{
    protected $table = 'whatsapp_connections';

    protected function casts(): array
    {
        return ['for_sending' => 'boolean', 'created_at' => 'datetime', 'ended_at' => 'datetime'];
    }

    public function account(): BelongsTo
    {
        return $this->belongsTo(WhatsappAccount::class, 'whatsapp_account_id');
    }

    public function app(): BelongsTo
    {
        return $this->belongsTo(MetaApp::class, 'app_id');
    }

    public function token(): BelongsTo
    {
        return $this->belongsTo(ChannelToken::class, 'token_id');
    }
}
