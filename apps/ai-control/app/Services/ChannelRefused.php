<?php

namespace App\Services;

use DomainException;

/**
 * An act on a channel, a Meta app or a secret that the rules refuse (PF-M4b, specs/022 contracts/channels-panel.md A), with the
 * sentence for the person and the form field it belongs to. It never says anything about another organisation (N2).
 */
final class ChannelRefused extends DomainException
{
    public function __construct(string $message, public readonly ?string $field = null)
    {
        parent::__construct($message);
    }
}
