<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;
use Illuminate\Database\Eloquent\Relations\HasMany;
use LogicException;

/**
 * One of an organisation's roles (data-model §5). `template` names a starting role (`owner`, `admin`,
 * `agent`, `telegram_moderator`) and is null for a custom one. A role is archived, never deleted.
 */
class TenantRole extends Model
{
    protected $table = 'tenant_roles';

    public $timestamps = false;

    protected function casts(): array
    {
        return [
            'created_at' => 'datetime',
            'archived_at' => 'datetime',
        ];
    }

    public function tenant(): BelongsTo
    {
        return $this->belongsTo(Tenant::class);
    }

    public function capabilities(): HasMany
    {
        return $this->hasMany(TenantRoleCapability::class, 'role_id');
    }

    public function memberships(): HasMany
    {
        return $this->hasMany(TenantMembership::class, 'role_id');
    }

    public function createdBy(): BelongsTo
    {
        return $this->belongsTo(User::class, 'created_by_user_id');
    }

    /** The name to show: a starting role's name is translated, a custom one is shown as typed. */
    public function label(): string
    {
        return $this->isStarting() ? __($this->name) : $this->name;
    }

    public function isStarting(): bool
    {
        return $this->template !== null;
    }

    public function isArchived(): bool
    {
        return $this->archived_at !== null;
    }

    protected static function booted(): void
    {
        static::deleting(function (): void {
            throw new LogicException('A role is archived, never deleted.');
        });
    }
}
