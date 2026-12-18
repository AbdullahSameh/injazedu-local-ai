<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

class TenantRolePermission extends Model
{
    protected $table = 'tenant_role_permissions';

    public $timestamps = false;

    protected function casts(): array
    {
        return [
            'granted' => 'boolean',
            'updated_at' => 'datetime',
        ];
    }

    public function tenant(): BelongsTo
    {
        return $this->belongsTo(Tenant::class);
    }

    public function capability(): BelongsTo
    {
        return $this->belongsTo(Capability::class, 'capability_key');
    }

    public function updatedBy(): BelongsTo
    {
        return $this->belongsTo(User::class, 'updated_by_user_id');
    }
}
