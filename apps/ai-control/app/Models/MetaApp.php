<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Relations\BelongsTo;
use Illuminate\Database\Eloquent\Relations\HasMany;
use Illuminate\Database\Eloquent\Relations\HasOne;

/** A Meta app: the platform's, when it has no owner, or one organisation's (PF-M4b FR-1401). */
class MetaApp extends ChannelRow
{
    protected $table = 'meta_apps';

    protected function casts(): array
    {
        return ['enabled' => 'boolean', 'owner_tenant_id' => 'integer', 'created_at' => 'datetime'];
    }

    public function owner(): BelongsTo
    {
        return $this->belongsTo(Tenant::class, 'owner_tenant_id');
    }

    /** Which organisations may use it, and might have used it. */
    public function access(): HasMany
    {
        return $this->hasMany(MetaAppAccess::class, 'app_id');
    }

    public function addresses(): HasMany
    {
        return $this->hasMany(WebhookAddress::class, 'app_id');
    }

    public function mainAddress(): HasOne
    {
        return $this->hasOne(WebhookAddress::class, 'app_id')->whereNull('tenant_id');
    }

    public function connections(): HasMany
    {
        return $this->hasMany(WhatsappConnection::class, 'app_id');
    }

    public function isPlatforms(): bool
    {
        return $this->owner_tenant_id === null;
    }
}
