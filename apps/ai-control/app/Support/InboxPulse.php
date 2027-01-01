<?php

namespace App\Support;

use App\Models\Tenant;
use App\Models\User;
use Illuminate\Support\Facades\DB;

/**
 * "Anything new?" (CM-M3, specs/024 contracts/news-and-load.md Q): two marks that change when something is to be drawn again, and how many
 * conversations are new for this person. What changes them is written once, in the database's function `inbox_pulse`.
 */
final readonly class InboxPulse
{
    private function __construct(
        public string $list,
        /** None without an open conversation, and for one that is not this organisation's. */
        public ?string $conversation,
        public int $new,
    ) {}

    public static function of(Tenant $tenant, User $person, ?int $conversation = null): self
    {
        $pulse = DB::selectOne('SELECT list_mark, conversation_mark, new_count FROM inbox_pulse(?, ?, ?)', [$tenant->getKey(), $person->getKey(), $conversation]);

        return new self($pulse->list_mark, $pulse->conversation_mark, $pulse->new_count);
    }
}
