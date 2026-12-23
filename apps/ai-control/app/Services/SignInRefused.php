<?php

namespace App\Services;

use DomainException;

/** A change to the sign-in settings that the rules refuse, with the form field it belongs to. */
final class SignInRefused extends DomainException
{
    public function __construct(string $message, public readonly ?string $field = null)
    {
        parent::__construct($message);
    }
}
