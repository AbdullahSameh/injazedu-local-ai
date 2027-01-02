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
    /** @param array<string, string> $names who is named in the sentence, for a page that says it in its own words */
    private function __construct(public readonly string $why, string $sentence, public readonly array $names)
    {
        parent::__construct($sentence);
    }

    /** A file that cannot be sent. What is wrong with it, the service of the files says. */
    public static function ofFile(ChannelRefused $e): self
    {
        return new self('file', $e->getMessage(), []);
    }

    /** @param array<string, string> $names */
    public static function because(string $why, array $names = []): self
    {
        return new self($why, InboxWords::refusal($why, $names), $names);
    }
}
