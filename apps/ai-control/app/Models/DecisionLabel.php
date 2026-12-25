<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use LogicException;

/**
 * One person's four answers for one sampled burst, or a manager's settlement (DE-M1a, data-model §4). A row is written by
 * `LabelService` and never changed: a correction is another row. It holds no text.
 */
class DecisionLabel extends Model
{
    /** The closed answers of FR-1116 with the words a labeller reads, in the order of the page (contract Q, L). */
    public const NEEDS_TEAM = ['yes' => 'Yes', 'no' => 'No', 'unclear' => 'Not clear'];

    public const FUNCTIONS = [
        'asking' => 'Asking or requesting',
        'discussion' => 'Discussing with members',
        'informing' => 'Giving information or an answer',
        'social' => 'Greeting, thanks or chat',
        'offering' => 'Offering or advertising',
        'other' => 'Something else',
    ];

    public const ADDRESSEES = [
        'the_team' => 'The team',
        'a_member' => 'Another member',
        'outside_institution' => 'An outside institution',
        'unclear' => 'Not clear',
    ];

    protected $table = 'decision_labels';

    public $timestamps = false;

    protected function casts(): array
    {
        return [
            'harm_if_missed' => 'boolean',
            'labelled_at' => 'datetime',
        ];
    }

    /** @return array{needs_team: string, harm_if_missed: ?string, function: string, addressee: string} as the form holds them */
    public function answers(): array
    {
        return [
            'needs_team' => $this->needs_team,
            'harm_if_missed' => $this->harm_if_missed === null ? null : ($this->harm_if_missed ? 'yes' : 'no'),
            'function' => $this->function,
            'addressee' => $this->addressee,
        ];
    }

    /** The four answers in words, in the order of the questions. */
    public function inWords(): string
    {
        return implode(' · ', array_filter([
            __(self::NEEDS_TEAM[$this->needs_team]),
            $this->harm_if_missed === null ? null : ($this->harm_if_missed ? __('Harm if missed') : __('No harm if missed')),
            __(self::FUNCTIONS[$this->function]),
            __(self::ADDRESSEES[$this->addressee]),
        ]));
    }

    protected static function booted(): void
    {
        foreach (['updating', 'deleting'] as $event) {
            static::$event(function (): void {
                throw new LogicException('decision_labels is append-only');
            });
        }
    }
}
