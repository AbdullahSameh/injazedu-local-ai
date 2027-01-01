<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Relations\BelongsTo;
use Illuminate\Database\Eloquent\Relations\HasOne;

/**
 * An address that Meta calls (PF-M4b FR-1423). Without an organisation it is the app's main one. While it does not receive, Meta
 * gets an error and tries again (CM-M2 FR-1512).
 */
class WebhookAddress extends ChannelRow
{
    protected $table = 'webhook_addresses';

    protected function casts(): array
    {
        return [
            'enabled' => 'boolean', 'receiving' => 'boolean', 'tenant_id' => 'integer',
            'recheck_requested_at' => 'datetime', 'created_at' => 'datetime',
        ];
    }

    public function app(): BelongsTo
    {
        return $this->belongsTo(MetaApp::class, 'app_id');
    }

    public function status(): HasOne
    {
        return $this->hasOne(WebhookAddressStatus::class, 'address_id');
    }

    /** The organisation whose address it is, or null for the platform's. */
    public function ownerId(): ?int
    {
        return $this->tenant_id ?? $this->app->owner_tenant_id;
    }

    /** contracts/webhook-addresses.md A1. */
    public function url(): string
    {
        return rtrim((string) config('channels.webhook_base_url'), '/')."/webhooks/whatsapp_cloud/{$this->path_key}";
    }
}
