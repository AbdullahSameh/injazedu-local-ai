<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Attributes\Scope;
use Illuminate\Database\Eloquent\Builder;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;
use LogicException;

class AuditEvent extends Model
{
    protected $table = 'audit_events';

    public $timestamps = false;

    protected function casts(): array
    {
        return [
            'metadata' => 'array',
            'occurred_at' => 'datetime',
        ];
    }

    public function tenant(): BelongsTo
    {
        return $this->belongsTo(Tenant::class);
    }

    public function actor(): BelongsTo
    {
        return $this->belongsTo(User::class, 'actor_user_id');
    }

    /**
     * The events of one organisation (PF-M3.2, D-PF-92). This model has no tenant scope, because the platform's history
     * reads every organisation's, so an organisation's screen must read its events through this and nothing else.
     */
    #[Scope]
    protected function forOrganisation(Builder $query, Tenant $organisation): void
    {
        $query->where('tenant_id', $organisation->getKey());
    }

    protected static function booted(): void
    {
        static::updating(function (): void {
            throw new LogicException('audit_events is append-only');
        });

        static::deleting(function (): void {
            throw new LogicException('audit_events is append-only');
        });
    }
}
