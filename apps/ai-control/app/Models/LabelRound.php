<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;
use Illuminate\Database\Eloquent\Relations\HasMany;
use LogicException;

/**
 * One sample of one group and period (DE-M1a, `specs/019-de-m1a-labelling/data-model.md` §1). The panel inserts it as
 * `requested` and may close it, both through `LabelRoundService`. The job `label_rounds` draws it and writes every fact of
 * the draw. A round is never deleted.
 *
 * The table is owned by Alembic — this model never migrates it. It has no tenant scope: a reader names the organisation.
 */
class LabelRound extends Model
{
    /** What a manager reads for a round's state, or for the reason it failed (contract L). */
    public const STATES = [
        'requested' => 'Waiting to be drawn',
        'ready' => 'Ready',
        'closed' => 'Closed',
        'nothing_to_label' => 'Failed: nothing to label in this period',
        'error' => 'Failed: an error. Start a new round.',
    ];

    public const OPEN = ['requested', 'ready'];

    protected $table = 'label_rounds';

    public $timestamps = false;

    protected function casts(): array
    {
        return [
            'first_day' => 'date:Y-m-d',
            'last_day' => 'date:Y-m-d',
            'requested_at' => 'datetime',
            'drawn_at' => 'datetime',
            'closed_at' => 'datetime',
        ];
    }

    /** The group, by its number: `telegram_chats` has no organisation yet, so no foreign key holds it (FR-1130). */
    public function group(): BelongsTo
    {
        return $this->belongsTo(TelegramChat::class, 'group_id');
    }

    public function strata(): HasMany
    {
        return $this->hasMany(LabelStratum::class, 'round_id');
    }

    public function stateLabel(): string
    {
        return __(self::STATES[$this->failure ?? $this->status] ?? $this->status);
    }

    public function groupTitle(): string
    {
        return $this->group?->title ?? __('(untitled)');
    }

    public function period(): string
    {
        return $this->first_day->format('Y-m-d').' – '.$this->last_day->format('Y-m-d');
    }

    protected static function booted(): void
    {
        static::deleting(function (): void {
            throw new LogicException('A label round is closed, never deleted.');
        });
    }
}
