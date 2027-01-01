<?php

namespace App\Services;

use App\Support\InboxWords;
use DomainException;

/**
 * An act in the inbox that the rules refuse (CM-M3, specs/024 contracts/working-together.md S3). `$why` is the code, which tells the page
 * what to do next, and the message is its sentence. Neither says whether something exists in another organisation.
 */
final class InboxRefused extends DomainException
{
    private function __construct(public readonly string $why, string $sentence)
    {
        parent::__construct($sentence);
    }

    /** @param array<string, string> $names */
    public static function because(string $why, array $names = []): self
    {
        return new self($why, InboxWords::refusal($why, $names));
    }
}
