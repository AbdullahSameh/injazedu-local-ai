<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Attributes\Scope;
use Illuminate\Database\Eloquent\Builder;
use Illuminate\Database\Eloquent\Model;
use LogicException;

/**
 * The present state of one part of the system (PF-M3.2, `specs/018-pf-m3-2-audit-and-health/data-model.md` §1). `ai-api`
 * writes it and the panel only reads it, so `booted()` throws on every write, as `Alert` does. The database refuses it too.
 *
 * The table is owned by Alembic — this model never migrates it.
 */
class SystemHealthPart extends Model
{
    protected $table = 'system_health';

    protected $primaryKey = 'part';

    protected $keyType = 'string';

    public $incrementing = false;

    public $timestamps = false;

    protected function casts(): array
    {
        return [
            'notes' => 'array',
            'since' => 'datetime',
            'checked_at' => 'datetime',
            'fresh_until' => 'datetime',
        ];
    }

    protected static function booted(): void
    {
        foreach (['creating', 'updating', 'deleting'] as $event) {
            static::$event(function (): void {
                throw new LogicException('system_health is read-only in the panel');
            });
        }
    }

    /**
     * The parts of the latest check, while its report still counts (V4). A part that the API stopped reporting keeps an
     * older check, so it is not listed.
     */
    #[Scope]
    protected function reported(Builder $query): void
    {
        $query->whereRaw('checked_at = (SELECT max(checked_at) FROM system_health)')->whereRaw('fresh_until > now()');
    }
}
