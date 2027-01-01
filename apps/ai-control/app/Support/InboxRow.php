<?php

namespace App\Support;

use Illuminate\Support\Carbon;

/** One conversation in the list (CM-M3 FR-1605; specs/024 contracts/inbox-page.md F4, F5), in the words that the page shows. */
final readonly class InboxRow
{
    public function __construct(
        public int $id,
        public string $name,
        public bool $isNew,
        /** Who wrote the last message, if it was one of ours. */
        public ?string $writer,
        public string $line,
        public bool $isOpen,
        /** Since when the customer waits. Open, and nobody waits: it is answered. */
        public ?Carbon $waitsSince,
        /** Who has it, or "Nobody". A resolved one has nobody, and says nothing. */
        public ?string $holder,
        /** @var list<object{name: string, color: string}> */
        public array $labels,
        public ?string $number,
        /** What somebody has to look at in the last reply: a state of `ReplyResult`. */
        public ?string $sign,
    ) {}
}
