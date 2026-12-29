<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use LogicException;

/** What a service reports about itself (PF-M4b): the panel only reads it. The database refuses it too. */
abstract class ReportedRow extends Model
{
    public $timestamps = false;

    public $incrementing = false;

    protected static function booted(): void
    {
        foreach (['creating', 'updating', 'deleting'] as $event) {
            static::$event(function (): void {
                throw new LogicException('This table is read-only in the panel.');
            });
        }
    }
}
