<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Builder;

/**
 * A question to Meta (CM-M2 FR-1502, D-CM-47). The panel adds it and the worker asks: no code of the panel can call Meta. The
 * sealed PIN of a registration is on the row until the worker takes it. The panel's login may add one and never read one, so
 * every query names its columns.
 */
class MetaQuestion extends ChannelRow
{
    public const CONNECTION = 'connection';

    public const SUBSCRIBE = 'subscribe';

    public const TEMPLATES = 'templates';

    public const REGISTER = 'register';

    /** Closed without an answer: somebody has to ask again. */
    public const NOT_ASKED = ['changed', 'interrupted'];

    private const COLUMNS = [
        'id', 'tenant_id', 'connection_id', 'channel_account_id', 'kind', 'asked_by_user_id', 'asked_at', 'taken_at', 'answered_at',
        'code', 'details',
    ];

    protected $table = 'meta_questions';

    protected static function booted(): void
    {
        parent::booted();
        static::addGlobalScope('columns', fn (Builder $query) => $query->select($query->qualifyColumns(self::COLUMNS)));
    }

    protected function casts(): array
    {
        return ['asked_at' => 'datetime', 'taken_at' => 'datetime', 'answered_at' => 'datetime'];
    }

    /** An answer is on its way. One that a job has added may wait for an hour, and says nothing until the worker takes it. */
    public function isBeingAsked(): bool
    {
        return $this->answered_at === null && ($this->asked_by_user_id !== null || $this->taken_at !== null);
    }

    /** @return list<string> codes of Meta's, such as the names of missing permissions */
    public function detailList(): array
    {
        return array_values(array_filter(explode(',', trim((string) $this->details, '{}'))));
    }
}
