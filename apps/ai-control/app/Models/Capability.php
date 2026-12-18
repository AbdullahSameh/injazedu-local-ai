<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\HasMany;
use LogicException;

class Capability extends Model
{
    protected $table = 'capabilities';

    protected $primaryKey = 'key';

    protected $keyType = 'string';

    public $incrementing = false;

    public $timestamps = false;

    protected function casts(): array
    {
        return [
            'is_governance' => 'boolean',
            'sort_order' => 'integer',
        ];
    }

    public function rolePermissions(): HasMany
    {
        return $this->hasMany(TenantRolePermission::class, 'capability_key');
    }

    protected static function booted(): void
    {
        static::saving(function (): void {
            throw new LogicException('capabilities is read-only');
        });

        static::deleting(function (): void {
            throw new LogicException('capabilities is read-only');
        });
    }
}
