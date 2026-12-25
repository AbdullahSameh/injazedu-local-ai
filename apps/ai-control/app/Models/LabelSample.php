<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;
use LogicException;

/**
 * One drawn burst: the numbers of its messages, of what it replied to and of up to five messages before it (DE-M1a,
 * data-model §3). It holds no text. The sampler writes it once and the panel only reads it.
 */
class LabelSample extends Model
{
    protected $table = 'label_samples';

    public $timestamps = false;

    public function round(): BelongsTo
    {
        return $this->belongsTo(LabelRound::class, 'round_id');
    }

    /** @return list<int> `telegram_messages.id` of the burst, in order */
    public function messageIds(): array
    {
        return self::ids($this->message_ids);
    }

    /** @return list<int> stored messages the burst replied to, outside it */
    public function repliedToIds(): array
    {
        return self::ids($this->replied_to_ids);
    }

    /** @return list<int> up to five messages from the ten minutes before it */
    public function earlierIds(): array
    {
        return self::ids($this->earlier_ids);
    }

    /** @return list<int> a `bigint[]` as PostgreSQL prints it, `{1,2}` */
    private static function ids(string $array): array
    {
        $inner = trim($array, '{}');

        return $inner === '' ? [] : array_map('intval', explode(',', $inner));
    }

    protected static function booted(): void
    {
        foreach (['creating', 'updating', 'deleting'] as $event) {
            static::$event(function (): void {
                throw new LogicException('label_samples is read-only in the panel');
            });
        }
    }
}
