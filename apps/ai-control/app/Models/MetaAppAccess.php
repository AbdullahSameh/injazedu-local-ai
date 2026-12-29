<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Relations\BelongsTo;

/** An organisation's right to use an app. One row for each pair; it can end and be given again (PF-M4b FR-1402). */
class MetaAppAccess extends ChannelRow
{
    protected $table = 'meta_app_access';

    protected function casts(): array
    {
        return ['given_at' => 'datetime', 'ended_at' => 'datetime'];
    }

    public function app(): BelongsTo
    {
        return $this->belongsTo(MetaApp::class, 'app_id');
    }

    public function tenant(): BelongsTo
    {
        return $this->belongsTo(Tenant::class);
    }
}
