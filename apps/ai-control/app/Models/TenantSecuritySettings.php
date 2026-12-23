<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

/** An organisation's sign-in minimum (data-model §10). */
class TenantSecuritySettings extends Model
{
    protected $table = 'tenant_security_settings';

    public $timestamps = false;

    protected function casts(): array
    {
        return [
            'platform_min_level' => 'integer',
            'own_min_level' => 'integer',
            'updated_at' => 'datetime',
        ];
    }

    public function tenant(): BelongsTo
    {
        return $this->belongsTo(Tenant::class);
    }

    /** The organisation's minimum: the higher of the platform's and its own choice (FR-934). */
    public function effectiveMinLevel(): int
    {
        return max($this->platform_min_level, $this->own_min_level ?? 0);
    }
}
