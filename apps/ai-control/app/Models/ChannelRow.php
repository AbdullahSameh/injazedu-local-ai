<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use LogicException;

/**
 * What the models of the channels have in common (PF-M4b, `specs/022-pf-m4b-channels-and-secrets/data-model.md`). The tables
 * are owned by Alembic, nothing is ever deleted (contracts/channels-panel.md N4), and only the services write. They have no
 * tenant scope: whoever reads names the organisation.
 */
abstract class ChannelRow extends Model
{
    public $timestamps = false;

    protected static function booted(): void
    {
        static::deleting(function (): void {
            throw new LogicException('Channels, apps and secrets are ended, labels and quick replies archived. Nothing is deleted.');
        });
    }
}
