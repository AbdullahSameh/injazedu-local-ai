<?php

namespace App\Services;

use DomainException;

/** An organisation change the database or the service refused, with the form field it belongs to. */
final class OrganisationRefused extends DomainException
{
    public function __construct(string $message, public readonly ?string $field = null)
    {
        parent::__construct($message);
    }
}
