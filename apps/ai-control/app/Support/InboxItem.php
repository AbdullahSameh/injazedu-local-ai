<?php

namespace App\Support;

use Illuminate\Support\Carbon;

/** One line of a conversation (CM-M3 FR-1611, FR-1613; specs/024 contracts/inbox-page.md C2), in the words that the page shows. */
final readonly class InboxItem
{
    public function __construct(
        /** Its name on the page, as `message-12`. */
        public string $key,
        /** Former conversations of the customer stand above, so each item says whose it is. */
        public int $conversation,
        /** Who says it: `customer`, `reply`, `note` or `event`. */
        public string $form,
        /** In the organisation's own time. */
        public Carbon $at,
        /** A customer's message has one too, for who cannot see on which side it stands. An event's sentence has its names inside. */
        public ?string $writer = null,
        /** What it is, where the text does not say it: a picture, a template. For an event the whole sentence. */
        public ?string $word = null,
        public ?string $text = null,
        public ?ItemFile $file = null,
        /** The address of a map with the place. */
        public ?string $map = null,
        /** The message that it answers. Its key only if it is on the page. */
        public ?string $answers = null,
        public ?string $answersKey = null,
        public ?string $reaction = null,
        /** Of a reply: one of `ReplyResult::STATES`. */
        public ?string $state = null,
        /** Why it was refused, or what it waits for. */
        public ?string $reason = null,
        /** When it came to this state, if that was later than the minute in which it was written. */
        public ?string $since = null,
        /** Who wrote a reply. Nobody did, if it is the system's. */
        public ?int $author = null,
        /** It is a text and nothing else, and its words are still kept: it can be written again (E8). */
        public bool $isOnlyText = false,
        /** Its sentence has the time already. */
        public bool $saysWhen = false,
    ) {}
}
