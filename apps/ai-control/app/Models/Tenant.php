<?php

namespace App\Models;

use Filament\Models\Contracts\HasName;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\HasMany;
use Illuminate\Database\Eloquent\Relations\HasOne;

class Tenant extends Model implements HasName
{
    protected $table = 'tenants';

    public $timestamps = false;

    protected function casts(): array
    {
        return [
            'is_synthetic' => 'boolean',
            'created_at' => 'datetime',
        ];
    }

    public function getFilamentName(): string
    {
        return $this->status === 'suspended' ? __(':name (suspended)', ['name' => $this->name]) : $this->name;
    }

    public function getRouteKeyName(): string
    {
        return 'slug';
    }

    public function memberships(): HasMany
    {
        return $this->hasMany(TenantMembership::class);
    }

    public function roles(): HasMany
    {
        return $this->hasMany(TenantRole::class);
    }

    public function features(): HasMany
    {
        return $this->hasMany(TenantFeature::class);
    }

    public function securitySettings(): HasOne
    {
        return $this->hasOne(TenantSecuritySettings::class);
    }

    public function auditEvents(): HasMany
    {
        return $this->hasMany(AuditEvent::class);
    }
}
