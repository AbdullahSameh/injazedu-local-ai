<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use LogicException;

/**
 * One stratum in one week of a round, with N (`population`) and n (`sampled`) as the draw counted them (DE-M1a, data-model
 * §2). The sampler writes it once and the panel only reads it. The database refuses a write too.
 */
class LabelStratum extends Model
{
    /** The strata in the order of FR-1107, with the words a manager reads (contract L). */
    public const NAMES = [
        'open_mention' => 'Rules open: mentions a moderator',
        'open_exchange' => 'Rules open: answers a moderator',
        'open_reply' => 'Rules open: other reply to a moderator',
        'open_rest' => 'Rules open: the rest',
        'declined_ack' => 'Rules decline: acknowledgement to a moderator',
        'declined_replied' => 'Rules decline: a moderator replied',
        'declined_rest' => 'Rules decline: the rest',
    ];

    protected $table = 'label_strata';

    public $timestamps = false;

    protected static function booted(): void
    {
        foreach (['creating', 'updating', 'deleting'] as $event) {
            static::$event(function (): void {
                throw new LogicException('label_strata is read-only in the panel');
            });
        }
    }
}
