<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

/** A row means the role holds the permission; no row means it does not (data-model §6). */
class TenantRoleCapability extends Model
{
    protected $table = 'tenant_role_capabilities';

    public $timestamps = false;

    protected function casts(): array
    {
        return [
            'granted_at' => 'datetime',
        ];
    }

    public function tenant(): BelongsTo
    {
        return $this->belongsTo(Tenant::class);
    }

    public function role(): BelongsTo
    {
        return $this->belongsTo(TenantRole::class, 'role_id');
    }

    public function capability(): BelongsTo
    {
        return $this->belongsTo(Capability::class, 'capability_key');
    }

    public function grantedBy(): BelongsTo
    {
        return $this->belongsTo(User::class, 'granted_by_user_id');
    }
}
