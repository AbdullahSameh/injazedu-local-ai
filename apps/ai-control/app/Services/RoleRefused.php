<?php

namespace App\Services;

use DomainException;

/** A role change the rules refuse (R1–R8, R10), with the form field it belongs to. */
final class RoleRefused extends DomainException
{
    public function __construct(string $message, public readonly ?string $field = null)
    {
        parent::__construct($message);
    }
}
